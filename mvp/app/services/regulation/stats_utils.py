"""Pure-stdlib statistical helpers shared by all regulation detectors.

No numpy/scipy available in this env, so we implement the small set of
primitives we need (mean, stdev, percentile, z-score, IQR outlier) on plain
Python lists. Input lists are expected to be non-empty; callers guard empties.
"""
from __future__ import annotations

import statistics


def mean(xs: list[float]) -> float:
    return statistics.fmean(xs) if xs else 0.0


def stdev(xs: list[float]) -> float:
    return statistics.pstdev(xs) if len(xs) > 1 else 0.0


def percentile(xs: list[float], p: float) -> float:
    """Linear-interpolation percentile (numpy-style), p in [0,100]."""
    if not xs:
        return 0.0
    s = sorted(xs)
    if len(s) == 1:
        return s[0]
    k = (len(s) - 1) * (p / 100.0)
    lo = int(k)
    hi = min(lo + 1, len(s) - 1)
    frac = k - lo
    return s[lo] + (s[hi] - s[lo]) * frac


def zscore(value: float, xs: list[float]) -> float:
    sd = stdev(xs)
    if sd == 0:
        return 0.0
    return (value - mean(xs)) / sd


def is_outlier_iqr(value: float, xs: list[float], k: float = 1.5) -> bool:
    """Tukey fence: value > Q3 + k*IQR or < Q1 - k*IQR."""
    if len(xs) < 4:
        return False
    q1 = percentile(xs, 25)
    q3 = percentile(xs, 75)
    iqr = q3 - q1
    return value > q3 + k * iqr or value < q1 - k * iqr


def risk_from_z(z: float, scale: float = 22.0) -> float:
    """Map a z-score magnitude to a 0-100 risk score (saturating)."""
    import math
    return round(min(100.0, scale * (1 - math.exp(-0.45 * abs(z)))), 1)


def severity_from_score(score: float) -> str:
    if score >= 70:
        return "high"
    if score >= 40:
        return "medium"
    return "low"
