# Compatibility

Statuses: **Tested** (run here, version given), **Documented, not tested** (from documentation), **Conceptual** (reasoned, neither run nor documented).

| Item | Status | Notes |
|---|---|---|
| Python 3.13.14, NumPy 2.5.5, Windows 11 | Tested | all non-Blender scripts and tests |
| Python 3.10 to 3.12 | Conceptual | syntax used is valid there; not run |
| Linux, macOS | Conceptual | standard library paths only; the GitHub workflow targets Ubuntu but has not been observed here |
| Pillow 13.0.0 | Tested | preview sheets and PNG interoperability tests |
| Blender 5.3.1, Cycles CPU | Tested | `blender_bake.py` both modes, `blender_preview.py` |
| Blender 4.2 LTS to 5.2 | Conceptual | see below |
| glTF 2.0 channel layout and axes | Documented, not tested | from the specification; no glTF file is exported here |
| Three.js, Unity, Godot loading notes | Documented, not tested | from their documentation |
| DirectX-convention consumers (Unreal Engine among them) | Documented, not tested | the green flip is tested as arithmetic, not in the engine; Unreal textures have a `flip_green_channel` property, but its default convention comes from common practice, not from an official page |
| GPU baking | Conceptual | not run |

## Blender API details observed in 5.3.1

- `scene.render.bake` defaults to `margin_type = 'ADJACENT_FACES'`; the script sets margin 0.
- `Image.save()` of a float, Non-Color image with `file_format = 'PNG'` wrote a 16-bit RGB PNG with the stored values unchanged; a byte sRGB image wrote 8-bit. The scripts avoid both and write from `pixels`.
- 4D Noise Texture outputs are identified `Fac` and `Color`; 4D Voronoi with Distance to Edge outputs `Distance`.
- The Bump node has a `Filter Width` input. The script sets it only if present, so older releases without it should run.
- Materials already have a node tree; the scripts call `use_nodes` only when `node_tree` is None, which is the 4.x case.

On another version, run `--mode verify` first: a mean normal angle well under 1 degree and a small AO error show that baking and conventions behave the same.

## Cross-check result (Blender 5.3.1)

512 px, 1 m tile, 8 cm relief, AO radius 10 cm: `maps.py` against a Cycles bake from a dense displaced mesh.

| Measure | Value |
|---|---|
| Mean angle between normals | 0.178° (99th percentile 0.48°) |
| Same with green flipped | 14.5° |
| AO mean absolute error | 0.0027 |
| AO correlation | 0.964 |
