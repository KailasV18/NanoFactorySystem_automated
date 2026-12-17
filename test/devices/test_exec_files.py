"""Left-over execution copies and .ogm files: listing and deleting (T236)."""
import os
import time
from pathlib import Path

import pytest

from nanofactorysystem.devices.aerotech.exec_files import delete_exec_files, find_exec_files

MAINS = Path(__file__).resolve().parents[2] / "mains"


def _files(folder: Path, now: float) -> dict[str, Path]:
    names = {"old_pgm": "nfs_e2626e_0012_program_rect.000.pgm",
             "old_ogm": "NFS_E2626E_0012_PROGRAM_RECT.000.OGM",
             "young": "nfs_0a1b2c_0001_layer.ogm",
             "other_user_file": "nfs_notes.ogm",
             "foreign": "program_rect.000.ogm",
             "json": "nanofactory.json"}
    paths = {}
    for key, name in names.items():
        path = folder / name
        path.write_bytes(b"x" * 10)
        age = 60 if key == "young" else 7 * 86400
        os.utime(path, (now - age, now - age))
        paths[key] = path
    return paths


def test_only_old_execution_files_are_listed_and_deleted(tmp_path):
    now = time.time()
    paths = _files(tmp_path, now)
    found = find_exec_files([tmp_path, tmp_path / "missing"], min_age_s=3600, now=now)
    assert sorted(f.path.name for f in found) == sorted([paths["old_pgm"].name, paths["old_ogm"].name])
    assert all(f.size_bytes == 10 and f.age_s >= 3600 for f in found)
    deleted = delete_exec_files([*found, paths["json"]])  # a foreign name in the list is never deleted
    assert sorted(deleted) == sorted([paths["old_pgm"], paths["old_ogm"]])
    assert sorted(p.name for p in tmp_path.iterdir()) == sorted(
        p.name for k, p in paths.items() if k not in ("old_pgm", "old_ogm"))


@pytest.fixture
def script(monkeypatch):
    monkeypatch.syspath_prepend(str(MAINS))
    import importlib

    import clean_exec_files
    return importlib.reload(clean_exec_files)


def test_script_is_a_dry_run_unless_deletion_is_confirmed(tmp_path, script, capsys):
    paths = _files(tmp_path, time.time())
    assert script.main(["--folder", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "2 files (1 .ogm)" in out and "Dry run" in out and paths["old_ogm"].exists()
    assert script.main(["--folder", str(tmp_path), "--delete"], confirm=lambda q: False) == 0
    assert paths["old_ogm"].exists() and "Cancelled" in capsys.readouterr().out
    assert script.main(["--folder", str(tmp_path), "--delete"], confirm=lambda q: "2 files" in q) == 0
    assert not paths["old_ogm"].exists() and not paths["old_pgm"].exists() and paths["young"].exists()
    assert "Deleted 2 of 2" in capsys.readouterr().out
