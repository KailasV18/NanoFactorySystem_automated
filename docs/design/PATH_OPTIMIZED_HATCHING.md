# Path-optimised hatching for z-following layers (T276)

Status: draft 2026-12-20; **P1 and P2 decided 2026-12-20** (maintainer: cells for the planes, the contour walk
always selectable), implemented as `plane_path_mode` (§6). P3–P5 open.
Parent design: `Z_FOLLOWING_SLICING.md` (§6.6 contour tops, §9a real-DOE numbers, §10 T276).
Measured basis: `statistics()` of the real DOE (T278) and the plane comparison below; the lab basis (LZ-2, LZ-3,
T275) is still missing and is marked where it decides.

## 1. Where the time goes (real DOE, `band`, contour tops)

`surface_16bit.png`, 2048 × 2048 µm, 8192 × 8192 px, 6 µm, Δ 0.35, socket 3 µm. Total 28.9 h (uniform 0.1 µm:
66.5 h):

| part | time | share | set by |
|---|---|---|---|
| socket, 13 layers | 12.1 h | 42 % | area / `SOCKET_HATCH_UM` × layers (process parameters, not path order) |
| planes, writing | 7.5 h | 26 % | area / `HATCH_UM` (not path order) |
| planes, jumps | 7.5 h | 26 % | **path order: this design** |
| tops, writing + jumps | 1.8 h | 6 % | contour walk (§6.6 of the parent design) |

The written length of a full plane is its area / line distance whatever the order; path optimisation can only
remove the jumps. A raster line runs over the whole 2 mm field and jumps over every gap between the zones: up to
15.7 m of laser-off travel in one plane.

## 2. Plane paths compared (computed, real DOE)

All 17 planes, jumps at the writing speed (5 mm/s, as `estimate_program_s`):

| plane paths | writing | jumps | program lines | line geometry |
|---|---|---|---|---|
| A raster (now) | 7.46 h | 7.49 h | 33 M | parallel lines, constant distance |
| B contour walk (as the tops) | 7.84 h | 0.24 h | 161 M | 39 % diagonal steps: locally 0.18 µm instead of 0.25 µm line distance |
| C raster in cells (boustrophedon) | 7.46 h | see below | 33 M | parallel lines, constant distance |

C on five planes (seconds of jumps; A / C / B):

| plane | k1 (64 M px, nearly full) | k3 | k8 | k14 | k16 (3 M px) |
|---|---|---|---|---|---|
| A raster | 148 | 892 | 1630 | 2439 | 3140 |
| C cells | 769 | 457 | 168 | 331 | 182 |
| B contour | 41 | 76 | 40 | 84 | 89 |

C chains the segments of neighbouring raster lines that overlap into cells, writes a cell in serpentine and jumps
to the nearest next cell (greedy). On nearly full planes the plain raster is better (the cells cut the long lines
into many short ones); on the zoned planes C removes 70–95 % of the jumps. Per plane the shorter of A and C
(computed, no lab needed) gives an estimated 1 h of plane jumps instead of 7.5 h (extrapolated from the five
planes: k4–k13 behave like k8). Measured after the implementation (T283, `plane_path_mode="auto"`, `band`/auto):
plane jumps 0.95 h instead of 7.49 h, total 22.3 h instead of 28.9 h, program lines unchanged (91.7 M); the
nearly full plane k1 stays raster, the 16 others are written in cells. Computing the statistics takes about
10 min (both variants are built per plane).

## 3. Proposal

1. **Planes: per plane the faster of raster and cell raster** (A/C, chosen by the time estimate when the program is
   built). Same lines, same line distance, same program size; only the order and the direction of the lines
   change. Saves about 6.5 h on the real DOE (about 22 % of the print).
2. **Contour walk for planes (B) only as an option**, not as default: it saves another 0.8 h but multiplies the
   program lines by 5 (about 300 more parts) and writes 39 % diagonal steps whose dose in a flat plane is untested.
3. **Tops stay as they are** (contour walk). The diagonal steps of the tops have the same dose question; LZ-3 checks
   it (risk in §5).
4. **Later, after LZ-2 / LZ-3** (T275): plane offsets per path against seams at z_k + g, lag compensation of Z,
   ordering with the full time model incl. Z moves.

The socket (42 %) is outside this design: its time is set by `SOCKET_HATCH_UM`, `SOCKET_SLICE_UM` and the height,
which the maintainer sets.

## 4. Open decisions

| ID | Question | Options | Proposal |
|---|---|---|---|
| P1 | Paths of the planes | A raster (now) / C cells / per plane the faster of A and C / B contour | **decided 2026-12-20:** per plane A or C (`"auto"`, script default) |
| P2 | Contour walk for planes | not offered / option `plane_path_mode="contour"` | **decided 2026-12-20:** always selectable, not default |
| P3 | Default for the tops | contour (now) / raster | keep contour until LZ-3 |
| P4 | Seam offsets and lag compensation | design after LZ-2 / LZ-3 / drop | after T275 |
| P5 | Where the choice A/C lives | `HeightMap_IFOV` only (as z-following) / also uniform and adaptive mode | z-following and uniform alike (the same planes) |

## 5. Risks and checks

| Risk | Check |
|---|---|
| Cells change the line direction pattern (serpentine per cell): different stitching of neighbouring cells | LZ-3: no visible seam along cell borders (DHM) |
| Diagonal steps (tops, option B): line distance 0.18 µm instead of 0.25 µm, more dose | LZ-3: height error over regions written diagonally vs straight |
| Cell order is greedy (nearest next cell): not optimal | compare with the time estimate; good enough if jumps < 10 % of writing |
| Choosing per plane by estimate depends on the jump model (jumps at writing speed) | lab timing of one plane (T275) |

## 6. Implementation (P1, P2: T283, 2026-12-20)

- `slicer/raster_cells.py`: `cell_order(line, along_start, along_end, across, start) -> order, backwards`; cells
  are chained by a two-pointer pass over neighbouring lines, the next cell is found by a ring search over bins of
  the cell entries (both ends of the head segment); Numba with plain-Python fallback.
- `HeightMap_IFOV(plane_path_mode="raster" | "cells" | "auto" | "contour")`: `cell_segment_array`,
  `plane_geometry`; `"auto"` compares the jump time of raster and cells per plane; a contour plane is written
  without Z. Only bulk sub-layers; the socket stays raster. `statistics()` reports `plane_paths` per plane.
- `main_PNG.py`: `PLANE_PATH_MODE = "auto"`.
- Tests: every segment once, cells join only overlapping segments of neighbouring lines, serpentine inside a
  cell, plain Python = Numba; raster/cells/auto write the same lines; `"auto"` takes the smaller jump time; contour
  planes without Z; new golden `height_map_z_following_plane_cells_63x`, the existing goldens unchanged.
