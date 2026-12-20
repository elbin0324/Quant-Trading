"""Three fixed predictors for the exploratory event-only continuation test."""

import numpy as np
import pandas as pd

from .m12_context import OPEN

FEATURES = ("aligned_drift", "aligned_breadth", "acceptance")
_INPUTS = ("trigger", "f_rule", "f_night", "f_cash", "f_breadth", "f_acceptance")


def features(frame):
    """Align market returns with the observed reaction. Only V14 events qualify."""
    values = frame.loc[:, _INPUTS].to_numpy(float)
    t, rule, night, cash, breadth, signed_acceptance = values.T
    if (
        not np.isfinite(values).all()
        or not np.isin(rule, [-1, 1]).all()
        or (t < 0).any()
        or (t >= 82800).any()
        or (t != np.floor(t)).any()
        or (abs(values[:, 2:]) > 4).any()
    ):
        raise ValueError("Expected V14 event clocks, reaction signs and bounded predictors")
    return pd.DataFrame(
        {
            "aligned_drift": rule * np.where(t < OPEN, night, cash),
            "aligned_breadth": rule * breadth,
            "acceptance": abs(signed_acceptance),
        },
        columns=FEATURES,
        index=frame.index,
    )
