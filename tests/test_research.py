import io
import json
import tempfile
from contextlib import redirect_stdout
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest import TestCase, skipUnless
from unittest.mock import patch

from quant.__main__ import main
from quant.model import Trade
from quant.research import bootstrap, metrics, validate

try:
    import numpy as np

    from quant.diagnostics import Calibration, costs
    from quant.seconds import BASE, features, markouts, simulate, training_rows
except ImportError:
    np = None


class Research(TestCase):
    def test_summary_and_interval(self):
        t = datetime(2024, 1, 2, 16, tzinfo=UTC)
        sample = [
            Trade(t, t, t, side, 500, 500 + difference, "timeout", 122)
            for side, difference in [(1, 6), (-1, 7), (1, 4)]
        ]
        summary = metrics(sample)
        self.assertEqual((summary["wins"], summary["net"], summary["drawdown"]), (2, -216, 472))
        self.assertEqual(bootstrap([-300] * 10, draws=100), [-300, -300])

    def test_chronological_selection(self):
        start = datetime(2024, 1, 2, tzinfo=UTC).date()
        dates = [start + timedelta(days=i) for i in range(42)]
        with (
            patch("quant.research._fit") as fit,
            patch("quant.research._test", return_value=[]) as run,
        ):
            winner, _, folds = validate(dict.fromkeys(reversed(dates)), None)
        self.assertEqual(winner, "reversal")
        self.assertEqual(len(folds), 3)
        for i, call in enumerate(fit.call_args_list):
            train = list(call.args[0])
            test = list(run.call_args_list[i * 2].args[0])
            self.assertEqual(train, dates[: 21 + 7 * i])
            self.assertEqual(test, dates[21 + 7 * i : 28 + 7 * i])
            self.assertLess(max(train), min(test))

    def test_offline_replay_reproduces_demo(self):
        with tempfile.TemporaryDirectory() as directory, redirect_stdout(io.StringIO()):
            folder = Path(directory)
            a, b = folder / "demo", folder / "replay"
            self.assertEqual(main(["demo", "--out", str(a)]), 0)
            self.assertEqual(main(["replay", str(a / "quotes.csv"), "--out", str(b)]), 0)
            self.assertEqual((a / "trades.csv").read_bytes(), (b / "trades.csv").read_bytes())
            r = json.loads((a / "results.json").read_text())
            self.assertEqual(r["summary"]["net"], sum(r["daily"].values()))
            self.assertNotIn("__PAYLOAD__", (a / "report.html").read_text())


@skipUnless(np is not None, "optional research dependencies")
class Seconds(TestCase):
    def setUp(self):
        self.t = np.arange(34200, 34800, 3)
        self.p = 80000 + np.arange(len(self.t))
        self.day = "2024-01-02"

    def test_future_labels_do_not_enter_features(self):
        i, x = features(self.t, self.p)
        altered = self.p.copy()
        altered[i[0] + 1 :] += 200
        _, changed = features(self.t, altered)
        np.testing.assert_array_equal(x[0], changed[0])
        rows, y = markouts(self.t, self.p, i)
        self.assertTrue((y == 20).all())
        self.assertLess(len(rows), len(i))
        self.assertEqual(training_rows(self.t, self.p)[0].shape[0], len(rows))

    def test_gap_resets_lookback_and_label(self):
        t = self.t.copy()
        t[110:] += 10
        rows, _ = features(t, self.p)
        self.assertTrue(all(i < 110 or i >= 150 for i in rows))
        eligible, _ = markouts(t, self.p, np.array([101, 161]))
        self.assertEqual(eligible.tolist(), [1])

    def test_friction_and_delay(self):
        trades, _ = simulate(self.day, self.t, self.p, np.array([2]), np.array([9.0]))
        t = trades[0]
        self.assertEqual(t.seconds, 60)
        self.assertEqual(t.net_cents, 20 * 50 - 322)
        self.assertEqual((t.entry_ts - t.signal_ts).total_seconds(), 3)
        self.assertEqual(costs([self.day], trades, BASE)["before_costs_cents"], 1000)

    def test_late_stop_cannot_postpone_scheduled_exit(self):
        t = np.arange(34200, 34300)
        p = np.full_like(t, 80000)
        p[62:] -= 60
        trades, _ = simulate(self.day, t, p, np.array([0]), np.array([8]))
        self.assertEqual(trades[0].seconds, 60)
        self.assertEqual(trades[0].reason, "timeout")

    def test_gaps_and_unresolved_exposure(self):
        t = self.t.copy()
        t[8:] += 6
        trades, audit = simulate(self.day, t, self.p, np.array([0, 60]), np.array([9.0, 9.0]))
        self.assertEqual(len(trades), 1)
        self.assertEqual(audit["exposed_gaps"], 1)
        with self.assertRaisesRegex(ValueError, "Unresolved"):
            simulate(self.day, self.t, self.p, np.array([190]), np.array([9.0]))

    def test_calibration_uses_direction(self):
        cal = Calibration()
        for _ in range(5):
            cal.add(np.array([1.5, -1.5]), np.array([3, -2]))
        r = cal.summary()["bins"]["[1,2)"]
        self.assertEqual(r["mean_directional_move"], 2.5)
        self.assertEqual(r["interval"], [2.5, 2.5])
