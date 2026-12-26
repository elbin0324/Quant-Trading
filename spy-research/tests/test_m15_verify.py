"""Exact synthetic cases for the offline V15 verifier. No extra dependencies."""

import gzip
import json
import tempfile
import unittest
from collections import defaultdict
from pathlib import Path

from quant import m15_verify as v
from quant import m15_verify_archive as old


class Integrity(unittest.TestCase):
    def test_manifest_and_nonfinite_table(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            name = "x.csv.gz"
            with gzip.open(folder / name, "wt") as stream:
                stream.write("date,v\n2026-01-05,NaN\n")
            index = {name: v.file_hash(folder, name)}
            (folder / "sha256.json").write_text(json.dumps(index))
            self.assertEqual(v.manifest(folder, {name}, all_files=True), index)
            with self.assertRaisesRegex(ValueError, "Nonfinite"):
                list(v.records(folder, "x"))
            (folder / name).write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "x.csv"):
                v.manifest(folder, {name}, all_files=True)

    def test_decision_clock_and_prices(self):
        prices = defaultdict(dict)
        v.stamp(prices, "2026-01-05", 100, 5000)
        with self.assertRaisesRegex(ValueError, "inconsistent"):
            v.stamp(prices, "2026-01-05", 100, 5000.25)
        self.assertEqual(v.gate(-3.72, 1), 0)
        self.assertEqual(v.gate(-3.73, -1), 1)
        self.assertEqual(v.accuracy(1, 0.5), 0.5)

    def test_two_period_outcomes_include_same_mark_charge(self):
        r = dict(
            date="2026-01-05",
            d=1,
            stage=1,
            visit_s=100,
            trigger=100,
            visit=5000,
            mark=5000,
            rule=1,
            confirmed=1,
            n_reason="time",
            n_entry_s=106,
            n_entry=5000,
            n_split_s=106,
            n_split=5000,
            n_split_reason="time",
            n_split_low=5000,
            n_split_high=5000,
            n_exit_s=700,
            n_exit=5001,
            n_wait=1,
        )
        pair, hindsight = v.timed_path(r, "n_", 6, 3.72, defaultdict(dict))
        self.assertEqual(pair["early_follow_net"], -3.72)
        self.assertAlmostEqual(hindsight["actual_net"], 1.28)
        with self.assertRaisesRegex(ValueError, "contact delay"):
            v.timed_path(dict(r, n_entry_s=105), "n_", 6, 3.72, defaultdict(dict))

    def test_censoring_does_not_remove_executable_gap(self):
        r = dict(
            s=100,
            d=-1,
            level=5000,
            trigger=701,
            rule=1,
            n_split_reason="time",
            n_split=4999,
            n_entry=5000,
            z_split_reason="cancel",
            z_split=None,
            z_entry=None,
        )
        y = v.labels(r, 2, 0.375)
        self.assertEqual(y["q_result"], "expiry")
        self.assertEqual(y["q"], 0.75)
        self.assertEqual(y["z_gross"], 0)
        gap = v.labels(dict(r, n_split_reason="gap"), 2, 0.375)
        self.assertIsNone(gap["q"])
        self.assertEqual(gap["n_gross"], 5)
        self.assertEqual(v.labels(dict(r, trigger=700), 2, 0.375)["q_result"], "reject")

    def test_optimum_prior_row_and_perturbed_coefficient(self):
        n = len(v.TERMS)
        # A row with q equal to p0 and zero dollar target gives four zero vectors.
        data = [("2020-02-03", [1] + [0] * (n - 1), 0.375, 0, dict(q=0.375, bound_gross=0))]
        coef = {k: [0] * n for k in ("hit", "direct", "paired_bound", "paired_direct")}
        fit = dict(
            coef=coef,
            terms=v.TERMS,
            n=1,
            n_direct=1,
            n_bounded=1,
            n_paired=1,
            penalty=1600,
            logit_penalty=400,
            first="2020-02-03",
            latest="2020-02-03",
        )
        self.assertEqual(v.optimum(fit, data, [0] * 4), 0)
        with self.assertRaisesRegex(ValueError, "penalized"):
            v.optimum(fit, data, [0, 0, 0, 0.1])
        coef["direct"][0] = 1e-4
        with self.assertRaisesRegex(ValueError, "penalized"):
            v.optimum(fit, data, [0] * 4)

    def test_interruption_clock_and_funded_approval(self):
        day = "2026-01-05"

        def offer(t):
            return dict(
                date=day,
                s=t - 10,
                d=1,
                stage=1,
                trigger=t,
                best_side=1,
                v14_side=1,
                signed_r=0.1,
                pts=10,
                n_long_net=1,
                n_long_reason="gap",
            )

        a, b, c = map(offer, [100, 150, 200])
        offers = {v.key(r): r for r in (a, b, c)}
        orders = {v.key(a): dict(reason="gap", exit_s=200, net=1)}
        data = old.routed(offers, {("v14", "normal", "model"): orders}, "v14", "normal")
        self.assertEqual([row[0] for row in data.values()], ["filled", "occupied", "halt"])

    def test_resampling_includes_empty_months(self):
        self.assertTrue(all(len(row) == 24 for row in old.samples(24, 3)))
        sample = old.resample({"2025-01": 3}, {"2025-01": 2}, "2025")
        self.assertTrue(0 < len(sample) < 5000)
        self.assertEqual(old.limits(sample), [1.5, 1.5])
