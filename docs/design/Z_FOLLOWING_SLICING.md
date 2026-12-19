# Z-following slicing for height maps (T266)

Status: approved 2026-12-19 (maintainer, in the session); Z5b decided the same day: columns lower than g are
printed (§4).

Todo: T266 (design). Follow-ups: T267–T276 (phase 13 of `TODO.md`); later ideas F48–F50 (`future_todo.md`).
Maintainer instruction 2026-12-19: implement now, without waiting for the lab checks; the lab checks (§8) set the
defaults afterwards. After the lab comparison (T275), path-optimised hatching (T276) is designed and implemented.

The axis rule of 2026-12-02 applies: nothing in this document changes a convention, and the existing slicing modes
of `HeightMap_IFOV` (`uniform`, `adaptive`, `z_levels`) produce byte-identical programs.

## 1. Goal

A height map (e.g. a DOE whose gray values are 0.1 nm steps) is printed with few layers and without rounding every
pixel to a layer height. This is a simplified forerunner of grayscale lithography: no voxel model is needed, the
slicing distance is set by the operator.

- A **slicing distance** Δ is set (e.g. 0.35 µm). Every column of the structure is exposed at least once per Δ.
- The top of every column is exposed at its exact height: a raster line moves in A, B **and Z** between its points
  while the laser stays on (no laser on – line – laser off per height level).
- Bulk is written in flat planes; layers without any top point (socket, pure bulk) use a higher power.

Two methods share the same exposures and differ in which layer writes the top of a column (`z_method`):

- **`band`, slicing dependence:** a layer writes its plane and the tops that fall into its own band (between the
  previous and this plane). Z moves less than Δ inside a layer.
- **`surface`, surface following:** all planes are written flat first; one last layer follows the height of every
  pixel over the whole structure height. Where a step is too steep, the path is split, or (option) the galvo stays
  in place while Z finishes the step.

Both need ⌊(t_max − g) / p⌋ + 1 layers above the socket, whatever the number of distinct heights, instead of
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
| g | `min_top_gap` (script value, e.g. 0.1 µm) | minimum distance between a column's top exposure and the plane exposure below it |
| p = Δ − g | – | pitch of the planes (Z5a) |
| z_k = k · p | – | planes, k = 1, 2, …, relative to the socket top; z_0 = 0 is the socket top (or the bottom layer without a socket) |

**Choosing g (maintainer, 2026-12-19).** g must be large enough that the top exposure is a new exposure and does
not only make the voxel of the plane below it longer, and small enough that the top exposure still connects to
the layer below it. It is the operator's value, like Δ.

### 3.2 Exposures of a column

```
plane z_k (k ≥ 1) is exposed      if t − z_k ≥ g        (flat, bulk)
the top is exposed at z = t       once, for every printed column
nothing above the top
```

A plane closer than g below the top is skipped; the column gets its top exposure instead (maintainer rule).
Columns with 0 < t < g are printed once at t, in layer 1 (Z5b, decided 2026-12-19: g only prevents a second
exposure closer than g, it is no lower limit of the structure; `low_columns="skip"` leaves them out). Without a
socket they get no flat bottom layer at z = 0, so t is their only exposure; with a socket the socket top lies below
them. In band mode layer 1 then spans less than Δ in Z instead of less than max(p, g).

Guarantees for every printed column (checked by tests, §9): consecutive exposures are p apart between planes; the
top is in [g, Δ) above the last exposure below it; the last exposure is at t (within the simplification tolerance,
§6.3).

### 3.3 Which layer writes the top

| | layer k (k = 1 … K) | power |
|---|---|---|
| `band` | its plane z_k for every column with t − z_k ≥ g, and the top of every column with z_(k−1) + g ≤ t < z_k + g | `power` if the layer writes a top, else `bulk_power` |
| `surface` | layers 1 … K − 1: their plane only (flat); layer K: the top of every column | planes `bulk_power`, top layer `power` |

K = ⌊(t_max − g) / p⌋ + 1 for both methods. Z range inside a layer: `band` less than max(p, g) < Δ; `surface` flat
planes and one top layer that spans the whole height range of the map.

### 3.4 Example

Δ = 0.35 µm, g = 0.10 µm → p = 0.25 µm, planes 0.25 / 0.50 / 0.75 / 1.00. **Bold** = top exposure.

`band`:

| column t | L1 (0.25) | L2 (0.50) | L3 (0.75) | L4 (1.00) | gaps |
|---|---|---|---|---|---|
| 0.08 | – | – | – | – | not printed (t < g) |
| 0.30 | **0.30** | – | – | – | 0.30 (plane 0.25 skipped: 0.05 < g) |
| 0.58 | 0.25 | **0.58** | – | – | 0.25, 0.33 (plane 0.50 skipped) |
| 0.62 | 0.25 | 0.50 | **0.62** | – | 0.25, 0.25, 0.12 |
| 1.00 | 0.25 | 0.50 | 0.75 | **1.00** | 0.25, 0.25, 0.25, 0.25 |

`surface`: the same exposures; L1–L3 write only the planes (0.25 / 0.50 / 0.75 where t − z ≥ g), L4 writes every
top (0.30, 0.58, 0.62, 1.00) in one pass.

One raster line of layer L2 with `band`, written as one laser-on path:

```
 z₂+g ┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈
 z₂   ━━━━━━━━━━━━╲                    ╱━━━━━━━━━━━   t − z₂ ≥ g: flat at z₂ (bulk)
                   ╲     z = t(s)     ╱
                    ╲________________╱                 z₁ + g ≤ t < z₂ + g: follows the surface
 z₁+g ┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈┈   t < z₁ + g: finished in L1 → the path ends
```

### 3.5 Power and speed per layer

- A layer that writes at least one top is a **surface layer**: it uses `power` and `surface_speed` (§6.5).
- Any other layer (socket, planes only) is a **bulk layer**: it uses `bulk_power` (default: `power`). The socket
  keeps its own `socket_slice_size` / `socket_hatch_size`.
- One power per layer program (Z3), set in the program header as today: no power change inside a program.
- That the voxel at `power` is long enough to bridge Δ is the operator's responsibility; the slicer does not check it.

## 4. Decisions

| ID | Question | Result | Status |
|---|---|---|---|
| Z1 | Where first | `HeightMap_IFOV` (DOE path); the core is a pure module, so the tpp_slicer and general meshes can use it later (F48) | decided 2026-12-19 |
| Z2 | Method | Both: `z_method="band"` (slicing dependence: a layer writes the tops inside its band) and `z_method="surface"` (surface following: flat planes, then one layer with every top) | decided 2026-12-19 |
| Z3 | Power | One power per layer (§3.5). Power changes inside a layer later (F49) | decided 2026-12-19 |
| Z4 | Steep transitions | Ramp while the slope is at most `max_slope`; above it `steep_mode` decides (Z11) | decided 2026-12-19 |
| Z5 | Minimum top gap | g = `min_top_gap` from the script; a plane closer than g below the top is skipped and the column gets its top exposure instead; g as chosen in §3.1 | decided 2026-12-19 |
| Z5a | Plane pitch | p = Δ − g, so no gap exceeds Δ | decided 2026-12-19 |
| Z5b | Columns with t < g | printed once at t (default `low_columns="print"`; no bottom layer under them without a socket); `"skip"` leaves them out | decided 2026-12-19 |
| Z6 | Top offset | s = `top_offset`, default 0 (no voxel values needed) | decided 2026-12-19 |
| Z7 | Print order | `serpentine` stays an option; path-optimised hatching (raster direction mixed continuously between x and y, contour-parallel paths, plane offsets per path, ordered by the time model) after the lab comparison T275 (T276) | decided 2026-12-19 |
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
                 zfollow.layer_count ──► K (planes z_k = k·p)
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
    method: str = "band"                     # "band" | "surface"
    top_offset_um: float = 0.0               # s
    z_tolerance_um: float = 0.005            # vertical tolerance of the path simplification
    max_slope: float | None = None           # |dz/ds| above which steep_mode applies; None = never
    steep_mode: str = "split"                # "split" | "hold"
    low_columns: str = "print"               # "print" | "skip" (Z5b)

    @property
    def pitch_um(self) -> float: ...         # p = Δ − g

@dataclass(frozen=True)
class LayerExposure:
    index: int                               # k (1 … K)
    plane_um: float                          # z_k
    z_um: np.ndarray                         # exposure height per pixel, NaN = not exposed in this layer
    tops: np.ndarray                         # bool per pixel: top exposure in this layer
    @property
    def is_surface(self) -> bool: ...        # any(tops)

def top_heights(height_map_um, params) -> np.ndarray                  # t = h − s, NaN where not printed
def layer_count(top_um, params) -> int                                # K
def layer_exposure(top_um, k, params) -> LayerExposure
def line_paths(z_line_um, pitch_along_um, start_um, params) -> list[np.ndarray]   # (M, 2) [s, z]
def finishing_layer(top_um, params) -> np.ndarray                     # layer j that writes a column's top (band)
def exposure_stack(top_um, params) -> np.ndarray                      # (K, *shape), for checks and tests
def expected_height_after(top_um, k, params) -> np.ndarray            # later: target after layer k (T89)
```

### 5.2 `HeightMap_IFOV`

```python
HeightMap_IFOV(...,
               slicing_mode="z_following",   # "uniform" (default) | "adaptive" | "z_following"
               z_method="band",              # "band" | "surface"
               slice_size=0.35,              # Δ in this mode
               min_top_gap=0.1,              # g, required in this mode (no silent default)
               top_offset=0.0,               # s
               power=0.25,                   # surface layers
               bulk_power=None,              # socket and bulk layers; None: power
               surface_speed=None,           # mm/s for surface layers; None: objective speed (Z8)
               z_tolerance=0.005,
               max_slope="auto",             # Z9
               steep_mode="split",           # Z11
               low_columns="print")          # Z5b
```

- `adaptive_slicing=True` stays accepted and means `slicing_mode="adaptive"`; stored specs without the new fields
  load unchanged; `to_json` stores the new fields.
- `layers()` keeps its tuples for every mode: (kind, z, mask) with kind `socket` / `structure` for the existing
  modes and `socket` / `bulk` / `surface` for z-following layers (mask = pixels exposed in the layer, z = plane).
  Exposure heights are computed per layer when the program is built.
- `statistics()` adds per layer the kind, plane, z range, paths, vertices and the time with the Z limit
  (`time_s`, every move at least |dz| / `ZF`); in total `vertices`, `surface_layers` and `uniform_comparison`
  (uniform slicing at `compare_slice_size`, default 0.1 µm, same socket: layers, length, time, `time_ratio`).
- Socket and bulk layers are flat `IFOV_Lines` programs as today (at `bulk_power`); only surface layers are 3D
  `IFOV_PolyLines` programs. Without a socket a flat bottom layer at z = 0 comes first, as in the other modes.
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

## 7. Risks

| Risk | How it shows up | Check | Countermeasure |
|---|---|---|---|
| The Z axis cannot follow (speed limit `ZF1`, servo bandwidth) | lagging or flattened profile | LZ-2 (Digital Scope) | `max_slope`, `surface_speed`, T276 (paths along iso-heights) |
| A B Z with IFOV on and laser on is refused or faults the axes (compare T171) | load error, axis fault | LZ-1, laser off | IFOV off tiles; stop |
| Dose seams: neighbouring columns whose tops lie on either side of a plane get different gaps | periodic bumps along the iso-heights z_k + g | LZ-3 (DHM / AFM: error over t mod p) | g, plane offsets per path (T276), calibration (F50) |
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

- `zfollow`: the example of §3.4 exactly for both methods; random maps (seeded, 0–2 µm, several Δ and g), both
  methods: every gap ≤ Δ + 1e-9, top gap ≥ g − 1e-9, last exposure = t, the same exposures in both methods, z range
  per `band` layer < max(p, g) + 1e-9, K as in §3.3; a flat map gives two-vertex paths at constant z; a step above
  `max_slope` splits or holds, below it ramps; simplification error ≤ `z_tolerance`; columns below g.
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

## 10. Later

- **T276** path-optimised hatching (after T275): raster direction as a continuous mix of x and y, contour-parallel
  paths where the surface is steep, plane offsets per path against seams, ordering with the time model incl. Z.
- **F48** the same modes in the tpp_slicer (height field → `ToolpathJob` with 3D elements; translator, storage,
  optimiser and stitching keep z) and for general meshes.
- **F49** power changes inside a layer.
- **F50** grayscale calibration: the height error as a function of the top gap and the power, measured with the
  DHM, corrects t before slicing (the end goal).
