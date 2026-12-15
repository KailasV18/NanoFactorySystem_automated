##########################################################################
# Copyright (c) 2026 Hannes Robben                                       #
# <hannes.robben@phoenixd.uni-hannover.de>                               #
# This program is free software under the terms of the MIT license.      #
##########################################################################
"""Live view of the DHM hologram at a chosen OPL motor position (T237), successor of ``test/manual/devices/live_tilt*.py``.

Talks to the legacy DHM server (``DhmClient``, ``dhm.host`` / ``dhm.port`` of ``~/nanofactory.json``, default
192.168.22.2:27182), the same connection an experiment with ``legacy_raw`` uses. It needs neither DHMConnect nor
OffAxisHolo: the spectrum view is a plain FFT.

Window "DHM live" (OpenCV), keys:

=====  ==========================================================================
q      quit
f      switch hologram / spectrum view (spectrum: DC circle and first order marked)
+ -    OPL motor one step up / down (``--step``, default 10 µm)
m      motor scan (``Dhm.motorscan``, the scan of ``Experiment.opl_scan``) from the current position; the motor
       stays at its result
c      OPL curve: current position ± ``--curve-range`` in ``--step`` steps; per position the contrast of the
       motor scan and the fringe modulation; CSV into ``--out``; the motor goes to the modulation maximum
e      optimise the exposure once (as ``Dhm.getimage(opt=True)``)
s      save the current hologram: ``.png`` (8 bit), ``.npy`` (raw), ``.json`` (values)
=====  ==========================================================================

The console shows per frame: motor position, overflow pixels (>= 255), mean, fringe modulation (amplitude of the
first order relative to the mean, 0 … 1; highest at the right motor position) and the first-order position.

Close the live view before an experiment starts: both connect to the DHM server.

Run with ``mains/`` as the working directory::

    cd mains
    python -m lab_checks.dhm_live                         # motor stays where it is
    python -m lab_checks.dhm_live --motor 350             # move the OPL motor to 350 µm first
    python -m lab_checks.dhm_live --motor 350 --exposure  # and optimise the exposure once
    python -m lab_checks.dhm_live --scan                  # motor scan first, then live view at its result
    python -m lab_checks.dhm_live --curve 1500 1850 10    # OPL curve 1500 … 1850 µm in 10 µm steps first
    python -m lab_checks.dhm_live --dry-run               # simulated DHM

OPL curve (F47): the motor scan maximises the intensity contrast (95 % − 5 % quantile of 5 images / 255), Koala
uses its own criterion, and the fringe modulation is the criterion for a good hologram. The curve records the
first two at every position with the exposure left unchanged, so the optima can be compared.
"""
from __future__ import annotations

import argparse
import datetime
import json
import logging
from pathlib import Path
from typing import Optional

import numpy as np

HERE = Path(__file__).resolve().parent
OUT = HERE / "dhm_live_saves"          # saved holograms (not committed)
WINDOW = "DHM live"


def _spectrum(holo: np.ndarray) -> np.ndarray:
    """ Centred magnitude spectrum of a hologram. """

    return np.abs(np.fft.fftshift(np.fft.fft2(np.asarray(holo, dtype=float))))


def analyse(holo: np.ndarray, *, dc_radius: float) -> dict:
    """ Values of one hologram for the live view.

    Parameters
    ----------
    holo : ndarray
        Hologram (2-D).
    dc_radius : float
        Radius of the zero order in the spectrum in pixels (``dcRadius`` of the objective); the first order is
        searched outside it.

    Returns
    -------
    dict
        ``overflow`` (pixels >= 255), ``mean``, ``max``, ``modulation`` (2 |S(f1)| / |S(0)|: fringe amplitude
        relative to the mean), ``first_order_px`` ((fx, fy) from the centre of the spectrum, x right, y down).
    """

    holo = np.asarray(holo)
    spectrum = _spectrum(holo)
    h, w = spectrum.shape
    cy, cx = h // 2, w // 2
    y, x = np.mgrid[0:h, 0:w]
    outside = (x - cx) ** 2 + (y - cy) ** 2 > dc_radius ** 2
    outside &= x > cx  # one of the two conjugate orders
    if outside.any():
        index = np.argmax(np.where(outside, spectrum, -1.0))
        py, px = np.unravel_index(index, spectrum.shape)
        peak = float(spectrum[py, px])
        first = (int(px - cx), int(py - cy))
    else:
        peak, first = 0.0, (0, 0)
    dc = float(spectrum[cy, cx])
    return {"overflow": int(np.count_nonzero(holo >= 255)), "mean": float(holo.mean()), "max": float(holo.max()),
            "modulation": 2.0 * peak / dc if dc > 0 else 0.0, "first_order_px": first}


def frame(holo: np.ndarray, *, dc_radius: float, spectrum: bool) -> tuple[np.ndarray, dict]:
    """ Colour image for the window and the values of :func:`analyse`.

    Returns
    -------
    image : ndarray
        8-bit BGR image: the hologram with a centre cross, or the log spectrum with the DC circle and the first
        order (and its twin) marked.
    stats : dict
    """

    import nanofactorysystem.image.functions as image

    stats = analyse(holo, dc_radius=dc_radius)
    if not spectrum:
        img = image.normcolor(np.asarray(holo, dtype=float))
        return image.drawCross(img, 0, 0, 30, image.CV_RED, 1), stats
    log = np.log1p(_spectrum(holo))
    log = np.minimum(log, 0.6 * log.max())
    img = image.normcolor(log)
    img = image.drawCircle(img, 0, 0, dc_radius, image.CV_RED, 1)
    fx, fy = stats["first_order_px"]
    for sign in (1, -1):
        img = image.drawCross(img, sign * fx, sign * fy, 20, image.CV_RED, 1)
    return img, stats


def dc_radius_px(objective: dict, shape: tuple[int, int]) -> float:
    """ ``dcRadius`` of the objective, limited to a sixth of the smaller image side (small or simulated cameras). """

    return float(min(objective.get("dcRadius", 30), min(shape) / 6))


def save(holo: np.ndarray, stats: dict, out: Path) -> Path:
    """ Write ``<time>.png``, ``.npy`` and ``.json`` into ``out``; return the stem path. """

    import cv2

    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    stem = out / f"dhm_{datetime.datetime.now():%Y%m%d-%H%M%S-%f}"
    holo = np.asarray(holo)
    cv2.imwrite(str(stem.with_suffix(".png")), np.clip(holo, 0, 255).astype(np.uint8))
    np.save(stem.with_suffix(".npy"), holo)
    stem.with_suffix(".json").write_text(json.dumps(stats, indent=2), encoding="utf-8")
    return stem


def opl_curve(dhm, positions_um, *, objective: Optional[dict] = None, logger=None) -> list[dict]:
    """ Record the OPL curve: per motor position the motor-scan contrast and the fringe modulation.

    The exposure is not changed during the curve (it would move the contrast maximum).

    Parameters
    ----------
    dhm : Dhm
    positions_um : iterable of float
        Motor positions; positions outside the motor range are skipped.
    objective : dict, optional
        Objective section (``dcRadius`` for the modulation).

    Returns
    -------
    list of dict
        ``motor_um``, ``contrast`` (criterion of ``dhm/motorscan.py``), ``modulation``, ``overflow``, ``mean``.
    """

    from nanofactorysystem.dhm.motorscan import moveMotor

    lo, hi = float(dhm.device.MotorMinPos), float(dhm.device.MotorMaxPos)
    rows = []
    for m in positions_um:
        if not lo <= float(m) <= hi:
            continue
        contrast = moveMotor(dhm, float(m), opt=False)
        holo, _ = dhm.getimage(opt=False)
        stats = analyse(holo, dc_radius=dc_radius_px(objective or {}, np.shape(holo)))
        rows.append({"motor_um": float(dhm.device.MotorPos), "contrast": float(contrast),
                     "modulation": stats["modulation"], "overflow": stats["overflow"], "mean": stats["mean"]})
        if logger is not None:
            logger.info(f"OPL curve {rows[-1]['motor_um']:8.1f} µm: contrast {contrast:.3f}, "
                        f"modulation {stats['modulation']:.3f}")
    return rows


def curve_summary(rows: list[dict]) -> dict:
    """ Positions of the contrast and the modulation maximum of an OPL curve and their distance. """

    if not rows:
        return {"contrast_max_um": None, "modulation_max_um": None, "difference_um": None}
    by_contrast = max(rows, key=lambda r: r["contrast"])["motor_um"]
    by_modulation = max(rows, key=lambda r: r["modulation"])["motor_um"]
    return {"contrast_max_um": by_contrast, "modulation_max_um": by_modulation,
            "difference_um": by_modulation - by_contrast}


def save_curve(rows: list[dict], out: Path, extra: Optional[dict] = None) -> Path:
    """ Write the curve as ``opl_curve_<time>.csv`` and its summary as ``.json`` into ``out``. """

    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    stem = out / f"opl_curve_{datetime.datetime.now():%Y%m%d-%H%M%S-%f}"
    keys = ["motor_um", "contrast", "modulation", "overflow", "mean"]
    lines = [",".join(keys)] + [",".join(f"{r[k]}" for k in keys) for r in rows]
    stem.with_suffix(".csv").write_text("\n".join(lines) + "\n", encoding="utf-8")
    stem.with_suffix(".json").write_text(json.dumps({**curve_summary(rows), **(extra or {})}, indent=2),
                                         encoding="utf-8")
    return stem


def _run_curve(dhm, positions, out, logger, *, objective=None, motor_before_um=None) -> dict:
    rows = opl_curve(dhm, positions, objective=objective, logger=logger)
    summary = curve_summary(rows)
    stem = save_curve(rows, out, {"motor_before_um": motor_before_um})
    print(f"\nOPL curve: contrast max {summary['contrast_max_um']} µm, modulation max "
          f"{summary['modulation_max_um']} µm (difference {summary['difference_um']} µm); saved {stem}.csv")
    if summary["modulation_max_um"] is not None:
        dhm.device.MotorPos = summary["modulation_max_um"]
        logger.info(f"OPL motor moved to the modulation maximum {dhm.device.MotorPos:.1f} µm")
    return summary


def _status(stats: dict) -> str:
    fx, fy = stats["first_order_px"]
    return (f"motor {stats['motor_um']:8.1f} µm | overflow {stats['overflow']:6d} | mean {stats['mean']:6.1f} | "
            f"max {stats['max']:5.0f} | modulation {stats['modulation']:.3f} | first order ({fx:+d}, {fy:+d}) px")


def main(argv: Optional[list[str]] = None, *, backend=None) -> list[dict]:
    """ Live view; ``--frames N --no-window`` runs headless (tests).

    Parameters
    ----------
    argv : list of str, optional
    backend : DummyBackend, optional
        Simulated hardware for ``--dry-run`` (a new one if None).

    Returns
    -------
    list of dict
        The values of every frame shown (with ``motor_um``).
    """

    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--user", default="Hannes", help="user key in ~/nanofactory.json")
    parser.add_argument("--objective", default="Zeiss 63x")
    parser.add_argument("--motor", type=float, default=None, help="move the OPL motor here first (µm)")
    parser.add_argument("--step", type=float, default=10.0, help="motor step of + / - (µm)")
    parser.add_argument("--exposure", action="store_true", help="optimise the exposure once at the start")
    parser.add_argument("--scan", action="store_true",
                        help="run the motor scan first (start: --motor or the current position)")
    parser.add_argument("--curve", type=float, nargs=3, metavar=("START", "STOP", "STEP"), default=None,
                        help="record the OPL curve START … STOP (µm) first; the motor goes to the modulation maximum")
    parser.add_argument("--curve-range", type=float, default=100.0,
                        help="half width of the curve of key c around the current position (µm)")
    parser.add_argument("--spectrum", action="store_true", help="start in the spectrum view")
    parser.add_argument("--dry-run", action="store_true", help="simulated DHM")
    parser.add_argument("--out", type=Path, default=OUT, help="folder for saved holograms")
    parser.add_argument("--frames", type=int, default=None, help="stop after this many frames")
    parser.add_argument("--no-window", action="store_true", help="no window (with --frames)")
    parser.add_argument("--save", action="store_true", help="save the last frame")
    args = parser.parse_args(argv)

    from nanofactorysystem import Dhm, getLogger, sysConfig

    logger = getLogger()
    logger.setLevel(logging.INFO)
    objective = sysConfig.objective(args.objective)
    driver = None
    if args.dry_run:
        if backend is None:
            from nanofactorysystem.backends import DummyBackend
            backend = DummyBackend(seed=0)
        driver = backend.dhm_driver(objective)
    cv2 = None
    if not args.no_window:
        import cv2

    frames: list[dict] = []
    spectrum = args.spectrum
    with Dhm(args.user, objective, logger, driver=driver) as dhm:
        if args.motor is not None:
            dhm.device.MotorPos = args.motor
            logger.info(f"OPL motor moved to {dhm.device.MotorPos:.1f} µm")
        else:
            logger.info(f"OPL motor stays at {dhm.device.MotorPos:.1f} µm")
        if args.exposure:
            dhm.getimage(opt=True)
            logger.info(f"Exposure optimised: {dhm.device.CameraShutterUs:.1f} µs")
        if args.scan:
            result = dhm.motorscan(args.motor)
            logger.info(f"Motor scan: optimum {result:.1f} µm (motor at {dhm.device.MotorPos:.1f} µm)")
        if args.curve is not None:
            start, stop, step = args.curve
            _run_curve(dhm, np.arange(start, stop + step / 2, step), args.out, logger, objective=objective,
                       motor_before_um=float(dhm.device.MotorPos))
        holo, stats = None, None
        while args.frames is None or len(frames) < args.frames:
            holo, _ = dhm.getimage(opt=False)
            image, stats = frame(holo, dc_radius=dc_radius_px(objective, np.shape(holo)), spectrum=spectrum)
            stats["motor_um"] = float(dhm.device.MotorPos)
            frames.append(stats)
            print("\r" + _status(stats), end="", flush=True)
            if cv2 is None:
                continue
            cv2.imshow(WINDOW, image)
            key = cv2.waitKey(10) & 0xFF
            if key == ord("q"):
                break
            if key == ord("f"):
                spectrum = not spectrum
            elif key in (ord("+"), ord("=")):
                dhm.device.MotorPos = dhm.device.MotorPos + args.step
            elif key == ord("-"):
                dhm.device.MotorPos = dhm.device.MotorPos - args.step
            elif key == ord("m"):
                result = dhm.motorscan(dhm.device.MotorPos)
                logger.info(f"\nMotor scan: optimum {result:.1f} µm (motor at {dhm.device.MotorPos:.1f} µm)")
            elif key == ord("c"):
                m0, half = float(dhm.device.MotorPos), args.curve_range
                _run_curve(dhm, np.arange(m0 - half, m0 + half + args.step / 2, args.step), args.out, logger,
                           objective=objective, motor_before_um=m0)
            elif key == ord("e"):
                dhm.getimage(opt=True)
                logger.info(f"\nExposure optimised: {dhm.device.CameraShutterUs:.1f} µs")
            elif key == ord("s"):
                print(f"\nSaved {save(holo, stats, args.out)}.*")
        print()
        if args.save and holo is not None:
            print(f"Saved {save(holo, stats, args.out)}.*")
    if cv2 is not None:
        cv2.destroyAllWindows()
    return frames


if __name__ == "__main__":
    main()
