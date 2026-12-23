"""Embedded OffAxisHolo / MIRA views (T199): remote only, nothing computed in the GUI process."""

import numpy as np
import pytest

from nanofactorysystem.gui.embedded import ResultsWorkspace, available


def test_runs_without_the_optional_extras(qtbot):
    ws = ResultsWorkspace(packages={"offaxisholo": False, "mira": False, "dhmconnect": False})
    qtbot.addWidget(ws)
    assert ws.tabs.count() == 0 and "panels hidden" in ws.info.text()


def test_no_reconstruction_or_registration_in_the_gui_process(qtbot, monkeypatch):
    if not all(available().values()):
        pytest.skip("offaxisholo.gui, mira.gui and dhmconnect needed")
    pytest.importorskip("zmq")
    from dhmconnect.testing import InProcessService

    import offaxisholo.realtime as realtime
    import offaxisholo.realtime.preview as preview
    import mira.api
    import mira.register

    def forbidden(*args, **kwargs):
        raise AssertionError("computation in the GUI process (Work-PC configuration)")

    for module, name in ((preview, "demod_preview"), (realtime, "reconstruct_frames"),
                         (mira.register, "register_pair"), (mira.api, "evaluate_layer")):
        monkeypatch.setattr(module, name, forbidden)

    with InProcessService(shape=(64, 64), previews=True) as svc:
        with svc.client() as client:
            client.configure("sim", svc.parameter_set())
            client.acquire_background(4).wait(30.0)
            frames = np.stack([f.image for f in svc.gateway.grab(2)])
            from offaxisholo.config.parameter_set import to_realtime_config

            ps = svc.parameter_set()
            ps["reconstruction"]["mask"]["size_px"] = 8
            ps["reconstruction"]["crop_px"] = 64
            ps["camera"]["roi_shape_px"] = [64, 64]
            config = to_realtime_config(ps, size=64, order=(-16, -16))
            ws = ResultsWorkspace()
            qtbot.addWidget(ws)
            assert [ws.tabs.tabText(i) for i in range(ws.tabs.count())] == ["DHM (remote)", "Evaluation"]
            assert not ws.deviation.compare_button.isEnabled()
            controller = ws.attach(client, config=config, live=False)
            from offaxisholo.gui.sources import ArraySource

            with qtbot.waitSignal(controller.display_ready, timeout=20000) as blocker:
                controller.set_source(ArraySource(frames))
            assert blocker.args[0].meta.get("remote") is True
            with pytest.raises(Exception, match="remote_only"):
                controller.compute.calibrate_order(list(frames), 10.0)
            ws.controller.shutdown()
            ws.controller = None


def test_status_line_reports_a_lost_and_a_returning_live_stream(qtbot):
    """The status must not stay "connected" over a frozen image when the service stops."""
    if not all(available().values()):
        pytest.skip("offaxisholo.gui, mira.gui and dhmconnect needed")
    pytest.importorskip("zmq")
    from dhmconnect.testing import InProcessService

    def go_live(service):
        with service.client("controller") as controller:
            controller.configure("sim", service.parameter_set())
            controller.acquire_background(4).wait(30.0)
            controller.live_start(max_rate_hz=10, binning=1, outputs=["hologram"])

    ws = ResultsWorkspace()
    qtbot.addWidget(ws)
    try:
        with InProcessService(shape=(64, 64), previews=True) as service:
            port = service.port
            go_live(service)
            ws.host_edit.setText("127.0.0.1")
            ws.port_box.setValue(port)
            ws.connect_button.click()
            qtbot.waitUntil(lambda: ws.pump.frames_shown > 0, timeout=10000)
            assert ws.dhm_status.text().startswith("connected")

        qtbot.waitUntil(lambda: "no new images" in ws.dhm_status.text(), timeout=10000)
        assert ws.views.isHidden()  # no old image that looks live

        with InProcessService(shape=(64, 64), previews=True, command_port=port) as service:
            go_live(service)
            old_pump = ws.pump
            ws.connect_button.click()   # disconnect
            assert ws.client is None and not old_pump._timer.isActive()
            ws.connect_button.click()  # reconnect to the service
            qtbot.waitUntil(lambda: ws.pump.frames_shown > 0, timeout=10000)
            assert ws.dhm_status.text().startswith("connected") and not ws.views.isHidden()
    finally:
        ws.shutdown()


def test_the_button_disconnects_and_leaves_the_service_running(qtbot):
    """After connecting, the same button disconnects this observer only."""
    if not all(available().values()):
        pytest.skip("offaxisholo.gui, mira.gui and dhmconnect needed")
    pytest.importorskip("zmq")
    from dhmconnect.testing import InProcessService

    ws = ResultsWorkspace()
    qtbot.addWidget(ws)
    with InProcessService(shape=(64, 64), previews=True) as service:
        ws.host_edit.setText("127.0.0.1")
        ws.port_box.setValue(service.port)
        ws.connect_button.click()
        assert ws.connect_button.text().startswith("Disconnect")
        assert ws.dhm_status.text() == f"connected to 127.0.0.1:{service.port} (observer)"
        ws.connect_button.click()
        assert ws.client is None and ws.views.isHidden()
        assert ws.connect_button.text().startswith("Connect")
        assert ws.dhm_status.text() == "disconnected from the DHM service"
        with service.client("other") as other:  # the service still answers
            assert other.status()["state"]
