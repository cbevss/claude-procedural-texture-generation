# Troubleshooting

## Reading the seam tester

| Verdict | Meaning | Look for |
|---|---|---|
| `seam` | the step across the edge exceeds anything inside the tile | non-periodic term, fractional cells, `clip`-padded filter, gradient added across the tile |
| `duplicate` | edges identical, more so than interior neighbours | `linspace` including 1.0, mirrored content |
| `kink` | values meet, slope jumps | a blur or derivative that clamped, distance field not wrapped |

The test is statistical. It can miss a defect weaker than the strongest edge inside the tile, so also open the 2x2 preview (`--preview`). Mirrored content inside the tile is not detected, only mirroring that makes the outer edges equal. It was checked here on 256 px tiles: non-periodic crops, partial seams, included endpoints and mirrored quarters were all flagged over 100 seeds each, with no false positives on periodic noise.

Thresholds: `--max-ratio` (default 1.25) and `--peak-ratio` (1.25). Raise them only after looking at the preview.

## Symptom, cause, fix

| Symptom | Cause | Fix |
|---|---|---|
| Faint grid in the normal map | value noise, or a single octave of Perlin at low cells | switch basis, warp, or add octaves |
| Diagonal or axis streaks | too few octaves of one basis, or aniso cells by mistake | check `cells` order: `[x, y]` |
| Grain changes when resolution changes | octaves past Nyquist | cap octaves (`noise.octave_limit`) |
| `simplex noise needs an even y period` | odd y cells | use an even number, or Perlin |
| `cells must be a positive whole number` | fractional cells | round, or use `torus` |
| `relief spans only N 8-bit normal levels` | slopes too gentle for 8 bits | `--normal-bits 16`; brushed steel and polished stone need it |
| Cavity or ridge overlay barely visible | relief is shallow next to 1/256 of the tile | raise `opacity`, or use the crease layer itself as the mask |
| Height clipped warning | layer weights sum above 1 or below 0 | reduce weights; heights are not auto-normalised so that results do not shift with resolution |
| Relief inside out in the engine | DirectX consumer or flipped V | flip green; check `flipY` and UV origin |
| Lighting seams on a model, not on a plane | tangent basis mismatch or mirrored UVs | bake and render with the same tangent space (MikkTSpace in glTF and Blender) |
| AO halo at a sharp step | radius larger than the step is meant to shade | smaller `ao_radius_m` |
| AO build is slow at 4k and up | march length grows with radius in texels | smaller radius, or build AO at half size and upscale (it is low frequency) |
| Bake is black | no active selected Image Texture node, or render engine not Cycles | see workflow C |
| Bake has the right shapes but wrong values | image not Non-Color, or saved through a view transform | float, `is_data=True`, write from `pixels` |
| Script "succeeds" but Blender printed a traceback | Blender exits 0 on Python errors by default | `--python-exit-code 1` before `--python` |
| Pillow shows a 16-bit normal as 8-bit | Pillow has no 16-bit RGB mode | read with `png_io.read_png` |
| `UnicodeEncodeError` printing on Windows | console code page | set `PYTHONIOENCODING=utf-8` |
| Different pixels on another machine | floating-point differences in trigonometry and NumPy builds | compare with a tolerance across machines; hashes are only guaranteed on one |

## Performance on the test machine

A 1024 px preset set took 6 to 20 s, depending on the preset, in single-threaded NumPy, a 512 px set about 2 s. Iterate small.
