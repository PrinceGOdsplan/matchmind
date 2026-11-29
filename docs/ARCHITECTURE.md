# Architecture

MatchMind is a football-probability site with a model, a lock log, a public panel, and scheduled jobs. This note describes the running system at a level that does not need private paths or keys.

## Data flow

1. Collectors pull match results, injuries, predicted line-ups, and related stats from third-party sources under their own licences. Those feeds and the collector code are not in this repository.
2. The data is stored in SQLite. Missing values stay null. They are never stored as 0.
3. MatchMind+ and the strength system each produce probabilities from history that would have been available before a given kickoff. For 1X2, MatchMind S+ combines the two; see the README for the recipe. Other markets stay on MatchMind+.
4. A lock job writes those probabilities into an append-only log, 60 to 90 minutes before kickoff (usually 60 to 75 minutes on the regular schedule). The log is hash-chained. Existing rows are never edited.
5. The public site reads the same store. The landing page is at `/`. The matches panel, a React application served by a Python API, is at `/matches`.
6. Scheduled jobs refresh data (including a nightly source pull and a daily injuries and predicted line-ups pass) and run the lock job every 15 minutes. After a match, a settle pass records the final score against the locked row.

Bookmaker odds, when present, sit in a separate lane and are shown only as a benchmark. They do not enter the model and they do not enter the promotion rule.

## Deployment

The public site is a single copy, reached through a Cloudflare Tunnel. A rate-limit rule applies to the MatchMind host only.

I first served a read-only shadow of that copy: GET requests worked, writes returned 403, and locking stayed on the previous machine. After the shadow copy was checked, locking moved to the server. There is a written rollback path if a later lock pass or odds refresh fails. The previous machine was left as a fallback and was not retired in this work.

## Access

The admin area has its own login page. It is not linked from the landing page or the matches panel, and it is served with `noindex`. Failed logins are limited: five from one visitor, or twenty in total, in 15 minutes. Routes that generate or save tickets are behind that same admin session. Logged-out write requests are refused.

Shadow mode and the login limiter are in `src/matchmind/security/`. The live admin screens are not in this repository.

## What this repository can run

The tests cover the S+ combination, the strength engine's point-in-time behaviour on synthetic matches, the lock log and hash chain, the login limiter, the admin gate, and static checks on the landing page. They do not start the production site, and they do not read a production database.
