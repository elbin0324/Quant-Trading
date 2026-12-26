# Model 5 ES snapshot timing check

On one evening, the [Thinkorswim ES snapshots](m2-tape.md) most closely matched **the ES market two seconds before capture**. Among 1,370 snapshots with fresh quotes and trades at all seven offsets, 854 matched the earlier trade price exactly (62.3%). At capture, 649 matched (47.4%). This suggests stale observations can matter even on a regular capture schedule. The check leaves signal times and all input files unchanged.

## What was compared

The [pinned order book sample](https://raw.githubusercontent.com/chauhraj/Backtester/b1d8cef9e8eeb46b284decc34acc83e29b6ecca0/test/test_data/ES-glbx-20251105.mbp-10-sample.csv.zst) covers November 5, 2025 from 00:00 to 01:12:34 UTC. This is November 4 from 19:00 to 20:12:34 Eastern, in the November 5 session that opens at 18:00 the previous day. The tool uses the ESZ5 outright, instrument 294973. The snapshot archive lacks contract identifiers. An exact contract match across sources cannot be verified.

The sample follows the Databento [MBP-10 format](https://databento.com/docs/schemas-and-data-formats/mbp-10) and [record flags](https://databento.com/docs/standards-and-conventions/common-fields-enums-types). Prices are integer billionths of a point. Each ES tick equals 250,000,000 of these units. Exclude the initial replay record (flag 32) and retain 262,514 completed book events (flag 128) and 13,355 trades (action T). Use the top bid and ask with positive size. Check quarter-point prices, positive spreads and nondecreasing receive timestamps.

For each of 1,448 captures in the overlap, compare its price with the book and trade at capture time plus the stated offset. For each stream separately, take the last record in file order with `ts_recv` strictly before that comparison and less than four seconds old. Discard comparisons outside the observed book interval. A negative offset checks the earlier market. A positive offset uses later information solely for this diagnostic. The clock is the data provider's receipt time, which can differ from exchange event time and the user's receipt time.

| Offset in seconds | At or inside bid and ask / fresh books | Equal to last trade / fresh trades | Inside on common 1,370 | Equal on common 1,370 |
| ---: | ---: | ---: | ---: | ---: |
| −3 | 1,190 / 1,447 | 839 / 1,436 | 1,125 | 784 |
| −2 | 1,208 / 1,447 | 898 / 1,427 | 1,145 | 854 |
| −1 | 1,146 / 1,447 | 854 / 1,426 | 1,086 | 813 |
| 0 | 1,024 / 1,448 | 689 / 1,434 | 967 | 649 |
| +1 | 890 / 1,448 | 516 / 1,428 | 834 | 490 |
| +2 | 794 / 1,448 | 451 / 1,427 | 744 | 425 |
| +3 | 720 / 1,447 | 386 / 1,434 | 677 | 366 |

At capture, 1,207 book observations had a one-tick spread and 241 had a two-tick spread. These are ES spreads sampled at the snapshot clocks. They cannot establish MES liquidity or fills. Prices repeat, captures are correlated and the clocks lack verified synchronization. One 72-minute evening sample cannot distinguish a fixed clock difference from varying feed delays, establish a general latency estimate or justify moving decisions earlier. See [the MES data review](m4-data.md) and [prospective recorder](m4-capture.md).

For historical sessions, [CME's June 21, 2021 notice](https://www.cmegroup.com/notices/electronic-trading/2021/06/20210621.html) documents removal of the 15:15–15:30 Central equity futures pause (16:15–16:30 Eastern) effective trade date June 28, 2021. The evening window here does not cross that pause.

## Reproduce the counts

Use Python 3.11 or later from the project root. The [audit](../tools/m5_book.py) needs NumPy, pandas and zstandard. The command below installs their project versions. Rebuild the [snapshot tape](m2-tape.md) and keep the order book file in a private directory if licensed to use it. The public repository copy does not establish redistribution rights or independent exchange provenance. The tool reads only local files and prints aggregate JSON.

```sh
python -m pip install -e '.[research,archive]'
python -m tools.m5_book /path/to/ES-glbx-20251105.mbp-10-sample.csv.zst
python -m unittest tests.test_m5_book
```

Use `--tape PATH` for an alternate location of the same session file. Both hashes are checked before parsing.

| Input | SHA-256 |
| --- | --- |
| `ES-glbx-20251105.mbp-10-sample.csv.zst` | `ae1263ad15ab64a50b40a318c7f75685fe7ff3fb2660fac245b1d3627a39c877` |
| `data/m2/2025-11-05.npy` | `573cd9a1bbe58fda5fb3733b715c953df971cab0d1dccd5a0d9d6a7dfff100ea` |
