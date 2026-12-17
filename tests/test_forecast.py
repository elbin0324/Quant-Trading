import json
import unittest
from dataclasses import FrozenInstanceError
from itertools import accumulate
from random import Random

from quant.forecast import Forecast, fit


def decisions(model, prices):
    signal = model.signal()
    return [signal.update(price) for price in prices]


class ForecastTests(unittest.TestCase):
    def test_target_is_three_minute_change_within_one_day(self):
        # Exactly one row with only the most recent return feature active.
        day = [100] * 15 + [132, 51, 88, 152]
        model = fit([day])
        self.assertAlmostEqual(model.weights[0], 20 / 1.01)
        self.assertEqual(model.weights[1:], (0, 0, 0))
        self.assertEqual(fit([day[:18], day, day[-10:]]), model)
        self.assertEqual(fit([day, day]), model)
        for days in ([], [day[:18], day[1:]]):
            with self.assertRaises(ValueError):
                fit(days)

    def test_matches_ridge_normal_equations_on_overlapping_windows(self):
        rng = Random(382)
        days = [
            list(accumulate((rng.randint(-55, 55) for _ in range(length)), initial=50000))
            for length in (80, 210)
        ]
        weights = fit(days).weights

        def clip(x):
            return max(-1, min(x, 1))

        gradients = [0.0] * 4
        count = 0
        for p in days:
            for t in range(15, len(p) - 3):
                a = clip((p[t] - p[t - 1]) / 32)
                b = clip((p[t - 1] - p[t - 5]) / 64)
                c = clip((p[t - 5] - p[t - 15]) / 96)
                offset = p[t - 1] - sum(p[t - 15 : t - 1]) / 14
                d = a * abs(clip(offset / 64)) if a * offset < 0 else 0
                x = (a, b, c, d)
                residual = sum(w * v for w, v in zip(weights, x)) - (p[t + 3] - p[t])
                for i, v in enumerate(x):
                    gradients[i] += v * residual
                count += 1
        for gradient, coefficient in zip(gradients, weights):
            self.assertAlmostEqual(gradient / count + 0.01 * coefficient, 0, places=10)

    def test_flat_and_collinear_inputs_and_reflected_prices(self):
        constant = [1234] * 90
        self.assertEqual(fit([constant]).weights, (0, 0, 0, 0))
        rising = list(range(1000, 1800, 8))
        falling = [4000 - p for p in rising]
        model = fit([rising])
        self.assertEqual(model, fit([falling]))
        self.assertEqual(decisions(model, rising), [0] * 15 + [1] * 85)
        self.assertEqual(decisions(model, falling), [0] * 15 + [-1] * 85)
        self.assertEqual(decisions(model, constant), [0] * len(constant))

    def test_signed_threshold_clipping_and_half_ticks(self):
        model = Forecast((16, 0, 0, 0))
        for change, side in ((20, 1), (-20, -1), (19.5, 0), (-19.5, 0)):
            self.assertEqual(decisions(model, [100] * 15 + [100 + change])[-1], side)
        self.assertEqual(decisions(Forecast((9, 0, 0, 0)), [100] * 15 + [999])[-1], 0)

    def test_reversal_requires_move_toward_earlier_mean(self):
        model = Forecast((0, 0, 0, 40))
        for prices, side in (([132, 116], -1), ([68, 84], 1), ([132, 117], 0), ([132, 148], 0)):
            self.assertEqual(decisions(model, [100] * 14 + prices)[-1], side)

    def test_serialized_model_is_frozen_and_signals_are_independent(self):
        day = list(range(1000, 1800, 8))
        model = fit([day])
        saved = json.loads(json.dumps(model.to_dict(), allow_nan=False))
        restored = Forecast.from_dict(saved)
        saved["weights"][0] = 999
        self.assertEqual(model, restored)
        self.assertEqual(decisions(model, day), decisions(restored, day))
        with self.assertRaises(FrozenInstanceError):
            restored.weights = ()
        first = restored.signal()
        for close in day[:15]:
            self.assertEqual(first.update(close), 0)
        second = restored.signal()
        self.assertEqual(second.update(day[15]), 0)
        self.assertEqual(first.update(day[15]), 1)

    def test_rejects_invalid_models_and_closes(self):
        model = Forecast((16, 0, 0, 0))
        saved = model.to_dict()
        invalid = [
            None,
            {},
            dict(saved, version="other"),
            dict(saved, threshold=3),
            dict(saved, weights=[0] * 3),
            dict(saved, weights=[0] * 5),
            dict(saved, weights="1234"),
        ]
        for value in (True, "5", None, float("nan"), float("inf"), -float("inf"), 10**500):
            invalid.append(dict(saved, weights=[0, 0, value, 0]))
            signal = model.signal()
            for _ in range(15):
                signal.update(100)
            with self.assertRaises(ValueError):
                signal.update(value)
            self.assertEqual(signal.update(120), 0)
            with self.assertRaises(ValueError):
                fit([[100] * 18 + [value]])
        with self.assertRaises(ValueError):
            fit([[100] * 18 + [100.5]])
        for data in invalid:
            with self.subTest(data=data), self.assertRaises(ValueError):
                Forecast.from_dict(data)
