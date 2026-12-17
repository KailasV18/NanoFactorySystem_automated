"""DHM captures of the printed structures of an experiment (T244, on ``take_dhm_measurements`` of T239).

Enter the experiment folder in ``EXPERIMENT_PATH`` and run the script (``mains/`` as working directory)::

    python dhm_measurements.py
    python dhm_measurements.py --experiment "C:\\...\\HollowRect-A_20261215-1012"     # overrides EXPERIMENT_PATH
    python dhm_measurements.py --structures S1_a S2   # only these structures (overrides STRUCTURES)
    python dhm_measurements.py --plan-only        # only plans and plan images, nothing moves
    python dhm_measurements.py --dry-run          # on a copy of the folder with simulated hardware
    python dhm_measurements.py --mark-aborted     # mark captures taken before T249 as an aborted run (asks first)

What happens
------------
1. The experiment file is read; every printed structure is selected (corner markers and QR code are left
   out), or only the names in ``STRUCTURES``.
2. Every structure gets a capture plan with the strategy (default ``ring_grid``: ring of anchor tiles on
   the edge, then a fixed raster with a pitch of at most ``STEP_UM`` = 50 µm, T248; ``ring_first`` adds
   coverage lattices and needs about three times as many positions). The plan images go to
   ``<experiment>/dhm_plans/<structure>_<mode>.png`` and a table is printed.
3. After the confirmation (``ASK_BEFORE_CAPTURE``) the experiment is opened with the DHM switched on (also
   when it was printed without the DHM; the file is not changed). Once per run the exposure is optimised and
   the OPL motor is set: ``OPL_MOTOR_UM``, else the position stored in the experiment, else an OPL scan at
   the first planned position. Then the stage moves to every
   position (x/y only, z is never moved) and the holograms are taken. The captures are stored in
   ``experiment.h5``, a start and an end line per structure in ``dhm_measurements.jsonl``.
4. A run that stops (Ctrl+C, error) keeps its captures; they are marked ``series_status = "aborted"`` in
   ``experiment.h5`` and in the log (T249). Measuring the structure again completely marks the old run
   ``superseded``; only ``complete`` is the final series.

Modes
-----
- ``after_print``: right after printing, sample not moved.
- ``after_development``: developed sample remounted; set ``SHIFT_UM`` (marker position now − marker
  position in the file) or ``MARKERS_NOW_UM`` (current positions of corner markers, e.g. the double corner
  plus one more); the focus must be set before the run.
"""
import argparse
import shutil
import tempfile
from pathlib import Path
from typing import Callable, Optional

# ==================================================================================================
# SETTINGS
# ==================================================================================================
EXPERIMENT_PATH = r"C:\Users\Nanofactory\Documents\Femtika_Experiment\Hannes\DOE_circle_V4\DOE_circle_V4-A_20261211-2008"   
MODE = "after_print"                               # "after_print" | "after_development"
STRUCTURES: Optional[list[str]] = None             # None = every printed structure; or e.g. ["S1_a", "S2"]
STRATEGY: Optional[str] = "ring_grid"              # "ring_grid" (fixed raster, ring first) | "ring_first" | "single_shot"
STEP_UM = 50.0                                     # ring_grid: largest distance between neighbouring positions
N_FRAMES: Optional[int] = 15                     # holograms per position; None = 10 (start value M3)
SIZE_UM = None                                     # None = grid cell; or 60.0 / (width, height)
SEED: Optional[int] = None                         # jitter seed; None = new random seed (stored)
# after_development only (exactly one of the two):
SHIFT_UM: Optional[tuple[float, float]] = None     # (dx, dy): marker position now − marker position in the file
MARKERS_NOW_UM: Optional[dict] = None              # e.g. {"TL": (x, y), "BR": (x, y)} (TL, TR, BR, BL, QR)
# DHM setup (also for experiments printed without the DHM: the DHM is switched on for these captures)
OPL_MOTOR_UM: Optional[float] = None               # None = position stored in the experiment, else an OPL scan
OPL_SCAN: Optional[bool] = None                    # None = scan only if nothing is known; True = always; False = never
ASK_BEFORE_CAPTURE = True                          # show the plans and ask before anything moves
SAVE_PLAN_IMAGES = True                            # <experiment>/dhm_plans/<structure>_<mode>.png
NOTE = "Radial DOE Design first full print with Femtika"                                          # free text in dhm_measurements.jsonl
# ==================================================================================================

SKIPPED_TYPES = {"CORNER", "QRCODE", "DUMMY", "DIRECT"}


def select_structures(record, names: Optional[list[str]] = None) -> list[str]:
    """ Structure names to measure: ``names`` (checked), else every printed structure except markers.

    Raises
    ------
    ValueError
        A requested name is not in the experiment, or no structure is left.
    """

    known = {s.name: s for s in record.structures}
    if names:
        unknown = [n for n in names if n not in known]
        if unknown:
            raise ValueError(f"structures {unknown} are not in the experiment; structures: {sorted(known)}")
        return list(names)
    selected = [s.name for s in sorted(record.structures, key=lambda s: s.index)
                if s.type not in SKIPPED_TYPES and s.status == "printed"]
    if not selected:
        raise ValueError("no printed structure in the experiment")
    return selected


def registration_from_settings(record, mode: str, shift_um=None, markers_now_um=None):
    """ ``SampleRegistration`` of the mode from the settings (None for ``after_print``). """

    from nanofactorysystem.analysis import SampleRegistration, measurement_modes

    if not measurement_modes()[mode].needs_registration:
        if shift_um or markers_now_um:
            raise ValueError(f"mode {mode!r}: the sample has not moved; leave SHIFT_UM and MARKERS_NOW_UM empty")
        return None
    if bool(shift_um) == bool(markers_now_um):
        raise ValueError(f"mode {mode!r}: set exactly one of SHIFT_UM and MARKERS_NOW_UM")
    if shift_um:
        return SampleRegistration.from_shift(*shift_um)
    return SampleRegistration.from_experiment_markers(record, markers_now_um)


def _console_confirm(message: str) -> bool:
    return input(f"{message} [y/N] ").strip().lower() == "y"


def run(folder, *, mode: str = MODE, structures=STRUCTURES, strategy=STRATEGY, step_um=STEP_UM, n_frames=N_FRAMES,
        size_um=SIZE_UM, seed=SEED, shift_um=SHIFT_UM, markers_now_um=MARKERS_NOW_UM,
        opl_motor_um=OPL_MOTOR_UM, opl_scan=OPL_SCAN,
        ask: bool = ASK_BEFORE_CAPTURE, confirm: Callable[[str], bool] = _console_confirm,
        save_images: bool = SAVE_PLAN_IMAGES, plan_only: bool = False, note: str = NOTE, backend=None) -> list:
    """ Plan, show and take the DHM captures of the selected structures of one experiment.

    Returns
    -------
    list
        ``CapturePlan`` per structure with ``plan_only``, else ``DhmMeasurementResult`` per structure.
    """

    from nanofactorysystem.analysis import (open_for_measurement, plan_dhm_measurements, plot_capture_plan,
                                            take_dhm_measurements)
    from nanofactorysystem.storage import ExperimentStore

    folder = Path(folder)
    if not ExperimentStore.exists(folder):
        raise FileNotFoundError(f"no experiment.h5 in {folder}")
    record = ExperimentStore.open(folder).read(include_captures=False)
    names = select_structures(record, structures)
    registration = registration_from_settings(record, mode, shift_um, markers_now_um)
    strategy_options = {"step_um": float(step_um)} if strategy == "ring_grid" and step_um is not None else None
    options = dict(strategy=strategy, registration=registration, size_um=size_um, n_frames=n_frames,
                   strategy_options=strategy_options)

    # 1. plans (seed fixed per structure, so the capture uses exactly the plan shown)
    plans = {}
    for name in names:
        plans[name] = plan_dhm_measurements(record, name, mode, seed=seed, **options)
    print(f"\nExperiment {folder.name}: mode {mode}, {len(names)} structures")
    print(f"{'structure':<20}{'strategy':<14}{'positions':>10}{'frames':>8}{'footprint':>12}{'seed':>12}")
    for name, plan in plans.items():
        print(f"{name:<20}{plan.strategy:<14}{len(plan.positions_now_um):>10}{plan.n_frames:>8}"
              f"{plan.footprint_source:>12}{str(plan.seed):>12}")
    total = sum(len(p.positions_now_um) * p.n_frames for p in plans.values())
    print(f"total: {sum(len(p.positions_now_um) for p in plans.values())} positions, {total} holograms")
    if registration is not None:
        print(f"registration: {registration.to_dict()}")
    if save_images:
        target = folder / "dhm_plans"
        target.mkdir(exist_ok=True)
        for name, plan in plans.items():
            ax = plot_capture_plan(plan)
            ax.figure.savefig(target / f"{name}_{mode}.png", dpi=120)
        print(f"plan images: {target}")
    if plan_only:
        return list(plans.values())
    if ask and not confirm(f"Take the DHM captures of {len(names)} structures now ({mode})?"):
        print("Cancelled, nothing moved.")
        return []

    # 2. captures, one open experiment for all structures
    # the DHM is switched on even if the experiment was printed without it (T246)
    results = []
    with open_for_measurement(folder, backend=backend) as experiment:
        for number, name in enumerate(names, start=1):
            plan = plans[name]
            # T255: which structure, and after every position how far the series is
            print(f"structure {number} / {len(names)}: {name}, {len(plan.positions_now_um)} positions × "
                  f"{plan.n_frames} frames")
            try:
                result = take_dhm_measurements(experiment, name, mode, seed=plan.seed, note=note,
                                               opl_motor_um=opl_motor_um, opl_scan=opl_scan,
                                               progress=lambda info: print(f"  {info.text()}", flush=True),
                                               **options)
            except BaseException:
                # T249: the captures taken so far stay in experiment.h5, marked "aborted"
                print(f"{name}: run stopped; the captures taken so far are kept and marked 'aborted' "
                      f"(a later complete run marks them 'superseded')")
                raise
            results.append(result)
            replaced = f", replaces run(s) {', '.join(result.superseded_run_ids)}" if result.superseded_run_ids else ""
            print(f"{name}: {len(result.capture_ids)} captures, run {result.run_id} {result.status}{replaced}")
    print(f"done; log: {folder / 'dhm_measurements.jsonl'}")
    return results


def dry_run(folder, target: Optional[Path] = None, structures=STRUCTURES) -> list:
    """ Run on a copy of ``folder`` with simulated hardware (the original folder is not touched).

    The copy goes to ``target`` (default: a new temporary folder).
    """

    import matplotlib
    matplotlib.use("Agg")
    from nanofactorysystem.backends.dummy.dry_run import dry_run as simulated_run
    from nanofactorysystem.storage import ExperimentStore

    user = ExperimentStore.open(Path(folder)).read(include_captures=False).user["key"]
    with simulated_run(user) as simulated:
        copy = Path(target or tempfile.mkdtemp(prefix="dhm_dry_run_")) / Path(folder).name
        shutil.copytree(folder, copy, ignore=shutil.ignore_patterns("experiment.lock"))
        print(f"Dry run on a copy: {copy}")
        return run(copy, structures=structures, ask=False, backend=simulated.backend)


def mark_aborted(folder, *, mode: str = MODE, structures=STRUCTURES, ask: bool = True,
                 confirm: Callable[[str], bool] = _console_confirm) -> dict:
    """ Mark the DHM captures taken before T249 (no run id) as an aborted run per structure (T250).

    Lists what would be marked and asks first (``ask``). A later complete run of a structure in ``mode`` marks
    them ``superseded``; the captures are kept. Nothing moves.

    Returns
    -------
    dict
        ``{structure: run_id}`` of the marked structures (empty if nothing was marked).
    """

    from nanofactorysystem.analysis import mark_untracked_dhm_captures, untracked_dhm_captures

    folder = Path(folder)
    found = untracked_dhm_captures(folder, structures=structures)
    if not found:
        print("No DHM captures without a run id: nothing to mark.")
        return {}
    print(f"\nExperiment {folder.name}: DHM captures without a run id (phase 'after')")
    for name, ids in found.items():
        print(f"  {name:<20}{len(ids):>6} captures  ({ids[0]} … {ids[-1]})")
    if ask and not confirm(f"Mark these captures as an aborted '{mode}' run (captures are kept)?"):
        print("Cancelled, nothing marked.")
        return {}
    runs = mark_untracked_dhm_captures(folder, mode, structures=structures, note="--mark-aborted")
    for name, run_id in runs.items():
        print(f"{name}: marked 'aborted' as run {run_id}")
    return runs


def main(argv=None, *, run_function=None, dry_run_function=None, mark_function=None):
    """ Command line: ``--experiment``, ``--structures``, ``--plan-only``, ``--dry-run``, ``--mark-aborted``. """

    run_function = run_function or run
    dry_run_function = dry_run_function or dry_run
    mark_function = mark_function or mark_aborted
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--experiment", type=Path, help="experiment folder (overrides EXPERIMENT_PATH)")
    parser.add_argument("--structures", nargs="+", metavar="NAME",
                        help="only these structures (overrides STRUCTURES; default: every printed structure)")
    parser.add_argument("--plan-only", action="store_true", help="plans and plan images only, nothing moves")
    parser.add_argument("--dry-run", action="store_true", help="on a copy of the folder with simulated hardware")
    parser.add_argument("--mark-aborted", action="store_true",
                        help="mark the DHM captures taken before T249 as an aborted run (MODE), then stop")
    arguments = parser.parse_args(argv)
    path = arguments.experiment or (Path(EXPERIMENT_PATH) if EXPERIMENT_PATH else None)
    if path is None:
        parser.error("set EXPERIMENT_PATH at the top of the script or give --experiment")
    selected = arguments.structures or STRUCTURES
    if arguments.mark_aborted:
        return mark_function(path, structures=selected)
    if arguments.dry_run:
        return dry_run_function(path, structures=selected)
    else:
        return run_function(path, structures=selected, plan_only=arguments.plan_only)


if __name__ == "__main__":
    main()
