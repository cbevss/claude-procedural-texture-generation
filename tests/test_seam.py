import numpy as np
import pytest

import noise
import png_io
import seam_test


def fbm(seed, size=256):
    u, v = noise.grid(size)
    return noise.fractal(u, v, 4, 5, seed=seed) * 0.5 + 0.5


def q8(a):
    return png_io.quantise(np.clip(a, 0, 1), 8) / 255


@pytest.mark.parametrize("seed", range(12))
def test_periodic_noise_passes(seed):
    assert seam_test.seam_report(q8(fbm(seed)))["passed"]


@pytest.mark.parametrize("seed", range(6))
def test_non_periodic_crop_is_a_seam(seed):
    u, v = noise.grid(256)
    report = seam_test.seam_report(q8(noise.fractal(u * 0.93, v * 0.93, 4, 5, seed=seed) * 0.5 + 0.5))
    assert report["x"]["verdict"] == "seam" and report["y"]["verdict"] == "seam"


@pytest.mark.parametrize("seed", range(6))
def test_partial_seam_is_found(seed):
    a = fbm(seed)
    a[:64, -20:] += np.linspace(0, 0.08, 20)      # a drift that only shows where the edges meet
    assert seam_test.seam_report(q8(a))["x"]["verdict"] == "seam"


@pytest.mark.parametrize("seed", range(6))
def test_included_endpoint_and_mirroring_are_duplicates(seed):
    u, v = np.meshgrid(np.linspace(0, 1, 256), np.linspace(0, 1, 256))
    endpoint = noise.fractal(u, v, 4, 5, seed=seed) * 0.5 + 0.5
    half = fbm(seed)[:128, :128]
    mirrored = np.block([[half, half[:, ::-1]], [half[::-1], half[::-1, ::-1]]])
    for image in (endpoint, mirrored):
        assert seam_test.seam_report(q8(image))["x"]["verdict"] == "duplicate"


def test_uniform_map_passes():
    assert seam_test.seam_report(np.full((32, 32), 0.5))["passed"]


def test_tiled_preview_and_cli(tmp_path):
    good = png_io.quantise(fbm(1, 64), 16)
    png_io.write_png(tmp_path / "good.png", good)
    u, v = noise.grid(64)
    png_io.write_png(tmp_path / "bad.png", png_io.quantise(u, 16))
    assert seam_test.main([str(tmp_path / "good.png"), "--preview", str(tmp_path / "t.png")]) == 0
    assert png_io.read_png(tmp_path / "t.png")[0].shape == (128, 128)
    assert seam_test.main([str(tmp_path / "bad.png")]) == 1
    assert seam_test.main([str(tmp_path / "none.png")]) == 2


def test_folders_and_wildcards_are_expanded(tmp_path, capsys):
    for folder in ("a", "b"):
        (tmp_path / folder).mkdir()
        png_io.write_png(tmp_path / folder / "x_ao.png", np.full((32, 32), 255, np.uint8))
        png_io.write_png(tmp_path / folder / "x_basecolor.png", png_io.quantise(fbm(1, 64), 8))
    preview = tmp_path / "p.png"
    assert seam_test.main([str(tmp_path / "a"), str(tmp_path / "b" / "*.png"), "--preview", str(preview)]) == 0
    assert capsys.readouterr().out.count("PASS") == 4          # same names in two folders stay separate
    assert png_io.read_png(preview)[0].shape == (128, 128)     # base colour, not the plain AO map
    assert seam_test.main([str(tmp_path / "*.jpg")]) == 2
