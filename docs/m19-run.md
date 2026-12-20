# V19 · Review, reproduce and verify

Extract the ZIP and open [the self-contained interactive report](../artifacts/model19/report.html). No web assets, sign-in or broker connection are required. In the artificial walkthrough choose **Exit**, then switch to **Stress** to see the effect of a delayed fill. Open the candle detail to inspect what was observable by the decision. Farther down, compare the original pilot with the two repetitions, change passive queue assumptions and inspect the historical account ledgers.

## Source and verification

The Git bundle contains the tracked code, research protocols and documentation. Use `git clone -b main futures-model19.bundle model19-source` for a local clone. The ZIP also contains the derivative evidence. Input archives, data entitlements, captures, virtual environments and account details are excluded. Some links for versions earlier than the packaged studies require older releases. The protocol commits precede their corresponding calculations. Later follow-ups used observations from previous results.

From the extracted project root with Python 3.11+ and an Eastern timezone database, use the standard library to verify the historical evidence. Keep the version folders together.

```sh
python3 -S -m quant.m16_verify artifacts/model16
python3 -S -m quant.m17_verify artifacts/model17
python3 -S -m quant.m18_verify artifacts/model18
```

See the scope of [V16](m16-verify.md), [V17](m17-verify.md) and [V18](m18-verify.md) verification. They cannot recover missing market data or certify actual fills. For a local review server use `python3 -S tools/m3_preview.py --current 19` and open [the report](http://127.0.0.1:3000/model19/).

## V19 replay

Use a local Python environment with the research extras. Commands below assume that its Python interpreter is active.

```sh
python -m pip install -e ".[research,archive]"
python -m unittest discover -s tests -p "test_m19*.py"
python -m tools.m19_replay --fixture
python -m tools.m19_report
```

The first replay creates two invented paths in memory, producing [the same example](../artifacts/model19/synthetic.json) used by the dashboard. The report builder reads historical evidence and regenerates report and manifest files locally. Check the original hashes before regenerating. The replay command alone needs no historical files.

A future offline replay can use captured data in the [default ES Last plus MES BidAsk format](m4-capture.md). Read [the coverage caveats](m19-data.md) first. The optional two-book mode is incompatible. Stop recording before running the replay. Use new result filenames and keep both input and output private.

```sh
python -m tools.m19_replay --capture data/day1.csv data/day2.csv --out runs/v19-private.json
```

Create the output directory first. A single capture is allowed. Files must cover distinct session dates. Prices are integer quarter-point ticks, money is integer USD cents, and second zero is 18:00 Eastern on the prior evening. The report includes input hashes, coverage, contacts and decision context. Results for 6 and 12 seconds show paired accounts, rejected trades, delayed fills, risk overruns and changes in later available capital.

Check the expected dates independently before reading the report. A supplied file with no complete observation is rejected. A date entirely missing from the files cannot be counted automatically. A replay with known settlements may still have incomplete coverage. Missing quotes during exposure leave the book unresolved. Quiet seconds and packet loss are indistinguishable in some feeds. The longest paired run helps establish whether the capture cadence supports the intended observation horizon. No orders are sent by this replay.

## Historical workflow

The research extras also support rebuilding from supplied intermediate evidence on a private copy. The individual component documents cover the optional source rebuilds. Several commands overwrite local derived files.

```sh
python -m tools.m16_structure --check
python -m tools.m16_context
python -m tools.m16_paths
python -m tools.m16_learn
python -m tools.m16_account
python -m tools.m16_stats
python -m tools.m17_context
python -m tools.m17_paths
python -m tools.m17_learn
python -m tools.m17_account
python -m tools.m17_stats
python -m tools.m17_sign
python -m tools.m17_weight
python -m tools.m17_pace
python -m tools.m17_week
python -m tools.m18_passive
python -m tools.m18_attribution
python -m tools.m18_persistence
python -m tools.m18_basis
python -m tools.m18_hold
python -m tools.m18_source
python -m tools.m18_risk
python -m tools.m18_repeat
```

Use [V15 preparation](m15-run.md) for the earlier inputs. See [V16 features](m16-structure.md), [cross markets](m16-context.md), [paths](m16-paths.md), [V17 clocks](m17-clock.md), [ETF reconstruction](m17-context.md), [execution](m17-paths.md), [dated contracts](m18-passive.md) and [tick conversion](m18-ticks.md) for source requirements. The [supplemental week](m17-results.md) accepts an optional `--file` argument with the exact unmodified Kaggle version 373 week-ending December 18 CSV, checked by SHA-256. Source-file checks require separate lawful access. A missing data entitlement is never a reason to fabricate observations.
