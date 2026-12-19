"""Lab check LZ-1 / LZ-2 of z-following slicing (T270): programs, laser safety, splitting and a dry run."""
import importlib.util
import json
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parents[2] / "mains" / "lab_checks" / "z_follow_check.py"
AT_MM = (1.31, 19.5, 24.1)


@pytest.fixture(scope="module")
def check():
    spec = importlib.util.spec_from_file_location("z_follow_check", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def written(check, tmp_path_factory):
    out = tmp_path_factory.mktemp("z_follow")
    check.main(["--at", *map(str, AT_MM), "--out", str(out), "--dry-run"])
    return out


def test_the_programs_of_lz1_and_lz2(written):
    manifest = json.loads((written / "manifest.json").read_text(encoding="utf-8"))
    names = [entry["file"] for entry in manifest["programs"]]
    assert names[:2] == ["LZ1a_ifov_on.pgm", "LZ1b_ifov_off.pgm"]
    assert {"LZ2a_ramps_F5.pgm", "LZ2a_ramps_F1.pgm", "LZ2c_hold_F5.pgm", "LZ2c_hold_F1.pgm",
            "LZ2b_sine_A0.05_F5.pgm", "LZ2b_sine_A0.2_F1.pgm"} <= set(names)
    parts = [name for name in names if name.startswith("LZ1c_long_part")]
    assert len(parts) >= 2
    entries = {entry["file"]: entry for entry in manifest["programs"]}
    assert entries["LZ2b_sine_A0.2_F5.pgm"]["z_range_um"] == pytest.approx(0.4, abs=1e-6)
    assert entries["LZ2a_ramps_F1.pgm"]["estimated_s"] > entries["LZ2a_ramps_F5.pgm"]["estimated_s"]


def test_no_program_can_switch_the_laser_on(check, written):
    for path in written.glob("*.pgm"):
        text = path.read_text(encoding="ascii")
        check.assert_laser_off(text)
        assert "GALVO LASEROVERRIDE A OFF" in text and "$AO[" not in text
    with pytest.raises(RuntimeError, match="not OFF"):
        check.assert_laser_off("GALVO LASEROVERRIDE A AUTO\n")
    with pytest.raises(RuntimeError, match="power"):
        check.assert_laser_off("$AO[0].A=1.0\n")


def test_every_move_carries_a_b_and_z(written):
    text = (written / "LZ1a_ifov_on.pgm").read_text(encoding="ascii")
    moves = [line for line in text.splitlines() if line.startswith(("LINEAR", "RAPID A", "RAPID Z"))]
    paths = [line for line in moves if " Z" in line]
    assert len(paths) > 10 and all(" A" in line and " B" in line for line in paths)
    z_mm = [float(word[1:]) for line in paths for word in line.split() if word.startswith("Z")]
    assert max(abs(z - AT_MM[2]) for z in z_mm) <= 0.001 + 1e-12  # within ± 1 µm of the given position
    off = (written / "LZ1b_ifov_off.pgm").read_text(encoding="ascii")
    assert "\nIFOV ON\n" not in off and off.replace("\nIFOV OFF\n", "\nIFOV ON\n", 2) != off


@pytest.mark.parametrize("part", ["LZ1c_long_part2.pgm", "LZ1c_long_part3.pgm"])
def test_split_parts_start_at_a_path_as_in_a_print(written, part):
    # cut as in a print (laser AUTO): the first body move of a part is the RAPID with A, B and Z of a path,
    # never a LINEAR from the galvo centre
    lines = (written / part).read_text(encoding="ascii").splitlines()
    first_move = next(line for line in lines[lines.index("IFOV ON"):] if line.startswith(("RAPID", "LINEAR")))
    assert first_move.startswith("RAPID Z") and " A" in first_move and " B" in first_move


def test_dry_run_simulates_every_statement(written):
    results = json.loads((written / "dry_run.json").read_text(encoding="utf-8"))
    assert len(results) == len(list(written.glob("*.pgm")))
    for name, result in results.items():
        assert result["not_simulated"] == 0, name
        # whole programs end on their start height; a part ends inside the sine (± 0.2 µm)
        tolerance = 0.0002 + 1e-12 if "_part" in name else 1e-9
        assert result["end_mm"][2] == pytest.approx(AT_MM[2], abs=tolerance), name
