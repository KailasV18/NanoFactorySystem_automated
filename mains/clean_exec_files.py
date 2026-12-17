"""List, and on request delete, left-over execution copies and ``.ogm`` files of the ASCII path (T236).

Before T236 every program loaded over ASCII left a compiled ``nfs_….OGM`` in the home folder of the lab PC
(next to ``nanofactory.json``), several hundred to a thousand per print. Since T236 the copies go to
``~/nfs_exec`` and are deleted with their ``.ogm``; this script cleans up what is left from before.

Without ``--delete`` it only lists the files (dry run). With ``--delete`` it lists them, asks, and deletes only
files whose name matches ``nfs_<6 hex>_<4 digits>_<stem>.pgm`` / ``.ogm`` and that were not modified within
``--min-age-hours`` (default 1 h, so a print that runs now keeps its files). Nothing else is touched.

Usage (any working directory):

    python mains/clean_exec_files.py                    # list the files in the home folder and ~/nfs_exec
    python mains/clean_exec_files.py --delete           # list, ask, delete
    python mains/clean_exec_files.py --folder D:/other  # another folder (repeatable)
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from nanofactorysystem.devices.aerotech import SHORT_EXEC_DIR  # noqa: E402
from nanofactorysystem.devices.aerotech.exec_files import delete_exec_files, find_exec_files  # noqa: E402


def main(argv=None, *, confirm=None) -> int:
    """ Command line; ``confirm(question) -> bool`` replaces the console question in tests. """

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--folder", action="append", type=Path,
                        help="folder to clean (repeatable; default: the home folder and ~/nfs_exec)")
    parser.add_argument("--min-age-hours", type=float, default=1.0,
                        help="only files not modified for this many hours (default 1)")
    parser.add_argument("--delete", action="store_true", help="delete the listed files after a question")
    args = parser.parse_args(argv)

    folders = args.folder or [Path.home(), SHORT_EXEC_DIR]
    files = find_exec_files(folders, min_age_s=3600.0 * args.min_age_hours)
    if not files:
        print(f"No execution files older than {args.min_age_hours} h in {', '.join(map(str, folders))}.")
        return 0
    for f in files:
        print(f"{f.age_s / 86400:8.1f} d {f.size_bytes / 1e6:9.2f} MB  {f.path}")
    total = sum(f.size_bytes for f in files)
    ogm = sum(f.path.suffix.lower() == ".ogm" for f in files)
    print(f"{len(files)} files ({ogm} .ogm), {total / 1e9:.2f} GB")
    if not args.delete:
        print("Dry run: nothing deleted (use --delete to delete these files).")
        return 0
    confirm = confirm or (lambda q: input(f"{q} [yes/no] ").strip().lower() == "yes")
    if not confirm(f"Delete these {len(files)} files?"):
        print("Cancelled, nothing deleted.")
        return 0
    deleted = delete_exec_files(files)
    print(f"Deleted {len(deleted)} of {len(files)} files.")
    return 0 if len(deleted) == len(files) else 1


if __name__ == "__main__":
    sys.exit(main())
