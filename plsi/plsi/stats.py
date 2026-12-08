"""Every verdict in PLSI is computed here, by code. The language model only words what these functions return."""
import math
from datetime import date, timedelta
import numpy as np
from scipy import stats as ss

D = date.fromisoformat


def trend(points, min_n=3):
    """points: [(iso day, value)]. Ordinary least squares over time. Returns slope per year with a 95% interval."""
    if len(points) < min_n:
        return {"n": len(points), "enough": False}
    t0 = D(points[0][0])
    x = np.array([(D(d) - t0).days / 365.2425 for d, _ in points]); y = np.array([v for _, v in points], float)
    if np.ptp(x) == 0 or np.ptp(y) == 0:
        return {"n": len(points), "enough": True, "slope": 0.0, "lo": 0.0, "hi": 0.0, "p": 1.0, "first": float(y[0]), "last": float(y[-1]), "span_years": float(np.ptp(x))}
    r = ss.linregress(x, y)
    tcrit = ss.t.ppf(0.975, len(x) - 2) if len(x) > 2 else float("nan")
    return {"n": len(points), "enough": True, "slope": float(r.slope), "lo": float(r.slope - tcrit * r.stderr),
            "hi": float(r.slope + tcrit * r.stderr), "p": float(r.pvalue), "first": float(y[0]), "last": float(y[-1]),
            "span_years": float(np.ptp(x)), "intercept": float(r.intercept), "resid_sd": float(np.std(y - (r.intercept + r.slope * x), ddof=2)) if len(x) > 2 else None,
            "t0": points[0][0]}


def project(points, for_day):
    """Linear projection to a future day with a 95% prediction interval. None when there are fewer than 4 points."""
    tr = trend(points, min_n=4)
    if not tr.get("enough") or tr.get("resid_sd") is None:
        return None
    t0 = D(points[0][0]); x = np.array([(D(d) - t0).days / 365.2425 for d, _ in points]); n = len(x)
    x0 = (D(for_day) - t0).days / 365.2425
    se = tr["resid_sd"] * math.sqrt(1 + 1 / n + (x0 - x.mean()) ** 2 / ((x - x.mean()) ** 2).sum())
    tcrit = ss.t.ppf(0.975, n - 2); pred = tr["intercept"] + tr["slope"] * x0
    return {"predicted": float(pred), "lo": float(pred - tcrit * se), "hi": float(pred + tcrit * se), "n": n}


def weekly(points):
    """Daily points -> [(monday iso, mean, days in that week)]."""
    wk = {}
    for d, v in points:
        m = D(d) - timedelta(days=D(d).weekday())
        wk.setdefault(m.isoformat(), []).append(v)
    return [(k, float(np.mean(v)), len(v)) for k, v in sorted(wk.items())]


def window(points, start, end):
    return [(d, v) for d, v in points if start <= d <= end]


def _blocks(vals, size=7):
    """Means of consecutive whole weeks (a short leftover week is dropped)."""
    return np.array([np.mean(vals[i:i + size]) for i in range(0, len(vals) - size + 1, size)])


def before_after(points, start, end=None, baseline_days=28, direction="up", seed=None):
    """An n-of-1 comparison of a baseline window (the days just before `start`) with the intervention window.
    Daily values are not independent (a bad week is bad every day), so each window's sample size is shrunk by the
    measured day-to-day correlation before a Welch interval is taken. See tests for the measured false-alarm rate."""
    end = end or (points[-1][0] if points else start)
    b0 = (D(start) - timedelta(days=baseline_days)).isoformat(); b1 = (D(start) - timedelta(days=1)).isoformat()
    base, test = window(points, b0, b1), window(points, start, end)
    out = {"baseline": {"from": b0, "to": b1, "days": len(base)}, "intervention": {"from": start, "to": end, "days": len(test)}}
    if len(base) < 21 or len(test) < 21:
        out.update(verdict="not enough data", why=f"needs at least 21 days (three whole weeks) in each window; has {len(base)} and {len(test)}")
        return out
    bd = np.array([v for _, v in base]); td = np.array([v for _, v in test])
    diff = float(td.mean() - bd.mean())
    # How strongly does one day predict the next? Estimated from both windows after removing each window's mean.
    r0 = np.concatenate([bd - bd.mean(), td - td.mean()])
    num_ = float(np.dot(bd[:-1] - bd.mean(), bd[1:] - bd.mean()) + np.dot(td[:-1] - td.mean(), td[1:] - td.mean()))
    rho = num_ / float(np.dot(r0, r0)) if np.dot(r0, r0) else 0.0
    rho = min(max(rho + 2.0 / len(r0), 0.0), 0.9)          # small-sample estimates run low: nudge up, never below zero
    infl = (1 + rho) / (1 - rho)                            # each correlated day carries less than a day of information
    nb, nt = len(bd) / infl, len(td) / infl
    vb, vt = bd.var(ddof=1) / nb, td.var(ddof=1) / nt; se = math.sqrt(vb + vt)
    if se == 0:
        lo = hi = diff
    else:
        dof = (vb + vt) ** 2 / (vb ** 2 / max(nb - 1, 1) + vt ** 2 / max(nt - 1, 1))
        tc = ss.t.ppf(0.975, max(dof, 1)); lo, hi = diff - tc * se, diff + tc * se
    sd = float(np.sqrt((bd.var(ddof=1) + td.var(ddof=1)) / 2))
    good = (lo > 0) if direction == "up" else (hi < 0)
    wrong = (hi < 0) if direction == "up" else (lo > 0)
    out.update(baseline_mean=float(bd.mean()), intervention_mean=float(td.mean()), difference=diff, lo=float(lo), hi=float(hi),
               day_to_day_correlation=round(rho, 2), effective_days=[round(nb, 1), round(nt, 1)], effect_size=diff / sd if sd else None,
               verdict="supported" if good else "went the other way" if wrong else "inconclusive",
               why=("the 95% interval for the change excludes zero in the hoped-for direction" if good else
                    "the 95% interval for the change excludes zero in the opposite direction" if wrong else
                    "the 95% interval for the change includes zero, so the data cannot tell a real change from noise"))
    return out


def _resid(points, win=7):
    """Each day's value minus its trailing weekly average: removes slow drift so two trending series do not 'correlate'."""
    d = dict(points); days = sorted(d); out = {}
    for i, day in enumerate(days):
        prev = [d[x] for x in days[max(0, i - win):i]]
        if len(prev) >= 4: out[day] = d[day] - float(np.mean(prev))
    return out


def discover(series, drivers, outcomes, lag=1, alpha=0.05, min_n=60):
    """Looks for 'yesterday's X goes with today's Y' patterns. A pattern is reported only if it passes three gates:
    it is significant in the first 60% of days after false-discovery correction, it has the same sign in the last 40%,
    and it is significant there too. series: {metric: [(day, value)]}."""
    tests = []
    for x in drivers:
        for y in outcomes:
            if x == y or x not in series or y not in series: continue
            rx, ry = _resid(series[x]), _resid(series[y])
            pairs = [(day, rx[day], ry[(D(day) + timedelta(days=lag)).isoformat()]) for day in sorted(rx)
                     if (D(day) + timedelta(days=lag)).isoformat() in ry]
            if len(pairs) < min_n: continue
            cut = int(len(pairs) * 0.6); a, b = pairs[:cut], pairs[cut:]
            ra = ss.spearmanr([p[1] for p in a], [p[2] for p in a]); rb = ss.spearmanr([p[1] for p in b], [p[2] for p in b])
            tests.append({"driver": x, "outcome": y, "lag_days": lag, "n_train": len(a), "n_test": len(b),
                          "rho_train": float(ra.statistic), "p_train": float(ra.pvalue),
                          "rho_test": float(rb.statistic), "p_test": float(rb.pvalue)})
    tests.sort(key=lambda t: t["p_train"]); m = len(tests)
    for i, t in enumerate(tests):                       # Benjamini-Hochberg on the training half
        t["fdr_ok"] = t["p_train"] <= alpha * (i + 1) / m if m else False
    passed = False
    for t in reversed(tests):                           # step-up: everything at or below the largest passing rank passes
        passed = passed or t["fdr_ok"]; t["fdr_ok"] = passed
    for t in tests:
        t["confirmed"] = bool(t["fdr_ok"] and t["p_test"] < alpha and (t["rho_train"] > 0) == (t["rho_test"] > 0))
    return {"tested": m, "confirmed": [t for t in tests if t["confirmed"]], "all": tests}
