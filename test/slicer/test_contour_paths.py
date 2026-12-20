"""Contour-following walk of a z-following sub-layer (T276, slicer/contour_paths.py).

Grid positions are compared within 1e-9 µm, heights exactly (they are copied from the grid).
"""
import numpy as np
import pytest

from nanofactorysystem.aerobasic.slicer.contour_paths import merge_straight_runs, walk_paths

PITCH = (0.25, 0.5)


def _expand(path, pitch):
    """ Grid points (row, col) visited by a merged path, in order (straight runs expanded again). """

    pu, pv = pitch
    points = []
    for a, b in zip(path[:-1], path[1:]):
        steps = int(round(max(abs(b[0] - a[0]) / pu, abs(b[1] - a[1]) / pv)))
        start = 0 if not points else 1
        for i in range(start, steps + 1):
            u = a[0] + (b[0] - a[0]) * i / steps
            v = a[1] + (b[1] - a[1]) * i / steps
            points.append((int(round(v / pv - 0.5)), int(round(u / pu - 0.5)), a[2] + (b[2] - a[2]) * i / steps))
    return points


def _is_dot(path, pitch):
    """ A single grid point written across its cell: two vertices one pitch apart along u, centred on a cell. """

    if len(path) != 2 or path[0, 1] != path[1, 1] or path[0, 2] != path[1, 2]:
        return False
    middle = (path[0, 0] + path[1, 0]) / 2 / pitch[0] - 0.5
    return abs(path[1, 0] - path[0, 0] - pitch[0]) < 1e-9 and abs(middle - round(middle)) < 1e-9


def _visited(result, pitch):
    visited = []
    for path in result.paths():
        if _is_dot(path, pitch):
            u = (path[0, 0] + path[1, 0]) / 2
            visited.append([(int(round(path[0, 1] / pitch[1] - 0.5)), int(round(u / pitch[0] - 0.5)), path[0, 2])])
        else:
            visited.append(_expand(path, pitch))
    return visited


def _zones(n=60):
    rows, cols = np.mgrid[:n, :n]
    r = np.hypot((cols - n / 2 + 0.5) * PITCH[0], (rows - n / 2 + 0.5) * PITCH[1])
    return np.where(r < 0.45 * n * PITCH[0], np.floor((r % 3.0) / 3.0 * 7) * 0.05, np.nan)


@pytest.mark.parametrize("max_slope", [None, 0.2, 0.05])
def test_every_point_is_written_once_at_its_height(max_slope):
    z = _zones()
    result = walk_paths(z, PITCH, max_slope=max_slope, start_uv=(7.5, 15.0))
    visited = [point for path in _visited(result, PITCH) for point in path]
    cells = [(r, c) for r, c, _ in visited]
    assert len(cells) == len(set(cells)) == int(np.isfinite(z).sum())
    for r, c, height in visited:
        assert height == pytest.approx(z[r, c], abs=1e-12)


@pytest.mark.parametrize("max_slope", [0.2, 0.05])
def test_laser_on_steps_respect_the_slope(max_slope):
    result = walk_paths(_zones(), PITCH, max_slope=max_slope)
    for path in result.paths():
        steps = np.diff(path, axis=0)
        length = np.hypot(steps[:, 0], steps[:, 1])
        assert np.all(np.abs(steps[:, 2]) <= max_slope * length + 1e-9)


def test_a_flat_disc_is_written_in_few_paths():
    n = 80
    rows, cols = np.mgrid[:n, :n]
    disc = np.where(np.hypot(cols - n / 2 + 0.5, rows - n / 2 + 0.5) < 35, 0.0, np.nan)
    result = walk_paths(disc, (0.25, 0.25))
    assert len(result.offsets) - 1 <= 3  # a raster needs one line per row (70)


def test_contour_paths_need_far_fewer_paths_than_raster_segments():
    z = _zones(80)
    result = walk_paths(z, PITCH, max_slope=0.2)
    # raster lines along u split where a point is missing or the step is steeper than the slope (zone edges)
    segments = 0
    for row in z:
        joined = np.isfinite(row[1:]) & np.isfinite(row[:-1]) & (np.abs(np.diff(row)) <= 0.2 * PITCH[0] + 1e-9)
        segments += int(np.isfinite(row).sum() - joined.sum())
    assert len(result.offsets) - 1 < 0.6 * segments  # 54 vs 108 here; 58 k vs 241 k on an 800 px DOE


def test_empty_and_single_point():
    assert len(walk_paths(np.full((3, 3), np.nan), PITCH).offsets) == 1
    z = np.full((3, 3), np.nan)
    z[1, 2] = 0.1
    result = walk_paths(z, PITCH)
    np.testing.assert_allclose(result.vertices, [[0.5, 0.75, 0.1], [0.75, 0.75, 0.1]])


def test_merge_keeps_corners_and_path_ends():
    vertices = np.array([[0, 0, 0], [1, 0, 0], [2, 0, 0], [2, 1, 0], [5, 5, 1], [6, 5, 1]], dtype=float)
    merged = merge_straight_runs(vertices, np.array([0, 4, 6]))
    np.testing.assert_allclose(merged.vertices, [[0, 0, 0], [2, 0, 0], [2, 1, 0], [5, 5, 1], [6, 5, 1]])
    assert merged.offsets.tolist() == [0, 3, 5]


def test_nearest_free_point_is_the_nearest_with_the_smallest_index_on_ties():
    # the block search (compiled with Numba when installed) against a brute-force search
    from nanofactorysystem.aerobasic.slicer import contour_paths as module

    rng = np.random.default_rng(11)
    for _ in range(40):
        rows, cols = rng.integers(1, 40, 2)
        free = rng.random(rows * cols) < rng.uniform(0.01, 0.5)
        if not free.any():
            continue
        block = int(rng.integers(1, 6))
        counts = np.zeros(((rows + block - 1) // block, (cols + block - 1) // block), dtype=np.int64)
        for index in np.flatnonzero(free):
            counts[index // cols // block, index % cols // block] += 1
        pu, pv = 0.25, float(rng.choice([0.25, 0.4]))
        pos = rng.uniform(-2, max(rows, cols) * 0.5, 2)
        found = module._nearest_free(free, counts, rows, cols, block, pu, pv, pos[0], pos[1])
        candidates = np.flatnonzero(free)
        d2 = ((candidates % cols + 0.5) * pu - pos[0]) ** 2 + ((candidates // cols + 0.5) * pv - pos[1]) ** 2
        assert found == candidates[np.lexsort((candidates, d2))[0]]


def test_plain_python_walk_equals_the_compiled_one():
    # without Numba the same kernel runs as plain Python: both give the same paths
    from nanofactorysystem.aerobasic.slicer import contour_paths as module

    if not module.HAVE_NUMBA:
        pytest.skip("Numba not installed: only the plain-Python kernel exists")
    rng = np.random.default_rng(12)
    z = np.round(rng.uniform(0, 0.3, (17, 23)) / 0.05) * 0.05
    z[rng.random(z.shape) < 0.3] = np.nan
    heights, free = np.nan_to_num(z).ravel(), np.isfinite(z).ravel()
    args = (heights, None, 17, 23, 0.25, 0.25, np.full(8, 0.5), 1.0, 2.0, 1e-6, module._STEP_ROWS,
            module._STEP_COLS, module._BLOCK)
    compiled = module._walk(*(args[:1] + (free.copy(),) + args[2:]))
    plain = module._walk.py_func(*(args[:1] + (free.copy(),) + args[2:]))
    assert all(np.array_equal(a, b) for a, b in zip(compiled, plain))
