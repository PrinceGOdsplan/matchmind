import copy
import numpy as np
from matchmind.model import stack, splus

W = stack.load_weights()


def test_weights_are_the_frozen_v1_file():
    assert W["schema"] == "matchmind.mm_s_weights.v1"
    assert W["label"] == "MatchMind S+"
    assert W["fit"]["window"] == ["2021-07-01", "2026-02-01"]
    assert W["fit"]["rows"] == 38232
    assert np.asarray(W["coef"]).shape == (3, 4)


def test_combine_sums_to_one_and_is_monotone():
    rng = np.random.default_rng(0)
    A = rng.dirichlet([3, 2, 3], 500)
    B = rng.dirichlet([3, 2, 3], 500)
    P = stack.combine(A, B, W)
    assert np.allclose(P.sum(1), 1) and (P > 0).all()
    lo = stack.combine([[0.3, 0.3, 0.4]], [[0.3, 0.3, 0.4]], W)[0][0]
    hi = stack.combine([[0.6, 0.2, 0.2]], [[0.6, 0.2, 0.2]], W)[0][0]
    assert hi > lo


def _src(mm=(0.5, 0.25, 0.25)):
    rec = {"outcomes": ["home", "draw", "away"], "matchmind": list(mm) if mm else None, "mmplus": list(mm) if mm else None}
    ou = {"outcomes": ["over", "under"], "matchmind": [0.55, 0.45]}
    return {"1x2": rec, "o25": ou}


def test_apply_fallbacks_and_idempotent():
    P = {"fixtures": {"A": _src(), "B": _src(), "C": _src(), "D": _src(mm=None)}, "info": {}}
    S = {
        "generated_at_utc": "2026-11-19T07:00:00Z",
        "fixtures": {
            "A": {"p": [0.45, 0.27, 0.28], "status": "ok", "n_matches": [40, 40]},
            "B": {"p": [0.45, 0.27, 0.28], "status": "thin_history", "n_matches": [3, 40]},
            "D": {"p": [0.45, 0.27, 0.28], "status": "ok", "n_matches": [40, 40]},
        },
    }
    out = splus.apply(copy.deepcopy(P), S, W)
    f = out["fixtures"]
    a = f["A"]["1x2"]
    assert a["model"] == "mmplus_s" and a["mmplus"] == [0.5, 0.25, 0.25]
    assert abs(sum(a["matchmind"]) - 1) < 1e-12 and a["matchmind"] != a["mmplus"]
    assert f["B"]["1x2"]["model_flag"] == "thin_history" and f["B"]["1x2"]["matchmind"] == [0.5, 0.25, 0.25]
    assert f["C"]["1x2"]["model_flag"] == "no_strength" and f["C"]["1x2"]["strength"] is None
    assert f["D"]["1x2"]["model_flag"] == "no_mmplus" and f["D"]["1x2"]["matchmind"] is None
    assert f["A"]["o25"]["matchmind"] == [0.55, 0.45] and "model" not in f["A"]["o25"]
    again = splus.apply(copy.deepcopy(out), S, W)
    assert again["fixtures"]["A"]["1x2"]["matchmind"] == a["matchmind"]
    none = splus.apply(copy.deepcopy(P), None, W)
    assert all(v["1x2"]["model"] == "mmplus" for v in none["fixtures"].values())
