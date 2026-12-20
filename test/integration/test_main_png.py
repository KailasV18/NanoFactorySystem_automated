"""The PNG height map entry script mains/main_PNG.py (T116)."""
import importlib.util
import json
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

from nanofactorysystem.aerobasic.programs.drawings.lines import HatchingDirection
from nanofactorysystem.devices.coordinate_system import Point2D
from nanofactorysystem.experiment import StructureType
from nanofactorysystem.resin_drop import ellipse_through
from nanofactorysystem.storage import ExperimentStore

MAINS = Path(__file__).parents[2] / "mains"


@pytest.fixture
def main_png(monkeypatch, tmp_path):
    """ mains/main_PNG.py with a 40 x 20 px 16-bit PNG (a 2 µm block in the middle). """

    monkeypatch.syspath_prepend(str(MAINS))  # the script imports main.py from mains/
    monkeypatch.delitem(sys.modules, "main", raising=False)
    spec = importlib.util.spec_from_file_location("main_PNG", MAINS / "main_PNG.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    image = np.zeros((20, 40), dtype=np.uint16)
    image[5:15, 10:30] = 2000  # 2 µm at 0.001 µm per gray value
    png = tmp_path / "block.png"
    assert cv2.imwrite(str(png), image)
    monkeypatch.setattr(module, "PNG", png)
    monkeypatch.setattr(module, "PIXEL_SIZE_UM", 1.0)
    monkeypatch.setattr(module, "HEIGHT_PER_GRAY_UM", 0.001)
    monkeypatch.setattr(module, "SLICE_UM", 0.5)
    return module


def test_structure_from_the_image_settings(main_png):
    height_map = main_png.structure()
    assert (height_map.n_cols, height_map.n_rows) == (40, 20)
    assert (height_map.width, height_map.length) == (40.0, 20.0)
    assert height_map.max_height == pytest.approx(2.0)
    assert height_map.center.Z == -main_png.SUBSTRATE_DEPTH_UM
    assert height_map.objective == main_png.settings.OBJECTIVE
    assert height_map.png_sha256 is not None


def test_default_hatching_keeps_the_fast_moves_on_y(main_png):
    # T220: lines along y in every layer (socket and structure), x only steps between lines
    height_map = main_png.structure()
    assert height_map.hatching_direction == HatchingDirection.X
    assert not height_map.alternating_hatch
    directions = height_map._directions()
    for kind, _, mask in height_map.layers():
        segments = height_map.raster_segments(mask, next(directions), height_map._layer_hatch(kind))
        assert segments
        assert all(start.X == end.X and start.Y != end.Y for start, end in segments)


def test_spec_is_one_ifov_structure_in_the_drop_center(main_png, monkeypatch):
    monkeypatch.setattr(main_png, "CENTER", None)  # the SETTINGS block may hold a lab value (T122)
    spec = main_png.experiment_spec(main_png.structure())
    drop = ellipse_through(main_png.settings.RESIN_EDGES)
    assert spec.name == "png_block"
    assert spec.center == Point2D(round(drop.cx), round(drop.cy))
    assert spec.setup == "IFOV_on" and spec.grid == (1, 1) and not spec.dhm_usage
    assert spec.structure_size_um == 40.0 + main_png.MARGIN_AROUND_UM
    [structure] = spec.structures
    assert structure.name == "block" and structure.structure_type == StructureType.IFOV
    assert structure.power_mw == main_png.POWER_mW


def test_explicit_center(main_png, monkeypatch):
    monkeypatch.setattr(main_png, "CENTER", Point2D(100, 200))
    assert main_png.experiment_spec(main_png.structure()).center == Point2D(100, 200)


def test_preview_only_needs_no_hardware(main_png):
    stats = main_png.run(preview_only=True, dry=True)
    assert stats["layers"] > stats["socket_layers"] > 0
    assert stats["lines"] > 0


def test_script_imports_main_from_any_working_directory(tmp_path):
    # The script puts mains/ on sys.path itself (ModuleNotFoundError: No module named 'main' before)
    import os
    import subprocess
    # the package itself must be importable in the child process, also when it is not installed in the
    # environment that runs the tests (pytest puts the repository on sys.path only for its own process)
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join(filter(None, [str(MAINS.parent), env.get("PYTHONPATH", "")]))
    result = subprocess.run([sys.executable, str(MAINS / "main_PNG.py"), "--help"], cwd=tmp_path,
                            capture_output=True, text=True, timeout=300, env=env)
    assert result.returncode == 0, result.stderr
    assert "--dry-run" in result.stdout


@pytest.mark.slow
def test_dry_run_into_a_substrate(main_png, tmp_path, monkeypatch):
    monkeypatch.setattr(main_png, "SUBSTRATE_LABEL", "TU-26-PNG")
    folder = main_png.run(dry=True, workdir=tmp_path / "dry")
    assert (folder / "experiment.h5").is_file()
    record = ExperimentStore(folder).read()
    assert [s.name for s in record.structures if s.name == "block"] == ["block"]
    assert record.substrate_label == "TU-26-PNG" and folder.parent.name == "TU-26-PNG"
    assert folder.parent.parent == tmp_path / "dry" / "data_root"
    layout = json.loads((folder.parent / "substrate_layout.json").read_text())
    assert [(e["name"], e["state"]) for e in layout["experiments"]] == [("png_block", "done")]
    assert (folder.parent / "substrate_layout.png").is_file()


@pytest.mark.slow
def test_dry_run_without_substrate(main_png, tmp_path, monkeypatch):
    monkeypatch.setattr(main_png, "SUBSTRATE_LABEL", None)
    folder = main_png.run(dry=True, workdir=tmp_path / "dry")
    assert folder.parent == tmp_path / "dry" / "out"
    assert ExperimentStore(folder).read().substrate_label == ""


def test_z_following_settings(main_png, monkeypatch):
    # T274: SLICING_MODE = "z_following" passes the z-following block to HeightMap_IFOV
    # switching the mode is the only change: SLICE_UM (0.5 here) stays the uniform layer height
    monkeypatch.setattr(main_png, "SLICING_MODE", "z_following")
    height_map = main_png.structure()
    assert height_map.is_z_following and height_map.slice_size == 0.35
    assert (height_map.z_method, height_map.min_top_gap, height_map.max_slope) == ("band", 0.1, "auto")
    # one power for socket, planes and tops (no bulk power, maintainer decision 2026-12-20)
    assert {height_map.layer_power(kind) for kind in ("socket", "bulk", "surface")} == {main_png.POWER_mW}
    stats = main_png.run(preview_only=True, dry=True)
    # the preview compares with uniform slicing at SLICE_UM
    assert stats["surface_layers"] >= 1
    assert stats["uniform_comparison"]["slice_size_um"] == main_png.SLICE_UM
    assert height_map.low_columns == "print"  # decision Z5b
    assert (height_map.z_step, height_map.path_mode, height_map.plane_path_mode) == (0.05, "contour", "auto")


def test_default_settings_keep_the_old_modes(main_png, monkeypatch):
    assert main_png.z_following_arguments() == {} and main_png.structure().slicing_mode == "uniform"
    monkeypatch.setattr(main_png, "ADAPTIVE_SLICING", True)
    assert main_png.structure().slicing_mode == "adaptive"


@pytest.mark.slow
def test_z_following_dry_run(main_png, tmp_path, monkeypatch):
    # T274: the whole experiment on simulated hardware with 3D surface layers
    monkeypatch.setattr(main_png, "SUBSTRATE_LABEL", None)
    monkeypatch.setattr(main_png, "SLICING_MODE", "z_following")
    folder = main_png.run(dry=True, workdir=tmp_path / "dry")
    store = ExperimentStore(folder)
    assert "block" in [s.name for s in store.read().structures]
    height_map = main_png.structure()
    surface = [i for i, (kind, _, _) in enumerate(height_map.layers()) if kind == "surface"]
    assert surface
    # layer programs are stored in experiment.h5; a surface layer moves A, B and Z together
    lines = store.read_program("block", surface[0]).splitlines()
    assert any(line.startswith("LINEAR") and " Z" in line and " A" in line for line in lines)
