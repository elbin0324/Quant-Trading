# Reading a SPY price level

The map is reconstructed from completed bars. The first minute starts at 09:30 New York time and has index zero. A decision on bar 44 can use the price at 10:15. A standard two-step arrival enters on bar 46 at 10:16.

```python
from quant.m28 import structure

levels = {k: data[k] for k in structure.LEVELS if k in data}
z = structure.build(data["dates"], data["bars"], data["valid"], levels=levels)
history = structure.episodes(data, z, orders[["day", "t"]], limit=4)
event_log = structure.trace(
    data["dates"][:3], data["bars"][:3], data["valid"][:3],
    levels={k: x[:3] for k, x in levels.items()}
)
```

Dates are ascending YYYYMMDD session dates. Bars have shape (days, 390, 5) in open, high, low, close and volume order. A false minute flag stops the map for that day. The optional price vectors sma20, sma50, sma200, premarket_high and premarket_low must be known before the open. Use NaN for absent inputs. Include a preceding regular session in a replay. The map requires NumPy and a C++17 compiler with shared library support. The temporary library is local to one process.

## How a zone is established

* At the open, candidate centers are the preceding complete regular session's extremes and close, three prior daily moving averages and any available premarket extremes. The full-session references expire after five calendar days. The archive's daily averages can include shorter sessions.
* At 09:45, the first fifteen completed minutes contribute their extremes. A swing based on closing prices joins the map only when price retreats by 2.5 times the minute range scale saved at the extreme.
* Scale starts from the preceding full session's mean true range with each minute capped at 0.5% of its closing price. The running update uses 10% of each new true range clipped at four times the previous scale and has a three-cent floor. A high or low more than 1% beyond the body is replaced by its corresponding body edge for the map only. Execution retains the market record.
* Each published center gets a fixed half-width of 0.35 times its saved range scale, with a one-cent minimum. A close separated by 1.5 times the saved scale establishes which side is approaching. A new candidate overlapping an older band joins the closest existing center. The earliest wins an exact tie. Its center and width stay fixed. The merger does not count as a price test.
* A level can receive votes from prior extremes, prior close, opening extremes, swings, moving averages and premarket extremes. A fully formed intraday 20-, 50- or 200-minute simple average through the preceding minute can add a current vote. All moving averages share one vote.

## Visits and retests

Once armed, the next bar touching the band starts a visit. Consecutive bars inside the separation threshold belong to the same visit. Closing back on the approach side at separation resolves a rejection. Closing through the opposite separation threshold resolves a break. On the next approach from the new side, a bounce is a held retest and a return through the level is a failed retest. An opening jump through the whole band without an observed approach resets the active role and defense history. Earlier visits remain in the audit log.

The visit score combines speed (30%), closing location (25%), directional body (20%), relative volume (15%) and clearance (10%). Speed is the reciprocal square root of elapsed minutes. Shape and body use the full visit range. Relative volume averages each minute's ratio to its preceding 20-minute baseline, with up to 20 minutes when the day is young. Each ratio is capped at four. A completed visit's evidence combines 70% departure quality with 30% later favorable expansion, saturating between one and three frozen separations. Expansion uses closes through the requested setup, and stops before the next arrival or gap. An ongoing visit has no departure or completed evidence.

## Which center the report shows

The focal center maximizes proximity plus response recency, multiplied by one plus 12% for every additional family. Proximity decays exponentially over two current minute ranges. Recency decays over six minutes after departure and stays at one during a visit. An earlier publication wins an exact tie. This permits a recently crossed level to remain visible.

Support and resistance are separately the nearest centers whose whole bands are below and above spot. A zero price means no mapped center there. Room is upward distance minus downward distance, with each capped at six current minute ranges. Defense compares the strongest nearby weight on either side. A weight combines proximity, family count and the evidence from a recorded defense. These terms are inputs to an annual model. Their realized effects depend on fitted coefficients, trade direction and the other signals.

## Audit fields

`episodes` returns one history per requested day and time, in input order. A publication minute of −1 means pre-open. Each previous visit reports its own open, high, low, close, volume, duration, relative activity, penetration and peak through the indicated cutoff. Approach side +1 means from above and −1 from below. Outcome +1 means an upward departure, −1 downward, and zero pending. Penetration and peak are multiples of the frozen separation. The current visit is separate from the earlier list. A missing center returns null.

`tests` counts prior completed visits at the start of the latest response. Idle and freshly reset centers display zero. Read `gaps` and `previous_count` for a complete history. `source` names the original center and `members` lists subsequent mergers. Status values 0 through 5 mean idle, pending, rejection, break, hold and failed retest. Output arrays use float32. Invalid minutes and the rest of a session after a data gap are zero.

`structure.explain(panel, annual, orders, zones)` reconstructs the selected annual forecast in USD per share. The total is the sum of baseline, flow, price, context, geometry, response, memory and joint terms. The zone subtotal already includes geometry, response, memory and joint. Defense and room are already included in geometry. For a peer-adjusted model pass orders without their final forecast column, then add the chosen side's peer adjustment separately. Subtracting an additive term from one score is a local accounting exercise. Re-estimating a model without a feature can move every coefficient.

## Separate failed-break challenger

`auction.record(data, panel)` fixes a thirty-minute range from minute open-close midpoints weighted by minute volume. The lower and upper boundaries each leave a 20% tail. Five later bars measure participation beyond an edge, followed by five measuring return inside. Each counted bar must have both midpoint and close on the required side. Ties count as inside. This is a proxy for participation, with no claim about individual trade prices.

A failed attempt requires the final close inside. The score magnitude equals the smaller of all four time and volume fractions multiplied by the inward distance divided by 40% of the initial stop distance, capped at one for this distance term. A score of 0.60 can come from 60% participation and 0.40 risk units of clearance, or from full participation and 0.24 risk units. Its direction opposes the attempted break. `combined.failure_orders` also requires planned charges no greater than a tenth of the stop distance. The combined replay gives the model priority on a tied clock and vetoes a failure entry facing a contrary current model vote. Both use the same protective stop logic, delayed reversal votes and intraday cutoff.
