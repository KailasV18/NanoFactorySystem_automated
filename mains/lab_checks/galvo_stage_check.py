##########################################################################
# Copyright (c) 2026 Hannes Robben                                       #
# <hannes.robben@phoenixd.uni-hannover.de>                               #
# This program is free software under the terms of the MIT license.      #
##########################################################################
"""Lab check T213 / T204: galvo ↔ stage calibration and 2 × 2 vernier check of stitched IFOV_off printing.

Two IFOV_off experiments on one substrate (Zeiss 63x by default):

1. ``galvo_calibration``: the differential point grid (``GalvoCalibrationStructure``: stage grid + galvo grid
   in one camera field) and a 2 × 2 vernier check written **without** a calibration (identity, the "before"
   value of T204). After printing: one camera image of the point grid → affine fit →
   ``galvo_stage_<objective>.json`` (``Experiment.evaluate_galvo_calibration``), then one image per vernier →
   border offsets of the uncalibrated tiling (``Experiment.evaluate_vernier_check``, camera matrix from the
   in-situ fit of the point grid).
2. ``vernier_calibrated``: the same vernier check written **with** the new calibration; its border offsets are
   the stitching error that remains ("after" value of T204).

Afterwards: read the verniers under the microscope as well (coincidence index ``k`` → offset ``k · p / N``,
``p / N`` = ``PITCH_UM / DIVISIONS``) and compare with the camera result printed at the end; record both in
WORKLOG.md (T204). Every value in ``/calibration/galvo_measurement``, ``/calibration/galvo_vernier`` of the
experiment files.

Run with ``mains/`` as the working directory::

    cd mains
    python -m lab_checks.galvo_stage_check            # lab PC (message boxes before plane fit and printing)
    python -m lab_checks.galvo_stage_check --layout   # check the layout only
    python -m lab_checks.galvo_stage_check --dry-run  # simulated hardware (printing only; the dummy camera
                                                      # shows no printed pattern, so nothing is evaluated)
"""
from __future__ import annotations

import argparse
from pathlib import Path
from typing import Optional

from nanofactorysystem.devices.coordinate_system import Point2D
from nanofactorysystem.experiment import ProgramSource, StructureType
from nanofactorysystem.experiment_spec import (ExperimentSpec, StructureSpec, default_sys_args, messagebox_confirm,
                                               run_experiment)
from nanofactorysystem.plane_fitting import PlaneFitMode
from nanofactorysystem.stitching.calibration_structure import GalvoCalibrationStructure
from nanofactorysystem.stitching.vernier_check import VernierCheckStructure
from nanofactorysystem.storage.substrate_store import SubstrateStore
from nanofactorysystem.substrate_plan import SubstrateExperiment, SubstrateSpec, check_layout, open_substrate

# =================================================================================================
# SETTINGS (LAB: check before every run)
# =================================================================================================
USER = "Hannes"
OBJECTIVE = "Zeiss 63x"
RESIN = "SZ2080"
RESIN_EDGES = [[-2500, 17000], [-100, 27000], [5300, 21100], [-6000, 22000]]  # LAB: right, left, near, far (µm)
CENTER_CALIBRATION = Point2D(-3000, 22000)     # LAB: centre of experiment 1 (absolute stage µm)
CENTER_CHECK = Point2D(-3000, 23500)           # LAB: centre of experiment 2
SUBSTRATE_LABEL: Optional[str] = None          # None: the next free label of the user
TILE_UM = 70.0                                 # tile pitch to check (S2: 63x with the DHM ≤ 70 µm)
GRID_POINTS = 5                                # n × n points per calibration grid
DOT_DWELL_S = 0.1                              # exposure of every calibration dot
DOT_POWER_mW = 0.7
PITCH_UM, DIVISIONS, N_LINES = 2.0, 10, 11     # vernier: main pitch, resolution PITCH_UM / DIVISIONS
LINE_POWER_mW = 0.7
LINE_VELOCITY_UM_S = 100.0
CALIBRATION_FOLDER: Optional[Path] = None      # None: next to the attenuator calibration (S5)
CORNER_POWER_mW = 0.7
ASK_EACH_STEP = True


def _spec(name: str, center: Point2D, structures: list, description: str) -> ExperimentSpec:
    sys_args = default_sys_args()
    sys_args["layer"]["laserPower"] = CORNER_POWER_mW
    return ExperimentSpec(
        name=name, description=description, tags=["lab_check", "T213", "T204"], objective=OBJECTIVE, center=center,
        grid=(1, len(structures)), structure_size_um=2 * TILE_UM + 40.0, program_source=ProgramSource.DRAWING,
        setup="IFOV_off", default_power_mw=CORNER_POWER_mW, plane_fit_mode=PlaneFitMode.CORNERS, dhm_usage=False,
        camera_capture=False, materials={"resin": RESIN}, sys_args=sys_args, structures=structures)


def vernier_structure(calibration=None) -> VernierCheckStructure:
    """ The 2 × 2 vernier check, written with ``calibration`` (None: identity). """

    return VernierCheckStructure(TILE_UM, calibration, pitch_um=PITCH_UM, divisions=DIVISIONS, n_lines=N_LINES,
                                 velocity_um_s=LINE_VELOCITY_UM_S)


def calibration_spec(center: Point2D = CENTER_CALIBRATION) -> ExperimentSpec:
    """ Experiment 1: calibration point grid and the uncalibrated vernier check. """

    return _spec("galvo_calibration", center, [
        StructureSpec("galvo_calibration", GalvoCalibrationStructure(TILE_UM, n=GRID_POINTS, dwell_s=DOT_DWELL_S),
                      structure_type=StructureType.NORMAL, axes="XYZ", power_mw=DOT_POWER_mW),
        StructureSpec("vernier_identity", vernier_structure(None), structure_type=StructureType.NORMAL, axes="XYZ",
                      power_mw=LINE_POWER_mW)],
        f"T213: galvo-stage point grid ({GRID_POINTS} x {GRID_POINTS}, {TILE_UM:g} um) and uncalibrated "
        f"2 x 2 vernier check")


def check_spec(calibration, center: Point2D = CENTER_CHECK) -> ExperimentSpec:
    """ Experiment 2: the vernier check written with the calibration of experiment 1. """

    return _spec("vernier_calibrated", center, [
        StructureSpec("vernier_calibrated", vernier_structure(calibration), structure_type=StructureType.NORMAL,
                      axes="XYZ", power_mw=LINE_POWER_mW)],
        "T213: 2 x 2 vernier check with the new galvo-stage calibration")


def substrate_spec(data_root: Optional[Path] = None) -> SubstrateSpec:
    """ The substrate of the check (label ``SUBSTRATE_LABEL`` or the next free one). """

    return SubstrateSpec(user=USER, objective=OBJECTIVE, resin_edges=RESIN_EDGES, label=SUBSTRATE_LABEL,
                         material={"resin": RESIN}, notes="Lab check T213 (mains/lab_checks/galvo_stage_check.py)",
                         data_root=data_root)


def report(results: dict) -> str:
    """ The border offsets before and after the calibration as a text table. """

    lines = []
    calibration = results.get("calibration")
    if calibration is not None:
        lines.append(f"calibration: rotation {calibration.rotation_deg:.4f} deg, scale {calibration.scale_x:.5f} / "
                     f"{calibration.scale_y:.5f}, shear {calibration.shear:.5f}, RMS {calibration.rms_residual_um:.3f} "
                     f"um ({calibration.n_points} points)")
    for key in ("identity", "calibrated"):
        if key not in results:
            continue
        lines.append(f"vernier check {key}: max {results[key]['summary']['max_abs_um']:.3f} um, "
                     f"RMS {results[key]['summary']['rms_um']:.3f} um")
        for v in results[key]["verniers"]:
            lines.append(f"  {v['name']:<20} {v['axis']}  {v['offset_um']:+.3f} um  (vernier index "
                         f"{v['coincidence_index']:+d})")
    return "\n".join(lines) or "nothing evaluated"


def main(*, backend=None, plane=None, data_root: Optional[Path] = None, confirm=None, layout_only: bool = False,
         evaluate: bool = True) -> tuple[list, dict]:
    """ Check the layout, print and evaluate both experiments.

    Parameters
    ----------
    evaluate : bool
        Take the camera images and evaluate (False for dry runs: the dummy camera shows no pattern).

    Returns
    -------
    tuple of (list of Path, dict)
        The experiment folders and the results (``calibration``, ``identity``, ``calibrated``).
    """

    substrate = substrate_spec(data_root)
    experiments = [SubstrateExperiment(calibration_spec()), SubstrateExperiment(check_spec(None))]
    areas = check_layout(substrate, experiments)
    if layout_only:
        for area in areas:
            print(f"{area.name}: x {area.lower[0]:.0f} .. {area.upper[0]:.0f} µm, y {area.lower[1]:.0f} .. "
                  f"{area.upper[1]:.0f} µm")
        return [], {}
    results: dict = {}

    def evaluate_calibration(experiment) -> None:
        if not evaluate:
            return
        calibration = experiment.evaluate_galvo_calibration("galvo_calibration", folder=CALIBRATION_FOLDER)
        results["calibration"] = calibration
        results["identity"] = experiment.evaluate_vernier_check(
            "vernier_identity", camera_um_per_px=calibration.camera_um_per_px,
            camera_offset_um=calibration.camera_offset_um)

    def evaluate_check(experiment) -> None:
        if evaluate:
            results["calibrated"] = experiment.evaluate_vernier_check("vernier_calibrated")

    store = SubstrateStore(substrate.root())
    record = open_substrate(substrate, store)  # creates the substrate (next free label) if needed
    common = dict(user=substrate.user, resin_edges=substrate.resin_edges, substrate=record.label,
                  data_root=store.root, backend=backend, plane=plane, confirm=confirm)
    folders = [run_experiment(calibration_spec(), after_print=evaluate_calibration, **common)]
    folders.append(run_experiment(check_spec(results.get("calibration")), after_print=evaluate_check, **common))
    print(report(results))
    return folders, results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--layout", action="store_true", help="check the layout only")
    parser.add_argument("--dry-run", action="store_true", help="simulated hardware (printing only)")
    args = parser.parse_args()
    if args.dry_run:
        from nanofactorysystem.backends.dummy.dry_run import dry_run
        with dry_run(USER) as simulated:
            print(main(backend=simulated.backend, plane=simulated.plane, data_root=simulated.workdir / "data",
                       evaluate=False)[0])
    else:
        print(main(confirm=messagebox_confirm if ASK_EACH_STEP else None, layout_only=args.layout)[0])
