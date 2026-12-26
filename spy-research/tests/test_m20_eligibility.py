"""Verify decision-clock support using no fills or account outcomes."""

import unittest
from pathlib import Path

from quant.m19 import Frame, Watch
from quant.m19_signal import decide
from tools.m20_eligibility import _clock, _prior, _read, _validate, run

HERE = Path(__file__).resolve().parents[1] / "artifacts"
PUBLISHED = (HERE / "model20/eligibility.json").is_file() and (
    HERE / "model18/hold.csv.gz"
).is_file()


def clock(prices):
    w = Watch("2026-02-02", 100, 1, 1000, 8)
    frames = [Frame(100 + i, price) for i, price in enumerate(prices)]
    return _clock(frames, w, decide(w, frames))


class ClockSupport(unittest.TestCase):
    def test_missing_seconds_and_right_censor(self):
        self.assertEqual(clock([999, None, 992, 994]), ("interrupted_before", 101, 1))
        self.assertEqual(clock([999, 992, None, None, 994]), ("interrupted_after", 102, 2))
        self.assertEqual(clock([999, 992]), ("interrupted_after", 102, None))
        self.assertEqual(clock([999, None, None]), ("interrupted_before", 101, None))

    def test_terminal_event_precedes_later_gap(self):
        self.assertEqual(clock([999, 992, 994, None]), ("es_recovered", None, None))
        self.assertEqual(clock([999, 992, 1000, None]), ("past_pivot", None, None))
        self.assertEqual(clock([999, 1008, 992, 994]), ("favorable", None, None))
        self.assertEqual(clock([999] * 576 + [None]), ("expired_before", None, None))
        self.assertEqual(clock([999] + [992] * 575 + [994]), ("expired_after", None, None))

    @unittest.skipUnless(PUBLISHED, "V18 and V20 release tables required")
    def test_published_derivatives(self):
        prior, root = HERE / "model18", HERE / "model20"
        r = run(root, prior, check=True)
        self.assertEqual(
            [
                (
                    row["dates"],
                    row["contacts"],
                    row["reserved"],
                    row["recoveries"],
                    row["recovery_dates"],
                )
                for row in r.values()
            ],
            [(20, 83, 72, 10, 7), (4, 21, 20, 1, 1), (12, 117, 111, 18, 8), (36, 221, 203, 29, 16)],
        )
        total = r["total"]
        self.assertEqual(total["gap_hist"], {"1": 134, "2": 11, "3": 2})
        self.assertEqual(total["recovery_excess_hist"]["0"], 20)
        self.assertEqual(total["features"]["ma15"], 3)
        self.assertEqual(total["features"]["response_includes_pivot"], 4)
        self.assertEqual(total["features"]["response_after_confirmation"], 0)
        rows, dates = _read(root / "contacts.csv"), _read(root / "sessions.csv")
        self.assertTrue(all("net" not in x and "entry" not in x for x in rows))
        rows[0]["reserved"] = 1 - rows[0]["reserved"]
        with self.assertRaisesRegex(ValueError, "reservation"):
            _validate(rows, dates, *_prior(prior))


if __name__ == "__main__":
    unittest.main()
