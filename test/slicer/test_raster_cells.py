"""Raster lines of a flat plane written cell by cell (T276 P1, slicer/raster_cells.py).

Positions are compared exactly: the cell order only reorders and reverses the given segments.
"""
import numpy as np
import pytest

from nanofactorysystem.aerobasic.slicer import raster_cells
from nanofactorysystem.aerobasic.slicer.raster_cells import cell_order


def random_segments(rng, n_lines=30, width=40):
    """ Runs of a random mask per line: (line, start, end, across), sorted by line and start. """

    mask = rng.random((n_lines, width)) < rng.uniform(0.2, 0.8)
    line, start, end = [], [], []
    for i, row in enumerate(mask):
        padded = np.concatenate(([0], row.astype(int), [0]))
        edges = np.flatnonzero(np.diff(padded))
        for a, b in zip(edges[0::2], edges[1::2]):
            line.append(i), start.append(a * 0.25), end.append(b * 0.25)
    line = np.array(line, dtype=np.int64)
    return line, np.array(start), np.array(end), line * 0.5


@pytest.mark.parametrize("seed", range(8))
def test_every_segment_once_and_cells_join_overlapping_neighbours(seed):
    rng = np.random.default_rng(seed)
    line, a0, a1, across = random_segments(rng)
    order, backwards = cell_order(line, a0, a1, across, start=(1.0, 2.0))
    assert sorted(order.tolist()) == list(range(len(line)))
    successor, predecessor = raster_cells._chain(line, a0, a1)
    for s, t in enumerate(successor):
        if t >= 0:
            assert line[t] == line[s] + 1 and a1[s] > a0[t] and a1[t] > a0[s]
            assert predecessor[t] == s
    # inside a cell the segments follow one another in serpentine
    for (s, rs), (t, rt) in zip(zip(order[:-1], backwards[:-1]), zip(order[1:], backwards[1:])):
        if successor[s] == t:
            assert rs != rt


def test_cells_remove_the_jumps_over_the_gaps():
    # two columns of short segments far apart: raster crosses the gap on every line, cells only once
    line = np.repeat(np.arange(50), 2)
    a0 = np.tile([0.0, 100.0], 50)
    a1 = a0 + 2.0
    across = line * 0.25
    order, backwards = cell_order(line, a0, a1, across)
    starts = np.where(backwards, a1[order], a0[order])
    ends = np.where(backwards, a0[order], a1[order])
    jumps = np.abs(starts[1:] - ends[:-1])
    assert (jumps > 50).sum() == 1


def test_empty_input():
    order, backwards = cell_order(np.zeros(0, dtype=np.int64), np.zeros(0), np.zeros(0), np.zeros(0))
    assert len(order) == 0 and len(backwards) == 0


def test_plain_python_order_equals_the_compiled_one():
    from nanofactorysystem.aerobasic.slicer.contour_paths import HAVE_NUMBA

    if not HAVE_NUMBA:
        pytest.skip("Numba not installed: only the plain-Python kernel exists")
    line, a0, a1, across = random_segments(np.random.default_rng(3))
    successor, predecessor = raster_cells._chain(line, a0, a1)
    assert all(np.array_equal(a, b) for a, b in zip((successor, predecessor),
                                                    raster_cells._chain.py_func(line, a0, a1)))
    compiled = raster_cells._order(successor, predecessor, a0, a1, across, 0.0, 0.0)
    plain = raster_cells._order.py_func(successor, predecessor, a0, a1, across, 0.0, 0.0)
    assert all(np.array_equal(a, b) for a, b in zip(compiled, plain))
