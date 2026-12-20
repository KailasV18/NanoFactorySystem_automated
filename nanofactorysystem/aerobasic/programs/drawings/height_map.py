##########################################################################
# Copyright (c) 2026 Hannes Robben                                       #
# <hannes.robben@phoenixd.uni-hannover.de>                               #
# This program is free software under the terms of the MIT license.      #
##########################################################################
"""Height map (e.g. a 16-bit PNG) → IFOV layer programs.

A height map is a 2D array of heights in µm above the socket. The structure
is a socket that covers the whole image plus, above it, one raster layer per
slice that contains the pixels which are still part of the structure at that
height. Every layer is one IFOV program (the text of ``IFOV_Lines``), written exactly like
the other IFOV structures (``Rectangle2D_IFOV``, ``BinaryGrating_IFOV``).

Geometry (structure coordinates, µm, relative to ``center``)::

            +y
     row 0  ┌──────────────┐        origin="upper" (default): the image is
            │              │        printed as it is shown in an image viewer
            │   image      │        (row 0 at the top = +y, column 0 left = −x)
            │              │
     row −1 └──────────────┘
          −x  col 0     col −1  +x

Pixel (r, c) covers x ∈ [−W/2 + c·px, −W/2 + (c+1)·px] with W = n_cols·px
(and the same in y), so the image center is the structure center.

Layers (z relative to ``center.Z``)::

    socket:     z = 0 … socket_height (like Rectangle3D: round(H/dz)+1 layers), full image
    structure:  uniform slicing (default): z_k = socket_height + k·dz,
                pixel printed in layer k if round(h/dz) ≥ k  (nearest-layer rounding, error ≤ dz/2);
                k starts at 1 on a socket, at 0 without one (bottom layer of every column with
                round(h/dz) ≥ 1, as Rectangle3D prints its bottom layer at z = 0)
                adaptive slicing: every distinct height of the map is hit exactly by a layer,
                the gaps between them are filled with layers of at most dz (see _adaptive_levels)
                z_levels: explicit layer heights above the socket (manual override)
    z_following (design docs/design/Z_FOLLOWING_SLICING.md): layers of slice_size Δ with flat planes
                z_k = socket_height + k·Δ; every column is exposed in all planes up to its top and once at
                its top t = h − top_offset (rounded to z_step), which lies 0 … Δ − z_step above the plane of
                its layer. A top less than min_top_gap above that plane replaces it (no double exposure).
                Each layer is a flat "bulk" sub-layer (the plane) followed by a "surface" sub-layer that
                writes the tops with Z per vertex (IFOV_PolyLines; surface_speed); all at the same power and
                hatch_size; "band" writes each
                top in its own layer, "surface" writes all tops after the last plane. Layer 0 is the socket
                top (its plane is the socket's) or, without a socket, the bottom plane.

                path_mode="contour" writes the tops of a sub-layer by a contour-following walk that visits
                every grid point once (slicer/contour_paths.py) instead of raster lines. plane_path_mode sets
                the paths of the flat planes: raster lines, the same lines cell by cell
                (slicer/raster_cells.py), per plane the faster of both ("auto"), or the contour walk.

Empty layers are skipped.
"""
import copy
import hashlib
import logging
import math
from pathlib import Path
from typing import Any, Iterator, Optional, Sequence

import numpy as np

from nanofactorysystem.aerobasic.programs.drawings.base import DrawableObject, IFOV_AeroBasicProgram, encode_json_value
from nanofactorysystem.aerobasic.programs.drawings.lines import (IFOV_Z_SPEED_MM_S, HatchingDirection,
                                                                 IFOV_PolyLines, ifov_writing_speed_mm_s)
from nanofactorysystem.devices.coordinate_system import CoordinateSystem, Point2D, Point3D

log = logging.getLogger(__name__)

# Tolerance in µm when heights are compared with layer heights
HEIGHT_TOLERANCE_UM = 1e-6

SLICING_MODES = ("uniform", "adaptive", "z_following")
PATH_MODES = ("raster", "contour")
#: Paths of the flat z-following planes (``plane_path_mode``, T276 / decision P1).
PLANE_PATH_MODES = ("raster", "cells", "auto", "contour")

# Pixels per block of raster lines in the z-following path builder (bounds the memory of large maps; T277)
RASTER_BLOCK_PIXELS = 2_000_000

# Height difference of uniform slicing the z-following statistics compare with (design §5.2)
COMPARE_SLICE_SIZE_UM = 0.1


def _jumps(starts: np.ndarray, ends: np.ndarray, speed_mm_s: float) -> dict[str, Any]:
    """ Laser-off moves of one layer: galvo centre (0, 0, plane) → first start, end of each line / path → next
    start; time as in ``estimate_program_s`` (writing speed, Z limited by ``IFOV_Z_SPEED_MM_S``). µm in. """

    if len(starts) == 0:
        return {"jumps": 0, "jump_um": 0.0, "jump_s": 0.0}
    previous = np.vstack([np.zeros((1, 3)), ends[:-1]])
    steps = starts - previous
    distances = np.linalg.norm(steps, axis=1)
    seconds = np.maximum(distances / 1000 / speed_mm_s, np.abs(steps[:, 2]) / 1000 / IFOV_Z_SPEED_MM_S)
    return {"jumps": len(starts), "jump_um": float(distances.sum()), "jump_s": float(seconds.sum())}


def _zfollow():
    """ The z-following core, imported on first use (the slicer package loads trimesh and shapely). """

    from nanofactorysystem.aerobasic.slicer import zfollow
    return zfollow


def read_height_png(path: str | Path, height_per_gray_value: float, *, gray_offset: int = 0,
                    require_16bit: bool = True) -> np.ndarray:
    """ Read a single-channel PNG and convert it into heights in µm.

    Parameters
    ----------
    path : str or Path
        PNG file, normally 16 bit (uint16) grayscale.
    height_per_gray_value : float
        Height in µm of one gray value step.
    gray_offset : int
        Gray value of height 0 (default 0). Pixels below it are set to 0.
    require_16bit : bool
        Refuse images that are not 16 bit (an 8-bit export would silently
        reduce the height resolution to 256 levels).

    Returns
    -------
    np.ndarray
        float64 array (rows, cols) of heights in µm above the socket.
    """

    import cv2

    path = Path(path)
    image = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
    if image is None:
        raise FileNotFoundError(f"Cannot read image {path}")
    if image.ndim != 2:
        raise ValueError(f"{path.name}: expected a single-channel (grayscale) image, got shape {image.shape}")
    if require_16bit and image.dtype != np.uint16:
        raise ValueError(f"{path.name}: expected a 16-bit image, got {image.dtype} "
                         f"(pass require_16bit=False to accept it)")
    gray = image.astype(np.int64) - int(gray_offset)
    return np.clip(gray, 0, None).astype(float) * float(height_per_gray_value)


def _runs(row: np.ndarray) -> np.ndarray:
    """ Start and end index (exclusive) of every run of True values in a 1D boolean array, shape (n, 2). """

    padded = np.concatenate(([False], row, [False])).astype(np.int8)
    edges = np.flatnonzero(np.diff(padded))
    return edges.reshape(-1, 2)


class HeightMap_IFOV(DrawableObject):
    """ Raster a height map layer by layer in IFOV mode, on a socket covering the whole image.

    Parameters
    ----------
    center : Point3D
        Structure center; ``center.Z`` is the z of the bottom layer (e.g. −1 µm
        into the substrate). Keep X and Y at 0, as for the other IFOV
        structures: the experiment places the structure, and the IFOV
        reference point adds ``center`` once more.
    height_map : np.ndarray, str or Path
        Heights in µm above the socket, shape (rows, cols), 0 = socket only;
        or the path of a 16-bit grayscale PNG (then ``height_per_gray_value``
        is required). A PNG is stored by its path and SHA-256, so the
        structure can be rebuilt from the experiment file / spec.
    pixel_pitch : float or (float, float)
        Pixel size in µm, ``(px, py)`` = size along x (columns) and y (rows).
    socket_height : float
        Height of the socket in µm (0: no socket).
    slice_size : float
        Layer height in µm of the structure; with ``slicing_mode="z_following"`` the slicing distance Δ, the
        largest unexposed height between two exposures of a column.
    hatch_size : float, optional
        Distance between raster lines in µm. Default: the pixel pitch across
        the raster lines (py for lines along x, px for lines along y). Set it
        for large pixels: the image is then sampled at the line positions
        (nearest pixel); along a line the pixel resolution is kept.
    velocity : float
        Writing velocity in mm/s, stored for the metadata. IFOV writes with
        the fixed speed of the objective (``IFOV_WRITING_SPEED_MM_S``).
    power : float, optional
        Laser power in mW, set at the start of every layer program (z-following: of the surface layers).
    objective : str
        Objective whose IFOV configuration the layer programs use.
    hatching_direction : HatchingDirection
        As in ``Rectangle2D_IFOV``: ``Y`` = lines along x, stepped along y
        (raster along the image rows, default); ``X`` = lines along y.
    alternating_hatch : bool
        Turn the raster direction by 90° from layer to layer.
    serpentine : bool
        Write every other raster line backwards (shorter jumps).
    adaptive_slicing : bool
        Slice so that every distinct height of the map is reached exactly
        (useful for multi-level DOEs); see :meth:`structure_levels`. Same as
        ``slicing_mode="adaptive"``.
    z_levels : sequence of float, optional
        Explicit layer heights in µm above the socket; overrides uniform and
        adaptive slicing (not allowed with z-following).
    slicing_mode : {"uniform", "adaptive", "z_following"}, optional
        Default: ``"adaptive"`` if ``adaptive_slicing`` else ``"uniform"``.
    z_method : {"band", "surface"}
        z-following: the layer that writes the top of a column. ``"band"``
        (slicing dependence): the layer whose band holds the top;
        ``"surface"`` (surface following): the last layer writes every top.
    min_top_gap : float, optional
        z-following, required: minimum top gap g in µm, 0 ≤ g < ``slice_size``.
        Only prevents a double exposure: a top less than g above the plane of
        its layer replaces that plane (the planes below are written).
    z_step : float, optional
        z-following: height step s in µm of the tops inside a layer
        (``slice_size`` must be a whole multiple of it; 0.35 / 0.05 gives
        7 levels per layer); None: tops at their exact height.
    path_mode : {"raster", "contour"}
        z-following: paths of the surface sub-layers. ``"raster"``: raster
        lines that follow the tops in Z; ``"contour"``: a walk that visits
        every grid point once, hugging the border of the area still to write
        (contour-parallel, laser on along long paths, short jumps; steps
        steeper than ``max_slope`` end a path).
    plane_path_mode : {"raster", "cells", "auto", "contour"}
        z-following: paths of the flat planes (bulk sub-layers; the socket
        stays raster). ``"raster"``: raster lines over the whole field;
        ``"cells"``: the same lines grouped into cells of overlapping
        segments on neighbouring lines, each cell in serpentine, cells in
        nearest order (no jumps over the gaps between zones); ``"auto"``: per
        plane the one of both with the shorter jump time; ``"contour"``: the
        contour walk of the tops on the flat plane (fewest jumps, about 5×
        the program lines, diagonal steps).
    top_offset : float
        z-following: the top exposure lies this far (µm) below the design height.
    surface_speed : float, optional
        z-following: writing speed in mm/s of the surface layers; default the
        IFOV speed of the objective.
    z_tolerance : float
        z-following: largest vertical deviation in µm of a simplified path
        from the exposure heights at the pixel centres.
    max_slope : "auto", float or None
        z-following: |dz/ds| above which ``steep_mode`` applies. ``"auto"``:
        Z speed / writing speed of the layer, so the commanded Z speed stays
        within ``ZF``; None: always ramp.
    steep_mode : {"split", "hold"}
        z-following, above ``max_slope``: end the path and move Z with the
        laser off (``"split"``) or keep the galvo at the pixel edge while Z
        moves with the laser on (``"hold"``).
    low_columns : {"skip", "print"}
        z-following: columns lower than ``min_top_gap`` are written once at
        their top in the first layer (``"print"``, default, decision Z5b) or
        not printed (``"skip"``).
    socket_slice_size : float, optional
        Layer height of the socket; default ``slice_size``.
    socket_hatch_size : float, optional
        Line distance in the socket; default ``hatch_size`` (the socket is
        usually most of the writing time: a 1 x 1 mm layer at 0.5 µm is 2 m
        of lines, about 7 min at the IFOV speed of the 63x objective).
    min_segment_length : float
        Raster segments shorter than this (µm) are dropped (default 0: keep all).
    origin : {"upper", "lower"}
        Image row 0 at +y (``"upper"``, as shown in an image viewer) or at −y.
    max_levels : int
        Upper limit of distinct heights for adaptive slicing.
    height_per_gray_value : float, optional
        µm per gray value of a PNG height map.
    gray_offset : int
        Gray value of height 0 of a PNG height map.
    png_sha256 : str, optional
        Expected SHA-256 of the PNG (set when the structure is rebuilt; a
        changed file is refused).
    """

    def __init__(
            self,
            center: Point3D,
            height_map: np.ndarray | str | Path,
            pixel_pitch: float | Sequence[float],
            socket_height: float = 0.0,
            *,
            slice_size: float,
            height_per_gray_value: Optional[float] = None,
            gray_offset: int = 0,
            png_sha256: Optional[str] = None,
            hatch_size: Optional[float] = None,
            velocity: float = 5.0,
            power: Optional[float] = None,
            objective: str = "Zeiss 63x",
            hatching_direction: HatchingDirection = HatchingDirection.Y,
            alternating_hatch: bool = False,
            serpentine: bool = True,
            adaptive_slicing: bool = False,
            z_levels: Optional[Sequence[float]] = None,
            socket_slice_size: Optional[float] = None,
            socket_hatch_size: Optional[float] = None,
            min_segment_length: float = 0.0,
            origin: str = "upper",
            max_levels: int = 256,
            slicing_mode: Optional[str] = None,
            z_method: str = "band",
            min_top_gap: Optional[float] = None,
            z_step: Optional[float] = None,
            path_mode: str = "raster",
            plane_path_mode: str = "raster",
            top_offset: float = 0.0,
            surface_speed: Optional[float] = None,
            z_tolerance: float = 0.005,
            max_slope: float | str | None = "auto",
            steep_mode: str = "split",
            low_columns: str = "print",
    ):
        super().__init__()
        self.png_path: Optional[Path] = None
        if isinstance(height_map, (str, Path)):
            if height_per_gray_value is None:
                raise ValueError("A PNG height map needs height_per_gray_value (µm per gray value).")
            self.png_path = Path(height_map).resolve()
            digest = hashlib.sha256(self.png_path.read_bytes()).hexdigest()
            if png_sha256 is not None and digest != png_sha256:
                raise ValueError(f"{self.png_path} has changed since the structure was stored "
                                 f"(SHA-256 {digest} instead of {png_sha256}).")
            png_sha256 = digest
            height_map = read_height_png(self.png_path, height_per_gray_value, gray_offset=gray_offset)
        self.height_per_gray_value = height_per_gray_value
        self.gray_offset = int(gray_offset)
        self.png_sha256 = png_sha256
        height_map = np.asarray(height_map, dtype=float)
        if height_map.ndim != 2 or height_map.size == 0:
            raise ValueError(f"height_map must be a non-empty 2D array, got shape {height_map.shape}")
        if np.any(~np.isfinite(height_map)) or np.any(height_map < 0):
            raise ValueError("height_map must contain finite heights ≥ 0")
        if np.isscalar(pixel_pitch):
            pixel_pitch = (float(pixel_pitch), float(pixel_pitch))
        px, py = map(float, pixel_pitch)
        if px <= 0 or py <= 0:
            raise ValueError(f"pixel_pitch must be positive, got {pixel_pitch}")
        if slice_size <= 0:
            raise ValueError("slice_size must be positive")
        if hatch_size is not None and hatch_size <= 0:
            raise ValueError("hatch_size must be positive")
        if socket_height < 0:
            raise ValueError("socket_height must be ≥ 0")
        if origin not in ("upper", "lower"):
            raise ValueError("origin must be 'upper' or 'lower'")
        if slicing_mode is None:
            slicing_mode = "adaptive" if adaptive_slicing else "uniform"
        elif slicing_mode not in SLICING_MODES:
            raise ValueError(f"slicing_mode must be one of {SLICING_MODES}, got {slicing_mode!r}")
        elif adaptive_slicing and slicing_mode != "adaptive":
            raise ValueError(f"adaptive_slicing=True contradicts slicing_mode={slicing_mode!r}")
        if slicing_mode == "z_following":
            if min_top_gap is None:
                raise ValueError("slicing_mode='z_following' needs min_top_gap (µm), the minimum distance of the "
                                 "top exposure from the plane below it")
            if z_levels is not None:
                raise ValueError("z_levels cannot be combined with slicing_mode='z_following'")
        if path_mode not in PATH_MODES:
            raise ValueError(f"path_mode must be one of {PATH_MODES}, got {path_mode!r}")
        if plane_path_mode not in PLANE_PATH_MODES:
            raise ValueError(f"plane_path_mode must be one of {PLANE_PATH_MODES}, got {plane_path_mode!r}")
        if isinstance(max_slope, str) and max_slope != "auto":
            raise ValueError(f"max_slope must be 'auto', a number > 0 or None, got {max_slope!r}")
        if surface_speed is not None and not surface_speed > 0:
            raise ValueError("surface_speed must be positive")

        self.center = center if isinstance(center, Point3D) else Point3D(center.X, center.Y, 0.0)
        self.height_map = height_map
        self.pixel_pitch = (px, py)
        self.socket_height = float(socket_height)
        self.slice_size = float(slice_size)
        self.hatch_size = hatch_size
        self.velocity = velocity
        self.power = power
        self.objective = objective
        self.hatching_direction = hatching_direction
        self.alternating_hatch = alternating_hatch
        self.serpentine = serpentine
        self.slicing_mode = slicing_mode
        self.adaptive_slicing = slicing_mode == "adaptive"
        self.z_levels = None if z_levels is None else [float(z) for z in z_levels]
        self.z_method = z_method
        self.min_top_gap = None if min_top_gap is None else float(min_top_gap)
        self.z_step = None if z_step is None else float(z_step)
        self.path_mode = path_mode
        self.plane_path_mode = plane_path_mode
        self.top_offset = float(top_offset)
        self.surface_speed = surface_speed
        self.z_tolerance = float(z_tolerance)
        self.max_slope = max_slope
        self.steep_mode = steep_mode
        self.low_columns = low_columns
        self.socket_slice_size = socket_slice_size
        self.socket_hatch_size = socket_hatch_size
        self.min_segment_length = float(min_segment_length)
        self.origin = origin
        self.max_levels = max_levels

        self._layers: Optional[list[tuple[str, float, np.ndarray]]] = None
        self._layer_numbers: list[Optional[int]] = []  # z-following layer k per entry of _layers (None: socket)
        self._top: Optional[np.ndarray] = None
        if self.is_z_following:
            self.zfollow_parameters()  # validates z_method, min_top_gap, z_tolerance, steep_mode, low_columns

    # ------------------------------------------------------------------ construction from a PNG

    @classmethod
    def from_png(cls, path: str | Path, pixel_pitch: float | Sequence[float], height_per_gray_value: float,
                 socket_height: float = 0.0, *, center: Point3D = Point3D(0, 0, 0), **kwargs) -> "HeightMap_IFOV":
        """ Build the structure from a 16-bit PNG (same as passing the path as ``height_map``).

        Parameters
        ----------
        path : str or Path
            Grayscale PNG.
        pixel_pitch : float or (float, float)
            Pixel size in µm, ``(px, py)``.
        height_per_gray_value : float
            µm per gray value; gray value 0 (or ``gray_offset``) is the socket top.
        socket_height : float
            Socket height in µm.
        center : Point3D
            Structure center (bottom of the socket at ``center.Z``).
        **kwargs
            Further arguments of :class:`HeightMap_IFOV` (``slice_size`` is required).
        """

        return cls(center, path, pixel_pitch, socket_height, height_per_gray_value=height_per_gray_value, **kwargs)

    # ------------------------------------------------------------------ geometry

    @property
    def center_point(self) -> Point3D:
        return self.center

    @property
    def n_rows(self) -> int:
        return self.height_map.shape[0]

    @property
    def n_cols(self) -> int:
        return self.height_map.shape[1]

    @property
    def width(self) -> float:
        """ Extent along x in µm. """
        return self.n_cols * self.pixel_pitch[0]

    @property
    def length(self) -> float:
        """ Extent along y in µm. """
        return self.n_rows * self.pixel_pitch[1]

    @property
    def max_height(self) -> float:
        return float(self.height_map.max())

    @property
    def structure_height(self) -> float:
        """ Total height (socket + highest pixel) in µm, without ``center.Z``. """
        return self.socket_height + self.max_height

    # ------------------------------------------------------------------ slicing

    @property
    def is_z_following(self) -> bool:
        return self.slicing_mode == "z_following"

    def zfollow_parameters(self, writing_speed_mm_s: Optional[float] = None):
        """ Parameters of the z-following core for a layer written at ``writing_speed_mm_s``.

        Parameters
        ----------
        writing_speed_mm_s : float, optional
            Writing speed of the layer; default the IFOV speed of the objective. Sets ``max_slope="auto"``
            to Z speed / writing speed.

        Returns
        -------
        nanofactorysystem.aerobasic.slicer.zfollow.ZFollowParameters
        """

        if not self.is_z_following:
            raise ValueError(f"zfollow_parameters needs slicing_mode='z_following', not {self.slicing_mode!r}")
        speed = writing_speed_mm_s or ifov_writing_speed_mm_s(self.objective)
        max_slope = IFOV_Z_SPEED_MM_S / speed if self.max_slope == "auto" else self.max_slope
        return _zfollow().ZFollowParameters(
            slice_um=self.slice_size, min_top_gap_um=self.min_top_gap, z_step_um=self.z_step, method=self.z_method,
            top_offset_um=self.top_offset, z_tolerance_um=self.z_tolerance, max_slope=max_slope,
            steep_mode=self.steep_mode, low_columns=self.low_columns)

    def top_heights(self) -> np.ndarray:
        """ z-following: height of the top exposure per pixel above the socket in µm, NaN = not printed. """

        if self._top is None:
            self._top = _zfollow().top_heights(self.height_map, self.zfollow_parameters())
        return self._top

    def socket_levels(self) -> list[float]:
        """ z of the socket layers relative to ``center.Z`` (empty without socket). """

        if self.socket_height == 0:
            return []
        dz = self.socket_slice_size or self.slice_size
        n = max(1, round(self.socket_height / dz))
        return [i * self.socket_height / n for i in range(n + 1)]

    def _adaptive_levels(self) -> list[float]:
        heights = np.unique(np.round(self.height_map[self.height_map > HEIGHT_TOLERANCE_UM], 6))
        if len(heights) > self.max_levels:
            raise ValueError(f"Adaptive slicing: the map has {len(heights)} distinct heights (> max_levels="
                             f"{self.max_levels}). Quantize the design, raise max_levels, pass z_levels or use "
                             f"uniform slicing.")
        levels, previous = [], 0.0
        for height in heights:
            n = max(1, math.ceil((height - previous) / self.slice_size - 1e-9))
            levels += [previous + j * (height - previous) / n for j in range(1, n + 1)]
            previous = float(height)
        return levels

    def structure_levels(self) -> list[float]:
        """ Heights above the socket at which structure layers are written.

        Uniform slicing: ``k·slice_size`` for k = 1 … round(max/slice_size).
        Adaptive slicing: every distinct height of the map is a layer; between
        two consecutive heights (and from 0 to the lowest) the gap is divided
        into the fewest equal steps of at most ``slice_size``. Example with
        ``slice_size=0.2`` and heights {0.25, 0.5}: layers at 0.125, 0.25,
        0.375, 0.5 instead of 0.2, 0.4, (0.6).
        z-following: the planes k·Δ, k = 1 … K − 1 (the tops lie above them).
        """

        if self.is_z_following:
            zf, top = _zfollow(), self.top_heights()
            params = self.zfollow_parameters()
            return [k * params.pitch_um for k in range(1, zf.layer_count(top, params))]
        if self.z_levels is not None:
            return sorted(z for z in self.z_levels if z > 0)
        if self.adaptive_slicing:
            return self._adaptive_levels()
        n = round(self.max_height / self.slice_size)
        return [k * self.slice_size for k in range(1, n + 1)]

    def _structure_mask(self, level: float, *, bottom: bool = False) -> np.ndarray:
        h = self.height_map
        if self.z_levels is None and not self.adaptive_slicing:
            quantized = np.rint(h / self.slice_size)
            return quantized >= 1 if bottom else quantized >= round(level / self.slice_size)
        if bottom:
            return h > HEIGHT_TOLERANCE_UM
        return h >= level - HEIGHT_TOLERANCE_UM

    def layers(self) -> list[tuple[str, float, np.ndarray]]:
        """ All non-empty layers as ``(kind, z relative to center.Z, mask)``.

        kind is "socket" or "structure"; with z-following "socket", "bulk" (flat) or "surface" (writes tops),
        z is the plane of the layer and mask the pixels exposed in it.
        """

        if self._layers is not None:
            return self._layers
        layers: list[tuple[str, float, np.ndarray, Optional[int]]] = []
        full = np.ones(self.height_map.shape, dtype=bool)
        for z in self.socket_levels():
            layers.append(("socket", z, full, None))
        if self.is_z_following:
            layers += self._z_following_layers()
        else:
            levels = self.structure_levels()
            if self.socket_height == 0 and levels:
                # Without a socket every column starts with a bottom layer at z = 0 (as Rectangle3D)
                layers.append(("structure", 0.0, self._structure_mask(0.0, bottom=True), None))
            for level in levels:
                layers.append(("structure", self.socket_height + level, self._structure_mask(level), None))
        kept = [layer for layer in layers if layer[2].any()]
        self._layers = [layer[:3] for layer in kept]
        self._layer_numbers = [layer[3] for layer in kept]
        return self._layers

    def _z_following_layers(self) -> list[tuple[str, float, np.ndarray, Optional[int]]]:
        zf, top = _zfollow(), self.top_heights()
        params = self.zfollow_parameters()
        n_layers = zf.layer_count(top, params)
        layers = []
        for k in range(n_layers):
            exposure = zf.layer_exposure(top, k, params, n_layers)
            z = self.socket_height + exposure.plane_um
            if k > 0 or self.socket_height == 0:  # the plane of layer 0 is the socket top
                layers.append(("bulk", z, exposure.plane, k))
            layers.append(("surface", z, exposure.tops, k))
        return layers

    def layer_exposure(self, k: int):
        """ z-following: exposures of layer k (0 … K − 1) above the socket in µm, see
        :func:`nanofactorysystem.aerobasic.slicer.zfollow.layer_exposure`. """

        return _zfollow().layer_exposure(self.top_heights(), k, self.zfollow_parameters())

    # ------------------------------------------------------------------ rastering

    def _hatch_positions(self, extent: float, pitch: float, hatch_size: Optional[float]) -> np.ndarray:
        hatch = hatch_size if hatch_size is not None else pitch
        n = max(1, round(extent / hatch))
        return -extent / 2 + (np.arange(n) + 0.5) * extent / n

    def raster_segments(self, mask: np.ndarray, direction: HatchingDirection,
                        hatch_size: Optional[float] = None) -> list[tuple[Point2D, Point2D]]:
        """ Raster lines of one layer as (start, end) points in µm relative to the structure center.

        ``hatch_size`` overrides the line distance (default: ``self.hatch_size``, else the pixel pitch).
        The same segments as :meth:`raster_segment_array`, as points.
        """

        return [(Point2D(x0, y0), Point2D(x1, y1))
                for x0, y0, x1, y1 in self.raster_segment_array(mask, direction, hatch_size).tolist()]

    def raster_segment_array(self, mask: np.ndarray, direction: HatchingDirection,
                             hatch_size: Optional[float] = None) -> np.ndarray:
        """ Raster lines of one layer as an (N, 4) array [x0, y0, x1, y1] in µm, in writing order.

        Every sampled pixel line is split into its runs of True pixels; runs shorter than
        ``min_segment_length`` are dropped; with ``serpentine`` every second non-empty line is written
        backwards. Vectorised over the whole layer (no Python loop per line or segment).
        """

        line_of, starts, ends, across, to_xy = self._raster_runs(mask, direction, hatch_size)
        if self.serpentine and len(line_of):
            first = np.ones(len(line_of), dtype=bool)
            first[1:] = line_of[1:] != line_of[:-1]
            backwards = (np.cumsum(first) - 1) % 2 == 1  # every second non-empty line
            order = np.lexsort((np.where(backwards, -np.arange(len(line_of)), np.arange(len(line_of))), line_of))
            starts, ends, across, backwards = starts[order], ends[order], across[order], backwards[order]
            starts, ends = np.where(backwards, ends, starts), np.where(backwards, starts, ends)
        return self._segments_xy(starts, ends, across, to_xy)

    def cell_segment_array(self, mask: np.ndarray, direction: HatchingDirection,
                           hatch_size: Optional[float] = None) -> np.ndarray:
        """ The segments of :meth:`raster_segment_array` written cell by cell, (N, 4) [x0, y0, x1, y1] in µm.

        Overlapping segments of neighbouring raster lines form a cell, written in serpentine; the next cell is
        the nearest one (:func:`nanofactorysystem.aerobasic.slicer.raster_cells.cell_order`, starting at the
        galvo centre). Same lines and line distance as the raster, only order and direction differ.
        """

        from nanofactorysystem.aerobasic.slicer.raster_cells import cell_order

        line_of, starts, ends, across, to_xy = self._raster_runs(mask, direction, hatch_size)
        order, backwards = cell_order(line_of, starts, ends, across)
        starts, ends, across = starts[order], ends[order], across[order]
        starts, ends = np.where(backwards, ends, starts), np.where(backwards, starts, ends)
        return self._segments_xy(starts, ends, across, to_xy)

    def _raster_runs(self, mask: np.ndarray, direction: HatchingDirection, hatch_size: Optional[float]):
        """ Runs of one layer per raster line: line index, start < end along the line (µm), line position
        (µm) and ``to_xy``; sorted by line, then along the line; runs below ``min_segment_length`` dropped. """

        positions, index, get_line, along_pitch, along_extent, to_xy = self._raster_lines(direction, hatch_size)
        lines = get_line(np.asarray(mask, dtype=bool), index)  # one row per raster line, in writing order
        if direction == HatchingDirection.X:
            lines = lines.T
        padded = np.zeros((lines.shape[0], lines.shape[1] + 2), dtype=np.int8)
        padded[:, 1:-1] = lines
        line_of, edge = np.nonzero(np.diff(padded, axis=1))
        line_of, run_start, run_end = line_of[0::2], edge[0::2], edge[1::2]
        starts = -along_extent / 2 + run_start * along_pitch
        ends = -along_extent / 2 + run_end * along_pitch
        keep = (ends - starts) >= self.min_segment_length
        line_of = line_of[keep]
        return line_of, starts[keep], ends[keep], positions[line_of], to_xy

    @staticmethod
    def _segments_xy(starts: np.ndarray, ends: np.ndarray, across: np.ndarray, to_xy) -> np.ndarray:
        x0, y0 = to_xy(starts, across)
        x1, y1 = to_xy(ends, across)
        return np.column_stack((x0, y0, x1, y1)).astype(float).reshape(-1, 4)

    def plane_geometry(self, mask: np.ndarray, direction: HatchingDirection, hatch_size: Optional[float] = None,
                       mode: Optional[str] = None) -> tuple[str, Optional[np.ndarray], Optional[tuple]]:
        """ Paths of one flat z-following plane after ``plane_path_mode`` (or ``mode``).

        Returns
        -------
        (str, np.ndarray or None, tuple or None)
            The mode used (``"raster"``, ``"cells"`` or ``"contour"``; ``"auto"`` resolves to the first two),
            the (N, 4) segments (raster, cells) or None, and the contour paths ``(vertices, offsets)`` with
            z = 0 or None.
        """

        mode = mode or self.plane_path_mode
        if mode == "contour":
            flat = np.where(np.asarray(mask, dtype=bool), 0.0, np.nan)
            return "contour", None, self.contour_layer_vertices(flat, self.zfollow_parameters(), hatch_size)
        if mode == "raster":
            return "raster", self.raster_segment_array(mask, direction, hatch_size), None
        cells = self.cell_segment_array(mask, direction, hatch_size)
        if mode == "cells":
            return "cells", cells, None
        raster = self.raster_segment_array(mask, direction, hatch_size)
        speed = ifov_writing_speed_mm_s(self.objective)
        jump_s = [_jumps(np.hstack((segments[:, :2], np.zeros((len(segments), 1)))),
                         np.hstack((segments[:, 2:], np.zeros((len(segments), 1)))), speed)["jump_s"]
                  for segments in (raster, cells)]
        return ("cells", cells, None) if jump_s[1] < jump_s[0] else ("raster", raster, None)

    def _raster_lines(self, direction: HatchingDirection, hatch_size: Optional[float]):
        """ Raster geometry of one direction.

        Returns
        -------
        tuple
            Line positions across the lines (µm), the pixel row / column sampled by each line, a function
            ``get_line(array, i)`` that gives the pixels of line i in writing order, the pixel pitch and the
            extent along the lines, and ``to_xy(s, p)`` that turns (along, across) into (x, y).
        """

        px, py = self.pixel_pitch
        hatch_size = hatch_size if hatch_size is not None else self.hatch_size
        if direction == HatchingDirection.Y:  # lines along x, stepped along y
            positions = self._hatch_positions(self.length, py, hatch_size)
            if self.origin == "upper":
                index = np.floor((self.length / 2 - positions) / py).astype(int)
            else:
                index = np.floor((positions + self.length / 2) / py).astype(int)
            index = np.clip(index, 0, self.n_rows - 1)
            return positions, index, (lambda a, i: a[i, :]), px, self.width, (lambda s, p: (s, p))
        if direction == HatchingDirection.X:  # lines along y, stepped along x
            positions = self._hatch_positions(self.width, px, hatch_size)
            index = np.clip(np.floor((positions + self.width / 2) / px).astype(int), 0, self.n_cols - 1)
            if self.origin == "upper":  # row 0 at +y: walk the column from the bottom (last row) upwards
                get_line = lambda a, i: a[::-1, i]
            else:
                get_line = lambda a, i: a[:, i]
            return positions, index, get_line, py, self.length, (lambda s, p: (p, s))
        raise ValueError(f"Unknown hatching direction {direction}")

    def raster_paths(self, z_um: np.ndarray, direction: HatchingDirection, params,
                     hatch_size: Optional[float] = None, z_reference: float = 0.0) -> list[list[Point3D]]:
        """ z-following raster lines of one layer as 3D paths in µm relative to the structure center.

        Parameters
        ----------
        z_um : np.ndarray
            Exposure height per pixel (NaN = not exposed), e.g. ``layer_exposure(k).top_um``.
        direction : HatchingDirection
            As in :meth:`raster_segments`; positions, sampling, ``origin`` and ``serpentine`` are the same.
        params : ZFollowParameters
            ``max_slope``, ``steep_mode`` and ``z_tolerance_um`` shape the paths (:func:`zfollow.line_paths`).
        hatch_size : float, optional
            Line distance; default ``self.hatch_size``, else the pixel pitch.
        z_reference : float
            Subtracted from every vertex Z (the plane of the layer, so Z is relative to the reference point).

        Returns
        -------
        list of list of Point3D
            Paths in writing order. Paths shorter than ``min_segment_length`` along the line are dropped.
        """

        return [[Point3D(*vertex) for vertex in path.tolist()]
                for path in self.raster_path_arrays(z_um, direction, params, hatch_size, z_reference)]

    def raster_path_arrays(self, z_um: np.ndarray, direction: HatchingDirection, params,
                           hatch_size: Optional[float] = None, z_reference: float = 0.0) -> list[np.ndarray]:
        """ :meth:`raster_paths` as (M, 3) arrays [x, y, z − z_reference] (views of one array; T277). """

        vertices, offsets = self.raster_layer_vertices(z_um, direction, params, hatch_size, z_reference)
        return np.split(vertices, offsets[1:-1]) if len(offsets) > 1 else []

    def raster_layer_vertices(self, z_um: np.ndarray, direction: HatchingDirection, params,
                              hatch_size: Optional[float] = None,
                              z_reference: float = 0.0) -> tuple[np.ndarray, np.ndarray]:
        """ All paths of one z-following layer in writing order, vectorised (T277).

        Returns
        -------
        (np.ndarray, np.ndarray)
            (N, 3) vertices [x, y, z − z_reference] in µm and the path offsets (path k is
            ``vertices[offsets[k]:offsets[k + 1]]``).
        """

        zf = _zfollow()
        positions, index, get_line, along_pitch, along_extent, _ = self._raster_lines(direction, hatch_size)
        # blocks of raster lines bound the memory of large maps (a few hundred MB per block at most)
        block = max(1, RASTER_BLOCK_PIXELS // max(1, len(get_line(z_um, index[0]))))
        parts = []
        for first in range(0, len(index), block):
            lines = np.array([get_line(z_um, i) for i in index[first:first + block]])
            part = zf.layer_paths(lines, along_pitch, -along_extent / 2, params, self.min_segment_length)
            parts.append((part.vertices, part.offsets, part.line + first))
        vertices_sz = np.concatenate([part[0] for part in parts])
        sizes = np.concatenate([np.diff(part[1]) for part in parts])
        offsets = np.concatenate(([0], np.cumsum(sizes))).astype(np.int64)
        path_line = np.concatenate([part[2] for part in parts])
        if len(path_line) == 0:
            return np.empty((0, 3)), np.zeros(1, dtype=np.int64)
        sizes = np.diff(offsets)
        vertex_line = np.repeat(path_line, sizes)
        order = np.arange(len(vertices_sz))
        if self.serpentine:
            # every second line that has paths is written backwards: reverse its whole block of vertices
            # (this reverses the order of its paths and the vertices in each of them)
            used, first_path = np.unique(path_line, return_index=True)
            backwards = np.zeros(len(index), dtype=bool)
            backwards[used[1::2]] = True
            block_start = np.zeros(len(index), dtype=np.int64)
            block_end = np.zeros(len(index), dtype=np.int64)
            last_path = np.append(first_path[1:], len(path_line)) - 1
            block_start[used] = offsets[first_path]
            block_end[used] = offsets[last_path + 1]
            reverse = backwards[vertex_line]
            order = np.where(reverse, block_start[vertex_line] + block_end[vertex_line] - 1 - order, order)
            # path boundaries of reversed lines are mirrored inside their block
            path_reverse = backwards[path_line]
            starts = offsets[:-1].copy()
            ends = offsets[1:]
            starts[path_reverse] = (block_start[path_line] + block_end[path_line] - ends)[path_reverse]
            sizes = np.diff(offsets)
            path_order = np.argsort(starts, kind="stable")
            offsets = np.concatenate(([0], np.cumsum(sizes[path_order]))).astype(np.int64)
        vertices_sz = vertices_sz[order]
        vertex_line = vertex_line[order]
        s_column = 0 if direction == HatchingDirection.Y else 1  # lines along x: s is x; along y: s is y
        vertices = np.empty((len(vertices_sz), 3))
        vertices[:, s_column] = vertices_sz[:, 0]
        vertices[:, 1 - s_column] = positions[vertex_line]
        vertices[:, 2] = vertices_sz[:, 1] - z_reference
        return vertices, offsets

    def _layer_hatch(self, kind: str) -> Optional[float]:
        if kind == "socket" and self.socket_hatch_size is not None:
            return self.socket_hatch_size
        return None

    def contour_layer_vertices(self, z_um: np.ndarray, params, hatch_size: Optional[float] = None,
                               z_reference: float = 0.0) -> tuple[np.ndarray, np.ndarray]:
        """ All paths of one z-following sub-layer as a contour-following walk (``path_mode="contour"``).

        The map is sampled on a grid of the hatch distance (the pixel grid without ``hatch_size``); every grid
        point with a finite height is visited once, see :func:`nanofactorysystem.aerobasic.slicer.contour_paths.walk_paths`.

        Returns
        -------
        (np.ndarray, np.ndarray)
            (N, 3) vertices [x, y, z − z_reference] in µm relative to the structure center and the path offsets.
        """

        from nanofactorysystem.aerobasic.slicer.contour_paths import walk_paths

        px, py = self.pixel_pitch
        hatch = hatch_size if hatch_size is not None else self.hatch_size
        u = self._hatch_positions(self.width, px, hatch) + self.width / 2
        v = self._hatch_positions(self.length, py, hatch) + self.length / 2
        cols = np.clip(np.floor(u / px).astype(int), 0, self.n_cols - 1)
        rows = np.clip(np.floor(v / py).astype(int), 0, self.n_rows - 1)
        grid = np.asarray(z_um, dtype=float)[np.ix_(rows, cols)]
        pitch_uv = (self.width / len(u), self.length / len(v))
        result = walk_paths(grid, pitch_uv, params.max_slope, start_uv=(self.width / 2, self.length / 2))
        vertices = np.empty_like(result.vertices)
        vertices[:, 0] = result.vertices[:, 0] - self.width / 2
        if self.origin == "upper":  # row 0 at +y
            vertices[:, 1] = self.length / 2 - result.vertices[:, 1]
        else:
            vertices[:, 1] = result.vertices[:, 1] - self.length / 2
        vertices[:, 2] = result.vertices[:, 2] - z_reference
        return vertices, result.offsets

    def layer_power(self, kind: str) -> Optional[float]:
        """ Laser power in mW of a layer kind: ``power`` for all kinds (socket, bulk, surface and the uniform layers). """

        return self.power

    def layer_speed(self, kind: str) -> Optional[float]:
        """ Writing speed in mm/s of a layer kind: ``surface_speed`` for surface layers; None = objective speed. """

        return self.surface_speed if kind == "surface" else None

    def _directions(self) -> Iterator[HatchingDirection]:
        direction = self.hatching_direction
        while True:
            yield direction
            if self.alternating_hatch:
                direction = direction.flip()

    def _layer_geometry(self) -> Iterator[tuple[int, str, float, HatchingDirection, Optional[np.ndarray],
                                                 Optional[tuple], str]]:
        """ Per layer ``(index, kind, z, direction, segments, paths, pattern)``: 2D segments as (N, 4) array
        (:meth:`raster_segment_array`) for flat layers, 3D paths (Z relative to the plane z) for z-following
        surface layers and contour planes; the other one is None. ``pattern``: ``"raster"``, ``"cells"`` or
        ``"contour"``. """

        directions = self._directions()
        for index, ((kind, z, mask), k) in enumerate(zip(self.layers(), self._layer_numbers)):
            direction = next(directions)
            hatch = self._layer_hatch(kind)
            if kind == "surface":
                exposure = self.layer_exposure(k)
                params = self.zfollow_parameters(self.layer_speed(kind))
                if self.path_mode == "contour":
                    paths = self.contour_layer_vertices(exposure.top_um, params, hatch,
                                                        z_reference=exposure.plane_um)
                else:
                    paths = self.raster_layer_vertices(exposure.top_um, direction, params, hatch,
                                                       z_reference=exposure.plane_um)
                yield index, kind, z, direction, None, paths, self.path_mode
            elif kind == "bulk":
                pattern, segments, paths = self.plane_geometry(mask, direction, hatch)
                yield index, kind, z, direction, segments, paths, pattern
            else:
                yield index, kind, z, direction, self.raster_segment_array(mask, direction, hatch), None, "raster"

    def iterate_layers(self, coordinate_system: CoordinateSystem) -> Iterator[IFOV_AeroBasicProgram]:
        for index, kind, z, direction, segments, paths, mode in self._layer_geometry():
            reference = Point3D(self.center.X, self.center.Y, self.center.Z + z)
            pattern = {"contour": "contour-following", "cells": f"hatching {direction.name} in cells"}.get(
                mode, f"hatching {direction.name}")
            if paths is None:
                if not len(segments):
                    continue
                # one 2-vertex path per raster line: the same text as IFOV_Lines, written vectorised
                drawing = IFOV_PolyLines.from_vertex_array(reference, segments.reshape(-1, 2),
                                                           np.arange(0, 2 * len(segments) + 1, 2),
                                                           velocity=self.velocity, power=self.layer_power(kind))
                content = f"{len(segments)} lines"
            else:
                vertices, offsets = paths
                if len(offsets) < 2:
                    continue
                if kind != "surface":  # a contour plane is flat: no Z per vertex
                    vertices = vertices[:, :2]
                drawing = IFOV_PolyLines.from_vertex_array(reference, vertices, offsets, velocity=self.velocity,
                                                           power=self.layer_power(kind),
                                                           writing_speed_mm_s=self.layer_speed(kind))
                content = f"{len(offsets) - 1} paths, {len(vertices)} vertices"
            for program in drawing.iterate_layers(coordinate_system, objective=self.objective):
                program.lines.insert(0, f"' HeightMap_IFOV layer {index} ({kind}), z = {z:.4f} um, "
                                        f"{content}, {pattern}")
                yield program

    # ------------------------------------------------------------------ information

    def statistics(self, compare_slice_size: Optional[float] = COMPARE_SLICE_SIZE_UM) -> dict[str, Any]:
        """ Number of layers and raster lines, total writing length and time (no programs are generated).

        Parameters
        ----------
        compare_slice_size : float, optional
            z-following only: also report uniform slicing at this layer height (same socket, hatch and
            directions) under ``"uniform_comparison"``; None: no comparison.

        Returns
        -------
        dict
            ``writing_time_min`` is length / writing speed; with z-following every move takes at least
            |dz| / Z speed (``IFOV_Z_SPEED_MM_S``), as in :func:`nanofactorysystem.time_estimate.estimate_program_s`.
            ``jump_time_min`` adds the laser-off moves from the galvo centre to the first line and between the
            lines / paths (T279; as in ``estimate_program_s`` a ``RAPID`` runs at the writing speed of the layer,
            Z limited by ``ZF``), ``total_time_min`` is the sum (without layer overhead); per layer ``jumps``
            and ``jump_s``. z-following adds ``vertices`` and per layer ``vertices``, ``z_range_um`` and
            ``time_s``; ``uniform_comparison.time_ratio`` compares the total times.
        """

        objective_speed = ifov_writing_speed_mm_s(self.objective)
        per_layer = []
        for index, kind, z, direction, segments, paths, mode in self._layer_geometry():
            speed = self.layer_speed(kind) or objective_speed
            if paths is None:
                length = float(np.hypot(segments[:, 2] - segments[:, 0], segments[:, 3] - segments[:, 1]).sum())
                layer = {"kind": kind, "z_um": z, "lines": len(segments), "length_um": length}
                flat = np.zeros((len(segments), 1))
                layer |= _jumps(np.hstack((segments[:, :2], flat)), np.hstack((segments[:, 2:], flat)), speed)
                if self.is_z_following:
                    layer |= {"vertices": 2 * len(segments), "z_range_um": 0.0, "time_s": length / 1000 / speed}
            else:
                vertices, offsets = paths
                steps = np.diff(vertices, axis=0)
                inside = np.ones(len(steps), dtype=bool)
                inside[offsets[1:-1] - 1] = False  # the jump from one path to the next is not written
                steps = steps[inside]
                distances = np.linalg.norm(steps, axis=1)
                time_s = float(np.maximum(distances / 1000 / speed, np.abs(steps[:, 2]) / 1000 / IFOV_Z_SPEED_MM_S).sum())
                heights = vertices[:, 2] if len(vertices) else np.zeros(1)
                layer = {"kind": kind, "z_um": z, "lines": len(offsets) - 1, "length_um": float(distances.sum()),
                         "vertices": len(vertices), "z_range_um": float(heights.max() - heights.min()),
                         "time_s": time_s}
                layer |= _jumps(vertices[offsets[:-1]], vertices[offsets[1:] - 1], speed)
            if kind == "bulk":
                layer["plane_paths"] = mode
            per_layer.append(layer)
        length_um = sum(layer["length_um"] for layer in per_layer)
        result = {
            "size_um": (self.width, self.length, self.structure_height),
            "pixels": (self.n_cols, self.n_rows),
            "layers": len(per_layer),
            "socket_layers": sum(1 for layer in per_layer if layer["kind"] == "socket"),
            "lines": sum(layer["lines"] for layer in per_layer),
            "max_lines_per_layer": max((layer["lines"] for layer in per_layer), default=0),
            "length_mm": length_um / 1000,
            "writing_time_min": length_um / 1000 / objective_speed / 60,
            "jump_time_min": sum(layer["jump_s"] for layer in per_layer) / 60,
            "per_layer": per_layer,
        }
        if self.is_z_following:
            result["writing_time_min"] = sum(layer["time_s"] for layer in per_layer) / 60
        result["total_time_min"] = result["writing_time_min"] + result["jump_time_min"]
        if self.is_z_following:
            result["vertices"] = sum(layer["vertices"] for layer in per_layer)
            result["surface_layers"] = sum(1 for layer in per_layer if layer["kind"] == "surface")
            if compare_slice_size is not None:
                uniform = self.uniform_twin(compare_slice_size).statistics()
                result["uniform_comparison"] = {
                    "slice_size_um": compare_slice_size,
                    "layers": uniform["layers"],
                    "length_mm": uniform["length_mm"],
                    "writing_time_min": uniform["writing_time_min"],
                    "total_time_min": uniform["total_time_min"],
                    "time_ratio": result["total_time_min"] / uniform["total_time_min"]
                    if uniform["total_time_min"] else float("nan"),
                }
        return result

    def uniform_twin(self, slice_size: float) -> "HeightMap_IFOV":
        """ The same structure with uniform slicing at ``slice_size`` (same socket layers, hatch, directions,
        powers); for comparisons. """

        twin = copy.copy(self)
        twin.slicing_mode, twin.adaptive_slicing = "uniform", False
        twin.slice_size = float(slice_size)
        twin.socket_slice_size = self.socket_slice_size or self.slice_size
        twin._layers, twin._layer_numbers, twin._top = None, [], None
        return twin

    def to_json(self) -> dict[str, Any]:
        """ JSON description that :func:`structure_from_json` can rebuild.

        A PNG height map is stored by its absolute path and SHA-256; an array
        is stored as array (large arrays make the experiment file large: use
        a PNG for real designs). Specs stored before the z-following fields
        existed load unchanged (their defaults give the stored mode).
        """

        h = self.height_map
        arguments = {
            "center": self.center,
            "height_map": str(self.png_path) if self.png_path is not None else h,
            "pixel_pitch": list(self.pixel_pitch),
            "socket_height": self.socket_height,
            "slice_size": self.slice_size,
            "height_per_gray_value": self.height_per_gray_value,
            "gray_offset": self.gray_offset,
            "png_sha256": self.png_sha256,
            "hatch_size": self.hatch_size,
            "velocity": self.velocity,
            "power": self.power,
            "objective": self.objective,
            "hatching_direction": self.hatching_direction,
            "alternating_hatch": self.alternating_hatch,
            "serpentine": self.serpentine,
            "adaptive_slicing": self.adaptive_slicing,
            "z_levels": self.z_levels,
            "socket_slice_size": self.socket_slice_size,
            "socket_hatch_size": self.socket_hatch_size,
            "min_segment_length": self.min_segment_length,
            "origin": self.origin,
            "max_levels": self.max_levels,
            "slicing_mode": self.slicing_mode,
            "z_method": self.z_method,
            "min_top_gap": self.min_top_gap,
            "z_step": self.z_step,
            "path_mode": self.path_mode,
            "plane_path_mode": self.plane_path_mode,
            "top_offset": self.top_offset,
            "surface_speed": self.surface_speed,
            "z_tolerance": self.z_tolerance,
            "max_slope": self.max_slope,
            "steep_mode": self.steep_mode,
            "low_columns": self.low_columns,
        }
        return {
            "__class__": self.__class__.__name__,
            "__module__": self.__class__.__module__,
            "center_point": self.center_point.as_tuple(),
            "__init__": {k: encode_json_value(v) for k, v in arguments.items()},
            "height_map_info": {"shape": list(h.shape), "min_um": float(h.min()), "max_um": float(h.max())},
            "layer_z_um": [z for _, z, _ in self.layers()],
        }

    def __repr__(self) -> str:
        return (f"HeightMap_IFOV({self.n_cols}x{self.n_rows} px, pitch {self.pixel_pitch} um, "
                f"socket {self.socket_height} um, max {self.max_height:.3f} um, slice {self.slice_size} um, "
                f"{self.slicing_mode}{f' {self.z_method}, gap {self.min_top_gap} um' if self.is_z_following else ''})")
