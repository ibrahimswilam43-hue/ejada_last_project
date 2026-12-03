"""
تحليل الإسناد: كل دُفعة إسناد (أيام إسناد متتالية) بتتتابع من يوم 1 بتاعها:
اتحصّل منها كام لحد يوم X، مقارنةً بالدُفعات اللي قبلها في نفس اليوم، وتوقّع هتوصل لفين، وليه دُفعة أحسن من دُفعة.
"""
from __future__ import annotations

__version__ = "2026.12.03-3"

import numpy as np
import pandas as pd

from engine import ALL
from ui import fm


def detect_batches(days: pd.DataFrame, pid: int, gap: int = 3, min_claims: int = 50) -> pd.DataFrame:
    cols = ["bid", "start", "end", "n", "amount", "label"]
    if days is None or days.empty:
        return pd.DataFrame(columns=cols)
    d = days if pid == ALL else days[days.pid == pid]
    d = d.groupby("date")[["n", "amount"]].sum().sort_index()
    d = d[d["n"] > 0]
    out, cur = [], None
    for dt, r in d.iterrows():
        if cur is not None and (dt - cur["end"]).days <= gap:
            cur["end"] = dt
            cur["n"] += r["n"]
            cur["amount"] += r["amount"]
        else:
            if cur is not None:
                out.append(cur)
            cur = {"start": dt, "end": dt, "n": r["n"], "amount": r["amount"]}
    if cur is not None:
        out.append(cur)
    b = pd.DataFrame(out)
    if b.empty:
        return pd.DataFrame(columns=cols)
    b = b[b["n"] >= min_claims].reset_index(drop=True)
    b["bid"] = range(1, len(b) + 1)
    b["label"] = [f"إسناد {s.day}/{s.month}" + (f"/{str(s.year)[2:]}" if s.year != pd.Timestamp.today().year else "")
                  for s in b["start"]]
    return b[cols]


def curves(batches: pd.DataFrame, pays: dict, horizon: int, today=None) -> dict:
    """لكل دُفعة: تراكمي يوم بيوم من يوم 1 (يوم بداية الإسناد) لحد horizon، ولحد النهارده بس."""
    today = pd.Timestamp(today or pd.Timestamp.today()).normalize()
    out = {}
    for _, b in batches.iterrows():
        p = pays.get(int(b["bid"]))
        days_avail = min(horizon, (today - b["start"]).days + 1)
        if days_avail < 1:
            continue
        arr_a, arr_n = np.zeros(horizon), np.zeros(horizon)
        if p is not None and not p.empty:
            k = ((p["date"] - b["start"]).dt.days).values
            ok = (k >= 0) & (k < horizon)
            np.add.at(arr_a, k[ok], p["amount"].values[ok])
            np.add.at(arr_n, k[ok], p["n"].values[ok])
        ca, cn = np.cumsum(arr_a), np.cumsum(arr_n)
        ca[days_avail:], cn[days_avail:] = np.nan, np.nan
        out[int(b["bid"])] = {"daily": arr_a[:days_avail], "daily_n": arr_n[:days_avail], "cum": ca, "cum_n": cn,
                              "avail": days_avail, "debt": float(b["amount"]), "n": int(b["n"])}
    return out


def at_day(batches: pd.DataFrame, cv: dict, k: int) -> pd.DataFrame:
    rows = []
    for _, b in batches.iterrows():
        c = cv.get(int(b["bid"]))
        if c is None:
            continue
        kk = min(k, c["avail"])
        amt = float(c["cum"][kk - 1])
        n = float(c["cum_n"][kk - 1])
        rows.append({"bid": int(b["bid"]), "الإسناد": b["label"], "البداية": b["start"], "مطالبات": int(b["n"]),
                     "مديونية": float(b["amount"]), "لحد يوم": kk, "المحصّل": amt, "عمليات السداد": n,
                     "متوسط السداد": amt / n if n else np.nan, "متوسط يومي": amt / kk,
                     "من المديونية %": amt / b["amount"] * 100 if b["amount"] else np.nan,
                     "لكل 1000 مطالبة": amt / b["n"] * 1000 if b["n"] else np.nan, "كامل": kk == k})
    t = pd.DataFrame(rows)
    if not t.empty:
        best = t.loc[t["كامل"], "من المديونية %"].max() if t["كامل"].any() else t["من المديونية %"].max()
        t["مقارنة بالأعلى %"] = t["من المديونية %"] / best * 100 if best else np.nan
    return t


def projection(cv: dict, bid: int, target: int) -> tuple | None:
    """دُفعة لسه ماوصلتش لليوم target: بنتوقّع هتوصل لفين من نسبة (يوم target ÷ يومها الحالي) في الدُفعات الأقدم."""
    c = cv.get(bid)
    if c is None or c["avail"] >= target:
        return None
    k = c["avail"]
    ratios = []
    for ob, oc in cv.items():
        if ob == bid or oc["avail"] < target:
            continue
        a, b = oc["cum"][k - 1], oc["cum"][target - 1]
        if a and a > 0:
            ratios.append(b / a)
    if len(ratios) < 2 or not c["cum"][k - 1]:
        return None
    r = np.array(ratios)
    base = c["cum"][k - 1]
    return base * np.median(r), base * r.min(), base * r.max()


def sentences(t: pd.DataFrame, cv: dict, k: int) -> list[str]:
    S = []
    if t.empty:
        return ["مفيش دُفعات إسناد في الفترة دي."]
    full = t[t["كامل"]]
    if len(full):
        best = full.loc[full["من المديونية %"].idxmax()]
        worst = full.loc[full["من المديونية %"].idxmin()]
        S.append(f"لحد يوم {k}: أحسن دُفعة <b>{best['الإسناد']}</b> حصّلت {fm(best['المحصّل'])} "
                 f"({best['من المديونية %']:.2f}% من مديونيتها)، وأضعف دُفعة <b>{worst['الإسناد']}</b> "
                 f"{fm(worst['المحصّل'])} ({worst['من المديونية %']:.2f}%).")
    last = t.iloc[-1]
    prev = t.iloc[:-1]
    if len(prev):
        avg = prev["من المديونية %"].mean()
        if avg:
            w = "أعلى" if last["من المديونية %"] >= avg else "أقل"
            S.append(f"آخر دُفعة <b>{last['الإسناد']}</b> لحد يوم {int(last['لحد يوم'])}: {last['من المديونية %']:.2f}% من مديونيتها، "
                     f"{w} من متوسط الدُفعات اللي قبلها في نفس اليوم ({avg:.2f}%) بـ "
                     f"{abs(last['من المديونية %'] / avg - 1) * 100:.0f}%.")
    for target in (30, 60):
        pr = projection(cv, int(last["bid"]), target)
        if pr:
            S.append(f"لو مشيت زي الدُفعات اللي قبلها، <b>{last['الإسناد']}</b> هتوصل يوم {target} لحوالي "
                     f"{fm(pr[0])} (بين {fm(pr[1])} و{fm(pr[2])}).")
            break
    return S


def composition_insight(prof: dict, best_label: str, worst_label: str) -> list[str]:
    """prof = {field_label: DataFrame(rows=batch labels, cols=values, نسب %)}"""
    S = []
    for f, tab in prof.items():
        if best_label not in tab.index or worst_label not in tab.index:
            continue
        d = (tab.loc[best_label] - tab.loc[worst_label]).dropna()
        if d.empty:
            continue
        v = d.abs().idxmax()
        if abs(d[v]) >= 5:
            S.append(f"<b>{f}</b>: قيمة <b class='num'>{v}</b> كانت {tab.loc[best_label, v]:.0f}% في {best_label} "
                     f"مقابل {tab.loc[worst_label, v]:.0f}% في {worst_label}.")
    return S
