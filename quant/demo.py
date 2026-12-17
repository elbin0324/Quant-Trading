"""Repeatable artificial data to exercise execution, with no empirical claims."""

from datetime import UTC, datetime, timedelta
from random import Random

from .quotes import Quote


def synthetic(seed=17, seconds=3600):
    rng = Random(seed)
    start = datetime(2026, 10, 5, 14, tzinfo=UTC)
    fair = 80000.0
    for i in range(4 * seconds):
        if i % 200 == 0:
            drift = rng.choice([-0.18, -0.09, 0.0, 0.09, 0.18])
        fair += drift + rng.gauss(0, 0.86)
        spread = rng.choices([1, 2, 3], [88, 10, 2])[0]
        bid = round(fair - spread / 2)
        support = round(drift * 10)
        yield Quote(
            start + timedelta(milliseconds=i * 250),
            bid,
            bid + spread,
            rng.randint(3, 15) + support,
            rng.randint(3, 15) - support,
        )
