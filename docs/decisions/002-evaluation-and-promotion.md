# Evaluation and promotion

I registered a holdout (1/2/2026 to 15/11/2026) and kept it out of fitting and tuning. The scores I quote for MatchMind S+ are from that window: log loss and three-class Brier on 1X2.

A new model goes live only if a paired matchday-bootstrap 95% interval of the difference in log loss, candidate minus S+, has its upper bound below 0. That is a high bar on purpose. A small average gain that could be noise is not enough.

Bookmaker odds are a benchmark. They do not go into a fit, and they do not go into the promotion decision. I also do not treat a historical holdout as if it were the live lock log.
