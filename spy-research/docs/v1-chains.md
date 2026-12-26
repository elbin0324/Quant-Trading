# SPY chains in 2026

**The 2026 options file covers November only.** The [historical archive](sp-chains.md) stops on December 31, 2025. The new file covers all 20 November 2026 XNYS sessions from November 2 to November 30, including the November 27 early close. This leaves January through October and December 1–16 without verified daily chains. Having a chain for every session of a month does not imply complete contract coverage.

## Source and permitted use

[Marilux, marilux.dev](https://marilux.dev/en/data/SPY/options) published [SPY Options End-of-Day Chains with IV and Greeks, version 1](https://www.kaggle.com/datasets/mollqueena/spy-options-eod-chains-iv-greeks/versions/1) on December 10, 2026. Retrieved December 17, 2026 without an account. The sample permits research, education, backtesting and personal trading analysis with credit. Keep the raw files and converted rows local. Marilux prohibits resale or redistribution of raw files as a data product.

The [Hugging Face sample](https://huggingface.co/datasets/marilux-data/spy-options-eod-chains-sample) advertises the same month. The vendor's other monthly downloads require an account or purchase. I found no comparable unrestricted 2026 series for the missing months. A [public GitHub archive](https://github.com/wnsdudkk-ux/cboe_data) describes automated collection from Cboe delayed quotes and lists 89 daily archives from July 6 to November 18. I excluded those snapshots. [Cboe's delayed quote notice](https://www.cboe.com/delayed_quotes/spy/quote_table/) restricts downloads to manual ticker entry, and [its terms](https://www.cboe.com/terms/) restrict storage and derivative uses. The archive gives no separate permission from the data provider.

## Reproduction

From the repository root run the following commands. The converter uses the Python standard library and the [same contract validator](../quant/sp_chains.py) as the earlier archive. The separate file prevents a silent change of source across a long gap.

```bash
mkdir -p data
curl -fL 'https://www.kaggle.com/api/v1/datasets/download/mollqueena/spy-options-eod-chains-iv-greeks?datasetVersionNumber=1' -o data/spy-options-nov-2026.zip
sha256sum data/spy-options-nov-2026.zip
python -m quant.v1_chains data/spy-options-nov-2026.zip data/spy-options-2026.csv.gz
gzip -dc data/spy-options-2026.csv.gz | sha256sum
python -m unittest tests.test_v1_chains tests.test_sp_chains
```

| Input or output | SHA-256 |
| --- | --- |
| ZIP, 8,529,671 bytes | `398ab63a4149773ae841562ee2e6fd03e84db51de6ebb725af67682a9b661f5b` |
| Decompressed output including header and LF endings | `2d349d44e0873ef203f4f6a742be4d4fcca696e780ec18ac959c1c371517e194` |

## What survives conversion

The converter reads `SPY_options_eod_2026-11.csv` in date order. It keeps 0–45 calendar days to expiry, requires the unadjusted SPY contract identifier to agree with the expiry, side and strike, removes exact duplicates and stops on a conflicting duplicate. It preserves the reported precision, explicit zeros and blanks in `date,expiry,right,strike,open_interest,iv,gamma`.

| Check | Count |
| --- | ---: |
| Input rows | 252,862 |
| Outside the expiry window | 145,654 |
| Retained | 107,208 |
| Missing open interest | 7,213 |
| Explicit zero open interest | 22,832 |
| Missing IV and gamma | 10,939 |
| Rows with both open interest and IV | 89,384 |
| Expiry and strike pairs with only one side on a given date | 136 |

Open interest is an integer number of contracts. Annualized IV is a decimal with up to four places. Gamma has up to five places and 481 explicit zeros. On November 2 the November 20 call at USD 750 had 12,805 contracts, IV 0.1904 and gamma 0.01238. Marilux derives IV from the closing bid/ask midpoint using Black-76 and a forward from put-call parity. All 6,890 expiration-day rows lack IV and gamma. Another 4,049 non-expiring rows lack these fields. The source describes zero midpoints or prices outside its model bounds as possible causes.

## Timing and use

Marilux describes quotes as the last NBBO before 16:00 Eastern and open interest as the day's ending position published the next morning, with files usually available by 07:00 Eastern. The sample has no per-row timestamp or revision history. Its publication on December 10 cannot establish availability in November.

For a timing check, compare open interest on each contract with nonblank values in two consecutive observations within the window. Treat empty trade volume as zero for this diagnostic only. Of 87,650 adjacent pairs, 53,479 changed. The absolute change exceeded the later day's volume in 15,768 cases and the earlier day's volume in 2,165. This pattern suggests a reporting lag despite the vendor's description. Exercise and corrections can also change positions. Keep the recorded dates intact and treat settlement and first availability as unverified.

The [study](v1-protocol.md) needs the previous two scheduled full sessions and skips the short session. It never carries a stale chain through a gap. A check using Marilux's own underlying closes and `sp_gamma.Surface.prepare` yielded 15 usable November dates and December 1 before price-history requirements. November 4 and 16 failed the coverage check. The model uses its own prior SPY close, which can move a strike across the eligibility boundary. Treat this as a data check only.
