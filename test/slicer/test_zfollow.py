"""Z-following slicing core (T271, design docs/design/Z_FOLLOWING_SLICING.md §3, §6, §9).

Tolerances: heights are compared within 1e-9 µm (exact arithmetic of k·p), simplified paths within
``z_tolerance_um`` + 1e-12.
"""
import numpy as np
import pytest

from nanofactorysystem.aerobasic.slicer.zfollow import (ZFollowParameters, exposure_stack, expected_height_after,
                                                         finishing_layer, layer_count, layer_exposure, line_paths,
                                                         simplify_path, top_heights)

EXAMPLE_T = np.array([0.08, 0.30, 0.58, 0.62, 1.00])
NAN = np.nan


def _params(**kw):
    kw.setdefault("slice_um", 0.35)
    kw.setdefault("min_top_gap_um", 0.10)
    return ZFollowParameters(**kw)


@pytest.mark.parametrize("method, expected", [
    ("band", [[NAN, 0.30, 0.25, 0.25, 0.25],
              [NAN, NAN, 0.58, 0.50, 0.50],
              [NAN, NAN, NAN, 0.62, 0.75],
              [NAN, NAN, NAN, NAN, 1.00]]),
    ("surface", [[NAN, NAN, 0.25, 0.25, 0.25],
                 [NAN, NAN, NAN, 0.50, 0.50],
                 [NAN, NAN, NAN, NAN, 0.75],
                 [NAN, 0.30, 0.58, 0.62, 1.00]]),
])
def test_design_example(method, expected):
    params = _params(method=method)
    top = top_heights(EXAMPLE_T, params)
    assert np.isnan(top[0])
    assert layer_count(top, params) == 4
    np.testing.assert_allclose(exposure_stack(top, params), expected, atol=1e-9)
    assert list(finishing_layer(top, params)) == [0, 1, 2, 3, 4]


def test_layer_kinds_of_the_example():
    band, surface = _params(method="band"), _params(method="surface")
    top = top_heights(EXAMPLE_T, band)
    assert [layer_exposure(top, k, band).is_surface for k in range(1, 5)] == [True, True, True, True]
    assert [layer_exposure(top, k, surface).is_surface for k in range(1, 5)] == [False, False, False, True]
    assert layer_exposure(top, 2, band).plane_um == pytest.approx(0.5)


def _columns(stack):
    """ Finite exposures per column in layer order. """

    return [column[np.isfinite(column)] for column in stack.reshape(stack.shape[0], -1).T]


@pytest.mark.parametrize("slice_um, gap_um", [(0.2, 0.0), (0.35, 0.05), (0.35, 0.10), (0.5, 0.2)])
def test_invariants_on_random_maps(slice_um, gap_um):
    rng = np.random.default_rng(1234)
    heights = rng.uniform(0, 2.0, size=(20, 30))
    heights[rng.random(heights.shape) < 0.1] = 0.0  # socket only
    stacks = {}
    for method in ("band", "surface"):
        params = ZFollowParameters(slice_um, gap_um, method=method)
        top = top_heights(heights, params)
        t_max = np.nanmax(top)
        n_layers = layer_count(top, params)
        assert n_layers == int(np.floor((t_max - gap_um) / params.pitch_um + 1e-9)) + 1
        stack = exposure_stack(top, params)
        stacks[method] = stack
        for t, exposures in zip(top.ravel(), _columns(stack)):
            if np.isnan(t):
                assert exposures.size == 0
                continue
            assert exposures[-1] == pytest.approx(t, abs=1e-12)
            steps = np.diff(np.concatenate(([0.0], exposures)))
            assert np.all(steps <= slice_um + 1e-9)
            assert steps[-1] >= gap_um - 1e-9
            assert np.allclose(steps[:-1], params.pitch_um, atol=1e-9)
        if method == "band":
            for layer in stack:
                exposed = layer[np.isfinite(layer)]
                if exposed.size:
                    assert np.ptp(exposed) < max(params.pitch_um, gap_um) + 1e-9
    for band, surface in zip(_columns(stacks["band"]), _columns(stacks["surface"])):
        np.testing.assert_allclose(np.sort(band), np.sort(surface), atol=1e-12)


def test_low_columns_and_top_offset():
    heights = np.array([0.0, 0.05, 0.4])
    skip = _params()
    assert np.isnan(top_heights(heights, skip)[:2]).all()
    printed = _params(low_columns="print")
    top = top_heights(heights, printed)
    np.testing.assert_allclose(exposure_stack(top, printed)[0], [NAN, 0.05, 0.25])
    offset = _params(top_offset_um=0.1)
    np.testing.assert_allclose(top_heights(heights, offset), [NAN, NAN, 0.3])


def test_expected_height_after():
    params = _params()
    top = top_heights(EXAMPLE_T, params)
    np.testing.assert_allclose(expected_height_after(top, 0, params), 0.0)
    np.testing.assert_allclose(expected_height_after(top, 2, params), [0.0, 0.30, 0.58, 0.50, 0.50])
    np.testing.assert_allclose(expected_height_after(top, 4, params), [0.0, 0.30, 0.58, 0.62, 1.00])


def test_invalid_parameters():
    with pytest.raises(ValueError):
        ZFollowParameters(0.35, 0.35)
    with pytest.raises(ValueError):
        ZFollowParameters(0.35, 0.1, method="skin")
    with pytest.raises(ValueError):
        ZFollowParameters(0.35, 0.1, steep_mode="wait")
    with pytest.raises(ValueError):
        ZFollowParameters(0.35, 0.1, max_slope=0)
    with pytest.raises(ValueError):
        layer_exposure(top_heights(EXAMPLE_T, _params()), 5, _params())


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
