"""Test print for smaller QR codes and corner markers (63x, SZ2080).

Each row is one size: QR code, single corner, double corner.
Started from main.py, which sets the position and the resin edges.
"""
from nanofactorysystem.aerobasic.programs.drawings.lines import Corner
from nanofactorysystem.aerobasic.programs.drawings.qr_code import QRCode, QrErrorCorrection
from nanofactorysystem.devices.coordinate_system import Point3D
from nanofactorysystem.experiment_spec import ExperimentSpec, StructureSpec, default_sys_args

# all in µm: QR pitch, pillar height, base height, corner width, corner length, corner height
SIZES = {
    "A": (4, 5, 7, 30, 120, 7),  # what we print now
    "B": (3.5, 5, 6, 25, 100, 6),
    "C": (3, 4, 5, 20, 80, 5),
    "D": (2.5, 3, 4, 15, 60, 4),
    "E": (2, 3, 4, 10, 40, 4),
}
HATCH = 0.3
SLICE = 0.75
SPEED = 5000  # µm/s
POWER = 0.7  # mW


def qr_code(pitch, pillar, base):
    # needs the running experiment for its UUID and the accelerations
    def build(experiment):
        return QRCode(Point3D(0, 0, -2), experiment.qr_text, error_correction=QrErrorCorrection.Q,
                      pixel_pitch=pitch, base_height=base, anchor_height=2, pixel_height=pillar,
                      hatch_size=HATCH, slice_size=SLICE,
                      horizontal_velocity=SPEED, horizontal_acceleration=experiment.accel_a_um,
                      vertical_velocity=300, vertical_acceleration=experiment.accel_z_um)
    return build


def corner(width, length, height, double=False):
    shift = (width - length) / 2  # centre it in the grid cell
    return Corner(Point3D(shift, shift, -2), length=length, width=width, height=height,
                  hatch_size=HATCH, slice_size=SLICE, F=SPEED, mark=double)


def experiment_spec(objective, center):
    structures = []
    for name, (pitch, pillar, base, width, length, height) in SIZES.items():
        structures.append(StructureSpec(f"{name}_qr", factory=qr_code(pitch, pillar, base)))
        structures.append(StructureSpec(f"{name}_single", corner(width, length, height)))
        structures.append(StructureSpec(f"{name}_double", corner(width, length, height, double=True)))

    sys_args = default_sys_args()
    sys_args["attenuator"]["fitKind"] = "quadratic"
    sys_args["sample"]["name"] = "qr_code_size_test"
    sys_args["focus"]["exposureValue"] = 120
    sys_args["layer"]["laserPower"] = 0.7

    return ExperimentSpec(name="qr_code_size_test", objective=objective, center=center, grid=(len(SIZES), 3),
                          structures=structures, structure_size_um=240, padding_um=40, skip_corner=True,
                          default_power_mw=POWER, high_speed_um_s=SPEED, materials={"resin": "SZ2080"},
                          sys_args=sys_args)
