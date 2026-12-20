"""Stage and laser panels (T197) on the dummy backend: confirmation, queue of one, run lock."""

import pytest

from nanofactorysystem.gui.panels.devices import DevicePanel
from nanofactorysystem.gui.workers import SystemWorker


@pytest.fixture
def connected(qtbot, dummy_system_factory, dummy_backend):
    worker = SystemWorker()
    worker.connect_system(dummy_system_factory)
    assert worker.wait_idle()
    assert worker.connected
    yield worker, dummy_backend
    worker.shutdown()


def _panel(qtbot, worker, *, answer=True, running=False):
    asked = []
    panel = DevicePanel(worker, lambda: running, ask=lambda q: asked.append(q) or answer)
    qtbot.addWidget(panel)
    return panel, asked


def test_moves_need_confirmation_and_show_reported_positions(qtbot, connected):
    worker, backend = connected
    panel, asked = _panel(qtbot, worker)
    assert panel.stage_box.isEnabled() and panel.laser_on_button.isEnabled()
    assert panel.read_position() and worker.wait_idle()
    qtbot.waitUntil(lambda: panel.positions != {}, timeout=5000)
    start = dict(panel.positions)
    panel.step_box.setValue(25.0)
    assert panel.jog("x", +1) and worker.wait_idle()
    qtbot.waitUntil(lambda: panel.positions.get("x") != start["x"], timeout=5000)
    assert panel.positions["x"] == pytest.approx(start["x"] + 25.0, abs=1e-3)
    assert "Move X by +25.000" in asked[-1]
    for axis, value in (("x", start["x"]), ("y", start["y"] + 10.0), ("z", start["z"])):
        panel.target_boxes[axis].setValue(value)
    assert panel.move_to_target() and worker.wait_idle()
    qtbot.waitUntil(lambda: abs(panel.positions["y"] - (start["y"] + 10.0)) < 1e-3, timeout=5000)
    assert panel.position_labels["y"].text() == f"{start['y'] + 10.0:.3f}"


def test_refused_answer_running_print_and_busy_queue(qtbot, connected):
    worker, backend = connected
    panel, asked = _panel(qtbot, worker, answer=False)
    assert not panel.jog("x", +1) and not panel.set_power()
    panel_run, _ = _panel(qtbot, worker, running=True)
    assert not panel_run.jog("x", +1) and "print runs" in panel_run.message.text()
    import threading

    gate = threading.Event()
    assert worker.submit("block", lambda s: gate.wait(5))
    panel_ok, _ = _panel(qtbot, worker)
    assert not panel_ok.read_position() and "Busy" in panel_ok.message.text()
    panel_ok.laser_off()  # never refused: runs right after the blocking command
    gate.set()
    assert worker.wait_idle()


def test_laser_power_on_and_off(qtbot, connected):
    worker, backend = connected
    panel, asked = _panel(qtbot, worker)
    panel.power_box.setValue(0.5)
    assert panel.set_power() and worker.wait_idle()
    assert panel.laser_on() and worker.wait_idle()
    assert "Switch the laser ON at 0.500 mW" in asked[-1]
    panel.laser_off()
    assert worker.wait_idle()
    assert "laser off" in panel.message.text()


def test_not_connected(qtbot):
    worker = SystemWorker()
    panel, _ = _panel(qtbot, worker)
    # greyed out while disconnected, except LASER OFF
    assert not panel.stage_box.isEnabled() and not panel.laser_on_button.isEnabled()
    assert not panel.power_button.isEnabled() and panel.laser_off_button.isEnabled()
    assert not panel.jog("x", 1) and "Connect" in panel.message.text()
    panel.laser_off()
    assert "not connected" in panel.message.text()
    worker.shutdown()


def test_window_connects_dummy_devices_and_locks_the_run(qtbot, tmp_path):
    from PySide6.QtCore import QSettings

    from nanofactorysystem.gui.app import SystemWindow

    win = SystemWindow(session_path=tmp_path / "s.json",
                       settings=QSettings(str(tmp_path / "s.ini"), QSettings.IniFormat))
    qtbot.addWidget(win)
    win.set_operator("Test")
    assert not win.connect_devices("REAL", ask=lambda q: False)
    assert win.connect_devices("DUMMY")
    qtbot.waitUntil(lambda: win.backend == "DUMMY", timeout=20000)
    assert "backend DUMMY" in win.header_label.text()
    qtbot.waitUntil(lambda: win.devices.positions != {}, timeout=10000)
    assert win.devices.position_labels["x"].text() != "–" and win.devices.stage_box.isEnabled()
    win.run_ws.edges_edit.setText("5720, 22330; -3333, 22420; 1660, 17212; 1200, 27190")
    assert not win.run_ws.start()  # no spec, and the devices are connected
    win.disconnect_devices()
    qtbot.waitUntil(lambda: win.backend == "disconnected", timeout=20000)
    qtbot.waitUntil(lambda: not win.devices.stage_box.isEnabled(), timeout=5000)
    # no stale positions after disconnecting (T229 a)
    assert win.devices.positions == {} and win.devices.position_labels["x"].text() == "–"
    win.close()


def test_window_connects_without_dhm_when_the_config_switches_it_off(qtbot, tmp_path):
    """``dhm.usage = false`` in the config: no DHM is opened (T282)."""
    from PySide6.QtCore import QSettings

    from nanofactorysystem.config import DEFAULT_CONFIG, use_config
    from nanofactorysystem.gui.app import SystemWindow

    config = {**DEFAULT_CONFIG, "dhm": {"usage": False}}  # no host / port: a DHM open would fail
    with use_config(config):
        win = SystemWindow(session_path=tmp_path / "s.json",
                           settings=QSettings(str(tmp_path / "s.ini"), QSettings.IniFormat))
        qtbot.addWidget(win)
        win.set_operator("Test")
        assert win.connect_devices("DUMMY")
        qtbot.waitUntil(lambda: win.backend == "DUMMY", timeout=20000)
        assert win.system_worker.system.dhm is None
        win.disconnect_devices()
        qtbot.waitUntil(lambda: win.backend == "disconnected", timeout=20000)
        win.close()
