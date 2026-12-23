import numpy as np
import pytest

import maps
import noise
import png_io


def ramp_up(size=64):
    """Height rising towards the TOP of the image."""
    return np.tile(np.linspace(1, 0, size)[:, None], (1, size))


def test_flat_height_gives_flat_normal():
    n = maps.height_to_normal(np.full((16, 16), 0.3), 1.0, 0.1)
    np.testing.assert_allclose(n, np.broadcast_to([0, 0, 1], n.shape), atol=1e-12)
    assert maps.encode_normal(n)[0, 0].tolist() == [128, 128, 255]


def test_green_channel_convention():
    n = maps.height_to_normal(ramp_up(), 1.0, 0.25, wrap=False)
    gl = maps.encode_normal(n, convention="gl")[32, 32]
    dx = maps.encode_normal(n, convention="dx")[32, 32]
    assert gl[1] < 128 < dx[1]          # a slope rising upwards faces down the image
    assert gl[0] == dx[0] and gl[2] == dx[2]
    assert gl[0] in (127, 128)


def test_red_channel_faces_away_from_the_rise():
    n = maps.height_to_normal(ramp_up().T[:, ::-1], 1.0, 0.25, wrap=False)   # rises to the right
    assert n[32, 32, 0] < -0.1 and abs(n[32, 32, 1]) < 1e-9


@pytest.mark.parametrize("method", ["central", "sobel", "scharr"])
def test_slope_angle_is_exact_on_a_ramp(method):
    size, tile, amplitude = 64, 2.0, 0.5
    rise_per_metre = amplitude * (1 / (size - 1)) / (tile / size)
    n = maps.height_to_normal(ramp_up(size), tile, amplitude, method, wrap=False)
    angle = np.degrees(np.arccos(n[32, 32, 2]))
    assert angle == pytest.approx(np.degrees(np.arctan(rise_per_metre)), abs=1e-6)


def test_normal_is_independent_of_resolution():
    a = maps.height_to_normal(noise.fractal(*noise.grid(128), 3, 3) * 0.5 + 0.5, 1.0, 0.05)
    b = maps.height_to_normal(noise.fractal(*noise.grid(256), 3, 3) * 0.5 + 0.5, 1.0, 0.05)
    half = 0.25 * (b[0::2, 0::2] + b[1::2, 0::2] + b[0::2, 1::2] + b[1::2, 1::2])
    assert np.abs(a - half).mean() < 0.01


def test_decode_inverts_encode_for_both_conventions():
    n = maps.height_to_normal(noise.fractal(*noise.grid(32)) * 0.5 + 0.5, 1.0, 0.1)
    for convention in ("gl", "dx"):
        back = maps.decode_normal(maps.encode_normal(n, 16, convention), convention=convention)
        np.testing.assert_allclose(back, n, atol=1e-4)


@pytest.mark.parametrize("depth", [0.1, 0.2, 0.4])
def test_ao_at_the_floor_of_a_cylindrical_pit(depth):
    size, radius = 256, 0.2
    y, x = (np.mgrid[0:size, 0:size] + 0.5) / size - 0.5
    height = (np.hypot(x, y) > radius).astype(float)
    ao = maps.height_to_ao(height, 1.0, depth, radius=0.45, directions=32)
    assert ao[size // 2, size // 2] == pytest.approx(radius ** 2 / (radius ** 2 + depth ** 2), abs=0.03)
    assert ao[4, 4] == pytest.approx(1.0, abs=0.01)


def test_ao_of_flat_and_tilted_planes_is_one():
    assert maps.height_to_ao(np.full((64, 64), 0.4), 1.0, 0.1).min() == pytest.approx(1.0, abs=1e-6)
    tilted = np.tile(np.linspace(0, 0.5, 128), (128, 1))
    ao = maps.height_to_ao(tilted, 1.0, 1.0, radius=0.05, wrap=False)
    assert ao[30:-30, 30:-30].min() > 0.999


def test_derived_maps_tile():
    u, v = noise.grid(64)
    h = noise.fractal(u, v, 4, 4) * 0.5 + 0.5
    rolled = np.roll(h, (17, 9), axis=(0, 1))
    for fn in (lambda a: maps.height_to_normal(a, 1, 0.1), lambda a: maps.height_to_ao(a, 1, 0.1),
               lambda a: maps.curvature(a, 1, 0.1)):
        np.testing.assert_allclose(fn(rolled), np.roll(fn(h), (17, 9), axis=(0, 1)), atol=1e-5)


def test_curvature_sign():
    h = np.zeros((32, 32))
    h[:, 16] = 1.0
    c = maps.curvature(h, 1.0, 0.1)
    assert c[5, 16] > 0 > c[5, 14]


def test_toksvig_keeps_flat_and_roughens_bumpy():
    flat = np.broadcast_to([0.0, 0.0, 1.0], (32, 32, 3))
    n, r = maps.toksvig_roughness(flat, 0.3)
    assert n.shape == (16, 16, 3)
    np.testing.assert_allclose(r, 0.3, atol=1e-9)
    checker = ((np.indices((32, 32)).sum(axis=0) % 2) * 2 - 1) * 0.4
    bumpy = np.stack([checker, np.zeros_like(checker), np.sqrt(1 - checker ** 2)], axis=2)
    assert maps.toksvig_roughness(bumpy, 0.3)[1].min() > 0.45


def test_cli_writes_maps(tmp_path):
    png_io.write_png(tmp_path / "h.png", png_io.quantise(noise.fractal(*noise.grid(64)) * 0.5 + 0.5, 16))
    code = maps.main(["all", str(tmp_path / "h.png"), "--tile-size", "1", "--amplitude", "0.05",
                      "--convention", "dx", "--bits", "16", "--out", str(tmp_path / "out")])
    assert code == 0
    assert png_io.read_png(tmp_path / "out" / "normal_dx.png")[1]["bits"] == 16
    assert (tmp_path / "out" / "ao.png").is_file()
    assert maps.main(["normal", str(tmp_path / "missing.png"), "--tile-size", "1", "--amplitude", "1",
                      "--out", str(tmp_path / "n.png")]) == 2
