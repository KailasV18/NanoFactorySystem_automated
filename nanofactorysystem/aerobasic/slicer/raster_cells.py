"""Raster lines of a flat plane written cell by cell (boustrophedon cells, T276, decision P1).

Pure NumPy, no IFOV and no I/O; lengths in µm. Compiled with Numba when it is installed (as
:mod:`nanofactorysystem.aerobasic.slicer.contour_paths`), else the same code runs as plain Python.

A raster line crosses the whole field and jumps over every gap of the plane. Here the same segments (same lines,
same line distance, same direction of the lines) are regrouped:

* a **cell** is a chain of segments on neighbouring raster lines that overlap along the line (each segment is
  linked to at most one segment on the next line: the first free overlapping one);
* a cell is written in serpentine order, its first segment in the direction that starts nearer to the current
  position;
* the next cell is the one whose first segment has an end nearest to the end of the cell just written (greedy;
  equal distances: the smaller entry index), found by a ring search over a grid of bins that skips empty bins.

The segments are given in the (along, across) frame of the raster: ``along`` runs along the lines, ``across`` is
the position of the line. Distances in this frame equal those in x, y (the frame is only rotated or mirrored).
"""
from __future__ import annotations

import numpy as np

from nanofactorysystem.aerobasic.slicer.contour_paths import njit

__all__ = ["cell_order"]


def cell_order(line: np.ndarray, along_start: np.ndarray, along_end: np.ndarray, across: np.ndarray,
               start: tuple[float, float] = (0.0, 0.0)) -> tuple[np.ndarray, np.ndarray]:
    """ Writing order of raster segments cell by cell (module docstring).

    Parameters
    ----------
    line : np.ndarray
        int (N,) raster line index of each segment (neighbouring lines differ by 1); sorted ascending, and inside a
        line the segments sorted by ``along_start``.
    along_start, along_end : np.ndarray
        (N,) start < end of each segment along its line in µm.
    across : np.ndarray
        (N,) position of the line of each segment in µm.
    start : (float, float)
        Starting position (along, across), e.g. the galvo centre.

    Returns
    -------
    (np.ndarray, np.ndarray)
        Segment indices in writing order (each segment exactly once) and per written segment whether it is
        written backwards (from ``along_end`` to ``along_start``).
    """

    line = np.ascontiguousarray(line, dtype=np.int64)
    a0 = np.ascontiguousarray(along_start, dtype=float)
    a1 = np.ascontiguousarray(along_end, dtype=float)
    p = np.ascontiguousarray(across, dtype=float)
    if len(line) == 0:
        return np.zeros(0, dtype=np.int64), np.zeros(0, dtype=bool)
    successor, predecessor = _chain(line, a0, a1)
    return _order(successor, predecessor, a0, a1, p, float(start[0]), float(start[1]))


@njit(cache=True)
def _chain(line, a0, a1):  # pragma: no cover - compiled
    """ Successor / predecessor of every segment on the next / previous raster line (−1: none). """

    n = len(line)
    successor = np.full(n, -1, dtype=np.int64)
    predecessor = np.full(n, -1, dtype=np.int64)
    i = 0
    while i < n:
        current = line[i]
        i_end = i
        while i_end < n and line[i_end] == current:
            i_end += 1
        if i_end >= n or line[i_end] != current + 1:
            i = i_end
            continue
        j_end = i_end
        while j_end < n and line[j_end] == current + 1:
            j_end += 1
        p, q = i, i_end
        while p < i_end and q < j_end:
            if a1[p] > a0[q] and a1[q] > a0[p]:  # overlap along the line
                if successor[p] < 0 and predecessor[q] < 0:
                    successor[p] = q
                    predecessor[q] = p
                if a1[p] < a1[q]:
                    p += 1
                else:
                    q += 1
            elif a1[p] <= a0[q]:
                p += 1
            else:
                q += 1
        i = i_end
    return successor, predecessor


@njit(cache=True)
def _order(successor, predecessor, a0, a1, across, start_u, start_v):  # pragma: no cover - compiled
    """ Greedy order of the cells and serpentine inside each cell. """

    n = len(a0)
    # cells: their head segments; two entries per cell (both ends of the head segment)
    n_cells = 0
    for s in range(n):
        if predecessor[s] < 0:
            n_cells += 1
    heads = np.empty(n_cells, dtype=np.int64)
    c = 0
    for s in range(n):
        if predecessor[s] < 0:
            heads[c] = s
            c += 1
    entry_u = np.empty(2 * n_cells)
    entry_v = np.empty(2 * n_cells)
    for c in range(n_cells):
        h = heads[c]
        entry_u[2 * c], entry_v[2 * c] = a0[h], across[h]          # forward first
        entry_u[2 * c + 1], entry_v[2 * c + 1] = a1[h], across[h]  # backwards first
    # bins of the entries
    u_min, u_max = entry_u.min(), entry_u.max()
    v_min, v_max = entry_v.min(), entry_v.max()
    extent = max(u_max - u_min, v_max - v_min, 1e-9)
    n_side = max(1, min(4096, int(np.sqrt(n_cells))))
    size = extent / n_side + 1e-9
    bins_u = int((u_max - u_min) / size) + 1
    bins_v = int((v_max - v_min) / size) + 1
    bin_of = np.empty(2 * n_cells, dtype=np.int64)
    for e in range(2 * n_cells):
        bin_of[e] = int((entry_v[e] - v_min) / size) * bins_u + int((entry_u[e] - u_min) / size)
    by_bin = np.argsort(bin_of, kind="mergesort")
    bin_start = np.zeros(bins_u * bins_v + 1, dtype=np.int64)
    for e in range(2 * n_cells):
        bin_start[bin_of[e] + 1] += 1
    for b in range(bins_u * bins_v):
        bin_start[b + 1] += bin_start[b]
    bin_count = np.diff(bin_start).copy()
    visited = np.zeros(n_cells, dtype=np.bool_)

    order = np.empty(n, dtype=np.int64)
    backwards = np.empty(n, dtype=np.bool_)
    n_written = 0
    pos_u, pos_v = start_u, start_v
    for _ in range(n_cells):
        # nearest entry of an unvisited cell
        cu = min(max(int((pos_u - u_min) / size), 0), bins_u - 1)
        cv = min(max(int((pos_v - v_min) / size), 0), bins_v - 1)
        best, best_d2 = -1, np.inf
        for ring in range(max(bins_u, bins_v) + 1):
            for bv in range(cv - ring, cv + ring + 1):
                if bv < 0 or bv >= bins_v:
                    continue
                edge_row = bv == cv - ring or bv == cv + ring
                bu = cu - ring
                while bu <= cu + ring:
                    if 0 <= bu < bins_u:
                        b = bv * bins_u + bu
                        if bin_count[b] > 0:
                            for k in range(bin_start[b], bin_start[b + 1]):
                                e = by_bin[k]
                                if visited[e // 2]:
                                    continue
                                du = entry_u[e] - pos_u
                                dv = entry_v[e] - pos_v
                                d2 = du * du + dv * dv
                                if d2 < best_d2 or (d2 == best_d2 and e < best):
                                    best, best_d2 = e, d2
                    bu = bu + 1 if edge_row or ring == 0 else (cu + ring if bu == cu - ring else cu + ring + 1)
            if best >= 0 and best_d2 < (ring * size) ** 2:
                break
        cell = best // 2
        visited[cell] = True
        bin_count[bin_of[2 * cell]] -= 1
        bin_count[bin_of[2 * cell + 1]] -= 1
        # serpentine through the chain
        reverse = best % 2 == 1
        s = heads[cell]
        while s >= 0:
            order[n_written] = s
            backwards[n_written] = reverse
            n_written += 1
            pos_u = a0[s] if reverse else a1[s]
            pos_v = across[s]
            reverse = not reverse
            s = successor[s]
    return order, backwards
