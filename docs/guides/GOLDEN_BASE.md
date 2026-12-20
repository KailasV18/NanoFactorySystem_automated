# Golden base: print, export, freeze (T216)

The golden base is the frozen reference data set that all repositories check their results against: raw holograms
and camera images (GB-raw), reference heights from confocal / Sensofar and SEM (GB-ref), reconstructions with a
fixed software state (GB-products, OffAxisHolo) and the figures of MIRA (GB-analysis). The plan with all
structures and capture protocols is in `_system/DATENBEDARF_UND_GOLDEN_BASE_2026-12-06.md` (German).

## 1. Storage

- Outside every repository, not in Seafile and not in Git, e.g. `D:\DATA\golden_base\GB-v1\`, plus a second copy.
- Four folders: `GB-raw`, `GB-ref`, `GB-products`, `GB-analysis`; `manifest.json` in the root.
- The environment variable `GOLDEN_BASE_ROOT` points to the version folder; the regression tests skip without it.
- Data are never overwritten. New data get a new version folder (`GB-v2`).

## 2. Print GP-01 (one substrate per objective)

Script: `mains/Experiments/golden_base/gp01.py` (run from `mains/`).

1. Enter the lab values marked `# LAB:` (resin edges, center, substrate label, batch) and the print parameters from
   the parameter tests LP4 (`POWER_mW`, `HATCH_UM`), then set `PARAMETERS_FROM_LP4 = True`. A lab run refuses to
   start before that.
2. Optional S6 (Fresnel lens): enter `FRESNEL_N_STRUCTURE` / `FRESNEL_N_SURROUND` from the material registry.
3. S3 is the chain DOE until the design of the publication is delivered (data item D1): replace `S3_LEVELS`,
   `S3_FIELD_UM`, `S3_STEP_UM` then.
4. `python -m Experiments.golden_base.gp01 --layout --objective 63x`, then `--dry-run`, then without option.
   Each structure gets 32 DHM frames before (empty field = in-situ background) and after printing (protocol A).
5. Repeat with `--objective 20x` on a second substrate.

## 3. Capture protocols B–F

Script: `mains/Experiments/golden_base/gb_campaign.py` (run from `mains/`), on the printed GP-01 experiment:

- in situ, right after GP-01 on the same mount: `python -m Experiments.golden_base.gb_campaign --experiment <folder> --protocols C D E F`
  (C z stack ±4 µm, D 9 positions × 3 over 30 min, E 3 × 3 offsets with camera, F dark and flat frames: the script
  asks before each state change);
- after development and remounting: find a corner marker, compute its shift against the stored position, then
  `--protocols B --shift-um DX DY` (translation only; a rotation of the remounted sample is not corrected).

Every capture is listed with its protocol in `gb_campaign.jsonl` next to `experiment.h5`.
`python -m Experiments.golden_base.gb_campaign --dry-run` runs everything on simulated hardware.

## 4. Export to GB-raw

```bash
python -m nanofactorysystem.storage.golden_base export "<experiment folder>" "D:\DATA\golden_base\GB-v1\GB-raw\Zeiss 63x\gp01_63x"
```

Every capture becomes a lossless multi-page TIFF (native bit depth) with a JSON sidecar; DHM service captures
without raw frames are listed in `skipped_captures.json`. Each sidecar names the protocol (A for the captures of
GP-01, B–F from `gb_campaign.jsonl`).

## 5. Reference heights (GB-ref)

Original files of the confocal / Sensofar and SEM measurements plus one CSV of the step heights per structure
(`structure,height_um,method,repetition`).

## 6. Freeze

After GB-products (OffAxisHolo) and GB-analysis (MIRA) exist and the maintainer has approved the numbers and the
debug plots:

```bash
python -m nanofactorysystem.storage.golden_base build "D:\DATA\golden_base\GB-v1" --version GB-v1 ^
    --objective "Zeiss 63x" --objective "Zeiss 20x" --structure S1_a --structure S1_b ... ^
    --software nanofactorysystem=<commit> --software offaxisholo=<commit> --software mira=<commit> ^
    --parameters gp01_parameters.json
python -m nanofactorysystem.storage.golden_base verify "D:\DATA\golden_base\GB-v1"
```

`build` refuses an existing manifest; `verify` lists missing, changed and extra files and exits with 1 if any.
`test/storage/test_golden_base.py::test_real_golden_base_is_intact` runs the same check when `GOLDEN_BASE_ROOT`
is set.
