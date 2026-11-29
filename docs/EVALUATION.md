# Evaluation

This note records the pre-registered 1X2 evaluation of MatchMind S+. The match-level inputs are not in this repository, and the tests here do not recompute the holdout scores. The numbers below are copied from the recorded walk-forward results (`holdout_2026_02_on.check_S+_live_frozen` in that run).

## Window

The window was frozen on 15/11/2026, in `harness/common.py` of the working tree:

- start: 1/2/2026 inclusive (`HOLDOUT_START = 2026-02-01`)
- exclusive end: 16/11/2026 (`END = 2026-11-16`)

So the last included match date is 15/11/2026. The recorded run reports 7,280 matches and 228 matchdays on that window.

Weights for the live S+ stack were fitted on 38,232 matches dated 1/7/2021 to 1/2/2026, with regularisation C = 1.0, and then frozen. The holdout was not used to fit them. A later goals refit that would have overlapped the holdout was not used.

## Scores

On the 7,280-match holdout, the frozen S+ weights scored:

- log loss 1.00346
- Brier 0.59999
- 10-bin expected calibration error, averaged over the three 1X2 outcomes: 0.01208

Log loss is `-ln p_y`, clipped at 1e-12. Brier is the sum over the three outcomes of `(p_i - 1[y = i])²`, so the range is 0 to 2. A uniform 1/3 forecast would score `ln 3 ≈ 1.0986` log loss and `2/3 ≈ 0.6667` Brier.

The same file also scores a monthly walk-forward S+ baseline (1.00354 log loss, 0.60008 Brier) and MatchMind+ alone (1.00584 log loss, 0.60154 Brier). Those are model-to-model comparisons, not a bookmaker comparison.

## Promotion rule

A candidate replaces S+ only if a paired matchday-bootstrap 95% confidence interval of Δ log loss (candidate minus S+) has its upper bound below 0. The bootstrap resamples matchdays, not individual matches. The seed used in the recorded run is 16648. The implementation is `boot_diff` in `src/matchmind/eval/metrics.py`.

Under that rule, the frozen weights were not a promotion away from the monthly S+ baseline: the interval around the tiny difference included 0. None of the later candidates in that walk-forward (confirmed line-ups, rest flags, corners and cards) met the rule either. They were not shipped.

Bookmaker odds were not used in any fit, and they were not used in the promotion decision.

## What this is not

- It is not a prospective lock record. The live lock log starts from the first prospective locks on 20/11/2026.
- It is not a tip record, a hit rate, or a profit figure. I am not publishing those.
- It is not a model-versus-bookmaker scoreboard. Odds stay a benchmark only.
- It cannot be reproduced from this repository alone, because the licensed match file is not here.
