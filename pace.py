"""
نبض الشهر: مقارنة الشهر الحالي بالشهور اللي قبله في نفس المدة (من يوم 1 لحد يوم X)،
وتوقّع نهاية الشهر من نسبة "اللي بيتحصّل لحد اليوم ده" تاريخياً، ومقارنة الموظفين في نفس المدة.
كل الحسابات بالكود، والجمل طالعة من الأرقام.
"""
from __future__ import annotations

__version__ = "2026.12.03-3"

import calendar

import numpy as np
import pandas as pd

from engine import ALL, fm

AR_MONTHS = ["يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو",
             "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر"]
WEEKEND = (4, 5)  # الجمعة والسبت (الاثنين = 0)
GROW, DROP = 0.10, -0.10  # حدود النمو والهبوط للموظفين


def mlabel(m, year=True) -> str:
    m = pd.Timestamp(m)
    return f"{AR_MONTHS[m.month - 1]} {m.year}" if year else AR_MONTHS[m.month - 1]


def dim(m) -> int:
    m = pd.Timestamp(m)
    return calendar.monthrange(m.year, m.month)[1]


def mstart(x) -> pd.Timestamp:
    x = pd.Timestamp(x)
    return pd.Timestamp(x.year, x.month, 1)


# ---------------------------------------------------------------- أساسيات
def daily_series(daily: pd.DataFrame, pid: int) -> pd.Series:
    if daily is None or daily.empty:
        return pd.Series(dtype=float)
    d = daily if pid == ALL else daily[daily.pid == pid]
    return d.groupby("date")["amount"].sum().sort_index()


def month_array(s: pd.Series, m) -> np.ndarray:
    m = mstart(m)
    idx = pd.date_range(m, periods=dim(m), freq="D")
    return s.reindex(idx, fill_value=0.0).to_numpy(dtype=float)


def work_days(entry: pd.DataFrame, m, upto: int):
    """أيام العمل = الأيام اللي فيها إدخال سداد (بتاريخ الإدخال)."""
    if entry is None or entry.empty:
        return None
    m = mstart(m)
    idx = pd.date_range(m, periods=min(upto, dim(m)), freq="D")
    e = entry.set_index("date")["n"].groupby(level=0).sum().reindex(idx, fill_value=0)
    return int((e > 0).sum())


def months_available(daily: pd.DataFrame) -> list:
    if daily is None or daily.empty:
        return []
    return sorted({mstart(d) for d in daily["date"]})


def default_day(daily: pd.DataFrame, month, today=None) -> int:
    """الشهر الجاري: آخر يوم فيه سداد لحد النهارده. الشهر المقفول: آخر يوم في الشهر."""
    m = mstart(month)
    today = pd.Timestamp(today or pd.Timestamp.today()).normalize()
    if (m.year, m.month) != (today.year, today.month):
        return dim(m)
    s = daily_series(daily, ALL)
    s = s[(s.index >= m) & (s.index <= today) & (s > 0)]
    return int(s.index.max().day) if len(s) else max(1, today.day)


def remaining_workdays(month, day: int) -> int:
    m = mstart(month)
    return sum(1 for d in range(day + 1, dim(m) + 1)
               if pd.Timestamp(m.year, m.month, d).weekday() not in WEEKEND)


# ---------------------------------------------------------------- نبض الشهر
def pace(daily: pd.DataFrame, entry: pd.DataFrame, pid: int, month, day: int,
         n_hist: int = 6, target: float | None = None) -> dict:
    s = daily_series(daily, pid)
    m = mstart(month)
    D = max(1, min(int(day), dim(m)))
    complete = D >= dim(m)
    res = {"month": m, "day": D, "complete": complete, "table": pd.DataFrame(), "curves": pd.DataFrame(),
           "cum": 0.0, "avg_cum": None, "vs_avg": None, "vs_avg_pd": None, "forecast": None,
           "fc_low": None, "fc_high": None, "med_share": None, "heavy": [], "needed_per_day": None,
           "rank": None, "sentences": []}
    if s.empty or (s > 0).sum() == 0:
        res["sentences"] = ["مفيش تحصيل يومي مسجّل للمحفظة دي في الفترة المتاحة."]
        return res

    first = mstart(s[s > 0].index.min())
    hist = []
    k = 1
    while len(hist) < n_hist and k <= 36:
        hm = mstart(m - pd.DateOffset(months=k))
        k += 1
        if hm < first:
            break
        if month_array(s, hm).sum() > 0:
            hist.append(hm)

    rows, curves = [], {}
    for mm in [m] + hist:
        arr = month_array(s, mm)
        dd = min(D, dim(mm))
        cum, tot = float(arr[:dd].sum()), float(arr.sum())
        wd = work_days(entry, mm, dd)
        rows.append({"month": mm, "الشهر": mlabel(mm), "يوم القطع": dd, "التحصيل لحد اليوم": cum,
                     "إجمالي الشهر": tot if mm != m or complete else np.nan,
                     "نسبة المحصّل من الشهر %": (cum / tot * 100) if (tot and (mm != m or complete)) else np.nan,
                     "أيام العمل": wd, "لكل يوم عمل": (cum / wd) if wd else np.nan})
        c = np.cumsum(arr)
        upto = D if mm == m else dim(mm)
        col = np.full(31, np.nan)
        col[:upto] = c[:upto]
        curves[mlabel(mm)] = col
    tab = pd.DataFrame(rows).set_index("month")
    res["table"] = tab
    res["curves"] = pd.DataFrame(curves, index=range(1, 32))
    cur = tab.iloc[0]
    H = tab.iloc[1:]
    res["cum"] = cur["التحصيل لحد اليوم"]
    S = []
    label = mlabel(m, year=False)

    if len(H):
        avg_cum = H["التحصيل لحد اليوم"].mean()
        res["avg_cum"] = avg_cum
        res["vs_avg"] = res["cum"] / avg_cum - 1 if avg_cum else None
        res["rank"] = int((tab["التحصيل لحد اليوم"] > res["cum"]).sum()) + 1
        if res["vs_avg"] is not None:
            w = "أعلى" if res["vs_avg"] >= 0 else "أقل"
            S.append(f"لحد يوم {D}: {label} حصّل {fm(res['cum'])}، {w} من متوسط نفس المدة في آخر "
                     f"{len(H)} شهور ({fm(avg_cum)}) بـ {abs(res['vs_avg']) * 100:.1f}%. "
                     f"ترتيبه {res['rank']} من {len(tab)}.")
        pd_cur = cur["لكل يوم عمل"]
        pd_avg = H["لكل يوم عمل"].mean()
        if pd.notna(pd_cur) and pd.notna(pd_avg) and pd_avg:
            res["vs_avg_pd"] = pd_cur / pd_avg - 1
            w = "أعلى" if res["vs_avg_pd"] >= 0 else "أقل"
            S.append(f"على أساس أيام العمل ({int(cur['أيام العمل'])} يوم عمل لحد يوم {D}): "
                     f"{fm(pd_cur)} لكل يوم، {w} من المتوسط ({fm(pd_avg)}) بـ {abs(res['vs_avg_pd']) * 100:.1f}%.")

        # توقّع نهاية الشهر
        sh = H["نسبة المحصّل من الشهر %"].dropna() / 100
        sh = sh[sh > 0]
        if not complete and res["cum"] > 0 and len(sh) >= 2:
            med = float(sh.median())
            res.update(med_share=med, forecast=res["cum"] / med,
                       fc_low=res["cum"] / float(sh.max()), fc_high=res["cum"] / float(sh.min()))
            S.append(f"تاريخياً بيكون اتحصّل حوالي {med * 100:.0f}% من الشهر لحد يوم {D}. لو {label} مشي زي العادة "
                     f"هيقفل غالباً على {fm(res['forecast'])} (بين {fm(res['fc_low'])} و{fm(res['fc_high'])} "
                     f"حسب أسرع وأبطأ شهر سابق).")

        # أيام التحصيل التقيلة (زي أيام الرواتب)
        prof = []
        for hm in hist:
            arr = month_array(s, hm)
            if arr.sum() > 0:
                col = np.full(31, np.nan)
                col[:len(arr)] = arr / arr.sum()
                prof.append(col)
        if prof:
            avg = np.nanmean(np.vstack(prof), axis=0)
            top = [int(i) + 1 for i in np.argsort(-np.nan_to_num(avg))[:3]]
            res["heavy"] = [(d, float(avg[d - 1])) for d in sorted(top)]
            coming = [(d, v) for d, v in res["heavy"] if d > D]
            if coming and not complete:
                days = "، ".join(str(d) for d, _ in coming)
                S.append(f"لسه جاية أيام تحصيل تقيلة (يوم {days}) وهي تاريخياً بتجيب حوالي "
                         f"{sum(v for _, v in coming) * 100:.0f}% من الشهر لوحدها، فالحكم النهائي بعدها.")
    else:
        S.append(f"لحد يوم {D}: {label} حصّل {fm(res['cum'])}. مفيش شهور سابقة كفاية للمقارنة.")

    if target and not complete:
        left = max(0.0, float(target) - res["cum"])
        rwd = remaining_workdays(m, D)
        res["needed_per_day"] = left / rwd if rwd else None
        if left <= 0:
            S.append(f"التارجت ({fm(target)}) اتحقق خلاص.")
        elif rwd:
            S.append(f"عشان توصل للتارجت ({fm(target)}) محتاج {fm(left)} في {rwd} يوم عمل باقيين، "
                     f"يعني حوالي {fm(res['needed_per_day'])} في اليوم.")
    res["sentences"] = S
    return res


# ---------------------------------------------------------------- الموظفين في نفس المدة
def collectors_period(coll: pd.DataFrame, pid: int, month, day: int, base: str = "prev",
                      n_base: int = 3) -> pd.DataFrame:
    """تحصيل كل موظف من يوم 1 لحد يوم X في الشهر، مقابل نفس المدة في الشهر اللي قبله
    (base='prev') أو متوسط آخر n_base شهور فيها سداد للموظف (base='avg')."""
    cols = ["الموظف", "الشهر الحالي", "الأساس", "الفرق", "النسبة %", "الحالة", "عدد العمليات", "آخر الشهور"]
    if coll is None or coll.empty:
        return pd.DataFrame(columns=cols)
    c = coll if pid == ALL else coll[coll.pid == pid]
    if c.empty:
        return pd.DataFrame(columns=cols)
    m = mstart(month)
    D = max(1, min(int(day), dim(m)))
    c = c.assign(month=c["date"].map(mstart), dom=c["date"].dt.day)
    c = c[c.dom <= c.month.map(lambda x: min(D, dim(x)))]
    months = [mstart(m - pd.DateOffset(months=k)) for k in range(n_base, -1, -1)]
    g = c[c.month.isin(months)].groupby(["collector_id", "month"]).agg(amount=("amount", "sum"), n=("n", "sum"))
    if g.empty:
        return pd.DataFrame(columns=cols)
    amt = g["amount"].unstack("month").reindex(columns=months).fillna(0.0)
    cnt = g["n"].unstack("month").reindex(columns=months).fillna(0.0)
    names = c.drop_duplicates("collector_id").set_index("collector_id")["collector"]
    out = []
    for cid, row in amt.iterrows():
        cur = float(row[m])
        prev = row[months[:-1]]
        if base == "prev":
            b = float(prev.iloc[-1])
        else:
            p = prev[prev > 0]
            b = float(p.mean()) if len(p) else 0.0
        if cur == 0 and b == 0:
            continue
        pct = (cur / b - 1) if b > 0 else None
        if b <= 0:
            st = "جديد"
        elif cur == 0:
            st = "متوقف"
        elif pct >= GROW:
            st = "نمو"
        elif pct <= DROP:
            st = "هبوط"
        else:
            st = "ثبات"
        out.append({"الموظف": names.get(cid, str(cid)) or str(cid), "الشهر الحالي": cur, "الأساس": b,
                    "الفرق": cur - b if b > 0 else np.nan, "النسبة %": pct * 100 if pct is not None else np.nan,
                    "الحالة": st, "عدد العمليات": int(cnt.loc[cid, m]), "آخر الشهور": [float(v) for v in row]})
    df = pd.DataFrame(out, columns=cols)
    return df.sort_values("الفرق", ascending=False, na_position="last").reset_index(drop=True)


def big_single_jumps(coll: pd.DataFrame, pid: int, month, day: int, factor: float = 3.0) -> list[str]:
    """تنبيه: موظف تحصيله في المدة دي أكتر من factor أضعاف أعلى شهر سابق ليه (غالباً دفعة كبيرة)."""
    df = collectors_period(coll, pid, month, day, base="avg")
    out = []
    for _, r in df.iterrows():
        hist = r["آخر الشهور"][:-1]
        mx = max(hist) if hist else 0
        if mx > 0 and r["الشهر الحالي"] > factor * mx:
            out.append(f"{r['الموظف']}: {fm(r['الشهر الحالي'])} مقابل أعلى شهر سابق {fm(mx)} "
                       f"(غالباً دفعة أو دفعات كبيرة استثنائية، راجعها قبل ما تحكم).")
    return out


# ---------------------------------------------------------------- مين السبب؟ (مساهمة كل محفظة/موظف في الفرق)
def contributions(frame: pd.DataFrame, key: str, label_of, month_a, month_b, day: int, pid: int = ALL) -> pd.DataFrame:
    """تحصيل كل محفظة (key='pid') أو موظف (key='collector_id') من يوم 1 لحد يوم X في شهرين،
    والفرق، ونصيب كل واحد من الفرق الكلي. month_a = الشهر الحالي، month_b = الشهر اللي بنقارن بيه."""
    cols = ["الاسم", "الشهر الحالي", "شهر المقارنة", "الفرق", "التغير %", "من الفرق الكلي %"]
    if frame is None or frame.empty:
        return pd.DataFrame(columns=cols)
    f = frame if (pid == ALL or key == "pid") else frame[frame.pid == pid]
    out = {}
    for tag, m in (("a", mstart(month_a)), ("b", mstart(month_b))):
        d = min(int(day), dim(m))
        x = f[(f["date"] >= m) & (f["date"] <= m + pd.Timedelta(days=d - 1))]
        out[tag] = x.groupby(key)["amount"].sum()
    t = pd.DataFrame({"الشهر الحالي": out["a"], "شهر المقارنة": out["b"]}).fillna(0.0)
    if t.empty:
        return pd.DataFrame(columns=cols)
    t["الفرق"] = t["الشهر الحالي"] - t["شهر المقارنة"]
    t["التغير %"] = (t["الشهر الحالي"] / t["شهر المقارنة"].replace(0, np.nan) - 1) * 100
    tot = t["الفرق"].sum()
    t["من الفرق الكلي %"] = t["الفرق"] / tot * 100 if tot else np.nan
    t["الاسم"] = [label_of(k) for k in t.index]
    t = t[(t["الشهر الحالي"] != 0) | (t["شهر المقارنة"] != 0)]
    return t.sort_values("الفرق", ascending=bool(tot < 0)).reset_index(drop=True)[cols]
