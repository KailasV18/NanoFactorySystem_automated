"""Capture-position plan generator (T85, master plan N2, contract ``GroupSpec`` 1.0).

:func:`plan_group` is a pure function: footprint, DHM field of view and
:class:`PlanSettings` in, a ``GroupSpec`` message out. Nothing moves; the
experiment executes the plan (T86) and the DHM service stitches the tiles.

Rules (design ``DHM_SERVICE_INTEGRATION.md`` §5 ``group``, TODO T85):

* **Small structure** (fits into the field of view with room for the steps):
  at least ``min_positions`` positions on square rings around the centre, step
  ``small_step_fraction`` × field of view (≈ 9 µm at 63x).
* **Large structure**: a ring of tiles whose centres lie on the bounding box
  of the footprint (so each ring tile sees ≈ 50 % substrate), then the tiles
  inside, on a lattice with step ``fov − overlap``; then extra positions on
  shifted lattices until every footprint point is seen by ``min_coverage``
  tiles (usable tile area = field of view minus the border band).
* Overlap ≥ ``2 × border_band_um + 10 µm`` (or ``min_overlap_um`` if larger).
* Jitter: every position moves by a uniform offset in ±``jitter_um`` from a
  generator seeded with ``seed`` (stored as ``jitter_seed``), so a plan is
  reproduced from its seed.
* ``single_shot``: one position at the centre (``group_kind = "single"``).
* :func:`background_group`: the same positions as a background group (SI3).

Coordinates: polygons are ``[y, x]`` in stage µm (contract ``polygon_um``),
positions ``{"x", "y", "z"}`` in stage µm.
"""
from __future__ import annotations

import copy
import math
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Optional, Sequence

import numpy as np

__all__ = [
    "PLAN_GENERATOR", "PlanSettings", "background_group", "coverage", "default_jitter_um", "dhm_fov_um",
    "plan_grid", "plan_group", "positions_xy",
]

PLAN_GENERATOR = {"name": "nanofactorysystem.measurement.plan", "version": "1.0"}

#: Jitter amplitude per objective (start values of T85; replaced after the M4 study).
_JITTER_UM = {"Zeiss 63x": 1.0, "Zeiss 20x": 3.0, "Nikon 20x": 3.0}


def default_jitter_um(objective: str) -> float:
    """ Start value of the jitter amplitude: ±1 µm (63x), ±3 µm (20x).

    Raises
    ------
    KeyError
        For an objective without a start value (give ``jitter_um`` explicitly).
    """
    return _JITTER_UM[objective]


def dhm_fov_um(pixel_um: float, roi_px: int) -> float:
    """ Field of view of the DHM camera: ROI side × object-plane pixel size.

    The pixel size comes from the parameter set, never from Koala (B17).
    """
    return float(pixel_um) * int(roi_px)


@dataclass(frozen=True)
class PlanSettings:
    """ Start values of the plan generator (configurable; M4 study pending).

    Parameters
    ----------
    min_positions : int
    frames_per_position : int
    min_coverage : int
        Tiles that must see every footprint point (large structures).
    small_step_fraction : float
        Step of small structures as fraction of the field of view.
    border_band_um : float
        Band at the tile edge that the stitching does not use.
    min_overlap_um : float
        Lower bound of the tile overlap; at least ``2 × border_band_um + 10``.
    jitter_um : float
        Amplitude of the uniform jitter; 0 switches it off.
    unwrap : str
    max_extra_rounds : int
        Shifted lattices added at most to reach ``min_coverage``.
    """

    min_positions: int = 9
    frames_per_position: int = 10
    min_coverage: int = 4
    small_step_fraction: float = 0.10
    border_band_um: float = 6.5
    min_overlap_um: float = 0.0
    jitter_um: float = 0.0
    unwrap: str = "fast2d"
    max_extra_rounds: int = 3

    def overlap_um(self) -> float:
        """ Overlap of neighbouring tiles: ``max(min_overlap_um, 2 × border_band_um + 10)``. """
        return max(float(self.min_overlap_um), 2.0 * float(self.border_band_um) + 10.0)


def _utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _bbox(footprint: Sequence) -> tuple[float, float, float, float]:
    points = np.asarray([vertex for polygon in footprint for vertex in polygon], dtype=float)
    if points.ndim != 2 or points.shape[1] != 2 or len(points) < 3:
        raise ValueError("footprint must be a list of polygons of [y, x] vertices")
    (ymin, xmin), (ymax, xmax) = points.min(axis=0), points.max(axis=0)
    return float(xmin), float(xmax), float(ymin), float(ymax)


def _inside(footprint: Sequence, x: np.ndarray, y: np.ndarray) -> np.ndarray:
    """ Even-odd rule over all polygons (points on several polygons count once). """
    result = np.zeros(x.shape, dtype=bool)
    for polygon in footprint:
        vertices = np.asarray(polygon, dtype=float)
        vy, vx = vertices[:, 0], vertices[:, 1]
        inside = np.zeros(x.shape, dtype=bool)
        for i in range(len(vertices)):
            j = i - 1
            crosses = (vy[i] > y) != (vy[j] > y)
            with np.errstate(divide="ignore", invalid="ignore"):
                x_cross = (vx[j] - vx[i]) * (y - vy[i]) / (vy[j] - vy[i]) + vx[i]
            inside ^= crosses & (x < x_cross)
        result |= inside
    return result


def _raster(footprint: Sequence, step: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """ Cell centres ``xs``, ``ys`` of a raster over the bounding box and the mask (ny, nx) inside the footprint. """
    xmin, xmax, ymin, ymax = _bbox(footprint)
    nx, ny = max(1, math.ceil((xmax - xmin) / step)), max(1, math.ceil((ymax - ymin) / step))
    xs = xmin + (np.arange(nx) + 0.5) * (xmax - xmin) / nx
    ys = ymin + (np.arange(ny) + 0.5) * (ymax - ymin) / ny
    gx, gy = np.meshgrid(xs, ys)
    return xs, ys, _inside(footprint, gx, gy)


def _samples(footprint: Sequence, step: float) -> tuple[np.ndarray, np.ndarray]:
    """ Cell centres of a raster over the bounding box that lie inside the footprint. """
    xs, ys, inside = _raster(footprint, step)
    gx, gy = np.meshgrid(xs, ys)
    return gx[inside], gy[inside]


def coverage(footprint: Sequence, positions: Sequence[tuple[float, float]], fov_um: float,
             border_band_um: float, sample_step_um: Optional[float] = None) -> int:
    """ Smallest number of tiles that see a footprint point (usable area: FOV minus border band).

    Parameters
    ----------
    footprint : list of polygons ([y, x] µm)
    positions : list of (x, y)
        Tile centres in µm.
    fov_um, border_band_um : float
    sample_step_um : float, optional
        Raster of the check; default FOV / 20.
    """
    step = sample_step_um or fov_um / 20.0
    xs, ys, inside = _raster(footprint, step)
    if not inside.any():
        return 0
    half = fov_um / 2.0 - border_band_um
    # every tile adds 1 to a rectangle of raster cells: a 2-D difference array keeps this O(positions + cells)
    # (T248; the former loop over positions took minutes for a 2 mm structure), with the same test |x − px| ≤ half
    diff = np.zeros((len(ys) + 1, len(xs) + 1), dtype=np.int64)
    for px, py in positions:
        i0, i1 = np.searchsorted(xs, px - half - 1e-9, "left"), np.searchsorted(xs, px + half + 1e-9, "right")
        j0, j1 = np.searchsorted(ys, py - half - 1e-9, "left"), np.searchsorted(ys, py + half + 1e-9, "right")
        if i0 < i1 and j0 < j1:
            diff[j0, i0] += 1
            diff[j0, i1] -= 1
            diff[j1, i0] -= 1
            diff[j1, i1] += 1
    counts = diff.cumsum(axis=0).cumsum(axis=1)[:len(ys), :len(xs)]
    return int(counts[inside].min())


def _small_positions(cx: float, cy: float, step: float, min_positions: int) -> list[tuple[float, float, str]]:
    rings, radius = [], 1
    total = 1
    while total < min_positions:
        ring = [(cx + i * step, cy + j * step) for j in range(-radius, radius + 1) for i in range(-radius, radius + 1)
                if max(abs(i), abs(j)) == radius]
        rings.append(ring)
        total += len(ring)
        radius += 1
    out = []
    for index, ring in enumerate(reversed(rings)):
        role = "ring" if index == 0 else "inner"
        out += [(x, y, role) for x, y in ring]
    return out + [(cx, cy, "center")]


def _lattice(start: float, stop: float, step: float) -> np.ndarray:
    n = max(1, math.ceil((stop - start) / step - 1e-9))
    return np.linspace(start, stop, n + 1) if stop > start else np.array([start])


def _large_positions(footprint, bbox, fov_um: float, settings: PlanSettings) -> list[tuple[float, float, str]]:
    xmin, xmax, ymin, ymax = bbox
    step = fov_um - settings.overlap_um()
    if step <= 0:
        raise ValueError(f"overlap {settings.overlap_um()} µm leaves no step in a field of view of {fov_um} µm")
    xs, ys = _lattice(xmin, xmax, step), _lattice(ymin, ymax, step)
    out = []
    # ring: lattice points on the bounding box, walked around (counter-clockwise from the lower left)
    ring = [(x, ys[0]) for x in xs] + [(xs[-1], y) for y in ys[1:]]
    if len(ys) > 1:
        ring += [(x, ys[-1]) for x in xs[-2::-1]]
    if len(xs) > 1:
        ring += [(xs[0], y) for y in ys[-2:0:-1]]
    seen = set()
    for x, y in ring:
        if (x, y) not in seen:
            seen.add((x, y))
            out.append((float(x), float(y), "ring"))
    out += [(float(x), float(y), "inner") for y in ys[1:-1] for x in xs[1:-1]]
    # extra: shifted lattices until min_coverage
    shifts = []
    fraction = 0.5
    for _ in range(settings.max_extra_rounds):
        shifts += [(fraction, 0.0), (0.0, fraction), (fraction, fraction)]
        fraction /= 2
    for sx, sy in shifts:
        if coverage(footprint, [(x, y) for x, y, _ in out], fov_um, settings.border_band_um) >= settings.min_coverage:
            break
        for y in ys:
            for x in xs:
                px, py = x + sx * step, y + sy * step
                if px <= xmax + 1e-9 and py <= ymax + 1e-9:
                    out.append((float(px), float(py), "extra"))
    return out


def plan_group(footprint: Sequence, *, fov_um: float, z_um: float, structure_id: str,
               layer_index: Optional[int], material: dict, settings: PlanSettings = PlanSettings(),
               seed: Optional[int] = None, target_ref: Optional[str] = None, single_shot: bool = False,
               n_frames: Optional[int] = None, exposure_us: Optional[float] = None,
               created_utc: Optional[str] = None) -> dict:
    """ Plan the capture positions of one structure (and layer) as ``GroupSpec`` 1.0.

    Parameters
    ----------
    footprint : list of polygons
        Occupied area in stage µm, ``[y, x]`` vertices (``occupied_um``).
    fov_um : float
        Side of the DHM field of view in the object plane (:func:`dhm_fov_um`).
    z_um : float
        Stage z of every position (the stage does not move in z for a capture).
    structure_id : str
    layer_index : int or None
    material : dict
        Material snapshot of the contracts (``MaterialSnapshot`` / ``contract_snapshot``).
    settings : PlanSettings
    seed : int, optional
        Jitter seed; None = no jitter (``jitter_seed`` null).
    target_ref : str, optional
    single_shot : bool
        One position at the centre.
    n_frames : int, optional
        Frames per position; default ``settings.frames_per_position``.
    exposure_us : float, optional
    created_utc : str, optional
        Fixed time stamp (tests); default now.

    Returns
    -------
    dict
        ``GroupSpec`` message; positions ordered ring → inner → extra / centre.
    """
    if fov_um <= 0:
        raise ValueError("fov_um must be positive")
    bbox = _bbox(footprint)
    xmin, xmax, ymin, ymax = bbox
    cx, cy = (xmin + xmax) / 2, (ymin + ymax) / 2
    small_step = settings.small_step_fraction * fov_um
    usable = fov_um - 2 * settings.border_band_um
    if single_shot:
        kind, raw = "single", [(cx, cy, "single")]
    elif max(xmax - xmin, ymax - ymin) + 2 * small_step <= usable:
        kind, raw = "layer", _small_positions(cx, cy, small_step, settings.min_positions)
    else:
        kind, raw = "layer", _large_positions(footprint, bbox, fov_um, settings)
        extra_radius = 1
        while len(raw) < settings.min_positions:
            raw += [(cx + i * small_step, cy + j * small_step, "extra")
                    for j in (-extra_radius, 0, extra_radius) for i in (-extra_radius, 0, extra_radius)
                    if (i, j) != (0, 0)][: settings.min_positions - len(raw)]
            extra_radius += 1
    return _group_spec(raw, kind, footprint, z_um=z_um, structure_id=structure_id, layer_index=layer_index,
                       material=material, settings=settings, seed=seed, target_ref=target_ref, n_frames=n_frames,
                       exposure_us=exposure_us, created_utc=created_utc, min_overlap_um=settings.overlap_um(),
                       min_coverage=settings.min_coverage)


def _group_spec(raw, kind, footprint, *, z_um, structure_id, layer_index, material, settings, seed, target_ref,
                n_frames, exposure_us, created_utc, min_overlap_um, min_coverage, generator_extra=None) -> dict:
    """ ``GroupSpec`` 1.0 from raw positions ``(x, y, role)``: jitter, frames, stitching block, plan generator. """
    if seed is not None and settings.jitter_um > 0:
        rng = np.random.default_rng(seed)
        offsets = rng.uniform(-settings.jitter_um, settings.jitter_um, size=(len(raw), 2))
    else:
        offsets = np.zeros((len(raw), 2))
    frames = int(n_frames if n_frames is not None else settings.frames_per_position)
    positions = []
    for index, ((x, y, role), (dx, dy)) in enumerate(zip(raw, offsets)):
        position = {"tile_index": index, "planned_um": {"x": round(float(x + dx), 4), "y": round(float(y + dy), 4),
                                                         "z": float(z_um)},
                    "role": role, "n_frames": frames}
        if exposure_us is not None:
            position["exposure_us"] = float(exposure_us)
        positions.append(position)
    return {
        "message_type": "GroupSpec", "schema_version": "1.0", "group_kind": kind,
        "structure": {"structure_id": structure_id, "occupied_um": copy.deepcopy([list(map(list, p)) for p in footprint]),
                      "target_ref": target_ref, "material": copy.deepcopy(material)},
        "layer_index": None if layer_index is None else int(layer_index),
        "positions": positions,
        "stitching": {"min_positions": int(settings.min_positions), "min_coverage": int(min_coverage),
                      "min_overlap_um": float(min_overlap_um), "border_band_um": float(settings.border_band_um),
                      "unwrap": settings.unwrap},
        "jitter_seed": None if seed is None or settings.jitter_um <= 0 else int(seed),
        "plan_generator": {**PLAN_GENERATOR, "settings": asdict(settings), **(generator_extra or {})},
        "created_utc": created_utc or _utc(),
    }


def plan_grid(footprint: Sequence, *, fov_um: float, step_um: float, z_um: float, structure_id: str,
              layer_index: Optional[int], material: dict, settings: PlanSettings = PlanSettings(),
              seed: Optional[int] = None, target_ref: Optional[str] = None, n_frames: Optional[int] = None,
              exposure_us: Optional[float] = None, created_utc: Optional[str] = None) -> dict:
    """ Fixed raster of capture positions with the anchor ring first (T248, strategy ``ring_grid``).

    The positions lie on a lattice from edge to edge of the bounding box of the footprint with a pitch of at
    most ``step_um`` (the pitch is shortened so that the last position lies on the edge): first the lattice
    points on the bounding box (the ring, each tile ≈ 50 % substrate, walked around as in :func:`plan_group`),
    then the inner points row by row. No extra lattices, no minimum number of positions: for a
    2050 µm structure and 50 µm this gives 42 × 42 = 1764 positions. Jitter as in :func:`plan_group`.

    Parameters
    ----------
    footprint : list of polygons
        ``[y, x]`` vertices in stage µm.
    fov_um : float
        DHM field of view.
    step_um : float
        Largest distance between neighbouring positions; must be smaller than the usable field
        (``fov_um − 2 × border_band_um``), so that neighbouring tiles overlap.
    z_um, structure_id, layer_index, material, settings, seed, target_ref, n_frames, exposure_us, created_utc
        As in :func:`plan_group` (``min_coverage``, ``min_positions`` and the overlap of ``settings`` are not used).

    Returns
    -------
    dict
        ``GroupSpec`` 1.0; ``stitching.min_overlap_um`` is the overlap of the fields of view at the actual pitch,
        ``plan_generator.step_um`` the requested and ``pitch_um`` the actual pitch (x, y).

    Raises
    ------
    ValueError
        A non-positive step or field of view, or a step that leaves no overlap of the usable fields.
    """
    if fov_um <= 0 or step_um <= 0:
        raise ValueError("fov_um and step_um must be positive")
    usable = fov_um - 2 * settings.border_band_um
    if step_um >= usable:
        raise ValueError(f"step {step_um} µm leaves no overlap of the usable field {usable} µm "
                         f"(field of view {fov_um} µm minus 2 × border band {settings.border_band_um} µm)")
    xmin, xmax, ymin, ymax = _bbox(footprint)
    xs, ys = _lattice(xmin, xmax, step_um), _lattice(ymin, ymax, step_um)
    ring = [(x, ys[0]) for x in xs] + [(xs[-1], y) for y in ys[1:]]
    if len(ys) > 1:
        ring += [(x, ys[-1]) for x in xs[-2::-1]]
    if len(xs) > 1:
        ring += [(xs[0], y) for y in ys[-2:0:-1]]
    raw, seen = [], set()
    for x, y in ring:
        if (x, y) not in seen:
            seen.add((x, y))
            raw.append((float(x), float(y), "ring"))
    raw += [(float(x), float(y), "inner") for y in ys[1:-1] for x in xs[1:-1]]
    pitch = (float(xs[1] - xs[0]) if len(xs) > 1 else 0.0, float(ys[1] - ys[0]) if len(ys) > 1 else 0.0)
    overlap = fov_um - max(pitch) if max(pitch) > 0 else fov_um
    return _group_spec(raw, "layer", footprint, z_um=z_um, structure_id=structure_id, layer_index=layer_index,
                       material=material, settings=settings, seed=seed, target_ref=target_ref, n_frames=n_frames,
                       exposure_us=exposure_us, created_utc=created_utc, min_overlap_um=overlap, min_coverage=1,
                       generator_extra={"strategy": "ring_grid", "step_um": float(step_um), "pitch_um": list(pitch)})


def background_group(group: dict, *, created_utc: Optional[str] = None) -> dict:
    """ Background group at the raster positions of ``group`` (SI3). """
    background = copy.deepcopy(group)
    background["group_kind"] = "background"
    background["created_utc"] = created_utc or _utc()
    return background


def positions_xy(group: dict) -> list[tuple[float, float]]:
    """ ``(x, y)`` of every position of a ``GroupSpec``. """
    return [(p["planned_um"]["x"], p["planned_um"]["y"]) for p in group["positions"]]


