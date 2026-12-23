# Basic: tileable marble

Periodic turbulence bends whole-number stripes into veins. It shows the two rules of tiling: every term is periodic, and the stripe counts are whole numbers.

```bash
python marble.py --size 512 --out out/marble.png
python ../../scripts/seam_test.py out/marble.png --preview out/marble_tiled.png
```

Expected: a pale stone with thin dark veins, `seam x pass, y pass`, exit code 0, and a 1024 px preview showing four tiles with no visible join.

Try `--seed 3`, or change `veins=(2, 1)` in the script to `(2.5, 1)` and watch the seam test fail.

Status: Tested with Python 3.13 and NumPy 2.5.5.
