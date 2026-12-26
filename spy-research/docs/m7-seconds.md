# Model 7 · One-second ES signals and matched MES prices

The [frozen linear model](m7-selection.json) closed 12 simulated trades on 11 partial dates in March and April 2026. At ES prices the account **lost $3.39 after costs**. One position accounted for a $187.47 loss and had no MES transaction close at either execution second. Dropping that position would change the sign of the result.

| Positions | Trades | Net at ES marks | Net at MES marks |
| --- | ---: | ---: | ---: |
| All | 12 | −$3.39 | Incomplete |
| Both MES marks available | 11 | +$184.08 | +$184.08 |
| Both MES marks missing | 1 | −$187.47 | Unknown |

Both columns use one MES at $5 per point and $3.72 round trip. The matching totals conceal differences. Five individual results were identical and six differed by $1.25 each, with the differences canceling in aggregate. The [comparison](../tools/m7_seconds.py) makes every trading decision on ES first, then substitutes MES transaction closes at exactly the same entry and exit seconds. No nearby or interpolated price fills a missing leg. An MES stop might have triggered on another clock.

## How a $99.97 planned loss became $187.47

The short sweep in the April 8 futures session entered at 18:33:06 Eastern on April 7. Its stop was 19.25 points above entry. Including costs, the planned risk was $99.97. The [exit rule](m7-exits.md) could only act on observed marks.

| Eastern time | What happened | ES move against the short |
| --- | --- | ---: |
| 18:33:06 | Simulated entry | 0.00 points |
| 18:33:09 | First observed stop breach | 22.50 points |
| 18:33:12 | Earliest permitted exit | No mark |
| 18:33:16 | First available exit mark | 36.75 points |

The price moved another 14.25 points against the position from breach to exit. The last five seconds between observations stayed within the ten-second interruption tolerance. The simulator recorded a stop. This was the only realized loss above the $120 **planned** risk cap. Two other trades exited on data gaps. The missing MES legs prevent checking the largest loss on the smaller contract.

## What the sample can establish

* The [paired source](m3-sources.md) contains partial transaction bars with unknown contract months and missing observations. The converter excludes March 16–20 because the prices appeared to mix expiries. From March 9 through April 16 there were 28 scheduled full sessions. The file covered parts of 22 of them with 425,244 ES seconds. Excluding two more roll dates left 385,246 ES seconds, 335,521 with exact MES matches.
* The one-second stream yielded 223 eligible level contacts across 19 dates. Multiple reactions can arise at one contact. Of 688 triggers across the older six plans, 242 on 18 dates met [Model 7's four-plan and clock rules](m7-plan.md). Of those, 35 cleared the forecast threshold. The account accepted 12, comprising five rejections, four sweeps and three breaks. There were no cancellations or unresolved positions.
* Seventeen scheduled dates had zero trades, ten had one, one had two and none had three. Only one trade occurred before the cash open, two from 09:30 to 12:30 and nine afterward. This mix reflects incomplete coverage. The dates overlap the main study and cannot establish full-session frequency or expected MES execution.

## Reproduce privately

Keep the original Model 6 seconds panel, paired arrays, market context, frozen development files and 2026 Model 7 fit and predictions. Use the project's research and archive dependencies. The first command builds the private seconds offers and panel. The second prints aggregate JSON.

```sh
python -m tools.m7_seconds build
python -m tools.m7_seconds replay
```

Both commands verify the development decision. The [January fit](../tools/m7_train.py) trained through September 30, 2025. The replay checked 4,797 calibration forecasts from October–December 2025 and 5,226 regular 2026 forecasts before the last one-second signal date against that fit and the primary inputs. It also reproduced the primary thresholds. For each of the 29 date and time-window combinations with signals, the threshold used 63 earlier regular dates with forecasts for that window. Each date contributed only its highest estimated net opportunity. The cutoff was the 25th percentile floored at zero. The partial one-second observations never update this history. The replay starts a separate $30,000 simulated account and uses ordinary delays throughout.
