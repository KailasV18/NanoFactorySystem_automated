"""Contour-following, path-optimised writing paths for one z-following sub-layer (T276).

Pure NumPy / SciPy, no IFOV and no I/O; lengths in µm.

A sub-layer is a grid of exposure heights (NaN = not exposed), one grid point per hatch distance. A raster line
switches the laser at every crossing of a region border and runs over the whole width; here every grid point is
visited exactly once by a walk instead:

* from the current point the walk goes to a free 8-neighbour, preferring (1) the same height, (2) the neighbour
  with the fewest free neighbours left (Warnsdorff's rule: it hugs the border of the free area, so the paths
  run parallel to the contours and narrow bands are written in one go), (3) a straight over a diagonal step,
  (4) the current direction;
* a step to a neighbour of another height stays laser-on (a Z ramp) if |dz| / step ≤ ``max_slope``;
* when no neighbour is left, the path ends and the next one starts at the nearest free point (laser off).

Every exposed grid point is written once (no double exposure, no gap), the laser stays on along long paths, and
the laser-off jumps are short. Straight runs are merged into one move.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

import numpy as np

__all__ = ["SubLayerPaths", "walk_paths", "merge_straight_runs"]

#: Heights closer than this (µm) count as equal.
LEVEL_TOLERANCE_UM = 1e-6

# 8-neighbourhood: straight steps first (they win ties)
_STEPS = [(0, 1), (1, 0), (0, -1), (-1, 0), (1, 1), (1, -1), (-1, 1), (-1, -1)]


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

    from scipy.spatial import cKDTree

    z = np.asarray(z_um, dtype=float)
    rows, cols = z.shape
    pu, pv = map(float, pitch_uv)
    width = cols + 2
    padded_z = np.full((rows + 2, width), np.nan)
    padded_z[1:-1, 1:-1] = z
    free = np.isfinite(padded_z).ravel()
    height = np.nan_to_num(padded_z).ravel().tolist()
    n_free = int(free.sum())
    if n_free == 0:
        return SubLayerPaths(np.empty((0, 3)), np.zeros(1, dtype=np.int64))
    offsets_flat = [dr * width + dc for dr, dc in _STEPS]
    step_length = [np.hypot(dr * pv, dc * pu) for dr, dc in _STEPS]
    limit = [np.inf if max_slope is None else max_slope * length + LEVEL_TOLERANCE_UM for length in step_length]
    # free neighbours per point (kept up to date while the walk takes points)
    flat_free = free.reshape(rows + 2, width).astype(np.int8)
    degree = np.zeros_like(flat_free, dtype=np.int16)
    for dr, dc in _STEPS:
        degree[1:-1, 1:-1] += flat_free[1 + dr:rows + 1 + dr, 1 + dc:cols + 1 + dc]
    degree = degree.ravel().tolist()
    free = free.tolist()

    candidates = np.flatnonzero(np.isfinite(padded_z).ravel())
    cand_rows, cand_cols = np.divmod(candidates, width)
    points = np.column_stack(((cand_cols - 1 + 0.5) * pu, (cand_rows - 1 + 0.5) * pv))
    tree, alive, taken_in_tree = cKDTree(points), candidates, 0

    def nearest_free(position):
        nonlocal tree, alive, taken_in_tree
        if taken_in_tree > len(alive) // 2:
            keep = np.array([free[i] for i in alive.tolist()], dtype=bool)
            alive = alive[keep]
            r, c = np.divmod(alive, width)
            tree, taken_in_tree = cKDTree(np.column_stack(((c - 1 + 0.5) * pu, (r - 1 + 0.5) * pv))), 0
        k = min(16, len(alive))
        while True:
            _, found = tree.query(position, k=k)
            for index in np.atleast_1d(found).tolist():
                if free[alive[index]]:
                    return int(alive[index])
            k = min(4 * k, len(alive))

    def take(point):
        nonlocal taken_in_tree, n_free
        free[point] = False
        n_free -= 1
        taken_in_tree += 1
        for offset in offsets_flat:
            degree[point + offset] -= 1

    paths: list[list[int]] = []
    position = np.asarray(start_uv, dtype=float)
    while n_free:
        point = nearest_free(position)
        path = [point]
        take(point)
        direction = -1
        while True:
            best, best_key = -1, None
            z0 = height[point]
            for d, offset in enumerate(offsets_flat):
                neighbour = point + offset
                if not free[neighbour]:
                    continue
                dz = abs(height[neighbour] - z0)
                if dz > limit[d]:
                    continue
                key = (dz > LEVEL_TOLERANCE_UM, degree[neighbour], d >= 4, d != direction)
                if best_key is None or key < best_key:
                    best, best_key, best_direction = neighbour, key, d
            if best < 0:
                break
            point, direction = best, best_direction
            path.append(point)
            take(point)
        paths.append(path)
        r, c = divmod(path[-1], width)
        position = np.array([(c - 1 + 0.5) * pu, (r - 1 + 0.5) * pv])
    flat = np.array([p for path in paths for p in path], dtype=np.int64)
    r, c = np.divmod(flat, width)
    vertices = np.column_stack(((c - 1 + 0.5) * pu, (r - 1 + 0.5) * pv, padded_z.ravel()[flat]))
    offsets = np.concatenate(([0], np.cumsum([len(path) for path in paths]))).astype(np.int64)
    return merge_straight_runs(vertices, offsets, dot_um=pu)


def merge_straight_runs(vertices: np.ndarray, offsets: np.ndarray, dot_um: float = 0.0) -> SubLayerPaths:
    """ Drop the inner vertices of straight runs (equal steps in u, v and z one after the other).

    A path of a single point becomes a short line of length ``dot_um`` along u through it (a single grid point
    is written across its cell, as a raster line would).
    """

    if len(vertices) == 0:
        return SubLayerPaths(np.empty((0, 3)), np.zeros(1, dtype=np.int64))
    steps = np.diff(vertices, axis=0)
    same = np.zeros(len(vertices), dtype=bool)
    same[1:-1] = np.all(np.abs(steps[1:] - steps[:-1]) < 1e-9, axis=1)
    keep = ~same
    keep[offsets[:-1]] = True
    keep[offsets[1:] - 1] = True
    out_vertices, out_sizes = [], []
    for a, b in zip(offsets[:-1].tolist(), offsets[1:].tolist()):
        part = vertices[a:b][keep[a:b]]
        if len(part) == 1:
            part = np.vstack((part, part)) + np.array([[-dot_um / 2, 0.0, 0.0], [dot_um / 2, 0.0, 0.0]])
        out_vertices.append(part)
        out_sizes.append(len(part))
    return SubLayerPaths(np.concatenate(out_vertices),
                         np.concatenate(([0], np.cumsum(out_sizes))).astype(np.int64))
