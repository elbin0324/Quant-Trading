# V15 · A prospective comparison of two price maps

**Can a separately published exposure map improve the return of one MES over a price-only map?** This offline experiment compares two independent simulated accounts. Their schedules, activation rules, funding and execution are identical. Only the three supplied ES levels change. No historical exposure map or synchronized live feed came with this test. The artificial example checks the mechanics and supplies no evidence of a trading advantage.

The [registration code](../quant/m15_map.py) accepts multiple nonoverlapping windows per session. Each window contains one paired watch. There is no daily quota. One watch per map makes the comparison interpretable. It does not establish the activity a production system could support.

## What to freeze

Choose the schedule, decision criteria, price-only construction rule and exposure methodology before collecting outcomes. Use the same dated futures contracts for both arms. For a price reference one could use the preceding full cash session's low, close and high when strictly ordered. Document how each independent source selected its center and adjacent nodes, the exposure sign convention, strike, expiry and conversion to ES points. Document any omissions, including dates when a map is unavailable, outside this paired test. A named source alone cannot verify those choices.

Run the artificial example from the project root with Python 3.11 or later. The comparison uses the standard library and an Eastern time zone database.

```sh
python -m tools.m15_map --fixture
python -m unittest tests.test_m15_map tests.test_m15_map_signal tests.test_m15_map_account
```

The [fixture](../tools/m15_map.py) has a rejection at second 55,831. The short enters six seconds later at the MES bid and exits at the ask on the final second. The second map stays idle. Tests check both sides, declines, repeated windows, missing prices, mismatched symbols, stale clocks, future information and modifications to the registered plan.

## How to register and replay

```sh
python -m tools.m15_map --freeze plan.json receipt.json
python -m tools.m15_map --run receipt.json observations.json > comparison.json
```

Use a JSON array of windows in chronological order. The example below illustrates the schema with artificial dates and sources. For an actual registration, both maps must already be public and received, and all windows must be in the future. Use UTC times ending in Z. Preserve original notices and receipts. A correction requires a new registration and cannot change an earlier decision.

```json
[
  {
    "date": "2025-02-03", "start_s": 55800, "end_s": 55889,
    "es_contract": "ESH2025", "mes_contract": "MESH2025",
    "price": {
      "source": "fixture-price", "levels": [4980,5000,5020],
      "published": "2025-02-03T14:20:00Z", "received": "2025-02-03T14:20:01Z"
    },
    "exposure": {
      "source": "fixture-exposure", "levels": [4960,4980,5000],
      "published": "2025-02-03T14:20:00Z", "received": "2025-02-03T14:20:01Z"
    }
  }
]
```

* Supply ascending quarter-point ES levels. Specify lower neighbor, center and upper neighbor. Use H, M, U or Z and a four-digit year on both contracts. Keep the same contract pair within a date. The code rejects a past contract month. Check expiry, exchange holidays and early closes against the actual exchange calendar. The code checks the nominal weekday futures session.
* Times count whole Eastern session seconds from 18:00 on the preceding day. An inclusive window may start at second 0 and must end before second 82,800 (17:00 Eastern). This includes Sunday evening for Monday. The daily maintenance hour is excluded. Treat overnight exposure as a separate hypothesis and predeclare how long a map remains valid. The runner does not establish that a cash-session option signal is still informative overnight. A fresh window must begin strictly after the previous one ends.
* Registration records the UTC clock and a SHA-256 checksum. It refuses to overwrite the receipt. The checksum detects changes relative to that receipt. It cannot authenticate a source, prove publication time or prevent someone from rewriting both files. Preserve an independently timestamped copy and the exact software version. A run starts a fresh pair of accounts. For maps that arrive later, register each new set before its window starts. The first input to `--run` can be a single receipt or a chronological JSON array of these independently registered receipts. Combine their observation lists in the same order to retain one continuous balance per account. Keep every registered window in that comparison.

For observation input, supply one object per registered window, in order. Repeat its date, start, end and two contract fields exactly. Replace the two maps with a `quotes` array. A single artificial row looks like this.

```json
{"s":55800, "es_s":55800, "mes_s":55800,
 "es_received_s":55800, "mes_received_s":55800,
 "es":4997, "bid":4996.75, "ask":4997}
```

Use the final observed ES trade and MES best bid and ask available by the end of each second. Both exchange timestamps and both local receipt times must fall in that same session second. Supply positive quarter prices in increasing time order. A quiet second without a trade or a fresh quote is missing. Omit its row and keep a completely missing window as an empty array. Never carry a stale price forward. Mismatched clocks, crossed quotes, duplicate seconds and out-of-window observations fail validation. The check cannot reconstruct ordering within a second. This strict synchronization can make a sparse feed unusable.

## When does a map trigger?

The [detector](../quant/m15_map_signal.py) watches one center between two targets. Freeze a one-point band on each side. The first ES mark strictly outside that band establishes the approach. Approaching from below, start watching on the first return to the lower edge, including a jump across it. Mirror the rules for an approach from above.

* A move to two points below center first signals a **short rejection**.
* A move to two points above center first accepts a break. Require a fresh pullback to one point above center or lower, then a return to two points above for a **long hold**. Touching one point below center on that pullback or before the hold invalidates the setup.

From first contact through the decision, reaching either adjacent target ends the watch without entry, even on the decision mark. Aim at the adjacent target in the selected direction. Stop at the opposite band edge. Require all 30 preceding seconds and more room from the current ES price to target than their ES high minus low plus the current MES spread and $1.22 divided by $5 per point. That range measures recent movement without judging its direction. A decline ends the opportunity for this map.

## What counts as a result?

The [account](../quant/m15_map_account.py) starts with $30,000, keeps $20,000 in reserve, and holds one MES at most. It budgets up to $120 and the remaining $300 daily loss allowance adjusted for realized results. Planned risk includes the distance to the adverse ES barrier, current MES spread, $1.22 commission and any stress ticks. The budget cannot bound slippage during a delay.

Buy at the MES ask and sell at the bid. Both legs wait six seconds. Stress retains the same activation, waits twelve seconds and pays one extra adverse tick on each leg. A fill pays the spread through the observed quotes and incurs $1.22 per round trip. Require more than two delays before window end. The first observed ES target or stop sends the exit after entry is available. A crossing in transit still requires a paid entry and subsequent flattening. The exit occurs one delay after the later of the entry and the trigger. The historical [timing study](m15-timing.md) instead priced that exit one delay after the trigger and used a flat $3.72 ordinary round trip on ES marks. Otherwise submit the scheduled exit one delay before the final second and fill on that second.

A gap before a decision leaves an incomplete window and halts that account for the session. Missing a price after commitment leaves an unresolved order and blocks later windows. A completed trade or final decline stands if the feed subsequently stops. An inactive or declined watch with a known result contributes zero.

Read `normal.daily` and `stress.daily` for paired daily net dollars. Each delta is exposure minus price. Daily trade counts and `changed_entries` identify windows where only one arm traded or their entry time or side differed. Windows on the same date share capital and the daily budget. If any date lacks either result, the overall delta is unavailable. The matched subtotal `known_delta` omits incomplete dates. Check `decisions` and each account's `windows` for dormancy, missed prices and budget declines.

A positive difference can still mean both arms lose. Require positive absolute net under stress and credible incremental performance on unseen dates before advancing the hypothesis. Report uncertainty by whole dates or longer blocks, including quiet dates. The runner produces the underlying paired ledger. It has no broker, feed, automated source attribution or profitability certification.
