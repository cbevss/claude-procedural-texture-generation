# Workflows

Four procedures: a set from a preset, maps from a height image, a Blender bake, and delivery.

## A. A new material from a preset

1. **Brief.** Fill `templates/texture-brief.md`. Three numbers must exist before any code: tile size (m), relief (m), output resolution.
2. **Copy the closest preset** from `templates/presets/` and rename it (`name` must match what you want in file names).
3. **Set cells** = tile size / feature size. A 1.2 m tile with 20 cm mud plates is 6 cells.
4. **Iterate at 384 or 512 px.** `python scripts/make_texture_set.py my.json --size 512 --out out/`. Features do not move with resolution, so decisions carry over.
5. **Work one layer at a time.** Point `height` at a single layer to see it, then add the next.
6. **Order of decisions**: silhouette-scale shapes, then mid breakup (warp, swell), then grain. Stop when the next layer is invisible at the closest shot.
7. **Colour after height.** Ramp over `height` or a low-frequency layer; `cavity` overlay for dirt, `ridge` for wear. Keep base colour low-contrast: the light and normal map do the shading.
8. **Roughness** carries much of the realism. Vary it by 0.1 to 0.3 where the surface was touched, wetted or dusted.
9. **Render at grazing light** and at final size in frame. Delivery size = next power of two at or above pixels-on-screen per tile.

### Preset anatomy

| Key | Effect |
|---|---|
| `layers[]` | named scalar fields; `noise`, `cells`, `octaves`, `warp`, `remap`, `seed` offset |
| `remap` | `[in_low, in_high, out_low, out_high]`, clipped; `smooth` adds smoothstep |
| `height[]` | first step `set`, then `add`, `subtract`, `multiply`, `max`, `min`, `mix`, each with `weight` and optional `mask` |
| `basecolor` | `ramp` over `source`, stops as sRGB hex; `overlays` mix a colour through a mask |
| `roughness`, `metallic` | `value` plus `add: [{layer, amount}]` |
| built-in layers | `height`, `ao`, `cavity`, `ridge` (usable in colour and roughness only) |

`cavity` and `ridge` compare the height with its own blur at 1/256 of the tile. A mask reaches 1 where the difference is half that width (2.3 mm on a 1.2 m tile), so shallow surfaces give faint masks: raise the overlay `opacity` or `amount`, or mask with the layer that made the crease. The scale follows the tile, not the pixels, so masks look the same at 512 and 4096.

**A different colour per chip, stone or plank**: use a Worley `id` layer as the `basecolor` source and write the ramp as steps, two stops per colour with the next colour starting 0.0001 later. An `edge` layer with the same `cells`, `seed`, `jitter` and `warp` then draws the joints as an overlay. `templates/presets/terrazzo.json` is the worked case. Equal ramp bands give equal shares of chips.

Layer output is 0..1 except raw Worley distances, which are in cell units: remap them. `--check` validates without building. `manifest.json` records measured height range, mean AO, roughness range, the share of in-between metallic texels and the number of 8-bit normal levels, to compare with `references/quality-control.md`.

## B. Maps from an existing height image

Use when height comes from a sculpt, a simulation or `examples/intermediate/panel_height.py`.

```bash
python scripts/maps.py all height.png --tile-size 0.6 --amplitude 0.006 --out maps/
python scripts/seam_test.py height.png maps/normal_gl.png maps/ao.png
```

Decision points:

- Input does not tile: add `--no-wrap`, otherwise opposite edges contaminate each other.
- Input is 8-bit: blur it by about a texel first or find a better source; terraces cannot be removed afterwards.
- DirectX target: `--convention dx` writes `normal_dx.png`.
- Relief looks too weak: check `--amplitude` and `--tile-size` before reaching for any strength control.

## C. Bake a Blender procedural

`scripts/blender_bake.py` is the worked pattern. Run it, then adapt `build_leather`.

1. Set the engine to Cycles; the baking documentation covers no other engine.
2. A plane with UVs filling 0..1. Margin 0: there is no island to pad. For an unwrapped model use a margin of 8 to 16 px instead.
3. The target is an **Image Texture node that is both selected and active** in every material of the object. Without it nothing is baked for that material.
4. **Make it tile.** Ordinary Noise and Voronoi nodes do not repeat over UVs. Feed 4D textures with the torus vector and W, `Scale = 1`, circle circumference = features per tile.
5. **Bake channels through Emission** (`bpy.ops.object.bake(type="EMIT")`): no lights, no noise, the value arrives unchanged. Baking the `DIFFUSE` colour pass works for base colour but not for a metal, whose diffuse colour is black.
6. **Images**: float buffer, `is_data=True` (Non-Color). Read `image.pixels`, which holds the raw linear values for float images, and encode to sRGB yourself for base colour.
7. **Normals**: `type="NORMAL"`, `normal_space="TANGENT"`, `normal_r/g/b = POS_X/POS_Y/POS_Z` gives the OpenGL layout. A Bump node with Strength 1 and Distance = relief in scene units bakes a physically scaled map. The script also derives a normal from the baked height; at the defaults and 512 px (23 texels per grain) the two differed by 2.1° on average, and by 0.7° with a coarser, shallower grain (47 texels each); they disagree most at sharp creases.
8. **Samples** only anti-alias an emission bake (8 to 16 is enough). AO is Monte Carlo and needs 256 or more.
9. Seam-test the result; the script records verdicts in `manifest.json`.

### High-poly to plane

For geometry (pebbles, weave, engraved marks) model it over a plane-sized area, extending past the borders by at least the AO radius, and bake with `use_selected_to_active=True` and a `cage_extrusion` larger than the relief. `--mode verify` is a complete script of this.

## D. Delivery

| Consumer | Normal | Packing | Loading |
|---|---|---|---|
| Blender | OpenGL | separate maps | data maps Non-Color; Normal Map node |
| glTF 2.0 | OpenGL (+Y) | metallic-roughness: G roughness, B metallic; occlusion in R, so one ORM file serves both | base colour and emissive sRGB, others linear |
| Three.js | OpenGL | ORM usable for `aoMap`, `roughnessMap`, `metalnessMap` | set `colorSpace = SRGBColorSpace` on base colour only; wrap `RepeatWrapping`; `flipY = false` for glTF UVs |
| Unity | OpenGL (Y+) | pack to the pipeline's mask map layout | untick sRGB on data maps |
| Godot | OpenGL | separate or ORM | |
| DirectX-convention tools | `--normal dx` | per tool | confirm with a test bump before shipping |

Deliver with the maps: `manifest.json`, the preset and seed, tile size in metres, normal convention.

Unnamed convention is the usual cause of a rejected delivery. `--normal both` writes `_normal.png` and `_normal_dx.png`.
