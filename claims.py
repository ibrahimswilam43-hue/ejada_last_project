"""
بيانات على مستوى المطالبة (crm.lead) من Odoo:
- اكتشاف الحقول المتاحة تلقائياً (عشان النموذج يتعلّم من أي حقل موجود في الشركة).
- عيّنة مطالبات بحقولها + سدادها (للتدريب).
- أيام الإسناد لكل محفظة + سداد كل دُفعة إسناد يوم بيوم.
"""
from __future__ import annotations

__version__ = "2026.12.03-3"

import pandas as pd

from data import DATE_MAX, TZ, _day

USABLE = {"selection", "many2one", "boolean", "integer", "float", "monetary", "date", "datetime", "char"}
SKIP_PREFIX = ("message_", "activity_", "website_", "__", "access_", "rating_", "x_studio_tmp", "my_activity")
SKIP = {"id", "display_name", "create_uid", "write_uid", "write_date", "create_date", "company_id", "currency_id",
        "color", "user_id", "team_id", "email_from", "email_cc", "phone", "mobile", "partner_name", "contact_name",
        "street", "street2", "zip", "website", "description", "name", "ref", "referred", "debitor_id",
        "partner_id", "portfolio_id", "amount", "assign_date", "active"}
# كلمات في اسم الحقل بتقول إنه غالباً بيتحدّث بعد السداد (تسريب): بيتشال من النموذج افتراضياً
LEAK_WORDS = ("paid", "payment", "collect", "remain", "residual", "balance", "stage", "won", "lost", "close",
              "probability", "last_pay", "settle", "followup", "follow_up", "promise", "kanban", "sadad")


def lead_fields(odoo) -> list[dict]:
    f = odoo.call("crm.lead", "fields_get", [], {"attributes": ["type", "string", "relation", "selection", "store"]})
    out = []
    for k, v in f.items():
        if not v.get("store", True) or v.get("type") not in USABLE:
            continue
        if k in SKIP or k.startswith(SKIP_PREFIX):
            continue
        out.append({"name": k, "label": v.get("string") or k, "type": v["type"],
                    "selection": dict(v.get("selection") or []) if v.get("type") == "selection" else None,
                    "leak_name": any(w in k.lower() for w in LEAK_WORDS)})
    out.sort(key=lambda d: (d["leak_name"], d["label"]))
    return out


def _clean(v, meta):
    t = meta["type"]
    if v is False or v is None:
        return None if t not in ("boolean",) else False
    if t == "many2one":
        return v[1] if isinstance(v, (list, tuple)) and len(v) > 1 else str(v)
    if t == "selection":
        return (meta.get("selection") or {}).get(v, v)
    return v


def fetch_sample(odoo, fields_meta, pids, date_from, date_to, limit=15000, extra=()) -> pd.DataFrame:
    """عيّنة مطالبات اتسندت بين تاريخين (الأحدث الأول)، بكل الحقول المختارة."""
    dom = [["assign_date", ">=", str(date_from)[:10]], ["assign_date", "<", str(date_to)[:10]]]
    if pids:
        dom.append(["portfolio_id", "in", list(pids)])
    names = [m["name"] for m in fields_meta]
    rows = odoo.call("crm.lead", "search_read", [dom],
                     {"fields": ["assign_date", "amount", "portfolio_id"] + list(extra) + names, "limit": int(limit),
                      "order": "assign_date desc, id desc", "context": {"active_test": False}})
    meta = {m["name"]: m for m in fields_meta}
    out = []
    for r in rows:
        pf = r.get("portfolio_id")
        row = {"lead_id": r["id"], "assign_date": _day(r.get("assign_date") or None),
               "amount": float(r.get("amount") or 0.0),
               "pid": pf[0] if isinstance(pf, (list, tuple)) and pf else None}
        for n in names:
            row[n] = _clean(r.get(n), meta[n])
        for n in extra:
            v = r.get(n)
            row["_" + n] = v[1] if isinstance(v, (list, tuple)) and len(v) > 1 else (v or "")
        out.append(row)
    return pd.DataFrame(out)


def fetch_payments_for(odoo, link, ids, states, chunk=4000) -> pd.DataFrame:
    """كل الدفعات على المطالبات دي (مبلغ + تاريخ)."""
    out = []
    ids = list(ids)
    for i in range(0, len(ids), chunk):
        rows = odoo.call("request.collection", "search_read",
                         [[[link, "in", ids[i:i + chunk]], ["state", "in", list(states)], ["receipt_date", "<", DATE_MAX]]],
                         {"fields": [link, "amount", "receipt_date"], "context": {"active_test": False}})
        for r in rows:
            v = r.get(link)
            if isinstance(v, (list, tuple)) and v:
                out.append({"lead_id": v[0], "amount": float(r.get("amount") or 0), "date": _day(r.get("receipt_date"))})
    return pd.DataFrame(out, columns=["lead_id", "amount", "date"])


def fetch_assign_days(odoo, since) -> pd.DataFrame:
    """عدد ومبلغ المطالبات المُسندة لكل محفظة في كل يوم."""
    g = odoo.read_group("crm.lead", [["assign_date", ">=", str(since)[:10]], ["assign_date", "<", DATE_MAX]],
                        ["amount:sum"], ["portfolio_id", "assign_date:day"], True, context={"tz": TZ, "active_test": False})
    out = []
    for r in g:
        rng = (r.get("__range") or {}).get("assign_date:day") or {}
        d = _day(rng.get("from"))
        pf = r.get("portfolio_id")
        if d is None or not (isinstance(pf, (list, tuple)) and pf):
            continue
        out.append({"pid": pf[0], "date": d, "n": r.get("__count") or 0, "amount": float(r.get("amount") or 0)})
    return pd.DataFrame(out, columns=["pid", "date", "n", "amount"])


def fetch_batch_payments(odoo, link, states, pid, start, end) -> pd.DataFrame:
    """سداد مطالبات دُفعة إسناد (اتسندت بين start و end) يوم بيوم بتاريخ السداد."""
    end_x = (pd.Timestamp(end) + pd.Timedelta(days=1)).strftime("%Y-%m-%d")
    dom = [["state", "in", list(states)], [f"{link}.assign_date", ">=", pd.Timestamp(start).strftime("%Y-%m-%d")],
           [f"{link}.assign_date", "<", end_x], ["receipt_date", "<", DATE_MAX]]
    if pid:
        dom.append([f"{link}.portfolio_id", "=", int(pid)])
    g = odoo.read_group("request.collection", dom, ["amount:sum", "debtor_id:count_distinct"],
                        ["receipt_date:day"], True, context={"tz": TZ, "active_test": False})
    out = []
    for r in g:
        rng = (r.get("__range") or {}).get("receipt_date:day") or {}
        d = _day(rng.get("from"))
        if d is not None:
            out.append({"date": d, "amount": float(r.get("amount") or 0), "n": r.get("__count") or 0,
                        "debtors": r.get("debtor_id") or 0})
    return pd.DataFrame(out, columns=["date", "amount", "n", "debtors"])


def fetch_batch_profile(odoo, field, pid, start, end, ftype=None, selection=None) -> pd.DataFrame:
    """تكوين دُفعة الإسناد حسب حقل (عدد + مبلغ لكل قيمة)."""
    end_x = (pd.Timestamp(end) + pd.Timedelta(days=1)).strftime("%Y-%m-%d")
    dom = [["assign_date", ">=", pd.Timestamp(start).strftime("%Y-%m-%d")], ["assign_date", "<", end_x]]
    if pid:
        dom.append(["portfolio_id", "=", int(pid)])
    g = odoo.read_group("crm.lead", dom, ["amount:sum"], [field], True, context={"active_test": False})
    out = []
    for r in g:
        v = r.get(field)
        if isinstance(v, (list, tuple)):
            v = v[1] if len(v) > 1 else v[0]
        if ftype == "boolean":
            lab = "نعم" if v is True else "لا"
        elif v in (False, None, ""):
            lab = "غير محدد"
        else:
            lab = str((selection or {}).get(v, v))
        out.append({"value": lab, "n": r.get("__count") or 0,
                    "amount": float(r.get("amount") or 0)})
    return pd.DataFrame(out, columns=["value", "n", "amount"])
