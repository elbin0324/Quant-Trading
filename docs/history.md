# Replay historical MNQ quotes

`python -m quant.databento` reads a local CSV and writes a new replay file. It needs only Python 3.11 or later and makes no network requests. Tests use invented rows. A licensed MNQ export has yet to be checked against this converter.

## Request a small sample manually

1. Open Databento’s [CME Globex catalog](https://databento.com/catalog/cme/GLBX.MDP3). Review your rights to store and process CME data. Keep the download, converted quotes and quote-bearing results private under the applicable terms.
2. Select **GLBX.MDP3** and [MBP-1](https://databento.com/docs/schemas/mbp-1). Choose one [raw symbol](https://databento.com/docs/standards-and-conventions/symbology). For a five-minute example, use `MNQZ6` (December 2026) on 5 October 2026 from 14:00 to 14:05 UTC. Verify the symbol, expiry and instrument ID for the requested dates using Databento’s instrument definitions. Request each expiry separately.
3. Select CSV with human-readable prices, ISO UTC timestamps and mapped symbols. Retain `instrument_id` and `flags` when available. Check the cost and licensing before submitting any request. The software never submits or pays for a request.
4. Download and decompress the CSV locally. Keep the original and the request metadata together. Record the exact contract, date range and instrument ID alongside the replay file, since the replay format omits them.

## Convert and replay

Run from the project root. For this example place the decompressed file at `MNQZ6.csv`. Use a new destination on a local filesystem that supports hard links. The example session file covers 5 October 2026 only. For another date, supply a [verified schedule](markets.md) for the relevant contract.

```sh
python -m quant.databento MNQZ6.csv quotes.csv --symbol MNQZ6
python -m quant replay quotes.csv --strategy book --sessions examples/sessions.csv --out runs/replay
```

If `symbol` is absent, also supply `--instrument-id` followed by the positive decimal ID you verified for the full interval. The converter checks every row against that ID. It cannot independently establish the ID’s contract or date range. When both identifiers appear they must both agree. Never concatenate expiries or use a continuous symbol. Replay each contract separately.

## Input and output

Use an uncompressed UTF-8 comma-separated file with a single header, unique column names and at least one row. Column order is flexible. This invented example shows the minimum fields for a symbol-bearing file.

```csv
ts_recv,symbol,bid_px_00,ask_px_00,bid_sz_00,ask_sz_00
2026-10-05T14:00:00.123456001Z,MNQZ6,21000.250000000,21000.500000000,7,3
2026-10-05T14:00:00.123456999Z,MNQZ6,21000.250000000,21000.500000000,2,3
```

- `ts_recv` is the capture server’s receipt time. Use `YYYY-MM-DDTHH:MM:SS`, optionally one to nine fractional digits after a decimal point, and `Z` or `+00:00`. The converter checks chronological order at nanosecond precision, then drops fractional digits beyond six. It preserves every row in file order, including ties, repeated books and trade records that carry a valid book. A tie conveys no measurable elapsed time to the simulator.
- `symbol` must match `--symbol` exactly. The accepted format is `MNQ`, a quarterly month code (`H`, `M`, `U` or `Z`) and one year digit. Any `instrument_id` column must contain one constant positive 32-bit unsigned ID.
- Prices are positive decimal index points on the 0.25 grid. Use the vendor’s human-readable price setting. Raw scaled integers can be misinterpreted as points. Sizes are positive whole contract counts below 4,294,967,295.
- When present, `publisher_id` and `rtype` must each equal `1`. Numeric [flags](https://github.com/databento/dbn/blob/main/rust/dbn/src/flags.rs) must fit in one byte. The converter rejects `BAD_TS_RECV`, `MAYBE_BAD_BOOK` and book clears (`action=R`). Other columns are ignored. These checks cannot establish complete event coverage or distinguish a trade-only subset with the same fields. Verify the requested schema and interval against the original export.

The two rows above produce the following replay file.

```csv
timestamp,bid,ask,bid_size,ask_size
2026-10-05T14:00:00.123456Z,21000.25,21000.50,7,3
2026-10-05T14:00:00.123456Z,21000.25,21000.50,2,3
```

An invalid row, including a missing, locked or crossed book, stops conversion. The destination appears only after all rows pass and existing files are protected from replacement. Inspect the indicated source line and the vendor’s quality information. If the interval includes a real halt or data gap, select and replay verified contiguous intervals separately. Filling forward or deleting bad rows can create fictitious execution opportunities.
