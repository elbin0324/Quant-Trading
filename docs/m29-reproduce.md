# Reproduce or recover V29

See [HANDOFF.md](../HANDOFF.md) for the decision and next study. Run these commands at the Git root. All study outputs here go to new temporary directories. Keep the saved V28 and V29 evidence unchanged.

## Environment

The original workspace uses Linux, Python 3.12 and a C++17 compiler. Use the existing `.venv` there. On a fresh machine with Python 3.11+ and a C++17 compiler, prepare a new environment. The native research kernels need a writable checkout. Playwright and Chromium are optional for PDF rendering. Running the dashboard locally requires no server or account.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e '.[research,archive]'
```

Use ordinary assertion mode. For reproducible local checks use one thread per numerical library.

```sh
. .venv/bin/activate
export OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 OMP_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1
export PREP="$PWD/data/m29"
unset M29_TAPE
python tools/resume.py
python -m tools.m29_verify
```

## Portable checks without private data

The Git history and ZIP contain the source, tests, V27–V29 evidence, [lab notes](../research/v29/README.md), dashboard and PDF. Run the focused suite and reproduce the dashboard in a disposable copy. Without M29_TAPE the test comparing all 74 decision clocks with the historical archive skips. In evidence-only mode use the ledgers to check costs, account equity and block statistics. Avoid treating the saved fills as complete market data for a new strategy.

```sh
python -m unittest discover -s tests -p 'test_m29*.py'
COPY=$(mktemp -d)
cp -R artifacts/model29 "$COPY/report-copy"
python -m quant.m29.report "$COPY/report-copy"
cmp artifacts/model29/report.html "$COPY/report-copy/report.html"
```

## Full workspace inputs

The local Git workspace retains private `data/` and the environment. Plain Git clones and the ZIP omit them. Use the original workspace when possible. Otherwise restore authorized files at the paths in [the input manifest](../research/v29/inputs.sha256). Never include secrets, broker information or raw data in commits. New market releases belong in separate versioned directories.

| Location | Purpose |
|---|---|
| `data/m29/all.npz`, `dev.npz` | 4,459 retained full sessions, with a 3,970-session development prefix through 2024 |
| `data/m29/alternate.npz` | Alternate regular-session bars from Jan 3, 2023 through Apr 9, 2026. Other dates and premarket history share sources |
| `data/m29/samples.npz` | Irregular Thinkorswim price marks, approximately three seconds apart where present |
| `data/m2/YYYY-MM-DD.npy` | Dated ES, NQ, RTY and VIX snapshots for the peer controls |
| `data/m14cboe/*_History.csv` | Prior VIX, VIX3M, VVIX and SKEW observations |

The original scratch copy of prepared inputs was `/workspace/research_next/data`. The integrated project now reads `data/m29`. If only that subfolder is absent, restore the four prepared NPZ files from the original private scratch copy where available, then verify checksums. Full source reconstruction additionally uses `data/spy.csv.gz`, `data/spy-2026.csv.gz`, `data/m29/FRD.zip`, `data/spy-2026-sources/alpaca.parquet` and `data/m3aux/`. The source pins are recorded in [tape.json](../artifacts/model29/tape.json), [alternate_audit.json](../artifacts/model29/alternate_audit.json) and [samples.json](../artifacts/model29/samples.json). Optional V28 daily options and intermediate learning inputs are separate.

```sh
python tools/resume.py --require-archive
export M29_TAPE="$PREP/all.npz"
python -m unittest discover -s tests -p 'test_m29*.py'
python -m unittest discover -s tests
python -m tools.m29_path_check
CHECKS=$(mktemp -d)
python -m quant.m28.independent.v29_inputs "$PREP" data artifacts/model29 "$CHECKS/inputs.json"
python -m quant.m28.independent.v29_ledger "$M29_TAPE" artifacts/model29 "$CHECKS/ledger.json"
```

See the [single-day replay and event observer](m29-forward.md). For Jan 2, 2025 the annual weights come from `history/annual.json` and the prior state comes from `validation/peer_state.json`. The first long proposal at 10:55 ET is followed by a 10:56 simulated entry. That trade lost $108.61. The report shows realized results after decision time. Never use those fields as predictors.

## Reproduce the funded study in a new directory

The following commands run the four stages, generate diagnostics, replay 24,000 reordered account paths and generate the interactive report. For a quick comparison of recent summaries alone, run only `study` with `recent`. A full report requires all stages. Running the study or report in the original evidence folder overwrites saved files.

```sh
set -e
python tools/resume.py --require-archive
OUT=$(mktemp -d)
for stage in pilot validation recent history; do
  python -m quant.m29.study "$PREP" data "$OUT" "$stage"
done
python -m quant.m29.diagnose "$PREP" "$OUT"
for stage in recent history; do
  for family in primary combined; do
    python -m quant.m29.resample "$PREP/all.npz" "$OUT/$stage" "$OUT/$stage/resample" --which "$family"
  done
done
python -m quant.m29.report "$OUT"
python -m quant.m29.attribution "$OUT" "$OUT/attribution.json" --tape "$PREP/all.npz" --stages pilot validation recent history
python -m quant.m29.level_profile "$OUT" "$PREP/all.npz" "$OUT"
cp artifacts/model29/tape.json "$OUT/tape.json"
python -m quant.m29.margin --results "$OUT" --tape "$PREP/all.npz" --alternate "$PREP/alternate.npz" --out "$OUT/margin.csv"
echo "$OUT"
```

Use `python -m tools.m29_print "$OUT"` to render a PDF with Playwright and Chromium installed. PDF metadata and compressed file timestamps can vary. Compare the numeric ledgers and summaries. The independent audit, development comparisons, archived peer study and written notes are separate records. `tools.m29_verify` and `tools.m29_path_check` read the fixed saved evidence. They do not redirect to OUT.

## Rebuild inputs only when required

With the pinned raw sources present, run in a fresh directory. The alternate builder looks up FRD.zip in that directory. Compare the rebuilt array and sample hashes before use. Keep any new data vintage separate even when the differences seem minor.

```sh
BUILD=$(mktemp -d)
cp "$PREP/FRD.zip" "$BUILD/FRD.zip"
python -m quant.m28.tape data "$BUILD" --frd "$BUILD/FRD.zip"
python -m quant.m28.alternate data "$BUILD"
python -m quant.m28.samples data "$BUILD"
cmp artifacts/model29/tape.json "$BUILD/tape.json"
cmp artifacts/model29/samples.json "$BUILD/samples.json"
cmp artifacts/model29/alternate_audit.json "$BUILD/alternate_audit.json"
```
