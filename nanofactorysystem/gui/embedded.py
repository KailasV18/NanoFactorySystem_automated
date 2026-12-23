"""Embedded OffAxisHolo and MIRA views with a remote source (T199, GUI-E2).

Nothing is computed on the Work-PC: the OffAxisHolo views get a ``RemoteCompute`` in mode
``remote_only`` (every local reconstruction call raises), their images come from the DHM service
(live socket or frames sent with the request), and every display operation that needs computation
(demodulation, re-propagation, unwrapping, stability) is a preview request to the service
(DHMConnect DL-A12 / DL-C4). The MIRA Deviation Viewer only displays stored layer products here;
its "Compare" button is disabled (a remote MIRA call is a later todo, decision M-G6).

``offaxisholo.gui`` and ``mira.gui`` are imported only when present; without them the Results
workspace says which extra is missing (the system GUI runs without the optional extras).
"""

from __future__ import annotations

import importlib.util
from typing import Any, Optional

from PySide6.QtWidgets import (QFormLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QSpinBox,
                               QTabWidget, QVBoxLayout, QWidget)

__all__ = ["available", "ResultsWorkspace"]


def available() -> dict[str, bool]:
    """Which optional GUI packages can be embedded."""
    def has(name: str) -> bool:
        try:
            return importlib.util.find_spec(name) is not None
        except (ImportError, ValueError):
            return False

    return {"offaxisholo": has("offaxisholo.gui"), "mira": has("mira.gui"),
            "dhmconnect": has("dhmconnect.client")}


class ResultsWorkspace(QWidget):
    """Results workspace with the embedded DHM and evaluation views."""

    def __init__(self, parent: QWidget | None = None, *, packages: Optional[dict] = None):
        super().__init__(parent)
        self.packages = packages if packages is not None else available()
        self.client: Any = None
        self.controller: Any = None
        self.views: Any = None
        self.deviation: Any = None
        self.pump: Any = None
        self.tabs = QTabWidget(self)
        self.info = QLabel("", self)
        self.info.setWordWrap(True)
        layout = QVBoxLayout(self)
        layout.addWidget(self.info)
        layout.addWidget(self.tabs, 1)
        missing = [name for name, ok in self.packages.items() if not ok]
        if missing:
            self.info.setText(self.tr("Not installed, panels hidden: {m} (extras of offaxisholo / "
                                      "mira / dhmconnect).").format(m=", ".join(missing)))
        if self.packages.get("offaxisholo") and self.packages.get("dhmconnect"):
            self.tabs.addTab(self._build_dhm_tab(), self.tr("DHM (remote)"))
        if self.packages.get("mira"):
            self.tabs.addTab(self._build_evaluation_tab(), self.tr("Evaluation"))

    # -- DHM views ---------------------------------------------------------------------------
    def _build_dhm_tab(self) -> QWidget:
        from offaxisholo.gui.panels.views import ReconstructionViews

        tab = QWidget(self)
        self.host_edit = QLineEdit("192.168.22.2", tab)
        self.port_box = QSpinBox(tab)
        self.port_box.setRange(1, 65535)
        self.port_box.setValue(27183)
        self.connect_button = QPushButton(self.tr("Connect to the DHM service (observer)"), tab)
        self.dhm_status = QLabel(self.tr("not connected"), tab)
        form = QFormLayout()
        form.addRow(self.tr("Host"), self.host_edit)
        form.addRow(self.tr("Port"), self.port_box)
        row = QHBoxLayout()
        row.addLayout(form)
        row.addWidget(self.connect_button)
        self.views = ReconstructionViews(tab)
        policy = self.views.sizePolicy()
        policy.setRetainSizeWhenHidden(True)  # the tab keeps its layout while old images are hidden
        self.views.setSizePolicy(policy)
        layout = QVBoxLayout(tab)
        layout.addLayout(row)
        layout.addWidget(self.dhm_status)
        layout.addWidget(self.views, 1)
        self.connect_button.clicked.connect(self._connect_clicked)
        return tab

    def _connect_clicked(self) -> None:
        if self.client is not None:
            self.disconnect_service()
            return
        from dhmconnect.client import ClientConfig, DhmServiceClient
        import uuid

        config = ClientConfig(host=self.host_edit.text().strip(), command_port=self.port_box.value(),
                              client_id=f"nanofactory-gui-{uuid.uuid4().hex[:8]}", role="observer",
                              client_name="nanofactory-gui")
        client = DhmServiceClient(config)
        try:
            client.connect()
        except Exception as exc:  # noqa: BLE001 - shown
            self.dhm_status.setText(self.tr("No service reachable: {e}").format(e=exc))
            return
        self.attach(client)

    def disconnect_service(self) -> None:
        """Disconnect from the DHM service and stop live view."""
        self.shutdown()
        self.views.setVisible(False)
        self.dhm_status.setText(self.tr("disconnected from the DHM service"))
        self.connect_button.setText(self.tr("Connect to the DHM service (observer)"))

    def attach(self, client: Any, *, config: Any = None, live: bool = True) -> Any:
        """Use a connected DHMConnect client: remote-only compute, live frames from the service."""
        from offaxisholo.gui.compute import make_compute
        from offaxisholo.gui.controller import ReconstructionController

        self.client = client
        compute = make_compute("remote_only", client.previews)
        self.controller = ReconstructionController(compute, self)
        self.controller.display_ready.connect(self.views.show_display)
        self.controller.failed.connect(self.dhm_status.setText)
        if config is not None:
            self.controller.set_config(config)
        if live:
            from nfqt.live import FramePump
            from offaxisholo.gui.sources import LiveSource

            self.pump = FramePump(LiveSource(client), max_fps=10, parent=self)
            self.pump.frame.connect(self.controller.set_live_frame)
            self.pump.stale.connect(self._on_live_stale)
            self.pump.fresh.connect(self._show_connected)
            self.pump.start()
        self.connect_button.setText(self.tr("Disconnect from the DHM service"))
        self._show_connected()
        return self.controller

    def _show_connected(self) -> None:
        self.views.setVisible(True)
        config = self.client.config
        self.dhm_status.setText(self.tr("connected to {host}:{port} (observer)").format(
            host=config.host, port=config.command_port))

    def _on_live_stale(self, age_s: float) -> None:
        """Hide the old images and say why: live mode or the service stopped, or the connection is lost."""
        self.views.setVisible(False)
        self.dhm_status.setText(self.tr("no new images for {s:.0f} s, old images hidden (live mode "
                                        "stopped or connection lost)").format(s=age_s))

    # -- evaluation --------------------------------------------------------------------------
    def _build_evaluation_tab(self) -> QWidget:
        from mira.gui.panels.deviation import DeviationViewer

        self.deviation = DeviationViewer(parent=self)
        self.deviation.compare_button.setEnabled(False)
        self.deviation.compare_button.setToolTip(self.tr("Comparisons run on the DHM service; the "
                                                         "Work-PC only displays stored results."))
        # T253: say why the deviation stays empty here instead of showing bare axes
        self.deviation.deviation_view.placeholder_item.setText(
            self.tr("No comparison here: comparisons run on the DHM service"))
        return self.deviation

    def show_layer(self, path: Any, group_id: str) -> None:
        """Display a stored layer product of an experiment file (no computation)."""
        from mira.gui.data import load_layer

        self.deviation.set_data(product=load_layer(path, group_id))

    def shutdown(self) -> None:
        """Stop live view, compute worker and client."""
        if self.pump is not None:
            self.pump.stop(close_subscription=True)
        if self.controller is not None:
            # a late error of the old connection must not overwrite the status of the new one
            self.controller.failed.disconnect(self.dhm_status.setText)
            self.controller.shutdown()
        if self.client is not None:
            try:
                self.client.close()
            except Exception:  # noqa: BLE001
                pass
        self.pump = self.controller = self.client = None
