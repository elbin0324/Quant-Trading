# V18 · Two short ES archives for the one-second detector

**Sixteen dates qualified for the [repetition](m18-repeat.md)** after the calendar and quarterly roll checks. These observations come from different dates and files than the original March–April 2026 pilot. Earlier research examined both archives. Their transaction prices do not show an executable MES quote.

[Protocol](m18-plan.md) · [Coverage by session](../artifacts/model18/ticks.json) · [Private converter](../quant/m18_ticks.py) · [Original source notes](m3-sources.md)

## Which timestamp can the detector observe?

* The [December 2023 DBN v1 file](m6-data.md) contains ES.n.0 trade records with the pre-trade bid and offer. It has a single instrument ID, 314863. Use the provider receipt timestamp in UTC nanoseconds. It can be earlier than a subscriber's receipt.
* The [July 2026 ES.zip](m3-sources.md#other-tick-samples) export has one timestamp per trade and reconstructed bid and offer. Interpret that stamp as an event time in UTC nanoseconds. The file lacks a separate receipt stamp and an explicit contract expiry. This makes the clock less certain than the December sample.

For a boundary t, use the last trade in file order and the total quantity during [t−1, t). Drop a whole second if any trade in it has a locked or crossed bid and offer. The excluded seconds contained 678 December prints and 430 July prints in total. Do not carry a trade into a missing second.

Assign the start of each second to the Eastern session beginning at 18:00 the preceding day. Use `America/New_York` for the change from standard to daylight time. The last possible trade interval ends at second 82,800. Include it when checking annual minute labels and remove it from the replay, in line with V15.

| Observation count | Dec 1–8, 2023 | Jul 1–17, 2026 |
|---|---:|---:|
| Trades | 2,196,589 | 5,522,195 |
| Seconds with one or more prints | 203,291 | 646,909 |
| Contaminated seconds removed | 6 | 11 |
| Session-end seconds excluded from detection | 4 | 7 |
| All observed dates | 6 | 13 |
| Eligible dates | 4 | 12 |
| Seconds for the detector on eligible dates | 148,239 | 623,175 |
| Gaps over ten seconds on eligible dates | 2,961 | 2,694 |
| Matching / paired minute closes on eligible dates | 4,947 / 4,947 | 16,429 / 16,440 |

The established roll window removed December 7 and 8. July 3 fell outside the full trading calendar. Retain partial sessions as recorded. The reported gaps count differences over ten seconds between successive retained marks on the same date. A missing second can mean no trade, a removed record or a missing observation.

The clock check compares the last retained trade in each minute to the [annual ES close](m3-volume.md) for that minute. It uses no shift or substitution. The close agreement supports the chosen alignment, but cannot verify subsecond order, contract selection or independent data provenance. This comparison never selects observations for the detector. Its original live quality screen remains in force.

## Reproduction and use

Keep both source downloads and all converted seconds private. A publicly accessible source does not establish rights to redistribute it. The [source links](m3-sources.md#other-tick-samples) and SHA-256 digests in the coverage file identify the exact inputs. Use the research and archive dependencies. With authorized private copies place the pinned TBBO DBN.zst and ES.zip files together, and restore the annual bars under `data/m3bars/`.

```sh
python -m tools.m18_ticks /path/to/private/archives
python -m unittest tests.test_m18_ticks
```

The command stores ES seconds only under `data/m18_ticks/{tbbo,july}/` and publishes aggregate counts. Each five-column matrix contains session second end, ES last, ES quantity and two empty MES fields for compatibility with the pilot. Neither parser generates signals or estimates a trade return.
