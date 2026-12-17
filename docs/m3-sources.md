# Model 3 supplementary futures data

The 2019 sample supplies **ES minute bars** for earlier history. The March–April 2026 sample supplies **paired ES and MES one-second bars** for a short cross-check. Neither supplies executable MES quotes. Both samples are separate from the [Thinkorswim snapshots](m2-tape.md). The sources are public repository copies with no verified grant of market data redistribution rights. Check your rights before use and keep raw and converted files private.

## Rebuild

Save the five linked files under the listed names in one input directory. The [converter](../tools/m3_sources.py) checks the SHA-256 of each file before parsing it. The one-minute comparison files do not supply missing seconds.

| Local filename | Pinned input |
|---|---|
| `glbx-mdp3-20190101-20191230.ohlcv-1m.csv.zst` | [2019 Databento GLBX.MDP3 ES minute export](https://raw.githubusercontent.com/siddharthyashkukreja-cloud/MScThesis_ABM/7308657029ef37518160e361d341a306202a8bf4/data/glbx-mdp3-20190101-20191230.ohlcv-1m.csv.zst) |
| `ES.csv` | [ES seconds](https://raw.githubusercontent.com/axb0306/cme-futures-ohlc/60abd3fb6369c6ce0b6a4a65b0f2562fc96b1264/ES/ES_tick_20260309_20260415.csv) |
| `MES.csv` | [MES seconds](https://raw.githubusercontent.com/axb0306/cme-futures-ohlc/60abd3fb6369c6ce0b6a4a65b0f2562fc96b1264/MES/MES_tick_20260309_20260415.csv) |
| `ES_1min.csv` | [ES minutes](https://raw.githubusercontent.com/axb0306/cme-futures-ohlc/60abd3fb6369c6ce0b6a4a65b0f2562fc96b1264/ES/ES_1min_20260120_20260415.csv) |
| `MES_1min.csv` | [MES minutes](https://raw.githubusercontent.com/axb0306/cme-futures-ohlc/60abd3fb6369c6ce0b6a4a65b0f2562fc96b1264/MES/MES_1min_20260120_20260415.csv) |

From the repository root, with fresh output directories, run the following. Omit `--tos data/m2` to skip the optional comparison against the Model 2 tape. Use `--out PATH` to put both directories in a different parent.

```sh
python -m pip install -e '.[research]' zstandard==0.25.0
python -m tools.m3_sources PATH_TO_INPUTS --tos data/m2
```

Both outputs contain one float64 NumPy matrix per observed session and an `audit.json`. Use `np.load(path, allow_pickle=False)`. The filename is the weekday on which the session ends. The clock starts at 18:00 America/New_York on the preceding calendar day and stops at 17:00. UTC conversion precedes session assignment, including through changes in daylight saving time. Retain shortened sessions and gaps. Check the trading calendar separately for eligibility. Each row must have unique, correctly aligned time within its instrument, positive whole-contract volume and internally consistent OHLC prices on the quarter-point grid. No interpolation, forward fill or price adjustment is applied.

## 2019 lead contract

`data/m3_2019/YYYY-MM-DD.npy` has columns **minute start, open, high, low, close, volume**. Minute 0 starts at 18:00 and minute 930 starts at 09:30. The first bar is complete at second 60. In general use the bar only at or after second `60 * (minute + 1)`. A missing minute leaves a gap in the first column. Within-bar price order is unknown.

The file contains 491,828 outright ES rows after removing calendar spreads. January 2 supplies the first volume comparison. Before each session, choose the contract with the highest total traded volume on the previous observed session, excluding contracts expiring on or before the new session. Use the earlier expiry to break ties. The relevant quarterly expiries are third Fridays. Hold that choice the entire session even if the volume ranking changes. Missing minutes cannot trigger a switch. If the chosen contract has no data, record zero rows in `roll.csv` and omit its matrix.

The first selected contract is ESH9 on January 3. ESM9 takes over March 11, ESU9 June 17, ESZ9 September 16 and ESH0 December 16. Prices across a roll may jump with the change of contract. December 31 is omitted because only its opening hour is in the file. The result contains **346,812 minutes in 256 sessions** through December 30, including **230,217 minutes in 170 sessions from May 6**. These prices measure the larger E-mini contract. The source contains no MES trades. A separate [minute bid and ask file](https://raw.githubusercontent.com/siddharthyashkukreja-cloud/MScThesis_ABM/7308657029ef37518160e361d341a306202a8bf4/data/glbx-mdp3-20190101-20191230.bbo-1m.csv.zst) is too coarse for second-level execution.

## 2026 paired prices and volumes

The [source notes](https://github.com/axb0306/cme-futures-ohlc/blob/60abd3fb6369c6ce0b6a4a65b0f2562fc96b1264/README.md) identify TopstepX and UTC. The files labeled “tick” contain unique whole seconds with OHLC and volume, often with different highs and lows in a single row. Interpret the timestamp as the interval start. Contract months and the precise sampling mechanism are unknown. Many UTC dates have exactly 20,000 rows. A missing row could mean no trade or missing coverage.

The raw files have 550,556 ES rows and 521,499 MES rows. During the March 16–20 expiration week, adjacent one-second closes alternate between levels roughly 50 points apart. The largest such moves are 52 ES points and 52.5 MES points, consistent with mixed delivery months. Exclude that whole week by Eastern session date for both symbols. This is a retrospective data-quality decision. It leaves 437,988 ES seconds and 447,036 MES seconds.

`data/m3_second/YYYY-MM-DD.npy` has columns **second end, ES close, ES volume, MES close, MES volume**. Join one-to-one on the exact UTC start. Keep each observed ES second and use NaN for both MES fields on the 57,582 unmatched ES rows. Drop MES-only seconds. Add one second to the session offset to timestamp availability. The bar starting at 18:00:00 has end 1, and 16:59:59 has end 82,800. No observation is introduced at an unobserved ES second.

There are **380,406 paired seconds in 23 partial sessions** dated March 9 through April 16. The last date contains only data from the prior evening. See `coverage.csv` for the bounds and counts. The absolute closing price difference has median 0, 95th percentile 0.25 and 99th percentile 0.50 points. These are differences between trades in two separate markets. They do not measure spreads or the cost of crossing a book.

| Clock check | Common observations | Result |
|---|---:|---|
| ES seconds aggregated into UTC minutes vs. source minutes | 9,872 | 9,841 exact OHLCV matches, 9,865 matching closes |
| MES seconds aggregated into UTC minutes vs. source minutes | 9,248 | 9,214 exact OHLCV matches, 9,238 matching closes |
| ES closing price vs. Thinkorswim ES at the same ending second | 145,469 | Median absolute difference 0.25 points, 95th percentile 0.75, maximum 36.25 |

The minute check includes partly observed minutes. One additional MES minute lacks a comparison bar. The agreement supports the assumed clock. It cannot verify complete coverage or exact feed latency.

## Other tick samples

Two public ES samples offer short, separate checks. Neither enters these arrays. [December 1–8, 2023](https://github.com/Square-Kettle/SweTakeHome/tree/209b9afd2fd246c6885ac0969e569ae2ae8204b5/sample_data/raw) contains 2,196,589 Databento trades with the preceding best bid and offer. [July 1–17, 2026](https://raw.githubusercontent.com/artemiusgreat/Terminal/2d3187eb51724d71bb3f6f5e09f20403da5fbe21/Data/ES.zip) contains 5,522,195 trades with quotes [reconstructed from order events](https://github.com/artemiusgreat/Terminal/blob/2d3187eb51724d71bb3f6f5e09f20403da5fbe21/Gateways/Simulation/Libs/TickFileConverter.cs). Six and eleven observations respectively had nonpositive spreads. A longer [ES tick archive](https://www.kaggle.com/datasets/purveshjain3/es-tick-data) ends on October 13, 2015. None covers the requested 2019–20 interval at one-second resolution.
