#!/usr/bin/env python3
"""Derive normal, ambient-occlusion, curvature and mip roughness maps from a height map.

Height is a 2D float array in 0..1 whose first row is the TOP of the image. Real
units come from two numbers: tile_size (metres across the image) and amplitude
(metres between height 0 and height 1). Both matter: the same grey image is a
scratch or a cliff depending on them.

    python maps.py normal height.png --tile-size 2 --amplitude 0.02 --out normal_gl.png
    python maps.py ao height.png --tile-size 2 --amplitude 0.02 --radius 0.1 --out ao.png
    python maps.py all height.png --tile-size 2 --amplitude 0.02 --out maps/
"""
from __future__ import annotations

import argparse
import sys
import zlib
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import png_io  # noqa: E402

FILTERS = {  # smoothing weights applied across the derivative direction
    "central": (0.0, 1.0, 0.0),
    "sobel": (1.0, 2.0, 1.0),
    "scharr": (3.0, 10.0, 3.0),
}


def _shift(a, row: int, col: int, wrap: bool):
    """The array sampled at (i + row, j + col), wrapping or clamping at the borders."""
    if wrap:
        return np.roll(a, (-row, -col), axis=(0, 1))
    h, w = a.shape[:2]
    r = np.clip(np.arange(h) + row, 0, h - 1)
    c = np.clip(np.arange(w) + col, 0, w - 1)
    return a[r][:, c]


def gradient(height, method: str = "sobel", wrap: bool = True):
    """Height change per texel towards +column (right) and +row (down)."""
    if method not in FILTERS:
        raise ValueError(f"unknown filter {method!r}; choose from {sorted(FILTERS)}")
    side, mid, _ = FILTERS[method]
    norm = 2.0 * (2.0 * side + mid)
    h = np.asarray(height, float)
    d_col = sum(weight * (_shift(h, k, 1, wrap) - _shift(h, k, -1, wrap))
                for k, weight in ((-1, side), (0, mid), (1, side)) if weight) / norm
    d_row = sum(weight * (_shift(h, 1, k, wrap) - _shift(h, -1, k, wrap))
                for k, weight in ((-1, side), (0, mid), (1, side)) if weight) / norm
    return d_col, d_row


def height_to_normal(height, tile_size: float, amplitude: float, method: str = "sobel",
                     wrap: bool = True, tile_size_y: float | None = None) -> np.ndarray:
    """Unit tangent-space normals (H, W, 3) with +X right, +Y UP the image, +Z out.

    +Y up is the OpenGL convention (glTF, Blender, Unity, Three.js, Godot).
    """
    h = np.asarray(height, float)
    rows, cols = h.shape
    tile_y = tile_size_y if tile_size_y is not None else tile_size * rows / cols
    d_col, d_row = gradient(h, method, wrap)
    slope_x = d_col * amplitude / (tile_size / cols)
    slope_up = -d_row * amplitude / (tile_y / rows)     # rows grow downwards, +Y points up
    n = np.stack([-slope_x, -slope_up, np.ones_like(h)], axis=2)
    return n / np.linalg.norm(n, axis=2, keepdims=True)


def encode_normal(normal, bits: int = 8, convention: str = "gl") -> np.ndarray:
    """Pack -1..1 vectors into unsigned integers. convention "dx" inverts the green channel."""
    if convention not in ("gl", "dx"):
        raise ValueError("convention must be 'gl' or 'dx'")
    n = np.array(normal, dtype=float)
    if convention == "dx":
        n[..., 1] = -n[..., 1]
    return png_io.quantise(n * 0.5 + 0.5, bits)


def decode_normal(image, bits: int | None = None, convention: str = "gl") -> np.ndarray:
    """Integer or 0..1 RGB back to unit vectors in the OpenGL convention."""
    a = np.asarray(image)
    if np.issubdtype(a.dtype, np.integer):
        a = a / float((1 << (bits or 8 * a.dtype.itemsize)) - 1)
    n = a[..., :3] * 2.0 - 1.0
    if convention == "dx":
        n[..., 1] = -n[..., 1]
    return n / np.linalg.norm(n, axis=-1, keepdims=True)


def _offset_sample(h, dr: float, dc: float, wrap: bool):
    """h sampled bilinearly at (row + dr, col + dc) for every texel at once."""
    rows, cols = h.shape
    r0, c0 = int(np.floor(dr)), int(np.floor(dc))
    fr, fc = dr - r0, dc - c0

    def index(start, size):
        i = np.arange(size) + start
        return i % size if wrap else np.clip(i, 0, size - 1)

    top, bottom = h.take(index(r0, rows), axis=0), h.take(index(r0 + 1, rows), axis=0)
    left, right = index(c0, cols), index(c0 + 1, cols)
    a = top.take(left, axis=1) * (1 - fc) + top.take(right, axis=1) * fc
    b = bottom.take(left, axis=1) * (1 - fc) + bottom.take(right, axis=1) * fc
    return a * (1 - fr) + b * fr


def march_distances(radius_texels: float, growth: float = 1.06) -> list[float]:
    """Sample distances for the horizon march: every texel nearby, geometric further out."""
    out, d = [], 1.0
    while d < radius_texels:
        out.append(d)
        d = max(d + 1.0, d * growth)
    out.append(float(radius_texels))
    return out


def height_to_ao(height, tile_size: float, amplitude: float, radius: float | None = None,
                 directions: int = 16, wrap: bool = True) -> np.ndarray:
    """Ambient occlusion by horizon search, 1 = open, 0 = fully occluded.

    For directions/2 vertical slices, find the highest elevation of the surrounding
    height field within `radius` metres on both sides, then integrate the
    cosine-weighted visible arc about the local normal (the inner integral of
    Jimenez et al., "ground-truth ambient occlusion"). A tilted flat surface gives 1;
    the floor of a cylindrical pit of radius R and depth D gives R^2 / (R^2 + D^2).
    """
    h = np.asarray(height, float)
    cols = h.shape[1]
    texel = tile_size / cols
    radius = tile_size * 0.1 if radius is None else radius
    if radius <= 0 or directions < 4:
        raise ValueError("radius must be positive and directions at least 4")
    z = (h * amplitude / texel).astype(np.float32)        # height in texel units
    d_col, d_row = gradient(z, "central", wrap)
    nz = 1.0 / np.sqrt(d_col * d_col + d_row * d_row + 1.0)
    steps = march_distances(max(radius / texel, 1.0))
    slices = max(2, directions // 2)

    def horizon(dr, dc):
        best = np.full(h.shape, -np.inf, np.float32)      # largest rise over run seen so far
        for d in steps:
            rise = (_offset_sample(z, d * dr, d * dc, wrap) - z) / np.float32(d)
            np.maximum(best, rise, out=best)
        return 0.5 * np.pi - np.arctan(best)              # horizon angle measured from the zenith

    total = np.zeros(h.shape)
    for k in range(slices):
        angle = np.pi * (k + 0.5) / slices
        dr, dc = float(np.sin(angle)), float(np.cos(angle))
        along = -(d_col * dc + d_row * dr) * nz           # normal component along the slice
        length = np.hypot(along, nz)
        gamma = np.arctan2(along, nz)
        ahead = np.minimum(horizon(dr, dc), gamma + 0.5 * np.pi)
        behind = np.maximum(-horizon(-dr, -dc), gamma - 0.5 * np.pi)
        arc = sum(0.25 * (-np.cos(2 * t - gamma) + np.cos(gamma) + 2 * t * np.sin(gamma)) for t in (ahead, behind))
        total += length * arc
    return np.clip(total / slices, 0.0, 1.0)


def blur(a, sigma: float, wrap: bool = True) -> np.ndarray:
    """Separable Gaussian blur that wraps, so blurred tiles stay seamless."""
    out = np.asarray(a, float)
    if sigma <= 0:
        return out.copy()
    r = max(1, int(3 * sigma + 0.5))
    kernel = np.exp(-0.5 * (np.arange(-r, r + 1) / sigma) ** 2)
    kernel /= kernel.sum()
    for axis in (0, 1):
        pad = [(r, r) if i == axis else (0, 0) for i in range(out.ndim)]
        padded = np.pad(out, pad, mode="wrap" if wrap else "edge")
        size = out.shape[axis]
        out = sum(w * np.take(padded, np.arange(i, i + size), axis=axis) for i, w in enumerate(kernel))
    return out


def curvature(height, tile_size: float, amplitude: float, sigma: float = 2.0, wrap: bool = True) -> np.ndarray:
    """Height minus its blur, in units of the texel size: positive on ridges, negative in creases.

    A mask for edge wear (positive) and dirt (negative), not a geometric curvature.
    """
    h = np.asarray(height, float)
    return (h - blur(h, sigma, wrap)) * amplitude / (tile_size / h.shape[1])


def toksvig_roughness(normal, roughness):
    """Halve a normal map and raise roughness by the detail the halving removed (Toksvig).

    Averages 2x2 blocks. The shortened average normal Na gives the factor
    ft = |Na| / (|Na| + s (1 - |Na|)) applied to the Blinn-Phong exponent
    s = 2/alpha^2 - 2, with alpha = roughness^2. Returns (normal, roughness) at half size.
    """
    n = np.asarray(normal, float)
    r = np.broadcast_to(np.asarray(roughness, float), n.shape[:2])
    rows, cols = n.shape[0] // 2 * 2, n.shape[1] // 2 * 2

    def half(a):
        return 0.25 * (a[0:rows:2, 0:cols:2] + a[1:rows:2, 0:cols:2] + a[0:rows:2, 1:cols:2] + a[1:rows:2, 1:cols:2])

    mean = half(n)
    length = np.clip(np.linalg.norm(mean, axis=2), 1e-6, 1.0)
    alpha = np.clip(half(r ** 2), 1e-3, 1.0)       # average alpha = roughness^2
    s = np.maximum(2.0 / alpha ** 2 - 2.0, 0.0)
    ft = length / (length + s * (1.0 - length))
    alpha_out = np.sqrt(2.0 / (ft * s + 2.0))
    return mean / length[..., None], np.clip(np.sqrt(alpha_out), 0.0, 1.0)


def load_height(path: Path) -> np.ndarray:
    """A height image as floats 0..1, first channel only."""
    if path.suffix.lower() == ".npy":
        data = np.load(path).astype(float)
    elif path.suffix.lower() == ".png":
        data = png_io.read_float(path)
    else:
        raise ValueError("height must be .png (8 or 16 bit) or .npy")
    if data.ndim == 3:
        data = data[..., 0]
    return data


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("what", choices=["normal", "ao", "all"])
    parser.add_argument("height", type=Path, help="16-bit PNG or .npy height map")
    parser.add_argument("--tile-size", type=float, required=True, help="metres across the image")
    parser.add_argument("--amplitude", type=float, required=True, help="metres from height 0 to height 1")
    parser.add_argument("--out", type=Path, required=True, help="output file, or folder for 'all'")
    parser.add_argument("--convention", choices=["gl", "dx"], default="gl", help="normal green: gl +Y up, dx +Y down")
    parser.add_argument("--filter", choices=sorted(FILTERS), default="sobel")
    parser.add_argument("--bits", type=int, choices=[8, 16], default=8, help="bit depth of the outputs")
    parser.add_argument("--radius", type=float, help="AO search radius in metres (default: tile/10)")
    parser.add_argument("--directions", type=int, default=16)
    parser.add_argument("--no-wrap", action="store_true", help="clamp at the borders (non-tiling input)")
    args = parser.parse_args(argv)
    try:
        if args.tile_size <= 0 or args.amplitude < 0:
            raise ValueError("--tile-size must be positive and --amplitude not negative")
        height = load_height(args.height)
        wrap = not args.no_wrap
        if args.height.suffix.lower() == ".png" and png_io.read_png(args.height)[1]["bits"] == 8:
            print("warning: 8-bit height steps will show as terraces in the normal map; "
                  "supply 16-bit height", file=sys.stderr)
        if args.what == "all":
            args.out.mkdir(parents=True, exist_ok=True)
            targets = {"normal": args.out / f"normal_{args.convention}.png", "ao": args.out / "ao.png"}
        else:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            targets = {args.what: args.out}
        if "normal" in targets:
            n = height_to_normal(height, args.tile_size, args.amplitude, args.filter, wrap)
            png_io.write_png(targets["normal"], encode_normal(n, args.bits, args.convention))
        if "ao" in targets:
            ao = height_to_ao(height, args.tile_size, args.amplitude, args.radius, args.directions, wrap=wrap)
            png_io.write_png(targets["ao"], png_io.quantise(ao, args.bits))
    except (OSError, ValueError, zlib.error) as problem:
        print(f"error: {problem}", file=sys.stderr)
        return 2
    for path in targets.values():
        print(path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
