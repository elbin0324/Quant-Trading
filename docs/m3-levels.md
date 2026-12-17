# Model 3 • Choosing a level before price gets there

The [level map](../quant/m3_levels.py) gives the highest-priority reference first choice of the surrounding ticks. Nearby references stay visible by name and price. **Ten overlapping moving averages get one vote.** The weights below express an initial ranking assumption. They do not estimate the odds of a bounce or the value of a trade.

## A nearby pair

Suppose the preceding 20 complete minutes give a typical range of 2.50 ES points. Each level can claim up to half a point on either side. A cash opening high of 5,010.00 has weight 5. A 60-minute high of 5,010.25 has weight 4. The opening high claims 5,009.50 through 5,010.50 and becomes the primary reference. Both highs describe price extremes, so they contribute one family. A 20-period EMA at 5,009.75 adds a second family. The zone's score becomes 5.5.

A separate reference at 5,010.75 cannot pull the primary up. If it creates a new zone, that zone starts no lower than 5,010.75. A chain of intermediate averages cannot fuse the two. An approach from below reaches the first band at 5,009.50. A trader reviewing it can distinguish entering the band from trading at 5,010.00 or passing through 5,010.50. The [minute sensitivity](m3-minute.md) gives one concrete use of that distinction.

## What was observable

Each call to `Levels.push(m, o, h, l, c, volume)` adds a completed minute. Minute 0 starts at 18:00 Eastern on the preceding calendar day and minute 930 at 09:30. The earliest use of minute m is session second 60 × (m + 1). An interrupted feed or scheduled break starts a new instance. A gap cannot be bridged by inserting flat candles. The map starts after 20 consecutive complete minutes.

True range is the high or previous close, whichever is greater, minus the low or previous close, whichever is smaller. Use the first open in place of a missing previous close. Drop one largest and one smallest true range from the latest 20, average the remaining 18 and apply a floor of 0.50 points. The zone radius is 20% of this scale, rounded to the nearest 0.25 point with a one-tick minimum. Ties round to the even tick. This typical range is a trimmed mean.

| Reference | Available from | Base weight |
|---|---|---:|
| Cash opening high and low | 09:45, using 09:30 through 09:44 | 5 |
| Overnight high and low | 09:30, using 18:01 through 09:29 | 5 |
| Evening opening high and low | 18:16, using 18:01 through 18:15 | 5 |
| Session and cash session highs and lows | Each close from 18:01 and 09:30 respectively. Cash values freeze at 16:00. | 4 |
| Initial balance high and low | 10:30, using the first cash hour | 4 |
| Cash and session VWAP estimates | Each close after the corresponding anchor with continuous volume and positive total contracts | 4 |
| Five-minute swing high and low | After two more completed five-minute candles, valid through 180 minutes after confirmation | 4 |
| Prior clock hour and trailing 60-minute highs and lows | Full aligned hour or 60 consecutive minutes, respectively | 4 |
| Cash and evening opening prices | After completing the 09:30 and 18:01 candles respectively | 3 |
| One-minute swing high and low | After two more completed candles, valid through 45 minutes after confirmation | 3 |
| Trailing 20-minute high and low | At each update after warmup | 3 |
| Round numbers | Four multiples of 25 around the last close. At 5,012 these are 4,975, 5,000, 5,025 and 5,050. | 3 at hundreds, 2.5 at other fifties, 2 at remaining multiples |
| Simple and exponential moving averages | After all required aligned candles close | 2 for at least 200 minutes of history, 1.5 for 50–199, 1 for shorter spans |

Timed anchors require coverage from the first minute of the window. A pre-break screen price can persist into 18:00, so the evening opening, session and overnight anchors begin at 18:01. Rolling histories use every supplied complete candle. High pivots must match or exceed the two previous highs and strictly exceed the next two. Low pivots reverse those inequalities. Only the most recently confirmed pivot of each type and timeframe remains active.

For each average use 9, 20, 21, 50, 100 and 200 closed candles on the 1-, 5-, 15- and 60-minute clocks where the entire history fits. An interrupted partial five-minute candle supplies no five-minute close. Seed each EMA with its corresponding simple average, then weight each new close by 2 / (periods + 1). Keep full precision internally. The map displays the nearest tick. Each VWAP estimate weights the average of high, low and close by contracts in the minute. Missing, negative or nonfinite volume invalidates that anchor. A later cash anchor can still start. The estimate cannot recover individual transaction prices. See [bar timing and volume checks](m3-volume.md).

## How the score is assigned

1. Process references by descending base weight. At equal weights use the fixed source priority in the table from top to bottom, with round numbers preceding the other references of equal weight. Among averages use the longer bar first, then the longer period, then EMA before SMA. Remaining ties use descending source name, then price.
2. If a price sits inside an existing band, record it there. Otherwise it becomes a new primary with the full radius, clipped by any stronger band's occupied ticks. Each band includes both endpoints. `Zone.members` lists all references in priority order. `Zone.explain()` gives the selected primary, its base weight and any extra votes.
3. Count at most one vote each for extremes, opening prices, volume-weighted prices, round numbers, moving averages and other supplied references. Add 0.5 per additional family to the primary's base weight, capped at a 1.5-point bonus. Stronger confluence can raise a zone's score without changing its primary or boundaries.

The caller can supply additional `(name, price, weight)` records known at decision time. Supply them on every applicable map request. [Daily inputs](../quant/m3_daily.py) use the last observed session within five calendar days and, where present, the previous calendar week's highs and lows. The previous session's high, low and close and previous week's extremes have weight 5 and share the extremes vote. At equal weight they follow the cash, overnight and evening opening ranges. Daily EMAs and SMAs use earlier session closes, have weight 2, share the average vote and follow built-in averages at equal weights. Contract identity and roll adjustments remain uncertain in the annual bars. Other supplied references, such as projected call and put concentrations, take priority in ties and share a single family.

## Which of two separate zones gets attention?

The [seconds engine](../quant/m3_engine.py) looks ahead in the direction of the approach. A candidate's near edge must be strictly ahead within three typical ranges, subject to a minimum search distance of three points and a maximum of 15. The engine considers zones scoring at least 2. It stops the search at the first zone scoring 3 or more. Within that stretch, subtract 0.7 times the near-edge distance in typical ranges from each score. Highest adjusted score wins. Equal adjusted scores favor the higher original score, then the closer primary.

Suppose a moving average with score 2 is half a typical range ahead, and a structural boundary with score 4 is one range ahead. Their adjusted scores are 1.65 and 3.3, so the structural boundary wins. If the nearer zone itself scores 3, the search ends there. A distant attractive level cannot justify looking through an intervening structural boundary.

The engine freezes this map and its scale when the approach starts. The history calculation asks how price behaved in **this same price band** during up to 90 earlier completed minutes. A prior visit needs two further completed candles to measure its response. In particular, if the current primary is a moving average, an old reaction at its current price gives evidence about the price area alone. The average could have been elsewhere at that earlier time. The [research notes](m3-research.md) discuss why repeated tests and follow-through are separate questions.

Run `python -m unittest tests.test_m3_levels` for the synthetic checks.
