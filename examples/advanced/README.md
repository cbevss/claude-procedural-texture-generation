# Advanced: baked leather, aged, rendered

The chain a product shot would use: a Blender procedural baked to a tileable set, wear and dirt driven by the set's own curvature, roughness-aware mips, and a lit check.

Run from this folder.

```bash
blender -b -t 4 --python-exit-code 1 --python ../../scripts/blender_bake.py -- --out out/leather --size 512
python worn_leather.py --set out/leather --out out/worn
python ../../scripts/make_texture_set.py ../../templates/presets/hammered-copper.json --size 1024 --out out/copper
blender -b -t 4 --python-exit-code 1 --python ../../scripts/blender_preview.py -- --sets out/copper out/worn --out out/preview.png
```

Expected:

- `out/leather`: eight maps, `seam test passed`, and a report that the Bump-node normals and the normals derived from height differ by about 2° on average at this size.
- `out/worn`: aged base colour and roughness, `worn_mask.png`, three normal and roughness mips; mean roughness reaches about 0.56 at mip 3 where plain averaging gives 0.55.
- `out/preview.png`: a copper and a leather sphere, each with a 2x2 repeat plane behind it.

Status: Tested with Blender 5.3.1 (Cycles CPU), Python 3.13 and NumPy 2.5.5.
