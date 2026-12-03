"""
مين بيدفع؟ نموذج بيتعلّم من حقول المطالبة إيه اللي بيأثر على السداد.

الطريقة (نفس طريقة بطاقات التقييم في البنوك، وكلها numpy من غير مكتبات تقيلة):
1. كل حقل بيتقسّم لفئات (أرقام → شرائح، تواريخ → عمر بالسنين، نصوص → أكتر القيم تكراراً).
2. لكل فئة: نسبة السداد، والـ Lift (كام ضعف المتوسط)، والتحصيل.
3. قوة تأثير كل حقل = Information Value (IV).
4. نموذج Logistic على WOE لأقوى الحقول، ويتقيّم على بيانات ماشافهاش (AUC + منحنى الالتقاط).
5. الحقول اللي شكلها بيتحدّث بعد السداد (تسريب) بتتشال من النموذج تلقائياً.
"""
from __future__ import annotations

__version__ = "2026.12.03-3"

import numpy as np
import pandas as pd

MISSING = "غير محدد"
OTHER = "أخرى"


# ---------------------------------------------------------------- الهدف
def build_label(sample: pd.DataFrame, pays: pd.DataFrame, horizon: int, today=None) -> pd.DataFrame:
    """y = دفع أي مبلغ خلال horizon يوم من الإسناد. بنحتفظ بس بالمطالبات اللي عدّى عليها horizon يوم."""
    today = pd.Timestamp(today or pd.Timestamp.today()).normalize()
    df = sample.dropna(subset=["assign_date"]).copy()
    df = df[df["assign_date"] <= today - pd.Timedelta(days=horizon)]
    if pays is None or pays.empty:
        df["paid"] = 0.0
    else:
        p = pays.merge(df[["lead_id", "assign_date"]], on="lead_id")
        p = p[(p["date"] >= p["assign_date"]) & (p["date"] <= p["assign_date"] + pd.Timedelta(days=horizon))]
        df["paid"] = df["lead_id"].map(p.groupby("lead_id")["amount"].sum()).fillna(0.0)
    df["y"] = (df["paid"] > 0).astype(int)
    return df


# ---------------------------------------------------------------- تقسيم الحقول لفئات
def _num_edges(x: pd.Series, k=5):
    v = pd.to_numeric(x, errors="coerce").dropna()
    if v.nunique() <= k:
        return sorted(v.unique().tolist()), True
    qs = np.unique(np.quantile(v, np.linspace(0, 1, k + 1)[1:-1]))
    return [float(q) for q in qs], False


def _fmt(v):
    return f"{v:,.0f}" if abs(v) >= 10 else f"{v:,.2f}".rstrip("0").rstrip(".")


AGE_EDGES = [1, 3, 5, 10]


def make_spec(col: pd.Series, ftype: str, debt_edges=None) -> dict | None:
    s = col
    if ftype == "__amount":
        return {"kind": "edges", "edges": list(debt_edges)}
    if ftype in ("date", "datetime"):
        return {"kind": "age", "edges": AGE_EDGES}
    if ftype == "boolean":
        return {"kind": "bool"}
    if ftype in ("integer", "float", "monetary"):
        e, discrete = _num_edges(s)
        if not e:
            return None
        return {"kind": "values", "values": e} if discrete else {"kind": "edges", "edges": e}
    # نصوص / اختيارات / علاقات
    vc = s.fillna(MISSING).astype(str).value_counts()
    if len(vc) <= 1:
        return None
    keep = [k for k, n in vc.items() if n >= max(20, 0.005 * len(s))][:15]
    if not keep or vc[keep].sum() / vc.sum() < 0.6:  # قيم كتير جداً (زي رقم هوية) → مش مفيد
        return None
    return {"kind": "cat", "keep": keep}


def apply_spec(col: pd.Series, spec: dict, ref_dates: pd.Series | None = None) -> pd.Series:
    k = spec["kind"]
    if k == "bool":
        return col.map(lambda v: "نعم" if v is True else ("لا" if v is False else MISSING))
    if k == "cat":
        s = col.fillna(MISSING).astype(str)
        return s.where(s.isin(spec["keep"]), OTHER)
    if k == "values":
        v = pd.to_numeric(col, errors="coerce")
        return v.map(lambda x: MISSING if pd.isna(x) else (_fmt(x) if x in spec["values"] else OTHER))
    if k == "age":
        d = pd.to_datetime(col, errors="coerce")
        ref = pd.to_datetime(ref_dates) if ref_dates is not None else pd.Timestamp.today()
        yrs = (ref - d).dt.days / 365.25
        e = spec["edges"]
        labels = [f"أقل من {e[0]} سنة"] + [f"{a}-{b} سنين" for a, b in zip(e[:-1], e[1:])] + [f"أكتر من {e[-1]} سنين"]
        return yrs.map(lambda y: MISSING if pd.isna(y) else labels[int(np.searchsorted(e, y, side="right"))])
    e = spec["edges"]  # edges
    v = pd.to_numeric(col, errors="coerce")
    labels = [f"أقل من {_fmt(e[0])}"] + [f"{_fmt(a)} – {_fmt(b)}" for a, b in zip(e[:-1], e[1:])] + [f"{_fmt(e[-1])}+"]
    return v.map(lambda x: MISSING if pd.isna(x) else labels[int(np.searchsorted(e, x, side="right"))])


def bin_order(spec: dict, cats) -> list:
    k = spec["kind"]
    if k == "cat":
        return list(spec["keep"]) + [c for c in (OTHER, MISSING) if c in cats]
    if k in ("edges", "age"):
        e = spec["edges"]
        if k == "age":
            lab = [f"أقل من {e[0]} سنة"] + [f"{a}-{b} سنين" for a, b in zip(e[:-1], e[1:])] + [f"أكتر من {e[-1]} سنين"]
        else:
            lab = [f"أقل من {_fmt(e[0])}"] + [f"{_fmt(a)} – {_fmt(b)}" for a, b in zip(e[:-1], e[1:])] + [f"{_fmt(e[-1])}+"]
        return [x for x in lab + [MISSING] if x in cats]
    if k == "values":
        return [x for x in [_fmt(v) for v in spec["values"]] + [OTHER, MISSING] if x in cats]
    return [x for x in ["نعم", "لا", MISSING] if x in cats]


# ---------------------------------------------------------------- قوة تأثير كل حقل
def profile(df: pd.DataFrame, b: pd.Series, spec: dict) -> pd.DataFrame:
    y = df["y"].values
    P, N = max(y.sum(), 1), max((1 - y).sum(), 1)
    rate0 = y.mean() if len(y) else 0
    g = pd.DataFrame({"bin": b.values, "y": y, "paid": df["paid"].values, "debt": df["amount"].values})
    t = g.groupby("bin").agg(n=("y", "size"), payers=("y", "sum"), paid=("paid", "sum"), debt=("debt", "sum"))
    t = t.reindex([x for x in bin_order(spec, set(t.index))] + [x for x in t.index if x not in bin_order(spec, set(t.index))])
    t["share"] = t["n"] / t["n"].sum() * 100
    t["rate"] = t["payers"] / t["n"] * 100
    t["lift"] = (t["rate"] / 100) / rate0 if rate0 else np.nan
    t["recovery"] = t["paid"] / t["debt"].replace(0, np.nan) * 100
    dp = (t["payers"] + 0.5) / (P + 0.5 * len(t))
    dn = (t["n"] - t["payers"] + 0.5) / (N + 0.5 * len(t))
    t["woe"] = np.log(dp / dn)
    t["iv"] = (dp - dn) * t["woe"]
    return t


def leak_check(t: pd.DataFrame, rate0: float) -> bool:
    big = t[t["share"] >= 0.5]
    return bool(((big["rate"] >= 90) & (rate0 * 100 <= 50)).any() or t["iv"].sum() > 1.5)


def iv_label(iv):
    return "قوي جداً" if iv >= 0.3 else ("قوي" if iv >= 0.1 else ("متوسط" if iv >= 0.02 else "ضعيف"))


# ---------------------------------------------------------------- النموذج
def _auc(y, s):
    y = np.asarray(y)
    order = np.argsort(s)
    ranks = np.empty(len(s))
    ranks[order] = np.arange(1, len(s) + 1)
    # تعادلات: متوسط الرتب
    s_sorted = np.asarray(s)[order]
    i = 0
    while i < len(s_sorted):
        j = i
        while j + 1 < len(s_sorted) and s_sorted[j + 1] == s_sorted[i]:
            j += 1
        if j > i:
            ranks[order[i:j + 1]] = (i + j + 2) / 2
        i = j + 1
    P, N = y.sum(), len(y) - y.sum()
    if P == 0 or N == 0:
        return np.nan
    return (ranks[y == 1].sum() - P * (P + 1) / 2) / (P * N)


def _logit(X, y, l2=1.0, iters=400, lr=0.5):
    n, k = X.shape
    w = np.zeros(k)
    b = np.log((y.mean() + 1e-6) / (1 - y.mean() + 1e-6))
    for _ in range(iters):
        z = np.clip(X @ w + b, -30, 30)
        p = 1 / (1 + np.exp(-z))
        g = p - y
        w -= lr * (X.T @ g / n + l2 * w / n)
        b -= lr * g.mean()
    return w, b


def train(df: pd.DataFrame, metas: list[dict], debt_edges, max_feats=12, seed=7) -> dict:
    """df فيه y, paid, amount, assign_date + الحقول. metas = [{name,label,type}]"""
    rate0 = df["y"].mean()
    feats = []
    specs, bins = {}, {}
    all_metas = [{"name": "amount", "label": "مبلغ المديونية", "type": "__amount"}] + list(metas)
    for m in all_metas:
        if m["name"] not in df.columns:
            continue
        spec = make_spec(df[m["name"]], m["type"], debt_edges)
        if spec is None:
            continue
        b = apply_spec(df[m["name"]], spec, df["assign_date"])
        if b.nunique() < 2:
            continue
        t = profile(df, b, spec)
        leak = leak_check(t, rate0) or m.get("leak_name", False)
        feats.append({"name": m["name"], "label": m["label"], "iv": float(t["iv"].sum()), "table": t, "leak": leak,
                      "leak_reason": "اسم الحقل" if m.get("leak_name") else ("البيانات" if leak else "")})
        specs[m["name"]], bins[m["name"]] = spec, b
    feats.sort(key=lambda f: -f["iv"])
    use = [f for f in feats if not f["leak"] and f["iv"] >= 0.02][:max_feats]
    res = {"features": feats, "used": [f["name"] for f in use], "specs": specs, "rate0": rate0, "n": len(df),
           "auc": np.nan, "capture": None, "model": None}
    if not use or df["y"].sum() < 20:
        return res
    woe = {f["name"]: f["table"]["woe"].to_dict() for f in use}
    X = np.column_stack([bins[f["name"]].map(woe[f["name"]]).fillna(0).values for f in use])
    y = df["y"].values.astype(float)
    rng = np.random.default_rng(seed)
    idx = rng.permutation(len(y))
    cut = int(len(y) * 0.75)
    tr, te = idx[:cut], idx[cut:]
    w, b0 = _logit(X[tr], y[tr])
    s_te = X[te] @ w + b0
    res["auc"] = float(_auc(y[te], s_te))
    # منحنى الالتقاط على بيانات الاختبار: لو اشتغلنا على أعلى x% حسب النموذج، هنمسك كام % من الدافعين والمبالغ
    o = np.argsort(-s_te)
    yt, pt = y[te][o], df["paid"].values[te][o]
    k = np.arange(1, len(o) + 1) / len(o)
    res["capture"] = pd.DataFrame({"claims": k * 100, "payers": np.cumsum(yt) / max(yt.sum(), 1) * 100,
                                   "amount": np.cumsum(pt) / max(pt.sum(), 1e-9) * 100})
    w_full, b_full = _logit(X, y)
    res["model"] = {"w": w_full, "b": b_full, "woe": woe, "feats": [f["name"] for f in use]}
    res["coef"] = pd.DataFrame({"name": [f["name"] for f in use], "label": [f["label"] for f in use], "w": w_full})
    return res


def score(res: dict, df: pd.DataFrame) -> np.ndarray:
    m = res["model"]
    cols = []
    for n in m["feats"]:
        b = apply_spec(df[n], res["specs"][n], df.get("assign_date"))
        cols.append(b.map(m["woe"][n]).fillna(0).values)
    z = np.column_stack(cols) @ m["w"] + m["b"]
    return 1 / (1 + np.exp(-np.clip(z, -30, 30)))


def capture_at(cap: pd.DataFrame, pct: float) -> tuple[float, float]:
    r = cap[cap["claims"] >= pct].iloc[0]
    return float(r["payers"]), float(r["amount"])


def sentences(res: dict, top=5) -> list[str]:
    S = []
    r0 = res["rate0"] * 100
    S.append(f"اتدرّب على {res['n']:,} مطالبة، دفع منهم {r0:.1f}% خلال الفترة المحددة.")
    good = [f for f in res["features"] if not f["leak"]][:top]
    for f in good:
        t = f["table"][f["table"]["share"] >= 1]
        if len(t) < 2:
            continue
        hi, lo = t["lift"].idxmax(), t["lift"].idxmin()
        S.append(f"<b>{f['label']}</b> ({iv_label(f['iv'])}): فئة <b class='num'>{hi}</b> بتدفع "
                 f"×{t.loc[hi, 'lift']:.1f} من المتوسط ({t.loc[hi, 'rate']:.1f}%)، و<b class='num'>{lo}</b> "
                 f"×{t.loc[lo, 'lift']:.2f} بس ({t.loc[lo, 'rate']:.1f}%).")
    if res["capture"] is not None:
        p20, a20 = capture_at(res["capture"], 20)
        S.append(f"النموذج على بيانات ماشافهاش: لو الفريق ركّز على أعلى 20% من المطالبات حسب ترتيبه، هيوصل لـ "
                 f"<b>{p20:.0f}%</b> من الدافعين و<b>{a20:.0f}%</b> من المبالغ المسددة (العشوائي = 20%). "
                 f"دقة الترتيب AUC = {res['auc']:.2f}.")
    leaks = [f["label"] for f in res["features"] if f["leak"]]
    if leaks:
        S.append("اتشالت من النموذج لأنها شكلها بتتحدّث بعد السداد (تسريب): " + "، ".join(leaks[:6]) + ".")
    return S
