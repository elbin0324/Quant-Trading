# Model 8 · Can we reconstruct intraday gamma exposure?

**A public archive supplies intraday SPY chains on 68 cash-session dates in late 2026.** Across 2,151,854 pairs of matching short-dated contracts in consecutive captures, recorded open interest never changed. Prices, volatility and time to expiry did change. The archive supports a test of refreshed option concentrations. It cannot identify a dealer's inventory or show that a dealer traded.

I found no verified free 2020–26 series of the signed, minute-by-minute Quant Data maps in [Andrew Hiesinger's posts](m7-hiesinger.md). I would spend **$0 for now**. The most promising sub-$100 replacement supplies raw observations and requires new calculations and confirmation of usage rights. No account, trial or paid feed was used. Research date December 18, 2026. Times below are Eastern.

## What we have

The [source repository](https://github.com/Emf2912147/GEX/tree/07af46d49145d29d30218fb51be9bdd956a60c38) retains about a month of intraday snapshots at a time. I combined three public revisions and compared the files with the [capture log](https://github.com/Emf2912147/GEX/blob/07af46d49145d29d30218fb51be9bdd956a60c38/history/intraday_state.csv). The [writer](https://github.com/Emf2912147/GEX/blob/07af46d49145d29d30218fb51be9bdd956a60c38/gex_intraday.py) takes the last six digits of a timestamp for the filename. Fractional seconds and UTC offsets caused distinct observations to overwrite each other. I retrieved those earlier versions from individual public commits, checked their internal times and kept them separate.

| September 10 – December 17, 2026 | Files | Contract rows | Cash hours | With same-day expiry | With 1–7 days left |
|---|---:|---:|---:|---:|---:|
| SPY, three revisions | 1,738 | 6,586,736 | 1,459 | 1,348 | 1,459 |
| SPY, including 50 recovered | 1,788 | 6,770,100 | 1,509 | 1,397 | 1,509 |
| SPX, three revisions | 1,726 | 19,600,126 | 1,446 | 1,337 | 1,446 |
| SPX, including 41 recovered | 1,767 | 20,067,840 | 1,487 | 1,378 | 1,487 |

Cash hours count captures from 09:30 up to the 16:00 close, or 13:00 on November 27. The last two columns count captures with at least one row of that tenor. Both symbols span 69 date folders, 68 with a cash-hours capture. Coverage is irregular even within a day. The [independent ES reaction study](m8-snapshots.md) froze the original 1,661 SPY files through December 11. It excludes the later recoveries, including 44 before that cutoff. This loss of files depends on subsequent writes. The [multiyear test](m8-options.md) instead uses earlier daily books, repriced as SPY moves.

## When could the inputs have been known?

I compared each archived SPY spot with the [separately sourced one-minute range](v1-bars.md) on the feed minute and 15 minutes earlier. A match allows one cent on either side. Both reference minutes must exist. This check uses high and low to diagnose the clock after the fact. Those values have no role in a contemporaneous feature.

| SPY captures including recoveries | Both minutes available | Fits feed minute | Fits 15 minutes earlier | Median capture minus feed |
|---|---:|---:|---:|---:|
| Sep 10 – Nov 19, no time-zone offset | 1,091 | 181 | **1,090** | 41 s |
| Nov 23 – Dec 17, explicit UTC offset | 336 | **326** | 59 | 52.73 s |

Treat the first feed stamp as UTC with market information about 15 minutes old. Use the later format as approximately current. This is a check on the underlying and cannot certify the age of individual options. Never move the **availability** clock backward. At minimum require the later of feed and recorded capture, then a processing allowance. The [matched study](m8-snapshots.md) adds 60 seconds. Actual file completion, public posting and a user's receipt could be later. The archive simulates access to a similar feed. A Git timestamp alone cannot establish when a public follower saw it.

Three other constraints affect a reconstruction.

* **Coverage and clocks.** The collector keeps a moving window, generally 45 calendar days and strikes within 15% of spot. It constructs expiry at 20:00 UTC, dropping same-day options after 15:00 in New York in winter. Use the expiry **date** and the appropriate series clock. Skip missing books. Recomputing gamma cannot restore dropped contracts. The source reports rounding, sentinel values and a December 3 change to gamma calculation. I found 580,910 SPY rows with nonpositive implied volatility and one negative gamma. Recompute with valid inputs.
* **Identity.** SPY has no duplicate expiry, strike and right within a snapshot. Every cash-hours SPX file has some repeated keys. The original option root and settlement type are absent, so AM and PM contracts and other overlaps cannot be resolved reliably. Do not merge the full SPX surface. The single ES example below uses a same-day slice where the keys are unique.
* **Open interest and flow.** The author reports a change in feed and an open-interest patch. Missing open interest or volume can become zero in the parser. Comparing exact SPY contracts expiring in 0–7 calendar days, within the same date and adjacent cash-hours captures, I found **837,937 volume increases and 50,731 decreases** with the recoveries included. Neither the decreases nor changes from rolling the strike window establish liquidations. The original sample alone has zero open-interest changes in 2,072,430 comparisons. [Cboe can observe participant category, buy or sell, and opening or closing in SPX trades](https://www.cboe.com/insights/posts/volatility-insights-evaluating-the-market-impact-of-spx-0-dte-options/). These files lack those fields.

## Could a second feed have shown Hiesinger's levels?

For this descriptive check only, use the last restored snapshot whose feed and capture stamps both precede each [post](m7-hiesinger.md). Keep strikes within 3% of spot with a call and a put, positive finite IV and nonnegative reported open interest. Recalculate Black–Scholes gamma for each leg with zero rates and dividends, time from the feed stamp to 16:00 Eastern on expiry and a 365-day year. This approximates American ETF options. For a 100 multiplier the dollar hedge sensitivity to a 1% move is `gamma × OI × 100 × spot² × 0.01`. I assign positive weight to calls and negative to puts. Both long options have [positive gamma](https://www.optionseducation.org/advancedconcepts/gamma). This convention assumes which side the dealer holds. Rank strikes by the absolute value of the resulting difference within each expiry.

| SPY post | Last capture | Spot in snapshot | Largest same-day strike by absolute net exposure | Largest December 18 strike by that measure |
|---|---|---:|---:|---:|
| [Dec 14, 09:55:36](https://x.com/AndrewHiesinger/status/2132489691094041060) | 09:52:15 | 711.02 | 710 | 700 |
| [Dec 15, 09:51:48](https://x.com/AndrewHiesinger/status/2132851121639321910) | 09:41:36 | 700.35 | 699 | 700 |
| [Dec 15, 12:15:56](https://x.com/AndrewHiesinger/status/2132887394026164366) | 12:06:54 | 694.49 | 693 | 700 |
| [Dec 16, 09:59:49](https://x.com/AndrewHiesinger/status/2133215527916933506) | 09:51:58 | 689.61 | 691 | 700 |
| [Dec 17, 09:48:20](https://x.com/AndrewHiesinger/status/2133575023956730108) | 09:42:03 | 706.89 | 707 | 706 |

**December 15 shows why expiry matters.** The 700 strike expiring December 18 was the largest individual strike-expiry pair in the screened morning book at −$810.41 million per 1% move. Same-day 695 was negative at −$96.66 million. There was only one available morning capture by publication. The next feed stamp was 09:51:20 but its capture came at 09:52:12. A claim that negative exposure was already *building* at 695 is therefore untestable with this feed.

By the lunchtime post, the recovered [12:06:54 capture](https://github.com/Emf2912147/GEX/commit/dca6f85faf1b634151857039b244d80aa4999eb8) showed same-day 690 at −$238.49 million, a change of −$37.16 million from the preceding capture. The original archive alone was missing three observations and its latest available feed stamp was 11:21:02. [Price reached 690 only at 15:55](m7-call-check.md). Finding the level says little about the holding period.

**The ES target is a different test.** [Hiesinger explains](https://help.quantdata.us/en/articles/17701536-gex-levels-for-es-and-nq-futures-spx-and-ndx-gamma-exposure) that Quant Data converts **SPX** exposure to ES prices using a proprietary method. Its MVC denotes the level with the largest absolute exposure. Before his [December 15 ES 6,967 post at 13:36:54](https://x.com/AndrewHiesinger/status/2132907771943063868), the last eligible SPX snapshot had feed time 13:21:03 and capture time 13:21:54. For a rough conversion, subtract SPX 6,940.83 from the previous completed March ES minute close of 7,004.75. Adding 63.92 to each strike places 6,905 closest to the target, at 6,968.92. It was negative at −$189.87 million and ranked **16th of 83** same-day strikes by absolute net exposure. The peak was 6,950. The basis estimate is asynchronous, the snapshot was over 15 minutes old and the chart's exact expiry filters are unknown. This comparison cannot verify how the target was chosen.

## What could replace this archive?

Prices are published monthly US dollar amounts unless specified. Only the public files below were tested. API descriptions are vendor claims. Public visibility alone does not grant rights to use or redistribute exchange data.

| Source | Verified scope and limitation |
|---|---|
| [Quant Data API](https://quantdata.us/api) | Closest match. **$149.99** for personal nonprofessional use, 240 requests per minute, no redistribution. Its [GEX guide](https://help.quantdata.us/en/articles/15807345-gamma-exposure-gex-api-python-quickstart-dealer-positioning-guide) says 365+ days. The separate [up to six years](https://help.quantdata.us/en/articles/18425594-historical-options-data-api-trade-level-data-50-filters) claim varies by dataset. No confirmed 2020 start for minute maps. The [options dashboard](https://quantdata.us/) costs $74.99 and its [Interval Map guide](https://help.quantdata.us/en/articles/11133167-mastering-the-interval-map-visualizing-greeks-exposure-in-real-time) lists up to nine months and a difference display. I found no equivalent licensed bulk export in that tier. |
| [ThetaData](https://www.thetadata.net/pricing) | **$40 Value** has [minute options history from January 2020](https://www.thetadata.net/docs/Articles/Getting-Started/Subscriptions.html), including [quotes](https://www.thetadata.net/docs/operations/option_history_quote.html) and [daily OI](https://www.thetadata.net/docs/operations/option_history_open_interest.html), normally reported about 06:30 ET for the prior close. A contract with no interest may lack a message. **$80 Standard** adds [IV](https://www.thetadata.net/docs/operations/option_history_greeks_implied_volatility.html) and trades. [Gamma](https://www.thetadata.net/docs/operations/option_history_greeks_second_order.html) requires $160 Pro. Value needs time-aligned underlying data and an IV solver. Standard still needs gamma computation. [Individual terms](https://www.thetadata.net/terms-and-conditions), especially sections 2 and termination, restrict storage, automation and derived use. Obtain explicit confirmation covering backtesting and retention before spending. |
| [Unusual Whales API specification](https://api.unusualwhales.com/api/openapi) | The minute `spot-exposures` route gives the ticker series. The `spot-exposures/expiry-strike` route gives the most recent exposure for a date since January 16, 2025. The [live stream](https://api.unusualwhales.com/docs/websocket/gex) provides strike and expiry, but I could not verify a historical minute grid with both dimensions. The [timing guide](https://api.unusualwhales.com/docs/guides/backtesting/data-timing) dates a separate historical Greek-by-strike route to the opening price. |
| [FlashAlpha Historical](https://flashalpha.com/docs/historical-api) | Advertises SPY minute replay from 2017. The vendor flags sparse very-short-dated Greeks and one EOD OI value applied throughout the day. Confirm OI vintage. The [Alpha plan](https://flashalpha.com/pricing) is $1,499. |
| [ORATS](https://orats.com/pricing) | One-symbol minute files with Greeks from August 2020 cost $599 initially, then $49 per month. The $99 dashboard excludes API access. [GEXStream](https://gexstream.com/#pricing) offers strike exposure history in a $49.50 interface, with API access listed at $119.50. I could not verify a qualifying archive in the cheaper plan. |

For Quant Data, the documented [Interval Map](https://quantdata.us/api/docs/endpoints/interval-map) request is `POST /v1/options/tool/interval-map`. The [conventions](https://quantdata.us/api/docs/conventions) support a one-minute single-session request.

```json
{"sessionDate":"2026-12-15","aggregationPeriod":"1m","greekMode":"GAMMA","filter":{"ticker":"SPY"}}
```

The response nests **bucket-start epoch milliseconds → expiry → strike → call or put**. Sum signed legs as supplied. Preserve omitted cells as missing until verified. Wait for bucket completion plus delivery delay. Compare several buckets against [Heat Map](https://quantdata.us/api/docs/endpoints/heat-map) using explicit `snapshotTime` and `NET_GAMMA_EXPOSURE`. A date alone selects the latest snapshot. Confirm [per-dollar versus per-percent units](https://help.quantdata.us/en/articles/7852449-what-is-gamma-exposure-gex), settlement conventions, revisions, spot timestamps, trade direction and how the vendor estimates exposure. Compare changes on identical contracts and separate strike-window turnover. A vendor estimate still does not reveal actual dealer hedges.

## Other files checked

* [ThetaData's public sample](https://www.thetadata.net/docs/Articles/Getting-Started/Sample-Data.html) contains August 19, 2025. I read the complete minute quote CSVs. SPY had 3,428,288 rows across 33 expiries, SPXW 6,276,332 across 41 and SPX 3,282,054 across 19. Each covered 391 minute stamps. SPY and SPXW had 90,712 and 156,400 same-day rows respectively. Some quotes were zeros. I found no OI or gamma file in the bundle. This verifies the one-day quote format only.
* [Kaggle SPY trades, version 1](https://www.kaggle.com/datasets/jasonli88/spyoptionstradetickerdata/versions/1) yielded 17,382,249 rows across 21 June 2022 dates. Same-day contracts appear on 14 dates in 5,417,156 rows. The data include trade IV, delta, size, underlying and option bid/ask. They lack OI, gamma, signed dealer positions and verified receipt times. An execution on a contract does not supply the rest of the chain. The ZIP SHA-256 was `3342788feabc92604978026c0f71377c8051164e2a42b08c8edd97454793c547`.
* The [Longfortpro December 15 file](https://huggingface.co/datasets/Longfortpro/opra-gamma-snapshots/blob/12308c53efed8662ef12cd25fa997c16888390f5/data/2026/gex_2026-12-15.jsonl) had null SPY spot, net GEX, flip and walls. The [FinzData sample](https://huggingface.co/datasets/FinzData/point-in-time-gex-sample) describes daily snapshots with an explicit sign convention. The [public IBKR example](https://github.com/GimmeDatKnowledge/options-data/tree/5041b92b4c97ec93de38a9803f8dd99781554238) contains SPY Greeks but the inspected CSV has no OI. Earlier [OCC and IBKR checks](sp-options-data.md) explain the gaps. I could not recheck Cboe DataShop pricing here because the product pages refused access.

## Reproduce the archive audit privately

The [offline probe](../tools/m8_gex_probe.py) reads only local files, validates the primary directory against fixed hashes and prints aggregate JSON. If licensed, place the union of the following `history/intraday/YYYY-MM-DD/{SPY,SPX}__*.parquet` paths under an archive directory, preserving date folders. Overlapping October filenames had identical content.

| Revision of Emf2912147/GEX | Dates in that revision |
|---|---|
| [7712646](https://github.com/Emf2912147/GEX/tree/771264678277f639157c23c43fa1cb5c6942a99c/history/intraday) | Sep 10 – Oct 16 |
| [606fd75](https://github.com/Emf2912147/GEX/tree/606fd75cb1c94abd4b28d6ccc740840e7771f7c2/history/intraday) | Oct 14 – Nov 13 |
| [07af46d](https://github.com/Emf2912147/GEX/tree/07af46d49145d29d30218fb51be9bdd956a60c38/history/intraday) | Nov 16 – Dec 17 |

The optional [recovery manifest](../tools/m8_gex_recovered.tsv) gives a commit, original filename and SHA-256 per snapshot. For each row, use `history/intraday/YYYY-MM-DD/source_name` at that commit in the same repository. The date is encoded in `local_name`. Store each as `local_name` under a second directory. No raw rows are included here.

```sh
python -m pip install -e '.[archive]'
python -m tools.m8_gex_probe /private/archive --prices data/spy-2026.csv.gz
python -m tools.m8_gex_probe /private/archive --prices data/spy-2026.csv.gz --recovered /private/recovered
python -m tools.m8_gex_probe /private/archive --symbol SPX
python -m tools.m8_gex_probe /private/archive --symbol SPX --recovered /private/recovered --futures /private/model7
```

Omit `--prices` to skip the SPY timing comparison or `--futures` to skip the ES conversion. For exact replication these optional files are the [SPY extension](v1-bars.md) and the [Model 7 Yahoo response](m7-call-check.md) named `ESH27`. Their SHA-256 values are `efddd387aac5bcff94c2fdfc48c48012666dac1975b2567dd5d5fdfc0d9d2bb1` and `c954d77581135cf2fe66384a9084d7ab4bddcca8cb27303b9fbd26861ec222c5`, respectively.
