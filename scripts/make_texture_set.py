#!/usr/bin/env python3
"""Build a tileable PBR texture set from a JSON preset.

    python make_texture_set.py ../templates/presets/cracked-mud.json --size 1024 --out mud/
    python make_texture_set.py preset.json --check          validate the preset only

Writes NAME_basecolor.png (8-bit sRGB), NAME_height.png (16-bit), NAME_normal.png,
NAME_roughness.png, NAME_metallic.png, NAME_ao.png, NAME_orm.png (R = AO,
G = roughness, B = metallic, as glTF reads them) and manifest.json. Everything but
base colour holds linear data. Then runs the seam test on every map.

Exit code 0: written and seamless. 1: a map failed the seam test. 2: bad preset.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import maps  # noqa: E402
import noise  # noqa: E402
import png_io  # noqa: E402
import seam_test  # noqa: E402

FRACTALS = ("fbm", "billow", "turbulence", "ridged")
NOISES = (*FRACTALS, "value", "perlin", "simplex", "torus", "worley", "constant")
FEATURES = ("f1", "f2", "f2-f1", "edge", "id")
METRICS = ("euclidean", "manhattan", "chebyshev")
OPS = ("set", "add", "subtract", "multiply", "max", "min", "mix")
NORMAL_LEVELS_MIN = 16      # fewer 8-bit codes than this across the relief shows as steps
BUILT_IN = ("height", "ao", "cavity", "ridge")
TOP_KEYS = {"name", "description", "seed", "tile_size_m", "height_amplitude_m", "ao_radius_m",
            "layers", "height", "basecolor", "roughness", "metallic"}
LAYER_KEYS = {"name", "noise", "cells", "octaves", "gain", "lacunarity", "basis", "feature", "jitter",
              "metric", "seed", "warp", "remap", "smooth", "value"}


class PresetError(ValueError):
    pass


def _cells(value, where: str):
    pair = [value, value] if isinstance(value, int) else value
    if (not isinstance(pair, list) or len(pair) != 2
            or any(not isinstance(c, int) or isinstance(c, bool) or c < 1 for c in pair)):
        raise PresetError(f"{where}: cells must be a positive whole number or [x, y]; fractions do not tile")
    return pair


def _whole(value, low: int, where: str) -> None:
    if not isinstance(value, int) or isinstance(value, bool) or value < low:
        raise PresetError(f"{where} must be a whole number of at least {low}, got {value!r}")


def _colour(text, where: str) -> np.ndarray:
    if not isinstance(text, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", text):
        raise PresetError(f"{where}: colour must be '#rrggbb' (sRGB), got {text!r}")
    return np.array([int(text[i:i + 2], 16) / 255.0 for i in (1, 3, 5)])


def validate_preset(preset: dict) -> list[str]:
    """Raise PresetError for anything unusable; return warnings for doubtful values."""
    warnings: list[str] = []
    if not isinstance(preset, dict):
        raise PresetError("preset must be a JSON object")
    unknown = set(preset) - TOP_KEYS
    if unknown:
        raise PresetError(f"unknown keys: {sorted(unknown)}")
    for key in ("name", "tile_size_m", "height_amplitude_m", "layers", "height", "basecolor", "roughness"):
        if key not in preset:
            raise PresetError(f"missing key {key!r}")
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", str(preset["name"])):
        raise PresetError("name must be lower-case letters, digits, '-' or '_'")
    for key in ("tile_size_m", "height_amplitude_m"):
        if not isinstance(preset[key], (int, float)) or preset[key] <= 0:
            raise PresetError(f"{key} must be a positive number of metres")

    names = set()
    for layer in preset["layers"]:
        name = layer.get("name")
        where = f"layer {name!r}"
        if not name or name in names or name in BUILT_IN:
            raise PresetError(f"{where}: names must be present, unique and not one of {BUILT_IN}")
        names.add(name)
        extra = set(layer) - LAYER_KEYS
        if extra:
            raise PresetError(f"{where}: unknown keys {sorted(extra)}")
        kind = layer.get("noise")
        if kind not in NOISES:
            raise PresetError(f"{where}: noise must be one of {NOISES}")
        if kind != "constant":
            _, cy = _cells(layer.get("cells"), where)
            if kind == "simplex" or (kind in FRACTALS and layer.get("basis") == "simplex"):
                if cy % 2:
                    raise PresetError(f"{where}: simplex noise needs an even number of cells in y")
        for key, low in (("octaves", 1), ("lacunarity", 1)):
            _whole(layer.get(key, low), low, f"{where}: {key}")
        if layer.get("basis", "perlin") not in noise.BASES:
            raise PresetError(f"{where}: basis must be one of {sorted(noise.BASES)}")
        if not 0.0 <= layer.get("jitter", 1.0) <= 1.0:
            raise PresetError(f"{where}: jitter must be between 0 and 1")
        if layer.get("metric", "euclidean") not in METRICS:
            raise PresetError(f"{where}: metric must be one of {METRICS}")
        if layer.get("feature", "f1") not in FEATURES:
            raise PresetError(f"{where}: feature must be one of {FEATURES}")
        if layer.get("feature") == "edge" and layer.get("metric", "euclidean") != "euclidean":
            raise PresetError(f"{where}: feature 'edge' exists only for the euclidean metric")
        if "warp" in layer:
            warp = layer["warp"]
            if not isinstance(warp, dict) or not isinstance(warp.get("strength"), (int, float)):
                raise PresetError(f"{where}: warp needs a numeric 'strength' in tile units")
            _whole(warp.get("cells", 4), 1, f"{where}: warp cells")
            _whole(warp.get("octaves", 4), 1, f"{where}: warp octaves")
        if "remap" in layer and (len(layer["remap"]) != 4 or layer["remap"][0] == layer["remap"][1]):
            raise PresetError(f"{where}: remap is [in_low, in_high, out_low, out_high] with in_low != in_high")

    known = names | set(BUILT_IN)

    def ref(name, where, allowed=None):
        if name not in (allowed if allowed is not None else known):
            raise PresetError(f"{where}: unknown layer {name!r}")

    if not preset["height"] or preset["height"][0].get("op", "set") != "set":
        raise PresetError("height: the first step must use op 'set'")
    for step in preset["height"]:
        ref(step.get("layer"), "height", names)
        if step.get("op", "set") not in OPS:
            raise PresetError(f"height: op must be one of {OPS}")
        if "mask" in step:
            ref(step["mask"], "height mask", names)

    colour = preset["basecolor"]
    ref(colour.get("source", "height"), "basecolor source")
    ramp = colour.get("ramp") or []
    positions = [stop[0] for stop in ramp]
    if len(ramp) < 1 or positions != sorted(positions):
        raise PresetError("basecolor: ramp needs stops [position, '#rrggbb'] in increasing order")
    colours = [_colour(stop[1], "basecolor ramp") for stop in ramp]
    for over in colour.get("overlays", []):
        ref(over.get("mask"), "basecolor overlay")
        colours.append(_colour(over.get("colour"), "basecolor overlay"))
    for channel in ("roughness", "metallic"):
        spec = preset.get(channel, {"value": 0.0})
        if not 0.0 <= spec.get("value", -1) <= 1.0:
            raise PresetError(f"{channel}: value must be between 0 and 1")
        for add in spec.get("add", []):
            ref(add.get("layer"), channel)

    metal = preset.get("metallic", {}).get("value", 0.0)
    if 0.05 < metal < 0.95:
        warnings.append("metallic base value is neither 0 nor 1; a surface is one or the other except in blends")
    for c in colours:
        level = 255 * float(c.max())
        if metal < 0.5 and not 30 <= level <= 240:
            warnings.append(f"dielectric base colour with brightest channel {level:.0f}/255 is outside 30..240")
        if metal > 0.5 and level < 170:
            warnings.append(f"metal base colour with brightest channel {level:.0f}/255 is darker than real metals")
    return warnings


def evaluate_layer(layer: dict, u, v, seed: int) -> np.ndarray:
    kind = layer["noise"]
    if kind == "constant":
        out = np.full(u.shape, float(layer.get("value", 0.0)))
    else:
        cx, cy = _cells(layer["cells"], layer["name"])
        seed = seed + int(layer.get("seed", 0))
        if "warp" in layer:
            w = layer["warp"]
            u, v = noise.warp_uv(u, v, w["strength"], w.get("cells", 4), w.get("octaves", 4), seed)
        if kind in FRACTALS:
            out = noise.fractal(u, v, (cx, cy), layer.get("octaves", 5), layer.get("lacunarity", 2),
                                layer.get("gain", 0.5), seed, layer.get("basis", "perlin"), kind)
            if kind == "fbm":
                out = out * 0.5 + 0.5
        elif kind == "worley":
            result = noise.worley(u * cx, v * cy, (cx, cy), seed, layer.get("jitter", 1.0),
                                  layer.get("metric", "euclidean"))
            feature = layer.get("feature", "f1")
            out = result["f2"] - result["f1"] if feature == "f2-f1" else result[feature]
        elif kind == "torus":
            out = noise.torus_perlin(u, v, (cx, cy), seed) * 0.5 + 0.5
        else:
            out = noise.BASES[kind](u * cx, v * cy, (cx, cy), seed) * 0.5 + 0.5
    if "remap" in layer:
        lo, hi, a, b = layer["remap"]
        t = np.clip((out - lo) / (hi - lo), 0.0, 1.0)
        if layer.get("smooth"):
            t = t * t * (3.0 - 2.0 * t)
        out = a + (b - a) * t
    return out


def combine(steps: list, layers: dict) -> np.ndarray:
    total = None
    for step in steps:
        value = layers[step["layer"]]
        op = step.get("op", "set")
        weight = step.get("weight", 1.0)
        if "mask" in step:
            weight = weight * np.clip(layers[step["mask"]], 0.0, 1.0)
        if op == "set":
            total = value * step.get("weight", 1.0)
        elif op == "add":
            total = total + value * weight
        elif op == "subtract":
            total = total - value * weight
        else:
            target = {"multiply": lambda: total * value, "max": lambda: np.maximum(total, value),
                      "min": lambda: np.minimum(total, value), "mix": lambda: value}[op]()
            total = total + (target - total) * weight
    return total


def build(preset: dict, size: int, seed: int | None = None) -> dict:
    """Evaluate a validated preset. Returns float maps; base colour is sRGB encoded."""
    seed = preset.get("seed", 0) if seed is None else seed
    u, v = noise.grid(size)
    layers = {layer["name"]: evaluate_layer(layer, u, v, seed) for layer in preset["layers"]}
    raw = combine(preset["height"], layers)
    height = np.clip(raw, 0.0, 1.0)
    tile, amplitude = float(preset["tile_size_m"]), float(preset["height_amplitude_m"])
    radius = preset.get("ao_radius_m", tile * 0.05)
    ao = maps.height_to_ao(height, tile, amplitude, radius, directions=12)
    # Relief against its surroundings at 1/256 of the tile, measured in units of half that
    # width. Dividing by sigma undoes curvature()'s texel units, so masks keep their
    # strength at every resolution.
    sigma = size / 256.0
    detail = maps.curvature(height, tile, amplitude, sigma=sigma) * 2.0 / sigma
    layers.update(height=height, ao=ao, cavity=np.clip(-detail, 0.0, 1.0), ridge=np.clip(detail, 0.0, 1.0))

    colour = preset["basecolor"]
    source = layers[colour.get("source", "height")]
    positions = [stop[0] for stop in colour["ramp"]]
    stops = png_io.srgb_decode(np.array([_colour(stop[1], "ramp") for stop in colour["ramp"]]))
    base = np.stack([np.interp(source, positions, stops[:, c]) for c in range(3)], axis=2)
    for over in colour.get("overlays", []):
        weight = (np.clip(layers[over["mask"]], 0.0, 1.0) * over.get("opacity", 1.0))[..., None]
        base = base + (png_io.srgb_decode(_colour(over["colour"], "overlay")) - base) * weight

    def scalar(spec):
        out = np.full((size, size), float(spec.get("value", 0.0)))
        for add in spec.get("add", []):
            out = out + layers[add["layer"]] * add.get("amount", 1.0)
        return np.clip(out, 0.0, 1.0)

    return {
        "basecolor": png_io.srgb_encode(base),
        "height": height,
        "normal": maps.height_to_normal(height, tile, amplitude),
        "roughness": scalar(preset["roughness"]),
        "metallic": scalar(preset.get("metallic", {"value": 0.0})),
        "ao": ao,
        "clipped_share": float(np.mean((raw < 0.0) | (raw > 1.0))),
    }


def measure(built: dict, normal_bits: int) -> dict:
    """The numbers references/quality-control.md sets limits for."""
    normal = maps.encode_normal(built["normal"], normal_bits)
    metallic = built["metallic"]
    return {
        "height_range": [round(float(built["height"].min()), 3), round(float(built["height"].max()), 3)],
        "ao_mean": round(float(built["ao"].mean()), 3),
        "roughness_range": [round(float(built["roughness"].min()), 3), round(float(built["roughness"].max()), 3)],
        "metallic_between_share": round(float(np.mean((metallic > 0.05) & (metallic < 0.95))), 4),
        "normal_levels": int(max(np.ptp(normal[..., 0]), np.ptp(normal[..., 1]))) + 1,
    }


def export(preset: dict, built: dict, out: Path, normal_convention: str = "gl", normal_bits: int = 8) -> dict:
    """Write the maps and manifest.json; return the manifest."""
    out.mkdir(parents=True, exist_ok=True)
    name = preset["name"]
    seed = preset.get("seed", 0)
    files = {}

    def write(role, array, space, **extra):
        path = out / f"{name}_{role}.png"
        png_io.write_png(path, array, srgb=space == "sRGB")
        files[role] = {"file": path.name, "bits": 8 * array.dtype.itemsize, "colour_space": space,
                       "sha256": hashlib.sha256(path.read_bytes()).hexdigest(), **extra}

    write("basecolor", png_io.quantise(built["basecolor"], 8, dither_seed=seed), "sRGB")
    write("height", png_io.quantise(built["height"], 16), "linear")
    conventions = ["gl", "dx"] if normal_convention == "both" else [normal_convention]
    for convention in conventions:
        role = "normal" if convention == "gl" else "normal_dx"
        write(role, maps.encode_normal(built["normal"], normal_bits, convention), "linear",
              convention="OpenGL (+Y up)" if convention == "gl" else "DirectX (+Y down)")
    for role in ("roughness", "metallic", "ao"):
        write(role, png_io.quantise(built[role], 8), "linear")
    orm = np.stack([built["ao"], built["roughness"], built["metallic"]], axis=2)
    write("orm", png_io.quantise(orm, 8), "linear", channels="R=occlusion G=roughness B=metallic")
    size = built["height"].shape[0]
    manifest = {
        "name": name, "seed": seed, "size": size,
        "tile_size_m": preset["tile_size_m"], "height_amplitude_m": preset["height_amplitude_m"],
        "texels_per_metre": size / preset["tile_size_m"],
        "height_clipped_share": built["clipped_share"], "measured": measure(built, normal_bits), "maps": files,
    }
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8", newline="\n")
    return manifest


def seam_failures(out: Path, manifest: dict) -> list[str]:
    failed = []
    for role, info in manifest["maps"].items():
        report = seam_test.seam_report(png_io.read_float(out / info["file"]))
        if not report["passed"]:
            failed.append(f"{role}: x {report['x']['verdict']}, y {report['y']['verdict']}")
    return failed


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("preset", type=Path)
    parser.add_argument("--size", type=int, default=1024)
    parser.add_argument("--seed", type=int, help="override the preset's seed")
    parser.add_argument("--out", type=Path, help="output folder")
    parser.add_argument("--normal", choices=["gl", "dx", "both"], default="gl")
    parser.add_argument("--normal-bits", type=int, choices=[8, 16], default=8)
    parser.add_argument("--check", action="store_true", help="validate the preset and stop")
    args = parser.parse_args(argv)
    try:
        preset = json.loads(args.preset.read_text(encoding="utf-8"))
        for warning in validate_preset(preset):
            print(f"warning: {warning}", file=sys.stderr)
        if args.check:
            print(f"{args.preset.name}: ok")
            return 0
        if args.out is None:
            raise PresetError("--out is required unless --check is given")
        if not 16 <= args.size <= 8192:
            raise PresetError("--size must be between 16 and 8192")
        for layer in preset["layers"]:
            if layer["noise"] != "constant":
                cells = max(_cells(layer["cells"], layer["name"]))
                if layer["noise"] in FRACTALS:
                    cells *= layer.get("lacunarity", 2) ** (layer.get("octaves", 5) - 1)
                if args.size / cells < 2:
                    print(f"warning: layer {layer['name']!r} has {args.size / cells:.1f} texels per cell "
                          "at this size and will alias", file=sys.stderr)
        if args.seed is not None:
            preset["seed"] = args.seed
        manifest = export(preset, build(preset, args.size), args.out, args.normal, args.normal_bits)
    except (OSError, ValueError, KeyError, TypeError) as problem:
        print(f"error: {problem}", file=sys.stderr)
        return 2
    if manifest["height_clipped_share"] > 0.001:
        print(f"warning: height clipped on {manifest['height_clipped_share']:.1%} of texels", file=sys.stderr)
    levels = manifest["measured"]["normal_levels"]
    if args.normal_bits == 8 and 1 < levels < NORMAL_LEVELS_MIN:
        print(f"warning: the relief spans only {levels} 8-bit normal levels and will band; "
              "use --normal-bits 16", file=sys.stderr)
    failed = seam_failures(args.out, manifest)
    for line in failed:
        print(f"SEAM  {line}", file=sys.stderr)
    print(f"{args.out}: {len(manifest['maps'])} maps at {args.size}px, "
          f"{manifest['texels_per_metre']:.0f} texels/m, seam test {'FAILED' if failed else 'passed'}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
