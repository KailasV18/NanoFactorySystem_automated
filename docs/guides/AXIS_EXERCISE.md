# Lab guide: axis exercise (T231)

Design and background: `docs/design/AXIS_EXERCISE.md`. The lab test below takes about 20 minutes.

## What it does

With `AXIS_EXERCISE = True`, the experiment runs a separate program on **task 2** after **every** program part
it loads on the controller. That covers every layer, and every part of a split layer even if a part is
400 000 lines long. The program:

1. lifts Z by 10 mm (Z −10, away from the substrate),
2. drives a circle of radius 5 mm **clockwise** and one of radius 10 mm **counter-clockwise** around the start
   point (at most ±10 mm in X and Y),
3. returns to the start point and lowers Z by 10 mm again.

All axes move at 1 mm/s and the galvo laser override stays OFF. One exercise takes about 2 min 15 s (ARC) or
2.5 min (RAPID). The aim is to spread the oil in the axis bearings: according to the manufacturer, long phases
of very small, short, fast moves build up an oil barrier that then has to be overcome, which can trigger
`xOverCurrent`.

Time cost: one exercise per program part. HollowRect, for example, has 9 × 45 = 405 programs, which adds
about 15 h. `every_n_programs` in `AxisExerciseSpec` thins this out (e.g. 2 = after every second part).

## Switching it on

In the SETTINGS block of `mains/main.py`, `mains/main_PNG.py` or
`mains/Experiments/hollow_rect/chain_hollow_rect.py`:

```python
AXIS_EXERCISE = True
AXIS_EXERCISE_VARIANT = "arc"     # "arc": CW / CCW half circles; "rapid": 72-chord polygon of RAPID moves
```

`main.py` (variant `"rapid"`) and `main_PNG.py` (variant `"arc"`) ship with the exercise **on**
(`AXIS_EXERCISE = True`; maintainer 2026-12-20: needed for large DOEs); `chain_hollow_rect.py` ships with it off.

In `main.py` the switch applies to the tasks `experiment`, `slicer` and `substrate`. The task `spec_file` repeats
the setting stored in the project file (group `maintenance` in `experiment_spec.json`). The experiment folder gets
`axis_exercise.json` and `programs/axis_exercise_<variant>.pgm`, and a restart uses the same settings.

**Not allowed on a dip-in substrate** (`application = "dip_in"`, objective in the resin): the run is refused
before anything is created. The geometry for dip-in is still open (T232). With the 63x objective in oil and the
20x in air, the default geometry is used.

## When the exercise fails

An axis fault, a task error or a stall on task 2 **stops the run**. The log line and the progress record
of the layers say explicitly that the run stopped **in the axis exercise**, not in the print:

```
Run stopped in the axis exercise after <structure> layer <id>, part <k>/<n> (printed up to line <line>): ...
```

The program part before the exercise counts as printed. The message ends with the restart command and says what
the restart will do:

- **After the last part of a layer:** the layer is recorded `ok`, followed by an entry `axis_exercise_failed`. The
  restart (`TASK = "restart"`) continues with the next layer.
- **Inside a split layer:** the layer is recorded `failed` with `stop_line` = the last line of that part, and the
  restart continues behind it. Exception: if the layer program switches the laser gate itself (e.g. structures
  that write with explicit laser on / off), it cannot be continued there yet (T234). The message says so, and the
  restart refuses. Then either print the layer again with `--from-start` (double exposure) or continue it by hand
  with `mains/resume_layer.py`.

The health check (with recovery), the progress export and the experiment summary run as after a stopped layer.
After the stop, Z can be up to 10 mm above the print position and X/Y up to 10 mm away from it. Acknowledge the
fault, check the axes in Motion Composer, then restart. After a restart, `every_n_programs` counts from zero again.

## Lab test before the first print (T0–T4)

The five test programs are in `mains/lab_checks/axis_exercise/` (to rewrite them:
`python -m lab_checks.axis_exercise_check write`):

| Step | File | Content | Time |
|---|---|---|---|
| T0 | `T0_small_rapid.pgm` | RAPID, r 0.5 mm CW / 1 mm CCW, Z lift 1 mm | ≈ 13 s |
| T1 | `T1_small_arc.pgm` | ARC, same small geometry | ≈ 13 s |
| T4 | `T4_arc_full_circle.pgm` | one full circle `CW X0 Y0 I-1 J0` (r = 1 mm), Z lift 1 mm | ≈ 8 s |
| T2 | `T2_full_rapid.pgm` | RAPID, 5 mm CW / 10 mm CCW, Z lift 10 mm | ≈ 2.5 min |
| T3 | `T3_full_arc.pgm` | ARC, same full geometry | ≈ 2 min 15 s |

Order: T0, T1, T4, then T2, T3.

**Before every step:** no substrate under the objective, or Z far away from it. Note X, Y and Z. Laser shutter
closed, or the power meter in the beam to see that nothing is emitted.

### By hand in Motion Composer

1. Open the file (File → Open), choose **task 2** in the task selector, then Load and Run.
2. Watch it from above (camera / directly):
   - T0, T1: the first circle runs **clockwise** and the second **counter-clockwise**, seen from above;
   - T4: one full circle of 360°, not nothing and not an error;
   - T0, T2: whether the RAPID polygon runs smoothly or stops at every corner (`WAIT MODE AUTO`).
3. Afterwards, compare X, Y and Z with the start (expected: the same within 1 µm) and check that no axis
   fault is shown. Time T2 and T3.

### With the script (records everything in `result.json`)

```
cd "C:\Users\Nanofactory\Documents\Automated Nanofactory\Code Github\NanoFactorySystem_automated\mains"
..\.venv\Scripts\Activate.ps1
python -m lab_checks.axis_exercise_check run --step T0 --dry-run   # simulated first
python -m lab_checks.axis_exercise_check run --step T0             # real: asks "Type yes"
```

Results go to `mains/lab_checks/axis_exercise_runs/<step>_<timestamp>/result.json` (start and end position,
deviation in µm, duration, task state, axis faults, error). These folders are not committed.

### Then with a print

1. Dry run of a small experiment with `AXIS_EXERCISE = True` and `DRY_RUN = True` in `main.py`. The log shows
   "Axis exercise after … done" after every part.
2. REAL: a test structure with two layers. The exercise runs after each layer, the stage returns to the
   print position, and the next layer starts.

### What to write down

For each step: direction OK (yes/no), end position equal to the start (deviation), faults, time, and for RAPID
whether it stopped at the corners. Enter it in `_system/LAB_PC_CHECKS.md` (A9.17). If full circles (T4) do not
work, the ARC variant still works: it uses only half circles. If RAPID stops at every corner, keep
`"arc"` as the variant.
