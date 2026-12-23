#!/usr/bin/env python3
"""Tileable noise for texture work: value, Perlin, simplex, Worley, fractals and warping.

Two levels of API.

Low level: functions of lattice coordinates (x, y), one lattice cell per unit,
with an optional integer period in cells: value, perlin, simplex, worley, perlin4.

High level: functions of tile coordinates (u, v) in 0..1 plus `cells`, the number
of lattice cells across the tile: fractal, warp_uv, torus_perlin. Anything built
from them repeats exactly when u or v advances by 1.

Signed noises return roughly -1..1. All arrays broadcast. Output is deterministic
for a given seed. NumPy only.

    python noise.py perlin --cells 8 --size 512 --out perlin.png
    python noise.py fbm --basis simplex --cells 4 --octaves 6 --out fbm.png
    python noise.py worley --cells 8 --feature edge --out cracks.png
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np

_M32 = np.uint32


# ---------------------------------------------------------------- hashing

def hash_u32(ix, iy, seed: int = 0, iz=0, iw=0) -> np.ndarray:
    """Hash integer lattice coordinates to uint32 (multiply-xor, then the MurmurHash3 finaliser).

    No permutation table, so the lattice does not repeat every 256 cells.
    """
    def u32(value):
        return (np.asarray(value, dtype=np.int64) & 0xFFFFFFFF).astype(_M32)

    ix, iy, iz, iw = (np.atleast_1d(u32(v)) for v in (ix, iy, iz, iw))
    s = np.atleast_1d(u32(seed))
    h = (ix * _M32(0x8DA6B343)) ^ (iy * _M32(0xD8163841)) ^ (iz * _M32(0xCB1AB31F)) \
        ^ (iw * _M32(0x165667B1)) ^ (s * _M32(0x9E3779B9))
    h ^= h >> _M32(16)
    h = h * _M32(0x85EBCA6B)
    h ^= h >> _M32(13)
    h = h * _M32(0xC2B2AE35)
    h ^= h >> _M32(16)
    return h


def hash_float(ix, iy, seed: int = 0) -> np.ndarray:
    """Uniform value in [0, 1) per lattice point."""
    return hash_u32(ix, iy, seed) / 4294967296.0


def fade(t):
    """Perlin's quintic 6t^5 - 15t^4 + 10t^3: zero first and second derivative at 0 and 1."""
    return t * t * t * (t * (t * 6.0 - 15.0) + 10.0)


def _period(period):
    if period is None:
        return None
    px, py = (period, period) if np.isscalar(period) else period
    if int(px) != px or int(py) != py or px < 1 or py < 1:
        raise ValueError(f"period must be positive whole numbers of cells, got {period}")
    return int(px), int(py)


def _wrap(ix, iy, period):
    if period is None:
        return ix, iy
    return np.mod(ix, period[0]), np.mod(iy, period[1])


def _corners(x, y):
    x, y = np.broadcast_arrays(np.atleast_1d(np.asarray(x, float)), np.atleast_1d(np.asarray(y, float)))
    ix = np.floor(x).astype(np.int64)
    iy = np.floor(y).astype(np.int64)
    return ix, iy, x - ix, y - iy


# ---------------------------------------------------------------- basis noises

def value(x, y, period=None, seed: int = 0) -> np.ndarray:
    """Value noise: random values on lattice points, quintic interpolation. Range -1..1.

    The slope is zero along every lattice line (a property of value noise), so the
    lattice is offset by half a cell to keep tile edges off those flat lines.
    """
    period = _period(period)
    ix, iy, fx, fy = _corners(np.asarray(x, float) + 0.5, np.asarray(y, float) + 0.5)

    def corner(dx, dy):
        return hash_float(*_wrap(ix + dx, iy + dy, period), seed) * 2.0 - 1.0

    u, v = fade(fx), fade(fy)
    a = corner(0, 0) + u * (corner(1, 0) - corner(0, 0))
    b = corner(0, 1) + u * (corner(1, 1) - corner(0, 1))
    return a + v * (b - a)


# Sixteen unit gradients, offset by half a step so none lies on a grid axis.
_ANGLES = (np.arange(16) + 0.5) * (2.0 * np.pi / 16.0)
_GRAD = np.stack([np.cos(_ANGLES), np.sin(_ANGLES)], axis=1)


def _gradient(ix, iy, seed):
    index = hash_u32(ix, iy, seed) >> _M32(28)
    return _GRAD[index, 0], _GRAD[index, 1]


def perlin(x, y, period=None, seed: int = 0) -> np.ndarray:
    """2D gradient (Perlin) noise, quintic fade, unit gradients, scaled by sqrt(2) to fit -1..1."""
    period = _period(period)
    ix, iy, fx, fy = _corners(x, y)

    def corner(dx, dy):
        gx, gy = _gradient(*_wrap(ix + dx, iy + dy, period), seed)
        return gx * (fx - dx) + gy * (fy - dy)

    u, v = fade(fx), fade(fy)
    n00, n10, n01, n11 = corner(0, 0), corner(1, 0), corner(0, 1), corner(1, 1)
    a = n00 + u * (n10 - n00)
    b = n01 + u * (n11 - n01)
    return (a + v * (b - a)) * np.sqrt(2.0)


# Simplex noise on the staggered lattice used by Gustavson and McEwan for tiling
# 2D simplex noise: rows one unit apart, alternate rows offset by half a unit.
_SIMPLEX_R2 = 0.8  # squared kernel radius: the shortest vertex-to-opposite-edge distance


def _simplex_peak() -> float:
    """Largest possible |sum of kernels| over one lattice triangle with unit gradients."""
    best = 0.0
    corners = np.array([[0.0, 0.0], [1.0, 0.0], [0.5, 1.0]])
    n = 400
    a, b = np.meshgrid(np.linspace(0, 1, n), np.linspace(0, 1, n))
    keep = a + b <= 1.0
    points = corners[0] + a[keep][:, None] * (corners[1] - corners[0]) + b[keep][:, None] * (corners[2] - corners[0])
    total = np.zeros(len(points))
    for corner in corners:
        d2 = ((points - corner) ** 2).sum(axis=1)
        total += np.maximum(_SIMPLEX_R2 - d2, 0.0) ** 4 * np.sqrt(d2)
    best = float(total.max())
    return best


_SIMPLEX_SCALE = 1.0 / _simplex_peak()


def simplex(x, y, period=None, seed: int = 0) -> np.ndarray:
    """2D simplex noise that can tile. The y period must be even (rows alternate).

    Contributions come from the three corners of a triangle with falloff
    (0.8 - r^2)^4, which reaches zero before the opposite edge, so it is continuous.
    Range -1..1.
    """
    period = _period(period)
    if period is not None and period[1] % 2:
        raise ValueError(f"simplex noise needs an even y period, got {period[1]}")
    x, y = np.broadcast_arrays(np.atleast_1d(np.asarray(x, float)), np.atleast_1d(np.asarray(y, float)))
    sx = x + 0.5 * y                                    # skew: triangles become half squares
    ix = np.floor(sx).astype(np.int64)
    iy = np.floor(y).astype(np.int64)
    lower = (sx - ix) > (y - iy)                        # which half of the skewed square
    total = np.zeros(x.shape)
    for du, dv in ((0, 0), (np.where(lower, 1, 0), np.where(lower, 0, 1)), (1, 1)):
        vy = iy + dv
        vx = (ix + du) - 0.5 * vy                       # unskewed vertex position
        dx, dy = x - vx, y - vy
        if period is None:
            hx, hy = ix + du, vy
        else:                                           # wrap in unskewed space, then re-skew
            wx = np.mod(vx, period[0])
            wy = np.mod(vy, period[1])
            hx = np.floor(wx + 0.5 * wy + 0.25).astype(np.int64)
            hy = wy
        gx, gy = _gradient(hx, hy, seed)
        falloff = np.maximum(_SIMPLEX_R2 - dx * dx - dy * dy, 0.0)
        total += falloff ** 4 * (gx * dx + gy * dy)
    return total * _SIMPLEX_SCALE


# 32 gradients: midpoints of the edges of a 4D hypercube.
_GRAD4 = np.array([v for v in np.ndindex(3, 3, 3, 3) if sum(c != 1 for c in v) == 3], float) - 1.0


def perlin4(x, y, z, w, seed: int = 0) -> np.ndarray:
    """4D gradient noise, the source for torus-mapped tiling.

    Contrast is close to that of the 2D perlin() here; rare samples pass -1 or 1.
    """
    coords = np.broadcast_arrays(*(np.atleast_1d(np.asarray(c, float)) for c in (x, y, z, w)))
    base = [np.floor(c).astype(np.int64) for c in coords]
    frac = [c - b for c, b in zip(coords, base)]
    weight = [fade(f) for f in frac]
    total = np.zeros(coords[0].shape)
    for corner in range(16):
        d = [(corner >> axis) & 1 for axis in range(4)]
        h = hash_u32(base[0] + d[0], base[1] + d[1], seed, base[2] + d[2], base[3] + d[3])
        g = _GRAD4[h >> _M32(27)]
        dot = sum(g[..., axis] * (frac[axis] - d[axis]) for axis in range(4))
        blend = 1.0
        for axis in range(4):
            blend = blend * (weight[axis] if d[axis] else 1.0 - weight[axis])
        total += blend * dot
    return total


def torus_perlin(u, v, cells, seed: int = 0) -> np.ndarray:
    """Tileable noise by wrapping each tile axis round a circle in 4D.

    The circle circumference equals `cells`, so feature size matches perlin() with the
    same number of cells. Any real number of cells tiles, which lattice wrapping cannot do.
    """
    cu, cv = (cells, cells) if np.isscalar(cells) else cells
    a = 2.0 * np.pi * np.asarray(u, float)
    b = 2.0 * np.pi * np.asarray(v, float)
    ru, rv = cu / (2.0 * np.pi), cv / (2.0 * np.pi)
    return perlin4(ru * np.cos(a), ru * np.sin(a), rv * np.cos(b), rv * np.sin(b), seed)


# ---------------------------------------------------------------- cellular

def worley(x, y, period=None, seed: int = 0, jitter: float = 1.0, metric: str = "euclidean",
           radius: int = 2) -> dict:
    """Cellular noise with one feature point per cell.

    Returns a dict: f1, f2 (distances to the nearest and second nearest point, in
    cells), id (0..1, constant per cell) and, for the euclidean metric, edge
    (distance to the nearest cell border, the bisector method).
    radius=2 searches 5x5 cells; radius=1 (3x3) is faster but gets F2 wrong for
    some pixels when jitter is high.
    """
    if not 0.0 <= jitter <= 1.0:
        raise ValueError("jitter must be between 0 and 1")
    if metric not in ("euclidean", "manhattan", "chebyshev"):
        raise ValueError(f"unknown metric {metric!r}")
    period = _period(period)
    ix, iy, fx, fy = _corners(x, y)
    offsets = [(dx, dy) for dy in range(-radius, radius + 1) for dx in range(-radius, radius + 1)]

    def point(dx, dy):
        hx, hy = _wrap(ix + dx, iy + dy, period)
        h = hash_u32(hx, hy, seed)
        h2 = hash_u32(hx, hy, seed + 7919)
        rx = dx + 0.5 + jitter * ((h & _M32(0xFFFF)) / 65536.0 - 0.5) - fx
        ry = dy + 0.5 + jitter * ((h >> _M32(16)) / 65536.0 - 0.5) - fy
        return rx, ry, h2 / 4294967296.0

    f1 = np.full(fx.shape, np.inf)
    f2 = np.full(fx.shape, np.inf)
    near_x, near_y, ident = np.zeros(fx.shape), np.zeros(fx.shape), np.zeros(fx.shape)
    for dx, dy in offsets:
        rx, ry, cell_id = point(dx, dy)
        if metric == "euclidean":
            d = np.hypot(rx, ry)
        elif metric == "manhattan":
            d = np.abs(rx) + np.abs(ry)
        else:
            d = np.maximum(np.abs(rx), np.abs(ry))
        closer = d < f1
        f2 = np.where(closer, f1, np.minimum(f2, d))
        f1 = np.where(closer, d, f1)
        near_x = np.where(closer, rx, near_x)
        near_y = np.where(closer, ry, near_y)
        ident = np.where(closer, cell_id, ident)
    result = {"f1": f1, "f2": f2, "id": ident}
    if metric == "euclidean":
        edge = np.full(fx.shape, np.inf)
        for dx, dy in offsets:
            rx, ry, _ = point(dx, dy)
            ex, ey = rx - near_x, ry - near_y
            length = np.hypot(ex, ey)
            other = length > 1e-9
            dist = (0.5 * (near_x + rx) * ex + 0.5 * (near_y + ry) * ey) / np.where(other, length, 1.0)
            edge = np.where(other, np.minimum(edge, dist), edge)
        result["edge"] = edge
    return result


# ---------------------------------------------------------------- tile space

BASES = {"value": value, "perlin": perlin, "simplex": simplex}


def grid(width: int, height: int | None = None):
    """Tile coordinates of pixel centres. u runs right, v runs down, both inside (0, 1).

    Pixel centres, never linspace(0, 1, n): including both ends duplicates a column at the seam.
    """
    height = width if height is None else height
    u = (np.arange(width) + 0.5) / width
    v = (np.arange(height) + 0.5) / height
    return np.meshgrid(u, v)


def fractal(u, v, cells=4, octaves: int = 5, lacunarity: int = 2, gain: float = 0.5,
            seed: int = 0, basis: str = "perlin", mode: str = "fbm") -> np.ndarray:
    """Sum octaves of a basis noise in tile space, normalised by the total amplitude.

    mode: fbm (-1..1), billow (0..1, rounded lumps), turbulence (0..1, |n| summed),
    ridged (0..1, sharp crests). lacunarity is an integer so that every octave still
    repeats with the tile; each octave uses its own seed instead of a detuned frequency.
    """
    if basis not in BASES:
        raise ValueError(f"unknown basis {basis!r}; choose from {sorted(BASES)}")
    if mode not in ("fbm", "billow", "turbulence", "ridged"):
        raise ValueError(f"unknown mode {mode!r}")
    if int(lacunarity) != lacunarity or lacunarity < 1:
        raise ValueError("lacunarity must be a whole number to stay tileable")
    cu, cv = (cells, cells) if np.isscalar(cells) else cells
    fn = BASES[basis]
    u, v = np.asarray(u, float), np.asarray(v, float)
    total, norm, amplitude = 0.0, 0.0, 1.0
    for octave in range(int(octaves)):
        px, py = int(cu) * int(lacunarity) ** octave, int(cv) * int(lacunarity) ** octave
        n = fn(u * px, v * py, (px, py), seed + octave * 1013)
        if mode == "billow":
            n = n * n
        elif mode == "turbulence":
            n = np.abs(n)
        elif mode == "ridged":
            n = (1.0 - np.abs(n)) ** 2
        total = total + amplitude * n
        norm += amplitude
        amplitude *= gain
    return total / norm


def warp_uv(u, v, strength: float, cells=4, octaves: int = 4, seed: int = 0, basis: str = "perlin"):
    """Domain warp: displace tile coordinates by two independent fBm fields.

    strength is in tile units. The displacement repeats with the tile, so anything
    sampled at the returned coordinates still tiles.
    """
    du = fractal(u, v, cells, octaves, seed=seed + 101, basis=basis)
    dv = fractal(u, v, cells, octaves, seed=seed + 202, basis=basis)
    return u + strength * du, v + strength * dv


def octave_limit(size: int, cells: int, lacunarity: int = 2, min_texels: float = 4.0) -> int:
    """Octaves that keep at least `min_texels` texels per lattice cell (2 is the Nyquist limit)."""
    count = 0
    frequency = cells
    while size / frequency >= min_texels:
        count += 1
        frequency *= lacunarity
        if lacunarity == 1:
            break
    return count


# ---------------------------------------------------------------- command line

def render(kind: str, size: int, cells: int, seed: int, octaves: int, basis: str,
           feature: str, warp: float) -> np.ndarray:
    """One noise image as floats in 0..1, for previews and quick experiments."""
    u, v = grid(size)
    if warp:
        u, v = warp_uv(u, v, warp, cells=max(cells // 2, 1), seed=seed)
    if kind in BASES:
        return BASES[kind](u * cells, v * cells, cells, seed) * 0.5 + 0.5
    if kind == "torus":
        return torus_perlin(u, v, cells, seed) * 0.5 + 0.5
    if kind in ("fbm", "billow", "turbulence", "ridged"):
        out = fractal(u, v, cells, octaves, seed=seed, basis=basis, mode=kind)
        return out * 0.5 + 0.5 if kind == "fbm" else out
    if kind == "worley":
        out = worley(u * cells, v * cells, cells, seed)
        if feature == "f2-f1":
            return out["f2"] - out["f1"]
        return out[feature]
    raise ValueError(f"unknown noise {kind!r}")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("kind", choices=[*BASES, "torus", "fbm", "billow", "turbulence", "ridged", "worley"])
    parser.add_argument("--size", type=int, default=512, help="width and height in texels")
    parser.add_argument("--cells", type=int, default=8, help="lattice cells across the tile")
    parser.add_argument("--octaves", type=int, default=6)
    parser.add_argument("--basis", choices=sorted(BASES), default="perlin")
    parser.add_argument("--feature", choices=["f1", "f2", "f2-f1", "edge", "id"], default="f1")
    parser.add_argument("--warp", type=float, default=0.0, help="domain warp strength in tile units")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--bits", type=int, choices=[8, 16], default=16)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import png_io
    try:
        limit = octave_limit(args.size, args.cells, 2, 2.0)
        if args.kind in ("fbm", "billow", "turbulence", "ridged") and args.octaves > limit:
            print(f"warning: {args.octaves} octaves alias at {args.size} texels; "
                  f"the last useful octave is number {limit}", file=sys.stderr)
        image = render(args.kind, args.size, args.cells, args.seed, args.octaves,
                       args.basis, args.feature, args.warp)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        png_io.write_png(args.out, png_io.quantise(image, args.bits))
    except (ValueError, OSError) as problem:
        print(f"error: {problem}", file=sys.stderr)
        return 2
    print(f"{args.out}: {args.size}x{args.size} {args.bits}-bit, range {image.min():.3f}..{image.max():.3f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
