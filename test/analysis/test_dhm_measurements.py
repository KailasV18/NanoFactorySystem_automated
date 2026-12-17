"""DHM captures of one stored structure, nanofactorysystem.analysis.dhm_measurements (T239)."""
import json
import math
from types import SimpleNamespace

import numpy as np
import pytest

from nanofactorysystem.analysis import dhm_measurements as dm
from nanofactorysystem.analysis import (
    DHM_MEASUREMENT_LOG, MeasurementMode, SampleRegistration, plan_dhm_measurements, read_dhm_measurement_log,
    take_DHM_measurements, take_dhm_measurements,
)
from nanofactorysystem.measurement.plan import PlanSettings, coverage

CENTER = (1000.0, 2000.0)


def fake_record(cell_um=50.0, status="printed"):
    structures = [SimpleNamespace(name="rect", status=status, center_um=(CENTER[0], CENTER[1], 20000.0)),
                  SimpleNamespace(name="lens", status="printed", center_um=(1200.0, 2000.0, 20000.0))]
    corners = [SimpleNamespace(name=f"corner_{p}", position=p, center_um=xy)
               for p, xy in (("TL", (800.0, 1800.0)), ("TR", (1400.0, 1800.0)), ("BR", (1400.0, 2200.0)))]
    return SimpleNamespace(structures=structures, objective={"key": "Zeiss 63x"},
                           parameters={"structure_size_um": cell_um}, materials={"resin": {"name": "SZ2080"}},
                           layout=SimpleNamespace(corners=corners, qrcode_um=(1100.0, 1750.0)))


# ------------------------------------------------------------------ registration
def test_marker_fit_recovers_rotation_and_translation():
    theta, t = math.radians(1.5), np.array([35.0, -12.0])
    r = np.array([[math.cos(theta), -math.sin(theta)], [math.sin(theta), math.cos(theta)]])
    stored = {"TL": (0.0, 0.0), "TR": (600.0, 0.0), "BR": (600.0, 400.0)}
    now = {k: tuple(r @ np.array(v) + t) for k, v in stored.items()}
    registration = SampleRegistration.from_markers(stored, now)
    assert registration.rotation_deg == pytest.approx(1.5, abs=1e-9)
    assert registration.translation_um == pytest.approx(tuple(t), abs=1e-9)
    assert registration.rms_um == pytest.approx(0.0, abs=1e-9) and registration.source == "markers"
    assert registration.apply(stored["BR"]) == pytest.approx(now["BR"], abs=1e-9)


def test_single_marker_is_translation_only_and_residual_limit():
    registration = SampleRegistration.from_markers({"TL": (1.0, 2.0)}, {"TL": (11.0, -3.0)})
    assert registration.rotation_deg == 0.0 and registration.translation_um == (10.0, -5.0)
    with pytest.raises(ValueError, match="residual"):
        SampleRegistration.from_markers({"A": (0, 0), "B": (100, 0)}, {"A": (0, 0), "B": (120, 0)}, max_rms_um=1.0)
    with pytest.raises(ValueError, match="no common marker"):
        SampleRegistration.from_markers({"A": (0, 0)}, {"B": (0, 0)})


def test_experiment_markers_by_position_name_or_qr():
    record = fake_record()
    shift = (5.0, -7.0)
    now = {"TL": (805.0, 1793.0), "corner_TR": (1405.0, 1793.0), "QR": (1105.0, 1743.0)}
    registration = SampleRegistration.from_experiment_markers(record, now)
    assert registration.translation_um == pytest.approx(shift, abs=1e-9)
    assert registration.rotation_deg == pytest.approx(0.0, abs=1e-9)
    with pytest.raises(ValueError, match="unknown markers"):
        SampleRegistration.from_experiment_markers(record, {"XX": (0.0, 0.0)})


# ------------------------------------------------------------------ plan
def test_after_print_small_structure_rings_around_the_stored_centre():
    plan = plan_dhm_measurements(fake_record(), "rect", "after_print", fov_um=85.0, seed=7)
    assert plan.mode == "after_print" and plan.strategy == "ring_first"
    assert plan.registration.is_identity and plan.center_now_um == CENTER
    assert len(plan.positions_now_um) >= 9 and plan.roles[-1] == "center"
    # step 10 % of the field of view, jitter ±1 µm (63x start value)
    offsets = np.asarray(plan.offsets_um)
    assert np.abs(offsets).max() <= 8.5 + 1.0 + 1e-9
    assert plan.group["jitter_seed"] == 7 and plan.n_frames == 10 and plan.footprint_source == "grid_cell"
    again = plan_dhm_measurements(fake_record(), "rect", "after_print", fov_um=85.0, seed=7)
    assert again.positions_now_um == plan.positions_now_um                  # reproduced from the seed
    assert plan.group["structure"]["material"] == {"role": "resin", "name": "SZ2080", "state": "cured_in_resin",
                                                   "surround": "resin"}


def test_large_structure_ring_first_then_inner_with_coverage():
    plan = plan_dhm_measurements(fake_record(), "rect", "after_print", fov_um=85.0, size_um=(200.0, 160.0),
                                 settings=PlanSettings())
    roles = plan.roles
    assert roles[0] == "ring" and "inner" in roles
    assert roles.index("inner") > max(i for i, r in enumerate(roles) if r == "ring")    # ring tiles first
    # every ring tile centre lies on the bounding box of the structure (≈ 50 % substrate)
    for (x, y), role in zip(plan.positions_now_um, roles):
        if role == "ring":
            assert math.isclose(abs(x - CENTER[0]), 100.0) or math.isclose(abs(y - CENTER[1]), 80.0)
    assert coverage(plan.footprint_um, plan.positions_now_um, 85.0, plan.border_band_um) >= 4
    assert plan.footprint_source == "size_um" and plan.seed is None


def test_ring_grid_strategy_with_step_option():
    plan = plan_dhm_measurements(fake_record(), "rect", "after_print", strategy="ring_grid", fov_um=85.0,
                                 size_um=2050.0, settings=PlanSettings(), n_frames=15)
    assert plan.strategy == "ring_grid" and len(plan.positions_now_um) == 1764 and plan.n_frames == 15
    assert plan.roles[:164] == ["ring"] * 164 and plan.group["plan_generator"]["step_um"] == 50.0
    finer = plan_dhm_measurements(fake_record(), "rect", "after_print", strategy="ring_grid", fov_um=85.0,
                                  size_um=200.0, settings=PlanSettings(), strategy_options={"step_um": 25.0})
    assert len(finer.positions_now_um) == 9 * 9 and finer.to_dict()["group"]["plan_generator"]["step_um"] == 25.0
    with pytest.raises(ValueError, match="no option"):
        plan_dhm_measurements(fake_record(), "rect", "after_print", strategy="ring_first", fov_um=85.0,
                              strategy_options={"step_um": 25.0})


def test_after_development_needs_a_registration_and_moves_every_position():
    record = fake_record()
    with pytest.raises(ValueError, match="SampleRegistration"):
        plan_dhm_measurements(record, "rect", "after_development", fov_um=85.0)
    with pytest.raises(ValueError, match="has not moved"):
        plan_dhm_measurements(record, "rect", "after_print", fov_um=85.0,
                              registration=SampleRegistration.from_shift(1.0, 0.0))
    stored = plan_dhm_measurements(record, "rect", "after_print", fov_um=85.0, seed=3)
    moved = plan_dhm_measurements(record, "rect", "after_development", fov_um=85.0, seed=3,
                                  registration=SampleRegistration.from_shift(250.0, -40.0))
    assert np.asarray(moved.positions_now_um) - np.asarray(stored.positions_now_um) == pytest.approx(
        np.tile([250.0, -40.0], (len(stored.positions_now_um), 1)), abs=1e-9)
    assert moved.offsets_um == stored.offsets_um                             # same pattern, other place
    assert moved.group["structure"]["material"]["surround"] == "air"


def test_rotated_registration_keeps_the_pattern_rigid():
    registration = SampleRegistration(rotation_deg=90.0, translation_um=(0.0, 0.0), source="markers")
    plan = plan_dhm_measurements(fake_record(), "rect", "after_development", fov_um=85.0,
                                 registration=registration, settings=PlanSettings())
    assert plan.center_now_um == pytest.approx((-CENTER[1], CENTER[0]))
    distances = np.linalg.norm(np.asarray(plan.offsets_um), axis=1)
    stored = np.asarray(dm.positions_xy(plan.group)) - np.asarray(CENTER)
    assert distances == pytest.approx(np.linalg.norm(stored, axis=1), abs=1e-9)


def test_errors_name_what_exists(test_config):
    record = fake_record()
    with pytest.raises(ValueError, match="structures: \\['lens', 'rect'\\]"):
        plan_dhm_measurements(record, "missing", "after_print")
    with pytest.raises(ValueError, match="unknown measurement mode"):
        plan_dhm_measurements(record, "rect", "after_lunch")
    with pytest.raises(ValueError, match="unknown capture strategy"):
        plan_dhm_measurements(record, "rect", "after_print", strategy="spiral")
    record.parameters = {}
    with pytest.raises(ValueError, match="size_um"):
        plan_dhm_measurements(record, "rect", "after_print")
    # the DHM field of view comes from the objective (63x: 85 µm) when it is not given
    assert plan_dhm_measurements(fake_record(), "rect", "after_print").fov_um == 85.0


def test_single_shot_and_registered_special_mode_and_strategy(monkeypatch):
    monkeypatch.setattr(dm, "_MODES", dict(dm._MODES))
    monkeypatch.setattr(dm, "_STRATEGIES", dict(dm._STRATEGIES))
    single = plan_dhm_measurements(fake_record(), "rect", "after_print", fov_um=85.0, strategy="single_shot",
                                   settings=PlanSettings())
    assert single.positions_now_um == [CENTER] and single.roles == ["single"]

    @dm.register_capture_strategy("cross")
    def cross(footprint, *, fov_um, z_um, structure_id, material, settings, seed, n_frames):
        group = dm.plan_group(footprint, fov_um=fov_um, z_um=z_um, structure_id=structure_id, layer_index=None,
                              material=material, settings=settings, n_frames=n_frames, single_shot=True)
        x, y = dm.positions_xy(group)[0]
        group["positions"] = [{"tile_index": i, "planned_um": {"x": x + dx, "y": y + dy, "z": z_um},
                               "role": "cross", "n_frames": 3} for i, (dx, dy) in enumerate([(0, 0), (5, 0), (0, 5)])]
        return group

    dm.register_measurement_mode(MeasurementMode("remounted_in_resin", "moved, still in resin", True, "resin",
                                                 "cured_in_resin", strategy="cross"))
    with pytest.raises(ValueError, match="exists"):
        dm.register_measurement_mode(MeasurementMode("after_print", "", False, "resin", "cured_in_resin"))
    plan = plan_dhm_measurements(fake_record(), "rect", "remounted_in_resin", fov_um=85.0,
                                 registration=SampleRegistration.from_shift(1.0, 1.0))
    assert plan.strategy == "cross" and plan.n_frames == 3
    assert plan.offsets_um == [(0.0, 0.0), (5.0, 0.0), (0.0, 5.0)]


def test_plot_capture_plan_headless():
    plan = plan_dhm_measurements(fake_record(), "rect", "after_development", fov_um=85.0, size_um=150.0,
                                 registration=SampleRegistration.from_shift(10.0, 0.0), settings=PlanSettings())
    ax = dm.plot_capture_plan(plan)
    assert "after_development" in ax.get_title() and len(ax.patches) == 1 + 2 * len(plan.positions_now_um)
    dm.plot_capture_plan(plan, frame="stored", tiles=False)
    with pytest.raises(ValueError):
        dm.plot_capture_plan(plan, frame="other")


# ------------------------------------------------------------------ capture (fake experiment)
class FakeExperiment:
    def __init__(self, path, recipes=None, dhm=True, fail_after=None):
        self.path = path
        self.dhm_recipes = recipes
        self.record = fake_record()
        self.record.captures = []
        self.calls = []
        self.fail_after = fail_after                  # positions before an exception (None = no failure)
        self.system = SimpleNamespace(dhm_measurement=object() if dhm else None,
                                      current_pos=lambda: {"X": 0.0, "Y": 0.0, "Z": 19990.0})
        self.store = SimpleNamespace(read=self._read, set_series_status=self._set_series_status)

    def _read(self, include_captures=True):
        return self.record

    def _set_series_status(self, capture_ids, status):
        for c in self.record.captures:
            if c.capture_id in capture_ids:
                c.series_status = status

    def status(self):
        return {c.capture_id: getattr(c, "series_status", "") for c in self.record.captures}

    def measure(self, coordinate, *, structure, phase, dhm_image_count, offsets_um, run_id=""):
        self.calls.append((coordinate, structure, phase, dhm_image_count, offsets_um))
        for i in range(len(offsets_um)):
            if self.fail_after is not None and i == self.fail_after:
                raise self.fail_with
            self.record.captures.append(SimpleNamespace(capture_id=f"c{len(self.record.captures)}", kind="dhm",
                                                        run_id=run_id, series_status="running"))


def test_take_measurements_moves_through_measure_and_logs(tmp_path):
    experiment = FakeExperiment(tmp_path)
    experiment.record.captures = [SimpleNamespace(capture_id="old")]
    result = take_DHM_measurements(experiment, "rect", "after_development", fov_um=85.0, seed=1,
                                   registration=SampleRegistration.from_shift(100.0, 50.0), note="first try")
    assert take_DHM_measurements is take_dhm_measurements
    (coordinate, structure, phase, frames, offsets), = experiment.calls
    assert coordinate == pytest.approx({"X": 1.1, "Y": 2.05}) and structure == "rect" and phase == "after"
    assert frames == 10 and offsets == result.plan.offsets_um and len(offsets) >= 9
    assert "old" not in result.capture_ids and len(result.capture_ids) == len(offsets)
    assert result.z_um == 19990.0 and result.plan.group["positions"][0]["planned_um"]["z"] == 19990.0
    entry, = read_dhm_measurement_log(tmp_path)
    start, end = [json.loads(line) for line in (tmp_path / DHM_MEASUREMENT_LOG).read_text("utf-8").splitlines()]
    assert entry == {**start, **end} and start["status"] == "running" and end["status"] == "complete"
    assert entry["run_id"] == result.run_id and result.status == "complete"
    assert entry["positions_done"] == entry["positions_planned"] == len(offsets) and entry["error"] is None
    assert all(experiment.status()[c] == "complete" for c in result.capture_ids)
    assert experiment.status()["old"] == ""                                 # other captures untouched
    assert entry["mode"] == "after_development" and entry["surround"] == "air" and entry["note"] == "first try"
    assert entry["plan"]["registration"]["translation_um"] == [100.0, 50.0]
    assert entry["capture_ids"] == result.capture_ids


@pytest.mark.parametrize("failure, message", [(KeyboardInterrupt(), "interrupted by the operator"),
                                              (RuntimeError("stage error"), "RuntimeError: stage error")])
def test_interrupted_run_is_kept_marked_and_superseded_by_a_complete_one(tmp_path, failure, message):
    """ T249: captures of an aborted run stay, marked 'aborted'; a complete rerun marks them 'superseded'. """
    experiment = FakeExperiment(tmp_path, fail_after=4)
    experiment.fail_with = failure
    with pytest.raises(type(failure)):
        take_dhm_measurements(experiment, "rect", fov_um=85.0, seed=1)
    aborted, = read_dhm_measurement_log(tmp_path)
    assert aborted["status"] == "aborted" and aborted["error"] == message
    assert aborted["positions_done"] == 4 < aborted["positions_planned"]
    assert aborted["capture_ids"] == ["c0", "c1", "c2", "c3"] and set(experiment.status().values()) == {"aborted"}
    assert read_dhm_measurement_log(tmp_path, final_only=True) == []

    # a run in another mode does not replace it; a complete run in the same mode does
    experiment.fail_after = None
    other = take_dhm_measurements(experiment, "rect", "after_development", fov_um=85.0, seed=1,
                                  registration=SampleRegistration.from_shift(1.0, 0.0))
    assert other.superseded_run_ids == [] and experiment.status()["c0"] == "aborted"
    again = take_dhm_measurements(experiment, "rect", fov_um=85.0, seed=1)
    assert again.superseded_run_ids == [aborted["run_id"]]
    status = experiment.status()
    assert [status[c] for c in ("c0", "c1", "c2", "c3")] == ["superseded"] * 4         # kept, marked
    assert all(status[c] == "complete" for c in again.capture_ids + other.capture_ids)
    runs = {e["run_id"]: e for e in read_dhm_measurement_log(tmp_path)}
    assert runs[aborted["run_id"]]["status"] == "superseded"
    assert runs[aborted["run_id"]]["superseded_by"] == again.run_id
    assert runs[aborted["run_id"]]["capture_ids"] == ["c0", "c1", "c2", "c3"]          # ids of the end line kept
    final = read_dhm_measurement_log(tmp_path, final_only=True)
    assert [e["run_id"] for e in final] == [other.run_id, again.run_id]


def test_killed_run_without_end_line_is_superseded_through_the_run_id(tmp_path):
    """ T249: a process that died leaves a 'running' start line; its captures are found by run id. """
    experiment = FakeExperiment(tmp_path)
    first = take_dhm_measurements(experiment, "rect", fov_um=85.0, seed=1)
    lines = (tmp_path / DHM_MEASUREMENT_LOG).read_text("utf-8").splitlines()
    (tmp_path / DHM_MEASUREMENT_LOG).write_text(lines[0] + "\n", encoding="utf-8")   # end line never written
    for c in experiment.record.captures:
        c.series_status = "running"
    killed, = read_dhm_measurement_log(tmp_path)
    assert killed["status"] == "running" and killed["capture_ids"] == []
    again = take_dhm_measurements(experiment, "rect", fov_um=85.0, seed=1)
    assert again.superseded_run_ids == [first.run_id]
    assert all(experiment.status()[c] == "superseded" for c in first.capture_ids)


def test_old_log_lines_without_run_id_stay_complete(tmp_path):
    (tmp_path / DHM_MEASUREMENT_LOG).write_text(json.dumps({"structure": "rect", "mode": "after_print",
                                                            "capture_ids": ["0001"]}) + "\n", encoding="utf-8")
    entry, = read_dhm_measurement_log(tmp_path, final_only=True)
    assert entry["status"] == "complete" and entry["capture_ids"] == ["0001"]


# ------------------------------------------------------------------ T250: captures taken before T249
def store_with_old_captures(folder):
    from nanofactorysystem.storage import CaptureRecord, ExperimentRecord, ExperimentStore, StructureRecord
    store = ExperimentStore.create(folder, ExperimentRecord(
        uuid="0f0e0d0c-0000-4000-8000-000000000250", parameters={"structure_size_um": 50.0},
        user={"key": "Test"}, objective={"key": "Zeiss 63x"}, system={}, software={}))
    for index, name in enumerate(("S1", "S2")):
        store.add_structure(StructureRecord(
            index=index, name=name, type="NORMAL", grid_index=index, corner_position="", axes="XYZ", setup="IFOV_off",
            center_um=(0.0, 0.0, 0.0), reference_um=(0.0, 0.0), power_mw=0.7, structure_class="x", config={},
            layer_files=[], program_file="", layer_order=1, dhm_image_count=1))

    def add(name, phase="after", kind="dhm", run_id=""):
        record = CaptureRecord(kind=kind, structure=name, phase=phase, layer_id=-1, image_index=0, image_count=1,
                               offset_um=(0.0, 0.0), commanded_um=(0.0, 0.0, None), actual_um={},
                               run_id=run_id, series_status="complete" if run_id else "")
        data = np.zeros((4, 4) if kind == "camera" else (1, 4, 4), dtype=np.uint8)
        return store.add_capture(record, data, device={})

    ids = {"S1": [add("S1"), add("S1")], "S2": [add("S2")]}
    add("S1", phase="layer")                    # printing capture: not a measurement run
    add("S1", kind="camera")                    # camera: left alone
    add("S2", run_id="run-new")                 # already in a run
    return store, ids


def test_mark_untracked_captures_as_an_aborted_run(tmp_path):
    folder = tmp_path / "exp"
    store, ids = store_with_old_captures(folder)
    assert dm.untracked_dhm_captures(folder) == ids
    assert dm.untracked_dhm_captures(folder, structures=["S2"]) == {"S2": ids["S2"]}
    with pytest.raises(ValueError, match="unknown measurement mode"):
        dm.mark_untracked_dhm_captures(folder, "after_lunch")
    runs = dm.mark_untracked_dhm_captures(folder, "after_print", note="by hand")
    assert set(runs) == {"S1", "S2"} and len(set(runs.values())) == 2
    status = {c.capture_id: c.series_status for c in store.read().captures}
    assert all(status[c] == "aborted" for c in ids["S1"] + ids["S2"])
    assert sorted(status.values()).count("aborted") == 3 and "complete" in status.values()
    entries = {e["structure"]: e for e in read_dhm_measurement_log(folder)}
    assert entries["S1"]["status"] == "aborted" and entries["S1"]["mode"] == "after_print"
    assert entries["S1"]["capture_ids"] == ids["S1"] and entries["S1"]["run_id"] == runs["S1"]
    assert read_dhm_measurement_log(folder, final_only=True) == []
    assert dm.untracked_dhm_captures(folder) == {}                          # marked once only
    assert dm.mark_untracked_dhm_captures(folder, "after_print") == {}
    assert len(read_dhm_measurement_log(folder)) == 2


def test_take_measurements_refuses_without_dhm_or_with_a_group_recipe(tmp_path):
    from nanofactorysystem.measurement import DhmRecipe, RecipeSet
    with pytest.raises(RuntimeError, match="without the DHM"):
        take_dhm_measurements(FakeExperiment(tmp_path, dhm=False), "rect", fov_um=85.0)
    grouped = RecipeSet(default=DhmRecipe(mode="products", group={"fov_um": 85.0, "size_um": [50.0, 50.0]}))
    with pytest.raises(ValueError, match="own group"):
        take_dhm_measurements(FakeExperiment(tmp_path, recipes=grouped), "rect", fov_um=85.0)
    with pytest.raises(ValueError, match="'off'"):
        take_dhm_measurements(FakeExperiment(tmp_path, recipes=RecipeSet(default=DhmRecipe(mode="off"))), "rect",
                              fov_um=85.0)
    assert read_dhm_measurement_log(tmp_path) == []


# ------------------------------------------------------------------ dry run
@pytest.mark.slow
def test_capture_progress_text():
    from nanofactorysystem.experiment import CaptureProgress

    info = CaptureProgress("S1_a", "after", 3, 12, 20, 31.4, 94.2)
    assert info.text() == "position 3 / 12 of S1_a: 20 frames, 31 s, about 94 s left"


def test_dry_run_after_print_and_after_development(test_config, dummy_backend, no_sleep, tmp_path, caplog):
    import matplotlib
    matplotlib.use("Agg")
    from nanofactorysystem.aerobasic.programs.drawings.lines import Rectangle3D
    from nanofactorysystem.devices.coordinate_system import Point2D, Point3D
    from nanofactorysystem.experiment_spec import ExperimentSpec, StructureSpec, run_experiment
    from nanofactorysystem.storage import ExperimentStore

    spec = ExperimentSpec(name="dhm_measurements", objective="Zeiss 20x", center=Point2D(1310, 19500), grid=(1, 1),
                          skip_corner=True, dhm_usage=True,
                          structures=[StructureSpec("rect", Rectangle3D(Point3D(0, 0, -1), 20, 20, 2, hatch_size=2.0,
                                                                        slice_size=1.0, velocity=1000,
                                                                        acceleration=500))])
    folder = run_experiment(spec, user="Test", resin_edges=[[5720, 22330], [-3333, 22420], [1660, 17212],
                                                            [1200, 27190]],
                            path=tmp_path / "out", backend=dummy_backend, plane=dummy_backend.world.sample.plane(),
                            show_plot=False)
    seen = []
    with caplog.at_level("INFO"):
        printed = take_dhm_measurements(folder, "rect", "after_print", backend=dummy_backend, seed=11, n_frames=2,
                                        progress=seen.append)
    # T255: one progress report and one log line per position
    n = len(printed.plan.positions_now_um)
    assert [p.done for p in seen] == list(range(1, n + 1)) and {p.total for p in seen} == {n}
    assert {p.frames for p in seen} == {2} and seen[-1].remaining_s == 0
    assert sum(f"/ {n} of rect: 2 frames" in r.getMessage() for r in caplog.records) == n
    shift = SampleRegistration.from_shift(30.0, -20.0)
    developed = take_dhm_measurements(folder, "rect", "after_development", backend=dummy_backend, seed=11,
                                      n_frames=2, registration=shift)

    captures = {c.capture_id: c for c in ExperimentStore.open(folder).read().captures}
    for result in (printed, developed):
        dhm = [captures[i] for i in result.capture_ids if captures[i].kind == "dhm"]
        assert len(dhm) == len(result.plan.positions_now_um) >= 9
        assert {c.phase for c in dhm} == {"after"} and {c.image_count for c in dhm} == {2}
        for capture, (x, y) in zip(sorted(dhm, key=lambda c: c.image_index), result.plan.positions_now_um):
            assert capture.commanded_um[0] == pytest.approx(x, abs=1e-3)
            assert capture.commanded_um[1] == pytest.approx(y, abs=1e-3)
            # T243: the axes are read again after the series (no drift on the dummy stage)
            assert capture.actual_end_um["X"] == pytest.approx(capture.actual_um["X"], abs=1e-6)
    moved = np.asarray(developed.plan.positions_now_um) - np.asarray(printed.plan.positions_now_um)
    assert moved == pytest.approx(np.tile([30.0, -20.0], (len(moved), 1)), abs=1e-9)
    assert [e["mode"] for e in read_dhm_measurement_log(folder)] == ["after_print", "after_development"]
    # the experiment printed with the DHM: the OPL position of the print is reused, exposure optimised once
    setups = [e["dhm"] for e in read_dhm_measurement_log(folder)]
    assert [d["opl_source"] for d in setups] == ["stored", "stored"] and setups[0]["exposure_optimized"]


def test_enable_dhm_keeps_the_rest():
    sys_args = {"dhm": {"usage": False, "x": 1}, "layer": {"a": 2}}
    enabled = dm.enable_dhm(sys_args)
    assert enabled == {"dhm": {"usage": True, "x": 1}, "layer": {"a": 2}} and sys_args["dhm"]["usage"] is False
    assert dm.enable_dhm(None) == {"dhm": {"usage": True}}
    service = {"dhm_service": {"usage": True}}
    assert dm.enable_dhm(service) == service                                  # the service setting stays


@pytest.mark.slow
def test_structure_printed_without_the_dhm_is_measured(test_config, dummy_backend, no_sleep, tmp_path):
    """ T246: the DHM is switched on for the captures; no stored OPL position → OPL scan once; file unchanged. """
    import matplotlib
    matplotlib.use("Agg")
    from nanofactorysystem.aerobasic.programs.drawings.lines import Rectangle3D
    from nanofactorysystem.devices.coordinate_system import Point2D, Point3D
    from nanofactorysystem.experiment_spec import ExperimentSpec, StructureSpec, run_experiment
    from nanofactorysystem.storage import ExperimentStore

    rect = Rectangle3D(Point3D(0, 0, -1), 20, 20, 2, hatch_size=2.0, slice_size=1.0, velocity=1000, acceleration=500)
    spec = ExperimentSpec(name="no_dhm", objective="Zeiss 20x", center=Point2D(1310, 19500), grid=(1, 1),
                          skip_corner=True, dhm_usage=False, structures=[StructureSpec("rect", rect)])
    folder = run_experiment(spec, user="Test", resin_edges=[[5720, 22330], [-3333, 22420], [1660, 17212],
                                                            [1200, 27190]],
                            path=tmp_path / "out", backend=dummy_backend, plane=dummy_backend.world.sample.plane(),
                            show_plot=False)
    record = ExperimentStore.open(folder).read()
    assert not record.parameters["dhm_usage"] and not [c for c in record.captures if c.kind == "dhm"]
    assert record.opl_scan is None

    with dm.open_for_measurement(folder, backend=dummy_backend) as experiment:
        first = take_dhm_measurements(experiment, "rect", "after_print", seed=2, n_frames=2)
        second = take_dhm_measurements(experiment, "rect", "after_print", seed=3, n_frames=2, strategy="single_shot")
    after = ExperimentStore.open(folder).read()
    assert len([c for c in after.captures if c.kind == "dhm"]) == len(first.plan.positions_now_um) + 1
    assert not after.parameters["dhm_usage"] and after.system["sys_args"]["dhm"]["usage"] is False   # file unchanged
    log = read_dhm_measurement_log(folder)
    assert log[0]["dhm"]["opl_source"] == "scan" and log[0]["dhm"]["exposure_optimized"]
    assert log[1]["dhm"]["reused"] and log[1]["dhm"]["opl_motor_um"] == log[0]["dhm"]["opl_motor_um"]
    # a folder works the same way (the function opens it with the DHM itself)
    third = take_dhm_measurements(folder, "rect", "after_print", seed=4, n_frames=2, strategy="single_shot",
                                  backend=dummy_backend, opl_motor_um=1500.0)
    assert len(third.capture_ids) == 1 and read_dhm_measurement_log(folder)[-1]["dhm"]["opl_source"] == "given"
