# Building the MNQ minute file

[Branden Morris, *MNQ-1m-Q4-2022--Q4-2025 (TS OHLCV SYM)*, Kaggle version 1](https://www.kaggle.com/datasets/brandenmorris/mnq-1m-q4-2022-q4-2025-ts-ohlcv-sym)
was published on November 23, 2025 under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
The listing gives no upstream vendor, quality guarantee, or independent verification
of exchange rights. Check applicable data permissions before sharing market data.
Keep the source and extracted bars private. The conversions below change timestamps,
filter rows and select contracts. They leave prices and volume unchanged.

## Reproduction

Download version 1 from the source link and unpack the archive under `data/`.
Use the full `mnq-1m/mnq-ohlcv-1m.csv` member with concurrent contracts. The
quarterly splits omit competing contracts needed to reproduce the volume ranking.
Run from the project root with Python 3.11 or later.

```sh
python -m quant.outrights data/mnq-1m/mnq-ohlcv-1m.csv data/active.csv
python -m unittest tests.test_outrights
```

The command writes `data/active.csv` for `quant.bars.read_days` and
`data/active.contracts.csv` for review. It replaces existing outputs on success.
Each audit row gives the Eastern date, chosen raw symbol, number of selected bars,
previous observed date and that symbol's total volume in the previous window.

| File | SHA-256 |
| --- | --- |
| Full source CSV | `a5ee1bc599f1a988f058102711256b662a06fcb8c8935eb32b796a993a55941a` |
| `active.csv` | `e834ef3d1cc27b4de4fb670ec505a1dccd8bc193d233009bcd0986b54047196c` |
| `active.contracts.csv` | `aef010d0b4eadf2e175e2a36dbef6013c3a72fc62d98c1c55efcd6dcd129fe15` |

## Selection and checks

1. Read the 1,727,376 rows of the full file in timestamp order. Expect record type
   33, publisher 1, positive instrument IDs and UTC timestamps ending in `Z`.
   Interpret each timestamp as the **start** of its minute. This assumption fits
   the 18:00 Eastern Sunday reopen and the 09:30 volume spike. The listing does
   not specify the bar convention.
2. Exclude calendar spreads. Keep quarterly MNQ outright symbols such as `MNQH5`.
   Reject duplicate outright minutes. Convert UTC to `America/New_York`, accounting
   for daylight saving. Use the fixed weekday window from 09:30 through 15:59
   Eastern. Check OHLC consistency, positive quarter-point prices and positive
   integer volume for all candidates in that window.
3. Sum each symbol's volume within each observed window, including short days.
   Use the previous observed window's highest-volume symbol throughout the next
   observed date. Break ties alphabetically. Skip the first date for trading.
   Today's volume affects only the following choice. Gaps in a chosen contract
   stay empty, even if another contract trades then.
4. Keep raw contract prices through rolls. A roll can change the price level.
   The simulator starts and ends each day flat and resets its signals daily.
   Avoid calculating returns across these boundaries.

## Coverage

The source runs from November 16, 2022 at 00:00 UTC through November 12, 2025 at
23:59 UTC. November 16 supplies the first volume ranking. The selected file spans
**November 17, 2022 through November 12, 2025** Eastern, five days short of the
third anniversary. It contains 295,365 bars across 770 observed weekdays and
13 distinct outright contracts.

The day reader accepts 742 complete days of 390 consecutive minutes each.
It excludes 21 dates with 210 bars, seven with 225 bars and 10 absent weekdays.
A count alone cannot distinguish holidays from feed gaps. Comparing the daily
audit against a trading calendar can clarify these omissions. The file contains
trade bars only. It cannot establish bid/ask spreads, queue position or the order
of prices within a minute.
