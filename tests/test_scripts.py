import json
import os
import shlex
import shutil
import subprocess
import sys

import numpy as np
import pytest

import noise
import png_io
from conftest import ROOT

SCRIPTS = sorted(p for p in (ROOT / "scripts").glob("*.py") if p.name != "validate.py")
EXAMPLES = sorted((ROOT / "examples").glob("*/*.py"))


def run(*args):
    return subprocess.run([sys.executable, *map(str, args)], capture_output=True, text=True)


@pytest.mark.parametrize("script", SCRIPTS + EXAMPLES, ids=lambda p: p.name)
def test_help_exits_zero(script):
    done = run(script, "--help")
    assert done.returncode == 0, done.stderr
    assert "usage" in done.stdout


def test_noise_cli(tmp_path):
    done = run(ROOT / "scripts" / "noise.py", "fbm", "--size", 64, "--octaves", 9, "--out", tmp_path / "n.png")
    assert done.returncode == 0 and "alias" in done.stderr
    assert png_io.read_png(tmp_path / "n.png")[1]["bits"] == 16
    assert run(ROOT / "scripts" / "noise.py", "simplex", "--cells", 3, "--out", tmp_path / "s.png").returncode == 2


def test_basic_example(tmp_path):
    done = run(ROOT / "examples" / "basic" / "marble.py", "--size", 128, "--out", tmp_path / "m.png")
    assert done.returncode == 0, done.stdout + done.stderr


def test_intermediate_example(tmp_path):
    done = run(ROOT / "examples" / "intermediate" / "panel_height.py", "--size", 256, "--out", tmp_path)
    assert done.returncode == 0, done.stderr
    done = run(ROOT / "scripts" / "maps.py", "all", tmp_path / "panel_height.png", "--tile-size", 0.6,
               "--amplitude", 0.006, "--out", tmp_path)
    assert done.returncode == 0, done.stderr
    done = run(ROOT / "scripts" / "seam_test.py", tmp_path / "panel_height.png", tmp_path / "normal_gl.png")
    assert done.returncode == 0, done.stdout


def test_advanced_example_on_a_stand_in_set(tmp_path):
    u, v = noise.grid(128)
    height = 1 - np.clip(noise.worley(u * 8, v * 8, 8)["f1"], 0, 1)
    source = tmp_path / "in"
    source.mkdir()
    arrays = {"basecolor": png_io.quantise(np.stack([height * 0.3 + 0.2] * 3, axis=2), 8),
              "height": png_io.quantise(height, 16), "roughness": png_io.quantise(np.full(u.shape, 0.5), 8),
              "metallic": png_io.quantise(np.zeros(u.shape), 8),
              "normal": png_io.quantise(np.broadcast_to([0.5, 0.5, 1.0], (128, 128, 3)), 8)}
    manifest = {"name": "stand-in", "tile_size_m": 0.25, "height_amplitude_m": 0.0012, "maps": {}}
    for role, array in arrays.items():
        png_io.write_png(source / f"{role}.png", array)
        manifest["maps"][role] = {"file": f"{role}.png"}
    (source / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    done = run(ROOT / "examples" / "advanced" / "worn_leather.py", "--set", source, "--out", tmp_path / "out")
    assert done.returncode == 0, done.stdout + done.stderr
    assert (tmp_path / "out" / "worn_roughness_mip3.png").is_file()


def blender_command():
    """BLENDER_CMD may hold a whole command (for example a wrapper script), BLENDER an executable."""
    if os.environ.get("BLENDER_CMD"):
        return shlex.split(os.environ["BLENDER_CMD"])
    found = os.environ.get("BLENDER") or shutil.which("blender")
    return [found] if found else None


@pytest.mark.skipif(blender_command() is None, reason="Blender not on PATH and neither BLENDER nor BLENDER_CMD set")
def test_blender_bake_and_cross_check(tmp_path):
    def blender(*args):
        command = blender_command() + ["-b", "-t", "4", "--python-exit-code", "1", "--python",
                                       str(ROOT / "scripts" / "blender_bake.py"), "--", *map(str, args)]
        return subprocess.run(command, capture_output=True, text=True, timeout=3600)

    done = blender("--out", tmp_path / "bake", "--size", 128, "--samples", 4, "--cells", 6)
    assert done.returncode == 0, done.stdout[-3000:] + done.stderr[-3000:]
    manifest = json.loads((tmp_path / "bake" / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["maps"]["height"]["bits"] == 16
    done = blender("--mode", "verify", "--out", tmp_path / "v", "--size", 128, "--samples", 4)
    assert done.returncode == 0, done.stdout[-3000:] + done.stderr[-3000:]
    report = json.loads((tmp_path / "v" / "verify.json").read_text(encoding="utf-8"))
    assert report["normal"]["mean_angle_deg"] < 1.5
    assert report["normal"]["mean_angle_if_green_flipped_deg"] > 5 * report["normal"]["mean_angle_deg"]
    assert report["ao"]["mean_abs_error"] < 0.02
