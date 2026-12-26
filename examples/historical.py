"""Extract one historical Quandl WIKI sample from the optional bokeh_sampledata package."""

import argparse
import csv
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ticker", choices=["AAPL", "GOOG", "IBM", "MSFT", "FB"])
    args = parser.parse_args()
    try:
        from bokeh_sampledata import stocks
    except ImportError:
        parser.error(
            "install the optional sample with python -m pip install bokeh_sampledata==2026.3"
        )
    data = getattr(stocks, args.ticker)
    columns = ["date", "open", "high", "low", "close", "volume", "adj_close"]
    output = Path("data") / f"{args.ticker}.csv"
    output.parent.mkdir(exist_ok=True)
    try:
        with output.open("x", encoding="utf-8", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(columns)
            writer.writerows(zip(*(data[name] for name in columns), strict=True))
    except FileExistsError:
        parser.error(f"{output} already exists")
    print(f"Wrote {len(data['date'])} daily bars to {output}. Use --adjust when backtesting.")


if __name__ == "__main__":
    main()
