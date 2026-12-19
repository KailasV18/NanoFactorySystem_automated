##########################################################################
# Copyright (c) 2026 Hannes Robben                                       #
# <hannes.robben@phoenixd.uni-hannover.de>                               #
# This program is free software under the terms of the MIT license.      #
##########################################################################
"""Lab checks LZ-1 and LZ-2 of z-following slicing (T270, design ``docs/design/Z_FOLLOWING_SLICING.md`` §8).

z-following surface layers move A, B and Z together with the laser on (``IFOV_PolyLines`` with Z per vertex).
Before the first print, two laser-off checks answer whether the controller runs such programs and how well Z
follows:

* **LZ-1** (does it run): ``LZ1a_ifov_on`` (a ramp, a sine and a ``hold`` step with IFOV on), ``LZ1b_ifov_off``
  (the same program with IFOV off) and ``LZ1c_long_part<i>`` (a long sine program cut by the program splitter in
  front of ``RAPID A B Z``; run the parts one after the other).
* **LZ-2** (how well Z follows, Digital Scope): ``LZ2a_ramps_F<v>`` (ramps 0.5 µm high with slopes 0.05 … 1),
  ``LZ2b_sine_A<a>_F<v>`` (sines with amplitude a and periods 2 / 5 / 10 / 20 / 50 µm, one line each) and
  ``LZ2c_hold_F<v>`` (two 0.5 µm steps where the galvo stands still), each at the objective speed and at
  ``--low-speed``.

Every program is a real IFOV layer program as the slicer writes it, except that its ``GALVO LASEROVERRIDE A AUTO``
is replaced by ``OFF`` (the laser never fires; the next experiment's setup sets ``AUTO`` again) and that it has no
power statement; :func:`assert_laser_off` refuses anything else. The programs use
absolute stage coordinates around the position given with ``--at`` (the current position, objective clear of the
sample), Z within ± 1 µm of it. ``manifest.json`` lists every program with its block, the profile, the number of
lines, the Z range and the estimated run time (``time_estimate``, Z limited by ``ZF``).

Run with ``mains/`` as the working directory::

    cd mains
    python -m lab_checks.z_follow_check --at 1.31 19.5 24.1              # write into z_follow_runs/<timestamp>/
    python -m lab_checks.z_follow_check --at 1.31 19.5 24.1 --dry-run    # also run them on the simulated controller

Load the programs in Motion Composer on task 2 (the guide ``docs/guides/LAB_TESTS.md``, block L13, has the
steps and the Digital Scope signals).
"""
from __future__ import annotations

import argparse
import datetime
import json
import math
from pathlib import Path
from typing import Optional, Sequence

import numpy as np

from nanofactorysystem.aerobasic.programs.drawings.lines import IFOV_PolyLines, ifov_writing_speed_mm_s
from nanofactorysystem.aerobasic.programs.split import split_lines
from nanofactorysystem.devices.coordinate_system import CoordinateSystem, DropDirection, Point3D, Unit
from nanofactorysystem.time_estimate import estimate_program_s

HERE = Path(__file__).resolve().parent
RUNS = HERE / "z_follow_runs"            # generated programs and results (position-dependent, not committed)
LASER_OFF = "GALVO LASEROVERRIDE A OFF"
SLOPES = (0.05, 0.1, 0.2, 0.5, 1.0)      # LZ-2a
RAMP_HEIGHT_UM = 0.5
AMPLITUDES_UM = (0.05, 0.1, 0.2)         # LZ-2b
PERIODS_UM = (2.0, 5.0, 10.0, 20.0, 50.0)
SINE_LENGTH_UM = 100.0
VERTICES_PER_PERIOD = 16
HOLD_STEP_UM = 0.5                       # LZ-2c
LONG_LINES = 200                         # LZ-1c: about 16 000 program lines ...
LONG_MAX_LINES = 5000                    # ... cut into parts of at most this many lines


Path3D = list[Point3D]


def ramp_line(y: float, slope: float) -> Path3D:
    """ Flat 5 µm, up by ``RAMP_HEIGHT_UM`` with ``slope``, flat 5 µm, down again, flat 5 µm (centred on x = 0). """

    run = RAMP_HEIGHT_UM / slope
    xs = np.cumsum([0.0, 5.0, run, 5.0, run, 5.0])
    zs = [0.0, 0.0, RAMP_HEIGHT_UM, RAMP_HEIGHT_UM, 0.0, 0.0]
    xs -= xs[-1] / 2
    return [Point3D(float(x), y, z) for x, z in zip(xs, zs)]


def sine_line(y: float, amplitude: float, period: float, length: float = SINE_LENGTH_UM) -> Path3D:
    """ z = amplitude·sin(2π x / period) over ``length`` µm, ``VERTICES_PER_PERIOD`` vertices per period. """

    n = int(round(length / period * VERTICES_PER_PERIOD))
    xs = np.linspace(-length / 2, length / 2, n + 1)
    return [Point3D(float(x), y, float(amplitude * math.sin(2 * math.pi * (x + length / 2) / period))) for x in xs]


def hold_line(y: float) -> Path3D:
    """ Flat 10 µm, Z up by ``HOLD_STEP_UM`` at a fixed galvo position, flat 10 µm, down again, flat 10 µm. """

    h = HOLD_STEP_UM
    points = [(-15, 0), (-5, 0), (-5, h), (5, h), (5, 0), (15, 0)]
    return [Point3D(float(x), y, float(z)) for x, z in points]


def rows(n: int, pitch: float = 5.0) -> list[float]:
    """ y of n lines, ``pitch`` apart, centred on 0. """

    return [(i - (n - 1) / 2) * pitch for i in range(n)]


def profiles(objective: str, low_speed: float) -> list[dict]:
    """ Every check program as ``{"name", "block", "profile", "paths", "speed"}`` (speed None = objective). """

    a = [{"name": "LZ1a_ifov_on", "block": "LZ-1", "profile": "ramp slope 0.05, sine A 0.2 P 10, hold step",
          "paths": [ramp_line(-5.0, 0.05), sine_line(0.0, 0.2, 10.0, 40.0), hold_line(5.0)], "speed": None}]
    speeds = [(None, f"F{ifov_writing_speed_mm_s(objective):g}"), (low_speed, f"F{low_speed:g}")]
    lz2 = []
    for speed, tag in speeds:
        lz2.append({"name": f"LZ2a_ramps_{tag}", "block": "LZ-2", "speed": speed,
                    "profile": f"ramps {RAMP_HEIGHT_UM} um high, slopes {', '.join(map(str, SLOPES))} (one line each)",
                    "paths": [ramp_line(y, s) for y, s in zip(rows(len(SLOPES)), SLOPES)]})
        for amplitude in AMPLITUDES_UM:
            lz2.append({"name": f"LZ2b_sine_A{amplitude:g}_{tag}", "block": "LZ-2", "speed": speed,
                        "profile": f"sine amplitude {amplitude} um, periods {', '.join(f'{p:g}' for p in PERIODS_UM)}"
                                   f" um (one line each), {SINE_LENGTH_UM:g} um long",
                        "paths": [sine_line(y, amplitude, p) for y, p in zip(rows(len(PERIODS_UM)), PERIODS_UM)]})
        lz2.append({"name": f"LZ2c_hold_{tag}", "block": "LZ-2", "speed": speed,
                    "profile": f"two hold steps of {HOLD_STEP_UM} um", "paths": [hold_line(0.0)]})
    return a + lz2


def print_program(paths: list[Path3D], coordinate_system: CoordinateSystem, objective: str,
                  speed: Optional[float]) -> str:
    """ One IFOV layer program of 3D paths exactly as a print writes it (laser override AUTO), no power. """

    drawing = IFOV_PolyLines(Point3D(0, 0, 0), paths, velocity=5.0, power=None, writing_speed_mm_s=speed)
    [program] = list(drawing.iterate_layers(coordinate_system, objective=objective))
    return program.to_text(add_timestamp=False)


def laser_off(text: str) -> str:
    """ The program with every ``GALVO LASEROVERRIDE`` statement set to OFF, checked by :func:`assert_laser_off`.

    The IFOV header sets ``GALVO LASEROVERRIDE A AUTO``, so a line in front of the header would be overridden;
    the statement itself is replaced.
    """

    lines = [LASER_OFF if line.strip().upper().startswith("GALVO LASEROVERRIDE") else line
             for line in text.splitlines()]
    text = "\n".join(["' z-following lab check (T270): laser override OFF, no power statement"] + lines) + "\n"
    assert_laser_off(text)
    return text


def program_text(paths: list[Path3D], coordinate_system: CoordinateSystem, objective: str,
                 speed: Optional[float]) -> str:
    """ :func:`print_program` with the laser override OFF. """

    return laser_off(print_program(paths, coordinate_system, objective, speed))


def assert_laser_off(text: str) -> None:
    """ Refuse a program that could switch the laser on (override other than OFF, or a power statement). """

    for line in text.splitlines():
        statement = line.split("'", 1)[0].strip().upper()
        if statement.startswith("GALVO LASEROVERRIDE") and statement != LASER_OFF:
            raise RuntimeError(f"laser override not OFF: {line!r}")
        if statement.startswith("$AO["):
            raise RuntimeError(f"power statement in a laser-off check: {line!r}")


def write(at_mm: Sequence[float], out: Path, objective: str = "Zeiss 63x", low_speed: float = 1.0) -> list[dict]:
    """ Write every program and ``manifest.json`` into ``out``.

    Parameters
    ----------
    at_mm : (float, float, float)
        Current stage position X, Y, Z in mm; the programs run around it.
    out : Path
        Output folder (created).
    objective : str
        Objective whose IFOV settings and writing speed the programs use.
    low_speed : float
        Second writing speed of LZ-2 in mm/s.

    Returns
    -------
    list of dict
        The manifest entries.
    """

    x, y, z = (float(v) * 1000 for v in at_mm)
    system = CoordinateSystem(offset_x=x, offset_y=y, z_function=z, drop_direction=DropDirection.UP, unit=Unit.um)
    out.mkdir(parents=True, exist_ok=True)
    manifest = []
    for item in profiles(objective, low_speed):
        text = program_text(item["paths"], system, objective, item["speed"])
        manifest.append(_store(out, item, text))
    # LZ-1c: a long program, cut by the splitter as in a print (laser AUTO: cuts only in front of RAPID A B Z;
    # with the override OFF it could cut in front of any move), then switched to OFF part by part
    long_paths = [sine_line(y_um, 0.2, 10.0, 40.0) for y_um in rows(LONG_LINES, 0.25)]
    text = print_program(long_paths, system, objective, None)
    parts = [laser_off("\n".join(part)).splitlines()
             for part in split_lines(text.splitlines(), LONG_MAX_LINES, source="LZ1c_long")]
    for i, part in enumerate(parts, start=1):
        item = {"name": f"LZ1c_long_part{i}", "block": "LZ-1", "speed": None, "paths": [],
                "profile": f"part {i} of {len(parts)} of {LONG_LINES} sine lines (A 0.2, P 10, 40 um), "
                           f"cut at {LONG_MAX_LINES} lines"}
        manifest.append(_store(out, item, "\n".join(part) + "\n"))
    manifest.insert(1, _store(out, {"name": "LZ1b_ifov_off", "block": "LZ-1", "speed": None, "paths": [],
                                    "profile": "LZ1a with IFOV OFF (galvo without stage tracking)"},
                              (out / "LZ1a_ifov_on.pgm").read_text(encoding="ascii").replace("\nIFOV ON\n",
                                                                                             "\nIFOV OFF\n")))
    (out / "manifest.json").write_text(json.dumps({"at_mm": list(at_mm), "objective": objective,
                                                   "low_speed_mm_s": low_speed, "programs": manifest}, indent=2),
                                       encoding="utf-8")
    return manifest


def _store(out: Path, item: dict, text: str) -> dict:
    path = out / f"{item['name']}.pgm"
    path.write_text(text, encoding="ascii")
    z_mm = [float(word[1:]) for line in text.splitlines() if line.startswith(("RAPID", "LINEAR"))
            for word in line.split() if word.startswith("Z")]
    return {"file": path.name, "block": item["block"], "profile": item["profile"],
            "writing_speed_mm_s": item["speed"], "lines": len(text.splitlines()),
            "z_range_um": round((max(z_mm) - min(z_mm)) * 1000, 6) if z_mm else 0.0,
            "estimated_s": round(estimate_program_s(text), 3)}


def dry_run(out: Path, at_mm: Sequence[float]) -> dict:
    """ Run every program of ``out`` on the simulated controller; store and return ``dry_run.json``. """

    from nanofactorysystem.backends.dummy import FakeA3200Transport, SimulatedWorld

    world = SimulatedWorld(seed=0)
    transport = FakeA3200Transport(world)
    results = {}
    for entry in json.loads((out / "manifest.json").read_text(encoding="utf-8"))["programs"]:
        world.stage.update(dict(zip("XYZ", map(float, at_mm))))
        lines = (out / entry["file"]).read_text(encoding="ascii").splitlines()
        executed, not_simulated = transport.run_program(lines)
        results[entry["file"]] = {"executed": executed, "not_simulated": not_simulated,
                                  "end_mm": [world.stage[a] for a in "XYZ"], "exposures": len(world.exposures)}
    (out / "dry_run.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    return results


def main(argv: Optional[Sequence[str]] = None) -> Path:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--at", nargs=3, type=float, required=True, metavar=("X", "Y", "Z"),
                        help="current stage position in mm (objective clear of the sample)")
    parser.add_argument("--objective", default="Zeiss 63x")
    parser.add_argument("--low-speed", type=float, default=1.0, help="second writing speed of LZ-2 in mm/s")
    parser.add_argument("--out", type=Path, help="output folder (default z_follow_runs/<timestamp>)")
    parser.add_argument("--dry-run", action="store_true", help="also run the programs on the simulated controller")
    args = parser.parse_args(argv)
    out = args.out or RUNS / datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    manifest = write(args.at, out, args.objective, args.low_speed)
    for entry in manifest:
        print(f"{entry['file']:<28} {entry['block']}  {entry['lines']:>6} lines  ~{entry['estimated_s']:>7.2f} s  "
              f"z range {entry['z_range_um']:.3f} um")
    if args.dry_run:
        results = dry_run(out, args.at)
        failed = [name for name, result in results.items() if result["not_simulated"]]
        print(f"dry run: {len(results)} programs, statements not simulated in: {failed or 'none'}")
    print(f"written to {out}")
    return out


if __name__ == "__main__":
    main()
