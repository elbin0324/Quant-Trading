# Daily SPY option chains

The research input covers **2,996 of 3,018 XNYS sessions** from 2 January 2014 through 31 December 2025. It has a daily observation date only. Use it for historical estimates with a lag. It cannot establish when a trader could first have seen a quote, an open-interest update or a revised Greek.

## Source and reproduction

Abhigyan Shanker, [S&P500 Options (SPY) Implied Volatility (2014–25), version 3](https://www.kaggle.com/datasets/shankerabhigyan/s-and-p500-options-spy-implied-volatility-2019-24/versions/3), published 26 July 2026, retrieved 17 December 2026. Kaggle lists CC0. The uploader does not identify a primary feed, a revision policy or an exact valuation time. Version 3 backfilled 2014–18 and added 2025. Keep the original and extracted data local.

From the repository root with the research dependencies installed, run the following commands. Allow roughly 2 GB for the ZIP, temporary CSV parts and final gzip. The extractor streams the annual members directly from the ZIP.

```bash
mkdir -p data
curl -fL 'https://www.kaggle.com/api/v1/datasets/download/shankerabhigyan/s-and-p500-options-spy-implied-volatility-2019-24?datasetVersionNumber=3' -o data/spy-options-v3.zip
sha256sum data/spy-options-v3.zip
python -m quant.sp_chains data/spy-options-v3.zip data/spy-options.csv.gz > data/spy-options-audit.json
gzip -dc data/spy-options.csv.gz | sha256sum
python -m unittest tests.test_sp_chains
```

| SHA-256 input | Digest |
| --- | --- |
| ZIP, 1,089,927,086 bytes | `07b9da992493abe1d7a6d0d1b4947861fd7d72bc0df3d369370407125512e920` |
| Decompressed CSV, including header and LF endings | `d25508ecc3e8504cc025b5778a2bd303908edeca37e3fd214eb3d25fb20a7530` |
| Gzip in this run, 106,906,592 bytes | `666b9fae83b85393e8e60a9921f9903491f3eb150f20f58eb6a011c1d3574db5` |

Different compression libraries can change the gzip digest. Compare decompressed bytes for portability.

## Contract and session checks

The extractor reads `spy_options_data_YY.json`. Years 2019–24 contain arrays of daily arrays. Other years use a date-keyed object. Nonempty dates must increase within each annual member, and each record must agree with its observation date. The output columns are `date,expiry,right,strike,open_interest,iv,gamma`.

- Both dates use YYYY-MM-DD. Keep 0 through 45 calendar days from observation to stated expiry, inclusive. Some older series use Saturday expiry dates. Do not infer a trading opportunity from expiry alone.
- The symbol must be SPY. Rebuild the unpadded contract ID from the exact SPY root, YYMMDD, C or P, and the positive USD strike in thousandths padded to eight digits. Reject mismatches and adjusted roots. The source lacks deliverable records.
- Open interest (OI) is a contract count. Interpret IV as annualized decimal volatility and gamma as delta change per dollar of SPY. Preserve the reported precision. Blank missing or malformed values and count them separately. Keep explicit zeros. The source provides no guarantee of the model, rates, dividends or treatment of early exercise.
- Keep one exact copy of each daily contract. A conflicting duplicate stops extraction. Quarantine a book with negative call deltas and no positive call delta. On 14 February 2019 all 1,566 calls in the window had negative delta, so both sides were excluded that day.

Of 21,034,534 source rows, 11,906,837 were outside the window, 5,140 were exact duplicates and 3,132 were excluded for inverted call deltas. **9,119,425 rows remained.** No blank observations remained in the three numeric measures. OI was zero in 2,437,394 rows, IV in 5 and gamma in 1,055,183. Treat a zero Greek with caution. Seven dates from 15 to 24 April 2019 each had one more call than put. Never manufacture a missing side.

| Years | Sessions present | Missing exchange dates |
| --- | ---: | --- |
| 2014–18 | 1,255 / 1,258 | 2014-09-30, 2014-12-19, 2018-11-06 |
| 2019–20 | 502 / 505 | 2019-02-14 (quarantined), 2019-09-03, 2020-06-23 |
| 2021–24 | 1,005 / 1,005 | None |
| 2025 | 234 / 250 | Feb 28, Apr 2 and 23, May 6 and 20, Jun 4 and 16, Jul 7 and 28, Aug 18, Sep 8 and 29, Oct 20, Nov 4, 12 and 24 |

Counts include short sessions and use the XNYS calendar from `exchange-calendars` 4.13.4. No observation landed outside a scheduled session. Calendar coverage alone cannot verify that every strike was listed.

As a unit check, the 2 January 2024 call at strike 472 expiring 2 February had IV 0.12349 and gamma 0.02307. A zero-carry European approximation using 31/365 years and the parity estimate of USD 475.13 from the call and put marks gives gamma 0.02286. This checks the order of magnitude only.

## What was knowable

[OCC explains how clearing affects OI](https://www.optionseducation.org/referencelibrary/faq/general-information). As a timing check, match each raw 2024 contract ID across adjacent XNYS sessions, including all expiries. Among 2,216,520 matched pairs, OI changed 912,911 times. The absolute change exceeded the earlier session’s volume 10,083 times and the later session’s volume 363,166 times. This is consistent with a reporting lag. Exercise, corrections and source errors can also affect the comparison. It cannot prove a publication timestamp.

There are suspicious jumps in older OI. On 11 and 12 November 2014 and 4, 7, 12 and 14 December 2018, over 84% of the changed contracts exceeded the prior session’s volume by this measure. Aggregate OI across expiries roughly halved or doubled at each jump. The source gives no explanation. The extract preserves those values. The 2018 jumps may affect model fitting.

The [gamma study](sp-gamma-protocol.md) uses the previous scheduled **full** session’s chain. It skips shortened sessions by design and requires both previous full sessions to measure changes. If either chain is missing, the input is unavailable. Intraday repricing is a model estimate. OI alone reveals neither dealer positions nor actual hedge trades. See [the data and market-access notes](sp-options-data.md).
