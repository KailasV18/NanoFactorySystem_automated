# TODO

<!--
Format rules (for humans and Claude):
- ID: T<number>, never reused. Follow-ups reference their origin: "(follow-up of T3)" or "(found during T3)".
- Phase: every open todo carries "[phase: <n>]" (see "Phase plan"). Backlog todos carry "[phase: B]".
- Priority: high | medium | low
- Size (optional): S (hours) | M (about a day) | L (several days)
- Depends on: IDs or "–". IDs of the other repositories are allowed: K…/L… (OffAxisHolo),
  DL-… (DHMConnect), MI-… (MIRA); G… are the global decisions in docs/system/SOFTWARE_PLAN_OVERVIEW.md.
- Done when: one line or sub-bullets; every criterion must be verifiable.
- "Decision:" marks a question to the maintainer (working rule 3).
- Sort "Open" by phase, then by blockers/dependencies, then priority.
- "Done" is a staging area: the status review routine moves entries to ARCHIVE.md.
- Ideas that are not scheduled yet live in `future_todo.md` (F<number>). Never implement them
  unless they are moved into this file.
-->

## Phase plan

Target state of phases 0–4 (reached 2026-10-01): one `main.py` per substrate lists several experiments.
Each experiment is stored in a self-contained HDF5 file (plus redundant JSON copies) under a default
location, can be restarted, and has a short summary. Structures are sliced with measured voxel dimensions
from a voxel database.

Target state of phases 5–10 (added 2026-11-15 from the system plan, `docs/system/SOFTWARE_PLAN_OVERVIEW.md`):
an information model material → substrate → experiment → structure with settings per structure; DHM
captures through measurement recipes and the `dhmconnect` service on the DHM-PC (products instead of raw
holograms, legacy path still selectable); operating modes `off` / `monitor` / `shadow` (later `correct`)
with an evaluation after every layer capture; a camera live feed; a core that a GUI can drive.

| Phase | Topic | Todos | Gate before the dependent todos start |
|---|---|---|---|
| 0 | Concept: metadata audit, storage and substrate design | T41, T42 (done) | T42 approved by the maintainer |
| 1 | Consistent execution parameters | T43, T44, T45, T46, T58 (done) | – |
| 2 | Experiment storage | T47, T48, T49, T50, T55, T56, T57, T59 (done) | – |
| 3 | Experiment scripts and substrate main | T51, T52 (done) | – |
| 4 | Voxel database and voxel-aware slicing | T53, T54, T31 (done) | T53 design approved by the maintainer |
| 5 | Concept for phases 6–10 | T70, T71, T72, T73, T74, T100 (done; all approved 2026-11-18) | – |
| 6 | Information model | T75, T76, T77, T79 (done), T78, T80, T81, T101, T108 (T103 → F39) | – |
| 7 | DHM service integration | T83 (done), T82, T84, T85, T86, T87, T105, T106 | T84 needs DHMConnect DL-C1, DL-C2; T87 needs DL-H2 and K14 |
| 8 | Operating modes and calibration | T88, T89, T90, T91, T92, T104, T107 | T90 needs MIRA MI-53 for the real evaluator; T104 needs MIRA MI-41 for the fit; T107 needs OffAxisHolo K10 for the sweep |
| 9 | Camera live feed | T102, T93, T94, T95, T189 | T102 before T93 (hard prerequisite, `CAMERA_LIVE.md`) |
| 10 | Core ready for a GUI | T96, T97, T183–T188, T200 | T185 waits for the result of T183; axis rule below |
| 11 | Standard test prints (PTD-01), **priority** (decision D7 of `TEST_PRINT_PTD01.md`) | T136–T161, T163 (done; T148/T149 open), T162 (in progress, T164), T164 | T148 before T149 |
| 12 | System GUI version 0 (F15) | T191–T199 | T191 approved by the maintainer; needs T97, T184, T186 and OffAxisHolo L10 (`nfqt`) |
| 13 | Z-following slicing for height maps (maintainer request 2026-12-19, implement now; `docs/design/Z_FOLLOWING_SLICING.md`, approved 2026-12-19, Z5b decided the same day) | T275, T276 (T266–T274, T277–T279–T281 done) | T275 / T278 (lab) before T276 |
| B | Backlog (from T19 `todo_notes.md`, lab checks, follow-ups) | T67, T69, T109, T111, T112, T114, T215 → T165, T218, T166, T167, T219, T223; maintainer requests of 2026-12-02: T201–T204 (high), T206 (in progress); T207, T208 | T201 approved before T203 |

Phases 6, 9 and 10 are independent of each other. Phase 7 can start with T82, T83 and T85 before
`dhmconnect` exists. Phase 8 needs T83 and T85. Phase 11 is independent of phases 7–10 (it builds only on
the done phases 4 and 6), has priority over the other open phases (decision D7, 2026-11-25) and must not
change existing code (maintainer decision 2026-11-25). Target of all phases: Release V1.0 as defined by the
decision session of 2026-11-17/18 (`docs/system/SOFTWARE_PLAN_OVERVIEW.md` v0.4).
Phase 12 and the new todos of phases 9 and 10 (T183–T200) come from the review of the colleague's GUI software and
the GUI decisions GUI-E1–E11 of 2026-12-02 (`Code/Output_Software/`, files 40 and 80); phase 11 keeps its priority.
Axis rule (maintainer, 2026-12-02): the design and the GUI do **not** take display axes into account for now, and nothing fundamental is changed — stage coordinates, their signs, `Transform.P2D`, the galvo rotation, the layout / field / tile conventions and the program generation stay exactly as they are, because a change can damage the system. The camera orientation does not match the axes and still has to be checked (T183, F44). Any change to a convention is a separate todo after an explicit decision of the maintainer.

### Working rules for Claude Code (in addition to CLAUDE.md)
1. Phase 11 (PTD-01) goes first (decision D7 of 2026-11-25); lab blockers such as T134 stay with the
   maintainer. Otherwise pick the first open todo of the lowest unfinished phase whose dependencies are done. Phases 6, 9 and 10
   may run in parallel once their design is approved. Take phase B todos only when nothing else is
   available or the maintainer names one; T69 (lab check) is done by the maintainer on the lab PC.
2. Design todos end with a document in `docs/design/`. After writing it, move the todo to "Blocked" with
   "Blocked by: waiting for maintainer approval". Implementation that depends on it starts only when the
   document contains the line `Status: approved <date>`. T70–T74 are approved (2026-11-18); where a design
   document's proposal table and its "Decided" section differ, the "Decided" section wins.
3. If a todo leaves a decision open (marked "Decision:"), propose an answer in the todo or design
   document and ask the maintainer before implementing the part that depends on it.
4. The real-hardware path stays the default. Every behaviour change gets a dummy-backend test; golden
   files may only change when the todo says so, and the reason goes into WORKLOG.md.
5. Keep extension points that a todo names (e.g. for DHM products, dip-in, phase data), but do not
   implement items from `future_todo.md`.
6. At the end of each phase run `python -m pytest` (incl. the dry run in `test/integration/`) and append a
   WORKLOG.md entry "[Phase <n>] Phase summary" with the finished todos, open follow-ups and anything the
   maintainer has to check on the lab PC.
7. `dhmconnect` and `mira` are optional dependencies. `python -m pytest` keeps passing without them.
8. The legacy DHM path (`Dhm`, `DhmClient`, protocol v6) and today's hologram counts stay the default until
   the maintainer switches. Golden command logs must not change in the legacy mode.
9. No reconstruction, registration, fusion or stitching code here: these belong to OffAxisHolo and MIRA.
   If a todo seems to need it, add a todo in the other repository's `TODO.md` instead (or ask).

## Open decisions (maintainer)

All global decisions G1–G10 and the decisions of the design documents T70–T74 are taken (decision
session 2026-11-17/18, master plan v0.4). Still deferred and relevant here:

| ID | Decision | When / by what | Blocks |
|---|---|---|---|
| M7 | Tolerances / thresholds for registration and comparison | after a sufficient data base (M4 study with OffAxisHolo K13, MIRA MI-31) | default thresholds of T91 (stay empty until then) |
| – | `pose_tolerance_um` for 20x / 63x | measure (T104) | final values in T89 |
| – | Final defaults for positions / frames / offset of the plan generator | after the speckle / position study (M4) | final values in T85 (start values exist) |
| – | Final default z per objective | focus study OffAxisHolo K10 | fallback value of T107 |
| PTD-01 D9 | Does `SET_POWER` inside a running program wait for the attenuator? (`docs/design/TEST_PRINT_PTD01.md` §12.1) | lab check T148 (lines only, several dwell levels) before the parameter tests | `dwell_after_power_s` value; T149 |
| GUI-E11 | Whether and how a system-wide axis convention is introduced (sketch of 2026-12-02 is an observation only); which axis the `sample` frame mirrors per drop direction; camera and DHM-camera orientation | after the checks of T183 and F44 | T185; any change of a convention |
| T206-a | Mail server, port / security and account for the operator mail (`docs/guides/MAIL_NOTIFICATION.md`) | maintainer (IT of the institute) | lab check A9.3 of T206 |
| P3–P5 (T276) | (P1/P2 decided 2026-12-20, T283) Default of the tops, seam offsets and lag compensation, scope of the cells (also uniform / adaptive) (`docs/design/PATH_OPTIMIZED_HATCHING.md` §4) | maintainer; P4 after T275 | implementation of T276 |

## Decided

| ID | Date | Result (details: master plan v0.4 §6 and the design documents) |
|---|---|---|
| G2 | 2026-11-16 | JSON Schema plus example messages in `dhmconnect/schemas/`, vendored here as test fixtures. |
| G3 | 2026-11-18 | PySide6 + pyqtgraph for the system GUI (F15) and the OffAxisHolo GUI. |
| G4 | 2026-11-18 | Separate `propagation_index` and `n_surround`; z stored with its index; in-situ only resin indices; focus from the corner markers (T107), fallback 63x −2.6 µm at n = 1.0; `phase_sign` in the parameter set. |
| G5 | 2026-11-18 | G5-new: compute on the DHM-PC, control on the Work-PC; stitched `LayerProduct` per structure and layer (N1), group protocol (N2). |
| G6 | 2026-11-18 | Target comparison on the Work-PC (this side calls `mira.evaluate_layer`). |
| G7 | 2026-11-18 | Material registry here = master; snapshot in `CaptureContext` / `experiment.h5`; JSON export for offline use; states `uncured`, `cured_in_resin`, `cured_developed` with `wavelength_nm`; SZ2080 at 674.994 nm: uncured 1.508, cured 1.52 (T108); no silent defaults. |
| G8 | 2026-11-18 | V1.0 on the Koala SDK (DHMConnect DL-H1 chooses pythonnet or a C# gateway). |
| G9 | 2026-11-18 | Lab PCs install tagged releases from GitHub with a lock file; DHM-PC Python 3.14; this repository keeps `requires-python >= 3.12`; the Work-PC follows after the mvIMPACT / NumPy 2 check. |
| G10 | 2026-11-18 | SA1 a-priori mask (default); `occupied_um` + `pose_tolerance_um` in `CaptureContext`; calibration cross + square (T104); SA6 stitching algorithm in MIRA; background tiles at the object raster positions (SI3). |
| SI1–SI4 | 2026-11-18 | `DHM_SERVICE_INTEGRATION.md` §10.1 (formerly D1–D4). |
| OM1–OM5 | 2026-11-18 | `OPERATING_MODES.md` §8.1 (formerly O1–O5). |
| C1–C5 | 2026-11-18 | `CAMERA_LIVE.md` §8.1; T102 before T93. |
| P1–P3 | 2026-11-18 | `GUI_READINESS.md` §7.1; restart rule after `stop_now()`. |
| D6, D7 | 2026-11-18 | Calibration in the service, legacy `optimage` / `motorscan` stay selectable; `keep_raw = all` in V1.0, `publication` option (T105). |
| DL-A3 a | 2026-11-18 | `config_hash` + parameter-set id in every message; the full parameter set once per hash in `experiment.h5` (T79). |
| M4 / T85 | 2026-11-18 | One plan generator here (T85), one algorithm in MIRA; at least 9 positions per structure; jitter with stored seed; start values in T85. |
| M6 | 2026-11-18 | This side rasterises the target at least as fine as the product (T89). |
| Parameter tests v2 | 2026-11-25 | `docs/design/PARAMETER_TESTS.md` §3–§8: single stage, absolute axes, 0.1–1.0 mW linear, 60 µm fields a/b, label and support power 0.5 mW, anchoring 1 µm, header 3 + 1 bits, Quick PT walls and pads, Full PT-01 values, Voxel PT-01 one power per experiment (gap cells 100 µm apart, 3 × 4), one material start file. |
| PTD-01 D1–D8, D10–D16 | 2026-11-25 | `docs/design/TEST_PRINT_PTD01.md` §12.2: DOWN order kept; reduced corners with QR; `p_ref_factor` 1.5; 1 replicate (later 3); gaps 2 / 4.5 µm; golden program F3; phase 11 with priority; stage-A start values in one JSON per material; F7 bases 6 × 6 µm with pillars 2–10 µm; F2 pedestals 2 × 3 × 3 µm with 2 µm gap; line middle only; polarisation measured before stage B; recalibration rule documented only; anchoring 1.5 µm for volume cells; in-layer order `row_by_row`. |
| Todo review | 2026-11-26 | Review with the maintainer of every todo of this repository outside the DHM / MIRA / real-time scope (phases 7–9 except T102 and T79 not reviewed): decisions recorded in T69, T81, T96, T97, T101, T102, T109, T111, T112, T114, T122, T124, T129, T130, T133, T135, T148, T149, T153, T154, T164; new T165–T167; T126 → F38, T103 → F39; T134 done. |
| X-A, X-B, X-C | 2026-11-18 | `Information_Mehrere_Experimente.txt` and `todo_claude/` moved to the local attic; `docs/ATTIC_INDEX.md`. |
| GUI-E1–E10 | 2026-12-02 | Review of the colleague's GUI software (`Code/Output_Software/40_Offene_Entscheidungen.md`): own small repository `nfqt` for domain-free Qt building blocks (E1); the system GUI may embed OffAxisHolo / MIRA views, but **nothing is computed on the Work-PC** (E2); `mira.gui` views plus a small program (E3); UI metadata via `dataclasses.field(metadata=…)` (E4); pyqtgraph map on one layout model (E5); video stays C2, CPU measurement → F42 (E6); uv by default, EXE only for hardware-free viewers (E8); English UI with `tr()` (E9); the colleague allowed reuse of his code: template for version 0, never a 1:1 copy (E10). Todos T183–T200, F42, F43. |
| GUI-E11 (provisional) | 2026-12-02 | Axis convention of the maintainer's sketch "Production Room Top View": +x points to the back of the production room, −x to the front; +y points to the right, −y to the left (seen from above by an operator standing at the front; y runs along the substrate length, x across its width); z is 0 at the top and positive downwards. The frame is right-handed (x × y = +z, downwards). Default map view "top view from the front": screen up = +x, screen right = +y. **Amended the same day:** the sketch is recorded as an observation only; the design and the GUI do not take display axes into account for now and nothing fundamental is changed (axis rule in the phase plan); checks in T183 and F44. |
| T207 | 2026-12-05 | The power command writes a fixed number of decimals (6, like the other commands); the golden programs are re-recorded once (approved). |
| T174-a | 2026-12-05 | Remove the legacy `LINEAR X.. Y..` of the layer header (it moves to the start position of the layer, not to a fixed point, and the setup lines already move there). When implementing, check that every sub-program (split parts, continuation, restart) moves to the correct position in its own setup block. Golden programs re-recorded (approved). The approval covers this item only; the axis rule stays. |
| T96 | 2026-12-05 | `plot_experiment(show=False)` is the default; the entry scripts open the saved `experiment.png` in the Windows image viewer (`os.startfile`, separate process, the run continues); the blocking window stays an option (with T97). |
| T191 | 2026-12-05 | The GUI sketch is lost: T191 no longer waits for it; screens from the review blueprints (`Output_Software` 50, 80 §2.4) and GUI-E1–E11; approval of the design document stays required. |
| T210 | 2026-12-05 | One parameter set per objective **and** phase; further configurations can be loaded later; the fixed instrument parameters (e.g. pixel pitch per objective, wavelength) are identical across all materials, i.e. kept separate from the material- / phase-dependent part. |
| T67 | 2026-12-05 | First evaluation: structure heights from the DHM `LayerProduct` against the target (MIRA `evaluate_layer`); further evaluations (voxel sizes, camera before / after, DHM coverage) later. |
| S1–S8 (T201) | 2026-12-05 | S1 `LAYER_FIRST` with snake order, `TILE_FIRST` selectable; S2 tile size: with the DHM it is bounded by the DHM field of view — 63x at most 70 × 70 µm (DHM FOV ≈ 85 µm), other objectives with the same ratio (≈ 0.82 × DHM FOV; 20x estimated ≈ 270 µm DHM FOV → ≈ 220 µm tile, marked `unverified` until measured); without the DHM up to 0.95 of the objective field of view; objective FOV (63x 150 µm, 20x 500 µm) and DHM FOV become configuration parameters; S3 hard mid-line cut; S4 option A (program generator); S5 automated calibration: a program prints a differential point grid (stage-written grid and galvo-written grid in one camera field) plus a 2 × 2 tiling with verniers, the camera captures it after the print, a least-squares affine fit (rotation, scale per axis, shear, offset, residuals) writes `galvo_stage_<objective>.json` next to the attenuator calibration (path in `nanofactory.json`), loadable as the IFOV_off stitching setting; synthetic test; S6 the current calibration file is loaded at every experiment start and every restart (it may have changed) and stored as a snapshot in `experiment.h5`; residual and age limits only warn; S7 settle dwell 0.2 s (checked in T204); S8 height-function structures first, then slicer-based; basic drawings are never tiled. |
| T183 | 2026-12-05 | The frame names of the coordinate document are approved only after lab check A9.7 (camera and DHM orientation). |
| S8 / T203 / T213 (2026-12-06) | 2026-12-06 | Slicer structures: a grid whose cell is the printable field (S2, with or without the DHM) is laid over any input (PNG, STL, other 3D files), every layer is cut at the grid lines and the tiles of a layer are printed one after another (implemented with one program per (layer, tile), because the splitter and the continuation repeat only the header); a changed galvo calibration at a restart only warns and a started structure keeps its built transform (the calibration does not change the print itself); the 2 × 2 vernier check becomes a lab check (T204) and is fully programmed beforehand. |
| Z1–Z11 (T266) | 2026-12-19 | `Z_FOLLOWING_SLICING.md` §4: `HeightMap_IFOV` first, tpp_slicer and meshes later (F48); two methods, `z_method="band"` (slicing dependence: a layer writes the tops inside its band, Z moves less than Δ) and `"surface"` (surface following: flat planes, then one layer with every top); one power per layer (power inside a layer later, F49); `min_top_gap` g from the script (large enough that the top exposure does not only lengthen the voxel below, small enough that it still connects): a plane closer than g below the top is skipped and the column gets its top exposure instead; plane pitch Δ − g; ramp up to `max_slope` (`"auto"` = Z speed / writing speed), above it split (default) or hold (galvo stays, Z finishes the step); top offset 0; serpentine stays an option, path-optimised hatching after the lab comparison (T276); a slower writing speed for surface layers is allowed as an option; the voxel length is the operator's responsibility; implement now, lab checks afterwards. Still proposed: Z5b. |
| Z5, Z5a, Z7, Z12–Z14 (T266, correction) | 2026-12-19 | Maintainer correction of the layer model: planes k·Δ (not k·(Δ − g)), a 3.5 µm structure at 0.35 µm has 10 layers; every column is exposed in all planes up to its top and once at its top, rounded to the height step `z_step` (0.05 µm: at most 7 levels per layer, Z moves at most Δ − s inside a layer); g only prevents a double exposure (the one plane less than g below a top is skipped, all planes below stay); contour-following paths for the tops brought forward before T275 (`path_mode="contour"`); `bulk_hatch` for the planes — commits: `755634e`, `26cba09`, `1f903ff`, `3349d09` (T280, T281). |
| Z5b (T266) | 2026-12-19 | Columns lower than `min_top_gap` are printed once at their height (default `low_columns="print"`; without a socket no flat bottom layer under them); g only prevents a second exposure closer than g, it is no lower limit; `"skip"` stays selectable — commits: `220afbb`, `d5b077c`. |
| Z15 (T280) | 2026-12-20 | No bulk power and no bulk hatch: socket, flat planes and tops are written with the same power and the planes with the tops' line distance (a differently written bulk would need more layers, bulk and top layer get in each other's way); the socket keeps its own slice and hatch. `bulk_power` / `bulk_hatch` removed from `HeightMap_IFOV`, `BULK_POWER_mW` / `BULK_HATCH_UM` from `main_PNG` (Z14 revised); uppercase power constants spelled `_mW` in all scripts — commits: `5000c50`, `b716814`. |

## Open

### Phase 5 — Concept

### Phase 6 — Information model

- [ ] T101: Find out which controller states persist between programs and experiments (found during T70) [phase: 6]
  - Priority: medium
  - Size: S
  - Depends on: – (lab PC; A3200 manual, F11)
  - Decided 2026-11-26 (maintainer): the lab check runs as a step without laser in lab session 3b (T153).
  - Done when:
    - it is known from the A3200 manual and a check on the lab PC whether `GALVO ROTATION A -0.6`
      (`SetupIFOV`), `GALVO LASEROVERRIDE A AUTO`, `RAMP MODE RATE` / `RAMP RATE 0`, `LOOKAHEAD FAST` and
      `METRIC` (IFOV layer programs) persist after a program task ends, into the next program and into the
      next experiment of the same controller session (`DefaultSetup` resets none of them);
    - the result is recorded in `docs/design/INFORMATION_MODEL.md` §7 and WORKLOG.md, and the reset
      commands that `DefaultSetup` and `SetupIFOV` each need to reach a defined state regardless of what
      ran before are listed for T78 (the setup is sent before every structure, decision M2);
    - if a state leaks into `IFOV_off` experiments today, a `fix:` todo exists.
  - Status 2026-11-26: lab step `states` written (session 3b, commit `1c8d3d1`); open: the lab run and the evaluation
    into `INFORMATION_MODEL.md` §7.
  - Status 2026-11-26: lab step `states` written (session 3b, `1c8d3d1`); open: the lab run.
  - Status 2026-11-30 (lab session 3b, `PROGRAM_LOADING.md` §6.4): not conclusive. The modes were already at the setter's values before the setter ran (the dry IFOV layer of `layer-dry` had just run) and no phase changed them, not even `DefaultSetup`; the rotation probe read 0 in every phase. Open: repeat `states` right after a restart of the A3200 software.

### Phase 7 — DHM service integration

- [ ] T87: Lab check of the service mode [phase: 7]
  - Priority: high
  - Size: M
  - Depends on: T86, DL-H2, K14
  - Done when:
    - a lab-check script has run on the lab PC against the real service and every point of its
      checklist is recorded in `WORKLOG.md`, including a comparison of the products with an offline
      reconstruction of the same raw data.

#### Reference: DHM recipe fields

The approved field list with defaults is `docs/design/DHM_SERVICE_INTEGRATION.md` §5 (2026-11-18:
`keep_raw = all`, `publication`, background `per_structure`, `group` as `GroupSpec`, `reference_exclusion`,
`unwrap`, `unavailable = abort` after a failed reconnect). Selection policies offered by OffAxisHolo
(`realtime/selection.py`): `all`, `threshold`, `robust` (median / MAD on `robust_metrics`, factor
`robust_k` 3.5), `best_k`; `min_frames` (default 1) is always enforced and reported. The propagation
distance comes from the experiment focus (T107) or the parameter set and is stored with its
`propagation_index` (G4).

### Phase 8 — Operating modes and calibration

- [ ] T88: Operating mode in specification and storage [phase: 8]
  - Priority: high
  - Size: S
  - Depends on: T72, T78
  - Done when:
    - `FeedbackMode` (`off`, `monitor`, `shadow`, `correct`) is a field of the experiment with an
      override per structure, default `off`, stored and shown in the summary;
    - `correct` is refused with a clear error while no controller is registered.

- [ ] T89: Layer targets [phase: 8]
  - Priority: high
  - Size: M
  - Depends on: T78
  - Done when:
    - a pure rasteriser produces a `LayerTarget` (expected height map and exact mask after layer n in µm,
      grid with `pixel_um = min(half hatch distance, product pitch)`, area-weighted edges, position,
      material, `domain`) for sliced structures from the toolpath job, and it is stored (M6);
    - drawn structures: toolpath + voxel model, otherwise footprint only with a warning; `shadow` stays
      allowed with a footprint target (OM1);
    - the capture context carries `occupied_um` (all printed matter in the field of view, stage µm) and
      `pose_tolerance_um` for the a-priori reference mask (G10 SA1 / SA2), with `reference_exclusion`;
    - a test checks the target of a simple block against its analytic shape, including edge weights.
  - Later (not V1.0): target source `design_heightmap` (grey-value height map, explicit grey → height
    mapping, pixel ≤ 50 nm, area-averaged down).

- [ ] T90: Evaluation hook after a layer capture [phase: 8]
  - Priority: high
  - Size: M
  - Depends on: T86, T88, T89, MI-53
  - Done when:
    - after `measure(layer)` an `Evaluator` receives product, target and context and returns a
      `DeviationReport`, which is stored under `/analysis` (uses the access layer of T66 / T67);
    - the default evaluator is an adapter to `mira`; without `mira` the modes other than `off` are
      refused with a clear message; the dummy backend has a fake evaluator;
    - the hook can run without blocking the print (OM2); `wait_for_evaluation` per structure (default
      `false`, always `true` in `correct`) makes the next layer wait;
    - the comparison domain is chosen automatically (phase preferred, else height) or fixed per spec
      (OM4); reports go to `/analysis/captures/<id>/deviation` with `source = "nanofactorysystem.feedback"`
      (OM5).
  - Note (2026-11-18): MIRA MI-53 is done: `mira.api.evaluate_layer(product, target, context, settings)`
    with `LayerProduct` / `LayerTarget` from `mira.products` / `mira.targets` (`from_message`); `context`
    needs `parameter_set.phase_sign` (or `phase_sign`), `source`, optional `registration`; `settings` keys:
    `domain`, `sigma`, `k`, `shift_um`, `min_coverage`, `segments` (MIRA commit `f513ef0`).

- [ ] T91: Behaviour of `monitor` and `shadow` [phase: 8]
  - Priority: medium
  - Size: M
  - Depends on: T90
  - Done when:
    - `monitor` logs RMSE, MAE and validity per layer, warns above the threshold of the spec and can
      stop the structure by rule (opt-in, OM3); the default thresholds stay empty until M7 is decided;
    - `shadow` additionally asks a `Controller` for a `CorrectionPlan` and stores it without
      applying it; the default controller returns an empty plan;
    - both are shown in the summary and covered by dummy tests.

- [ ] T92: Simple process model in the simulated world [phase: 8]
  - Priority: low
  - Size: M
  - Depends on: T90
  - Done when:
    - the dummy world can produce layer products from the printed programs with a simple height per
      dose model and a configurable disturbance, so that the modes can be dry-run end to end.

- [ ] T104: Calibration procedure writing field ↔ camera ↔ DHM (G10 SA2) [phase: 8]
  - Priority: high
  - Size: L
  - Depends on: T83, MI-41 (fit)
  - Done when:
    - a simple program prints a cross + square; the cross gives the offset of the centres, the square
      rotation / scale / shear; the cross is additionally imaged at known stage offsets (e.g. 3×3) for an
      affine least-squares fit independent of the galvo scale; per objective, camera and DHM separately;
    - the result is a versioned calibration file (date, objective, id, residuals) loaded with the
      parameter set; id + copy are stored in `/calibration/dhm/mapping`; it stays valid until someone
      touches the hardware; manual recalibration at any time; optional quick check at the start of an
      experiment;
    - until a calibration exists: rotation 0, nominal pixel size, generous tolerance (documented);
    - dummy test with a synthetic mapping; `pose_tolerance_um` for 20x / 63x measured on the lab PC.
  - Note (2026-11-19, MIRA MI-11 / MI-41): the model, the file format (`StageImageCalibration` 1.0, proposed
    in `mira/geometry.py`, contract todo DHMConnect DL-A11) and the fit exist in MIRA:
    `mira.calibration_marks.detect_cross` / `detect_square` / `fit_cross_raster` → `mira.geometry.save_calibration`.
  - Note (2026-12-04, DHMConnect DL-B4a / DL-B17): the DHM service loads the calibration files from its
    configuration (`StageCalibrations`, newest `dhm` file whose `objective` equals the parameter set's
    `objective.name`) and uses them for the reference mask; `offset_um` means "sample point at the image centre
    minus stage position" (contract 1.1, wording only; files written as 1.0 stay valid). Copy the fitted file to
    the service's calibration directory on the DHM-PC.

- [ ] T107: Focus determination from the corner markers (G4) [phase: 8]
  - Priority: high
  - Size: M
  - Depends on: T86, K10 (z sweep in OffAxisHolo)
  - Done when:
    - after the corner markers are written a DHM capture is taken; z is determined from a z sweep of the
      reconstructed amplitude with a sharpness metric (e.g. minimum of std / mean) and stored per
      experiment under `/calibration/dhm/focus` as the default z of the experiment, with its
      `propagation_index`;
    - fallback: z per objective from the parameter set (63x: −2.6 µm at n = 1.0 until K10);
    - per-capture autofocus values are only reported in `quality`; a dummy test with a synthetic stack.
  - Decided 2026-12-06 (maintainer): the z sweep runs in the DHM service as a new request `focus_sweep` (DHMConnect
    DL-B20, rule GUI-E2: nothing is computed on the Work-PC); nanofactorysystem stores z and `propagation_index` under
    `/calibration/dhm/focus`.
  - Status 2026-12-06: the service side exists: DHMConnect DL-B20 (`preview.focus_sweep`, client
    `ServiceDhmAdapter`-usable method `dhmconnect.client.PreviewClient.focus_sweep(job_source(<marker job>), z_start_um=,
    z_stop_um=, z_step_um=, propagation_index=)` → `best_z_um`, `at_edge`, curve); the marker capture needs `keep_raw`.

### Phase 9 — Camera live feed

### Phase 10 — Core ready for a GUI

- [ ] T185: Export relative coordinates in the `sample` frame (GUI-E11) [phase: 10]
  - Priority: medium
  - Size: S
  - Depends on: T184
  - Done when: an export (CSV + JSON) lists the positions of the structures and markers of an experiment relative
    to its reference (double corner) in the `sample` frame, with the drop direction, the transform used and the
    version of the frame definition; a test shows the mirror for `DOWN` and none for `UP` (or as T183 decides).

### Phase 11 — Standard test prints

Design: `docs/design/TEST_PRINT_PTD01.md` (T136, approved 2026-11-25; decisions in §12, only D9 open). Review:
`docs/reviews/PTD01_PLAN_REVIEW_2026-11-25.md`. Rule for all phase-11 todos: no file outside
`nanofactorysystem/testprint/`, `mains/Experiments/ptd01/`, `analysis/experiment_analysis/` (new modules
only) and the new tests is changed, apart from documentation (`test/README.md`, READMEs, CLAUDE.md);
golden files stay untouched (except a new F3 golden file if D6 is accepted). Improvements of existing code
found on the way are future todos (F18–F30, F36), not part of these todos.

- [ ] T149: Lab print of the parameter tests version 2: Quick PT, Full PT-01, Voxel PT-01 (maintainer) [phase: 11]
  - Priority: high
  - Size: M
  - Depends on: T148, T162
  - Rewritten 2026-11-26 (maintainer): formerly the two-stage PTD-01 print (stages A/B), superseded by version 2
    (`docs/design/PARAMETER_TESTS.md`).
  - Done when:
    - Quick PT printed and evaluated (`mains/parametertest/quick_pt.py`), the material start file updated;
    - Full PT-01 (F1–F7) and Voxel PT-01 printed and evaluated with `analysis/experiment_analysis/ptd.py` and
      `voxel_fit.py`;
    - polarisation direction relative to x/y documented (D13);
    - actual vs. estimated time per experiment recorded in WORKLOG.md;
    - every problem found on the lab PC is a new todo `(found during T149)`.

### Phase 12 — System GUI version 0 (F15; package `nanofactorysystem.gui`, extra `[gui]`)

Basis: review of the colleague's software (`Code/Output_Software/`, files 20, 40, 50, 70, 80; decisions GUI-E1–E11 of
2026-12-02). The colleague allowed his code to be reused: his GUIs (Alba Studio, IQprep project editor, Albameasure
stage / laser / camera panels) are the **template** for version 0, adapted to this architecture, never a 1:1 copy
(rules in `70_Programmierung_Design.md` §3: computation in the core, typed settings, English names with units,
threads only through the `nfqt` building blocks, pyqtgraph views, provenance comment "Adapted from <project>/<module>
(colleague, used with permission)"). Rules for all phase-12 todos: the GUI computes nothing that belongs to
OffAxisHolo or MIRA on the Work-PC (GUI-E2); it drives prints only through `RunControl` (T97); a GUI crash never
stops a running print uncontrolled; hardware stays the default backend, every panel runs on the dummy backend first.

### Phase 13 — Z-following slicing for height maps (`docs/design/Z_FOLLOWING_SLICING.md`)

Maintainer request 2026-12-19: implement now, without waiting for the lab checks; the lab comparison (T275) sets the
defaults; afterwards path-optimised hatching (T276). The existing modes of `HeightMap_IFOV` stay byte-identical.

- [ ] T275: Lab: Z-following lines and print comparison (LZ-1–LZ-3) [phase: 13]
  - Priority: high
  - Size: M
  - Depends on: T270, T274; lab PC (maintainer)
  - Done when: LZ-1 and LZ-2 ran (no axis fault; amplitude ratio and lag per period; whether `ZF` limits a
    coordinated move); LZ-3 printed and measured (height error, seams at z_k + g, run time against `uniform`);
    the defaults of `min_top_gap`, `z_tolerance`, `max_slope` and `surface_speed` are decided and recorded in the
    design.
- [ ] T276: Design: rest of the path-optimised hatching for z-following layers [phase: 13]
  - Priority: medium
  - Size: M
  - Depends on: T275
  - Note: contour-following paths for the tops were brought forward (T281, `Z_FOLLOWING_SLICING.md` §6.6).
  - Status 2026-12-20: draft `docs/design/PATH_OPTIMIZED_HATCHING.md` (`8a501f7`) with the computed basis of the real DOE (planes: raster 7.5 h jumps, cells ~1 h, contour 0.24 h but 5× program lines); waits for the maintainer's decisions P1–P5; seam offsets / lag compensation still need T275.
  - Status 2026-12-20 (later): P1/P2 decided and implemented (T283, `5b5951e`); open: P3–P5 (default of the tops, seam offsets and lag compensation after T275, cells also in uniform/adaptive mode).
  - Done when: `docs/design/PATH_OPTIMIZED_HATCHING.md` (plane offsets per path against seams, lag compensation,
    ordering with the time model incl. Z, contour or mixed-direction paths for the planes if T275 shows a benefit;
    measured basis from T275) is approved; the implementation todos are added.


### Phase B — Backlog (from T19 `todo_notes.md`, lab checks, follow-ups)

- [ ] T285: `dhm_image_count` of a structure disagrees with the stored frames (found during the Tomography paper evaluation, accepted by the maintainer 2026-12-22) [phase: B]
  - Priority: low
  - Size: S
  - Depends on: –
  - Observed: in the experiments Hollow_Rect_new_try-B/-C (2026-12-11) every structure carries the attribute
    `dhm_image_count = 10`, while every DHM capture stores 15 frames (`image_count = 15`, `holograms` (15, 1024,
    1024)). `build_programs()` registers the structure with `config["number of dhm images"]`
    (`experiment.py`, `StructureRecord(..., dhm_image_count=...)`), but the capture path replaces the count with
    the recipe's `n_frames` (`recipe.n_frames is not None` → `dhm_image_count = int(recipe.n_frames)`, here 15
    from `dhm_recipes_json`) and never writes it back. Readers that trust the structure attribute get the wrong
    frame count; the capture-level `image_count` is correct.
  - Acceptance: maintainer decides whether the structure attribute stores the configured count, the count
    actually used (recipe), or both under distinct names; afterwards a test prints with a recipe whose `n_frames`
    differs from the config and checks the stored attributes. No fix in this todo.
- [ ] T261: `Aerotech3200.home()` can leave Y away from 0 (found during T69, lab review 2026-12-18) [phase: B]
  - Priority: medium
  - Size: S
  - Depends on: lab PC for the confirmation
  - Observed (maintainer, hardware test `test/test_femtika/test_device_no_laser.py::test_homing`): the homing moved
    correctly, but Y was not 0 afterwards and the test failed.
  - Likely cause (code): `home()` sends `HOME Y Z A B`, `LINEAR Y80`, `HOME X`, `LINEAR Y0` without setting
    `ABSOLUTE` first and without waiting for the move to end. In `INCREMENTAL` mode `LINEAR Y0` moves nothing (Y
    stays at +80); without a wait the position is read while Y still moves. Not confirmed on the controller.
  - Done when: on the lab PC the programming mode before `home()` and the Y position some seconds after it are
    recorded; `home()` sets `ABSOLUTE` (and restores the previous mode) and waits for X and Y to be in position;
    the dummy command-log test `test_homing_commands` and the golden command logs are updated with the reason;
    `test_homing` passes on the lab PC.
- [ ] T262: The stitched camera overview is too poor to recognise the structures (found during T69, lab review 2026-12-18) [phase: B]
  - Priority: medium
  - Size: M
  - Depends on: camera calibration on the lab PC (`docs/guides/LAB_TESTS.md` L6 step 2, T189)
  - Observed (maintainer): `overview_before.png` / `overview_after.png` of the new-features check do not show the
    structures clearly; the stitching is not good enough.
  - Candidates (from the code, not verified): `cameraPitch` of the objective in `~/nanofactory.json` differs from the
    real scale or rotation (tiles do not line up); the overview is taken at the Z where the plane fit ended, not at
    the structure focus; the exposure is not optimised per tile; `overview_pixel_um` (default 1.0) /
    `overview_downscale` reduce the resolution below what the 63x camera gives.
  - Done when: the cause is found with the single images of the run (`overview_single_images=True`) and the camera
    calibration; the overview of a new run shows the corners, the QR code and 30 µm structures sharp enough to tell
    them apart; the change is noted in `OPERATION_CHANGES.md`.
- [ ] T263: Experiments without a measured drop outline, confirmed by hand (maintainer request 2026-12-18) [phase: B]
  - Priority: medium
  - Size: S
  - Depends on: –
  - Background: for short tests the maintainer does not want to measure the drop edges first. Today `resin_edges` /
    `resin_corner_tr` / `resin_corner_bl` are required and `_check_center` refuses an experiment outside them.
  - Done when: an experiment (and `SubstrateSpec` / `ExperimentSpec`) can be run without a drop outline; before any
    motion the operator confirms once in a message box (lab) that the whole experiment area, given with its corner
    coordinates and size, lies inside the drop; dry runs need an explicit flag instead of the box; the experiment
    file records that the outline was confirmed by hand (no outline stored); layout plots and the substrate plan
    work without the outline; tests for the refusal without confirmation and for the stored flag.
- [ ] T264: Experiment design: smallest and fastest readable QR code (maintainer request 2026-12-18) [phase: B]
  - Priority: medium
  - Size: M
  - Depends on: –
  - Background: every experiment prints a QR code with its UUID (36 characters, error correction Q, pixel pitch 4 µm,
    base 7 µm, anchor 2 µm, pillars 5 µm, vertical velocity 300 µm/s; `Experiment.add_qrcode_structure`). For short
    test prints it should cost almost no time. The maintainer judges the readability after development.
  - Done when: a design (`docs/design/QR_CODE_STUDY.md`) names the factors (text length / QR version, e.g. a short
    ID instead of the UUID; error correction; pixel pitch; pillar and base height; hatch / slice; velocities;
    power), a field of variants with their estimated print time, the layout on one substrate and the readability
    criterion (phone app, camera image, DHM); the maintainer approves it; a script in `mains/Experiments/` prints the
    field (layout and dry run tested); the result decides the new QR defaults (separate todo).

- [ ] T260: `calc_polygons.py` cannot be imported (found during T259) [phase: B]
  - Priority: low
  - Size: S
  - Depends on: –
  - Observed: `aerobasic/programs/drawings/calc_polygons.py` fails on import with `NameError: name 'grating_angle' is not
    defined`: the default argument `hatch_angle=grating_angle` of `workflow_example` refers to another parameter
    (since `ed5055f`, 2026-02-23). Nothing imports the module.
  - Acceptance: maintainer decides fix (`hatch_angle=None` → `grating_angle` in the body) or delete; afterwards every
    module of `aerobasic/programs/drawings/` imports.
- [ ] T242: Projection of every sliced structure onto z = 0 as its footprint (maintainer request 2026-12-15) [phase: B]
  - Priority: medium
  - Size: M
  - Depends on: –
  - Every slicing run also writes the projection of the whole structure onto z = 0 (union of all layers, so
    overhangs and parts that do not touch the substrate are included). It is stored with the structure in
    `experiment.h5` (polygon in local µm, or a raster with its pitch) and serves as the cell / footprint of the
    DHM capture planning (`plan_dhm_measurements`, T240) and as `occupied_um` of the `CaptureContext`, so that
    no part of a structure is left out of the DHM captures. Structures without the slicer (drawings) give their
    projection from their layer paths or fall back to the grid cell.
  - Done when: a sliced structure stores its projection; `plan_dhm_measurements` uses it before the grid cell;
    tests with an overhang that is outside the first layer.

- [ ] T240: Study and extend the DHM capture strategies of `take_dhm_measurements` (follow-up of T239) [phase: B]
  - Priority: high
  - Size: M
  - Depends on: T239; MIRA stitching for the evaluation of the captures
  - Decision: which further strategies to implement for the study (maintainer, after the T239 overview of
    2026-12-15), and the open points of T239:
    - footprint: today the given `size_um` or the grid cell (conservative); the real printed extent of the
      structure (from the layer programs or the target rasteriser T95)?
    - after development: registration from operator shift or measured marker positions; automatic marker
      location with the camera (MI-41 / T104)? Default residual limit 3 µm to be confirmed.
    - z / focus after remounting: set by the operator today (z is never moved); an automatic focus step?
    - background captures (SA7 / SI3) for `after_print` / `after_development`: same raster on an empty area?
    - capture phase: stored as `after` (record schema); a separate phase `developed` in `CaptureRecord`?
  - Maintainer answers 2026-12-15:
    - strategies: the maintainer sends them separately.
    - marker location: yes, automatic, and the registration records which marker was used; the double corner is
      preferred; the sample orientation must be given (upside down as printed with 63x, or upright); the current
      stage position is assumed to be near the corner, otherwise the search widens in circles until the corner is
      found; the corner marker design will change (easier to print), so the detector must be exchangeable.
    - focus: no focus step while unpolymerised resin is still on an unmoved sample; open for remounted samples.
    - footprint (2026-12-15, second answer): keep the grid cell for now (reading programs is too slow for
      structures above 1 × 1 mm); later the z = 0 projection of T242 replaces it.
    - orientation: the double corner decides it; in practice the sample may be flipped about x, about y or both,
      so the marker registration must allow a reflection (determinant −1) and pick the variant from the double
      corner, not from an operator setting.
    - focus after remounting: at the marker (G4 z sweep), corrected by the height of the marker relative to the
      structure (the marker z and the structure z are stored in the experiment).
    - background: to be studied (no DHM capture before the print here); influence of the drop surface on large
      structures; Zernike background removal from OffAxisHolo (`offaxisholo.analysis.wavefront`) must be selectable.
  - Done when: the strategies chosen by the maintainer are registered and tested, and each open point above is
    decided and implemented or moved to its own todo.

- [ ] T131: Precompile layer parts to `.ogm` and load the compiled file while printing (follow-up of T129) [phase: B]
  - Priority: medium
  - Size: M
  - Depends on: T129
  - Background (lab 2026-11-24): `A3200ProgramLoad` writes the compiled `.OGM` next to the source (142 bytes per
    line). Loading Motion Composer's `.ogm` of layer 68 (1.25 M lines) took 5.9 s with a 1.87 GB peak; the `.pgm`
    took 129 s with 19.3 GB.
  - Lab session 2 (2026-11-25, `PROGRAM_LOADING.md` §6.2): clean repeat. Our own `.OGM` of 400k lines loads in
    15.1 s with 0.61 GB under a new name (a renamed copy the same), the compile took 38.9 s with 7.51 GB: 2.6×
    faster, 1/13 of the memory (38 µs and 1.55 kB per line). Full layer 68 from `.ogm`: 47.5 s, 1.88 GB (the 5.9 s
    above was a cache effect of Motion Composer). An `.ogm` is added under `<stem>.pgm`; a removal under the
    `.ogm` name returns success and does nothing. A whole-layer `.ogm` cannot be compiled through the C library
    within the budget (24.6 GB for layer 68); whole layers need the .NET `Builder.Build` path (T153).
  - Lab session 3 (2026-11-25, `PROGRAM_LOADING.md` §6.3): the .NET `Builder.Build` also needs 19.9 kB per line, so
    the cache stays per part (parts of the budget size), not per whole layer. Its `.OGM` of 400k lines loads in
    12.0 s (30 µs per line).
  - Maintainer 2026-11-25: keep the `.ogm` cache in view as a likely important future step, after the library loader
    runs robustly (T153 session 3b, first real layer with the laser). Expected gains: a part loads in about 1/3 of
    the compile time with 1/13 of the memory, so a restart (`restart_experiment`), `reprint_layers` and a repeated
    structure skip the compile; compiling in the build step moves the 19.6 kB-per-line peak out of the print.
  - Done when: parts are compiled ahead (build step or one layer ahead, within the T129 memory budget) and loaded
    as `.ogm` during the print; the cache entry is keyed by program hash and controller software version /
    configuration and recompiled when either changes; `.ogm` files of printed layers are deleted (option);
    an `.ogm` is removed under `<stem>.pgm` and the removal is verified with the added-program count; dummy loader
    simulates the cache; lab check of one real layer.

- [ ] T176: Find why continued parts of layer 69 end early at part line ~68 780 (found during T175) [phase: B]
  - Priority: high
  - Size: S
  - Depends on: T174
  - On 2026-11-29 two parts of 79 991 lines reported "complete" without a task error at almost the same place: part 3 of `resume_from_440099` at line 68780 (byte 2 476 072, A 0.668 mm) and part 1 of `resume_from_668711` at line 68784 (byte 2 476 080, A 0.845 mm); status0 `ProgramAssociated|ProgramReset`. Different content, same position, so neither the X axis nor the content is the likely cause. The original parts of the same layer (up to 2.96 MB) ran to their last line, so it is not a plain file-size limit. A3200CallbackService used 1.17 GB at the start of the second run.
  - 2026-11-30 restart with `--part-lines 30000`: layer 68 ended early five times in a row at part line 16673-16684 of 29991, each time 49-52 s after the start, with different content (the continuation moved 16 630 layer lines on every run); the first run of layer 68 (80 000-line part) ended at line 16670 after ~50 s as well. So the stop does not depend on the part size or the content; per run it is either a time (~50 s) or a number of lines. 30 000-line parts of layer 69 ran to their end. One LOAD in between was refused ("Compiler Error"), the next name loaded.
  - Diagnosis tools (2026-11-30): `mains/lab_checks/early_end_report.py` (duration, last line, line rate and end of every run from the controller logs), `mains/lab_checks/early_end_probe.py` (dry part with laser off, optionally half feed; synthetic 2 µm galvo program of N seconds), health check before R0 in the experiment log.
  - Report of 2026-11-30 (8 early ends; the report listed continuation runs twice, fixed): layer 68 stopped after 42-45 s at part line 16670-16684, layer 69 after 281-284 s at 68780/68784, and six complete runs since the first early end lasted longer than 42 s, so it is no fixed time. Per layer the stop is at the same line of the part wherever the part starts in the layer: something seems counted from the program start (bytes, motion blocks, an IFOV buffer); `mains/lab_checks/stop_content.py` compares the counts. Thermal (I²t) is unlikely: the first run after 20 min rest stopped at the same line as runs ~25 s apart. The same day a run ended in task error 78:6 "The synchronous motion command was aborted" (axis state before R0 requested).
  - Probe of 2026-11-30 (dry `program_surface_16bit.068.part15of16`, laser off): stopped at line 8633 after 31.8 s at feed x1 and at line 8632 after 55.4 s at x0.5, both "complete" with `ProgramReset`, no axis fault, all axes enabled. So the stop is a line/program limit counted from the program start, not time, mechanics or laser. Suspect: the whole layer is one `CRITICAL START` ... `CRITICAL END` section (header of `drawings/base.py`); the probe got `--no-critical` and `--no-xy-line` (legacy `LINEAR X0 Y19`) to test it. Error 78:6 was most likely left by the probe's own clean-up abort (it was seen before the synthetic run).
  - Probes after R2 (2026-11-30): unchanged, `--no-critical` and `--no-xy-line` all stopped at line 8633/8634, all axes fine. So neither the controller state, the critical section nor the header move is the cause; the program itself decides where it ends. Next: look at the lines around the stop (unusual characters, number formats, line length) and run the shift test `--from-line N` (same original line -> a line there; same count from the start -> size of the compiled program).
  - Test sequence 2026-11-30: (1) lines 8620-8645 are plain `RAPID`/`LINEAR A B` pairs, no END/EXIT/CALL/IF before the final `END PROGRAM`, no unusual characters, longest line 132 characters; (2) shift test `--from-line 4000`: stopped at probe line 8632 = original 12586, so the stop is counted from the program start (case B), not caused by a line; (3) `--comment-out LOOKAHEAD`, `VELOCITY` and both: still line 8633; (4) `stop_content.py`: no statement or byte count is equal at the stops of part15of16 (8633), the layer 68 continuation (16684) and layer 69 (68784) — 36 bytes per line everywhere. Open: path figures (`stop_content.py` second table), `--replace "WAIT MODE AUTO=WAIT MODE MOVEDONE"`, step 3 again right after `controller_health.py --r2 --home`; report the reproducible case to Aerotech.
  - **Full restart 2026-11-30 (PC up since 2026-11-26 14:39, controller and PC restarted):** before it, the dry continuation of layer 68 (`resume_from_83197.part01of40`) stopped at line 8363, although the same program stopped at 16684 in the print of 00:48 the night before; after the restart the dry part15of16 ran all 79 992 lines (246.9 s). A3200CallbackService: 1.13 GB before, 0.032 GB after the restart, 0.50 GB after one 80 000-line program. So the stop line is not a property of the program but of a state that builds up over days (stops at 68 780 on 11-29, ~16 680 in the night, ~8 400-8 600 in the morning): most likely the ASCII load path (A3200CallbackService, 32-bit) compiles only as much of a program as still fits and the task then reports "complete" at the end of what was compiled. R2 does not clear it. Next: `--repeat` probes to see the stop line fall with the memory; test whether restarting only the A3200 services (R3) clears it; consider the library loader (T129, compiles in a worker process that frees its memory) and a memory-based recovery before each structure.
  - Done when:
    - `early_end_report.py` on the DOE experiment shows whether every early end lasted ~50 s (and whether any complete run since then lasted longer);
    - probe runs: dry part at feed x1 and x0.5, synthetic 120 s program; the result tells time limit vs line limit vs laser/print dependence;
    - the axis faults before R0 of the next early end are read from `/logs/health`;
    - the cause or the next test is recorded in `docs/design/PROGRAM_LOADING.md`.
  - Status 2026-11-30 (afternoon, lab session 3b): the library loader ran 3 × 200k-line parts of layer 68 and 4 × 100k-line parts to their last line; `A3200CallbackService` fell from 0.29 to 0.16 GB during the library runs. The library loader is the default since then (T129); the ASCII path keeps the early-end risk after long uptime.
- [ ] T171: Find the cause of the X axis fault in the DOE print of 2026-11-28 (found during T169) [phase: B]
  - Priority: high
  - Size: S
  - Depends on: T169
  - Layer 69 of `surface_16bit` (IFOV, 63x, 2048 µm field) stopped with task error 51 at location 5 in part 6 of 11; X was disabled afterwards, the fault itself was acknowledged by R0 before it was read. `A3200CallbackService.exe` grew from 0.03 to 1.1 GB during the print.
  - 2026-11-29: the continuation stopped the same way after 87 s (task error 51/5, layer line 440097); with T169 the fault is now known: **X OverCurrent** (AxisFault 2). Both stops were on a `RAPID` of a hatch column along B (Y stage tracking about 2 mm per column, IFOV SIZE 0.15 mm, TRACKINGACCEL 600) while X itself hardly moves (A changes 0.25 um per column): suspect the X servo/drive (oscillation excited by the Y motion, amplifier, cable, temperature) rather than commanded X motion. Check X current and position error in the Aerotech Digital Scope during these lines (laser off) and the controller fault log.
  - Done when:
    - the next failure (with T169) names the axis fault, or the controller fault log of 2026-11-28 is read in the A3200 software;
    - the cause (e.g. position error of the IFOV tracking, process memory) is recorded in WORKLOG.md with a todo for the fix.
- [ ] T69: Run the lab check of the new features on the lab PC (follow-up of T68) [phase: B]
  - Priority: low
  - Size: S
  - Depends on: T68, T167
  - Decided 2026-11-26 (maintainer): second priority; runs on the prepared lab day T167.
  - Status 2026-12-18 (maintainer review): the check ran through on the lab PC; restarts work. Open: the evaluation
    of its folders (`docs/guides/LAB_TESTS.md` block L2). Found: T261 (homing leaves Y away from 0), T262 (overview
    too poor). `power_map` / `voxel_material` move to the lab day T167.
  - Done when:
    - `mains/lab_checks/new_features_check.py` has run on the lab PC and every point of its checklist is
      recorded in WORKLOG.md as working or as a new todo;
    - in particular: the overview before printing is in focus (it is taken at the Z where the plane fit
      ended; if not, a todo for a defined overview Z), and a restart after Ctrl+C prints only the missing layers.

- [ ] T215: Lab check: can the controller run task 2 with the task-1 parameters? (feasibility before T165, maintainer 2026-12-06) [phase: B]
  - Priority: medium
  - Size: S
  - Depends on: lab PC (maintainer); parameter list in `docs/design/PROGRAM_LOADING.md` §6.2
  - Status 2026-12-06: prepared: lab step `program_loading_lab task2-loaded` (`c674088`) and guide section "T215" in
    `docs/guides/PROGRAM_LOADING_LAB_TESTS.md` (`45b53a9`); open: the lab run (maintainer).
  - Background: the maintainer approved T165 only after a controller-side check. The parameters that differ (every
    `.prma` file 2021–2025, task 1 / task 2): `MaxLookaheadMoves` 10000 / 100, `ExecuteNumLines` 100 / 1,
    `MotionUpdateRate` 48 / 1, `DefaultCoordinatedSpeed` 12.5 / 50, `DefaultCoordinatedRampRate` 2000 / 500,
    `DefaultCoordinatedRampTime` 0.1 / 0.5. Risks: the real-time core (INtime) may not keep up with a second tuned
    task (more memory for 10000 lookahead moves, more lines per cycle); a change may need a controller reset (R2: axes
    disabled, not homed); the Femtika configuration may restrict task 2 on purpose. In use the base programs run on
    task 2 while a layer program is loaded on task 1, never both moving the galvo at the same time (same axes).
  - Done when:
    - A3200 help 6.04 researched and noted in the work order: are these task parameters per task, can they be changed
      at runtime without saving (volatile, e.g. `SETPARM` or the Configuration Manager "apply" without commit), does a
      change need `~RESETCONTROLLER`, are there limits on `ExecuteNumLines` / `MotionUpdateRate` with several tasks;
    - lab, without laser, with a backup of the active parameter file (path and SHA-256 in the WORKLOG): task 2 gets
      the task-1 values (volatile if possible); `program_loading_lab taskspeed` gives the time ratio task 2 / task 1
      (target 1.00 ± 0.02); `program_loading_lab hold` keeps a full layer loaded on task 1 while task 2 runs the
      `taskspeed` program, and the INtime / A3200 status shows no overrun, fault or task error (INtime memory noted
      before / during / after); afterwards the backup is restored and `taskspeed` reproduces task 1 = 1.40 ms per
      line (± 2 %) if the change was not volatile;
    - result: feasible / feasible with conditions / not feasible, with the numbers, in `PROGRAM_LOADING.md` §6 and
      the WORKLOG; T165 starts only if feasible.

- [ ] T218: Golden base: GB-products and GB-analysis, regression tests in all repositories (follow-up of T216 / T217) [phase: B]
  - Priority: medium
  - Size: L
  - Depends on: GP-01 printed and captured (lab, M1), reference heights (D7), OffAxisHolo / MIRA tooling
  - Done when: GB-raw exported for 20x and 63x; OffAxisHolo writes GB-products from GB-raw with a fixed software state
    (`.npz` + JSON); MIRA writes GB-analysis (Δn, regression, Bland-Altman, ICC, noise against N); the maintainer
    approves; the manifest is built (`golden_base build`); regression tests in OffAxisHolo, MIRA, DHMConnect and here
    read `GOLDEN_BASE_ROOT` and skip without it (tolerances in `_system/DATENBEDARF_UND_GOLDEN_BASE_2026-12-06.md` §5).

- [ ] T165: Align the task-2 parameters with task 1 and run the base programs of an experiment on task 2 (maintainer request 2026-11-26) [phase: B]
  - Decided 2026-12-06 (maintainer): yes, change the task-2 parameters to the task-1 values with a backup of the
    parameter file first; amended the same day: **only after the controller-side feasibility check T215**
    (lab block LP2 of `_system/LABORTESTS_ANLEITUNG_2026-12-06.md`).
  - Priority: medium
  - Size: M
  - Depends on: T215 (feasibility), T135 (interim protection), lab PC
  - Background: the base programs of an experiment (interface scan z-line `Plane` → `Layer` → `Focus` →
    `System.zline`, corner markers, QR code) share task 1 with the layer programs. The maintainer wants them on
    task 2. Task 2 has the default parameters of the controller (T132: `MaxLookaheadMoves` 100, `ExecuteNumLines`
    1, `MotionUpdateRate` 1, ramp defaults), so the same program runs 1.8× slower; corners and QR code are galvo /
    IFOV programs and need the tuned values. This reconsiders T132 option (a) for the base programs only; print
    parts stay on task 1.
  - Done when:
    - the controller parameter file is backed up before the change; the task-2 parameters equal those of task 1,
      and the changed parameters are listed in `docs/design/PROGRAM_LOADING.md`;
    - lab: the same program runs on task 1 and task 2 with a time ratio of 1.0 (± 2 %);
    - z-line, corner markers and QR code run on task 2 and never on the task of a print part; dummy tests; golden
      command logs re-recorded with the reason.

- [ ] T167: Prepare and run an intensive lab day: new features and program types / commands (maintainer request 2026-11-26) [phase: B]
  - Decided 2026-12-06 (maintainer): the base set of program types is enough for now: CW / CCW arcs (radius 2 / 5 / 20 µm),
    velocity series 0.1–5 mm/s on fine structures, `LASEROVERRIDE` timing at line ends, `VELOCITY ON` / `OFF` at corners;
    further commands become new todos later.
  - Status 2026-12-06: work order `docs/design/LAB_DAY_T167.md` (c28f436); open: answers to its §3 (A3200 help: arcs on the
    galvo in IFOV, arc speed, `LASEROVERRIDE` semantics, blending in IFOV), CW / CCW in the dummy controller, then the
    script `mains/lab_checks/program_types_check.py` and the lab guide; T148 first.
  - Priority: low (second priority until the parameter tests and program loading are done)
  - Size: L
  - Depends on: T112, T148
  - Background: the maintainer postponed T69 and wants one well-prepared lab day that tests the new features and
    the different program types and commands.
  - Done when:
    - a work order (`docs/design/…`), a lab guide (`docs/guides/…`) and lab scripts (`mains/lab_checks/…`) cover
      (1) the new features of T69 (overview in focus, camera captures, power per layer, repetition, restart after
      Ctrl+C) and (2) program types and commands: CW / CCW arcs, the effect of the velocity on small fine
      structures (steep edges, small pixels where the laser on/off timing matters) and further commands named by
      the maintainer;
    - the maintainer ran it; every checklist point is recorded in WORKLOG.md as working or as a new todo
      `(found during T167)`; T69 is closed with it.

- [ ] T204: Lab check of stitched IFOV_off structures (maintainer) [phase: B]
  - Priority: high (maintainer, 2026-12-02)
  - Size: S
  - Depends on: T203
  - Done when: a stitched test structure (e.g. a grating across a 2 × 2 tiling) is printed with the maintainer and the
    stitching error at the tile borders is measured (microscope / confocal) and recorded in WORKLOG.md, before and
    after the calibration of T202; every problem found is a new todo `(found during T204)`.
  - Ready 2026-12-06: `mains/lab_checks/galvo_stage_check.py` prints the calibration grid and the uncalibrated vernier check, writes the calibration file, then prints the calibrated vernier check and prints the border offsets before / after (also read the verniers under the microscope: offset = index × pitch / divisions). Afterwards a stitched slicer structure (T214) across 2 × 2 tiles.

- [ ] T223: A restart refuses a layer that never started when its body switches the laser gate (found during T222) [phase: B]
  - ID: Committed online as T187; renumbered at the merge of 2026-12-07 because T187 was taken locally.
  - Priority: medium
  - Size: S
  - Depends on: –
  - Background: when the first part of a layer fails before it starts (e.g. the associate failure of T222), the
    stored stop is layer line 0 and nothing was exposed. `_failed_layer_stops` still plans a continuation with
    `plan_from_stop`, which refuses layers whose body switches the laser gate (corner markers), so
    `restart_experiment.py` stops and asks for `--from-start` although printing the layer from its start is safe.
  - Done when:
    - a failed layer whose every recorded run never started (stop 0, no journal start) is printed from its start
      by a normal restart, without `--from-start`; a layer with an exposed part keeps today's behaviour;
    - test on the dummy backend with a corner layer that fails before its first part starts.

- [ ] T219: `Rectangle2D` swaps x and y and draws its lines along the hatching axis (found during T220) [phase: B]
  - ID: Committed online as T183; renumbered at the merge of 2026-12-07 because T183 was taken locally.
  - Priority: medium
  - Size: S
  - Depends on: –
  - Background: in `aerobasic/programs/drawings/lines.py` `Rectangle2D.iterate_layers`, `HatchingDirection.X`
    builds `XLines` (lines along X) but passes `bottom_left.X + i·hatch` as their `y` and starts the lines at
    `bottom_left.Y`; `Y` builds `YLines` with the same swap. A rectangle whose center is not on the diagonal
    x = y is drawn at the wrong place, and the meaning of `HatchingDirection` is the opposite of the IFOV
    structures and `HeightMap_IFOV` (there `X` = lines along y, stepped along x). `Rectangle3D` and the
    structures built on it (`DOE.py`, `gratings.py`, `height_function_structures_fixed.py`) inherit it.
  - Done when:
    - `Rectangle2D` draws its lines inside its own bounds for any center (test with a center off the diagonal);
    - `HatchingDirection` means the step direction in `Rectangle2D` as in the IFOV structures (documented at the
      enum), or the maintainer decided to keep the stage convention and the enum docstring names both;
    - golden programs that change are re-recorded with the reason in WORKLOG.md.

- [ ] T228: Dock the camera and DHM panels in the system GUI (found during the GUI acceptance test of 2026-12-09) [phase: 10]
  - Priority: medium
  - Size: M
  - Depends on: T196, T197, T198 (done)
  - Background: `CameraPanel` (T196) and `DhmPanel` (T198) exist and are tested, but `SystemWindow` creates neither:
    the operator cannot reach them. `docs/design/SYSTEM_GUI.md` §4 places "Camera live" and "DHM live" as docks
    of the Run workspace; T196 says the docking follows with the system worker of T197.
  - Done when: both panels are docks of the window (View menu), the camera panel gets its service from the connected
    `System` (DUMMY or REAL) and is disabled while disconnected, the DHM panel connects through `dhmconnect.client`
    when DHMConnect is installed and explains the missing extra otherwise; GUI test on the dummy backend and
    `dhmconnect.testing`.
- [ ] T229: Minor findings of the system GUI acceptance test of 2026-12-09 (found during T227) [phase: 10]
  - Priority: low
  - Size: S
  - Depends on: –
  - Done when: (a) the Devices dock shows "–" for the stage position after "Disconnect devices" instead of the last
    values; (b) "Restart experiment…" stays disabled after a run that failed before its first structure (nothing to
    continue); (c) the Run workspace offers the resin edges of the loaded substrate plan instead of a second manual
    entry; (d) `LayoutMap.cell_status` exists (empty) before the first status; (e) the structure editor's cell
    footprint preview draws the footprint of a `Rectangle3D` cell (it showed empty axes for `chain_rectangle`).
    Each with a test.
  - Progress: (a) done 2026-12-09 — `6ef2b1c` (with `ff0e59e`: Devices dock greyed out while disconnected).
- [ ] T230: GUI design pass of the system GUI (found during the design review of 2026-12-09) [phase: 10]
  - Priority: low
  - Size: S
  - Depends on: nfqt Q7 merged (for (a) and (c))
  - Done when: (a) the empty Results plots show a short placeholder ("No run loaded") instead of black axes;
    (b) replaced by T252 (maintainer 2026-12-17: the log must stay readable; the workspaces scroll instead); (c) the layout map
    (`gui/panels/layout_map.py`) calls `nfqt.plots.plain_axes`, so µm values are never shown with an SI scale factor;
    (d) T229 (b) and (c) remain there. Each with a test. Not part of it: the "STOP NOW" bar stays red at all times
    (safety convention: the stop control is always recognisable).

- [ ] T232: Axis exercise for dip-in (found during T231, maintainer 2026-12-10) [phase: 10]
  - Priority: low
  - Size: S
  - Depends on: decision on the geometry (objective in the resin: Z lift and XY travel through the drop)
  - Done when: an exercise geometry for `application = "dip_in"` is decided and implemented; until then
    `check_axis_exercise` refuses it (single experiments and `run_substrate`).
- [ ] T234: Continue a split layer at a part boundary even if its body gates the laser (found during the T231 review) [phase: 10]
  - Priority: medium
  - Size: M
  - Done when: after a stop at the end of a part (e.g. in the axis exercise, T231), `restart_experiment` prints the
    remaining parts of the layer that already exist, also when `plan_from_stop` refuses the body ("switches the laser
    gate itself"); test with a NORMAL stage rectangle split into parts; nothing is exposed twice.


## In Progress
<!-- Claude Code moves a todo here when starting work. -->
- [ ] T200: Record the GUI decisions GUI-E1–E11 in the master plan [phase: 10]
  - Priority: medium
  - Size: S
  - Depends on: T183 (for the coordinate part)
  - Done when: `docs/system/SOFTWARE_PLAN_OVERVIEW.md` (v0.5) and its identical copies in OffAxisHolo, MIRA and
    DHMConnect contain the shared Qt package `nfqt` (GUI-E1) with the new optional dependency edges
    `nanofactorysystem.gui → offaxisholo.gui, mira.gui` and `offaxisholo.gui`, `mira.gui`, `nanofactorysystem.gui` → `nfqt`; the rule "nothing is computed on the
    Work-PC, display operations that need computation run in the DHM service" (GUI-E2, extends O8); `mira.gui`
    (GUI-E3); UI metadata (GUI-E4); delivery (GUI-E8); English UI with `tr()` (GUI-E9); the coordinate frames of
    T183; `_system/TASK_DISTRIBUTION.md` §5 is updated.
  - Partial 2026-12-05 (`354b67a`; copies OffAxisHolo / MIRA / DHMConnect merged): master plan v0.5 with `nfqt`, the dependency edges, GUI-E2/E3/E4/E7/E8/E9/E10/E11 (§12); `_system/TASK_DISTRIBUTION` §5 updated. Remaining gap: the coordinate frames of T183 (after A9.7).
  - Partial 2026-12-09 (`18cb236`, copies on the `docs/plan-v0.6-…` branches of MIRA, OffAxisHolo, DHMConnect): master plan v0.6 adds the missing GUI-E5 / GUI-E6 rows to §12 and the milestone state to §8. Remaining gap unchanged: the coordinate frames of T183.

- [ ] T183: Document the existing coordinate conventions and check the axes, camera and DHM orientation (GUI-E11, documentation and lab check only) [phase: 10]
  - Priority: high
  - Size: M
  - Depends on: –
  - Background (review of the colleague's software, `Code/Output_Software/40_Offene_Entscheidungen.md` E5 / E11):
    substrate and experiment geometry is computed in several places with different y conventions
    (`layout.ExperimentLayout`: "top" = smaller y; `testprint.field.ParameterField`: y up); there is no substrate
    frame; relative coordinates cannot be exported consistently, and a print with the drop facing down is mirrored
    against SEM / confocal, where the sample lies the right way up.
  - Axis rule (maintainer, 2026-12-02): the design and the GUI do **not** take display axes into account for now, and nothing fundamental is changed — stage coordinates, their signs, `Transform.P2D`, the galvo rotation, the layout / field / tile conventions and the program generation stay exactly as they are, because a change can damage the system. The camera orientation does not match the axes and still has to be checked (T183, F44). Any change to a convention is a separate todo after an explicit decision of the maintainer.
  - Observation of the maintainer (sketch "Production Room Top View", 2026-12-02, to be checked, not to be
    implemented): +x points to the back of the production room, −x to the front; +y points to the right, −y
    to the left (seen from above by an operator standing at the front; y runs along the substrate length, x across
    its width); z is 0 at the top and positive downwards. The frame is right-handed (x × y = +z, downwards). Default
    map view "top view from the front": screen up = +x, screen right = +y (a wish for later, not part of GUI
    version 0).
  - Done when:
    - `docs/design/COORDINATE_FRAMES.md` describes the **existing** state without changing it: which coordinates
      the controller, the layout, the parameter field, the tile manager, overview stitching, `plot_substrate` /
      `layout_figure`, corner markers, QR code, double corner and `CaptureContext.occupied_um` use, with their signs
      and directions, and how they relate to the contract rule X-G (image axis 0 / 1, positions `(y, x)` in µm);
    - it proposes (for a later decision, not for implementation) named frames `stage` → `substrate` → `experiment` →
      `field` and a `sample` frame with a mirror flag per drop direction, and the rule "model ≠ display";
    - no code, constant, transform or golden file is changed by this todo;
    - lab check with the maintainer: jog +x and +y and record the direction in the camera image and in the DHM image;
      print an asymmetric marker (e.g. the L mark of the PTD header) with drop DOWN and UP and record how it looks in
      the SEM / confocal → which axis the `sample` mirror flips;
    - the maintainer has approved the document (`Status: approved <date>`); a change of any convention is only
      planned afterwards, as its own todo, on an explicit decision of the maintainer.
  - Note: the same document is the reference for OffAxisHolo and MIRA (MIRA MI-12); after approval it goes into the
    master plan (T200).
  - Progress 2026-12-02: `docs/design/COORDINATE_FRAMES.md` written (status draft, commit `05b3176`); open: lab check
    A9.7 (lab day T167 with F44) and the approval of the maintainer.

- [ ] T206: E-mail notification to the operator on error and on completion (maintainer request 2026-12-02) [phase: B]
  - Priority: medium
  - Size: M
  - Depends on: –
  - Background: the user section of `nanofactory.json` already carries `email` (`parameter.USER_KEYS`). The
    maintainer wants a mail to the operator of the run when an error happens and when an experiment or a whole
    experiment chain (substrate main, chain scripts, `restart_experiment`) has finished.
  - Done when:
    - one notifier sends to the `email` of the stored operator; mail server settings (host, port, TLS, sender) come
      from the configuration, credentials from an environment variable or the Windows credential store, never from
      the repository; notifications can be switched off per user and globally;
    - an error mail states experiment label and UUID, substrate, structure, layer and part / line, the error code
      (A3200 task error, axis fault, exception type) and message, the last lines of the log and the path to the
      experiment folder, so the cause can be traced; a completion mail states experiment(s), status per structure,
      actual vs. estimated time and the output path;
    - sending never blocks or breaks a print: it runs in the background with a timeout, and a failed send is only
      logged; mails are also sent when the run ends by an exception (try / finally around experiment and chain);
    - tests against a local fake SMTP server (no real mail), including a dummy dry run that fails on purpose;
    - lab check with the maintainer: the mail server is reachable from the lab PC (Decision: which server and
      account; ask the maintainer).
  - Status 2026-12-02: implemented (`nanofactorysystem/notify.py`; `run_experiment`, `run_substrate`, `restart_experiment.py --no-mail`; guide `docs/guides/MAIL_NOTIFICATION.md`; tests against a local fake SMTP server incl. a dry run that fails on purpose). Open: decision T206-a (server and account) and the lab check `_system/LAB_PC_CHECKS.md` A9.3. Chain scripts of phase 11 (`chain_ptd01.py`) are not wrapped yet: that folder does not exist on `main_HR`; wrap it with `notify_run` once it exists.
- [ ] T148: Lab check: does `SET_POWER` inside a running program wait for the attenuator? (decision D9) [phase: 11]
  - Priority: high
  - Size: S
  - Depends on: T137 (a field with power steps can be built), lab PC (maintainer)
  - Decided 2026-11-26 (maintainer): lines only, no test blocks. Line pairs alternating 0.25 ↔ 0.75 mW: one
    line switches the power without dwell, the line next to it (2 µm apart) is written the same way with a dwell
    after the switch; several dwell levels (e.g. 0 / 10 / 50 / 200 ms); 10 repetitions. The attenuator type
    (motorised wave plate or AOM / Pockels cell) is unknown; the test is to show its settling time.
    `SET_POWER` writes `$AO[0].A` and the controller does not wait for the attenuator.
  - Done when:
    - first, the A3200 help is researched for how `$AO`, `DWELL`, `VELOCITY ON` and the lookahead interact, so
      that the dwell is executed and the moves around a power change are not blended (the maintainer has seen
      blended motion before); the findings are in the work order and the generated program follows them;
    - a short lab program (pattern of `mains/lab_checks/`: work order, guide, script) writes the line pairs
      above inside one IFOV program;
    - the width at the line start vs. the line middle (SEM or camera) shows whether the attenuator settles in
      time; the result and, if needed, the value of `dwell_after_power_s` are recorded in WORKLOG.md and in
      design §12 (D9);
    - runs before the lab print of the parameter tests (T149).
  - Status 2026-11-26: research and lab tooling done (`33ee66f`): `docs/design/POWER_SWITCH_CHECK.md`, `docs/guides/POWER_SWITCH_CHECK.md`, `mains/lab_checks/power_switch_check.py`, `testprint/power_switch.py`. Finding: since A3200 6.01 motion commands are buffered and `$AO` may run ahead of them; the pattern shows that too. Open: three questions in the A3200 help on the lab PC, the print and its evaluation (maintainer).
  - Status 2026-11-27: test pattern redesigned with the maintainer (`8b544d5`, `9cdd3ea`, `cb025e3`): 50 µm lines switching 0.25 → 0.75 mW at x = 0 inside running motion (no block between the halves), one line without pause and four with `WAIT MOVEDONE` + `DWELL` 5 / 20 / 100 / 500 ms, 11 z levels −1 … +1 µm, `LOOKAHEAD FAST` removed, 5–10 repetitions as grid cells; points at standstill are kept on purpose. Explicit laser gate as F40. Open: the A3200 help questions, the print and its evaluation (maintainer).

## Blocked
<!-- Format: todo as above, plus the line "Blocked by: <reason or T<n>>". -->

- [ ] T78: Settings per structure with experiment defaults [phase: 6]
  - Priority: high
  - Size: L
  - Depends on: T70, T77
  - Done when:
    - a structure can set program source, slicing and hatching parameters, power, velocity, voxel
      model, DHM recipe and operating mode itself; unset values come from the experiment;
    - `spec.resolved()` shows the effective values per structure and validates combinations;
    - setup per structure as decided in T70 (M2): default `IFOV_on`, the structure's setup program is
      sent before its first printed layer in every session (also after a restart), never changed within
      a structure, IFOV layer programs refused under `IFOV_off`; accelerations per structure setup;
      resets in the setup programs as found by T101;
    - camera captures per structure only before and after the structure, no layer captures (M6);
    - the ported scripts that rely on today's default get an explicit `setup="IFOV_off"`; existing specs
      give identical programs (golden program files unchanged); the golden command logs are re-recorded
      with the reason (one setup per structure).
  - Blocked by: T101 (the reset commands of `DefaultSetup` / `SetupIFOV` come from the lab run of the `states` step in session 3b, 2026-11-26).

- [ ] T256: Investigate the "no disk space" warning during the DOE v4 print (maintainer review 2026-12-17) [phase: B]
  - Priority: medium
  - Size: S
  - Depends on: –
  - Observed: a warning about missing disk space appeared during the print of DOE v4; unclear why.
  - Candidates (from the code, not verified): (1) camera recording `disk_space` end reason, free space below
    `min_free_mb` = 1024 MB on the disk of the experiment (`camera/recording.py:280`); (2) the compile memory
    warning "Not enough memory to compile … it is compiled afterwards" (RAM, not disk; `devices/aerotech/loader.py:515`);
    (3) DHMConnect storage levels of the store / raw archive on the DHM-PC (`dhmconnect/storage/maintenance.py`,
    `raw_archive.py`); (4) Windows itself, e.g. the home folder filling with `.ogm` files (T236).
  - Done when: a note `docs/notes/disk_space_warning_doe_v4.md` names the source of the warning, the free space at
    that time and whether it was justified; follow-up todos for the fix (threshold, message text naming disk and
    folder, or T236).
  - Blocked by: data from the lab PC: the exact message text (screenshot or copied), which window / PC showed it,
    the time, the experiment folder of DOE v4 (its log and `print_journal.jsonl`), and the free space of `C:` and
    of the data disk now.



## Done

- [x] T281: Contour-following paths for the z-following tops (brought forward from T276, maintainer 2026-12-19) — 2026-12-19 — `slicer/contour_paths.walk_paths` visits every grid point of a surface sub-layer once (Warnsdorff walk along the border of the area still to write, Z ramps within `max_slope`, nearest-point jumps); `path_mode="contour"`; 500 µm synthetic DOE: tops 352 k → 101 k paths, jumps 336 → 26 s, whole print 56.5 → 51.5 min — commits: `755634e`, `26cba09`, `1f903ff`.
- [x] T284: Axis-exercise switch test vs `main.py` (found during T283) — 2026-12-20 — maintainer: `main.py` keeps `AXIS_EXERCISE = True` (variant "rapid", needed for large DOEs); the test checks the agreed shipped values per script; guide updated; `main_PNG.py` also ships with it on (variant "arc", `61cb7ee`) — commits: `12891e0`.
- [x] T283: Write the z-following planes cell by cell (decision P1/P2 of T276, maintainer 2026-12-20) — 2026-12-20 — `plane_path_mode` raster / cells / auto / contour (library default raster, `main_PNG` auto), `slicer/raster_cells.py`; real DOE 22.3 h instead of 28.9 h (plane jumps 0.95 h instead of 7.5 h), program lines unchanged; existing goldens unchanged, new golden for cells — commits: `5b5951e`.
- [x] T278: Statistics of the real DOE PNG in z-following mode — 2026-12-20 — band/surface × max_slope auto/None of `surface_16bit.png` (8192 px, 2048 µm): 28.8–29.6 h vs 66.5 h uniform, socket 42 %, planes 52 % (half of it jumps), tops 6 %; 81–93 M program lines, ~200 parts at 500 k lines; band/auto on the lab PC, the others on the same PNG on the development PC (identical band/auto result) — commits: `9e5a43d`.
- [x] T274: `main_PNG.py` settings, statistics of the real DOE and operator notes — 2026-12-20 — settings, preview and operator notes (`88f32c9`, `b65dd4e`), real-DOE statistics via T278 (`9e5a43d`); `BULK_POWER_MW` dropped by Z15.
- [x] T282: Speed up the z-following preview and program generation (maintainer request 2026-12-20, real DOE preview took 52 min) — 2026-12-20 — contour walk compiled with Numba (block search for the nearest free point, plain-Python fallback), raster lines and flat-layer program text vectorised (goldens unchanged); synthetic 1000 px DOE: preview 206 s → 6 s, programs 33 s → 8 s — commits: `b09426d`, `3f91d31`.
- [x] T280: Correct the z-following layer model (maintainer correction 2026-12-19) — 2026-12-19 — planes k·Δ, tops in height steps `z_step` inside their layer, g only against one double exposure; each layer a bulk and a surface sub-layer; `bulk_hatch`; goldens re-recorded on purpose; design §3–§5, §9a — commits: `26cba09`, `1f903ff`, `3349d09`.
- [x] T279: Count jumps in the z-following statistics (found during T274) — 2026-12-19 — every mode reports jumps and jump time per layer with the move model of `estimate_program_s` (checked layer by layer against it within 1e-9 s); `total_time_min`, and `time_ratio` on total times; synthetic 200 µm DOE: 13.8 → 9.95 min (band) — commits: `59b2f13`.
- [x] T277: Build z-following paths from arrays (found during T274) — 2026-12-19 — whole layers at once (`zfollow.layer_paths`, batch Douglas–Peucker, vectorised serpentine, `IFOV_PolyLines.from_vertex_array`, blocks of lines below 1 GB); program text unchanged (two new z-following golden cases recorded with the new code pass with the old one); 800 × 800 px statistics 107 → 1.8 s; 2000 × 2000 px programs 33 s (uniform 85 s) — commits: `017e9b5`.
- [x] T273: `HeightMap_IFOV(slicing_mode="z_following")` — 2026-12-19 — both methods (`band`, `surface`), `min_top_gap` required, layer kinds socket / bulk / surface with `bulk_power` / `power` and `surface_speed`, surface layers as 3D `IFOV_PolyLines`, `max_slope="auto"`, statistics with Z limit and uniform comparison, JSON round trip incl. old JSON, dry run on the dummy controller; existing modes and golden programs unchanged — commits: `f20e05f`.
- [x] T272: Characterisation tests of `HeightMap_IFOV` before the change — 2026-12-19 — `test/test_aerobasic/test_height_map.py` pins uniform / adaptive / z_levels, segments, socket, statistics, JSON and PNG; golden case `height_map_ifov_63x` pins the program text; no code change — commits: `2d031ef`.
- [x] T271: Core module `slicer/zfollow.py` — 2026-12-19 — pure NumPy (no shapely needed: own vertical Douglas–Peucker); design example exact for both methods, seeded invariants (gap ≤ Δ, top gap ≥ g, same exposures in both methods, band z range < max(p, g), K), ramp / split / hold, simplification tolerance, low columns — commits: `687246e`.
- [x] T270: Lab-check programs for Z-following lines (LZ-1, LZ-2) — 2026-12-19 — `mains/lab_checks/z_follow_check.py` writes 15 laser-off programs around `--at X Y Z` with manifest and dry run; the IFOV header's `LASEROVERRIDE AUTO` is replaced (not preceded) by OFF and guarded; the long program is split while still AUTO so the parts start at `RAPID A B Z`; LAB_TESTS.md block L13 — commits: `52290c0`.
- [x] T269: Z-limited move time in `estimate_program_s` — 2026-12-19 — a move takes max(distance / F, |ΔZ| / ZF) once `ZF` is set (upper estimate until LZ-2, in the docstring) — commits: `dde5837`.
- [x] T268: `IFOV_PolyLines` in `lines.py` with 3D vertices and an optional writing speed — 2026-12-19 — moved from `model3d.py` (re-exported), Z on every move of a 3D path, `writing_speed_mm_s` changes F / AF / BF only, the splitter cuts in front of `RAPID A B Z` — commits: `b085ea6`.
- [x] T267: `estimate_program_s` ignores the feed rates of IFOV programs (found during T266) — 2026-12-19 — `F5`, `AF5`, `BF5`, `ZF1` are parsed; an IFOV layer at 63x was estimated at the 10 mm/s fallback, i.e. half its real writing time — commits: `326a1de`.
- [x] T266: Design of z-following slicing for height maps (maintainer request 2026-12-19) — 2026-12-19 — `docs/design/Z_FOLLOWING_SLICING.md` approved in the session except Z5b (default `low_columns="skip"`, open decision): two methods `band` (slicing dependence) and `surface` (surface following) with the same exposures, minimum top gap g with plane pitch Δ − g, one power per layer, ramp / split / hold at steep steps; follow-ups T267–T276, F48–F50 — commits: `ef0c117`, this design update.
- [x] T259: `MultiStageTask` in `aerobasic/programs/drawings/layered_objects.py` cannot run (found during T258; the entry first called it `LayeredObject`, a class that does not exist) — 2026-12-17 — maintainer decision: delete; the module (`LayerFactory`, `ListLayerFactory`, `SingleLayerFactory`, `ExecutableObject`, `MultiStageTask`) was imported nowhere; N058 in `future_todo.md` and the tree snapshot updated — commits: `27820ac`.
- [x] T258: Programs generated from a program object are never deleted (found during T257) — 2026-12-17 — `Aerotech3200.run_program_as_task` writes a program object next to the execution copies (`~/nfs_exec` or `program_dir`), deletes it once the copy exists and lets the task read the copy, which goes with its `.ogm` on removal; golden command logs unchanged; the dead `LayeredObject` runner is T259 — commits: `f5984bf`.
- [x] T257: Where a run leaves files on the lab PC, and a lab check for left-overs (maintainer request 2026-12-17) — 2026-12-17 — `mains/lab_checks/FILE_LOCATIONS.md` lists every place (experiment folder, files overwritten per run, temporary files, DHM PC); `mains/lab_checks/file_locations_check.py before` / `after` sorts every file written during a run into experiment data / overwritten / left over / elsewhere, fails on left-overs and records the free disk space before and after (data for T256); the lab run is LAB_PC_CHECKS A9.18 — commits: `359d9dc`.
- [x] T236: Execution copies and compiled `.ogm` files pile up in the home folder of the lab PC (maintainer, lab 2026-12-10) — 2026-12-17 — without a program folder the ASCII execution copies go to `~/nfs_exec` (`SHORT_EXEC_DIR`), and the removal deletes the `.ogm` of the same stem; `mains/clean_exec_files.py` lists old `nfs_*.pgm` / `.ogm` (dry run, strict name pattern, ≥ 1 h old) and deletes them only with `--delete` after a question; the files on the lab PC are left for the maintainer to look at first — commits: `9954ec8`, `cd9b97e`.
- [x] T255: Progress of the DHM captures of `take_dhm_measurements` (maintainer review 2026-12-17) — 2026-12-17 — `Experiment.measure(progress=…)` reports a `CaptureProgress` after every position and logs "position i / n of <structure>: <frames> frames, <elapsed> s, about <rest> s left" for multi-position series; `take_dhm_measurements` passes it through, `mains/dhm_measurements.py` prints structure s / S and every position — commits: `909e3aa`.
- [x] T254: Overview of the running layer and part in the Run workspace and console (maintainer review 2026-12-17) — 2026-12-17 — `layer_started` carries layer j / N, new event `part_progress` (part k / m, file, line / total, state) from both loaders; the Run workspace shows structure i / n · layer j / N · part k / m with its line and lists the parts of the current layer with their state; progress stays out of the event list — commits: `20a4237`.
- [x] T253: Results → Evaluation: the three image views are squeezed and cut off (colleague's GUI review 2026-12-17) — 2026-12-17 — the Devices dock is hidden while the Results tab is shown and comes back afterwards; with MIRA MI-107 every view keeps ≥ 360 px; the empty deviation view says that comparisons run on the DHM service — commits: `f634edb` (MIRA `3ca7ac8`).
- [x] T252: Make the Log dock of the system GUI readable (colleague's GUI review 2026-12-17; replaces T230 (b)) — 2026-12-17 — cause: the workspaces' minimum height (565 px) squeezed the log on small or scaled screens; each workspace now scrolls, and nfqt Q8 gives the log ≥ 5 lines, 8 on a first start, a level filter and "Copy all" — commits: `f634edb` (nfqt `42ccb3b`).
- [x] T251: "Save experiment spec (as)…" does nothing without a loaded spec (colleague's GUI review 2026-12-17) — 2026-12-17 — both actions are disabled while no spec is loaded; the tool tip says why — commits: `f634edb`.
- [x] T235: Layer progress display is missing when printing with the library loader (maintainer, lab 2026-12-10) — 2026-12-17 — `ProgramRunner(on_progress=…)` reports a `PartProgress` (layer, part k / n, line / total, elapsed) at the start, every 2 s and at the end of a part, and logs it every 15 s (plain log lines, so the VS Code terminal and PowerShell show the same); dummy-loader tests — commits: `d4136f8`.
- [x] T250: `--mark-aborted` for DHM captures taken before T249 (maintainer request 2026-12-15, DOE_circle_V4) — 2026-12-15 — `untracked_dhm_captures`, `mark_untracked_dhm_captures` (series status `aborted` in the file, one log line per structure with mode and capture ids, so a complete rerun supersedes them; marked once only); option `--mark-aborted` in `mains/dhm_measurements.py` — commits: see WORKLOG.
- [x] T249: Mark incomplete DHM measurement series (maintainer request 2026-12-15) — 2026-12-15 — `run_id` and `series_status` (`running` / `complete` / `aborted` / `superseded`) in every capture of `take_dhm_measurements` (`ExperimentStore.set_series_status`); start and end line per run in `dhm_measurements.jsonl`, also after Ctrl+C or an error; a complete run marks earlier unfinished runs of the structure in the same mode superseded, captures are kept; `read_dhm_measurement_log(final_only=True)` — commits: see WORKLOG.
- [x] T248: Capture strategy `ring_grid` (maintainer request 2026-12-15: 50 µm spacing, 15 frames, ring kept) — 2026-12-15 — `measurement.plan.plan_grid` (anchor ring first, fixed raster with pitch ≤ `step_um`, no coverage lattices; 2050 µm → 1764 instead of ≈ 4800 positions), strategy `ring_grid` with `strategy_options`, default of `mains/dhm_measurements.py` (`STEP_UM = 50`, `N_FRAMES = 15`); `coverage()` via a 2-D difference array (same result, planning of mm structures no longer takes minutes) — commits: see WORKLOG.
- [x] T247: Motor scan and OPL curve in the DHM live view (maintainer request 2026-12-15) — 2026-12-15 — `mains/lab_checks/dhm_live.py`: `--scan` / key `m` (`Dhm.motorscan`), `--curve START STOP STEP` / key `c` (motor-scan contrast and fringe modulation per position, CSV + JSON, motor to the modulation maximum); F47 corrected (the motor scan uses an intensity contrast, not the first-order weight) — commits: see WORKLOG.
- [x] T246: DHM captures of structures printed without the DHM (lab error 2026-12-15) — 2026-12-15 — `take_dhm_measurements` / `mains/dhm_measurements.py` open the experiment with the DHM switched on (`open_for_measurement`, file unchanged) and set exposure and OPL motor once (given → stored → scan) — commits: see WORKLOG.
- [x] T245: `--structures` for the DHM measurement script (maintainer request 2026-12-15) — 2026-12-15 — `mains/dhm_measurements.py --structures S1_a S2` measures only these (overrides `STRUCTURES`, also with `--dry-run`); command line in `main(argv)` — commits: see WORKLOG.
- [x] T244: Lab script for the DHM captures of an experiment (maintainer request 2026-12-15) — 2026-12-15 — `mains/dhm_measurements.py`: only `EXPERIMENT_PATH` needed; printed structures without markers, plans and plan images first, question before moving, `--plan-only`, `--dry-run` on a copy — commits: see WORKLOG.
- [x] T243: Read the stage position again after every DHM series (maintainer request 2026-12-15) — 2026-12-15 — `CaptureRecord.actual_end_um` (X, Y, Z, A, B) after the series on the legacy path and after `frames_acquired` on the service path; optional attribute, older files read back empty; golden experiment command logs gain the reads only — commits: see WORKLOG.
- [x] T241: Resolve the merge-conflict markers in `chain_hollow_rect.py` (found during T239) — 2026-12-15 — resolved to the T238 geometry (60 × 60 µm, channel 20 × 40 µm, maintainer decision), lab values of `72768f4` kept; the refusal test sets `POSITIONS_CONFIRMED` itself — commits: `51d38c0`, `0ea9cda` (branch `fix/t241-hollow-rect-conflict`).
- [x] T239: `take_dhm_measurements(experiment, structure, mode)` for DHM captures of a stored structure (maintainer request 2026-12-15) — 2026-12-15 — `nanofactorysystem/analysis/dhm_measurements.py`: modes `after_print` (stored frame) and `after_development` (`SampleRegistration` from shift or a rigid marker fit required), registries for special modes and strategies, default strategy `ring_first` (SA6 / M3 via `plan_group`) plus `single_shot`, pure `plan_dhm_measurements` + `plot_capture_plan`, log `dhm_measurements.jsonl`; strategy study and open points in T240 — commits: see WORKLOG.
- [x] T238: Set the channel length of the HollowRect chain independently (maintainer request 2026-12-11) — 2026-12-11 — `chain_hollow_rect.py`: `SIZE_UM` split into `LENGTH_UM` (y), `CHANNEL_WIDTH_UM`, `CHANNEL_LENGTH_UM`; wall thickness and `WIDTH_UM` (x) derived, the longer side sets the grid cell and the FOV check; now 60 × 60 µm, channel 20 × 40 µm, walls 20 µm; guide and STL models updated — commits: `00ca9e4`.
- [x] T237: Live view of the DHM hologram at a chosen motor position (maintainer request 2026-12-10) — 2026-12-10 — `mains/lab_checks/dhm_live.py` replaces `test/manual/devices/live_tilt*.py` (they import the removed `offaxisholo.reconstruct` and move the motor to hard-coded positions): legacy DHM server, `--motor`, + / - keys, exposure on request, hologram / FFT spectrum view, overflow and fringe modulation per frame, save png / npy / json; no DHMConnect or OffAxisHolo needed — commits: `706b3bc`.
- [x] T233: 3D models of the HollowRect variants for Fusion 360 (maintainer request 2026-12-10) — 2026-12-10 — `mains/Experiments/hollow_rect/export_models.py` turns the layer plan of each variant (reference, gap, side opening) into a closed STL (1 unit = 1 µm, z = 0 substrate surface, line centres); files in `mains/Experiments/hollow_rect/models/` — commits: `bdf5f6c`.
- [x] T231: Axis exercise between programs against the oil barrier behind xOverCurrent (maintainer request 2026-12-10) — 2026-12-10 — with `AXIS_EXERCISE = True` (main.py, main_PNG.py, chain_hollow_rect.py) a separate program runs on task 2 after every program part (also every part of a split layer, both loaders): Z −10 mm, circles r 5 mm CW / r 10 mm CCW at 1 mm/s, laser override OFF, back, Z +10 mm (ARC ≈ 134 s; RAPID 72-chord variant); a failure stops the run "in the axis exercise" with structure, layer, part and line, recorded for the restart; refused on dip-in; lab check `mains/lab_checks/axis_exercise_check.py` with T0–T4, guide `docs/guides/AXIS_EXERCISE.md`, lab block LP13 / A9.17 — commits: `2a8ab15`, `3247bb5`, `112309b`, `e995d12`, `c46a03d`, `61945cd`, `3c7e5f4`, `a995790`, `f8f17b6`, `ab01b79`, `f6b5b76`, `d1adebc`, `eb49153`.
- [x] T226: `HollowRectangle` computes wrong layers (found while planning the HollowRect chain, maintainer 2026-12-09) — 2026-12-09 — all layers from the pure plan `hollow_rect_layer_plan` (explicit z per part, no overlap, one program per layer); the walls no longer end below the ceiling and no layer file repeats earlier layers; floor / ceiling hatched with explicit `XLines` / `YLines` (T219 avoided); optional defects `omit_layers_below_top`, `side_opening_width`, `side_opening_layers`; data of the HollowRect print of 2026-04 do not show the intended structure — commits: `9f0c43e`.
- [x] T224: HollowRect chain of three experiments (maintainer request 2026-12-09) — 2026-12-09 — `mains/Experiments/hollow_rect/chain_hollow_rect.py`: 3 × 3 `HollowRectangle` 75 µm (floor / U channel / ceiling 3 µm, floor 1 µm in the substrate, 0.3 mW, hatch / slice 0.2 µm, 5000 µm/s ABZ, IFOV_off, NORMAL), 75 µm apart, 250 µm margin; reference, gap (4 channel layers below the ceiling left out), side opening (5 µm in the +y wall at the dead end, 8 layers); DHM legacy counts 10 / 10 / 20 as in 2026-04; real run locked until `POSITIONS_CONFIRMED`; guide `docs/guides/HOLLOW_RECT_CHAIN.md`; lab block LP12 / A9.16 — commits: `57b0abf`, `1ded9ae`.
- [x] T227: A failed run names its cause (found during the GUI acceptance test of 2026-12-09) — 2026-12-09 — the runner logs "Run failed: <type>: <message>" (error event) and adds `error` to `run_finished`; the Run panel shows "Run ended: failed — <cause>" instead of only "failed" — commits: `c9673dd`.
- [x] T225: Device-panel GUI tests errored on `from test.conftest import …` (found during the GUI acceptance test of 2026-12-09) — 2026-12-09 — `test/` has no `__init__.py`, so `test` resolved to the standard-library package; new conftest fixture `dummy_system_factory` replaces the module import; `test/gui` 26 passed, 2 skipped — commits: `c3d32d7`.
- [x] T216: Golden Print GP-01 and golden base tooling — 2026-12-06 — `mains/Experiments/golden_base/gp01.py` (S1 ×3, S2, S3 placeholder until the publication design (D1), S4, S5, optional S6; IFOV height maps on a 1 µm socket; 4 × 4 checkerboard with background cells; DHM 32 frames before / after; 20x × 3; lab run refused until the LP4 parameters are entered; dry run 63x: 7 structures, estimated 22 min); `storage/golden_base.py` (manifest build / verify with SHA-256, never rebuilt; `export_raw` to lossless TIFF + JSON); guide `docs/guides/GOLDEN_BASE.md` — commits: `45baf53`, `c95e82f`, `0e39df6`, `5122816`.
- [x] T217: Golden base capture protocols B–F — 2026-12-06 — `mains/Experiments/golden_base/gb_campaign.py` on the reopened GP-01 experiment (C z stack, D 9 positions × 3, E offsets with camera, F dark / flat after confirmation, B developed with an operator shift), `gb_campaign.jsonl`, protocol labels in the GB-raw sidecars; dry run of all protocols — commits: `d0d40c9`, `7ae3758`, `868ff92`. Lab run: M1 (maintainer).
- [x] T214: Stitched IFOV_off printing, remaining parts (follow-up of T203) — 2026-12-06 — slicer structures stitched as decided by the maintainer: `stitching/slicer_tiles.StitchedSlicerStructure` lays a grid of printable-field cells (S2, with or without the DHM) over any sliced input (PNG height map, STL, other meshes), cuts every layer at the grid lines (hard cut, length kept, nothing twice) and yields one program per (layer, tile) in layer-first snake order with the tile move in its header (split and continuation stay at the right tile); `StructureSpec(STITCHING)` with SLICER; earlier parts: layer capture after the last tile, time estimate, golden program — commits: `43a76ab`, `703e478`, `e6988ab`, `28fcc97`.
- [x] T213: Run the galvo ↔ stage calibration as one automated step (follow-up of T202) — 2026-12-06 — calibration print and evaluation (`5bfc061`, `6217598`) plus the 2 × 2 vernier check: `stitching/vernier_check.py` (eight verniers at the inner borders, identity print = "before", calibrated print = "after"), `Experiment.evaluate_vernier_check()` measures the border offsets with the in-situ camera fit (no camera sign convention) into `/calibration/galvo_vernier`; lab script `mains/lab_checks/galvo_stage_check.py` (maintainer: becomes a lab check, fully programmed beforehand; the print itself is T204) — commits: `2d81928`, `1727973`, `77c0493`, `689b788`.
- [x] T203: Stitched IFOV_off printing (follow-up of T201) — 2026-12-06 — height-function structures (`fe81b9e`, `edd6235`, `25ce565`, `08b97fa`) and slicer structures (T214) as `StructureType.STITCHING`; restart behaviour confirmed by the maintainer 2026-12-06 (a changed calibration only warns, a started structure keeps its built transform); lab check T204.
- [x] T202: Calibrate the galvo ↔ stage transform per objective (follow-up of T201) — 2026-12-06 — differential point grid, self-calibrating affine fit and calibration file (`eb2a6e2`), run from the experiment with the vernier check (T213); limits only warn (S6, overrides "is an error"); the lab print is T204.
- [x] T67: Evaluation pipeline on top of `ExperimentFile` — 2026-12-05 — first evaluation (maintainer): structure heights; `nanofactorysystem/evaluation.py` compares every stored `LayerProduct` with its target through MIRA `evaluate_layer`, stores the report with its parameters under `/analysis/structures/<s>/structure_heights_layer<NNN>` and compares over a substrate; targets from the caller until T89 — commits: `b780f2a`.
- [x] T210: Choose optical configuration and parameter set of the DHM service per experiment (found during T86) — 2026-12-05 — `measurement/configurations.py` (`DhmConfigurations`: per objective and phase with `default` fallback, instrument constants checked, unknown configuration refused); `DhmServiceFlow.ensure_configured` configures once per session and phase and stores each parameter set once per `config_hash`; `Experiment` / `run_experiment(dhm_configurations=)`; dummy test on the fake service — commits: `bc52181`.
- [x] T174: After an early end, leave the controller in a clean state and say why (found during T173) — 2026-12-05 — all items done: early-end report (`a1d19fe`), IFOV off before continuations (T178), cause recorded (T176), and T174-a (`48ecae9`): the layer's stage move follows its own `IFOV OFF` (setup block, repeated by every part / continuation); layer programs without an IFOV block keep the move first. Lab check A9.2 stays in LAB_PC_CHECKS.
- [x] T207: Golden IFOV programs differ in the last digit of the `$AO[0].A` power value between Python environments (found during T205) — 2026-12-05 — `POWER` writes `$AO[0].A` with six decimals; the two golden programs re-recorded once (approved), only their `$AO` lines changed; golden tests pass (full suite 1024 passed) — commits: `fef6f43`.
- [x] T198: DHM operation panel (former OffAxisHolo L6, O9) — 2026-12-05 — `gui/panels/dhm.py` operates configuration / parameter set, exposure / gain, automatic exposure, OPL scan, background, DHM laser on / off, snapshot and fringe contrast through `dhmconnect.client` in the controller role; every command refused while a measurement job runs; tested against `dhmconnect.testing` (with DL-B19) — commits: `64a766b`, `6a973fe`.
- [x] T199: Embed the OffAxisHolo and MIRA views with a remote source (GUI-E2) — 2026-12-05 — `gui/embedded.py`: OffAxisHolo views docked in the Results workspace with `RemoteCompute(remote_only)` and live frames from the service, MIRA Deviation Viewer display-only; test: no reconstruction / registration function runs in the GUI process; without the extras the panels are hidden — commits: `d588505`.
- [x] T197: Stage and laser panels with explicit write confirmation — 2026-12-05 — `SystemWorker` (queue of one, LASER OFF with priority) and `DevicePanel`: positions as reported, jog / absolute moves at a speed, power and laser with explicit confirmation of the target values, refused while a print runs; DUMMY / REAL connection in the header (REAL asks first; hardware use only after the lab check with the maintainer); tested on the dummy backend — commits: `e99ccef`.
- [x] T196: Camera panel with layout overlay — 2026-12-05 — `gui/panels/camera.py`: frames through the T95 subscription and the nfqt frame pump (latest only, stale rule), target layout over the image via the T189 calibration (formula of `Transform.camera_pos`), exposure / gain through the camera service; tested with the dummy camera. Docking into the run workspace follows with the system worker of T197 (it owns the camera service when idle) — commits: `706c7b2`.
- [x] T195: Run view — 2026-12-05 — `RunPanel` + `RunHost`: start / pause / resume / abort / `stop_now()` only through `RunControl`; T97 events update the cell status in the map (running / printed / failed / stopped), progress, estimate and the event log; after an abort `Restart experiment` runs `restart_experiment()`; tests drive dummy dry runs from the GUI; closing the GUI ends the run after the current layer (P2 / S-G9 version 0) — commits: `3922fc6` `9b3d0d6` .
- [x] T97: Run control and progress events — 2026-12-05 — `run_control.py` (`RunEvent`, `EventBus`, `RunControl`, `check_stop`) and `runner.py` (`ExperimentRunner`); checkpoints before steps / structures / layers and after captures; pause / abort from another thread; dummy test pauses, aborts and restarts with `restart_experiment()`; `stop_now()` stops the running part (no safety function), a stopped structure is `stopped` and resumed only with `resume_stopped=True` (P2); `max_pause_s` warns (P3) — commits: `09d25e6` `d2d3cdd` .
- [x] T96: Remove blocking user interaction from the run path — 2026-12-05 — `plot_experiment` / `plot_substrate` default `show=False`; `True` / `"viewer"` opens the saved PNG in the system viewer (`os.startfile`), the run continues; `"window"` keeps the blocking window; confirmation callbacks were already injectable (`09b79d4`) — commits: `dfa8e73` `48a0cd1` .
- [x] T194: Structure editor with metadata form and height-map preview — 2026-12-05 — `StructureEditor`: `ParamForm` from the T186 metadata grouped by section, validated by the core, preview of the height map (µm axes) or the cell footprint, the core's message on invalid values — commits: `1c2a857` `859c66b` `269a959` .
- [x] T193: Layout map and structure table (offline planning) — 2026-12-05 — `LayoutMap` (T184 tree in stage µm, one item for all cells, selection highlight, rectangle zoom, Shift-drag frame selection, hover tooltip, scale, optional camera mosaic) and `StructureTable` (two-way sync, multi-edit, `QUndoStack`); edits validated by the core with its messages; saved as `ExperimentSpec`; the substrate workspace draws a plan and runs `check_layout` (saving a substrate plan from the GUI is not included) — commits: `1c2a857` `859c66b` `269a959` .
- [x] T192: GUI skeleton `nanofactorysystem.gui` — 2026-12-05 — entry point `nanofactory-gui`, extra `[gui]`, `SystemWindow` (nfqt `AppWindow`) with docks, session (never touches hardware), log dock, operator, header and four workspaces; import rules tested (no Qt in `import nanofactorysystem`, other GUIs only lazily); offscreen smoke tests skipped without the extra — commits: `1c2a857` `859c66b` `269a959` .
- [x] T191: Design the system GUI version 0 (F15) — 2026-12-05 — `docs/design/SYSTEM_GUI.md` approved by the maintainer, S-G1–S-G9 as proposed (planning first, four workspaces, starts disconnected, devices only when idle with confirmation, runner thread in version 0, separate process → F46); T192–T199 can start (T192 after `nfqt`) — commits: see branch `docs/gui-design-approval`.
- [x] T201: Design stitched IFOV_off structures larger than the field of view — 2026-12-05 — `docs/design/STITCHING_IFOV_OFF.md` approved by the maintainer with decisions S1–S8 (§10; S2, S5, S6 changed against the proposals, §10 wins over §3–§5); T202–T204 unblocked — commits: see branch `docs/decisions-2026-12-05`.
- [x] T212: The PNG script test fails where the package is not installed (found during T105) — 2026-12-04 — the child process of `test_script_imports_main_from_any_working_directory` gets the repository root in `PYTHONPATH`; the full suite in the conda environment is green except T207 — commits: `6e28a74`.
- [x] T94: Recording of the print process — 2026-12-04 — `Experiment(recording=…)` records the camera feed per structure or per experiment into `recordings/<name>_s<session>.mp4` (`mp4v`, `avc1` tried with fallback) or lossless `.h5`; `/recordings/<name>` holds the attributes of design §5, the frame times and the segments per layer (mapped from the layer progress times); an abort closes and stores the recording; `max_size_mb` / `min_free_mb` end it without stopping the print; `overview_downscale` for the stored overview mosaic — commits: `4903334`, `10f5608`, `1d139d6`.
- [x] T211: Let a DHM recipe ask for the stability map — 2026-12-04 — `DhmRecipe.products` accepts `stability` (→ output `stability`); the message is `MeasurementRecipe` 1.1 only when it asks for it; the fake service returns the map and the experiment file stores it with the product — commits: `84623fb`, `20ce50b`.
- [x] T105: Transfer of raw data to the Work-PC for publication experiments (D7) — 2026-12-04 — a recipe with `publication` makes `print_experiment` / `restart_experiment` call `Experiment.transfer_dhm_raw_data()` after the print: open results collected, service context closed, files downloaded with `dhmconnect` (DL-B12, resumable, SHA-256) to `dhm_service.publicationTarget` (default `<experiment>/dhm_raw`); record in `/dhm_transfer/<id>`; a failure is stored, never raised; dummy test on the fake service — commits: `7ad0a89`, `ad7e5bf`.
<!-- Claude Code adds: - [x] T<n>: title — YYYY-MM-DD — 1–2 sentences on what changed — commits: `<sha>`, … -->
- [x] T82: Role protocol `DhmMeasurement` and legacy adapter — 2026-12-02 — `backends.protocols.DhmMeasurement` (`configure`, `calibrate`, `acquire_background`, `measure`, `result`, `close`); `devices.dhm_measurement.LegacyDhmAdapter` around `Dhm` as `System.dhm_measurement`; `Experiment.opl_scan` and the DHM capture use only the role; golden command logs and stored data unchanged. — commits: `6a24226`
- [x] T84: Service adapter and fake service — 2026-12-02 — `devices.dhm_measurement.ServiceDhmAdapter` on `dhmconnect.client` (lazy import), section `dhm_service` (default off; `dhm` stays legacy), dummy-backend seam `dhm_service_client()` → `backends/dummy/dhm_service.FakeDhmServiceClient` (internal fake; `dhmconnect.testing.InProcessService` is used by a test where dhmconnect is installed, not in the Python 3.11 env); synchronous service capture in `Experiment.measure()` stored with `add_dhm_result()` (the per-capture `ProductSet` API) and acknowledged; service-mode dry run passes. — commits: `ac761cc`, `1b280eb`
- [x] T85: Measurement recipes and capture-position plan generator — 2026-12-02 — `nanofactorysystem/measurement/`: `DhmRecipe` (design §5 fields, unknown keys sent untouched, legacy counts 10 / 10 / 20 and 1 / 1 / 11 by default) and `RecipeSet` (overrides per phase, structure, structure + phase; `Experiment(dhm_recipes=)`, `ExperimentSpec.dhm_recipes`, stored in `/metadata/dhm_recipes`); pure plan generator `plan_group` → `GroupSpec` 1.0 (rings for small structures, ring of tiles on the bounding box + inner + extra until `min_coverage` for large ones, seeded jitter, single shot, background group; valid against the DHMConnect schema). The `GroupSpec` (with its seed) is stored with the group by `add_layer_product(group_spec=)` once T86 executes plans; recipes are independent of T78. — commits: `2121e71`, `0fc150c`
- [x] T189: Camera calibration with orientation, mirror and camera identity (GUI-E11) — 2026-12-03 — `camera/calibration.py`: `calibrate_camera(system)` fits `P2D` and the feature position from ≥ 3 stage positions and stores it with camera identity, RMS, residuals and the decomposition (scale per axis, rotation, shear, mirror); a residual above `max_rms_um` or another camera / ROI raises `CameraCalibrationError` naming the next action; `P2D`, its use and `overview.stitch` unchanged; dummy tests with a synthetic rotated and mirrored camera. Lab check A9.10 open. — commits: `b2408a9`, `317da1b`
- [x] T209: Report the DHM coverage in the experiment summary — 2026-12-03 — `ExperimentStore.dhm_coverage()` counts the service captures and groups per structure (planned / acknowledged / stored / pending / failed / missing, first loss); captures skipped after a lost service are recorded in `/dhm_skips` by `measure()`; the summary stores `dhm_coverage` and logs one `DHM <structure>` line (absent without service captures); dry run with a lost service (`continue`) checks the numbers. Lab: part of A9.6. — commits: `3d3277c`, `7655306`, `41e08c5`, `3d8887d`
- [x] T208: JSON form of height-function structures cannot be rebuilt — 2026-12-03 — `HeightFunctionStructure.to_json()` builds on the `DrawableObject` form (`__module__`, `__missing__`, plus `number tiles` / `tiles`) and stores the arguments forwarded with `**kwargs` (new hook `_json_parameters()`); `structure_from_json` checks required parameters along the forwarding chain and names the missing arguments of the old form; round trip of every grating and the Fresnel lens gives the same height function. — commits: `f80193f`, `bad897c`
- [x] T95: Live feed interface — 2026-12-03 — `Experiment(camera_feed=FeedSettings | dict | True)` starts the camera service feed (T93) when the system opens; `experiment.camera.subscribe(max_fps=…)` gives frames with timestamps while the experiment prints; the feed stops when the experiment closes; a headless dry-run test receives frames during the print. Lab check A9.9 open. — commits: `afc7c2c`, `80cce3a`
- [x] T93: Camera service with one owner — 2026-12-03 — `camera/service.CameraService` (`System.camera_service`): direct mode by default with exactly the former device calls; `start_feed(FeedSettings)` starts one camera thread that serves snapshots, exposure optimisation and settings between feed frames with the measurement settings; drop-oldest subscriptions; a failing driver stops only the feed; `getimage()`, `optexpose()`, `measure()` and the overview go through it; 11 tests with a real thread on the dummy camera. Lab check `_system/LAB_PC_CHECKS.md` A9.8 (real camera in the thread) is open. — commits: `2254011`, `8fb7431`
- [x] T184: One layout model for substrate, experiment and structures (GUI-E5) — 2026-12-03 — `layout.py`: tree `SubstrateLayout` → `ExperimentLayout` → `CellLayout` / `FieldLayout` → `Marker` with one `Rect`, in today's stage µm (nothing moved or mirrored); translations plan (`spec_layout`, `plan_substrate_layout`), stored (`layout_from_record`), running (`experiment_layout`), `ParameterField` adapter `field_layout`; `experiment_area`, `Area` and `layout_area_um` derived from `ExperimentLayout.occupied`, bit-identical to the former formulas on all example specs (test); golden files and stored layouts unchanged. — commits: `68a2650`, `1f9e66f`
- [x] T187: Progress and cancel callbacks in long core calls — 2026-12-02 — `nanofactorysystem/progress.py` (`progress(fraction, message)`, `CancelToken` / `threading.Event` / callable, `OperationCancelled`, `Progress` helper); `slice_geometry`, `Experiment.build_programs`, `optimize_lines` / `optimize_file`, `overview.stitch` and `storage.unpack_experiment` take optional `progress=` and `cancel=`; a cancel leaves no partial output files (ground truth, new files below `structures/`, optimiser output, unpack folder); dummy tests in `test/test_progress.py` and `test/storage/test_unpack_progress.py`; without both arguments nothing changes. — commits: `622b2da`, `8da2e6c`
- [x] T186: Typed settings with UI metadata (GUI-E4) — 2026-12-02 — `nanofactorysystem/ui_meta.py` (keys label, unit, min, max, step, decimals, help, section, advanced, choices; `ui_field`, `field_ui`) on `ExperimentSpec`, `StructureSpec`, `CornerSpec`, `SubstrateSpec`, `SlicingParameters`, `LaserParameters`, `DhmRecipe`; typed fronts in `settings_fronts.py` (`SystemSettings` for `sys_args` incl. camera, `SlicerOptions` for `StructureSpec.slicer`; None = not set, exact round trip); `test/test_ui_meta.py` checks unit suffixes, ranges vs. validation and the round trip of the example specs; no behaviour change, golden files unchanged. — commits: `9705fbf`, `057bf9d`
- [x] T188: `ExperimentFile` in the installed package — 2026-12-02 — `ExperimentFile`, `unpack_experiment` and the converters moved to `nanofactorysystem.storage` (`experiment_file`, `unpack`, `convert`, exported from `nanofactorysystem.storage`); `analysis/experiment_analysis` re-exports them and its old module names are aliases of the moved modules; `mains/main.py` imports from the package; MIRA told in MI-96 (MIRA branch `docs/mi-96-experiment-file-import`, commit `ebd126d`). — commits: `ca62b51`, `7875474`
- [x] T86: Experiment flow with the service — 2026-12-02 — `nanofactorysystem/dhm_flow.DhmServiceFlow`: captures with the full `CaptureContext` (resin snapshot and indices at `dhm_service.wavelengthNm`, no defaults), stage moves on after `frames_acquired`, results collected at layer boundaries / end of structure / exit and acknowledged after the store (`wait_for_evaluation` waits, SI2); groups `open_group` → positions → `close_group` → `LayerProduct` (reserved in `/dhm_groups` first); background per structure (group at the tile positions, SI3); exposure / OPL calibration through the service in `/calibration/dhm`; SI1 reconnect with backoff at layer boundaries, `abort` → `DhmServiceLostError`, `continue` → no DHM for the rest of the structure, unreachable before the print → abort; recipes all `off` never connect (lazy hello). Dummy tests only (calibrate / group jobs not in the real service yet, DL-B8 / DL-B9; lab check A9.6 with T87). Follow-ups T209, T210; `occupied_um` stays null until T89. — commits: `fa50ff1`, `71c1870`, `12bae67`, `03b2915`
- [x] T106: Orphan recovery on restart (SI4) — 2026-12-02 — `nanofactorysystem/dhm_recovery.recover_dhm_orphans`, run once per session on `restart_experiment()` and on the first service connection: known captures stored with `recovered` and acknowledged (already stored → acknowledged only), failed jobs recorded, group `LayerProduct`s of groups reserved in the file stored in full and acknowledged, group members left on the DHM-PC, unknown captures / groups referenced in `/dhm_orphans` without acknowledging; nothing deleted on the DHM-PC. — commits: `08d86e7`, `1529c02`, `9d4bc73`
- [x] T190: `fresnel_lens` derives the zone height from wavelength and index contrast (D11 of the review of 2026-12-02) — 2026-12-02 — `fresnel_zone_height()`, `HeightFunctions.fresnel_lens_from_index()`, `FresnelLens(n_structure=, n_surround=)` derives the height; the old signature warns above 1 % deviation when the indices are given; test: 2π step at 29 zone boundaries within 1e-6 rad; golden files unchanged. — commits: `9033dc4`
- [x] T179: Continue a stopped layer behind its stop also with the library loader (found during T178) — 2026-12-02 — already implemented with T129 (`97c6f16`): `ProgramRunError` carries part and last line, `_print_layers_with_library` continues behind the stop in the run and on restart; tests `test_library_loader_continues_a_layer_that_ends_early_in_the_same_run`, `test_library_loader_restart_continues_behind_the_stop`; closed in the todo review of 2026-12-02. — commits: `97c6f16`
- [x] T205: The interface search always ends on a hit (maintainer request 2026-12-02, safety) — 2026-12-02 — `Locator` exposes the resolved range once more and reports it only after a hit; a miss / ambiguous result reopens the search (range / beta²), after `confirmRetries` (default 3) `LayerDetectionError`; result keys `confirmed`, `confirmExposure`, `confirmRetries`. The coarse `Scanner` reports no position, so the rule lives in the locator; no golden log contains a layer detection. Lab check: `_system/LAB_PC_CHECKS.md` A9.1. — commits: `f38982a`
- [x] T222: The library loader could not start after the plane fit: the z-line program stayed associated with task 1 (lab 2026-12-04) — 2026-12-05 — `ProgramRunner.run` stops the task before the first part (as between parts); the dummy loader now refuses to associate on a task that is not idle, like the controller. — commits: `fa53b32` (committed online as T186; renumbered at the merge of 2026-12-07 because T186 was taken locally)
- [x] T221: Set the zMax safety limit in `main_PNG.py` (maintainer request 2026-12-04: the print stopped at zMax) — 2026-12-04 — setting `Z_MAX_UM` is passed to `ExperimentSpec(z_max_um=)`; `None` keeps the objective default (Zeiss 63x: 25480 µm). — commits: `8237686` (committed online as T185; renumbered at the merge of 2026-12-07 because T185 was taken locally)
- [x] T220: Print PNG height maps with the fast moves on y only (maintainer request 2026-12-04) — 2026-12-04 — `main_PNG.py` has the setting `HATCHING_DIRECTION` (default `HatchingDirection.X`: lines along y, x only steps) and `ALTERNATING_HATCH` is off by default, so no layer puts its fast moves on the X axis; test checks every raster line. — commits: `f12f9f6` (committed online as T184; renumbered at the merge of 2026-12-07 because T184 was taken locally)
- [x] T182: A restart after a crash or Ctrl+C printed the running layer from its start (found during T129) — 2026-11-30 — print journal `print_journal.jsonl` (start/end of every part, fsync'ed) for both loaders; Ctrl+C stops the running part; the restart treats a part without a known end as printed up to its end and continues behind it (gap possible, never double). Open lab question: does `ProgramLineNumber` survive `PROGRAM STOP`? — commits: `d4d71ba`, `a6809ad`
- [x] T181: `early_end_probe.py` left its program added and failed while task 1 still ran (found during T153) — 2026-11-30 — Ctrl+C stops and removes the probe, a probe does not start while task 1 runs, `--from-line` behind the end of a part is a clear error, `--from-fraction`, `controller_health.py --remove-program NAME`. — commits: `f83f13e`, `dcb3167`
- [x] T129: Load layer programs through the A3200 C library instead of `PROGRAM LOAD` over ASCII (found during T125) — 2026-11-30 — lab session 3b passed (runner 4 × 100k, P5 3 × 200k lines of layer 68 on task 1 to the last line, gaps 0.31–0.36 s); the library loader is the default (`program_loader="ascii"` and `restart_experiment.py --loader ascii` stay), with the T178 continuation behind a stop. — commits: `7a53769`, `97c6f16`, `b758059`
- [x] T132: Task 2 runs the same program 1.8× slower than task 1 (found during T129) — 2026-11-30 — option (b) implemented and checked in the lab: every part on task 1 with add-ahead, gaps 0.31–0.36 s. — commits: `4c5cf7c`, `97c6f16`
- [x] T153: Lab session 3 for program loading (follow-up of T134) — 2026-11-30 — session 3b answered runner, P5, T152 names, path limit, camera unit and states (`PROGRAM_LOADING.md` §6.4); the INtime prompt was not needed any more. — commits: `b758059`
- [x] T154: ASCII `PROGRAM LOAD` cannot open program files at long paths (found during T153) — 2026-11-30 — measured: 185 characters load, 191 are refused; `MAX_LOAD_PATH_CHARS` = 185. — commits: `bbabb39`, `979250e`
- [x] T102: Camera image timeout uses the exposure in µs as if it were ms (found during T73) — 2026-11-30 — the bounded timeout was implemented on 2026-11-26; the lab confirmed that `ExposureTime` is in µs (0.96 µs of grab time per unit). — commits: `46994e1`, `b758059`
- [x] T177: Two tests in `test/integration/test_parameter_tests.py` failed on `main_HR` (found during T175) — 2026-11-30 — cause: `SKIP_CORNER = True` in `mains/parametertest/common.py` (73394c5); the scripts are kept as the maintainer set them, the test fixture sets `SKIP_CORNER = False` like it sets `USER`, and a new test checks that `SKIP_CORNER = True` reaches every spec. — commits: see WORKLOG
- [x] T180: Enable and home every axis from `controller_health.py` (maintainer request 2026-11-30) — 2026-11-30 — `health.enable_and_home()` / `controller_health.py --home` (after a recovery level, asks first): Z, A, B and Y together, Y to +80 000 µm, X, Y back to 0. — commits: see WORKLOG
- [x] T178: `restart_experiment` continues stopped layers by itself; one entry point after print errors (maintainer request 2026-11-30) — 2026-11-30 — a layer that stops (early end, task error) is continued behind the last reported line in the same run if the controller is healthy after R0/R1 (IFOV off first, at most 5 times per layer); the failure is stored with `stop_line`; `restart_experiment()` continues failed layers behind the furthest stop from the file or the controller logs (refuses layers that cannot be continued unless `--from-start`); `mains/restart_experiment.py --experiment --part-lines (default 30 000) --max-continuations --from-start --continue-on-failure`. — commits: see WORKLOG
- [x] T175: Write the rest of a stopped layer in smaller parts (found during the layer 69 continuation of 2026-11-29) — 2026-11-29 — `resume_layer.py --part-lines N` sets the size of the rest's parts while `--max-lines` stays the size of the original split; the size is written into the first line of the rest program and used to map a later stop in it. Cause of the early ends: T176. — commits: `89212ef`
- [x] T173: Continuing a layer after an early end failed with task error 229 at line 4 (found during the layer 69 continuation of 2026-11-29) — 2026-11-29 — the early-ended part left IFOV on, and line 4 of every layer program (`LINEAR X0 Y19`) comes before the header's `IFOV OFF`; `resume_layer.py run` now runs `IFOV OFF` on task 1 first. Moving the legacy line behind `IFOV OFF` in the generator and reading axis faults on an early end are open in T174. — commits: see WORKLOG
- [x] T172: A continuation that stops again must continue behind the newest stop (found during the layer 69 continuation of 2026-11-29) — 2026-11-29 — `plan` reads every log of the layer (sessions and `resume/A3200_<time>.log` of each `run`), maps stops in continued programs back to the layer and takes the furthest stop; `run` keeps its log in `resume/` and in the experiment file. — commits: `427e4c7`, `17c6d83`
- [x] T169: Task failures hid their cause and the health check passed a disabled axis (found during the DOE print of 2026-11-28) — 2026-11-28 — A task error now carries its raw code/location when the lab controller refuses `ERRORDECODE` plus the axis faults read before R0; a disabled or unhomed axis is a health problem; `System.close()` logs a failed home move instead of hiding the print error. — commits: `e5f5ac9`, `1d503ab`, `9a1a2d4`
- [x] T170: Continue a stopped layer without exposing its printed part twice (found during the DOE print of 2026-11-28) — 2026-11-28 — `nanofactorysystem/resume_layer.py` and `mains/resume_layer.py plan|run|mark` read the stop from `/logs/a3200`, write the rest of the layer from the first `RAPID` behind it and record the layer as printed for the restart. — commits: `c9d797e`, `9a1a2d4`
- [x] T168: Layer scanner kept the immersion oil for a drop facing down (found during the parameter-test print, follow-up of T43) — 2026-11-26 — Positive z points downwards, so for DOWN the oil above the substrate has the smaller z; the scanner now keeps the highest-z focus range for both directions (UP unchanged, maintainer decision 2026-11-26), with a regression test of the lab case. — commits: `7e9acdd`
- [x] T83: Capture reservation, raw references and groups in the store — 2026-11-26 — `EXPERIMENT_STORAGE.md` §15 fixed as the binding layout of schema 1.3 (approved with T71); `ExperimentStore.reserve_capture` / `update_capture_job` / `add_dhm_result` (ProductSet as `header_json` + buffers, frame table, flat traceability attributes, idempotent by job id, `recovered`) / `add_layer_product` (`/dhm_groups`, MIRA layout, GroupSpec) / orphans as references / `/calibration/dhm`; legacy captures unchanged; `captures.csv` with job columns; example file `test/storage/data/dhm_example/experiment.h5` with contract-valid headers, vendored by DHMConnect, OffAxisHolo K12 and MIRA MI-62 — commits: `f2a45ac`, `c9cdfd6`, `c4f768d`, `b687eed`, `02227ab`.
- [x] T79: Experiment configuration record — 2026-11-26 — `/metadata/dhm/sessions/<n>` once per session (adapter, versions, parameter set id and hash, camera, objective, pixel size and its source, never Koala) and the full parameter set once per `config_hash` (`/metadata/dhm/parameter_sets`, refused if the content differs); `ExperimentRecord.dhm`; summary entry `dhm_config` and a DHM line in the header only when a record exists; the print camera stays in `/metadata/system/devices_json` — commits: `5674b82`.
- [x] T133: Controller health check and recovery levels — 2026-11-26 — Health check and R0 (`1d969e6`); R1 automatic after a detected error with `max_r1_per_structure` (2), R2 only between experiments after consent in a message box (`confirm_recovery`), R3 and all levels in `mains/controller_health.py` (maintainer decision 2026-11-26). — commits: `1d969e6`, `09b79d4`
- [x] T130: Program optimiser — 2026-11-26 — Optimiser (`b063502`) plus the opt-in build option `Experiment(optimize_programs=)` (maintainer decision; golden files unchanged). — commits: `b063502`, `1adf8b4`
- [x] T81: Extension point for dynamic slicing and hatching — 2026-11-26 — `print_strategies.py` registry (`static` only), `StructureSpec(strategy=, strategy_params=)` stored with the spec, unknown names refused; new strategies are registered without changing the core (maintainer requirement). — commits: `52ca47c`
- [x] T80: Layout of an experiment as data — 2026-11-26 — `nanofactorysystem/layout.py` (`spec_layout`, `experiment_layout`, `draw_layout`, `layout_figure` without pyplot); `plot_experiment()` and `plot_substrate(layouts=)` use it. — commits: `ce4935d`
- [x] T135: The z-line program and the layer programs share task 1 — 2026-11-26 — Interim protection (maintainer decision): the controller counts loads per task and `zline()` loads its program again after another program ran on its task; moving to task 2 is T165. — commits: `4ab6354`
- [x] T124: Whole-structure program duplicated uncompressed — 2026-11-26 — Stored gzip-compressed by default, `Experiment(structure_program="reference")` stores only hash and file; old files read; schema 1.2. — commits: `8f6a872`
- [x] T109: Tuple `raise` in the v6 client (finding B19) — 2026-11-26 — `AttributeError` instead of `raise (AttributeError, …)`; golden command logs unchanged. — commits: `3a2fde8`
- [x] T111: Clear error for an incomplete user section — 2026-11-26 — `Parameter.__init__` raises a `KeyError` naming the user and the missing keys of `USER_KEYS`. — commits: `dcfd497`
- [x] T114: `Rectangle3D_IFOV` objective and stateless alternating hatch — 2026-11-26 — `objective=` (default 63x, golden files unchanged) and `layer_direction(i)`; two iterations give identical programs. — commits: `81a98c7`
- [x] T166: `mains/main_3D_model.py` on the experiment environment — 2026-11-26 — One IFOV `ExperimentSpec` with `ProgramSource.SLICER` (model file as input with SHA-256, settings from `main.py`, `--dry-run`), test with a box STL. — commits: `2b8d4e7`
- [x] T112: Realistic accelerations in the stage examples — 2026-11-26 — Template and new-features lab check use named factories with the controller X acceleration (maintainer decision); the lab run is part of T69 on the lab day T167. — commits: `015f763`
- [x] T122: Entry-script tests independent of the lab settings — 2026-11-26 — `test_main_entry.py` sets its own resin drop, `test_main_png.py` sets `CENTER = None`; the full suite passes again. — commits: `bfef02d`
- [x] T162: Scripts and chain of the three parameter tests — 2026-11-26 — `mains/parametertest/` (Quick PT, Full PT-01, Voxel PT-01, chain, margin 90 µm, marker clearance check); version 1 removed with T164. — commits: `7d472f1`, `197f0c7`
- [x] T164: Move the two-stage PTD-01 version 1 to the attic — 2026-11-26 — Scripts, `ptd01`, `factories`, `StageAAxes`, their tests and the golden file `ptd01_f3.txt` moved to the local attic and listed in `docs/ATTIC_INDEX.md`; the analysis tests use Full PT-01 F1 of version 2. — commits: `197f0c7`
- [x] T134: Lab session 2 for program loading and controller recovery — 2026-11-26 — Lab session 2 evaluated in `docs/design/PROGRAM_LOADING.md` §6.2 (`sticky`, `.ogm` load and name, Add + Associate, untuned task 2, R1/R2, runner check); the gaps (.NET compile, INtime memory, R3) went to T153. Closed in the todo review 2026-11-26. — commits: `d4093ae`
- [x] T158: Absolute axes and a/b sub-fields in the test-print library — 2026-11-26 — `testprint/inputs.py` (`ParameterTestInputs`, the material start file), sub-field bit in the header and `half` column in the cell table; builders need no calibration or fit model to print. — commits: `63e32d2`
- [x] T159: Quick PT: walls and pads — 2026-11-26 — Builders `quick_pt.walls` (two groups of three 8 µm walls 1.5 µm apart, z −1 … +1 µm) and `quick_pt.pads` (5 × 5 µm, hatch 0.1/0.2/0.4/0.6 µm) as sub-fields a/b; script `mains/parametertest/quick_pt.py`, dry run. — commits: `89b7232`, `7d472f1`
- [x] T160: Full PT-01: fields F1–F7 on absolute axes — 2026-11-26 — Builders `full_pt01.f1` … `f7` with the decided absolute values in 60 µm sub-fields a/b, all valid; layer programs about 25 min for F1–F7; script `mains/parametertest/full_pt01.py`. The F3 golden program of version 1 stays (version-1 builder unchanged); a golden file for version 2 was not requested. — commits: `89b7232`, `7d472f1`
- [x] T161: Voxel PT-01: gap test for the voxel height — 2026-11-26 — Builder `voxel_pt01.gap` (20 × 20 µm base to 2 µm at 0.5 mW, gap 0 … 2.0 µm, lid of four 0.25 µm layers at the tested power, gap 0 = double exposure); one experiment per power, cells 100 µm apart in a 3 × 4 grid; script `mains/parametertest/voxel_pt01.py`. — commits: `89b7232`, `7d472f1`
- [x] T163: Evaluation of the parameter tests on absolute axes — 2026-11-26 — `ptd.cell_table` for all test prints, `add_relative_columns` (P/P_th, h/w, s/w, Δz/l after the measurement), `voxel_lengths_from_gaps` (l from the gap test), `voxel_fit.points_from_parameter_tests`. — commits: `62c252b`
- [x] T157: Design version 2 of the parameter tests: Quick PT, Full PT-01, Voxel PT-01 (maintainer review 2026-11-25) — 2026-11-25 — `docs/design/PARAMETER_TESTS.md` approved: single-stage tests on absolute axes, power 0.1–1.0 mW linear, 60 µm fields with sub-fields a/b, Voxel PT-01 with one power per experiment and gap cells 100 µm apart in a 3 × 4 grid; T158–T163 may start. — commits: `e992b6e`, `cf2a3ab`, this docs commit
- [x] T155: Decision: layer count of the PTD-01 volume fields F4, F5, F7 (found during T142) — 2026-11-25 — Obsolete: version 2 of the parameter tests (T157) uses absolute slice distances, so the rows of a field share their layers. — commits: this docs(todo) commit
- [x] T156: Decision: scales of the `threshold_ln` fit (found during T151) — 2026-11-25 — Decided by the maintainer: n_eff = 1 as placeholder in the parameter tests; n_eff is determined in a later dose-matrix test with several velocities (F31). — commits: this docs(todo) commit
- [x] T137: `ParameterFieldStructure`: toolpath IR → IFOV programs without changing existing code — 2026-11-25 — `nanofactorysystem/testprint/structure.py`: one IFOV layer per z level, one block per run of equal power and leaf kind, element order kept, `dwell_after_power_s`, built from a registered field builder (JSON round trip); no existing file changed. — commits: `a191b60`
- [x] T138: Cell primitives for test fields with aligned z grid and substrate anchoring — 2026-11-25 — `cells.py`: line primitives, woodpile, analytic height maps and `sliced` on the aligned grid `k·Δz` with anchoring by repeating the first slice (D15); `dot` is an in-plane short line (IFOV writes in one plane); slicing cache for identical maps. — commits: `7c2622a`, `2d66f3e`
- [x] T150: Voxel fit models w(P), l(P) — 2026-11-25 — `voxel_fit.py`: `VoxelFitModel` with registered kinds `threshold_ln`, `power_law`, `tabulated`, no extrapolation, slicer `VoxelModel` protocol (works in `Model3D_Slicer`). — commits: `8a50a07`
- [x] T140: `ProcessCalibration` and `StageAAxes` with their JSON files — 2026-11-25 — `calibration.py`: conversions with the voxel size at the cell power, schemas `nanofactory.process_calibration/1` and `nanofactory.ptd_stage_a/1`, `MissingPropertyError` / `SpecSerialisationError`, example sources refused for real prints. — commits: `a36a19b`
- [x] T139: `ParameterField`: layout, header, merge by z, ordering, validation, cell table — 2026-11-25 — `field.py` and `ordering.py`: header (L mark, 3-bit id, REF pad), merge by z, named in-layer ordering (`row_by_row`, D16), validation of every problem, cell table / CSV, plot. — commits: `da90ec9`
- [x] T141: PTD-01 field builders F0–F2 — 2026-11-25 — `ptd01.py` F0 (80 cells, 8 layers, 81 blocks), F1, F2 (pedestals 2 × 3 × 3 µm, 2 µm gap, bridge inside the pedestal top). — commits: `c662a1b`, `61eaa91`
- [x] T142: PTD-01 field builders F3–F5 — 2026-11-25 — F3 (s = s_rel·w(P)), F4 (3 layers, ramp, `linear_x`), F5 (wedges and caps); fields needing w/l at the cell power start at p_rel 1.25; golden program `test/golden/ptd01_f3.txt` (D6). F5 has 229 layers with the example calibration (T155). — commits: `c662a1b`, `7b2d8fe`
- [x] T143: PTD-01 field builders F6–F7 — 2026-11-25 — F6 (star, grid, woodpile) and F7 (pillars 2–10 µm on 6 × 6 × 1.4 µm bases, D10); F7 has 127 layers with the example calibration (T155). — commits: `c662a1b`
- [x] T144: Named factories `ptd01.f0` … `ptd01.f7` — 2026-11-25 — `factories.py`: JSON arguments only, power check only with a known attenuator range, objective from the context; spec round trip gives identical programs. — commits: `7334c06`
- [x] T145: One experiment script per field in `mains/Experiments/ptd01/` — 2026-11-25 — `common.py`, `f0_interface.py` … `f7_pillars.py`, stage-A start values and example calibration files, README; dry run of every field on the dummy backend. — commits: `7c97bce`
- [x] T146: Chain `chain_ptd01.py` with stages A/B — 2026-11-25 — Stages A / B / all, `--only`, `--replicates`, `--layout`, `--dry-run`; stage B refuses missing, mismatching or example calibrations; calibration copied into stage-B folders; time summary. — commits: `0c8ae6f`
- [x] T147: Cell table from the experiment file and measurement import — 2026-11-25 — `analysis/experiment_analysis/ptd.py`: cell table from `/spec` (incl. REPEAT copies, stage positions), CSV template, voxel import of F0–F2, result via `ExperimentFile` (`/analysis/experiment/ptd01_cell_table`); fixed cell parameters that clashed with measurement columns. — commits: `7b2d8fe`, `3e6b81a`
- [x] T151: Fit procedure for the voxel model from PTD measurements — 2026-11-25 — `analysis/experiment_analysis/voxel_fit.py`: weighted least squares of all kinds, standard errors, AIC, plot, calibration file, storage via `ExperimentFile`; n_eff only identifiable with fixed scales (T156). — commits: `dc42135`
- [x] T136: Design of the standard parameter test print PTD-01 (maintainer request 2026-11-25) — 2026-11-25 — `docs/design/TEST_PRINT_PTD01.md` approved with the decisions D1–D8, D10–D16 (D9 by the lab check T148); phase 11 todos T137–T151 scheduled with priority, improvement ideas F18–F37 in `future_todo.md`. — commits: `5881afa`, `0d4bb72`, this decision commit
- [x] T152: The ASCII path loads every layer program under one fixed name, so one refused compile blocks every later layer (found during T134) — 2026-11-25 — `run_program_as_task` loads every program under a fresh name `nfs_<session>_<counter>_<stem>.pgm`, removes it under that name and deletes the copy; R0 in `Experiment` removes the names still listed; the dummy controller blocks a name after a failed LOAD like the real one, and a test shows that the following layers still print. Golden command logs re-recorded (name lines only). — commits: `5b856bb`
- [x] T127: `REMOVEPROGRAM` names the layer file instead of the loaded program (found during T125) — 2026-11-24 — Programs are removed under the loaded name `python_aerobasic_program.pgm` (`Task.finish()`/`abort()`, failures logged); the dummy controller records loaded programs and unknown removals; golden command logs updated deliberately. — commits: `79a789d`
- [x] T128: Load failures: log `~LASTERROR` for `!` replies and stop instead of skipping the layer (found during T125) — 2026-11-24 — Refusals carry the `~LASTERROR` text, `PROGRAM LOAD` has a response timeout (`controller.loadTimeout`, connection reopened), task errors are decoded, an early "complete" is a failure; `Experiment(stop_on_failure=True)` (default) stops at the first failed layer with `PrintStoppedError` and `restart_experiment()` prints it again. — commits: `79a789d`, `3f773a3`
- [x] T125: DOE print printed only 16 of 73 layers: `PROGRAM LOAD` refused every layer program above about 80 000 lines (maintainer report 2026-11-22, `surface_16bit`) — 2026-11-22 — Hotfix: `build_programs()` splits every layer program with more than `max_program_lines` (default 80 000) lines into parts (whole layer setup and footer repeated, cut with the laser off at an absolute move, power/feed replayed) and stops if one cannot be split; printing prepares all layers before the first one; interim solution `Experiment.reprint_layers()` / `mains/reprint_layers.py` prints the missing layers from the experiment file, split, in drop-direction order (DOWN: highest first). Real fix: T126; follow-ups T127, T128; lab check of the parts open. — commits: `76b8839`, `d46ad4a`, `a6db390`, `9974a31`, `2e7ad3a`
- [x] T123: Unpacking aborted with `string too large to store inside array` (maintainer report 2026-11-22, main_PNG experiment) — 2026-11-22 — `write_dataset` takes scalar-ness from the dataset shape and writes scalar text unchanged, so text over 2 GB (the whole-structure program of a 48-million-line print) unpacks. Storage side: T124. — commits: `314d634`
- [x] T121: Lab run aborted with `'tuple' object has no attribute 'as_tuple'` in `experiment_area` (maintainer report 2026-11-21, main_PNG) — 2026-11-21 — `CENTER` in `main_PNG.py` was a plain tuple; `ExperimentSpec` now converts an `(x, y)` center to `Point2D` (TypeError for anything else) and the script writes `Point2D` again. — commits: `e460cf5`
- [x] T117: IFOV prints only a cross ("+") of every filled area (found during the chain print HR-26-002, 2026-11-20) — 2026-11-21 — Cause found by the maintainer in the lab: a wrong configuration on the A3200 controller, not the generated programs; no change to `IFOV_Lines` / `initialise_IFOV_configuration` and the golden files. The lab test `mains/Experiments/ifov_laser_test.py` and the switches `ASK_EACH_STEP` / `ASK_BETWEEN` / `SHOW_PLOTS` stay; IFOV prints (incl. `main_PNG.py`) are cleared again. — commits: `114c55b`, `7cf1403`, `4719134`, `c936384`, `6020906`
- [x] T120: Lab run aborted with `Tcl_AsyncDelete` during plane detection (maintainer report 2026-11-21, main_PNG with SHOW_PLOTS = False) — 2026-11-21 — Hidden plots are built without pyplot (no Tk objects), shown plots and the message box free their Tk objects in the main thread right away. — commits: `7360a3c`
- [x] T119: `SUBSTRATE_LABEL` in `main_PNG.py` and the import error `No module named 'main'` (maintainer report 2026-11-21) — 2026-11-21 — With `SUBSTRATE_LABEL` the PNG experiment runs through `run_substrate` (substrate created below `dataRoot` if new, overlap checked, layout files updated); `None` keeps `OUTPUT_ROOT`; the script puts `mains/` on `sys.path` itself. — commits: `b2cff99`
- [x] T118: Substrate layout as JSON and image in the substrate folder (maintainer request 2026-11-21) — 2026-11-21 — Every write of the substrate index rewrites `substrate_layout.json` (drops, every experiment with label, name, status, center and area in stage µm) and `substrate_layout.png` (no window); a planned entry keeps its name after registration; task `overview` regenerates both for older substrates. — commits: `1b110d0`, `b191ac0`
- [x] T116: Entry script for printing a PNG height map (maintainer request 2026-11-20) — 2026-11-20 — `mains/main_PNG.py` needs only the PNG path, pixel size and µm per gray value; user, objective, drop and output come from `main.py`, the structure is placed in the drop center; `--preview` and `--dry-run`; tested incl. dry run. — commits: `f6efbac`
- [x] T115: Maintainer decisions on the experiment chain and the remaining old entry scripts (follow-up of T113, maintainer request 2026-11-20) — 2026-11-20 — The chain keeps 5 µm written height above the substrate (totals incl. the 1 µm overlap), uses cross hatching with one hatch distance per cell in every layer (DOE base explicit) and captures the overview mosaic; `dhm_paper.py`, `dhm_paper_pillowProblem_63.py`, `grating_try.py` moved from `mains/` to `mains/Experiments/old_experiment/`. — commits: `21806e8`, `1ee08c1`
- [x] T113: Older experiment scripts to `old_experiment/` and a rectangle → DOE → lens experiment chain (maintainer request 2026-11-20) — 2026-11-20 — `mains/Experiments/` holds only `default_experiment.py` and `chain_rectangle_doe_lens.py`; everything else is in `mains/Experiments/old_experiment/`. The chain prints three IFOV experiments (rectangle 50×50×6 µm, DOE 5×5 on a 3.5 µm base, aspheric lens R 30 µm / k 2.3 / sag 6 µm, all 1 µm in the substrate, slice 0.25 µm), each a 3×3 grid power × hatch; dry run of the whole chain finished. Follow-up T114. — commits: `6c82ef8`, `1e4c3f9`, `75c3d19`
- [x] T110: Main entry point for every task and a fully documented default experiment (maintainer request 2026-11-19) — 2026-11-19 — `mains/main.py` runs the tasks experiment / slicer / layout / substrate / spec_file / restart / overview / analyse / materials, each also as dry run (`--task demo --dry-run` runs all, checked end to end); `mains/Experiments/default_experiment.py` writes out every spec field and slicer option with an explanation; `backends.dummy.dry_run` for dry runs from scripts; the former main is `mains/main_legacy.py`. Follow-ups T111, T112. — commits: `9bd6c74`, `76138ba`, `e374b12`, `268f1c4`
- [x] T108: Material states and the SZ2080 seed — 2026-11-18 — States `uncured` / `cured_in_resin` / `cured_developed` / `any` with schema migration 2 → 3 (`cured` → `cured_in_resin`, old CSV files and snapshots still load); SZ2080 at 674.994 nm in `config/material_seed.csv`; versioned JSON export `MaterialRegistry.export_json`; `require_refractive_index` / `contract_snapshot` raise `MissingPropertyError` instead of a default — commits: `e79a531`, `0108f7f`, `698cc5c`.
- [x] T98: Turn `Information_Mehrere_Experimente.txt` into an English user guide — 2026-11-18 — Guide `docs/guides/SUBSTRATE_AND_EXPERIMENT_SPECS.md` (`3101a96`); the German original moved to the local attic per X-A / X-B and is listed in `docs/ATTIC_INDEX.md` (`32d04e2`).
- [x] T100: Prepare the nanofactorysystem input for the planning session K18 — 2026-11-18 — The note `docs/system/handover/to_offaxisholo_k18_2026-11-16.md` was reviewed in the decision session 2026-11-17/18; G10 is decided (SA1–SA7), master plan v0.4 (`dbd4e67`).
- [x] T71: Design the DHM service integration and measurement recipes — 2026-11-18 — Approved with additions (SI1–SI4, formerly D1–D4; recipe defaults), `DHM_SERVICE_INTEGRATION.md` §10.1 (`3048e1f`).
- [x] T72: Design the operating modes and feedback hooks — 2026-11-18 — Approved with additions (OM1–OM5, formerly O1–O5), `OPERATING_MODES.md` §8.1 (`3048e1f`).
- [x] T73: Design the camera live feed and recording — 2026-11-18 — Approved (C1–C5, MP4 default, T102 prerequisite), `CAMERA_LIVE.md` §8.1 (`3048e1f`).
- [x] T74: Design the headless core for a GUI — 2026-11-18 — Approved (P1–P3, restart rule, G3 PySide6 + pyqtgraph), `GUI_READINESS.md` §7.1 (`3048e1f`).
- [x] T99: Translate the German comments in `mains/` and `test/manual/` — 2026-11-17 — the named folders were already English; the German left in active package code (`calc_polygons.py` demo, exception messages in `height_function_structures/structures.py`) and the package README of `height_function_structures/` were translated; legacy folders, commented-out code and the personal notes `drawings/Plan.md`, `TODO_default_origin.md` stay German on purpose. — commits: `49b1fc6`, `3101a96`
- [x] T76: Substrate record v2 and experiment overview — 2026-11-17 — `substrate.json` version 2 holds substrate material, type and dimensions and material/batch/thickness/application per resin drop (version 1 read as 2); `run_substrate()` enters experiments as `planned`, each experiment replaces its entry with area and drop, and `substrate_overview()` lists them with the status of their files; existing substrate mains run unchanged. — commits: `31ae2b2`, `dd1bc9a`

- [x] T77: Serialisable experiments and structures — 2026-11-17 — `ExperimentSpec`/`StructureSpec` are project files (`to_json`/`from_json`, `save`/`load`, schema `nanofactory.experiment_spec/1`, slicer inputs with SHA-256), structures that need the running experiment use named factories (`structure_factories.py`, `BuildContext`), unstorable fields raise an error naming structure and field; `run_experiment()` stores the spec as `experiment_spec.json` and in `/spec` + `/inputs`; all ported scripts round-trip. Follow-up T103 (`from_record()`). — commits: `2c9bd1b`, `d431bbd`, `4f83dd7`, `e749109`

- [x] T75: Material registry for photopolymers — 2026-11-16 — The voxel database (schema 2) holds materials (resin/substrate/medium) with extensible properties (value, unit, wavelength, state, source, date; new keys without code change) behind `MaterialRegistry`; every new experiment file stores a snapshot per role in `/metadata/materials` (schema 1.1), `SubstrateSpec.material` accepts a registry name. Which index is `n_medium` stays G4. — commits: `1a78f06`, `5953d36`

- [x] T70: Design the information model v2 — 2026-11-16 — `docs/design/INFORMATION_MODEL.md` defines material (registry in the voxel SQLite, M1), substrate record v2 (material per resin drop, M3), experiment spec as project file and structures with their own settings; setup per structure, sent before every structure, default `IFOV_on` (M2), camera only before/after a structure (M6); approved by the maintainer. — commits: `2709356`, `2f72064`, `c68d2a3`, `893202c`, `42313ef`

- [x] T1: Record baseline and review the code — 2026-09-28 — Recorded the test baseline (global env: all 40 files fail on a NumPy ABI mismatch; clean venv: 16 passed / 20 failed / 16 errors over `test/`) in WORKLOG.md and wrote `docs/reviews/CODE_REVIEW_2026-09-28.md`; follow-ups T9–T18 added. — commits: `bf98f78`

- [x] T2: Design the dummy hardware backend — 2026-09-28 — Wrote `docs/design/DUMMY_BACKEND.md` (seam/role protocols, explicit `backend=` switch, socket-level fake controller, deterministic simulated world with call log); approved by the maintainer with three decisions (controller merge later as T20, no env var, `plane_fit(plane=...)` instead of simulated detection). — commits: `46ae4b1`, `b6340a4`

- [x] T12: Rename `devices/aerotech_old.py` to `devices/a3200.py` — 2026-09-28 — Pure `git mv` plus the import in `devices/__init__.py`; hardware-free test results unchanged (16 passed / 11 failed / 3 errors, as in baseline B). — commits: `6b43511`

- [x] T3: Implement the dummy hardware backend — 2026-09-28 — Added `nanofactorysystem.backends` (protocols, RealBackend, DummyBackend with socket-level fake A3200, simulated camera/DHM/attenuator, deterministic world and call log), lazy config with built-in default, device injection parameters, `System/Experiment(backend=...)` and `plane_fit(plane=...)`; 40 new tests, real-hardware path verified unchanged. — commits: `df14fd7`, `65cd58c`, `8dc0b46`, `597b8ba`

- [x] T4: pytest configuration and shared fixtures — 2026-09-28 — Added `[tool.pytest.ini_options]` (testpaths, norecursedirs, markers `hardware`/`slow`) and `test/conftest.py` with `--run-hardware` and the fixtures `test_config`, `tmp_program_dir`, `dummy_backend`, `no_sleep`, `dummy_controller`, `dummy_system`; 7 fixture tests. — commits: `97c5612`

- [x] T15: Repair failing hardware-free unit tests — 2026-09-28 — Fixed `create_variable`/`AerotechVariable` (separate fix commit) and updated outdated tests with justification (axis names, Python 3.12 changes, timestamp header, removed `CornerRectangle`, wrong cm value); `test_prevent_mixed_axes` is strict xfail (T23). 31 passed, 1 xfailed. — commits: `69827fd`, `22e8e7e`

- [x] T5: Triage and convert the device tests — 2026-09-28 — Every device/DHM/Femtika/tools/system/slicer test file is converted (dummy + `hardware` tests with assertions) or moved to `test/manual/`, reasons in WORKLOG.md; `python -m pytest` passes without hardware or config (104 passed, 14 skipped, 1 xfailed) and `-m hardware --run-hardware` collects 13 tests. — commits: `96d54a4`, `4cbda21`

- [x] T6: Dry-run an experiment with the dummy backend — 2026-09-28 — `default_exp_file.py` runs end to end on the dummy backend (plane_fit with known plane, build_programs, print_experiment); integration test writes only to `tmp_path`; the dry run found and fixed a tuple bug in the template. — commits: `c6179d0`, `2e911c2`, `43cb532`

- [x] T7: Golden-file tests for AeroBasic generation — 2026-09-28 — 11 representative programs (DefaultSetup and SetupIFOV, incl. corners, stair, QR code, IFOV grating) are compared against `test/golden/*.txt`; `--update-golden` regenerates them deliberately. — commits: `175af6b`

- [x] T8: Write `test/README.md` and update the documentation — 2026-09-28 — `test/README.md` documents the four test categories with per-module tables, run commands, markers, dummy backend usage and artefact locations; CLAUDE.md Commands, Architecture (and the outdated Configuration) sections updated. — commits: `1705ca4`

- [x] T9: Fix packaging and pin a working environment — 2026-09-29 — `pyproject.toml` discovers all subpackages, declares all runtime dependencies (OpenCV pinned for NumPy 2) and a `test` extra; a fresh venv with `pip install ".[test]"` passes the suite. — commits: `7aecd16`

- [x] T10: Fix defects in the experiment flow — 2026-09-29 — `opl_scan` uses `motorscan`, a failed layer is logged (task stopped, printing continues) via the new `TaskFailedError`, substrate information is merged, empty structures work, and the experiment dictionary stores the right objective and log file; 6 new dummy tests. — commits: `b1d19a2`, `b0ed53e`

- [x] T21: Stop `Parameter` from mutating the caller's argument dictionaries — 2026-09-29 — `Parameter` works on a copy of each section, so `sys_args` can be reused; also fixed `Camera` ignoring `product`/`deviceID`. — commits: `4911149`, `5af8e45`

- [x] T13: Add timeouts to hardware communication and wait loops — 2026-09-29 — Configurable connect timeouts (10 s), optional response timeouts, responses read until the terminator, bounded axis/z-line waits and stall/stop bounds for tasks; terminated `~LASTERROR`; 12 dummy tests. — commits: `1ee7ef0`, `8d9d4dc`

- [x] T14: Remove the hardcoded calibration path from `IFOV_Lines` — 2026-09-29 — `IFOV_Lines` takes a `PowerCalibration` (explicit, active context, or configured file); `Experiment.build_programs()` uses its attenuator calibration; golden files unchanged; 8 new tests. — commits: `eb26199`, `69547ba`

- [x] T11: Fix small defects in `System` and the `A3200` controller — 2026-09-29 — Fixed `object_pos`/`camera_pos`, `A3200.home`, `A3200.container`, `self.z` before an absolute z move and the recursive `send_one`; a dummy test per fix. — commits: `6ef8d37`, `b65b604`

- [x] T22: Fix NumPy 2.5 deprecation in `Attenuator` — 2026-09-29 — `reshape` instead of assigning `array.shape` in `Attenuator` and `CameraDevice` (the `IFOV_Lines` case went away in T14); the suite passes with the deprecation as error. — commits: `daa757e`

- [x] T16: Fix always-true `assert (path, Path)` in experiment scripts — 2026-09-29 — The 48 always-true asserts in `mains/` are replaced by `path = Path(path)`, which accepts the str paths the callers pass; no warnings remain. — commits: `d1f1f67`

- [x] T17: Clean up logging — 2026-09-29 — `getLogger()` no longer duplicates handlers (one console handler, one log file that is replaced for a new file); command failures are logged instead of printed. — commits: `2da7be2`, `cdcee08`

- [x] T24: Fix `utils.visualization.plot_movements` — 2026-09-29 — Arcs, ragged segments, empty programs, degenerate axes and RAPID/variables are handled; all program plots work and plotting errors fail the tests again; 5 new tests. — commits: `da404d1`, `e2df115`

- [x] T25: Fix argument passing in experiment scripts — 2026-09-29 — The restart script now rebuilds the experiment from `experiment_dictionary.json` via the new `Experiment.parameters_from_dictionary()` (the original finding about the logger was inaccurate, see WORKLOG), and the template passes substrate information; dummy restart test added. — commits: `56e4d9a`, `412c763`

- [x] T23: Decide and implement axis validation for `SingleAxis` — 2026-09-29 — Maintainer decision: mixing stages allowed; `~`, `^` and an empty `&` raise `AxisError`; the xfail test is replaced by `test_axis_combinations`. — commits: `6d4009a`

- [x] T20: Merge `A3200` and `Aerotech3200` into one controller class — 2026-09-29 — `A3200` builds on the new `AerotechController` and one ASCII interface; `System.controller is System.a3200_new`; golden command logs recorded before the merge are unchanged; maintainer decision: `.api` Z moves beyond zMax are refused. — commits: `f49d935`, `fdb0719`, `dcf80dc`, `5f8e203`

- [x] T19: Identify each and every todo and note in all of the documents — 2026-09-29 — All 535 work markers (94 distinct) and the slicer roadmap are recorded in `todo_notes.md` with meaning, locations and 15 work packages (T26–T40), then removed from the active code; explanatory notes kept (maintainer decision). — commits: `b2d2f05`, `5f8af15`

- [x] T18: Translate German identifiers and comments — 2026-09-29 — German comments/docstrings in the package and test modules translated, `run_testzweck_altesSystem` renamed to `send_with_simple_protocol`, one module per commit; `mains/` and `test/manual/` scripts left (see WORKLOG). — commits: `118a095` … `7d973e9` (15)

- [x] T41: Audit the experiment metadata — 2026-09-29 — `docs/reviews/METADATA_AUDIT.md` lists every file an experiment writes and rates each metadata item, checked against two dummy dry runs of the template; defects outside T42–T50 were added as T55–T60. — commits: `bf5565a`

- [x] T42: Design the experiment storage and substrate model — 2026-09-29 — `docs/design/EXPERIMENT_STORAGE.md` defines one self-contained HDF5 file per experiment below the per-user default root, substrate/experiment labels and UUIDs, write strategy, JSON copies, legacy reading and the store API; approved by the maintainer with all proposals D1–D8. — commits: `ef2ff63`, `3f75e0a`

- [x] T46: Record the stage position of every capture — 2026-09-29 — `measure()` stores a `CaptureRecord` (commanded and actual XYZAB position, structure, phase, layer, image index/count, UTC time) in every camera/DHM container and in `captures.json`, and accepts a list of capture offsets; golden command logs unchanged. — commits: `c16f5ae`

- [x] T47: Implement the HDF5 experiment store — 2026-09-30 — New `nanofactorysystem.storage` (`ExperimentStore`, records, JSON copies, lock file, software info); `Experiment` writes metadata, calibration, plane fit, OPL scan, layout, structures, layer programs, progress and captures (no more `.zdc`/`.npy`) into `experiment.h5`, exports the JSON copies from it, and refuses an existing experiment folder unless `resume=True`. — commits: `bc371eb`, `fe6036a`, `bed280b`

- [x] T55: Store the controller command log with the experiment — 2026-09-30 — `A3200.log` is written into the experiment folder, and the command log and the session's console log are stored per session under `/logs` in `experiment.h5`, also after an exception or abort. — commits: `b624a66`

- [x] T57: Store paths relative to the experiment folder — 2026-09-30 — Layer/structure program files and the log file are stored relative to the experiment folder (file and JSON copies); `parameters_from_dictionary()` uses the given folder, so a moved experiment can be restarted; old absolute entries still work. — commits: `e07db5a`

- [x] T48: Substrate model, default location and experiment index — 2026-09-30 — `SubstrateStore` (substrate.json with record and experiment index, labels `HR-26-001`/`-A`, `find_experiments`, `default_root` with `dataRoot` and refused synced folders); `Experiment(path=None, substrate=...)` creates a new folder per print and keeps the index up to date; `substrate_information.json` merging replaced (old files importable). — commits: `1014892`, `cf5ed05`

- [x] T49: Experiment summary — 2026-09-30 — `storage/summary.py` builds a summary (UUID, one row per user structure with position, slice, hatch, power, velocity, IFOV, DHM, camera, status); written into `/summary` and `experiment_summary.json` after building and after every structure and logged as table. — commits: `92b9bcc`

- [x] T50: Restart and repetitions on the new storage — 2026-09-30 — Restart reads parameters and per-layer progress from `experiment.h5` (resumes correctly after any number of aborts, keeps the UUID); old JSON folders are imported into a new experiment file on restart; `REPEAT` fixed (own grid cell, `<name>_rep<n>`, `repeat_of`). — commits: `7aaee04`

- [x] T59: Correct the print-progress record — 2026-09-30 — `print_progress.json` is exported from the experiment file (schema `nanofactory.print_progress/2`): printed/failed layer counts, start/end time per layer and structure; UP and DOWN tested after a complete and an aborted structure. — commits: `154d85d`

- [x] T56: Make structure serialisation complete and reversible — 2026-09-30 — `to_json()` stores only constructor parameters (with `__module__`, reversible encoding of enums/points/calibrations, lost parameters reported), `structure_from_json()` rebuilds structures; all golden-test structures round-trip to identical programs, golden files unchanged. — commits: `1f379ae`

- [x] T60: Experiment plots: corners, QR code and structure plots — 2026-09-30 — `plot_experiment()` draws corners (double corner highlighted, positions labelled), QR code and the UUID and returns the figure; `build_programs(plot_structures=True)` replaces the hard-coded switch. — commits: `f729324`

- [x] T38: Visualization: laser power and axis formatting — 2026-09-30 — Movements carry the attenuator value read from `$AO[0].A=`, laser-on lines are coloured by power (mW with a calibration) with a colour bar, and mm axes have no offset or scientific notation. — commits: `f688a61`

- [x] T39: Manual DHM helper: implement reset — 2026-09-30 — `DHMBackend.reset()` closes the client, restores the start state (motor position, flags, counter) and reconnects; tested on the dummy DHM. — commits: `b875fe0`

- [x] T43: Make the drop direction consistent everywhere — 2026-09-30 — `Orientation` merged into `DropDirection`: the scanner keeps the lowest focus range for DOWN and the highest for UP (maintainer's description), `Experiment` passes it via `sys_args['layer']['dropDirection']`, QR pixel lines follow it; z coordinates never depend on it (decision), only the order; docstring lists all places. — commits: `97e2345`

- [x] T44: Restructure how plane fitting is run — 2026-09-30 — `PlaneFitMode` (GRID/CORNERS/new BORDER, old integers accepted), `plane_fitting.sample_points/measure_plane` for plane fits outside `Experiment`, center validated against the resin edges, tilt warning with `tilt_warning_um`; the +1 of mode 0 is correct. — commits: `c619b7e`

- [x] T45: Take camera images only on request — 2026-09-30 — `Experiment(camera_capture=False)` (maintainer decision: Experiment argument); `measure()` skips the camera and returns None without it; stored, shown in the summary and used on restart; the 57 existing script calls pass True. — commits: `0315df1`, `314a30b`

- [x] T58: Define the capture position of `measure()` — 2026-09-30 — Before every capture the galvo is set to A = B = 0, Z is not moved (maintainer decision); the commanded position (X, Y, Z=None, A=0, B=0) is stored; golden command logs re-recorded (one added galvo command per capture). — commits: `fc9c425`

- [x] T53: Voxel database (SQLite) — 2026-09-30 — Design approved; `nanofactorysystem.voxel.VoxelDatabase` (tables material/voxel_measurement, PRAGMA user_version with migrations, CSV import/export, `voxel_size()` with exact hit, 2-D (ln P, ln v) interpolation inside the hull, dose fallback, no extrapolation); path `system.voxelDatabase`, seed CSV versioned. — commits: `b45a7d2`, `2de4367`, `9c52f15`

- [x] T51: New template for experiment scripts — 2026-09-30 — `ExperimentSpec`/`StructureSpec` (structure, slicer height data, or a factory of the running experiment; empty cells), `ProgramSource` (DRAWING/SLICER, stored) and `run_experiment()` with `mains/Experiments/experiment_template.py`; the 11 scripts named by the maintainer are ported (dry-run tested), all others moved to `mains/Experiments/historical/`. — commits: `acb2fe2`, `6462705`, `854bc8c`, `6d9afc1`, `905d1c2`

- [x] T52: Substrate-specific `main.py` — 2026-09-30 — `nanofactorysystem/substrate_plan.py` (`SubstrateSpec`, `SubstrateExperiment`, `run_substrate`): overlap, existing-experiment, resin-drop, objective and name checks before printing, sequential runs into the substrate index with optional confirmation; template `mains/substrate_main.py`; dummy dry run with two experiments on one substrate. — commits: `b46bed8`, `1796164`, `ff6d3a0`

- [x] T54: Voxel-aware slicing and hatching — 2026-09-30 — Voxel models (no data, fixed, database) behind the slicer protocol `VoxelModel`; contour offset, first/last slice at half the voxel height, spacing per `spacing_mode` (maintainer decision: `voxel_overlap` default, `static_hatching` with gap warnings); strategies get a `VoxelContext`; values in job metadata, structure JSON and summary; `ExperimentSpec(voxel_material=)`; no-data path and golden files unchanged. — commits: `e5a2173`, `e7ec542`

- [x] T31: Laser power per structure, layer and line — 2026-10-01 — Power per structure shown in a dummy test; `add_structure(layer_power=)`/`StructureSpec.layer_power` let every layer program set its own power (stored as `layer_powers_mw`, summary column); `Model3D_Slicer` prints toolpath elements with a power override (or `power_map(z_um, role)`) in their own IFOV blocks, unchanged without overrides. — commits: `a01c64b`, `1e6cf41`

- [x] T37: Replace the hotfixes in tools and devices — 2026-10-01 — Azimuth fix, motor-scan loop with limits, capture-time analysis and stored height profiles; the focus threshold and N088 went to T61 (maintainer decision: close T37). — commits: `8444d70`, `b396a38`, `040e831`, `72114eb`

- [x] T61: Justify the focus-detection threshold and clarify the layer result object — 2026-10-01 — Closed without code change (maintainer decision): the focus detection is reworked later with example data (F10); N088 is dropped and kept in `todo_notes.md` for the maintainer.

- [x] T32: Clean up the AeroBasic API and task handling — 2026-10-01 — Closed without code change (maintainer decision): moved to F11, to be done with the A3200 manual.

- [x] T63: Use the real IFOV writing speed for the voxel lookup (found during T54) — 2026-10-01 — The job of `Model3D_Slicer` records the fixed IFOV writing speed (5/10 mm/s), so the voxel lookup and the time estimate use it; the speeds are defined once in `lines.IFOV_WRITING_SPEED_MM_S`. — commits: `b2b07cd`

- [x] T62: Check experiment areas against the shape of the resin drop (found during T52) — 2026-10-01 — Experiment areas (substrate plan) and the experiment center (`Experiment(resin_edges=)`) are checked against the ellipse through the four edge points (`resin_drop.py`); no check for dip-in; the edges are stored with the experiment. — commits: `b9d8cfd`

- [x] T35: Clarify line and rectangle details (from T19) — 2026-10-01 — IFOV writing speed stays fixed and is documented; non-IFOV velocities (µm/s → mm/s in programs) are pinned by a test; the N069 hotfix is replaced: flat rectangles print nothing, steps use `step_slice_size` (no division by zero); `IFOV_Lines` no longer raises `Warning`. N068 moved to F12. — commits: `3edbae7`

- [x] T64: Port the experiment scripts imported by `main.py` and `main_IFOV.py` (found during T51) — 2026-10-01 — `Kailas/power_z_pitch_lines.py` and `Big_substrate_20x/grating_ifov_test.py` are back in `mains/Experiments/`, ported to `experiment_spec()` and tested; `main.py`/`main_IFOV.py` import them (main_IFOV.py failed on import before). — commits: `b90d42f`

- [x] T28: Overview images and time estimate (from T19) — 2026-10-01 — Expected printing time (path length / speed per layer program + 5 s per layer) logged after building, stored and shown next to the actual time; `overview_capture=True` stores a stitched camera mosaic (with corners, or only the grid with `skip_corner`) before and after printing, optionally with the single images. — commits: `6dca352`, `909d2e7`

- [x] T36: Z-line: offset, global variables and focal-point script (from T19) — 2026-10-01 — The focal-point script is finished (`mains/Experiments/focal_points/`; z-lines with FocusDetect containers, only via `Focus.run`); N014–N020 resolved; N072 was already done; N071 would change the plane fitting and moved to F14 (maintainer decision). — commits: `9498bee`

- [x] T65: Contour mask fails in OpenCV with NumPy 2 on Windows (found during the first lab-PC run) — 2026-10-18 — `contour_mask` builds its mask as uint8 instead of `int` (int64 under NumPy 2), so the focus detection of the plane fit runs again; unit test added. — commits: `31b77fd`

- [x] T66: Unpacker and live access for experiment files (maintainer request) — 2026-10-18 — New folder `analysis/` with `unpack_experiment()` (whole `experiment.h5` as PNG/CSV/TXT/JSON/ZDC plus summary and tables, optional zip, snapshot while printing) and `ExperimentFile` (reading at any time without HDF5 lock, results stored under `/analysis` with the lock file, refused while an experiment process holds it); the store can read without file locking. — commits: `6b26274`, `4687c0a`

- [x] T68: Lab check script for the new features (maintainer request) — 2026-10-18 — `mains/lab_checks/new_features_check.py` runs two small experiments on one substrate that exercise the features of phases 1–4 and B and prints a checklist; dry-run test in `test/integration/test_lab_check.py`; running it on the lab PC is T69. Entry added during the reorganisation of 2026-11-15 (the commit had not been logged here). — commits: `ed4e769`
