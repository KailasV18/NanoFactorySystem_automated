##########################################################################
# Copyright (c) 2022-2024 Reinhard Caspary                               #
# <reinhard.caspary@phoenixd.uni-hannover.de>                            #
# This program is free software under the terms of the MIT license.      #
##########################################################################
import copy
import dataclasses
import contextlib
import datetime
import gc
import json
import logging
import math
import os.path
import shutil
import time
import uuid
from logging import Logger
from pathlib import Path
from typing import Callable, Iterator, Optional, Literal
from enum import Enum

import cv2 as cv
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.patches import Ellipse, Rectangle
from scidatacontainer import Container

from nanofactorysystem import System, ImageContainer, mkdir, getLogger
from nanofactorysystem.aerobasic import SingleAxis, AxisStatusDataItem, WaitMode
from nanofactorysystem.stitching.tiling import SETTLE_DWELL_S
from nanofactorysystem.aerobasic.ascii import AerotechError
from nanofactorysystem.devices.aerotech.health import (EXEC_PROGRAM_NAMES, HealthReport, controller_health,
                                                       recover_r0, recover_r1, reset_controller)
from nanofactorysystem.devices.aerotech.loader import (DEFAULT_KB_PER_LINE, MemoryBudget, PartProgress,
                                                       ProgramRunner, last_statement_line, max_part_lines)
from nanofactorysystem.print_journal import append_event, layer_parts as journal_layer_parts, read_events
from nanofactorysystem.aerobasic.programs import AeroBasicProgram
from nanofactorysystem.aerobasic.programs.drawings import DrawableObject, DrawableAeroBasicProgram
from nanofactorysystem.aerobasic.programs.drawings.lines import Corner
from nanofactorysystem.aerobasic.programs.drawings.qr_code import QRCode, QrErrorCorrection
from nanofactorysystem.aerobasic.programs.setups import DefaultSetup, SetupIFOV
from nanofactorysystem.aerobasic.programs.axis_exercise import (AxisExerciseSpec, axis_exercise_program,
                                                                check_axis_exercise,
                                                                exercise_duration_s)
from nanofactorysystem.aerobasic.programs.optimize import optimize_file
from nanofactorysystem.aerobasic.programs.split import (MAX_PROGRAM_LINES, ProgramSplitError, count_lines,
                                                        existing_parts, remove_parts, split_program_file)
from nanofactorysystem.backends import BackendLike
from nanofactorysystem.devices.coordinate_system import CoordinateSystem, DropDirection, Unit, \
    Point2D, Point3D, Coordinate, ZFunction
from nanofactorysystem.devices.power_calibration import PowerCalibration, power_calibration
from nanofactorysystem.plane_fitting import (PlaneFitMode, interface_for, measure_plane, sample_points,
                                             structure_tilt)
from nanofactorysystem.storage import (CaptureRecord, CornerRecord, ExperimentRecord, ExperimentStore,
                                       LayoutRecord, PlaneFitRecord, StructureRecord, export_json,
                                       software_info, utc_timestamp, z_function_to_json)
from nanofactorysystem.storage.json_copies import export_progress, structures_list, write_json
from nanofactorysystem.utils.figures import finish_figure, new_figure, open_in_viewer, show_mode
from nanofactorysystem.storage.legacy import LegacyExperiment, is_legacy_folder, read_legacy
from nanofactorysystem.storage.summary import SUMMARY_NAME, format_table, summary
from nanofactorysystem.overview import Mosaic, field_of_view_um, grid_positions, stitch
from nanofactorysystem.reprint import missing_layers, select_layers
from nanofactorysystem.resume_layer import (LayerCompleteError, controller_logs, layer_stop_from_part,
                                            layer_stops_from_logs, plan_from_stop, write_resume_program)
from nanofactorysystem.resin_drop import drop_outline, has_drop_boundary
from nanofactorysystem.time_estimate import (DEFAULT_LAYER_OVERHEAD_S, TimeEstimate, estimate_program_s,
                                             format_duration)
from nanofactorysystem.storage.substrate_store import (SubstrateRecord, SubstrateStore, check_not_synced,
                                                       default_root, layout_area_um)
from nanofactorysystem.storage import schema
from nanofactorysystem.layout import draw_layout, experiment_layout
from nanofactorysystem.storage.experiment_store import STRUCTURE_PROGRAM_MODES
from nanofactorysystem.dhm_flow import DhmServiceFlow, capture_physics
from nanofactorysystem.dhm_recovery import recover_dhm_orphans
from nanofactorysystem.measurement import DhmRecipe, RecipeSet
from nanofactorysystem.voxel.materials import MaterialRegistry, material_names, unregistered_snapshot
from nanofactorysystem.utils.visualization import read_file, plot_movements
from nanofactorysystem.progress import OperationCancelled, Progress


# Width of the QR code with the experiment UUID (36 characters, error correction Q, pixel pitch 4 µm), centred on
# the upper edge of the experiment rectangle (add_qrcode_structure)
QR_CODE_WIDTH_UM = 140.0
# Extra border of the overview image around the corner markers in µm (T28)
OVERVIEW_BORDER_UM = 20.0


class PrintStoppedError(AerotechError):
    """Printing stopped at the first failed layer (``Experiment(stop_on_failure=True)``, T128).

    The failed layer is recorded in the experiment file with its error;
    ``Experiment.restart_experiment()`` prints it again and continues.
    """


# Axis exercise between printed programs (T231): its task and the file that keeps its settings for a restart
AXIS_EXERCISE_TASK = 2
AXIS_EXERCISE_FILE = "axis_exercise.json"
AXIS_EXERCISE_TOLERANCE_MM = 0.001


class AxisExerciseError(RuntimeError):
    """The run stopped in the axis exercise after a printed program part (T231).

    The part before the exercise counts as printed: a layer whose last part ran is recorded as printed;
    inside a split layer the layer is recorded as failed behind the last line of that part, so a restart
    continues there and nothing is exposed twice.

    Attributes
    ----------
    structure : str
    layer_id : int
    part : str
        File name of the part printed last.
    k, n : int
        Its number and the number of parts of the layer.
    last_line : int or None
        Last line of that part that ran.
    """

    def __init__(self, message: str, *, structure: str, layer_id, part: str, k: int, n: int,
                 last_line: Optional[int]):
        super().__init__(message)
        self.structure, self.layer_id, self.part = structure, layer_id, part
        self.k, self.n, self.last_line = k, n, last_line


@dataclasses.dataclass(frozen=True)
class CaptureProgress:
    """Progress of a capture series after one position (T255).

    Attributes
    ----------
    structure, phase : str
    done, total : int
        Positions taken so far and positions of the series.
    frames : int
        Holograms taken at this position (0 without DHM).
    elapsed_s, remaining_s : float
        Time since the series started, and the estimated time left (mean time per position).
    """

    structure: str
    phase: str
    done: int
    total: int
    frames: int
    elapsed_s: float
    remaining_s: float

    def text(self) -> str:
        """``position i / n of <structure>: <frames> frames, <elapsed> s, about <rest> s left``."""
        return (f"position {self.done} / {self.total} of {self.structure}: {self.frames} frames, "
                f"{self.elapsed_s:.0f} s, about {self.remaining_s:.0f} s left")


class CornerPosition(Enum):
    TL = 0
    TR = 1
    BR = 2
    BL = 3


# test for merge

class StructureType(Enum):
    DUMMY = 0
    NORMAL = 1
    CORNER = 2
    QRCODE = 3
    STITCHING = 4
    IFOV = 5
    REPEAT = 6


class ProgramSource(Enum):
    """ Where the layer programs of the structures of an experiment come from.

    Members
    -------
    DRAWING
        The drawing classes of ``aerobasic/programs/drawings`` (``Stair``,
        ``BinaryGrating_IFOV``, …): hand-written program generators stored in
        this package.
    SLICER
        Height data or a mesh sliced by ``aerobasic/slicer``
        (``Model3D_Slicer``); needs the IFOV setup.

    Phase data as input (future_todo.md F2) can be added as another member.
    """

    DRAWING = "drawing"
    SLICER = "slicer"

    @classmethod
    def parse(cls, value) -> "ProgramSource":
        """ Return the source for a member, its name or its value (any case). """

        if isinstance(value, cls):
            return value
        text = str(value)
        return cls[text.upper()] if text.upper() in cls.__members__ else cls(text.lower())



def _recording_settings(recording):
    """ ``RecordingSettings`` from the ``recording`` argument of :class:`Experiment` (None: no recording, T94). """

    if recording is None or recording is False:
        return None
    from nanofactorysystem.camera.recording import RecordingSettings
    if recording is True:
        return RecordingSettings()
    if isinstance(recording, RecordingSettings):
        return recording
    if isinstance(recording, dict):
        return RecordingSettings(**recording)
    raise TypeError(f"recording must be RecordingSettings, a dict or a bool, not {type(recording).__name__}")


def _feed_settings(camera_feed):
    """ ``FeedSettings`` from the ``camera_feed`` argument of :class:`Experiment` (None: no feed, T95). """

    if camera_feed is None or camera_feed is False:
        return None
    from nanofactorysystem.camera.service import FeedSettings
    if camera_feed is True:
        return FeedSettings()
    if isinstance(camera_feed, FeedSettings):
        return camera_feed
    if isinstance(camera_feed, dict):
        return FeedSettings(**camera_feed)
    raise TypeError(f"camera_feed must be FeedSettings, a dict or a bool, not {type(camera_feed).__name__}")

class Experiment(object):
    def __init__(self,
                 path: Optional[Path],
                 user: str,
                 objective: str,
                 logger: Logger,
                 sys_args: dict,
                 default_power: float,
                 low_speed_um: float,
                 high_speed_um: float,
                 resin_corner_tr: Point2D,
                 resin_corner_bl: Point2D,
                 structure_size: float,
                 margin: float,
                 padding: float,
                 absolute_grid_center: Point2D,
                 grid: tuple[int, int],
                 n_mid_points: int,
                 drop_direction: DropDirection,
                 corner_z: float,
                 corner_width: float,
                 corner_length: float,
                 corner_height: float,
                 corner_hatch: float,
                 corner_slice: float,
                 fov_dim: tuple[float, float],
                 *,
                 skip_corner: bool = False,
                 plane_fit_mode: PlaneFitMode | int | str = PlaneFitMode.GRID,
                 setup: Literal["IFOV_off", "IFOV_on"] = "IFOV_off",
                 substrate_information: dict=None,
                 backend: BackendLike = None,
                 resume: bool = False,
                 substrate: Optional[str] = None,
                 resin_edges=None,
                 layer_overhead_s: float = DEFAULT_LAYER_OVERHEAD_S,
                 overview_capture: bool = False,
                 overview_single_images: bool = False,
                 overview_pixel_um: float = 1.0,
                 data_root: Optional[Path] = None,
                 allow_synced_root: bool = False,
                 tilt_warning_um: float = 1.0,
                 camera_capture: bool = False,
                 camera_feed=None,
                 recording=None,
                 overview_downscale: int = 1,
                 program_source: ProgramSource | str = ProgramSource.DRAWING,
                 materials: Optional[dict[str, str]] = None,
                 material_registry=None,
                 plan_id: Optional[str] = None,
                 max_program_lines: Optional[int] | str = "auto",
                 stop_on_failure: bool = True,
                 program_loader: str = "library",
                 optimize_programs: bool = False,
                 structure_program: str = "compressed",
                 max_r1_per_structure: int = 2,
                 confirm_recovery: Optional[Callable[[str], bool]] = None,
                 max_layer_continuations: int = 5,
                 continue_failed_layers: bool = True,
                 dhm_recipes: Optional[RecipeSet | dict] = None,
                 events: Optional["EventBus"] = None,
                 control: Optional["RunControl"] = None,
                 resume_stopped: bool = False,
                 dhm_configurations: Optional[dict] = None,
                 galvo_calibration=None,
                 stitch_order: str = "LAYER_FIRST_SNAKE",
                 axis_exercise: Optional[AxisExerciseSpec | dict] = None):
        """ Experiment on one substrate.

        Only the newer parameters are documented here; see the class
        attributes for the others. All data is written through an
        :class:`ExperimentStore` into ``<path>/experiment.h5``; the JSON
        files in ``path`` are copies.

        Parameters
        ----------
        path : Path or None
            Experiment folder. None: a new folder
            ``<data root>/<substrate>/<experiment label>_<YYYYMMDD-HHMM>``
            below the default location (requires ``substrate``); the log
            file ``console.log`` is added in that folder.
        substrate_information : dict, optional
            Free information about the substrate (older scripts); stored in
            the experiment file. Use ``substrate`` for substrate records.
        layer_overhead_s : float
            Overhead per layer of the expected printing time (T28; default
            5 s for loading, captures and future reconstruction).
        overview_capture : bool
            Take a stitched camera overview of the experiment before and after
            printing (T28, see :meth:`capture_overview`); off by default, like
            ``camera_capture``.
        overview_single_images : bool
            Also store the single camera images of the overview (to check the
            stitching).
        overview_pixel_um : float
            Pixel size of the stitched overview in µm.
        resin_edges : sequence of (x, y), optional
            The four edge points of the resin drop in µm. The experiment
            center must then lie inside the ellipse through them (T62),
            otherwise inside the box ``resin_corner_bl``–``resin_corner_tr``.
            No drop check for dip-in.
        substrate : str, optional
            Label or UUID of a substrate created with
            :class:`SubstrateStore`. The experiment gets the next experiment
            label of the substrate and is entered into its index.
        data_root : Path, optional
            Data root with the substrates; default: :func:`default_root` of
            the user (``dataRoot`` in the config or
            ``~/Documents/Femtika_Experiment/<user>``).
        allow_synced_root : bool
            Accept a data root inside a synchronised folder (Seafile, …).
        plane_fit_mode : PlaneFitMode, int or str
            Where the substrate is measured (see :class:`PlaneFitMode`); the
            integers of older scripts (0, 1) are accepted.
        tilt_warning_um : float
            After the plane fit, a warning is logged if the substrate height
            under a structure varies by more than this value.
        camera_capture : bool
            Take camera images before, during and after printing (in
            ``measure()``). Off by default; it is an experiment choice and
            therefore an argument here, not a camera setting in ``sys_args``.
        camera_feed : FeedSettings, dict or bool, optional
            Start the live camera feed (T95, ``docs/design/CAMERA_LIVE.md`` §6) as soon as the system is
            open: a ``camera.service.FeedSettings``, its fields as dict, or True for the defaults (5 fps,
            exposure following the measurement exposure). Consumers subscribe with
            ``experiment.camera.subscribe(max_fps=…)``; the feed stops when the experiment closes. Default
            None: no camera thread runs, nothing changes.
        recording : RecordingSettings, dict or bool, optional
            Record the print from the camera feed (T94): a ``camera.recording.RecordingSettings``, its fields
            as dict, or True for the defaults (one MP4 per structure, codec ``mp4v``). Files go to
            ``recordings/`` next to the experiment file; ``/recordings/<name>`` maps every frame to the
            structure and layer printed at that time. Starts the camera feed with its defaults if
            ``camera_feed`` is not given. Default None: nothing is recorded.
        overview_downscale : int
            Keep every n-th pixel of the stored overview mosaic (``capture_overview``, T94); default 1.
        program_source : ProgramSource or str
            Where the programs of the structures come from; stored with the
            experiment.
        materials : dict, optional
            Registry names per role (``"resin"``, ``"substrate"``,
            ``"medium"``). Roles not given come from the substrate record's
            material, then from ``sys_args["sample"]``. A snapshot of each
            material is stored in a new experiment file (T75); names given
            here or by the substrate are also written into
            ``sys_args["sample"]`` (decision M4).
        material_registry : MaterialRegistry, Path or False, optional
            Registry for the snapshots. None: the voxel database at its
            default path if that file exists (it is never created here);
            False: no registry (snapshots keep only the names).
        plan_id : str, optional
            Planned entry in the substrate index that this experiment takes
            the place of (written by ``substrate_plan.run_substrate``, T76).
        dhm_recipes : RecipeSet or dict, optional
            DHM recipes with overrides per phase and structure (T85,
            ``measurement.recipe``). None (default): the hologram counts of
            the callers (10 / 20 / 1) as before. With a set, its ``n_frames``
            (if given) replaces the count and ``mode = "off"`` skips the DHM
            capture; the service mode sends the resolved recipe. Stored in
            ``/metadata/dhm_recipes``.
        backend : {"real", "dummy"}, Backend or None
            Hardware backend passed to :class:`System`. None or ``"real"``
            (default) uses the lab hardware, ``"dummy"`` or a
            ``DummyBackend`` object simulated devices.
        resume : bool
            Continue the experiment stored in ``path`` (restart): its
            experiment file is opened and its UUID is kept. Without
            ``resume``, a folder that already contains an experiment file is
            refused, so that no earlier experiment is overwritten.
        max_program_lines : int, None or "auto"
            A layer program with more lines is split into parts by
            ``build_programs()`` (the build stops if a program cannot be
            split) and the parts are run one after another (``PROGRAM LOAD``
            fails above about 80 000 lines, T125;
            ``aerobasic.programs.split``); None never splits. ``"auto"``
            (default): 80 000 lines for the ASCII loader, and for the library
            loader the largest part the memory budget allows (T129).
        stop_on_failure : bool
            Stop printing at the first layer that fails (load refused, task
            error, early end), so that no structure is printed with gaps
            (T128, default). The failed layer is recorded with its error and
            :class:`PrintStoppedError` is raised; :meth:`restart_experiment`
            prints that layer again and continues. False: log the failure
            and continue with the next layer (the behaviour before T128).
        program_loader : {"library", "ascii"}
            How layer programs are loaded. ``"library"`` (default since the
            lab session of 2026-11-30): compiled through the A3200 C library
            in a worker process within the memory budget of the config section
            ``controller`` (``memoryBudgetGb``, ``memoryReserveGb``,
            ``compileKbPerLine``, ``libraryDll``), run on task 1 while the next
            part is compiled without a task (add-ahead, T129/T132,
            ``devices/aerotech/loader.py``). ``"ascii"``: ``PROGRAM LOAD`` over
            the ASCII interface on task 1, parts of at most 80 000 lines (the
            path before T129, still selectable; its loads end early after days
            of uptime, T176). Both continue a stopped layer behind its stop
            (T178).
        optimize_programs : bool
            Shorten every layer program while building with
            ``aerobasic.programs.optimize`` (trailing zeros, modal feed rates
            and axis words, collinear moves merged; the exposed path changes
            by at most 10 nm). Default False (T130, maintainer decision: opt-in
            until a lab print with optimised programs). The reduction is logged
            per structure.
        structure_program : {"compressed", "reference"}
            How the whole-structure program is stored in the experiment file
            (T124): ``"compressed"`` (default) as gzip-compressed UTF-8 bytes,
            ``"reference"`` only its SHA-256, line count and file (the layer
            programs are stored anyway).
        max_r1_per_structure : int
            Recovery level R1 (restart the ASCII interface, nothing moves) runs
            automatically when the controller is still not healthy after R0,
            at most this many times per structure, so that a persistent error
            never ends in a loop of restarts (T133, maintainer decision
            2026-11-26). Beyond the limit printing stops.
        confirm_recovery : callable, optional
            ``confirm(question) -> bool`` before recovery level R2 (controller
            reset), which is offered only before anything of the experiment
            was printed. Default: a message box on the lab hardware (a console
            message is too easy to miss), never on the dummy backend. A GUI
            passes its own dialog (T96).
        max_layer_continuations : int
            A layer that stops in the middle (early end, task error) is continued behind the
            stop in the same run, at most this many times per layer, if the controller is
            healthy after recovery R0/R1 (T178). The rest starts at the first laser-off move
            behind the last reported line, so no printed line is exposed twice. 0 switches
            this off (the layer is then continued by ``restart_experiment()``).
        continue_failed_layers : bool
            ``restart_experiment()`` continues a failed layer behind its stop (from the
            experiment file or the controller logs) instead of printing it again from its
            start (T178). False restores the former behaviour (T128: double exposure).
        events, control : EventBus, RunControl, optional
            Progress events and pause / abort / stop of a GUI (T97); without them nothing changes.
        resume_stopped : bool
            ``restart_experiment()`` skips a structure that was stopped with ``stop_now()``
            (status ``stopped``, P2) unless this is True; then it continues it behind the stop
            with a warning.
        galvo_calibration : GalvoStageCalibration, str, Path or "identity", optional
            Galvo ↔ stage transform of ``STITCHING`` structures (T203, S4–S6). None (default) loads the
            current ``galvo_stage_<objective>.json`` (T202) at every build and restart; a missing file
            is an error before program generation. ``"identity"`` writes the galvo coordinates
            uncalibrated (only for the calibration print itself); a path loads that file.
        stitch_order : {"LAYER_FIRST_SNAKE", "LAYER_FIRST", "TILE_FIRST"}
            Tile order of ``STITCHING`` structures (S1: all tiles of a layer in snake order).
        dhm_configurations : mapping or DhmConfigurations, optional
            Optical configuration and parameter sets of the DHM service per objective and phase
            (T210, ``measurement.configurations``); the service is configured once per session and
            phase and refuses to measure with an unknown configuration. None: the service measures
            with what it has loaded (former behaviour).

        Raises
        ------
        FileExistsError
            If ``path`` contains an experiment file and ``resume`` is False.
        ValueError
            If neither ``path`` nor ``substrate`` is given.
        SyncedFolderError
            If the data root lies in a synchronised folder.
        """

        self.user = str(user)
        self.objective = str(objective)
        self.log = logger
        self.max_program_lines = max_program_lines
        self.stop_on_failure = bool(stop_on_failure)
        self.program_loader = str(program_loader).lower()
        if self.program_loader not in ("ascii", "library"):
            raise ValueError(f"program_loader must be 'ascii' or 'library', not {program_loader!r}")
        self.optimize_programs = bool(optimize_programs)
        self.max_r1_per_structure = int(max_r1_per_structure)
        self.max_layer_continuations = int(max_layer_continuations)
        self.continue_failed_layers = bool(continue_failed_layers)
        self._confirm_recovery = confirm_recovery
        # T97: progress events and run control (no subscribers / no requests = scripts unchanged)
        from nanofactorysystem.run_control import EventBus, RunControl
        self.events = events if events is not None else EventBus()
        self.control = control if control is not None else RunControl(self.events)
        self.resume_stopped = bool(resume_stopped)
        # T203: galvo ↔ stage transform and tile order of stitched IFOV_off structures
        if stitch_order not in ("LAYER_FIRST_SNAKE", "LAYER_FIRST", "TILE_FIRST"):
            raise ValueError(f"Unknown stitch_order {stitch_order!r}")
        self.galvo_calibration = galvo_calibration
        self.stitch_order = stitch_order
        # T231: axis exercise after every printed program part (None = off)
        self.axis_exercise = (None if axis_exercise is None else
                              (axis_exercise if isinstance(axis_exercise, AxisExerciseSpec)
                               else AxisExerciseSpec.from_json(axis_exercise)).validate())
        self._exercise_parts = 0
        self._exercise_program: Optional[Path] = None
        self._stitch_layers: dict = {}  # structure → {layer_id: z layer} of layer-first stitching (T214)
        # T210: optical configuration / parameter set of the DHM service per objective and phase
        from nanofactorysystem.measurement.configurations import DhmConfigurations
        self.dhm_configurations = (dhm_configurations if isinstance(dhm_configurations, DhmConfigurations)
                                   else DhmConfigurations.from_mapping(dhm_configurations, folder=None))
        self._r1_used: dict[str, int] = {}
        self.structure_program_mode = str(structure_program).lower()
        if self.structure_program_mode not in STRUCTURE_PROGRAM_MODES:
            raise ValueError(f"structure_program must be one of {STRUCTURE_PROGRAM_MODES}, not {structure_program!r}")
        self._loader = None
        self._health_log: list[str] = []
        self._dhm_flow: Optional[DhmServiceFlow] = None
        self._dhm_recovered = False
        self._dhm_recovery_reason = "reconnect"

        # Substrate record and experiment folder
        self.substrate: Optional[SubstrateRecord] = None
        self.substrates: Optional[SubstrateStore] = None
        self.experiment_label = ""
        if substrate is not None:
            if data_root is None:
                root = default_root(self.user, allow_synced_root=allow_synced_root)
            else:
                root = Path(data_root)
                if not allow_synced_root:
                    check_not_synced(root)
            self.substrates = SubstrateStore(root)
            self.substrate = self.substrates.get(substrate)
            # T231: refused on dip-in also for single experiments (not only in run_substrate). The drop of these
            # resin edges decides; if they match no drop yet, every drop of the substrate counts.
            drop = self.substrate.drop_index(resin_edges)
            drops = self.substrate.resin_drops if drop is None else [self.substrate.resin_drops[drop]]
            for entry in drops:
                check_axis_exercise(entry.get("application", "drop"), [self.axis_exercise])
        if path is None:
            if self.substrate is None:
                raise ValueError("Either an experiment folder (path) or a substrate is needed.")
            if resume:
                raise ValueError("resume=True needs the folder of the stored experiment as path.")
            self.experiment_label = self.substrates.next_experiment_label(self.substrate.label)
            path = self.substrates.experiment_folder(self.substrate.label, self.experiment_label,
                                                     datetime.datetime.now())
            Path(path).mkdir(parents=True)
            self.log = getLogger(logfile=Path(path) / "console.log")
        self.path = Path(path)
        if self.axis_exercise is not None:  # kept for restart_experiment (parameters_from_dictionary)
            (self.path / AXIS_EXERCISE_FILE).write_text(json.dumps(self.axis_exercise.to_json(), indent=2),
                                                        encoding="utf-8")
        self.substrate_information = substrate_information
        # Runtime arguments as stored with the experiment; the tools get the drop direction from here
        self.sys_args = self._with_drop_direction(sys_args, drop_direction)
        # The resin drop of the experiment on its substrate (by its edges, T76) names the resin
        self.resin_drop = self.substrate.drop_index(resin_edges) if self.substrate is not None else None
        self.plan_id = plan_id
        self.dhm_recipes = (None if dhm_recipes is None else
                            dhm_recipes if isinstance(dhm_recipes, RecipeSet) else RecipeSet.from_dict(dhm_recipes))
        self.material_names = material_names(
            materials=materials,
            substrate_material=self.substrate.material_names(self.resin_drop) if self.substrate is not None else None,
            sample=self.sys_args.get("sample"))
        self._material_registry = material_registry
        self._with_material_names(self.sys_args, self.material_names)
        log_file = self._log_file()
        self._log_offset = Path(log_file).stat().st_size if log_file and Path(log_file).exists() else 0
        self.default_power = float(default_power)
        self.low_speed_um = float(low_speed_um)
        self.high_speed_um = float(high_speed_um)

        self.resin_corner_tr = np.array(resin_corner_tr.as_tuple(), dtype=float)
        self.resin_corner_bl = np.array(resin_corner_bl.as_tuple(), dtype=float)
        self.structure_size = float(structure_size)
        self.margin = float(margin)
        self.padding = float(padding)
        self.absolute_grid_center = np.array(absolute_grid_center.as_tuple(), dtype=float)
        self.resin_edges = [tuple(map(float, e)) for e in resin_edges] if resin_edges is not None and len(
            resin_edges) else None
        self._check_center(drop_direction)
        self.layer_overhead_s = float(layer_overhead_s)
        self.overview_capture = bool(overview_capture)
        self.recording = _recording_settings(recording)
        if int(overview_downscale) < 1:
            raise ValueError("overview_downscale must be >= 1")
        self.overview_downscale = int(overview_downscale)
        self.overview_single_images = bool(overview_single_images)
        self.overview_pixel_um = float(overview_pixel_um)
        self.fov_dimensions = fov_dim

        self.grid = np.array(grid, dtype=int)
        assert self.grid.shape == (2,)
        assert self.grid[0] > 0 and self.grid[1] > 0

        self.n_mid_points = int(n_mid_points)
        assert self.n_mid_points >= 0

        self.drop_direction = drop_direction
        self.plane_fit_mode = PlaneFitMode.parse(plane_fit_mode)
        self.tilt_warning_um = float(tilt_warning_um)
        self.camera_capture = bool(camera_capture)
        self.program_source = ProgramSource.parse(program_source)

        # Corner dimensions
        self.corner_z = float(corner_z)
        self.corner_width = float(corner_width)
        self.corner_length = float(corner_length)
        self.corner_height = float(corner_height)
        self.corner_hatch = float(corner_hatch)
        self.corner_slice = float(corner_slice)

        # UUID for this experiment; a resumed experiment keeps the UUID of its file
        stored = ExperimentStore.exists(self.path)
        if stored and not resume:
            raise FileExistsError(f"{self.path} contains an experiment already. Use a new folder, "
                                  f"or resume=True to continue that experiment.")
        legacy = None
        if stored:
            identification = ExperimentStore.open(self.path, self.log).read_identification()
            self.qr_text = identification["experiment_uuid"]
            self.experiment_label = identification["experiment_label"]
        elif resume and is_legacy_folder(self.path):
            # Folder written before the experiment file existed: imported, keeping its UUID if known
            legacy = read_legacy(self.path, 1 if drop_direction == DropDirection.UP else -1, setup)
            self.qr_text = legacy.uuid or str(uuid.uuid4())
            if legacy.uuid is None:
                self.log.warning("The UUID of the old experiment could not be recovered; a new one is used.")
        else:
            self.qr_text = str(uuid.uuid4())
        if self.substrate is not None and not self.experiment_label:
            # New experiment in an explicit folder: labelled like one in the substrate folder
            self.experiment_label = self.substrates.next_experiment_label(self.substrate.label)
        self.log.info(f"Experiment {self.qr_text}")

        # No plane fitting data yet
        self.plane_fit_function = None
        self.coordinate_system_grid_to_absolute = None

        # Init system object
        self.log.info("Initialize system object...")
        self.system = System(user, objective, logger, backend=backend, **self.sys_args)
        self.system.log_dir = self.path  # A3200.log belongs to the experiment
        feed = _feed_settings(camera_feed)
        if feed is None and self.recording is not None:
            feed = _feed_settings(True)  # a recording needs the feed (T94)
        if feed is not None:
            self.system.camera_service.start_feed(feed)

        # Set default laser power
        self.system.controller.power(default_power)

        # AeroTech A3200 API
        self.a3200 = self.system.a3200_new
        if setup == "IFOV_off":
            self.a3200.api(DefaultSetup())
        elif setup == "IFOV_on":
            self.a3200.api(SetupIFOV(objective=self.objective))
            # raise NotImplementedError(
            #     "The IFOV setup has to be adjusted again")
        else:
            raise NotImplementedError("Please use an existing setup!")

        # Acceleration rates of stages and galvanometer
        self.accel_x_mm = float(
            self.a3200.api.AXISSTATUS(SingleAxis.X, AxisStatusDataItem.AccelerationRate).replace(",", "."))
        # note 07.05.2026 - change acceleration to x accel in ifov because of an error
        self.accel_a_mm = float(
            self.a3200.api.AXISSTATUS(SingleAxis.A, AxisStatusDataItem.AccelerationRate).replace(",", ".")) if setup == "IFOV_off" else self.accel_x_mm/2
        self.accel_z_mm = float(
            self.a3200.api.AXISSTATUS(SingleAxis.Z, AxisStatusDataItem.AccelerationRate).replace(",", "."))
        self.accel_x_um = self.accel_x_mm / Unit.um.value
        self.accel_a_um = self.accel_a_mm / Unit.um.value
        self.accel_z_um = self.accel_z_mm / Unit.um.value

        # Initialize structures list with corners
        self.structures = []
        if not skip_corner:  # Skipping printing process of Corner+QR-Code
            self.add_corner_structures()
            if self.qr_text:
                self.add_qrcode_structure()

        # No programs yet
        self.structure_programs = None
        self.structure_configs = None
        self._build_report: Optional[Progress] = None  # progress / cancel of a running build (T187)
        self.skip_corner = bool(skip_corner)
        self.setup = setup

        # Experiment file: new, resumed, or created for a resumed folder without one
        self._stored_structures = set()  # names known to be in the experiment file
        self.store = self._open_store(stored, legacy)
        try:
            self._register_experiment()
            self._save_exp_dict()
        except BaseException:
            self.store.end_session("exception")
            raise

    def __enter__(self):
        return self

    @property
    def camera(self):
        """ The camera service of the system (``System.camera_service``, T93): ``subscribe``, ``latest``, … """

        return self.system.camera_service

    def __exit__(self, errtype, value, traceback):
        try:
            self._collect_dhm_results(wait=True, closing=True)
            if self._loader is not None:
                self._loader.close()
                self._loader = None
            self.system.close()
        finally:
            self._end_session(errtype)

    def _end_session(self, errtype) -> None:
        """ Store the logs of this session, set the status after an exception and end the session. """

        if errtype is None:
            reason = "finished"
        else:
            reason = "aborted" if issubclass(errtype, KeyboardInterrupt) else "exception"
        try:
            self.store.write_log("a3200", self.a3200.command_log())
            log_file = self._log_file()
            if log_file and Path(log_file).exists():
                with open(log_file, "rb") as fp:
                    fp.seek(self._log_offset)
                    self.store.write_log("console", fp.read().decode("utf-8", errors="replace"))
            if reason != "finished":
                self.store.set_status(schema.STATUS_ABORTED if reason == "aborted" else schema.STATUS_FAILED)
        finally:
            self.store.end_session(reason)
            self._save_exp_dict()
            self._update_substrate_index()

    @staticmethod
    def _with_material_names(sys_args: dict, names: dict[str, tuple[str, str, str]]) -> None:
        """ Write resin and substrate names that do not come from ``sys_args`` into ``sys_args["sample"]`` (M4). """

        for role, key in (("resin", "material"), ("substrate", "substrate")):
            if role in names and names[role][2] != "sys_args":
                sys_args.setdefault("sample", {})[key] = names[role][0]

    def _material_snapshots(self) -> dict[str, dict]:
        """ Snapshots of the experiment's materials for a new experiment file (T75).

        A registry that cannot be opened only gives a warning; the snapshots
        then keep the names (``known = False``).
        """

        registry, owned = self._material_registry, False
        if registry is None:
            try:
                registry, owned = MaterialRegistry.open_existing(), True
            except Exception as error:  # e.g. a configured path in a synchronised folder
                self.log.warning(f"Material registry not available: {error}")
                registry = None
        elif registry is False:
            registry = None
        elif not isinstance(registry, MaterialRegistry):
            registry, owned = MaterialRegistry(Path(registry)), True
        try:
            snapshots = {}
            for role, (name, batch, source) in self.material_names.items():
                if registry is None:
                    snapshot = unregistered_snapshot(name, role, batch=batch, name_source=source)
                else:
                    snapshot = registry.snapshot(name, role, batch=batch, name_source=source)
                    if not snapshot.known:
                        self.log.warning(f"Material {name!r} ({role}) is not in the material registry; "
                                         f"only its name is stored.")
                snapshots[role] = snapshot.to_dict()
            return snapshots
        finally:
            if owned and registry is not None:
                registry.close()

    @staticmethod
    def _with_drop_direction(sys_args: dict, drop_direction: DropDirection) -> dict:
        """ Return a copy of ``sys_args`` with ``layer.dropDirection`` set to the drop direction.

        Raises
        ------
        ValueError
            If ``sys_args`` names a different drop direction.
        """

        sys_args = copy.deepcopy(sys_args)
        layer = sys_args.setdefault("layer", {})
        given = str(layer.get("dropDirection", drop_direction.name)).upper()
        if given != drop_direction.name:
            raise ValueError(f"sys_args['layer']['dropDirection'] is {given}, but the experiment uses "
                             f"{drop_direction.name}.")
        layer["dropDirection"] = drop_direction.name
        return sys_args

    def _open_store(self, stored: bool, legacy: Optional[LegacyExperiment] = None) -> ExperimentStore:
        """ Open or create the experiment file and start a session.

        An old folder (``legacy``) is imported into a new experiment file
        (design decision D7); its files are left unchanged.
        """

        if stored:
            store = ExperimentStore.open(self.path, self.log)
            store.begin_session("restart")
            return store

        store = ExperimentStore.create(self.path, self._experiment_record(), self.log)
        store.begin_session("new" if legacy is None else "imported")
        try:
            attenuator = self.system.controller.attenuator
            store.write_calibration(attenuator.data, attenuator["fitKind"], attenuator["calibrationFile"])
            store.write_materials(self._material_snapshots())
            if self.dhm_recipes is not None:
                store.write_dhm_recipes(self.dhm_recipes.to_dict())
            store.write_layout(self._layout())
            if legacy is not None:
                self._import_legacy(store, legacy)
        except BaseException:
            store.end_session("exception")
            raise
        return store

    def _import_legacy(self, store: ExperimentStore, legacy: LegacyExperiment) -> None:
        """ Write the structures, programs and progress of an old folder into the new experiment file. """

        for structure in legacy.structures:
            attempted = sorted(legacy.attempted.get(structure.name, set()))
            if structure.name in legacy.finished:
                structure.status = "printed"
            elif attempted:
                structure.status = "printing"
            store.add_structure(structure)
            self._stored_structures.add(structure.name)
            for file in structure.layer_files:
                if self._absolute(file).exists():
                    store.write_layer_program(structure.name, self._layer_id(file),
                                              self._absolute(file).read_text(), file)
            for layer_id in attempted:
                store.update_progress(structure.name, layer_id, "ok", error="imported from print_progress.json")
        self.log.info(f"Imported {len(legacy.structures)} structures of the old experiment folder {self.path}")

    def _experiment_record(self) -> ExperimentRecord:
        """ Return identification and metadata of this experiment for a new experiment file. """

        values = {
            "default_power": self.default_power, "low_speed_um": self.low_speed_um,
            "high_speed_um": self.high_speed_um, "resin_corner_tr": self.resin_corner_tr,
            "resin_corner_bl": self.resin_corner_bl, "structure_size": self.structure_size,
            "margin": self.margin, "padding": self.padding, "absolute_grid_center": self.absolute_grid_center,
            "grid": self.grid, "n_mid_points": self.n_mid_points, "drop_direction": self.drop_direction.name,
            "corner_z": self.corner_z, "corner_width": self.corner_width, "corner_length": self.corner_length,
            "corner_height": self.corner_height, "corner_hatch": self.corner_hatch,
            "corner_slice": self.corner_slice, "fov_dim": self.fov_dimensions, "skip_corner": self.skip_corner,
            "plane_fit_mode": self.plane_fit_mode.name, "setup": self.setup,
            "tilt_warning_um": self.tilt_warning_um, "camera_capture": self.camera_capture,
            "program_source": self.program_source.name, "resin_edges": self.resin_edges,
            "layer_overhead_s": self.layer_overhead_s, "overview_capture": self.overview_capture,
            "overview_single_images": self.overview_single_images, "overview_pixel_um": self.overview_pixel_um,
        }
        converters = {"float": float, "int": int, "bool": bool, "str": str, "enum": str,
                      "vector": lambda v: np.asarray(v, dtype=float), "ivector": lambda v: np.asarray(v, dtype=int),
                      "points": lambda v: np.asarray(v if v else np.empty((0, 2)), dtype=float).reshape(-1, 2)}
        parameters = {name: converters[kind](values[argument]) for argument, _, name, kind in schema.PARAMETERS}
        parameters["log_file"] = self._relative(self._log_file()) if self._log_file() else ""
        parameters["dhm_usage"] = self.system.dhm_measurement is not None

        devices = {key: value for key, value in self.system.items().items() if key != "data/objective.json"}
        substrate = {"information": self.substrate_information or {}}
        if self.substrate is not None:
            substrate |= {k: v for k, v in self.substrate.to_dict().items() if k != "experiments"}
        return ExperimentRecord(
            uuid=self.qr_text,
            label=self.experiment_label,
            substrate_uuid=self.substrate.uuid if self.substrate is not None else "",
            substrate_label=self.substrate.label if self.substrate is not None else "",
            substrate=substrate,
            parameters=parameters,
            user={"key": self.user, **self.system.user},
            objective={"key": self.objective, **self.system.objective},
            system={"sys_args": self.sys_args, "devices": devices,
                    "acceleration_x_mm_s2": self.accel_x_mm, "acceleration_a_mm_s2": self.accel_a_mm,
                    "acceleration_z_mm_s2": self.accel_z_mm,
                    "acceleration_a_rule": "controller" if self.setup == "IFOV_off" else "x/2 (IFOV workaround)",
                    "backend": self.system.backend.name},
            software=software_info(),
        )

    def _layout(self) -> LayoutRecord:
        """ Return the geometry of the experiment: rectangle, grid, corners and QR code. """

        corners = []
        qrcode = None
        for s in self.structures:
            if s["structure_type"] == StructureType.CORNER:
                reference = self.corner_location(s["corner"]).as_tuple()
                offset = s["structure"].center_point
                corners.append(CornerRecord(
                    name=s["name"], position=s["corner"].name, reference_um=reference,
                    center_um=(reference[0] + offset.X, reference[1] + offset.Y),
                    rotation_deg=float(getattr(s["structure"], "rotation_degree", 0.0)),
                    double=bool(getattr(s["structure"], "mark", False))))
            elif s["structure_type"] == StructureType.QRCODE:
                qrcode = self.qrcode_location().as_tuple()
        return LayoutRecord(
            rectangle_um=np.array([self.rectangle_tl, self.rectangle_tr, self.rectangle_br, self.rectangle_bl]),
            grid_positions_um=np.array(list(self.iter_experiment_locations()), dtype=float),
            corners=corners, qrcode_um=qrcode, qrcode_text=self.qr_text if qrcode is not None else "")

    def _write_summary(self) -> dict:
        """ Write the experiment summary into the file and as ``experiment_summary.json``; return it. """

        data = summary(self.store.read(include_captures=False), self.store.dhm_coverage())
        self.store.write_summary(data)
        write_json(self.path / SUMMARY_NAME, data)
        return data

    def log_summary(self) -> None:
        """ Write the experiment summary as table to the log. """

        self.log.info("Experiment summary:\n" + format_table(summary(self.store.read(), self.store.dhm_coverage())))

    def _save_exp_dict(self):
        """ Write the JSON copies (experiment dictionary, structures) from the experiment file. """

        export_json(self.store.read(include_captures=False), self.path)

    def _register_experiment(self) -> None:
        """ Enter the experiment into the index of its substrate (not again on a restart). """

        if self.substrate is None:
            return
        uuid_text = self.qr_text
        if any(e["uuid"] == uuid_text for e in self.substrates.get(self.substrate.label).experiments):
            return
        layout = self._layout()
        double = layout.double_corner
        folder = self.substrates.folder(self.substrate.label)
        try:
            path = self.path.resolve().relative_to(folder.resolve()).as_posix()
        except ValueError:
            path = str(self.path.resolve())
        self.substrates.register_experiment(self.substrate.label, {
            "uuid": uuid_text, "label": self.experiment_label, "path": path,
            "started": utc_timestamp(), "objective": self.objective, "status": schema.STATUS_CREATED,
            "center_um": [float(v) for v in self.absolute_grid_center],
            "double_corner_um": list(double.center_um) if double is not None else None,
            "double_corner_rotation_deg": double.rotation_deg if double is not None else None,
            "area_um": layout_area_um(layout, QR_CODE_WIDTH_UM / 2), "resin_drop": self.resin_drop,
        }, replaces=self.plan_id)

    def _update_substrate_index(self) -> None:
        """ Copy the experiment status into the index of its substrate. """

        if self.substrate is not None:
            self.substrates.update_experiment(self.substrate.label, self.qr_text, status=self.store.read_status())

    def _relative(self, file) -> str:
        """ Return ``file`` relative to the experiment folder (POSIX form), or unchanged if outside it. """

        try:
            return Path(file).resolve().relative_to(self.path.resolve()).as_posix()
        except ValueError:
            return str(file)

    def _absolute(self, file) -> Path:
        """ Return a stored path as absolute path; relative paths are relative to the experiment folder. """

        file = Path(file)
        return file if file.is_absolute() else self.path / file

    def _log_file(self) -> Optional[str]:
        """ Return the file of the most recently added file handler of the logger, or None. """

        files = [h.baseFilename for h in self.log.handlers if isinstance(h, logging.FileHandler)]
        return files[-1] if files else None

    @staticmethod
    def _parameters_from_file(path: Path) -> dict:
        """ Constructor arguments from the experiment file in ``path``. """

        record = ExperimentStore.open(path).read()
        values = record.parameters
        arguments = {}
        for argument, _, name, kind in schema.PARAMETERS:
            if name not in values:
                continue  # parameter added later; the constructor default applies
            value = values[name]
            if argument in ("resin_corner_tr", "resin_corner_bl", "absolute_grid_center"):
                value = Point2D(*[float(v) for v in value])
            elif kind == "vector":
                value = tuple(float(v) for v in value)
            elif kind == "ivector":
                value = tuple(int(v) for v in value)
            elif kind == "points":
                value = [tuple(float(c) for c in point) for point in value] or None
            elif argument == "drop_direction":
                value = DropDirection[value]
            elif argument == "plane_fit_mode":
                value = PlaneFitMode.parse(value)
            arguments[argument] = value
        return {
            "path": path,
            "user": record.user["key"],
            "objective": record.objective["key"],
            "logger": getLogger(logfile=path / Path(values.get("log_file") or "console.log").name),
            "sys_args": record.system["sys_args"],
            **arguments,
            "resume": True,
        }

    @staticmethod
    def parameters_from_dictionary(path) -> dict:
        """ Rebuild the constructor arguments of a stored experiment.

        Reads the experiment file ``experiment.h5`` or, in folders written
        before it existed, ``experiment_dictionary.json``, e.g. to restart an
        aborted print with
        ``Experiment(**Experiment.parameters_from_dictionary(path))``. Vectors
        may be stored as numbers or, in older files, as strings. The
        experiment folder is ``path`` itself, not the folder stored in the
        file, so that a moved or copied experiment can be restarted.

        Parameters
        ----------
        path : str or Path
            Experiment folder.

        Returns
        -------
        dict
            Keyword arguments for :class:`Experiment`. ``logger`` writes to the
            stored log file (or ``console.log`` in the folder); ``resume`` is
            True, so that the stored experiment is continued.
        """

        path = Path(path)
        if ExperimentStore.exists(path):
            arguments = Experiment._parameters_from_file(path)
            identification = ExperimentStore.open(path).read_identification()
            if identification["substrate_label"] and (path.parent / "substrate.json").exists():
                arguments |= {"substrate": identification["substrate_label"], "data_root": path.parent.parent,
                              "allow_synced_root": True}
            return arguments | Experiment._axis_exercise_argument(path)
        data = json.loads((path / "experiment_dictionary.json").read_text())

        def vector(text) -> list[float]:
            # Numbers ([5720.0, 27190.0]) or, in older files, str(): "[5720. 27190.]" or "(500, 500)"
            if isinstance(text, (list, tuple)):
                return [float(v) for v in text]
            return [float(v) for v in str(text).strip("[]() ").replace(",", " ").split()]

        # An experiment in a substrate folder is continued with its substrate record
        substrate = {}
        if data.get("substrate_label") and (path.parent / "substrate.json").exists():
            substrate = {"substrate": data["substrate_label"], "data_root": path.parent.parent,
                         "allow_synced_root": True}

        # The log file is looked up in the given folder (older files store absolute paths)
        logfile = path / Path(data.get("logger") or "console.log").name
        substrate = {**substrate, **Experiment._axis_exercise_argument(path)}
        return {
            "path": path,
            "user": data["user"],
            "objective": data["objective"],
            "logger": getLogger(logfile=logfile),
            "sys_args": data["sys_args"],
            "default_power": data["default_power"],
            "low_speed_um": data["low_speed_um"],
            "high_speed_um": data["high_speed_um"],
            "resin_corner_tr": Point2D(*vector(data["resin_corner_tr"])),
            "resin_corner_bl": Point2D(*vector(data["resin_corner_bl"])),
            "structure_size": data["structure_size"],
            "margin": data["margin"],
            "padding": data["padding"],
            "absolute_grid_center": Point2D(*vector(data["absolute_grid_center"])),
            "grid": tuple(int(v) for v in vector(data["grid_size"])),
            "n_mid_points": data["n_mid_points"],
            "drop_direction": DropDirection(data["drop_direction"]),
            "corner_z": data["corner_z"],
            "corner_width": data["corner_width"],
            "corner_length": data["corner_length"],
            "corner_height": data["corner_height"],
            "corner_hatch": data["corner_hatch"],
            "corner_slice": data["corner_slice"],
            "fov_dim": tuple(vector(data["fov_dim"])),
            "skip_corner": bool(data["skip_corner"]),
            "plane_fit_mode": PlaneFitMode.parse(data["plane_fit_mode"]),
            **{key: data[key] for key in ("tilt_warning_um", "camera_capture", "program_source", "layer_overhead_s",
                                          "overview_capture", "overview_single_images", "overview_pixel_um")
               if key in data},
            "setup": data["setup"] or "IFOV_off",
            "resume": True,
            **substrate,
        }

    @staticmethod
    def _axis_exercise_argument(path: Path) -> dict:
        """ ``{"axis_exercise": spec}`` if the experiment ran with the axis exercise, else ``{}`` (T231). """

        exercise_file = Path(path) / AXIS_EXERCISE_FILE
        if not exercise_file.is_file():
            return {}
        return {"axis_exercise": AxisExerciseSpec.from_json(json.loads(exercise_file.read_text(encoding="utf-8")))}

    def _check_center(self, drop_direction) -> None:
        """ Refuse an experiment center outside the resin drop (ellipse through the edges, else their box). """

        if not has_drop_boundary(drop_direction):
            return
        outline = drop_outline(self.resin_edges)
        if outline is not None:
            if not outline.contains(self.absolute_grid_center)[0]:
                raise ValueError(f"The experiment center {self.absolute_grid_center.tolist()} lies outside the resin "
                                 f"drop (ellipse through the edges {self.resin_edges}).")
        elif not (np.all(self.resin_corner_bl <= self.absolute_grid_center)
                  and np.all(self.absolute_grid_center <= self.resin_corner_tr)):
            raise ValueError(f"The experiment center {self.absolute_grid_center.tolist()} lies outside the resin "
                             f"drop edges {self.resin_corner_bl.tolist()} - {self.resin_corner_tr.tolist()}.")

    def iter_experiment_locations(self) -> Iterator[tuple[float, float]]:
        """ Return experiment locations in um """
        for i in range(self.grid[0]):
            for j in range(self.grid[1]):
                rect_x = self.rectangle_tl[0] + self.margin + j * (self.structure_size + self.padding)
                rect_y = self.rectangle_tl[1] + self.margin + i * (self.structure_size + self.padding)
                yield rect_x + self.structure_size / 2, rect_y + self.structure_size / 2

    def structure_location(self, index) -> Point2D:
        i, j = divmod(index, self.grid[1])
        rect_x = self.rectangle_tl[0] + self.margin + j * (self.structure_size + self.padding)
        rect_y = self.rectangle_tl[1] + self.margin + i * (self.structure_size + self.padding)
        return Point2D(rect_x + self.structure_size / 2, rect_y + self.structure_size / 2)

    def corner_location(self, position: CornerPosition) -> Point2D:
        if position == CornerPosition.TL:
            point = self.rectangle_tl
        elif position == CornerPosition.TR:
            point = self.rectangle_tr
        elif position == CornerPosition.BL:
            point = self.rectangle_bl
        elif position == CornerPosition.BR:
            point = self.rectangle_br
        else:
            raise ValueError(f'Unknown position string "{position}"')
        return Point2D(*point)

    def qrcode_location(self) -> Point2D:
        point = (self.rectangle_tl + self.rectangle_tr) / 2
        return Point2D(*point)

    @property
    def center_point(self) -> np.ndarray:
        return (self.resin_corner_bl + self.resin_corner_tr) / 2

    @property
    def resin_size(self) -> np.ndarray:
        return self.resin_corner_tr - self.resin_corner_bl

    @property
    def grid_center(self) -> np.ndarray:
        return np.asarray([
            self.absolute_grid_center[0] - self.center_point[0],
            self.absolute_grid_center[1] - self.center_point[1]
        ]
        )

    @property
    def grid_width(self) -> float:
        return self.grid[1] * (self.structure_size + self.padding) - self.padding + 2 * self.margin

    @property
    def grid_height(self) -> float:
        return self.grid[0] * (self.structure_size + self.padding) - self.padding + 2 * self.margin

    @property
    def rectangle_tl(self) -> np.ndarray:
        return self.center_point + self.grid_center - [self.grid_width / 2, self.grid_height / 2]

    @property
    def rectangle_br(self) -> np.ndarray:
        return self.center_point + self.grid_center + [self.grid_width / 2, self.grid_height / 2]

    @property
    def rectangle_tr(self) -> np.ndarray:
        return self.center_point + self.grid_center + [self.grid_width / 2, -self.grid_height / 2]

    @property
    def rectangle_bl(self) -> np.ndarray:
        return self.center_point + self.grid_center + [-self.grid_width / 2, self.grid_height / 2]

    def sample_points_for_plane_fitting(self) -> list[tuple[float, float]]:
        """ Sample points of the plane fit for ``plane_fit_mode`` (see :class:`PlaneFitMode`), in µm. """

        return sample_points(self.plane_fit_mode, self.rectangle_tl, self.margin, self.padding,
                             self.structure_size, self.grid)

    def plot_experiment(self, show=False):
        """ Plot the experiment layout and save it as ``experiment.png``.

        The plot shows the resin drop, the experiment rectangle, the grid
        cells with their indices, the plane-fit sample points, the corners
        (the double corner, which marks the orientation, highlighted) and the
        QR code; the title holds the experiment UUID. The plot is also stored
        in the experiment file.

        Parameters
        ----------
        show : bool or str
            ``False`` (default): nothing is shown. ``True`` / ``"viewer"``: the saved
            ``experiment.png`` opens in the system image viewer and the run continues
            (T96). ``"window"``: the former blocking Matplotlib window.

        Returns
        -------
        matplotlib.figure.Figure
        """

        fig, ax = new_figure(show)  # no Tk objects unless shown (T120)

        # Draw the ellipse
        ellipse = Ellipse(self.center_point, self.resin_size[0], self.resin_size[1], edgecolor='lightblue',
                          facecolor='none', lw=2, label="Resin Drop")
        ax.add_patch(ellipse)

        # Experiment rectangle, grid cells, plane-fit points, corners and QR code from the layout data (T80)
        draw_layout(ax, experiment_layout(self))
        layout = self._layout()

        label = f"{self.experiment_label} " if self.experiment_label else ""
        ax.set_title(f"Experiment {label}{self.qr_text}", fontsize=8)

        # Set limits and aspect ratio
        ax.set_xlim(self.resin_corner_bl[0], self.resin_corner_tr[0])
        ax.set_ylim(self.resin_corner_bl[1], self.resin_corner_tr[1])
        ax.set_xlabel("X [um]")
        ax.set_ylabel("Y [um]")
        ax.set_aspect('equal')
        ax.legend(fontsize=6)
        fig.tight_layout()
        fig.savefig(self.path / "experiment.png")
        self.store.write_layout(layout, (self.path / "experiment.png").read_bytes())
        if show_mode(show) == "viewer":
            open_in_viewer(self.path / "experiment.png")
        finish_figure(fig, show)
        return fig

    def plane_fit(self, force: bool = False, *, plane: Optional[ZFunction] = None):
        """ Determine the substrate surface and the global coordinate system.

        Parameters
        ----------
        force : bool
            Measure again even if stored plane detection results exist.
        plane : ZFunction, optional
            Known substrate surface (z in µm as function of x, y in µm). If
            given, no measurement is done and this plane is used directly,
            e.g. for dry runs with the dummy backend.
        """
        if plane is not None:
            self.plane_fit_function = plane
            self.log.info(f"Using given substrate plane {plane!r} (no plane detection)")
            self._store_plane_fit(plane, source="given", interface="", points=np.empty((0, 3)))
            self._init_coordinate_system(plane)
            self._check_tilt(plane)
            return

        path = self.path / "planefit"
        plane_fit_function, dc, source = measure_plane(
            self.system, self.sample_points_for_plane_fitting(), self.drop_direction, path, self.log,
            sys_args=self.sys_args, force=force)
        interface = interface_for(self.drop_direction)
        self.plane_fit_function = plane_fit_function
        containers = {p.relative_to(path).as_posix(): p.read_bytes() for p in sorted(path.rglob("*.zdc"))}
        self._store_plane_fit(plane_fit_function, source=source, interface=interface,
                              points=np.asarray(dc["meas/result.json"][interface]["points"], dtype=float),
                              containers=containers)
        self._init_coordinate_system(plane_fit_function)
        self._check_tilt(plane_fit_function)

    def _check_tilt(self, z_function: ZFunction) -> list[tuple[int, float]]:
        """ Warn about grid cells where the substrate height varies more than ``tilt_warning_um``.

        The structures are written at the plane height of their center, so on
        a tilted substrate the corners of a large structure are higher or
        lower than its center.

        Returns
        -------
        list of (int, float)
            Grid index and height deviation of every cell above the threshold.
        """

        tilted = []
        for index, center in enumerate(self.iter_experiment_locations()):
            deviation, z_min, z_max = structure_tilt(z_function, center, self.structure_size)
            if deviation > self.tilt_warning_um:
                tilted.append((index, deviation))
        if tilted:
            worst = max(d for _, d in tilted)
            self.log.warning(f"The substrate height varies by up to {worst:.2f} um under a structure "
                             f"({len(tilted)} of {int(self.grid[0] * self.grid[1])} grid cells above "
                             f"{self.tilt_warning_um:g} um); the structures are written at the height of "
                             f"their center.")
        return tilted

    def _store_plane_fit(self, z_function: ZFunction, *, source: str, interface: str, points: np.ndarray,
                         containers: Optional[dict[str, bytes]] = None) -> None:
        """ Store the substrate plane used for this experiment. """

        name, parameters = z_function_to_json(z_function)
        self.store.write_plane_fit(PlaneFitRecord(
            mode=self.plane_fit_mode.name, source=source, function=name, function_json=parameters,
            interface=interface, sample_points_um=np.asarray(self.sample_points_for_plane_fitting(), dtype=float),
            interface_points_um=points), containers)
        self._save_exp_dict()

    def _init_coordinate_system(self, z_function: ZFunction):
        """ Create the global coordinate system from the substrate surface. """

        self.coordinate_system_grid_to_absolute = CoordinateSystem(
            offset_x=self.absolute_grid_center[0],
            offset_y=self.absolute_grid_center[1],
            z_function=z_function,
            drop_direction=self.drop_direction,
            unit=Unit.um
        )

        self.log.info("Done.")

    def opl_scan(self, m0: float = None, force: bool = False) -> float:
        dhm = self.system.dhm_measurement
        if dhm is None:
            return 0
        path = self.path / "oplscan"
        mkdir(path, clean=False)

        opl_dc_path = path / "opl.txt"
        if not force and opl_dc_path.exists():
            with open(opl_dc_path, "r") as fp:
                m0 = float(fp.readline())
            self.log.info(f"Retrieved OPL motor pos {m0:.1f} µm")
            source = "loaded"
        else:
            source = "measured"
            image_center = self.coordinate_system_grid_to_absolute.convert({"X": 0, "Y": 0, "Z": 0})
            self.a3200.api.LINEAR(**image_center, F=2)  # Slower, as we also move in z direction and it is scary

            # Dummy call to avoid low intensity images on motorscan.
            # Service mode (T86): both calibrations run on the DHM-PC and are stored under /calibration/dhm
            calibrate = dhm.calibrate if dhm.mode == "legacy_raw" else self._service_flow(dhm).calibrate
            calibrate("exposure", vmedian=127)

            scan = calibrate("opl_scan", m0=m0)
            m0 = scan["opl_motor_um"]
            self.log.info(
                f"OPL motor pos at {image_center}: {scan['motor_pos_um']:.1f} µm (set: {m0:.1f} µm)")
            with open(opl_dc_path, "w") as fp:
                fp.write(str(m0))

        dhm.configure(opl_motor_um=m0)
        self.store.write_opl_scan(m0, source)
        return m0

    def add_corner_structures(self):

        # Reference point (Note: reference <> center for corners)
        reference_point = Point3D(0, 0, self.corner_z)

        # Top-right corner
        corner = Corner(
            reference_point,
            length=self.corner_length,
            width=self.corner_width,
            height=self.corner_height,
            slice_size=self.corner_slice,
            hatch_size=self.corner_hatch,
            rotation_degree=90,
            F=self.high_speed_um,
            mark=False)
        self.add_structure(
            structure_type=StructureType.CORNER,
            name="corner_tr",
            structure=corner,
            corner=CornerPosition.TR)

        # Top-left corner (marked)
        corner = Corner(
            reference_point,
            length=self.corner_length,
            width=self.corner_width,
            height=self.corner_height,
            slice_size=self.corner_slice,
            hatch_size=self.corner_hatch,
            rotation_degree=0,
            F=self.high_speed_um,
            mark=True)
        self.add_structure(
            structure_type=StructureType.CORNER,
            name="corner_tl",
            structure=corner,
            corner=CornerPosition.TL)

        # Bottom-left corner
        corner = Corner(
            reference_point,
            length=self.corner_length,
            width=self.corner_width,
            height=self.corner_height,
            slice_size=self.corner_slice,
            hatch_size=self.corner_hatch,
            rotation_degree=270,
            F=self.high_speed_um,
            mark=False)
        self.add_structure(
            structure_type=StructureType.CORNER,
            name="corner_bl",
            structure=corner,
            corner=CornerPosition.BL)

        # Bottom-right corner
        corner = Corner(
            reference_point,
            length=self.corner_length,
            width=self.corner_width,
            height=self.corner_height,
            slice_size=self.corner_slice,
            hatch_size=self.corner_hatch,
            rotation_degree=180,
            F=self.high_speed_um,
            mark=False)
        self.add_structure(
            structure_type=StructureType.CORNER,
            name="corner_br",
            structure=corner,
            corner=CornerPosition.BR)

    def add_qrcode_structure(self):

        # Reference point (center of QR code)
        reference_point = Point3D(0, 0, self.corner_z)
        qrcode = QRCode(
            reference_point,
            text=self.qr_text,
            version=None,
            error_correction=QrErrorCorrection.Q,
            pixel_pitch=4.0,
            base_height=7.0,
            anchor_height=2.0,
            pixel_height=5.0,
            slice_size=self.corner_slice,
            hatch_size=self.corner_hatch,
            horizontal_velocity=self.high_speed_um,
            horizontal_acceleration=self.accel_a_um,
            vertical_velocity=300,
            vertical_acceleration=self.accel_z_um)
        qrcode.get_image().save(os.path.join(self.path, "qr_code_image.png"))
        self.add_structure(
            structure_type=StructureType.QRCODE,
            name="qrcode",
            structure=qrcode)

    def skip_structure(self):
        return self.add_structure(StructureType.DUMMY, "dummy")

    def add_structure(self,
                      structure_type: StructureType,
                      name: str,
                      structure: Optional[DrawableObject] = None,
                      corner: Optional[CornerPosition] = None,
                      axes: str = None,
                      power: float = None,
                      layer_power=None):
        """ Add a structure to the experiment.

        Parameters
        ----------
        structure_type : StructureType
            ``REPEAT`` prints the most recent grid structure (or, for a
            repeat, its original) again in the next grid cell; ``structure``,
            ``axes`` and ``power`` are taken from that structure and the name
            becomes ``<original>_rep<n>``.
        name : str
            Structure name; ``_(<i>)`` is appended if the name is used already.
        structure : DrawableObject, optional
        corner : CornerPosition, optional
            Position of a corner structure.
        axes : str, optional
            Printing axes, default ``"ABZ"``.
        power : float, optional
            Laser power in mW, default ``default_power``.
        layer_power : sequence of float or callable, optional
            Laser power in mW per layer (T31): one value per layer, or
            ``layer_power(layer_id) -> float``. Each layer program then sets
            its own power at its start (``$AO[0].A`` via the attenuator
            calibration); ``power`` is still set before the structure.
            Repetitions take it from their original.

        Returns
        -------
        str
            The name the structure got.
        """

        repeat_of = ""

        # Sanity checks for normal structure
        if structure_type == StructureType.DUMMY:
            pass

        # Sanity checks for normal structure
        elif structure_type == StructureType.NORMAL:
            assert structure is not None
            n_structures = sum(
                [s["structure_type"] in (
                    StructureType.NORMAL, StructureType.DUMMY, StructureType.REPEAT, StructureType.STITCHING,
                    StructureType.IFOV) for s in
                 self.structures])
            if n_structures >= self.grid[0] * self.grid[1]:
                raise ValueError(f"Too many structures for structure {name}!")

        # Sanity checks for corner structure
        elif structure_type == StructureType.CORNER:
            assert structure is not None
            assert isinstance(corner, CornerPosition)
            corners = [s["corner"] for s in self.structures if s["structure_type"] == StructureType.CORNER]
            if corner in corners:
                raise ValueError(f"Corner position {corner} added twice for corner {name}!")

        # Sanity checks for QR code
        elif structure_type == StructureType.QRCODE:
            assert structure is not None
            n_qrcodes = sum([s["structure_type"] == StructureType.QRCODE for s in self.structures])
            if n_qrcodes != 0:
                raise ValueError(f"More than one QR code given!")

        elif structure_type == StructureType.STITCHING:
            # process should be like serveral different strucutres printed after another?
            # strategy is then only tile wise
            pass

        elif structure_type == StructureType.IFOV:
            assert structure is not None
            n_structures = sum(
                [s["structure_type"] in (
                    StructureType.NORMAL, StructureType.DUMMY, StructureType.REPEAT, StructureType.STITCHING,
                    StructureType.IFOV) for s in
                 self.structures])
            if n_structures >= self.grid[0] * self.grid[1]:
                raise ValueError(f"Too many structures for structure {name}!")

        elif structure_type == StructureType.REPEAT:
            grid_types = (StructureType.NORMAL, StructureType.DUMMY, StructureType.REPEAT, StructureType.STITCHING,
                          StructureType.IFOV)
            grid_structures = [s for s in self.structures if s["structure_type"] in grid_types]
            if len(grid_structures) >= self.grid[0] * self.grid[1]:
                raise ValueError(f"Too many structures for a repetition of {name}!")
            printable = [s for s in grid_structures if s["structure_type"] != StructureType.DUMMY]
            if not printable:
                raise ValueError("A structure has to be added before it can be repeated.")
            original_name = printable[-1].get("repeat_of") or printable[-1]["name"]
            original = next(s for s in self.structures if s["name"] == original_name)
            repeat_of = original_name
            number = 1 + sum(s.get("repeat_of") == original_name for s in self.structures)
            name = f"{original_name}_rep{number}"
            structure = original["structure"]
            axes = original["axes"]
            power = original["power"]
            layer_power = original.get("layer_power")

        # Unknown structure type
        else:
            raise ValueError(f"Unknown structure type {structure_type}!")

        # Make sure that each structure has an individual name
        names = [s["name"] for s in self.structures]
        if name in names:
            i = 1
            while f"{name}_({i})" in names:
                i += 1
            name = f"{name}_({i})"

        # Power and axes have default values
        if power is None:
            power = self.default_power
        if axes is None:
            axes = "ABZ"

        # Add structure to list
        self.structures.append({
            "structure_type": structure_type,
            "name": name,
            "structure": structure,
            "axes": axes,
            "power": power,
            "corner": corner,
            "repeat_of": repeat_of,
            "layer_power": layer_power,
        })

        # Aware: name may have changed
        return name

    def structure_program(self,
                          x: float,
                          y: float,
                          structure: DrawableObject,
                          name: str,
                          printing_axes: str,
                          power: float,
                          path: Path,
                          n_dhm_img: int = 0,
                          stitching: bool = False,
                          plot: bool = False,
                          layer_power=None):
        """ Write the layer programs of one structure and return their paths and the configuration.

        With ``layer_power`` (see :meth:`add_structure`) every layer program
        starts by setting its laser power; the powers are returned in the
        configuration as ``layer_powers``. With ``plot``, the movements of the structure program are plotted to
        ``plot_<name>.png`` in the structure folder.
        """
        self.log.info(f"Creating layer programs for {name}: {structure}")
        assert isinstance(structure, DrawableObject)

        path = path / name
        mkdir(path, clean=False)
        pgm_path = path / "programs"
        mkdir(pgm_path, clean=False)

        # Make sure that power is not None
        power = float(power)

        # Absolute center coordinates
        offset_x = structure.center_point.X
        offset_y = structure.center_point.Y
        z = self.plane_fit_function(x, y)
        structure_center_absolute_um = {
            "X": x + offset_x,
            "Y": y + offset_y,
            "Z": z,
        }
        structure_center_absolute_mm = {k: v * Unit.um.value for k, v in structure_center_absolute_um.items()}

        # Coordinate systems of stages and galvo scanner
        coordinate_system_stage = CoordinateSystem(
            offset_x=structure_center_absolute_um["X"],
            offset_y=structure_center_absolute_um["Y"],
            z_function=structure_center_absolute_um["Z"],
            drop_direction=self.drop_direction,
            unit=Unit.um
        )
        coordinate_system_galvo = CoordinateSystem(
            offset_x=-offset_x,
            offset_y=-offset_y,
            z_function=structure_center_absolute_um["Z"],
            drop_direction=self.drop_direction,
            unit=Unit.um
        )
        coordinate_system_galvo.axis_mapping = {"X": "A", "Y": "B"}

        # Generate structure and layer programs
        stitch = self._stitching_setup(name, structure, printing_axes) if stitching else None
        if stitch is not None:
            from nanofactorysystem.stitching.tiling import GalvoStageCoordinateSystem

            coordinate_system = GalvoStageCoordinateSystem(
                stitch["calibration"], offset_x=-offset_x, offset_y=-offset_y,
                z_function=structure_center_absolute_um["Z"], drop_direction=self.drop_direction, unit=Unit.um)
        elif printing_axes == "ABZ":
            coordinate_system = coordinate_system_galvo
        else:
            coordinate_system = coordinate_system_stage
        structure_pgm = DrawableAeroBasicProgram(coordinate_system)
        layer_pgm_paths = []
        layer_powers = []
        optimized = []
        # NOTE What to do with tiles
        x_structure_center = structure_center_absolute_mm["X"]
        y_structure_center = structure_center_absolute_mm["Y"]

        tiles = []
        layers = (structure.iterate_layers(coordinate_system, strategy=self.stitch_order) if stitch is not None
                  else structure.iterate_layers(coordinate_system))
        for layer_id, layer in enumerate(layers):
            if self._build_report is not None:
                self._build_report.check()
            layer_pgm = AeroBasicProgram()

            if stitching:
                x_offset, y_offset = structure.get_tile_center_for_layer(layer_id)
                x_value = x_structure_center + x_offset / 1000
                y_value = y_structure_center + y_offset / 1000
                info = structure.get_tile_info_for_layer(layer_id)
                tiles.append({"layer_id": layer_id, "tile_index": [int(v) for v in info["tile_index"]],
                              "tile_center_mm": [x_value, y_value],
                              "layer_in_tile": int(info["layer_idx_in_tile"])})
            else:
                x_value = x_structure_center
                y_value = y_structure_center

            if layer_power is not None:
                layer_powers.append(self._layer_power(layer_power, layer_id))
                layer_pgm.comment(f"Layer power {layer_powers[-1]:g} mW")
                layer_pgm.POWER(float(self.system.controller.attenuator.ptoa(layer_powers[-1])))

            layer_pgm.add_programm(layer)
            self._insert_layer_position(layer_pgm, x_value, y_value,
                                        settle_s=stitch["settle_s"] if stitch is not None else None)

            # Store layer program file
            layer_pgm_path = pgm_path / f"program_{name}.{layer_id:03d}.txt"
            layer_pgm.write(layer_pgm_path)
            if self.optimize_programs:
                optimized.append(optimize_file(layer_pgm_path, layer_pgm_path))  # in place (T130)
            layer_pgm_paths.append(str(layer_pgm_path))

            # Add layer program to structure program
            structure_pgm.add_programm(layer_pgm)

        if layer_power is not None and not callable(layer_power) and len(layer_power) != len(layer_pgm_paths):
            raise ValueError(f"{name}: {len(layer_power)} layer powers for {len(layer_pgm_paths)} layers")

        # Store structure program file
        structure_pgm_path = path / f"program_{name}.txt"
        structure_pgm.write(structure_pgm_path)
        if self.optimize_programs:
            optimize_file(structure_pgm_path, structure_pgm_path)
            before = sum(s.bytes_before for s in optimized)
            after = sum(s.bytes_after for s in optimized)
            self.log.info(f"{name}: layer programs optimised from {sum(s.lines_before for s in optimized)} to "
                          f"{sum(s.lines_after for s in optimized)} lines, {before} to {after} bytes "
                          f"({100 * (1 - after / max(before, 1)):.0f} % smaller, T130)")

        # Structure configuration
        structure_config = {
            "name": name,
            "axes": printing_axes,
            "power": power,
            "center_x": structure_center_absolute_um["X"],
            "center_y": structure_center_absolute_um["Y"],
            "center_z": structure_center_absolute_um["Z"],
            "structure": structure.to_json(),
            "program_file": str(structure_pgm_path),
            "layer_files": layer_pgm_paths,
            "number of dhm images": n_dhm_img,
            "layer_powers": layer_powers,
        }
        if stitch is not None:
            structure_config["stitching"] = {"order": self.stitch_order, "tiles": tiles,
                                             "galvo_stage": stitch["snapshot"], "source": stitch["source"]}

        if plot:
            # Plot structure to image file
            self.log.info(f"Plotting {name}")
            movements = read_file(structure_pgm_path)
            figure = plot_movements(movements, calibration=PowerCalibration(self.system.controller.attenuator.data))
            figure.savefig(path / f"plot_{name}.png")
            plt.close(figure)
            gc.collect()  # free its Tk objects in this thread (T120)

        # Done
        return layer_pgm_paths, structure_config

    def build_programs(self, plot_structures: bool = False, *, progress=None, cancel=None):
        """ Write the layer programs of all structures and store them in the experiment file.

        Parameters
        ----------
        plot_structures : bool
            Also plot the movements of every structure to
            ``structures/<name>/plot_<name>.png`` (slow for large structures).
        progress : callable, optional
            ``progress(fraction, message)`` per structure (T187).
        cancel : CancelToken, threading.Event or callable, optional
            Checked per structure and per layer (T187). A cancelled build removes every file and folder it
            created below ``structures/``, leaves the experiment unbuilt (``structure_configs`` None, status
            unchanged; the structure records it stored are replaced by the next build) and raises
            :class:`~nanofactorysystem.progress.OperationCancelled`.
        """

        report = Progress(progress, cancel)
        root = self.path / "structures"
        before = set(root.rglob("*")) if root.exists() else set()
        root_existed = root.exists()
        self._build_report = report if report.active else None
        try:
            # Structures that set the laser power (IFOV) use the calibration of this system's attenuator
            with power_calibration(PowerCalibration(self.system.controller.attenuator.data)):
                self._build_programs(plot_structures, report)
        except OperationCancelled:
            self.structure_configs = None
            self._remove_new_build_files(root, before, root_existed)
            self.log.info("Program build cancelled; the files it wrote were removed.")
            raise
        finally:
            self._build_report = None

    @staticmethod
    def _remove_new_build_files(root: Path, before: set, root_existed: bool) -> None:
        """ Remove the files and folders below ``root`` that are not in ``before`` (cancelled build, T187). """

        if not root.exists():
            return
        if not root_existed:
            shutil.rmtree(root, ignore_errors=True)
            return
        new = sorted(set(root.rglob("*")) - before, key=lambda p: len(p.parts), reverse=True)
        for item in new:
            if item.is_dir():
                shutil.rmtree(item, ignore_errors=True)
            else:
                item.unlink(missing_ok=True)

    def _build_programs(self, plot_structures: bool = False, report: Optional[Progress] = None):

        report = report or Progress()

        path = self.path / "structures"
        mkdir(path, clean=False)

        self.structure_programs = []
        self.structure_configs = []
        structure_id = 0
        n_structures = len(self.structures)
        for index, structure_dict in enumerate(self.structures):
            report.report(0.9 * index / max(n_structures, 1), f"building {structure_dict['name']}")
            self.log.info(f'Creating program for {structure_dict["name"]}: {structure_dict["structure"]}')

            # Skip dummy structure
            if structure_dict["structure_type"] == StructureType.DUMMY:
                structure_id += 1
                n_dhm_img = 0
                continue

            # Reference point of normal structure
            elif structure_dict["structure_type"] == StructureType.NORMAL:
                x, y = self.structure_location(structure_id).as_tuple()
                n_dhm_img = 10
                structure_id += 1
                stitching = False

            elif structure_dict["structure_type"] == StructureType.STITCHING:
                x, y = self.structure_location(structure_id).as_tuple()
                n_dhm_img = 10
                structure_id += 1
                stitching = True

            elif structure_dict["structure_type"] == StructureType.IFOV:
                x, y = self.structure_location(structure_id).as_tuple()
                n_dhm_img = 10
                structure_id += 1
                stitching = False

            elif structure_dict["structure_type"] == StructureType.REPEAT:
                x, y = self.structure_location(structure_id).as_tuple()
                n_dhm_img = 10
                structure_id += 1
                stitching = False

            # Reference point of corner structure
            elif structure_dict["structure_type"] == StructureType.CORNER:
                corner_pos = structure_dict["corner"]
                x, y = self.corner_location(corner_pos).as_tuple()
                n_dhm_img = 1
                stitching = False
                dhm_stitching = True  # to be done in the future

            # Reference point of qrcode
            elif structure_dict["structure_type"] == StructureType.QRCODE:
                x, y = self.qrcode_location().as_tuple()
                n_dhm_img = 1
                stitching = False

            # Unknown structure type
            else:
                raise ValueError(f"Unknown structure type {structure_dict['structure_type']}!")

            # Store all layer programs and get path list and list of configuration dictionaries
            paths, config = self.structure_program(
                x=x,
                y=y,
                structure=structure_dict["structure"],
                name=structure_dict["name"],
                printing_axes=structure_dict["axes"],
                power=structure_dict["power"],
                path=path,
                n_dhm_img=n_dhm_img,
                stitching=stitching,
                plot=plot_structures,
                layer_power=structure_dict.get("layer_power"))
            self.structure_programs.append(paths)
            grid_types = (StructureType.NORMAL, StructureType.STITCHING, StructureType.IFOV, StructureType.REPEAT)
            grid_index = structure_id - 1 if structure_dict["structure_type"] in grid_types else -1
            self._store_structure(structure_dict, config, index=len(self.structure_programs) - 1,
                                  grid_index=grid_index, reference=(x, y))

        report.report(0.9, "splitting long programs")
        self._write_time_estimate()
        try:
            self._split_long_programs()
        except ProgramSplitError:
            # Not built: nothing may be printed from these programs
            self.structure_configs = None
            raise

        # structures.json is a copy of the structures in the experiment file
        report.report(0.99, "storing")  # last cancel point: nothing is cancelled once the status is built
        self.store.set_status(schema.STATUS_BUILT)
        self._save_exp_dict()
        self.log.info("Experiment summary:\n" + format_table(self._write_summary()))
        self.structure_configs = self._with_absolute_paths(structures_list(self.store.read()))
        report.report(1.0, "built", check=False)

    def overview_area(self) -> tuple[np.ndarray, np.ndarray]:
        """ Lower-left and upper-right corner (µm) of the area the overview shows (T28).

        With corner markers: the experiment rectangle including the corners
        (half their width lies outside) and the QR code (centred on the upper
        edge), the defined boundaries of the experiment. Without markers
        (``skip_corner``): the structure grid only.
        """

        lower = np.minimum(self.rectangle_tl, self.rectangle_br)
        upper = np.maximum(self.rectangle_tl, self.rectangle_br)
        if self.skip_corner:
            return lower + self.margin, upper - self.margin
        clearance = max(self.corner_width, QR_CODE_WIDTH_UM) / 2 + OVERVIEW_BORDER_UM
        return lower - clearance, upper + clearance

    def evaluate_galvo_calibration(self, name: str = "galvo_calibration", *, save: bool = True,
                                   folder=None):
        """ Fit the galvo ↔ stage transform from the printed calibration pattern (T213, S5).

        The structure ``name`` must be a printed :class:`~nanofactorysystem.stitching.calibration_structure.
        GalvoCalibrationStructure`. The galvo goes to A = B = 0, the stage to the pattern centre, the
        camera takes one image, :func:`~nanofactorysystem.stitching.galvo_calibration.evaluate_image`
        fits the transform (the stage grid calibrates the camera in the same image, so neither the
        sign convention of ``Transform.P2D`` nor the camera orientation is assumed). Image and result
        are stored under ``/calibration/galvo_measurement/<name>``; with ``save`` the result is
        written as ``galvo_stage_<objective>.json`` (next to the attenuator calibration or in
        ``folder``), which the next stitched build loads (S6). Residual and age limits only warn.

        Parameters
        ----------
        name : str
            Name of the calibration structure.
        save : bool
            Write the calibration file.
        folder : path-like, optional
            Folder of the calibration file.

        Returns
        -------
        GalvoStageCalibration

        Raises
        ------
        ValueError
            If the structure is unknown, not a calibration pattern, or too few spots are found.
        """

        from nanofactorysystem.stitching import galvo_calibration as galvo
        from nanofactorysystem.stitching.calibration_structure import GalvoCalibrationStructure

        entry = next((s for s in self.structures if s["name"] == name), None)
        config = next((c for c in (self.structure_configs or []) if c["name"] == name), None)
        if entry is None or config is None or not isinstance(entry["structure"], GalvoCalibrationStructure):
            raise ValueError(f"no built GalvoCalibrationStructure named {name!r} in this experiment")
        pattern = entry["structure"].pattern
        x_um, y_um = float(config["center_x"]), float(config["center_y"])
        self.a3200.api.LINEAR(A=0.0, B=0.0, F=20)
        self.a3200.api.LINEAR(X=x_um / 1000, Y=y_um / 1000, F=20)
        image = np.asarray(self.system.camera_service.snapshot(requested_by="galvo_calibration").image)
        p2d = np.array(self.system.transform.P2D, dtype=float)
        source = f"experiment.h5:/calibration/galvo_measurement/{name}"
        calibration = galvo.evaluate_image(image, pattern, p2d, objective=self.objective,
                                           source_images=(source,))
        from nanofactorysystem.storage.software import PACKAGE, _version

        calibration.software_version = str(_version(PACKAGE) or "")
        file = ""
        if save:
            file = str(calibration.save(galvo.calibration_path(self.objective, folder=folder)))
        self.store.write_galvo_measurement(name, image, dataclasses.asdict(calibration), file=file)
        self.log.info(f"Galvo calibration of {self.objective}: rotation {calibration.rotation_deg:.4f}°, scale "
                      f"{calibration.scale_x:.5f} / {calibration.scale_y:.5f}, shear {calibration.shear:.5f}, "
                      f"RMS {calibration.rms_residual_um:.3f} µm from {calibration.n_points} points"
                      + (f"; saved to {file}" if file else ""))
        for message in calibration.warnings():
            self.log.warning(message)
        return calibration

    def evaluate_vernier_check(self, name: str = "vernier_check", *, camera_um_per_px=None,
                               camera_offset_um=None) -> dict:
        """ Measure the border offsets of a printed 2 × 2 vernier check (T213, S5).

        The structure ``name`` must be a printed :class:`~nanofactorysystem.stitching.vernier_check.
        VernierCheckStructure`. For every vernier the galvo goes to A = B = 0, the stage to the vernier
        centre and the camera takes one image; :func:`~nanofactorysystem.stitching.vernier_check.
        evaluate_vernier_image` gives the offset of the neighbour tile along the measured axis. The camera
        matrix is, in this order: the arguments, the in-situ camera fit stored with the checked calibration
        (no sign convention assumed), else ``Transform.P2D`` with a warning (its sign convention is
        unchecked, T183). Images and offsets go to ``/calibration/galvo_vernier/<name>``; offsets above the
        residual limit only warn (S6).

        Parameters
        ----------
        name : str
            Name of the vernier-check structure.
        camera_um_per_px, camera_offset_um : array_like, optional
            Camera affine ``s = C · (column, row) + t`` to use instead of the stored one.

        Returns
        -------
        dict
            ``{"verniers": [VernierResult as dict, ...], "summary": {...}, "camera": {...}}``

        Raises
        ------
        ValueError
            If the structure is unknown or not a vernier check, or a scale is not found.
        """

        from nanofactorysystem.stitching import vernier_check as vc

        entry = next((s for s in self.structures if s["name"] == name), None)
        config = next((c for c in (self.structure_configs or []) if c["name"] == name), None)
        if entry is None or config is None or not isinstance(entry["structure"], vc.VernierCheckStructure):
            raise ValueError(f"no built VernierCheckStructure named {name!r} in this experiment")
        structure = entry["structure"]
        layout = structure.layout
        calibration = structure.calibration
        if camera_um_per_px is not None:
            camera, offset, source = camera_um_per_px, camera_offset_um or (0.0, 0.0), "argument"
        elif calibration is not None and calibration.camera_um_per_px is not None:
            camera, offset = calibration.camera_um_per_px, calibration.camera_offset_um or (0.0, 0.0)
            source = f"in-situ camera fit of the calibration of {calibration.date}"
        else:
            camera, offset, source = np.array(self.system.transform.P2D, dtype=float), (0.0, 0.0), "Transform.P2D"
            self.log.warning(f"{name}: no in-situ camera fit available, using Transform.P2D; its sign convention "
                             f"is unchecked (T183), so the signs of the offsets may be wrong")
        x0, y0 = float(config["center_x"]), float(config["center_y"])
        results, images = [], {}
        for vernier in layout.verniers:
            cx, cy = vernier.center_um
            self.a3200.api.LINEAR(A=0.0, B=0.0, F=20)
            self.a3200.api.LINEAR(X=(x0 + cx) / 1000, Y=(y0 + cy) / 1000, F=20)
            image = np.asarray(self.system.camera_service.snapshot(requested_by="vernier_check").image)
            images[vernier.name] = image
            results.append(vc.evaluate_vernier_image(image, vernier, layout, camera, offset))
        summary = vc.summarise(results)
        result = {"verniers": [r.to_dict() for r in results], "summary": summary,
                  "camera": {"um_per_px": np.asarray(camera, float).tolist(),
                             "offset_um": np.asarray(offset, float).tolist(), "source": source},
                  "calibration": None if calibration is None else calibration.to_json(),
                  "layout": {"tile_um": layout.tile_um, "pitch_um": layout.pitch_um, "divisions": layout.divisions,
                             "n_lines": layout.n_lines}}
        self.store.write_vernier_check(name, images, result)
        for r in results:
            self.log.info(f"{name} {r.name}: tile {tuple(r.vernier_tile)} vs {tuple(r.main_tile)} offset "
                          f"{r.offset_um:+.3f} µm along {r.axis} (vernier index {r.coincidence_index:+d})")
        self.log.info(f"{name}: largest border offset {summary['max_abs_um']:.3f} µm, RMS {summary['rms_um']:.3f} µm")
        for message in summary["warnings"] + [n for r in results for n in r.notes]:
            self.log.warning(message)
        return result

    def capture_overview(self, phase: str, *, overlap: float = 0.2) -> Mosaic:
        """ Take a camera mosaic of the experiment area and store the stitched overview (T28).

        Before every image the galvo is set to A = B = 0 and the stages move
        to the image position in X and Y; Z is not moved (as in
        :meth:`measure`). The stitched image goes into ``/overview/<phase>``
        of the experiment file and into ``overview_<phase>.png``; the single
        images are stored as well with ``overview_single_images``.

        Parameters
        ----------
        phase : {"before", "after"}
        overlap : float
            Overlap of neighbouring images (fraction of the field of view).

        Returns
        -------
        Mosaic
        """

        camera = self.system.camera_service
        width, height = int(camera.get("Width")), int(camera.get("Height"))
        pixel_matrix = np.array(self.system.transform.P2D, dtype=float)
        lower, upper = self.overview_area()
        positions = grid_positions(lower, upper, field_of_view_um(pixel_matrix, width, height), overlap)
        self.log.info(f"Overview {phase}: {len(positions)} camera images of {tuple(lower.round(1))} - "
                      f"{tuple(upper.round(1))} um")
        images = []
        for x, y in positions:
            self.a3200.api.LINEAR(A=0.0, B=0.0, F=20)
            self.a3200.api.LINEAR(X=x / 1000, Y=y / 1000, F=20)
            images.append(np.asarray(camera.snapshot(requested_by="overview").image))
        mosaic = stitch(images, positions, pixel_matrix, self.overview_pixel_um)
        stored, mosaic_matrix = mosaic.image, np.asarray(mosaic.pixel_matrix_um, dtype=float)
        if self.overview_downscale > 1:  # T94: keep every n-th pixel of the stored mosaic
            step = self.overview_downscale
            stored, mosaic_matrix = stored[::step, ::step], mosaic_matrix * step
        metadata = {"origin_um": np.asarray(mosaic.origin_um), "pixel_matrix_um": mosaic_matrix,
                    "downscale": self.overview_downscale,
                    "positions_um": np.asarray(positions), "area_um": np.array([lower, upper]),
                    "camera_pixel_matrix_um": pixel_matrix, "overlap": float(overlap),
                    "corners_included": not self.skip_corner}
        self.store.write_overview(phase, stored, metadata,
                                  np.stack(images) if self.overview_single_images else None)
        cv.imwrite(str(self.path / f"overview_{phase}.png"), stored)
        self.log.info(f"Overview {phase}: {stored.shape[1]} x {stored.shape[0]} px stored")
        return mosaic

    def _write_time_estimate(self) -> TimeEstimate:
        """ Estimate the printing time of every built structure, store and log it (T28). """

        estimate = TimeEstimate(self.layer_overhead_s)
        for paths in self.structure_programs:
            if not paths:
                continue
            name = Path(paths[0]).parent.parent.name
            estimate.structures[name] = [estimate_program_s(Path(p).read_text()) + self.layer_overhead_s
                                         for p in paths]
        for name, snapshot in self.store.read_galvo_stage().items():  # T214: tile moves (design §8)
            if name not in estimate.structures:
                continue
            tiles = sorted(snapshot.get("tiles", []), key=lambda t: t["layer_id"] * self._layer_order())
            moves, distance = 0, 0.0
            for previous, current in zip(tiles, tiles[1:]):
                if previous["tile_index"] != current["tile_index"]:
                    moves += 1
                    distance += math.dist(previous["tile_center_mm"], current["tile_center_mm"])
            settle_s = len(tiles) * SETTLE_DWELL_S
            estimate.stitching[name] = {"tile_layers": len(tiles), "tile_moves": moves,
                                        "tile_move_mm": round(distance, 6), "settle_s": round(settle_s, 6)}
            self.log.info(f"{name}: {len(tiles)} tile layers, {moves} tile moves over {distance:.3f} mm, "
                          f"{settle_s:.1f} s settle (included in the estimate, T214)")
        self.store.write_time_estimate(estimate.to_dict())
        n_layers = sum(len(layers) for layers in estimate.structures.values())
        self.log.info(f"Expected printing time: {format_duration(estimate.total_s)} for {n_layers} layers "
                      f"({self.layer_overhead_s:g} s overhead per layer)")
        return estimate

    def _split_long_programs(self) -> None:
        """ Split every layer program longer than ``max_program_lines`` into parts while building (T125).

        ``PROGRAM LOAD`` fails above about 80 000 lines. The parts are written
        to ``split/`` next to the layer programs and run one after another
        when the layer is printed (:meth:`_prepare_layers`). A program that
        cannot be split stops the build, so that no structure is printed with
        layers that cannot be loaded.

        Raises
        ------
        ProgramSplitError
            If a layer program is too long and cannot be split.
        """

        if self.max_program_lines is None:
            return
        for paths in self.structure_programs:
            if not paths:
                continue
            name = Path(paths[0]).parent.parent.name
            self._prepare_layers([Path(p) for p in paths], name)

    def _prepare_layers(self, paths: list[Path], name: str) -> dict[Path, list[Path]]:
        """ Return the program files every layer is run as: its program or its parts (T125).

        Parts written earlier (by the build) are used again if they are
        complete and not older than the layer program; otherwise the layer is
        split now. All layers are prepared before the first one is printed.

        Raises
        ------
        ProgramSplitError
            If a layer program is too long and cannot be split.
        """

        prepared = {}
        long = []
        for path in paths:
            path = Path(path)
            if self.max_program_lines is None:
                prepared[path] = [path]
                continue
            n_lines = count_lines(path)
            if n_lines <= self.max_program_lines:
                prepared[path] = [path]
                continue
            parts = existing_parts(path, self.max_program_lines)
            if parts is None:
                try:
                    parts = split_program_file(path, self.max_program_lines)
                except ProgramSplitError as error:
                    raise ProgramSplitError(
                        f"Layer {self._layer_id(path)} of {name} has {n_lines} program lines and cannot be split "
                        f"into programs of at most {self.max_program_lines} lines (PROGRAM LOAD fails above about "
                        f"80 000 lines): {error} Change the structure or max_program_lines (T125).") from error
            prepared[path] = parts
            long.append((self._layer_id(path), n_lines, len(parts)))
        if long:
            longest = max(long, key=lambda item: item[1])
            self.log.warning(f"{len(long)} of {len(paths)} layer programs of {name} have more than "
                             f"{self.max_program_lines} lines (longest: layer {longest[0]}, {longest[1]} lines, "
                             f"{longest[2]} parts); PROGRAM LOAD fails above about 80 000 lines, so they are printed "
                             f"in {sum(item[2] for item in long)} parts with a stop at every cut (T125).")
        return prepared

    @property
    def max_program_lines(self) -> Optional[int]:
        """ Lines above which a layer program is split (T125); ``"auto"`` depends on the loader (T129). """

        if self._max_program_lines != "auto":
            return self._max_program_lines
        if self.program_loader == "ascii":
            return MAX_PROGRAM_LINES
        return max_part_lines(self.memory_budget())

    @max_program_lines.setter
    def max_program_lines(self, value: Optional[int] | str) -> None:
        if value is not None and value != "auto":
            value = int(value)
        self._max_program_lines = value

    def memory_budget(self) -> MemoryBudget:
        """ Memory budget of the PC for compiling programs, from the config section ``controller`` (T129). """

        def setting(key, default):
            try:
                value = self.a3200[key]
            except (KeyError, AttributeError):
                return default
            return default if value is None else value

        return MemoryBudget(budget_gb=float(setting("memoryBudgetGb", 22.0)),
                            reserve_gb=float(setting("memoryReserveGb", 3.0)),
                            kb_per_line=float(setting("compileKbPerLine", DEFAULT_KB_PER_LINE)))

    def _journal(self, event: str, name: Optional[str], layer_id: Optional[int], part: Path, *,
                 status: Optional[str] = None, line: Optional[int] = None) -> None:
        """ Record a part start or end in the print journal (T182); a failure to write it is logged. """

        if name is None or layer_id is None:
            return
        try:
            append_event(self.path, event, name, layer_id, part, status=status, line=line)
        except OSError as error:
            self.log.error(f"Print journal not written ({event} of {Path(part).name}): {error}")

    def _program_runner(self, name: Optional[str] = None) -> ProgramRunner:
        """ Runner of the library loader (T129); the loader is created on first use. """

        if self._loader is None:
            dll = None
            try:
                dll = self.a3200["libraryDll"]
            except (KeyError, AttributeError):
                pass
            self._loader = self.system.backend.program_loader(dll)
        def on_part(event, layer_id, part, line):
            if event == "start":
                self._journal("start", name, layer_id, part)
            else:
                self._journal("end", name, layer_id, part, status=event, line=line)

        return ProgramRunner(self._loader, self.a3200.api, self.memory_budget(), exec_dir=self.path / "exec",
                             logger=self.log, on_part=on_part,
                             on_progress=lambda info: self._part_event(name, info))

    def _part_event(self, name: Optional[str], info: PartProgress) -> None:
        """ ``part_progress`` event of the running layer part (T254; both loaders). """

        self.events.emit("part_progress", structure=name, layer_id=info.key, done=info.k, total=info.n,
                         data={"part": info.part, "line": info.line, "lines": info.lines,
                               "elapsed_s": info.elapsed_s, "state": info.state})

    def check_controller(self, context: str, *, recover: bool = False,
                         structure: Optional[str] = None) -> HealthReport:
        """ Run the controller health check (T133) and store it in the experiment log ``/logs/health``.

        Parameters
        ----------
        context : str
            When the check runs (for the log).
        recover : bool
            Run recovery level R0 first (stop the printing tasks, remove the package's programs,
            acknowledge faults; nothing moves). If the controller is still not healthy, recovery
            level R1 (restart the ASCII interface) follows, at most ``max_r1_per_structure`` times
            per structure.
        structure : str, optional
            Structure the check belongs to (for the R1 limit).

        Returns
        -------
        HealthReport
        """

        api = self.a3200.api
        tasks = (1, 2) if self.program_loader == "library" else (1,)
        lines = [f"[{utc_timestamp()}] {context}"]
        if recover:
            # T176: R0 acknowledges the axis faults, so read the state first; an early end or a task error
            # may come from a fault that R0 would hide
            before = controller_health(api, tasks=tasks, check_processes=False)
            lines.append("  before R0: " + before.text().replace("\n", "\n  "))
            names = EXEC_PROGRAM_NAMES + tuple(self.a3200.exec_programs)  # T152: one name per load
            lines += [f"  R0: {step}" for step in recover_r0(api, tasks=tasks, program_names=names,
                                                             on_removed=self.a3200.program_removed)]
        report = controller_health(api, tasks=tasks, check_processes=self.system.backend.name == "real")
        lines.append(report.text())
        key = structure or ""
        if recover and not report.ok and self._r1_used.get(key, 0) < self.max_r1_per_structure:
            self._r1_used[key] = self._r1_used.get(key, 0) + 1
            try:
                lines += [f"  R1 ({self._r1_used[key]} of {self.max_r1_per_structure}): {step}"
                          for step in recover_r1(api, self.system.backend.restart_ascii_interface)]
            except AerotechError as error:
                lines.append(f"  R1 failed: {error}")
            report = controller_health(api, tasks=tasks, check_processes=self.system.backend.name == "real")
            lines.append(report.text())
        elif recover and not report.ok:
            lines.append(f"  R1 not run: the limit of {self.max_r1_per_structure} per structure is reached")
        text = "\n".join(lines)
        (self.log.info if report.ok and not report.warnings else self.log.warning)(text)
        self._health_log.append(text)
        self.store.write_log("health", "\n\n".join(self._health_log))
        return report

    def _ensure_controller_ready(self, structure: Optional[str] = None) -> None:
        """ Health check before printing; on a problem R0, R1 and a second check (T133).

        If the controller is still not healthy and nothing of this experiment was printed yet (so it
        is between experiments), recovery level R2 (controller reset) is offered through
        ``confirm_recovery``; after a reset the axes must be enabled and homed by hand.

        Parameters
        ----------
        structure : str, optional
            Structure about to be printed (for the R1 limit).

        Raises
        ------
        AerotechError
            If the controller is still not healthy, or after an R2 reset.
        """

        report = self.check_controller("before printing", structure=structure)
        if report.ok:
            return
        report = self.check_controller("after a problem before printing", recover=True, structure=structure)
        if report.ok:
            return
        problems = "; ".join(report.problems)
        if not self._anything_printed():
            question = (f"The controller is not ready to print: {problems}.\n\nRecovery level R2 resets the "
                        f"controller: every axis is disabled and loses its home, every program is removed. "
                        f"Nothing of this experiment was printed yet. Move the objective to a safe Z first.\n\n"
                        f"Reset the controller now? (Afterwards enable and home all axes, then restart.)")
            if self._ask_recovery(question):
                steps = reset_controller(self.a3200.api)
                self._health_log.append(f"[{utc_timestamp()}] R2 after the operator agreed\n"
                                        + "\n".join(f"  R2: {s}" for s in steps))
                self.store.write_log("health", "\n\n".join(self._health_log))
                raise AerotechError("The controller was reset (R2): enable and home all axes (Femtika software or "
                                    "Motion Composer), then run the experiment again (restart_experiment). T133.")
        raise AerotechError("The controller is not ready to print: " + problems
                            + ". See /logs/health in the experiment file (T133).")

    def _anything_printed(self) -> bool:
        """ True if a layer of this experiment was printed (in this or an earlier session). """

        progress = self.store.read(include_captures=False).progress
        return any(entry.get("status") == "ok" for entries in progress.values() for entry in entries)

    def _ask_recovery(self, question: str) -> bool:
        """ Ask the operator before R2 (T133): ``confirm_recovery``, a message box on the lab hardware, else no. """

        if self._confirm_recovery is not None:
            return bool(self._confirm_recovery(question))
        if self.system.backend.name != "real":
            self.log.warning("R2 would need the operator's consent; not asked on simulated hardware.")
            return False
        from nanofactorysystem.experiment_spec import messagebox_confirm
        return messagebox_confirm(question)

    def _stop_printing(self, name: str, layer_id: int, error: Exception) -> None:
        """ Store everything and raise :class:`PrintStoppedError` (``stop_on_failure``, T128). """

        try:
            self.check_controller(f"after the failure of layer {layer_id} of {name}", recover=True, structure=name)
        except Exception as health_error:  # the original failure is the one to report
            self.log.error(f"Health check after the failure not possible: {health_error}")
        export_progress(self.store.read(include_captures=False), self.path)
        self._save_exp_dict()
        self._write_summary()
        stop = getattr(error, "layer_stop", None)
        where = (f"continues layer {layer_id} behind layer line {stop + 1} (nothing is exposed twice)"
                 if stop is not None and self.continue_failed_layers else f"prints layer {layer_id} again")
        raise PrintStoppedError(
            f"Printing of '{name}' stopped at layer {layer_id}: {error}. Nothing after this layer was "
            f"printed. Fix the cause, then run  python restart_experiment.py --experiment \"{self.path}\"  : "
            f"it {where} and continues with the following layers (T128, T178).") from error

    def _print_layers_with_library(self, files: list[Path], layer_parts: dict[Path, list[Path]], name: str,
                                   center_mm: dict, dhm_image_count: int,
                                   resume_from: Optional[dict[int, int]] = None) -> bool:
        """ Print layers (in the given order) through the library loader on task 1 with add-ahead (T129, T132).

        A layer that stops in the middle (task error, early end, stall) is continued behind the stop
        as with the ASCII loader (T178): the failure is stored with its stop line, and if the controller
        is healthy after R0/R1 the rest of the layer is written to ``resume/`` and printed in the same
        run, at most ``max_layer_continuations`` times per layer. Nothing is exposed twice.

        Parameters
        ----------
        files : list of Path
            Layer programs in print order.
        layer_parts : dict
            Layer program → its parts (layers not in ``resume_from``).
        name : str
            Structure name.
        center_mm : dict
            Structure centre for the captures.
        dhm_image_count : int
        resume_from : dict, optional
            Layer id → 0-based layer line behind which a failed layer continues (restart, T178).

        Returns
        -------
        bool
            True if a layer failed (only with ``stop_on_failure`` False; otherwise PrintStoppedError).
        """

        resume_from = dict(resume_from or {})
        remaining = [(self._layer_id(f), Path(f)) for f in files]
        paths = dict(remaining)
        layer_number = {lid: index for index, (lid, _) in enumerate(remaining, start=1)}  # T254: layer j / N
        parts_of: dict[int, list[Path]] = {}
        for layer_id, path in remaining:
            parts_of[layer_id] = (self._rest_of_layer(name, layer_id, path, resume_from[layer_id])
                                  if layer_id in resume_from else layer_parts[path])
        continuations: dict[int, int] = {}
        failed = False
        layer_start = [utc_timestamp()]
        done: list[int] = []

        def on_layer_done(layer_id: int) -> None:
            self.store.update_progress(name, layer_id, "ok", started=layer_start[0])
            remove_parts(paths[layer_id])
            export_progress(self.store.read(include_captures=False), self.path)
            done.append(layer_id)
            self.events.emit("layer_finished", structure=name, layer_id=layer_id, data={"status": "ok"})
            if self._capture_after_layer(name, layer_id):
                self.measure(center_mm, structure=name, phase="layer", layer_id=layer_id,
                             dhm_image_count=dhm_image_count)
            # T97: between two layers no part runs (the next one is only compiling): checkpoint here
            following = next((lid for lid, _ in remaining if lid not in done), None)
            self._checkpoint("layer", structure=name, layer_id=following)
            if following is not None:
                self.events.emit("layer_started", structure=name, layer_id=following, done=layer_number[following],
                                 total=len(layer_number))
            layer_start[0] = utc_timestamp()

        if remaining:
            self._checkpoint("layer", structure=name, layer_id=remaining[0][0])
            self.events.emit("layer_started", structure=name, layer_id=remaining[0][0],
                             done=layer_number[remaining[0][0]], total=len(layer_number))
        while remaining:
            # Layers continued behind their stop have nothing left to print
            while remaining and not parts_of[remaining[0][0]]:
                on_layer_done(remaining.pop(0)[0])
            if not remaining:
                break
            self.a3200.note_task_load(1)  # the parts replace a program kept on task 1 (the z-line program, T135)
            try:
                self._program_runner(name).run(
                    [(lid, parts_of[lid]) for lid, _ in remaining], on_layer_done,
                    after_part=lambda lid, part, k, n, line: self._after_part(name, lid, paths[lid], part, k, n,
                                                                              line))
                remaining = []
            except AerotechError as error:
                layer_id = getattr(error, "key", None)
                if layer_id is None:
                    layer_id = next(lid for lid, _ in remaining if lid not in done)
                part, line = getattr(error, "part", None), getattr(error, "line", None)
                stop = None if part is None else self._layer_stop(paths[layer_id], Path(part), line)
                error.layer_stop = stop
                self.log.error(f"Program failed for {name}: {error}")
                self.store.update_progress(name, layer_id, "failed", started=layer_start[0], error=str(error),
                                           stop_line=None if stop is None else stop + 1)
                remaining = [(lid, path) for lid, path in remaining if lid not in done]
                # T178: continue the layer behind the stop in this run if the controller is healthy again
                rest = None
                if stop is not None and continuations.get(layer_id, 0) < self.max_layer_continuations:
                    try:
                        rest = self._rest_of_layer(name, layer_id, paths[layer_id], stop)
                    except ValueError as plan_error:
                        self.log.error(f"Layer {layer_id} of {name} cannot be continued: {plan_error}")
                if rest is not None and self._ready_to_continue(name, layer_id, paths[layer_id]):
                    continuations[layer_id] = continuations.get(layer_id, 0) + 1
                    parts_of[layer_id] = rest
                    layer_start[0] = utc_timestamp()
                    continue
                failed = True
                if self.stop_on_failure:
                    self._stop_printing(name, layer_id, error)
                export_progress(self.store.read(include_captures=False), self.path)
                remaining = [(lid, path) for lid, path in remaining if lid != layer_id]
                layer_start[0] = utc_timestamp()
        return failed

    def _run_layer(self, parts: list[Path], layer_path: Optional[Path] = None, *, name: Optional[str] = None,
                   layer_id: Optional[int] = None) -> None:
        """ Run the program files of one layer as task 1, one after another, and wait until each has finished.

        Parameters
        ----------
        parts : list of Path
            The layer program, its parts, or a continued program and its parts.
        layer_path : Path, optional
            The layer program, to say where the layer stopped (T178).
        name, layer_id : optional
            Structure and layer, for the print journal (T182). Ctrl+C stops the running part on task 1.

        Raises
        ------
        AerotechError
            If a program fails; with several parts the message names the part. The error has the
            attribute ``layer_stop``: the 0-based line of the layer program up to which the layer
            counts as printed (the last line the task reported), or None if that is not known.
        """

        for k, part in enumerate(parts, start=1):
            task = None
            lines = last_statement_line(Path(part))
            begun = time.time()
            try:
                task = self.a3200.run_program_as_task(part, task_id=1)
                # Right after the start: if the process dies while the part runs, the restart knows it ran (T182)
                self._journal("start", name, layer_id, Path(part))
                # T254: the line progress of the ASCII path stays the tqdm bar of Task.wait_to_finish
                self._part_event(name, PartProgress(layer_id, Path(part).name, k, len(parts), 0, lines, 0.0))
                task.wait_to_finish()
                task.finish()
                self._journal("end", name, layer_id, Path(part), status="ok", line=last_statement_line(Path(part)))
                self._part_event(name, PartProgress(layer_id, Path(part).name, k, len(parts), lines, lines,
                                                    round(time.time() - begun, 1), "done"))
                if k < len(parts):  # the last part gets its exercise after the layer is recorded (T231)
                    self._after_part(name, layer_id, layer_path, Path(part), k, len(parts),
                                     last_statement_line(Path(part)))
            except (KeyboardInterrupt, SystemExit):
                # Stop the part instead of letting it run on unattended; where it stopped is not known. Interrupted
                # inside run_program_as_task: the part ran only if task 1 runs now (it was started)
                line = None
                if task is not None:
                    task.abort()
                elif not self._task_running(1):
                    line = 0
                self._journal("end", name, layer_id, Path(part), status="interrupted", line=line)
                raise
            except AerotechError as error:
                line = 0  # a part that was not loaded or started wrote nothing
                if task is not None:
                    try:
                        line = int(task.current_line or 0)
                    except Exception:  # noqa: BLE001 - the original error is the one to report
                        line = None
                    # Stop the task and remove the program, so that the next program can be loaded (T127/T128);
                    # run_program_as_task cleans up after its own failures
                    task.abort()
                self._journal("end", name, layer_id, Path(part), status="failed", line=line)
                self._part_event(name, PartProgress(layer_id, Path(part).name, k, len(parts), line, lines,
                                                    round(time.time() - begun, 1), "failed"))
                stop = self._layer_stop(layer_path, Path(part), line)
                if len(parts) == 1:
                    error.layer_stop = stop
                    raise
                wrapped = type(error)(f"part {k} of {len(parts)} ({Path(part).name}): {error}")
                wrapped.layer_stop = stop
                raise wrapped from error

    def _axis_exercise_path(self) -> Path:
        """ The exercise program of this experiment, written on first use (T231). """

        if self._exercise_program is None:
            spec = self.axis_exercise
            folder = self.path / "programs"
            folder.mkdir(parents=True, exist_ok=True)
            path = folder / f"axis_exercise_{spec.variant}.pgm"
            restore = "AUTO" if self.setup == "IFOV_on" else "OFF"
            path.write_text(axis_exercise_program(spec, restore_override=restore, title=self.path.name),
                            encoding="ascii")
            self._exercise_program = path
        return self._exercise_program

    def _stage_xyz_mm(self) -> tuple[float, float, float]:
        """ Stage position feedback X, Y, Z in mm (axis exercise check, T231). """

        point = self.a3200.xyz
        return float(point.X), float(point.Y), float(point.Z)

    def _after_part(self, name: str, layer_id, layer_path: Optional[Path], part: Path, k: int, n: int,
                    last_line: Optional[int]) -> None:
        """ Run the axis exercise after a completed program part, if switched on (T231).

        Runs the exercise program on task 2 and waits for its end; the printing task keeps its
        modal state. A deviation from the start position above 1 µm is logged as a warning (every
        part starts with an absolute move). Only every ``every_n_programs``-th part gets an exercise.

        Raises
        ------
        AxisExerciseError
            If the exercise program cannot be run or ends in an error (e.g. an axis fault). The part
            before counts as printed (see :class:`AxisExerciseError`).
        """

        spec = self.axis_exercise
        if spec is None:
            return
        self._exercise_parts += 1
        if self._exercise_parts % spec.every_n_programs:
            return
        program = self._axis_exercise_path()
        where = f"{name} layer {layer_id}, part {k}/{n}"
        self.log.info(f"Axis exercise after {where}: {program.name} on task {AXIS_EXERCISE_TASK} "
                      f"(about {exercise_duration_s(spec):.0f} s)")
        self.events.emit("axis_exercise_started", structure=name, layer_id=layer_id, data={"part": k, "parts": n})
        before = self._stage_xyz_mm()
        started = time.time()
        task = None
        try:
            task = self.a3200.run_program_as_task(program, task_id=AXIS_EXERCISE_TASK)
            task.wait_to_finish()
            task.finish()
        except (KeyboardInterrupt, SystemExit):
            if task is not None:
                task.abort()
            self.log.error(f"Axis exercise after {where} interrupted: Z may be up to {spec.z_lift_mm:g} mm above "
                           f"and X/Y up to {max(r for r, _ in spec.sequence):g} mm away from the print position.")
            raise
        except Exception as error:  # noqa: BLE001 - every failure of the exercise stops the run (decision (a))
            if task is not None:
                try:
                    task.abort()
                except Exception:  # noqa: BLE001 - the original error is the one to report
                    pass
            raise self._axis_exercise_failed(name, layer_id, layer_path, part, k, n, last_line, error) from error
        after = self._stage_xyz_mm()
        deviation = max(abs(a - b) for a, b in zip(after, before))
        self.log.info(f"Axis exercise after {where} done in {time.time() - started:.1f} s; position before "
                      f"{[round(v, 4) for v in before]} mm, after {[round(v, 4) for v in after]} mm")
        if deviation > AXIS_EXERCISE_TOLERANCE_MM:
            self.log.warning(f"Axis exercise after {where}: the stage did not return to its start position "
                             f"(deviation {deviation * 1000:.1f} µm); the next part starts with an absolute move.")
        self.events.emit("axis_exercise_finished", structure=name, layer_id=layer_id, data={"part": k, "parts": n})

    def _axis_exercise_failed(self, name: str, layer_id, layer_path: Optional[Path], part: Path, k: int, n: int,
                              last_line: Optional[int], error: BaseException) -> AxisExerciseError:
        """ Record where the run stopped in the axis exercise and build the error (T231, decision (a)). """

        message = (f"Run stopped in the axis exercise after {name} layer {layer_id}, part {k}/{n} "
                   f"(printed up to line {last_line}): {type(error).__name__}: {error}")
        self.log.error(message)
        where = f"continues with the layer after layer {layer_id} (nothing is exposed twice)"
        if k < n:
            # Inside a split layer: the layer counts as printed up to the end of this part (T178 continues there)
            stop = self._layer_stop(layer_path, Path(part), last_line)
            where = f"continues layer {layer_id} behind part {k} (nothing is exposed twice)"
            if stop is None:
                self.log.warning(f"Where layer {layer_id} of {name} stopped cannot be mapped to its layer program: "
                                 f"a restart prints the layer again.")
                where = (f"cannot continue layer {layer_id} behind part {k}; with --from-start it prints the layer "
                         f"again (double exposure)")
            else:
                try:
                    plan_from_stop(Path(layer_path).read_text().splitlines(), stop)
                except LayerCompleteError:
                    pass
                except (OSError, ValueError) as reason:  # T178 cannot continue this layer (T234)
                    where = (f"cannot continue layer {layer_id} behind part {k} ({reason}); with --from-start it "
                             f"prints the layer again (double exposure), or continue it with mains/resume_layer.py")
            self.store.update_progress(name, layer_id, "failed", error=message,
                                       stop_line=None if stop is None else stop + 1)
        else:
            # The whole layer was printed ("ok" is stored); this entry records that the run stopped behind it
            self.store.update_progress(name, layer_id, "axis_exercise_failed", error=message)
        restart = (f" Acknowledge the fault and check the axes, then run  python restart_experiment.py "
                   f"--experiment \"{self.path}\"  : it {where}.")
        export_progress(self.store.read(include_captures=False), self.path)
        self.events.emit("axis_exercise_failed", structure=name, layer_id=layer_id, message=message,
                         data={"part": k, "parts": n, "line": last_line})
        return AxisExerciseError(message + restart, structure=name, layer_id=layer_id, part=Path(part).name, k=k, n=n,
                                 last_line=last_line)

    def _task_running(self, task_id: int) -> bool:
        """ False only if the task has certainly not started its program (``idle`` or ``program_ready``).

        Any other state, or a state that cannot be read, counts as started (the safe side for T182); a
        running program is stopped.
        """

        from nanofactorysystem.aerobasic import TaskStatusDataItem
        from nanofactorysystem.aerobasic.constants.tasks import TaskState
        try:
            state = TaskState(int(float(self.a3200.api.STATUS((task_id, TaskStatusDataItem.TaskState)))))
        except Exception:  # noqa: BLE001 - unknown counts as started
            return True
        if state in (TaskState.idle, TaskState.program_ready):
            return False
        if state in (TaskState.program_running, TaskState.program_paused, TaskState.programfeed_held):
            try:
                self.a3200.api.PROGRAM_STOP(task_id)
            except AerotechError as error:
                self.log.error(f"Could not stop task {task_id}: {error}")
        return True

    def _layer_stop(self, layer_path: Optional[Path], part: Path, line: Optional[int]) -> Optional[int]:
        """ 0-based layer line up to which a stopped part counts as printed, or None (T178). """

        if layer_path is None or line is None:
            return None
        try:
            return layer_stop_from_part(layer_path, part, line)
        except (ValueError, OSError) as error:
            self.log.warning(f"Where {part.name} stopped (line {line}) cannot be mapped to {Path(layer_path).name}: "
                             f"{error}")
            return None

    def _rest_of_layer(self, name: str, layer_id: int, layer_path: Path, stop: int) -> list[Path]:
        """ Write the rest of a layer behind a stop line and return the files to run (T178).

        Returns an empty list if nothing is left behind the stop (the layer counts as printed).
        """

        lines = Path(layer_path).read_text().splitlines()
        try:
            plan = plan_from_stop(lines, stop)
        except LayerCompleteError:
            self.log.warning(f"Layer {layer_id} of {name}: no laser-off move is left behind layer line {stop + 1}; "
                             f"the layer counts as printed (T178)")
            return []
        _, parts = write_resume_program(lines, plan, self.path / "resume", Path(layer_path).name,
                                        max_lines=self.max_program_lines or 10 ** 9)
        self.log.warning(f"Layer {layer_id} of {name} continues behind layer line {stop + 1}: lines "
                         f"{plan.resume_index + 1}-{plan.footer_start} in {len(parts)} part(s), "
                         f"{plan.skipped_lines} line(s) skipped, nothing is exposed twice (T178)")
        return parts

    @staticmethod
    def _uses_ifov(layer_path: Path, head_lines: int = 300) -> bool:
        """ True if the header of a layer program switches IFOV on. """

        with open(layer_path) as f:
            for i, line in enumerate(f):
                if i >= head_lines:
                    return False
                if line.strip().upper() == "IFOV ON":
                    return True
        return False

    def _switch_ifov_off(self) -> None:
        """ Run ``IFOV OFF`` as a program on task 1 (T173, T178).

        A part that ended early never ran its footer and left IFOV on; every layer program moves
        ``LINEAR X.. Y..`` before its own ``IFOV OFF``, which then fails with task error 229.
        Nothing moves.
        """

        program = self.path / "resume" / "ifov_off.pgm"
        program.parent.mkdir(parents=True, exist_ok=True)
        program.write_text("' Switch IFOV off on task 1 before a layer is printed after a stop (T178)\n"
                           "IFOV OFF\nEND PROGRAM\n")
        task = self.a3200.run_program_as_task(program, task_id=1)
        try:
            task.wait_to_finish()
            task.finish()
        except AerotechError:
            task.abort()
            raise
        self.log.info("IFOV switched off on task 1")

    def _ready_to_continue(self, name: str, layer_id: int, layer_path: Path) -> bool:
        """ Recovery R0/R1 and a health check after a stopped layer; IFOV off. True if the layer can go on (T178). """

        try:
            report = self.check_controller(f"after the stop of layer {layer_id} of {name}, before continuing it",
                                           recover=True, structure=name)
            if not report.ok:
                return False
            if self._uses_ifov(layer_path):
                self._switch_ifov_off()
        except Exception as error:  # noqa: BLE001 - then printing stops with the original error
            self.log.error(f"Layer {layer_id} of {name} cannot be continued now: {error}")
            return False
        return True

    def log_duration(self) -> None:
        """ Log the actual printing time next to the expected one (T28). """

        data = summary(self.store.read(include_captures=False))
        self.log.info(f"Printing took {format_duration(data['duration_s'])}, expected "
                      f"{format_duration(data['estimated_s'])}")

    def _layer_order(self) -> int:
        """ +1 if layers are printed with ascending ids (drop direction UP), -1 otherwise. """

        return 1 if self.drop_direction == DropDirection.UP else -1

    def _store_structure(self, structure_dict: dict, config: dict, *, index: int, grid_index: int,
                         reference: tuple[float, float]) -> None:
        """ Write a built structure and its programs into the experiment file. """

        structure = structure_dict["structure"]
        name = config["name"]
        self._stored_structures.add(name)
        self.store.add_structure(StructureRecord(
            index=index, name=name, type=structure_dict["structure_type"].name, grid_index=grid_index,
            corner_position=structure_dict["corner"].name if structure_dict["corner"] is not None else "",
            axes=config["axes"], setup=self.setup,
            center_um=(config["center_x"], config["center_y"], float(config["center_z"])),
            reference_um=tuple(float(v) for v in reference), power_mw=config["power"],
            structure_class=f"{type(structure).__module__}.{type(structure).__qualname__}",
            config=config["structure"], layer_files=[self._relative(f) for f in config["layer_files"]],
            program_file=self._relative(config["program_file"]),
            layer_order=self._layer_order(), dhm_image_count=config["number of dhm images"],
            repeat_of=structure_dict.get("repeat_of", ""), layer_powers_mw=config.get("layer_powers", [])))
        for file in config["layer_files"]:
            self.store.write_layer_program(name, self._layer_id(file), Path(file).read_text(),
                                           self._relative(file))
        self._stitch_layers.pop(name, None)  # T214: a rebuilt structure has new tiles
        if "stitching" in config:  # T203, S6: snapshot of the transform and the tile of every layer
            stitching = config["stitching"]
            self.store.write_galvo_stage(name, stitching["galvo_stage"], source=stitching["source"],
                                         tiles=stitching["tiles"], order=stitching["order"])
        self.store.write_structure_program(name, Path(config["program_file"]).read_text(),
                                           mode=self.structure_program_mode,
                                           file=self._relative(config["program_file"]))

    def _stitching_setup(self, name: str, structure: DrawableObject, printing_axes: str) -> dict:
        """ Check a ``STITCHING`` structure and load its galvo ↔ stage transform (T203, S2, S4–S8).

        Returns ``{"calibration", "snapshot", "source", "settle_s"}``; ``calibration`` is None for the
        explicit identity.

        Raises
        ------
        ValueError
            For a structure family that is not tiled (S8), a setup other than IFOV_off, a tile pitch
            above the S2 limit, or a missing calibration file (no silent identity).
        """

        from dataclasses import asdict

        from nanofactorysystem.aerobasic.programs.drawings.height_function_structures.structures import \
            HeightFunctionStructure
        from nanofactorysystem.stitching import galvo_calibration as galvo
        from nanofactorysystem.stitching.slicer_tiles import StitchedSlicerStructure
        from nanofactorysystem.stitching.tiling import SETTLE_DWELL_S, check_tile_pitch

        if not isinstance(structure, (HeightFunctionStructure, StitchedSlicerStructure)):
            raise ValueError(f"{name}: only height-function and slicer structures are stitched (decision S8); "
                             f"{type(structure).__name__} must fit into one field")
        if self.setup != "IFOV_off" or printing_axes != "ABZ":
            raise ValueError(f"{name}: stitched structures are printed with setup 'IFOV_off' and axes 'ABZ' "
                             f"(got {self.setup!r}, {printing_axes!r})")
        dhm = self.system.dhm_measurement is not None
        if isinstance(structure, StitchedSlicerStructure):
            tile = structure.resolve_tile_size(self.objective, dhm=dhm)  # T214: grid = printable field (S2)
            self.log.info(f"{name}: slicer structure stitched in {tile:g} µm tiles "
                          f"({'with' if dhm else 'without'} the DHM)")
        pitch = [f * structure.usable_fov_fraction for f in structure.fov_size]
        check_tile_pitch(pitch, self.objective, dhm=dhm, name=name)

        setting = self.galvo_calibration
        if isinstance(setting, str) and setting == "identity":
            self.log.warning(f"{name}: galvo coordinates written without calibration (identity, T203)")
            return {"calibration": None, "snapshot": {"identity": True}, "source": "", "settle_s": SETTLE_DWELL_S}
        if isinstance(setting, galvo.GalvoStageCalibration):
            calibration, source = setting, ""
            for message in calibration.warnings():
                self.log.warning(message)
        else:
            path = Path(setting) if setting is not None else galvo.calibration_path(self.objective)
            if not path.is_file():
                raise ValueError(f"{name}: no galvo ↔ stage calibration for {self.objective} at {path}; run the "
                                 f"calibration (T202) or pass galvo_calibration='identity' for the calibration "
                                 f"print itself")
            calibration = galvo.GalvoStageCalibration.load(path)
            for message in calibration.warnings():
                self.log.warning(message)
            source = str(path)
        if calibration.objective != self.objective:
            raise ValueError(f"{name}: galvo calibration of {calibration.objective!r} for objective "
                             f"{self.objective!r}")
        return {"calibration": calibration, "snapshot": asdict(calibration), "source": source,
                "settle_s": SETTLE_DWELL_S}

    def _capture_after_layer(self, name: str, layer_id: int) -> bool:
        """ True if the layer capture runs after this program layer (T214, design §7).

        A stitched structure printed layer-first has one program layer per (tile, z layer); its
        capture runs only after the last tile of a z layer in print order (the next program layer
        in the drop-direction order belongs to another z layer, or there is none). Every other
        structure, and ``TILE_FIRST``, captures after every program layer as before.
        """

        if name not in self._stitch_layers:
            snapshot = self.store.read_galvo_stage().get(name) if self.store is not None else None
            if snapshot is None or str(snapshot.get("order", "")).startswith("TILE_FIRST"):
                self._stitch_layers[name] = None
            else:
                self._stitch_layers[name] = {int(t["layer_id"]): int(t["layer_in_tile"])
                                             for t in snapshot.get("tiles", [])}
        groups = self._stitch_layers[name]
        if not groups or layer_id not in groups:
            return True
        following = layer_id + self._layer_order()
        return groups.get(following) != groups[layer_id]

    def _check_galvo_calibration_on_restart(self, configs: dict) -> None:
        """ S6: load the current calibration at a restart and warn if it differs from the snapshot.

        The programs of a started structure keep the transform they were built with, so its tiles stay
        consistent; a changed file only applies to structures built later.
        """

        from nanofactorysystem.stitching import galvo_calibration as galvo

        snapshots = self.store.read_galvo_stage()
        for name, snapshot in snapshots.items():
            if name not in configs or snapshot.get("calibration", {}).get("identity"):
                continue
            path = Path(snapshot["source"]) if snapshot.get("source") else galvo.calibration_path(self.objective)
            try:
                current = galvo.GalvoStageCalibration.load(path)
                for message in current.warnings():
                    self.log.warning(message)
            except (OSError, ValueError, TypeError) as exc:
                self.log.warning(f"{name}: current galvo calibration not readable ({exc}); the programs keep "
                                 f"the stored transform")
                continue
            stored = snapshot["calibration"]
            if (current.matrix, current.offset_um, current.date) != (stored["matrix"], stored["offset_um"],
                                                                    stored["date"]):
                self.log.warning(f"{name}: the galvo calibration changed since the build ({stored['date']} → "
                                 f"{current.date}); the started structure keeps its stored transform so that "
                                 f"its tiles stay consistent (S6)")

    @staticmethod
    def _insert_layer_position(layer_pgm: AeroBasicProgram, x_mm: float, y_mm: float, *,
                               settle_s: Optional[float] = None) -> None:
        """ Put the move to the layer's reference point into its setup block (T174-a, decided 2026-12-05).

        The legacy ``LINEAR X.. Y..`` stood in front of the program's own ``IFOV OFF``; after an early end
        with IFOV still on it failed (task error 229). The move now follows the first ``IFOV OFF`` of the
        layer program, so every split part and continuation (which repeat the header) starts at the right
        position with IFOV off. A layer program without its own ``IFOV OFF`` (no IFOV block) keeps the
        move at its start: the galvo writes relative to that position.

        With ``settle_s`` (tile move of a stitched structure, T203, S7) the move is followed by
        ``WAIT MOVEDONE X Y`` and a settle dwell; these lines end the program header, so every split
        part and every continuation repeats the tile move.
        """

        move = AeroBasicProgram()
        move.LINEAR(X=x_mm, Y=y_mm)
        if settle_s is not None:
            move.WAIT(WaitMode.MOVE_DONE)
            move.DWELL(settle_s)
        lines = layer_pgm.lines
        index = next((i for i, line in enumerate(lines) if str(line).strip() == "IFOV OFF"), None)
        position = 0 if index is None else index + 1
        lines[position:position] = list(move.lines)

    @staticmethod
    def _layer_power(layer_power, layer_id: int) -> float:
        """ Laser power in mW of a layer from a list or a function of the layer id. """

        if callable(layer_power):
            return float(layer_power(layer_id))
        if layer_id >= len(layer_power):
            raise ValueError(f"No layer power for layer {layer_id} ({len(layer_power)} values given)")
        return float(layer_power[layer_id])

    @staticmethod
    def _layer_id(file) -> int:
        """ Layer id from a layer program file name ``program_<name>.<iii>.txt``. """

        return int(str(file).split('.')[-2])

    def _ensure_structure(self, name: str, layer_files: list[Path], x: float, y: float, power: float,
                          dhm_image_count: int) -> None:
        """ Register a structure printed without build_programs() (e.g. a direct print_structure call). """

        if name in self._stored_structures:
            return
        self._stored_structures.add(name)
        if self.store.has_structure(name):
            return
        self.store.add_structure(StructureRecord(
            index=-1, name=name, type="DIRECT", grid_index=-1, corner_position="", axes="", setup=self.setup,
            center_um=(float(x), float(y), float("nan")), reference_um=(float(x), float(y)),
            power_mw=float(power), structure_class="", config={}, layer_files=[self._relative(f) for f in layer_files],
            program_file="", layer_order=self._layer_order(), dhm_image_count=int(dhm_image_count)))

    def retrieve_programs(self):
        """ Load the structure configurations from ``structures.json`` (paths made absolute). """

        structure_configs_path = self.path / "structures.json"
        self.structure_configs = self._with_absolute_paths(json.loads(structure_configs_path.read_text()))

    def _with_absolute_paths(self, configs: list[dict]) -> list[dict]:
        """ Return structure configurations with absolute program paths.

        The stored copies hold paths relative to the experiment folder; in
        memory the configurations use absolute paths, as before.
        """

        for config in configs:
            config["layer_files"] = [str(self._absolute(f)) for f in config["layer_files"]]
            if config.get("program_file"):
                config["program_file"] = str(self._absolute(config["program_file"]))
        return configs

    def _print_structure(self,
                        pgm_files_list: list[Path],
                        x: float,  # um
                        y: float,  # um
                        name: str,
                        power: float,
                        dhm_image_count: int = 0,
                        restart: bool = False,
                        resume_from: Optional[dict[int, int]] = None):
        """ Print the given layer programs of one structure in the order of the drop direction.

        A layer that stops in the middle is continued behind the stop in the same run, if the
        controller is healthy after recovery (at most ``max_layer_continuations`` times, T178).

        Parameters
        ----------
        pgm_files_list : list of Path
            Layer programs, ascending layer ids.
        x, y : float
            Structure center in µm (captures).
        name : str
            Structure name.
        power : float
            Laser power in mW set before the first layer.
        dhm_image_count : int
            DHM images per capture.
        restart : bool
            Skip the "before" capture (the structure was started earlier) and switch IFOV off
            on task 1 before the first layer (an earlier run may have left it on).
        resume_from : dict, optional
            Layer id → 0-based layer line up to which that layer was printed in an earlier run;
            such a layer is printed from behind that line (T178).

        Raises
        ------
        ProgramSplitError
            If a layer program is longer than ``max_program_lines`` and cannot
            be split; nothing of the structure is printed then (T125).
        PrintStoppedError
            If a layer fails and ``stop_on_failure`` is set (T128). The layer
            is recorded as failed, the structure stays ``printing``, and no
            "after" capture is taken.
        """

        self._ensure_structure(name, pgm_files_list, x, y, power, dhm_image_count)
        resume_from = dict(resume_from or {})
        # Every layer must be loadable before the first one is printed: too long programs are split (or were
        # split by the build); a program that cannot be split raises ProgramSplitError here (T125). A layer
        # continued behind an earlier stop runs as its rest, written when it is its turn (T178).
        layer_parts = self._prepare_layers([Path(p) for p in pgm_files_list
                                            if self._layer_id(p) not in resume_from], name)
        self._ensure_controller_ready(name)
        if restart and pgm_files_list and self._uses_ifov(Path(pgm_files_list[0])):
            self._switch_ifov_off()
        self.store.set_status(schema.STATUS_PRINTING)
        self.store.set_structure_status(name, "printing")

        self.log.info(f"Printing {name}")

        # Set laser power
        self.system.controller.power(power)

        # Absolute coordinates of structure center
        structure_center_absolute_mm = {"X": x / 1000, "Y": y / 1000}

        # Images before structure writing
        if not restart:
            self.measure(structure_center_absolute_mm, structure=name, phase="before",
                         dhm_image_count=dhm_image_count)

        # Prepare order of layer writing
        order = self._layer_order()

        # Write all layers of the structure
        failed = False
        t1 = time.time()
        layer_indices = list(range(len(pgm_files_list)))[::order]
        if self.program_loader == "library":
            # Task 1 only; the next part is compiled while the current one runs (T129, T132 add-ahead)
            failed = self._print_layers_with_library([Path(pgm_files_list[i]) for i in layer_indices], layer_parts,
                                                     name, structure_center_absolute_mm, dhm_image_count,
                                                     resume_from)
            layer_indices = []
        for number, index in enumerate(layer_indices, start=1):
            layer_pgm_path = Path(pgm_files_list[index])
            layer_id = self._layer_id(layer_pgm_path)
            self._checkpoint("layer", structure=name, layer_id=layer_id)  # T97: never inside a layer
            self.events.emit("layer_started", structure=name, layer_id=layer_id, done=number,
                             total=len(layer_indices))
            started = utc_timestamp()
            if layer_id in resume_from:
                parts = self._rest_of_layer(name, layer_id, layer_pgm_path, resume_from[layer_id])
            else:
                parts = layer_parts[layer_pgm_path]  # several parts above max_program_lines (T125)
            continuations = 0
            while True:
                recorded = False
                try:
                    if parts:
                        self._run_layer(parts, layer_pgm_path, name=name, layer_id=layer_id)
                    last = (Path(parts[-1]), last_statement_line(Path(parts[-1]))) if parts else None
                    self.store.update_progress(name, layer_id, "ok", started=started)
                    self.events.emit("layer_finished", structure=name, layer_id=layer_id, data={"status": "ok"})
                    recorded = True
                    # The parts of a printed layer are not needed any more (the layer program is in the file)
                    remove_parts(layer_pgm_path)
                    if self._capture_after_layer(name, layer_id):
                        self.measure(structure_center_absolute_mm, structure=name, phase="layer",
                                     layer_id=layer_id, dhm_image_count=dhm_image_count)
                    if last is not None:  # T231: after the capture, like the library loader
                        self._after_part(name, layer_id, layer_pgm_path, last[0], len(parts), len(parts), last[1])
                    break
                except AerotechError as e:
                    stop = None if recorded else getattr(e, "layer_stop", None)
                    self.log.error(f"Program failed for {name}: {e}")
                    self.store.update_progress(name, layer_id, "failed", started=started, error=str(e),
                                               stop_line=None if stop is None else stop + 1)
                    self.events.emit("layer_finished", structure=name, layer_id=layer_id,
                                     data={"status": "failed"}, message=str(e))
                    # T178: continue the layer behind the stop in this run if the controller is healthy again
                    rest = None
                    if stop is not None and continuations < self.max_layer_continuations:
                        try:
                            rest = self._rest_of_layer(name, layer_id, layer_pgm_path, stop)
                        except ValueError as plan_error:
                            self.log.error(f"Layer {layer_id} of {name} cannot be continued: {plan_error}")
                    if rest is not None and self._ready_to_continue(name, layer_id, layer_pgm_path):
                        continuations += 1
                        parts, started = rest, utc_timestamp()
                        continue
                    failed = True
                    if self.stop_on_failure:
                        self._stop_printing(name, layer_id, e)
                    break
            export_progress(self.store.read(include_captures=False), self.path)
        t2 = time.time()
        self.log.info(f"Making {name} took {t2 - t1:.2f}s")

        # Images after structure writing
        self.measure(structure_center_absolute_mm, structure=name, phase="after",
                     dhm_image_count=dhm_image_count + 10)
        self._collect_dhm_results(wait=True)
        self.store.set_structure_status(name, "failed" if failed else "printed")
        self._save_exp_dict()
        self._write_summary()

    def _print_experiment(self):
        if self.structure_configs is None:
            raise ValueError("No programs!")
        self._check_dhm_before_print()

        if self.overview_capture:
            self.capture_overview("before")

        total = len(self.structure_configs)
        for done, structure_config in enumerate(self.structure_configs):
            with self._structure_events(structure_config["name"], done, total):
                self.print_structure(
                    [self._absolute(p) for p in structure_config["layer_files"]],
                    x=structure_config["center_x"],
                    y=structure_config["center_y"],
                    name=structure_config["name"],
                    power=structure_config["power"],
                    dhm_image_count=structure_config["number of dhm images"]
                )
        if self.overview_capture:
            self.capture_overview("after")
        self.store.set_status(schema.STATUS_FINISHED)
        if self._publication_requested():
            self.transfer_dhm_raw_data()  # D7 publication: after the print, never during it (T105)
        self._save_exp_dict()
        self.log.info("Experiment summary:\n" + format_table(self._write_summary()))
        self.log_duration()

    def _restart_experiment(self):
        """ Print what an aborted run of this experiment left over.

        The resume point comes from the experiment file: structures that
        were printed (or failed) completely are skipped, and of the other
        structures every layer that was already printed in an earlier
        session is skipped. A layer that failed is printed again (it may be
        exposed twice, which the maintainer accepts), unless a layer after
        it in the print order was printed: older runs continued after a
        failure, and such gaps are filled by :meth:`reprint_layers`. This
        works after any number of aborts. Structures that were never started
        get their "before" capture.

        T178: with ``continue_failed_layers`` (default) a failed layer is not printed again from its
        start but continued behind the furthest point any earlier run reached (stored with the
        failure, or read from the controller logs of every session and of ``resume_layer.py``).

        Raises
        ------
        ValueError
            If the experiment has no built structures, or a failed layer has to be continued but
            where it stopped is not known.
        """

        record = self.store.read()
        configs = {c["name"]: c for c in self._with_absolute_paths(structures_list(record))}
        structures = [s for s in record.structures if s.type != "DIRECT" and s.name in configs]
        if not structures:
            raise ValueError("No programs: the experiment has no built structures to restart.")
        self.structure_configs = [configs[s.name] for s in structures]
        self._check_galvo_calibration_on_restart(configs)
        if self._dhm_used():
            # the first connection of this session recovers what earlier runs left on the DHM-PC (T106)
            self._dhm_recovery_reason = "restart"
            self._check_dhm_before_print()
            self.recover_dhm_results(reason="restart")
        if self.overview_capture and self.store.read_overview("before") is None:
            self.capture_overview("before")

        total = len(structures)
        for done, structure in enumerate(structures):
            if structure.status in ("printed", "failed"):
                continue
            if structure.status == "stopped":
                if not self.resume_stopped:
                    self.log.warning(f"Structure '{structure.name}' was stopped by the user and is skipped; "
                                     "restart with resume_stopped=True to continue it behind the stop (P2)")
                    continue
                self.log.warning(f"Resuming structure '{structure.name}', which was stopped by the user (P2)")
            config = configs[structure.name]
            events = record.progress.get(structure.name, [])
            skip = self._layers_to_skip_on_restart(events, structure.name)
            layer_files = sorted((Path(f) for f in config["layer_files"]
                                  if self._layer_id(f) not in skip), key=self._layer_id)
            started = bool(events) or structure.status in ("printing", "stopped")
            resume_from = self._restart_stops(structure.name, events, layer_files)
            self.log.info(f"Resuming structure '{structure.name}': {len(layer_files)} of {structure.n_layers} "
                          f"layers left")
            with self._structure_events(structure.name, done, total):
                self.print_structure(
                    layer_files,
                    x=config["center_x"],
                    y=config["center_y"],
                    name=structure.name,
                    power=config["power"],
                    dhm_image_count=config["number of dhm images"],
                    restart=started,
                    resume_from=resume_from,
                )
        if self.overview_capture:
            self.capture_overview("after")
        self.store.set_status(schema.STATUS_FINISHED)
        if self._publication_requested():
            self.transfer_dhm_raw_data()  # D7 publication: after the print, never during it (T105)
        self._save_exp_dict()
        self.log.info("Experiment summary:\n" + format_table(self._write_summary()))

    # ------------------------------------------------------------------ printing with recording (T94)
    def print_structure(self, pgm_files_list: list[Path], x: float, y: float, name: str, power: float,
                        dhm_image_count: int = 0, restart: bool = False,
                        resume_from: Optional[dict[int, int]] = None):
        with self._recording("structure", name):
            try:
                return self._print_structure(pgm_files_list, x, y, name, power, dhm_image_count=dhm_image_count,
                                             restart=restart, resume_from=resume_from)
            except AxisExerciseError as error:
                self._after_axis_exercise_stop(error)
                raise

    def _after_axis_exercise_stop(self, error: AxisExerciseError) -> None:
        """ Store everything after a stop in the axis exercise, as after a stopped layer (T231, T128).

        Runs after the loader has been cleaned up: health check with recovery, progress, parameters and
        summary. A failure here is logged; the stop in the exercise is the error that is reported.
        """

        steps = (("health check", lambda: self.check_controller(
                     f"after the axis exercise failed behind layer {error.layer_id} of {error.structure}",
                     recover=True, structure=error.structure)),
                 ("progress export", lambda: export_progress(self.store.read(include_captures=False), self.path)),
                 ("parameters", self._save_exp_dict),
                 ("summary", self._write_summary))
        for label, step in steps:
            try:
                step()
            except Exception as housekeeping_error:  # noqa: BLE001 - the stop in the exercise is the error
                self.log.error(f"After the axis exercise stop, {label} not possible: {housekeeping_error}")

    print_structure.__doc__ = _print_structure.__doc__

    def print_experiment(self):
        """ Print every built structure (with ``recording`` scope ``experiment``: one recording of all, T94). """

        with self._recording("experiment", "experiment"):
            return self._print_experiment()

    def restart_experiment(self):
        with self._recording("experiment", "experiment_restart"):
            return self._restart_experiment()

    restart_experiment.__doc__ = _restart_experiment.__doc__

    @contextlib.contextmanager
    def _recording(self, scope: str, name: str):
        """ Record the camera feed while the body runs, if ``recording`` asks for this scope (T94).

        The file is closed and the frame table stored also when the body raises (an aborted print); a
        recording that cannot be written is logged and never stops the print.
        """

        if self.recording is None or self.recording.scope != scope:
            yield None
            return
        from nanofactorysystem.camera.recording import Recorder, assign_layers, segments

        stem = f"{name}_s{self.store.session}"  # design §5: <structure or "experiment">_s<session>
        recorder = Recorder(self.camera, self.path / "recordings" / stem, self.recording, logger=self.log)
        try:
            recorder.start()
        except Exception as error:  # noqa: BLE001 - the print goes on without a recording
            self.log.error(f"Recording {stem} not started: {error}")
            yield None
            return
        aborted = False
        try:
            yield recorder
        except BaseException:
            aborted = True
            raise
        finally:
            try:
                result = recorder.stop(aborted=aborted)
                structures, layers = assign_layers(result.time_utc,
                                                   self.store.read(include_captures=False).progress)
                self.store.write_recording(stem, {
                    "file": self._relative(result.path), "container": result.container, "codec": result.codec,
                    "scope": scope, "structure": name if scope == "structure" else "", "frames": result.n_frames,
                    "dropped": result.dropped, "started": result.started, "ended": result.stopped,
                    "end_reason": result.end_reason, "fps_requested": result.fps_requested,
                    "fps_actual": result.fps_actual, "width": result.width, "height": result.height,
                    "exposure_us": result.exposure_us, "warnings": result.warnings,
                }, {"frame_index": result.frame_index, "monotonic_s": result.monotonic_s,
                    "time_utc": result.time_utc, "structure": structures, "layer_id": layers},
                    segments(structures, layers))
            except Exception as error:  # noqa: BLE001 - never hide the print's own outcome
                self.log.error(f"Recording {stem} could not be finished: {error}")

    def _restart_stops(self, name: str, events: list[dict], layer_files: list[Path]) -> dict[int, int]:
        """ Where each failed layer that the restart prints stands: layer id → 0-based layer line (T178).

        The furthest of: the stops stored with the failures, and every run of a program of the layer
        in the controller logs (sessions of the experiment file, ``resume/A3200*.log``).

        Raises
        ------
        ValueError
            If a failed layer is to be continued but no stop of it is known.
        """

        printed = {e["layer_id"] for e in events if e.get("status") == "ok"}
        to_print = {self._layer_id(f): Path(f) for f in layer_files}
        # T182: a layer with parts in the print journal was started, even if no failure was stored (a killed
        # process, a crash of the PC, Ctrl+C): it is continued like a failed layer, never printed from its start
        journal = journal_layer_parts(read_events(self.path), self.path, name)
        started = {lid for lid, runs in journal.items() if runs}
        failed = ({e["layer_id"] for e in events if e.get("status") != "ok"} | started) - printed
        failed &= to_print.keys()
        if not failed or not self.continue_failed_layers:
            return {}
        try:
            logs = controller_logs(self.path)
        except Exception as error:  # noqa: BLE001 - the stored stops may be enough
            self.log.warning(f"The controller logs cannot be read: {error}")
            logs = []
        sizes = sorted({MAX_PROGRAM_LINES, *([self.max_program_lines] if self.max_program_lines else [])})
        stops = {}
        for layer_id in sorted(failed):
            path = to_print[layer_id]
            found = [int(e["stop_line"]) - 1 for e in events if e.get("layer_id") == layer_id and "stop_line" in e]
            for size in sizes:
                found += [stop for *_, stop in layer_stops_from_logs(self.path, path, logs, max_lines=size)]
            found += self._journal_stops(name, layer_id, path, journal.get(layer_id, []))
            if not found:
                raise ValueError(
                    f"Layer {layer_id} of '{name}' failed, but where it stopped is neither in the experiment file nor "
                    f"in the controller logs. Continue it with  mains/resume_layer.py plan --part-line N --stem ... , "
                    f"or restart with --from-start to print it again from its start (double exposure).")
            stops[layer_id] = max(found)
            try:
                plan_from_stop(path.read_text().splitlines(), stops[layer_id])
            except LayerCompleteError:
                pass
            except ValueError as error:
                raise ValueError(f"Layer {layer_id} of '{name}' failed at layer line {stops[layer_id] + 1} and cannot "
                                 f"be continued behind it: {error}. Restart with --from-start to print it again from "
                                 f"its start (double exposure).") from error
            self.log.info(f"Layer {layer_id} of '{name}' stopped at layer line {stops[layer_id] + 1} (furthest of "
                          f"{len(found)} run(s)); the restart continues behind it (T178)")
        return stops

    def _journal_stops(self, name: str, layer_id: int, layer_path: Path, runs: list) -> list[int]:
        """ 0-based layer lines up to which the print journal says a layer was printed (T182).

        A part whose end is not known (a start without an end, or Ctrl+C) counts as printed up to its
        last line: the part may have run on after the process died. That may leave a gap, never a
        double exposure; the warning names the layer line.

        Raises
        ------
        ValueError
            If a part in the journal cannot be mapped to the layer (e.g. its file is gone).
        """

        stops = []
        for run in runs:
            line = run.line
            try:
                if line is None:
                    line = last_statement_line(run.part)
                stop = layer_stop_from_part(layer_path, run.part, line)
            except (OSError, ValueError) as error:
                raise ValueError(
                    f"Layer {layer_id} of '{name}': {run.part.name} ran ({run.status}), but it cannot be mapped to "
                    f"the layer ({error}). Continue the layer with  mains/resume_layer.py , or restart with "
                    f"--from-start to print it again from its start (double exposure).") from error
            if run.line is None:
                self.log.warning(
                    f"Layer {layer_id} of '{name}': {run.part.name} was started but where it stopped is not known "
                    f"({run.status}: the process was interrupted or died). It counts as printed up to its end "
                    f"(layer line {stop + 1}); lines of it that did not run stay unexposed (a gap), none is "
                    f"exposed twice (T182).")
            stops.append(stop)
        return stops

    def _layers_to_skip_on_restart(self, events: list[dict], name: str) -> set[int]:
        """ Layers :meth:`restart_experiment` does not print: printed ones, and failed ones behind a printed layer.

        A failed layer is printed again only if no layer after it in the
        print order (drop direction) was printed; otherwise it would be
        printed out of order and is left to :meth:`reprint_layers`.
        """

        order = self._layer_order()
        printed = {e["layer_id"] for e in events if e.get("status") == "ok"}
        failed = {e["layer_id"] for e in events if e.get("status") != "ok"} - printed
        last = max((layer * order for layer in printed), default=None)
        behind = {layer for layer in failed if last is not None and layer * order < last}
        if behind:
            self.log.warning(f"Structure '{name}': failed layers {sorted(behind)} lie before printed layers in the "
                             f"print order and are not printed by the restart; use reprint_layers() for them.")
        return printed | behind

    def reprint_layers(self, name: str, layer_ids: Optional[list[int]] = None) -> list[int]:
        """ Print layers of a stored structure again, by default every layer that was never printed (T125).

        Interim solution for layers that failed to load (programs longer
        than about 80 000 lines) when printing continued after them
        (``stop_on_failure=False``); :meth:`restart_experiment` does not print
        a failed layer that lies behind a printed one. The layers are printed in the
        order of the drop direction (DOWN: the highest layer first, as in the
        original print) from the layer programs stored in the experiment file.
        Programs longer than ``max_program_lines`` are split into parts, all
        of them before the first layer is printed; if one cannot be split,
        nothing is printed (:class:`ProgramSplitError`). No plane fit is done: the programs keep the absolute coordinates of
        the original session, so the sample must still be mounted as it was.
        Afterwards the structure is ``printed`` if every layer has been
        printed once, else ``failed``.

        Parameters
        ----------
        name : str
            Structure name.
        layer_ids : list of int, optional
            Layers to print; default: every layer without a successful print.

        Returns
        -------
        list of int
            The layers that were printed (or attempted), ascending.

        Raises
        ------
        ValueError
            If the structure is unknown, a layer does not exist or was
            already printed.
        ProgramSplitError
            If a layer program is too long and cannot be split.
        """

        record = self.store.read(include_captures=False)
        ids = select_layers(record, name, layer_ids)
        if not ids:
            self.log.info(f"Structure '{name}': every layer is printed, nothing to reprint")
            return []
        config = next(c for c in self._with_absolute_paths(structures_list(record)) if c["name"] == name)
        files = {self._layer_id(f): Path(f) for f in config["layer_files"]}
        self.log.info(f"Reprinting {len(ids)} layers of '{name}': {ids}")
        self.print_structure([files[i] for i in ids], x=config["center_x"], y=config["center_y"], name=name,
                             power=config["power"], dhm_image_count=config["number of dhm images"], restart=True)

        # The status covers every layer of the structure, not only the reprinted ones
        complete = not missing_layers(self.store.read(include_captures=False), name)
        self.store.set_structure_status(name, "printed" if complete else "failed")
        self.store.set_status(schema.STATUS_FINISHED)
        self._save_exp_dict()
        export_progress(self.store.read(include_captures=False), self.path)
        self.log.info("Experiment summary:\n" + format_table(self._write_summary()))
        return ids

    def _measure(self,
                coordinate: Coordinate,
                *,
                structure: str,
                phase: Literal["before", "layer", "after"] = "layer",
                layer_id: int = -1,
                dhm_image_count: int = 0,
                offsets_um: Optional[list[tuple[float, float]]] = None,
                run_id: str = "",
                progress: Optional[Callable[[CaptureProgress], None]] = None,
                ) -> list[tuple[Optional[Container], Optional[ImageContainer]]]:
        """ Take DHM and camera captures at one or more positions.

        Before every capture the galvo axes are set to A = B = 0 and the
        stages move to the capture position in X and Y; Z is not moved and
        stays where the last layer ended (maintainer decision, T58).

        Every capture is stored in the experiment file with a
        :class:`CaptureRecord` that holds the commanded and the actual stage
        position. The returned containers carry the same record as
        ``data/capture.json``; they are not written to files
        (``ExperimentStore.export_capture`` writes a ``.zdc`` on request).

        Parameters
        ----------
        coordinate : dict
            Absolute X and Y of the structure center in mm.
        structure : str
            Structure the captures belong to.
        phase : {"before", "layer", "after"}
            When the capture is taken.
        layer_id : int
            Layer after which the capture is taken; -1 for before/after.
        dhm_image_count : int
            Number of holograms per DHM capture.
        offsets_um : list of (float, float), optional
            Capture positions as (x, y) offsets in µm from ``coordinate``.
            Default: one capture at ``coordinate``.
        run_id : str, optional
            Measurement run (``take_dhm_measurements``, T249): stored in every
            capture with ``series_status = "running"``.
        progress : callable, optional
            ``progress(CaptureProgress)`` after every position (T255); its
            exceptions are logged and do not stop the captures. With more than
            one position every position also writes one log line with the
            elapsed and the estimated remaining time.

        Returns
        -------
        list of tuple
            ``(dhm_container, camera_container)`` per position;
            ``dhm_container`` is None without DHM, ``camera_container`` is
            None unless ``camera_capture`` is set.
        """

        offsets = [(0.0, 0.0)] if offsets_um is None else [(float(x), float(y)) for x, y in offsets_um]
        self._ensure_structure(structure, [], 1000 * coordinate["X"], 1000 * coordinate["Y"], 0.0, dhm_image_count)

        # DHM of this capture: recipe "off" never touches the DHM; the service flow first stores finished
        # results and reconnects after a lost service (layer boundary, SI1)
        dhm = self.system.dhm_measurement
        recipe = None if self.dhm_recipes is None else self.dhm_recipes.resolve(structure, phase)
        if recipe is not None and recipe.mode == "off":
            dhm = None
        elif recipe is not None and recipe.n_frames is not None:
            dhm_image_count = int(recipe.n_frames)
        flow = None
        if dhm is not None and dhm.mode != "legacy_raw":
            recipe = recipe or DhmRecipe(mode=dhm.mode)
            flow = self._service_flow(dhm)
            flow.collect(wait=False)
            if not flow.ready(recipe.unavailable, structure):
                # recorded for the coverage in the summary (T209)
                self.store.record_dhm_skip(
                    structure=structure, phase=phase, layer_id=int(layer_id),
                    captures=0 if recipe.group else len(offsets),
                    groups=(1 if recipe.group else 0) + self._background_groups(structure, phase, recipe),
                    reason=flow.lost_reason or "DHM service unreachable")
                dhm = flow = None
        if flow is not None:
            move, group_record = self._group_helpers(structure, phase, layer_id, dhm_image_count)
            center = (1000 * coordinate["X"], 1000 * coordinate["Y"])
            if phase == "before" and (recipe.background or {}).get("policy") == "per_structure":
                self._dhm_background(flow, structure, center, dhm_image_count, recipe, move)
            if recipe.group:
                z_um = self.system.current_pos().get("Z")
                flow.group(structure=structure, phase=phase, layer_id=int(layer_id), center_um=center,
                           z_um=float("nan") if z_um is None else float(z_um), n_frames=dhm_image_count,
                           recipe=recipe, move=move, record=group_record)
                dhm = flow = None  # the positions of the offsets below get camera captures only

        results = []
        started = time.time()
        for index, (dx, dy) in enumerate(offsets):
            target = dict(coordinate)
            target["X"] += dx / 1000
            target["Y"] += dy / 1000
            # Z is not commanded (it stays where the last layer ended); the galvo axes are set to 0
            commanded = tuple(1000 * target[axis] if axis in target else None for axis in "XYZ") + (0.0, 0.0)

            # Reset the galvo, move to the given absolute coordinate and read back where the axes are
            self.a3200.api.LINEAR(A=0.0, B=0.0, F=20)
            self.a3200.api.LINEAR(**target, F=20)
            actual = self.system.current_pos()

            def record(kind, image_count):
                return CaptureRecord(
                    kind=kind, structure=structure, phase=phase, layer_id=int(layer_id),
                    image_index=index, image_count=int(image_count), offset_um=(dx, dy),
                    commanded_um=commanded, actual_um=actual, run_id=run_id,
                    series_status="running" if run_id else "")

            # Take DHM image
            if flow is not None:
                capture = record("dhm", dhm_image_count)
                capture_id = flow.capture(capture, dhm_image_count, recipe)
                dhm_container = None if capture_id is None else {"capture_id": capture_id,
                                                                 "data/capture.json": capture.to_dict()}
            elif dhm is not None:
                capture = record("dhm", dhm_image_count)
                job = dhm.measure({"position": actual}, {"n_frames": dhm_image_count, "optimize_exposure": False})
                dhm_container = dhm.result(job)
                capture.actual_end_um = self.system.current_pos()  # T243: drift during the series
                holograms, times = self._holograms(dhm_container)
                self.store.add_capture(capture, holograms, device=dhm_container["data/hologram.json"],
                                       capture_times_s=times)
                dhm_container["data/capture.json"] = capture.to_dict()
                self.log.info(f"DHM image: capture {capture.capture_id} of {structure} ({phase} {layer_id})")
            else:
                self.log.info(f"DHM images was not captured!")
                dhm_container = None

            # Take camera image (only on request, camera_capture)
            if self.camera_capture:
                capture = record("camera", 1)
                camera_container = self.system.camera_service.container(loc=actual, requested_by="measure")
                self.store.add_capture(capture, camera_container["meas/image.png"],
                                       device=camera_container["data/camera.json"])
                camera_container["data/capture.json"] = capture.to_dict()
                self.log.info(f"Camera image: capture {capture.capture_id} of {structure} ({phase} {layer_id})")
            else:
                camera_container = None

            results.append((dhm_container, camera_container))
            self._report_capture_progress(progress, structure, phase, index + 1, len(offsets),
                                          dhm_image_count if dhm_container is not None else 0, started)

        return results

    def _report_capture_progress(self, progress, structure: str, phase: str, done: int, total: int,
                                 frames: int, started: float) -> None:
        """ One log line per position of a multi-position capture and the progress callback (T255). """

        elapsed = time.time() - started
        info = CaptureProgress(structure=structure, phase=phase, done=done, total=total, frames=int(frames),
                               elapsed_s=round(elapsed, 1),
                               remaining_s=round(elapsed / done * (total - done), 1))
        if total > 1:
            self.log.info(info.text())
        if progress is not None:
            try:
                progress(info)
            except Exception as error:  # noqa: BLE001 - a display must not stop the captures
                self.log.error(f"Capture progress display failed: {error}")

    def measure(self, coordinate: Coordinate, *, structure: str,
                phase: Literal["before", "layer", "after"] = "layer", layer_id: int = -1,
                dhm_image_count: int = 0, offsets_um: Optional[list[tuple[float, float]]] = None,
                run_id: str = "", progress: Optional[Callable[["CaptureProgress"], None]] = None):
        self.events.emit("capture_started", structure=structure, layer_id=layer_id, data={"phase": phase})
        results = self._measure(coordinate, structure=structure, phase=phase, layer_id=layer_id,
                                dhm_image_count=dhm_image_count, offsets_um=offsets_um, run_id=run_id,
                                progress=progress)
        self.events.emit("capture_finished", structure=structure, layer_id=layer_id,
                         data={"phase": phase, "n": len(results)})
        self._checkpoint("capture", structure=structure, layer_id=layer_id)  # T97
        return results

    measure.__doc__ = _measure.__doc__

    # ------------------------------------------------------------------ run control (T97)
    def _checkpoint(self, where: str, *, structure: Optional[str] = None, layer_id: Optional[int] = None) -> None:
        """ Checkpoint of the run control: an abort applies here, a pause waits here (T97).

        While paused, finished DHM results are still stored and acknowledged.
        """

        self.control.checkpoint(where, structure=structure, layer_id=layer_id,
                                while_paused=self._drain_while_paused)

    def _drain_while_paused(self) -> None:
        try:
            self._collect_dhm_results(wait=False)
        except Exception as error:  # noqa: BLE001 - a pause must not end because of a lost result
            self.log.warning(f"DHM results not collected during the pause: {error}")

    @contextlib.contextmanager
    def step(self, name: str):
        """ Checkpoint before a step of the run and ``step_started`` / ``step_finished`` events (T97). """

        self._checkpoint("step")
        self.events.emit("step_started", data={"step": name})
        ok = False
        try:
            yield
            ok = True
        finally:
            self.events.emit("step_finished", data={"step": name, "ok": ok})

    @contextlib.contextmanager
    def _structure_events(self, name: str, done: int, total: int):
        """ Checkpoint before a structure and ``structure_started`` / ``structure_finished`` events. """

        from nanofactorysystem.run_control import RunStopped

        self._checkpoint("structure", structure=name)
        self.events.emit("structure_started", structure=name, done=done, total=total)
        status = "printed"
        try:
            yield
        except RunStopped:
            status = "stopped"
            # P2: a layer stopped mid-program is never reprinted automatically; the structure counts as stopped
            try:
                self.store.set_structure_status(name, "stopped")
            except Exception as error:  # noqa: BLE001 - the stop must not be hidden by a storage problem
                self.log.error(f"Status 'stopped' of {name} not stored: {error}")
            raise
        except KeyboardInterrupt:
            status = "aborted"
            raise
        except BaseException:
            status = "failed"
            raise
        finally:
            self.events.emit("structure_finished", structure=name, done=done + 1, total=total,
                             data={"status": status})

    def recover_dhm_results(self, reason: str = "restart"):
        """ Store and acknowledge DHM results an earlier run did not acknowledge (T106, SI4).

        Runs once per session, on :meth:`restart_experiment` or on the first
        connection to the DHM service; does nothing in the legacy mode.

        Returns
        -------
        RecoveryReport or None
            None if the DHM service is not used or the recovery already ran.
        """

        dhm = self.system.dhm_measurement
        if dhm is None or dhm.mode == "legacy_raw" or self._dhm_recovered:
            return None
        self._dhm_recovered = True
        if dhm.context_id is None:
            dhm.open_experiment(self.qr_text, self.experiment_label)
        return recover_dhm_orphans(self.store, dhm, self.qr_text, reason=reason, logger=self.log)

    def _service_flow(self, dhm) -> DhmServiceFlow:
        """ The DHM service flow of this run (T86), created on first use. """

        if self._dhm_flow is None or self._dhm_flow.dhm is not dhm:
            self._dhm_flow = DhmServiceFlow(
                self.store, dhm, experiment_uuid=self.qr_text, experiment_label=self.experiment_label,
                physics=lambda: capture_physics(self.store.read_materials(), dhm.config.get("wavelengthNm")),
                on_open=lambda: self.recover_dhm_results(reason=self._dhm_recovery_reason), logger=self.log,
                configurations=self.dhm_configurations, objective=self.objective,
                position=self.system.current_pos)
        return self._dhm_flow

    def _publication_requested(self) -> bool:
        """ True if a DHM recipe of the planned structures asks for publication (D7, T105). """

        dhm = self.system.dhm_measurement
        if dhm is None or dhm.mode == "legacy_raw" or self.dhm_recipes is None:
            return False
        names = [None] + [c["name"] for c in (self.structure_configs or [])]
        recipes = (self.dhm_recipes.resolve(name, phase) for name in names for phase in ("before", "layer", "after"))
        return any(recipe.mode != "off" and recipe.publication for recipe in recipes)

    def _relative(self, path: Path) -> str:
        """ ``path`` relative to the experiment folder when it lies inside, else absolute. """

        path = Path(path).resolve()
        try:
            return path.relative_to(self.path.resolve()).as_posix()
        except ValueError:
            return str(path)

    def transfer_dhm_raw_data(self, target=None, include_tiles: Optional[bool] = None) -> dict:
        """ Copy all raw data of this experiment from the DHM-PC after the print (D7 publication, T105).

        Waits for the open DHM results, closes the experiment's service context (the service refuses the
        transfer while it is open, so it never runs during a print) and downloads the files with
        :meth:`ServiceDhmAdapter.download_experiment` (resumable, SHA-256 checked, waits while the service
        measures). The state and the result go into ``/dhm_transfer/<id>`` of the experiment file; a failure is
        logged and stored, never raised (the print itself succeeded). Call it again to resume a broken transfer.

        Parameters
        ----------
        target : str or Path, optional
            Folder of the raw data; default ``dhm_service.publicationTarget``, else ``<experiment>/dhm_raw``.
        include_tiles : bool, optional
            Also copy the tile products; default ``dhm_service.publicationTiles``.

        Returns
        -------
        dict
            The stored record (``status`` ``done`` or ``failed``).

        Raises
        ------
        ValueError
            The experiment does not use the DHM service.
        """

        dhm = self.system.dhm_measurement
        if dhm is None or dhm.mode == "legacy_raw":
            raise ValueError("the raw-data transfer needs the DHM service mode (dhm_service.usage)")
        self._collect_dhm_results(wait=True)
        target = Path(target or dhm.config.get("publicationTarget") or self.path / "dhm_raw")
        include = bool(dhm.config.get("publicationTiles") if include_tiles is None else include_tiles)
        transfer_id = "transfer_" + datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        record = {"status": "running", "target": self._relative(target), "include_tiles": include,
                  "started": utc_timestamp(), "finished": None, "error": None}
        self.store.write_dhm_transfer(transfer_id, record)
        self.log.info(f"Raw-data transfer (publication) to {target} started")

        def progress(state: dict) -> None:
            if state.get("done_bytes") == state.get("file_bytes"):
                self.log.info(f"Raw-data transfer: {state['path']} complete")

        try:
            target.mkdir(parents=True, exist_ok=True)
            dhm.close_experiment()
            result = dhm.download_experiment(target, include_tiles=include, progress=progress)
        except Exception as error:  # noqa: BLE001 - the print succeeded; the transfer can be repeated
            record.update(status="failed", finished=utc_timestamp(), error=f"{type(error).__name__}: {error}")
            self.store.write_dhm_transfer(transfer_id, record)
            self.log.error(f"Raw-data transfer failed (repeat with transfer_dhm_raw_data()): {error}")
            return record
        files = [{**f, "local_path": self._relative(target / f["path"])} for f in result.get("files", [])]
        record.update(status="done", finished=utc_timestamp(), service_transfer_id=result.get("transfer_id", ""),
                      n_files=len(files), bytes=int(sum(int(f.get("bytes", 0)) for f in files)),
                      downloaded=list(result.get("downloaded", [])), skipped=list(result.get("skipped", [])),
                      files=files)
        self.store.write_dhm_transfer(transfer_id, record)
        self.log.info(f"Raw-data transfer done: {len(files)} files, {record['bytes']} bytes, "
                      f"{len(record['skipped'])} already present")
        return record

    def _collect_dhm_results(self, wait: bool, closing: bool = False) -> None:
        """ Store and acknowledge the finished DHM service results (T86).

        ``wait`` waits for every open job (end of a structure, end of the
        run). On ``closing`` an error is only logged: what is not stored
        stays on the DHM-PC and is recovered by the next run (T106).
        """

        if self._dhm_flow is None or not self._dhm_flow.pending:
            return
        try:
            self._dhm_flow.collect(wait=wait)
        except Exception as error:  # noqa: BLE001
            if not closing:
                raise
            self.log.error(f"DHM results not collected at the end of the run: {error}")

    def _group_helpers(self, structure: str, phase: str, layer_id: int, n_frames: int):
        """ ``move(x_um, y_um)`` and ``record(...)`` for the positions of a DHM group (T86).

        Every position is moved to like a single capture (galvo at 0, Z not
        moved, T58) and recorded with its commanded and actual position.
        """

        def move(x_um: float, y_um: float) -> dict:
            self.a3200.api.LINEAR(A=0.0, B=0.0, F=20)
            self.a3200.api.LINEAR(X=x_um / 1000, Y=y_um / 1000, F=20)
            return self.system.current_pos()

        def record(tile_index: int, offset_um, commanded_um, actual_um) -> CaptureRecord:
            return CaptureRecord(
                kind="dhm", structure=structure, phase=phase, layer_id=int(layer_id), image_index=int(tile_index),
                image_count=int(n_frames), offset_um=tuple(offset_um), commanded_um=tuple(commanded_um),
                actual_um=actual_um)

        return move, record

    def _dhm_background(self, flow: DhmServiceFlow, structure: str, center_um: tuple[float, float],
                        n_frames: int, recipe: DhmRecipe, move) -> None:
        """ Background per structure before it is printed (SI3, T86).

        A structure whose layer captures are groups gets a background group at
        the raster positions of the object tiles; otherwise one background at
        the structure center.
        """

        layer_recipe = recipe if self.dhm_recipes is None else self.dhm_recipes.resolve(structure, "layer")
        if layer_recipe.group and layer_recipe.mode != "off":
            z_um = self.system.current_pos().get("Z")
            _, record = self._group_helpers(structure, "before", -1, n_frames)
            flow.background_group(structure=structure, center_um=center_um,
                                  z_um=float("nan") if z_um is None else float(z_um), n_frames=n_frames,
                                  layer_recipe=layer_recipe, move=move, record=record)
        else:
            flow.background(structure=structure, position_um=move(*center_um), n_frames=n_frames)

    def _background_groups(self, structure: str, phase: str, recipe: DhmRecipe) -> int:
        """ 1 if :meth:`_dhm_background` would take a background group for this capture, else 0 (T209). """

        if phase != "before" or (recipe.background or {}).get("policy") != "per_structure":
            return 0
        layer_recipe = recipe if self.dhm_recipes is None else self.dhm_recipes.resolve(structure, "layer")
        return int(bool(layer_recipe.group) and layer_recipe.mode != "off")

    def _dhm_used(self) -> bool:
        """ True if any capture of the planned structures uses the DHM (a recipe other than ``off``). """

        if self.system.dhm_measurement is None:
            return False
        if self.dhm_recipes is None:
            return True
        names = [None] + [c["name"] for c in (self.structure_configs or [])]
        return any(self.dhm_recipes.resolve(name, phase).mode != "off" for name in names
                   for phase in ("before", "layer", "after"))

    def _check_dhm_before_print(self) -> None:
        """ Refuse to print if the DHM service is used but unreachable (SI1: always abort before the print). """

        dhm = self.system.dhm_measurement
        if dhm is None or dhm.mode == "legacy_raw" or not self._dhm_used():
            return
        self._service_flow(dhm).ready("abort")

    @staticmethod
    def _holograms(container) -> tuple[np.ndarray, list[float]]:
        """ Return the holograms (n×H×W) and capture durations of a DHM container. """

        n = 1 + sum(1 for key in container.keys() if key.startswith("meas/image_") and key.endswith(".png"))
        images = [container["meas/image.png"]] + [container[f"meas/image_{i}.png"] for i in range(1, n)]
        if "meas/image_capture_times.json" in container.keys():
            times = container["meas/image_capture_times.json"]
            durations = [times[f"Image_{i}_capture_time"] for i in range(n)]
        else:
            durations = [container["meas/image_capture_time.json"]]
        return np.stack(images), [float(t) for t in durations]


    # def measurement_factory(self,
    #         #system: System,
    #         coordinate: Coordinate,
    #         name: str,
    #         #*,
    #         #save_folder: Path
    # ) -> Callable[[int], None]:
    #     """
    #     Coordinate in mm in absolute coordinates
    #     """
    #
    #     def do_measurement(layer_id: int):
    #         # Move to given absolute coordinate
    #         self.a3200.api.LINEAR(**coordinate, F=20)
    #
    #         # Take DHM image
    #         dhm_container = self.system.dhm.container(opt=True)
    #         fn = self.path / "dhm" / f"hologram_{name}.{layer_id}.zdc"
    #         dhm_container.write(fn)
    #         self.log.info(f"Hologram image: '{fn}'")
    #
    #         # Take camera image
    #         camera_container = self.system.getimage()
    #         fn = self.path / "camera" / f"camera_{name}.{layer_id}.zdc"
    #         camera_container.write(fn)
    #         self.log.info(f"Camera image: '{fn}'")
    #
    #         return None
    #
    #     return do_measurement
