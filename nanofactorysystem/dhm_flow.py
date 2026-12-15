"""Experiment flow with the DHM service (T86, ``docs/design/DHM_SERVICE_INTEGRATION.md`` §6, §7).

:class:`DhmServiceFlow` is what ``Experiment`` does with a
``ServiceDhmAdapter``; the experiment keeps the stage moves and the print, the
flow keeps the DHM jobs:

* **Captures** (:meth:`DhmServiceFlow.capture`): reserve in the experiment file
  → ``measure`` with the full ``CaptureContext`` (material snapshot, refractive
  indices, actual position) → ``sent`` → wait for ``frames_acquired`` →
  ``acquired``. The stage may move on then. The result is collected later in
  this (the writing) process by :meth:`DhmServiceFlow.collect` and
  acknowledged after it is stored; a recipe with ``wait_for_evaluation``
  (OM2) waits for it at once (SI2).
* **Groups** (:meth:`DhmServiceFlow.group`): ``plan_group`` → ``open_group``
  → per position stage move + ``measure`` (group id, tile index) → reserve
  the group → ``close_group`` → ``LayerProduct`` stored with
  ``add_layer_product`` and acknowledged. Member products stay on the DHM-PC
  (decision N1) and are neither fetched nor acknowledged.
* **Calibration and background** through the service, stored under
  ``/calibration/dhm/<kind>``.
* **Lost service** (SI1): a connection error during a capture marks the
  capture ``failed`` and the service as lost; at the next layer boundary
  (:meth:`DhmServiceFlow.ready`) the flow reconnects with backoff. If that
  fails, the recipe decides: ``unavailable = "abort"`` raises
  :class:`DhmServiceLostError` (printing stops, ``restart_experiment``
  continues), ``"continue"`` switches the DHM off for the rest of the
  structure; the next structure tries again (circuit breaker, SI1).
* **Background** (SI3): per structure at its own position; for a grouped
  structure a background group at the raster positions of the object tiles.
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

from nanofactorysystem.devices.dhm_measurement import DhmServiceLostError, is_connection_error
from nanofactorysystem.measurement import DhmRecipe, PlanSettings, background_group, plan_group
from nanofactorysystem.storage.records import CaptureRecord, utc_timestamp
from nanofactorysystem.voxel.materials import Material

__all__ = ["DhmServiceFlow", "PendingJob", "capture_physics"]

#: Experiment phases of this package → ``CaptureContext.phase``.
SERVICE_PHASES = {"before": "before_print", "layer": "in_situ", "after": "after_print"}

#: ``GroupSpec.group_kind`` → stored group kind (``/dhm_groups``).
_GROUP_KINDS = {"layer": "layer", "single": "layer", "speckle": "speckle", "background": "background"}

#: Keys of ``DhmRecipe.group`` that are not :class:`PlanSettings` fields.
_GROUP_KEYS = {"fov_um", "size_um", "seed", "single_shot", "target_ref"}


def capture_physics(materials: dict[str, dict], wavelength_nm: Optional[float]) -> dict[str, Any]:
    """ Material snapshot and refractive indices of a ``CaptureContext`` (G4, G7).

    The capture is in the liquid resin (before, during and right after the
    print): the structure is ``cured_in_resin``, the surrounding and the
    propagation medium is the ``uncured`` resin.

    Parameters
    ----------
    materials : dict
        Material snapshots of the experiment by role (``ExperimentStore.read_materials()``).
    wavelength_nm : float
        DHM wavelength (``dhm_service.wavelengthNm``).

    Returns
    -------
    dict
        ``material`` (contract ``material_snapshot``), ``n_structure``,
        ``n_surround``, ``propagation_index``.

    Raises
    ------
    ValueError
        No wavelength configured or the resin is not in the material registry.
    MissingPropertyError
        The resin has no refractive index at this wavelength for a state.
    """
    if wavelength_nm is None:
        raise ValueError("DHM service: dhm_service.wavelengthNm is not configured; the refractive indices of "
                         "every capture are taken at this wavelength (no default, G7)")
    resin = materials.get("resin") or {}
    if not resin.get("known") or not resin.get("material"):
        raise ValueError(f"DHM service: the resin {resin.get('name', '')!r} is not in the material registry; "
                         f"captures need its refractive indices (no default, G7)")
    material = Material.from_dict(resin["material"])
    snapshot = material.contract_snapshot(float(wavelength_nm),
                                          registry_version=str(resin.get("registry_schema_version", "")))
    states = snapshot["states"]
    return {"material": snapshot, "n_structure": states["cured_in_resin"]["n"],
            "n_surround": states["uncured"]["n"], "propagation_index": states["uncured"]["n"]}


@dataclass
class PendingJob:
    """ A job whose result is not stored yet (capture or group). """

    handle: Any
    kind: str  # "capture" or "group"
    key: str  # capture id or group id
    info: dict = field(default_factory=dict)


class DhmServiceFlow:
    """ DHM jobs of one experiment run on the service (T86).

    Parameters
    ----------
    store : ExperimentStore
        Store of the experiment (this process is its only writer).
    dhm : ServiceDhmAdapter
        Connected adapter.
    experiment_uuid, experiment_label : str
    physics : callable
        Returns the material part of the ``CaptureContext``
        (:func:`capture_physics`); called once, at the first capture.
    on_open : callable, optional
        Called after the experiment context was opened (orphan recovery, T106).
    logger : logging.Logger, optional
    sleep : callable, optional
        Wait between reconnect tries; default ``time.sleep``.
    configurations : DhmConfigurations, optional
    objective : str, optional
    position : callable, optional
        Returns the axis positions ``{"X": .., ...}``; read after the frames of every capture and stored
        as ``actual_end_um`` (T243). None: not read.
    """

    def __init__(self, store, dhm, *, experiment_uuid: str, experiment_label: str = "",
                 physics: Callable[[], dict], on_open: Optional[Callable[[], Any]] = None,
                 logger: Optional[logging.Logger] = None, sleep: Optional[Callable[[float], None]] = None,
                 configurations: Any = None, objective: Optional[str] = None,
                 position: Optional[Callable[[], dict]] = None):
        self.store = store
        self.position = position  # T243: axes read again after the frames of a capture
        self.dhm = dhm
        self.experiment_uuid = experiment_uuid
        self.experiment_label = experiment_label
        self._physics_source = physics
        self._physics: Optional[dict] = None
        self.on_open = on_open
        self.log = logger or logging.getLogger(__name__)
        self.sleep = sleep or (lambda seconds: time.sleep(seconds))  # looked up per call (tests patch it)
        self.pending: list[PendingJob] = []
        self.lost = False
        self.disabled_for: Optional[str] = None  # structure without DHM after a failed reconnect ("continue")
        self.lost_reason = ""
        self.configurations = configurations  # T210: DhmConfigurations (None: use what the service has loaded)
        self.objective = objective
        self.configured: Optional[tuple] = None

    # ---------------------------------------------------------------- connection

    @staticmethod
    def waits_for_result(recipe: DhmRecipe) -> bool:
        """ True if the print waits for the result of each capture (SI2: ``wait_for_evaluation``, OM2). """
        return bool(recipe.extra.get("wait_for_evaluation", False))

    def ready(self, unavailable: str = "abort", structure: Optional[str] = None) -> bool:
        """ Make the service usable at a layer boundary (SI1).

        Opens the experiment context on first use (then ``on_open``), and
        reconnects with backoff after the service was lost.

        Parameters
        ----------
        unavailable : {"abort", "continue"}
            What to do when the service stays unreachable (recipe field).
        structure : str, optional
            Structure of the coming capture; with ``"continue"`` the DHM is
            off for the rest of the structure whose reconnect failed.

        Returns
        -------
        bool
            False if the DHM is off for this structure.

        Raises
        ------
        DhmServiceLostError
            The service stays unreachable and ``unavailable`` is ``"abort"``.
        """
        if self.disabled_for is not None and self.disabled_for == structure:
            return False
        self.disabled_for = None
        if not self.lost and self.dhm.context_id is None:
            try:
                self.dhm.open_experiment(self.experiment_uuid, self.experiment_label)
            except Exception as error:  # noqa: BLE001 - classified below
                if not is_connection_error(error):
                    raise
                self._mark_lost(error)
            else:
                self._opened()
        if self.lost and not self._reconnect():
            return self._give_up(unavailable, structure)
        return True

    def _opened(self) -> None:
        if self.on_open is not None:
            self.on_open()

    def _mark_lost(self, error: BaseException) -> None:
        if not self.lost:
            self.log.error(f"DHM service lost: {error}")
        self.lost, self.lost_reason = True, str(error)

    def _reconnect(self) -> bool:
        attempts = int(self.dhm.config.get("reconnectAttempts", 3))
        backoff = list(self.dhm.config.get("reconnectBackoff", [1.0, 2.0, 4.0])) or [0.0]
        for attempt in range(attempts):
            self.sleep(float(backoff[min(attempt, len(backoff) - 1)]))
            try:
                self.dhm.reconnect()
                if self.dhm.context_id is None:
                    self.dhm.open_experiment(self.experiment_uuid, self.experiment_label)
            except Exception as error:  # noqa: BLE001 - every failure means "try again"
                self.log.warning(f"DHM service reconnect {attempt + 1}/{attempts} failed: {error}")
                continue
            self.lost, self.lost_reason = False, ""
            self.log.info(f"DHM service reconnected (try {attempt + 1})")
            self._opened()
            return True
        return False

    def _give_up(self, unavailable: str, structure: Optional[str]) -> bool:
        if unavailable == "continue":
            self.disabled_for = structure
            self.log.warning(f"DHM service unreachable ({self.lost_reason}); no DHM captures for the rest of "
                             f"{structure!r} (recipe unavailable = 'continue'); the next structure tries again")
            return False
        raise DhmServiceLostError(
            f"DHM service at {self.dhm.config.get('host')}:{self.dhm.config.get('port')} unreachable after "
            f"{self.dhm.config.get('reconnectAttempts', 3)} tries ({self.lost_reason}). Printing stops; continue "
            f"with restart_experiment() once the DHM-PC answers (unacknowledged results are recovered).")

    # ---------------------------------------------------------------- context

    def physics(self) -> dict:
        """ Material part of every ``CaptureContext`` (computed once). """
        if self._physics is None:
            self._physics = self._physics_source()
        return self._physics

    def context(self, capture: CaptureRecord, recipe: DhmRecipe, *, group_id: Optional[str] = None,
                tile_index: Optional[int] = None, service_phase: Optional[str] = None) -> dict:
        """ ``CaptureContext`` 1.0 of a capture (``capture_id`` is set when reserved).

        ``service_phase`` replaces the phase mapped from ``capture.phase``
        (``"background"`` for the tiles of a background group). Z is not
        commanded for a capture (the stage stays at the z of the last layer,
        T58), so the commanded z sent is the actual z (the contract needs a
        number); the stored ``CaptureRecord`` keeps None.
        """
        actual = capture.actual_um or {}
        commanded = list(capture.commanded_um)
        if commanded[2] is None:
            commanded[2] = actual.get("Z")
        z_hint = dict(recipe.z_hint or {})
        return {
            "message_type": "CaptureContext", "schema_version": "1.0",
            "experiment_uuid": self.experiment_uuid, "experiment_label": self.experiment_label,
            "session_id": self.store.session, "structure_id": capture.structure,
            "phase": service_phase or SERVICE_PHASES.get(capture.phase, "other"),
            "layer_index": None if capture.layer_id < 0 else int(capture.layer_id),
            "capture_id": "", "image_index": int(capture.image_index), "group_id": group_id,
            "tile_index": None if tile_index is None else int(tile_index),
            "position_commanded_um": {"x": commanded[0], "y": commanded[1], "z": commanded[2]},
            "position_actual_um": {axis.lower(): actual.get(axis) for axis in "XYZ"},
            "occupied_um": None,  # unknown until the target rasteriser (T95) gives the printed area
            "occupied_raster": None,
            "pose_tolerance_um": float(self.dhm.config.get("poseToleranceUm", 1.5)),
            **self.physics(),
            "z_hint": {"kind": z_hint.get("source", "parameter_set"), "z_um": z_hint.get("z_um")},
            "created_utc": utc_timestamp(),
        }

    # ---------------------------------------------------------------- captures

    def ensure_configured(self, phase: Optional[str]) -> Optional[tuple]:
        """ Load the optical configuration and parameter set of the objective and phase (T210).

        Configures the service only when the selection changes (once per session and phase); stores the
        parameter set once per ``config_hash``; an objective / phase without a set raises
        ``DhmConfigurationError`` before anything is measured. Without configurations nothing happens.
        """
        if not self.configurations:
            return None
        optical_config, parameter_set = self.configurations.select(self.objective, phase)
        key = (optical_config, parameter_set.get("config_hash"), parameter_set.get("parameter_set_id"))
        if key == self.configured:
            return key
        self.dhm.configure(optical_config=optical_config, parameter_set=parameter_set)
        self.store.write_parameter_set(str(parameter_set.get("config_hash", "")),
                                       str(parameter_set.get("parameter_set_id", "")), parameter_set)
        self.log.info(f"DHM service configured: {optical_config}, parameter set "
                      f"{parameter_set.get('parameter_set_id')} for phase {phase or 'default'}")
        self.configured = key
        return key

    def capture(self, capture: CaptureRecord, n_frames: int, recipe: DhmRecipe, *,
                group_id: Optional[str] = None, tile_index: Optional[int] = None,
                service_phase: Optional[str] = None) -> Optional[str]:
        """ Take one capture; returns after ``frames_acquired`` (the stage may move).

        The result is stored by :meth:`collect` (at once if the recipe has
        ``wait_for_evaluation``, SI2). A group member (``group_id``) is not collected:
        its product stays on the DHM-PC.

        Returns
        -------
        str or None
            Capture id; None if the capture failed (recorded, see SI1).
        """
        self.ensure_configured(service_phase or getattr(capture, "phase", None))
        context = self.context(capture, recipe, group_id=group_id, tile_index=tile_index,
                               service_phase=service_phase)
        message = recipe.to_message(int(n_frames))
        capture_id = self.store.reserve_capture(capture, recipe=message, context=context,
                                                adapter=self.dhm.adapter_name, group_id=group_id or "")
        context["capture_id"] = capture_id
        try:
            handle = self.dhm.measure(context, message)
            self.store.update_capture_job(capture_id, job_state="sent", job_id=handle.job_id)
            acquired = self.dhm.wait_frames_acquired(handle)
        except Exception as error:  # noqa: BLE001 - classified below
            if not is_connection_error(error):
                raise
            self._mark_lost(error)
            self.store.update_capture_job(capture_id, job_state="failed", error=f"DHM service lost: {error}")
            return None
        if not acquired:
            self.store.update_capture_job(capture_id, job_state="missing",
                                          error=f"frames not taken after {self.dhm.config['resultTimeout']} s")
            self.dhm.release(handle.job_id)
            return None
        self.store.update_capture_job(capture_id, job_state="acquired")
        if self.position is not None:
            self.store.set_capture_end_position(capture_id, self.position())
        if group_id:
            return capture_id
        self.pending.append(PendingJob(handle, "capture", capture_id,
                                       {"structure": capture.structure, "phase": capture.phase,
                                        "layer_id": capture.layer_id}))
        if self.waits_for_result(recipe):
            self.collect(wait=True)
        return capture_id

    def group(self, *, structure: str, phase: str, layer_id: int, center_um: tuple[float, float],
              z_um: float, n_frames: int, recipe: DhmRecipe,
              move: Callable[[float, float], dict], record: Callable[..., CaptureRecord],
              spec: Optional[dict] = None) -> Optional[str]:
        """ Take a group of captures planned by ``plan_group`` (``recipe.group``).

        Parameters
        ----------
        structure, phase, layer_id
            Where the group belongs.
        center_um : (float, float)
            Structure center (x, y) in stage µm.
        z_um : float
            Stage z of every position (not moved).
        n_frames : int
            Frames per position unless ``recipe.group`` sets ``frames_per_position``.
        recipe : DhmRecipe
            ``recipe.group`` holds ``fov_um`` and ``size_um`` ([x, y], both
            required), optional ``seed``, ``single_shot``, ``target_ref`` and
            :class:`PlanSettings` fields.
        move : callable
            ``move(x_um, y_um)`` moves the stage and returns the actual
            position (``{"X": .., "Y": .., "Z": ..}``).
        record : callable
            ``record(tile_index, offset_um, commanded_um, actual_um)`` returns
            the ``CaptureRecord`` of a member.
        spec : dict, optional
            ``GroupSpec`` to run instead of planning one (background group).

        Returns
        -------
        str or None
            Group id; None if the group failed.
        """
        spec = spec or self.plan(structure, layer_id, center_um, z_um, n_frames, recipe)
        try:
            group_id = self.dhm.open_group(spec)
        except Exception as error:  # noqa: BLE001 - classified below
            if not is_connection_error(error):
                raise
            self._mark_lost(error)
            return None
        members = []
        for position in spec["positions"]:
            planned = position["planned_um"]
            actual = move(planned["x"], planned["y"])
            offset = (planned["x"] - center_um[0], planned["y"] - center_um[1])
            capture = record(int(position["tile_index"]), offset, (planned["x"], planned["y"], None, 0.0, 0.0),
                             actual)
            capture_id = self.capture(capture, int(position.get("n_frames") or n_frames), recipe,
                                      group_id=group_id, tile_index=position["tile_index"],
                                      service_phase="background" if spec["group_kind"] == "background" else None)
            if capture_id is None:
                self.log.error(f"DHM group {group_id} of {structure}: tile {position['tile_index']} failed; "
                               f"the group is not closed")
                return None
            members.append(capture_id)
        self.store.reserve_dhm_group(group_id, kind=_GROUP_KINDS.get(spec["group_kind"], "layer"),
                                     structure=structure, phase=phase, layer_id=layer_id, members=members,
                                     group_spec=spec, recipe=recipe.to_dict())
        try:
            handle = self.dhm.close_group(group_id)
        except Exception as error:  # noqa: BLE001 - classified below
            if not is_connection_error(error):
                raise
            self._mark_lost(error)
            self.store.update_dhm_group(group_id, job_state="failed", error=f"DHM service lost: {error}")
            return None
        self.store.update_dhm_group(group_id, job_state="sent", job_id=handle.job_id)
        self.pending.append(PendingJob(handle, "group", group_id, {"members": members}))
        if self.waits_for_result(recipe):
            self.collect(wait=True)
        return group_id

    def background_group(self, *, structure: str, center_um: tuple[float, float], z_um: float, n_frames: int,
                         layer_recipe: DhmRecipe, move: Callable[[float, float], dict],
                         record: Callable[..., CaptureRecord]) -> Optional[str]:
        """ Background of a grouped structure at the raster positions of its object tiles (SI3).

        The positions come from the plan of the layer recipe (same seed), so
        every object tile has its background tile; the group is stored with
        kind ``background``.
        """
        layer_plan = self.plan(structure, 0, center_um, z_um, n_frames, layer_recipe)
        spec = background_group(layer_plan, created_utc=utc_timestamp())
        return self.group(structure=structure, phase="before", layer_id=-1, center_um=center_um, z_um=z_um,
                          n_frames=n_frames, recipe=layer_recipe, move=move, record=record, spec=spec)

    def plan(self, structure: str, layer_id: int, center_um: tuple[float, float], z_um: float, n_frames: int,
             recipe: DhmRecipe) -> dict:
        """ ``GroupSpec`` of ``recipe.group`` for a structure (rectangle ``size_um`` around the center). """
        settings = dict(recipe.group or {})
        missing = [key for key in ("fov_um", "size_um") if settings.get(key) is None]
        if missing:
            raise ValueError(f"DHM recipe group of {structure!r}: {missing} must be given (no default)")
        width, height = (float(v) for v in settings["size_um"])
        x, y = center_um
        footprint = [[[y - height / 2, x - width / 2], [y + height / 2, x - width / 2],
                      [y + height / 2, x + width / 2], [y - height / 2, x + width / 2]]]
        plan_settings = {k: v for k, v in settings.items() if k not in _GROUP_KEYS}
        plan_settings.setdefault("frames_per_position", int(n_frames))
        return plan_group(footprint, fov_um=float(settings["fov_um"]), z_um=float(z_um), structure_id=structure,
                          layer_index=None if layer_id < 0 else int(layer_id),
                          material=self.physics()["material"], settings=PlanSettings(**plan_settings),
                          seed=settings.get("seed"), target_ref=settings.get("target_ref"),
                          single_shot=bool(settings.get("single_shot", False)),
                          exposure_us=(recipe.exposure or {}).get("time_us"))

    # ---------------------------------------------------------------- results

    def collect(self, wait: bool = False) -> int:
        """ Store and acknowledge the finished results (in send order).

        Parameters
        ----------
        wait : bool
            False: only jobs that are done now (layer boundary). True: wait
            for every open job (end of a structure, end of the run); a job
            without result after ``resultTimeout`` is recorded ``missing``.

        Returns
        -------
        int
            Results stored.
        """
        stored = 0
        for job in list(self.pending):
            timeout = self.dhm.config["resultTimeout"] if wait else 0.0
            try:
                done = self.dhm.wait_done(job.handle, timeout)
            except Exception as error:  # noqa: BLE001 - classified below
                if not is_connection_error(error):
                    raise
                self._mark_lost(error)
                return stored  # left on the DHM-PC; recovered after the reconnect or the restart (T106)
            if not done:
                if not wait:
                    break  # keep the order: later jobs wait for this one
                self._record_missing(job)
                continue
            try:
                stored += self._store(job)
            except Exception as error:  # noqa: BLE001 - classified below
                if not is_connection_error(error):
                    raise
                self._mark_lost(error)
                return stored
        return stored

    def _store(self, job: PendingJob) -> int:
        handle = job.handle
        self.pending.remove(job)
        if handle.state in ("FAILED", "ABORTED"):
            error = f"DHM job {handle.job_id} {handle.state}: {handle.error}"
            self.dhm.release(handle.job_id)
            if job.kind == "group":
                self.store.update_dhm_group(job.key, job_state="failed", error=error)
            else:
                self.store.update_capture_job(job.key, job_state="failed", error=error)
            self.log.error(error)
            return 0
        header, buffers = self.dhm.fetch_result(handle.job_id)
        if job.kind == "group":
            info = self.store.read_dhm_group(job.key)
            self.store.add_layer_product(job.key, header, buffers, kind=info["kind"], structure=info["structure"],
                                         phase=info["phase"], layer_id=int(info["layer_id"]),
                                         members=info["members"], job_id=handle.job_id,
                                         group_spec=info.get("group_spec"), recipe=info.get("recipe"))
            self.dhm.acknowledge(handle.job_id)
            self.store.update_dhm_group(job.key, job_state="acknowledged")
            self.log.info(f"DHM layer product: group {job.key} ({len(info['members'])} positions), "
                          f"job {handle.job_id}")
        else:
            self.store.add_dhm_result(job.key, header, buffers)
            self.store.update_capture_job(job.key, job_state="stored")
            self.dhm.acknowledge(handle.job_id)
            self.store.update_capture_job(job.key, job_state="acknowledged")
            self.log.info(f"DHM product: capture {job.key} of {job.info.get('structure')} "
                          f"({job.info.get('phase')} {job.info.get('layer_id')}), job {handle.job_id}")
        return 1

    def _record_missing(self, job: PendingJob) -> None:
        self.pending.remove(job)
        self.dhm.release(job.handle.job_id)
        error = f"no result after {self.dhm.config['resultTimeout']} s"
        if job.kind == "group":
            self.store.update_dhm_group(job.key, job_state="missing", error=error)
        else:
            self.store.update_capture_job(job.key, job_state="missing", error=error)
        self.log.error(f"DHM {job.kind} {job.key}: {error}; left on the DHM-PC")

    # ---------------------------------------------------------------- calibration

    def calibrate(self, kind: str, **params: Any) -> dict:
        """ Run a calibration job (``exposure``, ``opl_scan``) and store it under ``/calibration/dhm``. """
        self.ensure_configured(None)
        summary = self.dhm.calibrate(kind, **params)
        self.store.write_dhm_calibration(kind, summary.get("job_id") or kind, parameters=dict(params),
                                         result=summary, job_id=summary.get("job_id", ""))
        return summary

    def background(self, *, structure: str, position_um: dict, n_frames: Optional[int] = None,
                   **params: Any) -> dict:
        """ Record a background at the structure position (``background.policy = per_structure``, SI3). """
        summary = self.dhm.acquire_background(n_frames, **params)
        background_id = summary.get("background_id") or summary.get("job_id", "background")
        self.store.write_dhm_calibration(
            "background", background_id, job_id=summary.get("job_id", ""), result=summary,
            parameters={"structure": structure, "position_um": position_um, "n_frames": n_frames, **params})
        self.log.info(f"DHM background {background_id} for {structure}")
        return summary
