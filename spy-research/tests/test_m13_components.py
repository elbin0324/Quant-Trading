"""Hand checks of diagnostic loss weighting, paired exclusions and historical references."""

import json
import unittest
from importlib.util import find_spec

RESEARCH = all(find_spec(k) for k in ("numpy", "pandas"))
if RESEARCH:
    import numpy as np
    import pandas as pd

    from tools import m13_components as m


def sample():
    # D is +1, -0.5, zero, unknown. The sign is relative to d, not always long.
    days = ["2025-01-02", "2025-02-03", "2026-01-02", "2026-02-03"]
    offers = pd.DataFrame(
        dict(
            date=days,
            s=12,
            d=[1, -1, 1, 1],
            stage=1,
            trigger=26,
            pts=[10, 20, 10, 10],
            v13_side=[1, -1, 0, 1],
            p_follow=[0.75, 0.75, 0.99, 0.01],
            mag_r=[0.75, 0.5, 0.25, 99],
            common_r=[0.1, 0.0, 0.0, 99],
            n_long_net=[56.28, 46.28, 0, 1],
            n_short_net=[-43.72, -53.72, 0, np.nan],
        )
    )
    fits = {
        str(y): dict(
            cutoff=f"{y - 1}-10-01",
            latest=f"{y - 1}-09-30",
            n=10,
            contrast_mass_r=v,
        )
        for y, v in [(2025, 5), (2026, 6)]
    }
    return offers, fits, days


@unittest.skipUnless(RESEARCH, "research dependencies")
class ComponentLosses(unittest.TestCase):
    def test_paired_weighted_log_loss_and_constant_benchmarks(self):
        result = m.components(*sample())
        json.dumps(result, allow_nan=False)
        self.assertEqual(result["training_magnitude"], {"2025": 0.5, "2026": 0.6})
        all_rows = result["periods"]["all"]["all"]
        self.assertEqual((all_rows["n"], all_rows["unresolved"]), (4, 1))
        p = all_rows["direction_log_loss"]
        self.assertEqual(p["n"], 2)
        self.assertAlmostEqual(p["model"], -(2 * np.log(0.75) + np.log(0.25)) / 3)
        self.assertAlmostEqual(p["difference"], p["model"] - np.log(2))
        self.assertEqual(all_rows["magnitude_mse"]["n"], 3)
        self.assertAlmostEqual(all_rows["magnitude_mse"]["constant"], (0.5**2 + 0.6**2) / 3)
        self.assertAlmostEqual(all_rows["magnitude_mse"]["model"], 2 * 0.25**2 / 3)
        common = all_rows["common_mse"]
        self.assertAlmostEqual(common["model"], (0.1**2 + (3.72 / 50) ** 2) / 3)
        self.assertAlmostEqual(common["difference"], -0.01)
        active = result["periods"]["all"]["active"]
        self.assertEqual(active["n"], 3)
        self.assertAlmostEqual(active["signed_mse"]["model"], (0.625**2 + 0.75**2) / 2)
        self.assertAlmostEqual(active["signed_mse"]["constant"], (1 + 0.5**2) / 2)
        ties = result["periods"]["2026"]["all"]
        self.assertIsNone(ties["direction_log_loss"]["model"])
        self.assertIsNone(ties["common_mse"]["model_ci"])

    def test_invalid_forecasts_and_leaked_baseline_raise(self):
        offers, fits, days = sample()
        for panel in (
            offers.assign(p_follow=1.01),
            offers.assign(mag_r=-0.1),
            offers.assign(pts=0),
            pd.concat([offers, offers]),
        ):
            with self.assertRaises(ValueError):
                m.components(panel, fits, days)
        fits["2025"]["latest"] = "2024-10-01"
        with self.assertRaises(ValueError):
            m.components(offers, fits, days)
