"""Scoring and the pre-registered holdout window for MatchMind S+.

Log loss and Brier are computed per match, then averaged. Missing values stay
NaN and are never filled with 0. The paired bootstrap resamples matchdays, not
individual matches, so a packed Saturday is one unit.

The holdout window was frozen on 15/11/2026. Dates run from HOLDOUT_START
inclusive to HOLDOUT_END_EXCLUSIVE exclusive, which is 1/2/2026 to
15/11/2026 inclusive. Do not tune on this window.
"""
from __future__ import annotations

import numpy as np

# Frozen 15/11/2026. The exclusive end is 16/11/2026, so 15/11/2026 is included.
HOLDOUT_START = "2026-02-01"
HOLDOUT_END_EXCLUSIVE = "2026-11-16"
LAST_HOLDOUT_DATE = "2026-11-15"
SEED = 16648


def ll3(P, y):
    """Per-row multiclass log loss, clipped at 1e-12."""
    P = np.asarray(P, float)
    y = np.asarray(y, int)
    return -np.log(np.clip(P[np.arange(len(y)), y], 1e-12, 1))


def brier3(P, y):
    """Per-row three-class Brier score (range 0 to 2)."""
    P = np.asarray(P, float)
    y = np.asarray(y, int)
    Y = np.eye(3)[y]
    return ((P - Y) ** 2).sum(1)


def ece10(p, y):
    """Equal-width 10-bin expected calibration error for a binary event."""
    p = np.asarray(p, float)
    y = np.asarray(y, float)
    b = np.clip((p * 10).astype(int), 0, 9)
    e = 0.0
    for k in range(10):
        m = b == k
        if m.any():
            e += m.mean() * abs(p[m].mean() - y[m].mean())
    return float(e)


def ece10_3(P, y):
    """Mean ECE10 over the three 1X2 outcomes, one versus rest."""
    P = np.asarray(P, float)
    y = np.asarray(y, int)
    return float(np.mean([ece10(P[:, k], (y == k).astype(int)) for k in range(3)]))


def boot_diff(a, b, groups, n=1000, seed=SEED):
    """Paired matchday bootstrap of mean(a - b). Returns the mean and a 95% CI."""
    rng = np.random.default_rng(seed)
    d = np.asarray(a, float) - np.asarray(b, float)
    # Factorize without pandas: stable codes for whatever group labels arrive.
    _, g = np.unique(np.asarray(groups), return_inverse=True)
    G = int(g.max()) + 1
    s = np.bincount(g, weights=d, minlength=G)
    c = np.bincount(g, minlength=G)
    idx = rng.integers(0, G, size=(n, G))
    bs = s[idx].sum(1) / c[idx].sum(1)
    return float(d.mean()), float(np.percentile(bs, 2.5)), float(np.percentile(bs, 97.5))


def promotes(mean_and_ci):
    """True when the 95% CI upper bound of (candidate - S+) log loss is below 0."""
    _mean, _lo, hi = mean_and_ci
    return hi < 0
