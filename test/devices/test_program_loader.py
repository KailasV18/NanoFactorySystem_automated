"""Tests for the library program loader, the memory budget and the single-task add-ahead runner (T129, T132)."""
from pathlib import Path

import pytest

from nanofactorysystem.aerobasic.ascii import AerotechAsciiInterface, TaskFailedError
from nanofactorysystem.aerobasic.constants.tasks import TaskState
from nanofactorysystem.backends.dummy import FakeA3200Transport, SimulatedWorld
from nanofactorysystem.backends.dummy.loader import DummyLoader
from nanofactorysystem.devices.aerotech import loader as loader_module
from nanofactorysystem.devices.aerotech.loader import (MemoryBudget, ProgramLoadError, ProgramRunError, ProgramRunner,
                                                       last_statement_line, max_part_lines)


@pytest.fixture
def world():
    return SimulatedWorld(seed=0)


@pytest.fixture
def transport(world):
    return FakeA3200Transport(world)


@pytest.fixture
def api(transport):
    api = AerotechAsciiInterface(transport_factory=lambda: transport)
    api.connect()
    return api


@pytest.fixture
def low_memory_use(monkeypatch):
    """ The PC uses 4 GB, whatever machine runs the tests. """

    monkeypatch.setattr(loader_module, "used_memory_gb", lambda: 4.0)


def layer_parts(folder: Path, n_layers: int, n_parts: int, lines: int = 5) -> list[tuple[int, list[Path]]]:
    items = []
    for layer in range(n_layers):
        parts = []
        for k in range(n_parts):
            path = folder / f"program_rect.{layer:03d}.part{k + 1:03d}.pgm"
            path.write_text("".join(f"LINEAR X{i} F1\n" for i in range(lines)) + "END PROGRAM\n")
            parts.append(path)
        items.append((layer, parts))
    return items


def runner(transport, api, tmp_path, **kwargs):
    return ProgramRunner(DummyLoader(transport), api, kwargs.pop("budget", MemoryBudget(budget_gb=1e6)),
                         exec_dir=tmp_path / "exec", poll_s=0.0, **kwargs)


def test_memory_budget():
    budget = MemoryBudget(budget_gb=22, reserve_gb=3, kb_per_line=19.7, safety=1.2)

    assert budget.peak_gb(400_000) == pytest.approx(400_000 * 19.7 * 1.2 / 1024 ** 2)
    # 22 - 3 - 8.8 GB in use (lab session 1) leaves about 450 000 lines
    assert 440_000 < budget.max_lines(8.8) < 460_000
    assert budget.part_lines(8.8) == 450_000
    assert budget.fits(400_000, 8.8) and not budget.fits(600_000, 8.8)
    with pytest.raises(ProgramLoadError, match="no room"):
        budget.max_lines(19.5)
    assert max_part_lines(budget, 19.5) == 10_000


def test_last_statement_line(tmp_path):
    path = tmp_path / "p.pgm"
    path.write_text("A\nB\nEND PROGRAM\n\n\n")

    assert last_statement_line(path) == 3


def test_parts_run_on_task_1_with_add_ahead(tmp_path, transport, api, world, low_memory_use):
    # T132 decision (b): every part runs on task 1; task 2 (untuned parameters) is never used
    items = layer_parts(tmp_path, n_layers=2, n_parts=3)
    done = []

    records = runner(transport, api, tmp_path).run(items, done.append)

    assert len(world.calllog.filter(device="loader", call="add")) == 6
    assert [c.args[0] for c in world.calllog.filter(device="loader", call="associate")] == [1] * 6
    assert done == [0, 1]
    assert [r.task for r in records] == [1] * 6
    assert all(r.last_line == 6 for r in records)
    assert 2 not in world.tasks or world.task(2).program_path is None
    # Every program was removed under its loaded name and the execution copies are gone
    assert transport.loaded_programs == {} and transport.unknown_removals == []
    assert not list((tmp_path / "exec").iterdir())
    runs = world.calllog.filter(device="program")
    assert len(runs) == 6 and all(run.result["not_simulated"] == 0 for run in runs)


def test_a_program_left_on_task_1_is_stopped_before_the_first_part(tmp_path, transport, api, world,
                                                                     low_memory_use):
    # T222 (lab 2026-12-04): the z-line program of the plane fit stays associated with task 1
    # (program_complete); A3200ProgramAssociate refuses until the task is stopped
    zline = tmp_path / "__zline__.pgm"
    zline.write_text("DWELL 0.1\n")
    transport._program_load(1, str(zline), True)
    transport._program_start(1)
    assert world.task(1).state == TaskState.program_complete.value
    items = layer_parts(tmp_path, n_layers=1, n_parts=2)

    runner(transport, api, tmp_path).run(items)

    assert [c.result["ok"] for c in world.calllog.filter(device="loader", call="associate")] == [True, True]
    assert len([r for r in world.calllog.filter(device="program") if "nfs_" in r.call]) == 2


def test_next_part_is_compiled_while_the_current_one_runs(tmp_path, transport, api, world, low_memory_use):
    items = layer_parts(tmp_path, n_layers=1, n_parts=2)
    events = []
    loader = DummyLoader(transport)
    for method in ("add_async", "associate", "start", "remove"):
        original = getattr(loader, method)
        setattr(loader, method, (lambda name, call: lambda *args: (events.append(name), call(*args))[1])(method, original))

    ProgramRunner(loader, api, MemoryBudget(budget_gb=1e6), exec_dir=tmp_path / "exec", poll_s=0.0).run(items)

    # Part 2 is compiled without a task right after part 1 started; when part 1 has completed it is removed and
    # part 2 is associated with task 1 and started
    assert events == ["add_async", "associate", "start", "add_async", "remove", "associate", "start", "remove"]


def test_associate_failure_stops_and_cleans_up(tmp_path, transport, api, world, low_memory_use):
    items = layer_parts(tmp_path, n_layers=2, n_parts=1)
    run = runner(transport, api, tmp_path)
    original = run.loader.associate
    calls = []

    def associate(task_id, name):
        calls.append(name)
        if len(calls) == 2:
            raise TaskFailedError(f"A3200ProgramAssociate({task_id}, {name}) failed: simulated")
        original(task_id, name)

    run.loader.associate = associate

    with pytest.raises(ProgramRunError, match="Could not associate .* with task 1: .*simulated") as error:
        run.run(items)

    assert error.value.key == 1 and len(run.records) == 1
    assert transport.loaded_programs == {} and not list((tmp_path / "exec").iterdir())


def test_execution_names_are_unique_across_runners(tmp_path, transport, api, low_memory_use):
    # A restart prints the same layer again from a new process; a name left added must not collide
    items = layer_parts(tmp_path, n_layers=1, n_parts=1)
    names = []
    for _ in range(2):
        run = runner(transport, api, tmp_path)
        original = run.loader.add_async
        run.loader.add_async = lambda path, original=original: (names.append(Path(path).name), original(path))[1]
        run.run(items)

    assert names[0] != names[1] and all(name.startswith("nfs_") and "program_rect.000.part001" in name
                                         for name in names)


def test_task_error_stops_and_cleans_up(tmp_path, transport, api, world, low_memory_use):
    items = layer_parts(tmp_path, n_layers=2, n_parts=2)
    transport.program_error_next(error_code=42, running_polls=1)
    done = []

    # The message carries the decoded task error code (lab session 3: the cause was not visible without it)
    with pytest.raises(ProgramRunError, match=r"ended in state error at line \d+: 42: Simulated error 42") as error:
        runner(transport, api, tmp_path).run(items, done.append)

    assert error.value.key == 0 and done == []
    # The failed part and the part compiled ahead are removed, the task is stopped
    assert transport.loaded_programs == {}
    assert world.task(1).state == 2


def test_early_end_is_a_failure(tmp_path, transport, api, low_memory_use):
    items = layer_parts(tmp_path, n_layers=1, n_parts=2)
    transport.program_incomplete_next(2)

    with pytest.raises(ProgramRunError, match="ended early: .* line 2 of 6") as error:
        runner(transport, api, tmp_path).run(items)
    assert transport.loaded_programs == {}
    # Where the layer stopped, for the continuation behind the stop (T178)
    assert error.value.part == items[0][1][0] and error.value.line == 2


def test_early_end_reports_task_status_and_axis_faults(tmp_path, transport, api, low_memory_use):
    """T174: an early end names the task status and the axis faults like a task error."""
    items = layer_parts(tmp_path, n_layers=1, n_parts=1)
    transport.program_incomplete_next(2)
    original = transport._axis_item

    def axis_item(name, item):
        if name == "X" and item == "AxisFault":
            return "2"  # OverCurrent, as in the DOE print of 2026-11-28 (T171)
        return original(name, item)

    transport._axis_item = axis_item
    with pytest.raises(ProgramRunError, match=r"ended early: .*status0 .*axis faults: X .*\(2\)"):
        runner(transport, api, tmp_path).run(items)


def test_early_end_without_axis_fault_says_so(tmp_path, transport, api, low_memory_use):
    items = layer_parts(tmp_path, n_layers=1, n_parts=1)
    transport.program_incomplete_next(2)
    with pytest.raises(ProgramRunError, match=r"ended early: .*status0 .*no axis fault"):
        runner(transport, api, tmp_path).run(items)


def test_a_part_that_never_started_reports_line_0(tmp_path, transport, api, low_memory_use):
    items = layer_parts(tmp_path, n_layers=1, n_parts=2)
    run = runner(transport, api, tmp_path)
    original = run.loader.add_async
    calls = []

    def add(path):
        calls.append(path)
        if len(calls) == 2:  # the compile of part 2 fails while part 1 runs
            run.loader.fail_next_load("Compiler Error: out of memory")
        return original(path)

    run.loader.add_async = add
    with pytest.raises(ProgramRunError) as error:
        run.run(items)
    assert error.value.part == items[0][1][1] and error.value.line == 0


def test_a_completed_layer_is_reported_before_the_deferred_compile_fails(tmp_path, transport, api, world,
                                                                          monkeypatch):
    # No room to compile layer 1 while layer 0 runs, and still none afterwards: layer 0 is done all the same
    readings = iter([4.0, 4.0, 30.0, 30.0])  # first check, memory log of part 1, prefetch check, deferred check
    monkeypatch.setattr(loader_module, "used_memory_gb", lambda: next(readings, 30.0))
    items = layer_parts(tmp_path, n_layers=2, n_parts=1)
    done = []

    with pytest.raises(ProgramRunError, match="does not fit") as error:
        runner(transport, api, tmp_path, budget=MemoryBudget(budget_gb=22)).run(items, done.append)

    assert done == [0] and error.value.key == 1 and error.value.line == 0
    assert transport.loaded_programs == {}


def test_load_failure_names_the_layer(tmp_path, transport, api, low_memory_use):
    items = layer_parts(tmp_path, n_layers=2, n_parts=1)
    run = runner(transport, api, tmp_path)
    original = run.loader.add_async
    calls = []

    def add(path):
        calls.append(path)
        if len(calls) == 2:  # the compile ahead of layer 1 fails
            run.loader.fail_next_load("Compiler Error: out of memory")
        return original(path)

    run.loader.add_async = add
    done = []

    with pytest.raises(ProgramRunError, match="Could not compile .* out of memory") as error:
        run.run(items, done.append)

    assert error.value.key == 1 and done == [0]
    assert transport.loaded_programs == {}


def test_prefetch_waits_when_the_budget_is_exhausted(tmp_path, transport, api, world, monkeypatch, caplog):
    # While a part runs the PC is near the budget: the next part is loaded after the current one has ended
    readings = iter([4.0, 4.0, 30.0, 4.0, 4.0])  # first check, memory log of part 1, prefetch check, ...
    monkeypatch.setattr(loader_module, "used_memory_gb", lambda: next(readings, 4.0))
    items = layer_parts(tmp_path, n_layers=1, n_parts=2)

    records = runner(transport, api, tmp_path, budget=MemoryBudget(budget_gb=22)).run(items)

    assert len(records) == 2 and "compiled afterwards" in caplog.text


def test_first_part_over_budget_is_refused(tmp_path, transport, api, monkeypatch):
    monkeypatch.setattr(loader_module, "used_memory_gb", lambda: 21.0)
    items = layer_parts(tmp_path, n_layers=1, n_parts=1, lines=100_000)

    with pytest.raises(ProgramLoadError, match="does not fit into the memory budget"):
        runner(transport, api, tmp_path, budget=MemoryBudget(budget_gb=22)).run(items)


def test_runner_reports_every_part_to_the_print_journal(tmp_path, transport, api, world, low_memory_use):
    # T182: "start" right before a part is started, its end with the last line
    items = layer_parts(tmp_path, n_layers=1, n_parts=2)
    events = []
    runner(transport, api, tmp_path, on_part=lambda *event: events.append(event)).run(items)
    assert [(e[0], e[2].name, e[3]) for e in events] == [
        ("start", "program_rect.000.part001.pgm", None), ("ok", "program_rect.000.part001.pgm", 6),
        ("start", "program_rect.000.part002.pgm", None), ("ok", "program_rect.000.part002.pgm", 6)]


def test_runner_reports_the_progress_of_every_part(tmp_path, world, low_memory_use, caplog):
    # T235 / T254: start, progress while running and the end of every part with k / n and the line
    transport = FakeA3200Transport(world, running_polls=3)
    api = AerotechAsciiInterface(transport_factory=lambda: transport)
    api.connect()
    items = layer_parts(tmp_path, n_layers=2, n_parts=2)
    seen = []
    with caplog.at_level("INFO"):
        runner(transport, api, tmp_path, on_progress=seen.append, progress_interval_s=0.0,
               progress_log_s=0.0).run(items)
    for layer in (0, 1):
        for k in (1, 2):
            mine = [p for p in seen if p.key == layer and p.k == k]
            assert mine[0].state == "running" and mine[0].line == 0 and mine[0].n == 2
            assert mine[-1].state == "done" and mine[-1].line == mine[-1].lines == 6
            assert len(mine) >= 3  # at least one report while the part runs
            assert mine[-1].part == f"program_rect.{layer:03d}.part{k:03d}.pgm"
    assert seen[-1].text().startswith("layer 1 part 2 / 2 program_rect.001.part002.pgm: line 6 / 6 (100 %)")
    assert any("layer 0 part 1 / 2" in r.getMessage() and "line" in r.getMessage() for r in caplog.records)


def test_progress_reports_a_failed_part_and_a_broken_display_never_stops_the_print(tmp_path, transport, api,
                                                                                 low_memory_use, caplog):
    items = layer_parts(tmp_path, n_layers=1, n_parts=2)
    seen = []
    runner(transport, api, tmp_path, on_progress=lambda p: (_ for _ in ()).throw(RuntimeError("display"))).run(items)
    assert "Progress display of" in caplog.text
    transport.program_error_next(error_code=42, running_polls=1)
    with pytest.raises(ProgramRunError):
        runner(transport, api, tmp_path, on_progress=seen.append).run(items)
    assert seen[-1].state == "failed" and (seen[-1].k, seen[-1].n) == (1, 2)


def test_ctrl_c_stops_the_running_part_and_reports_it_without_a_line(tmp_path, transport, api, world,
                                                                      low_memory_use, monkeypatch):
    items = layer_parts(tmp_path, n_layers=1, n_parts=2)
    events = []
    run = runner(transport, api, tmp_path, on_part=lambda *event: events.append(event))

    def interrupted(*args):
        raise KeyboardInterrupt

    monkeypatch.setattr(run, "_line", interrupted)
    with pytest.raises(KeyboardInterrupt):
        run.run(items)
    assert [(e[0], e[3]) for e in events] == [("start", None), ("interrupted", None)]
    assert transport.loaded_programs == {}


def test_after_part_is_called_after_every_completed_part(tmp_path, transport, api, world, low_memory_use):
    """T231: the axis exercise runs after every part, also inside a split layer, after on_item_done."""
    folder_b = tmp_path / "b"
    folder_b.mkdir()
    items = layer_parts(tmp_path, 1, 3) + [(7, layer_parts(folder_b, 1, 1)[0][1])]
    calls = []
    runner(transport, api, tmp_path).run(items, lambda key: calls.append(("done", key)),
                                         after_part=lambda key, part, k, n, line: calls.append(
                                             ("part", key, Path(part).name, k, n, line)))
    names = [path.name for path in items[0][1]]
    lines = [call[-1] for call in calls if call[0] == "part"]
    assert all(isinstance(line, int) and line > 0 for line in lines)  # the last line the task reported
    assert [call[:5] for call in calls] == [("part", 0, names[0], 1, 3), ("part", 0, names[1], 2, 3),
                                            ("done", 0), ("part", 0, names[2], 3, 3),
                                            ("done", 7), ("part", 7, items[1][1][0].name, 1, 1)]


def test_an_error_in_after_part_stops_and_removes_the_added_programs(tmp_path, transport, api, world,
                                                                     low_memory_use):
    items = layer_parts(tmp_path, 2, 2)

    class ExerciseFailed(RuntimeError):
        pass

    def fail(key, part, k, n, line):
        raise ExerciseFailed("axis fault")

    with pytest.raises(ExerciseFailed):
        runner(transport, api, tmp_path).run(items, after_part=fail)
    assert transport.loaded_programs == {} and not list((tmp_path / "exec").iterdir())
