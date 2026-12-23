"""Age a baked leather set: worn crests, dirt in the creases, and roughness-aware mips.

    python worn_leather.py --set path/to/leather --out out/

The input folder is the output of scripts/blender_bake.py. The result is a new set
(same manifest layout) plus roughness and normal mips computed with the Toksvig factor,
so the grain does not turn glossy when the object is small in frame.
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import maps  # noqa: E402
import noise  # noqa: E402
import png_io  # noqa: E402
import seam_test  # noqa: E402


def age(base_srgb, height, roughness, tile_size, amplitude, wear=0.6, seed=0):
    """Return (base colour sRGB, roughness, wear mask). All inputs are floats in 0..1."""
    size = height.shape[0]
    u, v = noise.grid(size)
    crest = maps.curvature(height, tile_size, amplitude, sigma=size / 96)
    crest = np.clip(crest / max(np.percentile(crest, 98), 1e-9), 0, 1)     # relative to this surface
    crease = maps.curvature(height, tile_size, amplitude, sigma=size / 192)
    crease = np.clip(-crease / max(np.percentile(-crease, 98), 1e-9), 0, 1)
    # wear happens in patches, not evenly on every crest
    patches = np.clip((noise.fractal(u, v, 2, 5, seed=seed) + 0.05) * 3.0, 0, 1)
    worn = wear * crest * patches
    base = png_io.srgb_decode(base_srgb)
    faded = np.clip(base * 2.4 + 0.02, 0, 1)
    dirt = base * 0.45
    base = base + (faded - base) * worn[..., None]
    base = base + (dirt - base) * (0.8 * crease)[..., None]
    rough = np.clip(roughness - 0.18 * worn + 0.15 * crease, 0.05, 1)       # rubbing polishes
    return png_io.srgb_encode(base), rough, worn


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--set", dest="source", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--wear", type=float, default=0.6)
    parser.add_argument("--mips", type=int, default=3)
    args = parser.parse_args(argv)
    try:
        manifest = json.loads((args.source / "manifest.json").read_text(encoding="utf-8"))
        load = {role: png_io.read_float(args.source / info["file"]) for role, info in manifest["maps"].items()}
    except (OSError, ValueError, KeyError) as problem:
        print(f"error: {problem}", file=sys.stderr)
        return 2
    base, rough, worn = age(load["basecolor"], load["height"], load["roughness"],
                            manifest["tile_size_m"], manifest["height_amplitude_m"], args.wear)
    args.out.mkdir(parents=True, exist_ok=True)
    outputs = {"basecolor": (png_io.quantise(base, 8, dither_seed=1), "sRGB"),
               "roughness": (png_io.quantise(rough, 8), "linear"),
               "normal": (png_io.quantise(load["normal"], 8), "linear"),
               "metallic": (png_io.quantise(load["metallic"], 8), "linear"),
               "height": (png_io.quantise(load["height"], 16), "linear")}
    result = dict(manifest, source="worn_leather.py", maps={})
    passed = True
    for role, (array, space) in outputs.items():
        path = args.out / f"worn_{role}.png"
        png_io.write_png(path, array, srgb=space == "sRGB")
        result["maps"][role] = {"file": path.name, "bits": 8 * array.dtype.itemsize, "colour_space": space}
        passed = passed and seam_test.seam_report(png_io.read_float(path))["passed"]
    png_io.write_png(args.out / "worn_mask.png", png_io.quantise(worn, 8))
    (args.out / "manifest.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n")

    normal, current = maps.decode_normal(load["normal"]), rough
    for level in range(1, args.mips + 1):
        plain = 0.25 * (current[0::2, 0::2] + current[1::2, 0::2] + current[0::2, 1::2] + current[1::2, 1::2])
        normal, current = maps.toksvig_roughness(normal, current)
        png_io.write_png(args.out / f"worn_normal_mip{level}.png", maps.encode_normal(normal))
        png_io.write_png(args.out / f"worn_roughness_mip{level}.png", png_io.quantise(current, 8))
        print(f"mip {level}: mean roughness {current.mean():.3f} (plain average would be {plain.mean():.3f})")
    print(f"{args.out}: worn texels {np.mean(worn > 0.2):.1%}, seam test {'passed' if passed else 'FAILED'}")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
