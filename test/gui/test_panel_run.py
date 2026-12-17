"""Run view (T195): start on the dummy backend, events, pause / abort, questions, REAL confirmation."""

import pytest

from nanofactorysystem.aerobasic.programs.drawings.lines import Rectangle3D
from nanofactorysystem.devices.coordinate_system import Point2D, Point3D
from nanofactorysystem.experiment_spec import ExperimentSpec, StructureSpec
from nanofactorysystem.gui.panels.run import RunPanel, parse_resin_edges

EDGES = "5720, 22330; -3333, 22420; 1660, 17212; 1200, 27190"


def _spec():
    rect = Rectangle3D(Point3D(0, 0, -1), 20, 20, 2, hatch_size=2.0, slice_size=1.0, velocity=1000,
                       acceleration=500)
    return ExperimentSpec(name="gui_run", objective="Zeiss 20x", center=Point2D(1310, 19500),
                          grid=(1, 2), skip_corner=True,
                          structures=[StructureSpec("a", rect, axes="XYZ"),
                                      StructureSpec("b", rect, axes="XYZ")])


def test_parse_resin_edges():
    assert parse_resin_edges(EDGES)[1] == [-3333.0, 22420.0]
    with pytest.raises(ValueError):
        parse_resin_edges("1, 2; 3, 4")


def _panel(qtbot, answers=None):
    import matplotlib
    matplotlib.use("Agg")
    asked = []
    panel = RunPanel(_spec, lambda: "HR",
                     ask=lambda q: asked.append(q) or (True if answers is None else answers(q)))
    qtbot.addWidget(panel)
    panel.edges_edit.setText(EDGES)
    return panel, asked


def test_layer_and_part_overview_from_events(qtbot):
    """T254: structure i / n, layer j / N, part k / m with its line, and the parts of the layer."""
    from nanofactorysystem.run_control import RunEvent

    panel, _ = _panel(qtbot)
    panel._on_event(RunEvent("structure_started", structure="a", done=0, total=2))
    panel._on_event(RunEvent("layer_started", structure="a", layer_id=7, done=3, total=10))
    for state, line in (("running", 0), ("running", 500), ("done", 1000)):
        panel._on_event(RunEvent("part_progress", structure="a", layer_id=7, done=1, total=3,
                                 data={"part": "p1.pgm", "line": line, "lines": 1000, "state": state}))
    panel._on_event(RunEvent("part_progress", structure="a", layer_id=7, done=2, total=3,
                             data={"part": "p2.pgm", "line": 250, "lines": 1000, "state": "running"}))
    assert panel.status_label.text() == "Structure 1/2 a · layer 7 (3/10) · part 2/3, line 250 / 1000 (25 %)"
    rows = [panel.parts_list.item(i).text() for i in range(panel.parts_list.count())]
    assert rows == ["part 1/3 p1.pgm: done, line 1000 / 1000 (100 %)",
                    "part 2/3 p2.pgm: running, line 250 / 1000 (25 %)", "part 3/3: waiting"]
    events = [panel.events_list.item(i).text() for i in range(panel.events_list.count())]
    assert not any("part_progress" in t for t in events)  # progress never floods the event list
    panel._on_event(RunEvent("part_progress", structure="a", layer_id=7, done=2, total=3,
                             data={"part": "p2.pgm", "line": 300, "lines": 1000, "state": "failed"}))
    assert "failed" in panel.parts_list.item(1).text()
    assert "part_progress" in panel.events_list.item(panel.events_list.count() - 1).text()
    panel._on_event(RunEvent("layer_started", structure="a", layer_id=8, done=4, total=10))
    assert panel.parts_list.count() == 0 and panel.status_label.text() == "Structure 1/2 a · layer 8 (4/10)"


@pytest.mark.slow
def test_dummy_run_shows_progress_and_answers_questions(qtbot):
    panel, asked = _panel(qtbot)
    states = []
    panel.state_changed.connect(lambda b, s: states.append((b, s)))
    assert panel.start()
    assert not panel.start_button.isEnabled() and panel.stop_button.isEnabled()
    with qtbot.waitSignal(panel.host.finished, timeout=120000) as blocker:
        pass
    assert blocker.args == ["finished"]
    assert asked[0] == "Run plane fitting?" and "FINAL STEP" in asked[-1]
    assert panel.progress.value() == 2 and "finished" in panel.status_label.text()
    items = [panel.events_list.item(i).text() for i in range(panel.events_list.count())]
    assert any("structure_started a" in t for t in items) and any("run_finished" in t for t in items)
    # T254: the parts of the last layer arrived from the runner and are done
    assert panel.parts_list.count() >= 1 and "done" in panel.parts_list.item(0).text()
    assert states[0] == ("DUMMY", "running") and states[-1][1] == "finished"
    assert panel.start_button.isEnabled()


@pytest.mark.slow
def test_pause_then_abort_after_layer(qtbot):
    panel, _ = _panel(qtbot)

    def steer(event):
        if event.kind == "structure_started" and event.structure == "a":
            panel.pause_button.click()
        if event.kind == "paused":
            assert panel.resume_button.isEnabled()
            panel.abort_layer_button.click()

    panel.host.event.connect(steer)
    panel.start()
    with qtbot.waitSignal(panel.host.finished, timeout=120000) as blocker:
        pass
    assert blocker.args == ["aborted"] and panel.state == "aborted"
    assert panel.restart_button.isEnabled() and panel.last_folder.endswith("gui_run")
    panel.host.event.disconnect(steer)
    assert panel.restart()
    with qtbot.waitSignal(panel.host.finished, timeout=120000) as blocker:
        pass
    assert blocker.args == ["finished"]
    from nanofactorysystem.storage import ExperimentStore

    record = ExperimentStore.open(panel.last_folder).read()
    assert record.status == "finished" and all(s.status == "printed" for s in record.structures)


def test_start_refuses_without_operator_edges_or_spec(qtbot):
    panel = RunPanel(lambda: None, lambda: "HR", ask=lambda q: True)
    qtbot.addWidget(panel)
    assert not panel.start() and "experiment spec" in panel.status_label.text()
    panel = RunPanel(_spec, lambda: "", ask=lambda q: True)
    qtbot.addWidget(panel)
    assert not panel.start() and "operator" in panel.status_label.text()
    panel = RunPanel(_spec, lambda: "HR", ask=lambda q: True)
    qtbot.addWidget(panel)
    panel.edges_edit.setText("1, 2")
    assert not panel.start() and "four resin edge" in panel.status_label.text()


def test_real_backend_needs_confirmation(qtbot):
    panel, asked = _panel(qtbot, answers=lambda q: False)
    panel.backend_box.setCurrentText("REAL")
    assert not panel.start()
    assert "REAL hardware" in asked[0] and panel.state == "idle"


@pytest.mark.slow
def test_window_colours_cells_estimates_and_closing_ends_the_run(qtbot, tmp_path):
    import matplotlib
    matplotlib.use("Agg")
    from PySide6.QtCore import QSettings

    from nanofactorysystem.gui.app import SystemWindow
    from nanofactorysystem.gui.models import SpecModel

    win = SystemWindow(session_path=tmp_path / "s.json",
                       settings=QSettings(str(tmp_path / "s.ini"), QSettings.IniFormat))
    qtbot.addWidget(win)
    win.set_operator("HR")
    win.open_spec(SpecModel(_spec()).save(tmp_path / "spec.json"))
    run = win.run_ws
    run.ask = lambda q: True
    run.edges_edit.setText(EDGES)
    estimates = []
    run.host.event.connect(lambda e: estimates.append(run.remaining_estimate_s())
                           if e.kind == "structure_finished" else None)
    assert run.start()
    assert "backend DUMMY" in win.header_label.text()
    with qtbot.waitSignal(run.host.finished, timeout=120000):
        pass
    statuses = win.experiment_ws.map.cell_status
    assert sorted(statuses.values()) == ["printed", "printed"]
    assert estimates[0] is not None and estimates[-1] == 0
    # closing during a run ends it after the current layer (S-G9 version 0, P2)
    run.host.event.connect(lambda e: win.close() if e.kind == "layer_started" else None)
    run.start()
    qtbot.waitUntil(lambda: not run.host.running, timeout=120000)
    assert run.host.runner.reason in ("aborted", "finished")


def test_a_failed_run_shows_its_cause(qtbot):
    """Regression: the panel said only "Run ended: failed"; the cause was in the log traceback."""
    panel, _ = _panel(qtbot)
    panel.edges_edit.setText("55720, 22330; 46667, 22420; 51660, 17212; 51200, 27190")  # far away
    assert panel.start()
    with qtbot.waitSignal(panel.host.finished, timeout=120000):
        pass
    qtbot.waitUntil(lambda: "outside the resin drop" in panel.status_label.text(), timeout=5000)
    assert panel.status_label.text().startswith("Run ended: failed")
