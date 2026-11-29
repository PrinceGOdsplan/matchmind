"""Apply MatchMind S+ to a fixture payload.

For 1X2, the shown chance is the stack of MatchMind+ and the strength-system
forecast, when both are present and the strength status is ok. Otherwise the
shown chance falls back to MatchMind+ and the reason is recorded on the row.
Over/under 2.5 and both-teams-to-score are left as MatchMind+; the strength
system is not combined there.

The step is idempotent: a second pass reads the stored MatchMind+ vector, not
an already-combined value. Missing values stay null.
"""
from __future__ import annotations

import math

import numpy as np

from . import stack

LABEL = "MatchMind S+"


def _ok3(v):
    return (
        isinstance(v, list)
        and len(v) == 3
        and all(isinstance(x, (int, float)) and math.isfinite(x) and x > 0 for x in v)
        and abs(sum(v) - 1) < 1e-4
    )


def apply(payload, ss_payload, W=None):
    """Return a copy-on-write update of payload['fixtures'][*]['1x2']."""
    W = W or stack.load_weights()
    fx = payload.get("fixtures") or {}
    ss = (ss_payload or {}).get("fixtures") or {}
    cnt = {"mmplus_s": 0, "fallback": {}}
    for fid, rec in fx.items():
        r = rec.get("1x2")
        if not r:
            continue
        mm = r.get("mmplus", r.get("matchmind"))
        s = ss.get(fid) or {}
        sp = s.get("p")
        r["mmplus"] = mm
        r["strength"] = sp if _ok3(sp) else None
        r["strength_info"] = (
            {k: s.get(k) for k in ("n_matches", "strength", "strength_sd", "status")} if s else None
        )
        reason = None
        if not _ok3(mm):
            reason = "no_mmplus"
        elif not s:
            reason = "no_strength"
        elif s.get("status") != "ok":
            reason = s.get("status") or "no_strength"
        elif not _ok3(sp):
            reason = "no_strength"
        if reason is None:
            P = stack.combine(np.array([mm], float), np.array([sp], float), W)[0]
            shown = [float(x) for x in P]
            r["model"] = "mmplus_s"
            r["model_flag"] = None
            cnt["mmplus_s"] += 1
        else:
            shown = mm
            r["model"] = "mmplus"
            r["model_flag"] = reason
            cnt["fallback"][reason] = cnt["fallback"].get(reason, 0) + 1
        r["matchmind"] = shown
        outs = r.get("outcomes") or ["home", "draw", "away"]
        r["pick_matchmind"] = None if shown is None else outs[int(np.argmax(shown))]
    info = payload.setdefault("info", {})
    info["mm_s"] = {
        "label": LABEL,
        "applied_1x2": cnt["mmplus_s"],
        "fallback_1x2": cnt["fallback"],
        "ss_generated_at_utc": (ss_payload or {}).get("generated_at_utc"),
        "weights_fit": W.get("fit", {}).get("window"),
    }
    return payload
