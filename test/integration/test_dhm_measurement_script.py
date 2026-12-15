"""Script mains/dhm_measurements.py: DHM captures of the printed structures of an experiment (T244)."""
import importlib.util
from pathlib import Path
from types import SimpleNamespace

import pytest

MAINS = Path(__file__).parents[2] / "mains"


@pytest.fixture
def script(monkeypatch):
    monkeypatch.syspath_prepend(str(MAINS))
    spec = importlib.util.spec_from_file_location("dhm_measurements_script", MAINS / "dhm_measurements.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def fake_record():
    structures = [SimpleNamespace(name=n, type=t, status=s, index=i) for i, (n, t, s) in enumerate([
        ("corner_TL", "CORNER", "printed"), ("qrcode", "QRCODE", "printed"), ("rect_b", "NORMAL", "printed"),
        ("rect_a", "IFOV", "printed"), ("rect_c", "NORMAL", "failed")])]
    corners = [SimpleNamespace(name="corner_TL", position="TL", center_um=(0.0, 0.0))]
    return SimpleNamespace(structures=structures, layout=SimpleNamespace(corners=corners, qrcode_um=None))


def test_default_selection_is_every_printed_structure_without_markers(script):
    record = fake_record()
    assert script.select_structures(record) == ["rect_b", "rect_a"]          # print order, failed left out
    assert script.select_structures(record, ["rect_c"]) == ["rect_c"]        # explicit names are taken as given
    with pytest.raises(ValueError, match="not in the experiment"):
        script.select_structures(record, ["nope"])


def test_registration_follows_the_mode(script):
    record = fake_record()
    assert script.registration_from_settings(record, "after_print") is None
    with pytest.raises(ValueError, match="has not moved"):
        script.registration_from_settings(record, "after_print", shift_um=(1.0, 0.0))
    with pytest.raises(ValueError, match="exactly one"):
        script.registration_from_settings(record, "after_development")
    shifted = script.registration_from_settings(record, "after_development", shift_um=(5.0, -2.0))
    assert shifted.translation_um == (5.0, -2.0)
    marker = script.registration_from_settings(record, "after_development", markers_now_um={"TL": (3.0, 4.0)})
    assert marker.translation_um == pytest.approx((3.0, 4.0)) and marker.source == "markers"



def test_command_line_structures_override_the_setting(script, monkeypatch):
    calls = []
    record = lambda path, **kwargs: calls.append((path, kwargs))
    monkeypatch.setattr(script, "STRUCTURES", ["from_setting"])
    script.main(["--experiment", "exp", "--structures", "S1_a", "S2", "--plan-only"], run_function=record)
    script.main(["--experiment", "exp"], run_function=record)
    script.main(["--experiment", "exp", "--structures", "S3", "--dry-run"], dry_run_function=record)
    assert calls == [(Path("exp"), {"structures": ["S1_a", "S2"], "plan_only": True}),
                     (Path("exp"), {"structures": ["from_setting"], "plan_only": False}),
                     (Path("exp"), {"structures": ["S3"]})]
    monkeypatch.setattr(script, "EXPERIMENT_PATH", "")
    with pytest.raises(SystemExit):
        script.main([], run_function=record)
    marks = []
    script.main(["--experiment", "exp", "--structures", "S1", "--mark-aborted"], run_function=record,
                mark_function=lambda path, **kwargs: marks.append((path, kwargs)))
    assert marks == [(Path("exp"), {"structures": ["S1"]})] and len(calls) == 3      # nothing measured


def test_mark_aborted_asks_first_and_marks_once(script, tmp_path):
    """ T250: --mark-aborted lists the captures taken before T249, asks, marks them as an aborted run. """
    spec = importlib.util.spec_from_file_location(
        "analysis_dhm_measurement_tests", Path(__file__).parents[1] / "analysis" / "test_dhm_measurements.py")
    helpers = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(helpers)
    store_with_old_captures = helpers.store_with_old_captures
    from nanofactorysystem.analysis import read_dhm_measurement_log

    folder = tmp_path / "exp"
    store, ids = store_with_old_captures(folder)
    assert script.mark_aborted(folder, confirm=lambda message: False) == {}
    assert read_dhm_measurement_log(folder) == []                              # cancelled: nothing marked
    questions = []
    runs = script.mark_aborted(folder, structures=["S1"], confirm=lambda m: questions.append(m) or True)
    assert list(runs) == ["S1"] and "after_print" in questions[0]
    assert {c.capture_id: c.series_status for c in store.read().captures if c.capture_id in ids["S1"]} == \
        dict.fromkeys(ids["S1"], "aborted")
    assert script.mark_aborted(folder, structures=["S1"], ask=False) == {}    # already marked

@pytest.mark.slow
def test_plan_only_cancel_and_capture_on_a_dry_run(script, test_config, dummy_backend, no_sleep, tmp_path):
    import matplotlib
    matplotlib.use("Agg")
    from nanofactorysystem.aerobasic.programs.drawings.lines import Rectangle3D
    from nanofactorysystem.devices.coordinate_system import Point2D, Point3D
    from nanofactorysystem.experiment_spec import ExperimentSpec, StructureSpec, run_experiment
    from nanofactorysystem.storage import ExperimentStore

    rect = Rectangle3D(Point3D(0, 0, -1), 20, 20, 2, hatch_size=2.0, slice_size=1.0, velocity=1000, acceleration=500)
    spec = ExperimentSpec(name="script", objective="Zeiss 20x", center=Point2D(1310, 19500), grid=(1, 1),
                          skip_corner=True, dhm_usage=True, structures=[StructureSpec("rect", rect)])
    folder = run_experiment(spec, user="Test", resin_edges=[[5720, 22330], [-3333, 22420], [1660, 17212],
                                                            [1200, 27190]],
                            path=tmp_path / "out", backend=dummy_backend, plane=dummy_backend.world.sample.plane(),
                            show_plot=False)

    def dhm_count():
        return sum(c.kind == "dhm" for c in ExperimentStore.open(folder).read().captures)

    before = dhm_count()
    plans = script.run(folder, plan_only=True, seed=5, n_frames=2)
    assert [p.structure for p in plans] == ["rect"] and (folder / "dhm_plans" / "rect_after_print.png").exists()
    # T248: default strategy is the fixed raster with ≤ 50 µm pitch and the anchor ring first
    assert script.STRATEGY == "ring_grid" and script.STEP_UM == 50.0
    assert plans[0].strategy == "ring_grid" and plans[0].group["plan_generator"]["step_um"] == 50.0
    assert plans[0].roles[0] == "ring"
    assert script.run(folder, seed=5, n_frames=2, confirm=lambda message: False, backend=dummy_backend) == []
    assert dhm_count() == before                                              # cancelled: nothing captured
    result, = script.run(folder, seed=5, n_frames=2, confirm=lambda message: True, backend=dummy_backend)
    assert result.plan.positions_now_um == plans[0].positions_now_um          # the plan shown is the one taken
    assert dhm_count() == before + len(plans[0].positions_now_um)
    # --dry-run works on a copy: the original folder gets no new capture
    copied, = script.dry_run(folder, tmp_path / "copy")
    assert Path(copied.log_file).parent == tmp_path / "copy" / folder.name and dhm_count() == before + len(plans[0].positions_now_um)
