##########################################################################
# Copyright (c) 2026 Hannes Robben                                       #
# <hannes.robben@phoenixd.uni-hannover.de>                               #
# This program is free software under the terms of the MIT license.      #
##########################################################################
"""Golden Print GP-01: the reference structures of the golden base, one experiment per objective (T216).

The golden base (``_system/DATENBEDARF_UND_GOLDEN_BASE_2026-12-06.md``) is the frozen data set every
repository checks its results against. GP-01 prints its structures, each in its own grid cell next to
an empty cell for the background hologram (checkerboard), and takes 32 DHM frames per structure before
(empty field = in-situ background, protocol A) and after printing (object). Layer captures are off.

=========  ===============================================  ====================  ========================
Name       Structure                                        Size (63x; 20x × 3)   Used for
=========  ===============================================  ====================  ========================
S1_a..c    2 × 2 quadrants 0.5 / 1 / 2 / 4 µm high          40 × 40 µm            Δn, heights, unwrapping,
           (three repetitions for the ICC)                                         focus
S2         stair of 8 steps of 0.25 µm                      48 × 12 µm            unwrapping, edges
S3         DOE (placeholder until the publication design    50 × 50 µm            link to the old data
           is delivered, data item D1)
S4         calibration cross + square outline               30 × 30 µm            field ↔ camera ↔ DHM
S5         asymmetric L mark (orientation, mirror)           20 × 20 µm            axes (T183)
S6         Fresnel lens, f = 500 µm (optional: only with    60 µm Ø               smooth large structure,
           both refractive indices set)                                           2π zones
=========  ===============================================  ====================  ========================

Every structure is an IFOV height map (``HeightMap_IFOV``) on a 1 µm socket that lies in the substrate
(bottom layer at z = −1 µm), with adaptive slicing so every height of the map is reached exactly. The
corner markers and the QR code of the experiment are printed as usual (QR = experiment UUID).

Values that depend on the lab are marked ``# LAB:``. The print parameters come from the parameter tests
(lab block LP4); until they are entered, ``PARAMETERS_FROM_LP4 = False`` makes a real run stop before
anything is printed (layout check and dry run still work).

Run (with ``mains/`` as working directory)
------------------------------------------
- Check the layout only (no hardware): ``python -m Experiments.golden_base.gp01 --layout --objective 63x``
- Dry run on simulated hardware:       ``python -m Experiments.golden_base.gp01 --dry-run --objective 63x``
- Lab PC (every step confirmed):       ``python -m Experiments.golden_base.gp01 --objective 63x``
"""
import argparse
import math
from pathlib import Path
from typing import Optional

import numpy as np

from nanofactorysystem.aerobasic.programs.drawings.height_map import HeightMap_IFOV
from nanofactorysystem.devices.coordinate_system import Point2D, Point3D
from nanofactorysystem.experiment import ProgramSource, StructureType
from nanofactorysystem.experiment_spec import ExperimentSpec, StructureSpec, default_sys_args, messagebox_confirm
from nanofactorysystem.measurement.recipe import DhmRecipe, RecipeSet
from nanofactorysystem.plane_fitting import PlaneFitMode
from nanofactorysystem.structure_factories import BuildContext, structure_factory
from nanofactorysystem.substrate_plan import SubstrateExperiment, SubstrateSpec

# ------------------------------------------------------------------------------------------------
# Lab settings
# ------------------------------------------------------------------------------------------------
USER = "Hannes"                                      # user key "user:<name>" of ~/nanofactory.json
OBJECTIVES = {"63x": "Zeiss 63x", "20x": "Zeiss 20x"}
SCALE = {"Zeiss 63x": 1.0, "Zeiss 20x": 3.0}         # lateral sizes of the 20x print: 3 × those of the 63x
# LAB: edges of the resin drop measured with the camera: right, left, near, far
RESIN_EDGES = [[-4900, -2300], [4300, -700], [-800, -5900], [-200, 3600]]
CENTER = Point2D(0, 0)                               # LAB: center of the GP-01 grid (absolute stage µm)
SUBSTRATE_LABEL: Optional[str] = None                # LAB: e.g. "HR-26-010"; None = next free label
ASK_EACH_STEP = True                                 # confirm plane fit and printing inside the experiment
SHOW_PLOTS = True                                    # layout plot window (must be closed to continue)

# LAB: print parameters from the parameter tests (lab block LP4); set PARAMETERS_FROM_LP4 = True after entering them
PARAMETERS_FROM_LP4 = False
POWER_mW = {"Zeiss 63x": 0.5, "Zeiss 20x": 1.0}      # placeholder values until LP4
HATCH_UM = {"Zeiss 63x": 0.2, "Zeiss 20x": 0.4}      # placeholder values until LP4
SLICE_UM = 0.25                                      # every height of GP-01 is a multiple of 0.25 µm
SUBSTRATE_OVERLAP_UM = 1.0                           # socket written into the substrate (adhesion)
IFOV_VELOCITY_MM_S = {"Zeiss 63x": 5.0, "Zeiss 20x": 10.0}   # metadata; IFOV writes at the objective's speed

# DHM captures (protocol A): 32 frames before (empty field = background) and after printing, no layer captures
N_FRAMES = 32

# Optics of the Fresnel lens S6 (no silent defaults, G7): set both indices at the DHM wavelength from the
# material registry (state cured_developed for the developed lens in air); None leaves the S6 cell empty.
WAVELENGTH_UM = 0.674994
FRESNEL_N_STRUCTURE: Optional[float] = None          # LAB: registry SZ2080 cured_developed at 674.994 nm
FRESNEL_N_SURROUND: Optional[float] = None           # LAB: 1.0 for air (developed)
FRESNEL_FOCAL_UM = 500.0
FRESNEL_DIAMETER_UM = 60.0

# Geometry of the 63x print (µm); the 20x print scales the lateral sizes with SCALE, never the heights
S1_QUADRANT_UM = 20.0
S1_HEIGHTS_UM = [[0.5, 1.0], [2.0, 4.0]]             # row 0 = +y edge (image orientation, origin "upper")
S2_STEP_UM = (6.0, 12.0)                             # (x, y) size of one stair step
S2_HEIGHTS_UM = [0.25 * (k + 1) for k in range(8)]   # 0.25 ... 2.0 µm along +x
S3_FIELD_UM = 10.0                                   # DATA (D1): replace by the design of the publication
S3_LEVELS = [                                        # chain DOE (mains/Experiments/chain_rectangle_doe_lens.py)
    [4, 4, 2, 0, 2],
    [5, 0, 3, 4, 3],
    [2, 2, 0, 5, 3],
    [2, 1, 0, 4, 2],
    [5, 2, 1, 2, 4],
]
S3_STEP_UM = 0.5
S4_SIZE_UM = 30.0
S4_LINE_UM = 2.0
S4_HEIGHT_UM = 1.0
S5_SIZE_UM = 20.0
S5_LINE_UM = 3.0
S5_HEIGHT_UM = 1.0
MARK_PIXEL_UM = 0.5                                  # raster of the binary marks S4, S5 and of the lens S6

STRUCTURE_ORDER = ["S1_a", "S2", "S3", "S1_b", "S4", "S5", "S1_c", "S6"]


# ------------------------------------------------------------------------------------------------
# Height maps (µm above the substrate; pure functions, tested without hardware)
# ------------------------------------------------------------------------------------------------
def steps_map() -> np.ndarray:
    """ S1: 2 × 2 quadrants, heights ``S1_HEIGHTS_UM`` (row 0 = +y edge). """

    return np.asarray(S1_HEIGHTS_UM, dtype=float)


def stair_map() -> np.ndarray:
    """ S2: one row of 8 steps rising along +x. """

    return np.asarray([S2_HEIGHTS_UM], dtype=float)


def doe_map() -> np.ndarray:
    """ S3: DOE levels × ``S3_STEP_UM`` (placeholder design, see D1). """

    return np.asarray(S3_LEVELS, dtype=float) * S3_STEP_UM


def _grid(size_um: float, pixel_um: float) -> tuple[np.ndarray, np.ndarray]:
    n = int(round(size_um / pixel_um))
    coordinates = (np.arange(n) - (n - 1) / 2) * pixel_um
    x, y = np.meshgrid(coordinates, -coordinates)    # row 0 = +y
    return x, y


def cross_square_map(size_um: float, line_um: float, height_um: float, pixel_um: float) -> np.ndarray:
    """ S4: a centred cross and a square outline of width ``line_um`` along the edge of the field.

    Parameters
    ----------
    size_um, line_um, height_um, pixel_um : float
        Field edge, line width, height and raster.

    Returns
    -------
    np.ndarray
        Binary height map (0 or ``height_um``).
    """

    x, y = _grid(size_um, pixel_um)
    half = size_um / 2
    cross = (np.abs(x) < line_um / 2) | (np.abs(y) < line_um / 2)
    outline = (np.maximum(np.abs(x), np.abs(y)) > half - line_um)
    return np.where(cross | outline, height_um, 0.0)


def l_mark_map(size_um: float, line_um: float, height_um: float, pixel_um: float) -> np.ndarray:
    """ S5: an L (vertical bar at −x, foot at −y) plus a dot in the +x / +y quadrant.

    No rotation or mirror of the map equals the map itself, so the image shows both the orientation
    and a mirror of the axes.

    Returns
    -------
    np.ndarray
        Binary height map (0 or ``height_um``).
    """

    x, y = _grid(size_um, pixel_um)
    half = size_um / 2
    bar = (x < -half + line_um) & (y > -half)
    foot = (y < -half + line_um) & (x < half / 3)
    dot = (np.abs(x - half / 2) < line_um / 2) & (np.abs(y - half / 2) < line_um / 2)
    return np.where(bar | foot | dot, height_um, 0.0)


def fresnel_map(diameter_um: float, focal_um: float, wavelength_um: float, n_structure: float,
                n_surround: float, pixel_um: float) -> np.ndarray:
    """ S6: Fresnel lens with 2π zones of height ``λ / (n_structure − n_surround)``.

    Phase of a thin lens ``φ(r) = −π r² / (λ f)``, wrapped to [0, 2π) and converted to height; zero
    outside the aperture.

    Raises
    ------
    ValueError
        If the index contrast is not positive.
    """

    delta_n = n_structure - n_surround
    if not delta_n > 0:
        raise ValueError(f"n_structure ({n_structure}) must be larger than n_surround ({n_surround})")
    zone_um = wavelength_um / delta_n
    x, y = _grid(diameter_um, pixel_um)
    r2 = x ** 2 + y ** 2
    phase = np.mod(-math.pi * r2 / (wavelength_um * focal_um), 2 * math.pi)
    heights = phase / (2 * math.pi) * zone_um
    heights[r2 > (diameter_um / 2) ** 2] = 0.0
    return heights


def height_map_of(name: str, objective: str) -> tuple[np.ndarray, tuple[float, float]]:
    """ Height map and pixel pitch (x, y) of one GP-01 structure.

    Parameters
    ----------
    name : str
        ``"S1"`` … ``"S6"`` (the repetition letter of S1 is ignored).
    objective : str
        ``"Zeiss 63x"`` or ``"Zeiss 20x"``: lateral sizes × ``SCALE[objective]``.

    Returns
    -------
    (np.ndarray, (float, float))
    """

    scale = SCALE[objective]
    kind = name.split("_")[0]
    if kind == "S1":
        return steps_map(), (S1_QUADRANT_UM * scale, S1_QUADRANT_UM * scale)
    if kind == "S2":
        return stair_map(), (S2_STEP_UM[0] * scale, S2_STEP_UM[1] * scale)
    if kind == "S3":
        return doe_map(), (S3_FIELD_UM * scale, S3_FIELD_UM * scale)
    pixel = MARK_PIXEL_UM * scale
    if kind == "S4":
        return cross_square_map(S4_SIZE_UM * scale, S4_LINE_UM * scale, S4_HEIGHT_UM, pixel), (pixel, pixel)
    if kind == "S5":
        return l_mark_map(S5_SIZE_UM * scale, S5_LINE_UM * scale, S5_HEIGHT_UM, pixel), (pixel, pixel)
    if kind == "S6":
        if FRESNEL_N_STRUCTURE is None or FRESNEL_N_SURROUND is None:
            raise ValueError("S6 needs FRESNEL_N_STRUCTURE and FRESNEL_N_SURROUND (material registry)")
        # f × scale² keeps the number of zones (and the zone widths relative to the diameter)
        return fresnel_map(FRESNEL_DIAMETER_UM * scale, FRESNEL_FOCAL_UM * scale ** 2, WAVELENGTH_UM,
                           FRESNEL_N_STRUCTURE, FRESNEL_N_SURROUND, pixel), (pixel, pixel)
    raise ValueError(f"unknown GP-01 structure {name!r}")


# ------------------------------------------------------------------------------------------------
# Structure factory: stored by name and arguments in experiment_spec.json
# ------------------------------------------------------------------------------------------------
@structure_factory("gp01.height_map")
def gp01_structure(context: BuildContext, *, name: str, objective: str, power_mw: float,
                   hatch_um: float) -> HeightMap_IFOV:
    """ One GP-01 structure as an IFOV height map on a socket in the substrate.

    Parameters
    ----------
    context : BuildContext
        Values of the running experiment.
    name : str
        Structure name (``"S1_a"`` … ``"S6"``).
    objective : str
        Objective the sizes are set up for; must be the running objective.
    power_mw, hatch_um : float
        Laser power and hatch distance.

    Returns
    -------
    HeightMap_IFOV
    """

    running = context.objective or objective
    if running != objective:
        raise ValueError(f"GP-01 {name} is set up for {objective}, the experiment runs with {running}")
    if context.power_min_mw is not None and context.power_max_mw is not None:
        context.check_power(power_mw)
    heights, pitch = height_map_of(name, objective)
    return HeightMap_IFOV(Point3D(0, 0, -SUBSTRATE_OVERLAP_UM), heights, pitch, SUBSTRATE_OVERLAP_UM,
                          slice_size=SLICE_UM, hatch_size=hatch_um, socket_slice_size=SLICE_UM,
                          socket_hatch_size=hatch_um, velocity=IFOV_VELOCITY_MM_S[objective], power=power_mw,
                          objective=objective, alternating_hatch=True, adaptive_slicing=True)


# ------------------------------------------------------------------------------------------------
# Experiment description
# ------------------------------------------------------------------------------------------------
def structure_names() -> list[str]:
    """ The printed structures in print order (S6 only with both refractive indices). """

    fresnel = FRESNEL_N_STRUCTURE is not None and FRESNEL_N_SURROUND is not None
    return [n for n in STRUCTURE_ORDER if n != "S6" or fresnel]


def structures(objective: str) -> list[StructureSpec]:
    """ 4 × 4 grid as a checkerboard: every structure has empty neighbours for the background.

    Cells are filled row by row; ``(row + column)`` even holds a structure, odd stays empty.

    Returns
    -------
    list of StructureSpec
        16 entries (empty cells included).
    """

    names = iter(structure_names())
    entries = []
    for index in range(16):
        row, column = divmod(index, 4)
        name = next(names, None) if (row + column) % 2 == 0 else None
        if name is None:
            entries.append(StructureSpec.empty())
            continue
        power = POWER_mW[objective]
        call = gp01_structure(name=name, objective=objective, power_mw=power, hatch_um=HATCH_UM[objective])
        entries.append(StructureSpec(name, factory=call, power_mw=power, axes="XYZ",
                                     structure_type=StructureType.IFOV))
    return entries


def dhm_recipes() -> dict:
    """ Protocol A: ``N_FRAMES`` frames before and after every structure, no layer captures (legacy path). """

    return RecipeSet(default=DhmRecipe(mode="legacy_raw", n_frames=N_FRAMES),
                     phases={"layer": {"mode": "off"}}).to_dict()


def experiment_spec(objective: str = "Zeiss 63x", center: Optional[Point2D] = None) -> ExperimentSpec:
    """ GP-01 for one objective.

    Parameters
    ----------
    objective : {"Zeiss 63x", "Zeiss 20x"}
    center : Point2D, optional
        Absolute center of the grid; default ``CENTER``.

    Returns
    -------
    ExperimentSpec
    """

    if objective not in SCALE:
        raise ValueError(f"GP-01 is set up for {sorted(SCALE)}, not {objective!r}")
    sys_args = default_sys_args()
    sys_args["attenuator"]["fitKind"] = "quadratic"
    sys_args["sample"]["name"] = f"gp01_{objective.split()[-1]}"
    sys_args["layer"]["laserPower"] = 0.7                # power for the resin interface detection
    names = ", ".join(structure_names())
    return ExperimentSpec(
        name=f"gp01_{objective.split()[-1]}",
        description=(f"Golden Print GP-01 ({objective}): {names} as IFOV height maps on a 1 µm socket in the "
                     f"substrate, checkerboard with empty cells for the background; DHM {N_FRAMES} frames "
                     f"before / after (protocol A). Print parameters from LP4: {PARAMETERS_FROM_LP4}."),
        tags=["golden_base", "GP-01", objective, "IFOV"],
        objective=objective,
        center=center if center is not None else CENTER,
        grid=(4, 4),
        structure_size_um=None,                         # grid cell = FOV of the objective
        fov_um=None,
        margin_um=None,
        padding_um=None,
        drop_direction=None,
        z_max_um=None,
        skip_corner=False,                              # corner markers + QR code (experiment UUID)
        corner=None,
        structures=structures(objective),
        program_source=ProgramSource.DRAWING,
        setup="IFOV_on",
        default_power_mw=0.7,
        low_speed_um_s=1000.0,
        high_speed_um_s=5000.0,
        plane_fit_mode=PlaneFitMode.CORNERS,
        n_mid_points=0,
        tilt_warning_um=1.0,
        dhm_usage=True,
        dhm_recipes=dhm_recipes(),
        opl_start_um=None,
        camera_capture=True,
        overview_capture=True,
        overview_single_images=False,
        materials={"resin": "SZ2080"},
        voxel_material=None,
        voxel_database=None,
        layer_overhead_s=5.0,
        sys_args=sys_args,
    )


def substrate_spec(objective: str = "Zeiss 63x", data_root: Optional[Path] = None) -> SubstrateSpec:
    """ The substrate of one GP-01 print (one substrate per objective). """

    return SubstrateSpec(
        user=USER,
        objective=objective,
        resin_edges=RESIN_EDGES,
        label=SUBSTRATE_LABEL,
        # LAB: substrate and resin of this print
        material={"substrate": "boro-silicate glass", "thickness_um": 170.0, "resin": "SZ2080",
                  "resin_thickness_um": 75.0},
        substrate_material="",
        substrate_type="cover_slip",
        dimensions={"shape": "round", "diameter_mm": 30.0, "thickness_um": 170.0},
        resin_batch="SZ2080",                            # LAB: batch of the resin bottle
        resin_thickness_um=None,
        application="drop",
        notes="Golden Print GP-01 (mains/Experiments/golden_base/gp01.py).",
        data_root=data_root,
        allow_synced_root=False,
    )


def experiments(objective: str = "Zeiss 63x") -> list[SubstrateExperiment]:
    """ The single GP-01 experiment of one objective. """

    return [SubstrateExperiment(experiment_spec(objective))]


def main(objective: str = "Zeiss 63x", *, backend=None, plane=None, data_root: Optional[Path] = None,
         material_registry=None) -> list[Path]:
    """ Check the layout and print GP-01; on the lab PC every step is confirmed in a message box.

    Raises
    ------
    RuntimeError
        On the lab hardware while ``PARAMETERS_FROM_LP4`` is False.
    """

    from nanofactorysystem.substrate_plan import run_substrate
    interactive = backend is None
    if interactive and not PARAMETERS_FROM_LP4:
        raise RuntimeError("Enter the print parameters from the parameter tests (LP4) and set "
                           "PARAMETERS_FROM_LP4 = True before printing GP-01.")
    return run_substrate(substrate_spec(objective, data_root), experiments(objective), backend=backend, plane=plane,
                         confirm=messagebox_confirm if interactive and ASK_EACH_STEP else None,
                         confirm_between=None, show_plot=interactive and SHOW_PLOTS,
                         material_registry=material_registry)


def check(objective: str = "Zeiss 63x", show: bool = True):
    """ Check the layout on the resin drop and plot it, without hardware. """

    from nanofactorysystem.substrate_plan import check_layout, plot_substrate
    substrate = substrate_spec(objective)
    areas = check_layout(substrate, experiments(objective))
    for area in areas:
        print(f"  {area.name:16s} x {area.lower[0]:8.0f} .. {area.upper[0]:8.0f} µm, "
              f"y {area.lower[1]:8.0f} .. {area.upper[1]:8.0f} µm")
    plot_substrate(substrate, areas, show=show)
    return areas


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--objective", choices=sorted(OBJECTIVES), default="63x")
    parser.add_argument("--dry-run", action="store_true", help="run on simulated hardware")
    parser.add_argument("--layout", action="store_true", help="only check and plot the layout")
    options = parser.parse_args()
    chosen = OBJECTIVES[options.objective]
    if options.layout:
        check(chosen)
        print("Layout OK: no overlap, the experiment lies inside the resin drop.")
    elif options.dry_run:
        import matplotlib
        matplotlib.use("Agg")
        from nanofactorysystem.backends.dummy.dry_run import dry_run
        with dry_run(USER) as simulated:
            folders = main(chosen, backend=simulated.backend, plane=simulated.plane,
                           data_root=simulated.workdir / "data")
        print("Dry run finished:", *folders, sep="\n  ")
    else:
        main(chosen)
