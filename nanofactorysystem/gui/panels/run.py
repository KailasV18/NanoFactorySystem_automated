"""Run view (T195; design ``docs/design/SYSTEM_GUI.md`` §4.3).

- Start of the experiment of the Experiment workspace with an explicit backend choice: DUMMY (a dry
  run on simulated hardware, ``backends.dummy.dry_run``) or REAL (confirmed with the target values,
  decision S-G3); the operator name is required (S-G8).
- Progress from ``RunEvent``s only: structure i / n, layer j / N, part k / m with its line, the parts of
  the current layer with their state (T254), elapsed time, event list (filter: warnings and errors), run
  state in the header.
- Commands only through ``RunControl``: pause after layer, resume, abort after layer / structure,
  STOP NOW (labelled as a software stop, not an emergency stop).
- Questions of the run (recovery R2 / R3, the step questions) as modal dialogs without timeout (S-G5).
- The camera (T196), device (T197) and DHM (T198) panels dock next to it.
"""

from __future__ import annotations

import contextlib
import time
from typing import Any, Callable, Optional

from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
                               QListWidget, QMessageBox, QProgressBar, QPushButton, QVBoxLayout,
                               QWidget)

from ..workers import RunHost

__all__ = ["RunPanel", "parse_resin_edges"]


def parse_resin_edges(text: str) -> list[list[float]]:
    """``"x1, y1; x2, y2; x3, y3; x4, y4"`` (µm) → four points; raises ``ValueError`` otherwise."""
    points = []
    for part in text.replace("\n", ";").split(";"):
        if part.strip():
            values = [float(v) for v in part.replace(",", " ").split()]
            if len(values) != 2:
                raise ValueError(f"resin edge {part.strip()!r} needs x and y")
            points.append(values)
    if len(points) != 4:
        raise ValueError("give the four resin edge points (x, y in µm), separated by ';'")
    return points


class RunPanel(QWidget):
    """Start, watch and steer one run.

    Parameters
    ----------
    spec_provider : callable
        Returns the ``ExperimentSpec`` to print (the Experiment workspace's model) or None.
    operator : callable
        Returns the operator name.
    ask : callable, optional
        ``ask(question) -> bool`` for tests; default a modal ``QMessageBox``.

    Signals
    -------
    state_changed(str, str)
        Backend and run state for the header.
    """

    state_changed = Signal(str, str)
    structure_status = Signal(str, str)

    def __init__(self, spec_provider: Callable[[], Any], operator: Callable[[], str], *,
                 ask: Optional[Callable[[str], bool]] = None, parent: QWidget | None = None):
        super().__init__(parent)
        self.spec_provider = spec_provider
        self.operator = operator
        self.ask = ask or self._ask_dialog
        self.host = RunHost(self)
        self._dry_run: Optional[contextlib.ExitStack] = None
        self.started_at: Optional[float] = None
        self.structures_total = 0
        self.structures_done = 0
        self.state = "idle"
        self.last_folder: Optional[str] = None
        self._last_dummy_backend: Any = None
        self.devices_connected: Callable[[], bool] = lambda: False

        form = QFormLayout()
        self.user_edit = QLineEdit(self)
        self.user_edit.setPlaceholderText(self.tr("user key of nanofactory.json (default: operator)"))
        self.edges_edit = QLineEdit(self)
        self.edges_edit.setPlaceholderText("x1, y1; x2, y2; x3, y3; x4, y4  [µm]")
        self.backend_box = QComboBox(self)
        self.backend_box.addItems(["DUMMY", "REAL"])
        form.addRow(self.tr("User"), self.user_edit)
        form.addRow(self.tr("Resin edges"), self.edges_edit)
        form.addRow(self.tr("Backend"), self.backend_box)
        self.start_button = QPushButton(self.tr("▶ Start run"), self)

        self.status_label = QLabel(self.tr("idle"), self)
        self.progress = QProgressBar(self)
        self.progress.setRange(0, 1)
        self.elapsed_label = QLabel("", self)
        self.parts_label = QLabel(self.tr("Parts of the current layer"), self)
        self.parts_list = QListWidget(self)
        self.parts_list.setMaximumHeight(110)
        self._where: dict[str, str] = {}
        self.events_list = QListWidget(self)
        self.warnings_only = QCheckBox(self.tr("Warnings and errors only"), self)

        self.pause_button = QPushButton(self.tr("⏸ Pause after layer"), self)
        self.resume_button = QPushButton(self.tr("▶ Resume"), self)
        self.abort_layer_button = QPushButton(self.tr("⏹ Abort after layer"), self)
        self.abort_structure_button = QPushButton(self.tr("⏹ Abort after structure"), self)
        self.stop_button = QPushButton(self.tr("■ STOP NOW — software stop, not an emergency stop"),
                                       self)
        self.stop_button.setStyleSheet("color: white; background: #c0392b; font-weight: bold")
        self.restart_button = QPushButton(self.tr("Restart experiment… (continue the aborted run)"), self)
        self.restart_button.setEnabled(False)
        controls = QHBoxLayout()
        for button in (self.pause_button, self.resume_button, self.abort_layer_button,
                       self.abort_structure_button):
            controls.addWidget(button)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(self.start_button)
        layout.addWidget(self.status_label)
        layout.addWidget(self.progress)
        layout.addWidget(self.elapsed_label)
        layout.addWidget(self.parts_label)
        layout.addWidget(self.parts_list)
        layout.addLayout(controls)
        layout.addWidget(self.stop_button)
        layout.addWidget(self.restart_button)
        layout.addWidget(self.warnings_only)
        layout.addWidget(self.events_list, 1)

        self.start_button.clicked.connect(self.start)
        self.pause_button.clicked.connect(lambda: self.host.pause(self.operator()))
        self.resume_button.clicked.connect(self.host.resume)
        self.abort_layer_button.clicked.connect(lambda: self.host.abort("layer"))
        self.abort_structure_button.clicked.connect(lambda: self.host.abort("structure"))
        self.stop_button.clicked.connect(self.host.stop_now)
        self.restart_button.clicked.connect(self.restart)
        self.host.event.connect(self._on_event)
        self.host.question.connect(self._on_question)
        self.host.finished.connect(self._on_finished)
        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._tick)
        self._update_enabled()

    # -- start -------------------------------------------------------------------------------
    def start(self) -> bool:
        """Start the run of the current spec (checks operator, edges and backend first)."""
        spec = self.spec_provider()
        if spec is None:
            self.status_label.setText(self.tr("Open an experiment spec first (Experiment)."))
            return False
        if self.devices_connected():
            self.status_label.setText(self.tr("Disconnect the devices first: the print needs to own "
                                              "them."))
            return False
        operator = self.operator().strip()
        if not operator or operator == "unknown":
            self.status_label.setText(self.tr("Set the operator name first (status bar)."))
            return False
        try:
            edges = parse_resin_edges(self.edges_edit.text())
        except ValueError as exc:
            self.status_label.setText(str(exc))
            return False
        user = self.user_edit.text().strip() or operator
        backend = self.backend_box.currentText()
        kwargs: dict[str, Any] = {"user": user, "resin_edges": edges}
        if backend == "REAL":
            question = self.tr("Start the print of '{name}' on the REAL hardware?\nObjective {obj}, "
                               "{n} structure(s), user {user}.").format(
                name=spec.name, obj=spec.objective, n=len(spec.structures), user=user)
            if not self.ask(question):
                return False
        else:
            from ...backends.dummy.dry_run import dry_run

            self._dry_run = contextlib.ExitStack()
            simulated = self._dry_run.enter_context(dry_run(user))
            kwargs.update(backend=simulated.backend, plane=simulated.plane,
                          path=simulated.workdir / "out")
            self._last_dummy_backend = simulated.backend
        self.events_list.clear()
        self.last_error = None
        self.structures_total = len(spec.structures)
        self.structures_done = 0
        self.progress.setRange(0, max(self.structures_total, 1))
        self.progress.setValue(0)
        self.started_at = time.monotonic()
        self.host.start(spec, **kwargs)
        self._set_state(backend, "running")
        self._timer.start()
        return True

    # -- events ------------------------------------------------------------------------------
    def _on_event(self, event: Any) -> None:
        kind = event.kind
        if kind == "run_finished":
            self.last_error = (event.data or {}).get("error")
        if kind == "structure_started":
            self.structure_status.emit(event.structure, "running")
            self.structures_total = event.total or self.structures_total
            self.progress.setRange(0, max(self.structures_total, 1))
            self._where = {"structure": self.tr("Structure {i}/{n} {name}").format(
                i=(event.done or 0) + 1, n=self.structures_total, name=event.structure)}
            self.parts_list.clear()
            self._show_where()
        elif kind == "structure_finished":
            self.structure_status.emit(event.structure, str(event.data.get("status", "printed")))
            self.structures_done = event.done or self.structures_done + 1
            self.progress.setValue(self.structures_done)
        elif kind == "layer_started":
            self._where.setdefault("structure", self.tr("Structure {name}").format(name=event.structure))
            layer = self.tr("layer {layer}").format(layer=event.layer_id)
            if event.done is not None and event.total:
                layer += f" ({event.done}/{event.total})"
            self._where["layer"] = layer
            self._where.pop("part", None)
            self.parts_list.clear()
            self._show_where()
        elif kind == "part_progress":
            self._on_part(event)
            if (event.data or {}).get("state") != "failed":
                return  # progress is shown above; only a failed part goes into the event list
        elif kind == "paused":
            self._set_state(self.backend, "paused")
        elif kind == "resumed":
            self._set_state(self.backend, "running")
        if not self.warnings_only.isChecked() or kind in ("warning", "error"):
            text = f"{event.time_utc[11:19]} {kind}"
            if event.structure:
                text += f" {event.structure}"
            if event.layer_id is not None:
                text += f" layer {event.layer_id}"
            if event.message:
                text += f": {event.message}"
            self.events_list.addItem(text)

    def _show_where(self) -> None:
        self.status_label.setText(" · ".join(self._where[k] for k in ("structure", "layer", "part")
                                             if k in self._where))

    def _on_part(self, event: Any) -> None:
        """A part of the current layer started, progressed or ended (T254)."""
        data = event.data or {}
        k, n = event.done or 1, event.total or 1
        while self.parts_list.count() < n:
            i = self.parts_list.count() + 1
            self.parts_list.addItem(self.tr("part {k}/{n}: waiting").format(k=i, n=n))
        line, lines = data.get("line"), data.get("lines")
        state = {"running": self.tr("running"), "done": self.tr("done"),
                 "failed": self.tr("failed")}.get(data.get("state"), str(data.get("state")))
        progress = ""
        if line is not None and lines:
            progress = self.tr(", line {line} / {lines} ({p:.0f} %)").format(
                line=line, lines=lines, p=100.0 * min(max(line / lines, 0.0), 1.0))
        self.parts_list.item(k - 1).setText(self.tr("part {k}/{n} {name}: {state}{progress}").format(
            k=k, n=n, name=data.get("part", ""), state=state, progress=progress))
        self.parts_list.setCurrentRow(k - 1)
        self._where["part"] = self.tr("part {k}/{n}{progress}").format(k=k, n=n, progress=progress)
        self._show_where()

    def _on_question(self, question: str, answer: Callable[[bool], None]) -> None:
        answer(self.ask(question))

    def _ask_dialog(self, question: str) -> bool:
        return QMessageBox.question(self, self.tr("Run"), question) == QMessageBox.Yes

    def _on_finished(self, reason: str) -> None:
        self._timer.stop()
        try:
            self.last_folder = str(self.host.wait(0))
        except BaseException:  # noqa: BLE001 - the reason is shown; the traceback is in the log
            self.last_folder = None
        if self._dry_run is not None:
            self._dry_run.close()
            self._dry_run = None
        text = self.tr("Run ended: {reason}").format(reason=reason)
        if reason == "failed" and getattr(self, "last_error", None):
            text += " — " + self.last_error
        self.status_label.setText(text)
        if reason != "finished" and self.last_folder is None and self.host.runner is not None:
            folder = self.host.runner.restart_folder or self.host.runner.kwargs.get("path")
            spec = self.host.runner.spec
            if folder is not None and spec is not None and self.host.runner.restart_folder is None:
                from pathlib import Path
                folder = Path(folder) / spec.name
            self.last_folder = None if folder is None else str(folder)
        self.restart_button.setEnabled(reason in ("aborted", "stopped", "failed")
                                       and self.last_folder is not None)
        self._set_state(self.backend, {"finished": "finished", "aborted": "aborted",
                                       "stopped": "aborted", "failed": "failed"}.get(reason, reason))

    def _tick(self) -> None:
        if self.started_at is not None:
            seconds = int(time.monotonic() - self.started_at)
            text = self.tr("elapsed {m}:{s:02d}").format(m=seconds // 60, s=seconds % 60)
            remaining = self.remaining_estimate_s()
            if remaining is not None:
                text += self.tr(" · about {m} min left").format(m=max(int(round(remaining / 60)), 0))
            self.elapsed_label.setText(text)

    def remaining_estimate_s(self) -> Optional[float]:
        """Remaining time from the mean duration of the finished structures (None before the first)."""
        if self.started_at is None or not self.structures_done or not self.structures_total:
            return None
        per_structure = (time.monotonic() - self.started_at) / self.structures_done
        return per_structure * (self.structures_total - self.structures_done)

    def restart(self) -> bool:
        """Continue the last aborted run with ``restart_experiment()`` (same backend choice)."""
        if self.last_folder is None or self.host.running:
            return False
        backend = self.backend_box.currentText()
        kwargs: dict[str, Any] = {}
        if backend == "REAL":
            if not self.ask(self.tr("Continue {folder} on the REAL hardware?").format(
                    folder=self.last_folder)):
                return False
        else:
            if self._last_dummy_backend is None:
                self.status_label.setText(self.tr("The dummy run's simulated hardware is gone; "
                                                  "start a new dry run instead."))
                return False
            from ...backends.dummy.dry_run import dry_run

            self._dry_run = contextlib.ExitStack()
            self._dry_run.enter_context(dry_run(self.user_edit.text().strip() or self.operator()))
            kwargs["backend"] = self._last_dummy_backend
        self.started_at = time.monotonic()
        self.structures_done = 0
        self.host.start_restart(self.last_folder, **kwargs)
        self.restart_button.setEnabled(False)
        self._set_state(backend, "running")
        self._timer.start()
        return True

    def shutdown(self, timeout_s: Optional[float] = None) -> None:
        """Closing the GUI: an active run ends after the current layer (P2; S-G9 version 0)."""
        if self.host.running:
            self.host.closing = True
            self.host.abort("layer")
            try:
                self.host.wait(timeout_s)
            except BaseException:  # noqa: BLE001 - the run ends aborted, logged by the runner
                pass
        if self._dry_run is not None:
            self._dry_run.close()
            self._dry_run = None

    # -- state -------------------------------------------------------------------------------
    @property
    def backend(self) -> str:
        """Backend of the current / last run."""
        return self.backend_box.currentText() if self.host.running else getattr(self, "_backend",
                                                                               "disconnected")

    def _set_state(self, backend: str, state: str) -> None:
        self._backend = backend
        self.state = state
        self._update_enabled()
        self.state_changed.emit(backend, state)

    def _update_enabled(self) -> None:
        running = self.state in ("running", "paused")
        self.start_button.setEnabled(not running)
        for widget in (self.user_edit, self.edges_edit, self.backend_box):
            widget.setEnabled(not running)
        self.pause_button.setEnabled(self.state == "running")
        self.resume_button.setEnabled(self.state == "paused")
        for button in (self.abort_layer_button, self.abort_structure_button, self.stop_button):
            button.setEnabled(running)
