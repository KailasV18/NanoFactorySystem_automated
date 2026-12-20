"""Golden-file tests for the generated AeroBasic programs.

Each case builds a setup program (DefaultSetup or SetupIFOV) plus the layer
programs of one representative structure, as Experiment.build_programs()
writes them, and compares the text (without the timestamp header) with
test/golden/<case>.txt.

To record an intended change, run
    python -m pytest test/test_aerobasic/test_golden_programs.py --update-golden
and review the diff of test/golden/ before committing.
"""
import pytest

from nanofactorysystem.aerobasic.programs import AeroBasicProgram
from nanofactorysystem.backends.dummy import SimulatedWorld, write_calibration_file
from nanofactorysystem.devices.power_calibration import PowerCalibration, power_calibration
from nanofactorysystem.aerobasic.programs.drawings import (
    BinaryGrating_IFOV, Corner, Rectangle2D_IFOV, Rectangle3D, Stair)
from nanofactorysystem.aerobasic.programs.drawings.circle import FilledCircle2D
from nanofactorysystem.aerobasic.programs.drawings.height_map import HeightMap_IFOV
from nanofactorysystem.aerobasic.programs.drawings.lines import HatchingDirection
from nanofactorysystem.aerobasic.programs.drawings.qr_code import QRCode
from nanofactorysystem.aerobasic.programs.setups import DefaultSetup, SetupIFOV
from nanofactorysystem.devices.coordinate_system import CoordinateSystem, DropDirection, Point3D, Unit


# Small height map of the HeightMap_IFOV cases (T272): socket-only pixels, ramps, one isolated peak
HEIGHT_MAP_UM = [[0.0, 0.25, 0.5, 0.75], [0.1, 0.3, 0.6, 0.0], [1.0, 0.5, 0.25, 0.2]]
# Ramps (below and above max_slope 0.2 at 63x), a phase wrap, flat tops and a low column
Z_FOLLOWING_MAP_UM = [[0.00, 0.20, 0.30, 0.35, 0.40, 0.45, 1.00, 0.05],
                      [0.10, 0.30, 0.58, 0.62, 0.66, 0.70, 0.74, 0.10],
                      [1.00, 0.95, 0.90, 0.85, 0.20, 0.20, 0.20, 0.20]]


def coordinate_system(drop_direction=DropDirection.UP):
    """ Experiment-like coordinate system: µm in, mm out, fixed substrate height. """

    return CoordinateSystem(offset_x=1310.0, offset_y=19500.0, z_function=20000.0,
                            drop_direction=drop_direction, unit=Unit.um)


def render(setup, structure=None, drop_direction=DropDirection.UP) -> str:
    """ Text of the setup program followed by every layer program of the structure. """

    parts = ["' ==== setup ====", setup.to_text(add_timestamp=False)]
    if structure is not None:
        for i, layer in enumerate(structure.iterate_layers(coordinate_system(drop_direction))):
            parts += [f"' ==== layer {i} ====", layer.to_text(add_timestamp=False)]
    return "\n".join(parts)


def render_stitched() -> str:
    """ Tile layers of a 2 × 2 stitched grating as Experiment writes them (T203, T214).

    Calibrated galvo coordinates (rotation 1°, scales 1.01 / 0.98, offset 0.5 / −0.3 µm), snake
    order, tile move + ``WAIT MOVEDONE`` + settle dwell at the start of every tile layer.
    """
    import math

    import numpy as np

    from nanofactorysystem.aerobasic.programs.drawings import BinaryGrating
    from nanofactorysystem.experiment import Experiment
    from nanofactorysystem.stitching.galvo_calibration import GalvoStageCalibration, decompose
    from nanofactorysystem.stitching.tiling import SETTLE_DWELL_S, GalvoStageCoordinateSystem

    t = math.radians(1.0)
    matrix = np.array([[math.cos(t), -math.sin(t)], [math.sin(t), math.cos(t)]]) @ np.diag([1.01, 0.98])
    parts = decompose(matrix)
    calibration = GalvoStageCalibration(
        objective="Zeiss 63x", matrix=matrix.tolist(), offset_um=[0.5, -0.3], rotation_deg=parts["rotation_deg"],
        scale_x=parts["scale_x"], scale_y=parts["scale_y"], shear=parts["shear"], mirror=parts["mirror"],
        rms_residual_um=0.05, max_residual_um=0.1, n_points=25, date="2026-12-05T00:00:00+00:00")
    structure = BinaryGrating(center=Point3D(0, 0, -1), width=60, length=40, period=10, height=1.0, duty_cycle=5,
                              grating_angle_deg=0.0, base_height=0.0, hatch_size=2.0, slice_size=0.5,
                              velocity=1000, acceleration=500, aperture=None, hatch_angle_deg=0.0,
                              alternating_hatch=True, fov_size=(40, 40), usable_fov_fraction=0.8,
                              grid_resolution=40)
    system = GalvoStageCoordinateSystem(calibration, z_function=20000.0, drop_direction=DropDirection.DOWN,
                                        unit=Unit.um)
    parts_text = ["' ==== setup ====", DefaultSetup().to_text(add_timestamp=False)]
    for i, layer in enumerate(structure.iterate_layers(system, strategy="LAYER_FIRST_SNAKE")):
        x_um, y_um = structure.get_tile_center_for_layer(i)
        program = AeroBasicProgram()
        program.add_programm(layer)
        Experiment._insert_layer_position(program, 1.310 + x_um / 1000, 19.500 + y_um / 1000,
                                          settle_s=SETTLE_DWELL_S)
        parts_text += [f"' ==== tile layer {i} ====", program.to_text(add_timestamp=False)]
    return "\n".join(parts_text)


@pytest.fixture(autouse=True)
def synthetic_ifov_calibration(tmp_path):
    """ IFOV structures convert laser power with the active calibration; use a synthetic one. """

    path = write_calibration_file(tmp_path / "calibration.dat", SimulatedWorld())
    with power_calibration(PowerCalibration.from_file(path)):
        yield


CASES = {
    "setup_default": lambda: render(DefaultSetup()),
    "setup_ifov_20x": lambda: render(SetupIFOV(objective="Zeiss 20x")),
    "setup_ifov_63x": lambda: render(SetupIFOV(objective="Zeiss 63x")),
    "corner_default": lambda: render(
        DefaultSetup(),
        Corner(Point3D(0, 0, -2), length=60, width=10, height=3, hatch_size=0.5, slice_size=1.0, F=2000)),
    "corner_rotated_default": lambda: render(
        DefaultSetup(),
        Corner(Point3D(0, 0, -2), length=60, width=10, height=3, hatch_size=0.5, slice_size=1.0,
               rotation_degree=45, F=2000)),
    "rectangle3d_default": lambda: render(
        DefaultSetup(),
        Rectangle3D(Point3D(10, -5, 0), 10, 20, 2, hatch_size=1.0, slice_size=1.0, velocity=1000, acceleration=500)),
    "stair_default": lambda: render(
        DefaultSetup(),
        Stair(Point3D(0, 0, -1), n_steps=3, step_height=1.0, step_length=5.0, step_width=10.0, socket_height=1.0,
              hatch_size=1.0, slice_size=1.0, velocity=1000, acceleration=500),
        DropDirection.DOWN),
    "filled_circle_default": lambda: render(
        DefaultSetup(),
        FilledCircle2D(Point3D(0, 0, 0), radius_start=5, radius_end=0, hatch_size=1.0, velocity=2)),
    "qrcode_default": lambda: render(
        DefaultSetup(),
        QRCode(Point3D(0, 0, -1), "NFS", pixel_pitch=2.0, base_height=1.0, anchor_height=1.0, pixel_height=1.0,
               hatch_size=1.0, slice_size=1.0, horizontal_velocity=1000, horizontal_acceleration=500,
               vertical_velocity=500, vertical_acceleration=100)),
    "rectangle2d_ifov_20x": lambda: render(
        SetupIFOV(objective="Zeiss 20x"),
        Rectangle2D_IFOV(Point3D(0, 0, 0), 20, 10, hatch_size=1.0, velocity=5, power=1.0,
                         hatching_direction=HatchingDirection.X)),
    "stitched_grating_ifov_off_63x": render_stitched,
    "binary_grating_ifov_63x": lambda: render(
        SetupIFOV(objective="Zeiss 63x"),
        BinaryGrating_IFOV(Point3D(0, 0, 0), x_dim=10, y_dim=10, period=4, height=1.0, hatch_size=0.5,
                           slice_size=0.5, velocity=5, power=1.0),
        DropDirection.DOWN),
    "height_map_ifov_63x": lambda: render(
        SetupIFOV(objective="Zeiss 63x"),
        HeightMap_IFOV(Point3D(0, 0, -1), HEIGHT_MAP_UM, 1.0, 0.5, slice_size=0.25, power=1.0,
                       alternating_hatch=True),
        DropDirection.DOWN),
    # z-following (planes k·Δ, tops in 0.05 µm steps; re-recorded 2026-12-19 for the corrected layer model and
    # 2026-12-20 without bulk power / bulk hatch):
    # band with split at steep steps, surface with hold, band with contour-following tops
    "height_map_z_following_band_63x": lambda: render(
        SetupIFOV(objective="Zeiss 63x"),
        HeightMap_IFOV(Point3D(0, 0, -1), Z_FOLLOWING_MAP_UM, 0.5, 0.5, slice_size=0.35, power=1.0,
                       slicing_mode="z_following", z_method="band", min_top_gap=0.1, z_step=0.05,
                       alternating_hatch=True, low_columns="skip"),
        DropDirection.DOWN),
    "height_map_z_following_contour_63x": lambda: render(
        SetupIFOV(objective="Zeiss 63x"),
        HeightMap_IFOV(Point3D(0, 0, -1), Z_FOLLOWING_MAP_UM, 0.5, 0.5, slice_size=0.35, power=1.0,
                       slicing_mode="z_following", min_top_gap=0.1, z_step=0.05,
                       path_mode="contour"),
        DropDirection.UP),
    # planes cell by cell (T276 P1; added 2026-12-20)
    "height_map_z_following_plane_cells_63x": lambda: render(
        SetupIFOV(objective="Zeiss 63x"),
        HeightMap_IFOV(Point3D(0, 0, -1), Z_FOLLOWING_MAP_UM, 0.5, 0.5, slice_size=0.35, power=1.0,
                       slicing_mode="z_following", min_top_gap=0.1, z_step=0.05, path_mode="contour",
                       plane_path_mode="cells"),
        DropDirection.UP),
    "height_map_z_following_surface_63x": lambda: render(
        SetupIFOV(objective="Zeiss 63x"),
        HeightMap_IFOV(Point3D(0, 0, -1), Z_FOLLOWING_MAP_UM, 0.5, 0.0, slice_size=0.35, power=1.0,
                       slicing_mode="z_following", z_method="surface", min_top_gap=0.1, steep_mode="hold",
                       surface_speed=2.5, serpentine=False),
        DropDirection.UP),
}


@pytest.mark.parametrize("case", sorted(CASES))
def test_program_matches_golden(case, golden):
    golden(case, CASES[case]())


@pytest.mark.parametrize("case", sorted(CASES))
def test_program_generation_is_deterministic(case):
    assert CASES[case]() == CASES[case](), "program text differs between two runs"


def test_render_without_timestamp():
    text = render(DefaultSetup())

    assert "Created on" not in text
    assert isinstance(DefaultSetup(), AeroBasicProgram)
