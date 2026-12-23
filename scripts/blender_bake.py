"""Bake a Blender procedural material to a tileable texture set, or check maps.py against Blender.

    blender -b -t 4 --python-exit-code 1 --python blender_bake.py -- --out leather/ --size 1024
    blender -b -t 4 --python-exit-code 1 --python blender_bake.py -- --mode verify --out verify/

material mode builds a leather grain from 4D Noise and Voronoi textures sampled on
a torus, so the bake tiles; then bakes base colour, roughness and height through an
Emission shader and the tangent-space normal through a Bump node.

verify mode displaces a dense grid with a known height field, bakes its normals and
ambient occlusion onto a flat plane (selected to active) and compares them with
what maps.py derives from the same height image. Writes verify.json.

Run with Cycles on the CPU. Needs NumPy, which Blender bundles.
"""
import argparse
import hashlib
import json
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import numpy as np  # noqa: E402

import maps  # noqa: E402
import noise  # noqa: E402
import png_io  # noqa: E402
import seam_test  # noqa: E402

try:
    import bpy  # noqa: E402
except ImportError:      # outside Blender only --help and compare_normals work
    bpy = None

PLANE = 2.0  # side of the bake plane in Blender units; one unit of UV


def parse_args():
    # Inside Blender the script's own arguments follow "--"; plain Python passes them directly.
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else ([] if bpy else sys.argv[1:])
    parser = argparse.ArgumentParser(prog="blender_bake.py", description=__doc__.split("\n")[0])
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--mode", choices=["material", "verify"], default="material")
    parser.add_argument("--size", type=int, default=512)
    parser.add_argument("--samples", type=int, default=16, help="Cycles samples; anti-aliases the bake")
    parser.add_argument("--cells", type=int, default=22, help="leather grain cells across the tile")
    parser.add_argument("--tile-size", type=float, help="real size of the tile in metres (default: material 0.04, verify 1.0)")
    parser.add_argument("--amplitude", type=float, help="height range in metres (default: material 0.00015, verify 0.08)")
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args(argv)
    # Leather: 22 grains across 40 mm is 1.8 mm each. Verify: relief deep enough to measure.
    tile, amplitude = (0.04, 0.00015) if args.mode == "material" else (1.0, 0.08)
    args.tile_size = tile if args.tile_size is None else args.tile_size
    args.amplitude = amplitude if args.amplitude is None else args.amplitude
    return args


def fresh_scene(samples):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = samples
    scene.cycles.use_adaptive_sampling = False
    scene.render.bake.use_clear = True
    scene.render.bake.margin = 0          # the plane fills UV 0..1, so there is nothing to pad
    return scene


def add_plane(name="bake_plane"):
    half = PLANE / 2
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata([(-half, -half, 0), (half, -half, 0), (half, half, 0), (-half, half, 0)], [], [(0, 1, 2, 3)])
    uv = mesh.uv_layers.new(name="UVMap")
    for loop, coord in zip(uv.data, [(0, 0), (1, 0), (1, 1), (0, 1)]):
        loop.uv = coord
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    return obj


def new_material(obj, name):
    material = bpy.data.materials.new(name)
    if material.node_tree is None:        # 4.x needs use_nodes; 5.x materials always have a tree
        material.use_nodes = True
    obj.data.materials.append(material)
    tree = material.node_tree
    tree.nodes.clear()
    output = tree.nodes.new("ShaderNodeOutputMaterial")
    return material, tree, output


def target_node(tree, size, name):
    """A float, Non-Color image in the active, selected Image Texture node: the bake target."""
    image = bpy.data.images.new(name, size, size, alpha=False, float_buffer=True, is_data=True)
    node = tree.nodes.new("ShaderNodeTexImage")
    node.image = image
    for other in tree.nodes:
        other.select = False
    node.select = True
    tree.nodes.active = node
    return node, image


def image_to_array(image):
    """(H, W, 3) float array with the TOP row first. Blender stores rows bottom-up."""
    width, height = image.size
    flat = np.empty(width * height * 4, np.float32)
    image.pixels.foreach_get(flat)
    return flat.reshape(height, width, 4)[::-1, :, :3].astype(float)


# ------------------------------------------------------------------ material bake

def torus_coordinates(tree, cells, seed):
    """Nodes producing the (vector, W) of a 4D torus from the UV map.

    Circle circumference = cells, so a texture with Scale 1 shows `cells` features per
    tile. u and v each go round their own circle, which repeats exactly.
    """
    nodes, links = tree.nodes, tree.links
    uv = nodes.new("ShaderNodeUVMap")
    uv.uv_map = "UVMap"
    split = nodes.new("ShaderNodeSeparateXYZ")
    links.new(uv.outputs["UV"], split.inputs["Vector"])
    radius = cells / (2 * math.pi)

    def math_node(operation, a, b=None):
        node = nodes.new("ShaderNodeMath")
        node.operation = operation
        for index, value in enumerate((a, b)):
            if value is None:
                continue
            if isinstance(value, (int, float)):
                node.inputs[index].default_value = value
            else:
                links.new(value, node.inputs[index])
        return node.outputs["Value"]

    parts = []
    for axis, offset in (("X", 0.37), ("Y", 0.71)):
        angle = math_node("MULTIPLY", split.outputs[axis], 2 * math.pi)
        for operation in ("COSINE", "SINE"):
            scaled = math_node("MULTIPLY", math_node(operation, angle), radius)
            # a constant offset per seed moves the torus to a different region of the noise
            parts.append(math_node("ADD", scaled, offset + seed * 17.13))
    combine = nodes.new("ShaderNodeCombineXYZ")
    for socket, part in zip(("X", "Y", "Z"), parts[:3]):
        links.new(part, combine.inputs[socket])
    return combine.outputs["Vector"], parts[3]


def build_leather(tree, cells, seed):
    """Return sockets for height (0..1), colour and roughness."""
    nodes, links = tree.nodes, tree.links

    def textured(kind, scale_cells, **settings):
        vector, w = torus_coordinates(tree, scale_cells, seed)
        node = nodes.new(kind)
        for key, value in settings.items():
            setattr(node, key, value)
        links.new(vector, node.inputs["Vector"])
        links.new(w, node.inputs["W"])
        node.inputs["Scale"].default_value = 1.0
        return node

    def map_range(socket, low, high, to_low, to_high, mode="LINEAR"):
        node = nodes.new("ShaderNodeMapRange")
        node.interpolation_type = mode
        links.new(socket, node.inputs["Value"])
        for name, value in (("From Min", low), ("From Max", high), ("To Min", to_low), ("To Max", to_high)):
            node.inputs[name].default_value = value
        return node.outputs["Result"]

    def add(a, b):
        node = nodes.new("ShaderNodeMath")
        node.operation = "ADD"
        links.new(a, node.inputs[0])
        links.new(b, node.inputs[1])
        return node.outputs["Value"]

    grain = textured("ShaderNodeTexVoronoi", cells, voronoi_dimensions="4D", feature="DISTANCE_TO_EDGE")
    pebble = map_range(grain.outputs["Distance"], 0.0, 0.22, 0.0, 0.7, "SMOOTHSTEP")
    wrinkle = textured("ShaderNodeTexNoise", max(cells // 3, 2), noise_dimensions="4D")
    wrinkle.inputs["Detail"].default_value = 4.0
    height = add(pebble, map_range(wrinkle.outputs["Fac"], 0.3, 0.7, 0.0, 0.3))

    ramp = nodes.new("ShaderNodeValToRGB")
    links.new(height, ramp.inputs["Fac"])
    elements = ramp.color_ramp.elements
    elements[0].position, elements[0].color = 0.05, (0.020, 0.008, 0.004, 1)   # linear values
    elements[1].position, elements[1].color = 0.85, (0.135, 0.050, 0.020, 1)
    roughness = map_range(height, 0.0, 1.0, 0.62, 0.38)
    return height, ramp.outputs["Color"], roughness


def bake_material(args):
    scene = fresh_scene(args.samples)
    plane = add_plane()
    material, tree, output = new_material(plane, "leather")
    height, colour, roughness = build_leather(tree, args.cells, args.seed)
    emission = tree.nodes.new("ShaderNodeEmission")
    tree.links.new(emission.outputs["Emission"], output.inputs["Surface"])
    bpy.context.view_layer.objects.active = plane
    plane.select_set(True)

    baked = {}
    for role, socket in (("height", height), ("basecolor", colour), ("roughness", roughness)):
        tree.links.new(socket, emission.inputs["Color"])
        node, image = target_node(tree, args.size, role)
        bpy.ops.object.bake(type="EMIT")
        baked[role] = image_to_array(image)
        tree.nodes.remove(node)

    # Normal: let Cycles evaluate a Bump node whose distance is the real amplitude in scene units.
    bsdf = tree.nodes.new("ShaderNodeBsdfPrincipled")
    bump = tree.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 1.0
    bump.inputs["Distance"].default_value = args.amplitude * PLANE / args.tile_size
    if "Filter Width" in bump.inputs:
        bump.inputs["Filter Width"].default_value = 1.0
    tree.links.new(height, bump.inputs["Height"])
    tree.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    tree.links.new(bsdf.outputs["BSDF"], output.inputs["Surface"])
    target_node(tree, args.size, "normal")
    bpy.ops.object.bake(type="NORMAL", normal_space="TANGENT", normal_r="POS_X", normal_g="POS_Y", normal_b="POS_Z")
    baked["normal_bump"] = image_to_array(tree.nodes.active.image)

    h = np.clip(baked["height"][..., 0], 0, 1)
    derived = maps.height_to_normal(h, args.tile_size, args.amplitude)
    ao = maps.height_to_ao(h, args.tile_size, args.amplitude, args.tile_size * 0.03, directions=12)
    rough = np.clip(baked["roughness"][..., 0], 0, 1)

    out = args.out
    out.mkdir(parents=True, exist_ok=True)
    outputs = {
        "basecolor": (png_io.quantise(png_io.srgb_encode(baked["basecolor"]), 8, dither_seed=args.seed), "sRGB"),
        "height": (png_io.quantise(h, 16), "linear"),
        "normal": (maps.encode_normal(derived), "linear"),
        "normal_bump": (png_io.quantise(baked["normal_bump"], 8), "linear"),
        "roughness": (png_io.quantise(rough, 8), "linear"),
        "metallic": (png_io.quantise(np.zeros_like(h), 8), "linear"),
        "ao": (png_io.quantise(ao, 8), "linear"),
        "orm": (png_io.quantise(np.stack([ao, rough, np.zeros_like(h)], axis=2), 8), "linear"),
    }
    manifest = {"name": "leather", "source": "blender_bake.py", "blender": bpy.app.version_string,
                "size": args.size, "samples": args.samples, "seed": args.seed, "tile_size_m": args.tile_size,
                "height_amplitude_m": args.amplitude, "maps": {}}
    passed = True
    for role, (array, space) in outputs.items():
        path = out / f"leather_{role}.png"
        png_io.write_png(path, array, srgb=space == "sRGB")
        report = seam_test.seam_report(array / float(np.iinfo(array.dtype).max))
        passed = passed and report["passed"]
        manifest["maps"][role] = {"file": path.name, "bits": 8 * array.dtype.itemsize, "colour_space": space,
                                  "seam": {"x": report["x"]["verdict"], "y": report["y"]["verdict"]},
                                  "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
    baked_normal = maps.decode_normal(png_io.quantise(baked["normal_bump"], 16))
    manifest["bump_vs_derived"] = compare_normals(baked_normal, derived)
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"baked {len(outputs)} maps to {out.name}; seam test {'passed' if passed else 'FAILED'}; "
          f"bump vs derived normals: {manifest['bump_vs_derived']}")
    return 0 if passed else 1


def compare_normals(reference, candidate):
    angle = np.degrees(np.arccos(np.clip((reference * candidate).sum(axis=2), -1, 1)))
    flipped = candidate * np.array([1.0, -1.0, 1.0])
    angle_dx = np.degrees(np.arccos(np.clip((reference * flipped).sum(axis=2), -1, 1)))
    return {"mean_angle_deg": round(float(angle.mean()), 3), "p99_angle_deg": round(float(np.percentile(angle, 99)), 3),
            "mean_angle_if_green_flipped_deg": round(float(angle_dx.mean()), 3)}


# ------------------------------------------------------------------ ground-truth check

def test_height(u, v):
    """A smooth, deliberately asymmetric tileable height field in 0..1."""
    bumps = noise.fractal(u, v, 4, 3, seed=5) * 0.5
    wave = 0.2 * np.sin(2 * np.pi * (2 * u + v))
    ridge = 0.25 * np.exp(-((np.mod(v, 1.0) - 0.3) / 0.04) ** 2)   # one ridge near the top edge
    return np.clip(0.4 + bumps + wave * 0.5 + ridge, 0.0, 1.0)


def displaced_grid(args, subdivisions, margin=0.25):
    """Dense mesh of the height field, extending past the plane so edges see neighbours."""
    n = int(subdivisions * (1 + 2 * margin))
    coords = np.linspace(-margin, 1 + margin, n + 1)
    u, up = np.meshgrid(coords, coords)                   # up = Blender UV v (0 at the bottom)
    z = test_height(u, 1.0 - up) * args.amplitude * PLANE / args.tile_size
    verts = np.stack([(u - 0.5) * PLANE, (up - 0.5) * PLANE, z], axis=2).reshape(-1, 3)
    index = np.arange((n + 1) ** 2).reshape(n + 1, n + 1)
    faces = np.stack([index[:-1, :-1], index[:-1, 1:], index[1:, 1:], index[1:, :-1]], axis=2).reshape(-1, 4)
    mesh = bpy.data.meshes.new("high")
    mesh.from_pydata(verts.tolist(), [], faces.tolist())
    mesh.polygons.foreach_set("use_smooth", np.ones(len(faces), bool))
    mesh.update()
    obj = bpy.data.objects.new("high", mesh)
    bpy.context.collection.objects.link(obj)
    return obj


def verify(args):
    scene = fresh_scene(args.samples)
    low = add_plane("low")
    _, tree, output = new_material(low, "low")
    bsdf = tree.nodes.new("ShaderNodeBsdfPrincipled")
    tree.links.new(bsdf.outputs["BSDF"], output.inputs["Surface"])
    high = displaced_grid(args, args.size)
    _, high_tree, high_output = new_material(high, "high")
    high_bsdf = high_tree.nodes.new("ShaderNodeBsdfPrincipled")
    high_tree.links.new(high_bsdf.outputs["BSDF"], high_output.inputs["Surface"])
    for flag in ("visible_camera", "visible_diffuse", "visible_glossy", "visible_shadow"):
        setattr(low, flag, False)                          # the plane must not occlude the AO rays

    amplitude_units = args.amplitude * PLANE / args.tile_size
    radius = args.tile_size * 0.1
    scene.world = bpy.data.worlds.new("w")
    scene.world.light_settings.distance = radius * PLANE / args.tile_size

    for obj in (high, low):
        obj.select_set(True)
    bpy.context.view_layer.objects.active = low
    options = dict(use_selected_to_active=True, cage_extrusion=amplitude_units * 2, max_ray_distance=0.0)

    target_node(tree, args.size, "normal")
    bpy.ops.object.bake(type="NORMAL", normal_space="TANGENT", normal_r="POS_X", normal_g="POS_Y",
                        normal_b="POS_Z", **options)
    truth_normal_raw = image_to_array(tree.nodes.active.image)
    scene.cycles.samples = max(args.samples, 256)          # AO is Monte Carlo
    target_node(tree, args.size, "ao")
    bpy.ops.object.bake(type="AO", **options)
    truth_ao = image_to_array(tree.nodes.active.image)[..., 0]

    u, v = noise.grid(args.size)
    height16 = png_io.quantise(test_height(u, v), 16)
    height = height16 / 65535.0
    normal = maps.height_to_normal(height, args.tile_size, args.amplitude)
    ao = maps.height_to_ao(height, args.tile_size, args.amplitude, radius, directions=32)
    truth_normal = maps.decode_normal(png_io.quantise(truth_normal_raw, 16))

    report = {
        "blender": bpy.app.version_string, "size": args.size, "tile_size_m": args.tile_size,
        "height_amplitude_m": args.amplitude, "ao_radius_m": radius,
        "normal": compare_normals(truth_normal, normal),
        "ao": {"mean_abs_error": round(float(np.abs(truth_ao - ao).mean()), 4),
               "correlation": round(float(np.corrcoef(truth_ao.ravel(), ao.ravel())[0, 1]), 4),
               "blender_mean": round(float(truth_ao.mean()), 4), "maps_py_mean": round(float(ao.mean()), 4)},
    }
    out = args.out
    out.mkdir(parents=True, exist_ok=True)
    png_io.write_png(out / "height.png", height16)
    png_io.write_png(out / "normal_blender.png", maps.encode_normal(truth_normal))
    png_io.write_png(out / "normal_maps_py.png", maps.encode_normal(normal))
    png_io.write_png(out / "ao_blender.png", png_io.quantise(truth_ao, 8))
    png_io.write_png(out / "ao_maps_py.png", png_io.quantise(ao, 8))
    (out / "verify.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(report))
    return 0


def main():
    args = parse_args()
    if bpy is None:
        print("error: run this with Blender: blender -b -t 4 --python blender_bake.py -- --out DIR", file=sys.stderr)
        return 2
    if args.size < 16 or args.tile_size <= 0 or args.amplitude <= 0:
        print("error: --size must be at least 16, --tile-size and --amplitude positive", file=sys.stderr)
        return 2
    args.out = args.out.resolve()
    if args.mode == "verify":
        return verify(args)
    return bake_material(args)


if __name__ == "__main__":
    sys.exit(main())
