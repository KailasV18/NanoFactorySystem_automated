# Where a run leaves files on the lab PC (T257)

State 2026-12-17, `main_HR` after T236. `~` is the home folder of the lab user (`C:\Users\<user>`), where
`nanofactory.json` lives. "Working folder" is the folder the script was started from (usually `mains/`).

Lab check: `mains/lab_checks/file_locations_check.py` (procedure at the end) finds every file written during a
run and says whether it is in one of the places below.

## 1. Experiment data (kept, this is the result)

| What | Where |
|---|---|
| Data root | `dataRoot` of the user section in `~/nanofactory.json`; without it `~/Documents/Femtika_Experiment/<user>` |
| Substrate | `<data root>/<substrate label>/` with `substrate.json` (index of its experiments) |
| Experiment | `<data root>/<substrate label>/<experiment label>_<YYYYMMDD-HHMM>/` |
| … in it | `experiment.h5` (everything: programs, camera images, DHM captures, tables), JSON copies, `console.log`, `A3200.log` (controller command log), `experiment_summary.json`, overview pictures |
| Camera recording | `<experiment>/recordings/` (only with `recording=…`) |
| Continue after a stop | `<experiment>/resume/ifov_off.pgm` (a few bytes) |
| Library-loader copies | `<experiment>/exec/`: one `.pgm` per part while it runs, deleted after the part; **empty after the run** |
| Unpacked copy | `<experiment>/unpacked/` (only after the unpack tool ran) |
| DHM raw data, NFS side | `<experiment>/dhm_raw/`, or `publicationTarget` of the DHM service config (only after a raw-data transfer) |
| Voxel database | `~/Documents/Femtika_Experiment/voxels.sqlite` |

## 2. One file each, overwritten by every run (not a leak)

| What | Where |
|---|---|
| Z-line program and its compiled form | `__zline__.pgm`, `__zline__.OGM` in the working folder |
| Controller log of scripts without an experiment | `A3200.log` in the working folder (an experiment writes it into its own folder) |

## 3. Temporary files (must be gone after the run)

| What | Where | Deleted by |
|---|---|---|
| ASCII execution copies `nfs_<6 hex>_<4 digits>_<name>.pgm` and the `.OGM` the A3200 compiles next to them | `~/nfs_exec/` (since T236; before: directly in `~`) | the run, after each program; left over after a crash → `python mains/clean_exec_files.py` (list), `--delete` (after a question) |
| Library-loader copies | `<experiment>/exec/` | the run, after each part |
| Substrate picture of the layout check, dry runs | `%TEMP%\nanofactory_*\` | Windows temp cleanup only (small) |
| Programs generated on the fly `<date>_<time>_automatic_program_<5 hex>.pgm` | working folder | **nobody**; written only when a program object instead of a file is run (`mains/debugging/execute_program.py`, the old `LayeredObject` runner in `aerobasic/programs/drawings/layered_objects.py`), not by experiments or the lab checks |

## 4. On the DHM PC (not seen by the check on the lab PC)

Holograms, tiles and fields of the DHM service are stored in the raw, tile and field folders of the DHM service
configuration on the DHM PC; `python -m dhmconnect.storage.maintenance` (on the DHM PC) reports their size and
cleans them up according to the storage levels.

## 5. The lab check

```
python mains/lab_checks/file_locations_check.py before
... run the experiment (or any lab script) ...
python mains/lab_checks/file_locations_check.py after
```

- With a `dataRoot` outside `~` add `--data-root <that folder>` to `before`.
- `after` takes about a minute (it walks the home folder; `AppData` except `AppData\Local\Temp` is left out) and
  writes `report.txt` and `found.txt` (one line per file) into `mains/lab_checks/file_locations_<time>/`.
- Categories in the report: `left over` (the check fails, exit code 1), `elsewhere` (look at it: another program
  may have written it, e.g. Seafile's `repo.db`), `overwritten every run` (§2), `experiment data` (§1).
- The report also gives the free disk space per drive before and after (data for T256, "no disk space" warning).

Expected after a normal print: `left over` 0 files, `~/nfs_exec` empty, `<experiment>/exec` empty, no new
`nfs_*` in `~`; `elsewhere` only files of other programs.
