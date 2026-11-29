"""Strength system engine (production copy of experiments/strength_system/engine.py @ a125a7f, t453).
Dynamic Poisson state-space model with named context components, one sequential assumed-density (Laplace / iterated-EKF) filter.
Strictly point-in-time: day-batched (predict all matches of a date from the start-of-day state, then update).
Missing covariates are None -> their term is left out (never 0-filled).
t453 addition: rows without a result (hg NaN) are upcoming fixtures. They are predicted from the state after every finished
match up to their date (same pre-line-up recipe as the backtest) and never update anything: the whole filter state is
snapshotted before such a day batch and restored after it. Finished rows give byte-identical results to the backtest engine."""
import os, math, copy, pickle, numpy as np, pandas as pd
from collections import defaultdict, deque
HERE = os.path.dirname(os.path.abspath(__file__))
HOLDOUT_START = "2026-02-01"
EURO = {"UCL", "UEL"}
COVS = ["xi_rating_gap", "xi_wowo_gap", "new_mgr", "short_rest", "next_euro", "mgr_vs_big", "ground_away", "h2h", "mgr_vs_mgr"]
SIDE_COVS = COVS[:7]; PAIR_COVS = COVS[7:]
NB = len(COVS)
COMPONENT_OF = {"xi_rating_gap": "availability", "xi_wowo_gap": "availability", "new_mgr": "manager", "short_rest": "rest",
                "next_euro": "rest", "mgr_vs_big": "matchup", "ground_away": "venue", "h2h": "matchup", "mgr_vs_mgr": "matchup"}
DEFAULTS = dict(q=4e-5, q_season=0.01, rho=0.8, v0=0.08, sig_m=0.08, q_m=2e-6, w_xg=0.5, dc_rho=-0.06, q_c=2e-6,
                ha_sd=0.06, beta_sd=0.5, q_b=1e-7, K_pair=8.0, K_rating=5.0, tau_p=0.25, sig_res2=2.0, newmgr_tau=6.0)
POS = ("G", "D", "M", "F")

def load():
    path = f"{HERE}/out/inputs.pkl"
    if not os.path.exists(path):
        raise FileNotFoundError(
            "Private training inputs are not in this repository. Pass inp= to run()."
        )
    return pickle.load(open(path, "rb"))

def dc_probs(lh, la, rho, N=11):
    i = np.arange(N); fh = np.array([math.factorial(k) for k in i], float)
    ph = np.exp(-lh) * lh ** i / fh; pa = np.exp(-la) * la ** i / fh
    M = np.outer(ph, pa)
    M[0, 0] *= max(1 - lh * la * rho, 0); M[0, 1] *= max(1 + lh * rho, 0); M[1, 0] *= max(1 + la * rho, 0); M[1, 1] *= max(1 - rho, 0)
    M /= M.sum()
    p_h = np.tril(M, -1).sum(); p_d = np.trace(M); p_a = np.triu(M, 1).sum()
    tot = i[:, None] + i[None, :]
    return p_h, p_d, p_a, M[tot > 2].sum(), M[1:, 1:].sum()

class Team:
    __slots__ = ("x", "P", "ha", "hav", "last", "season", "comp", "n")
    def __init__(s, x, P, ha_sd):
        s.x = x; s.P = P; s.ha = 0.0; s.hav = ha_sd ** 2; s.last = None; s.season = None; s.comp = None; s.n = 0

def run(params=None, inp=None, save=False, stop_date=None, verbose=False):
    p = dict(DEFAULTS); p.update(params or {})
    inp = inp or load()
    m = inp["m"]; L = inp["L"]; ten = inp["ten"]; sched = inp["sched"]
    if stop_date: m = m[m.date < stop_date]
    m = m.sort_values(["date", "kickoff_utc", "fixture_id"], na_position="last").reset_index(drop=True)
    # ---------------- static helpers ----------------
    # position rating prior: pre-holdout line-ups only (constant)
    acc = defaultdict(list)
    dmap = dict(zip(m.fixture_id, m.date))
    for fid, sides in L.items():
        if dmap.get(fid, "9999") >= HOLDOUT_START: continue
        for recs in sides.values():
            for pid, pos, mn, r, st in recs:
                if r is not None and (mn or 0) > 0 and pos in POS: acc[pos].append(r)
    R0 = {k: float(np.mean(v)) for k, v in acc.items()}; R0_all = float(np.mean([x for v in acc.values() for x in v]))
    # manager spells per team
    spells = defaultdict(list)
    for r in ten.itertuples(index=False):
        spells[int(r.team)].append((r.date_from, r.date_to, int(r.mgr), int(r.predate or 0)))
    for k in spells: spells[k].sort()
    def manager_on(team, date):
        cur = None
        for df, dt, mg, pre in spells.get(team, ()):
            if df <= date and (dt is None or dt >= date): cur = (df, mg, pre)
        return cur
    # schedule for next-euro (fixture lists are published in advance)
    sch = defaultdict(list)
    for r in sched.itertuples(index=False):
        sch[int(r.home)].append((r.date, r.comp)); sch[int(r.away)].append((r.date, r.comp))
    for k in sch: sch[k].sort()
    sch_dates = {k: np.array([d for d, _ in v]) for k, v in sch.items()}
    def next_euro(team, date, comp):
        if comp in EURO: return 0.0
        ds = sch_dates.get(team)
        if ds is None: return None
        j = np.searchsorted(ds, date, side="right"); lim = (pd.Timestamp(date) + pd.Timedelta(days=4)).strftime("%Y-%m-%d")
        while j < len(ds) and ds[j] <= lim:
            if sch[team][j][1] in EURO: return 1.0
            j += 1
        return 0.0
    # ---------------- state ----------------
    T = {}; comp_teams = defaultdict(set)
    M = defaultdict(lambda: [0.0, p["sig_m"] ** 2, None])  # manager: mean, var, last date
    C = defaultdict(lambda: [0.25, 0.04, 0.25, 0.01, None])  # comp: mu, var, HA, var, last
    beta = np.zeros(NB); Pb = np.eye(NB) * p["beta_sd"] ** 2; beta_last = None
    prat = defaultdict(lambda: [0.0, 0])  # player rating sum, n
    ppos = {}
    lineups = defaultdict(lambda: deque(maxlen=10))  # team -> recent starter lists
    wowo = defaultdict(lambda: [0.0, 0, 0.0, 0])  # (team,pid) -> sum_with, n_with, sum_wo, n_wo
    pair = defaultdict(lambda: [0.0, 0])
    spell_n = defaultdict(int)
    def strength(t): return t.x[0] + t.x[1]
    def new_team(tid, comp):
        pool = [T[k] for k in comp_teams.get(comp, ()) if k in T]
        if pool:
            S = sorted(pool, key=strength)[: max(1, len(pool) // 3)]
            x = np.mean([t.x for t in S], 0)
        else: x = np.zeros(2)
        return Team(x.copy(), np.eye(2) * p["v0"], p["ha_sd"])
    def time_update(t, date, season, comp):
        if t.last is not None:
            dd = min((pd.Timestamp(date) - pd.Timestamp(t.last)).days, 120)
            t.P = t.P + np.eye(2) * p["q"] * dd
        t.last = date
        reg = np.zeros(2)
        if t.season is not None and season is not None and season != t.season:
            pool = [T[k].x for k in comp_teams.get(t.comp or comp, ()) if k in T]
            cm = np.mean(pool, 0) if pool else np.zeros(2)
            new = p["rho"] * t.x + (1 - p["rho"]) * cm; reg = new - t.x; t.x = new
            t.P = t.P + np.eye(2) * p["q_season"]
        t.season = season
        return reg
    def shr(key):
        s, n = pair.get(key, (0.0, 0))
        return None if n == 0 else s / (n + p["K_pair"])
    def rating(pid, pos):
        s, n = prat.get(pid, (0.0, 0)); r0 = R0.get(pos, R0_all)
        return (s + p["K_rating"] * r0) / (n + p["K_rating"]) - r0
    def usual_xi(team, date):
        # usual XI = most starts in the team's last 10 line-ups dated within 100 days (so last season's departed players drop out)
        q = lineups.get(team)
        if q is None: return None
        lim = (pd.Timestamp(date) - pd.Timedelta(days=100)).strftime("%Y-%m-%d")
        q = [st for dt, st in q if dt >= lim]
        if len(q) < 3: return None
        cnt = defaultdict(float)
        for k, st in enumerate(q):
            for pid in st: cnt[pid] += 1 + 1e-3 * k
        return [pid for pid, _ in sorted(cnt.items(), key=lambda z: -z[1])[:11]]
    def wval(team, pid):
        sw, nw, so, no = wowo.get((team, pid), (0.0, 0, 0.0, 0))
        if nw == 0 or no == 0: return 0.0
        sh = p["tau_p"] ** 2 / (p["tau_p"] ** 2 + p["sig_res2"] * (1 / nw + 1 / no))
        return sh * (sw / nw - so / no)
    def avail(team, xi, date):
        u = usual_xi(team, date)
        if u is None or xi is None: return None, None, u
        rg = sum(rating(pid, ppos.get(pid)) for pid in xi) - sum(rating(pid, ppos.get(pid)) for pid in u)
        xs = set(xi); wg = -sum(wval(team, pid) for pid in u if pid not in xs)
        return rg, wg, u
    # ---------------- main loop ----------------
    preds, hist, chg_rows, mrows = [], [], [], []
    last_snap = {}
    last_date_team = {}
    groups = []
    for date, day in m.groupby("date", sort=True):
        fin = day[day.hg.notna()]; fut = day[day.hg.isna()]
        if len(fin): groups.append((date, fin, False))
        if len(fut): groups.append((date, fut, True))   # upcoming: predicted after the day's finished matches, never updates
    for date, day, is_fut in groups:
        if is_fut:
            snap = copy.deepcopy((T, comp_teams, C, M, Pb, beta_last, spell_n))
        # beta drift
        if beta_last is not None: Pb = Pb + np.eye(NB) * p["q_b"] * (pd.Timestamp(date) - pd.Timestamp(beta_last)).days
        beta_last = date
        jobs = []
        for r in day.itertuples(index=False):
            h, a, comp = int(r.home), int(r.away), r.comp
            regs = {}
            for tid in (h, a):
                if tid not in T: T[tid] = new_team(tid, comp)
                t = T[tid]
                if comp not in EURO:
                    if t.comp and t.comp != comp: comp_teams[t.comp].discard(tid)
                    t.comp = comp; comp_teams[comp].add(tid)
                regs[tid] = time_update(t, date, r.season if comp not in EURO else t.season, comp)
            c = C[comp]
            if c[4] is not None:
                dd = (pd.Timestamp(date) - pd.Timestamp(c[4])).days; c[1] += p["q_c"] * dd; c[3] += p["q_c"] * dd
            c[4] = date
            # managers
            mg = {}
            for tid in (h, a):
                cur = manager_on(tid, date)
                if cur is None: mg[tid] = None; continue
                df, mid, pre = cur
                st = M[mid]
                if st[2] is not None: st[1] += p["q_m"] * (pd.Timestamp(date) - pd.Timestamp(st[2])).days
                st[2] = date
                k = spell_n[(tid, mid, df)]
                nm = 0.0 if (pre or df <= "2019-08-15") else math.exp(-k / p["newmgr_tau"])
                mg[tid] = (mid, nm, (tid, mid, df))
            # covariates (point-in-time)
            lu = L.get(r.fixture_id, {})
            z = {}; zc = {}; info = {}
            for side, tid, oid in (("home", h, a), ("away", a, h)):
                q = lineups.get(tid); prev_xi = list(q[-1][1]) if q and q[-1][0] >= (pd.Timestamp(date) - pd.Timedelta(days=60)).strftime('%Y-%m-%d') else None
                conf_xi = [pid for pid, pos, mn, rt, st in lu[side] if st] if side in lu else None
                rg_p, wg_p, u = avail(tid, prev_xi, date); rg_c, wg_c, _ = avail(tid, conf_xi, date)
                lt = last_date_team.get(tid)
                rest = None if lt is None else (pd.Timestamp(date) - pd.Timestamp(lt)).days
                srest = None if rest is None else float(rest <= 3)
                # big opponent?
                ot = T[oid]; pool = [strength(T[k]) for k in comp_teams.get(ot.comp, ()) if k in T]
                big = None
                if len(pool) >= 6: big = (strength(ot) - np.mean(pool)) / (np.std(pool) + 1e-9) >= 1.0
                mvb = shr(("mvb", mg[tid][0])) if (mg[tid] and big) else None
                gr = shr(("ground", tid, oid)) if side == "away" else None
                nm = mg[tid][1] if mg[tid] else None
                base = dict(new_mgr=nm, short_rest=srest, next_euro=next_euro(tid, date, comp), mgr_vs_big=mvb, ground_away=gr)
                z[side] = dict(base, xi_rating_gap=rg_p, xi_wowo_gap=wg_p); zc[side] = dict(base, xi_rating_gap=rg_c, xi_wowo_gap=wg_c)
                info[side] = dict(tid=tid, rest=rest, big_opp=big, conf_xi=conf_xi, usual=u, prev_xi=prev_xi)
            zp = {"h2h": shr(("h2h", h, a)), "mgr_vs_mgr": shr(("mm", mg[h][0], mg[a][0])) if (mg[h] and mg[a]) else None}
            jobs.append((r, h, a, comp, mg, z, zc, zp, info, regs))
        # ---- predictions for the whole day from start-of-day state ----
        built = []
        for (r, h, a, comp, mg, z, zc, zp, info, regs) in jobs:
            th, ta = T[h], T[a]; c = C[comp]
            def build(zz):
                D = 9 + NB
                x0 = np.zeros(D); P0 = np.zeros((D, D))
                x0[0:2] = th.x; P0[0:2, 0:2] = th.P; x0[2:4] = ta.x; P0[2:4, 2:4] = ta.P
                x0[4] = th.ha; P0[4, 4] = th.hav
                for k, tid in ((5, h), (6, a)):
                    if mg[tid]: st = M[mg[tid][0]]; x0[k] = st[0]; P0[k, k] = st[1]
                    else: P0[k, k] = 1.0
                x0[7] = c[0]; P0[7, 7] = c[1]; x0[8] = c[2]; P0[8, 8] = c[3]
                x0[9:] = beta; P0[9:, 9:] = Pb
                Hh = np.zeros(D); Ha = np.zeros(D)
                # eta_h = mu_c + HA_c + ha_h + att_h - def_a ; eta_a = mu_c + att_a - def_h  (def: higher = concedes fewer)
                Hh[0] = 1; Hh[3] = -1; Hh[4] = 1; Hh[7] = 1; Hh[8] = 1
                Ha[2] = 1; Ha[1] = -1; Ha[7] = 1
                if mg[h]: Hh[5] += .5; Ha[5] -= .5
                if mg[a]: Hh[6] -= .5; Ha[6] += .5
                for j, cv in enumerate(COVS):
                    if cv in SIDE_COVS:
                        v = (zz["home"][cv] or 0.0) * .5 - (zz["away"][cv] or 0.0) * .5
                    else: v = .5 * (zp[cv] or 0.0)
                    Hh[9 + j] = v; Ha[9 + j] = -v
                return x0, P0, Hh, Ha
            out = {}
            for tag, zz in (("p", z), ("c", zc)):
                x0, P0, Hh, Ha = build(zz)
                eh, ea = Hh @ x0, Ha @ x0
                vh, va = Hh @ P0 @ Hh, Ha @ P0 @ Ha
                lh, la = math.exp(eh + vh / 2), math.exp(ea + va / 2)
                out[tag] = (dc_probs(lh, la, p["dc_rho"]), lh, la, x0, P0, Hh, Ha)
            built.append((r, h, a, comp, mg, z, zc, zp, info, regs, out))
        if is_fut:
            for (r, h, a, comp, mg, z, zc, zp, info, regs, out) in built:
                (pp, lhp, lap, x0, P0, Hh, Ha) = out["p"]
                preds.append(dict(fixture_id=r.fixture_id, date=date, comp=comp, home=h, away=a, upcoming=1,
                                  p_h=pp[0], p_d=pp[1], p_a=pp[2], p_o25=pp[3], p_btts=pp[4], lam_h=lhp, lam_a=lap,
                                  n_h=int(T[h].n), n_a=int(T[a].n), sd_h=float(math.sqrt(T[h].P[0, 0] + T[h].P[1, 1] + 2 * T[h].P[0, 1])),
                                  sd_a=float(math.sqrt(T[a].P[0, 0] + T[a].P[1, 1] + 2 * T[a].P[0, 1])),
                                  str_h=float(T[h].x[0] + T[h].x[1]), str_a=float(T[a].x[0] + T[a].x[1]),
                                  last_h=last_date_team.get(h), last_a=last_date_team.get(a)))
            T, comp_teams, C, M, Pb, beta_last, spell_n = snap
            continue
        # ---- updates ----
        for (r, h, a, comp, mg, z, zc, zp, info, regs, out) in built:
            th, ta = T[h], T[a]; c = C[comp]
            (pr, lh, la, x0, P0, Hh, Ha) = out["c"]  # update with the actual line-up (known after the match)
            obs = [(Hh, r.hg, 1.0), (Ha, r.ag, 1.0)]
            hasxg = isinstance(r.xg_h, float) and np.isfinite(r.xg_h) and np.isfinite(r.xg_a)
            if hasxg and p["w_xg"] > 0: obs += [(Hh, r.xg_h, p["w_xg"]), (Ha, r.xg_a, p["w_xg"])]
            L0 = np.linalg.inv(P0); x = x0.copy()
            for _ in range(3):
                g = L0 @ (x0 - x); Hs = L0.copy()
                for H, y, w in obs:
                    lam = math.exp(min(H @ x, 5)); g += w * (y - lam) * H; Hs += w * lam * np.outer(H, H)
                Pn = np.linalg.inv(Hs); x = x + Pn @ g
            # ---- residuals (core expectation: without availability / matchup / venue-history terms) ----
            core_mask = np.ones(len(x0), bool)
            for j, cv in enumerate(COVS):
                if COMPONENT_OF[cv] in ("availability", "matchup", "venue"): core_mask[9 + j] = False
            ehc, eac = (Hh * core_mask) @ x0, (Ha * core_mask) @ x0
            perf = (r.hg - r.ag) if not hasxg else 0.5 * (r.hg - r.ag) + 0.5 * (r.xg_h - r.xg_a)
            res_core = perf - (math.exp(ehc) - math.exp(eac))
            res_std = ((r.hg - r.ag) - (lh - la)) / math.sqrt(lh + la)
            # ---- write back ----
            pre_h = (th.x.copy(), th.P.copy()); pre_a = (ta.x.copy(), ta.P.copy())
            m_pre = {tid: (M[mg[tid][0]][0] if mg[tid] else None) for tid in (h, a)}
            th.x, th.P = x[0:2].copy(), Pn[0:2, 0:2].copy(); ta.x, ta.P = x[2:4].copy(), Pn[2:4, 2:4].copy()
            th.ha, th.hav = x[4], Pn[4, 4]
            if mg[h]: M[mg[h][0]][0], M[mg[h][0]][1] = x[5], Pn[5, 5]
            if mg[a]: M[mg[a][0]][0], M[mg[a][0]][1] = x[6], Pn[6, 6]
            c[0], c[1], c[2], c[3] = x[7], Pn[7, 7], x[8], Pn[8, 8]
            beta = x[9:].copy(); Pb = Pn[9:, 9:].copy()
            # ---- post-match bookkeeping for point-in-time covariates (usable from the next date on) ----
            for tid in (h, a):
                if mg[tid]: spell_n[mg[tid][2]] += 1
                last_date_team[tid] = date; T[tid].n += 1
            for k, v in ((("h2h", h, a), res_core), (("h2h", a, h), -res_core), (("ground", a, h), -res_core)):
                pair[k][0] += v; pair[k][1] += 1
            if mg[h] and mg[a]:
                for k, v in ((("mm", mg[h][0], mg[a][0]), res_core), (("mm", mg[a][0], mg[h][0]), -res_core)):
                    pair[k][0] += v; pair[k][1] += 1
            for side, tid, sg in (("home", h, 1), ("away", a, -1)):
                if mg[tid] and info[side]["big_opp"]:
                    k = ("mvb", mg[tid][0]); pair[k][0] += sg * res_core; pair[k][1] += 1
            lu = L.get(r.fixture_id, {})
            for side, tid, sg in (("home", h, 1), ("away", a, -1)):
                if side not in lu: continue
                xi = info[side]["conf_xi"]; u = info[side]["usual"]
                if u is not None:
                    xs = set(xi)
                    for pid in u:
                        st = wowo[(tid, pid)]
                        if pid in xs: st[0] += sg * res_core; st[1] += 1
                        else: st[2] += sg * res_core; st[3] += 1
                for pid, pos, mn, rt, s_ in lu[side]:
                    if pos in POS: ppos[pid] = pos
                    if rt is not None and (mn or 0) > 0: prat[pid][0] += rt; prat[pid][1] += 1
                lineups[tid].append((date, tuple(xi)))
            # ---- outputs ----
            (pp, lhp, lap, *_r) = out["p"]; (pc, lhc, lac, *_r2) = out["c"]
            row = dict(fixture_id=r.fixture_id, date=date, comp=comp, home=h, away=a, y=int(r.y), o25=int(r.o25), btts=int(r.btts),
                       p_h=pp[0], p_d=pp[1], p_a=pp[2], p_o25=pp[3], p_btts=pp[4], lam_h=lhp, lam_a=lap,
                       pc_h=pc[0], pc_d=pc[1], pc_a=pc[2], pc_o25=pc[3], pc_btts=pc[4], lamc_h=lhc, lamc_a=lac, res_std=res_std, res_core=res_core,
                       has_lineup=int(bool(lu)), has_xg=int(hasxg))
            preds.append(row)
            if save:
                # fixture breakdown on the log-rate gap (eta_h - eta_a), pre-line-up and confirmed
                for tag, zz in (("pre_lineup", z), ("confirmed_xi", zc)):
                    x0_, P0_, Hh_, Ha_ = out["p" if tag == "pre_lineup" else "c"][3:7]
                    gap = (Hh_ - Ha_)
                    terms = dict(strength_gap=(x0_[0] + x0_[1]) - (x0_[2] + x0_[3]), comp_home_adv=x0_[8], club_home_adv=x0_[4],
                                 manager_gap=(x0_[5] if mg[h] else 0) - (x0_[6] if mg[a] else 0))
                    for j, cv in enumerate(COVS): terms[cv] = gap[9 + j] * x0_[9 + j]
                    mrows.append(dict(fixture_id=r.fixture_id, variant=tag, **{f"t_{k}": float(v) for k, v in terms.items()},
                                      **{f"z_home_{cv}": zz["home"][cv] for cv in SIDE_COVS}, **{f"z_away_{cv}": zz["away"][cv] for cv in SIDE_COVS},
                                      **{f"z_{cv}": zp[cv] for cv in PAIR_COVS},
                                      lam_h=(lhp if tag == "pre_lineup" else lhc), lam_a=(lap if tag == "pre_lineup" else lac),
                                      p_h=(pp if tag == "pre_lineup" else pc)[0], p_d=(pp if tag == "pre_lineup" else pc)[1], p_a=(pp if tag == "pre_lineup" else pc)[2]))
                for side, tid, pre, mp_, xi_ in (("home", h, pre_h, m_pre[h], 0), ("away", a, pre_a, m_pre[a], 2)):
                    t = T[tid]; zz = zc[side]
                    S_pre = pre[0][0] + pre[0][1]; S_post = t.x[0] + t.x[1]
                    var_pre = pre[1][0, 0] + pre[1][1, 1] + 2 * pre[1][0, 1]; var_post = t.P[0, 0] + t.P[1, 1] + 2 * t.P[0, 1]
                    def eff(cvs, zz=zz):
                        vals = [beta_pre[COVS.index(cv)] * zz[cv] for cv in cvs if zz[cv] is not None]
                        return float(sum(vals)) if vals else None
                    beta_pre = out["c"][3][9:]
                    av = eff(["xi_rating_gap", "xi_wowo_gap"]); rs = eff(["short_rest", "next_euro"]); bn = eff(["new_mgr"])
                    zp_ = z[side]
                    av_pre = (lambda vals: float(sum(vals)) if vals else None)([beta_pre[COVS.index(cv)] * zp_[cv] for cv in ("xi_rating_gap", "xi_wowo_gap") if zp_[cv] is not None])
                    mid = mg[tid][0] if mg[tid] else None
                    m_post = M[mid][0] if mid is not None else None
                    E = S_pre + (mp_ or 0) + (bn or 0) + (av or 0) + (rs or 0)
                    rec = dict(team_id=tid, fixture_id=r.fixture_id, date=date, comp=comp, side=side, opponent=(a if side == "home" else h),
                               att_pre=float(pre[0][0]), def_pre=float(pre[0][1]), strength_pre=float(S_pre), strength_sd_pre=float(math.sqrt(var_pre)),
                               att_post=float(t.x[0]), def_post=float(t.x[1]), strength_post=float(S_post), strength_sd_post=float(math.sqrt(var_post)),
                               season_regression=float(regs[tid][0] + regs[tid][1]), manager_id=mid, manager_eff_pre=mp_, manager_eff_post=m_post,
                               new_mgr_eff=bn, availability_eff=av, availability_eff_prelineup=av_pre, rest_eff=rs, effective_pre=float(E),
                               club_home_adv=float(t.ha), rest_days=info[side]["rest"], big_opp=(None if info[side]["big_opp"] is None else int(info[side]["big_opp"])),
                               res_std=(res_std if side == "home" else -res_std), res_core=(res_core if side == "home" else -res_core),
                               xi_rating_gap=zz["xi_rating_gap"], xi_wowo_gap=zz["xi_wowo_gap"],
                               absent_regulars=(",".join(str(pid) for pid in (info[side]["usual"] or []) if info[side]["conf_xi"] is not None and pid not in set(info[side]["conf_xi"])) if info[side]["usual"] and info[side]["conf_xi"] else None))
                    hist.append(rec)
    out = pd.DataFrame(preds)
    if not save: return out, None
    H = pd.DataFrame(hist); MB = pd.DataFrame(mrows)
    extra = dict(beta=dict(zip(COVS, beta.tolist())), beta_sd=dict(zip(COVS, np.sqrt(np.diag(Pb)).tolist())), R0=R0,
                 managers={k: (v[0], v[1]) for k, v in M.items()}, comps={k: v[:4] for k, v in C.items()},
                 wowo={k: wval(k[0], k[1]) for k in wowo}, wowo_n={k: (v[1], v[3]) for k, v in wowo.items()})
    return out, dict(hist=H, mb=MB, extra=extra)
