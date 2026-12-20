# V23 · Where did the movement occur?

The [V23 plan](m23-plan.md) observes an outward sweep, waits one minute, chooses a side and then submits an order. The [audit](../quant/m23_latency.py) reads the [relative-price traces](../artifacts/model23/traces.json.gz) and walks each uninterrupted prescribed trade one observation at a time. It checks the first eligible delayed entry, first actionable +1R, ratcheting floor, barrier and actual delayed sale against both the path table and the funded primary ledger. The detailed [results](../artifacts/model23/latency.json) separate all proposals from the funded one-MES positions. A trigger is the first observed mark that calls for a sale. All prices are ES proxies.

## Before entry

Positive ticks mean movement in the eventual trade direction. Of 2,804 proposals, the 2,184 continuation setups had a median five ticks of movement in the prescribed direction between sweep and decision. The 620 failed-break setups had a median 13 ticks. For a failed break the rule requires a traverse of at least two bands to classify it. The side is known only at the end of the interval, so these movements cannot count as gains.

From decision to the six-second book's actual entry, the signed move totaled −138 ticks over 2,611 funded positions, with a median of zero. Entry lag ranged from six to nine seconds. Gross results start only at the observed fill. The ordinary one-unit ledger earned −$225 before $9,712.92 in round-trip charges, leaving −$9,937.92.

## After entry

For a continuous barrier exit, gross ticks equal the planned threshold relative to entry plus the first observed deviation from that threshold plus the movement while the sale is pending. The table shows totals in signed ticks on the ordinary funded book. One tick corresponds to $1.25 per contract.

| Exit instruction | Positions | Threshold | Observation deviation | Pending sale | Realized gross |
| --- | ---: | ---: | ---: | ---: | ---: |
| Initial stop | 1,239 | −22,782 | −1,616 | +165 | −24,233 |
| Raised trailing stop | 1,070 | +16,333 | −1,297 | +150 | +15,186 |
| Extended target | 124 | +6,303 | +205 | −29 | +6,479 |

Another 176 positions exited on time and two settled after an interruption. Of the initial stops, 641 lost more than one planned R. Of the trailing exits, 86 earned zero or less after costs. A favorable average movement in transit can coexist with individual adverse fills. The data cannot separate actual execution slippage from sampling and underlying market movement.

## Comparing delays

The two books funded 1,775 of the same proposals. The ordinary book alone funded 836, while the stress book alone funded five. Among shared IDs, 603 changed their first actionable +1R time or whether they reached it, and 164 changed exit reason. Two shared pairs include an interruption. For those same 1,775 positions the 12-second book lost an additional $4,678.75, comprising $83.75 from different entry references, $157.50 from different exit references and $4,437.50 from greater charges. Exit differences include changed instructions as well as changed fill times. The separately funded whole books can diverge due to overlapping trades and capital limits.

The [synthetic tests](../tests/test_m23_latency.py) cover both sides, both response classifications, late triggers, delayed sales, price gaps, unknown cash and altered source marks. Each `_series` summary counts its known values. The totals for empty signed-movement series are null. The paired analysis reports common and priced counts separately.
