# Advanced techniques

What separates a convincing set from a noise demo.

## One cause per feature

Real surfaces are records of events: cooling, pouring, hammering, handling. Give each event a layer and let it write to **all** the maps it would affect.

| Event | Height | Base colour | Roughness | Metallic |
|---|---|---|---|---|
| Crack | down | darker | up | |
| Dent from a hammer | down, rounded | | | |
| Tarnish in creases | | darker, warmer | up | keep 1 |
| Paint chipped to metal | down by paint thickness | metal colour | change | 0 to 1 |
| Polishing on crests | | slightly lighter | down | |
| Dust in cavities | | toward dust colour | up | 0 |

Maps made from unrelated noises are the most common tell.

## Wear and dirt masks

- `maps.curvature(height, ...)` (height minus its blur) finds crests (positive) and creases (negative). Sigma selects the scale.
- Multiply the crest mask by a low-frequency patch mask. Wear on every crest equally looks applied by a machine.
- Normalise curvature by its 98th percentile so one recipe works on shallow and deep surfaces (`examples/advanced/worn_leather.py`).
- AO is a good dirt mask only if it is computed at the radius dirt settles in.

## Frequency balance

Judge the height map as three bands.

| Band | Cycles per tile | Too much | Too little |
|---|---|---|---|
| Macro | 1 to 3 | landmarks that expose repetition | flat, synthetic |
| Meso | 4 to 40 | busy | no identity |
| Micro | 40 and up | sparkle, aliasing | plastic |

For tiles that repeat many times, keep macro variation out of the texture and add it in the shader at a different scale (a second sample rotated and scaled by an irrational factor, or a world-space noise multiplying colour and roughness).

## Beating repetition

In order of cost: remove outliers (one dark stone); make the tile physically larger; build two variants with different seeds and blend by a world-space mask; stochastic or hex-tile sampling in the shader (belongs to `advanced-glsl-shaders`).

## Anisotropy

Brushed metal, wood, woven cloth: use unequal cells such as `[3, 128]`. Keep the long axis at 2 to 4 cells so streaks have ends. The texture gives direction to roughness and normal detail; the elongated highlight itself comes from the shader's anisotropy (`photorealistic-materials`). Check the small-cell axis for aliasing first: 256 cells need 1024 px for 4 texels each.

## Roughness in mips

Averaging normals shortens them; renormalising throws that information away, so a rough-looking surface turns glossy and sparkles when small in frame. Toksvig's factor recovers it: with `|Na|` the length of the averaged normal and `s` the Blinn-Phong exponent,

```text
ft = |Na| / (|Na| + s (1 - |Na|))        s' = ft * s
s  = 2 / alpha^2 - 2                     alpha = roughness^2   (GGX)
```

`maps.toksvig_roughness(normal, roughness)` returns the next mip level of both. The GGX-to-Blinn mapping is an approximation, so treat it as a correction, not an exact fit. It matters when the engine accepts authored mips (KTX2, DDS); for single PNGs, prefer to reduce sub-pixel normal detail at source.

## Hand-built layers on the library

`noise.py` functions broadcast over arrays, so anything expressible in NumPy stays tileable if every term is periodic:

- stripes: `sin(2π (k u + m v + warp))` with whole k, m;
- shapes: distance to the nearest repeat, `(u - c + 0.5) % 1 - 0.5`;
- random per element: `noise.hash_float(column % nx, row % ny, seed)`, wrapping the index before hashing;
- offsets between courses: shift u by a fraction that returns to a whole number after all courses.

## Matching a reference

Measure, do not guess: size of the dominant feature against a known object (sets cells), ratio of crease width to feature (remap), how much the colour really varies (usually less than it seems), and where the highlights break (roughness).

## Recipes

| Surface | Height | Notes |
|---|---|---|
| Leather | Voronoi or Worley `edge`, smoothstep to pebbles, plus low fBm wrinkles; grain 1 to 3 mm, so 20 or more cells on a 40 mm tile | roughness 0.4 to 0.6, lower on crests |
| Cast concrete | fBm gain 0.55, sand grain, pits = `f1` remapped, selected by `id` | pits only on about a quarter of cells |
| Hammered copper | warped `f1` at jitter 0.8, smoothstep remap to round the dimple floor | metal; tarnish raises roughness by about 0.3 |
| Brushed steel | value fBm `[3, 128]` + `[8, 256]` | relief around 0.1 mm; 16-bit normal |
| Dried mud | warped `edge`, plate swell subtracted toward the centre | grit masked by plates |
| Terrazzo | almost flat: low fBm, cement 0.1 mm lower than the chips | chip colour from `id`, cement from `edge`; 0.10 to 0.25 roughness |
| Stone paving | `edge` for joints, `id` for per-stone height and tint | warp 0.01 to 0.03 |
