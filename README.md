<p align="center">
  <img src="assets/banner.svg" alt="Procedural Texture Generation: Tileable texture sets generated from functions, not photographs" width="100%">
</p>

# Procedural Texture Generation

> With this skill installed, Claude can write, export and verify tileable PBR texture sets from code, with correct units, bit depths, colour spaces and normal-map convention.

[![Validate](https://github.com/cbevss/claude-procedural-texture-generation/actions/workflows/validate.yml/badge.svg)](https://github.com/cbevss/claude-procedural-texture-generation/actions/workflows/validate.yml)
[![Release](https://img.shields.io/github/v/release/cbevss/claude-procedural-texture-generation?sort=semver)](https://github.com/cbevss/claude-procedural-texture-generation/releases)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Agent Skills](https://img.shields.io/badge/Agent%20Skills-compatible-informational)](https://agentskills.io)
[![Claude Code](https://img.shields.io/badge/Claude%20Code-skill-8A63D2)](https://code.claude.com/docs/en/skills)

A skill and a small toolkit: periodic noise, height-derived normal and occlusion maps, a preset-driven exporter, a seam tester and Blender baking. No photographs or third-party textures are involved, so the output carries no source-image licence.

![Five generated texture sets on spheres and repeat planes](assets/previews/material-render.jpg)

*Dried mud, hammered copper, cast concrete, brushed steel (from the presets, 1024 px; steel with 16-bit normals) and leather baked and aged in the advanced example. Rendered by `scripts/blender_preview.py` with Blender 5.3.1, Cycles on CPU.*

## What it does

- Generates value, Perlin, simplex, Worley and fractal noise that repeats exactly, plus domain warping.
- Turns a height map into normal (OpenGL or DirectX), ambient occlusion and curvature maps using real dimensions.
- Builds a full set (base colour, normal, roughness, metallic, AO, height, ORM, manifest with measured ranges) from a JSON preset.
- Tests every map for seams, repeated edge rows and slope breaks.
- Bakes Blender 4D procedurals into tileable images and checks the converters against a Cycles bake.

## Use cases

- A product shot needs leather, concrete or brushed metal at a specific physical scale.
- A texture shows a line every time it repeats.
- A normal map renders inside out after moving between tools.
- A Blender node material has to ship to a web or game renderer as images.
- A batch of variants is wanted: same recipe, different seeds or resolutions.

## Install

Requires [Claude Code](https://code.claude.com/docs/en/setup). The commands use the [`skills` CLI](https://github.com/vercel-labs/skills), which needs Node.js 22.20 or newer.

Every project on this machine:

```bash
npx skills add cbevss/claude-procedural-texture-generation --agent claude-code --global --yes
```

One project (run in the project root):

```bash
npx skills add cbevss/claude-procedural-texture-generation --agent claude-code --yes
```

Without Node.js, clone the repository into your skills folder under the skill's name:

```bash
git clone https://github.com/cbevss/claude-procedural-texture-generation.git ~/.claude/skills/procedural-texture-generation
```

On Windows PowerShell use `git clone https://github.com/cbevss/claude-procedural-texture-generation.git "$HOME\.claude\skills\procedural-texture-generation"`. For a single project, clone into `.claude/skills/procedural-texture-generation` inside it.

Start a new Claude Code session, or run `/reload-skills`, then type `/procedural-texture-generation`.

To update: `npx skills update procedural-texture-generation --global`. To remove: `npx skills remove procedural-texture-generation --global --agent claude-code`.

To install the whole collection, see [Cinematic Production Director](https://github.com/cbevss/claude-cinematic-production-director).

## Use

Claude loads it when a task is about making or fixing textures, or you can call it with `/procedural-texture-generation` followed by the task.

```text
Make a seamless 2K terrazzo set, 80 cm tile, chips up to 20 mm, for our Three.js product page.
This floor texture shows a line every metre when tiled. Find out why and fix it.
Turn this 16-bit height map into OpenGL normal and AO maps; it covers 0.5 m with 4 mm relief.
Bake the procedural leather on this Blender material to tileable images.
Give me five variants of the cast concrete preset with different pit densities.
Our normal maps look dented in the other engine. Check the convention and convert them.
```

## Example output

```bash
python scripts/make_texture_set.py templates/presets/cracked-mud.json --size 1024 --out mud/
```

```text
mud/: 7 maps at 1024px, 853 texels/m, seam test passed
```

![Base colour, height, normal, roughness and AO for five presets](assets/previews/texture-sets.jpg)

*`scripts/make_previews.py`, NumPy 2.5.5 and Pillow 13. Rows: cracked mud, hammered copper, cast concrete, brushed steel, terrazzo.*

![Twelve noise types](assets/previews/noise-gallery.png)

*Noise gallery from the same script.*

![Seam test on a periodic, a cropped and a mirrored tile](assets/previews/seam-test.png)

*Each panel is a 2x2 repeat with the tester's verdict, from the same script.*

![Cycles bake compared with the converters](assets/previews/blender-crosscheck.jpg)

*The height image, then normals and AO baked by Cycles from a displaced mesh beside those computed by `scripts/maps.py`: 0.178° mean normal angle, 0.0027 mean AO error ([numbers](assets/previews/blender-crosscheck.json)). `scripts/blender_bake.py --mode verify`, Blender 5.3.1.*

Two 256 px sample sets are committed in [`assets/texture-sets/`](assets/texture-sets).

## Compatibility

| Item | Status |
|---|---|
| Python 3.13, NumPy 2.5.5, Windows 11 | Tested |
| Blender 5.3.1, Cycles CPU | Tested |
| Blender 4.2 LTS to 5.2 | Conceptual |
| Linux and macOS | Conceptual |
| glTF, Three.js, Unity, Godot loading notes | Documented, not tested |
| DirectX-convention engines | Documented, not tested |

Details in [`references/compatibility.md`](references/compatibility.md).

## Requirements

To use the guidance: Claude Code.

To run the scripts:

- Python 3.10 or newer (tested on 3.13) with NumPy.
- Pillow, only for `make_previews.py` and the tests.
- Blender, only for baking and rendering (tested 5.3.1).

## Repository structure

```text
SKILL.md                     instructions Claude follows
references/                  fundamentals, workflows, advanced, QC, troubleshooting, compatibility, sources
scripts/noise.py             tileable noise library and CLI
scripts/maps.py              height to normal, AO, curvature, mip roughness
scripts/png_io.py            8 and 16 bit PNG, sRGB
scripts/make_texture_set.py  preset to texture set
scripts/seam_test.py         tiling tests
scripts/blender_bake.py      procedural bake and converter cross-check
scripts/blender_preview.py   lit preview render
scripts/make_previews.py     preview sheets
templates/                   presets, preset schema, texture brief
examples/                    basic, intermediate, advanced
tests/                       pytest suite
assets/                      previews and two sample sets
```

## Testing and validation

```bash
python -m pip install -r tests/requirements.txt
python scripts/validate.py
python -m pytest tests -q
```

The tests cover periodicity of every noise, Worley against brute force, PNG round trips and interoperability with Pillow, known-answer cases for normals and AO (ramps, cylindrical pits), seam-tester detection, preset validation, export contents, committed sample hashes and every script's `--help`. CI runs the same two commands on Ubuntu without Blender, so the Blender test is skipped there.

Local result on Windows 11 with Python 3.13.14, NumPy 2.5.5, Pillow 13.0.0 and Blender 5.3.1: 142 passed, 0 failed, 0 skipped (with `BLENDER_CMD` set; without it the one Blender test is skipped, giving 141 passed, 1 skipped). `scripts/validate.py` reported 0 errors and 0 warnings.

To include the Blender test, put `blender` on PATH, or set `BLENDER` to the executable or `BLENDER_CMD` to a full launch command.

Not tested: GPU baking, other operating systems, loading the sets into Three.js, Unity, Godot or Unreal.

## Troubleshooting

- **Seam test reports `seam`.** Some term is not periodic: fractional cells, a clamped filter, or a gradient across the tile.
- **Brushed steel or polished stone looks stepped.** The relief is too gentle for 8 bits: add `--normal-bits 16`.
- **Relief looks inverted.** Green convention: regenerate with `--normal dx` or `gl`.
- **Terraces in the normal map.** The height was 8-bit somewhere.
- **Bake comes out black.** The image node must be selected and active, and the engine must be Cycles.
- **Grain differs between sizes.** Too many octaves for the smaller size.

More in [`references/troubleshooting.md`](references/troubleshooting.md).

## FAQ

**Why not use Pillow for everything?** It cannot save 16-bit RGB and reads it back as 8-bit.

**Can it make a tile with 4.5 features across?** Yes, with `torus_perlin`; lattice noises need whole numbers.

**Are results identical across machines?** Identical on one machine for the same preset, seed and size. Across machines expect tiny floating-point differences.

**Does it work from photographs?** No. It generates from functions.

## Known limitations

- NumPy on one core: a 1024 px set takes 6 to 20 s here, depending on the preset; 4K and above takes minutes.
- AO sees only the height field, so no overhangs.
- The seam tester is statistical and can miss a join weaker than the strongest edge inside the tile.
- The simplex noise is a 2D tiling variant, not OpenSimplex2.
- The Blender bake script ships one material (leather) as a pattern to adapt.
- No EXR, KTX2 or DDS output.

## Related skills

- [photorealistic-materials](https://github.com/cbevss/claude-photorealistic-materials) wires maps into shaders and sets physical values.
- [advanced-glsl-shaders](https://github.com/cbevss/claude-advanced-glsl-shaders) evaluates noise in real time.
- [shader-development](https://github.com/cbevss/claude-shader-development) covers shader fundamentals and node trees.
- [procedural-vfx](https://github.com/cbevss/claude-procedural-vfx) owns animated noise effects.
- [blender-procedural-modelling](https://github.com/cbevss/claude-blender-procedural-modelling) builds geometry from code.

The whole collection: [Cinematic Production Director](https://github.com/cbevss/claude-cinematic-production-director).

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) for how to report problems and submit changes.

If this skill saves you time, a star helps other people find it.

## License

[MIT](LICENSE). The sample textures and previews are generated by this repository's code and are covered by the same licence.
