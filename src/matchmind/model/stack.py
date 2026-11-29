"""MatchMind S+ combination at inference (numpy only).

Weights live in weights.json, fit on data dated 1/7/2021 to 1/2/2026 and then
frozen. The holdout was not used to fit them.

Each source is turned into two log-ratios (home over draw, away over draw).
A multinomial logistic map with four features and three intercepts produces a
new home/draw/away vector that sums to 1.
"""
from __future__ import annotations

import json
import os

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))


def load_weights(path=None):
    return json.load(open(path or os.path.join(HERE, "weights.json"), encoding="utf-8"))


def _lr(P):
    P = np.clip(np.asarray(P, float), 1e-9, 1)
    return np.c_[np.log(P[:, 0] / P[:, 1]), np.log(P[:, 2] / P[:, 1])]


def combine(MM, SS, W):
    """MM, SS: (n, 3) home/draw/away probabilities. Returns (n, 3) S+ probabilities."""
    X = np.c_[_lr(np.atleast_2d(MM)), _lr(np.atleast_2d(SS))]
    Z = X @ np.asarray(W["coef"], float).T + np.asarray(W["intercept"], float)
    Z = np.exp(Z - Z.max(1, keepdims=True))
    return Z / Z.sum(1, keepdims=True)
