"""Paired circular block bootstrap of observed net returns."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from itertools import accumulate
from math import expm1, fsum, isfinite, log1p
from random import Random
from statistics import quantiles

from .metrics import SESSIONS


@dataclass(frozen=True, slots=True)
class ReturnSpread:
    block: int
    draws: int
    seed: int
    annualized_gap: float
    lower: float
    median: float
    upper: float


def paired_spread(
    strategy: Sequence[float],
    benchmark: Sequence[float],
    *,
    block: int = 20,
    draws: int = 2000,
    seed: int = 42,
) -> ReturnSpread | None:
    """Resample contiguous, paired observations with replacement.

    Each draw has exactly the original length. Block starts are uniform across
    all sessions, wrapping at the end to give each date equal expected weight.
    The statistic is the difference of the two geometric annualized returns.
    """
    n = len(strategy)
    if n != len(benchmark):
        raise ValueError("paired returns must have equal lengths")
    if block < 1 or draws < 40:
        raise ValueError("use a positive block length and at least 40 draws")
    if n < SESSIONS or n < 2 * block:
        return None
    if any(not isfinite(r) or r <= -1 for path in (strategy, benchmark) for r in path):
        raise ValueError("return observations must be finite and greater than -100%")
    left = [log1p(r) for r in strategy]
    right = [log1p(r) for r in benchmark]
    scale = SESSIONS / n
    observed = expm1(fsum(left) * scale) - expm1(fsum(right) * scale)
    # Prefix sums make each selected block an O(1) lookup even for long histories.
    x = list(accumulate(left + left[: block - 1], initial=0.0))
    y = list(accumulate(right + right[: block - 1], initial=0.0))
    full_blocks, tail = divmod(n, block)
    sums = [(x[i + block] - x[i], y[i + block] - y[i]) for i in range(n)]
    rng = Random(seed)
    spreads = []
    for _ in range(draws):
        a = b = 0.0
        for _ in range(full_blocks):
            dx, dy = sums[rng.randrange(n)]
            a += dx
            b += dy
        if tail:
            start = rng.randrange(n)
            a += x[start + tail] - x[start]
            b += y[start + tail] - y[start]
        spreads.append(expm1(a * scale) - expm1(b * scale))
    cutoffs = quantiles(spreads, n=40, method="inclusive")
    return ReturnSpread(block, draws, seed, observed, cutoffs[0], cutoffs[19], cutoffs[-1])
