"""The strength engine must not let a later match change an earlier forecast."""
import numpy as np
import pandas as pd
from matchmind.model import engine, stack

W = stack.load_weights()


def toy(n_days=60, teams=8, seed=1):
    rng = np.random.default_rng(seed)
    rows = []
    d0 = pd.Timestamp("2025-08-01")
    for k in range(n_days):
        ids = rng.permutation(teams)
        for j in range(0, teams, 2):
            h, a = int(ids[j]) + 1, int(ids[j + 1]) + 1
            hg, ag = int(rng.poisson(1.5)), int(rng.poisson(1.1))
            rows.append(
                dict(
                    fixture_id=f"T1-{k}-{h}-{a}",
                    comp="T1",
                    season="2025-26",
                    date=(d0 + pd.Timedelta(days=3 * k)).strftime("%Y-%m-%d"),
                    kickoff_utc=None,
                    home=h,
                    away=a,
                    hg=float(hg),
                    ag=float(ag),
                    xg_h=float(rng.gamma(3, 0.5)),
                    xg_a=float(rng.gamma(3, 0.4)),
                )
            )
    m = pd.DataFrame(rows)
    m["y"] = np.where(m.hg > m.ag, 0, np.where(m.hg == m.ag, 1, 2)).astype(float)
    m["o25"] = (m.hg + m.ag > 2.5).astype(float)
    m["btts"] = ((m.hg > 0) & (m.ag > 0)).astype(float)
    sched = m[["fixture_id", "comp", "date", "home", "away"]]
    ten = pd.DataFrame(columns=["mgr", "team", "date_from", "date_to", "predate"])
    return dict(m=m, L={}, ten=ten, sched=sched)


def test_upcoming_rows_never_update_and_match_backtest():
    inp = toy()
    m = inp["m"]
    cut = m.date.unique()[40]
    full, _ = engine.run(W["fit"]["ss_params"], inp=inp)
    m2 = m.copy()
    m2.loc[m2.date >= cut, ["hg", "ag", "xg_h", "xg_a", "y", "o25", "btts"]] = np.nan
    o, _ = engine.run(W["fit"]["ss_params"], inp=dict(inp, m=m2))
    fin = o[o.upcoming.isna()] if "upcoming" in o else o
    o_past, _ = engine.run(W["fit"]["ss_params"], inp=dict(inp, m=m[m.date < cut]))
    a = fin.set_index("fixture_id")[["p_h", "p_d", "p_a"]]
    b = o_past.set_index("fixture_id")[["p_h", "p_d", "p_a"]]
    assert np.allclose(a.loc[b.index].values, b.values, atol=0)
    up = o[o.upcoming == 1].set_index("fixture_id")
    first = up[up.date == cut]
    ref = full.set_index("fixture_id")
    assert np.allclose(first[["p_h", "p_d", "p_a"]].values, ref.loc[first.index, ["p_h", "p_d", "p_a"]].values, atol=1e-12)
    assert np.allclose(up[["p_h", "p_d", "p_a"]].sum(axis=1), 1, atol=1e-9)
    assert len(up) == (m.date >= cut).sum()
    o2, _ = engine.run(W["fit"]["ss_params"], inp=dict(inp, m=m2.copy()))
    assert np.allclose(o2[o2.upcoming == 1][["p_h"]].values, o[o.upcoming == 1][["p_h"]].values, atol=0)


def test_load_without_private_inputs_explains_itself():
    import pytest
    from matchmind.model import engine as E

    with pytest.raises(FileNotFoundError, match="not in this repository"):
        E.load()
