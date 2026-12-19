"""Characterisation of HeightMap_IFOV before the z-following mode (T272).

These tests pin today's slicing, rastering, statistics and JSON of the three existing modes (uniform,
adaptive, z_levels), so that T273 can add ``slicing_mode="z_following"`` without changing them. The
program text is pinned by the golden case ``height_map_ifov_63x`` in test_golden_programs.py.
Heights in µm, compared within 1e-9.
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
    assert sorted(data["__init__"]) == sorted([
        "adaptive_slicing", "alternating_hatch", "center", "gray_offset", "hatch_size", "hatching_direction",
        "height_map", "height_per_gray_value", "max_levels", "min_segment_length", "objective", "origin",
        "pixel_pitch", "png_sha256", "power", "serpentine", "slice_size", "socket_hatch_size", "socket_height",
        "socket_slice_size", "velocity", "z_levels"])
    rebuilt = structure_from_json(data)
    assert summary(rebuilt) == summary(s)
    assert data["layer_z_um"] == pytest.approx([z for _, z, _ in s.layers()])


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
