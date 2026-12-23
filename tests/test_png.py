import numpy as np
import pytest
from PIL import Image

import png_io


@pytest.mark.parametrize("dtype", [np.uint8, np.uint16])
@pytest.mark.parametrize("channels", [1, 2, 3, 4])
def test_round_trip(tmp_path, dtype, channels):
    rng = np.random.default_rng(channels)
    a = rng.integers(0, np.iinfo(dtype).max + 1, (13, 17, channels), dtype=dtype)
    if channels == 1:
        a = a[:, :, 0]
    png_io.write_png(tmp_path / "a.png", a)
    back, info = png_io.read_png(tmp_path / "a.png")
    assert back.dtype == dtype and info["bits"] == 8 * np.dtype(dtype).itemsize
    np.testing.assert_array_equal(back, a)


def test_pillow_reads_what_we_write(tmp_path):
    y, x = np.mgrid[0:64, 0:64]
    grey16 = (x * 1000 + y).astype(np.uint16)
    png_io.write_png(tmp_path / "g.png", grey16)
    np.testing.assert_array_equal(np.array(Image.open(tmp_path / "g.png")), grey16)
    rgb = np.stack([x * 4, y * 4, x + y], axis=2).astype(np.uint8)
    png_io.write_png(tmp_path / "c.png", rgb)
    np.testing.assert_array_equal(np.array(Image.open(tmp_path / "c.png")), rgb)


def test_we_read_what_pillow_writes(tmp_path):
    # smooth data makes Pillow choose the Average and Paeth filters too
    y, x = np.mgrid[0:50, 0:61]
    rgb = np.stack([(x * y) % 251, (x + 2 * y) % 256, (3 * x) % 256], axis=2).astype(np.uint8)
    Image.fromarray(rgb).save(tmp_path / "p.png", optimize=True)
    np.testing.assert_array_equal(png_io.read_png(tmp_path / "p.png")[0], rgb)


def test_colour_chunk_only_when_asked(tmp_path):
    a = np.zeros((8, 8, 3), np.uint8)
    png_io.write_png(tmp_path / "data.png", a)
    png_io.write_png(tmp_path / "colour.png", a, srgb=True)
    assert png_io.read_png(tmp_path / "data.png")[1]["chunks"] == ["IHDR", "IDAT", "IEND"]
    assert "sRGB" in png_io.read_png(tmp_path / "colour.png")[1]["chunks"]


def test_corrupt_file_is_reported(tmp_path):
    png_io.write_png(tmp_path / "a.png", np.zeros((8, 8), np.uint8))
    raw = bytearray((tmp_path / "a.png").read_bytes())
    raw[20] ^= 1
    (tmp_path / "a.png").write_bytes(raw)
    with pytest.raises(ValueError, match="CRC"):
        png_io.read_png(tmp_path / "a.png")
    assert png_io.main(["info", str(tmp_path / "a.png")]) == 2


def test_srgb_transfer_known_values():
    assert png_io.srgb_encode(0.0031308) == pytest.approx(0.04045, abs=1e-4)
    assert png_io.srgb_encode(0.18) == pytest.approx(0.4614, abs=1e-3)
    x = np.linspace(0, 1, 101)
    np.testing.assert_allclose(png_io.srgb_decode(png_io.srgb_encode(x)), x, atol=1e-6)


def test_quantise_rounds_and_dithers():
    assert png_io.quantise(np.array([0.0, 0.5, 1.0, 2.0]), 16).tolist() == [0, 32768, 65535, 65535]
    flat = np.full((64, 64), 100.5 / 255)
    d = png_io.quantise(flat, 8, dither_seed=1)
    assert set(np.unique(d)) <= {99, 100, 101, 102} and abs(d.mean() - 100.5) < 0.1
