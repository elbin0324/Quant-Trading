"""Check that replacing only direction can change later account availability."""

import json
import tempfile
import unittest
from importlib.util import find_spec
from pathlib import Path

RESEARCH = all(find_spec(k) for k in ("numpy", "pandas"))
if RESEARCH:
    import numpy as np
    import pandas as pd

    from quant import m13_account as account
    from tools import m13_prior_study as study

DAYS = ["2025-01-02", "2025-02-03", "2025-03-03"]


def offer(day, s, long, short, side=1, active=True):
    d = -1 if day else 1
    row = dict(
        date=DAYS[day],
        s=s,
        trigger=s + 30,
        stage=1,
        d=d,
        kind="break",
        rule=d,
        pts=8,
        best_side=side,
        p_long=side,
        p_short=-side,
        p_follow=0.625 if d == side else 0.375,
        edge_r=0.2 if active else 0.01,
        v13_side=side if active else 0,
    )
    for prefix, delay, fee in (("n_", 6, 3.72), ("z_", 12, 6.22)):
        row[prefix + "entry_s"] = s + 30 + delay
        row[prefix + "entry"] = 3000
        for key, sign, pnl in (("long_", 1, long), ("short_", -1, short)):
            fields = dict(
                exit_s=s + (90 if pnl < 0 else 1000),
                exit=3000 + sign * pnl / 5,
                gross=pnl,
                net=round(pnl - fee, 2),
                reason="time" if pnl > 0 else "gap" if pnl == 0 else "stop",
                low=min(0, pnl),
                high=max(0, pnl),
                intra_drawdown=max(0, -pnl),
            )
            row.update({prefix + key + k: v for k, v in fields.items()})
    return row


@unittest.skipUnless(RESEARCH, "research dependencies")
class PriorStudy(unittest.TestCase):
    def setUp(self):
        self.offers = pd.DataFrame(
            [
                offer(0, 2000, 20, -10),
                offer(0, 2100, 25, -5),
                offer(0, 5000, 1000, -50, active=False),
                offer(1, 2000, 10, -10, side=-1),
                offer(1, 2100, 5, -15),
            ]
        )
        self.prior = self.offers[study.ID].assign(
            prior_long=[0.125, 0.375, 0.5, 0.875, 0.5],
            blend_long=[0.375, 0.5, 0.5625, 0.625, 0.5625],
            prior_side=[-1, 1, 1, 1, 1],
        )
        self.ledger = pd.concat(
            [account.route(self.offers, "model", scenario) for scenario in ("normal", "both")]
        )

    def test_matched_stops_and_newly_available_entries(self):
        result, book = study.study(self.offers, self.ledger, self.prior.iloc[::-1], DAYS)
        json.dumps(result, allow_nan=False)
        self.assertTrue(book.policy.eq("model").all())
        self.assertEqual(list(book.s), [2000, 2100, 2000] * 2)
        self.assertEqual(list(book.side), [-1, 1, 1] * 2)
        for scenario in ("normal", "both"):
            all_days = result["fixed"][scenario]["all"]
            self.assertEqual(all_days["active"]["n"], 4)
            fixed = all_days["fills"]
            self.assertEqual(fixed["n"], 3)
            self.assertEqual(fixed["changed"], 2)
            self.assertEqual(fixed["improved"], 1)
            self.assertEqual(fixed["worsened"], 1)
            self.assertAlmostEqual(fixed["vs_primary"], -10 / 3)
            self.assertEqual(fixed["switched"]["vs_primary"], -5)
            self.assertEqual(fixed["switched"]["vs_primary_ci"], [-30, 20])
            change = result["rerouted"][scenario]["all"]
            self.assertEqual(change["shared_change"], -10)
            self.assertEqual((change["omitted"], change["added"]), (1, 1))
            self.assertEqual(change["total_change"], 10)
            self.assertAlmostEqual(change["daily"]["vs_primary"], 10 / 3)
            self.assertEqual(result["accounts"][scenario]["activity"]["hist"], [1, 1, 1, 0, 0])

    def test_unresolved_opposite_side_stays_missing(self):
        a = self.offers.copy()
        a.loc[0, ["n_short_net", "n_short_gross"]] = np.nan
        a.loc[0, "n_short_reason"] = "unresolved"
        result, _ = study.study(a, self.ledger, self.prior, DAYS)
        pairs = result["fixed"]["normal"]["all"]["fills"]
        self.assertEqual((pairs["n"], pairs["unpaired"]), (2, 1))
        self.assertEqual(pairs["switched"]["vs_primary"], 20)
        self.assertEqual(result["accounts"]["normal"]["unresolved"], 1)
        self.assertFalse(result["verdict"]["economics"]["normal"]["complete"])

    def test_duplicate_missing_and_corrupt_forecasts_fail(self):
        with self.assertRaisesRegex(ValueError, "market forecast"):
            study.join(self.offers, self.prior.iloc[1:])
        with self.assertRaises(pd.errors.MergeError):
            study.join(self.offers, pd.concat([self.prior, self.prior]))
        with self.assertRaisesRegex(ValueError, "blend"):
            study.join(self.offers, self.prior.assign(blend_long=0.5))
        with self.assertRaisesRegex(ValueError, "side"):
            study.join(self.offers, self.prior.assign(prior_side=[-1, -1, 1, 1, 1]))

    def test_public_replay_writes_only_the_exploratory_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ("offers", "ledger", "prior"):
                getattr(self, name).to_csv(root / (name + ".csv.gz"), index=False)
            (root / "summary.json").write_text(json.dumps(dict(days=DAYS)))
            old = {p: p.read_bytes() for p in root.iterdir()}
            result = study.write(root)
            self.assertEqual(json.loads((root / "prior-study.json").read_text()), result)
            self.assertEqual(len(pd.read_csv(root / "prior-ledger.csv.gz")), 6)
            self.assertTrue(all(p.read_bytes() == data for p, data in old.items()))
