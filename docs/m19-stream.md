# V19 · How a one-second observation becomes a level test

The [offline replay](m19-plan.md) uses the default [recorder format](m4-capture.md) with **ES Last and MES bid and ask**. The separate two-book capture for studying ES versus MES quote differences lacks ES transactions. It cannot generate the same swing tests. All V19 checks here use invented records.

[Reader and detector](../quant/m19_stream.py) · [Synthetic checks](../tests/test_m19_stream.py) · [Swing definition](m13-signal.md)

## One boundary, one observation

At 10:00:01 Eastern, process records received from 10:00:00 inclusive through 10:00:01 exclusive. A record received exactly at 10:00:01 belongs to the next observation. Use receipt order for ties. Each input price must be a positive multiple of a quarter point. The stored price is its integer number of ticks.

* The reader validates the [original packet fields](../quant/m4_quotes.py). Each file must respect increasing or equal receipt times and increasing or equal source stamps per instrument. ES and MES must have distinct stable contract IDs and the same unexpired quarterly expiry. A locked or crossed quote, mixed record type, invalid size or malformed timestamp fails validation.
* The broker stamp is in whole UTC seconds. A receipt may precede it by up to one second or follow it by up to three seconds. At the decision boundary use only packets with a source age of zero to two seconds inclusive. The source stamp alone never admits a packet before local receipt.
* Keep the final qualifying ES trade and sum qualifying reported trade sizes within that interval. Keep the final qualifying MES bid, ask and displayed quantities. If a symbol has no qualifying record, its prices stay missing and quantities are zero. This includes quiet seconds when an older displayed price might still have been available. Reported trade quantity and displayed size have different meanings.
* Include available records in the first capture interval, which can be partial. A later receipt establishes that earlier intervals have closed. Omit the unfinished final interval. A gap inside a captured session produces empty observations. No tick or quote is carried forward. This convention cannot distinguish silence from a feed failure.

Translate each UTC interval start with `America/New_York`. Label the interval by its ending second since 18:00 Eastern on the evening preceding the session date. For example, the 10:00:01 observation is 57,601. The replay uses boundaries 1 through 82,799. It omits the maintenance break and weekend sessions. Entirely absent dates cannot be inferred from a file, and a partial recording cannot establish full-session activity.

## Freezing the first contact

Apply the normal futures and equity calendar, quarterly roll exclusion, [local data checks](m5-quality.md) and requirement for 30 minutes 45 seconds of scheduled runway. Use the ES transaction observations alone. A new capture has no independent historical minute comparison. The detector never consults old market files.

The V15 detector groups the ending seconds by integer division by 60. An observation ending exactly at a minute boundary starts a new group. Use the preceding 20 completed groups for the range estimate, dropping the largest and smallest true ranges and applying a half-point minimum to the mean of the other 18. A gap over ten seconds, a price jump over 0.5%, 180 seconds without a change or a scheduled break resets the history. Contact also requires a recent price change. Empty frames preserve elapsed time.

Use the [same contact logic as V15](../quant/m15_timing.py). The range history comes from V12 and the first-return rule from V13. At a candidate swing extreme, freeze the excursion H at four times the larger of the average true range and $3.72 divided by $5 per point. Round up to a quarter point. Freeze the contact radius at half the average true range, also rounded up. A sufficient retreat confirms the extreme. Keep the newest pending level per direction until its first return or replacement.

At a first return, retain the direction toward the pivot, the pivot itself and B equal to H/2 rounded up to a tick. A price already at or past either half-excursion boundary leaves no open test. Otherwise record the watch immediately. The subsequent adverse crossing, recovery, quote and eventual exit cannot create or remove that watch. No daily trade count enters the detector.

## Checks

Run `python -m unittest tests.test_m19_stream` with the research dependencies. The tests compare the detector with V15 on both an invented path and its price reflection, including prefixes cut immediately before and at each contact. Other cases cover receipt ties, missing records, malformed packets, summer and winter clocks, restarts, roll dates and late contacts. These establish timing and parity on artificial paths. They provide no trading performance evidence.
