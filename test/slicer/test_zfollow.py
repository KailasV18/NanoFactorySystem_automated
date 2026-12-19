"""Z-following slicing core (design docs/design/Z_FOLLOWING_SLICING.md §3, §6, §9).

Tolerances: heights are compared within 1e-9 µm (floating point of k·Δ and of the height step), simplified paths
within ``z_tolerance_um`` + 1e-12.
"""
import numpy as np
import pytest

from nanofactorysystem.aerobasic.slicer.zfollow import (ZFollowParameters, column_exposures, expected_height_after,
                                                         finishing_layer, layer_count, layer_exposure, line_paths,
                                                         plane_skipped, simplify_path, top_heights)

# heights of the design example (§3.4): Δ = 0.35, g = 0.1, s = 0.05
EXAMPLE_H = np.array([0.04, 0.30, 0.38, 0.62, 1.00, 0.70])
NAN = np.nan


def _params(**kw):
    kw.setdefault("slice_um", 0.35)
    kw.setdefault("min_top_gap_um", 0.10)
    kw.setdefault("z_step_um", 0.05)
    return ZFollowParameters(**kw)


def _layers(top, params):
    n = layer_count(top, params)
    return [layer_exposure(top, k, params, n) for k in range(n)]


def test_design_example_band():
    params = _params()
    top = top_heights(EXAMPLE_H, params)
    np.testing.assert_allclose(top, [0.05, 0.30, 0.40, 0.60, 1.00, 0.70], atol=1e-9)
    assert list(finishing_layer(top, params)) == [0, 0, 1, 1, 2, 2]
    assert list(plane_skipped(top, params)) == [True, False, True, False, False, False]
    layers = _layers(top, params)
    assert len(layers) == 3
    assert [layer.plane_um for layer in layers] == pytest.approx([0.0, 0.35, 0.70])
    assert [layer.plane.astype(int).tolist() for layer in layers] == [[0, 1, 1, 1, 1, 1],
                                                                      [0, 0, 0, 1, 1, 1],
                                                                      [0, 0, 0, 0, 1, 1]]
    np.testing.assert_allclose(layers[0].top_um, [0.05, 0.30, NAN, NAN, NAN, NAN], atol=1e-9)
    np.testing.assert_allclose(layers[1].top_um, [NAN, NAN, 0.40, 0.60, NAN, NAN], atol=1e-9)
    np.testing.assert_allclose(layers[2].top_um, [NAN, NAN, NAN, NAN, 1.00, NAN], atol=1e-9)


def test_design_example_columns():
    params = _params()
    top = top_heights(EXAMPLE_H, params)
    expected = [[0.05], [0.0, 0.30], [0.0, 0.40], [0.0, 0.35, 0.60], [0.0, 0.35, 0.70, 1.00], [0.0, 0.35, 0.70]]
    for t, heights in zip(top, expected):
        assert column_exposures(t, params) == pytest.approx(heights)


def test_design_example_surface_writes_all_tops_in_the_last_layer():
    params = _params(method="surface")
    top = top_heights(EXAMPLE_H, params)
    layers = _layers(top, params)
    assert [layer.is_surface for layer in layers] == [False, False, True]
    np.testing.assert_allclose(layers[2].top_um, [0.05, 0.30, 0.40, 0.60, 1.00, NAN], atol=1e-9)
    band = _layers(top, _params())
    for surface_layer, band_layer in zip(layers, band):
        assert (surface_layer.plane == band_layer.plane).all()


def test_a_structure_of_3_5_um_has_ten_layers_above_the_socket():
    params = _params()
    top = top_heights(np.array([3.5, 3.2]), params)
    layers = _layers(top, params)
    assert len(layers) == 11  # layer 0 is the socket top, then 0.35 … 3.50
    assert layers[-1].plane_um == pytest.approx(3.5)
    assert layers[-2].top_um[1] == pytest.approx(3.2)  # 3.15 + 0.05: the plane 3.15 is skipped for it
    assert not layers[-2].plane[1] and layers[-3].plane[1]


def _exposures_from_layers(layers, shape):
    columns = [[] for _ in range(int(np.prod(shape)))]
    for layer in layers:
        for index in np.flatnonzero(layer.plane.ravel()):
            columns[index].append(layer.plane_um)
        for index in np.flatnonzero(layer.tops.ravel()):
            columns[index].append(float(layer.top_um.ravel()[index]))
    return [sorted(column) for column in columns]


@pytest.mark.parametrize("slice_um, gap_um, step_um", [(0.2, 0.0, None), (0.35, 0.05, 0.05), (0.35, 0.10, 0.05),
                                                       (0.35, 0.10, None), (0.5, 0.2, 0.1)])
@pytest.mark.parametrize("low_columns", ["print", "skip"])
def test_invariants_on_random_maps(slice_um, gap_um, step_um, low_columns):
    rng = np.random.default_rng(1234)
    heights = rng.uniform(0, 2.0, size=(20, 30))
    heights[rng.random(heights.shape) < 0.1] = 0.0  # socket only
    per_method = {}
    for method in ("band", "surface"):
        params = ZFollowParameters(slice_um, gap_um, z_step_um=step_um, method=method, low_columns=low_columns)
        top = top_heights(heights, params)
        layers = _layers(top, params)
        assert len(layers) == int(np.floor(np.nanmax(top) / slice_um + 1e-9)) + 1
        columns = _exposures_from_layers(layers, heights.shape)
        per_method[method] = columns
        for t, exposures in zip(top.ravel(), columns):
            assert exposures == pytest.approx(column_exposures(t, params), abs=1e-12)
            if np.isnan(t):
                assert exposures == []
                continue
            assert exposures[-1] == pytest.approx(t, abs=1e-12)
            if step_um is not None:
                assert t / step_um == pytest.approx(round(t / step_um), abs=1e-6)
            if t < gap_um:  # only with "print": one exposure at the top
                assert low_columns == "print" and len(exposures) == 1
                continue
            steps = np.diff(exposures)
            assert np.all(steps >= gap_um - 1e-9)                 # no double exposure closer than g
            assert np.all(steps < slice_um + gap_um + 1e-9)       # at most one plane skipped
        if method == "band":
            for layer in layers:
                tops = layer.top_um[layer.tops]
                if tops.size:  # Z moves at most Δ − s above the plane of the layer
                    assert tops.min() >= layer.plane_um - 1e-9
                    assert tops.max() <= layer.plane_um + slice_um - (step_um or 0.0) + 1e-9
    assert per_method["band"] == per_method["surface"]


def test_low_columns_default_is_print():
    """ Decision Z5b (2026-12-19): columns lower than g are printed once at their height. """

    params = ZFollowParameters(0.35, 0.1)
    assert params.low_columns == "print"
    np.testing.assert_allclose(top_heights(np.array([0.0, 0.05, 0.4]), params), [NAN, 0.05, 0.4])


def test_low_columns_skip_rounding_and_top_offset():
    heights = np.array([0.0, 0.05, 0.4, 0.024, 0.36])
    np.testing.assert_allclose(top_heights(heights, _params(low_columns="skip")), [NAN, NAN, 0.4, NAN, 0.35])
    np.testing.assert_allclose(top_heights(heights, _params()), [NAN, 0.05, 0.4, NAN, 0.35])
    np.testing.assert_allclose(top_heights(heights, _params(top_offset_um=0.1, z_step_um=None)),
                               [NAN, NAN, 0.3, NAN, 0.26])


def test_expected_height_after():
    params = _params()
    top = top_heights(EXAMPLE_H, params)
    np.testing.assert_allclose(expected_height_after(top, 0, params), [0.05, 0.30, 0.0, 0.0, 0.0, 0.0], atol=1e-9)
    np.testing.assert_allclose(expected_height_after(top, 1, params), [0.05, 0.30, 0.40, 0.60, 0.35, 0.35],
                               atol=1e-9)
    np.testing.assert_allclose(expected_height_after(top, 2, params), [0.05, 0.30, 0.40, 0.60, 1.00, 0.70],
                               atol=1e-9)


def test_invalid_parameters():
    with pytest.raises(ValueError):
        ZFollowParameters(0.35, 0.35)
    with pytest.raises(ValueError):
        ZFollowParameters(0.35, 0.1, method="skin")
    with pytest.raises(ValueError):
        ZFollowParameters(0.35, 0.1, steep_mode="wait")
    with pytest.raises(ValueError):
        ZFollowParameters(0.35, 0.1, max_slope=0)
    with pytest.raises(ValueError, match="multiple"):
        ZFollowParameters(0.35, 0.1, z_step_um=0.04)
    with pytest.raises(ValueError):
        layer_exposure(top_heights(EXAMPLE_H, _params()), 3, _params())
    assert _params().levels_per_layer == 7


# ------------------------------------------------------------------------------------------------ paths


def test_flat_run_is_one_segment_like_the_raster():
    params = _params(max_slope=0.2)
    paths = line_paths(np.array([NAN, 0.25, 0.25, 0.25, NAN, 0.25]), 0.5, -1.5, params)
    assert len(paths) == 2
    np.testing.assert_allclose(paths[0], [[-1.0, 0.25], [0.5, 0.25]])
    np.testing.assert_allclose(paths[1], [[1.0, 0.25], [1.5, 0.25]])


def test_ramp_is_kept_with_flat_pixel_ends():
    params = _params(max_slope=1.0)
    z = np.linspace(0.3, 0.6, 7)
    (path,) = line_paths(z, 0.25, 0.0, params)
    np.testing.assert_allclose(path, [[0.0, 0.3], [0.125, 0.3], [1.625, 0.6], [1.75, 0.6]], atol=1e-12)


def test_steep_step_splits_or_holds():
    z = np.array([0.3, 0.3, 0.6, 0.6])
    split = line_paths(z, 0.25, 0.0, _params(max_slope=0.2))
    assert len(split) == 2
    np.testing.assert_allclose(split[0][-1], [0.5, 0.3])
    np.testing.assert_allclose(split[1][0], [0.5, 0.6])
    (held,) = line_paths(z, 0.25, 0.0, _params(max_slope=0.2, steep_mode="hold"))
    np.testing.assert_allclose(held, [[0.0, 0.3], [0.5, 0.3], [0.5, 0.6], [1.0, 0.6]])
    (ramp,) = line_paths(z, 0.25, 0.0, _params(max_slope=None))
    np.testing.assert_allclose(ramp, [[0.0, 0.3], [0.375, 0.3], [0.625, 0.6], [1.0, 0.6]])


def test_simplification_keeps_the_tolerance():
    rng = np.random.default_rng(7)
    z = 0.3 + np.cumsum(rng.normal(0, 0.004, 400))
    params = _params(z_tolerance_um=0.005)
    (path,) = line_paths(z, 0.25, 0.0, params)
    centres = (np.arange(400) + 0.5) * 0.25
    assert np.max(np.abs(np.interp(centres, path[:, 0], path[:, 1]) - z)) <= 0.005 + 1e-12
    assert len(path) < 402
    exact = line_paths(z, 0.25, 0.0, _params(z_tolerance_um=0.0))[0]
    assert len(exact) <= 402 and np.max(np.abs(np.interp(centres, exact[:, 0], exact[:, 1]) - z)) <= 1e-12


def test_simplify_path_short_and_reversed():
    path = np.array([[2.0, 0.1], [1.0, 0.1], [0.0, 0.1]])
    np.testing.assert_allclose(simplify_path(path, 0.001), [[2.0, 0.1], [0.0, 0.1]])
    np.testing.assert_allclose(simplify_path(path[:2], 0.001), path[:2])


def _reference_line_paths(z_line_um, pitch_along_um, start_um, params):
    """ line_paths as first written in T271 (one section loop, Douglas–Peucker on every section); T277 must give
    exactly the same arrays. """

    from nanofactorysystem.aerobasic.slicer.zfollow import EPS_UM

    z = np.asarray(z_line_um, dtype=float)
    exposed = np.isfinite(z)
    padded = np.concatenate(([False], exposed, [False])).astype(np.int8)
    edges = np.flatnonzero(np.diff(padded)).reshape(-1, 2)
    paths = []
    for i0, i1 in edges:
        zr = z[i0:i1]
        centres = start_um + (np.arange(i0, i1) + 0.5) * pitch_along_um
        steep = np.zeros(max(0, len(zr) - 1), dtype=bool)
        if params.max_slope is not None and len(zr) > 1:
            steep = np.abs(np.diff(zr)) / pitch_along_um > params.max_slope + EPS_UM
        sections = [[(start_um + i0 * pitch_along_um, zr[0])]]
        holds = []
        for i in range(len(zr)):
            sections[-1].append((centres[i], zr[i]))
            if i < len(zr) - 1 and steep[i]:
                edge = start_um + (i0 + i + 1) * pitch_along_um
                sections[-1].append((edge, zr[i]))
                sections.append([(edge, zr[i + 1])])
                if params.steep_mode == "hold":
                    holds.append(len(sections) - 1)
        sections[-1].append((start_um + i1 * pitch_along_um, zr[-1]))
        simplified = [simplify_path(np.array(section), params.z_tolerance_um) for section in sections]
        current = simplified[0]
        for index in range(1, len(simplified)):
            if index in holds:
                current = np.vstack([current, simplified[index]])
            else:
                paths.append(current)
                current = simplified[index]
        paths.append(current)
    return paths


@pytest.mark.parametrize("max_slope, steep_mode, tol", [(None, "split", 0.005), (0.2, "split", 0.005),
                                                        (0.2, "hold", 0.0), (1.0, "hold", 0.02)])
def test_fast_line_paths_equal_the_reference(max_slope, steep_mode, tol):
    rng = np.random.default_rng(277)
    params = _params(max_slope=max_slope, steep_mode=steep_mode, z_tolerance_um=tol)
    for _ in range(300):
        n = int(rng.integers(1, 60))
        kind = rng.integers(0, 3)
        z = (np.round(rng.uniform(0, 1, n), 1) if kind == 0 else np.cumsum(rng.normal(0, 0.03, n)) if kind == 1
             else np.repeat(rng.uniform(0, 1, (n + 4) // 5), 5)[:n])
        z[rng.random(n) < 0.15] = np.nan
        fast = line_paths(z, 0.25, -3.0, params)
        reference = _reference_line_paths(z, 0.25, -3.0, params)
        assert len(fast) == len(reference)
        for f, r in zip(fast, reference):
            assert np.array_equal(f, r)


@pytest.mark.parametrize("tol", [0.0, 0.005, 0.05])
def test_batch_simplification_equals_one_by_one(tol):
    from nanofactorysystem.aerobasic.slicer.zfollow import simplify_paths

    rng = np.random.default_rng(int(tol * 1000) + 1)
    paths = []
    for _ in range(400):
        n = int(rng.integers(2, 50))
        s = np.cumsum(rng.uniform(0.1, 1.0, n)) * (1 if rng.random() < 0.5 else -1)
        z = np.round(rng.normal(0, 0.05, n), 2) if rng.random() < 0.5 else np.cumsum(rng.normal(0, 0.01, n))
        if rng.random() < 0.2:
            z = np.tile([0.0, 0.1], n)[:n]  # equal deviations: the first largest one must win
        paths.append(np.column_stack([s, z]))
    batch = simplify_paths(paths, tol)
    assert len(batch) == len(paths)
    for b, path in zip(batch, paths):
        assert np.array_equal(b, simplify_path(path, tol))
    assert simplify_paths([], tol) == []


@pytest.mark.parametrize("min_length", [0.0, 0.6])
def test_layer_paths_equal_line_paths_row_by_row(min_length):
    from nanofactorysystem.aerobasic.slicer.zfollow import layer_paths

    rng = np.random.default_rng(31)
    lines = np.round(rng.uniform(0, 1, (25, 40)), 1)
    lines[rng.random(lines.shape) < 0.2] = np.nan
    lines[3] = np.nan  # an empty line
    for params in (_params(max_slope=0.2), _params(max_slope=0.2, steep_mode="hold"), _params()):
        result = layer_paths(lines, 0.25, -5.0, params, min_length)
        paths = result.paths()
        expected = [(row, path) for row in range(len(lines))
                    for path in _reference_line_paths(lines[row], 0.25, -5.0, params)
                    if abs(path[-1, 0] - path[0, 0]) >= min_length]
        assert len(paths) == len(expected) and list(result.line) == [row for row, _ in expected]
        for path, (_, reference) in zip(paths, expected):
            assert np.array_equal(path, reference)
