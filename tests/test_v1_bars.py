import gzip
import json
import unittest
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory

RESEARCH = all(find_spec(name) for name in ("numpy", "pandas", "exchange_calendars"))
if RESEARCH:
    import pandas as pd

    from quant.v1_bars import _massive, regular


@unittest.skipUnless(RESEARCH, "install the optional research dependencies")
class BarTests(unittest.TestCase):
    def setUp(self):
        self.day = "2026-11-27"
        index = pd.date_range(f"{self.day} 09:29", periods=212, freq="min")
        self.frame = pd.DataFrame(
            dict(open=5.3, high=5.4, low=4.9, close=5.1, volume=120.0), index=index
        )

    def test_half_day_keeps_scheduled_minutes_only(self):
        bars = regular(self.frame.iloc[::-1], self.day, self.day)
        self.assertEqual(len(bars), 210)
        self.assertEqual(bars.index[0], pd.Timestamp("2026-11-27 09:30"))
        self.assertEqual(bars.index[-1], pd.Timestamp("2026-11-27 12:59"))

    def test_duplicate_cannot_replace_missing_bar(self):
        broken = pd.concat([self.frame.drop(self.frame.index[1]), self.frame.iloc[[2]]])
        with self.assertRaisesRegex(ValueError, "missing or duplicate"):
            regular(broken, self.day, self.day)

    def test_bad_values_rejected(self):
        for key, value in [
            ("high", 5.1),
            ("open", float("nan")),
            ("close", 4.8),
            ("low", 0),
            ("volume", 4.5),
            ("volume", float("inf")),
        ]:
            with self.subTest(key=key, value=value):
                with self.assertRaisesRegex(ValueError, "invalid OHLCV"):
                    regular(self.frame.assign(**{key: value}), self.day, self.day)

    def test_massive_dst_and_fractional_shares(self):
        bars = [
            {"t": int(pd.Timestamp(stamp).timestamp() * 1000), "v": shares}
            for stamp, shares in [
                ("2026-10-30 13:30Z", 13.6),
                ("2026-11-02 14:30Z", 15.1),
            ]
        ]
        obj = dict(ticker="SPY", adjusted=False, complete=True, bars=bars)
        with TemporaryDirectory() as directory:
            path = Path(directory) / "sample.json.gz"
            path.write_bytes(gzip.compress(json.dumps(obj).encode()))
            frame = _massive(path)
            self.assertEqual(frame.index.strftime("%H:%M").tolist(), ["09:30"] * 2)
            self.assertEqual(frame.volume.tolist(), [14, 15])
            obj["adjusted"] = True
            path.write_bytes(gzip.compress(json.dumps(obj).encode()))
            with self.assertRaisesRegex(ValueError, "metadata"):
                _massive(path)
