"""Render texture sets on a sphere and a 2x2 repeat plane, one column per set.

    blender -b -t 4 --python-exit-code 1 --python blender_preview.py -- --sets mud/ copper/ --out preview.png

Each folder needs the manifest.json written by make_texture_set.py or blender_bake.py.
Colour spaces come from the manifest: base colour sRGB, every other map Non-Color,
normal maps (OpenGL) through a Normal Map node. Cycles on the CPU.
"""
import argparse
import json
import math
import sys
from pathlib import Path

try:
    import bpy
    from mathutils import Vector
except ImportError:      # outside Blender only --help works
    bpy = Vector = None


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else ([] if bpy else sys.argv[1:])
    parser = argparse.ArgumentParser(prog="blender_preview.py", description=__doc__.split("\n")[0])
    parser.add_argument("--sets", nargs="+", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True, help=".png or .jpg")
    parser.add_argument("--width", type=int, default=960)
    parser.add_argument("--height", type=int, default=540)
    parser.add_argument("--samples", type=int, default=64)
    return parser.parse_args(argv)


def material_from_set(folder: Path, repeats):
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    missing = {"basecolor", "roughness", "metallic", "normal"} - set(manifest["maps"])
    if missing:
        sys.exit(f"error: {folder.name} has no {sorted(missing)} map; the preview needs an OpenGL normal "
                 "(--normal gl or both)")
    material = bpy.data.materials.new(manifest["name"])
    if material.node_tree is None:
        material.use_nodes = True
    nodes, links = material.node_tree.nodes, material.node_tree.links
    bsdf = next(node for node in nodes if node.type == "BSDF_PRINCIPLED")
    uv = nodes.new("ShaderNodeTexCoord")
    mapping = nodes.new("ShaderNodeMapping")
    mapping.inputs["Scale"].default_value = (repeats[0], repeats[1], 1)
    links.new(uv.outputs["UV"], mapping.inputs["Vector"])

    def texture(role):
        info = manifest["maps"][role]
        node = nodes.new("ShaderNodeTexImage")
        node.image = bpy.data.images.load(str((folder / info["file"]).resolve()))
        node.image.colorspace_settings.name = "sRGB" if info["colour_space"] == "sRGB" else "Non-Color"
        links.new(mapping.outputs["Vector"], node.inputs["Vector"])
        return node.outputs["Color"]

    links.new(texture("basecolor"), bsdf.inputs["Base Color"])
    links.new(texture("roughness"), bsdf.inputs["Roughness"])
    links.new(texture("metallic"), bsdf.inputs["Metallic"])
    normal = nodes.new("ShaderNodeNormalMap")
    links.new(texture("normal"), normal.inputs["Color"])
    links.new(normal.outputs["Normal"], bsdf.inputs["Normal"])
    return material


def look_at(obj, target):
    obj.rotation_euler = (Vector(target) - obj.location).to_track_quat("-Z", "Y").to_euler()


def main():
    args = parse_args()
    if bpy is None:
        sys.exit("error: run this with Blender: blender -b -t 4 --python blender_preview.py -- --sets DIR --out x.png")
    folders = [folder.resolve() for folder in args.sets]
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = args.samples
    scene.cycles.use_denoising = True
    scene.render.resolution_x, scene.render.resolution_y = args.width, args.height
    scene.render.resolution_percentage = 100

    spacing = 2.15
    for index, folder in enumerate(folders):
        x = (index - (len(folders) - 1) / 2) * spacing
        bpy.ops.mesh.primitive_uv_sphere_add(segments=96, ring_count=48, radius=0.82, location=(x, -0.9, 0.82))
        sphere = bpy.context.object
        bpy.ops.object.shade_smooth()
        sphere.data.materials.append(material_from_set(folder, (2, 1)))
        bpy.ops.mesh.primitive_plane_add(size=2.0, location=(x, 1.15, 0.6), rotation=(math.radians(36), 0, 0))
        bpy.context.object.data.materials.append(material_from_set(folder, (2, 2)))

    bpy.ops.mesh.primitive_plane_add(size=60, location=(0, 0, -0.02))
    floor = bpy.data.materials.new("floor")
    if floor.node_tree is None:
        floor.use_nodes = True
    floor_bsdf = next(node for node in floor.node_tree.nodes if node.type == "BSDF_PRINCIPLED")
    floor_bsdf.inputs["Base Color"].default_value = (0.025, 0.027, 0.032, 1)
    floor_bsdf.inputs["Roughness"].default_value = 0.7
    bpy.context.object.data.materials.append(floor)

    world = bpy.data.worlds.new("world")
    scene.world = world
    if world.node_tree is None:
        world.use_nodes = True
    background = next(node for node in world.node_tree.nodes if node.type == "BACKGROUND")
    background.inputs["Color"].default_value = (0.28, 0.30, 0.34, 1)
    background.inputs["Strength"].default_value = 0.8

    def area(name, location, energy, size):
        light = bpy.data.lights.new(name, "AREA")
        light.energy, light.size = energy, size
        obj = bpy.data.objects.new(name, light)
        obj.location = location
        scene.collection.objects.link(obj)
        look_at(obj, (0, 0, 0.5))

    area("key", (-6.0, -2.5, 3.2), 550.0, 1.5)   # low and to the side, so relief reads
    area("fill", (5.0, -4.0, 5.0), 180.0, 5.0)

    camera_data = bpy.data.cameras.new("camera")
    camera_data.lens = 70
    camera = bpy.data.objects.new("camera", camera_data)
    scene.collection.objects.link(camera)
    span = spacing * len(folders) + 0.3
    distance = span * camera_data.lens / camera_data.sensor_width
    elevation = math.radians(24)
    target = (0, 0.1, 0.75)
    camera.location = (0, target[1] - distance * math.cos(elevation), target[2] + distance * math.sin(elevation))
    look_at(camera, target)
    scene.camera = camera

    out = args.out.resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    settings = scene.render.image_settings
    settings.file_format = "JPEG" if out.suffix.lower() in (".jpg", ".jpeg") else "PNG"
    settings.color_mode = "RGB"
    settings.quality = 90
    scene.render.filepath = str(out)
    bpy.ops.render.render(write_still=True)
    print(f"rendered {len(folders)} sets to {out.name}")


if __name__ == "__main__":
    main()
