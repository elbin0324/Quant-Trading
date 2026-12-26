# Independent V18 checks

Run the checks from the matching repository root with Python 3.11 or later. They use the standard library. The release needs both the V18 folder and its sibling `model15` containing `cadence.csv.gz`, `cadence-coverage.json` and `sha256.json`.

```sh
python -S -m quant.m18_verify artifacts/model18
python -S -m unittest discover -s tests -p test_m18_verify.py
```

## Reconstructing the evidence

The verifier checks each named V18 file hash and the two V15 input hashes. It uses exported evidence directly, independently of the production pricing and reporting functions.

* **Posting.** Rebuild the 2,849 scheduled opportunities, support, sides, passive eligibility, three prices, certain and optional fills, daily counts and endpoint cash. Reconstruct each cost and timing case, the shifted-price comparison, the immediate trade, saved charges, price improvement and missed trades. Repeat 5,000 whole-date draws for the primary case including idle dates.
* **Persistence.** Decode every available ES second and the signed discrepancy in ticks where a simultaneous MES close was recorded. Recompute strict consecutive runs, same-sign endpoints, counts after delays, gaps, maximum payable discrepancy and positive surplus by cost and date. Missing ES observations and missing MES prices remain distinct.
* **Pilot.** Match 83 V15 contacts at both delays. Read the exact availability and entry and exit basis from the second-level discrepancy file. Check the signed dollar identity, the hindsight upper bound under free abstention and the earnings required from unknown fills to support the specified activity.
* **Holding time.** Match the original arrival, delayed entry and early closure. Require the first available observed deadline settlement on continuous paths. Rebuild reservations without looking at future market prices. Check the matched early and fixed results, exact and missing subsets, removal of the two strongest dates and the separate alternate-source comparison.
* **Risk.** Check observed seconds against the exported time blocks. Compare reported adverse timestamps and prices with the other visible ES marks on the same date, reconstruct losses beyond the allowance and settled plus open session deficits, and repeat the selected sample’s whole-date bootstrap. An adverse price hidden between recorded seconds remains unobservable.
* **Other dates.** For each additional transaction archive, verify the exported contact and calendar support, barrier geometry, scheduled and early exits, direction and per-trade arithmetic. Recompute outcomes separately by source and delay, with the predeclared reservations and without them.

## Interpretation

These are consistency checks on supplied evidence and arithmetic. They cannot independently reconstruct the private ES or MES trades, recover unobserved intrasecond paths, certify the contract selection, prove the order would rest and fill or establish executable settlement prices. The posting bounds rely on the specified price-priority and timing assumptions. Their endpoints measure fill uncertainty on supported opportunities. The date resampling addresses a separate source of variation. Neither test establishes future returns or validates an unattended trading system.
