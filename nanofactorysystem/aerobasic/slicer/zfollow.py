"""Z-following slicing of height maps (T271, design ``docs/design/Z_FOLLOWING_SLICING.md``).

Pure NumPy, no IFOV and no I/O; all lengths in µm, heights relative to the socket top.

Every printed column (pixel) with top height t is exposed

* in the planes z_k = k·p (k ≥ 1, p = Δ − g) for which t − z_k ≥ g (flat bulk), and
* once at its top t,

so two exposures of a column are never more than the slicing distance Δ apart and the top is never closer than
the minimum top gap g to the exposure below it. Two methods decide which layer writes the top:

* ``"band"`` (slicing dependence): layer k writes its plane and the tops of the columns whose top lies in its
  band, z_(k−1) + g ≤ t < z_k + g; Z moves less than max(p, g) inside a layer (layer 1 with
  ``low_columns="print"``: less than Δ, it also writes the tops 0 < t < g).
* ``"surface"`` (surface following): layers 1 … K − 1 write only their planes; layer K writes every top.

Both methods use K = ⌊(t_max − g) / p⌋ + 1 layers. :func:`line_paths` turns the exposure heights of one raster
line into laser-on paths (vertices at the pixel centres, ramps between them, split or hold above ``max_slope``,
simplified to a vertical tolerance).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

import numpy as np

__all__ = ["METHODS", "STEEP_MODES", "LOW_COLUMNS", "ZFollowParameters", "LayerExposure", "top_heights",
           "finishing_layer", "layer_count", "layer_exposure", "exposure_stack", "expected_height_after",
           "line_paths", "layer_paths", "LayerPaths",
           "simplify_path", "simplify_paths"]

METHODS = ("band", "surface")
STEEP_MODES = ("split", "hold")
LOW_COLUMNS = ("skip", "print")

#: Tolerance in µm for comparing heights with planes (floating point of k·p).
EPS_UM = 1e-9


@dataclass(frozen=True)
class ZFollowParameters:
    """ Parameters of z-following slicing.

    Parameters
    ----------
    slice_um : float
        Slicing distance Δ: the largest unexposed height between two exposures of a column.
    min_top_gap_um : float
        Minimum top gap g, 0 ≤ g < Δ: a plane closer than g below the top of a column is skipped.
    method : {"band", "surface"}
        Which layer writes the top of a column (module docstring).
    top_offset_um : float
        s: the top exposure lies this far below the design height.
    z_tolerance_um : float
        Largest vertical deviation of a simplified path from the exposure heights at the pixel centres.
    max_slope : float, optional
        |dz/ds| between two pixel centres above which ``steep_mode`` applies; None: always ramp.
    steep_mode : {"split", "hold"}
        ``"split"``: the path ends at the pixel edge and the next one starts there (Z moves with the laser
        off); ``"hold"``: the path stays at the pixel edge while Z moves (laser on).
    low_columns : {"skip", "print"}
        Columns with 0 < t < g: written once at t in layer 1 (``"print"``, default, decision Z5b of
        2026-12-19: g only prevents a second exposure closer than g, it is no lower limit of the structure)
        or not printed (``"skip"``).
    """

    slice_um: float
    min_top_gap_um: float
    method: str = "band"
    top_offset_um: float = 0.0
    z_tolerance_um: float = 0.005
    max_slope: Optional[float] = None
    steep_mode: str = "split"
    low_columns: str = "print"

    def __post_init__(self) -> None:
        if not self.slice_um > 0:
            raise ValueError(f"slice_um must be > 0, got {self.slice_um}")
        if not 0 <= self.min_top_gap_um < self.slice_um:
            raise ValueError(f"min_top_gap_um must be in [0, slice_um), got {self.min_top_gap_um}")
        if self.method not in METHODS:
            raise ValueError(f"method must be one of {METHODS}, got {self.method!r}")
        if self.z_tolerance_um < 0:
            raise ValueError("z_tolerance_um must be ≥ 0")
        if self.max_slope is not None and not self.max_slope > 0:
            raise ValueError("max_slope must be > 0 or None")
        if self.steep_mode not in STEEP_MODES:
            raise ValueError(f"steep_mode must be one of {STEEP_MODES}, got {self.steep_mode!r}")
        if self.low_columns not in LOW_COLUMNS:
            raise ValueError(f"low_columns must be one of {LOW_COLUMNS}, got {self.low_columns!r}")

    @property
    def pitch_um(self) -> float:
        """ Plane pitch p = Δ − g in µm. """

        return self.slice_um - self.min_top_gap_um


@dataclass(frozen=True)
class LayerExposure:
    """ Exposures of one z-following layer.

    Attributes
    ----------
    index : int
        Layer number k, 1 … K.
    plane_um : float
        Plane z_k = k·p in µm.
    z_um : np.ndarray
        Exposure height per pixel in µm (shape of the height map), NaN = not exposed in this layer.
    tops : np.ndarray
        Boolean per pixel: the top of the column is exposed in this layer.
    """

    index: int
    plane_um: float
    z_um: np.ndarray
    tops: np.ndarray

    @property
    def is_surface(self) -> bool:
        """ True if the layer writes at least one top (a surface layer, design §3.5). """

        return bool(self.tops.any())

    @property
    def mask(self) -> np.ndarray:
        """ Boolean per pixel: exposed in this layer. """

        return np.isfinite(self.z_um)


def top_heights(height_map_um: np.ndarray, params: ZFollowParameters) -> np.ndarray:
    """ Height t = h − s of the top exposure per column, NaN where the column is not printed.

    Parameters
    ----------
    height_map_um : np.ndarray
        Design heights above the socket top in µm.
    params : ZFollowParameters

    Returns
    -------
    np.ndarray
        float64 array of the same shape.
    """

    t = np.asarray(height_map_um, dtype=float) - params.top_offset_um
    printed = t > EPS_UM
    if params.low_columns == "skip":
        printed &= t >= params.min_top_gap_um - EPS_UM
    return np.where(printed, t, np.nan)


def finishing_layer(top_um: np.ndarray, params: ZFollowParameters) -> np.ndarray:
    """ Layer number j that finishes each column with ``"band"`` (0 where not printed).

    Planes 1 … j − 1 are exposed in the column (t − z_k ≥ g), its top lies in the band of layer j.
    """

    t = np.asarray(top_um, dtype=float)
    finite = np.isfinite(t)
    n_planes = np.floor((np.where(finite, t, 0.0) - params.min_top_gap_um) / params.pitch_um + EPS_UM)
    return np.where(finite, np.maximum(n_planes, 0).astype(int) + 1, 0)


def layer_count(top_um: np.ndarray, params: ZFollowParameters) -> int:
    """ Number K of z-following layers (the same for both methods); 0 if no column is printed. """

    j = finishing_layer(top_um, params)
    return int(j.max()) if j.size else 0


def layer_exposure(top_um: np.ndarray, k: int, params: ZFollowParameters,
                   n_layers: Optional[int] = None) -> LayerExposure:
    """ Exposure heights of layer k (1 … K).

    Parameters
    ----------
    top_um : np.ndarray
        Top heights from :func:`top_heights`.
    k : int
        Layer number.
    params : ZFollowParameters
    n_layers : int, optional
        K, if already known (saves one pass over the map).

    Returns
    -------
    LayerExposure
    """

    t = np.asarray(top_um, dtype=float)
    j = finishing_layer(t, params)
    n_layers = layer_count(t, params) if n_layers is None else n_layers
    if not 1 <= k <= n_layers:
        raise ValueError(f"layer {k} outside 1 … {n_layers}")
    plane = k * params.pitch_um
    planes = (j > 0) & (k < j)
    if params.method == "band":
        tops = j == k
    else:
        tops = (j > 0) & (k == n_layers)
    z = np.full(t.shape, np.nan)
    z[planes] = plane
    z[tops] = t[tops]
    return LayerExposure(k, plane, z, tops)


def exposure_stack(top_um: np.ndarray, params: ZFollowParameters) -> np.ndarray:
    """ Exposure heights of all layers, shape (K, *map shape), NaN = not exposed (for checks and tests). """

    n_layers = layer_count(top_um, params)
    return np.array([layer_exposure(top_um, k, params, n_layers).z_um for k in range(1, n_layers + 1)])


def expected_height_after(top_um: np.ndarray, k: int, params: ZFollowParameters) -> np.ndarray:
    """ Highest exposure per column after layer k (0 = socket top, also for columns that are not printed).

    The basis of a layer target (T89); no voxel model, so it is the exposure height, not the cured height.
    """

    stack = exposure_stack(top_um, params)[:max(0, k)]
    if stack.shape[0] == 0:
        return np.zeros(np.shape(top_um))
    with np.errstate(invalid="ignore"):
        highest = np.nanmax(np.where(np.isfinite(stack), stack, -np.inf), axis=0)
    return np.where(np.isfinite(highest), highest, 0.0)


def simplify_path(path: np.ndarray, tolerance_um: float) -> np.ndarray:
    """ Douglas–Peucker with the vertical distance: drop vertices whose z deviates at most ``tolerance_um``
    from the straight line between the kept neighbours.

    Parameters
    ----------
    path : np.ndarray
        (M, 2) vertices [s, z] with strictly increasing or strictly decreasing s.
    tolerance_um : float

    Returns
    -------
    np.ndarray
        The kept vertices, first and last always included.
    """

    n = len(path)
    if n <= 2:
        return path
    keep = np.zeros(n, dtype=bool)
    keep[0] = keep[-1] = True
    stack = [(0, n - 1)]
    s, z = path[:, 0], path[:, 1]
    while stack:
        a, b = stack.pop()
        if b - a < 2:
            continue
        inner = slice(a + 1, b)
        chord = z[a] + (z[b] - z[a]) * (s[inner] - s[a]) / (s[b] - s[a])
        deviation = np.abs(z[inner] - chord)
        i = int(np.argmax(deviation))
        if deviation[i] > tolerance_um:
            m = a + 1 + i
            keep[m] = True
            stack += [(a, m), (m, b)]
    return path[keep]


def _simplify_keep(s: np.ndarray, z: np.ndarray, offsets: np.ndarray, tolerance_um: float) -> np.ndarray:
    """ Douglas–Peucker keep mask for paths stored one after the other in ``s``, ``z`` (path k is
    ``offsets[k]:offsets[k + 1]``); one set of NumPy operations per recursion level over all open intervals. """

    keep = np.zeros(len(s), dtype=bool)
    if len(s) == 0:
        return keep
    keep[offsets[:-1]] = True
    keep[offsets[1:] - 1] = True
    long_paths = np.diff(offsets) > 2
    lo, hi = offsets[:-1][long_paths], offsets[1:][long_paths] - 1
    while len(lo):
        inner = hi - lo - 1                                    # interior points per interval (≥ 1)
        interval = np.repeat(np.arange(len(lo)), inner)
        first = np.concatenate(([0], np.cumsum(inner)[:-1]))
        index = lo[interval] + 1 + (np.arange(len(interval)) - first[interval])
        a, b = lo[interval], hi[interval]
        chord = z[a] + (z[b] - z[a]) * (s[index] - s[a]) / (s[b] - s[a])
        deviation = np.abs(z[index] - chord)
        largest = np.maximum.reduceat(deviation, first)
        at_max = np.flatnonzero(deviation == largest[interval])
        _, first_hit = np.unique(interval[at_max], return_index=True)  # first largest deviation per interval
        split = index[at_max[first_hit]]
        cut = largest > tolerance_um
        keep[split[cut]] = True
        lo = np.concatenate((lo[cut], split[cut]))
        hi = np.concatenate((split[cut], hi[cut]))
        open_ = hi - lo >= 2
        lo, hi = lo[open_], hi[open_]
    return keep


def simplify_paths(paths: list[np.ndarray], tolerance_um: float) -> list[np.ndarray]:
    """ :func:`simplify_path` for many paths at once (T277).

    The result equals :func:`simplify_path` path by path: Douglas–Peucker splits every interval independently at
    its first largest deviation, so the order in which the intervals are processed does not change it.

    Parameters
    ----------
    paths : list of np.ndarray
        (M, 2) vertices [s, z] each, s strictly monotonic.
    tolerance_um : float

    Returns
    -------
    list of np.ndarray
    """

    if not paths:
        return []
    offsets = np.concatenate(([0], np.cumsum([len(path) for path in paths]))).astype(np.int64)
    vertices = np.concatenate(paths)
    keep = _simplify_keep(vertices[:, 0], vertices[:, 1], offsets, tolerance_um)
    return [vertices[start:end][keep[start:end]] for start, end in zip(offsets[:-1].tolist(), offsets[1:].tolist())]


@dataclass(frozen=True)
class LayerPaths:
    """ Laser-on paths of all raster lines of one layer, stored one after the other (T277).

    Attributes
    ----------
    vertices : np.ndarray
        (N, 2) [s, z]: line coordinate and exposure height.
    offsets : np.ndarray
        Path k is ``vertices[offsets[k]:offsets[k + 1]]``.
    line : np.ndarray
        Raster line (row of the input) of every path; paths are ordered by line, then along the line.
    """

    vertices: np.ndarray
    offsets: np.ndarray
    line: np.ndarray

    def paths(self) -> list[np.ndarray]:
        """ The paths as a list of (M, 2) views. """

        return np.split(self.vertices, self.offsets[1:-1]) if len(self.line) else []


def layer_paths(z_lines_um: np.ndarray, pitch_along_um: float, start_um: float, params: ZFollowParameters,
                min_length_um: float = 0.0) -> LayerPaths:
    """ :func:`line_paths` for every row of ``z_lines_um`` at once (no Python loop per path).

    Parameters
    ----------
    z_lines_um : np.ndarray
        (L, n) exposure heights, one raster line per row in writing order (NaN = not exposed).
    pitch_along_um, start_um, params
        As in :func:`line_paths`.
    min_length_um : float
        Paths shorter than this along the line are dropped.

    Returns
    -------
    LayerPaths
        Row by row exactly the arrays :func:`line_paths` returns.
    """

    z_lines = np.atleast_2d(np.asarray(z_lines_um, dtype=float))
    n_lines, n = z_lines.shape
    width = n + 1  # a NaN column separates the lines, so no run crosses from one line into the next
    z = np.concatenate([z_lines, np.full((n_lines, 1), np.nan)], axis=1).ravel()
    exposed = np.isfinite(z)
    empty = LayerPaths(np.empty((0, 2)), np.zeros(1, dtype=np.int64), np.empty(0, dtype=np.int64))
    if not exposed.any():
        return empty
    connected = exposed[:-1] & exposed[1:]
    with np.errstate(invalid="ignore"):
        step = np.diff(z)
        steep = np.zeros_like(connected)
        if params.max_slope is not None:
            steep = connected & (np.abs(step) / pitch_along_um > params.max_slope + EPS_UM)
        changes = np.concatenate(([0], np.cumsum(step != 0)))
    joined = connected & ~steep
    starts = np.flatnonzero(exposed & np.concatenate(([True], ~joined)))
    ends = np.flatnonzero(exposed & np.concatenate((~joined, [True]))) + 1  # exclusive
    line = starts // width
    a_local, b_local = starts - line * width, ends - line * width
    flat = changes[ends - 1] == changes[starts]
    # Section vertices: edge, pixel centres, edge (flat sections: the two edges only)
    counts = np.where(flat, 2, ends - starts + 2)
    offsets = np.concatenate(([0], np.cumsum(counts))).astype(np.int64)
    section = np.repeat(np.arange(len(starts)), counts)
    j = np.arange(offsets[-1]) - offsets[section]                 # vertex number inside its section
    last = j == counts[section] - 1
    pixel_local = a_local[section] + j - 1                        # pixel of an interior vertex
    s_vertex = start_um + (pixel_local + 0.5) * pitch_along_um
    s_vertex[j == 0] = start_um + a_local[section[j == 0]] * pitch_along_um
    s_vertex[last] = start_um + b_local[section[last]] * pitch_along_um
    pixel = np.where(j == 0, starts[section], np.where(last, ends[section] - 1, starts[section] + j - 1))
    z_vertex = z[pixel]
    keep = _simplify_keep(s_vertex, z_vertex, offsets, params.z_tolerance_um)
    vertices = np.column_stack([s_vertex[keep], z_vertex[keep]])
    kept_offsets = np.concatenate(([0], np.cumsum(np.add.reduceat(keep, offsets[:-1])))).astype(np.int64)
    # hold: a section that starts with a steep step continues the path before it (galvo stays, Z moves)
    join = np.zeros(len(starts), dtype=bool)
    if params.steep_mode == "hold":
        join[1:] = steep[starts[1:] - 1] & (a_local[1:] > 0)
    path_start = ~join
    path_offsets = np.concatenate((kept_offsets[:-1][path_start], [kept_offsets[-1]]))
    path_line = line[path_start]
    if min_length_um > 0:
        first_s, last_s = vertices[path_offsets[:-1], 0], vertices[path_offsets[1:] - 1, 0]
        long_enough = np.abs(last_s - first_s) >= min_length_um
        if not long_enough.all():
            mask = np.repeat(long_enough, np.diff(path_offsets))
            vertices = vertices[mask]
            sizes = np.diff(path_offsets)[long_enough]
            path_offsets = np.concatenate(([0], np.cumsum(sizes))).astype(np.int64)
            path_line = path_line[long_enough]
    return LayerPaths(vertices, path_offsets, path_line)


def line_paths(z_line_um: np.ndarray, pitch_along_um: float, start_um: float,
               params: ZFollowParameters) -> list[np.ndarray]:
    """ Laser-on paths of one raster line.

    Parameters
    ----------
    z_line_um : np.ndarray
        Exposure height of the pixels along the line in writing order (NaN = not exposed).
    pitch_along_um : float
        Pixel pitch along the line; pixel i covers [start + i·pitch, start + (i+1)·pitch].
    start_um : float
        Line coordinate s of the edge of pixel 0.
    params : ZFollowParameters
        ``max_slope``, ``steep_mode`` and ``z_tolerance_um`` are used.

    Returns
    -------
    list of np.ndarray
        One (M, 2) array [s, z] per path, in line order, M ≥ 2. A run of exposed pixels starts and ends at the
        pixel edges with the height of its first and last pixel; between pixel centres the path ramps. Where the
        slope exceeds ``max_slope`` the path is split at the pixel edge (``"split"``) or gets two vertices there,
        one per height (``"hold"``).
    """

    return layer_paths(np.asarray(z_line_um, dtype=float)[None, :], pitch_along_um, start_um, params).paths()
