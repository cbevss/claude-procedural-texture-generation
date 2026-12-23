import numpy as np
import pytest

import noise

RNG = np.random.default_rng(0)
X = RNG.random(4000) * 40 - 20
Y = RNG.random(4000) * 40 - 20


@pytest.mark.parametrize("fn", [noise.value, noise.perlin, noise.simplex])
@pytest.mark.parametrize("period", [(5, 4), (1, 2), (7, 6), (3, 8)])
def test_basis_repeats_with_its_period(fn, period):
    here = fn(X, Y, period, seed=3)
    np.testing.assert_allclose(fn(X + period[0], Y, period, seed=3), here, atol=1e-9)
    np.testing.assert_allclose(fn(X, Y - period[1], period, seed=3), here, atol=1e-9)


@pytest.mark.parametrize("fn", [noise.value, noise.perlin, noise.simplex])
def test_basis_range_contrast_and_continuity(fn):
    u, v = noise.grid(256)
    a = fn(u * 8, v * 8, 8, seed=1)
    assert np.abs(a).max() <= 1.0 + 1e-9
    assert np.abs(a).max() > 0.6
    assert abs(a.mean()) < 0.15
    assert 0.2 < a.std() < 0.6
    np.testing.assert_allclose(fn(X + 1e-7, Y, (5, 4)), fn(X, Y, (5, 4)), atol=1e-5)


def test_perlin_is_zero_on_lattice_points():
    ix, iy = np.meshgrid(np.arange(6), np.arange(6))
    np.testing.assert_allclose(noise.perlin(ix, iy, 6), 0.0, atol=1e-12)


def test_seeds_are_deterministic_and_distinct():
    a = noise.perlin(X, Y, seed=5)
    np.testing.assert_array_equal(a, noise.perlin(X, Y, seed=5))
    assert np.abs(a - noise.perlin(X, Y, seed=6)).mean() > 0.1


def test_hash_has_no_256_cell_repeat():
    i = np.arange(2000)
    assert np.mean(noise.hash_u32(i, 0) == noise.hash_u32(i + 256, 0)) == 0.0
    f = noise.hash_float(i, i * 7)
    assert 0 <= f.min() and f.max() < 1 and abs(f.mean() - 0.5) < 0.02


def test_fade_endpoints_have_zero_first_and_second_derivative():
    e = 1e-4
    for t in (0.0, 1.0):
        first = (noise.fade(t + e) - noise.fade(t - e)) / (2 * e)
        second = (noise.fade(t + e) - 2 * noise.fade(t) + noise.fade(t - e)) / e ** 2
        assert abs(first) < 1e-6 and abs(second) < 1e-2


def test_simplex_rejects_odd_period():
    with pytest.raises(ValueError, match="even"):
        noise.simplex(X, Y, (4, 3))


def test_fractional_period_is_rejected():
    with pytest.raises(ValueError):
        noise.perlin(X, Y, 2.5)
    with pytest.raises(ValueError):
        noise.fractal(*noise.grid(8), lacunarity=2.01)


def test_worley_matches_brute_force():
    cells, seed = 5, 9
    u, v = noise.grid(48)
    got = noise.worley(u * cells, v * cells, cells, seed, jitter=1.0)
    cx, cy = np.meshgrid(np.arange(cells), np.arange(cells))
    h = noise.hash_u32(cx, cy, seed)
    px = cx + 0.5 + ((h & np.uint32(0xFFFF)) / 65536.0 - 0.5)
    py = cy + 0.5 + ((h >> np.uint32(16)) / 65536.0 - 0.5)
    offsets = [(a * cells, b * cells) for a in (-1, 0, 1) for b in (-1, 0, 1)]
    points = np.array([(x + a, y + b) for a, b in offsets for x, y in zip(px.ravel(), py.ravel())])
    d = np.sort(np.hypot((u * cells)[..., None] - points[:, 0], (v * cells)[..., None] - points[:, 1]), axis=2)
    np.testing.assert_allclose(got["f1"], d[..., 0], atol=1e-9)
    np.testing.assert_allclose(got["f2"], d[..., 1], atol=1e-9)
    assert (got["edge"] >= -1e-12).all()


def test_three_by_three_search_is_not_enough_for_f2():
    u, v = noise.grid(256)
    wrong_f1 = wrong_f2 = 0
    for seed in range(10):
        small = noise.worley(u * 16, v * 16, 16, seed, radius=1)
        full = noise.worley(u * 16, v * 16, 16, seed, radius=3)
        wrong_f1 += int((np.abs(small["f1"] - full["f1"]) > 1e-12).sum())
        wrong_f2 += int((np.abs(small["f2"] - full["f2"]) > 1e-12).sum())
    assert wrong_f1 == 0
    assert 0 < wrong_f2 < 0.001 * 10 * u.size


def test_worley_edge_distance_is_zero_on_a_border():
    out = noise.worley(*(np.linspace(0, 4, 20001), np.full(20001, 1.3)), 4, seed=2)
    ident, edge = out["id"], out["edge"]
    changes = np.flatnonzero(np.diff(ident))
    assert len(changes) >= 2
    assert edge[changes].max() < 1e-3


@pytest.mark.parametrize("mode", ["fbm", "billow", "turbulence", "ridged"])
def test_fractals_tile(mode):
    u, v = X / 7, Y / 7
    here = noise.fractal(u, v, (3, 4), 4, seed=2, mode=mode)
    np.testing.assert_allclose(noise.fractal(u + 1, v - 2, (3, 4), 4, seed=2, mode=mode), here, atol=1e-9)
    assert here.min() >= (-1 if mode == "fbm" else 0) - 1e-9 and here.max() <= 1 + 1e-9


def test_warp_and_torus_tile():
    u, v = X / 7, Y / 7
    a = noise.warp_uv(u, v, 0.1, seed=4)
    b = noise.warp_uv(u + 1, v + 1, 0.1, seed=4)
    np.testing.assert_allclose(b[0] - 1, a[0], atol=1e-9)
    np.testing.assert_allclose(b[1] - 1, a[1], atol=1e-9)
    np.testing.assert_allclose(noise.torus_perlin(u + 1, v + 1, 4.5), noise.torus_perlin(u, v, 4.5), atol=1e-9)


def test_grid_uses_pixel_centres():
    u, v = noise.grid(4, 2)
    np.testing.assert_allclose(u[0], [0.125, 0.375, 0.625, 0.875])
    np.testing.assert_allclose(v[:, 0], [0.25, 0.75])


def test_octave_limit():
    assert noise.octave_limit(1024, 4, 2, 4.0) == 7      # 4..256 cells: 256 down to 4 texels
    assert noise.octave_limit(1024, 4, 2, 2.0) == 8
