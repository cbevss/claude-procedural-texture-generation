import copy
import hashlib
import json

import numpy as np
import pytest

import make_texture_set as mts
import png_io
from conftest import ROOT

PRESETS = sorted((ROOT / "templates" / "presets").glob("*.json"))


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.mark.parametrize("path", PRESETS, ids=lambda p: p.stem)
def test_shipped_presets_are_clean(path):
    preset = load(path)
    assert mts.validate_preset(preset) == []
    assert preset["name"] == path.stem


@pytest.mark.parametrize("path", PRESETS, ids=lambda p: p.stem)
def test_export(tmp_path, path):
    preset = load(path)
    manifest = mts.export(preset, mts.build(preset, 128), tmp_path, normal_convention="both")
    assert set(manifest["maps"]) == {"basecolor", "height", "normal", "normal_dx", "roughness", "metallic", "ao", "orm"}
    assert manifest["maps"]["height"]["bits"] == 16
    assert manifest["maps"]["basecolor"]["colour_space"] == "sRGB"
    for role, info in manifest["maps"].items():
        data = (tmp_path / info["file"]).read_bytes()
        assert hashlib.sha256(data).hexdigest() == info["sha256"]
        assert ("sRGB" in png_io.read_png(tmp_path / info["file"])[1]["chunks"]) == (role == "basecolor")
    orm = png_io.read_png(tmp_path / manifest["maps"]["orm"]["file"])[0]
    for channel, role in enumerate(("ao", "roughness", "metallic")):
        np.testing.assert_array_equal(orm[..., channel], png_io.read_png(tmp_path / manifest["maps"][role]["file"])[0])
    gl = png_io.read_png(tmp_path / manifest["maps"]["normal"]["file"])[0].astype(int)
    dx = png_io.read_png(tmp_path / manifest["maps"]["normal_dx"]["file"])[0].astype(int)
    assert np.abs(gl[..., 1] + dx[..., 1] - 255).max() <= 1
    assert mts.seam_failures(tmp_path, manifest) == []


def test_same_seed_same_bytes_different_seed_different(tmp_path):
    preset = load(PRESETS[0])
    a = mts.export(preset, mts.build(preset, 64), tmp_path / "a")
    b = mts.export(preset, mts.build(preset, 64), tmp_path / "b")
    c = mts.export(preset, mts.build(preset, 64, seed=99), tmp_path / "c")
    assert a == b
    assert a["maps"]["height"]["sha256"] != c["maps"]["height"]["sha256"]


def test_features_do_not_move_with_resolution():
    preset = load(ROOT / "templates" / "presets" / "cracked-mud.json")
    small, large = mts.build(preset, 128)["height"], mts.build(preset, 256)["height"]
    down = 0.25 * (large[0::2, 0::2] + large[1::2, 0::2] + large[0::2, 1::2] + large[1::2, 1::2])
    assert np.corrcoef(small.ravel(), down.ravel())[0, 1] > 0.98


@pytest.mark.parametrize("change, message", [
    (lambda p: p["layers"][0].update(cells=2.5), "whole number"),
    (lambda p: p["layers"][0].update(noise="perlinn"), "noise must be"),
    (lambda p: p["layers"][0].update(extra=1), "unknown keys"),
    (lambda p: p["height"][0].update(layer="nope"), "unknown layer"),
    (lambda p: p["height"][0].update(op="add"), "first step"),
    (lambda p: p["basecolor"].update(ramp=[[0.5, "red"]]), "#rrggbb"),
    (lambda p: p.update(tile_size_m=0), "positive"),
    (lambda p: p["layers"][0].update(octaves=0), "octaves"),
    (lambda p: p["layers"][0].update(basis="wavelet"), "basis"),
    (lambda p: p["layers"][0].update(noise="worley", feature="f3"), "feature"),
    (lambda p: p["layers"][0].update(noise="worley", feature="edge", metric="manhattan"), "euclidean"),
    (lambda p: p["layers"][0].update(warp={"cells": 3}), "strength"),
    (lambda p: p["layers"][0].update(noise="simplex", cells=[4, 3]), "even"),
])
def test_bad_presets_are_refused(change, message):
    preset = copy.deepcopy(load(PRESETS[0]))
    change(preset)
    with pytest.raises(mts.PresetError, match=message):
        mts.validate_preset(preset)


def test_cavity_mask_does_not_depend_on_resolution():
    preset = load(ROOT / "templates" / "presets" / "cracked-mud.json")
    preset["roughness"] = {"value": 0.0, "add": [{"layer": "cavity", "amount": 1.0}]}
    small, large = (mts.build(preset, size)["roughness"].mean() for size in (256, 512))
    assert small > 0.02
    assert large == pytest.approx(small, rel=0.1)


def test_gentle_relief_warns_about_8_bit_normals(tmp_path, capsys):
    steel = str(ROOT / "templates" / "presets" / "brushed-steel.json")
    mts.main([steel, "--size", "512", "--out", str(tmp_path)])
    assert "--normal-bits 16" in capsys.readouterr().err
    measured = load(tmp_path / "manifest.json")["measured"]
    assert measured["normal_levels"] < mts.NORMAL_LEVELS_MIN and measured["metallic_between_share"] == 0


def test_implausible_colours_warn():
    preset = copy.deepcopy(load(ROOT / "templates" / "presets" / "cast-concrete.json"))
    preset["basecolor"]["ramp"] = [[0, "#ffffff"]]
    preset["metallic"] = {"value": 0.5}
    text = " ".join(mts.validate_preset(preset))
    assert "neither 0 nor 1" in text
    preset["metallic"] = {"value": 0.0}
    assert "outside 30..240" in " ".join(mts.validate_preset(preset))


def test_cli_exit_codes(tmp_path):
    good = str(PRESETS[0])
    assert mts.main([good, "--check"]) == 0
    assert mts.main([good, "--size", "64", "--out", str(tmp_path / "x")]) in (0, 1)
    (tmp_path / "bad.json").write_text("{", encoding="utf-8")
    assert mts.main([str(tmp_path / "bad.json"), "--check"]) == 2
    assert mts.main([good]) == 2


def test_schema_lists_the_same_vocabulary_as_the_validator():
    schema = load(ROOT / "templates" / "texture-set.schema.json")
    assert set(schema["properties"]) == mts.TOP_KEYS
    layer = schema["properties"]["layers"]["items"]
    assert set(layer["properties"]) == mts.LAYER_KEYS
    assert set(layer["properties"]["noise"]["enum"]) == set(mts.NOISES)
    assert set(schema["properties"]["height"]["items"]["properties"]["op"]["enum"]) == set(mts.OPS)


@pytest.mark.parametrize("folder", sorted((ROOT / "assets" / "texture-sets").iterdir()), ids=lambda p: p.name)
def test_committed_sets_are_intact_and_seamless(folder):
    manifest = load(folder / "manifest.json")
    for info in manifest["maps"].values():
        assert hashlib.sha256((folder / info["file"]).read_bytes()).hexdigest() == info["sha256"]
    assert mts.seam_failures(folder, manifest) == []
