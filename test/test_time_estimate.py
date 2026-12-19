"""Expected printing time of layer programs (T28)."""
import pytest

from nanofactorysystem.time_estimate import TimeEstimate, estimate_program_s, format_duration


def test_linear_moves_take_length_over_speed():
    program = "\n".join([
        "' comment LINEAR X100",
        "ABSOLUTE",
        "LINEAR X0 Y0 Z20 F2",   # start position: unknown before, takes no time
        "LINEAR X2",              # 2 mm at 2 mm/s
        "LINEAR X2 Y1.5 F0.5",    # 1.5 mm at 0.5 mm/s
    ])
    assert estimate_program_s(program) == pytest.approx(1.0 + 3.0)


def test_rapid_default_speed_incremental_and_dwell():
    program = "\n".join([
        "LINEAR X0 Y0 Z0 F1",
        "RAPID X10",              # 10 mm at the rapid speed (10 mm/s)
        "F 5",                    # default speed, also for RAPID
        "RAPID X0",               # 10 mm at 5 mm/s
        "INCREMENTAL",
        "LINEAR Y1",              # 1 mm at 5 mm/s (F statement is modal)
        "DWELL 0.250",
    ])
    assert estimate_program_s(program) == pytest.approx(1.0 + 2.0 + 0.2 + 0.25)


def test_galvo_and_stage_add_up():
    program = "\n".join(["LINEAR X1 Y1 Z0 A0 B0 F1", "LINEAR A0.003 B0.004"])  # 5 um at 1 mm/s
    assert estimate_program_s(program) == pytest.approx(0.005)


def test_time_estimate_record():
    estimate = TimeEstimate(5.0, {"a": [6.0, 7.5], "b": [5.0]})
    assert estimate.total_s == 18.5 and estimate.structure_s("a") == 13.5
    assert TimeEstimate.from_dict(estimate.to_dict()) == estimate
    assert [format_duration(s) for s in (12, 185, 3720, None)] == ["12 s", "3 min 05 s", "1 h 02 min", "-"]


def test_feed_without_space_as_the_generator_writes_it():
    program = "\n".join([
        "LINEAR X0 Y0 Z0 A0 B0",
        "F5",                     # written by AeroBasicProgram.CONNECTED_SPEED
        "AF5",                    # axis feed rates take no time and do not change F
        "BF5",
        "ZF1",
        "LINEAR A1",              # 1 mm at 5 mm/s
        "RAPID A0",               # 1 mm at the default speed 5 mm/s
    ])
    assert estimate_program_s(program) == pytest.approx(0.4, abs=1e-12)


@pytest.mark.parametrize("objective, speed_mm_s", [("Zeiss 63x", 5.0), ("Zeiss 20x", 10.0)])
def test_ifov_lines_program_uses_the_objective_speed(objective, speed_mm_s):
    from nanofactorysystem.aerobasic.programs.drawings.lines import IFOV_Lines
    from nanofactorysystem.devices.coordinate_system import CoordinateSystem, Point2D, Point3D, Unit

    leaf = IFOV_Lines(Point3D(0, 0, 0), [(Point2D(0, 0), Point2D(100, 0))], velocity=5, power=None)
    program = next(leaf.iterate_layers(CoordinateSystem(unit=Unit.um), objective=objective))
    assert estimate_program_s("\n".join(program.lines)) == pytest.approx(0.1 / speed_mm_s, abs=1e-9)


def test_z_speed_limits_moves_once_zf_is_set():
    program = "\n".join([
        "LINEAR X0 Y0 Z0 A0 B0",
        "LINEAR Z0.010 F5",       # no ZF yet: 10 µm at 5 mm/s
        "ZF1",
        "LINEAR A0.010",          # flat: 10 µm at 5 mm/s, unchanged
        "LINEAR A0.011 Z0.011",   # ramp: vector 1.4 µm at 5 mm/s, but 1 µm of Z at 1 mm/s
        "LINEAR Z0.001",          # Z only: 10 µm at 1 mm/s
    ])
    assert estimate_program_s(program) == pytest.approx(0.002 + 0.002 + 0.001 + 0.010, abs=1e-12)
