# Texture brief

Fill this in before writing a preset. Every line changes a number in the preset.

| Question | Answer | Sets |
|---|---|---|
| Surface and finish (for example bead-blasted aluminium) | | noise choice, metallic |
| Real size the tile covers, in metres | | `tile_size_m` |
| Depth from lowest to highest point, in metres | | `height_amplitude_m` |
| Largest feature, its size in metres | | `cells` = tile size / feature size |
| Smallest feature that must read | | octaves, resolution |
| Closest camera: frame width in metres and pixel width | | texel density |
| Directional? (brushed, woven, extruded) | | unequal `cells` [x, y] |
| Base colour, measured or referenced, as sRGB hex | | ramp |
| Wear and dirt: where do hands and weather reach? | | cavity and ridge overlays |
| Target renderer and its normal convention (OpenGL or DirectX) | | `--normal` |
| Delivery size and bit depth | | `--size`, `--normal-bits` |
| How many times the tile repeats across the visible surface | | whether macro variation is needed |

Texel density needed = output pixels across the frame / frame width in metres.
Tile resolution = texel density x `tile_size_m`, rounded up to a power of two.
