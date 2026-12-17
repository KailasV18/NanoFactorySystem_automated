"""Lab check of the places a run leaves files in (mains/lab_checks/file_locations_check.py, T257)."""
import importlib.util
import os
import time
from pathlib import Path

SCRIPT = Path(__file__).parents[2] / "mains" / "lab_checks" / "file_locations_check.py"


def load():
    spec = importlib.util.spec_from_file_location("file_locations_check", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def write(path: Path, text: str = "x", *, age_s: float = 0.0) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    if age_s:
        old = time.time() - age_s
        os.utime(path, (old, old))
    return path


def run(module, step, tmp_path, *extra):
    home, cwd = tmp_path / "home", tmp_path / "home" / "Seafile" / "repo" / "mains"
    temp = home / "AppData" / "Local" / "Temp"
    return module.main([step, "--state-dir", str(tmp_path / "state"), *extra], home=home, cwd=cwd, temp_dir=temp)


def test_a_clean_run_passes_and_sorts_the_files(tmp_path, capsys, monkeypatch):
    module = load()
    monkeypatch.setattr(module, "CLOCK_SLACK_S", 0.0)  # the creation time of a file cannot be set back
    home = tmp_path / "home"
    write(home / "nanofactory.json", age_s=7200)
    write(home / "nfs_abcdef_0001_old.OGM", age_s=7200)  # from before T236: older than the start, not reported
    time.sleep(0.05)
    assert run(module, "before", tmp_path) == 0

    experiment = home / "Documents" / "Femtika_Experiment" / "Hannes" / "S01" / "A_20261217-1300"
    write(experiment / "experiment.h5", "data" * 100)
    (experiment / "exec").mkdir()  # emptied by the library loader: fine
    cwd = home / "Seafile" / "repo" / "mains"
    write(cwd / "__zline__.pgm")
    write(cwd / "__zline__.OGM")
    write(cwd / "__pycache__" / "x.pyc")  # caches are not walked
    write(home / "AppData" / "Roaming" / "Code" / "state.json")  # AppData outside Temp is not walked
    write(home / "notes.txt")

    assert run(module, "after", tmp_path) == 0
    found = {Path(line.split("\t")[2]).name: line.split("\t")[0]
             for line in (tmp_path / "state" / "found.txt").read_text().splitlines()}
    assert found == {"experiment.h5": module.EXPECTED, "__zline__.pgm": module.OVERWRITTEN,
                     "__zline__.OGM": module.OVERWRITTEN, "notes.txt": module.ELSEWHERE}
    text = (tmp_path / "state" / "report.txt").read_text()
    assert "RESULT: OK" in text and "Free disk space" in text and str(experiment) in text
    assert "RESULT: OK" in capsys.readouterr().out


def test_left_over_files_fail_the_check(tmp_path):
    module = load()
    home = tmp_path / "home"
    assert run(module, "before", tmp_path, "--data-root", str(tmp_path / "D" / "data")) == 0

    write(home / "nfs_exec" / "nfs_abcdef_0002_layer.pgm")
    write(home / "nfs_abcdef_0003_layer.OGM")
    write(tmp_path / "D" / "data" / "S01" / "B_20261217-1400" / "exec" / "nfs_123456_0001_part.pgm")
    write(tmp_path / "D" / "data" / "S01" / "B_20261217-1400" / "console.log")
    write(home / "Seafile" / "repo" / "mains" / "20261217_140000_automatic_program_1a2b3.pgm")
    write(home / "AppData" / "Local" / "Temp" / "nanofactory_x1" / "substrate_S01.png")

    assert run(module, "after", tmp_path) == 1
    rows = [line.split("\t") for line in (tmp_path / "state" / "found.txt").read_text().splitlines()]
    left = sorted(Path(row[2]).name for row in rows if row[0] == module.LEFT_OVER)
    assert left == ["20261217_140000_automatic_program_1a2b3.pgm", "nfs_123456_0001_part.pgm",
                    "nfs_abcdef_0002_layer.pgm", "nfs_abcdef_0003_layer.OGM", "substrate_S01.png"]
    assert [Path(row[2]).name for row in rows if row[0] == module.EXPECTED] == ["console.log"]
    assert "RESULT: FAIL, 5 files left over" in (tmp_path / "state" / "report.txt").read_text()


def test_after_without_before_says_what_to_do(tmp_path, capsys):
    module = load()
    assert module.main(["after", "--state-root", str(tmp_path)], home=tmp_path, cwd=tmp_path, temp_dir=tmp_path) == 1
    assert "run 'file_locations_check.py before' first" in capsys.readouterr().out
