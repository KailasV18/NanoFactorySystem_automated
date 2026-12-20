"""HeightMap_IFOV: characterisation of the existing modes (T272) and the z-following mode (T273).

The first part pins the slicing, rastering, statistics and JSON of the modes that existed before T273
(uniform, adaptive, z_levels); T273 only added JSON keys. The program text is pinned by the golden case
``height_map_ifov_63x`` in test_golden_programs.py. The second part tests ``slicing_mode="z_following"``
(design docs/design/Z_FOLLOWING_SLICING.md). Heights in µm, compared within 1e-9.
"""
import json

import numpy as np
import pytest

from nanofactorysystem.aerobasic.programs.drawings.base import structure_from_json
from nanofactorysystem.aerobasic.programs.drawings.height_map import HeightMap_IFOV, read_height_png
from nanofactorysystem.aerobasic.programs.drawings.lines import HatchingDirection
from nanofactorysystem.devices.coordinate_system import Point3D

H = np.array([[0.0, 0.25, 0.5, 0.75], [0.1, 0.3, 0.6, 0.0], [1.0, 0.5, 0.25, 0.2]])
FULL = [[1, 1, 1, 1]] * 3
OLD_JSON_KEYS = [
    "adaptive_slicing", "alternating_hatch", "center", "gray_offset", "hatch_size", "hatching_direction",
    "height_map", "height_per_gray_value", "max_levels", "min_segment_length", "objective", "origin",
    "pixel_pitch", "png_sha256", "power", "serpentine", "slice_size", "socket_hatch_size", "socket_height",
    "socket_slice_size", "velocity", "z_levels"]
Z_FOLLOWING_JSON_KEYS = ["slicing_mode", "z_method", "min_top_gap", "z_step", "top_offset", "surface_speed",
                         "z_tolerance", "max_slope", "steep_mode", "low_columns", "path_mode",
                         "plane_path_mode"]


def structure(**kw):
    kw.setdefault("slice_size", 0.25)
    kw.setdefault("power", 1.0)
    socket = kw.pop("socket_height", 0.5)
    pitch = kw.pop("pixel_pitch", 1.0)
    return HeightMap_IFOV(Point3D(0, 0, -1), kw.pop("height_map", H), pitch, socket, **kw)


def summary(s):
    return [(kind, round(z, 9), mask.astype(int).tolist()) for kind, z, mask in s.layers()]


def test_uniform_slicing():
    s = structure()
    assert s.socket_levels() == [0.0, 0.25, 0.5]
    assert s.structure_levels() == [0.25, 0.5, 0.75, 1.0]
    assert summary(s) == [
        ("socket", 0.0, FULL), ("socket", 0.25, FULL), ("socket", 0.5, FULL),
        ("structure", 0.75, [[0, 1, 1, 1], [0, 1, 1, 0], [1, 1, 1, 1]]),
        ("structure", 1.0, [[0, 0, 1, 1], [0, 0, 1, 0], [1, 1, 0, 0]]),
        ("structure", 1.25, [[0, 0, 0, 1], [0, 0, 0, 0], [1, 0, 0, 0]]),
        ("structure", 1.5, [[0, 0, 0, 0], [0, 0, 0, 0], [1, 0, 0, 0]]),
    ]


def _reference_raster_segments(s, mask, direction, hatch_size=None):
    """ The per-line loop that raster_segments used before it was vectorised (kept as reference). """

    from nanofactorysystem.aerobasic.programs.drawings.height_map import _runs

    positions, index, get_line, along_pitch, along_extent, to_xy = s._raster_lines(direction, hatch_size)
    segments, forward = [], True
    for position, i in zip(positions, index):
        runs = _runs(get_line(mask, i))
        starts = -along_extent / 2 + runs[:, 0] * along_pitch
        ends = -along_extent / 2 + runs[:, 1] * along_pitch
        keep = (ends - starts) >= s.min_segment_length
        line = [(*to_xy(float(a), float(position)), *to_xy(float(b), float(position)))
                for a, b in zip(starts[keep], ends[keep])]
        if not line:
            continue
        if s.serpentine and not forward:
            line = [(c, d, a, b) for a, b, c, d in reversed(line)]
        segments += line
        forward = not forward
    return segments


@pytest.mark.parametrize("origin", ["upper", "lower"])
@pytest.mark.parametrize("serpentine", [True, False])
def test_vectorised_raster_segments_equal_the_per_line_loop(origin, serpentine):
    rng = np.random.default_rng(7)
    heights = np.round(rng.uniform(0, 1, (13, 19)), 2)
    s = structure(height_map=heights, pixel_pitch=(0.5, 0.75), origin=origin, serpentine=serpentine,
                  min_segment_length=1.0)
    for _ in range(4):
        mask = rng.random(heights.shape) < rng.uniform(0.1, 0.9)
        for direction in (HatchingDirection.X, HatchingDirection.Y):
            for hatch in (None, 1.0):
                expected = _reference_raster_segments(s, mask, direction, hatch)
                assert s.raster_segment_array(mask, direction, hatch).tolist() == [list(e) for e in expected]
    assert s.raster_segment_array(np.zeros(heights.shape, bool), HatchingDirection.X).shape == (0, 4)


def test_adaptive_slicing_hits_every_height():
    s = structure(adaptive_slicing=True)
    np.testing.assert_allclose(s.structure_levels(), [0.1, 0.2, 0.25, 0.3, 0.5, 0.6, 0.75, 1.0], atol=1e-9)
    layers = summary(s)
    assert [z for _, z, _ in layers] == [0.0, 0.25, 0.5, 0.6, 0.7, 0.75, 0.8, 1.0, 1.1, 1.25, 1.5]
    assert layers[3] == ("structure", 0.6, [[0, 1, 1, 1], [1, 1, 1, 0], [1, 1, 1, 1]])
    assert layers[6] == ("structure", 0.8, [[0, 0, 1, 1], [0, 1, 1, 0], [1, 1, 0, 0]])


def test_adaptive_slicing_refuses_too_many_heights():
    with pytest.raises(ValueError, match="max_levels"):
        structure(adaptive_slicing=True, max_levels=3).layers()


def test_explicit_z_levels():
    s = structure(z_levels=[0.6, 0.3, -0.1])
    assert s.structure_levels() == [0.3, 0.6]
    assert summary(s)[3:] == [("structure", 0.8, [[0, 0, 1, 1], [0, 1, 1, 0], [1, 1, 0, 0]]),
                              ("structure", 1.1, [[0, 0, 0, 1], [0, 0, 1, 0], [1, 0, 0, 0]])]


def test_without_socket_the_bottom_layer_is_at_zero():
    assert summary(structure(socket_height=0.0)) == [
        ("structure", 0.0, [[0, 1, 1, 1], [0, 1, 1, 0], [1, 1, 1, 1]]),
        ("structure", 0.25, [[0, 1, 1, 1], [0, 1, 1, 0], [1, 1, 1, 1]]),
        ("structure", 0.5, [[0, 0, 1, 1], [0, 0, 1, 0], [1, 1, 0, 0]]),
        ("structure", 0.75, [[0, 0, 0, 1], [0, 0, 0, 0], [1, 0, 0, 0]]),
        ("structure", 1.0, [[0, 0, 0, 0], [0, 0, 0, 0], [1, 0, 0, 0]]),
    ]


def test_socket_slice_size():
    assert structure(socket_height=1.0, socket_slice_size=0.4).socket_levels() == [0.0, 0.5, 1.0]


def as_tuples(segments):
    return [((a.X, a.Y), (b.X, b.Y)) for a, b in segments]


def test_raster_segments_and_hatch_size():
    s = structure(pixel_pitch=(1.0, 2.0), hatch_size=1.0)
    top = s.layers()[-1][2]
    assert as_tuples(s.raster_segments(top, HatchingDirection.Y)) == [
        ((-2.0, -2.5), (-1.0, -2.5)), ((-1.0, -1.5), (-2.0, -1.5))]
    assert as_tuples(s.raster_segments(top, HatchingDirection.X)) == [((-1.5, -3.0), (-1.5, -1.0))]


def test_origin_and_serpentine():
    lower = structure(serpentine=False, origin="lower")
    assert as_tuples(lower.raster_segments(lower.layers()[-1][2], HatchingDirection.Y)) == [
        ((-2.0, 1.0), (-1.0, 1.0))]
    s = structure()
    mask = s.layers()[3][2]
    forward = as_tuples(structure(serpentine=False).raster_segments(mask, HatchingDirection.Y))
    snake = as_tuples(s.raster_segments(mask, HatchingDirection.Y))
    assert forward[0] == snake[0] and snake[1] == (forward[1][1], forward[1][0])


def test_min_segment_length_drops_short_runs():
    s = structure(min_segment_length=1.5)
    segments = s.raster_segments(s.layers()[-2][2], HatchingDirection.Y)
    assert segments == []


def test_statistics():
    stats = structure().statistics()
    assert stats["size_um"] == (4.0, 3.0, 1.5)
    assert stats["pixels"] == (4, 3)
    assert (stats["layers"], stats["socket_layers"], stats["lines"], stats["max_lines_per_layer"]) == (7, 3, 18, 3)
    assert stats["length_mm"] == pytest.approx(0.053)
    assert stats["writing_time_min"] == pytest.approx(0.053 / 5 / 60)
    assert [layer["kind"] for layer in stats["per_layer"]] == ["socket"] * 3 + ["structure"] * 4


def test_json_round_trip_keeps_the_layers():
    s = structure(adaptive_slicing=True, alternating_hatch=True, hatching_direction=HatchingDirection.X)
    data = json.loads(json.dumps(s.to_json()))
    # the keys before T273 plus the z-following fields T273 added
    assert sorted(data["__init__"]) == sorted(OLD_JSON_KEYS + Z_FOLLOWING_JSON_KEYS)
    rebuilt = structure_from_json(data)
    assert summary(rebuilt) == summary(s)
    assert data["layer_z_um"] == pytest.approx([z for _, z, _ in s.layers()])


@pytest.mark.parametrize("kw", [{}, {"adaptive_slicing": True}, {"z_levels": [0.3, 0.6]}])
def test_json_stored_before_z_following_loads_unchanged(kw):
    s = structure(**kw)
    data = json.loads(json.dumps(s.to_json()))
    for key in Z_FOLLOWING_JSON_KEYS:
        del data["__init__"][key]
    rebuilt = structure_from_json(data)
    assert rebuilt.slicing_mode == s.slicing_mode and summary(rebuilt) == summary(s)


def test_png_is_read_in_16_bit(tmp_path):
    cv2 = pytest.importorskip("cv2")
    gray = np.array([[0, 2500, 5000], [7500, 10000, 100]], dtype=np.uint16)
    path = tmp_path / "map.png"
    cv2.imwrite(str(path), gray)
    np.testing.assert_allclose(read_height_png(path, 1e-4), gray * 1e-4)
    np.testing.assert_allclose(read_height_png(path, 1e-4, gray_offset=200), np.clip(gray - 200.0, 0, None) * 1e-4)
    s = HeightMap_IFOV.from_png(path, 0.25, 1e-4, 0.25, slice_size=0.25)
    assert s.png_sha256 and structure_from_json(json.loads(json.dumps(s.to_json()))).png_sha256 == s.png_sha256
    cv2.imwrite(str(tmp_path / "map8.png"), gray.astype(np.uint8))
    with pytest.raises(ValueError, match="16-bit"):
        read_height_png(tmp_path / "map8.png", 1e-4)


def test_invalid_input():
    with pytest.raises(ValueError):
        structure(height_map=np.array([[0.1, -0.1]]))
    with pytest.raises(ValueError):
        structure(height_map=np.array([[0.1, np.nan]]))
    with pytest.raises(ValueError):
        structure(slice_size=0)
    with pytest.raises(ValueError):
        structure(origin="middle")


# ------------------------------------------------------------------------------------------------ z-following (T273)

from nanofactorysystem.aerobasic.programs.drawings.lines import IFOV_Z_SPEED_MM_S  # noqa: E402
from nanofactorysystem.devices.coordinate_system import CoordinateSystem, DropDirection, Unit  # noqa: E402

# Design §3.4: Δ = 0.35, g = 0.1, s = 0.05; one column per case, two raster lines (rows).
# Tops 0.05 (lower than g), 0.30, 0.40 (plane 0.35 skipped), 0.60, 1.00, 0.70 (= plane 0.70)
NAN = np.nan
EXAMPLE = np.array([[0.04, 0.30, 0.38, 0.62, 1.00, 0.70]] * 2)


def zf_structure(**kw):
    kw.setdefault("slice_size", 0.35)
    kw.setdefault("min_top_gap", 0.1)
    kw.setdefault("z_step", 0.05)
    kw.setdefault("power", 1.0)
    kw.setdefault("max_slope", None)
    kw.setdefault("height_map", EXAMPLE)
    return structure(slicing_mode="z_following", **kw)


def test_z_following_needs_the_minimum_top_gap():
    with pytest.raises(ValueError, match="min_top_gap"):
        structure(slicing_mode="z_following", slice_size=0.35)
    with pytest.raises(ValueError, match="min_top_gap"):
        zf_structure(min_top_gap=0.35)
    with pytest.raises(ValueError, match="z_levels"):
        zf_structure(z_levels=[0.3])
    with pytest.raises(ValueError, match="contradicts"):
        zf_structure(adaptive_slicing=True)
    with pytest.raises(ValueError, match="slicing_mode"):
        structure(slicing_mode="grayscale")
    with pytest.raises(ValueError, match="max_slope"):
        zf_structure(max_slope="fast")
    with pytest.raises(ValueError, match="method"):
        zf_structure(z_method="skin")
    with pytest.raises(ValueError, match="multiple"):
        zf_structure(z_step=0.04)
    with pytest.raises(ValueError, match="path_mode"):
        zf_structure(path_mode="spiral")
    assert structure(slicing_mode="adaptive").adaptive_slicing


@pytest.mark.parametrize("method, layers", [
    # socket 0.5 µm at Δ = 0.35: socket layers at 0 and 0.5; layer 0 has no plane of its own (the socket top)
    ("band", [("surface", 0.5, [1, 1, 0, 0, 0, 0]),
              ("bulk", 0.85, [0, 0, 0, 1, 1, 1]), ("surface", 0.85, [0, 0, 1, 1, 0, 0]),
              ("bulk", 1.2, [0, 0, 0, 0, 1, 1]), ("surface", 1.2, [0, 0, 0, 0, 1, 0])]),
    ("surface", [("bulk", 0.85, [0, 0, 0, 1, 1, 1]),
                 ("bulk", 1.2, [0, 0, 0, 0, 1, 1]), ("surface", 1.2, [1, 1, 1, 1, 1, 0])]),
])
def test_z_following_layers(method, layers):
    s = zf_structure(z_method=method)
    found = s.layers()
    assert [(kind, z) for kind, z, _ in found[:2]] == [("socket", 0.0), ("socket", 0.5)]
    assert [(kind, round(z, 9), mask[0].astype(int).tolist()) for kind, z, mask in found[2:]] == layers
    assert s.structure_levels() == pytest.approx([0.35, 0.70])


def test_z_following_without_socket_starts_with_a_flat_bottom_layer():
    # the column of 0.05 gets no bottom plane: its top is its only exposure (Z5b, no double exposure < g)
    s = zf_structure(socket_height=0.0)
    assert [(kind, round(z, 9), mask[0].astype(int).tolist()) for kind, z, mask in s.layers()[:2]] == \
           [("bulk", 0.0, [0, 1, 1, 1, 1, 1]), ("surface", 0.0, [1, 1, 0, 0, 0, 0])]
    np.testing.assert_allclose(s.layer_exposure(0).top_um[0], [0.05, 0.30, NAN, NAN, NAN, NAN])
    assert len(s.layers()) == 6


def test_low_columns_default_is_print():
    """ Decision Z5b: ``HeightMap_IFOV`` prints columns lower than ``min_top_gap`` by default. """

    s = zf_structure()
    assert s.low_columns == "print"
    assert s.zfollow_parameters().low_columns == "print"
    skip = zf_structure(low_columns="skip")
    assert skip.layers()[2][2][0].astype(int).tolist() == [0, 1, 0, 0, 0, 0]


def test_one_power_for_all_kinds_and_speeds_per_kind():
    # no separate bulk power (maintainer decision 2026-12-20): socket, planes and tops share ``power``
    s = zf_structure(z_method="surface", surface_speed=2.5)
    assert [s.layer_power(kind) for kind in ("socket", "bulk", "surface")] == [1.0, 1.0, 1.0]
    assert [s.layer_speed(kind) for kind in ("socket", "bulk", "surface")] == [None, None, 2.5]
    with pytest.raises(TypeError):
        zf_structure(bulk_power=2.0)


def _undirected(segments):
    return sorted(tuple(sorted([(round(a, 9), round(b, 9)), (round(c, 9), round(d, 9))])) for a, b, c, d in segments)


def zoned_plane_structure(**kw):
    # two separate zones per raster line, so cells and raster differ
    heights = np.zeros((12, 16))
    heights[:, :4] = 1.0
    heights[:, 10:14] = 1.0
    return zf_structure(height_map=heights, hatching_direction=HatchingDirection.Y, **kw)


@pytest.mark.parametrize("mode", ["raster", "cells", "auto"])
def test_plane_paths_write_the_same_raster_lines(mode):
    # decision P1 (T276): cells only reorder and reverse the raster segments of a plane
    s = zoned_plane_structure(plane_path_mode=mode)
    mask = next(mask for kind, _, mask in s.layers() if kind == "bulk")
    used, segments, paths = s.plane_geometry(mask, HatchingDirection.Y)
    assert paths is None and used in ("raster", "cells")
    assert _undirected(segments.tolist()) == _undirected(s.raster_segment_array(mask, HatchingDirection.Y).tolist())


def test_auto_takes_the_plane_paths_with_fewer_jumps():
    s = zoned_plane_structure(plane_path_mode="auto")
    stats = {mode: zoned_plane_structure(plane_path_mode=mode).statistics(compare_slice_size=None)
             for mode in ("raster", "cells", "auto")}
    bulk = {mode: [layer for layer in result["per_layer"] if layer["kind"] == "bulk"] for mode, result in stats.items()}
    for raster, cells, auto in zip(bulk["raster"], bulk["cells"], bulk["auto"]):
        assert auto["jump_s"] == min(raster["jump_s"], cells["jump_s"])
        assert auto["plane_paths"] in ("raster", "cells") and raster["plane_paths"] == "raster"
        assert auto["length_um"] == pytest.approx(raster["length_um"], abs=1e-9)
    assert sum(layer["jump_s"] for layer in bulk["cells"]) < sum(layer["jump_s"] for layer in bulk["raster"])
    assert s.statistics(compare_slice_size=None)["per_layer"][0].get("plane_paths") is None  # socket stays raster


def test_contour_planes_visit_every_plane_pixel_once_without_z(ifov_calibration):
    s = zoned_plane_structure(plane_path_mode="contour")
    mask = next(mask for kind, _, mask in s.layers() if kind == "bulk")
    used, segments, (vertices, offsets) = s.plane_geometry(mask, HatchingDirection.Y)
    assert used == "contour" and segments is None and np.all(vertices[:, 2] == 0.0)
    texts = layer_texts(s)
    plane = next(text for text in texts if "(bulk)" in text)
    assert "contour-following" in plane
    assert not any(line.startswith(("LINEAR", "RAPID")) and " Z" in line and " A" in line
                   for line in plane.splitlines())
    with pytest.raises(ValueError, match="plane_path_mode"):
        zf_structure(plane_path_mode="zigzag")


def test_max_slope_auto_follows_the_writing_speed():
    s = zf_structure(max_slope="auto")
    assert s.zfollow_parameters().max_slope == pytest.approx(IFOV_Z_SPEED_MM_S / 5.0)
    assert s.zfollow_parameters(2.5).max_slope == pytest.approx(IFOV_Z_SPEED_MM_S / 2.5)
    assert zf_structure(max_slope="auto", objective="Zeiss 20x").zfollow_parameters().max_slope == pytest.approx(0.1)
    with pytest.raises(ValueError):
        structure().zfollow_parameters()


def path_tuples(paths):
    return [[(p.X, p.Y, round(p.Z, 9)) for p in path] for path in paths]


def test_raster_paths_follow_the_tops_relative_to_the_plane():
    s = zf_structure(serpentine=True)
    exposure = s.layer_exposure(1)
    paths = s.raster_paths(exposure.top_um, HatchingDirection.Y, s.zfollow_parameters(),
                           z_reference=exposure.plane_um)
    # tops 0.40 and 0.60 at x = −0.5 and 0.5 (0.05 and 0.25 above the plane 0.35), ramp between the centres
    first = [(-1.0, -0.5, 0.05), (-0.5, -0.5, 0.05), (0.5, -0.5, 0.25), (1.0, -0.5, 0.25)]
    assert path_tuples(paths) == [first, [(x, 0.5, z) for x, _, z in reversed(first)]]


def test_steep_steps_split_the_path():
    s = zf_structure(max_slope=0.15)
    exposure = s.layer_exposure(1)
    paths = s.raster_paths(exposure.top_um, HatchingDirection.Y, s.zfollow_parameters(),
                           z_reference=exposure.plane_um)
    # the step of 0.2 µm over 1 µm is steeper than 0.15: the path ends at the pixel edge x = 0
    assert path_tuples(paths)[:2] == [[(-1.0, -0.5, 0.05), (0.0, -0.5, 0.05)], [(0.0, -0.5, 0.25), (1.0, -0.5, 0.25)]]
    assert len(paths) == 4


def test_contour_mode_writes_every_top_once():
    s = zf_structure(path_mode="contour", max_slope=0.2)
    for k in range(3):
        exposure = s.layer_exposure(k)
        vertices, offsets = s.contour_layer_vertices(exposure.top_um, s.zfollow_parameters(),
                                                     z_reference=exposure.plane_um)
        written = set()
        for a, b in zip(offsets[:-1], offsets[1:]):
            path = vertices[a:b]
            if len(path) == 2 and path[0, 1] == path[1, 1] and abs(path[1, 0] - path[0, 0] - 1.0) < 1e-9:
                points = [(path[0] + path[1]) / 2]  # a single pixel written across its cell
            else:
                points = []
                for p, q in zip(path[:-1], path[1:]):
                    n = int(round(max(abs(q[0] - p[0]), abs(q[1] - p[1]))))
                    points += [p + (q - p) * i / n for i in range(n + 1)]
            for x, y, z in points:
                written.add((round(x, 9), round(y, 9), round(z + exposure.plane_um, 9)))
        rows, cols = np.nonzero(exposure.tops)
        expected = {(round(c - 2.5, 9), round(0.5 - r, 9), round(exposure.top_um[r, c], 9)) for r, c in zip(rows, cols)}
        assert written == expected


def coordinate_system():
    return CoordinateSystem(offset_x=1310.0, offset_y=19500.0, z_function=20000.0, drop_direction=DropDirection.UP,
                            unit=Unit.um)


@pytest.fixture
def ifov_calibration(tmp_path):
    from nanofactorysystem.backends.dummy import SimulatedWorld, write_calibration_file
    from nanofactorysystem.devices.power_calibration import PowerCalibration, power_calibration

    path = write_calibration_file(tmp_path / "calibration.dat", SimulatedWorld())
    with power_calibration(PowerCalibration.from_file(path)):
        yield


def layer_texts(s):
    return [program.to_text(add_timestamp=False) for program in s.iterate_layers(coordinate_system())]


@pytest.mark.parametrize("path_mode", ["raster", "contour"])
def test_programs_write_the_exposure_heights(ifov_calibration, path_mode):
    s = zf_structure(z_method="band", surface_speed=2.5, path_mode=path_mode)
    texts = layer_texts(s)
    assert len(texts) == 7
    assert "' Power set to 1.0 mW" in texts[0] and "F5\n" in texts[0]
    assert "' Power set to 1.0 mW" in texts[3] and "(bulk), z = 0.8500 um" in texts[3]
    assert "' Power set to 1.0 mW" in texts[4] and "F2.5\n" in texts[4] and "AF2.5\n" in texts[4]
    assert "(surface), z = 0.8500 um" in texts[4]
    socket_top_mm = (20000.0 - 1.0 + 0.5) / 1000
    for (kind, _, _), k, text in zip(s.layers()[2:], s._layer_numbers[2:], texts[2:]):
        if kind != "surface":
            continue
        moves = [line for line in text.splitlines() if line.startswith(("LINEAR", "RAPID Z"))]
        assert all(" A" in line and " B" in line for line in moves)
        heights_um = {round((float(line.split("Z")[1].split()[0]) - socket_top_mm) * 1000, 6) for line in moves}
        tops = s.layer_exposure(k).top_um
        assert heights_um == set(np.round(tops[np.isfinite(tops)], 6))


def test_programs_of_the_existing_modes_are_unchanged_by_the_new_fields(ifov_calibration):
    assert layer_texts(structure()) == layer_texts(structure(z_method="surface", steep_mode="hold",
                                                             path_mode="contour", z_step=0.05))


def test_dry_run_on_the_dummy_controller(ifov_calibration):
    from nanofactorysystem.backends.dummy import FakeA3200Transport, SimulatedWorld

    world = SimulatedWorld(seed=0)
    transport = FakeA3200Transport(world)
    s = zf_structure(z_method="band", steep_mode="hold", max_slope=0.2)
    for text in layer_texts(s):
        lines = text.splitlines()
        executed, not_simulated = transport.run_program(lines)
        assert executed > 0
        last_z = [line for line in lines if line.startswith(("LINEAR", "RAPID")) and " Z" in line][-1]
        assert world.stage["Z"] == pytest.approx(float(last_z.split("Z")[1].split()[0]), abs=1e-12)
    assert world.stage["Z"] == pytest.approx((20000.0 - 1.0 + 0.5 + 1.0) / 1000, abs=1e-12)


def test_statistics_compare_with_uniform_slicing():
    s = zf_structure(z_method="band")
    stats = s.statistics()
    assert (stats["layers"], stats["socket_layers"], stats["surface_layers"]) == (7, 2, 3)
    surface = [layer for layer in stats["per_layer"] if layer["kind"] == "surface"]
    # band: the tops of a layer lie 0 … Δ − s above its plane
    assert [layer["z_range_um"] for layer in surface] == pytest.approx([0.25, 0.20, 0.0])
    assert stats["vertices"] == sum(layer["vertices"] for layer in stats["per_layer"])
    # every move takes at least |dz| / Z speed; flat layers length / writing speed
    socket = stats["per_layer"][0]
    assert socket["time_s"] == pytest.approx(socket["length_um"] / 1000 / 5.0)
    assert stats["writing_time_min"] == pytest.approx(sum(layer["time_s"] for layer in stats["per_layer"]) / 60)
    comparison = stats["uniform_comparison"]
    uniform = s.uniform_twin(0.1).statistics()
    assert comparison["layers"] == uniform["layers"] == 2 + 10  # same socket, 1 µm in 0.1 µm layers
    # T279: the ratio compares writing + jump times
    assert comparison["time_ratio"] == pytest.approx(stats["total_time_min"] / uniform["total_time_min"])
    assert comparison["time_ratio"] < 1
    assert "uniform_comparison" not in s.statistics(compare_slice_size=None)
    assert "vertices" not in structure().statistics()


@pytest.mark.parametrize("method", ["band", "surface"])
def test_z_following_json_round_trip(method):
    s = zf_structure(z_method=method, surface_speed=2.5, top_offset=0.02, max_slope="auto",
                     steep_mode="hold", low_columns="skip", z_tolerance=0.01, path_mode="contour")
    data = json.loads(json.dumps(s.to_json()))
    rebuilt = structure_from_json(data)
    for name in Z_FOLLOWING_JSON_KEYS:
        assert getattr(rebuilt, name) == getattr(s, name), name
    assert summary(rebuilt) == summary(s)


def test_blocks_of_raster_lines_do_not_change_the_paths(monkeypatch):
    # T277: large maps are rastered in blocks of lines; the serpentine parity runs across the blocks
    from nanofactorysystem.aerobasic.programs.drawings import height_map as module

    rng = np.random.default_rng(5)
    heights = np.round(rng.uniform(0, 1.2, (23, 17)), 2)
    heights[rng.random(heights.shape) < 0.1] = 0.0
    s = zf_structure(height_map=heights, max_slope=0.2, steep_mode="hold", z_step=None)
    params = s.zfollow_parameters()
    for k in (0, len(s.structure_levels())):
        exposure = s.layer_exposure(k)
        for direction in (HatchingDirection.X, HatchingDirection.Y):
            whole = s.raster_layer_vertices(exposure.top_um, direction, params)
            monkeypatch.setattr(module, "RASTER_BLOCK_PIXELS", 40)  # 2 lines per block
            blocks = s.raster_layer_vertices(exposure.top_um, direction, params)
            monkeypatch.undo()
            assert np.array_equal(whole[0], blocks[0]) and np.array_equal(whole[1], blocks[1])


@pytest.mark.parametrize("kw", [
    {},                                                                             # uniform
    {"slicing_mode": "adaptive"},
    {"slicing_mode": "z_following", "min_top_gap": 0.1, "slice_size": 0.35, "max_slope": "auto"},
    {"slicing_mode": "z_following", "min_top_gap": 0.1, "slice_size": 0.35, "z_method": "surface",
     "steep_mode": "hold", "surface_speed": 2.5, "alternating_hatch": True},
    {"slicing_mode": "z_following", "min_top_gap": 0.1, "slice_size": 0.35, "z_step": 0.05, "max_slope": "auto",
     "path_mode": "contour"},
])
def test_statistics_time_equals_the_program_estimate(ifov_calibration, kw):
    # T279: writing + jumps of every layer = estimate_program_s of its program (same move model), within 1e-9 s
    from nanofactorysystem.time_estimate import estimate_program_s

    rng = np.random.default_rng(279)
    heights = np.round(rng.uniform(0, 1.2, (9, 11)), 2)
    heights[rng.random(heights.shape) < 0.15] = 0.0
    s = structure(height_map=heights, pixel_pitch=0.5, **kw)
    stats = s.statistics(compare_slice_size=None)
    texts = layer_texts(s)
    assert len(texts) == len(stats["per_layer"])
    for layer, text in zip(stats["per_layer"], texts):
        writing = layer.get("time_s", layer["length_um"] / 1000 / (s.layer_speed(layer["kind"]) or 5.0))
        assert estimate_program_s(text) == pytest.approx(writing + layer["jump_s"], abs=1e-9)
    assert stats["total_time_min"] == pytest.approx(stats["writing_time_min"] + stats["jump_time_min"])
