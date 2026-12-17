"""Frozen three-minute MNQ ridge forecast. See docs/forecast.md for the specification."""

from collections import deque
from dataclasses import dataclass
from math import fsum

WINDOW = 16
HORIZON = 3
THRESHOLD = 10
_RIDGE = 0.01
_VERSION = "mnq-ridge-3m-v1"
_SCALES = (32, 64, 96, 32 * 14 * 64)
_SIZE = len(_SCALES)
_MAX_TICKS = 2**47  # Leave room for sums of 16 half-tick midpoints in binary64.


def _bounded(value, limit):
    return type(value) in (int, float) and abs(value) <= limit


def _clip(value, limit):
    return max(-limit, min(value, limit))


def _features(p):
    """Return feature numerators for exactly 16 closes, oldest first."""
    last = _clip(p[-1] - p[-2], 32)
    previous = _clip(p[-2] - p[-6], 64)
    earlier = _clip(p[-6] - p[0], 96)
    # Keep the numerator of the displacement from the prior 14-close mean.
    displacement = 14 * p[-2] - sum(p[:14])
    reversal = last * min(abs(displacement), 14 * 64) if last * displacement < 0 else 0
    return last, previous, earlier, reversal


@dataclass(frozen=True, slots=True)
class Forecast:
    """Only the fitted coefficients are saved. The version fixes all other settings."""

    weights: tuple[float, ...]

    def __post_init__(self):
        # At the optimum, the penalty alone cannot exceed the loss at zero weights.
        limit = 2 * _MAX_TICKS / _RIDGE**0.5
        if (
            type(self.weights) is not tuple
            or len(self.weights) != _SIZE
            or not all(_bounded(w, limit) for w in self.weights)
        ):
            raise ValueError("expected four finite ridge coefficients within bounds")

    def to_dict(self) -> dict:
        return {"version": _VERSION, "weights": list(self.weights)}

    @classmethod
    def from_dict(cls, d: dict) -> "Forecast":
        if (
            type(d) is not dict
            or d.keys() != {"version", "weights"}
            or d["version"] != _VERSION
            or type(d["weights"]) is not list
        ):
            raise ValueError("invalid or unsupported MNQ forecast")
        return cls(tuple(d["weights"]))

    def signal(self) -> "ForecastSignal":
        """Create a fresh signal for one contiguous run of minute closes."""
        return ForecastSignal(self)


class ForecastSignal:
    def __init__(self, model: Forecast):
        self._model = model
        self._closes = deque(maxlen=WINDOW)

    def update(self, close_ticks: float) -> int:
        if not _bounded(close_ticks, _MAX_TICKS):
            self._closes.clear()
            raise ValueError("expected a finite minute close in ticks within bounds")
        self._closes.append(close_ticks)
        if len(self._closes) < WINDOW:
            return 0
        raw = _features(list(self._closes))
        prediction = fsum(w * (x / scale) for w, x, scale in zip(self._model.weights, raw, _SCALES))
        if prediction >= THRESHOLD:
            return 1
        if prediction <= -THRESHOLD:
            return -1
        return 0


def _solve(gram, rhs, count):
    # Scale the exact sums once. The eigenvalues of X'X/n + 0.01 I lie in
    # [0.01, 4.01], so the system is well conditioned even for constant prices.
    rows = []
    for i, scale in enumerate(_SCALES):
        row = [value / (count * scale * s) for value, s in zip(gram[i], _SCALES)]
        row[i] += _RIDGE
        row.append(rhs[i] / (count * scale))
        rows.append(row)

    # Gauss-Jordan elimination. Positive definiteness guarantees positive pivots.
    for i in range(_SIZE):
        pivot = rows[i][i]
        rows[i] = [v / pivot for v in rows[i]]
        for j in range(_SIZE):
            if j != i:
                factor = rows[j][i]
                rows[j] = [a - factor * b for a, b in zip(rows[j], rows[i])]
    return tuple(row[-1] for row in rows)


def fit(days: list[list[int]]) -> Forecast:
    """Fit on complete within-session windows. The caller checks minute continuity."""
    gram = [[0] * _SIZE for _ in range(_SIZE)]
    rhs = [0] * _SIZE
    count = 0
    for day in days:
        if any(type(p) is not int or abs(p) > _MAX_TICKS for p in day):
            raise ValueError("training closes must be integer ticks within bounds")
        for t in range(WINDOW - 1, len(day) - HORIZON):
            raw = _features(day[t + 1 - WINDOW : t + 1])
            target = day[t + HORIZON] - day[t]
            for i, x in enumerate(raw):
                rhs[i] += x * target
                for j, z in enumerate(raw):
                    gram[i][j] += x * z
            count += 1
    if not count:
        raise ValueError("no complete training windows with three-minute outcomes")
    return Forecast(_solve(gram, rhs, count))
