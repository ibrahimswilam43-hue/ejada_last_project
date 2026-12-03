"""
تحليلات إضافية: تفسير التغيّر (شلال) والتنبيهات التلقائية.
"""
from __future__ import annotations

__version__ = "2026.12.03-3"

import numpy as np
import pandas as pd

import engine as E
import pace as P
from ui import e, fm

# ---------------------------------------------------------------- ليه الرقم اتغيّر؟
def decompose(df: pd.DataFrame, asof, S: E.Settings):
    """التحصيل = الموظفين × الدفعات لكل موظف × متوسط الدفعة.
    بيقسّم الفرق بين متوسط فترة الحكم والمتوسط السابق على التلات عوامل (تقسيم لوغاريتمي، المجموع مظبوط)."""
    if df.empty:
        return None
    cur_idx = pd.date_range(E.mshift(asof, -(S.window - 1)), asof, freq="MS")
    base_end = E.mshift(asof, -S.window)
    base_idx = pd.date_range(E.mshift(base_end, -(S.baseline - 1)), base_end, freq="MS")
    first = df.index[df.collected > 0].min() if (df.collected > 0).any() else None
    if first is None:
        return None
    cur, base = df.reindex(cur_idx), df.reindex(base_idx)
    base = base[base.index >= first]
    if len(base) < 2:
        return None
    C0, C1 = base.collected.fillna(0).mean(), cur.collected.fillna(0).mean()
    W0, W1 = base.workers.mean(), cur.workers.mean()
    P0, P1 = base.pay_n.fillna(0).mean(), cur.pay_n.fillna(0).mean()
    if min(C0, C1, W0, W1, P0, P1) <= 0 or any(pd.isna(v) for v in (W0, W1)):
        return None
    T0, T1 = C0 / P0, C1 / P1
    r = {"عدد الموظفين": np.log(W1 / W0), "دفعات لكل موظف": np.log((P1 / W1) / (P0 / W0)),
         "متوسط الدفعة": np.log(T1 / T0)}
    tot = sum(r.values())
    if abs(tot) < 1e-9:
        return None
    d = C1 - C0
    contrib = {k: d * v / tot for k, v in r.items()}
    steps = [("المتوسط السابق", C0, "total")] + [(k, v, "delta") for k, v in contrib.items()] + \
            [("المتوسط الحالي", C1, "total")]
    big = max(contrib, key=lambda k: abs(contrib[k]))
    vals = {"عدد الموظفين": (W0, W1), "دفعات لكل موظف": (P0 / W0, P1 / W1), "متوسط الدفعة": (T0, T1)}
    lines = [f"المتوسط الشهري {'زاد' if d >= 0 else 'قلّ'} بـ {fm(abs(d))} ({(C1 / C0 - 1) * 100:+.0f}%)."]
    for k, v in contrib.items():
        a, b = vals[k]
        lines.append(f"<b>{k}</b>: من {fm(a, 1 if a < 100 else 0)} لـ {fm(b, 1 if b < 100 else 0)} "
                     f"← {'+' if v >= 0 else ''}{fm(v)} من الفرق.")
    lines.append(f"أكبر عامل: <b>{big}</b>. التقسيم ده حسابي (الأرقام بتجمع للفرق بالظبط) ومش إثبات سبب.")
    return {"steps": steps, "lines": lines, "big": big}


# ---------------------------------------------------------------- التنبيهات
def alerts(frames, X, overview, S, asof, names, today=None, pace_drop=-0.15, pace_jump=0.15):
    today = pd.Timestamp(today or pd.Timestamp.today()).normalize()
    bad, good, info = [], [], []
    ov = overview[overview.pid != E.ALL]
    for _, r in ov.iterrows():
        if r["level"] == "red" and r["ratio"]:
            bad.append(f"<b>{e(r['name'])}</b>: متوسط آخر {S.window} شهور {fm(r['cur_avg'])}، "
                       f"يعني {r['ratio'] * 100:.0f}% بس من المعتاد ({fm(r['base_avg'])}).")
        elif r["level"] == "dormant":
            bad.append(f"<b>{e(r['name'])}</b>: مفيش تحصيل ولا متابعات ولا إسناد في آخر {S.window} شهور.")
        elif r["level"] == "green" and r["ratio"]:
            good.append(f"<b>{e(r['name'])}</b>: {r['ratio'] * 100:.0f}% من المعتاد (متوسط {fm(r['cur_avg'])}).")
    if X is not None and not X["daily"].empty:
        m = P.months_available(X["daily"])[-1]
        day = P.default_day(X["daily"], m, today)
        for pid in sorted(set(X["daily"].pid)):
            r = P.pace(X["daily"], X["entry"], int(pid), m, day, 6)
            if r["vs_avg"] is None or (r["avg_cum"] or 0) < S.min_monthly / 3:
                continue
            nm = e(names.get(int(pid), pid))
            fc = f"، والتوقّع لنهاية الشهر حوالي {fm(r['forecast'])}" if r["forecast"] else ""
            if r["vs_avg"] <= pace_drop:
                bad.append(f"<b>{nm}</b>: {P.mlabel(m, False)} لحد يوم {day} أقل من المعتاد بـ "
                           f"{abs(r['vs_avg']) * 100:.0f}% ({fm(r['cum'])} مقابل {fm(r['avg_cum'])}){fc}.")
            elif r["vs_avg"] >= pace_jump:
                good.append(f"<b>{nm}</b>: {P.mlabel(m, False)} لحد يوم {day} أعلى من المعتاد بـ "
                            f"{r['vs_avg'] * 100:.0f}% ({fm(r['cum'])} مقابل {fm(r['avg_cum'])}){fc}.")
        if not X["coll"].empty:
            for w in P.big_single_jumps(X["coll"], E.ALL, m, day):
                info.append("دفعة كبيرة: " + e(w))
            cd = P.collectors_period(X["coll"], E.ALL, m, day, "avg")
            stop = cd[cd["الحالة"] == "متوقف"]
            if len(stop):
                bad.append(f"{len(stop)} موظف كانوا بيحصّلوا ومفيش لهم أي سداد لحد يوم {day}: "
                           + "، ".join(e(x) for x in stop["الموظف"].head(8)) + ("…" if len(stop) > 8 else ""))
            new = cd[cd["الحالة"] == "جديد"]
            if len(new):
                info.append(f"{len(new)} موظف جديد بدأوا يحصّلوا الشهر ده: " + "، ".join(e(x) for x in new["الموظف"].head(8)))
        if not X["entry"].empty:
            ent = X["entry"].set_index("date")["n"]
            miss = [d for d in range(1, day + 1)
                    if pd.Timestamp(m.year, m.month, d).weekday() not in P.WEEKEND
                    and ent.get(pd.Timestamp(m.year, m.month, d), 0) == 0]
            if miss:
                info.append(f"أيام في وسط الأسبوع مفيهاش أي إدخال سداد في {P.mlabel(m, False)}: "
                            + "، ".join(str(d) for d in miss) + " (إجازة رسمية؟ ولا مشكلة إدخال؟)")
    return [("محتاج انتباه", "bad", bad), ("أخبار كويسة", "good", good), ("للعلم", "new", info)]
