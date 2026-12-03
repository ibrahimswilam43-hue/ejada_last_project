"""
المحرّك: كل الحسابات بالكود (مش بالموديل). التحصيل هو الفيصل.
الجمل بتتولّد من الأرقام بقوالب ثابتة، والملاحظات "مرتبطة بالأرقام" مش أسباب مؤكدة.
"""
from __future__ import annotations

__version__ = "2026.12.03-3"

from dataclasses import dataclass

import numpy as np
import pandas as pd

ALL = 0  # معرّف "الشركة كلها"

LEVELS = {
    "green": ("🟢", "ماشي كويس", "#1a9e57"),
    "yellow": ("🟡", "حول المعتاد", "#d9a400"),
    "red": ("🔴", "في تراجع", "#d93a3a"),
    "new": ("🆕", "جديدة / ناشئة", "#3b82f6"),
    "dormant": ("💤", "خامدة", "#5b6678"),
    "gray": ("⚪", "بيانات غير كافية", "#8a94a3"),
}
ORDER = {"red": 0, "yellow": 1, "green": 2, "new": 3, "dormant": 4, "gray": 5}


@dataclass
class Settings:
    window: int = 3             # عدد الشهور الأخيرة اللي بنحكم عليها
    baseline: int = 12          # عدد الشهور السابقة للمقارنة (من أول تحصيل للمحفظة)
    green: float = 1.10         # نسبة >= دي = أخضر
    red: float = 0.85           # نسبة < دي = أحمر
    min_history: int = 4        # أقل عدد شهور تاريخ لنحكم
    min_monthly: float = 10_000.0   # أقل متوسط شهري عشان المحفظة ما تتصنفش "حجم صغير"
    min_payments_best: int = 20     # أقل عدد دفعات في الشهر عشان يتحسب ضمن "أفضل الشهور"


def fm(x) -> str:
    return "—" if x is None or (isinstance(x, float) and np.isnan(x)) else f"{x:,.0f}"


def mshift(ts: pd.Timestamp, k: int) -> pd.Timestamp:
    return ts + pd.DateOffset(months=k)


def ym(ts) -> str:
    return pd.Timestamp(ts).strftime("%Y-%m")


# ---------------------------------------------------------------- السلسلة الشهرية
def build_series(frames: dict, pid: int, asof: pd.Timestamp) -> pd.DataFrame:
    pay, fu, cl, fu_start = frames["pay"], frames["fu"], frames["cl"], frames["fu_start"]

    def sel(d, cols):
        if pid == ALL:
            return d.groupby("month")[cols].sum()
        return d[d.pid == pid].set_index("month")[cols]

    p = sel(pay, ["amount", "n", "collectors"]).rename(
        columns={"amount": "collected", "n": "pay_n", "collectors": "pay_collectors"})
    f = sel(fu, ["n", "collectors"]).rename(columns={"n": "fu_n", "collectors": "fu_collectors"})
    c = sel(cl, ["n", "amount"]).rename(columns={"n": "assigned_n", "amount": "assigned_amt"})
    df = p.join(f, how="outer").join(c, how="outer")
    if df.empty:
        return df
    df = df.reindex(pd.date_range(df.index.min(), asof, freq="MS"))
    zero_cols = ["collected", "pay_n", "pay_collectors", "assigned_n", "assigned_amt", "fu_n", "fu_collectors"]
    for col in zero_cols:
        if col not in df:
            df[col] = 0.0
    df[zero_cols] = df[zero_cols].fillna(0.0)
    # المتابعات مش موجودة قبل الترحيل: ده "مجهول" مش "صفر"
    df.loc[df.index < fu_start, ["fu_n", "fu_collectors"]] = np.nan
    df["workers"] = df[["pay_collectors", "fu_collectors"]].max(axis=1)
    df["ticket"] = df.collected / df.pay_n.replace(0, np.nan)
    df["assigned_avg"] = df.assigned_amt / df.assigned_n.replace(0, np.nan)
    return df


# ---------------------------------------------------------------- الإشارة
DRIVER_COLS = [("workers", "عدد الموظفين الشغالين"), ("assigned_n", "المطالبات المُسندة"),
               ("fu_n", "المتابعات المسجّلة"), ("pay_n", "عدد الدفعات"), ("ticket", "متوسط الدفعة")]


def _drivers(cur: pd.DataFrame, base: pd.DataFrame) -> list[dict]:
    out = []
    if len(base) == 0:
        return out
    for col, label in DRIVER_COLS:
        if col == "ticket":
            cn, bn = cur.pay_n.sum(), base.pay_n.sum()
            if cn <= 0 or bn <= 0:
                continue
            cv, bv = cur.collected.sum() / cn, base.collected.sum() / bn
        else:
            if cur[col].isna().any() or base[col].isna().any():
                continue  # مقارنة غير عادلة (مفيش متابعات قبل الترحيل)
            cv, bv = cur[col].mean(), base[col].mean()
        if bv > 0:
            out.append({"metric": label, "col": col, "cur": cv, "base": bv, "pct": (cv / bv - 1) * 100})
    return sorted(out, key=lambda d: -abs(d["pct"]))


def evaluate(df: pd.DataFrame, asof: pd.Timestamp, s: Settings) -> dict:
    ev = {"level": "gray", "ratio": None, "cur_avg": 0.0, "base_avg": 0.0, "base_months": 0,
          "drivers": [], "sentences": []}
    if df.empty or (df.collected > 0).sum() == 0:
        ev["sentences"] = ["مفيش تحصيل مسجّل لسه."]
        return ev
    cur_idx = pd.date_range(mshift(asof, -(s.window - 1)), asof, freq="MS")
    base_end = mshift(asof, -s.window)
    base_idx = pd.date_range(mshift(base_end, -(s.baseline - 1)), base_end, freq="MS")
    first = df.index[df.collected > 0].min()
    cur = df.reindex(cur_idx)
    base = df.reindex(base_idx)
    base = base[base.index >= first]
    cur_avg = float(cur.collected.fillna(0).mean())
    base_avg = float(base.collected.fillna(0).mean()) if len(base) else 0.0
    ev.update(cur_avg=cur_avg, base_avg=base_avg, base_months=len(base))

    if len(base) < s.min_history:
        ev["level"] = "new"
        ev["sentences"] = [f"محفظة جديدة أو تاريخ تحصيلها قصير ({len(base)} شهر قبل الفترة الحالية)، "
                           f"فمفيش مقارنة عادلة لسه. متوسط التحصيل الحالي {fm(cur_avg)} شهرياً."]
        return ev
    if base_avg < s.min_monthly:
        if cur_avg >= s.min_monthly:
            ev["level"] = "new"
            ev["sentences"] = [f"محفظة ناشئة: التحصيل كان صغير جداً قبل كده (متوسط {fm(base_avg)}) "
                               f"وبقى {fm(cur_avg)} شهرياً، فالنسبة المئوية هتكون مضللة."]
        else:
            ev["sentences"] = ["حجم التحصيل صغير جداً، فالنسب هتكون مضللة."]
        return ev
    act = cur[["assigned_n", "fu_n"]].fillna(0).sum().sum()
    if cur_avg == 0 and act == 0 and base_avg > 0:
        ev["level"] = "dormant"
        ev["sentences"] = [f"مفيش تحصيل ولا متابعات ولا إسناد جديد في آخر {s.window} شهور، "
                           f"بعد ما كان المتوسط {fm(base_avg)} شهرياً. غالباً المحفظة متوقفة."]
        return ev
    if base_avg <= 0:
        ev["sentences"] = ["مفيش متوسط سابق نقارن بيه."]
        return ev

    ratio = cur_avg / base_avg
    pct = (ratio - 1) * 100
    ev["ratio"] = ratio
    ev["level"] = "green" if ratio >= s.green else ("yellow" if ratio >= s.red else "red")
    ev["drivers"] = _drivers(cur, base)

    head = f"التحصيل في آخر {s.window} شهور بمتوسط {fm(cur_avg)} شهرياً"
    tail = f"متوسطكم في الـ {len(base)} شهر اللي قبلها ({fm(base_avg)})"
    if ev["level"] == "green":
        note = " (من قاعدة صغيرة، خد النسبة بحذر)" if ratio > 3 else ""
        ev["sentences"].append(f"{head}، أعلى من {tail} بنسبة {pct:.0f}%{note}.")
    elif ev["level"] == "yellow":
        ev["sentences"].append(f"{head}، قريب من {tail} (فرق {pct:+.0f}%).")
    else:
        ev["sentences"].append(f"{head}، أقل من {tail} بنسبة {abs(pct):.0f}%.")
    big = [d for d in ev["drivers"] if abs(d["pct"]) >= 10][:2]
    if big:
        parts = [f"{d['metric']} {'أعلى' if d['pct'] > 0 else 'أقل'} {abs(d['pct']):.0f}% "
                 f"({fm(d['base'])} ← {fm(d['cur'])})" for d in big]
        ev["sentences"].append("بالتزامن مع: " + "، ".join(parts) + " (ملاحظة مرتبطة، مش سبب مؤكد).")
    fu = next((d for d in ev["drivers"] if d["col"] == "fu_n"), None)
    if ev["level"] == "red" and fu and fu["pct"] >= -10:
        if fu["pct"] > 10:
            ev["sentences"].append("المتابعات المسجّلة زادت لكن التحصيل نزل (مع الانتباه إن تسجيل المتابعات "
                                   "بدأ سبتمبر 2025 وبيكبر مع الوقت)، فالمشكلة غالباً مش في حجم الجهد. "
                                   "راجع جودة الحسابات المُسندة.")
        else:
            ev["sentences"].append("المتابعات المسجّلة لسه بنفس المستوى تقريباً لكن التحصيل نزل، "
                                   "فالمشكلة غالباً مش في حجم الجهد. راجع جودة الحسابات المُسندة.")
    return ev


# ---------------------------------------------------------------- أفضل الشهور والأشهر المشابهة
def best_months(df: pd.DataFrame, s: Settings, n: int = 3) -> pd.DataFrame:
    if df.empty:
        return df
    cand = df[df.pay_n >= s.min_payments_best]
    if cand.empty:
        cand = df[df.collected > 0]
    top = cand.nlargest(n, "collected")
    first = df.index[df.collected > 0].min() if (df.collected > 0).any() else df.index.min()
    rest = df.drop(top.index)
    rest = rest[rest.index >= first]
    med = rest[["collected", "workers", "assigned_n", "pay_n"]].median()
    out = top[["collected", "workers", "assigned_n", "pay_n", "ticket"]].copy()
    out["أعلى من الوسيط بـ %"] = (out.collected / med.collected - 1) * 100 if med.collected else np.nan
    out["وسيط_موظفين"] = med.workers
    out["وسيط_إسناد"] = med.assigned_n
    return out


def similar_months(df: pd.DataFrame, asof: pd.Timestamp, s: Settings, k: int = 3) -> pd.DataFrame:
    """أقرب شهور للوضع الحالي بمتغيرات متاحة في كل التاريخ: الموظفين + حجم وقيمة الإسناد."""
    if df.empty or not (df.collected > 0).any():
        return pd.DataFrame()
    feats = pd.DataFrame({
        "workers": np.log1p(df.workers.fillna(0)),
        "assigned_n": np.log1p(df.assigned_n),
        "assigned_avg": np.log1p(df.assigned_avg.fillna(0)),
    }, index=df.index)
    win = pd.date_range(mshift(asof, -(s.window - 1)), asof, freq="MS")
    first = df.index[df.collected > 0].min()
    cand = feats[(feats.index < win[0]) & (feats.index >= first)]
    cand = cand[(df.loc[cand.index, "workers"] > 0) | (df.loc[cand.index, "collected"] > 0)]
    if len(cand) < 3:
        return pd.DataFrame()
    cur_v = feats.reindex(win).mean()
    sd = cand.std().replace(0, 1).fillna(1)
    dist = (((cand - cur_v) / sd) ** 2).sum(axis=1) ** 0.5
    top = dist.nsmallest(k).index
    cur_avg = df.reindex(win).collected.fillna(0).mean()
    out = df.loc[top, ["collected", "workers", "assigned_n", "fu_n"]].copy()
    out["التشابه (أقل = أقرب)"] = dist.loc[top].round(2)
    out["مقارنة بالحالي %"] = (out.collected / cur_avg - 1) * 100 if cur_avg else np.nan
    return out


def recommendations(df: pd.DataFrame, asof: pd.Timestamp, s: Settings, ev: dict) -> list[str]:
    recs = []
    if df.empty or ev["level"] in ("gray", "new"):
        return recs
    win = pd.date_range(mshift(asof, -(s.window - 1)), asof, freq="MS")
    cur = df.reindex(win)
    best = best_months(df, s, 1)
    if not best.empty:
        m, r = best.index[0], best.iloc[0]
        if m not in win and r.collected > ev["cur_avg"] * 1.05:
            recs.append(
                f"أعلى شهر ليكم كان {ym(m)} بتحصيل {fm(r.collected)}. وقتها كان عدد الموظفين الشغالين "
                f"{fm(r.workers)} (دلوقتي {fm(cur.workers.mean())}) والمطالبات المُسندة {fm(r.assigned_n)} "
                f"(دلوقتي {fm(cur.assigned_n.mean())}). الفروق دي ملاحظة مرتبطة مش سبب مؤكد.")
        elif m in win:
            recs.append(f"أعلى شهر في تاريخكم هو {ym(m)} وهو ضمن الفترة الحالية، يعني إنتم في أفضل مستوياتكم.")
    sim = similar_months(df, asof, s, 1)
    if not sim.empty:
        m, r = sim.index[0], sim.iloc[0]
        rel = r["مقارنة بالحالي %"]
        word = "أعلى" if rel > 0 else "أقل"
        recs.append(f"أقرب شهر لوضعكم الحالي (موظفين وحجم إسناد) كان {ym(m)}، وقتها حصّلتوا {fm(r.collected)} "
                    f"({word} من متوسطكم الحالي بـ {abs(rel):.0f}%).")
    return recs


# ---------------------------------------------------------------- مقارنة فترات
def compare_periods(df: pd.DataFrame, a: tuple, b: tuple) -> pd.DataFrame:
    def stats(rng):
        x = df.reindex(pd.date_range(rng[0], rng[1], freq="MS"))
        cn = x.pay_n.sum()
        w = x.workers.dropna()
        return {
            "عدد الشهور": len(x),
            "إجمالي التحصيل": x.collected.fillna(0).sum(),
            "متوسط التحصيل الشهري": x.collected.fillna(0).mean(),
            "متوسط الموظفين الشغالين": w.mean() if len(w) else np.nan,
            "المطالبات المُسندة (متوسط شهري)": x.assigned_n.mean(),
            "المتابعات المسجّلة (متوسط شهري)": x.fu_n.mean() if not x.fu_n.isna().any() else np.nan,
            "عدد الدفعات (متوسط شهري)": x.pay_n.mean(),
            "متوسط الدفعة": x.collected.sum() / cn if cn else np.nan,
        }
    A, B = stats(a), stats(b)
    out = pd.DataFrame({"الفترة أ": A, "الفترة ب": B})
    out["التغير (أ عن ب) %"] = (out["الفترة أ"] / out["الفترة ب"].replace(0, np.nan) - 1) * 100
    return out


# ---------------------------------------------------------------- نظرة عامة
def evaluate_all(frames: dict, asof: pd.Timestamp, s: Settings) -> pd.DataFrame:
    rows = []
    names = dict(frames["names"])
    names[ALL] = "الشركة كلها"
    pids = [ALL] + sorted({int(p) for p in set(frames["pay"].pid) | set(frames["fu"].pid) | set(frames["cl"].pid)})
    for pid in pids:
        df = build_series(frames, pid, asof)
        ev = evaluate(df, asof, s)
        spark = df.collected.tail(12).tolist() if not df.empty else []
        rows.append({"pid": pid, "name": names.get(pid, str(pid)), "level": ev["level"], "ratio": ev["ratio"],
                     "cur_avg": ev["cur_avg"], "base_avg": ev["base_avg"], "spark": spark,
                     "text": ev["sentences"][0] if ev["sentences"] else ""})
    out = pd.DataFrame(rows)
    out["ord"] = out.level.map(ORDER)
    out["is_all"] = (out.pid != ALL).astype(int)
    return out.sort_values(["is_all", "ord", "base_avg"], ascending=[True, True, False]).drop(columns=["ord", "is_all"])
