# Z-following slicing for height maps (T266)

Status: draft 2026-12-19, waiting for maintainer approval. The maintainer's answers of 2026-12-19 are recorded in
§4 as decided; the three items marked **proposed** in §4 still need a confirmation.

Todo: T266 (design). Follow-ups: T267–T276 (phase 13 of `TODO.md`); later ideas F48–F50 (`future_todo.md`).
Maintainer instruction 2026-12-19: implement now, without waiting for the lab checks; the lab checks (§8) set the
defaults afterwards. After the lab comparison (T275), path-optimised hatching (T276) is designed and implemented.

The axis rule of 2026-12-02 applies: nothing in this document changes a convention, and the existing slicing modes
of `HeightMap_IFOV` (`uniform`, `adaptive`, `z_levels`) produce byte-identical programs.

## 1. Goal

A height map (e.g. a DOE whose gray values are 0.1 nm steps) is printed with few layers and without rounding every
pixel to a layer height. The idea is a simplified forerunner of grayscale lithography: no voxel model is needed,
the slicing distance is set by the operator.

- A **slicing distance** Δ is set (e.g. 0.35 µm). Every column of the structure is exposed at least once per Δ.
- Inside each band of height Δ, the layer **follows the surface**: where the design surface lies inside the band,
  the laser writes at the exact surface height, so a raster line moves in A, B **and Z** between its points while
  the laser stays on (no laser on – line – laser off per height level).
- Where no surface point lies inside the band (bulk), the layer is flat; layers without any surface point
  (socket, pure bulk) are written with a higher power.

The aim is speed: the number of layers is ⌈t_max / p⌉ (p ≈ Δ) whatever the number of distinct heights, instead of
t_max / dz with a small dz (`uniform`, height error ≤ dz/2) or one layer per distinct height (`adaptive`, refused
above 256 heights).

## 2. Current state (2026-12-19)

- DOE path: `drawings/height_map.py` `HeightMap_IFOV`, driven by `mains/main_PNG.py` (16-bit PNG, 0.1 nm per gray
  value, pixel 0.25 µm, slice 0.1 µm, socket slice 0.25 µm). Layers are boolean masks; every layer is one
  `IFOV_Lines` program (`RAPID A B` / `LINEAR A B`, fixed Z per layer) with one `power` for all layers, socket
  included. No unit tests of its own (only `test/integration/test_experiment_chain.py`, `test_gp01.py`).
- `IFOV_PolyLines` (one laser-on pass per path, A/B only) lives in `drawings/model3d.py`, which imports trimesh.
- Z in IFOV programs: `set_ifov_speeds` writes `ZF1` (1 mm/s) next to `F5`/`AF5`/`BF5` (63x). A move with A, B and Z
  together exists only in `dots/dot_rows_on_base.py`, with `IFOV OFF` and the laser off.
- Splitter (`aerobasic/programs/split.py`): a body is cut only in front of a laser-off `RAPID`/`LINEAR` that names
  every axis the body moves. A body that moves Z needs Z on every travel move.
- Power changes inside a program need `WAIT MOVEDONE` before `$AO` (T265, T148): slow, and they leave a stop mark.
- Program time estimate (`time_estimate.estimate_program_s`) does not recognise `F5`, `AF5`, `BF5`, `ZF1` (it only
  matches `F 5`), so IFOV programs are estimated at the 10 mm/s fallback instead of 5 mm/s at 63x (T267).
- Numbers are written with 10 decimals in mm: the Z resolution of the program text is not a limit.
- The slicer IR (`aerobasic/slicer/toolpath.py`) already stores (M, 3) points, but its translator, `IFOV_PolyLines`
  and the stitched slicer drop z. Not touched here (F48).

## 3. The rule

### 3.1 Terms

| Symbol | Parameter (`HeightMap_IFOV`) | Meaning |
|---|---|---|
| h(x, y) | `height_map` | design height above the socket top, µm |
| s | `top_offset` (default 0) | the top exposure lies this far below the design surface |
| t = h − s | – | height of the top exposure of a column |
| Δ | `slice_size` | slicing distance: largest unexposed height between two exposures of a column |
| g | `min_top_gap` (script value, e.g. 0.1 µm) | a plane exposure closer than g below the top of its column is skipped; the column gets its top exposure at t instead |
| p = Δ − g | – | pitch of the planes (**proposed**, Z5) |
| z_k = k · p | – | planes, k = 1 … K, relative to the socket top; z_0 = 0 is the socket top (or the bottom layer without a socket) |

### 3.2 Exposure of a column in layer k

```
t − z_k ≥ g                   → plane exposure at z_k (bulk, flat)
z_(k−1) + g ≤ t < z_k + g     → top exposure at z = t; the column is finished
t < z_(k−1) + g               → finished earlier: nothing (laser off)
```

The number of layers is K = ⌊(t_max − g) / p⌋ + 1 (the layer that finishes the highest column). Columns with t < g are not printed (**proposed**, Z5): their top
would be closer than g to the socket top, which is always exposed; the height error is < g.

Guarantees for every printed column (checked by tests, §9):

- the gap between consecutive exposures is p between planes and in [g, Δ) at the top: never more than Δ, and the
  top exposure is never closer than g to the exposure below it;
- the last exposure is at t (within the simplification tolerance, §6.3);
- inside layer k every z lies between min(z_k, z_(k−1) + g) and z_k + g: **one layer moves Z by less than
  max(p, g) < Δ** (by less than p when g ≤ p, i.e. g ≤ Δ/2).

### 3.3 Example

Δ = 0.35 µm, g = 0.10 µm → p = 0.25 µm, planes 0.25 / 0.50 / 0.75 / 1.00. **Bold** = the line follows the surface.

| column t | L1 (0.25) | L2 (0.50) | L3 (0.75) | L4 (1.00) | gaps |
|---|---|---|---|---|---|
| 0.08 | – | – | – | – | not printed (t < g) |
| 0.30 | **0.30** | – | – | – | 0.30 (plane 0.25 skipped: 0.05 < g) |
| 0.58 | 0.25 | **0.58** | – | – | 0.25, 0.33 (plane 0.50 skipped) |
| 0.62 | 0.25 | 0.50 | **0.62** | – | 0.25, 0.25, 0.12 |
| 1.00 | 0.25 | 0.50 | 0.75 | **1.00** | 0.25, 0.25, 0.25, 0.25 |

One raster line of layer L2, written as one laser-on path:

```
 z₂+g ┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈
 z₂   ━━━━━━━━━━━━╲                    ╱━━━━━━━━━━━   t − z₂ ≥ g: flat at z₂ (bulk)
                   ╲     z = t(s)     ╱
                    ╲________________╱                 z₁ + g ≤ t < z₂ + g: follows the surface
 z₁+g ┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈   t < z₁ + g: finished in L1 → the path ends
```

### 3.4 Power and speed per layer

- A layer that finishes at least one column is a **surface layer**: it uses `power` (and `surface_speed`, §6.5).
- A layer that finishes no column (socket, pure bulk below the lowest surface) is a **bulk layer**: it uses
  `bulk_power` (default: `power`). The socket keeps its own `socket_slice_size` / `socket_hatch_size`.
- One power per layer program (Z3); it is set in the program header as today, so no power change happens inside a
  program.
- That the voxel at `power` is long enough to bridge Δ is the responsibility of whoever sets the parameters
  (maintainer, 2026-12-19); the slicer does not check it.

## 4. Decisions

| ID | Question | Result | Status |
|---|---|---|---|
| Z1 | Where first | `HeightMap_IFOV` (DOE path); the core is a pure module, so the tpp_slicer and general meshes can use it later (F48) | decided 2026-12-19 |
| Z2 | Band rule | Clamped layers (§3.2): each layer follows the surface only inside its own band, so Z moves less than Δ per layer. The alternative, writing all bulk flat and then one top skin that follows the whole surface from the lowest to the highest point, needs Z excursions over the full structure height and was rejected ("no large z jumps") | decided 2026-12-19 |
| Z3 | Power | One power per layer (§3.4). Power changes inside a layer later (F49) | decided 2026-12-19 |
| Z4 | Steep transitions | Ramp while the slope is at most `max_slope`; above it the path is split (laser off, Z moves while travelling) | decided 2026-12-19 |
| Z5 | Minimum top gap | g = `min_top_gap`, a parameter of the script / experiment; a plane closer than g below the top is skipped and the column gets its top exposure at t (maintainer rule) | decided 2026-12-19 |
| Z5a | Plane pitch | p = Δ − g, so that no gap exceeds Δ. With p = Δ the top gap could reach Δ + g | **proposed** |
| Z5b | Columns with t < g | not printed (height error < g); the alternative writes them at t, closer than g above the socket top | **proposed** |
| Z6 | Top offset | s = `top_offset`, default 0 (no voxel values needed) | decided 2026-12-19 |
| Z7 | Print order | `serpentine` stays an option as today. The goal is path-optimised hatching (raster direction mixed continuously between x and y, contour-parallel paths, plane offsets per path, ordered by the time model): designed and implemented after the lab comparison T275 (T276) | decided 2026-12-19 |
| Z8 | Writing speed | A slower IFOV writing speed for surface layers is allowed as an option (`surface_speed`, default: the objective speed); its effect on quality is a question for T275/T276 | decided 2026-12-19 |
| Z9 | `max_slope` default | `"auto"` = Z speed / writing speed of the layer (63x: 1 / 5 = 0.2; 20x: 0.1), so the commanded Z speed never exceeds `ZF`; `None` = never split; a number = that slope. T275 sets the final value | **proposed** |
| Z10 | Order of work | implement now; the lab checks LZ-1…LZ-3 (§8) follow and set the defaults | decided 2026-12-19 |

## 5. Architecture

```
nanofactorysystem/aerobasic/
├── slicer/zfollow.py                 (new, T271) pure NumPy: planes, exposure per layer, line → paths, checks
├── programs/drawings/lines.py        IFOV_PolyLines moved here (T268), 3D vertices, optional writing speed
├── programs/drawings/model3d.py      re-exports IFOV_PolyLines (unchanged behaviour)
├── programs/drawings/height_map.py   slicing_mode="z_following" (T273)
nanofactorysystem/time_estimate.py    feed words (T267), Z-limited move time (T269)
mains/main_PNG.py                     settings (T274)
mains/lab_checks/z_follow_check.py    (new, T270) programs for LZ-1 / LZ-2
```

`IFOV_PolyLines` moves to `lines.py` so that `height_map.py` does not import trimesh through `model3d.py`.

Data flow:

```
PNG / ndarray ─► HeightMap_IFOV(slicing_mode="z_following")
                   │ t = h − s
                   ▼
                 zfollow.plan_planes ──► planes z_1 … z_K, pitch p
                   │ per layer k (computed on demand, not cached)
                   ▼
                 zfollow.layer_exposure ──► z per pixel (NaN = not in this layer), surface / bulk
                   │ per raster line (positions and pixel sampling as today)
                   ▼
                 zfollow.line_paths ──► paths [(s, z) …]: split above max_slope, simplified
                   ▼
                 IFOV_PolyLines (3D, power and speed of the layer) ──► one IFOV program per layer
                   ▼
                 split.py (cuts in front of RAPID A B Z) ──► controller
```

### 5.1 Core module `slicer/zfollow.py`

No IFOV, no I/O, units µm. Sketch (names final, bodies in T271):

```python
@dataclass(frozen=True)
class ZFollowParameters:
    slice_um: float                          # Δ
    min_top_gap_um: float                    # g, 0 ≤ g < Δ
    top_offset_um: float = 0.0               # s
    z_tolerance_um: float = 0.005            # vertical tolerance of the path simplification
    max_slope: float | None = None           # |dz/ds| above which a path is split; None = never

    @property
    def pitch_um(self) -> float: ...         # p = Δ − g

@dataclass(frozen=True)
class LayerExposure:
    index: int                               # k
    plane_um: float                          # z_k
    z_um: np.ndarray                         # exposure height per pixel, NaN = not exposed in this layer
    finishes: np.ndarray                     # bool per pixel: top exposure in this layer
    @property
    def is_surface(self) -> bool: ...        # any(finishes)

def top_heights(height_map_um, params) -> np.ndarray                  # t = h − s, NaN where t < g
def plan_planes(top_um, params) -> np.ndarray                         # z_1 … z_K
def layer_exposure(top_um, planes_um, k, params) -> LayerExposure
def line_paths(z_line_um, pitch_along_um, start_um, params) -> list[np.ndarray]   # (M, 2) [s, z]
def exposure_sequence(top_um, planes_um, params) -> list[np.ndarray]  # per column, for checks and tests
def expected_height_after(top_um, planes_um, k, params) -> np.ndarray # later: target after layer k (T89)
```

### 5.2 `HeightMap_IFOV`

```python
HeightMap_IFOV(...,
               slicing_mode="z_following",   # "uniform" (default) | "adaptive" | "z_following"
               slice_size=0.35,              # Δ in this mode
               min_top_gap=0.1,              # g, required in this mode (no silent default)
               top_offset=0.0,               # s
               power=0.25,                   # surface layers
               bulk_power=None,              # socket and bulk layers; None: power
               surface_speed=None,           # mm/s for surface layers; None: objective speed (Z8)
               z_tolerance=0.005,
               max_slope="auto")             # Z9
```

- `adaptive_slicing=True` stays accepted and means `slicing_mode="adaptive"`; stored specs without the new fields
  load unchanged; `to_json` stores the new fields.
- `layers()` keeps its tuples for the existing modes; z-following layers carry the plane, kind
  (`socket` / `bulk` / `surface`) and power; exposures are computed per layer when the program is built.
- `statistics()` adds per layer: kind, plane, z range, paths, vertices, program lines, splits, estimated time with
  the Z limit; and in total a comparison with `uniform` at `compare_slice_size` (default 0.1 µm).

### 5.3 3D paths in `IFOV_PolyLines`

- Vertices may be `Point3D`; their Z is relative to the reference point, like A/B. The program gets the absolute
  `Z = reference.Z + vertex.Z` on **every** `RAPID` and `LINEAR` of a path that has Z, so the splitter can cut in
  front of every path and a continuation starts at a defined Z.
- Paths of `Point2D` produce exactly today's lines (byte-identical; existing tests and golden programs unchanged).
- Optional `writing_speed_mm_s`: replaces the objective speed in `set_ifov_speeds` for this block (Z8); `ZF` stays.

Program of one path:

```
RAPID  A… B… Z…      ' laser off (GALVO LASEROVERRIDE A AUTO): the splitter may cut here
LINEAR A… B… Z…      ' laser on, Z follows the surface
LINEAR A… B… Z…
```

## 6. Path generation (T271)

### 6.1 Sampling

Raster positions, line direction, `origin`, `hatch_size` and nearest-pixel sampling across the lines are those of
`HeightMap_IFOV.raster_segments`. Along a line, every pixel becomes a vertex at its centre with its exposure z; a
run starts and ends at the pixel edges with the z of its first and last pixel (so a flat run covers the same length
as today's segment).

### 6.2 Steep transitions (Z4)

Between two neighbouring vertices with |Δz| / Δs > `max_slope` the path is split: it ends at the pixel edge, the
laser is off while Z moves, the next path starts at the same edge with the new z. Phase wraps of a DOE (large drops)
mostly end the path anyway, because the low side is finished earlier.

### 6.3 Simplification

Each path is simplified so that no vertical deviation exceeds `z_tolerance`: Douglas–Peucker on (s, z·K) with a
large K (e.g. 100), so the perpendicular distance equals the vertical distance; vectorised with
`shapely.simplify`. A flat run collapses to its two end points, i.e. to today's segment. The number of program
lines is reported by `statistics()` because it decides loading time and the number of split parts.

### 6.4 Direction

`hatching_direction`, `alternating_hatch` and `serpentine` work as today. With Z lag, lines written in opposite
directions shift opposite ways (§7); the lab comparison checks it, and T276 replaces the fixed directions.

### 6.5 Speed

Surface layers write with `surface_speed` when it is set, bulk and socket layers with the objective speed.

## 7. Risks

| Risk | How it shows up | Check | Countermeasure |
|---|---|---|---|
| The Z axis cannot follow (speed limit `ZF1`, servo bandwidth) | lagging or flattened profile | LZ-2 (Digital Scope) | `max_slope`, `surface_speed`, T276 (paths along iso-heights) |
| A B Z with IFOV on and laser on is refused or faults the axes (compare T171) | load error, axis fault | LZ-1, laser off | IFOV off tiles; stop |
| Dose seams: a column whose top is just above g over a plane gets one more exposure close below its top than its neighbour | periodic bumps along the iso-heights z_k + g | LZ-3 (DHM / AFM: error over t mod p) | g, plane offsets per path (T276), calibration (F50) |
| Program size: one line per vertex | many split parts, long loading | `statistics()` on the real DOE PNG (T274) | `z_tolerance`, directions (T276) |
| Z lag with serpentine | zigzag of the profile between lines | LZ-2 / LZ-3 | `serpentine=False`, lag compensation (T276) |
| No time is saved | statistics and measured run times | T274, T275 | stop if the effective speed falls below Δ_uniform / p of the writing speed |
| Regression of the existing modes | changed programs | characterisation tests T272, golden programs | the mode is opt-in |

## 8. Lab checks

Written by T270 (`mains/lab_checks/z_follow_check.py`, `docs/guides/LAB_TESTS.md`); run and evaluated in T275.

- **LZ-1 (laser off):** paths with A, B and Z together, with IFOV on and with IFOV off; the controller loads and runs
  them without an axis fault; the splitter cuts a long one.
- **LZ-2 (laser off, Digital Scope):** Z PositionCommand / PositionFeedback, A, B, X, Y PositionCommand while a line
  follows (a) ramps with slopes 0.05 – 1, (b) sine profiles with amplitudes 0.05 / 0.1 / 0.2 µm and periods
  2 / 5 / 10 / 20 / 50 µm, at the objective speed and at a lower speed. Result: amplitude ratio and lag per period,
  whether `ZF` limits a coordinated move → `max_slope`, `surface_speed`.
- **LZ-3 (print):** wedge, sine grating and DOE section, `uniform` 0.1 µm against `z_following` (Δ 0.35, g 0.1),
  measured with the DHM (and AFM if available): height error, seams at z_k + g, run time. Sets the defaults of
  `min_top_gap`, `z_tolerance` and `max_slope`.

## 9. Tests

Synthetic, without hardware, tolerances stated:

- `zfollow`: the example of §3.3 exactly; random maps (seeded, 0–2 µm, several Δ and g): every gap ≤ Δ + 1e-9, top
  gap ≥ g − 1e-9, last exposure = t ± `z_tolerance`, z range per layer < max(p, g) + 1e-9, K as in §3.2; a flat map gives
  two-vertex paths at constant z; a step above `max_slope` splits, below it ramps; simplification error ≤
  `z_tolerance`; columns with t < g get nothing.
- `IFOV_PolyLines`: 2D input byte-identical to before the move; 3D input has A, B and Z on every `RAPID`/`LINEAR`;
  `plan_split` cuts a long 3D program; `writing_speed_mm_s` changes `F`/`AF`/`BF` only.
- `HeightMap_IFOV`: characterisation tests of `uniform` / `adaptive` first (T272), unchanged afterwards; z-following
  layers, kinds and powers; JSON round trip incl. old JSON; dry run on the dummy backend.
- `time_estimate`: `F5`/`AF5`/`BF5`/`ZF1` parsed (T267); Z-limited moves (T269).

## 10. Later

- **T276** path-optimised hatching (after T275): raster direction as a continuous mix of x and y, contour-parallel
  paths where the surface is steep, plane offsets per path against seams, ordering with the time model incl. Z.
- **F48** the same mode in the tpp_slicer (height field → `ToolpathJob` with 3D elements; translator, storage,
  optimiser and stitching keep z) and for general meshes.
- **F49** power changes inside a layer.
- **F50** grayscale calibration: the height error as a function of the top gap and the power, measured with the
  DHM, corrects t before slicing (the end goal).
