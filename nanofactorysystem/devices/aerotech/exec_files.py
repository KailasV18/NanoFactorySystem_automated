""" Left-over execution copies and their compiled ``.ogm`` files (T236).

Before T236 the ASCII path wrote its execution copies (``nfs_<session>_<counter>_<stem>.pgm``, T152) into the
home folder of the lab PC; the removal deleted the copy but not the ``.ogm`` the A3200 compiles next to it, so
hundreds to thousands of ``.ogm`` files piled up per print. :func:`find_exec_files` lists such files (strict
name pattern, only files older than a minimum age, so the copies of a print that runs now are never touched)
and :func:`delete_exec_files` deletes a list the operator has looked at. ``mains/clean_exec_files.py`` is the
command line around both (dry run by default).
"""
from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Optional

__all__ = ["EXEC_FILE_PATTERN", "ExecFile", "find_exec_files", "delete_exec_files"]

log = logging.getLogger(__name__)

#: Name of an execution copy or its compiled file: ``nfs_<6 hex>_<4 digits>_<stem>.pgm`` / ``.ogm`` (any case;
#: the controller writes the ``.ogm`` names in upper case).
EXEC_FILE_PATTERN = re.compile(r"^nfs_[0-9a-f]{6}_\d{4}_[A-Za-z0-9_.-]*\.(pgm|ogm)$", re.IGNORECASE)


@dataclass(frozen=True)
class ExecFile:
    """ One left-over execution file.

    Attributes
    ----------
    path : Path
    size_bytes : int
    age_s : float
        Seconds since its last modification.
    """

    path: Path
    size_bytes: int
    age_s: float


def find_exec_files(folders: Iterable[str | Path], *, min_age_s: float = 3600.0,
                    now: Optional[float] = None) -> list[ExecFile]:
    """ List the execution copies and ``.ogm`` files in ``folders`` (not recursive), oldest first.

    Parameters
    ----------
    folders : iterable of path
        Folders to look into; missing folders are skipped.
    min_age_s : float
        Only files not modified for at least this long (default one hour: a print that runs now keeps its files).
    now : float, optional
        Current time (``time.time()``), for tests.

    Returns
    -------
    list of ExecFile
    """

    now = time.time() if now is None else now
    found = []
    for folder in folders:
        folder = Path(folder)
        if not folder.is_dir():
            continue
        for path in folder.iterdir():
            if not path.is_file() or not EXEC_FILE_PATTERN.match(path.name):
                continue
            stat = path.stat()
            age = now - stat.st_mtime
            if age >= min_age_s:
                found.append(ExecFile(path, stat.st_size, age))
    return sorted(found, key=lambda f: -f.age_s)


def delete_exec_files(files: Iterable[ExecFile | str | Path]) -> list[Path]:
    """ Delete the given files; returns the deleted ones. A file that cannot be deleted is logged and kept.

    Only names that match :data:`EXEC_FILE_PATTERN` are deleted, whatever the list holds.
    """

    deleted = []
    for item in files:
        path = Path(item.path if isinstance(item, ExecFile) else item)
        if not EXEC_FILE_PATTERN.match(path.name):
            log.warning(f"Not an execution file, kept: {path}")
            continue
        try:
            path.unlink()
        except FileNotFoundError:
            continue
        except OSError as error:
            log.warning(f"Could not delete {path}: {error}")
            continue
        deleted.append(path)
    return deleted
