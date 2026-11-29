"""Prospective lock-before-kickoff log with an append-only hash chain.

Rules
  * Append-only: triggers reject UPDATE and DELETE on locks and settlements.
  * A selection is locked only when kickoff minus now is inside [MIN_LEAD, MAX_LEAD]
    minutes (default 60 to 90). On a regular 15-minute schedule the late window is
    60 to 75 minutes, so each fixture is locked once, close to kickoff. Rows at or
    after kickoff are refused, and so are rows that are still too early.
  * data_cutoff_utc (the latest input timestamp) must be earlier than the lock time.
    No backdating.
  * One lock per (fixture, market, outcome): the first row wins and is never overwritten.
  * Missing values stay NULL, never 0.
  * Settle only after kickoff + SETTLE_AFTER (default 150 minutes) and only from a
    final score. One settlement per selection.

Each lock row carries the SHA-256 of its fields and the hash of the previous row.
verify_chain() recomputes the chain and returns the first bad lock_id, or None.
"""
from __future__ import annotations

import hashlib
import json
import math
import sqlite3
from datetime import datetime, timedelta, timezone

MIN_LEAD, MAX_LEAD, SETTLE_AFTER = 60, 90, 150
LATE_LEAD = 75
CATCH_UP_GAP_MIN = 20

SCHEMA = """
CREATE TABLE IF NOT EXISTS locks (
  lock_id INTEGER PRIMARY KEY, fixture_id TEXT NOT NULL, comp TEXT, home TEXT, away TEXT, kickoff_utc TEXT NOT NULL,
  locked_utc TEXT NOT NULL, lead_min REAL NOT NULL, market TEXT NOT NULL, outcome TEXT NOT NULL,
  p_model REAL, model_version TEXT NOT NULL, data_cutoff_utc TEXT NOT NULL, input_hash TEXT NOT NULL, prev_hash TEXT,
  UNIQUE (fixture_id, market, outcome),
  CHECK (locked_utc < kickoff_utc), CHECK (data_cutoff_utc < locked_utc),
  CHECK (p_model IS NULL OR (p_model > 0 AND p_model < 1)));
CREATE TABLE IF NOT EXISTS settlements (
  fixture_id TEXT NOT NULL, market TEXT NOT NULL, outcome TEXT NOT NULL, hg INTEGER NOT NULL, ag INTEGER NOT NULL,
  won INTEGER NOT NULL, settled_utc TEXT NOT NULL, result_source TEXT NOT NULL, PRIMARY KEY (fixture_id, market, outcome));
CREATE TABLE IF NOT EXISTS lock_runs (run_utc TEXT PRIMARY KEY, max_lead REAL NOT NULL, locked INTEGER NOT NULL);
CREATE VIEW IF NOT EXISTS settled AS SELECT l.*, s.won, s.hg, s.ag, s.settled_utc FROM locks l JOIN settlements s USING (fixture_id, market, outcome);
"""
for t in ("locks", "settlements"):
    SCHEMA += f"CREATE TRIGGER IF NOT EXISTS {t}_no_update BEFORE UPDATE ON {t} BEGIN SELECT RAISE(ABORT, 'append-only'); END;\n"
    SCHEMA += f"CREATE TRIGGER IF NOT EXISTS {t}_no_delete BEFORE DELETE ON {t} BEGIN SELECT RAISE(ABORT, 'append-only'); END;\n"


def iso(dt):
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def connect(path):
    c = sqlite3.connect(path)
    c.executescript(SCHEMA)
    c.commit()
    return c


def _num(x):
    if x is None:
        return None
    try:
        x = float(x)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) else None


def lock(con, rows, now, model_version):
    """rows: dicts with fixture_id, comp, home, away, kickoff_utc, market, outcome,
    p_model, data_cutoff_utc. Returns counts by status."""
    st = {"locked": 0, "too_early": 0, "too_late": 0, "already": 0, "bad_cutoff": 0}
    prev = con.execute("SELECT MAX(run_utc) FROM lock_runs").fetchone()[0]
    max_lead = LATE_LEAD if prev and (now - parse(prev)).total_seconds() / 60 <= CATCH_UP_GAP_MIN else MAX_LEAD
    st["max_lead"] = max_lead
    for r in rows:
        lead = (parse(r["kickoff_utc"]) - now).total_seconds() / 60
        if lead < MIN_LEAD:
            st["too_late"] += 1
            continue
        if lead > max_lead:
            st["too_early"] += 1
            continue
        if parse(r["data_cutoff_utc"]) >= now:
            st["bad_cutoff"] += 1
            continue
        vals = {k: r.get(k) for k in ("fixture_id", "comp", "home", "away", "market", "outcome")}
        vals["p_model"] = _num(r.get("p_model"))
        vals.update(
            kickoff_utc=iso(parse(r["kickoff_utc"])),
            locked_utc=iso(now),
            lead_min=round(lead, 1),
            model_version=model_version,
            data_cutoff_utc=iso(parse(r["data_cutoff_utc"])),
        )
        prev_row = con.execute("SELECT input_hash FROM locks ORDER BY lock_id DESC LIMIT 1").fetchone()
        vals["prev_hash"] = prev_row[0] if prev_row else None
        vals["input_hash"] = hashlib.sha256(json.dumps(vals, sort_keys=True, default=str).encode()).hexdigest()
        cur = con.execute(
            f"INSERT OR IGNORE INTO locks ({','.join(vals)}) VALUES ({','.join('?' * len(vals))})",
            list(vals.values()),
        )
        st["locked" if cur.rowcount == 1 else "already"] += 1
    con.execute("INSERT OR REPLACE INTO lock_runs VALUES (?,?,?)", (iso(now), max_lead, st["locked"]))
    con.commit()
    return st


def verify_chain(con):
    """Recompute every row hash and the chain. Returns the first bad lock_id, or None."""
    cols = [r[1] for r in con.execute("PRAGMA table_info(locks)")]
    prev = None
    for row in con.execute("SELECT * FROM locks ORDER BY lock_id"):
        v = dict(zip(cols, row))
        h = v.pop("input_hash")
        lid = v.pop("lock_id")
        if v["prev_hash"] != prev or hashlib.sha256(json.dumps(v, sort_keys=True, default=str).encode()).hexdigest() != h:
            return lid
        prev = h
    return None


def won_of(market, outcome, hg, ag):
    if market == "1x2":
        return int({"h": hg > ag, "d": hg == ag, "a": hg < ag, "home": hg > ag, "draw": hg == ag, "away": hg < ag}[outcome])
    if market == "o25":
        return int((hg + ag > 2.5) == (outcome == "over"))
    if market == "btts":
        return int((hg > 0 and ag > 0) == (outcome == "yes"))
    raise ValueError(market)


def settle(con, results, now, source):
    """results: {fixture_id: (hg, ag)} final scores only."""
    n = {"settled": 0, "not_due": 0, "no_result": 0, "already": 0}
    pending = con.execute(
        "SELECT l.fixture_id, l.kickoff_utc, l.market, l.outcome FROM locks l "
        "LEFT JOIN settlements s USING (fixture_id, market, outcome) WHERE s.fixture_id IS NULL"
    ).fetchall()
    for fid, ko, mk, oc in pending:
        if parse(ko) + timedelta(minutes=SETTLE_AFTER) > now:
            n["not_due"] += 1
            continue
        sc = results.get(fid)
        if sc is None or sc[0] is None or sc[1] is None:
            n["no_result"] += 1
            continue
        cur = con.execute(
            "INSERT OR IGNORE INTO settlements VALUES (?,?,?,?,?,?,?,?)",
            (fid, mk, oc, int(sc[0]), int(sc[1]), won_of(mk, oc, sc[0], sc[1]), iso(now), source),
        )
        n["settled" if cur.rowcount == 1 else "already"] += 1
    con.commit()
    return n
