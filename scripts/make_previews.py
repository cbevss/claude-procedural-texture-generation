#!/usr/bin/env python3
"""Regenerate the preview sheets in assets/previews from this repository's own code.

    python make_previews.py --out ../assets/previews

Writes noise-gallery.png, texture-sets.jpg and seam-test.png, plus blender-crosscheck.jpg
when --verify points at a verify bake. Needs NumPy and Pillow.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import make_texture_set  # noqa: E402
import noise  # noqa: E402
import png_io  # noqa: E402
import seam_test  # noqa: E402


def _pil():
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError:
        sys.exit("error: make_previews.py needs Pillow (python -m pip install pillow)")
    return Image, ImageDraw, ImageFont


def _cell(array, size):
    Image, _, _ = _pil()
    a = np.clip(array, 0, 1)
    if a.ndim == 2:
        a = np.repeat(a[..., None], 3, axis=2)
    return Image.fromarray((a * 255 + 0.5).astype(np.uint8)).resize((size, size), Image.LANCZOS)


def sheet(rows, cell, path, row_labels=None):
    """rows: list of lists of (label, float image)."""
    Image, ImageDraw, ImageFont = _pil()
    pad, head, side = 6, 18, 120 if row_labels else 0
    columns = max(len(row) for row in rows)
    out = Image.new("RGB", (side + columns * (cell + pad) + pad, len(rows) * (cell + head + pad) + pad), (18, 20, 26))
    draw = ImageDraw.Draw(out)
    font = ImageFont.load_default(size=13)
    for r, row in enumerate(rows):
        y = pad + r * (cell + head + pad)
        if row_labels:
            draw.text((pad, y + head + cell // 2), row_labels[r], fill=(230, 232, 238), font=font)
        for c, (label, image) in enumerate(row):
            x = side + pad + c * (cell + pad)
            draw.text((x, y), label, fill=(230, 232, 238), font=font)
            out.paste(_cell(image, cell), (x, y + head))
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.suffix == ".jpg":
        out.save(path, quality=88, optimize=True)
    else:
        out.save(path, optimize=True)
    print(f"{path.name}: {out.width}x{out.height}")


def noise_gallery(out: Path):
    n = 224

    def r(kind, **kw):
        args = dict(size=n, cells=6, seed=3, octaves=5, basis="perlin", feature="f1", warp=0.0)
        args.update(kw)
        return noise.render(**{"kind": kind, **args})

    rows = [
        [("value, 6 cells", r("value")), ("perlin", r("perlin")), ("simplex (tiling)", r("simplex")),
         ("perlin on 4D torus", r("torus"))],
        [("fBm, 5 octaves", (r("fbm") - 0.5) * 1.6 + 0.5), ("billow", r("billow") * 3), ("ridged", r("ridged")),
         ("warped fBm", (r("fbm", warp=0.15) - 0.5) * 1.6 + 0.5)],
        [("Worley F1", r("worley")), ("Worley F2 - F1", r("worley", feature="f2-f1")),
         ("Worley edge distance", r("worley", feature="edge") * 2), ("Worley cell id", r("worley", feature="id"))],
    ]
    sheet(rows, n, out / "noise-gallery.png")


def texture_sets(out: Path, presets: Path):
    rows, labels = [], []
    for name in ("cracked-mud", "hammered-copper", "cast-concrete", "brushed-steel", "terrazzo"):
        preset = json.loads((presets / f"{name}.json").read_text(encoding="utf-8"))
        built = make_texture_set.build(preset, 384)
        rows.append([("base colour", built["basecolor"]), ("height", built["height"]),
                     ("normal (GL)", built["normal"] * 0.5 + 0.5), ("roughness", built["roughness"]),
                     ("ambient occlusion", built["ao"])])
        labels.append(name)
    sheet(rows, 160, out / "texture-sets.jpg", labels)


def seam_demo(out: Path):
    n = 192
    u, v = noise.grid(n)
    tiling = noise.fractal(u, v, 3, 5, seed=4)
    cropped = noise.fractal(u * 0.83, v * 0.83, 3, 5, seed=4)
    half = tiling[: n // 2, : n // 2]
    mirrored = np.block([[half, half[:, ::-1]], [half[::-1], half[::-1, ::-1]]])
    rows = []
    for label, image in (("periodic noise", tiling), ("non-periodic crop", cropped), ("mirrored quarter", mirrored)):
        image = np.clip(image * 0.9 + 0.5, 0, 1)
        report = seam_test.seam_report(image)
        verdict = f"x {report['x']['verdict']}, y {report['y']['verdict']}"
        rows.append((f"{label}: {verdict}", seam_test.tiled_preview(image)))
    sheet([rows], 320, out / "seam-test.png")


def crosscheck(out: Path, folder: Path):
    """Side by side: what Cycles baked from real geometry and what maps.py derived from the height image."""

    def load(name):
        return png_io.read_float(folder / name)

    ao_low = min(load("ao_blender.png").min(), load("ao_maps_py.png").min())

    def stretch(a):                       # same stretch on both AO images so the eye can compare
        return (a - ao_low) / (1 - ao_low)

    rows = [[("height (input)", load("height.png")), ("normal: Cycles bake", load("normal_blender.png")),
             ("normal: maps.py", load("normal_maps_py.png")),
             ("AO: Cycles bake", stretch(load("ao_blender.png"))),
             ("AO: maps.py", stretch(load("ao_maps_py.png")))]]
    sheet(rows, 186, out / "blender-crosscheck.jpg")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--out", type=Path, default=HERE.parent / "assets" / "previews")
    parser.add_argument("--presets", type=Path, default=HERE.parent / "templates" / "presets")
    parser.add_argument("--verify", type=Path, help="output folder of blender_bake.py --mode verify")
    args = parser.parse_args(argv)
    if args.verify:
        crosscheck(args.out, args.verify)
    noise_gallery(args.out)
    texture_sets(args.out, args.presets)
    seam_demo(args.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
