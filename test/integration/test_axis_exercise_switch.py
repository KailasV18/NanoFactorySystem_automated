"""The AXIS_EXERCISE switch (T231): spec field, project file, dip-in refusal and the three experiment scripts."""
import importlib.util
import json
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

from nanofactorysystem.aerobasic.programs.axis_exercise import AxisExerciseSpec, axis_exercise_setting
from nanofactorysystem.devices.coordinate_system import Point2D
from nanofactorysystem.experiment_spec import ExperimentSpec
from nanofactorysystem.substrate_plan import check_axis_exercise

MAINS = Path(__file__).parents[2] / "mains"


def _load(monkeypatch, relative: str, name: str):
    monkeypatch.syspath_prepend(str(MAINS))
    monkeypatch.delitem(sys.modules, "main", raising=False)
    spec = importlib.util.spec_from_file_location(name, MAINS / relative)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _spec(**kwargs) -> ExperimentSpec:
    return ExperimentSpec(name="t", objective="Zeiss 63x", center=Point2D(0, 0), grid=(1, 1), **kwargs)


def test_setting_helper():
    assert axis_exercise_setting(False, "arc") is None
    assert axis_exercise_setting(True, "rapid") == AxisExerciseSpec(variant="rapid")
    with pytest.raises(ValueError, match="variant"):
        axis_exercise_setting(True, "spline")


def test_spec_round_trip_and_unchanged_without_the_switch():
    plain = _spec().to_json()
    assert "maintenance" not in plain  # project files without the switch stay as they were
    data = json.loads(json.dumps(_spec(axis_exercise=AxisExerciseSpec(variant="rapid", every_n_programs=2)).to_json()))
    assert data["maintenance"]["axis_exercise"]["variant"] == "rapid"
    again = ExperimentSpec.from_json(data)
    assert again.axis_exercise == AxisExerciseSpec(variant="rapid", every_n_programs=2)
    assert ExperimentSpec.from_json(plain).axis_exercise is None


def test_spec_passes_the_exercise_to_the_experiment():
    spec = _spec(axis_exercise=AxisExerciseSpec())
    arguments = spec.experiment_arguments(user="Test", resin_edges=[[-1, -1], [1, 1]], logger=None)
    assert arguments["axis_exercise"] == AxisExerciseSpec()
    assert _spec().experiment_arguments(user="Test", resin_edges=[[-1, -1], [1, 1]],
                                        logger=None)["axis_exercise"] is None


def test_dip_in_refuses_the_exercise():
    with pytest.raises(ValueError, match="axis exercise.*dip_in"):
        check_axis_exercise("dip_in", [AxisExerciseSpec()])
    check_axis_exercise("drop", [AxisExerciseSpec()])
    check_axis_exercise("dip_in", [None])


@pytest.mark.parametrize("on", [False, True])
def test_main_switch(monkeypatch, on):
    main = _load(monkeypatch, "main.py", "nanofactory_main")
    monkeypatch.setattr(main, "AXIS_EXERCISE", on)
    expected = AxisExerciseSpec(variant=main.AXIS_EXERCISE_VARIANT) if on else None
    assert main.experiment_spec().axis_exercise == expected
    assert {e.spec.axis_exercise for e in main.substrate_experiments()} == {expected}


@pytest.mark.parametrize("on", [False, True])
def test_main_png_switch(monkeypatch, tmp_path, on):
    module = _load(monkeypatch, "main_PNG.py", "main_PNG")
    image = np.zeros((20, 40), dtype=np.uint16)
    image[5:15, 10:30] = 2000
    png = tmp_path / "block.png"
    assert cv2.imwrite(str(png), image)
    for name, value in (("PNG", png), ("PIXEL_SIZE_UM", 1.0), ("HEIGHT_PER_GRAY_UM", 0.001), ("SLICE_UM", 0.5),
                        ("CENTER", None), ("AXIS_EXERCISE", on)):
        monkeypatch.setattr(module, name, value)
    spec = module.experiment_spec(module.structure())
    assert spec.axis_exercise == (AxisExerciseSpec(variant=module.AXIS_EXERCISE_VARIANT) if on else None)


@pytest.mark.parametrize("on", [False, True])
def test_hollow_rect_chain_switch(monkeypatch, on):
    chain = _load(monkeypatch, "Experiments/hollow_rect/chain_hollow_rect.py", "chain_hollow_rect")
    monkeypatch.setattr(chain, "AXIS_EXERCISE", on)
    for kind in chain.KINDS:
        assert chain.experiment_spec(kind).axis_exercise == (
            AxisExerciseSpec(variant=chain.AXIS_EXERCISE_VARIANT) if on else None)


# Values the scripts ship with. main.py and main_PNG.py keep the exercise on (maintainer 2026-12-20: needed for
# large DOEs, T284); the hollow-rectangle chain ships with it off.
SHIPPED = {
    "main.py": ("True", "rapid"),
    "main_PNG.py": ("True", "arc"),
    "Experiments/hollow_rect/chain_hollow_rect.py": ("False", "arc"),
}


@pytest.mark.parametrize("relative", sorted(SHIPPED))
def test_scripts_ship_with_the_agreed_switch(relative):
    text = (MAINS / relative).read_text(encoding="utf-8")
    enabled, variant = SHIPPED[relative]
    assert f"\nAXIS_EXERCISE = {enabled}" in text and f'\nAXIS_EXERCISE_VARIANT = "{variant}"' in text
