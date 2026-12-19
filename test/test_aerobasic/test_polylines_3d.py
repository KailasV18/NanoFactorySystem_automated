"""IFOV_PolyLines with Z per vertex and an optional writing speed (T268, design Z_FOLLOWING_SLICING.md §5.3)."""
import re

import pytest

from nanofactorysystem.aerobasic.programs.drawings.lines import IFOV_PolyLines
from nanofactorysystem.aerobasic.programs.split import plan_split, split_lines
from nanofactorysystem.devices.coordinate_system import CoordinateSystem, Point2D, Point3D, Unit

_AXIS = re.compile(r"\b([XYZAB])(-?[0-9.]+)")


def _program_lines(leaf, objective="Zeiss 63x"):
    program = next(leaf.iterate_layers(CoordinateSystem(unit=Unit.um), objective=objective))
    return list(program.lines)


def _body(lines):
    """ The motion lines after ``IFOV ON``. """

    start = next(i for i, line in enumerate(lines) if line.strip() == "IFOV ON")
    return [line for line in lines[start + 1:] if line.startswith(("RAPID", "LINEAR"))]


def _axes(line):
    return {axis: float(value) for axis, value in _AXIS.findall(line)}


def test_2d_paths_write_galvo_axes_only():
    leaf = IFOV_PolyLines(Point3D(0, 0, 2), [[Point2D(0, 0), Point2D(10, 0), Point2D(10, 5)]], velocity=5)
    body = _body(_program_lines(leaf))
    assert body == ["RAPID A0.0000000000 B0.0000000000",
                    "LINEAR A0.0100000000 B0.0000000000",
                    "LINEAR A0.0100000000 B0.0050000000"]


def test_moved_class_is_reexported_by_model3d():
    from nanofactorysystem.aerobasic.programs.drawings import model3d

    assert model3d.IFOV_PolyLines is IFOV_PolyLines


def test_3d_paths_carry_absolute_z_on_every_move():
    reference = Point3D(0, 0, 2.0)
    paths = [[Point3D(0, 0, -0.1), Point3D(1, 0, 0.0), Point3D(2, 0, 0.05)],
             [Point3D(0, 1, 0.0), Point3D(1, 1, -0.2), Point3D(1, 2, -0.2)]]
    leaf = IFOV_PolyLines(reference, paths, velocity=5, closed=[False, True])
    body = _body(_program_lines(leaf))
    assert len(body) == 3 + 4  # second path closes with a LINEAR back to its start
    for line in body:
        assert set(_axes(line)) == {"A", "B", "Z"}, line
    expected_z_um = [1.9, 2.0, 2.05, 2.0, 1.8, 1.8, 2.0]
    assert [_axes(line)["Z"] * 1000 for line in body] == pytest.approx(expected_z_um, abs=1e-9)
    assert body[3].startswith("RAPID") and body[0].startswith("RAPID")


def test_2d_and_3d_paths_in_one_block():
    leaf = IFOV_PolyLines(Point3D(0, 0, 1.0), [[Point2D(0, 0), Point2D(1, 0)],
                                               [Point3D(0, 1, 0.1), Point3D(1, 1, 0.2)]], velocity=5)
    body = _body(_program_lines(leaf))
    assert "Z" not in _axes(body[0]) and "Z" not in _axes(body[1])
    assert _axes(body[2])["Z"] * 1000 == pytest.approx(1.1) and _axes(body[3])["Z"] * 1000 == pytest.approx(1.2)


def test_invalid_3d_input():
    with pytest.raises(TypeError, match="mixes"):
        IFOV_PolyLines(Point3D(0, 0, 0), [[Point2D(0, 0), Point3D(1, 0, 0)]], velocity=5)
    with pytest.raises(TypeError, match="Point3D reference"):
        IFOV_PolyLines(Point2D(0, 0), [[Point3D(0, 0, 0), Point3D(1, 0, 0)]], velocity=5)
    with pytest.raises(ValueError, match="writing_speed_mm_s"):
        IFOV_PolyLines(Point3D(0, 0, 0), [[Point2D(0, 0), Point2D(1, 0)]], velocity=5, writing_speed_mm_s=0)


def test_writing_speed_changes_only_the_galvo_feeds():
    paths = [[Point2D(0, 0), Point2D(1, 0)]]
    default = _program_lines(IFOV_PolyLines(Point3D(0, 0, 0), paths, velocity=5))
    slow = _program_lines(IFOV_PolyLines(Point3D(0, 0, 0), paths, velocity=5, writing_speed_mm_s=2))
    assert [line for line in default if line in ("F5", "AF5", "BF5", "ZF1")] == ["F5", "AF5", "BF5", "ZF1"]
    assert [line for line in slow if line in ("F2", "AF2", "BF2", "ZF1")] == ["F2", "AF2", "BF2", "ZF1"]
    assert [a for a, b in zip(default, slow) if a != b] == ["F5", "AF5", "BF5"]


def test_splitter_cuts_a_long_3d_program_in_front_of_rapid_a_b_z():
    paths = [[Point3D(i * 0.25, 0, 0.0), Point3D(i * 0.25, 5, 0.1), Point3D(i * 0.25, 10, 0.0)] for i in range(400)]
    lines = _program_lines(IFOV_PolyLines(Point3D(0, 0, 1.0), paths, velocity=5)) + ["END PROGRAM"]
    plan = plan_split(lines, max_lines=300)
    assert plan.n_parts > 1
    for cut in plan.cuts:
        assert lines[cut].startswith("RAPID") and set(_axes(lines[cut])) == {"A", "B", "Z"}
    parts = split_lines(lines, max_lines=300)
    assert all(len(part) <= 300 for part in parts)
    body_lines = [line for part in parts for line in _body(part)]
    assert body_lines == _body(lines)


def test_array_paths_write_the_same_text_as_points():
    # T277: (M, 2) / (M, 3) arrays are written vectorised; the text must equal the point version
    import numpy as np

    from nanofactorysystem.devices.coordinate_system import DropDirection

    rng = np.random.default_rng(277)
    arrays = [rng.uniform(-40, 40, (int(rng.integers(2, 30)), 3)) for _ in range(20)]
    arrays += [rng.uniform(-40, 40, (5, 2)), rng.uniform(-1, 1, (4, 3))]
    points = [[Point3D(*v) if len(v) == 3 else Point2D(*v) for v in a.tolist()] for a in arrays]
    closed = [False] * 21 + [True]
    reference = Point3D(0.5, -0.25, -1.3)
    for drop in (DropDirection.UP, DropDirection.DOWN):
        system = CoordinateSystem(offset_x=1310.0, offset_y=19500.0, z_function=20000.0, drop_direction=drop,
                                  unit=Unit.um)
        texts = [next(IFOV_PolyLines(reference, paths, velocity=5, closed=closed).iterate_layers(system))
                 .to_text(add_timestamp=False) for paths in (arrays, points)]
        assert texts[0] == texts[1]
    with pytest.raises(ValueError, match="array path"):
        IFOV_PolyLines(reference, [np.array([[0.0, 0.0, np.nan], [1.0, 0.0, 0.0]])], velocity=5)


def test_vertex_array_writes_the_same_text_as_the_path_list():
    import numpy as np

    rng = np.random.default_rng(2770)
    sizes = rng.integers(2, 12, 40)
    offsets = np.concatenate(([0], np.cumsum(sizes)))
    vertices = rng.uniform(-30, 30, (offsets[-1], 3))
    reference = Point3D(0.0, 0.0, -0.75)
    system = CoordinateSystem(offset_x=1310.0, offset_y=19500.0, z_function=20000.0, unit=Unit.um)
    paths = [vertices[a:b] for a, b in zip(offsets[:-1], offsets[1:])]
    batch = IFOV_PolyLines.from_vertex_array(reference, vertices, offsets, velocity=5, power=None,
                                             writing_speed_mm_s=2.5)
    single = IFOV_PolyLines(reference, paths, velocity=5, writing_speed_mm_s=2.5)
    assert (next(batch.iterate_layers(system)).to_text(add_timestamp=False)
            == next(single.iterate_layers(system)).to_text(add_timestamp=False))
    with pytest.raises(ValueError, match="offsets"):
        IFOV_PolyLines.from_vertex_array(reference, vertices, np.array([0, 1, len(vertices)]), velocity=5)
    with pytest.raises(TypeError, match="Point3D"):
        IFOV_PolyLines.from_vertex_array(Point2D(0, 0), vertices, offsets, velocity=5)
