# Model 13 · Did the longer hold cover trading costs?

**No.** On the 2,670 ordinary entries, holding for up to two hours improved net results by $3,060 over a ten-minute exit. The longer hold earned 0.361 ES points per trade before costs. One simulated MES needed 0.744 points to pay the $3.72 round trip. The account lost $5,113.65.

## Comparing exits on the same entries

The [comparison](../artifacts/model13/exits.json) keeps every actual entry, side and fill price within each scenario. It changes only the exit. The stressed account independently selected 1,968 completed trades before exhausting its risk budget. Both accounts canceled three entries and resolved every open position.

| Exit rule | Ordinary net | Change from primary | 95% interval for change per scheduled day | Stressed net |
| --- | ---: | ---: | ---: | ---: |
| Primary stop and two-hour deadline | −$5,113.65 | — | — | −$9,992.21 |
| Same stop, ten-minute deadline | −$8,173.65 | −$3,060.00 | −$6.09 to +$1.88 | −$10,682.21 |
| Take profit at one stop distance | −$5,971.15 | −$857.50 | −$3.27 to +$2.31 | −$10,060.96 |
| Trail after gaining one stop distance | −$6,106.15 | −$992.50 | −$2.77 to +$1.49 | −$10,219.71 |
| Two-hour deadline without a stop | −$4,671.15 | +$442.50 | −$3.85 to +$4.54 | −$8,643.46 |

The ten-minute exit improved 1,400 outcomes and worsened 1,148. The smaller group gave up more money than the larger group saved. All intervals include zero under both execution settings. Each interval uses 5,000 paired resamples of whole calendar months with seed 4017. The daily mean includes all 1,482 scheduled dates, including idle ones. Repeated study of these years adds uncertainty beyond those intervals.

The alternatives are diagnostics. An earlier exit might free capacity, and changed losses might block later orders. Removing the stop would leave **141 positions** open past the next ordinary decision that the account actually took. Of 977 ordinary stops, 157 would have finished profitable without protection. Removing protection changed the net by +$442.50 overall but by −$1,201.25 in 2025–26.

## What did slower execution cost?

All 2,670 ordinary trades had a completed path under the slower assumptions. Holding those decisions fixed, doubling delays cost **$45.00** in aggregate. Entry price changes added $288.75. Exit price changes cost $333.75, including changes to the stop price caused by a different entry. Twenty-three time exits became stops, and 23 stops became time exits.

The higher round trip added **$6,675.00** of expense. With both changes the original decisions would have lost $11,833.65. The actual stressed account lost $9,992.21 because it took different orders and ran out of planned risk capacity in 2025. The following calculation uses the public files and deliberately ignores changes in capacity.

```python
import numpy as np
import pandas as pd
from quant.m12_account import ID

orders = pd.read_csv("artifacts/model13/ledger.csv.gz")
orders = orders.query("policy == 'model' and scenario == 'normal' and reason != 'cancel'")
offers = pd.read_csv("artifacts/model13/offers.csv.gz")
a = orders.merge(offers, on=ID, how="left", validate="1:1")
slow_exit = np.where(a.side == 1, a.z_long_exit, a.z_short_exit)
assert len(a) == 2670 and np.isfinite([a.entry, a.exit, a.z_entry, slow_exit]).all()
entry_change = (5 * a.side * (a.entry - a.z_entry)).sum()
exit_change = (5 * a.side * (slow_exit - a.exit)).sum()
print(entry_change, exit_change, -2.50 * len(a))
```

## How the replay works

The [execution engine](../quant/m13_execution.py) starts its clock at the qualifying reaction. It requires 30 minutes 45 seconds before the next trading segment ends. At that moment, multiply the current typical minute range by eight, bound the result to 8–20 points and round up to a quarter point. That distance is one unit of initial risk. Place the stop relative to the eventual entry price. Only the distance is known in advance.

- Enter on the first ES observation at least six seconds after the decision. The scheduled exit is due 120 minutes after the decision or 30 seconds before segment end, whichever comes first. The earlier [session break](m5-exits.md) applies through June 25, 2021. The ordinary median hold was 119 minutes 54 seconds. Segment boundaries shortened 144 deadlines.
- A stop or target touch strictly before the deadline sends a market order. The trailing variant starts at the initial stop. After a gain of one risk unit, its stop follows one unit behind the best observed price. The first triggered order stays in force. Fill at the first mark at least three seconds later, unless the scheduled exit is due earlier. A tie goes to the triggered order. Stress doubles the delays and charges $6.22.
- An interval over ten seconds, a change over 0.5% of the preceding mark or a 180-second freeze interrupts execution. Cancel a pending entry with zero cost. Close an open trade on the first usable return within the same segment, waiting for a changed price after a freeze. If none arrives, leave its value missing. A gap exit or unresolved trade locks the session. The comparison counts missing alternatives separately and uses only completed pairs.

**Stops can slip.** On January 10, 2025, an ordinary long entered at 5,946.50 with a 13-point stop. It exited at 5,911.50, losing $178.72 against $68.72 planned. Under stress the trade lost $251.22. Across all ordinary trades 495 losses exceeded their individual plans by $2,920 in aggregate. The source contains sampled ES marks. Actual MES execution prices and liquidity remain unknown.

## Reproduce

Run `python -m tools.m13_exits` with the [published offers](../artifacts/model13/offers.csv.gz), [ledger](../artifacts/model13/ledger.csv.gz) and calendar in `summary.json`. Run `python -m unittest tests.test_m13_execution tests.test_m13_exits` for controlled checks, including 100 irregular paths. With private tapes and the rebuilt yearly and one-second panels, run `python -m tools.m13_path_check` for an independent observation-by-observation replay.

The [independent replay](../tools/m13_path_check.py) matched all 111 execution fields on every historical decision. It checked 5,634 decisions from 2020, 40,618 from the evaluation years and 109 from the separate one-second sample. This verifies how the simulation used the observed prices. It cannot establish actual MES fills.
