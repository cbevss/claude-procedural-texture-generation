"""A tileable riveted-panel height map built from shapes, then converted with maps.py.

    python panel_height.py --size 1024 --out out/
    python ../../scripts/maps.py all out/panel_height.png --tile-size 0.6 --amplitude 0.006 --out out/

Shapes are signed distances in metres, so bevel widths stay the same at any resolution.
"""
import argparse
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import noise  # noqa: E402
import png_io  # noqa: E402

TILE = 0.6  # metres


def wrapped(a, centre=0.0, period=1.0):
    """Signed offset from `centre` to the nearest repeat: the key to tileable shapes."""
    return (a - centre + period / 2) % period - period / 2


def panel_height(size: int, seed: int = 0) -> np.ndarray:
    u, v = noise.grid(size)
    # two courses of plates, the lower course offset by half a plate (a running bond)
    row = np.floor(v * 2)
    du = wrapped(u + 0.25 * row, 0.0, 0.5) * TILE       # to the nearest vertical joint
    dv = wrapped(v, 0.0, 0.5) * TILE                    # to the nearest horizontal joint
    edge = np.minimum(np.abs(du), np.abs(dv))           # metres from a joint
    gap, bevel = 0.0012, 0.004
    plate = np.clip((edge - gap) / bevel, 0, 1)
    plate = plate * plate * (3 - 2 * plate)
    height = 0.15 + 0.55 * plate
    # domed rivets 24 mm inside each joint, every 75 mm
    inset, pitch, radius = 0.024, TILE / 8, 0.008
    along_v = np.hypot(np.abs(du) - inset, wrapped(v * TILE, pitch / 2, pitch))
    along_h = np.hypot(wrapped((u + 0.25 * row) * TILE, pitch / 2, pitch), np.abs(dv) - inset)
    along_v = np.where(np.abs(dv) > 0.05, along_v, 1.0)   # keep the two runs from colliding at corners
    d = np.minimum(along_v, along_h)
    height += 0.3 * np.sqrt(np.clip(1 - (d / radius) ** 2, 0, 1))
    height += 0.05 * noise.fractal(u, v, 3, 5, seed=seed)     # slight oil-canning of the sheet
    height += 0.006 * noise.fractal(u, v, 96, 2, seed=seed + 1, basis="value")
    return np.clip(height, 0, 1)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--size", type=int, default=1024)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    args.out.mkdir(parents=True, exist_ok=True)
    target = args.out / "panel_height.png"
    png_io.write_png(target, png_io.quantise(panel_height(args.size, args.seed), 16))
    print(target)
    return 0


if __name__ == "__main__":
    sys.exit(main())
