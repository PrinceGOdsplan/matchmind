import sqlite3
from datetime import datetime, timedelta, timezone

import pytest

from matchmind.lock import lockbook as LB

KO = datetime(2026, 11, 21, 15, 0, tzinfo=timezone.utc)


def row(**kw):
    r = dict(
        fixture_id="ENG1-x",
        comp="ENG1",
        home="A",
        away="B",
        kickoff_utc=LB.iso(KO),
        market="1x2",
        outcome="h",
        p_model=0.52,
        data_cutoff_utc="2026-11-21T13:00:00Z",
    )
    r.update(kw)
    return r


@pytest.fixture
def con(tmp_path):
    return LB.connect(str(tmp_path / "lb.db"))


def test_window(con):
    assert LB.lock(con, [row()], KO - timedelta(minutes=120), "splus")["too_early"] == 1
    assert LB.lock(con, [row()], KO - timedelta(minutes=10), "splus")["too_late"] == 1
    assert LB.lock(con, [row()], KO - timedelta(minutes=59), "splus")["too_late"] == 1
    assert LB.lock(con, [row()], KO + timedelta(minutes=1), "splus")["too_late"] == 1
    assert LB.lock(con, [row()], KO - timedelta(minutes=75), "splus")["locked"] == 1


def test_first_lock_wins_and_append_only(con):
    LB.lock(con, [row()], KO - timedelta(minutes=80), "splus")
    assert LB.lock(con, [row(p_model=0.9)], KO - timedelta(minutes=65), "splus")["already"] == 1
    assert con.execute("select p_model from locks").fetchone()[0] == 0.52
    with pytest.raises(sqlite3.DatabaseError):
        con.execute("update locks set p_model=0.9")
    with pytest.raises(sqlite3.DatabaseError):
        con.execute("delete from locks")


def test_no_backdating(con):
    assert LB.lock(con, [row(data_cutoff_utc="2026-11-21T14:00:00Z")], KO - timedelta(minutes=75), "splus")["bad_cutoff"] == 1


def test_nulls_stay_null(con):
    LB.lock(con, [row(p_model=None, outcome="d")], KO - timedelta(minutes=75), "splus")
    assert con.execute("select p_model from locks").fetchone()[0] is None
    LB.lock(con, [row(outcome="a", p_model=float("nan"))], KO - timedelta(minutes=75), "splus")
    assert con.execute("select p_model from locks where outcome='a'").fetchone()[0] is None


def test_settle_after_the_wait(con):
    t = KO - timedelta(minutes=75)
    LB.lock(con, [row(), row(market="o25", outcome="over", p_model=0.55)], t, "splus")
    assert LB.settle(con, {"ENG1-x": (2, 1)}, KO + timedelta(minutes=60), "test")["not_due"] == 2
    assert LB.settle(con, {}, KO + timedelta(minutes=200), "test")["no_result"] == 2
    assert LB.settle(con, {"ENG1-x": (2, 1)}, KO + timedelta(minutes=200), "test")["settled"] == 2
    assert LB.settle(con, {"ENG1-x": (0, 0)}, KO + timedelta(minutes=300), "test")["settled"] == 0
    won = dict(con.execute("select market, won from settlements"))
    assert won["1x2"] == 1 and won["o25"] == 1  # 2-1 is a home win and over 2.5


def test_won_of():
    assert LB.won_of("1x2", "d", 1, 1) == 1
    assert LB.won_of("o25", "under", 1, 1) == 1
    assert LB.won_of("btts", "yes", 1, 0) == 0


def test_hash_chain(tmp_path):
    p = str(tmp_path / "c.db")
    con = LB.connect(p)
    t = KO - timedelta(minutes=75)
    LB.lock(con, [row(), row(outcome="d"), row(outcome="a")], t, "splus")
    assert LB.verify_chain(con) is None
    c2 = sqlite3.connect(p)
    c2.execute("DROP TRIGGER locks_no_update")
    c2.execute("UPDATE locks SET p_model=0.99 WHERE outcome='d'")
    c2.commit()
    assert LB.verify_chain(sqlite3.connect(p)) == 2


def test_late_lock_on_schedule(con):
    t0 = KO - timedelta(minutes=200)
    rows = [row(), row(fixture_id="late", kickoff_utc=LB.iso(KO + timedelta(minutes=300)))]
    t = t0
    while t < KO + timedelta(minutes=300):
        LB.lock(con, rows, t, "splus")
        t += timedelta(minutes=15)
    leads = dict(con.execute("select fixture_id, lead_min from locks").fetchall())
    assert 60 <= leads["late"] <= 75 and 60 <= leads["ENG1-x"] <= 75


def test_catch_up_after_gap(con):
    LB.lock(con, [row(fixture_id="z", kickoff_utc=LB.iso(KO + timedelta(days=1)))], KO - timedelta(hours=10), "splus")
    assert LB.lock(con, [row()], KO - timedelta(minutes=88), "splus")["locked"] == 1
