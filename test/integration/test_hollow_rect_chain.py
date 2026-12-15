"""The HollowRect chain mains/Experiments/hollow_rect/chain_hollow_rect.py (T224)."""
import dataclasses
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from nanofactorysystem.aerobasic.programs.drawings.hollow_structure import HollowRectangle
from nanofactorysystem.experiment import StructureType
from nanofactorysystem.experiment_spec import ExperimentSpec
from nanofactorysystem.measurement.recipe import RecipeSet
from nanofactorysystem.structure_factories import BuildContext
from nanofactorysystem.substrate_plan import check_layout

MAINS = Path(__file__).parents[2] / "mains"
CONTEXT = BuildContext(objective="Zeiss 63x", setup="IFOV_off", accel_a_um=2e6, power_min_mw=0.0,
                       power_max_mw=20.0)


@pytest.fixture
def chain(monkeypatch):
    monkeypatch.syspath_prepend(str(MAINS))
    spec = importlib.util.spec_from_file_location("chain_hollow_rect",
                                                  MAINS / "Experiments" / "hollow_rect" / "chain_hollow_rect.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_three_experiments_of_nine_hollow_rectangles(chain, test_config):
    experiments = chain.experiments()
    assert [e.spec.name for e in experiments] == ["hollow_rect_reference", "hollow_rect_gap",
                                                  "hollow_rect_defect"]
    for experiment in experiments:
        spec = experiment.spec.resolved()
        assert spec.objective == "Zeiss 63x" and spec.setup == "IFOV_off" and spec.grid == (3, 3)
        assert (spec.structure_size_um, spec.padding_um, spec.margin_um) == (60.0, 75.0, 250.0)
        assert spec.dhm_usage and spec.camera_capture and spec.overview_capture
        assert len(spec.structures) == 9
        for structure in spec.structures:
            assert structure.axes == "ABZ" and structure.structure_type == StructureType.NORMAL
            assert structure.power_mw == 0.3


def test_dhm_captures_as_in_the_original_with_background_before(chain):
    recipes = RecipeSet.from_dict(chain.experiment_spec("reference").dhm_recipes)
    assert [recipes.resolve(None, p).n_frames for p in ("before", "layer", "after")] == [
        chain.N_FRAMES_BEFORE, chain.N_FRAMES_LAYER, chain.N_FRAMES_AFTER]  # lab values, set in the script
    assert recipes.resolve(None, "before").mode == "legacy_raw"


def test_variants_build_the_corrected_structure(chain):
    reference, gap, defect = (chain.structures(kind)[0].factory.build(CONTEXT) for kind in chain.KINDS)
    for hollow in (reference, gap, defect):
        assert isinstance(hollow, HollowRectangle)
        assert (hollow.x_length, hollow.y_length, hollow.total_height) == (60.0, 60.0, 9.0)
        assert hollow.wall_thickness == 20.0 and hollow.channel_length == 40.0
        assert hollow.center.Z == -1.0 and hollow.hatch_size == hollow.slice_size == 0.2
        assert hollow.velocity == 5000.0 and hollow.acceleration == 2e6 and hollow.min_opening == 20.0
    assert len(reference.layer_plan()) == 45 and len(gap.layer_plan()) == 41
    assert [layer.z for layer in defect.layer_plan() if layer.opening] == pytest.approx(
        [2.0 + 0.2 * k for k in range(8)])
    assert defect.side_opening_width == 5.0


def test_channel_length_sets_the_width_and_the_longer_side_the_cell(chain, monkeypatch):
    monkeypatch.setattr(chain, "WIDTH_UM", 90.0)  # as if CHANNEL_LENGTH_UM = 70 (wall 20)
    monkeypatch.setattr(chain, "SIZE_UM", 90.0)
    hollow = chain.hollow_rectangle(power_mw=0.3).build(CONTEXT)
    assert (hollow.x_length, hollow.y_length, hollow.channel_length) == (90.0, 60.0, 70.0)
    slow = dataclasses.replace(CONTEXT, accel_a_um=8e5)  # run-up v² / a = 31.25 µm on each side
    with pytest.raises(ValueError, match="field of view"):  # 90 + 62.5 µm > 150 µm
        chain.hollow_rectangle(power_mw=0.3).build(slow)
    monkeypatch.setattr(chain, "WIDTH_UM", 60.0)
    monkeypatch.setattr(chain, "SIZE_UM", 60.0)
    assert chain.hollow_rectangle(power_mw=0.3).build(slow).x_length == 60.0  # 60 + 62.5 µm fits


def test_factory_refuses_unknown_acceleration_and_too_long_lines(chain):
    call = chain.hollow_rectangle(power_mw=0.3)
    with pytest.raises(ValueError, match="acceleration"):
        call.build(dataclasses.replace(CONTEXT, accel_a_um=float("nan")))
    with pytest.raises(ValueError, match="field of view"):
        call.build(dataclasses.replace(CONTEXT, accel_a_um=5e5))  # run-up 50 µm on each side
    with pytest.raises(ValueError, match="attenuator"):
        call.build(dataclasses.replace(CONTEXT, power_max_mw=0.2))


def test_specs_round_trip(chain, test_config):
    for experiment in chain.experiments():
        spec = experiment.spec
        again = ExperimentSpec.from_json(json.loads(json.dumps(spec.to_json())))
        assert again.to_json() == spec.to_json()
        running = SimpleNamespace(objective="Zeiss 63x", setup="IFOV_off", accel_a_um=2e6)
        built = [s.drawable(spec.program_source, spec.objective, running)
                 for s in (spec.structures[4], again.structures[4])]
        assert built[0].to_json() == built[1].to_json()


def test_layout_is_valid_and_only_selects_variants(chain, test_config):
    areas = check_layout(chain.substrate_spec(), chain.experiments())
    assert [a.name for a in areas] == ["hollow_rect_reference", "hollow_rect_gap", "hollow_rect_defect"]
    assert [e.spec.name for e in chain.experiments(["defect"])] == ["hollow_rect_defect"]
    with pytest.raises(ValueError, match="Unknown variants"):
        chain.experiments(["hole"])


def test_real_run_is_refused_until_the_positions_are_confirmed(chain, monkeypatch):
    # the lab copy of the script may carry True; the refusal itself is what is tested
    monkeypatch.setattr(chain, "POSITIONS_CONFIRMED", False)
    with pytest.raises(RuntimeError, match="POSITIONS_CONFIRMED"):
        chain.main()


@pytest.mark.slow
def test_defect_experiment_dry_run(chain, test_config, dummy_backend, no_sleep, tmp_path):
    import matplotlib
    matplotlib.use("Agg")
    from nanofactorysystem.experiment_spec import run_experiment
    from nanofactorysystem.storage import ExperimentStore

    spec = chain.experiment_spec("defect")
    # Smaller than on the lab PC, to keep the test short: one structure, no corners, no layer captures
    recipes = RecipeSet.from_dict(spec.dhm_recipes).to_dict()
    recipes["phases"]["layer"] = {"mode": "off"}
    spec = dataclasses.replace(spec, grid=(1, 1), skip_corner=True, structures=spec.structures[:1],
                               dhm_recipes=recipes, overview_capture=False)
    folder = run_experiment(spec, user="Test", resin_edges=chain.RESIN_EDGES, path=tmp_path / "out",
                            backend=dummy_backend, plane=dummy_backend.world.sample.plane(), show_plot=False)

    record = ExperimentStore.open(folder).read()
    assert record.status == "finished"
    assert [s.name for s in record.structures if s.type == "NORMAL"] == ["hollow_defect_0"]
