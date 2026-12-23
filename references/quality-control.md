# Quality control

Sign off a set only when every applicable line is true.

## Files

- [ ] Height is 16-bit; base colour 8-bit with an sRGB chunk; no colour chunk on data maps (`png_io.py info`).
- [ ] All maps share one resolution, a power of two where the engine wants it.
- [ ] Names state the role, and the normal convention if both exist.
- [ ] `manifest.json`, preset and seed travel with the files.

## Tiling

- [ ] `seam_test.py` exits 0 for every map.
- [ ] 2x2 repeat viewed at 100 %: no line, no doubled row.
- [ ] 6x6 repeat viewed small: no landmark that reads as a grid.

## Values

| Check | Pass |
|---|---|
| Height clipped texels | under 0.1 % |
| Height range used (`measured.height_range`) | at least 60 % of 0..1 (else lower the amplitude instead) |
| Dielectric base colour, brightest channel | 30 to 240 (sRGB 8-bit) |
| Metal base colour, brightest channel | 170 to 255 |
| Metallic | 0 or 1 outside transition texels |
| Roughness | no large areas at exactly 0 or 1 |
| Mean AO (`measured.ao_mean`) | above 0.7; lower means base relief is being double-counted |
| 8-bit normal levels (`measured.normal_levels`) | 16 or more, else export the normal at 16 bits |
| Normal map blue channel | above 128 everywhere |

## Scale

- [ ] Smallest intended feature spans 4 texels or more.
- [ ] Texel density meets the closest shot: texels per metre >= output pixels per metre.
- [ ] A known-size object next to the render makes the features look the right size.

## Lit check

- [ ] Grazing light from the upper left: raised parts are lit on the upper left.
- [ ] No terraces in smooth gradients of the highlight.
- [ ] At the farthest shot distance, no sparkle or moiré over a 24-frame camera move.
- [ ] Looks like the named material with the base colour replaced by mid grey (shape and roughness carry it).

## Reproducibility

- [ ] Same preset, seed and size twice gives the same hashes on the build machine.
- [ ] The set rebuilds from the repository without hand edits.
