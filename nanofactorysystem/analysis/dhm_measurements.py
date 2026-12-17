"""DHM captures of one printed structure of a stored experiment (T239).

:func:`take_dhm_measurements` (alias :func:`take_DHM_measurements`, the name the maintainer asked for) loads an
experiment, finds a structure by name, works out where the structure is now and takes its DHM captures
with a capture strategy. :func:`plan_dhm_measurements` does everything except moving and capturing, so a
plan can be checked (and drawn with :func:`plot_capture_plan`) from the experiment file alone.

Measurement modes (:func:`measurement_modes`, extended with :func:`register_measurement_mode`)

=====================  ==================================================================================
``after_print``        Right after printing, same mount: the stored stage coordinates are used directly
                       (the sample has not moved). Surround = liquid resin, structure ``cured_in_resin``.
``after_development``  The developed sample was remounted: a :class:`SampleRegistration` (stored stage
                       frame → current stage frame, from an operator shift or from measured corner
                       markers) is required; without one the call is refused (no silent default).
                       Surround = air, structure ``cured_developed``.
=====================  ==================================================================================

Capture strategies (:func:`capture_strategies`, extended with :func:`register_capture_strategy`)

=================  ======================================================================================
``ring_first``     Default of every mode. Decisions SA6 and M3 of the master plan, implemented by
                   :func:`nanofactorysystem.measurement.plan.plan_group`: small structures get at least
                   ``min_positions`` (9) positions on square rings with a step of 10 % of the DHM field of
                   view; large structures get a ring of tiles centred on the bounding box (≈ 50 %
                   substrate each, the absolute anchors), then the inner tiles with an overlap of at least
                   ``2 × border band + 10 µm``, then shifted lattices until every point is seen by
                   ``min_coverage`` (4) tiles; a seeded jitter (±1 µm 63x, ±3 µm 20x) avoids a rigid pattern.
``ring_grid``      Fixed raster with the anchor ring first (T248), implemented by
                   :func:`nanofactorysystem.measurement.plan.plan_grid`: lattice points on the bounding box
                   (ring), then the inner points, pitch at most ``step_um`` (option, default 50 µm), no
                   extra coverage lattices; for a 2050 µm structure 1764 instead of ≈ 4800 positions.
                   Default of the lab script ``mains/dhm_measurements.py``.
``single_shot``    One position at the structure centre (reference for the strategy study).
=================  ======================================================================================

Options of a strategy (``ring_grid``: ``step_um``) are passed with ``strategy_options``.

Positions are planned in the **stored** stage frame of the experiment and then mapped into the current
frame with the registration (identity for ``after_print``). Z is never moved (as in
:meth:`Experiment.measure`); after remounting the operator sets the focus before the call.

Captures go through :meth:`Experiment.measure` (legacy DHM path or the DHM service without ``group``)
with phase ``"after"``; every call is a measurement run (``run_id``) with a start and an end line in
``dhm_measurements.jsonl`` in the experiment folder (mode, strategy, plan, registration, capture ids,
status), the source of the later strategy comparison. The capture records keep their commanded and actual
stage positions as usual, plus ``run_id`` and ``series_status`` (T249): an interrupted run is kept and marked
``aborted`` (or stays ``running`` if the process died), and a later complete run of the same structure and
mode marks it ``superseded``.
"""

from __future__ import annotations

import copy
import json
import inspect
import logging
import math
import secrets
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Callable, Mapping, Optional, Sequence, Union

import numpy as np

from ..measurement.plan import PlanSettings, default_jitter_um, plan_grid, plan_group, positions_xy

__all__ = [
    "DHM_MEASUREMENT_LOG", "CapturePlan", "DhmMeasurementResult", "MeasurementMode", "SampleRegistration",
    "capture_strategies", "enable_dhm", "measurement_modes", "open_for_measurement", "plan_dhm_measurements",
    "plot_capture_plan", "read_dhm_measurement_log", "register_capture_strategy", "register_measurement_mode",
    "take_DHM_measurements", "take_dhm_measurements",
]

log = logging.getLogger(__name__)

#: File in the experiment folder with one JSON line per call of :func:`take_dhm_measurements`.
DHM_MEASUREMENT_LOG = "dhm_measurements.jsonl"

#: Default largest RMS residual of a marker registration in µm (start value, to be confirmed in the lab).
DEFAULT_MAX_REGISTRATION_RMS_UM = 3.0


# ====================================================================== registration
@dataclass(frozen=True)
class SampleRegistration:
    """ Rigid transform from the stored stage frame of an experiment to the current stage frame.

    ``now = R(rotation_deg) · stored + translation_um`` (x, y in µm). The identity is the registration of
    ``after_print`` (the sample has not moved).

    Parameters
    ----------
    rotation_deg : float
        Rotation, counter-clockwise in the (x, y) stage plane.
    translation_um : (float, float)
    source : str
        ``"identity"``, ``"shift"`` or ``"markers"``.
    rms_um : float, optional
        RMS residual of a marker fit.
    markers : dict
        Per marker ``{"stored_um", "now_um", "residual_um"}`` of a marker fit.
    """

    rotation_deg: float = 0.0
    translation_um: tuple[float, float] = (0.0, 0.0)
    source: str = "identity"
    rms_um: Optional[float] = None
    markers: dict = field(default_factory=dict)

    @classmethod
    def identity(cls) -> "SampleRegistration":
        """ No movement (``after_print``). """

        return cls()

    @classmethod
    def from_shift(cls, dx_um: float, dy_um: float) -> "SampleRegistration":
        """ Pure translation given by the operator: marker position now minus marker position in the file. """

        return cls(0.0, (float(dx_um), float(dy_um)), "shift")

    @classmethod
    def from_markers(cls, stored_um: Mapping[str, Sequence[float]], now_um: Mapping[str, Sequence[float]], *,
                     rotation: bool = True,
                     max_rms_um: Optional[float] = DEFAULT_MAX_REGISTRATION_RMS_UM) -> "SampleRegistration":
        """ Least-squares rigid fit from markers seen in both frames.

        Parameters
        ----------
        stored_um, now_um : mapping name → (x, y)
            Marker positions in the stored and in the current stage frame; only common names are used.
        rotation : bool
            Fit a rotation (needs ≥ 2 markers); False or a single marker fits a translation only.
        max_rms_um : float, optional
            Refuse a fit whose RMS residual is larger; None accepts every fit.

        Raises
        ------
        ValueError
            No common marker, or the residual is above ``max_rms_um``.
        """

        names = [name for name in stored_um if name in now_um]
        if not names:
            raise ValueError(f"no common marker: stored {sorted(stored_um)}, measured {sorted(now_um)}")
        p = np.asarray([stored_um[name][:2] for name in names], dtype=float)
        q = np.asarray([now_um[name][:2] for name in names], dtype=float)
        pc, qc = p.mean(axis=0), q.mean(axis=0)
        theta = 0.0
        if rotation and len(names) >= 2:
            h = (p - pc).T @ (q - qc)
            theta = math.atan2(h[0, 1] - h[1, 0], h[0, 0] + h[1, 1])
        r = _rotation(theta)
        t = qc - r @ pc
        residuals = q - (p @ r.T + t)
        rms = float(np.sqrt(np.mean(np.sum(residuals ** 2, axis=1))))
        markers = {name: {"stored_um": [float(v) for v in p[i]], "now_um": [float(v) for v in q[i]],
                          "residual_um": [float(v) for v in residuals[i]]} for i, name in enumerate(names)}
        if max_rms_um is not None and rms > max_rms_um:
            raise ValueError(f"marker registration residual {rms:.2f} µm exceeds {max_rms_um:g} µm: check the "
                             f"marker positions {markers}")
        return cls(math.degrees(theta), (float(t[0]), float(t[1])), "markers", rms, markers)

    @classmethod
    def from_experiment_markers(cls, record, now_um: Mapping[str, Sequence[float]], **kwargs) -> "SampleRegistration":
        """ :meth:`from_markers` with the stored corner markers of an experiment.

        Parameters
        ----------
        record : ExperimentRecord
        now_um : mapping
            Current marker positions by corner position (``"TL"``, ``"TR"``, ``"BR"``, ``"BL"``), by the
            corner's structure name, or ``"QR"`` for the QR code.
        """

        layout = getattr(record, "layout", None)
        if layout is None:
            raise ValueError("the experiment file has no layout: no stored marker positions")
        stored = {}
        for corner in layout.corners:
            position = tuple(float(v) for v in corner.center_um[:2])
            stored[corner.position] = position
            stored[corner.name] = position
        if layout.qrcode_um is not None:
            stored["QR"] = tuple(float(v) for v in layout.qrcode_um[:2])
        unknown = sorted(set(now_um) - set(stored))
        if unknown:
            raise ValueError(f"unknown markers {unknown}; stored markers: {sorted(stored)}")
        return cls.from_markers({k: stored[k] for k in now_um}, now_um, **kwargs)

    @property
    def is_identity(self) -> bool:
        """ True if nothing moves. """

        return self.rotation_deg == 0.0 and tuple(self.translation_um) == (0.0, 0.0)

    def apply(self, points_um) -> np.ndarray:
        """ Map ``(n, 2)`` (or one ``(2,)``) stored stage positions into the current frame. """

        points = np.asarray(points_um, dtype=float)
        r = _rotation(math.radians(self.rotation_deg))
        return points @ r.T + np.asarray(self.translation_um, dtype=float)

    def to_dict(self) -> dict:
        """ JSON-serialisable form. """

        return {"rotation_deg": float(self.rotation_deg), "translation_um": [float(v) for v in self.translation_um],
                "source": self.source, "rms_um": self.rms_um, "markers": self.markers}


def _rotation(theta_rad: float) -> np.ndarray:
    c, s = math.cos(theta_rad), math.sin(theta_rad)
    return np.array([[c, -s], [s, c]])


# ====================================================================== modes and strategies
@dataclass(frozen=True)
class MeasurementMode:
    """ When and on which mount a structure is measured.

    Parameters
    ----------
    name : str
    description : str
    needs_registration : bool
        True if the sample was moved since printing (a :class:`SampleRegistration` is required).
    surround : str
        Medium around the structure (``"resin"`` or ``"air"``), recorded for the reconstruction (G4).
    material_state : str
        State of the structure material (``cured_in_resin``, ``cured_developed``, G7).
    strategy : str
        Default capture strategy of the mode.
    phase : str
        ``CaptureRecord.phase`` of the captures (the stored phases are ``before`` / ``layer`` / ``after``).
    """

    name: str
    description: str
    needs_registration: bool
    surround: str
    material_state: str
    strategy: str = "ring_first"
    phase: str = "after"


_MODES: dict[str, MeasurementMode] = {}

#: ``strategy(footprint, *, fov_um, z_um, structure_id, material, settings, seed, n_frames) -> GroupSpec``
CaptureStrategy = Callable[..., dict]
_STRATEGIES: dict[str, CaptureStrategy] = {}


def register_measurement_mode(mode: MeasurementMode, *, replace_existing: bool = False) -> MeasurementMode:
    """ Add a measurement mode (special modes); a known name is refused unless ``replace_existing``. """

    if mode.name in _MODES and not replace_existing:
        raise ValueError(f"measurement mode {mode.name!r} exists")
    _MODES[mode.name] = mode
    return mode


def measurement_modes() -> dict[str, MeasurementMode]:
    """ The registered measurement modes by name. """

    return dict(_MODES)


def register_capture_strategy(name: str, *, replace_existing: bool = False):
    """ Decorator that registers a capture strategy under ``name``.

    A strategy is called as ``strategy(footprint, fov_um=, z_um=, structure_id=, material=, settings=,
    seed=, n_frames=, **options)`` (footprint: polygons of ``[y, x]`` vertices in stage µm; ``options`` are the
    ``strategy_options`` of :func:`plan_dhm_measurements`) and returns a ``GroupSpec`` 1.0 message whose
    positions are in the same frame as the footprint.
    """

    def decorator(function: CaptureStrategy) -> CaptureStrategy:
        if name in _STRATEGIES and not replace_existing:
            raise ValueError(f"capture strategy {name!r} exists")
        _STRATEGIES[name] = function
        return function

    return decorator


def capture_strategies() -> dict[str, CaptureStrategy]:
    """ The registered capture strategies by name. """

    return dict(_STRATEGIES)


@register_capture_strategy("ring_first")
def _ring_first(footprint, *, fov_um, z_um, structure_id, material, settings, seed, n_frames) -> dict:
    """ SA6 / M3: rings (small) or anchor ring + inner tiles + coverage lattices (large), seeded jitter. """

    return plan_group(footprint, fov_um=fov_um, z_um=z_um, structure_id=structure_id, layer_index=None,
                      material=material, settings=settings, seed=seed, n_frames=n_frames)


@register_capture_strategy("ring_grid")
def _ring_grid(footprint, *, fov_um, z_um, structure_id, material, settings, seed, n_frames,
               step_um: float = 50.0) -> dict:
    """ T248: fixed raster with pitch ≤ ``step_um`` (default 50 µm), anchor ring first, no extra lattices. """

    return plan_grid(footprint, fov_um=fov_um, step_um=float(step_um), z_um=z_um, structure_id=structure_id,
                     layer_index=None, material=material, settings=settings, seed=seed, n_frames=n_frames)


@register_capture_strategy("single_shot")
def _single_shot(footprint, *, fov_um, z_um, structure_id, material, settings, seed, n_frames) -> dict:
    """ One position at the centre of the footprint. """

    return plan_group(footprint, fov_um=fov_um, z_um=z_um, structure_id=structure_id, layer_index=None,
                      material=material, settings=settings, seed=seed, n_frames=n_frames, single_shot=True)


register_measurement_mode(MeasurementMode(
    "after_print", "right after printing on the same mount; stored stage coordinates", needs_registration=False,
    surround="resin", material_state="cured_in_resin"))
register_measurement_mode(MeasurementMode(
    "after_development", "developed sample remounted; positions through a SampleRegistration",
    needs_registration=True, surround="air", material_state="cured_developed"))


# ====================================================================== plan
@dataclass
class CapturePlan:
    """ Capture positions of one structure in one mode (result of :func:`plan_dhm_measurements`).

    Attributes
    ----------
    experiment_path : str
    structure : str
    mode : str
    strategy : str
    objective : str
    fov_um, border_band_um : float
        DHM field of view and the tile border the stitching does not use.
    center_stored_um, center_now_um : (float, float)
        Structure centre in the stored and in the current stage frame.
    footprint_um : list of polygons
        ``[y, x]`` vertices in the stored frame.
    footprint_source : str
        ``"size_um"`` (given) or ``"grid_cell"`` (the experiment's cell, conservative).
    group : dict
        ``GroupSpec`` of the strategy in the stored frame (roles, jitter seed, plan settings).
    positions_now_um : list of (float, float)
        Capture positions in the current frame, in capture order.
    n_frames : int
        Holograms per position.
    seed : int or None
    registration : SampleRegistration
    """

    experiment_path: str
    structure: str
    mode: str
    strategy: str
    objective: str
    fov_um: float
    border_band_um: float
    center_stored_um: tuple[float, float]
    center_now_um: tuple[float, float]
    footprint_um: list
    footprint_source: str
    group: dict
    positions_now_um: list[tuple[float, float]]
    n_frames: int
    seed: Optional[int]
    registration: SampleRegistration

    @property
    def roles(self) -> list[str]:
        """ Role of every position (``ring``, ``inner``, ``extra``, ``center``, ``single``). """

        return [p["role"] for p in self.group["positions"]]

    @property
    def offsets_um(self) -> list[tuple[float, float]]:
        """ Positions relative to the current structure centre (argument of :meth:`Experiment.measure`). """

        cx, cy = self.center_now_um
        return [(round(x - cx, 4), round(y - cy, 4)) for x, y in self.positions_now_um]

    def to_dict(self) -> dict:
        """ JSON-serialisable form (the plan part of a log line). """

        values = {k: v for k, v in asdict(self).items() if k != "registration"}
        values["registration"] = self.registration.to_dict()
        values["roles"] = self.roles
        values["offsets_um"] = [list(o) for o in self.offsets_um]
        return values


def _record_and_folder(source):
    """ ``(ExperimentRecord, folder)`` of an Experiment, ExperimentStore, record or folder. """

    from ..storage import ExperimentStore

    if hasattr(source, "store") and hasattr(source, "path"):              # Experiment
        return source.store.read(include_captures=False), Path(source.path)
    if isinstance(source, ExperimentStore):
        return source.read(include_captures=False), Path(source.folder)
    if isinstance(source, (str, Path)):
        store = ExperimentStore.open(Path(source))
        return store.read(include_captures=False), Path(source)
    return source, Path(getattr(source, "path", "") or ".")              # ExperimentRecord


def _rectangle(center, width, height) -> list:
    x, y = center
    return [[[y - height / 2, x - width / 2], [y + height / 2, x - width / 2],
             [y + height / 2, x + width / 2], [y - height / 2, x + width / 2]]]


def plan_dhm_measurements(source, structure: str, mode: str = "after_print", *, strategy: Optional[str] = None,
                          registration: Optional[SampleRegistration] = None,
                          size_um: Union[None, float, Sequence[float]] = None, fov_um: Optional[float] = None,
                          settings: Optional[PlanSettings] = None, seed: Optional[int] = None,
                          n_frames: Optional[int] = None, z_um: Optional[float] = None,
                          strategy_options: Optional[dict] = None) -> CapturePlan:
    """ Plan the DHM capture positions of one structure (nothing moves).

    Parameters
    ----------
    source : Experiment, ExperimentStore, ExperimentRecord or path
        The experiment (a folder is read from ``experiment.h5``).
    structure : str
        Structure name as stored in the experiment.
    mode : str
        A registered measurement mode (``after_print``, ``after_development``, …).
    strategy : str, optional
        A registered capture strategy; default: the mode's strategy (``ring_first``).
    registration : SampleRegistration, optional
        Stored → current stage frame. Required by modes with ``needs_registration``; refused (unless the
        identity) by modes without, because those assume the sample has not moved.
    size_um : float or (float, float), optional
        Width and height of the structure; default: the grid cell of the experiment (conservative, the
        ring then sees more than 50 % substrate).
    fov_um : float, optional
        DHM field of view; default ``dhmFovUm`` of the objective (``stitching.tiling.fields_of_view``).
    settings : PlanSettings, optional
        Default: the start values of M3 with the jitter of the objective.
    seed : int, optional
        Jitter seed; default a new random seed (stored in the plan, so the plan can be reproduced).
    n_frames : int, optional
        Holograms per position; default ``settings.frames_per_position``.
    z_um : float, optional
        Stage z written into the positions (not moved); default the stored z of the structure.
    strategy_options : dict, optional
        Keyword options of the strategy, e.g. ``{"step_um": 50.0}`` for ``ring_grid``.

    Returns
    -------
    CapturePlan

    Raises
    ------
    ValueError
        Unknown mode, strategy, strategy option or structure; missing or contradicting registration; no field
        of view or structure size.
    """

    modes = measurement_modes()
    if mode not in modes:
        raise ValueError(f"unknown measurement mode {mode!r} ({', '.join(modes)})")
    measurement_mode = modes[mode]
    strategy = strategy or measurement_mode.strategy
    strategies = capture_strategies()
    if strategy not in strategies:
        raise ValueError(f"unknown capture strategy {strategy!r} ({', '.join(strategies)})")
    if measurement_mode.needs_registration and registration is None:
        raise ValueError(f"mode {mode!r}: the sample was moved; give a SampleRegistration (from_shift, from_markers "
                         f"or from_experiment_markers)")
    if not measurement_mode.needs_registration and registration is not None and not registration.is_identity:
        raise ValueError(f"mode {mode!r} assumes the sample has not moved; a registration {registration.to_dict()} "
                         f"contradicts it (use a mode with registration)")
    registration = registration or SampleRegistration.identity()

    record, folder = _record_and_folder(source)
    by_name = {s.name: s for s in record.structures}
    if structure not in by_name:
        raise ValueError(f"no structure {structure!r} in the experiment; structures: {sorted(by_name)}")
    stored = by_name[structure]
    if stored.status != "printed":
        log.warning(f"structure {structure!r} has status {stored.status!r}, not 'printed'")
    objective = record.objective.get("key") or record.objective.get("name") or ""

    if fov_um is None:
        from ..stitching.tiling import fields_of_view
        fov_um = fields_of_view(objective).dhm_fov_um
        if fov_um is None:
            raise ValueError(f"no DHM field of view for {objective!r}: give fov_um or set dhmFovUm")
    center = (float(stored.center_um[0]), float(stored.center_um[1]))
    if size_um is not None:
        width, height = (float(size_um), float(size_um)) if np.isscalar(size_um) else (float(v) for v in size_um)
        footprint, source_kind = _rectangle(center, width, height), "size_um"
    else:
        cell = record.parameters.get("structure_size_um")
        if cell is None:
            raise ValueError(f"the experiment stores no structure size: give size_um for {structure!r}")
        footprint, source_kind = _rectangle(center, float(cell), float(cell)), "grid_cell"

    if settings is None:
        try:
            settings = PlanSettings(jitter_um=default_jitter_um(objective))
        except KeyError:
            log.warning(f"no jitter start value for {objective!r}: jitter off")
            settings = PlanSettings()
    if seed is None and settings.jitter_um > 0:
        seed = secrets.randbits(31)
    resin = (record.materials or {}).get("resin") or {}
    material = {"role": "resin", "name": resin.get("name", ""), "state": measurement_mode.material_state,
                "surround": measurement_mode.surround}
    z = float(stored.center_um[2]) if z_um is None else float(z_um)
    function = strategies[strategy]
    options = dict(strategy_options or {})
    if options:
        accepted = inspect.signature(function).parameters
        if not any(p.kind is inspect.Parameter.VAR_KEYWORD for p in accepted.values()):
            unknown = sorted(set(options) - set(accepted))
            if unknown:
                raise ValueError(f"capture strategy {strategy!r} has no option(s) {unknown}")
    group = function(footprint, fov_um=float(fov_um), z_um=0.0 if math.isnan(z) else z, structure_id=structure,
                     material=material, settings=settings, seed=seed, n_frames=n_frames, **options)
    stored_positions = np.asarray(positions_xy(group), dtype=float).reshape(-1, 2)
    now = registration.apply(stored_positions)
    center_now = registration.apply(np.asarray(center))
    return CapturePlan(
        experiment_path=str(folder), structure=structure, mode=mode, strategy=strategy, objective=objective,
        fov_um=float(fov_um), border_band_um=float(settings.border_band_um), center_stored_um=center,
        center_now_um=(float(center_now[0]), float(center_now[1])), footprint_um=footprint,
        footprint_source=source_kind, group=group, positions_now_um=[(float(x), float(y)) for x, y in now],
        n_frames=int(group["positions"][0]["n_frames"]), seed=group.get("jitter_seed"), registration=registration)


# ====================================================================== capture
@dataclass
class DhmMeasurementResult:
    """ Outcome of :func:`take_dhm_measurements`.

    Attributes
    ----------
    plan : CapturePlan
    capture_ids : list of str
        Captures stored in the experiment file by this call (DHM and, if switched on, camera).
    z_um : float or None
        Stage z during the captures.
    log_file : Path
        ``dhm_measurements.jsonl`` the call was appended to.
    run_id : str
        Id of this measurement run (T249), stored in every capture.
    status : str
        ``"complete"`` (a run that fails raises after recording ``"aborted"``).
    superseded_run_ids : list of str
        Earlier unfinished runs of the structure in the same mode that this run replaces.
    """

    plan: CapturePlan
    capture_ids: list[str]
    z_um: Optional[float]
    log_file: Path
    run_id: str = ""
    status: str = "complete"
    superseded_run_ids: list[str] = field(default_factory=list)


def take_dhm_measurements(experiment, structure: str, mode: str = "after_print", *,
                          strategy: Optional[str] = None, registration: Optional[SampleRegistration] = None,
                          size_um: Union[None, float, Sequence[float]] = None, fov_um: Optional[float] = None,
                          settings: Optional[PlanSettings] = None, seed: Optional[int] = None,
                          n_frames: Optional[int] = None, backend=None, note: str = "",
                          opl_motor_um: Optional[float] = None, opl_scan: Optional[bool] = None,
                          optimize_exposure: bool = True,
                          strategy_options: Optional[dict] = None,
                          progress: Optional[Callable] = None) -> DhmMeasurementResult:
    """ Take the DHM captures of one structure of an experiment in a measurement mode.

    The experiment is loaded, the structure found by name, the capture positions planned with the
    strategy (:func:`plan_dhm_measurements`) and taken with :meth:`Experiment.measure` (stage moves in x/y,
    z stays). Every call is a measurement run with its own ``run_id`` (T249): it is stored in every capture
    (``series_status``: ``running`` → ``complete`` or ``aborted``) and gets a start and an end line in
    ``dhm_measurements.jsonl`` in the experiment folder, also when the run stops with an error or Ctrl+C
    (the captures taken so far are kept and marked ``aborted``). A complete run marks earlier unfinished runs
    of the structure in the same mode as ``superseded`` (captures kept); only ``complete`` is the final series
    (:func:`read_dhm_measurement_log` with ``final_only``).

    Parameters
    ----------
    experiment : Experiment or path
        An open experiment, or its folder (opened with :func:`open_for_measurement` on ``backend``, i.e. with
        the DHM switched on even if the experiment was printed without it, and closed again).
    structure : str
    mode : str
        ``"after_print"``, ``"after_development"`` or a registered special mode.
    strategy, registration, size_um, fov_um, settings, seed, n_frames, strategy_options
        See :func:`plan_dhm_measurements`.
    backend : optional
        Backend for opening a folder (None = real hardware, ``"dummy"`` / ``DummyBackend`` for dry runs).
    note : str
        Free text stored in the log line.
    opl_motor_um : float, optional
        OPL motor position for the legacy DHM. Default: the position stored in the experiment (OPL scan of
        the print); if there is none, an OPL scan is run (see ``opl_scan``).
    opl_scan : bool, optional
        True: always scan; False: never scan (the motor stays where it is, with a warning if nothing is
        known); None: scan only if neither ``opl_motor_um`` nor a stored position exists. The scan runs once
        per open experiment at the first planned position of the structure (x/y move, z unchanged).
    optimize_exposure : bool
        Optimise the exposure once per open experiment before the first capture (legacy DHM).
    progress : callable, optional
        ``progress(CaptureProgress)`` after every position (T255; see :meth:`Experiment.measure`); the
        experiment log gets one line per position in any case.

    Returns
    -------
    DhmMeasurementResult

    Raises
    ------
    RuntimeError
        The experiment does not use the DHM.
    ValueError
        See :func:`plan_dhm_measurements`; or the experiment's DHM recipe for phase ``after`` is ``off`` or
        plans its own ``group`` (the service would ignore these positions).
    """

    if isinstance(experiment, (str, Path)):
        with open_for_measurement(experiment, backend=backend) as opened:
            return take_dhm_measurements(opened, structure, mode, strategy=strategy, registration=registration,
                                         size_um=size_um, fov_um=fov_um, settings=settings, seed=seed,
                                         n_frames=n_frames, note=note, opl_motor_um=opl_motor_um,
                                         opl_scan=opl_scan, optimize_exposure=optimize_exposure,
                                         strategy_options=strategy_options, progress=progress)

    if getattr(experiment.system, "dhm_measurement", None) is None:
        raise RuntimeError("the experiment was opened without the DHM; open it with open_for_measurement() or "
                           "pass the folder")
    measurement_mode = measurement_modes().get(mode)
    phase = measurement_mode.phase if measurement_mode is not None else "after"
    recipes = getattr(experiment, "dhm_recipes", None)
    if recipes is not None:
        recipe = recipes.resolve(structure, phase)
        if recipe.mode == "off":
            raise ValueError(f"the DHM recipe of {structure!r} in phase {phase!r} is 'off'")
        if recipe.group:
            raise ValueError(f"the DHM recipe of {structure!r} in phase {phase!r} plans its own group; remove "
                             f"'group' from it so that the capture strategy {strategy or 'default'!r} is used")

    current = experiment.system.current_pos()
    z_um = current.get("Z")
    plan = plan_dhm_measurements(experiment, structure, mode, strategy=strategy, registration=registration,
                                 size_um=size_um, fov_um=fov_um, settings=settings, seed=seed, n_frames=n_frames,
                                 z_um=z_um, strategy_options=strategy_options)
    log.info(f"DHM measurement of {structure!r}: mode {plan.mode}, strategy {plan.strategy}, "
             f"{len(plan.positions_now_um)} positions × {plan.n_frames} frames")

    def captures() -> dict:
        return {c.capture_id: c for c in experiment.store.read().captures}

    dhm_setup = _prepare_dhm(experiment, plan, opl_motor_um=opl_motor_um, opl_scan=opl_scan,
                             optimize_exposure=optimize_exposure)
    log_file = Path(experiment.path) / DHM_MEASUREMENT_LOG
    run_id = f"{time.strftime('%Y%m%d-%H%M%S')}-{secrets.token_hex(3)}"
    # T249: a start line first, so that a run killed without clean-up is still visible as "running"
    _append_log(log_file, {
        "schema": "nanofactory.dhm_measurement/1", "run_id": run_id, "status": "running",
        "time": time.strftime("%Y-%m-%dT%H:%M:%S"), "structure": structure, "mode": plan.mode,
        "strategy": plan.strategy, "phase": phase, "surround": measurement_mode.surround,
        "material_state": measurement_mode.material_state, "z_um": None if z_um is None else float(z_um),
        "capture_ids": [], "positions_planned": len(plan.positions_now_um), "positions_done": 0, "note": note,
        "dhm": dhm_setup, "plan": plan.to_dict()})
    before = set(captures())
    status, error = "aborted", None
    cx, cy = plan.center_now_um
    try:
        experiment.measure({"X": cx / 1000.0, "Y": cy / 1000.0}, structure=structure, phase=phase,
                           dhm_image_count=plan.n_frames, offsets_um=plan.offsets_um, run_id=run_id,
                           **({} if progress is None else {"progress": progress}))
        status = "complete"
    except KeyboardInterrupt:
        error = "interrupted by the operator"
        raise
    except BaseException as exc:
        error = f"{type(exc).__name__}: {exc}"
        raise
    finally:
        after = captures()
        new = sorted(set(after) - before)
        done = sum(getattr(after[c], "kind", "dhm") == "dhm" for c in new)
        if status == "complete" and done < len(plan.positions_now_um):
            status, error = "aborted", f"only {done} of {len(plan.positions_now_um)} positions captured"
        _set_series_status(experiment, new, status)
        _append_log(log_file, {"schema": "nanofactory.dhm_measurement/1", "run_id": run_id, "status": status,
                               "time_end": time.strftime("%Y-%m-%dT%H:%M:%S"), "capture_ids": new,
                               "positions_done": done, "error": error})
        if status != "complete":
            log.warning(f"DHM measurement run {run_id} of {structure!r} {status}: {done} of "
                        f"{len(plan.positions_now_um)} positions ({error}); the captures are kept and marked")
    superseded = _supersede_unfinished(experiment, log_file, structure, plan.mode, run_id)
    return DhmMeasurementResult(plan, new, None if z_um is None else float(z_um), log_file, run_id=run_id,
                                status=status, superseded_run_ids=superseded)


def _append_log(log_file: Path, entry: dict) -> None:
    with open(log_file, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry) + "\n")


def _set_series_status(experiment, capture_ids, status: str) -> None:
    """ ``series_status`` of the captures in the experiment file (T249). """

    setter = getattr(experiment.store, "set_series_status", None)
    if setter is None or not capture_ids:
        return
    try:
        setter(list(capture_ids), status)
    except Exception as exc:                                    # never hide the error of the run itself
        log.error(f"series status {status!r} of captures {list(capture_ids)} not stored: {exc}")


def _supersede_unfinished(experiment, log_file: Path, structure: str, mode: str, run_id: str) -> list[str]:
    """ Mark earlier unfinished runs of ``structure`` in ``mode`` as superseded by the complete ``run_id``.

    Unfinished runs are those with status ``running`` (process died) or ``aborted``. Their captures are kept;
    the experiment file gets ``series_status = "superseded"`` and the log a status line per run.
    """

    old = [entry for entry in read_dhm_measurement_log(log_file.parent)
           if entry.get("run_id") and entry["run_id"] != run_id and entry.get("structure") == structure
           and entry.get("mode") == mode and entry.get("status") in ("running", "aborted")]
    if not old:
        return []
    by_run: dict[str, set] = {entry["run_id"]: set(entry.get("capture_ids") or []) for entry in old}
    for capture in experiment.store.read().captures:              # a killed run has no capture ids in the log
        if getattr(capture, "run_id", "") in by_run:
            by_run[capture.run_id].add(capture.capture_id)
    for old_run, ids in by_run.items():
        _set_series_status(experiment, sorted(ids), "superseded")
        _append_log(log_file, {"schema": "nanofactory.dhm_measurement/1", "run_id": old_run,
                               "status": "superseded", "superseded_by": run_id,
                               "time_end": time.strftime("%Y-%m-%dT%H:%M:%S")})
        log.info(f"DHM measurement run {old_run} of {structure!r} superseded by {run_id} (captures kept)")
    return list(by_run)


def enable_dhm(sys_args: dict) -> dict:
    """ Copy of ``sys_args`` with the legacy DHM switched on (the DHM service setting is left as it is). """

    result = copy.deepcopy(sys_args or {})
    if not (result.get("dhm_service") or {}).get("usage"):
        result.setdefault("dhm", {})["usage"] = True
    return result


def open_for_measurement(folder, *, backend=None):
    """ Open a stored experiment for DHM captures, with the DHM switched on.

    An experiment printed without the DHM stores ``sys_args["dhm"]["usage"] = False``; only the opened
    object gets the DHM, the experiment file is not changed (its parameters are written when it is created).

    Returns
    -------
    Experiment
        Use it as a context manager.
    """

    from ..experiment import Experiment

    arguments = Experiment.parameters_from_dictionary(Path(folder))
    arguments["sys_args"] = enable_dhm(arguments.get("sys_args"))
    return Experiment(**arguments, backend=backend)


def _prepare_dhm(experiment, plan: CapturePlan, *, opl_motor_um, opl_scan, optimize_exposure) -> dict:
    """ Once per open experiment: OPL motor position and exposure of the legacy DHM (T246).

    Returns the setup recorded in the log line (``opl_motor_um``, ``opl_source``, ``exposure_optimized``).
    """

    dhm = experiment.system.dhm_measurement
    done = getattr(experiment, "_dhm_measurement_setup", None)
    if done is not None:
        return {**done, "reused": True}
    setup = {"adapter": getattr(dhm, "mode", ""), "opl_motor_um": None, "opl_source": None,
             "exposure_optimized": False}
    if getattr(dhm, "mode", "") != "legacy_raw":
        # the DHM service keeps its own OPL position and exposure
        experiment._dhm_measurement_setup = setup
        return setup
    stored = (experiment.store.read(include_captures=False).opl_scan or {}).get("motor_pos_um")
    if opl_motor_um is not None and opl_scan is not True:
        motor, source = float(opl_motor_um), "given"
    elif stored is not None and opl_scan is not True:
        motor, source = float(stored), "stored"
    elif opl_scan is False:
        motor, source = None, "unchanged"
        log.warning("no OPL motor position given or stored and opl_scan=False: the motor stays where it is")
    else:
        motor, source = None, "scan"
    if source == "scan" or optimize_exposure:
        # at the first planned position (ring tile: part substrate), x/y only
        x, y = plan.positions_now_um[0]
        experiment.a3200.api.LINEAR(A=0.0, B=0.0, F=20)
        experiment.a3200.api.LINEAR(X=x / 1000.0, Y=y / 1000.0, F=20)
    if optimize_exposure or source == "scan":
        dhm.calibrate("exposure", vmedian=127)
        setup["exposure_optimized"] = True
    if source == "scan":
        motor = float(dhm.calibrate("opl_scan", m0=opl_motor_um)["opl_motor_um"])
        log.info(f"OPL scan at ({x:.1f}, {y:.1f}) µm: motor {motor:.1f} µm")
    if motor is not None:
        dhm.configure(opl_motor_um=motor)
    setup.update(opl_motor_um=motor, opl_source=source)
    experiment._dhm_measurement_setup = setup
    return setup


#: The name the maintainer asked for (2026-12-15); same function.
take_DHM_measurements = take_dhm_measurements


def untracked_dhm_captures(folder, *, structures: Optional[Sequence[str]] = None) -> dict[str, list[str]]:
    """ DHM captures of phase ``after`` without run id and series status (taken before T249), by structure.

    Captures marked once by :func:`mark_untracked_dhm_captures` have a status and are not listed again.

    Parameters
    ----------
    folder : path
        Experiment folder.
    structures : sequence of str, optional
        Only these structures; default every structure.

    Returns
    -------
    dict
        ``{structure: [capture_id, …]}`` in capture order; structures without such captures are left out.
    """

    from ..storage import ExperimentStore

    found: dict[str, list[str]] = {}
    for capture in ExperimentStore.open(Path(folder)).read().captures:
        if capture.kind == "dhm" and capture.phase == "after" and not capture.run_id and not capture.series_status and (
                structures is None or capture.structure in structures):
            found.setdefault(capture.structure, []).append(capture.capture_id)
    return found


def mark_untracked_dhm_captures(folder, mode: str, *, structures: Optional[Sequence[str]] = None,
                                status: str = "aborted", note: str = "") -> dict[str, str]:
    """ Mark DHM captures taken before T249 as one measurement run per structure (T250).

    The captures of :func:`untracked_dhm_captures` get ``series_status`` (default ``aborted``) in the
    experiment file, and the log gets one line per structure with a new ``run_id``, ``mode`` and the capture
    ids. A later complete run of the structure in ``mode`` then marks them ``superseded``. Captures are kept;
    the experiment must not be open in another process.

    Parameters
    ----------
    folder : path
    mode : str
        Measurement mode the old captures were taken in (``after_print``, ``after_development``, …).
    structures : sequence of str, optional
        Only these structures.
    status : {"aborted", "complete", "superseded"}
    note : str
        Free text in the log lines.

    Returns
    -------
    dict
        ``{structure: run_id}`` of the marked structures (empty if there was nothing to mark).

    Raises
    ------
    ValueError
        Unknown mode or status.
    """

    from ..storage import ExperimentStore

    if mode not in measurement_modes():
        raise ValueError(f"unknown measurement mode {mode!r} ({', '.join(measurement_modes())})")
    if status not in ("aborted", "complete", "superseded"):
        raise ValueError(f"status {status!r}: use 'aborted', 'complete' or 'superseded'")
    found = untracked_dhm_captures(folder, structures=structures)
    if not found:
        return {}
    store = ExperimentStore.open(Path(folder))
    store.set_series_status([c for ids in found.values() for c in ids], status)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    runs = {}
    for structure, ids in found.items():
        runs[structure] = f"pre-T249-{stamp}-{secrets.token_hex(3)}"
        _append_log(Path(folder) / DHM_MEASUREMENT_LOG, {
            "schema": "nanofactory.dhm_measurement/1", "run_id": runs[structure], "status": status,
            "structure": structure, "mode": mode, "phase": "after", "capture_ids": ids, "positions_done": len(ids),
            "error": None if status == "complete" else "marked afterwards: captures taken before T249",
            "note": note, "time_end": time.strftime("%Y-%m-%dT%H:%M:%S")})
        log.info(f"{len(ids)} DHM captures of {structure!r} marked {status!r} as run {runs[structure]}")
    return runs


def read_dhm_measurement_log(folder, *, final_only: bool = False) -> list[dict]:
    """ The measurement runs in ``dhm_measurements.jsonl`` of an experiment folder (empty if there is none).

    Since T249 a run writes a start line (``status = "running"``, plan) and an end line (``"complete"`` or
    ``"aborted"``, capture ids, ``positions_done``, ``error``); a later complete run of the same structure and
    mode adds a ``"superseded"`` line for an unfinished one. The lines of one ``run_id`` are merged in order,
    so every run is one entry with its latest status. Lines written before T249 have no ``run_id`` and are
    returned as they are, with ``status = "complete"``.

    Parameters
    ----------
    folder : path
    final_only : bool
        Only complete runs (the final measurement series).

    Returns
    -------
    list of dict
        One entry per run, in the order of the first line of the run.
    """

    path = Path(folder) / DHM_MEASUREMENT_LOG
    if not path.exists():
        return []
    runs: dict = {}
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines()):
        if not line.strip():
            continue
        entry = json.loads(line)
        key = entry.get("run_id") or f"line {number}"
        if key in runs:
            runs[key].update(entry)
        else:
            runs[key] = {"status": "complete", **entry}
    entries = list(runs.values())
    return [e for e in entries if e["status"] == "complete"] if final_only else entries


# ====================================================================== drawing
_ROLE_COLORS = {"ring": "tab:blue", "inner": "tab:green", "extra": "tab:orange", "center": "tab:red",
                "single": "tab:red"}


def plot_capture_plan(plan: CapturePlan, ax=None, *, frame: str = "now", tiles: bool = True):
    """ Draw a plan: footprint, tile fields of view (usable area dashed) and the capture order.

    Parameters
    ----------
    plan : CapturePlan
    ax : matplotlib.axes.Axes, optional
        New figure if None (no pyplot state is kept).
    frame : {"now", "stored"}
        Stage frame of the drawing.
    tiles : bool
        Draw the field of view of every position.

    Returns
    -------
    matplotlib.axes.Axes
    """

    from matplotlib.figure import Figure
    from matplotlib.patches import Polygon, Rectangle

    if frame not in ("now", "stored"):
        raise ValueError("frame must be 'now' or 'stored'")
    if ax is None:
        ax = Figure(figsize=(6, 6)).add_subplot()
    registration = plan.registration if frame == "now" else SampleRegistration.identity()
    for polygon in plan.footprint_um:
        xy = registration.apply(np.asarray(polygon, dtype=float)[:, ::-1])
        ax.add_patch(Polygon(xy, closed=True, facecolor="0.85", edgecolor="k", lw=1, label="footprint"))
    positions = plan.positions_now_um if frame == "now" else positions_xy(plan.group)
    half, usable = plan.fov_um / 2, plan.fov_um / 2 - plan.border_band_um
    for index, ((x, y), role) in enumerate(zip(positions, plan.roles)):
        color = _ROLE_COLORS.get(role, "k")
        if tiles:
            ax.add_patch(Rectangle((x - half, y - half), 2 * half, 2 * half, fill=False, edgecolor=color, lw=0.6,
                                   alpha=0.5))
            ax.add_patch(Rectangle((x - usable, y - usable), 2 * usable, 2 * usable, fill=False, edgecolor=color,
                                   lw=0.6, ls="--", alpha=0.5))
        ax.plot(x, y, "o", color=color, ms=3)
        ax.annotate(str(index), (x, y), fontsize=6, xytext=(2, 2), textcoords="offset points")
    ax.set_aspect("equal")
    ax.autoscale_view()
    ax.set_xlabel("stage x [µm]")
    ax.set_ylabel("stage y [µm]")
    ax.set_title(f"{plan.structure}: {plan.mode}, {plan.strategy}, {len(positions)} positions ({frame} frame)",
                 fontsize=8)
    return ax

