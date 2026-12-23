# Intermediate: riveted panel from distance fields

A hard-surface height map built from shapes in metres: two courses of plates in running bond, bevelled gaps, domed rivets and slight sheet distortion. Normal and AO come from the same 16-bit height.

```bash
python panel_height.py --size 1024 --out out/
python ../../scripts/maps.py all out/panel_height.png --tile-size 0.6 --amplitude 0.006 --out out/
python ../../scripts/seam_test.py out/panel_height.png out/normal_gl.png out/ao.png
```

Expected: `panel_height.png` (16-bit), `normal_gl.png`, `ao.png`, all three PASS. Rivets are lit-side red on the right and green on top, the OpenGL layout.

For a DirectX consumer add `--convention dx`; the normal is then written as `normal_dx.png`.

Status: Tested with Python 3.13 and NumPy 2.5.5.
