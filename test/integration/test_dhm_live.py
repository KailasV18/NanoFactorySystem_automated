"""Live view of the DHM hologram (T237): spectrum analysis and a headless dry run against the simulated DHM."""
import importlib.util
import json
from pathlib import Path

import numpy as np
import pytest

SCRIPT = Path(__file__).parents[2] / "mains" / "lab_checks" / "dhm_live.py"


@pytest.fixture
def live():
    spec = importlib.util.spec_from_file_location("dhm_live", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _fringes(fx=40, fy=-25, shape=(256, 320), mean=100.0, amplitude=60.0):
    h, w = shape
    y, x = np.mgrid[0:h, 0:w]
    return mean + amplitude * np.cos(2 * np.pi * (fx * x / w + fy * y / h))


def test_first_order_and_modulation_of_synthetic_fringes(live):
    holo = _fringes()
    stats = live.analyse(holo, dc_radius=10)
    assert (abs(stats["first_order_px"][0]), abs(stats["first_order_px"][1])) == (40, 25)
    assert stats["first_order_px"][0] * stats["first_order_px"][1] < 0  # same direction as (40, -25)
    assert stats["modulation"] == pytest.approx(0.6, abs=0.02)  # amplitude / mean
    flat = live.analyse(np.full((256, 320), 100.0), dc_radius=10)
    assert flat["modulation"] < 0.01


def test_overflow_pixels_are_counted(live):
    holo = np.zeros((64, 64), dtype=np.uint8)
    holo[:3, :4] = 255
    assert live.analyse(holo, dc_radius=4)["overflow"] == 12


def test_frame_is_a_colour_image_in_both_views(live):
    holo = _fringes().clip(0, 255).astype(np.uint8)
    for spectrum in (False, True):
        image, stats = live.frame(holo, dc_radius=10, spectrum=spectrum)
        assert image.ndim == 3 and image.shape[2] == 3 and image.dtype == np.uint8
        assert stats["overflow"] == 0


def test_dry_run_sets_the_motor_and_saves(live, test_config, dummy_backend, tmp_path):
    out = tmp_path / "live"
    frames = live.main(["--dry-run", "--user", "Test", "--motor", "900", "--frames", "3", "--no-window",
                        "--save", "--out", str(out)], backend=dummy_backend)
    assert len(frames) == 3 and all(f["motor_um"] == pytest.approx(900.0) for f in frames)
    saved = sorted(p.suffix for p in out.iterdir())
    assert saved == [".json", ".npy", ".png"]
    data = json.loads(next(out.glob("*.json")).read_text(encoding="utf-8"))
    assert data["motor_um"] == pytest.approx(900.0) and "modulation" in data
    assert np.load(next(out.glob("*.npy"))).ndim == 2


def test_modulation_peaks_at_the_simulated_opl_optimum(live, test_config, dummy_backend):
    optimum = dummy_backend.world.opl_optimum
    near = live.main(["--dry-run", "--user", "Test", "--motor", str(optimum), "--frames", "1", "--no-window"],
                     backend=dummy_backend)[0]
    far = live.main(["--dry-run", "--user", "Test", "--motor", str(optimum + 1500), "--frames", "1",
                     "--no-window"], backend=dummy_backend)[0]
    assert near["modulation"] > 3 * far["modulation"]


def test_curve_summary_and_csv(live, tmp_path):
    rows = [{"motor_um": m, "contrast": c, "modulation": v, "overflow": 0, "mean": 100.0}
            for m, c, v in ((1600.0, 0.2, 0.10), (1610.0, 0.5, 0.30), (1620.0, 0.4, 0.45), (1630.0, 0.1, 0.20))]
    summary = live.curve_summary(rows)
    assert summary == {"contrast_max_um": 1610.0, "modulation_max_um": 1620.0, "difference_um": 10.0}
    assert live.curve_summary([])["difference_um"] is None
    stem = live.save_curve(rows, tmp_path, {"motor_before_um": 1615.0})
    lines = stem.with_suffix(".csv").read_text(encoding="utf-8").splitlines()
    assert lines[0] == "motor_um,contrast,modulation,overflow,mean" and len(lines) == 5
    assert json.loads(stem.with_suffix(".json").read_text(encoding="utf-8"))["motor_before_um"] == 1615.0


def test_dry_run_motor_scan_and_curve(live, test_config, dummy_backend, tmp_path):
    out = tmp_path / "live"
    frames = live.main(["--dry-run", "--user", "Test", "--scan", "--curve", "800", "1000", "50", "--frames", "1",
                        "--no-window", "--out", str(out)], backend=dummy_backend)
    csv = next(out.glob("opl_curve_*.csv")).read_text(encoding="utf-8").splitlines()
    assert len(csv) == 1 + 5                                                   # 800, 850, …, 1000
    summary = json.loads(next(out.glob("opl_curve_*.json")).read_text(encoding="utf-8"))
    assert frames[0]["motor_um"] == pytest.approx(summary["modulation_max_um"])   # motor at the modulation max
    assert 800.0 <= summary["contrast_max_um"] <= 1000.0
