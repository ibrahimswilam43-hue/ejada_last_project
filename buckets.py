"""
فئات المبالغ: التحصيل جاي منين؟
- حسب مبلغ المديونية (المطالبة اللي الدفعة تابعة لها) مقارنةً بالمديونية المُسندة في نفس الفئة.
- حسب مبلغ الدفعة نفسها.
"""
from __future__ import annotations

__version__ = "2026.12.03-3"

import numpy as np
import pandas as pd

from engine import ALL, fm


def _b(x):
    return f'<b class="num">{x}</b>'


def _sel(df, pid, a, b):
    if df is None or df.empty:
        return pd.DataFrame(columns=["bucket", "month", "amount", "n", "debtors"])
    d = df if pid == ALL else df[df.pid == pid]
    return d[(d.month >= a) & (d.month <= b)]


def available(B, kind):
    return B is not None and (B["debt_pay"] is not None if kind == "debt" else not B["pay_size"].empty)


def summary(B, pid, a, b, kind="debt") -> pd.DataFrame:
    labels = B["debt_labels"] if kind == "debt" else B["pay_labels"]
    pay = _sel(B["debt_pay"] if kind == "debt" else B["pay_size"], pid, a, b)
    g = pay.groupby("bucket")[["amount", "n", "debtors"]].sum().reindex(range(len(labels)), fill_value=0.0)
    t = pd.DataFrame({"الفئة": labels, "التحصيل": g["amount"].values, "عدد الدفعات": g["n"].values,
                      "دافعين (مجموع شهري)": g["debtors"].values})
    tot = t["التحصيل"].sum()
    t["من التحصيل %"] = t["التحصيل"] / tot * 100 if tot else np.nan
    t["متوسط الدفعة"] = t["التحصيل"] / t["عدد الدفعات"].replace(0, np.nan)
    if kind == "debt":
        cl = _sel(B["debt_cl"], pid, a, b).groupby("bucket")[["amount", "n"]].sum().reindex(range(len(labels)), fill_value=0.0)
        t["مطالبات مُسندة"] = cl["n"].values
        t["مديونية مُسندة"] = cl["amount"].values
        dt = t["مديونية مُسندة"].sum()
        t["من المديونية %"] = t["مديونية مُسندة"] / dt * 100 if dt else np.nan
        t["التحصيل ÷ المديونية %"] = t["التحصيل"] / t["مديونية مُسندة"].replace(0, np.nan) * 100
        t["الكفاءة"] = t["من التحصيل %"] / t["من المديونية %"].replace(0, np.nan)
    else:
        n = t["عدد الدفعات"].sum()
        t["من عدد الدفعات %"] = t["عدد الدفعات"] / n * 100 if n else np.nan
    return t


def monthly_share(B, pid, a, b, kind="debt") -> pd.DataFrame:
    """شهور × فئات: نسبة كل فئة من تحصيل الشهر."""
    labels = B["debt_labels"] if kind == "debt" else B["pay_labels"]
    pay = _sel(B["debt_pay"] if kind == "debt" else B["pay_size"], pid, a, b)
    if pay.empty:
        return pd.DataFrame()
    p = pay.pivot_table(index="month", columns="bucket", values="amount", aggfunc="sum", fill_value=0.0)
    p = p.reindex(columns=range(len(labels)), fill_value=0.0)
    s = p.div(p.sum(axis=1).replace(0, np.nan), axis=0) * 100
    s.columns = labels
    return s


def sentences(t, prev, kind="debt") -> list[str]:
    S = []
    if t["التحصيل"].sum() <= 0:
        return ["مفيش تحصيل في الفترة دي."]
    top = t.loc[t["التحصيل"].idxmax()]
    if kind == "debt":
        S.append(f"أكبر مصدر للتحصيل: مديونيات {_b(top['الفئة'])} بـ {top['من التحصيل %']:.0f}% من التحصيل "
                 f"({fm(top['التحصيل'])})" + (f"، وهي {top['من المديونية %']:.0f}% من المديونية المُسندة."
                                              if pd.notna(top["من المديونية %"]) else "."))
        e = t[(t["من المديونية %"] >= 3) & t["الكفاءة"].notna()]
        if len(e) >= 2:
            hi, lo = e.loc[e["الكفاءة"].idxmax()], e.loc[e["الكفاءة"].idxmin()]
            S.append(f"أعلى كفاءة: {_b(hi['الفئة'])} بتجيب {hi['من التحصيل %']:.0f}% من التحصيل مقابل "
                     f"{hi['من المديونية %']:.0f}% بس من المديونية (×{hi['الكفاءة']:.1f}).")
            S.append(f"أضعف كفاءة: {_b(lo['الفئة'])} {lo['من المديونية %']:.0f}% من المديونية وبتجيب "
                     f"{lo['من التحصيل %']:.0f}% بس من التحصيل (×{lo['الكفاءة']:.1f}). دي أول فئة تستاهل مراجعة توزيعها.")
    else:
        S.append(f"أكبر حصة من المبلغ: دفعات {_b(top['الفئة'])} بـ {top['من التحصيل %']:.0f}% من التحصيل "
                 f"و{top['من عدد الدفعات %']:.0f}% من عدد الدفعات.")
        small = t.iloc[0]
        if pd.notna(small["من عدد الدفعات %"]):
            S.append(f"الدفعات الصغيرة ({_b(small['الفئة'])}) {small['من عدد الدفعات %']:.0f}% من عدد الدفعات "
                     f"لكن {small['من التحصيل %']:.0f}% بس من المبلغ.")
    if prev is not None and prev["التحصيل"].sum() > 0:
        d = (t["من التحصيل %"] - prev["من التحصيل %"]).fillna(0)
        i = d.abs().idxmax()
        if abs(d[i]) >= 2:
            w = "زادت" if d[i] > 0 else "قلّت"
            S.append(f"مقارنةً بالفترة اللي قبلها بنفس الطول: حصة {_b(t.loc[i, 'الفئة'])} من التحصيل {w} من "
                     f"{prev.loc[i, 'من التحصيل %']:.0f}% لـ {t.loc[i, 'من التحصيل %']:.0f}%.")
    return S
