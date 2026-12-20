##########################################################################
# Copyright (c) 2026 Hannes Robben                                       #
# <hannes.robben@phoenixd.uni-hannover.de>                               #
# This program is free software under the terms of the MIT license.      #
##########################################################################
"""HollowRect chain: three experiments of hollow rectangles with a U channel on one substrate (T224).

Every experiment is a 3 × 3 grid of the same ``HollowRectangle`` (corrected in T226), 60 × 60 µm, 75 µm apart,
250 µm from the grid to the corner markers. Each structure is 9 µm high in 45 layers of 0.2 µm (hatch 0.2 µm,
0.3 mW, 5000 µm/s on the galvo axes ABZ, setup ``IFOV_off``, structure type NORMAL as in the print of
2026-04):

=========  ==================  ==========  ===============================================================
Part       z (µm, interface 0)  Layers      Content
=========  ==================  ==========  ===============================================================
ceiling    5.0 … 7.8            15          full 60 × 60 µm, lines alternate x / y
channel    2.0 … 4.8            15          U-shaped walls, 20 µm thick; channel 20 µm wide (line centres) and
                                            40 µm long, open at −x, dead end at x = +10 µm
floor      −1.0 … 1.8           15          full 60 × 60 µm; the lowest 1 µm lies in the substrate
=========  ==================  ==========  ===============================================================

=============  ====================================================================================
Experiment     Variant
=============  ====================================================================================
1 reference    all 45 layers
2 gap          the 4 channel layers directly below the ceiling (z = 4.2 … 4.8 µm) are not printed:
               a 0.8 µm gap between walls and ceiling
3 defect       an opening 5 µm wide through the +y side wall at the dead end of the channel
               (x = 5 … 10 µm), in the 8 lowest channel layers (z = 2.0 … 3.4 µm, 1.6 µm)
=============  ====================================================================================

Geometry: set ``LENGTH_UM`` (y), ``CHANNEL_WIDTH_UM`` and ``CHANNEL_LENGTH_UM``; the wall thickness
``(LENGTH_UM − CHANNEL_WIDTH_UM) / 2`` (side walls and dead end) and the width ``WIDTH_UM`` (x) follow from them.

DHM captures as in the print of 2026-04 (legacy path, ``legacy_raw``): 10 holograms before every structure on
the still empty field (in-situ background), 10 after every layer and 20 after the structure; camera image after
every structure, camera overview before and after. ``LAYER_CAPTURES = False`` drops the layer captures.

The experiments run one after another on one substrate (``run_substrate``); their layout is checked against each
other and against the resin drop first. Values that depend on the substrate are marked ``# LAB:``; a real run is
refused until ``POSITIONS_CONFIRMED = True`` (the dry run and the layout check work without it).

Guide: ``docs/guides/HOLLOW_RECT_CHAIN.md``.

Run (with ``mains/`` as working directory)
------------------------------------------
- Check the layout only (no hardware): ``python -m Experiments.hollow_rect.chain_hollow_rect --layout``
- Dry run on simulated hardware:       ``python -m Experiments.hollow_rect.chain_hollow_rect --dry-run``
- One variant only:                    ``... --dry-run --only gap``
- Lab PC (every step confirmed):       ``python -m Experiments.hollow_rect.chain_hollow_rect``
"""
import argparse
import math
from pathlib import Path
from typing import Optional, Sequence

from nanofactorysystem.aerobasic.programs.axis_exercise import axis_exercise_setting
from nanofactorysystem.aerobasic.programs.drawings.hollow_structure import HollowRectangle
from nanofactorysystem.aerobasic.programs.drawings.lines import HatchingDirection
from nanofactorysystem.devices.coordinate_system import Point2D, Point3D
from nanofactorysystem.experiment import ProgramSource, StructureType
from nanofactorysystem.experiment_spec import ExperimentSpec, StructureSpec, default_sys_args, messagebox_confirm
from nanofactorysystem.measurement.recipe import DhmRecipe, RecipeSet
from nanofactorysystem.plane_fitting import PlaneFitMode
from nanofactorysystem.structure_factories import BuildContext, structure_factory
from nanofactorysystem.substrate_plan import SubstrateExperiment, SubstrateSpec

# ------------------------------------------------------------------------------------------------
# Substrate and placement (absolute stage coordinates in µm)
# ------------------------------------------------------------------------------------------------
USER = "Hannes"                                      # user key "user:<name>" of ~/nanofactory.json
OBJECTIVE = "Zeiss 63x"
# LAB: edges of the resin drop measured with the camera: right, left, near, far
# RESIN_EDGES = [[-4900, -2300], [4300, -700], [-800, -5900], [-200, 3600]]
RESIN_EDGES = [[3200,	20500],
[-4700,	20100],
[-700,	24300],
[-1100,	16300]
]


# LAB: centers of the three experiment grids (875 µm wide each), side by side along x, 250 µm apart
CENTERS = {
    "reference": Point2D(-1000, 21000),
    "gap": Point2D(00, 23000),
    "defect": Point2D(-1000, 18000),
}
SUBSTRATE_LABEL: Optional[str] = "Hollow_Rect_new_try_defectonly"                # LAB: e.g. "HR-26-020"; None = next free label
POSITIONS_CONFIRMED = True                          # LAB: True after RESIN_EDGES and CENTERS are entered
ASK_EACH_STEP = False                                 # confirm plane fit and printing inside every experiment
ASK_BETWEEN = False                                   # confirm before starting the next experiment
SHOW_PLOTS = True                                    # layout plot windows (must be closed to continue)
SKIP_CORNER = True                                         # corner markers + QR code 
# Axis exercise after every layer program (T231, docs/guides/AXIS_EXERCISE.md): Z up 10 mm, XY circles
# r 5 mm CW and r 10 mm CCW at 1 mm/s with the laser off, Z down again (about 2 min 15 s each).
AXIS_EXERCISE = False
AXIS_EXERCISE_VARIANT = "arc"                        # "arc": CW/CCW circles; "rapid": 72-chord RAPID polygon

# ------------------------------------------------------------------------------------------------
# Structure (identical in all three experiments except the variant)
# ------------------------------------------------------------------------------------------------
KINDS = ("reference", "gap", "defect")
LENGTH_UM = 60.0                                     # size in y (across the channel)
FLOOR_UM = 3.0                                       # floor incl. the 1 µm in the substrate
CHANNEL_UM = 3.0                                     # height of the channel walls
CEILING_UM = 3.0
CHANNEL_WIDTH_UM = 20.0                              # channel width in y (line centres) = min_opening
CHANNEL_LENGTH_UM = 40.0                             # channel length in x, from the open end to the dead end
WALL_UM = (LENGTH_UM - CHANNEL_WIDTH_UM) / 2         # side walls and dead end (derived, do not set)
WIDTH_UM = CHANNEL_LENGTH_UM + WALL_UM               # size in x (derived, do not set)
SIZE_UM = max(WIDTH_UM, LENGTH_UM)                   # longer side: grid cell and FOV check (derived)
SUBSTRATE_OVERLAP_UM = 1.0                           # the floor starts 1 µm inside the substrate
HATCH_UM = 0.2
SLICE_UM = 0.2
POWER_mW = 0.3
VELOCITY_UM_S = 5000.0                               # galvo writing speed (ABZ)
GAP_LAYERS = 4                                       # experiment 2: channel layers left out below the ceiling
OPENING_WIDTH_UM = 5.0                               # experiment 3: width of the side opening (x)
OPENING_LAYERS = 8                                   # experiment 3: layers from the channel floor (1.6 µm)
GRID = (3, 3)
PADDING_UM = 75.0                                    # distance between two structures
MARGIN_UM = 250.0                                    # distance from the grid to the corner markers

# DHM captures as in the print of 2026-04: legacy counts before / every layer / after
LAYER_CAPTURES = True
N_FRAMES_BEFORE = 15                                 # on the empty field = in-situ background
N_FRAMES_LAYER = 15
N_FRAMES_AFTER = 15
OPL_VALUE = 1675.0                                           # OPL motor position (µm, as in the print of 2026-12-10)

VARIANTS = {
    "reference": {},
    "gap": {"omit_layers_below_top": GAP_LAYERS},
    "defect": {"side_opening_width": OPENING_WIDTH_UM, "side_opening_layers": OPENING_LAYERS},
}


# ------------------------------------------------------------------------------------------------
# Structure factory: stored by name and arguments in experiment_spec.json, built when the experiment runs
# ------------------------------------------------------------------------------------------------
def max_runout_um(velocity_um_s: float, acceleration_um_s2: float) -> float:
    """ Run-up and run-out of one floor / ceiling line on each side: ``v² / a`` (``XLines``, factor 2). """

    return velocity_um_s ** 2 / acceleration_um_s2


@structure_factory("hollow_rect_chain.hollow_rectangle")
def hollow_rectangle(context: BuildContext, *, power_mw: float, omit_layers_below_top: int = 0,
                     side_opening_width: float = 0.0, side_opening_layers: int = 0) -> HollowRectangle:
    """ One hollow rectangle of the chain; the acceleration of the galvo axes comes from the experiment.

    Parameters
    ----------
    context : BuildContext
        Values of the running experiment (``accel_a_um``, power range, FOV of the objective).
    power_mw : float
        Laser power (checked against the attenuator calibration when its range is known).
    omit_layers_below_top, side_opening_width, side_opening_layers
        The variant (``VARIANTS``).

    Returns
    -------
    HollowRectangle

    Raises
    ------
    ValueError
        If the acceleration is unknown, or a floor line with its run-up and run-out does not fit into the field
        of view of the objective, or the power lies outside the calibration.
    """

    if context.power_min_mw is not None and context.power_max_mw is not None:
        context.check_power(power_mw)
    acceleration = context.accel_a_um
    if not math.isfinite(acceleration) or acceleration <= 0:
        raise ValueError("The acceleration of the galvo axes (accel_a_um) is unknown; the floor and ceiling lines "
                         "need it for their run-up.")
    from nanofactorysystem.experiment_spec import OBJECTIVE_DEFAULTS

    fov = OBJECTIVE_DEFAULTS[context.objective or OBJECTIVE].fov_um
    # floor / ceiling lines alternate between x and y: the longer side has to fit
    travel = SIZE_UM + 2 * max_runout_um(VELOCITY_UM_S, acceleration)
    if travel > fov:
        raise ValueError(f"A floor line with run-up and run-out needs {travel:.1f} µm, more than the field of view "
                         f"of {fov:.0f} µm (velocity {VELOCITY_UM_S} µm/s, acceleration {acceleration} µm/s²).")
    return HollowRectangle(center=Point3D(0, 0, -SUBSTRATE_OVERLAP_UM), base_height=FLOOR_UM,
                           hollow_height=CHANNEL_UM, top_height=CEILING_UM, width=WIDTH_UM, length=LENGTH_UM,
                           min_opening=CHANNEL_WIDTH_UM, hatch_size=HATCH_UM, slice_size=SLICE_UM,
                           velocity=VELOCITY_UM_S, acceleration=acceleration, power=power_mw,
                           hatching_direction=HatchingDirection.X, alternate_hatching_direction=True,
                           omit_layers_below_top=omit_layers_below_top, side_opening_width=side_opening_width,
                           side_opening_layers=side_opening_layers)


# ------------------------------------------------------------------------------------------------
# Experiment descriptions
# ------------------------------------------------------------------------------------------------
def structures(kind: str) -> list[StructureSpec]:
    """ The nine identical structures of one experiment.

    Parameters
    ----------
    kind : {"reference", "gap", "defect"}

    Returns
    -------
    list of StructureSpec
    """

    if kind not in VARIANTS:
        raise ValueError(f"Unknown variant {kind!r}; one of {KINDS}")
    call = hollow_rectangle(power_mw=POWER_mW, **VARIANTS[kind])
    return [StructureSpec(f"hollow_{kind}_{i}", factory=call, power_mw=POWER_mW, axes="ABZ",
                          structure_type=StructureType.NORMAL)
            for i in range(GRID[0] * GRID[1])]


def dhm_recipes() -> dict:
    """ Legacy captures: before (background on the empty field), every layer, after. """

    phases = {"before": {"n_frames": N_FRAMES_BEFORE}, "after": {"n_frames": N_FRAMES_AFTER},
              "layer": {"n_frames": N_FRAMES_LAYER} if LAYER_CAPTURES else {"mode": "off"}}
    return RecipeSet(default=DhmRecipe(mode="legacy_raw"), phases=phases).to_dict()


DESCRIPTIONS = {
    "reference": "Hollow rectangle 75 x 75 x 9 µm (floor 3 µm incl. 1 µm in the substrate, U channel 3 µm, "
                 "ceiling 3 µm), channel 25 µm wide open at -x; reference without defect.",
    "gap": f"As the reference, but the {GAP_LAYERS} channel layers below the ceiling are left out "
           f"({GAP_LAYERS * SLICE_UM:.1f} µm gap between walls and ceiling).",
    "defect": f"As the reference, with an opening of {OPENING_WIDTH_UM:g} µm through the +y side wall at the dead "
              f"end of the channel, {OPENING_LAYERS} layers ({OPENING_LAYERS * SLICE_UM:.1f} µm) from the channel "
              f"floor.",
}


def experiment_spec(kind: str, center: Optional[Point2D] = None) -> ExperimentSpec:
    """ One experiment of the chain.

    Parameters
    ----------
    kind : {"reference", "gap", "defect"}
    center : Point2D, optional
        Absolute center of the grid; default ``CENTERS[kind]``.

    Returns
    -------
    ExperimentSpec
    """

    if kind not in VARIANTS:
        raise ValueError(f"Unknown variant {kind!r}; one of {KINDS}")
    sys_args = default_sys_args()
    sys_args["attenuator"]["fitKind"] = "quadratic"
    sys_args["sample"]["name"] = f"hollow_rect_{kind}"
    sys_args["focus"]["exposureValue"] = 120
    sys_args["layer"]["laserPower"] = 0.7               # power for the resin interface detection

    return ExperimentSpec(
        name=f"hollow_rect_{kind}",
        description=DESCRIPTIONS[kind] + f" {GRID[0]} x {GRID[1]} copies, {POWER_mW} mW, hatch / slice "
                                         f"{HATCH_UM} / {SLICE_UM} µm, {VELOCITY_UM_S:g} µm/s ABZ.",
        tags=["hollow_rect_chain", kind, "HollowRectangle", "IFOV_off"],
        objective=OBJECTIVE,
        center=center if center is not None else CENTERS[kind],
        grid=GRID,
        structure_size_um=SIZE_UM,
        fov_um=None,
        margin_um=MARGIN_UM,
        padding_um=PADDING_UM,
        drop_direction=None,                            # DOWN for 63x: the ceiling is printed first
        z_max_um=None,
        skip_corner=SKIP_CORNER,                              # corner markers + QR code
        corner=None,
        structures=structures(kind),
        program_source=ProgramSource.DRAWING,
        setup="IFOV_off",
        default_power_mw=0.7,                           # corner markers and QR code
        low_speed_um_s=1000.0,
        high_speed_um_s=5000.0,
        plane_fit_mode=PlaneFitMode.CORNERS,
        n_mid_points=0,
        tilt_warning_um=1.0,
        dhm_usage=True,
        dhm_recipes=dhm_recipes(),
        opl_start_um=OPL_VALUE,                             # as in the print of 2026-04
        camera_capture=True,
        overview_capture=True,
        axis_exercise=axis_exercise_setting(AXIS_EXERCISE, AXIS_EXERCISE_VARIANT),
        overview_single_images=False,
        materials={"resin": "SZ2080"},
        voxel_material=None,
        voxel_database=None,
        layer_overhead_s=5.0,
        sys_args=sys_args,
    )


def substrate_spec(data_root: Optional[Path] = None) -> SubstrateSpec:
    """ The substrate of the chain.

    Parameters
    ----------
    data_root : Path, optional
        Data root instead of ``dataRoot`` of the user (dry runs).

    Returns
    -------
    SubstrateSpec
    """

    return SubstrateSpec(
        user=USER,
        objective=OBJECTIVE,
        resin_edges=RESIN_EDGES,
        label=SUBSTRATE_LABEL,
        # LAB: substrate and resin of this print
        material={"substrate": "boro-silicate glass", "thickness_um": 700.0, "resin": "SZ2080",
                  "resin_thickness_um": 75.0},
        substrate_material="",
        substrate_type="slide",
        dimensions=None,
        resin_batch=None,                               # LAB: batch of the resin bottle
        resin_thickness_um=None,
        application="drop",
        notes="HollowRect chain reference -> gap -> side opening (mains/Experiments/hollow_rect/"
              "chain_hollow_rect.py, T224).",
        data_root=data_root,
        allow_synced_root=False,
    )


def experiments(only: Optional[Sequence[str]] = None) -> list[SubstrateExperiment]:
    """ The experiments in print order (all three, or ``only`` those named). """

    kinds = [k for k in KINDS if only is None or k in only]
    unknown = set(only or ()) - set(KINDS)
    if unknown:
        raise ValueError(f"Unknown variants {sorted(unknown)}; one of {KINDS}")
    return [SubstrateExperiment(experiment_spec(kind)) for kind in kinds]


def time_summary(folders: Sequence[Path]) -> list[tuple[str, float]]:
    """ Print the estimated printing time of every experiment folder and the sum. """

    from nanofactorysystem.storage import ExperimentStore

    rows = []
    for folder in folders:
        record = ExperimentStore.open(folder).read()
        rows.append((Path(folder).name, float((record.time_estimate or {}).get("total_s", 0.0))))
    for name, seconds in rows:
        print(f"  {name:48s} {seconds / 60:7.1f} min")
    print(f"  {'sum':48s} {sum(s for _, s in rows) / 60:7.1f} min (estimate; plane fit and overviews come on top)")
    return rows


def main(*, only: Optional[Sequence[str]] = None, backend=None, plane=None, data_root: Optional[Path] = None,
         material_registry=None) -> list[Path]:
    """ Check the layout and print the chain; on the lab PC every step is confirmed in a message box.

    Parameters
    ----------
    only : sequence of str, optional
        Print only these variants (in chain order).
    backend : DummyBackend, optional
        None: the lab hardware. A backend object for a dry run (no questions, no plots).
    plane : ZFunction, optional
        Known substrate plane for dry runs.
    data_root : Path, optional
        Data root instead of the user's default location.
    material_registry : MaterialRegistry, optional

    Returns
    -------
    list of Path
        The experiment folders.

    Raises
    ------
    RuntimeError
        On the lab hardware while ``POSITIONS_CONFIRMED`` is False.
    """

    from nanofactorysystem.substrate_plan import run_substrate

    interactive = backend is None
    if interactive and not POSITIONS_CONFIRMED:
        raise RuntimeError("Enter RESIN_EDGES and CENTERS of this substrate and set POSITIONS_CONFIRMED = True "
                           "before printing the HollowRect chain.")
    return run_substrate(substrate_spec(data_root), experiments(only), backend=backend, plane=plane,
                         confirm=messagebox_confirm if interactive and ASK_EACH_STEP else None,
                         confirm_between=messagebox_confirm if interactive and ASK_BETWEEN else None,
                         show_plot=interactive and SHOW_PLOTS, material_registry=material_registry)


def check(only: Optional[Sequence[str]] = None, show: bool = True):
    """ Check the layout of the chain on the resin drop and plot it, without hardware.

    Returns
    -------
    list of Area
    """

    from nanofactorysystem.substrate_plan import check_layout, plot_substrate

    substrate = substrate_spec()
    areas = check_layout(substrate, experiments(only))
    for area in areas:
        print(f"  {area.name:24s} x {area.lower[0]:8.0f} .. {area.upper[0]:8.0f} µm, "
              f"y {area.lower[1]:8.0f} .. {area.upper[1]:8.0f} µm")
    plot_substrate(substrate, areas, show=show)
    return areas


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dry-run", action="store_true", help="run on simulated hardware")
    parser.add_argument("--layout", action="store_true", help="only check and plot the layout")
    parser.add_argument("--only", nargs="+", choices=KINDS, help="only these variants")
    options = parser.parse_args()
    if options.layout:
        check(options.only)
        print("Layout OK: no overlap, every experiment inside the resin drop.")
    elif options.dry_run:
        import matplotlib

        matplotlib.use("Agg")
        from nanofactorysystem.backends.dummy.dry_run import dry_run

        with dry_run(USER) as simulated:
            folders = main(only=options.only, backend=simulated.backend, plane=simulated.plane,
                           data_root=simulated.workdir / "data")
            print("Dry run finished:", *folders, sep="\n  ")
            time_summary(folders)
    else:
        main(only=options.only)
