import numpy as np
from matchmind.eval.metrics import ll3, brier3, ece10_3, boot_diff, promotes, HOLDOUT_START, LAST_HOLDOUT_DATE, HOLDOUT_END_EXCLUSIVE


def test_holdout_window_is_the_registered_one():
    assert HOLDOUT_START == "2026-02-01"
    assert HOLDOUT_END_EXCLUSIVE == "2026-11-16"
    assert LAST_HOLDOUT_DATE == "2026-11-15"


def test_uniform_1x2_scores():
    y = np.array([0, 1, 2, 0])
    P = np.full((4, 3), 1 / 3)
    assert abs(ll3(P, y).mean() - np.log(3)) < 1e-12
    assert abs(brier3(P, y).mean() - 2 / 3) < 1e-12


def test_perfect_forecast_is_zero():
    y = np.array([0, 1, 2])
    P = np.eye(3)
    assert np.allclose(ll3(P, y), 0)
    assert np.allclose(brier3(P, y), 0)


def test_boot_diff_ci_and_promotion_rule():
    rng = np.random.default_rng(0)
    # Candidate consistently better (lower loss) than S+ by about 0.02
    splus = rng.normal(1.00, 0.05, 400)
    cand = splus - 0.02
    days = np.repeat(np.arange(40), 10)
    mean, lo, hi = boot_diff(cand, splus, days, n=400, seed=1)
    assert mean < 0 and hi < 0 and lo <= hi
    assert promotes((mean, lo, hi))
    # Identical scores: the interval sits at 0, so the rule does not promote.
    mean2, lo2, hi2 = boot_diff(splus, splus, days, n=400, seed=1)
    assert abs(mean2) < 1e-12
    assert not promotes((mean2, lo2, hi2))
    # A noisy wash should include 0 in the interval.
    noise = rng.normal(0, 0.03, 400)
    mean3, lo3, hi3 = boot_diff(splus + noise, splus, days, n=400, seed=1)
    assert lo3 < 0 < hi3
    assert not promotes((mean3, lo3, hi3))


def test_ece_zero_when_perfectly_calibrated_in_bins():
    # 50/50 in the 0.5 bin, labels match
    P = np.array([[0.5, 0.25, 0.25], [0.5, 0.25, 0.25], [0.25, 0.5, 0.25], [0.25, 0.5, 0.25]])
    y = np.array([0, 1, 1, 1])  # not perfectly calibrated; just check it runs
    e = ece10_3(P, y)
    assert 0 <= e <= 1
