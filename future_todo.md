# Future todos

Ideas that are planned but not scheduled. They need more concept work or input from the maintainer.
IDs are F<number> and never reused. To schedule an item, the maintainer (or Claude on request) turns it
into one or more T-todos in `TODO.md` and marks it here as "→ T<n>".

Claude Code: do not implement anything from this file. If a todo in `TODO.md` names an extension point
for an item here, build only that extension point.

Each entry: **Goal** (what should be achieved), **Context**, **Prerequisites** (todos that must be done
first), **Watch out for** (pitfalls and constraints), **Open questions** (for the maintainer).

---

## F1: Restart an aborted print after an orientation check at the double corner
- **Goal:** Resume an aborted print, possibly after the substrate was removed and put back, by locating
  the double corner, checking position and rotation of the substrate, and correcting the coordinate
  system before printing continues.
- **Context:** The double corner marks the orientation of an experiment. Its position is stored from T50 on.
- **Prerequisites:** T47, T50 (stored double-corner position and orientation), T44 (single plane fit).
- **Watch out for:** Detection of the double corner in camera and/or DHM images; rotation and translation
  must be estimated from at least two features; the plane has to be fitted again; a wrong alignment
  prints into existing structures, so the user must confirm the estimated transform.
- **Open questions:** Which image source is used for detection? What accuracy is required? Manual or
  automatic confirmation?

## F2: Phase data as slicer input
- **Goal:** The slicer accepts phase data (e.g. from DHM or a DOE design) in addition to height data.
- **Context:** Today the slicer takes meshes and height maps (`aerobasic/slicer/pipeline.slice_geometry`).
  T51 introduces a program-source enum that can be extended.
- **Prerequisites:** T51, T54.
- **Watch out for:** Conversion phase → height needs wavelength and refractive index of the cured resin
  (depends on dose, see voxel database T53); phase wrapping; units and sign convention consistent with
  OffAxisHolo.
- **Open questions:** Is the conversion done in the slicer or before it? Which refractive-index model?

## F3: Camera video recording in a thread → T73, T93, T94, T95
- **Scheduled (2026-11-15):** camera live feed and recording are phase 9 of `TODO.md` (design T73).
- **Goal:** The camera records the printing process as video in a background thread.
- **Context:** Useful for illustration only, no value for production. Lowest priority.
- **Prerequisites:** T45 (camera capture only on request), T47.
- **Watch out for:** The camera must not be used by `measure()` at the same time (locking); the thread must
  stop cleanly on abort; file size (store video next to, not inside, the HDF5 file); timestamps to map
  frames to layers.
- **Open questions:** Frame rate, codec, storage location.

## F4: DHM reconstruction on the DHM PC and interplay of the two PCs → T71, T82–T87
- **Scheduled (2026-11-15):** phase 7 of `TODO.md`; reconstruction itself is OffAxisHolo (K-todos), transport and the DHM service are DHMConnect (DL-todos). See `docs/system/SOFTWARE_PLAN_OVERVIEW.md`.
- **Goal:** Holograms are reconstructed on the fly on the GPU of the PC that controls the DHM, using the
  OffAxisHolo library; the printing PC receives reconstructed data (phase, amplitude, derived values)
  instead of or in addition to the raw holograms.
- **Context:** The DHM is controlled by another PC. T47 already provides a generic method to store named
  DHM products with metadata; this is the receiving side of the interface.
- **Prerequisites:** T46, T47. Needs a separate concept session with input from the maintainer.
- **Watch out for:** Only the printing PC writes the experiment file (T42); transport (network share,
  socket, message queue), latency and what happens when the DHM PC is slow or offline; versioning of the
  reconstruction parameters; the DHM PC also orchestrates multiple captures (F5) and their alignment.
- **Open questions:** Transport protocol; which products are sent; who triggers a capture; where are raw
  holograms kept, and for how long?

## F5: Multiple holograms at shifted positions for speckle reduction → T85 (planning and capture)
- **Scheduled (2026-11-15):** capture planning is T85 here; registration and fusion moved to MIRA (MI-20–MI-31), group handling to DHMConnect (DL-B9). The open questions stay with T85 ("Decision:").
- **Goal:** Several holograms of the same structure are taken at slightly shifted stage positions, aligned
  and averaged after reconstruction to reduce speckle noise.
- **Context:** T46 stores the stage position of every capture and allows a list of capture offsets.
- **Prerequisites:** T46, F4 (reconstruction, alignment and averaging run on the DHM PC).
- **Watch out for:** The stage position is the reference for alignment; sub-pixel registration; the raw
  holograms may be deleted after reconstruction and averaging, but only after the result is stored;
  capture time per structure grows with the number of positions.
- **Open questions:** Number and pattern of positions; shift amplitude; which averaging (complex field or
  phase)?

## F6: DHM stitching for structures larger than the DHM field of view → T85 (planning and capture)
- **Scheduled (2026-11-15):** the raster is planned in T85 here; registration and stitching moved to MIRA (MI-20, MI-40–MI-42), group handling to DHMConnect (DL-B9).
- **Goal:** Structures larger than the DHM FOV (which is smaller than the production FOV) are captured as
  a grid of holograms and stitched, so that large structures can be evaluated.
- **Context:** Capture grid = structure size / (DHM FOV × (1 − overlap)); T46 provides positions per
  capture. Existing code to reuse: `tools/Stitch` and `aerobasic/programs/drawings/tile_manager.py`.
- **Prerequisites:** T46, F4.
- **Watch out for:** Overlap of 10–20 % for registration; phase offsets and tilt between tiles must be
  equalised before stitching; capture time and data volume grow with the square of the structure size;
  the stitched result and the tiles should both be stored.
- **Open questions:** Stitching on the DHM PC or offline? Required overlap?

## F7: Slicing, hatching and adaptive printing strategies (extension point → T81)
- **Scheduled (2026-11-15):** only the extension point (strategy name and parameters per structure) is scheduled as T81; the strategies stay here.
- **Goal:** The slicer offers several slicing and hatching strategies and adaptive printing (e.g. power
  or spacing adapted per layer or line).
- **Context:** Includes the open slicer roadmap items (formerly T40, N095): contour as polyline, tilted
  slicing, shell strategy (detailed in F12), experiment hierarchy, study framework, translator. T54 passes
  the voxel model to the hatching strategies; T31 enables power per layer and line.
- **Prerequisites:** T53, T54, T31.
- **Watch out for:** Strategies need a common interface (input: geometry + voxel model + laser
  parameters; output: toolpath IR); every strategy must be stored in the metadata to keep prints
  reproducible; compare strategies with the study framework.
- **Open questions:** Which strategies first? Which quality metric decides between them?

## F8: Dip-in as drop direction
- **Goal:** Besides drop direction UP and DOWN, the system supports dip-in lithography.
- **Context:** In dip-in the objective is immersed in the resin; interface detection, plane fitting and
  the z computation work differently. T43 documents all places that depend on the drop direction.
- **Prerequisites:** T43, T44.
- **Watch out for:** Different z sign and working distance; interface detection (focus/layer tools)
  sees the resin–substrate interface through the resin; zMax safety limits; objective-specific
  parameters in the config. There is no drop boundary in dip-in: the resin-drop outline check (T62) and
  its detection (F9) must be skipped.
- **Open questions:** Which objective? Which substrates?

## F9: Automatic detection of the resin-drop outline
- **Goal:** The outline of the resin drop is detected automatically (camera or DHM) instead of being
  entered as four edge points.
- **Context:** Maintainer decision 2026-10-01 (question on T62): for now the experiment areas are checked
  against an ellipse through the four edge points entered by hand; later the outline should be measured.
- **Prerequisites:** T62.
- **Watch out for:** For dip-in (F8) there is no drop boundary to detect, and touching the resin would
  destroy the setup, so no detection and no outline check there. Detection must not move the objective
  into the resin.
- **Open questions:** Which image source and magnification? How often is the outline measured (once per
  substrate, before every experiment)?

## F10: Rework the focus detection with known data
- **Goal:** A robust focus detection whose thresholds are justified by measured data.
- **Context:** Formerly T61 (N084, N010). The noise threshold `minDiffMax` in `tools/focus.py` was set to
  10 ad hoc, because noise gave values of 1.7–2.5. In practice artefacts, diffraction and bad focal spots
  caused wrong or missed detections. The maintainer will provide example scans; until then the current
  detection stays unchanged, because a change without data may make it worse (maintainer decision
  2026-10-01).
- **Prerequisites:** Example focus scans with known result (20x and 63x, with and without a real focus,
  with artefacts).
- **Watch out for:** Plane fitting and layer detection depend on it; compare old and new detection on the
  same data before switching; keep the old behaviour selectable.
- **Open questions:** Which examples are representative? Which failure is worse: a missed focus or a
  wrong one?

## F11: AeroBasic API and task handling with the A3200 manual
- **Goal:** The AeroBasic API is correct and complete for the commands in use, checked against the
  A3200 manual.
- **Context:** Formerly T32 (maintainer decision 2026-10-01: nothing is changed without the manual,
  because a wrong command can make the whole program run badly; the maintainer will provide the
  details). Items from `todo_notes.md`:
  - N029 `PROGRAM_ASSOCIATE` sends a wrong command syntax (`aerobasic/__init__.py`, about line 121).
  - N030 reading system parameters is not possible yet (`aerobasic/__init__.py`, about line 452).
  - N031 more compact program text (several variable declarations per line)
    (`aerobasic/programs/__init__.py`, about line 98).
  - N032 more metadata in the program header, e.g. experiment UUID, structure, layer, software version
    (`aerobasic/programs/__init__.py`, about line 102).
  - N033 check of modes such as `VELOCITY ON` and `ABSOLUTE` (`aerobasic/programs/__init__.py`, about
    line 146).
  - N044 IFOV setup: investigate the ramp types LINEAR, SINE, SCURVE (`programs/drawings/base.py`, about
    line 52); needs trials on the machine.
  - N045 IFOV: a justified threshold for the speed value F (`programs/drawings/base.py`, about line 137);
    needs trials on the machine.
  - N058 better choice of the task id (`devices/aerotech/__init__.py`, `run_program_as_task`; the second
    location `programs/drawings/layered_objects.py` was deleted with T259).
  - N073 `run_program_as_task`: the original author wanted to delete it; it is now the central way to
    print layers, so replace rather than delete (`devices/aerotech/__init__.py:159`).
  - N074 remove the previous program from the controller before loading the next one (bug of
    26.02.26) (`devices/aerotech/__init__.py:174`).
- **Prerequisites:** The A3200 manual pages for the commands concerned (from the maintainer).
- **Watch out for:** Every change needs a dummy-backend test and a check on the lab PC; golden programs
  change with the header (N032) and must be re-recorded deliberately; `FakeA3200Transport` has to learn
  every new command.
- **Open questions:** Which system parameters are needed (N030)? What was the symptom of the bug of
  26.02.26 (N074)?

## F12: Shell ("vector") printing in the slicer (extension point → T81)
- **Scheduled (2026-11-15):** only the extension point is scheduled as T81.
- **Goal:** A slicing strategy that first prints the outer shell of a part as continuous 3-D paths and
  then fills the inside with planar slices.
- **Context:** N068 "vector printing" (maintainer explanation 2026-10-01): the shell is written as one
  continuous 3-D line (e.g. a Bézier curve) in which every point also changes z, so no part of it lies
  at a constant height. Afterwards the space in between is filled by planar slicing. The number of outer
  shell layers is an argument. The shell applies in the axial and in the lateral direction. Part of the
  advanced slicing strategies (F7); the toolpath IR already has shell groups (`KIND_SHELL`), which
  `Model3D_Slicer` does not render yet.
- **Prerequisites:** F7, T54 (voxel size for the shell thickness), T31 (power per segment).
- **Watch out for:** Continuous z changes in IFOV mode (galvo plus z axis synchronisation); overlap
  between shell and planar infill; the drop direction decides the print order; time estimate for 3-D
  paths.
- **Open questions:** Which curve representation (Bézier, polyline with fine steps)? How is the shell
  thickness chosen (number of shells × voxel size)?

## F13: IFOV writing speed as a free parameter
- **Goal:** IFOV structures write with a chosen speed instead of the fixed objective speed.
- **Context:** Today IFOV programs write with `F=5` (63x) or `F=10` (20x) mm/s, because the coordination
  of stages and galvo works best at these speeds (maintainer decision 2026-10-01: keep it for IFOV; T35,
  T63). To be explored in detail later.
- **Prerequisites:** T35, T63, F11 (N045: F threshold).
- **Watch out for:** Programs need the speed in mm/s (a speed in µm/s is too large and the controller
  raises an error); the voxel size depends on the speed (T63).
- **Open questions:** Which speeds are stable in IFOV mode for each objective?

## F14: Camera offset in `System.zline`
- **Goal:** `System.zline` takes the camera offset into account itself (N071), instead of every caller adding
  `zCameraOffset` before and after the exposure.
- **Context:** From T36 (maintainer decision 2026-10-01: nothing may change the normal behaviour of the
  system or the plane fitting). `System.zline` is the exposure of the focus detection (`tools/focus.py`) and
  therefore of every plane fit, so the change was not made. N072 (global variables, no recompiling) was
  already done: the z-line program reads `$global[0..2]` and is loaded once per session.
- **Prerequisites:** F10 (focus detection reworked with known data), so that the change can be checked
  against measured focus scans.
- **Watch out for:** `Focus.zline` and the focal-point script both add the offset today; moving it must not
  apply it twice. The z-line is centred on z (z - dz/2 to z + dz/2).
- **Open questions:** Should the offset also be applied for dots (dz = 0)?

## F15: GUI for the whole system → T191–T199 (version 0)
- **Scheduled (2026-12-02):** version 0 is phase 12 of `TODO.md` (T191–T199), prepared by T183–T189 and T200,
  after the review of the colleague's GUI software and the GUI decisions GUI-E1–E11 (`Code/Output_Software/`).
  The open questions below are answered there: version 0 starts with offline planning (map + table), then run view,
  camera and device panels; one application that embeds the OffAxisHolo and MIRA views with a remote source, and
  nothing is computed on the Work-PC (GUI-E2).
- **Goal:** One application to define substrates, experiments and structures, see the layout, run
  and supervise prints, with live camera and DHM views.
- **Context:** Details follow separately from the maintainer. The core is prepared by T77, T80,
  T93–T97. The DHM analysis and live GUI is OffAxisHolo L0–L9, a pure observer (O9, 2026-11-18): the
  **operation of the DHM and the stage** (objective and parameter set, exposure, OPL scan, background,
  laser on / off, fringe contrast, snapshot — the former OffAxisHolo L6) belongs to this GUI.
- **Prerequisites:** T74, T96, T97; G3 decided 2026-11-18: PySide6 + pyqtgraph (same framework as the
  OffAxisHolo GUI); runner in a worker thread (P1).
- **Watch out for:** The GUI process must respect the single writer of `experiment.h5`; hardware
  stays the default backend; a GUI crash must not stop a running print uncontrolled.
- **Open questions:** Scope of the first version; one application with the DHM GUI or two.

## F16: Controller and operating mode `correct`
- **Goal:** A measured deviation changes the following layers: power or dose, z offset, local
  re-exposure, additional or skipped layer.
- **Context:** Masterplan phases P4 and P5. T88–T92 provide modes, targets, reports and the
  `Controller` protocol; `shadow` stores plans without applying them.
- **Prerequisites:** T91; a measured noise floor (N-study OffAxisHolo K13, speckle fusion MIRA MI-30);
  a process model from dose to in-situ phase to final height.
- **Watch out for:** Layer programs are built before the print today, so late generation per layer
  is needed; global corrections can use controller variables, local ones need a new layer program;
  over-exposure cannot be undone; every correction needs hard limits and a stop rule.
- **Open questions:** First demonstration structure and objective; comparison in the phase or in
  the height domain; does the print wait for the evaluation?

## F17: Dynamic slicing and hatching per structure
- **Goal:** Slicing and hatching adapt within a structure, for example to geometry or measured
  deviations.
- **Context:** Extension point T81; related to F7 and F12.
- **Prerequisites:** T78, T81, F7.
- **Watch out for:** Reproducibility: the algorithm, its version and parameters go into the metadata.
- **Open questions:** Which algorithms first, and which quality metric decides between them?

---

The entries F18–F37 come from the planning of the test print PTD-01 (2026-11-20 to 2026-11-25, design
`docs/design/TEST_PRINT_PTD01.md`). F18–F30 are improvements of **existing** code that were deliberately
kept out of PTD-01 (maintainer decision 2026-11-25: the PTD-01 implementation must not change existing
code); they were called improvement notes N1–N13 in the planning (renamed, because N-IDs are the code
markers of `todo_notes.md`). F31–F37 come from the open points of the PTD-01 concept, the import of the plan and
the decision session. **Every one of them must be discussed with the maintainer before it is scheduled.**

## F18: One shared IR → IFOV translation for `Model3D_Slicer` and `ParameterFieldStructure` (formerly N1)
- **Status:** to be discussed with the maintainer before scheduling.
- **Goal:** The translation toolpath IR → IFOV blocks (runs of equal power → `IFOV_PolyLines`/`IFOV_Lines`)
  exists once, used by `Model3D_Slicer.iterate_layers` (`aerobasic/programs/drawings/model3d.py`) and by
  `ParameterFieldStructure` (T137).
- **Context:** T137 duplicates about 40 lines on purpose. One place would hold power runs, block order and a
  future dwell after power changes (F28).
- **Prerequisites:** T137, T31.
- **Watch out for:** pure refactor; the golden programs must stay byte-identical (characterization tests).
- **Open questions:** When: right after PTD-01 or with the next slicer work (F7)?

## F19: Process-window table in the voxel database (formerly N2)
- **Status:** to be discussed with the maintainer before scheduling.
- **Goal:** A table `process_window` in the voxel database (material, objective, setup, velocity, P_th,
  P_dam + criterion in-situ/SEM, z0, plane-fit settings, source) and `ProcessCalibration.from_database()`,
  so that the calibration is queried like voxel sizes and materials are comparable.
- **Context:** PTD-01 stores the calibration as a JSON file (T140, design §7).
- **Prerequisites:** T53, T140, results of T149.
- **Watch out for:** schema migration (`voxel/migrations.py`); design addendum to `VOXEL_DATABASE.md`.
- **Open questions:** Which criterion is the default P_th (in-situ or SEM)? One row per print or per fit?

## F20: Store fitted voxel models in the voxel database (formerly N3)
- **Status:** to be discussed with the maintainer before scheduling.
- **Goal:** `VoxelFitModel`s (T150) are stored next to the raw measurements, versioned with their fit
  inputs; the fit model becomes the queried quantity, the raw points stay for refits.
- **Prerequisites:** T150, T151, same migration as F19.
- **Watch out for:** `DatabaseVoxelModel` interpolates raw points today; both must stay selectable.
- **Open questions:** Which model wins when raw points and a fit disagree?

## F21: Store the `BuildContext` of a run in the experiment file (formerly N4)
- **Status:** to be discussed with the maintainer before scheduling.
- **Goal:** The `BuildContext` (objective, setup, accelerations, drop direction, power range) is stored, e.g.
  under `/spec/build_context`, so that a factory can be re-evaluated offline exactly as in the lab.
- **Context:** Today only factory name and arguments are in `/spec`; PTD-01 avoids the need with pure
  builders (design §8).
- **Prerequisites:** T77.
- **Watch out for:** schema minor version of the experiment file; the power calibration object is not JSON.
- **Open questions:** Store the attenuator calibration too, or only its range?

## F22: One consistent way to pass the objective to IFOV structures (formerly N5)
- **Status:** to be discussed with the maintainer before scheduling.
- **Goal:** No silent 63x configuration in 20x experiments: either every IFOV structure takes `objective=`
  in its constructor, or `Experiment.build_programs()` passes it to `iterate_layers`.
- **Context:** `build_programs()` calls `iterate_layers(coordinate_system)` without objective
  (`experiment.py` ~l. 1469); `Model3D_Slicer`/`HeightMap_IFOV` store it, `IFOV_Lines`/`Rectangle*_IFOV` use
  the 63x default. Related: T114.
- **Prerequisites:** T114.
- **Watch out for:** touches every IFOV structure; golden files.
- **Open questions:** Constructor argument everywhere or experiment-provided?

## F23: Explicit velocity unit in `IFOV_Lines` (formerly N6)
- **Status:** to be discussed with the maintainer before scheduling.
- **Goal:** Replace the velocity unit guessing of `IFOV_Lines` (500–25000 → divided by 1000, "to be
  reworked") with explicit `velocity_mm_s` / `velocity_um_s`.
- **Prerequisites:** F13.
- **Watch out for:** API change of a widely used class; old scripts and stored `to_json()` data.
- **Open questions:** Deprecation period with a warning, or a hard switch?

## F24: Measured layer overhead per objective and loader (formerly N7)
- **Status:** to be discussed with the maintainer before scheduling.
- **Goal:** `layer_overhead_s` (fixed 5 s) is measured on the lab PC (program load, task start, z settle) per
  objective and loader and stored in the config, so that time estimates of many-layer structures are
  realistic (PTD-01: about 160 layers).
- **Prerequisites:** T28, T129; actual times of T149.
- **Watch out for:** the library loader with prefetch (T129) changes the overhead.
- **Open questions:** One value per objective, or a model (constant + per line)?

## F25: Slice planes on a global aligned grid in the slicer (formerly N8)
- **Status:** to be discussed with the maintainer before scheduling.
- **Goal:** An option in `aerobasic/slicer/slicing.py` to put slice planes on a global grid `k · Δz` instead
  of `z_min + z_epsilon`, so that several parts of one job share layers.
- **Context:** PTD-01 reaches the same inside its cell primitives without a slicer change (T138).
- **Watch out for:** the default must stay unchanged (golden files); tangential cuts at z_min.
- **Open questions:** Grid origin: the substrate (z = 0) or the job?
- **Note (2026-12-02, review of the colleague's IQprep, `Code/Output_Software/60_Physik_Vergleich.md` P9):** the
  colleague keeps z positions exact with `Decimal` (integer nm would do the same) and slices grey-scale height maps
  into embedded layers directly. Take both into account when this item is scheduled: grid positions as integer nm
  or `Decimal`, never accumulated floats.

## F26: Process-dependent material properties (formerly N9)
- **Status:** to be discussed with the maintainer before scheduling.
- **Goal:** A clear boundary material ↔ process: either material properties get optional objective/setup
  keys, or process data (thresholds) stay out of the registry explicitly (F19).
- **Prerequisites:** T75.
- **Open questions:** Which values are material properties and which are process properties?

## F27: Print order per structure (formerly N10)
- **Status:** to be discussed with the maintainer before scheduling.
- **Goal:** A per-structure option for the layer order (e.g. substrate side first for the 63x), to compare
  both orders for bridges and pillars.
- **Context:** DOWN always prints the highest layer first (PTD-01 decision D1, kept for PTD-01). Maintainer
  note 2026-11-25: the descending order relies on the viscous SZ2080; with other materials the print order
  may also change for the 63x, so the order may have to become a material (or structure) property, not a
  fixed property of the objective.
- **Watch out for:** restart and progress logic (`print_progress`, `reprint_layers`), the split parts of T125.
- **Open questions:** Only after the PTD-01 results of F2/F7?

## F28: Dwell after power changes in IFOV blocks (formerly N11)
- **Status:** to be discussed with the maintainer before scheduling.
- **Goal:** If the attenuator does not settle between `SET_POWER` and the first line (T148), an optional dwell
  after every power change in all IFOV structures, not only in the PTD-01 field structure.
- **Prerequisites:** T148 result; F18 (one place for it).
- **Open questions:** Fixed dwell or a dwell proportional to the power step?

## F29: Structure-specific metadata in the summary (formerly N12)
- **Status:** to be discussed with the maintainer before scheduling.
- **Goal:** A generic hook for structure-specific metadata (e.g. a cell table) in
  `/structures/<name>/metadata`, so that multi-parameter structures are visible in the summary.
- **Context:** The summary lists one power/hatch per structure; PTD-01 regenerates its cell table instead (T147).
- **Watch out for:** storage schema change.

## F30: Corner markers scaled to small experiments (formerly N13)
- **Status:** to be discussed with the maintainer before scheduling.
- **Goal:** Scale the default `CornerSpec` with the experiment area, or document a "small experiment" preset,
  because the default corners (300 × 50 × 7 µm) dominate the time of experiments with small structures.
- **Context:** PTD-01 sets a reduced `CornerSpec` explicitly (decision D2).
- **Watch out for:** a default change affects existing scripts and the corner detection.

## F31: Follow-up standard test prints PTD-02 … PTD-08
- **Status:** to be discussed with the maintainer before scheduling.
- **Goal:** The series of the PTD-01 concept, all with the same field format (50 × 50 µm, header, REF pad,
  metadata) and the `testprint` library: PTD-02 dose matrix P × v (P_th(v), dose exponent n); PTD-03
  resolution (pins/holes, Siemens star); PTD-04 hatching strategies; PTD-05 slicing and adaptive layers
  (z staircase, ramps, greyscale dose, shell + scaffold); PTD-06 mechanical limits (pillars Ø × height ×
  pitch, bridges up to 40 µm); PTD-07 dimensional accuracy (shrinkage, contour offset); PTD-08 optics
  validation (microlens, blazed prism, DOE grating).
- **Prerequisites:** phase 11 done; PTD-02 needs F13 (free IFOV speed).
- **Open questions:** Order of the follow-up prints; which ones are needed for the slicer work (F7, F17)?
- **Note 2026-11-25:** the effective nonlinearity n_eff of the voxel model is determined in the dose-matrix test (threshold over velocity, P_th ∝ v^(1/n)); the parameter tests of phase 11 use n_eff = 1 as placeholder (T156).

## F32: In-situ threshold detection from DHM phase time series
- **Status:** to be discussed with the maintainer before scheduling.
- **Goal:** Determine P_th (and microexplosions) in situ from the DHM phase of F0 (first row with Δφ > 0,
  phase/amplitude spikes), taken as a time series after the exposure (monomer diffusion changes the index
  over time). Would replace the development step between stage A and B. Not published in the literature
  reviewed: a research result of its own.
- **Prerequisites:** phase 7 (DHM service), T67, SEM reference data from T149.
- **Watch out for:** the line width at the threshold is below the lateral DHM resolution (≈ 240 nm); the phase
  of a 0.4 µm line is about 0.13 rad; calibrate against SEM.
- **Open questions:** Time points of the series; which signal defines the threshold?

## F33: PTD output for the material table
- **Status:** to be discussed with the maintainer before scheduling.
- **Goal:** Store the further results of the PTD-01 concept per material/objective/substrate/velocity:
  dynamic window DFW = (P_dam − P_th)/P_th, anisotropy w_x/w_y and w(θ), merge distance s_merge(P), proximity
  factor k_prox, hatch window (h/w)_min/max, layer window (Δz/l)_max(θ), overdose at crossings, L_max and
  AR_max, and two named working points "Fidelity" and "Robust" per material.
- **Prerequisites:** F19, F26, evaluation of T149.
- **Open questions:** Where do these values live (voxel database, material registry, own table)? How does the
  slicer use them (F7, F17)?

## F34: Line ends at the galvo reversal (laser gate or lead-in)
- **Status:** to be discussed with the maintainer before scheduling.
- **Goal:** Lines get a uniform dose up to their ends: either a laser gate (PSO) in the AeroBasic program, or
  lead-in/lead-out moves outside the cell with the laser off.
- **Context:** PTD-01 measures the line middle only (decision D12); F1 compares line end and middle.
- **Prerequisites:** F11 (A3200 manual), PTD-01 results of F1.
- **Open questions:** Does the controller offer PSO in IFOV mode?

## F35: Automatic recalibration rule
- **Status:** to be discussed with the maintainer before scheduling.
- **Goal:** When a new calibration changes P_th by more than a threshold (proposal 10 %), the chain proposes
  to rerun F1, F3 and F4 (coupled parameters).
- **Context:** PTD-01 documents the rule only (decision D14).
- **Prerequisites:** T146, F19.

## F36: Substrate anchoring by repeating the first slice, as a general slicer option
- **Status:** to be discussed with the maintainer before scheduling.
- **Goal:** Every sliced structure (`Model3D_Slicer`, `HeightMap_IFOV`, slicer pipeline) can repeat its first
  slice (the one at the interface, z = 0) downwards with its layer distance until an anchor depth (typically
  1–2 µm into the substrate) is reached, so that it bonds to the substrate.
- **Context:** Maintainer note 2026-11-25. Today structures are shifted down as a whole (e.g. `HeightMap_IFOV`
  `center.Z = −1 µm`), which also lowers the top. PTD-01 implements the repetition inside its cell primitive
  (T138, decision D15).
- **Prerequisites:** T138 (lab result of the PTD-01 anchoring), F25.
- **Watch out for:** golden files (only as an opt-in parameter, default off); voxel-aware first slice (T54:
  first slice half a voxel height inside the part); DOWN prints the anchor layers last.
- **Open questions:** Default depth per objective; dose of the anchor layers (same power or higher)?

## F37: One corner frame around all experiments of a substrate
- **Status:** to be discussed with the maintainer before scheduling.
- **Goal:** Instead of corner markers and a QR code per experiment, one continuous corner frame (rectangle)
  is printed around all experiments of a substrate (or of a chain), as a common frame of reference.
- **Context:** Maintainer note 2026-11-25 (PTD-01 decision D2): PTD-01 uses reduced corners with QR code per
  field experiment for now. With eight small field experiments the corners cost much of the time.
- **Prerequisites:** T52/T76 (`run_substrate`, substrate index), T118 (substrate layout); F30.
- **Watch out for:** plane fit mode `CORNERS` and the overview capture use the corners of each experiment;
  every experiment still needs its UUID traceable (QR per experiment or one index QR with positions);
  restart of a single experiment must find the frame; the frame must stay inside the resin drop.
- **Open questions:** One QR code for the frame plus the positions in `substrate.json`, or small QR codes per
  experiment inside the frame? Is the frame printed before the first experiment of the chain?

## F38: Layer programs in queue mode (`PROGRAM <task> BUFFEREDRUN`) (formerly T126)
- **Status:** parked 2026-11-26 in the todo review (maintainer): the library loader (T129) loads layers of any
  size in parts, so queue mode is not needed now. Reconsider if the library path reaches its limits (compile time,
  memory, gaps between parts).
- **Goal:** Layer programs run in queue mode instead of being compiled as a whole, so programs of any size run
  without a load limit.
- **Context:** the former T126 (follow-up of T125), kept verbatim below. T124 keeps an option that stores the
  whole-structure program only as a reference, for this mode.
- **Prerequisites:** T125, T129.
- **Watch out for:** queue starvation stops LINEAR moves in VELOCITY ON (dose peaks); no whole-layer `CRITICAL`;
  lab test first whether IFOV commands, `CRITICAL` and `$AO[...]` are allowed in queue mode.
- **Open questions:** Is queue mode needed at all once `.ogm` parts (T131) run robustly?
- **Former todo text:**

  - [ ] T126: Run layer programs in queue mode (`PROGRAM 1 BUFFEREDRUN`) instead of `PROGRAM LOAD` (follow-up of T125) [phase: B]
    - Priority: high
    - Size: M
    - Depends on: –
    - Background (maintainer research 2026-11-22, A3200 help 6.04 / library 6.4.5.5): `PROGRAM LOAD` compiles the
      whole file and keeps it resident; the knowledge base names 60 000–80 000 lines as the usual limit; "An out of
      memory error occurred." is ErrorCode 88 OutOfMemory (CoreLibrary, Windows side). Queue mode
      (`PROGRAM <task> BUFFEREDRUN <file>` sent from task 0, task state 9 while running, `QueueBufferSize` per task,
      `QueueStatus` bits 0x01 active / 0x02 empty / 0x04 full / 0x10 paused) runs programs of any size. Starvation
      stops LINEAR moves in VELOCITY ON (dose peaks). `LOOKAHEAD FAST` has no function since 6.01; a `CRITICAL`
      section over the whole layer may starve the Windows side that refills the queue. Open: whether IFOV commands,
      `CRITICAL` and `$AO[...]` are allowed in queue mode (lab test first).
    - Done when: layer programs run with `BUFFEREDRUN` (queue pre-filled, e.g. `PROGRAM PAUSE` as first line and
      `PROGRAM 1 START` once `QueueLineCount` ≥ 90 % of `QueueLineCapacity`; progress and end markers via `$global`;
      queue-empty events logged with time and line); generated programs without `LOOKAHEAD FAST` and without a
      whole-layer `CRITICAL START/END` (golden files updated deliberately); the dummy backend simulates
      `BUFFEREDRUN` and the queue status; the T125 split is kept only for the LOAD path or removed; lab check with the
      largest DOE layer (2.2 M lines, 78 MB) without load error and without queue-empty events.

## F39: Rebuild a spec from an experiment file without `/spec` (formerly T103)
- **Status:** parked 2026-11-26 in the todo review (maintainer).
- **Goal:** `ExperimentSpec.from_record(record)` rebuilds a spec from the metadata of an old experiment file.
- **Context:** the former T103 (follow-up of T77), kept verbatim below.
- **Prerequisites:** T77.
- **Watch out for:** factories become `drawing` geometries; the result is marked `reconstructed: true`.
- **Open questions:** Is it needed for old experiments at all?
- **Former todo text:**

  - [ ] T103: Rebuild a spec from an experiment file without `/spec` (follow-up of T77) [phase: 6]
    - Priority: low
    - Size: S
    - Depends on: T77
    - Done when:
      - `ExperimentSpec.from_record(record)` rebuilds a spec from `/metadata/experiment` and the structure
        `config`s of an experiment file 1.0 (or 1.1 without `/spec`), marked `reconstructed: true`; factories
        become `drawing` geometries (INFORMATION_MODEL.md §6.4);
      - a test rebuilds the spec of a dry-run file whose `/spec` was removed and compares the built structures.

## F40: Power switch check with the laser gated explicitly (`GALVO LASEROVERRIDE`)
- **Status:** idea of the maintainer, 2026-11-27 (during the redesign of T148).
- **Goal:** A variant of the T148 lines (`testprint/power_switch.PowerSwitchLines`) that switches the laser on
  and off explicitly with `GALVO LASEROVERRIDE A ON` / `OFF` around the power change and the dwell, instead of
  `GALVO LASEROVERRIDE A AUTO`; it separates the settling of the attenuator from the dose written while the
  line stands still.
- **Context:** with `AUTO` it is not documented whether the laser is on during a `DWELL`; T148 prints with
  `AUTO` and shows points at standstill as they come.
- **Prerequisites:** T148 result; the A3200 help on `GALVO LASEROVERRIDE` (on/off timing relative to buffered
  motion).
- **Open questions:** Is `GALVO LASEROVERRIDE` buffered with the motion or executed ahead of it like `$AO`?

## F41: No stage move before the setup block of a layer program
- **Status:** request of the maintainer, 2026-11-30 (during T176).
- **Goal:** A layer program (and every split part) starts with its setup block, not with a motion. The
  legacy line before the setup (e.g. `LINEAR X0.0000000000 Y19.0000000000` right after the `' Created on`
  comment) is left out when the program already moves to the same or a similar position after the
  setup block (absolute alignment of the experiment).
- **Context:** the line runs before the header's `IFOV OFF`; if an early end left IFOV on, it fails with
  task error 229, which is why `Experiment` and the probes first load the helper program `ifov_off.pgm`
  (T174/T178). Without the line the header's own `IFOV OFF` comes first, so the extra program load is no
  longer needed. T176 probes test with `early_end_probe.py --no-xy-line` whether the line plays a part in
  the early ends.
- **Prerequisites:** T176 result.
- **Watch out for:** find where the line is generated (structure start position vs. program header) and
  check that every structure family moves to its start after the setup; the golden programs change and
  must be re-recorded with approval; the program splitter copies the header into every part; when the
  helper `ifov_off.pgm` is dropped, a program that starts with a motion still needs it.
- **Open questions:** "similar line": same X/Y within which tolerance? Drop the line always, or only when
  the setup block moves the stage itself?

## F42: Measure the CPU load of the video recording and switch the format if needed (GUI-E6)
- **Status:** decision GUI-E6 of the maintainer, 2026-12-02: keep C2 (`mp4v` default, lossless `h5` opt-in) for T94;
  the measurement and a possible switch come later.
- **Goal:** Know the CPU load of the T94 recording on the Work-PC while a print runs and, if it disturbs printing,
  switch the default to `h5` (no encoding) or to a hardware encoder.
- **Context:** the Work-PC shows only 5 CPUs to Windows because of INtime. The colleague records with Qt
  `QMediaRecorder`, which can use a hardware encoder.
- **Prerequisites:** T94.
- **Watch out for:** the recording must not slow program loading or the controller link; measure dropped frames and
  disk rate (`h5` is large); `avc1` / QuickSync is checked in T94 already.
- **Open questions:** Which CPU load is acceptable during a print? Is a hardware encoder available on the Work-PC?

## F43: Exact lens profiles and one optics / material object for all height functions (follow-up of T190)
- **Status:** found in the review of the colleague's design software, 2026-12-02 (`Code/Output_Software/60_Physik_Vergleich.md` P7).
- **Goal:** Height functions (lens, Fresnel lens, grating, freeform) take one optics object (design wavelength,
  `n_structure` and `n_surround` from the material registry with their state) and offer exact profiles: the sag of a
  spherical surface instead of the paraxial phase, zone heights from λ / Δn, an optional quantisation to the slice
  grid.
- **Context:** the colleague's Deggsign computes these consistently (thin-element relation h = λ·φ / (2π·Δn), exact
  lens radius from the focal length and the index contrast). T190 fixes only the Fresnel zone height. The phase ↔
  height formulas belong to OffAxisHolo `fieldops` (K20); use them instead of a third copy.
- **Prerequisites:** T190, OffAxisHolo K20.
- **Watch out for:** golden files; the thin-element relation holds only for small slopes; the structure is printed in
  resin and used in another medium, so the optics object needs the medium of use, not of printing.
- **Open questions:** Which structures need exact profiles first? Medium of use per structure or per experiment?

## F44: Orientation test of the process camera and the DHM camera
- **Status:** request of the maintainer, 2026-12-02 (with GUI-E11).
- **Goal:** Know exactly how the image of the process camera (MatrixVision, Work-PC) and of the DHM camera (Basler,
  DHM-PC) are oriented against the stage frame of T183 and against each other: rotation angle, mirror, scale per
  axis, sign of each image axis.
- **Context:** the axis convention of 2026-12-02 is provisional; T183 contains only a short jog check and T189 the
  routine calibration of the process camera. This is a dedicated, documented test that both calibrations can be
  checked against later.
- **Prerequisites:** T183 (approved), T189; DHMConnect calibration (DL-B8) for the DHM side.
- **Watch out for:** one asymmetric target (e.g. a printed L mark with labelled arms) seen by both cameras; stage
  moves of known sign; camera ROI, binning and flip settings in the drivers (Koala, mvIMPACT) must be recorded, because
  they change the result; repeat after any camera or objective change.
- **Open questions:** Which target and objectives? Is the result stored as a calibration file or only documented?

## F45: Compensate tilt and rotation of the substrate surface (off by default)
- **Status:** request of the maintainer, 2026-12-02.
- **Goal:** The tilt of the substrate surface (from the layer test / plane fit) and its in-plane rotation (e.g. from
  the double corner, F1) can be compensated: the structure input (STL, height map or other source) is tilted and
  rotated by the same amount, so the structure stands perpendicular to the real surface. Off by default.
- **Context:** the plane fit (T44, `plane_fitting.py`) already measures the surface; today z follows the plane, but the
  structure itself is not tilted.
- **Prerequisites:** T44, T183 (frames), T184 (layout model); F1 for the rotation.
- **Watch out for:** tilting changes the slicing (layers no longer parallel to the structure base) — decide whether the
  model is rotated before slicing or the slice planes follow the surface; small angles only, with a hard limit; the
  applied transform is stored with the experiment; golden files unchanged while off.
- **Open questions:** Which tilt is large enough to compensate? Tilt only, or rotation as well in the first step?

## F46: Run the print runner in its own process
- **Status:** decided as a later step by the maintainer, 2026-12-05 (T191, S-G9).
- **Goal:** The `ExperimentRunner` runs in a separate process; the system GUI talks to it through the serialisable
  `RunControl` commands and `RunEvent`s. A GUI crash or restart never touches a running print; a restarted GUI
  attaches as observer.
- **Context:** version 0 runs the runner in a worker thread of the GUI process (`docs/design/SYSTEM_GUI.md` §5, §7);
  events and commands are JSON-serialisable already (GUI_READINESS P1).
- **Prerequisites:** T97, T195.
- **Watch out for:** single writer of `experiment.h5` stays the runner process; confirmation questions (R2 / R3)
  must reach a GUI that may attach later; the camera feed has one owner.
- **Open questions:** transport (local socket / ZeroMQ like DHMConnect); who starts the runner process.

## F47: Make the OPL scan robust and check it against Koala and the fringe visibility
- **Status:** noted by the maintainer, 2026-12-15, after the first lab run of the OPL scan from
  `mains/dhm_measurements.py` (T246). The scan works, but its result must be checked.
- **Goal:** The OPL motor position found by our scan is reliable and is the one that gives the best holograms by the
  criterion we use for good and bad holograms.
- **Context:** `nanofactorysystem/dhm/motorscan.py` (`shortScan` / `longScan` / `bisectMax`) moves the OPL motor and
  maximises an **intensity contrast**: `moveMotor` takes 5 images and uses (95 % − 5 % quantile) / 255 (corrected
  2026-12-15 during T247: the first-order weight `locateOrder` is commented out). This contrast does not isolate the
  fringes and depends on the exposure, a likely reason why **Koala and our function find different optima**; it is
  not known which one is right. The criterion for a good or bad hologram is the **fringe visibility** (modulation of the first order;
  the live view `mains/lab_checks/dhm_live.py`, T237, shows it). Used by `Experiment.opl_scan()` and by
  `take_dhm_measurements` when no OPL position is known (T246).
- **Prerequisites:** T237 (live view with fringe modulation), T246, T247 (OPL curve in the live view: contrast and
  modulation per motor position, CSV).
- **Watch out for:** the scan changes the exposure while it scans (`opt=True`), which can move the contrast maximum;
  a structure or the drop edge in the field changes the spectrum (scan on substrate only); the coherence length gives
  a narrow peak, so the step and the bisection limits (`dm`, `minm`, `minc`) decide whether the peak is found at all;
  the motor has a backlash; the result must be reproducible over several runs.
- **To do when scheduled:** record a full curve (motor position → first-order weight, fringe visibility, Koala's
  value) on the same field; compare the optimum of Koala, of `motorscan` and of the fringe visibility; decide the
  criterion; make the scan use it (with a fit of the peak instead of the bisection if needed) and report its
  uncertainty; store the curve with the OPL scan.
- **Open questions:** Is the fringe visibility the final criterion, or the reconstruction quality (phase noise on the
  substrate)? Which tolerance around the optimum is acceptable? Does the optimum depend on the objective and the
  sample (resin vs. air after development)?

## F48: Z-following slicing in the tpp_slicer and for general meshes
- **Status:** noted by the maintainer, 2026-12-19 (T266, decision Z1: height maps first, later the tpp_slicer and
  general use).
- **Goal:** `Model3D_Slicer` and the tpp_slicer pipeline print z-following layers (`docs/design/Z_FOLLOWING_SLICING.md`)
  for height maps and for meshes whose top surface is a height field.
- **Context:** The core `aerobasic/slicer/zfollow.py` (T271) is pure NumPy and works on a height field. The IR
  (`toolpath.PathElement`) already stores (M, 3) points, but z is dropped in the translator (`model3d.py` routes
  2-point infill to the 2D `IFOV_Lines`), in `IFOV_PolyLines` before T268, and in the stitched slicer
  (`stitching/slicer_tiles.clip_paths` keeps `[:, :2]`).
- **Prerequisites:** T271, T273, T275.
- **Watch out for:** the translator must route elements whose z is not constant to the 3D leaf; storage stores
  multi-vertex elements one HDF5 group each (needs a compact form for many polylines); the optimiser may reverse
  paths (Z lag) and must keep power runs together; the stitching cut must interpolate z at the cut point; a mesh
  top surface must be checked to be a height field (ray casting from above).
- **Open questions:** Which mesh structures need it? Is the expected height after each layer (T89 `LayerTarget`)
  built from `zfollow.expected_height_after`?

## F49: Power changes inside a layer
- **Status:** noted by the maintainer, 2026-12-19 (T266, decision Z3: one power per layer first).
- **Goal:** Inside a z-following layer, bulk parts are written with the bulk power and surface parts with the
  surface power.
- **Context:** Today a power change inside a program needs `WAIT MOVEDONE` before `$AO` (T265, T148): it stops the
  motion and can leave a mark. Grouping by power gives at most two IFOV blocks per layer (all bulk paths, then all
  surface paths); per vertex it would need position-synchronised analog output.
- **Prerequisites:** T148, T275, T276.
- **Watch out for:** the attenuator speed (T148); paths that cross from bulk to surface must be split.
- **Open questions:** Does the quality gain justify the extra blocks and stops?

## F50: Grayscale calibration of z-following layers
- **Status:** noted by the maintainer, 2026-12-19 (T266: the end goal of the z-following mode).
- **Goal:** The printed height matches the design height within a stated tolerance: the height error as a function
  of the top gap (t − last plane), the power and the slope is measured and corrects t before slicing.
- **Context:** Z-following layers (T273) have no voxel model on purpose. The in-situ DHM measures the height after
  every layer (T89 layer targets, T90 evaluation hook, MIRA `evaluate_layer`), which gives the data for a
  correction table.
- **Prerequisites:** T275, T276, T89, T90.
- **Watch out for:** dose accumulation depends on the gap and the order of the paths; the correction must not
  push a gap above Δ.
- **Open questions:** Correction per material and objective? How many calibration prints, and which patterns?
