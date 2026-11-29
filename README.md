# MatchMind

I built MatchMind to put probabilities on football matches: the result, how many goals, both teams to score, over and under, and a few related markets. Each prediction is saved before kickoff, with the date and time, and is not edited afterwards.

The live site is [matchmind.jericholabs.dev](https://matchmind.jericholabs.dev). The site opens on the landing page in `landing/`. From there, Open MatchMind goes to today's matches.

I live in Port Harcourt and I have been freelancing since September 2021. I build with Cursor and AI. I decide the design, the evaluation rules, and what ships.

![The MatchMind landing page, dark theme, on a desktop](screenshots/landing-desktop-dark.png)

![The hero on a phone, with a locked match](screenshots/hero-phone-dark.png)

## The model, MatchMind S+

MatchMind S+ is the model whose home/draw/away numbers the site shows.

There are two forecasts of that result. One, MatchMind+, comes from a goals model fitted on match history. The other is a strength system: a dynamic Poisson state-space filter that updates team strength from finished matches, one day at a time, and predicts upcoming fixtures from the state at the start of their day. Upcoming matches never write back into that state.

S+ combines those two 1X2 forecasts with a multinomial logistic map on log-ratios (home over draw, and away over draw, from each source). The weights were fitted on 38,232 matches dated 1/7/2021 to 1/2/2026, then frozen. The holdout below was not used to fit them.

If a side has too little strength history, or one of the two forecasts is missing, the site falls back to MatchMind+ and records the reason. Over/under 2.5 and both-teams-to-score stay on MatchMind+.

Bookmaker odds are a benchmark only. They are not used in the model, and they are not used in the promotion rule.

The combination lives in `src/matchmind/model/stack.py` and `splus.py`. The frozen weights are in `weights.json`. The strength filter is in `engine.py`.

## How it is evaluated

The holdout was registered in advance: 1/2/2026 to 15/11/2026, 7,280 matches, 228 matchdays. I score 1X2 with multiclass log loss and the three-class Brier score. A uniform 1/3 forecast would score about 1.0986 log loss and 0.6667 Brier.

On that holdout, the frozen S+ weights scored:

- log loss 1.00346
- Brier 0.59999

I did not re-run that evaluation in this repository. The figures come from the recorded walk-forward results, using the window in `src/matchmind/eval/metrics.py`. The match-level data is not here. More detail is in [docs/EVALUATION.md](docs/EVALUATION.md).

A later model replaces S+ only if a paired matchday-bootstrap 95% confidence interval of the difference in log loss (candidate minus S+) has its upper bound below 0. Same matches, resampled by matchday. That rule did not promote any of the candidates tried after S+ was in place.

This holdout is a historical evaluation. It is not the same thing as the live lock log, which starts from the first prospective locks on 20/11/2026.

## Temporal validity

Features and state for a match may use only information that would have been available before kickoff. Missing inputs stay empty; they are never filled with 0. The strength engine test in this repository checks that unfinished matches do not change earlier forecasts, and that an upcoming forecast matches a backtest that later saw the result.

## The lock log

Before kickoff, a job writes the probabilities to an append-only SQLite log. On a regular 15-minute schedule each fixture is locked once, usually 60 to 75 minutes before kickoff (the allowed window is 60 to 90 minutes). The first lock wins. The latest input timestamp must be earlier than the lock time. After the match, settlements are written once, from a final score, and only after a wait.

Each row stores a SHA-256 of its fields and the hash of the previous row. `verify_chain` walks the log and reports the first broken row. Existing rows are never edited.

The logic and tests are in `src/matchmind/lock/` and `tests/test_lockbook.py`. The live rows are not in this repository.

## How the system is put together

Collectors write results, injuries, predicted line-ups and related stats into SQLite. The model reads from there. The locker writes the lock log. The site, a React panel behind a Python service, reads the same data. Scheduled jobs refresh the data and run the lock pass.

The public site is one copy, served through a Cloudflare Tunnel. I first ran a read-only shadow of that copy (writes returned 403) and only then switched locking over to the server. There is a written rollback path to the previous locker. A rate-limit rule on the MatchMind host sits in Cloudflare. The admin area has its own login page, is marked noindex, and is not linked from the public pages. Five failed logins from one visitor, or twenty in total, in 15 minutes, temporarily block further tries.

A longer description is in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md). Short notes on the main choices are in [docs/decisions/](docs/decisions/).

## What is not in this repository, and why

- API keys, tokens, environment files, and passwords. Those belong in a private secret store, not in a public git history.
- The databases and the lock-book rows. They hold licensed data and the live record.
- Licensed and scraped source data, including third-party sports APIs and bookmaker feeds. The licences do not allow me to republish them.
- The code that fetches bookmaker odds and builds booking codes. That is operational, and it is not needed to understand the model or the lock log.
- The admin panel. It is a private operator tool.
- Server addresses, deployment paths, and machine paths.

The public football results, club Elo ratings and match events I have published separately are in [football-results-elo-events](https://github.com/PrinceGOdsplan/football-results-elo-events). That archive is not the licensed feed MatchMind uses in production.

## Honest limits, and what is next

Probabilities are estimates, not promises. A 60% chance is supposed to happen about six times in ten similar matches; the other four still happen. I do not claim profit, accuracy guarantees, or betting advice.

The holdout scores above are for 1X2 only, on historical matches, with the frozen weights. They are not a tip record. The live lock log is the record of what was actually shown before kickoff.

A new model goes live only if it beats S+ under the promotion rule above. I am keeping that bar, and I am keeping the lock log going.

## What's in the tree

- `src/matchmind/model/`: S+ combination, frozen weights, and the strength engine
- `src/matchmind/eval/`: log loss, Brier, calibration, and the matchday bootstrap
- `src/matchmind/lock/`: append-only lock log and hash chain
- `src/matchmind/security/`: admin gate, login limiter, and shadow read-only mode
- `landing/`: the public landing page (open `index.html` locally, or use the live site)
- `screenshots/`: the landing page in dark and light, desktop and phone
- `docs/`: architecture, evaluation, and decision notes
- `tests/`: tests that run without private data

## Running the tests

You need Python 3.11 or newer, then:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
pytest
```

The tests use synthetic matches and in-memory databases. They do not call the live site or any paid API.

## Licence

My code in this repository is MIT. The fonts under `landing/fonts/` keep their SIL Open Font Licence files. Data that is not in this repository remains under its own terms.
