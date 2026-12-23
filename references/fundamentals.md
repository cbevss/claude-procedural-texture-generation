# Fundamentals

The model behind the scripts: coordinates, noise, tiling, derived maps, encoding.

## Coordinates and units

| Quantity | Meaning |
|---|---|
| `u, v` | position in the tile, 0..1; u right, v down (image rows) |
| `cells` | lattice cells across the tile; the lattice coordinate is `u * cells` |
| feature size | `tile_size_m / cells` metres |
| texels per cell | `size / cells` |
| texels per metre | `size / tile_size_m` |

Sample at pixel centres: `u = (i + 0.5) / size`. Features then stay put when `size` changes, and no column is duplicated.

Image row 0 is the top. "Up" on the surface is decreasing row number. Blender's `Image.pixels` runs bottom row first, so `blender_bake.py` flips it before writing.

## Lattice noise

**Value noise**: a random number per lattice point, blended with a fade curve. Cheap, blocky, and its slope is zero along every lattice line, which shows as a faint grid in normal maps. `noise.value` offsets its lattice by half a cell so a tile edge never sits on one of those lines. Use it for grain and speckle.

**Perlin (gradient) noise**: a random unit vector per lattice point; each corner contributes `dot(gradient, offset)`, blended with Perlin's quintic `6t^5 - 15t^4 + 10t^3`. The 2002 revision replaced the cubic `3t^2 - 2t^3` because its second derivative is not zero at cell faces, which is visible once the noise is used for normals. The value is zero at every lattice point. In 2D with unit gradients the extreme is `sqrt(2)/2`, so `noise.perlin` multiplies by `sqrt(2)`. It uses 16 gradient angles offset so that none is axis aligned.

**Simplex noise**: the lattice is made of triangles, so each sample reads 3 corners instead of 4, and each corner has a radial falloff. The textbook grid (skew `F2 = (sqrt(3)-1)/2`, unskew `G2 = (3-sqrt(3))/6`) does not tile on a rectangle. `noise.simplex` therefore uses the staggered lattice of McEwan and Gustavson: rows 1 unit apart, alternate rows shifted by 0.5. It tiles over any whole x period and any **even** y period. Falloff is `(0.8 - r^2)^4`: 0.8 is the squared distance from a vertex to the opposite edge of this triangle (`1/sqrt(1.25)` squared), so no kernel is cut off and the noise stays continuous. The scale constant, about 10.93, is computed at import from the largest possible sum, not tuned by eye.

**4D torus**: send each tile axis round its own circle, `(R cos 2πu, R sin 2πu, R cos 2πv, R sin 2πv)` with `R = cells / 2π`, and sample 4D noise. Both circles are exactly periodic, and a step of du in the tile is a step of `cells * du` in noise space in every direction, so there is no stretching. It tiles for any real `cells`, costs 16 corners per sample, and is how to make Blender's own 4D textures tile.

Measured here on 100 seeds at 8 cells, 256 px:

| Basis | Largest magnitude seen | Standard deviation (one tile) |
|---|---|---|
| value | 1.00 | about 0.4 |
| perlin | 0.98 | 0.30 |
| simplex | 0.98 | about 0.47 |

The bases differ in contrast. When swapping one for another, re-tune the remap rather than expecting the same look.

## Cellular (Worley) noise

One jittered point per cell. `f1` distance to the nearest, `f2` to the second, `id` a random number constant inside each cell, `edge` the distance to the nearest border.

- **Search radius.** A 3x3 neighbourhood finds F1 reliably but not F2: over 10 seeds at 256 px and full jitter, 0.017 % of pixels had a wrong F2. `noise.worley` searches 5x5 by default. At jitter 0.75 and below no errors appeared in the same test.
- **F2 - F1 is not a distance.** Its line width varies with how far apart the two points are. `edge` projects onto the perpendicular bisector: `dot((a + b)/2, normalize(b - a))` with a, b the point offsets from the sample; take the minimum over neighbours b.
- **F1 is a cone at every point.** Its slope does not vanish at the centre, which lights as a pinch in the middle of each dimple. Round it with a smoothstep remap (`"smooth": true`) or by squaring; the creases between cells survive.
- **Metrics.** Manhattan gives diamond facets, Chebyshev gives square, circuit-like blocks. `edge` is defined only for Euclidean.
- **Cell ids** drive per-stone colour, height or selection. The same seed and cells give the same cells in every feature, so `id` can pick which `f1` pits exist.

## Fractals

`sum(gain^o * n(x * lacunarity^o)) / sum(gain^o)`

- `gain = 2^-H`, H the Hurst exponent. `H = 1` (gain 0.5) is the usual smooth terrain look with a power spectrum falling about 9 dB per octave; `H = 0.5` (gain 0.707) is Brownian and rougher.
- Lacunarity must be a whole number for tiling. Decorrelate octaves with separate seeds, not detuned frequencies or rotations: a rotated octave no longer repeats with the tile.
- `billow` sums `n^2` (rounded lumps with flat valleys), `turbulence` sums `|n|` (creased), `ridged` sums `(1 - |n|)^2` (sharp crests).
- Octave budget: `size / (cells * 2^o) >= 2` is the Nyquist floor, 4 is comfortable. At 1024 px and 4 base cells that allows 7 to 8 octaves (`noise.octave_limit`).

## Domain warping

`f(p + s * w(p))`, with `w` two independent fBm fields. Inigo Quilez's formulation nests it: `f(p + 4 q)` or `f(p + 4 r(p + 4 q))`. Here `strength` is in tile units, so 0.01 to 0.05 bends edges naturally and above 0.15 turns into liquid. Because `w` is periodic, the warped result still tiles. Warping cannot be undone by the derivative filters, so derive normals from the final height, never warp a finished normal map (its vectors would need rotating too).

## Normals from height

With `A = amplitude` in metres and texel size `t = tile_size / width`:

```text
slope_x  = dh/dcolumn * A / t_x
slope_up = -dh/drow   * A / t_y
n = normalize(-slope_x, -slope_up, 1)
stored = round((n * 0.5 + 0.5) * max)
```

`dh/dcolumn` is a wrapped central difference, optionally smoothed across the other axis (Sobel `1 2 1`, Scharr `3 10 3`). All three are exact on a linear ramp; Sobel is the default because it suppresses single-texel noise.

**Convention check by eye**: in an OpenGL map a raised dot is green on its top side and red on its right side. In a DirectX map green is on the bottom.

## Ambient occlusion from height

For each of several vertical slices through a texel, march both ways to find the highest elevation of the surrounding surface within a radius, then integrate the cosine-weighted arc left visible about the local normal (the inner integral of the GTAO method). Two cases check it:

- a flat plane, level or tilted: AO = 1;
- the floor of a cylindrical pit of radius R and depth D: AO = `R^2 / (R^2 + D^2)`.

The radius is a look control: occlusion from anything further away is ignored. Use roughly the width of the creases that should darken (1 to 10 % of the tile). Keep AO in its own map; renderers apply it to indirect light only, so painting it into base colour darkens direct light too.

## Encoding

| Data | Format | Reason |
|---|---|---|
| Base colour | 8-bit sRGB | perceptual coding; add 1 code of dither to smooth gradients |
| Height | 16-bit linear | 8-bit steps become terraces: for 5 cm relief over 1 m (4-cell fBm) the normals were wrong by 0.8° median and 2.0° at the 99th percentile at 512 px, and by 1.6° and 4.4° at 1024 px, because each step is spread over fewer metres |
| Normal | 8-bit linear, 16-bit for gentle relief | for 2 mm relief over 1 m (2 to 4 cell fBm), 8-bit left 2 to 5 distinct red levels and 0.16 to 0.20° mean error; 16-bit left over 400 levels and under 0.001° |
| Roughness, metallic, AO | 8-bit linear | |

sRGB encoding: `v <= 0.0031308 ? 12.92 v : 1.055 v^(1/2.4) - 0.055`; decoding threshold 0.04045. It is not a 2.2 power curve near black.

Do all blending of colours in linear light (decode, mix, encode), and all blending of data as raw numbers.

PNG stores 16-bit samples big-endian. Pillow 13 cannot save 16-bit RGB and opens a 16-bit RGB file as 8-bit, so `scripts/png_io.py` handles those files.
