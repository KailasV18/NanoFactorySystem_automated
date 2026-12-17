"""Findings of the GUI review of 2026-12-17 (offscreen): T251 save actions, T252 log, T253 Results."""

import pytest
from PySide6.QtCore import QSettings

from nanofactorysystem.gui.app import SystemWindow
from nanofactorysystem.gui.embedded import available
from nanofactorysystem.gui.models import SpecModel


def _window(qtbot, tmp_path):
    win = SystemWindow(session_path=tmp_path / "session.json",
                       settings=QSettings(str(tmp_path / "s.ini"), QSettings.IniFormat))
    qtbot.addWidget(win)
    return win


def test_save_actions_need_a_loaded_spec(qtbot, tmp_path, chain_spec):
    """T251: greyed out with a reason while no spec is loaded, enabled after opening one."""
    win = _window(qtbot, tmp_path)
    for action in (win.save_action, win.save_as_action):
        assert not action.isEnabled()
        assert "No experiment spec loaded" in action.toolTip()
    assert win.file_menu.toolTipsVisible()
    win.open_spec(SpecModel(chain_spec).save(tmp_path / "rect.json"))
    for action in (win.save_action, win.save_as_action):
        assert action.isEnabled() and "No experiment spec" not in action.toolTip()


def test_log_keeps_its_lines_although_the_workspaces_need_height(qtbot, tmp_path):
    """T252: the workspaces scroll, so the central area does not squeeze the log dock."""
    win = _window(qtbot, tmp_path)
    win.resize(1280, 700)
    win.show()
    qtbot.waitExposed(win)
    assert win.centralWidget().minimumSizeHint().height() < 250
    for workspace in (win.substrate_ws, win.experiment_ws, win.run_ws, win.results_ws):
        assert win.pages[workspace].widget() is workspace
    dock = win.log_dock
    line = dock.text.fontMetrics().lineSpacing()
    qtbot.waitUntil(lambda: dock.text.height() // line >= dock.START_LINES - 1, timeout=3000)
    assert dock.filter_box.count() == 3  # level filter of nfqt Q8
    win.show_workspace(win.run_ws)
    assert win.current_workspace() is win.run_ws


@pytest.mark.skipif(not available()["mira"], reason="mira.gui needed")
def test_results_views_get_the_width_and_the_devices_dock_comes_back(qtbot, tmp_path):
    """T253: no image view of the Evaluation tab is squeezed below the viewer's minimum."""
    from mira.gui.panels.deviation import DeviationViewer

    win = _window(qtbot, tmp_path)
    win.resize(1900, 1000)
    win.show()
    qtbot.waitExposed(win)
    devices = win.docks["devices"]
    assert devices.isVisible()
    win.show_workspace(win.results_ws)
    results = win.results_ws
    results.tabs.setCurrentWidget(results.deviation)
    assert not devices.isVisible()
    viewer = results.deviation
    qtbot.waitUntil(lambda: all(v.width() >= DeviationViewer.VIEW_MIN_WIDTH_PX - 1 for v in (
        viewer.target_view, viewer.measured_view, viewer.deviation_view)), timeout=3000)
    assert "DHM service" in viewer.deviation_view.placeholder_item.toPlainText()
    win.show_workspace(win.run_ws)
    assert devices.isVisible()
