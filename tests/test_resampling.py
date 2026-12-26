import math
import random
from statistics import quantiles

import pytest

from quant_trading.resampling import paired_spread


@pytest.mark.parametrize(("sessions", "block"), [(252, 21), (257, 20), (300, 60), (370, 5)])
def test_matches_literal_circular_blocks_and_partial_tail(sessions, block):
    rng = random.Random(23)
    a = [rng.uniform(-0.04, 0.04) for _ in range(sessions)]
    b = [rng.uniform(-0.03, 0.03) for _ in range(sessions)]
    result = paired_spread(a, b, block=block, draws=200, seed=99)
    assert result == paired_spread(a, b, block=block, draws=200, seed=99)

    def annual(path, indices):
        return math.prod(1 + path[i] for i in indices) ** (252 / sessions) - 1

    expected = annual(a, range(sessions)) - annual(b, range(sessions))
    assert result.annualized_gap == pytest.approx(expected, abs=1e-12)
    sampler = random.Random(99)
    spreads = []
    for _ in range(200):
        indices = []
        while len(indices) < sessions:
            start = sampler.randrange(sessions)
            indices.extend((start + offset) % sessions for offset in range(block))
        indices = indices[:sessions]
        spreads.append(annual(a, indices) - annual(b, indices))
    cuts = quantiles(spreads, n=40, method="inclusive")
    assert (result.lower, result.median, result.upper) == pytest.approx(
        (cuts[0], cuts[19], cuts[-1]), abs=1e-12
    )


def test_shared_noise_cancels_for_identical_portfolios():
    rng = random.Random(2)
    same = [rng.uniform(-0.1, 0.1) for _ in range(333)]
    result = paired_spread(same, same)
    assert result.annualized_gap == result.lower == result.median == result.upper == 0


def test_permuting_portfolios_flips_gap_and_bounds():
    a = [0.015, -0.01, 0.008, -0.004] * 75
    b = [0.007, -0.003, 0.003, -0.001] * 75
    original = paired_spread(a, b)
    swapped = paired_spread(b, a)
    assert swapped.annualized_gap == pytest.approx(-original.annualized_gap)
    assert swapped.lower == pytest.approx(-original.upper)
    assert swapped.upper == pytest.approx(-original.lower)


def test_reject_invalid_returns_and_skip_short_histories():
    path = [0.01] * 300
    assert paired_spread(path[:251], path[:251]) is None
    assert paired_spread(path, path, block=151) is None
    with pytest.raises(ValueError, match="lengths"):
        paired_spread(path, path[1:])
    with pytest.raises(ValueError, match="block"):
        paired_spread(path, path, block=0)
    with pytest.raises(ValueError, match="draws"):
        paired_spread(path, path, draws=1)
    for value in (-1, -2, float("nan"), float("inf")):
        with pytest.raises(ValueError, match="finite"):
            paired_spread(path, [value] + path[1:])
