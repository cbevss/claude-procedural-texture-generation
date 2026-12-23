"""Tileable veined marble: periodic noise bends periodic stripes.

    python marble.py --size 512 --out out/marble.png
"""
import argparse
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import noise  # noqa: E402
import png_io  # noqa: E402
import seam_test  # noqa: E402


def marble(size: int, veins=(2, 1), seed: int = 0) -> np.ndarray:
    """sRGB image (H, W, 3) in 0..1. veins must be whole numbers or the stripes break at the edge."""
    u, v = noise.grid(size)
    wu, wv = noise.warp_uv(u, v, 0.09, cells=3, octaves=5, seed=seed)
    turbulence = noise.fractal(wu, wv, 4, 6, seed=seed + 1, mode="turbulence")
    phase = veins[0] * wu + veins[1] * wv + 1.6 * turbulence
    vein = (1.0 - np.abs(np.sin(np.pi * phase))) ** 6                    # thin dark lines
    cloud = noise.fractal(wu, wv, 3, 5, seed=seed + 2) * 0.5 + 0.5
    stone = png_io.srgb_decode(np.array([226, 222, 214]) / 255)
    shade = png_io.srgb_decode(np.array([188, 186, 182]) / 255)
    ink = png_io.srgb_decode(np.array([72, 74, 80]) / 255)
    base = stone + (shade - stone) * np.clip((cloud - 0.35) * 2.0, 0, 1)[..., None]
    return png_io.srgb_encode(base + (ink - base) * np.clip(vein, 0, 1)[..., None])


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--size", type=int, default=512)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    image = marble(args.size, seed=args.seed)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    png_io.write_png(args.out, png_io.quantise(image, 8, dither_seed=args.seed), srgb=True)
    report = seam_test.seam_report(png_io.read_float(args.out))
    print(f"{args.out}: seam x {report['x']['verdict']}, y {report['y']['verdict']}")
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
