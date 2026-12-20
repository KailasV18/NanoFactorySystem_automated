"""Main window of the system GUI (T192; design ``docs/design/SYSTEM_GUI.md``, approved 2026-12-05).

One window with four workspaces in work order — Substrate, Experiment, Run, Results — and a header
that is always visible (substrate, experiment, operator, objective, backend, run state; decision
S-G2). The GUI starts **disconnected** (S-G3): nothing here connects to or moves hardware; the run
and device workspaces come with T195–T198 (they need T97). Built on ``nfqt.app.AppWindow``.
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (QApplication, QFileDialog, QFrame, QHBoxLayout, QLabel,
                               QListWidget, QMessageBox, QPushButton, QScrollArea, QSplitter,
                               QTabWidget, QVBoxLayout, QWidget)

from nfqt.app import AppWindow
from nfqt.forms import ParamForm

from .models import SpecModel, validation_messages
from .panels.layout_map import LayoutMap
from .panels.devices import DevicePanel
from .panels.run import RunPanel
from .workers import SystemWorker
from .panels.structures import StructureEditor, StructureTable

__all__ = ["APP_NAME", "SystemWindow", "ExperimentWorkspace", "SubstrateWorkspace", "main"]

APP_NAME = "nanofactory-gui"


def _scrolled(widget: QWidget) -> QScrollArea:
    """``widget`` in a frameless, resizable scroll area (T252).

    The workspaces need about 500 px of height; without a scroll area that minimum went to the
    central widget, and on a small or scaled screen the log dock was squeezed to two lines.
    """
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setFrameShape(QFrame.NoFrame)
    area.setWidget(widget)
    return area


class ExperimentWorkspace(QWidget):
    """Structure table | layout map | experiment properties and structure editor (T193, T194)."""

    def __init__(self, window: "SystemWindow", parent: QWidget | None = None):
        super().__init__(parent)
        self.window = window
        self.model: SpecModel | None = None
        self.map = LayoutMap(self)
        self.table: StructureTable | None = None
        self.editor = StructureEditor(self)
        self.properties: ParamForm | None = None
        self.left = QWidget(self)
        self.left_layout = QVBoxLayout(self.left)
        self.right = QTabWidget(self)
        self.right.addTab(self.editor, self.tr("Structure"))
        self.messages = QLabel("", self)
        self.messages.setWordWrap(True)
        self.messages.setStyleSheet("color: #c0392b")
        splitter = QSplitter(Qt.Horizontal, self)
        splitter.addWidget(self.left)
        splitter.addWidget(self.map)
        splitter.addWidget(self.right)
        splitter.setStretchFactor(1, 3)
        layout = QVBoxLayout(self)
        layout.addWidget(splitter, 1)
        layout.addWidget(self.messages)
        self.map.selection_changed.connect(self._map_selected)
        self.editor.edited.connect(self._structure_edited)

    def set_model(self, model: SpecModel) -> None:
        """Show a spec model."""
        from ..experiment_spec import ExperimentSpec

        self.model = model
        if self.table is not None:
            self.table.setParent(None)
        self.table = StructureTable(model, self.left)
        self.left_layout.addWidget(self.table)
        self.table.selection_changed.connect(self._table_selected)
        self.table.spec_changed.connect(self._spec_changed)
        if self.properties is not None:
            self.right.removeTab(1)
        self.properties = ParamForm(ExperimentSpec, model.spec,
                                    exclude=("structures", "sys_args", "dhm_recipes", "materials",
                                             "corner", "tags", "voxel_database"), parent=self)
        self.properties.changed.connect(self._experiment_edited)
        self.properties.invalid.connect(self.messages.setText)
        self.right.addTab(self.properties, self.tr("Experiment"))
        self._spec_changed(model.spec)

    # -- sync --------------------------------------------------------------------------------
    def _spec_changed(self, spec: Any) -> None:
        try:
            self.map.set_layout(self.model.layout())
        except Exception as exc:  # noqa: BLE001 - core message
            self.messages.setText(f"{type(exc).__name__}: {exc}")
            return
        self.messages.setText("\n".join(validation_messages(spec)))
        if self.properties is not None:
            self.properties.set_value(spec)
        self.window.update_header()

    def _table_selected(self, indices: list[int]) -> None:
        names = {self.model.spec.structures[i].name for i in indices}
        cells = [c.index for c in self.map.layout_data.cells if names & set(c.structures)]
        self.map.select(cells, emit=False)
        if len(indices) == 1:
            i = indices[0]
            cell = next((c for c in self.map.layout_data.cells
                         if self.model.spec.structures[i].name in c.structures), None)
            self.editor.show_structure(i, self.model.spec.structures[i], cell)

    def _map_selected(self, cells: set[int]) -> None:
        indices = self.model.structures_in(cells)
        self.table.select(indices)
        if len(indices) == 1:
            self._table_selected(indices)

    def _structure_edited(self, index: int, structure: Any) -> None:
        self.table.run(self.tr("edit structure"),
                       lambda: self.model.replace_structure(index, structure))

    def _experiment_edited(self, spec: Any) -> None:
        changes = {f: getattr(spec, f) for f in self.properties.editors}
        self.table.run(self.tr("edit experiment"), lambda: self.model.set_experiment(**changes))


class SubstrateWorkspace(QWidget):
    """Substrate plan: substrate settings, experiment spec files, map and the core's check."""

    def __init__(self, window: "SystemWindow", parent: QWidget | None = None):
        super().__init__(parent)
        self.window = window
        self.substrate: Any = None
        self.experiments: list[Any] = []
        self.info = QLabel(self.tr("no substrate plan"), self)
        self.info.setWordWrap(True)
        self.list = QListWidget(self)
        self.add_button = QPushButton(self.tr("+ Experiment spec…"), self)
        self.check_button = QPushButton(self.tr("Check layout"), self)
        self.result = QLabel(self.tr("Load a substrate plan to check it."), self)
        self.result.setWordWrap(True)
        self.map = LayoutMap(self)
        left = QVBoxLayout()
        left.addWidget(self.info)
        left.addWidget(QLabel(self.tr("Experiments"), self))
        left.addWidget(self.list, 1)
        left.addWidget(self.add_button)
        left.addWidget(self.check_button)
        left.addWidget(self.result)
        layout = QHBoxLayout(self)
        layout.addLayout(left, 1)
        layout.addWidget(self.map, 3)
        self.check_button.clicked.connect(self.check)

    def set_plan(self, substrate: Any, experiments: list[Any]) -> None:
        """Show a substrate and its ``SubstrateExperiment`` list."""
        self.substrate, self.experiments = substrate, list(experiments)
        from ..layout import plan_substrate_layout

        self.list.clear()
        for e in self.experiments:
            self.list.addItem(e.spec.name)
        self.info.setText(self.tr("Substrate {label}").format(label=getattr(substrate, "label", "")))
        try:
            self.map.set_substrate_layout(plan_substrate_layout(substrate, self.experiments))
        except Exception as exc:  # noqa: BLE001 - core message
            self.result.setText(f"{type(exc).__name__}: {exc}")
        self.check()
        self.window.update_header()

    def check(self) -> bool:
        """Run the core's ``check_layout``; show its message or the areas."""
        from ..substrate_plan import check_layout

        if self.substrate is None:
            return False
        try:
            areas = check_layout(self.substrate, self.experiments)
        except Exception as exc:  # noqa: BLE001 - the core lists every problem
            self.result.setText(str(exc))
            return False
        self.result.setText(self.tr("{n} experiment(s), no overlap, inside the drop.").format(
            n=len(areas)))
        return True


class SystemWindow(AppWindow):
    """The system GUI main window."""

    def __init__(self, **kwargs: Any):
        super().__init__(APP_NAME, "NanoFactory", logger="nanofactorysystem", **kwargs)
        self.backend = "disconnected"
        self.run_state = "idle"
        header = QWidget(self)
        header_layout = QHBoxLayout(header)
        self.header_label = QLabel(header)
        header_layout.addWidget(self.header_label, 1)
        self.connect_button = QPushButton(self.tr("Connect devices…"), header)
        self.connect_button.setToolTip(self.tr("Manual stage / laser control while no print runs "
                                               "(S-G3: the GUI starts disconnected)."))
        header_layout.addWidget(self.connect_button)
        self.system_worker = SystemWorker(self)
        self._device_dry_run = None
        self.tabs = QTabWidget(self)
        self.substrate_ws = SubstrateWorkspace(self)
        self.experiment_ws = ExperimentWorkspace(self)
        self.run_ws = RunPanel(lambda: self.experiment_ws.model.spec if self.experiment_ws.model else None,
                               lambda: self.operator, parent=self)
        self.run_ws.devices_connected = lambda: self.system_worker.connected
        self.run_ws.state_changed.connect(self._on_run_state)
        self.run_ws.structure_status.connect(self._on_structure_status)
        self.devices = DevicePanel(self.system_worker, lambda: self.run_ws.host.running)
        self.add_dock(self.devices, self.tr("Devices"), "devices")
        self.connect_button.clicked.connect(self.ask_connect)
        self.system_worker.done.connect(self._on_device_done)
        self.shutdown_hooks = [self.run_ws.shutdown, self._shutdown_devices,
                               lambda: self.results_ws.shutdown()]
        self._cell_status: dict = {}
        from .embedded import ResultsWorkspace

        self.results_ws = ResultsWorkspace(self)
        self.pages: dict[QWidget, QScrollArea] = {}
        for widget, title in ((self.substrate_ws, self.tr("Substrate")),
                              (self.experiment_ws, self.tr("Experiment")),
                              (self.run_ws, self.tr("Run")), (self.results_ws, self.tr("Results"))):
            self.pages[widget] = _scrolled(widget)
            self.tabs.addTab(self.pages[widget], title)
        self._devices_hidden_for_results = False
        self.tabs.currentChanged.connect(self._on_tab_changed)
        central = QWidget(self)
        layout = QVBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(header)
        layout.addWidget(self.tabs, 1)
        self.set_central(central)
        self.operator_changed.connect(lambda *_: self.update_header())
        first = self.file_menu.actions()[0]
        actions = []
        for text, slot, key in ((self.tr("&Open experiment spec…"), self.ask_open, QKeySequence.Open),
                                (self.tr("&Save experiment spec"), self.save, QKeySequence.Save),
                                (self.tr("Save experiment spec &as…"), self.ask_save_as, None)):
            action = QAction(text, self)
            if key:
                action.setShortcut(key)
            action.triggered.connect(slot)
            self.file_menu.insertAction(first, action)
            actions.append(action)
        self.save_action, self.save_as_action = actions[1], actions[2]
        self.file_menu.setToolTipsVisible(True)
        self.recent_requested.connect(self.open_spec)
        self.update_header()

    # -- devices (T197) ---------------------------------------------------------------------
    def ask_connect(self) -> None:
        from PySide6.QtWidgets import QInputDialog

        if self.system_worker.connected:
            self.disconnect_devices()
            return
        backend, ok = QInputDialog.getItem(self, self.tr("Connect devices"), self.tr("Backend"),
                                           ["DUMMY", "REAL"], 0, False)
        if ok:
            self.connect_devices(backend)

    def connect_devices(self, backend: str, *, user: str | None = None, objective: str | None = None,
                        ask=None) -> bool:
        """Open a ``System`` for manual control (DUMMY dry run or REAL after a confirmation)."""
        import contextlib

        from ..system import System

        if self.run_ws.host.running:
            self.show_status(self.tr("A print runs: the devices belong to it."))
            return False
        user = user or self.run_ws.user_edit.text().strip() or self.operator
        from ..experiment_spec import OBJECTIVE_DEFAULTS

        model = self.experiment_ws.model
        objective = objective or (model.spec.objective if model else "Zeiss 20x")
        z_max = (model.spec.z_max_um if model and model.spec.z_max_um else None)             or OBJECTIVE_DEFAULTS[objective].z_max_um
        sys_args = {"controller": {"zMax": float(z_max)}}  # the z limit of the objective (safety)
        # System reads the DHM switch only from its runtime arguments; take it from the config
        # (``dhm.usage``) so a lab PC without a DHM connects without one (T282)
        from ..config import sysConfig

        if "usage" in sysConfig.section("dhm"):
            sys_args["dhm"] = {"usage": bool(sysConfig.section("dhm")["usage"])}
        if backend == "REAL":
            ask = ask or (lambda q: QMessageBox.question(self, "NanoFactory", q) == QMessageBox.Yes)
            if not ask(self.tr("Connect to the REAL hardware (user {u}, {o})? Only after the lab check "
                               "with the maintainer.").format(u=user, o=objective)):
                return False
            factory = lambda: System(user, objective, **sys_args)  # noqa: E731
        else:
            from ..backends.dummy.dry_run import dry_run

            self._device_dry_run = contextlib.ExitStack()
            simulated = self._device_dry_run.enter_context(dry_run(user))
            factory = lambda: System(user, objective, backend=simulated.backend, **sys_args)  # noqa: E731
        if not self.system_worker.connect_system(factory):
            return False
        self._device_backend = backend
        self.connect_button.setText(self.tr("Disconnect devices"))
        return True

    def disconnect_devices(self) -> None:
        self.system_worker.disconnect_system()

    def _on_device_done(self, description: str, result) -> None:
        if description == "connect":
            self.backend = self._device_backend
            self.update_header()
            self.devices.read_position()
        elif description == "disconnect":
            if self._device_dry_run is not None:
                self._device_dry_run.close()
                self._device_dry_run = None
            self.backend = "disconnected"
            self.connect_button.setText(self.tr("Connect devices…"))
            self.update_header()

    def _shutdown_devices(self) -> None:
        self.system_worker.shutdown()
        if self._device_dry_run is not None:
            self._device_dry_run.close()
            self._device_dry_run = None

    def _on_structure_status(self, name: str, status: str) -> None:
        """Colour the cell of a structure in the experiment map by its run state (T195)."""
        model = self.experiment_ws.model
        if model is None or self.experiment_ws.map.layout_data is None:
            return
        base = name.split("_rep")[0]
        cell = next((c.index for c in self.experiment_ws.map.layout_data.cells
                     if name in c.structures or base in c.structures), None)
        if cell is not None:
            self._cell_status[cell] = status
            self.experiment_ws.map.set_cell_status(self._cell_status)

    def _on_run_state(self, backend: str, state: str) -> None:
        self.backend, self.run_state = backend, state
        self.update_header()

    def show_workspace(self, workspace: QWidget) -> None:
        """Make ``workspace`` (e.g. ``self.experiment_ws``) the current tab."""
        self.tabs.setCurrentWidget(self.pages[workspace])

    def current_workspace(self) -> QWidget:
        """The workspace of the current tab."""
        return self.tabs.currentWidget().widget()

    def _on_tab_changed(self, _index: int) -> None:
        """Results gets the width of the Devices dock; it comes back on the other tabs (T253)."""
        dock = self.docks.get("devices")
        if dock is None:
            return
        if self.current_workspace() is self.results_ws:
            if dock.isVisible() and not dock.isFloating():
                dock.hide()
                self._devices_hidden_for_results = True
        elif self._devices_hidden_for_results:
            dock.show()
            self._devices_hidden_for_results = False

    def _update_save_actions(self) -> None:
        """The save actions need a loaded experiment spec (T251)."""
        loaded = self.experiment_ws.model is not None
        tip = "" if loaded else self.tr("No experiment spec loaded: open one first (File ▸ Open experiment spec…).")
        for action in (self.save_action, self.save_as_action):
            action.setEnabled(loaded)
            action.setToolTip(tip or action.text().replace("&", ""))
            action.setStatusTip(tip)

    def update_header(self) -> None:
        """Substrate · experiment · operator · objective · backend · run state."""
        if hasattr(self, "save_action"):
            self._update_save_actions()
        model = self.experiment_ws.model
        spec = model.spec if model else None
        substrate = getattr(self.substrate_ws.substrate, "label", "–")
        dirty = " *" if model is not None and model.dirty else ""
        colour = {"disconnected": "#7f8c8d", "DUMMY": "#2980b9", "REAL": "#c0392b"}.get(self.backend,
                                                                                    "#7f8c8d")
        self.header_label.setText(
            f"Substrate {substrate} · Experiment {spec.name if spec else '–'}{dirty} · operator "
            f"{self.operator} · {spec.objective if spec else '–'} · "
            f"<b style='color:{colour}'>backend {self.backend}</b> · {self.run_state}")

    def open_spec(self, path: str | Path) -> SpecModel:
        """Load an experiment spec into the Experiment workspace."""
        model = SpecModel.load(path)
        self.experiment_ws.set_model(model)
        self.show_workspace(self.experiment_ws)
        self.add_recent(path)
        return model

    def ask_open(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, self.tr("Open experiment spec"), "",
                                              "Experiment specs (*.json)")
        if path:
            self._guard(self.open_spec, path)

    def save(self) -> None:
        if self.experiment_ws.model is not None:
            if self.experiment_ws.model.path is None:
                return self.ask_save_as()
            self._guard(self.experiment_ws.model.save)
            self.update_header()

    def ask_save_as(self) -> None:
        if self.experiment_ws.model is None:
            return
        path, _ = QFileDialog.getSaveFileName(self, self.tr("Save experiment spec"), "",
                                              "Experiment specs (*.json)")
        if path:
            self._guard(self.experiment_ws.model.save, path)
            self.update_header()

    def _guard(self, fn, *args):
        try:
            return fn(*args)
        except Exception as exc:  # noqa: BLE001 - shown, traceback in the log
            logging.getLogger("nanofactorysystem.gui").exception("action failed")
            QMessageBox.warning(self, "NanoFactory", str(exc))
            return None


def main(argv: list[str] | None = None) -> int:
    """Entry point ``nanofactory-gui``."""
    argv = list(sys.argv if argv is None else argv)
    app = QApplication.instance() or QApplication(argv)
    logging.basicConfig(level=logging.INFO)
    window = SystemWindow()
    window.show()
    return app.exec()
