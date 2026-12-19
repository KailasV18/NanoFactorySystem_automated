# Lab tests: what to do, in which order

State: 2026-12-18, `main_HR` after T259. **This is the one list of lab tests.** It replaces Part A of
`_system/LAB_PC_CHECKS.md` and all of `_system/LAB_TESTS_GUIDE.md`. Those had grown out of date: some tests were
done long ago, others had no script, and the steps were scattered across several files. The DHM-PC checks (Part B)
and the real-data checks (Part C) stay in `_system/LAB_PC_CHECKS.md`.

How to use it:

1. Look at the **status board** (§1) and take the first block marked **ready**.
2. Do the **standard start** (§3) once per session.
3. Work through the block (§4). Every block has the same five parts: *Goal*, *You need*, *Steps*, *Pass if* and
   *Send back*.
4. **Send back** means: paste the console output, the folder path and your notes into a Claude session in this
   repository. Claude writes the WORKLOG entry, ticks the board and creates a todo for every failure. You do not
   have to write anything into WORKLOG.md yourself.

⚠ means the stage moves or the laser is on. Wear laser goggles, keep the sample area clear, know the emergency stop.

---

## 1. Status board

**Ready** = script and guide exist, you can start. **Waits** = something is missing; the reason is in the column.
The blocks are in the recommended order.

| Block | What | Status | Time at the machine | Laser | Unblocks |
|---|---|---|---|---|---|
| [L1](#l1--lab-pc-and-device-check) | Lab PC and device check (tests, config, disk) | ready | 45 min | stage moves | everything |
| [L2](#l2--finish-the-new-features-check-t69) | Finish the new-features check: evaluate the run you already did | ready | 30 min at the desk | – | T69 |
| [L3](#l3--controller-states-and-task-2-t101-t215) | Controller states after a restart (T101), task 2 with the task-1 parameters (T215) | ready | 1.5 h | no laser | T78 → operating modes; T165 |
| [L4](#l4--power-switching-set_power-t148) | Does the attenuator need a pause after `SET_POWER`? (T148) | ready | 45 min + SEM | ⚠ | L5 |
| [L5](#l5--parameter-tests-version-2-t149) | Parameter tests v2: Quick PT, Full PT-01, Voxel PT-01 (T149) | ready after L4 | 2.5–3 h + SEM / confocal | ⚠ | process window, L10 |
| [L6](#l6--camera-live-feed-calibration-recording) | Camera: live feed, calibration, recording (T93, T95, T189, T94) | ready | 1 h (+ runs during L5) | – / ⚠ | recording defaults, L7 |
| [L7](#l7--axis-camera-and-dhm-orientation-t183) | Which way is +x / +y in camera, DHM, SEM (T183) | ready | 1.5 h + SEM / confocal | ⚠ | coordinate decision GUI-E11 |
| [L8](#l8--galvo--stage-calibration-and-stitching-t204) | Galvo ↔ stage calibration, vernier, stitched 2 × 2 print (T204) | ready | 2–3 h + 1 h microscope | ⚠ | stitching |
| [L9](#l9--axis-exercise-t0t4-t231) | Axis exercise T0–T4 (T231) | ready | 20 min | stage moves | `AXIS_EXERCISE = True` |
| [L10](#l10--golden-print-gp-01-m1) | Golden Print GP-01, capture protocols (T216, T217) | waits for L5 (print parameters) | 1.5 days + confocal / SEM | ⚠ | golden base in all repos |
| [L11](#l11--operator-mail-t206) | Operator mail on error / end (T206) | waits for the mail server data (decision T206-a, IT) | 30 min | ⚠ short print | – |
| [L12](#l12--lab-day-program-types-t167) | Lab day: arcs, speed series, `LASEROVERRIDE`, `VELOCITY ON/OFF`, `power_map`, `voxel_material` (T167) | waits: script not written (needs the A3200 help answers of `LAB_DAY_T167.md` §3 and L4) | 1 day | ⚠ | T167, T69 |
| [L13](#l13--z-following-slicing-lz-1-lz-2-t270) | z-following slicing: do A + B + Z paths run (LZ-1), how well does Z follow (LZ-2, Digital Scope) | ready | 1–1.5 h | no laser (override OFF) | LZ-3 print (T275), `max_slope` / `surface_speed` defaults |
| [A](#a--alongside-normal-prints) | Observations during normal prints | always | 5 min each | – | T171, T176, T205, T256 |
| DHM-PC | Visits DP1 / DP2 | DP1 waits for an appointment; DP2 waits for DL-H2 | ½–1 day each | DHM laser | DHM service |
| EX | Viewer EXEs on a PC without Python | ready | 1 h | – | L15, MI-95 |

### Already done (no action)

| Test | Result | When |
|---|---|---|
| Camera timeout (old A2, T102) | `ExposureTime` is in µs; the bounded timeout is in the code. **No script needed any more.** | 2026-11-30 |
| Program loading sessions 1, 2, 3, 3b (old A8) | library loader works and has been the default since then; ASCII path limit 185 characters (T154) | 2026-11-24 … 30 |
| New-features check, run itself (old A3) | ran through on the lab PC; the evaluation is L2 | before 2026-12-18 |
| Restart after an abort, also several times (old A4, phase 2) | works (your note of 2026-12-18) | – |
| Experiment storage on real prints (`experiment.h5`, `A3200.log`, no `.zdc` / `.npy`) | in use for every print since phase 2 | – |
| HollowRect chain (T224) | printed with your lab copy; DHM / SEM evaluation is yours | 2026-12 |
| Old A4 rows that the offline tests cover (centre outside the drop, script without 20x parameter set, ported scripts, old JSON-only folders, `main.py` / `main_IFOV.py`) | no longer a lab item | – |

---

## 2. Answers to your notes of 2026-12-18 (old checklist A1–A5)

**A1: homing moved correctly, but Y did not end at 0.** Found in the code: `Aerotech3200.home()` sends
`HOME Y Z A B`, `LINEAR Y80`, `HOME X`, `LINEAR Y0` **without `ABSOLUTE` and without waiting for the move to end**.
If the controller is in `INCREMENTAL` mode, `LINEAR Y0` moves nothing and Y stays at +80. If the position is read
too early, Y is somewhere in between. Both match what you saw. This is todo **T261**. Until it is fixed, home with
the Femtika software as usual. The test `test_homing` fails until then; the rest of L1 is not affected.

**A2: no script for the camera test.** That test (T102) was already done on 2026-11-30, see "Already done". There is
nothing left to run.

**A3: how do I check the new-features run? The overview image is poor, the structures cannot be recognised.** The
exact steps are in L2. The poor overview is a finding of its own: todo **T262** (sharpness, exposure and stitching
of the overview mosaic). Do L6 step 2 (camera calibration) first; a wrong `cameraPitch` is the most likely cause of
a bad mosaic.

**A4, point by point:**

- *Is `StructureType.REPEAT` used in HollowRect?* No. The new-features check uses it: the structure `rect` has
  `repeat=1`, which adds `rect_rep1` as a REPEAT structure. If your run lists `rect_rep1` in
  `experiment_summary.json` and it is printed, REPEAT works (L2, item 3).
- *20x fit, "highest range" = the one with the highest z coordinate?* Yes: the largest z value. Positive z points
  downwards. Since T168 this rule is the same for 20x and 63x (the old row "63x unchanged" is out of date).
- *Why is `sample.orientation` no longer read?* It was replaced (T43) by the required argument `drop_direction`
  (`DropDirection.UP` / `DOWN`) of every experiment. It decides the resin interface, the layer order and the QR
  direction, and it is stored in `experiment.h5`. Nothing is lost; a different material or print strategy sets its
  own drop direction.
- *Experiment without measuring the drop outline, just a confirmation:* not possible yet. `resin_edges` /
  `resin_corner_*` are required. Todo **T263**: a mode "no drop outline" in which you confirm once that the whole
  experiment lies inside the drop (message box listing the extent), for short tests.
- *New investigation: QR code size and print time:* todo **T264**. The experiment design comes from Claude, and you
  judge readability after development. The starting point today: UUID text (36 characters), error correction Q,
  pixel pitch 4 µm, base 7 µm, pillars 5 µm, `vertical_velocity` 300 µm/s.
- *Has all of this been implemented?* Implemented and only waiting for a check: everything in L2. Not implemented:
  T261, T262, T263, T264 (new, see `TODO.md`).

**A5:** no notes. The controller-state test is L3.

---

## 3. Standard start (every session, 10 min)

1. Restart the A3200 software (after a long uptime of more than 3 days, restart the PC). Start and initialise the
   Femtika software, **enable and home all axes** there. Close Motion Composer.
2. PowerShell on the lab PC:
   ```
   cd "C:\Users\Nanofactory\Documents\Automated Nanofactory\Code Github\NanoFactorySystem_automated"
   git pull
   .venv\Scripts\Activate.ps1
   git log -1 --oneline        # note this line, it goes into "Send back"
   cd mains
   ```
   All commands below run from this `mains` folder unless a block says otherwise.
3. Scripts with `# LAB:` lines (drop edges, centres, user, substrate label, resin) need your values before every
   print. Each print script has `--layout` (shows the areas on the drop, no hardware) and `--dry-run` (simulated
   hardware, time estimate). Use both before the first real run.
4. Result folders under `mains/lab_checks/` are test data. Leave them out of git; copy them to the data drive and
   send the path.

---

## 4. The blocks

### L1 — Lab PC and device check

**Goal:** the lab PC runs the current code and every device answers.
**You need:** devices switched on; `DhmServ.exe` running on the DHM-PC.

**Steps:**
1. Offline tests, about 10 min:
   `cd ..` then `python -m pytest -m "not slow" -q`, then `cd mains`.
2. Configuration: `python ..\test\manual\print_config.py`.
3. ⚠ Hardware tests (the Femtika test moves to X = Y = Z = 0):
   `cd ..` then `python -m pytest -m hardware --run-hardware -v`, then `cd mains`.
4. Look up and note:
   - Where does `dataRoot` point? It must not be in Seafile, OneDrive or Dropbox.
   - Free space of `C:` and of the data drive.
   - Number of CPUs that Windows sees.
   - Event viewer: times of any `LiveKernelEvent 144` (USB3). Did the camera drop out at those times?

**Pass if:**
- The offline tests pass.
- The config lists your user, `Zeiss 20x` / `Zeiss 63x` with `dhmId` 178 / 180 and the attenuator calibration file.
- All hardware tests pass except `test_homing` (known, T261).

**Send back:** the pytest summary lines, the config output, your notes.

### L2 — Finish the new-features check (T69)

**Goal:** close T69 with the run you already did (`python -m lab_checks.new_features_check`).
**You need:** the two experiment folders of that run (`check_drawing`, `check_slicer`). No machine time.

**Steps:** open the folder of `check_drawing` and check:

| # | File | Look for | OK if |
|---|---|---|---|
| 1 | `console.log` | the plane-fit points, a tilt warning, `Expected printing time` and the actual time | all lines present; the times differ by less than about 20 % |
| 2 | `console.log` | a galvo reset before the camera captures | present |
| 3 | `experiment_summary.json` | rows `rect`, `rect_rep1`, `ramp` | `rect_rep1` is printed (REPEAT works); `ramp` lists the layer powers 0.6 / 0.7 / 0.8 / 0.9 |
| 4 | `unpacked/tables/captures.csv` | commanded vs. actual position of each camera image | differences below 1 µm |
| 5 | `unpacked/` | PNG images, layer programs as TXT, logs; `substrate.json` lists both experiments | present |
| 6 | `unpacked/` | open one CSV in Excel | it opens and the columns are readable |
| 7 | `overview_before.png` / `overview_after.png` | QR code, corners and structures in the right place | position right; image quality is T262 |
| 8 | microscope after development | the QR code (63x, drop DOWN) | it reads with a phone; not mirrored |

`check_slicer`: items 1, 3 (one row `block`) and 5.

**Pass if:** every row is OK, or the failure is described.
**Send back:** the table with OK / not OK and the two folder paths. Claude closes T69 (the restart part is already
confirmed).

### L3 — Controller states and task 2 (T101, T215)

**Goal:** (a) which controller modes survive the end of a program (T101). This blocks T78 and with it the whole
operating-mode chain. (b) Can task 2 run with the fast task-1 parameters (T215)? Only then may T165 change them for
good.
**You need:** no laser (shutter closed). The A3200 help 6.04 on the lab PC. For (b): a full layer `.ogm` file,
e.g. from the DOE folder.

**Steps (a), 10 min:**
1. Restart the A3200 software **just before this step** (the first run of 2026-11-30 was not conclusive because a
   previous program had already set the modes). Enable and home the axes.
2. `python -m lab_checks.program_loading_lab states --axes-safe`

**Steps (b), 1 h:** guide `docs/guides/PROGRAM_LOADING_LAB_TESTS.md`, section "T215". In short:
1. Answer the three A3200-help questions of the section.
2. Back up the parameter file: note its path and `Get-FileHash <file>`.
3. `python -m lab_checks.program_loading_lab taskspeed --axes-safe` (reference, ratio about 1.79).
4. Set the six task-2 parameters to the task-1 values; volatile if the help says that this is possible.
5. Run `taskspeed` again (target 1.00 ± 0.02).
6. `python -m lab_checks.program_loading_lab task2-loaded --axes-safe --file <layer .ogm>`
7. Restore the backup and run `taskspeed` once more (task 1 = 1.40 ms per line).

**Pass if:** (a) the script prints its table without an error. (b) The result is one of feasible / with conditions /
not feasible.
**Send back:** the console output of both, the session folder `mains/lab_checks/program_loading_lab_<date>`, and the
answers to the help questions.

### L4 — Power switching `SET_POWER` (T148)

**Goal:** does the attenuator reach the new power right after `SET_POWER`, or does it need a pause
(`dwell_after_power_s`)? This must be known before the parameter tests.
**You need:** a substrate with a drop, then development and SEM.
**Guide:** `docs/guides/POWER_SWITCH_CHECK.md` (the help questions are there too).

**Steps:**
1. In `lab_checks/power_switch_check.py`, set the `# LAB:` values `RESIN_EDGES`, `CENTER`, `USER`.
2. `python -m lab_checks.power_switch_check --layout`, then `--dry-run`.
3. ⚠ `python -m lab_checks.power_switch_check`. It prints 50 µm lines that switch from 0.25 to 0.75 mW in the
   middle, without a pause and with pauses of 5 / 20 / 100 / 500 ms, at 11 z levels.
4. Develop. SEM: compare the line width right after the switch with the width further along.

**Pass if:** you can name the smallest pause after which the line is as wide right after the switch as further
along.
**Send back:** experiment folder, SEM images, the pause value.

### L5 — Parameter tests version 2 (T149)

**Goal:** the process window (power, speed, spacing), the material start file and the voxel size.
**You need:** L4 done, a substrate with a drop, SEM / confocal appointments.
**Guides:** `mains/parametertest/README_quick_pt.md`, `README_full_pt01.md`, `README_voxel_pt01.md`.

**Steps:**
1. In `parametertest/common.py`, set the `# LAB:` values. **Check `RESIN` and `SUBSTRATE_LABEL`: they currently say
   `IP-S`.** Also check the start file `parametertest/parameter_tests_<resin>.json`.
2. For each test: `python -m parametertest.quick_pt --layout`, then `--dry-run` (note the time estimate).
3. ⚠ `python -m parametertest.quick_pt` → after development, Claude evaluates it and updates the start file.
4. ⚠ `python -m parametertest.full_pt01`, then ⚠ `python -m parametertest.voxel_pt01` (or all of them with
   `python -m parametertest.chain`).
5. Note the polarisation direction relative to x / y (D13), and the estimated vs. actual time of every experiment.
6. Let the camera live feed and the recording run during these prints (L6 steps 3–4).

**Pass if:** all three print without an error; the evaluation gives a power window.
**Send back:** experiment folders, SEM widths, confocal heights, polarisation note.

### L6 — Camera: live feed, calibration, recording

**Goal:** check the camera service (T93), the live feed during a print (T95), the camera calibration (T189) and the
recording (T94). The measured sizes set the recording defaults.
**You need:** no print for steps 1–2; a printed corner mark or another small bright feature for step 2.

**Steps:**
1. Live feed without a print, in `python`:
   ```
   from nanofactorysystem import System
   s = System("<user>", "Zeiss 20x", dhm={"usage": False})
   c = s.camera_service; sub = c.subscribe(); c.start_feed()
   [sub.get(2).index for _ in range(10)]   # 10 frames, increasing index
   s.getimage(); s.optexpose()             # works while the feed runs
   c.stop_feed(); print(c.mode)            # "direct"
   ```
2. Camera calibration: bring the small bright feature to the image centre (20x), then
   ```
   from nanofactorysystem.camera.calibration import calibrate_camera
   cal = calibrate_camera(s); print(cal.report()); cal.save("camera_calibration_20x.json")
   ```
   Run it twice. For 63x, pass `offsets_um=[(0,0),(5,0),(0,5),(-5,0),(0,-5)]`. Then `s.close()`.
3. During an L5 print: pass `camera_feed=True` and `recording={"codec": "avc1"}` to the experiment (in `common.py`
   or a copy of `Experiments/default_experiment.py`).
4. After that print, look at `/recordings` in the experiment: `codec` (`avc1`, or the fallback `mp4v`), file size per
   minute, `fps_actual`. Does the MP4 play in the Windows player? Abort one short print with Ctrl+C: the recording
   should show `end_reason = aborted`.

**Pass if:**
- Step 1: about 5 frames/s and no driver error.
- Step 2: the two runs agree, and `cal.camera_pitch()` ≈ `cameraPitch` in `~/nanofactory.json`.
- Steps 3–4: the print time with the feed is the same as without; the MP4 plays.

**Send back:** console output, both calibration JSON files, codec / size / fps numbers.

### L7 — Axis, camera and DHM orientation (T183)

**Goal:** record which image direction +x / +y is in camera, DHM, SEM and confocal, and whether a print comes out
mirrored. This is observation only; no code changes (axis rule).
**You need:** L6 step 2 done; two drops (one DOWN, one UP); SEM / confocal.

**Steps:**
1. Jog +x by 20 µm, then +y by 20 µm. Note in which direction the scene moves in the camera live image and in the DHM
   image (`python -m lab_checks.dhm_live --user <user> --objective "Zeiss 63x"`).
2. ⚠ Print an asymmetric mark once with drop DOWN and once with drop UP: any experiment with corners and a QR code
   (the double corner marks the orientation), or the L mark of a parameter-test header.
3. Develop. Look at both in camera, DHM, SEM and confocal.
4. Compare the room with the sketch: +x to the back, +y to the right.

**Pass if:** for each image you can say: +x is screen ⟨up/down/left/right⟩, +y is ⟨…⟩, the QR code is readable /
mirrored about ⟨x / y⟩.
**Send back:** that table and the images. Claude enters it into `docs/design/COORDINATE_FRAMES.md`; then you decide
GUI-E11.

### L8 — Galvo ↔ stage calibration and stitching (T204)

**Goal:** measure the tile error of stitched structures before and after the calibration.
**You need:** a substrate with a drop; a microscope / confocal afterwards.
**Guide:** the docstring of `lab_checks/galvo_stage_check.py`, background in `docs/design/STITCHING_IFOV_OFF.md`.

**Steps:**
1. Set `RESIN_EDGES`, `CENTER_CALIBRATION`, `CENTER_CHECK` (`# LAB:`).
2. `python -m lab_checks.galvo_stage_check --layout`, then `--dry-run`.
3. ⚠ `python -m lab_checks.galvo_stage_check`: it prints a calibration grid and an uncalibrated 2 × 2 vernier,
   writes `galvo_stage_<objective>.json`, then prints the calibrated vernier. The console lists the border offsets
   before and after.
4. Read the verniers under the microscope: offset = index × pitch / divisions.

**Pass if:** the offset after the calibration is clearly smaller than before, and camera and microscope agree.
**Send back:** console output, the calibration JSON, microscope readings.

### L9 — Axis exercise T0–T4 (T231)

**Goal:** check the short axis movements before the first print with `AXIS_EXERCISE = True`.
**You need:** no substrate under the objective, or Z far away; laser shutter closed.
**Guide:** `docs/guides/AXIS_EXERCISE.md`.

**Steps:** note X, Y, Z before each step.
1. `python -m lab_checks.axis_exercise_check run --step T0`, then `--step T1` (each asks you to type `yes`).
2. `--step T4`: does a single `CW` command run a full circle?
3. `--step T2` and `--step T3` (full size); time them.

**Pass if:**
- The first circle runs clockwise and the second counter-clockwise, seen from above.
- The end position equals the start ± 1 µm.
- There is no axis fault.
- T2 takes ≈ 2.5 min and T3 ≈ 2 min 15 s.

**Send back:** the `axis_exercise_runs/*/result.json` files and your notes.

### L10 — Golden Print GP-01 (M1)

**Goal:** the one reference data set for all four repositories (golden base).
**You need:** the print parameters from L5; an external drive ≥ 50 GB; a calibration target; SEM / confocal.
**Guide:** `docs/guides/GOLDEN_BASE.md`.

**Steps (short form; the guide has the details):**
1. In `Experiments/golden_base/gp01.py`, set the `# LAB:` values and the L5 parameters, and set
   `PARAMETERS_FROM_LP4 = True`.
2. `python -m Experiments.golden_base.gp01 --objective 20x --layout`, then `--dry-run`, then ⚠ without option.
3. `python -m Experiments.golden_base.gb_campaign --experiment <folder> --protocols C D E F`
4. The same with `--objective 63x`.
5. Develop. `python -m Experiments.golden_base.gb_campaign --experiment <folder> --protocols B --shift-um DX DY`
6. `python -m nanofactorysystem.storage.golden_base export <folder> <GB-v1>\GB-raw\<objective>\<name>`
7. Confocal heights and SEM of all reference structures.

**Pass if:** every structure has 32 DHM frames before and after; `gb_campaign.jsonl` lists C–F and B.
**Send back:** folder paths on the external drive.

### L11 — Operator mail (T206)

**Waits for:** the mail server, port and account (ask IT; decision T206-a).
**Guide:** `docs/guides/MAIL_NOTIFICATION.md`: test mail, one print aborted with Ctrl+C after the first layer, one
print to the end, one print with the network cable pulled (the log should say `Mail … not sent`).

### L12 — Lab day program types (T167)

**Waits for:** (1) the answers to the A3200-help questions in `docs/design/LAB_DAY_T167.md` §3 (arcs on the galvo
in IFOV, arc speed, `LASEROVERRIDE`, blending in IFOV), which you can look up at the lab PC in 15 minutes, and (2) L4.
Claude then writes `lab_checks/program_types_check.py` and the steps. Content: CW / CCW arcs (radius 2 / 5 / 20 µm),
speed series 0.1–5 mm/s on fine structures, `LASEROVERRIDE` timing at line ends, `VELOCITY ON` / `OFF` at corners,
plus the open feature items `power_map` and `voxel_material` (size against the design in SEM / DHM).

### L13 — z-following slicing, LZ-1 / LZ-2 (T270)

**Goal:** before the first z-following print (LZ-3, T275), check without laser that the controller runs paths that
move A, B and Z together (LZ-1), and measure how well Z follows ramps and sines (LZ-2).
**You need:** no substrate under the objective, or Z far away from it; laser shutter closed. Motion Composer with the
Digital Scope. 63x (or pass `--objective "Zeiss 20x"`).
**Design:** `docs/design/Z_FOLLOWING_SLICING.md` §8.

**Steps:**
1. Read the current position X, Y, Z (mm) in Motion Composer. Run the setup program of an IFOV experiment once (or any
   IFOV print header), so that the IFOV configuration is loaded.
2. `python -m lab_checks.z_follow_check --at X Y Z --dry-run`. It writes 15 programs and `manifest.json` into
   `lab_checks/z_follow_runs/<timestamp>/` and prints lines, estimated time and Z range of each. Every program has
   `GALVO LASEROVERRIDE A OFF` and no power statement; the script refuses anything else.
3. **LZ-1.** On task 2, load and run `LZ1a_ifov_on.pgm`, then `LZ1b_ifov_off.pgm`, then `LZ1c_long_part1` … `part3`
   one after the other. Note any load error, task error or axis fault.
4. **LZ-2.** In the Digital Scope, record Z PositionCommand and PositionFeedback, A, B, X and Y PositionCommand
   (1 kHz or faster, trigger on the program start). Run and record each `LZ2a_ramps_F*`, `LZ2b_sine_A*_F*` and
   `LZ2c_hold_F*` program (`F5` = objective speed, `F1` = `--low-speed`). Export every recording (file name = program
   name).

**Pass if:**
- LZ-1: every program loads and runs to `END PROGRAM` without an axis fault, with IFOV on and off; the parts of LZ1c
  run one after another.
- LZ-2: the recordings exist; the evaluation (amplitude ratio and lag per period, whether `ZF1` limits a coordinated
  move, overshoot at the hold steps) is done by Claude and sets `max_slope` and `surface_speed`.

**Send back:** the run folder (with `manifest.json` and `dry_run.json`), the scope exports and your notes (faults,
noises, anything unusual).

---

## A — Alongside normal prints

No extra print. Look at these when they happen and send what you see.

| What | When | Look for |
|---|---|---|
| Interface confirmation (T205) | every plane / layer detection | in the log, the last `Step n (fine …)` line reads `hit`, `confirmed = true`; how often `reopening the search` appears |
| 20x plane fit with two focus ranges | when the log reports two ranges | the range with the larger z is kept, and that is the resin interface |
| Early-end message (T174) | at an early end or task error | `Program ended early … (mode …, status0 …; axis faults: …)` names the fault |
| X-axis fault (T171) | at the next fault | time, axis, fault name; memory of `A3200CallbackService` in the Task Manager |
| Progress output (T235, T254) | any print with the library loader | the console shows `layer j / N`, `part k / m` and the line every 15 s, in the VS Code terminal and in PowerShell |
| Left-over files (T257, T236) | once, around a print | before: `python clean_exec_files.py` (list), then `--delete`; `python lab_checks/file_locations_check.py before`; print; `… after` → `RESULT: OK, nothing left over` |
| "No disk space" warning (T256) | when it appears again | the exact text (screenshot), which window and PC, time, free space of `C:` and the data drive |
| Legacy DHM path (old A9.5) | any print with `dhm_usage=True` | the OPL scan reports a motor position, `opl.txt` is written, the holograms are in `experiment.h5`, no `dhm_service` line |

---

## Not at the lab PC

- **DHM-PC visit DP1** (installation, GPU K14, inventory and binding test DL-H1, safety of the legacy server,
  pixel size), **DP2** after DL-H2 (service in production): `_system/LAB_PC_CHECKS.md` Part B. Book DP1 when it
  suits you. The calibration target is needed there and in L10.
- **EX**: copy the ZIPs from `Code/_exe_build/dist` to a PC without Python and follow `docs/gui/EXE.md` of
  OffAxisHolo and MIRA (start, open, reconstruct / evaluate, export, close).
- **Real-data checks** of MIRA / OffAxisHolo: `_system/LAB_PC_CHECKS.md` Part C.
- **Optional, any time:** Fresnel lens phase step (T190); focal-point script (T36).

## Where the details live

| Topic | File |
|---|---|
| Program loading, T215, session history | `docs/guides/PROGRAM_LOADING_LAB_TESTS.md`, results in `docs/design/PROGRAM_LOADING.md` §6 |
| Power switch | `docs/guides/POWER_SWITCH_CHECK.md`, `docs/design/POWER_SWITCH_CHECK.md` |
| Parameter tests | `mains/parametertest/README*.md`, `docs/design/PARAMETER_TESTS.md` |
| Axis exercise | `docs/guides/AXIS_EXERCISE.md` |
| Golden base | `docs/guides/GOLDEN_BASE.md` |
| HollowRect chain | `docs/guides/HOLLOW_RECT_CHAIN.md` |
| Mail | `docs/guides/MAIL_NOTIFICATION.md` |
| Where a run leaves files | `mains/lab_checks/FILE_LOCATIONS.md` |
| Lab day program types | `docs/design/LAB_DAY_T167.md` |
| Coordinates | `docs/design/COORDINATE_FRAMES.md` |
