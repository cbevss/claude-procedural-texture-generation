#!/usr/bin/env python3
"""Test whether textures tile without a visible seam.

A tileable texture does NOT have equal first and last columns. The step from the
last column to the first is just another one-texel step, so it has to look like
the steps inside the image. This compares the two wrap boundaries of each file
with every interior boundary.

    python seam_test.py basecolor.png normal.png height.png [--json]
    python seam_test.py mud/                               every PNG in a folder
    python seam_test.py --preview tiled.png albedo.png     also write a 2x2 repeat

Exit code 0: all pass. 1: at least one fails. 2: a file could not be read.

Verdicts per axis (x: left/right edges, y: top/bottom edges):
  pass       the wrap step is within the range of interior steps
  seam       the wrap step is larger than the image's own steps
  duplicate  the two edges are identical, more so than any interior pair: a row or
             column is repeated (endpoint included when sampling, or mirroring)
  kink       values meet but the slope jumps, which shows in normal maps
"""
from __future__ import annotations

import argparse
import json
import sys
import zlib
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import png_io  # noqa: E402

DEFAULTS = {
    "max_ratio": 1.25,      # mean wrap step / the largest mean step of any interior boundary
    "peak_ratio": 1.25,     # wrap boundary's 95th percentile step / the worst interior boundary's
    "min_step": 2.0 / 255,  # wrap differences below this are invisible in 8-bit and always pass
}


def _axis(image: np.ndarray, axis: int, thresholds: dict) -> dict:
    a = np.moveaxis(image, axis, 0)                       # boundaries now lie along axis 0
    interior = np.abs(np.diff(a, axis=0))
    wrap = np.abs(a[0] - a[-1])
    profile = interior.reshape(len(interior), -1).mean(axis=1)
    wrap_mean = float(wrap.mean())
    worst = float(profile.max())     # a tile edge may legitimately fall on the strongest feature
    median = float(np.median(profile))
    # Catches a seam that affects only part of the edge and barely moves the mean.
    peaks = np.percentile(interior.reshape(len(interior), -1), 95, axis=1)
    wrap_peak = float(np.percentile(wrap, 95))
    peak_ratio = wrap_peak / max(float(peaks.max()), 1e-12)
    same = 0.5 / 65535                                    # identical even at 16 bits
    wrap_equal = float(np.mean(wrap <= same))
    most_equal = float(np.sort(np.mean(interior.reshape(len(interior), -1) <= same, axis=1))[-2])
    slope = np.abs(np.diff(a, n=2, axis=0)).reshape(len(a) - 2, -1).mean(axis=1)
    wrap_slope = float(max(np.abs(a[1] - 2 * a[0] + a[-1]).mean(), np.abs(a[0] - 2 * a[-1] + a[-2]).mean()))
    slope_p99 = float(np.percentile(slope, 99))

    verdict = "pass"
    ratio = wrap_mean / max(worst, 1e-12)
    if (wrap_mean > thresholds["min_step"] and ratio > thresholds["max_ratio"]) or \
            (wrap_peak > thresholds["min_step"] and peak_ratio > thresholds["peak_ratio"]):
        verdict = "seam"
    elif wrap_equal > 0.98 and wrap_equal > most_equal + 0.002:
        verdict = "duplicate"
    elif wrap_slope > thresholds["min_step"] and wrap_slope > 2.0 * max(slope_p99, 1e-12):
        verdict = "kink"
    return {"verdict": verdict, "wrap_step": wrap_mean, "interior_max": worst, "interior_median": median,
            "ratio": ratio, "peak_ratio": peak_ratio, "wrap_second_difference": wrap_slope,
            "interior_second_difference_p99": slope_p99}


def seam_report(image, thresholds: dict | None = None) -> dict:
    """image: (H, W) or (H, W, C) floats in 0..1. Returns {x, y, passed}."""
    a = np.asarray(image, float)
    if a.ndim == 2:
        a = a[:, :, None]
    if a.shape[0] < 8 or a.shape[1] < 8:
        raise ValueError("image must be at least 8x8")
    limits = {**DEFAULTS, **(thresholds or {})}
    result = {"x": _axis(a, 1, limits), "y": _axis(a, 0, limits)}
    result["passed"] = result["x"]["verdict"] == "pass" and result["y"]["verdict"] == "pass"
    return result


def tiled_preview(image: np.ndarray, repeats: int = 2) -> np.ndarray:
    """The image repeated repeats x repeats, for judging seams and repetition by eye."""
    reps = (repeats, repeats) + (1,) * (image.ndim - 2)
    return np.tile(image, reps)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("files", nargs="+", type=Path, help="8 or 16 bit PNG files, folders or wildcards")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--max-ratio", type=float, default=DEFAULTS["max_ratio"])
    parser.add_argument("--peak-ratio", type=float, default=DEFAULTS["peak_ratio"])
    parser.add_argument("--preview", type=Path, help="write a 2x2 repeat of the base colour, or of the first file if none is listed")
    args = parser.parse_args(argv)
    limits = {"max_ratio": args.max_ratio, "peak_ratio": args.peak_ratio}
    reports, status = {}, 0
    files = png_io.expand_paths(args.files)
    # The first file in a sorted folder is the AO map, which is often plain white.
    shown = next((path for path in files if "basecolor" in path.name), files[0])
    for path in files:
        try:
            array, info = png_io.read_png(path)
            report = seam_report(array / float((1 << info["bits"]) - 1), limits)
            if path == shown and args.preview:
                png_io.write_png(args.preview, tiled_preview(array))
        except (OSError, ValueError, zlib.error) as problem:
            print(f"error: {problem}", file=sys.stderr)
            return 2
        reports[path.as_posix()] = report
        status = status or (0 if report["passed"] else 1)
    if args.json:
        print(json.dumps(reports, indent=2))
    else:
        for name, report in reports.items():
            x, y = report["x"], report["y"]
            print(f"{'PASS' if report['passed'] else 'FAIL'}  {name}: "
                  f"x {x['verdict']} (ratio {x['ratio']:.2f}), y {y['verdict']} (ratio {y['ratio']:.2f})")
    return status


if __name__ == "__main__":
    sys.exit(main())
