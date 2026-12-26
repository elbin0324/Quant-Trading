# Verify Model 13 offline

From the extracted project root, run these commands with Python 3.11 or newer. They use the standard library and do not access a broker, market data service or private archive.

```sh
python3 -S -m quant.m13_verify artifacts/model13
python3 -S -m unittest tests.test_m13_verify
```

A successful run means the published files agree with one another and with the replay rules. The primary simulation met the activity criterion and lost $5,113.65 under ordinary execution. The exploratory blend lost $4,603.65. Both failed the financial tests.

## What the verifier replays

| Evidence | Independent calculation |
|---|---|
| `fits.json` | Annual cutoff dates, feature inventory, estimator settings, numbers scored, growth in paired training labels and directional weight after the initial fit |
| `calibration.csv.gz` | All 10,088 previous-quarter predictions reconstructed from fitted components, with all 200 candidate fractions replayed each year using occupancy, cancellations and gap locks |
| `offers.csv.gz` | All 40,618 evaluation forecasts, tie handling, approval against the last 63 scheduled sessions or available history, signal chronology and stop distances |
| Execution fields in `offers.csv.gz` | Published mark consistency, entry and exit delays, gains, fees, stop triggers and bounds for a single MES, plus settlement arithmetic for the alternative exits |
| `ledger.csv.gz` and `daily.csv.gz` | 21,348 simulated submissions and 14,820 day records across ten independent accounts. Each starts with $30,000 and carries the balance across years |
| `summary.json` | Activity, reasons orders were blocked, annual and recent totals, settlement and marked drawdowns, whole-month resampling intervals and decision criteria |
| `prior.csv.gz`, `prior-ledger.csv.gz` and `prior-study.json` | The exploratory probability blend at each original decision and another 4,644 submissions across the two independently rerouted accounts |

The verifier ages the historical score window on every scheduled date. It counts all 1,482 dates when checking the distribution of completed trades, including 116 roll dates, 26 dates with missing tapes and five other dates without eligible signals. A date with four or more completed trades contributes one day to the upper bin. All of its trades contribute to the mean and cash totals. The primary account has 275 zero-fill days, 1,067 days with one to three fills and 140 days with four or more. Three canceled submissions contributed no fills.

## Limits

The supplied hashes in `sha256.json` detect differences from that manifest. They do not authenticate the source. The verifier can detect contradictions between published observations. It cannot identify omitted signals or prices, reconstruct the January–September 2020 training set, refit predictors, recover exact target or trailing-stop triggers, or establish that real MES orders would have filled. It takes the exported fitted components and market prior as inputs. Separate analyses of matched trades, one-second data and alternative exits have their own tests.
