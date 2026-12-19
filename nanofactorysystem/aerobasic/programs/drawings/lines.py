import logging
import math
from abc import ABC
from enum import Enum
from typing import Optional, Literal, Iterator, Tuple

import numpy as np

from nanofactorysystem.aerobasic import GalvoLaserOverrideMode, SingleAxis
from nanofactorysystem.aerobasic.programs.drawings import DrawableAeroBasicProgram, DrawableObject
from nanofactorysystem.aerobasic.programs.drawings.base import IFOV_AeroBasicProgram
from nanofactorysystem.devices.coordinate_system import CoordinateSystem, Coordinate, Point3D, Point2D
from nanofactorysystem.devices.power_calibration import PowerCalibration, resolve_power_calibration

log = logging.getLogger(__name__)


def step_slice_size(height: float, slice_size: float) -> float:
    """ Slice size that divides ``height`` into whole layers, close to ``slice_size``.

    Used for the steps of DOEs and gratings. A height of less than half a
    slice (including 0) has no whole layer; ``slice_size`` is returned then,
    instead of dividing by zero (N069).
    """

    n_slices = round(height / slice_size)
    return height / n_slices if n_slices else slice_size


# Writing speed of IFOV programs in mm/s per objective (galvo and stages are coordinated best at these
# speeds; maintainer decision 2026-10-01, a free IFOV speed is F13) and the z speed in mm/s
IFOV_WRITING_SPEED_MM_S = {"Zeiss 63x": 5, "Zeiss 20x": 10}
IFOV_Z_SPEED_MM_S = 1


def ifov_writing_speed_mm_s(objective: str) -> float:
    """ The writing speed of IFOV programs for an objective in mm/s.

    Parameters
    ----------
    objective : str
        Objective key, e.g. ``"Zeiss 63x"``.

    Raises
    ------
    ValueError
        For an objective without IFOV support.
    """

    if objective not in IFOV_WRITING_SPEED_MM_S:
        raise ValueError(f"Objective {objective} is not supported.")
    return IFOV_WRITING_SPEED_MM_S[objective]


def set_ifov_speeds(program, objective: str, writing_speed_mm_s: Optional[float] = None) -> None:
    """ Set the IFOV writing speed (vector, A and B) and the z speed of an IFOV program.

    Parameters
    ----------
    program : IFOV_AeroBasicProgram
        Program to write the speed statements into.
    objective : str
        Objective key; its fixed writing speed is used by default.
    writing_speed_mm_s : float, optional
        Writing speed in mm/s instead of the objective speed (z-following surface layers, T266 Z8). The z
        speed stays ``IFOV_Z_SPEED_MM_S``.
    """

    speed = ifov_writing_speed_mm_s(objective) if writing_speed_mm_s is None else writing_speed_mm_s
    program.SET_SPEED(F=speed)
    program.SET_SPEED(F=speed, ax="A")
    program.SET_SPEED(F=speed, ax="B")
    program.SET_SPEED(F=IFOV_Z_SPEED_MM_S, ax="Z")


class IFOV_Lines(DrawableObject):
    fitKind = "polynomial"  # "polynomial" and "spline" possible

    def __init__(
            self,
            reference_point: Point2D | Point3D,
            lines: list[list[Tuple[float, float]]],  # correct? - not sure for Typing
            *,
            velocity: float,
            power: float = None,
            calibration: Optional[PowerCalibration] = None
    ):
        """
        Reference point: Point2D or Point3D.
        lines: Has to be a list of tuples where each tuple is (start, end). Start and end point have to be of type
                Point2D or Point3D. If not then an error will occur.
        velocity: float in unit mm/s. If value is between 500 and 25000 it will be divided with 1000, because it will be
                assumed that a wrong unit of µm/s was being chosen. The program writes with the fixed IFOV speed of
                the objective (IFOV_WRITING_SPEED_MM_S, maintainer decision), not with this velocity; it is kept
                for the metadata.
        power: Possible to set the power at each line/ layer individually.
        calibration: Laser power calibration used to convert power (mW) into the attenuator value. Default: the
                calibration activated with power_calibration(...) (Experiment.build_programs() activates the one of
                the running system), otherwise attenuator.calibrationFile of the configuration.

        Note: Before each Line, the controller goes to the reference point.
        """
        super().__init__()
        self.reference_point = reference_point
        self.lines = lines
        if 500 <= velocity <= 25000:  # to be reworked completely!
            self.velocity = velocity / 1000
        elif 50 <= velocity < 500:
            self.velocity = 5
            log.warning(f"Velocity v={velocity} is too high. Velocity was set to 5mm/s!")
        elif velocity>25000:
            raise ValueError(f"Velocity value {velocity} exceeds 25 mm/s.")
        else:
            self.velocity = velocity

        self.power = power
        self.calibration = calibration

    @property
    def center_point(self) -> Point3D:
        return self.reference_point if isinstance(self.reference_point, Point3D) else Point3D(X=self.reference_point.X,
                                                                                              Y=self.reference_point.Y,
                                                                                              Z=0)

    def _get_power_val(self, power_mW):
        return resolve_power_calibration(self.calibration, self.fitKind).ptoa(power_mW)

    def iterate_layers(self, coordinate_system: CoordinateSystem,
                       objective="Zeiss 63x") -> Iterator[IFOV_AeroBasicProgram]:
        program = IFOV_AeroBasicProgram(coordinate_system)
        program.initialise_IFOV_configuration(objective=objective)
        # set power
        if self.power is not None:
            power_val = self._get_power_val(self.power)
            program.comment(f"Power set to {self.power} mW")
            program.SET_POWER(power=float(power_val))
        # The writing speed is fixed per objective (not self.velocity)
        set_ifov_speeds(program, objective)

        # Initialize Galvo - not necessary needed?! Already in IFOV Setup done
        program.COMPENSATE_GALVO_ROTATION(axis=SingleAxis.A)
        # program.COMPENSATE_GALVO_ROTATION(axis=SingleAxis.B)  # only one Compensation axis should be addressed

        # IFOV only works with absolute system
        program.ABSOLUTE()

        # go to reference and reset
        if isinstance(self.reference_point, Point3D):
            program.RAPID(X=self.reference_point.X, Y=self.reference_point.Y, Z=self.reference_point.Z)
        elif isinstance(self.reference_point, Point2D):
            program.RAPID(X=self.reference_point.X, Y=self.reference_point.Y)
        else:
            raise ValueError("Reference Point is not a 2D or 3D Point.")

        program.RESET_GALVO()
        # start IFOV Program
        program.START_IFOV()

        for start, end in self.lines:
            assert isinstance(start, Point2D) or isinstance(start, Point3D), "Start Point is not a 2D/3D Point."
            assert isinstance(end, Point2D) or isinstance(end, Point3D), "End Point is not a 2D/3D Point."

            program.RAPID(A=start.X, B=start.Y)
            program.LINEAR(A=end.X, B=end.Y)

        program.end_ifov_program()

        yield program


class IFOV_PolyLines(IFOV_Lines):
    """ IFOV leaf for continuous multi-point paths (contours, walls, z-following raster lines).

    Per path the laser is positioned once (``RAPID``, laser off under ``GALVO LASEROVERRIDE A AUTO``) and then
    stays on through all following vertices (``LINEAR`` chain); a ``closed`` path ends with a ``LINEAR`` back to
    its first vertex. The velocity handling, the power calibration and the IFOV header are those of
    :class:`IFOV_Lines` (moved here from ``model3d.py`` for T268; ``model3d`` re-exports it).

    Coordinates are structure-local µm relative to the reference point, as in :class:`IFOV_Lines`. A path of
    ``Point3D`` vertices also moves Z (T266): every ``RAPID`` and ``LINEAR`` of that path carries the absolute
    ``Z = reference_point.Z + vertex.Z``, so the program splitter can cut in front of every path and a
    continuation starts at a defined Z. Paths of ``Point2D`` vertices give exactly the lines of before.

    Parameters
    ----------
    reference_point : Point2D or Point3D
        Structure-local reference (usually ``center + (0, 0, layer_z)``); the stage moves there first. Must be a
        ``Point3D`` if any path has Z.
    polylines : list of (list of Point2D / Point3D, or np.ndarray)
        One list per path, at least 2 vertices; within one path either all vertices are ``Point3D`` (the path
        moves Z) or none is. A path may also be an (M, 2) or (M, 3) array of [x, y(, z)] in µm (T277: written
        vectorised, the same text as the equivalent points). Closed paths do not repeat their first vertex.
    velocity : float
        Grating convention, see :class:`IFOV_Lines`.
    power : float, optional
        Laser power in mW; None leaves the power set by the experiment.
    closed : bool or list of bool
        One flag for all paths or one per path.
    writing_speed_mm_s : float, optional
        Writing speed of this block in mm/s instead of the objective speed (T266 Z8).
    """

    def __init__(
            self,
            reference_point: Point2D | Point3D,
            polylines: list[list[Point2D | Point3D]],
            *,
            velocity: float,
            power: Optional[float] = None,
            closed: bool | list[bool] = False,
            writing_speed_mm_s: Optional[float] = None,
    ):
        super().__init__(reference_point, lines=[], velocity=velocity, power=power)

        if not polylines:
            raise ValueError("polylines must contain at least one path")
        self.follows_z: list[bool] = []
        for i, path in enumerate(polylines):
            if len(path) < 2:
                raise ValueError(f"polyline {i} needs at least 2 vertices, got {len(path)}")
            if isinstance(path, np.ndarray):
                if path.ndim != 2 or path.shape[1] not in (2, 3) or not np.all(np.isfinite(path)):
                    raise ValueError(f"polyline {i}: an array path must be finite with shape (M, 2) or (M, 3), "
                                     f"got {path.shape}")
                self.follows_z.append(path.shape[1] == 3)
                continue
            for point in path:
                if not isinstance(point, Point2D):
                    raise TypeError(f"polyline {i} contains {type(point).__name__}; expected Point2D/Point3D")
            n_3d = sum(isinstance(point, Point3D) for point in path)
            if 0 < n_3d < len(path):
                raise TypeError(f"polyline {i} mixes Point2D and Point3D vertices")
            self.follows_z.append(n_3d == len(path))
        if any(self.follows_z) and not isinstance(reference_point, Point3D):
            raise TypeError("paths with Z need a Point3D reference point")
        self.polylines = polylines

        if isinstance(closed, bool):
            self.closed: list[bool] = [closed] * len(polylines)
        else:
            if len(closed) != len(polylines):
                raise ValueError(f"closed has {len(closed)} flags for {len(polylines)} polylines")
            self.closed = [bool(c) for c in closed]
        for i, (path, is_closed) in enumerate(zip(self.polylines, self.closed)):
            if is_closed and len(path) < 3:
                raise ValueError(f"closed polyline {i} needs at least 3 vertices")
        if writing_speed_mm_s is not None and writing_speed_mm_s <= 0:
            raise ValueError("writing_speed_mm_s must be positive")
        self.writing_speed_mm_s = writing_speed_mm_s
        self.vertex_array: Optional[np.ndarray] = None
        self.vertex_offsets: Optional[np.ndarray] = None

    @classmethod
    def from_vertex_array(cls, reference_point: Point2D | Point3D, vertices: np.ndarray, offsets: np.ndarray, *,
                          velocity: float, power: Optional[float] = None,
                          writing_speed_mm_s: Optional[float] = None) -> "IFOV_PolyLines":
        """ Open paths stored one after the other in one array; written without a Python loop per path (T277).

        Parameters
        ----------
        reference_point : Point2D or Point3D
            As in the constructor (``Point3D`` for 3D vertices).
        vertices : np.ndarray
            (N, 2) [x, y] or (N, 3) [x, y, z] in µm relative to the reference point, finite.
        offsets : np.ndarray
            Path k is ``vertices[offsets[k]:offsets[k + 1]]``; every path has at least 2 vertices.
        velocity, power, writing_speed_mm_s
            As in the constructor.

        Returns
        -------
        IFOV_PolyLines
            Writes the same text as the constructor with the list of these paths.
        """

        vertices = np.asarray(vertices, dtype=float)
        offsets = np.asarray(offsets, dtype=np.int64)
        if vertices.ndim != 2 or vertices.shape[1] not in (2, 3) or not np.all(np.isfinite(vertices)):
            raise ValueError(f"vertices must be finite with shape (N, 2) or (N, 3), got {vertices.shape}")
        if len(offsets) < 2 or offsets[0] != 0 or offsets[-1] != len(vertices) or np.any(np.diff(offsets) < 2):
            raise ValueError("offsets must run from 0 to len(vertices) with at least 2 vertices per path")
        follows_z = vertices.shape[1] == 3
        if follows_z and not isinstance(reference_point, Point3D):
            raise TypeError("paths with Z need a Point3D reference point")
        leaf = cls(reference_point, [vertices[offsets[0]:offsets[1]]], velocity=velocity, power=power,
                   writing_speed_mm_s=writing_speed_mm_s)
        n_paths = len(offsets) - 1
        leaf.polylines = None  # the paths live in vertex_array / vertex_offsets
        leaf.follows_z, leaf.closed = [follows_z] * n_paths, [False] * n_paths
        leaf.vertex_array, leaf.vertex_offsets = vertices, offsets
        return leaf

    def iterate_layers(self, coordinate_system: CoordinateSystem,
                       objective: str = "Zeiss 63x") -> Iterator[IFOV_AeroBasicProgram]:
        program = IFOV_AeroBasicProgram(coordinate_system)

        # IFOV header: the same as IFOV_Lines.iterate_layers
        program.initialise_IFOV_configuration(objective=objective)
        if self.power is not None:
            power_val = self._get_power_val(self.power)
            program.comment(f"Power set to {self.power} mW")
            program.SET_POWER(power=float(power_val))
        set_ifov_speeds(program, objective, self.writing_speed_mm_s)
        program.COMPENSATE_GALVO_ROTATION(axis=SingleAxis.A)
        program.ABSOLUTE()
        if isinstance(self.reference_point, Point3D):
            program.RAPID(X=self.reference_point.X, Y=self.reference_point.Y, Z=self.reference_point.Z)
        else:
            program.RAPID(X=self.reference_point.X, Y=self.reference_point.Y)
        program.RESET_GALVO()
        program.START_IFOV()

        # Body: one RAPID per path, then the laser stays on
        if self.vertex_array is not None:
            lines = self._array_path_lines(self.vertex_array, False, self.follows_z[0], coordinate_system)
            for start in self.vertex_offsets[1:-1].tolist():  # the first line is a RAPID already
                lines[start] = "RAPID" + lines[start][len("LINEAR"):]
            program.lines += lines
        for path, is_closed, follows_z in zip(self.polylines or [], self.closed, self.follows_z):
            if isinstance(path, np.ndarray):
                program.lines += self._array_path_lines(path, is_closed, follows_z, coordinate_system)
            elif follows_z:
                z0 = self.reference_point.Z
                vertices = [(p.X, p.Y, z0 + p.Z) for p in path]
                start = vertices[0]
                program.RAPID(A=start[0], B=start[1], Z=start[2])
                for a, b, z in vertices[1:]:
                    program.LINEAR(A=a, B=b, Z=z)
                if is_closed:
                    program.LINEAR(A=start[0], B=start[1], Z=start[2])
            else:
                start = path[0]
                program.RAPID(A=start.X, B=start.Y)
                for vertex in path[1:]:
                    program.LINEAR(A=vertex.X, B=vertex.Y)
                if is_closed:
                    program.LINEAR(A=start.X, B=start.Y)

        program.end_ifov_program()
        yield program

    def _array_path_lines(self, path: np.ndarray, is_closed: bool, follows_z: bool,
                          coordinate_system: CoordinateSystem) -> list[str]:
        """ ``RAPID`` + ``LINEAR`` lines of one array path, computed as ``IFOV_AeroBasicProgram`` does per point
        (Z = (reference.Z + z + z_function(0, 0)) · unit, A / B = x / y · unit), so the text is identical. """

        unit = coordinate_system.unit.value
        if is_closed:
            path = np.vstack([path, path[:1]])
        a = (path[:, 0] * unit).tolist()
        b = (path[:, 1] * unit).tolist()
        if follows_z:
            z = (((self.reference_point.Z + path[:, 2]) + coordinate_system.z_function(0, 0)) * unit).tolist()
            lines = [f"LINEAR Z{zi:.10f} A{ai:.10f} B{bi:.10f}" for zi, ai, bi in zip(z, a, b)]
        else:
            lines = [f"LINEAR A{ai:.10f} B{bi:.10f}" for ai, bi in zip(a, b)]
        lines[0] = "RAPID" + lines[0][len("LINEAR"):]
        return lines


class _Lines(DrawableObject, ABC):
    line_axis: SingleAxis

    def __init__(
            self,
            lines: list[tuple[float, float]],
            secondary_position: dict[str, float],
            *,
            velocity: float,
            acceleration: float,
            acceleration_distance_factor: float = 2
    ):
        super().__init__()
        self._validate_lines(lines)
        self.lines = lines
        self.secondary_position = secondary_position
        self.velocity = velocity
        self.acceleration = acceleration
        self.acceleration_distance_factor = acceleration_distance_factor

    @staticmethod
    def _direction(line_segment) -> Literal[1, -1]:
        return np.sign(line_segment[1] - line_segment[0])

    @staticmethod
    def _validate_lines(lines):
        """ Check whether lines are monoton ascending """
        direction = _Lines._direction(lines[0])
        for i, line in enumerate(lines[1:], start=1):
            if not _Lines._direction(line) == direction:
                raise ValueError(
                    f"Direction mismatch. "
                    f"Line {i} does not match with direction of line 0 ({lines[0]} vs {lines[i]}"
                )

    def iterate_layers(self, coordinate_system: CoordinateSystem) -> Iterator[DrawableAeroBasicProgram]:
        program = DrawableAeroBasicProgram(coordinate_system)

        # Go to start for acceleration
        acceleration_distance = self.acceleration_distance_factor * (self.velocity ** 2) / (2 * self.acceleration)
        start_value = self.lines[0][0] - self._direction(self.lines[0]) * acceleration_distance
        start_position = {self.line_axis.parameter_name: start_value, "F": self.velocity}
        start_position.update(self.secondary_position)
        program.LINEAR(**start_position)

        # Draw lines
        for line_start, line_end in self.lines:
            program.LINEAR(**{self.line_axis.parameter_name: line_start, "F": self.velocity})
            program.GALVO_LASER_OVERRIDE(GalvoLaserOverrideMode.ON)
            program.LINEAR(**{self.line_axis.parameter_name: line_end, "F": self.velocity})
            program.GALVO_LASER_OVERRIDE(GalvoLaserOverrideMode.OFF)

        # Go to end to decelerate
        end_value = self.lines[-1][1] + self._direction(self.lines[0]) * acceleration_distance
        end_position = {self.line_axis.parameter_name: end_value, "F": self.velocity}
        end_position.update(self.secondary_position)
        program.LINEAR(**end_position)

        yield program


class XLines(_Lines):
    """
    As an input only a list of Tuple(x_start, x_end) necessary!
    Y and Z values are extra Parameters to be given. They do not change, because it is a Line on one Plane.
    """
    line_axis = SingleAxis.X

    def __init__(
            self,
            y: float,
            z: float,
            lines: list[tuple[float, float]],
            *,
            velocity: float,
            acceleration: float
    ):
        super().__init__(lines, {"Y": y, "Z": z}, velocity=velocity, acceleration=acceleration)
        self.y = y
        self.z = z

    def center_point(self) -> Point3D:
        return Point3D((self.lines[0][0] + self.lines[-1][1]) / 2, self.y, self.z)


class YLines(_Lines):
    line_axis = SingleAxis.Y

    def __init__(
            self,
            x: float,
            z: float,
            lines: list[tuple[float, float]],
            *,
            velocity: float,
            acceleration: float
    ):
        super().__init__(lines, {"X": x, "Z": z}, velocity=velocity, acceleration=acceleration)
        self.x = x
        self.z = z

    def center_point(self) -> Point3D:
        return Point3D(self.x, (self.lines[0][0] + self.lines[-1][1]) / 2, self.z)


class ZLines(_Lines):
    line_axis = SingleAxis.Z

    def __init__(
            self,
            x: float,
            y: float,
            lines: list[tuple[float, float]],
            *,
            velocity: float,
            acceleration: float
    ):
        super().__init__(lines, {"X": x, "Y": y}, velocity=velocity, acceleration=acceleration)
        self.x = x
        self.y = y

    def center_point(self) -> Point3D:
        return Point3D(self.x, self.y, (self.lines[0][0] + self.lines[-1][1]) / 2)


class PolyLine(DrawableObject):
    """
    Function to Draw a shape with different Points in one Plane.
               x---------x
              /           \
             /             \
            /               \
           x                 x
            \               /
             \             /
              \           /
               x---------x

    X are Points and / \ - are the lines with LASER ON
    """

    def __init__(
            self,
            line: list[Coordinate],
            *,
            F: Optional[float] = None,
            E: Optional[float] = None,
    ):
        super().__init__()
        self.line = line
        self.F = F
        self.E = E

    @property
    def center_point(self) -> Point2D:
        values = {k: [] for k in self.line[0]}
        for coordinate in self.line:
            for k, v in coordinate.items():
                values[k].append(v)
        min_coord = {k: np.min(v) for k, v in values}
        max_coord = {k: np.max(v) for k, v in values}

        center = {k: (min_coord[k] + max_coord[k]) / 2 for k in min_coord}
        try:
            return Point3D(**center)
        except:
            return Point2D(**center)

    def iterate_layers(self, coordinate_system: CoordinateSystem) -> Iterator[DrawableAeroBasicProgram]:
        program = DrawableAeroBasicProgram(coordinate_system)

        program.LINEAR(**self.line[0], F=self.F, E=self.E)
        program.GALVO_LASER_OVERRIDE(mode=GalvoLaserOverrideMode.ON)
        for point in self.line[1:]:
            program.LINEAR(**point, F=self.F, E=self.E)
        program.GALVO_LASER_OVERRIDE(mode=GalvoLaserOverrideMode.OFF)
        yield program


class PolyLines(DrawableObject):

    def __init__(
            self,
            lines: list[list[Coordinate]],
            *,
            F: Optional[float] = None,
            E: Optional[float] = None,
    ):
        super().__init__()
        self.lines = lines
        self.F = F
        self.E = E

    @property
    def center_point(self) -> Point2D:
        values = {k: [] for k in self.lines[0][0]}
        for line in self.lines:
            for coordinate in line:
                for k, v in coordinate.items():
                    values[k].append(v)
        min_coord = {k: np.min(v) for k, v in values}
        max_coord = {k: np.max(v) for k, v in values}

        center = {k: (min_coord[k] + max_coord[k]) / 2 for k in min_coord}
        try:
            return Point3D(**center)
        except:
            return Point2D(**center)

    def iterate_layers(self, coordinate_system: CoordinateSystem) -> Iterator[DrawableAeroBasicProgram]:
        program = DrawableAeroBasicProgram(coordinate_system)
        for i, line in enumerate(self.lines):
            # Start
            program.comment(f"\n[Polyline] - Draw line {i}:")
            poly_line = PolyLine(line, F=self.F, E=self.E)
            program.add_programm(poly_line.draw_on(coordinate_system))

        yield program


class Corner(DrawableObject):
    def __init__(
            self,
            corner_center: Point2D | Point3D,
            length: float,
            width: float,
            height: float,
            hatch_size: float = 0.5,
            slice_size: float = 0.75,
            rotation_degree: float = 0,
            *,
            F: Optional[float] = None,
            E: Optional[float] = None,
            mark: bool = False
    ):
        """
                     Length
        \\-----------------   |
        |\\----------------   |
        ||X----------------  Width
        |||\\--------------   |
        ||||\\-------------   |
        |||||
        |||||
        |||||

        :param corner_center: Marked with X
        :param length: Length of corner
        :param width: Width of corner
        :param hatch_size: Distance between lines
        :param rotation_degree: Rotation of corner in degree
        :param F: Velocity used for Linear commands
        :param E: Velocity used for Linear commands
        """
        super().__init__()
        self.corner_center = corner_center
        self.width = width
        self.hatch_size = hatch_size
        self.length = length
        self.rotation_degree = rotation_degree
        self.rotation_rad = rotation_degree / 180 * math.pi
        self.height = height
        self.slice_size = slice_size
        self.F = F
        self.E = E
        self.mark = mark

    @property
    def center_point(self) -> Point2D:
        center_offset = (self.length - self.width) / 2
        return self.corner_center + Point2D(center_offset, center_offset).rotate2D(self.rotation_rad)

    def iterate_layers(self, coordinate_system: CoordinateSystem) -> Iterator[DrawableAeroBasicProgram]:
        n_hatch = round(self.width / self.hatch_size) + 1
        hatch_size_corrected = self.width / (n_hatch - 1)

        for z in np.arange(0, self.height, self.slice_size):
            program = DrawableAeroBasicProgram(coordinate_system)
            program.LINEAR(Z=z + self.corner_center.Z)
            poly_lines = self.single_layer(
                self.corner_center + Point3D(0, 0, z),
                self.length,
                self.width,
                n_hatch,
                hatch_size_corrected,
                E=self.E,
                F=self.F,
                mark=self.mark,
                rotation_rad=self.rotation_rad
            )
            program.add_programm(poly_lines.draw_on(coordinate_system))
            yield program

    def single_layer(
            self,
            corner_center: Point2D | Point3D,
            length: float,
            width: float,
            n_hatch: int,
            hatch_size: float,
            *,
            E: Optional[float] = None,
            F: Optional[float] = None,
            rotation_rad: float = 0,
            mark: bool = False,
    ) -> PolyLines:
        lines = []
        lines_mark = []
        order = 1
        for i in range(n_hatch):
            center_diagonal = -(i - n_hatch / 2) * hatch_size
            offset = length - width / 2
            center_diagonal = Point2D(center_diagonal, center_diagonal)
            offset = Point2D(offset, offset)
            p1_raw = Point2D(X=offset.X, Y=center_diagonal.Y)
            p2_raw = Point2D(X=center_diagonal.X, Y=center_diagonal.Y)
            p3_raw = Point2D(X=center_diagonal.X, Y=offset.Y)
            p1 = corner_center + p1_raw.rotate2D(rotation_rad)
            p2 = corner_center + p2_raw.rotate2D(rotation_rad)
            p3 = corner_center + p3_raw.rotate2D(rotation_rad)
            p1, p2, p3 = [p1, p2, p3][::order]
            lines.append([p1.as_dict(), p2.as_dict(), p3.as_dict()])
            if mark:
                p1_mark = corner_center + (p1_raw - Point2D(0, 2 * width)).rotate2D(rotation_rad)
                p2a_mark = corner_center + (p2_raw - Point2D(0, 2 * width)).rotate2D(rotation_rad)
                p2b_mark = corner_center + (p2_raw - Point2D(2 * width, 0)).rotate2D(rotation_rad)
                p3_mark = corner_center + (p3_raw - Point2D(2 * width, 0)).rotate2D(rotation_rad)
                p1_mark, p2a_mark, p2b_mark, p3_mark = [p1_mark, p2a_mark, p2b_mark, p3_mark][::order]
                lines_mark.append([p1_mark.as_dict(), p2a_mark.as_dict()])
                lines_mark.append([p2b_mark.as_dict(), p3_mark.as_dict()])
            order *= -1
        lines += lines_mark
        return PolyLines(lines, F=F, E=E)


class VerticalLine(DrawableObject):
    def __init__(self, position: Point2D, z_min: float, z_max: float, *, F: Optional[float] = None):
        super().__init__()
        self.position = position
        self.z_min = z_min
        self.z_max = z_max
        self.F = F

    @property
    def center_point(self) -> Point2D:
        return self.position

    def iterate_layers(self, coordinate_system: CoordinateSystem) -> Iterator[DrawableAeroBasicProgram]:
        program = DrawableAeroBasicProgram(coordinate_system)
        point = self.position.as_dict()
        point["Z"] = self.z_min
        program.LINEAR(**point, F=self.F)
        program.GALVO_LASER_OVERRIDE(GalvoLaserOverrideMode.ON)
        point["Z"] = self.z_max
        program.LINEAR(**point, F=self.F)
        program.GALVO_LASER_OVERRIDE(GalvoLaserOverrideMode.OFF)
        yield program


class HatchingDirection(Enum):
    X = "X"
    Y = "Y"
    Z = "Z"

    def flip(self):
        if self == HatchingDirection.X:
            return HatchingDirection.Y
        return HatchingDirection.X


class Rectangle2D(DrawableObject):

    def __init__(
            self,
            center: Point2D | Point3D,
            width: float,
            length: float,
            *,
            hatch_size: float,
            velocity: float,
            acceleration: float,
            hatching_direction: HatchingDirection
    ):
        super().__init__()
        self.center = center
        self.width = width
        self.length = length

        self.hatch_size = hatch_size
        self.velocity = velocity
        self.acceleration = acceleration
        self.hatching_direction = hatching_direction

    @property
    def center_point(self) -> Point2D:
        return self.center

    def iterate_layers(self, coordinate_system: CoordinateSystem) -> Iterator[DrawableAeroBasicProgram]:
        program = DrawableAeroBasicProgram(coordinate_system)
        bottom_left = self.center - Point2D(self.width / 2, self.length / 2)

        if self.hatching_direction == HatchingDirection.X:
            line_program = XLines
            hatching_start_position = bottom_left.X
            line_start = bottom_left.Y
            line_length = self.length
            hatching_length = self.width
        elif self.hatching_direction == HatchingDirection.Y:
            line_program = YLines
            hatching_start_position = bottom_left.Y
            line_start = bottom_left.X
            line_length = self.width
            hatching_length = self.length
        else:
            raise ValueError(f"HatchingDirection not found: {self.hatching_direction}")

        n_hatch = round(hatching_length / self.hatch_size) + 1
        hatch_size_opt = hatching_length / (n_hatch - 1)

        order = 1
        for i in range(n_hatch):
            line_position = hatching_start_position + i * hatch_size_opt
            lines = [
                [line_start, line_start + line_length][::order]
            ]
            line = line_program(
                line_position,
                z=self.center.Z,
                lines=lines,
                velocity=self.velocity,
                acceleration=self.acceleration
            )
            program.add_programm(line.draw_on(coordinate_system))
            order *= -1

        yield program


class Rectangle3D(DrawableObject):
    def __init__(
            self,
            center: Point2D | Point3D,
            width: float,
            length: float,
            height: float,
            *,
            hatch_size: float,
            slice_size: float,
            velocity: float,
            acceleration: float,
    ):
        super().__init__()
        self.center = center
        self.width = width
        self.length = length
        self.height = height

        self.hatch_size = hatch_size
        self.slice_size = slice_size
        self.velocity = velocity
        self.acceleration = acceleration

    @property
    def center_point(self) -> Point2D:
        return self.center

    def iterate_layers(self, coordinate_system: CoordinateSystem) -> Iterator[DrawableAeroBasicProgram]:
        # A rectangle without height prints nothing (e.g. a zero-height step or socket of a DOE, N069). A height
        # of less than half a slice gives one layer at the bottom.
        if self.height == 0:
            return
        n_layer = abs(round(self.height / self.slice_size)) + 1
        slice_size_opt = self.height / (n_layer - 1) if n_layer > 1 else 0.0

        hatching_direction = HatchingDirection.X
        for i in range(n_layer):
            z_offset = i * slice_size_opt
            rectangle = Rectangle2D(
                center=self.center + Point3D(0, 0, z_offset),
                width=self.width,
                length=self.length,
                hatch_size=self.hatch_size,
                velocity=self.velocity,
                acceleration=self.acceleration,
                hatching_direction=hatching_direction
            )
            program = DrawableAeroBasicProgram(coordinate_system)
            program.LINEAR(Z=z_offset + self.center.Z)
            program.add_programm(rectangle.draw_on(coordinate_system))
            yield program
            hatching_direction = hatching_direction.flip()


class Stair(DrawableObject):
    def __init__(
            self,
            center: Point3D,
            n_steps: int,
            step_height: float,
            step_length: float,
            step_width: float,  # same as structure max_width
            socket_height: float = 0.0,
            *,
            hatch_size: float,
            slice_size: float,
            velocity: float,
            acceleration: float
    ):
        super().__init__()
        self.center = center
        self.n_steps = n_steps
        self.step_height = step_height
        self.step_length = step_length
        self.step_width = step_width
        self.socket_height = socket_height

        self.hatch_size = hatch_size
        self.slice_size = slice_size
        self.velocity = velocity
        self.acceleration = acceleration

    @property
    def structure_length(self) -> float:
        return self.n_steps * self.step_length

    @property
    def structure_width(self) -> float:
        return self.step_width

    @property
    def structure_height(self) -> float:
        return self.n_steps * self.step_height + self.socket_height

    @property
    def center_point(self) -> Point2D:
        return self.center

    def iterate_layers(self, coordinate_system: CoordinateSystem) -> Iterator[DrawableAeroBasicProgram]:
        program = DrawableAeroBasicProgram(coordinate_system)
        # Add socket
        if self.socket_height > 0:
            socket = Rectangle3D(
                center=self.center,
                width=self.structure_width,
                length=self.structure_length,
                height=self.socket_height,
                hatch_size=self.hatch_size,
                slice_size=self.slice_size,
                velocity=self.velocity,
                acceleration=self.acceleration
            )
            yield from socket.iterate_layers(coordinate_system)

        # Add steps
        slice_size_opt = step_slice_size(self.step_height, self.slice_size)
        for step in range(self.n_steps):
            z_step_offset = self.socket_height + step * self.step_height
            x_offset = (step / 2) * self.step_length

            step_rectangle = Rectangle3D(
                center=self.center + Point3D(0, -x_offset, z_step_offset),
                width=self.structure_width,
                length=self.structure_length - step * self.step_length,
                height=self.step_height,
                hatch_size=self.hatch_size,
                slice_size=slice_size_opt,
                velocity=self.velocity,
                acceleration=self.acceleration
            )

            yield from step_rectangle.iterate_layers(coordinate_system)

        return program
