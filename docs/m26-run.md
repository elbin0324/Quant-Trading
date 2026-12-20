# Reproduce the futures experiments

## Included release

The ZIP includes the tracked Python source, offline HTML report and the archived research outputs. The local Git history contains source and study plans. Large generated files are outside Git. Open `artifacts/model26/report.html` in a recent browser. No network connection or account login is needed. The historical website can also be served on loopback from the unzipped folder.

```sh
python3 -IS tools/m3_preview.py --current 26 --host 127.0.0.1 --port 3000
```

Open `http://127.0.0.1:3000/`. The previous system review is available under `/model20/`. No order endpoint, market connection or credential is present in the dashboard.

## Verify from the archive

Use Python 3.11 or newer with the research dependencies in pyproject.toml. From the project root use a new virtual environment if needed. The installation step may require access to a package index.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install '.[research]'
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
python -m tools.m21_audit --refit
python -m tools.m23_study check
python -m tools.m24_study check
python -m tools.m25_study check
python -m tools.m25_risk
python -m tools.m25_window_audit
python -m tools.m25_study --overnight check
python -m unittest discover -s tests -q
```

The first command after installation can take several minutes. It refits annual V21 and V22 models, checks the V15 ancestry, and reprices every approved clock from recorded relative ES samples. Without `--refit` it uses saved tree splits. V23 and V24 refit by default. V25 and V26 verify the anchors and rules. The V25 risk checks rerun rolling starts and independently reconstruct their results. The audit compares portfolio exposure, routing, price paths, supported fine-clock aggregates and statistical results. Rebuild HTML with `python -m tools.m26_report` **after** verifying saved outputs. The report writer replaces the current report and regenerates its digest manifest.

The replay archive contains relative historical ES observations around proposed orders and derived research data. It does not include the entire original feeds. A checksum detects accidental changes to an archive whose manifest is trusted. It cannot attest to the original vendor feed, order book or provenance on its own. Clock and flow confirmations from external records cannot be independently re-extracted from the release alone.

## Full local rebuild with source data

Use a separate working copy. The following commands write generated files. Restore the exact [ES snapshot tapes](m2-tape.md), [volume data](m3-volume.md), [minute and flow sources](m4-run.md), [context](m16-context.md), fine samples and the V20 session evidence. Preserve `artifacts/model15/timing.csv.gz` and `artifacts/model20/sessions.csv`. Use the pinned local dated ES/MES archive under `data/tednovak.zip`, or supply its location with `--dated`. Check the separate [V25 clock documentation](m25-clock.md) before using other samples. The normal price paths use roughly three-second observations. Fine data powers only the reported sensitivity studies.

```sh
python -m tools.m21_study
python -m tools.m22_study
python -m tools.m21_audit --build --refit
python -m tools.m23_study events price train account clock stats
python -m tools.m24_study events price train account clock stats
python -m tools.m25_study events price account clock stats
python -m tools.m25_risk --build
python -m tools.m25_study --overnight events price account clock stats
python -c 'from pathlib import Path; from tools.m17_report import manifest; [manifest(Path(f"artifacts/model{i}")) for i in range(21,26)]'
python -m tools.m26_report
```

Use the verification commands again. None of these commands submit trades. There is no live or paper routing service started by the backtests. The separate read-only IBKR work from V20 remains independent.
