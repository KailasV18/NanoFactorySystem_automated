# Z-following slicing for height maps (T266)

Status: approved 2026-12-19 (maintainer, in the session); Z5b decided the same day: columns lower than g are
printed (§4). Layer model corrected the same day (Z5a, Z12): planes k·Δ, tops in steps of s inside a layer, g
only against double exposure; contour-following paths for the tops (Z7, Z13, T276 brought forward).

Todo: T266 (design). Follow-ups: T267–T276 (phase 13 of `TODO.md`); later ideas F48–F50 (`future_todo.md`).
Maintainer instruction 2026-12-19: implement now, without waiting for the lab checks; the lab checks (§8) set the
defaults afterwards. After the lab comparison (T275), path-optimised hatching (T276) is designed and implemented.

The axis rule of 2026-12-02 applies: nothing in this document changes a convention, and the existing slicing modes
of `HeightMap_IFOV` (`uniform`, `adaptive`, `z_levels`) produce byte-identical programs.

## 1. Goal

A height map (e.g. a DOE whose gray values are 0.1 nm steps) is printed with few layers and without rounding every
pixel to a layer height. This is a simplified forerunner of grayscale lithography: no voxel model is needed, the
slicing distance is set by the operator.

- A **slicing distance** Δ is set (e.g. 0.35 µm): the planes are Δ apart, a 3.5 µm structure has 10 layers.
- Inside a layer the tops are written at their height in steps s (e.g. 0.05 µm, 7 levels in 0.35 µm): the path moves
  in A, B **and Z** while the laser stays on, Z moves at most Δ − s inside a layer.
- Bulk is written in flat planes. Socket, planes and tops use the same power and line distance (no separate bulk
  power, Z15); only the socket has its own slice and hatch.

Two methods share the same exposures and differ in which layer writes the top of a column (`z_method`):

- **`band`, slicing dependence:** a layer writes its plane and the tops that fall into its own band (0 … Δ − s above
  its plane).
- **`surface`, surface following:** all planes are written flat first; one last layer follows the height of every
  pixel over the whole structure height. Where a step is too steep, the path is split, or (option) the galvo stays
  in place while Z finishes the step.

Both need ⌊t_max / Δ⌋ layers above the socket, whatever the number of distinct heights, instead of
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

Corrected 2026-12-19 (maintainer): the planes lie Δ apart (not Δ − g), the tops lie in steps of s inside the layer,
and g only removes one double exposure. The first version (planes k·(Δ − g)) is replaced.

### 3.1 Terms

| Symbol | Parameter (`HeightMap_IFOV`) | Meaning |
|---|---|---|
| h(x, y) | `height_map` | design height above the socket top, µm |
| s_top | `top_offset` (default 0) | the top exposure lies this far below the design surface |
| s | `z_step` (script 0.05 µm; None = exact) | height step of the tops inside a layer; Δ is a whole multiple of s |
| t = round((h − s_top) / s) · s | – | height of the top exposure of a column |
| Δ | `slice_size` | slicing distance = layer height: the planes are Δ apart (3.5 µm → 10 layers on a socket) |
| g | `min_top_gap` (script 0.1 µm) | against double exposure only (§3.2) |
| z_k = k · Δ | – | plane of layer k, k = 0, 1, …, relative to the socket top; z_0 is the socket top (or the bottom plane without a socket) |
| j = ⌊t / Δ⌋, o = t − z_j | – | layer that holds the top of a column and the offset of the top above its plane, o ∈ {0, s, …, Δ − s} |

**Choosing g (maintainer, 2026-12-19).** g prevents a double polymerisation within g: everything closer than g to
the next exposure plane is not exposed twice. It does not shift the planes and is not subtracted from Δ.

### 3.2 Exposures of a column

A column is solid below its top, so it is exposed in every plane up to its top and once at its top:

```
plane z_k is exposed     for every k ≤ j, except k = j when 0 < o < g   (flat, bulk)
the top is exposed       at z = t, once, if o > 0                      (o = 0: the plane z_j is the top)
nothing above the top
```

Only the one plane right below the top is skipped, and only if the top lies less than g above it; all planes
below are written (connected polymerisation). Columns with 0 < t < g are printed once at t (Z5b: without a socket
no bottom plane under them, with a socket the socket top lies below them); `low_columns="skip"` leaves them out.

Guarantees for every printed column (checked by tests, §9): consecutive exposures are at least g and less than
Δ + g apart (Δ between planes; Δ + o where the plane below the top is skipped); the last exposure is at t; with s
set every top is a multiple of s.

### 3.3 Which layer writes the top

Every layer k is written as two programs: first the flat plane (`bulk`), then the tops (`surface`).

| | layer k (k = 0 … K − 1) | power |
|---|---|---|
| `band` | plane z_k for the columns with j > k, or j = k and not skipped; then the tops of the columns with j = k, at z_k + o | `power` (plane and tops) |
| `surface` | plane z_k as in `band`; only the last layer writes tops: every top of the structure | as `band` |

K = ⌊t_max / Δ⌋ + 1 for both methods (layer 0 is the socket top). Z range of the tops of a `band` layer: 0 … Δ − s
above its plane (0.30 µm, at most Δ / s = 7 levels with Δ = 0.35, s = 0.05). `surface`: one top layer that spans the
whole height of the map.

### 3.4 Example

Δ = 0.35 µm, g = 0.10 µm, s = 0.05 µm, planes 0 / 0.35 / 0.70. **Bold** = top exposure.

| column h | t | layer 0 (0) | layer 1 (0.35) | layer 2 (0.70) | exposures |
|---|---|---|---|---|---|
| 0.04 | 0.05 | **0.05** (plane skipped) | – | – | 0.05 |
| 0.30 | 0.30 | 0, **0.30** | – | – | 0, 0.30 |
| 0.38 | 0.40 | 0 | **0.40** (plane 0.35 skipped: 0.05 < g) | – | 0, 0.40 |
| 0.62 | 0.60 | 0 | 0.35, **0.60** | – | 0, 0.35, 0.60 |
| 1.00 | 1.00 | 0 | 0.35 | 0.70, **1.00** | 0, 0.35, 0.70, 1.00 |
| 0.70 | 0.70 | 0 | 0.35 | **0.70** (the plane is the top) | 0, 0.35, 0.70 |

`surface`: the same exposures; layers 0 and 1 write only planes, layer 2 its plane and then every top (0.05, 0.30,
0.40, 0.60, 1.00) in one pass.

### 3.5 Power, speed and line distance per sub-layer

- `surface` sub-layers (tops) use `power` and `surface_speed` (§6.5), and the paths of `path_mode` (§6.6).
- `bulk` sub-layers (planes) and the socket use the same `power`; the planes use `hatch_size` as line distance, the
  socket keeps `socket_slice_size` / `socket_hatch_size` (Z15: no bulk power, no bulk hatch; a bulk written
  differently from the tops would need more layers, because bulk and the top layer get in each other's way).
- One power per program (Z3), set in the program header: no power change inside a program.
- That the voxel at `power` is long enough to bridge the gaps is the operator's responsibility; the slicer does not
  check it.

## 4. Decisions

| ID | Question | Result | Status |
|---|---|---|---|
| Z1 | Where first | `HeightMap_IFOV` (DOE path); the core is a pure module, so the tpp_slicer and general meshes can use it later (F48) | decided 2026-12-19 |
| Z2 | Method | Both: `z_method="band"` (slicing dependence: a layer writes the tops inside its band) and `z_method="surface"` (surface following: flat planes, then one layer with every top) | decided 2026-12-19 |
| Z3 | Power | One power per layer (§3.5). Power changes inside a layer later (F49) | decided 2026-12-19 |
| Z4 | Steep transitions | Ramp while the slope is at most `max_slope`; above it `steep_mode` decides (Z11) | decided 2026-12-19 |
| Z5 | Minimum top gap | g = `min_top_gap` from the script; only against double exposure: the one plane less than g below a top is skipped for that column, every plane below stays (§3.2) | decided 2026-12-19, corrected the same day |
| Z5a | Plane pitch | Δ: the planes are k·Δ (the first version used Δ − g; replaced, maintainer 2026-12-19) | decided 2026-12-19 |
| Z12 | Height step of the tops | `z_step` s (script 0.05 µm): the tops are rounded to multiples of s, at most Δ / s levels per layer; Δ must be a whole multiple of s; None = exact heights | decided 2026-12-19 |
| Z5b | Columns with t < g | printed once at t (default `low_columns="print"`; no bottom layer under them without a socket); `"skip"` leaves them out | decided 2026-12-19 |
| Z6 | Top offset | s = `top_offset`, default 0 (no voxel values needed) | decided 2026-12-19 |
| Z7 | Print order | brought forward (maintainer 2026-12-19): contour-following paths for the tops (Z13, §6.6) before T275; `serpentine` stays for the raster; plane offsets per path and ordering by the full time model stay later (T276) | decided 2026-12-19 |
| Z13 | Paths of the tops | `path_mode="contour"` (script default): a walk visits every grid point once, along the border of the area still to write (fewer laser switchings, short jumps); `"raster"` (library default) keeps the raster lines | decided 2026-12-19 |
| Z14 | Line distance of the planes | `hatch_size`, as the tops (the `bulk_hatch` of 2026-12-19 is removed, Z15) | decided 2026-12-19, revised 2026-12-20 |
| Z15 | Bulk power | none: socket, planes and tops are written with the same `power`; `bulk_power` and `bulk_hatch` are removed (maintainer 2026-12-20). The socket keeps its own slice and hatch | decided 2026-12-20 |
| Z16 | Paths of the planes | `plane_path_mode`: `"auto"` (script default: per plane the faster of raster and cells), `"cells"`, `"raster"` (library default), `"contour"` (always selectable); socket stays raster (`PATH_OPTIMIZED_HATCHING.md`, P1/P2) | decided 2026-12-20 |
| Z8 | Writing speed | A slower IFOV writing speed for surface layers is allowed as an option (`surface_speed`, default: the objective speed) | decided 2026-12-19 |
| Z9 | `max_slope` default | `"auto"` = Z speed / writing speed of the layer (63x: 1 / 5 = 0.2; 20x: 0.1), so the commanded Z speed never exceeds `ZF`; `None` = never split; a number = that slope | decided 2026-12-19 |
| Z10 | Order of work | implement now; the lab checks LZ-1…LZ-3 (§8) follow and set the defaults | decided 2026-12-19 |
| Z11 | Above `max_slope` | `steep_mode="split"` (default): the path ends, Z moves with the laser off, the next path starts at the same edge; `"hold"`: the galvo stays at the pixel edge and Z finishes the step with the laser on (the maintainer's "stay in one place"; extra dose at that edge) | decided 2026-12-19 |

## 5. Architecture

```
nanofactorysystem/aerobasic/
├── slicer/zfollow.py                 (new, T271) pure NumPy: planes, exposures per layer, line → paths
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
PNG / ndarray ─► HeightMap_IFOV(slicing_mode="z_following", z_method=…)
                   │ t = h − s
                   ▼
                 zfollow.layer_count ──► K (planes z_k = k·Δ)
                   │ per layer k (computed on demand, not cached)
                   ▼
                 zfollow.layer_exposure ──► z per pixel (NaN = not in this layer), writes a top or not
                   │ per raster line (positions and pixel sampling as today)
                   ▼
                 zfollow.line_paths ──► paths [(s, z) …]: ramps, split / hold above max_slope, simplified
                   ▼
                 IFOV_PolyLines (3D, power and speed of the layer) ──► one IFOV program per layer
                   ▼
                 split.py (cuts in front of RAPID A B Z) ──► controller
```

### 5.1 Core module `slicer/zfollow.py`

No IFOV, no I/O, units µm:

```python
@dataclass(frozen=True)
class ZFollowParameters:
    slice_um: float                          # Δ
    min_top_gap_um: float                    # g, 0 ≤ g < Δ
    z_step_um: float | None = None           # s; Δ a whole multiple of s
    method: str = "band"                     # "band" | "surface"
    top_offset_um: float = 0.0               # s_top
    z_tolerance_um: float = 0.005            # vertical tolerance of the raster path simplification
    max_slope: float | None = None           # |dz/ds| above which steep_mode applies; None = never
    steep_mode: str = "split"                # "split" | "hold"
    low_columns: str = "print"               # "print" | "skip" (Z5b)
    # pitch_um = Δ, levels_per_layer = Δ / s

@dataclass(frozen=True)
class LayerExposure:
    index: int                               # k (0 … K − 1)
    plane_um: float                          # z_k = k·Δ
    plane: np.ndarray                        # bool per pixel: exposed flat in the plane
    top_um: np.ndarray                       # top height per pixel, NaN = no top in this layer
    # tops, is_surface, mask = plane | tops

def top_heights(height_map_um, params) -> np.ndarray                  # t, rounded to s, NaN where not printed
def finishing_layer(top_um, params) -> np.ndarray                     # j = ⌊t / Δ⌋ (−1: not printed)
def plane_skipped(top_um, params) -> np.ndarray                       # 0 < o < g
def layer_count(top_um, params) -> int                                # K
def layer_exposure(top_um, k, params) -> LayerExposure
def column_exposures(t, params) -> list[float]                        # scalar reference of §3.2
def expected_height_after(top_um, k, params) -> np.ndarray            # target after layer k (T89)
def layer_paths(z_lines_um, …) / line_paths(…)                        # raster lines → 3D paths (§6.1–6.3)
```

`slicer/contour_paths.py` (T276, §6.6): `walk_paths(z_um, pitch_uv, max_slope, start_uv) -> SubLayerPaths`
(vertices [u, v, z], offsets), `merge_straight_runs`.

### 5.2 `HeightMap_IFOV`

```python
HeightMap_IFOV(...,
               slicing_mode="z_following",   # "uniform" (default) | "adaptive" | "z_following"
               z_method="band",              # "band" | "surface"
               slice_size=0.35,              # Δ in this mode
               min_top_gap=0.1,              # g, required in this mode (no silent default)
               z_step=0.05,                  # s (Z12); None: exact heights
               path_mode="contour",          # Z13; library default "raster"
               plane_path_mode="auto",       # Z16; library default "raster"
               top_offset=0.0,               # s
               power=0.25,                   # socket, planes and tops (Z15)
               surface_speed=None,           # mm/s for surface layers; None: objective speed (Z8)
               z_tolerance=0.005,
               max_slope="auto",             # Z9
               steep_mode="split",           # Z11
               low_columns="print")          # Z5b
```

- `adaptive_slicing=True` stays accepted and means `slicing_mode="adaptive"`; stored specs without the new fields
  load unchanged; `to_json` stores the new fields.
- `layers()` keeps its tuples for every mode: (kind, z, mask) with kind `socket` / `structure` for the existing
  modes and `socket` / `bulk` / `surface` for z-following sub-layers (bulk: the plane of layer k, mask = pixels in
  the plane; surface: the tops of layer k, mask = pixels whose top it writes; z = the plane). Layer 0 has no bulk
  sub-layer on a socket.
  Exposure heights are computed per layer when the program is built.
- `statistics()` adds per layer the kind, plane, z range, paths, vertices and the time with the Z limit
  (`time_s`, every move at least |dz| / `ZF`); in total `vertices`, `surface_layers` and `uniform_comparison`
  (uniform slicing at `compare_slice_size`, default 0.1 µm, same socket: layers, length, time, `time_ratio`).
- Socket and bulk sub-layers are flat `IFOV_Lines` programs (at `power`, planes at `hatch_size`); only
  surface sub-layers are 3D `IFOV_PolyLines` programs (raster or contour paths). Without a socket the bottom plane
  at z = 0 is the bulk sub-layer of layer 0.
- `height_map.py` imports `slicer.zfollow` only in this mode (the `slicer` package loads trimesh and shapely).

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

### 6.2 Steep transitions (Z4, Z11)

Between two neighbouring vertices with |Δz| / Δs > `max_slope`:

- `split`: the path ends at the pixel edge with the z of the left pixel, Z moves while the laser is off, the next
  path starts at the same edge with the z of the right pixel. Phase wraps of a DOE (large drops) mostly end the path
  anyway with `band`, because the low side is finished earlier.
- `hold`: the path keeps the laser on and gets two vertices at the pixel edge, one with each z: the galvo stands
  still while Z moves.

### 6.3 Simplification

Each path is simplified so that no vertical deviation exceeds `z_tolerance`: Douglas–Peucker with the vertical
distance to the chord (`zfollow.simplify_path`, NumPy, no shapely). A flat run collapses to its two end points, i.e.
to today's segment. `hold` steps are kept. The number of program lines is
reported by `statistics()` because it decides loading time and the number of split parts.

### 6.4 Direction

`hatching_direction`, `alternating_hatch` and `serpentine` work as today. With Z lag, lines written in opposite
directions shift opposite ways (§7); the lab comparison checks it, and T276 replaces the fixed directions.

### 6.5 Speed

Surface layers write with `surface_speed` when it is set, bulk and socket layers with the objective speed.

### 6.6 Contour-following paths (`path_mode="contour"`, T276 brought forward)

The tops of a surface sub-layer lie in narrow bands of equal height (e.g. the zones of a DOE, often 1–3 pixels wide
per level). A raster line crosses them and switches the laser at every crossing. Instead, the map of the
sub-layer is sampled on a grid of the hatch distance and every grid point with a top is visited exactly once by a
walk (`slicer/contour_paths.walk_paths`):

- next point: a free 8-neighbour, preferring the same height, then the neighbour with the fewest free neighbours
  (Warnsdorff's rule: the walk hugs the border of the area still to write, so it runs parallel to the contours and a
  narrow band is written in one go), then a straight step, then the current direction;
- a step to another height stays laser-on (Z ramp) if |dz| / step ≤ `max_slope` ("auto": Z speed / writing
  speed; one level of 0.05 µm over 0.25 µm is a slope of 0.2 = the 63x limit), else the path ends (`split`;
  `steep_mode="hold"` does not apply here);
- when no neighbour is left, the next path starts at the nearest free point (laser off; equal distances: the
  smallest grid index), found by a search over blocks of 8 × 8 points that skips empty blocks;
- straight runs become one move; a single point a short line across its cell.
- the walk is compiled with Numba (T282; a 2048 µm map at 0.25 µm has 64 M grid points); without Numba the
  same code runs as plain Python, correct but slow (a warning is logged).

So no grid point is written twice and none is left out (checked by tests), the laser stays on along long paths and
the jumps are short. Rejected on the way: offset contours of the distance transform (Euclidean or chessboard rings)
traced as region borders: in bands one or two pixels wide they left gaps or traced both edges (up to 1.9 × the
needed length).

## 7. Risks

| Risk | How it shows up | Check | Countermeasure |
|---|---|---|---|
| The Z axis cannot follow (speed limit `ZF1`, servo bandwidth) | lagging or flattened profile | LZ-2 (Digital Scope) | `max_slope`, `surface_speed`, T276 (paths along iso-heights) |
| A B Z with IFOV on and laser on is refused or faults the axes (compare T171) | load error, axis fault | LZ-1, laser off | IFOV off tiles; stop |
| Dose seams: neighbouring columns whose tops lie on either side of a plane get different gaps | periodic bumps along the iso-heights z_k + g | LZ-3 (DHM / AFM: error over t mod Δ) | g, plane offsets per path (T276), calibration (F50) |
| `surface`: one layer spans the whole height; low tops are written after higher planes | larger Z travel, possibly writing through material already cured above the focus | LZ-3, both methods | `band` |
| `hold`: the galvo stands still with the laser on | over-exposed dots or bubbles at the steps | LZ-3 | `split` (default) |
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
  2 / 5 / 10 / 20 / 50 µm, at the objective speed and at a lower speed, (c) one `hold` step. Result: amplitude ratio
  and lag per period, whether `ZF` limits a coordinated move → `max_slope`, `surface_speed`.
- **LZ-3 (print):** wedge, sine grating and DOE section, `uniform` 0.1 µm against `band` and `surface` (Δ 0.35,
  g 0.1), measured with the DHM (and AFM if available): height error, seams at z_k + g, run time. Sets the defaults
  of `min_top_gap`, `z_tolerance`, `max_slope` and `steep_mode`.

## 9. Tests

Synthetic, without hardware, tolerances stated:

- `zfollow`: the example of §3.4 exactly for both methods; a 3.5 µm column has planes 0 … 3.50 (10 layers on a
  socket); random maps (seeded, 0–2 µm, several Δ, g and s), both methods: the exposures per column equal the scalar
  rule `column_exposures`, gaps in [g, Δ + g), last exposure = t, tops multiples of s, tops of a `band` layer within
  0 … Δ − s of its plane, K as in §3.3, the same exposures in both methods; raster paths as before; columns below g.
- `contour_paths`: every grid point written exactly once at its height (straight runs expanded), laser-on steps
  within `max_slope`, a flat disc in ≤ 3 paths, far fewer paths than raster segments.
- `IFOV_PolyLines`: 2D input byte-identical to before the move; 3D input has A, B and Z on every `RAPID`/`LINEAR`;
  `plan_split` cuts a long 3D program; `writing_speed_mm_s` changes `F`/`AF`/`BF` only.
- `HeightMap_IFOV`: characterisation tests of `uniform` / `adaptive` first (T272), unchanged afterwards; z-following
  layers, kinds and powers for both methods; JSON round trip incl. old JSON; dry run on the dummy backend.
- `time_estimate`: `F5`/`AF5`/`BF5`/`ZF1` parsed (T267); Z-limited moves (T269).

## 9a. First numbers (T274, synthetic DOE)

The DOE PNG of `main_PNG.py` is only on the lab PC, so T274 used a synthetic kinoform with the same settings: Fresnel
lens f = 500 µm, λ = 0.675 µm, zone height 1.298 µm (n = 1.52), 0.1 nm per gray value, pixel 0.25 µm, socket 3 µm at
0.25 µm, lines along y at 63x. `statistics()` time = length / speed with every move at least |dz| / `ZF`, **without
jumps between paths and without layer overhead**.

| 200 × 200 µm (800 × 800 px) | layers above socket | structure time | program lines (structure) |
|---|---|---|---|
| uniform 0.1 µm | 13 | 3.49 min | 601 k |
| `band`, `max_slope="auto"` (0.2), `split` | 5 | 1.45 min | 893 k |
| `band`, `hold` | 5 | 1.78 min | 893 k |
| `band`, `max_slope=None` | 5 | 1.55 min | 578 k |
| `surface`, `max_slope="auto"` | 5 | 1.45 min | 811 k |
| `surface`, `max_slope=None` | 5 | 1.55 min | 332 k |

(50 × 50 µm: 0.24 → 0.10 min.) The socket (6.9 min) is not changed by the mode.

- The structure writes about 2.4 × faster. The saving is real only if jumps do not eat it: with `split`, the outer
  zones (slope up to 0.39 > 0.2) split at almost every pixel, so the number of paths and jumps grows; the time
  above does not count them. LZ-2 decides whether a larger `max_slope` is possible; T276 (paths along iso-heights)
  removes the cause.
- With the jumps (T279; same move model as `estimate_program_s`, checked layer by layer against it), whole
  structure incl. the 3 µm socket, 200 × 200 µm: uniform 0.1 µm 13.8 min (3.4 min of it jumps); `band` 9.95 min
  (1.6 min jumps), `band` with `max_slope=None` 9.7 min, `band` with `hold` 9.95 min, `surface` 10.3 min. So
  z-following saves about 28 % of the whole print here even with the extra jumps of `split`; uniform slicing
  jumps more because it writes 13 instead of 5 layers above the socket.
- Building the paths was slow: `statistics()` took 30–110 s for 800 × 800 px (one `Point3D` per vertex). T277
  builds a whole layer at once (`zfollow.layer_paths`: all raster lines in one array with NaN separators, Douglas–
  Peucker for all sections per recursion level, vectorised serpentine, `IFOV_PolyLines.from_vertex_array`), in
  blocks of `RASTER_BLOCK_PIXELS` so memory stays below 1 GB. Same program text (golden cases). Now: 800 × 800 px
  statistics 1.8 s, programs 2.5 s; 2000 × 2000 px (500 µm) statistics 13 s, programs 33 s (uniform 0.1 µm: 29 s
  and 85 s); there the structure takes 52 instead of 65 min including the socket.

### Numbers after the correction (2026-12-19, same synthetic DOE, zone height 1 µm here)

Δ 0.35, g 0.1, s 0.05, 3 µm socket (13 layers), whole print incl. jumps (`statistics()`):

| | 200 µm (800 px) | 500 µm (2000 px) |
|---|---|---|
| uniform 0.1 µm | 11.1 min | 69.2 min |
| `band`, raster tops | 9.3 min | 56.5 min |
| `band`, contour tops | 8.4 min | 51.5 min |

Tops of the 500 µm DOE: raster 352 k paths, 336 s jumps; contour 101 k paths, 26 s jumps (the written length is the
same, it is set by the area). The rest is socket and planes: `socket_hatch_size` is the lever there (planes use
`hatch_size`, Z15). `statistics()` took 42 s (raster) / 73 s (contour) for 2000 × 2000 px incl. the uniform
comparison before T282.

### Real DOE (T278)

`surface_16bit.png` of `main_PNG.py`: 8192 × 8192 px of 0.25 µm (2048 µm), heights up to 5.99 µm, socket 3 µm
(13 layers of 0.25 µm, hatch 0.25 µm), Δ 0.35, s 0.05, g 0.1, contour tops, one power (Z15). Computed with
`statistics()` (writing at the objective speed, every move at least |dz| / `ZF`, jumps at the writing speed, without
layer overhead and without the axis exercise). `band`/auto was run on the lab PC (2026-12-20, same numbers: 48
layers, 1732.6 min); all four cases were computed on the same PNG on the development PC after T282.

| | layers (surface) | total | socket | planes write + jumps | tops write + jumps | program lines (max / layer) | parts at 80 k / 500 k lines | top paths |
|---|---|---|---|---|---|---|---|---|
| uniform 0.1 µm | 73 | 66.5 h | – | – | – | – | – | – |
| `band`, `max_slope` auto | 48 (18) | 28.9 h | 12.1 h | 7.5 + 7.5 h | 0.8 + 1.0 h | 91.7 M (6.0 M) | 1177 / 215 | 17.1 M |
| `band`, `max_slope` None | 48 (18) | 28.8 h | 12.1 h | 7.5 + 7.5 h | 1.2 + 0.6 h | 83.1 M (5.7 M) | 1070 / 196 | 7.5 M |
| `surface`, `max_slope` auto | 31 (1) | 29.6 h | 12.1 h | 7.5 + 7.5 h | 0.8 + 1.7 h | 92.5 M (59.1 M) | 1178 / 207 | 17.8 M |
| `surface`, `max_slope` None | 31 (1) | 29.6 h | 12.1 h | 7.5 + 7.5 h | 2.4 + 0.2 h | 81.2 M (47.8 M) | 1037 / 184 | 1.3 M |

Findings:

- z-following needs 43 % of the uniform time; the four variants differ by less than 1 h. The tops are only 6 % of the
  time. 42 % is the socket (2 × 2 mm at 0.25 µm line distance, 13 layers) and 52 % the planes.
- The planes jump as long as they write: a raster line crosses the whole field and jumps over every gap between
  the zones (up to 15.7 m of jumps in one plane). The statement "the planes stay raster lines: long lines, few
  jumps" (§10) does not hold for a DOE; this is the basis of T276.
- `band` keeps every layer below 6 M lines and Z inside a layer within 0.25 µm; `surface` puts 48–59 M lines and the
  whole height (5.95 µm) into one layer.
- `max_slope=None` saves 9 % of the program lines but writes all steps between zones as Z ramps with the laser on;
  which one is right is decided by LZ-2 / LZ-3 (T275).
- The library loader splits into parts by the free memory (about 500 k lines at 22 GB budget): about 200 parts.
  With `AXIS_EXERCISE = True` (about 2 min after every part) that adds about 7 h.
- Computing time after T282 (development PC): 10 min for `band`/auto incl. the uniform comparison, 4–6 min without.
- With the planes cell by cell (T283, `plane_path_mode="auto"`, Z16): `band`/auto 22.3 h instead of 28.9 h (plane
  jumps 0.95 h instead of 7.5 h), same program lines; statistics about 10 min without the uniform comparison. T282 (Numba walk, vectorised raster lines and flat-layer
program text) on a synthetic 1000 × 1000 px DOE: preview 206 s → 6 s, programs 33 s → 8 s; 4096 × 4096 px
preview 80 s.

## 10. Later

- **T276** rest (after T275): plane offsets per path against seams, ordering with the full time model incl. Z,
  paths for the planes (the real DOE shows 7.5 h of plane jumps, §9a: design `PATH_OPTIMIZED_HATCHING.md`).
- **F48** the same modes in the tpp_slicer (height field → `ToolpathJob` with 3D elements; translator, storage,
  optimiser and stitching keep z) and for general meshes.
- **F49** power changes inside a layer.
- **F50** grayscale calibration: the height error as a function of the top gap and the power, measured with the
  DHM, corrects t before slicing (the end goal).
