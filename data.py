"""
طبقة البيانات: بتسحب سلاسل شهرية لكل محفظة من Odoo (تجميع جوه Odoo، من غير بيانات خام)،
أو تقراها من ملف اللقطة odoo_metadata_7.json (للتجربة بدون اتصال).
"""
from __future__ import annotations

__version__ = "2026.12.03-3"

import datetime as _dt

import pandas as pd

DATE_MIN, DATE_MAX = "2000-01-01", "2099-12-31"  # حماية من التواريخ التالفة


def _flatten(groups, rel_key, month_key, metrics):
    out = []
    for g in groups:
        rng = (g.get("__range") or {}).get(month_key) or {}
        month = (rng.get("from") or "")[:10]
        if not month:
            continue
        v = g.get(rel_key)
        pid = v[0] if isinstance(v, (list, tuple)) and v else None
        row = {"month": month, "portfolio_id": pid, "n": g.get("__count")}
        row.update({m: g.get(m) for m in metrics})
        out.append(row)
    return out


def _df(rows, rename):
    df = pd.DataFrame(rows)
    if df.empty:
        return pd.DataFrame(columns=["pid", "month"] + list(rename.values()))
    df = df.dropna(subset=["portfolio_id"]).copy()
    df["pid"] = df["portfolio_id"].astype(int)
    df["month"] = pd.to_datetime(df["month"], errors="coerce")
    df = df.dropna(subset=["month"]).rename(columns=rename)
    cols = ["pid", "month"] + list(rename.values())
    df = df[cols]
    for c in rename.values():  # أرقام صريحة (Odoo ممكن يرجّع None/False)
        df[c] = pd.to_numeric(df[c], errors="coerce").fillna(0.0)
    return df


def frames_from_rows(pay_rows, fu_rows, cl_rows, names):
    pay = _df(pay_rows, {"amount": "amount", "n": "n", "collector_id": "collectors", "debtor_id": "debtors"})
    fu = _df(fu_rows, {"n": "n", "collector_id": "collectors", "claim_id": "claims"})
    cl = _df(cl_rows, {"n": "n", "amount": "amount", "debitor_id": "debtors"})
    fu_start = fu["month"].min() if not fu.empty else pd.Timestamp("2025-09-01")
    return {"pay": pay, "fu": fu, "cl": cl, "fu_start": fu_start, "names": names}


def from_snapshot(d: dict):
    names = {int(k): v for k, v in d["portfolios"].items()}
    return frames_from_rows(
        d["payments_pf_month"]["rows"], d["followups_real_pf_month"]["rows"],
        d["claims_assigned_pf_month"]["rows"], names)


def fetch(odoo, states):
    """سحب مباشر من Odoo (3 تجميعات سريعة: تحصيل، متابعات حقيقية، مطالبات مُسندة)."""
    states = list(states)
    pf = odoo.call("res.portfolio", "search_read", [[]],
                   {"fields": ["display_name"], "limit": 500, "context": {"active_test": False}})
    names = {p["id"]: p["display_name"].strip() for p in pf}

    pay = odoo.read_group(
        "request.collection",
        [["state", "in", states], ["receipt_date", ">", DATE_MIN], ["receipt_date", "<", DATE_MAX]],
        ["amount:sum", "collector_id:count_distinct", "debtor_id:count_distinct"],
        ["claim_type", "receipt_date:month"], True)
    fu = odoo.read_group(
        "debtor.followup", [["is_imported", "=", False]],  # نستبعد المتابعات المستوردة
        ["collector_id:count_distinct", "claim_id:count_distinct"],
        ["portfolio_id", "create_date:month"], True)
    cl = odoo.read_group(
        "crm.lead", [["assign_date", ">", DATE_MIN], ["assign_date", "<", DATE_MAX]],
        ["amount:sum", "debitor_id:count_distinct"],
        ["portfolio_id", "assign_date:month"], True)  # True = يشمل المؤرشف

    return frames_from_rows(
        _flatten(pay, "claim_type", "receipt_date:month", ["amount", "collector_id", "debtor_id"]),
        _flatten(fu, "portfolio_id", "create_date:month", ["collector_id", "claim_id"]),
        _flatten(cl, "portfolio_id", "assign_date:month", ["amount", "debitor_id"]),
        names)


# ---------------------------------------------------------------- بيانات يومية (نبض الشهر + الموظفين + الذكاء الاصطناعي)
TZ = "Asia/Riyadh"
TZ_HOURS = 3
DAILY_DAYS = 400       # كام يوم لورا نسحب فيهم التحصيل اليومي لكل محفظة
COLLECTOR_DAYS = 200   # كام يوم لورا نسحب فيهم تحصيل كل موظف يوم بيوم


def _day(s):
    """Odoo بيرجّع حدود اليوم للحقول datetime بتوقيت UTC، فبنرجّعها لتوقيت الرياض."""
    if not s:
        return None
    ts = pd.Timestamp(s)
    if len(str(s)) > 10:
        ts = ts + pd.Timedelta(hours=TZ_HOURS)
    return ts.normalize()


def _rel(v):
    if isinstance(v, (list, tuple)) and v:
        return v[0], (v[1] if len(v) > 1 else None)
    return None, None


def _day_rows(groups, range_key, rels=(), metrics=()):
    out = []
    for g in groups:
        rng = (g.get("__range") or {}).get(range_key) or {}
        d = _day(rng.get("from"))
        if d is None:
            continue
        row = {"date": d, "n": g.get("__count") or 0}
        for key, id_col, name_col in rels:
            i, nm = _rel(g.get(key))
            row[id_col] = i
            if name_col:
                row[name_col] = nm
        for m in metrics:
            row[m] = g.get(m)
        out.append(row)
    return pd.DataFrame(out)


def _num(df, cols):
    for c in cols:
        df[c] = pd.to_numeric(df[c], errors="coerce").fillna(0.0)
    return df


def empty_extra():
    return {
        "daily": pd.DataFrame(columns=["pid", "date", "amount", "n", "debtors"]),
        "entry": pd.DataFrame(columns=["date", "n"]),
        "coll": pd.DataFrame(columns=["pid", "collector_id", "collector", "date", "amount", "n"]),
    }


def fetch_extra(odoo, states):
    """3 تجميعات يومية:
    daily: التحصيل اليومي لكل محفظة (بتاريخ السداد).
    entry: عدد الإدخالات في كل يوم (بتاريخ الإدخال create_date) = يوم عمل لو فيه إدخال.
    coll : تحصيل كل موظف في كل محفظة يوم بيوم (لمقارنة الموظفين في نفس المدة).
    """
    states = list(states)
    today = _dt.date.today()
    since_d = (today - _dt.timedelta(days=DAILY_DAYS)).replace(day=1).isoformat()
    since_c = (today - _dt.timedelta(days=COLLECTOR_DAYS)).replace(day=1).isoformat()
    ctx = {"context": {"tz": TZ}}

    daily = odoo.read_group(
        "request.collection",
        [["state", "in", states], ["receipt_date", ">=", since_d], ["receipt_date", "<", DATE_MAX]],
        ["amount:sum", "debtor_id:count_distinct"], ["claim_type", "receipt_date:day"], True, **ctx)
    entry = odoo.read_group(
        "request.collection", [["create_date", ">=", since_d]],
        ["amount:sum"], ["create_date:day"], True, **ctx)
    coll = odoo.read_group(
        "request.collection",
        [["state", "in", states], ["receipt_date", ">=", since_c], ["receipt_date", "<", DATE_MAX]],
        ["amount:sum"], ["claim_type", "collector_id", "receipt_date:day"], True, **ctx)

    out = empty_extra()
    d = _day_rows(daily, "receipt_date:day", [("claim_type", "pid", None)], ["amount", "debtor_id"])
    if not d.empty:
        d = d.dropna(subset=["pid"]).rename(columns={"debtor_id": "debtors"})
        d["pid"] = d["pid"].astype(int)
        out["daily"] = _num(d[["pid", "date", "amount", "n", "debtors"]], ["amount", "n", "debtors"])
    e = _day_rows(entry, "create_date:day")
    if not e.empty:
        out["entry"] = e.groupby("date", as_index=False)["n"].sum()
    c = _day_rows(coll, "receipt_date:day",
                  [("claim_type", "pid", None), ("collector_id", "collector_id", "collector")], ["amount"])
    if not c.empty:
        c = c.dropna(subset=["pid", "collector_id"])
        c["pid"] = c["pid"].astype(int)
        c["collector_id"] = c["collector_id"].astype(int)
        c["collector"] = c["collector"].fillna("").astype(str).str.strip()
        out["coll"] = _num(c[["pid", "collector_id", "collector", "date", "amount", "n"]], ["amount", "n"])
    return out


# ---------------------------------------------------------------- فئات المبالغ (المديونية والدفعة)
BUCKET_MONTHS = 13  # كام شهر لورا


def bucket_ranges(edges):
    """edges = [1000, 3000, ...] → [(0,1000), (1000,3000), ..., (last, None)]"""
    e = sorted({float(x) for x in edges if float(x) > 0})
    lo = [0.0] + e
    hi = e + [None]
    return list(zip(lo, hi))


def bucket_label(lo, hi):
    if hi is None:
        return f"{lo:,.0f}+"
    if lo <= 0:
        return f"أقل من {hi:,.0f}"
    return f"{lo:,.0f} – {hi:,.0f}"


def link_candidates(odoo):
    """الحقول في الدفعة (request.collection) اللي بتشاور على المطالبة (crm.lead)."""
    f = odoo.call("request.collection", "fields_get", [], {"attributes": ["type", "relation", "string"]})
    out = [(k, v.get("string", k)) for k, v in f.items() if v.get("type") == "many2one" and v.get("relation") == "crm.lead"]
    out.sort(key=lambda kv: (0 if any(w in kv[0] for w in ("claim", "lead")) else 1, kv[0]))
    return out


def _bdf(groups, rel_key, month_key, metrics, rename, b):
    return _df(_flatten(groups, rel_key, month_key, metrics), rename).assign(bucket=b)


def _cat(parts, rename):
    cols = ["pid", "month"] + list(rename.values()) + ["bucket"]
    parts = [p for p in parts if not p.empty]
    return pd.concat(parts, ignore_index=True) if parts else pd.DataFrame(columns=cols)


def fetch_buckets(odoo, states, debt_edges, pay_edges, link=None):
    """3 أنواع تجميع لكل فئة:
    debt_pay : التحصيل حسب مبلغ المطالبة اللي الدفعة تابعة لها (محتاج حقل ربط الدفعة بالمطالبة).
    debt_cl  : المطالبات المُسندة حسب مبلغها (عدد + إجمالي مديونية).
    pay_size : التحصيل حسب مبلغ الدفعة نفسها (شغال دايماً).
    """
    states = list(states)
    since = (pd.Timestamp.today().normalize().replace(day=1) - pd.DateOffset(months=BUCKET_MONTHS - 1)).strftime("%Y-%m-%d")
    base_pay = [["state", "in", states], ["receipt_date", ">=", since], ["receipt_date", "<", DATE_MAX]]
    dp, dc, ps = [], [], []
    pay_ren = {"amount": "amount", "n": "n", "debtor_id": "debtors"}
    cl_ren = {"amount": "amount", "n": "n", "debitor_id": "debtors"}
    for b, (lo, hi) in enumerate(bucket_ranges(debt_edges)):
        rng_cl = [["amount", ">=", lo]] + ([["amount", "<", hi]] if hi else [])
        g = odoo.read_group("crm.lead", [["assign_date", ">=", since], ["assign_date", "<", DATE_MAX]] + rng_cl,
                            ["amount:sum", "debitor_id:count_distinct"], ["portfolio_id", "assign_date:month"], True)
        dc.append(_bdf(g, "portfolio_id", "assign_date:month", ["amount", "debitor_id"], cl_ren, b))
        if link:
            rng = [[f"{link}.amount", ">=", lo]] + ([[f"{link}.amount", "<", hi]] if hi else [])
            g = odoo.read_group("request.collection", base_pay + rng, ["amount:sum", "debtor_id:count_distinct"],
                                ["claim_type", "receipt_date:month"], True)
            dp.append(_bdf(g, "claim_type", "receipt_date:month", ["amount", "debtor_id"], pay_ren, b))
    for b, (lo, hi) in enumerate(bucket_ranges(pay_edges)):
        rng = [["amount", ">=", lo]] + ([["amount", "<", hi]] if hi else [])
        g = odoo.read_group("request.collection", base_pay + rng, ["amount:sum", "debtor_id:count_distinct"],
                            ["claim_type", "receipt_date:month"], True)
        ps.append(_bdf(g, "claim_type", "receipt_date:month", ["amount", "debtor_id"], pay_ren, b))
    return {
        "debt_pay": _cat(dp, pay_ren) if link else None,
        "debt_cl": _cat(dc, cl_ren),
        "pay_size": _cat(ps, pay_ren),
        "debt_labels": [bucket_label(lo, hi) for lo, hi in bucket_ranges(debt_edges)],
        "pay_labels": [bucket_label(lo, hi) for lo, hi in bucket_ranges(pay_edges)],
        "link": link,
    }
