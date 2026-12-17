##########################################################################
# Copyright (c) 2026 Hannes Robben                                       #
# <hannes.robben@phoenixd.uni-hannover.de>                               #
# This program is free software under the terms of the MIT license.      #
##########################################################################
"""Lab check: where does a run leave files on the lab PC, and is anything left over? (T257)

Run it around a print (or any lab script) on the lab PC:

    python mains/lab_checks/file_locations_check.py before            # start time and free disk space
    ... run the experiment ...
    python mains/lab_checks/file_locations_check.py after             # every file written since "before"

``after`` walks the home folder (with ``AppData\\Local\\Temp``, without the rest of ``AppData``), the data roots and
the working folder, takes every file created or modified since ``before`` and sorts it:

- **experiment data**: inside a data root (``~/Documents/Femtika_Experiment`` and ``--data-root``), grouped by folder
- **overwritten every run**: ``__zline__.pgm`` / ``.ogm`` and ``A3200.log`` in the working folder
- **left over** (the check fails): execution copies ``nfs_….pgm`` / ``.ogm`` anywhere (``~/nfs_exec`` must be empty
  after the run), library-loader copies in ``<experiment>/exec``, ``…_automatic_program_….pgm`` files,
  ``nanofactory_*`` folders in the temp folder
- **elsewhere**: anything else; look at it (it may come from another program running at the same time)

The report also gives the free disk space before and after per drive (data for T256). Where the files are meant to
go is listed in ``mains/lab_checks/FILE_LOCATIONS.md``. ``before`` writes ``mains/lab_checks/file_locations_<time>/``
(not committed); ``after`` uses the newest such folder and writes ``report.txt`` into it. Exit code 1 if anything
is left over.
"""
import argparse
import dataclasses
import datetime
import json
import os
import re
import shutil
import sys
import tempfile
import time
from collections import defaultdict
from pathlib import Path
from typing import Iterable, Optional

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from nanofactorysystem.devices.aerotech.exec_files import EXEC_FILE_PATTERN  # noqa: E402

HERE = Path(__file__).resolve().parent
STATE_PREFIX = "file_locations_"
DATA_ROOT_NAME = Path("Documents") / "Femtika_Experiment"

EXPECTED = "experiment data"
OVERWRITTEN = "overwritten every run"
LEFT_OVER = "left over"
ELSEWHERE = "elsewhere"
CATEGORIES = (LEFT_OVER, ELSEWHERE, OVERWRITTEN, EXPECTED)

OVERWRITTEN_NAMES = {"__zline__.pgm", "__zline__.ogm", "a3200.log"}
AUTOMATIC_PROGRAM = re.compile(r"_automatic_program_[0-9a-f]{5}\.(pgm|ogm)$", re.IGNORECASE)
#: Folder names never walked into (version control, caches)
SKIP_NAMES = {".git", "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", "node_modules", ".venv"}
#: Seconds of slack for the file system clock when comparing with the start time
CLOCK_SLACK_S = 2.0


@dataclasses.dataclass(frozen=True)
class Found:
    """ A file written since the start, with its category and the reason. """

    path: Path
    size_bytes: int
    category: str
    reason: str


def file_time(stat: os.stat_result) -> float:
    """ Latest of modification and creation time (a copy keeps neither of the source). """

    return max(stat.st_mtime, getattr(stat, "st_birthtime", stat.st_mtime))


def walk_new_files(root: Path, since: float, *, skip: Iterable[Path] = ()) -> Iterable[tuple[Path, int]]:
    """ Yield ``(path, size)`` of every file under ``root`` created or modified at ``since`` or later.

    Symbolic links and junctions are not followed, folders in ``skip`` and with a name in :data:`SKIP_NAMES` are not
    entered, folders that cannot be read are passed over.
    """

    skip = {os.path.normcase(str(Path(p))) for p in skip}
    stack = [Path(root)]
    while stack:
        folder = stack.pop()
        if os.path.normcase(str(folder)) in skip:
            continue
        try:
            entries = list(os.scandir(folder))
        except OSError:
            continue
        for entry in entries:
            try:
                if entry.is_symlink() or getattr(entry, "is_junction", lambda: False)():
                    continue
                if entry.is_dir(follow_symlinks=False):
                    if entry.name not in SKIP_NAMES:
                        stack.append(Path(entry.path))
                    continue
                stat = entry.stat(follow_symlinks=False)
            except OSError:
                continue
            if file_time(stat) >= since - CLOCK_SLACK_S:
                yield Path(entry.path), stat.st_size


def _inside(path: Path, folder: Path) -> bool:
    try:
        path.relative_to(folder)
        return True
    except ValueError:
        return False


def classify(path: Path, *, data_roots: Iterable[Path], exec_dir: Path, temp_dir: Path) -> tuple[str, str]:
    """ Return the category of a new file and the reason. """

    name = path.name
    if _inside(path, exec_dir):
        return LEFT_OVER, "execution copy not deleted after the run (mains/clean_exec_files.py)"
    if EXEC_FILE_PATTERN.match(name):
        return LEFT_OVER, "execution copy outside ~/nfs_exec (mains/clean_exec_files.py --folder ...)"
    if AUTOMATIC_PROGRAM.search(name):
        return LEFT_OVER, "program generated on the fly and never deleted"
    for root in data_roots:
        if _inside(path, root):
            if "exec" in path.relative_to(root).parts[:-1]:
                return LEFT_OVER, "library-loader copy not deleted (<experiment>/exec)"
            return EXPECTED, "data root"
    if _inside(path, temp_dir):
        relative = path.relative_to(temp_dir).parts
        if relative and relative[0].startswith("nanofactory_"):
            return LEFT_OVER, "temporary nanofactory_* folder (substrate picture, dry run)"
    if name.lower() in OVERWRITTEN_NAMES:
        return OVERWRITTEN, "one file per folder, overwritten by the next run"
    return ELSEWHERE, "not a known place: look at it"


def free_space(folders: Iterable[Path]) -> dict[str, int]:
    """ Free bytes per drive (anchor) of the given folders that exist. """

    result = {}
    for folder in folders:
        folder = Path(folder)
        while not folder.exists() and folder != folder.parent:
            folder = folder.parent
        anchor = folder.anchor or str(folder)
        if anchor not in result:
            try:
                result[anchor] = shutil.disk_usage(folder).free
            except OSError:
                pass
    return result


def _mb(n_bytes: float) -> str:
    return f"{n_bytes / 2**20:,.1f} MB"


def report(found: list[Found], *, started: float, finished: float, space_before: dict[str, int],
           space_after: dict[str, int], max_groups: int = 25) -> str:
    """ Text report: free space per drive, then per category the folders with file count and size. """

    lines = [f"Files written between {datetime.datetime.fromtimestamp(started):%Y-%m-%d %H:%M:%S} and "
             f"{datetime.datetime.fromtimestamp(finished):%Y-%m-%d %H:%M:%S}", "", "Free disk space:"]
    for drive in sorted(set(space_before) | set(space_after)):
        before, after = space_before.get(drive), space_after.get(drive)
        if before is None or after is None:
            lines.append(f"  {drive}  before {before}, after {after}")
        else:
            lines.append(f"  {drive}  before {_mb(before)}, after {_mb(after)}, change {_mb(after - before)}")
    for category in CATEGORIES:
        items = [f for f in found if f.category == category]
        lines += ["", f"{category.upper()}: {len(items)} files, {_mb(sum(f.size_bytes for f in items))}"]
        groups: dict[tuple[Path, str], list[Found]] = defaultdict(list)
        for item in items:
            groups[(item.path.parent, item.reason)].append(item)
        ordered = sorted(groups.items(), key=lambda kv: -sum(f.size_bytes for f in kv[1]))
        for (folder, reason), members in ordered[:max_groups]:
            example = "" if len(members) > 3 else ": " + ", ".join(m.path.name for m in members)
            lines.append(f"  {folder}  {len(members)} files, {_mb(sum(m.size_bytes for m in members))}"
                         f"  [{reason}]{example}")
        if len(ordered) > max_groups:
            lines.append(f"  ... {len(ordered) - max_groups} more folders (see the file list in found.txt)")
    left = sum(f.category == LEFT_OVER for f in found)
    lines += ["", "RESULT: " + (f"FAIL, {left} files left over" if left else "OK, nothing left over")]
    return "\n".join(lines) + "\n"


def _latest_state(state_root: Path) -> Optional[Path]:
    candidates = sorted(p for p in state_root.glob(STATE_PREFIX + "*") if (p / "before.json").is_file())
    return candidates[-1] if candidates else None


def main(argv=None, *, home: Optional[Path] = None, cwd: Optional[Path] = None, temp_dir: Optional[Path] = None,
         now: Optional[float] = None) -> int:
    """ Command line ``before`` / ``after``; ``home``, ``cwd``, ``temp_dir`` and ``now`` are for tests.

    Returns
    -------
    int
        0, or 1 when ``after`` found files left over (or no ``before`` state exists).
    """

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("step", choices=("before", "after"))
    parser.add_argument("--data-root", action="append", type=Path, default=[],
                        help="another data root (dataRoot in nanofactory.json); repeatable")
    parser.add_argument("--state-dir", type=Path, default=None,
                        help=f"folder for the state and the report (default: mains/lab_checks/{STATE_PREFIX}<time>)")
    parser.add_argument("--state-root", type=Path, default=HERE, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)

    home = Path(home) if home is not None else Path.home()
    cwd = Path(cwd) if cwd is not None else Path.cwd()
    temp_dir = Path(temp_dir) if temp_dir is not None else Path(tempfile.gettempdir())
    now = time.time() if now is None else now
    data_roots = [home / DATA_ROOT_NAME, *args.data_root]
    exec_dir = home / "nfs_exec"
    places = [home, cwd, temp_dir, *data_roots]

    if args.step == "before":
        stamp = f"{datetime.datetime.fromtimestamp(now):%Y%m%d-%H%M%S}"
        state = args.state_dir or args.state_root / f"{STATE_PREFIX}{stamp}"
        state.mkdir(parents=True, exist_ok=True)
        (state / "before.json").write_text(json.dumps(
            {"started": now, "free_bytes": free_space(places), "data_roots": [str(p) for p in args.data_root]},
            indent=2), encoding="utf-8")
        print(f"Start recorded in {state}. Run the experiment, then: "
              f"python mains/lab_checks/file_locations_check.py after")
        return 0

    state = args.state_dir or _latest_state(args.state_root)
    if state is None or not (Path(state) / "before.json").is_file():
        print("No 'before' state found: run 'file_locations_check.py before' first.")
        return 1
    before = json.loads((Path(state) / "before.json").read_text(encoding="utf-8"))
    data_roots += [Path(p) for p in before.get("data_roots", []) if Path(p) not in data_roots]
    started = float(before["started"])

    skip = [p for p in (home / "AppData").glob("*") if p.name != "Local"]
    skip += [p for p in (home / "AppData" / "Local").glob("*") if os.path.normcase(str(p)) !=
             os.path.normcase(str(temp_dir))]
    skip.append(Path(state))
    roots = [home] + [p for p in (cwd, temp_dir, *data_roots) if not _inside(p, home)]
    print(f"Looking for files written since the start in {', '.join(map(str, roots))} (about a minute) ...")
    seen, found = set(), []
    for root in roots:
        for path, size in walk_new_files(root, started, skip=skip):
            key = os.path.normcase(str(path))
            if key in seen:
                continue
            seen.add(key)
            category, reason = classify(path, data_roots=data_roots, exec_dir=exec_dir, temp_dir=temp_dir)
            found.append(Found(path, size, category, reason))
    found.sort(key=lambda f: (CATEGORIES.index(f.category), str(f.path)))

    text = report(found, started=started, finished=now, space_before=before.get("free_bytes", {}),
                  space_after=free_space(places))
    (Path(state) / "report.txt").write_text(text, encoding="utf-8")
    (Path(state) / "found.txt").write_text(
        "".join(f"{f.category}\t{f.size_bytes}\t{f.path}\t{f.reason}\n" for f in found), encoding="utf-8")
    print(text)
    print(f"Report: {Path(state) / 'report.txt'}, every file: {Path(state) / 'found.txt'}")
    return 1 if any(f.category == LEFT_OVER for f in found) else 0


if __name__ == "__main__":
    sys.exit(main())
