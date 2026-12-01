"""
طبقة البيانات: بتسحب سلاسل شهرية لكل محفظة من Odoo (تجميع جوه Odoo، من غير بيانات خام)،
أو تقراها من ملف اللقطة odoo_metadata_7.json (للتجربة بدون اتصال).
"""
from __future__ import annotations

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
