# Model 8 · What changed at one-second resolution?

The [reaction policy](m8-plan.md) closed 12 simulated trades on 11 dates and earned **$379.11 net at ES prices**. Two dates contributed $342.56. The worst loss lacked an MES transaction at both the entry and exit seconds, so the full MES result remains unknown. These partial dates overlap the main archive.

| Trades | Count | Net at ES marks | Net at exact MES marks |
| --- | ---: | ---: | ---: |
| Both MES legs present | 11 | +$566.58 | +$545.33 |
| Both MES legs missing | 1 | −$187.47 | Unknown |
| All trades | 12 | +$379.11 | Incomplete |

The [replay](../tools/m8_seconds.py) used one MES at $5 per point and $3.72 per completed round trip in a fresh $30,000 account. ES transaction closes determined every decision, including barrier triggers, entry and exit. Only afterward did the replay substitute MES transaction closes at the **same two seconds**. Five matched results were identical. The other six changed total net by −$21.25. A transaction close cannot establish an executable price, and an MES barrier could have triggered at another time.

## Large moves during the exit delay

* **March 26.** A long break earned $228.78 on ES marks. ES rose another 23 points in the three seconds between the target breach and the simulated exit. The MES entry matched ES, but its exit was 4.50 points lower. That trade alone accounted for a $22.50 difference. April 7 contributed another $113.78 at ES marks. Removing the two best session dates while holding all other trades fixed leaves +$36.55.
* **April 8 session.** A short sweep on the preceding evening had $99.97 of planned risk. ES moved 22.50 points against it in three seconds, then another 14.25 before the next eligible exit seven seconds later. The $187.47 net loss exceeded the $120 planned limit. This is [the same episode seen in Model 7](m7-seconds.md). Neither leg has an MES match. Excluding it would overstate the ES result.

## Which clocks entered?

The [paired source](m3-sources.md) is a partial sample with unidentified contract months and no bid or ask quotes. The converter discards March 16–20 because adjacent prices appeared to mix deliveries. The March 9 to April 16, 2026 span contains 28 scheduled full dates. The study had 425,244 observed ES seconds across parts of 22 dates. Excluding two further roll dates left 385,246 ES seconds, with 335,521 exact MES matches.

The [independent price detector](m8-panel.md) yielded 242 reactions on 18 dates from 166 contacts with at least one eligible trigger. None had [SPY map coverage](m8-options.md). Of 43 signals clearing the forecast screen, the account took four sweeps, four rejections, three breaks and one retest. Six reached targets, three hit stops, two timed out and one exited on a gap. No order was cancelled or unresolved. Seventeen scheduled dates had zero trades, ten had one and one had two. One trade came before 09:30 Eastern, none between 09:30 and 12:30 and eleven later. The uneven availability prevents a full-session frequency estimate.

## Reproduce privately

Use the original private paired arrays, [Model 8 panels](m8-panel.md), [option cache](m8-options.md), regular forecasts, 2026 fit and frozen development evidence. Run with the project's research and archive dependencies after the main study.

```sh
python -m tools.m8_seconds
```

The script checks the development fingerprints and published primary policy. It regenerates the 4,722 October–December 2025 forecasts and 5,224 regular 2026 forecasts before the last date with one-second signals. It compares these and the rolling limits with the saved tables. The annual fit ends September 30, 2025. For each of 29 combinations of date and window, the screen used the 25th percentile of the previous 63 regular dates' maximum projected net in that window, floored at zero. Today's regular forecasts and all one-second signals are excluded from that threshold history.
