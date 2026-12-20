"""Contour-following, path-optimised writing paths for one z-following sub-layer (T276).

Pure NumPy, no IFOV and no I/O; lengths in µm. The walk is compiled with Numba when it is installed (a
2048 µm map at 0.25 µm has 64 M grid points); without Numba the same code runs as plain Python, correct but
slow (a warning is logged once).

A sub-layer is a grid of exposure heights (NaN = not exposed), one grid point per hatch distance. A raster line
switches the laser at every crossing of a region border and runs over the whole width; here every grid point is
visited exactly once by a walk instead:

* from the current point the walk goes to a free 8-neighbour, preferring (1) the same height, (2) the neighbour
  with the fewest free neighbours left (Warnsdorff's rule: it hugs the border of the free area, so the paths
  run parallel to the contours and narrow bands are written in one go), (3) a straight over a diagonal step,
  (4) the current direction;
* a step to a neighbour of another height stays laser-on (a Z ramp) if |dz| / step ≤ ``max_slope``;
* when no neighbour is left, the path ends and the next one starts at the nearest free point (laser off;
  Euclidean distance, equal distances: the smallest grid index), found by a search over blocks of
  ``_BLOCK`` × ``_BLOCK`` points that skips empty blocks.

Every exposed grid point is written once (no double exposure, no gap), the laser stays on along long paths, and
the laser-off jumps are short. Straight runs are merged into one move.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Optional

import numpy as np

try:
    from numba import njit

    HAVE_NUMBA = True
except ImportError:  # optional speed-up: the kernels below also run as plain Python
    HAVE_NUMBA = False

    def njit(*args, **kwargs):
        """ Stand-in for ``numba.njit`` without Numba: returns the function unchanged. """

        if args and callable(args[0]):
            return args[0]
        return lambda function: function

log = logging.getLogger(__name__)

__all__ = ["SubLayerPaths", "walk_paths", "merge_straight_runs"]

#: Heights closer than this (µm) count as equal.
LEVEL_TOLERANCE_UM = 1e-6

# 8-neighbourhood: straight steps first (they win ties)
_STEPS = [(0, 1), (1, 0), (0, -1), (-1, 0), (1, 1), (1, -1), (-1, 1), (-1, -1)]
_STEP_ROWS = np.array([dr for dr, _ in _STEPS], dtype=np.int64)
_STEP_COLS = np.array([dc for _, dc in _STEPS], dtype=np.int64)

#: Edge length (grid points) of the blocks of the nearest-free-point search.
_BLOCK = 8

_warned_without_numba = False


@dataclass(frozen=True)
class SubLayerPaths:
    """ The ordered paths of one sub-layer, stored one after the other.

    Attributes
    ----------
    vertices : np.ndarray
        (N, 3) [u, v, z] in µm: u = (col + 0.5)·pitch_u, v = (row + 0.5)·pitch_v of the grid, z the height.
    offsets : np.ndarray
        int64 (P + 1,), path k is ``vertices[offsets[k]:offsets[k + 1]]``.
    """

    vertices: np.ndarray
    offsets: np.ndarray

    def paths(self) -> list[np.ndarray]:
        """ The paths as a list of (M, 3) arrays. """

        return [self.vertices[a:b] for a, b in zip(self.offsets[:-1], self.offsets[1:])]


def walk_paths(z_um: np.ndarray, pitch_uv: tuple[float, float], max_slope: Optional[float] = None,
               start_uv: tuple[float, float] = (0.0, 0.0)) -> SubLayerPaths:
    """ Paths that visit every exposed grid point once (module docstring).

    Parameters
    ----------
    z_um : np.ndarray
        (rows, cols) exposure heights in µm, NaN = not exposed.
    pitch_uv : (float, float)
        Grid pitch (along the columns u, along the rows v) in µm.
    max_slope : float, optional
        Largest |dz| / step of a laser-on step between two heights; None: any height change stays laser-on.
    start_uv : (float, float)
        Starting position (e.g. the galvo centre) in the [u, v] frame.

    Returns
    -------
    SubLayerPaths
        Straight runs already merged (:func:`merge_straight_runs`).
    """

    global _warned_without_numba
    z = np.ascontiguousarray(z_um, dtype=float)
    rows, cols = z.shape
    pu, pv = map(float, pitch_uv)
    free = np.isfinite(z).ravel()
    if not free.any():
        return SubLayerPaths(np.empty((0, 3)), np.zeros(1, dtype=np.int64))
    if not HAVE_NUMBA and not _warned_without_numba and free.sum() > 100_000:
        log.warning("Numba is not installed: the contour-following paths are computed in plain Python, which "
                    "takes very long for large maps (pip install numba)")
        _warned_without_numba = True
    step_length = np.hypot(_STEP_ROWS * pv, _STEP_COLS * pu)
    limit = np.full(len(_STEPS), np.inf) if max_slope is None else max_slope * step_length + LEVEL_TOLERANCE_UM
    heights = np.nan_to_num(z).ravel()
    order, path_starts = _walk(heights, free.copy(), rows, cols, pu, pv, limit, float(start_uv[0]),
                               float(start_uv[1]), LEVEL_TOLERANCE_UM, _STEP_ROWS, _STEP_COLS, _BLOCK)
    r, c = np.divmod(order, cols)
    vertices = np.column_stack(((c + 0.5) * pu, (r + 0.5) * pv, heights[order]))
    return merge_straight_runs(vertices, path_starts, dot_um=pu)


@njit(cache=True)
def _nearest_free(free, block_count, rows, cols, block, pu, pv, pos_u, pos_v):  # pragma: no cover - compiled
    """ Flat index of the free grid point nearest to (pos_u, pos_v); equal distances: the smallest index. """

    block_rows = block_count.shape[0]
    block_cols = block_count.shape[1]
    r0 = min(max(int(pos_v / pv), 0), rows - 1)
    c0 = min(max(int(pos_u / pu), 0), cols - 1)
    br0 = r0 // block
    bc0 = c0 // block
    min_pitch = min(pu, pv)
    best, best_d2 = -1, np.inf
    for ring in range(max(block_rows, block_cols)):
        for br in range(br0 - ring, br0 + ring + 1):
            if br < 0 or br >= block_rows:
                continue
            edge_row = br == br0 - ring or br == br0 + ring
            bc = bc0 - ring
            while bc <= bc0 + ring:
                if 0 <= bc < block_cols and block_count[br, bc] > 0:
                    for r in range(br * block, min((br + 1) * block, rows)):
                        dv = (r + 0.5) * pv - pos_v
                        for c in range(bc * block, min((bc + 1) * block, cols)):
                            index = r * cols + c
                            if free[index]:
                                du = (c + 0.5) * pu - pos_u
                                d2 = du * du + dv * dv
                                if d2 < best_d2 or (d2 == best_d2 and index < best):
                                    best, best_d2 = index, d2
                # inner rows of the ring: only its left and right block
                bc = bc + 1 if edge_row or ring == 0 else (bc0 + ring if bc == bc0 - ring else bc0 + ring + 1)
        # every point in the next ring is at least ring · block · pitch away
        if best >= 0 and best_d2 < (ring * block * min_pitch) ** 2:
            break
    return best


@njit(cache=True)
def _walk(heights, free, rows, cols, pu, pv, limit, start_u, start_v, tolerance, step_rows, step_cols,
          block):  # pragma: no cover - compiled
    """ The walk of :func:`walk_paths` on the flat grid: visiting order and path start indices. """

    n_steps = len(step_rows)
    block_rows = (rows + block - 1) // block
    block_cols = (cols + block - 1) // block
    block_count = np.zeros((block_rows, block_cols), dtype=np.int64)
    degree = np.zeros(rows * cols, dtype=np.int64)
    remaining = 0
    for r in range(rows):
        for c in range(cols):
            index = r * cols + c
            if not free[index]:
                continue
            remaining += 1
            block_count[r // block, c // block] += 1
            for d in range(n_steps):
                rr, cc = r + step_rows[d], c + step_cols[d]
                if 0 <= rr < rows and 0 <= cc < cols:
                    degree[rr * cols + cc] += 1
    order = np.empty(remaining, dtype=np.int64)
    path_starts = np.empty(remaining + 1, dtype=np.int64)
    n_order, n_paths = 0, 0
    pos_u, pos_v = start_u, start_v
    while remaining > 0:
        point = _nearest_free(free, block_count, rows, cols, block, pu, pv, pos_u, pos_v)
        path_starts[n_paths] = n_order
        n_paths += 1
        direction = -1
        while point >= 0:
            # take the point
            order[n_order] = point
            n_order += 1
            remaining -= 1
            free[point] = False
            r, c = point // cols, point % cols
            block_count[r // block, c // block] -= 1
            for d in range(n_steps):
                rr, cc = r + step_rows[d], c + step_cols[d]
                if 0 <= rr < rows and 0 <= cc < cols:
                    degree[rr * cols + cc] -= 1
            # next point: same height, fewest free neighbours, straight, same direction (in this order)
            z0 = heights[point]
            best, best_key, best_direction = -1, 1 << 30, -1
            for d in range(n_steps):
                rr, cc = r + step_rows[d], c + step_cols[d]
                if rr < 0 or rr >= rows or cc < 0 or cc >= cols:
                    continue
                neighbour = rr * cols + cc
                if not free[neighbour]:
                    continue
                dz = abs(heights[neighbour] - z0)
                if dz > limit[d]:
                    continue
                key = ((1000 if dz > tolerance else 0) + 10 * degree[neighbour] + (2 if d >= 4 else 0)
                       + (1 if d != direction else 0))
                if key < best_key:
                    best, best_key, best_direction = neighbour, key, d
            if best < 0:
                pos_u, pos_v = (c + 0.5) * pu, (r + 0.5) * pv
            point, direction = best, best_direction
    path_starts[n_paths] = n_order
    return order, path_starts[:n_paths + 1].copy()


def merge_straight_runs(vertices: np.ndarray, offsets: np.ndarray, dot_um: float = 0.0) -> SubLayerPaths:
    """ Drop the inner vertices of straight runs (equal steps in u, v and z one after the other).

    A path of a single point becomes a short line of length ``dot_um`` along u through it (a single grid point
    is written across its cell, as a raster line would).
    """

    if len(vertices) == 0:
        return SubLayerPaths(np.empty((0, 3)), np.zeros(1, dtype=np.int64))
    offsets = np.asarray(offsets, dtype=np.int64)
    steps = np.diff(vertices, axis=0)
    keep = np.ones(len(vertices), dtype=bool)
    keep[1:-1] = ~np.all(np.abs(steps[1:] - steps[:-1]) < 1e-9, axis=1)
    keep[offsets[:-1]] = True
    keep[offsets[1:] - 1] = True
    path_of = np.repeat(np.arange(len(offsets) - 1), np.diff(offsets))[keep]
    sizes = np.bincount(path_of, minlength=len(offsets) - 1)
    single = sizes == 1
    out = np.repeat(vertices[keep], np.where(single[path_of], 2, 1), axis=0)
    out_offsets = np.concatenate(([0], np.cumsum(np.where(single, 2, sizes)))).astype(np.int64)
    dots = out_offsets[:-1][single]
    out[dots, 0] -= dot_um / 2
    out[dots + 1, 0] += dot_um / 2
    return SubLayerPaths(out, out_offsets)
