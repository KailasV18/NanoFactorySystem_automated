"""Capture-position plan generator (T85): coverage, ring anchoring, reproducibility."""
import json
from pathlib import Path

import pytest

import numpy as np

from nanofactorysystem.measurement import (PlanSettings, background_group, coverage, default_jitter_um, dhm_fov_um,
                                           plan_grid, plan_group, positions_xy)
from nanofactorysystem.measurement.plan import _samples

CONTRACTS = Path(__file__).parents[1] / "storage" / "data" / "contracts"
MATERIAL = json.loads((CONTRACTS / "GroupSpec.example.json").read_text("utf-8"))["structure"]["material"]
FOV_63X = dhm_fov_um(0.0869, 1024)  # ≈ 89 µm


def square(cx, cy, side):
    h = side / 2
    return [[[cy - h, cx - h], [cy + h, cx - h], [cy + h, cx + h], [cy - h, cx + h]]]


def plan(footprint, **kwargs):
    kwargs.setdefault("settings", PlanSettings())
    return plan_group(footprint, fov_um=FOV_63X, z_um=32.5, structure_id="s", layer_index=4, material=MATERIAL,
                      created_utc="2026-12-02T00:00:00Z", **kwargs)


def test_small_structure_gets_nine_positions_ring_first():
    group = plan(square(1200, 850, 20))
    assert group["group_kind"] == "layer" and len(group["positions"]) == 9
    assert [p["role"] for p in group["positions"]] == ["ring"] * 8 + ["center"]
    assert group["positions"][-1]["planned_um"] == {"x": 1200.0, "y": 850.0, "z": 32.5}
    step = 0.1 * FOV_63X
    xs = sorted({round(x, 6) for x, _ in positions_xy(group)})
    assert xs == pytest.approx([1200 - step, 1200, 1200 + step])
    assert all(p["n_frames"] == 10 for p in group["positions"])
    assert group["stitching"] == {"min_positions": 9, "min_coverage": 4, "min_overlap_um": 23.0,
                                  "border_band_um": 6.5, "unwrap": "fast2d"}
    assert coverage(square(1200, 850, 20), positions_xy(group), FOV_63X, 6.5) == 9


def test_more_positions_add_a_second_ring():
    group = plan(square(0, 0, 5), settings=PlanSettings(min_positions=20))
    roles = [p["role"] for p in group["positions"]]
    assert len(roles) == 25 and roles[:16] == ["ring"] * 16 and roles[16:24] == ["inner"] * 8


def test_large_structure_ring_on_the_border_and_min_coverage():
    footprint = square(0, 0, 300)
    group = plan(footprint)
    ring = [p for p in group["positions"] if p["role"] == "ring"]
    for p in ring:  # every ring tile centre lies on the bounding box: ≈ 50 % substrate
        x, y = p["planned_um"]["x"], p["planned_um"]["y"]
        assert min(abs(abs(x) - 150), abs(abs(y) - 150)) < 1e-6
    roles = [p["role"] for p in group["positions"]]
    assert roles.index("inner") > roles.index("ring") and roles[-1] == "extra"
    assert coverage(footprint, positions_xy(group), FOV_63X, 6.5) >= 4
    step = FOV_63X - 23.0
    neighbours = [ring[i + 1]["planned_um"]["x"] - ring[i]["planned_um"]["x"] for i in range(3)]
    assert all(0 < d <= step + 1e-9 for d in neighbours)


def test_overlap_follows_the_border_band():
    assert PlanSettings(border_band_um=10).overlap_um() == 30.0
    assert PlanSettings(border_band_um=1, min_overlap_um=40).overlap_um() == 40.0
    with pytest.raises(ValueError, match="no step"):
        plan_group(square(0, 0, 500), fov_um=20, z_um=0, structure_id="s", layer_index=0, material=MATERIAL)


def test_jitter_is_reproducible_from_the_seed():
    settings = PlanSettings(jitter_um=default_jitter_um("Zeiss 63x"))
    a = plan(square(0, 0, 300), settings=settings, seed=7)
    b = plan(square(0, 0, 300), settings=settings, seed=7)
    c = plan(square(0, 0, 300), settings=settings, seed=8)
    plain = plan(square(0, 0, 300))
    assert a == b and a["jitter_seed"] == 7 and a["positions"] != c["positions"]
    for jittered, exact in zip(positions_xy(a), positions_xy(plain)):
        assert abs(jittered[0] - exact[0]) <= 1.0 and abs(jittered[1] - exact[1]) <= 1.0
    assert plain["jitter_seed"] is None
    assert default_jitter_um("Zeiss 20x") == 3.0


def test_single_shot_and_background_group():
    single = plan(square(5, 6, 300), single_shot=True, n_frames=1, exposure_us=120.0)
    assert single["group_kind"] == "single"
    assert single["positions"] == [{"tile_index": 0, "planned_um": {"x": 5.0, "y": 6.0, "z": 32.5},
                                    "role": "single", "n_frames": 1, "exposure_us": 120.0}]
    group = plan(square(0, 0, 20))
    background = background_group(group, created_utc="t")
    assert background["group_kind"] == "background" and background["positions"] == group["positions"]
    assert group["group_kind"] == "layer"  # not changed


def test_l_shaped_footprint_is_covered():
    footprint = [[[0, 0], [200, 0], [200, 60], [60, 60], [60, 200], [0, 200]]]  # [y, x]
    group = plan(footprint)
    assert coverage(footprint, positions_xy(group), FOV_63X, 6.5) >= 4


def test_matches_the_contract_when_dhmconnect_is_installed():
    schemas = pytest.importorskip("dhmconnect.schemas")
    schemas.validate(plan(square(0, 0, 300), seed=3, settings=PlanSettings(jitter_um=1.0)), "GroupSpec")


# ------------------------------------------------------------------ T248: fixed raster, fast coverage
def grid(footprint, step_um=50.0, fov_um=85.0, **kwargs):
    kwargs.setdefault("settings", PlanSettings())
    return plan_grid(footprint, fov_um=fov_um, step_um=step_um, z_um=32.5, structure_id="s", layer_index=None,
                     material=MATERIAL, created_utc="2026-12-15T00:00:00Z", **kwargs)


def test_ring_grid_of_a_2050_um_structure_has_1764_positions_ring_first():
    footprint = square(0, 0, 2050)
    group = grid(footprint, n_frames=15)
    roles = [p["role"] for p in group["positions"]]
    assert len(roles) == 42 * 42 and roles.count("ring") == 4 * 41 and roles.count("inner") == 40 * 40
    assert roles.index("inner") == roles.count("ring")                      # the whole ring comes first
    xy = np.asarray(positions_xy(group))
    ring = xy[:164]
    assert np.all(np.isclose(np.abs(ring).max(axis=1), 1025.0))             # ring centres on the bounding box
    assert len({tuple(p) for p in xy.round(6)}) == len(xy)                  # no position twice
    assert group["positions"][0]["n_frames"] == 15
    generator = group["plan_generator"]
    assert generator["strategy"] == "ring_grid" and generator["step_um"] == 50.0
    assert np.allclose(generator["pitch_um"], 2050 / 41)
    assert group["stitching"]["min_coverage"] == 1
    assert np.isclose(group["stitching"]["min_overlap_um"], 85.0 - 2050 / 41)
    assert coverage(footprint, xy, 85.0, 6.5) >= 1


def test_ring_grid_pitch_is_shortened_to_reach_the_edge_and_jitter_is_seeded():
    group = grid(square(0, 0, 120), step_um=50.0)                           # 120 / 50 → 3 steps of 40 µm
    xy = np.asarray(positions_xy(group))
    assert len(xy) == 16 and [p["role"] for p in group["positions"]].count("ring") == 12
    assert np.allclose(group["plan_generator"]["pitch_um"], 40.0)
    a = grid(square(0, 0, 120), seed=3, settings=PlanSettings(jitter_um=1.0))
    b = grid(square(0, 0, 120), seed=3, settings=PlanSettings(jitter_um=1.0))
    assert positions_xy(a) == positions_xy(b) and a["jitter_seed"] == 3
    assert np.abs(np.asarray(positions_xy(a)) - xy).max() <= 1.0 + 1e-9
    one = grid(square(0, 0, 0.0))                                           # a point: one position
    assert len(one["positions"]) == 1


def test_ring_grid_refuses_a_step_without_overlap():
    with pytest.raises(ValueError, match="no overlap"):
        grid(square(0, 0, 500), step_um=72.0)                               # usable field 85 − 2 × 6.5 = 72 µm
    with pytest.raises(ValueError, match="positive"):
        grid(square(0, 0, 500), step_um=0.0)


def _coverage_loop(footprint, positions, fov_um, border_band_um, step=None):
    """ The former coverage(): one pass over all raster cells per position. """
    x, y = _samples(footprint, step or fov_um / 20.0)
    half = fov_um / 2.0 - border_band_um
    counts = np.zeros(len(x), dtype=int)
    for px, py in positions:
        counts += (np.abs(x - px) <= half + 1e-9) & (np.abs(y - py) <= half + 1e-9)
    return int(counts.min()) if len(x) else 0


@pytest.mark.parametrize("footprint", [square(0, 0, 300), square(5, -3, 60),
                                       [[[0, 0], [200, 0], [200, 60], [60, 60], [60, 200], [0, 200]]]])
def test_fast_coverage_equals_the_former_loop(footprint):
    rng = np.random.default_rng(1)
    for positions in (positions_xy(plan(footprint)), rng.uniform(-50, 250, size=(40, 2)), [(1e4, 1e4)], []):
        assert coverage(footprint, positions, FOV_63X, 6.5) == _coverage_loop(footprint, positions, FOV_63X, 6.5)
