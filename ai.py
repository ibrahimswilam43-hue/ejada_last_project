"""
اسأل بياناتك: Claude بيختار أداة، والكود هو اللي بيحسب، وClaude بيصيغ الإجابة.
الموديل مش بيشوف أي بيانات مديونين، بس أرقام مجمّعة وأسماء المحافظ والموظفين.
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd
import requests

import engine as E
import pace as P

API_URL = "https://api.anthropic.com/v1/messages"
DEFAULT_MODEL = "claude-sonnet-5-5"
MAX_STEPS = 8

TOOLS = [
    {"name": "list_portfolios",
     "description": "كل المحافظ (الشركات) مع حالتها الحالية: المستوى، متوسط التحصيل في آخر شهور الحكم، والمتوسط السابق. "
                    "استخدمها لما السؤال عن المحافظ عموماً أو لما تحتاج تعرف اسم محفظة بالظبط.",
     "input_schema": {"type": "object", "properties": {}}},
    {"name": "portfolio_health",
     "description": "الحكم على محفظة (أو الشركة كلها): المستوى، الجمل التفسيرية، والعوامل المرتبطة بالتغير "
                    "(الموظفين، الإسناد، المتابعات، عدد الدفعات، متوسط الدفعة).",
     "input_schema": {"type": "object", "properties": {
         "portfolio": {"type": "string", "description": "اسم المحفظة أو رقمها. فاضي = الشركة كلها"}}}},
    {"name": "monthly_series",
     "description": "السلسلة الشهرية لمحفظة: التحصيل، عدد الدفعات، الموظفين الشغالين، المطالبات المُسندة، المتابعات، متوسط الدفعة.",
     "input_schema": {"type": "object", "properties": {
         "portfolio": {"type": "string"},
         "start": {"type": "string", "description": "YYYY-MM"},
         "end": {"type": "string", "description": "YYYY-MM"}}}},
    {"name": "compare_periods",
     "description": "مقارنة فترتين (كل فترة من شهر لشهر) لمحفظة: إجمالي ومتوسط التحصيل، الموظفين، الإسناد، المتابعات، الدفعات.",
     "input_schema": {"type": "object", "properties": {
         "portfolio": {"type": "string"},
         "a_start": {"type": "string"}, "a_end": {"type": "string"},
         "b_start": {"type": "string"}, "b_end": {"type": "string"}},
         "required": ["a_start", "a_end", "b_start", "b_end"]}},
    {"name": "month_pace",
     "description": "نبض الشهر: التحصيل من يوم 1 لحد يوم معيّن مقارنةً بنفس المدة في الشهور السابقة، "
                    "لكل يوم عمل، وتوقّع نهاية الشهر بمدى، والأيام التقيلة (زي أيام الرواتب)، والمطلوب يومياً لو فيه تارجت.",
     "input_schema": {"type": "object", "properties": {
         "portfolio": {"type": "string"},
         "month": {"type": "string", "description": "YYYY-MM. فاضي = الشهر الجاري"},
         "day": {"type": "integer", "description": "يوم القطع. فاضي = آخر يوم فيه بيانات"},
         "n_hist": {"type": "integer", "description": "عدد الشهور السابقة للمقارنة (افتراضي 6)"},
         "target": {"type": "number"}}}},
    {"name": "collectors",
     "description": "أداء الموظفين (المحصّلين) من يوم 1 لحد يوم معيّن في شهر، مقابل نفس المدة في الشهر اللي قبله "
                    "أو متوسط آخر 3 شهور. بيرجّع لكل موظف: التحصيل، الأساس، الفرق، النسبة، الحالة (نمو/ثبات/هبوط/جديد/متوقف).",
     "input_schema": {"type": "object", "properties": {
         "portfolio": {"type": "string"},
         "month": {"type": "string"},
         "day": {"type": "integer"},
         "base": {"type": "string", "enum": ["prev", "avg"]},
         "status": {"type": "string", "enum": ["نمو", "ثبات", "هبوط", "جديد", "متوقف"]},
         "name_contains": {"type": "string"},
         "sort": {"type": "string", "enum": ["الفرق", "النسبة %", "الشهر الحالي"]},
         "ascending": {"type": "boolean"},
         "limit": {"type": "integer"}}}},
    {"name": "daily_payments",
     "description": "التحصيل اليومي (بتاريخ السداد) لمحفظة بين تاريخين، بحد أقصى 92 يوم، مع عدد الدفعات وهل اليوم يوم عمل.",
     "input_schema": {"type": "object", "properties": {
         "portfolio": {"type": "string"},
         "start": {"type": "string", "description": "YYYY-MM-DD"},
         "end": {"type": "string", "description": "YYYY-MM-DD"}},
         "required": ["start", "end"]}},
]

SYSTEM = """إنت محلل بيانات تحصيل لشركة {company}. بترد بالعامية المصرية، باختصار ووضوح.

القواعد:
- أي رقم في إجابتك لازم يكون جاي من نتيجة أداة. ممنوع تخمّن أو تفتكر أرقام.
- لو محتاج حساب بسيط (فرق أو نسبة) على أرقام رجعت من أداة، مسموح، وقول إنه محسوب.
- لو السؤال محتاج بيانات مش موجودة في الأدوات، قول كده بصراحة واقترح أقرب حاجة متاحة.
- العلاقات بين الأرقام "مرتبطة" مش "أسباب مؤكدة". متقولش "بسبب" إلا لو واضح.
- اذكر الفترة والمحفظة اللي حسبت عليها. الشهر اللي لسه ماخلصش لازم يتقارن بنفس المدة مش بالشهر كامل.
- الأرقام بالريال، اكتبها بفواصل الآلاف. ابدأ بالإجابة المباشرة، بعدين التفاصيل في نقط قليلة.

معلومات:
- النهارده {today}. آخر شهر مكتمل محسوب في الحكم: {asof}. البيانات اليومية متاحة من {daily_from}.
- التحصيل = الدفعات في الحالات: {states}.
- "الموظف الشغّال" = أكبر عدد محصّلين ظهروا في الدفعات أو المتابعات في الشهر.
- المتابعات المسجّلة بدأت {fu_start} وبتكبر مع الوقت، فمقارنتها بالماضي ممكن تبالغ.
- يوم العمل = يوم فيه إدخال سداد في السيستم. الويك إند الجمعة والسبت.
- إعدادات الحكم: آخر {window} شهور مقابل {baseline} شهر قبلها. أخضر ≥ {green}%، أحمر < {red}% من المتوسط السابق.
"""


def _clean(x):
    if isinstance(x, (np.floating, float)):
        return None if (x is None or np.isnan(x)) else round(float(x), 2)
    if isinstance(x, (np.integer,)):
        return int(x)
    if isinstance(x, pd.Timestamp):
        return x.strftime("%Y-%m-%d")
    if isinstance(x, dict):
        return {str(k): _clean(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_clean(v) for v in x]
    return x


def _month(s, default):
    if not s:
        return default
    try:
        return P.mstart(pd.Timestamp(str(s)[:7] + "-01"))
    except Exception:  # noqa: BLE001
        return default


class Toolbox:
    def __init__(self, frames, extra, settings, asof, names, today=None):
        self.f, self.x, self.S, self.asof = frames, extra, settings, asof
        self.names = dict(names)
        self.names[E.ALL] = "الشركة كلها"
        self.today = pd.Timestamp(today or pd.Timestamp.today()).normalize()

    # ---- مساعدات
    def pid(self, p):
        if p in (None, "", "all", "ALL", "الكل", "الشركة كلها", "الشركة", 0, "0"):
            return E.ALL
        sp = str(p).strip()
        if sp.isdigit() and int(sp) in self.names:
            return int(sp)
        for k, v in self.names.items():
            if str(v).strip() == sp:
                return k
        hits = [k for k, v in self.names.items() if sp.lower() in str(v).lower() or str(v).lower() in sp.lower()]
        if len(hits) == 1:
            return hits[0]
        if hits:
            raise ValueError("الاسم ده بيطابق أكتر من محفظة: " + "، ".join(self.names[h] for h in hits[:8]))
        raise ValueError(f"مفيش محفظة اسمها '{p}'. استخدم list_portfolios.")

    def cur_month(self):
        ms = P.months_available(self.x["daily"])
        return ms[-1] if ms else P.mstart(self.today)

    # ---- الأدوات (كل أداة بترجع: data للموديل، table للعرض)
    def list_portfolios(self):
        ov = E.evaluate_all(self.f, self.asof, self.S)
        t = pd.DataFrame({"المحفظة": ov["name"], "الحالة": ov["level"].map(lambda l: E.LEVELS[l][1]),
                          "متوسط آخر الشهور": ov["cur_avg"], "المتوسط السابق": ov["base_avg"],
                          "النسبة من المعتاد %": ov["ratio"] * 100})
        return t.to_dict("records"), t

    def portfolio_health(self, portfolio=None):
        pid = self.pid(portfolio)
        df = E.build_series(self.f, pid, self.asof)
        ev = E.evaluate(df, self.asof, self.S)
        data = {"المحفظة": self.names[pid], "المستوى": E.LEVELS[ev["level"]][1],
                "متوسط آخر الشهور": ev["cur_avg"], "المتوسط السابق": ev["base_avg"],
                "شهور المقارنة": ev["base_months"], "الجمل": ev["sentences"],
                "العوامل": [{k: d[k] for k in ("metric", "cur", "base", "pct")} for d in ev["drivers"]],
                "ملاحظات": E.recommendations(df, self.asof, self.S, ev)}
        t = pd.DataFrame(data["العوامل"]).rename(columns={"metric": "العامل", "cur": "الحالي", "base": "السابق",
                                                         "pct": "التغير %"})
        return data, t

    def monthly_series(self, portfolio=None, start=None, end=None):
        pid = self.pid(portfolio)
        df = E.build_series(self.f, pid, self.asof)
        if df.empty:
            return {"المحفظة": self.names[pid], "rows": []}, pd.DataFrame()
        a = _month(start, df.index[-24] if len(df) > 24 else df.index[0])
        b = _month(end, df.index[-1])
        x = df[(df.index >= a) & (df.index <= b)][["collected", "pay_n", "workers", "assigned_n", "fu_n", "ticket"]]
        x = x.rename(columns={"collected": "التحصيل", "pay_n": "عدد الدفعات", "workers": "موظفين شغالين",
                              "assigned_n": "مطالبات مُسندة", "fu_n": "متابعات", "ticket": "متوسط الدفعة"})
        x.index = [E.ym(i) for i in x.index]
        x.index.name = "الشهر"
        return {"المحفظة": self.names[pid], "rows": x.reset_index().to_dict("records")}, x

    def compare_periods(self, a_start, a_end, b_start, b_end, portfolio=None):
        pid = self.pid(portfolio)
        df = E.build_series(self.f, pid, self.asof)
        A = (_month(a_start, None), _month(a_end, None))
        B = (_month(b_start, None), _month(b_end, None))
        if None in A + B:
            raise ValueError("التواريخ لازم تكون بالشكل YYYY-MM")
        c = E.compare_periods(df, A, B)
        c.index.name = "المقياس"
        return {"المحفظة": self.names[pid], "الفترة أ": f"{E.ym(A[0])} → {E.ym(A[1])}",
                "الفترة ب": f"{E.ym(B[0])} → {E.ym(B[1])}", "النتيجة": c.reset_index().to_dict("records")}, c

    def month_pace(self, portfolio=None, month=None, day=None, n_hist=6, target=None):
        pid = self.pid(portfolio)
        m = _month(month, self.cur_month())
        d = int(day) if day else P.default_day(self.x["daily"], m, self.today)
        r = P.pace(self.x["daily"], self.x["entry"], pid, m, d, int(n_hist or 6), target)
        t = r["table"].set_index("الشهر")
        data = {"المحفظة": self.names[pid], "الشهر": P.mlabel(m), "يوم القطع": r["day"],
                "الشهر مكتمل": r["complete"], "الجمل": r["sentences"], "التوقع": r["forecast"],
                "أقل توقع": r["fc_low"], "أعلى توقع": r["fc_high"],
                "الأيام التقيلة": [{"اليوم": d_, "نسبة من الشهر %": v * 100} for d_, v in r["heavy"]],
                "الجدول": t.reset_index().to_dict("records")}
        return data, t

    def collectors(self, portfolio=None, month=None, day=None, base="prev", status=None,
                   name_contains=None, sort="الفرق", ascending=False, limit=15):
        pid = self.pid(portfolio)
        m = _month(month, self.cur_month())
        d = int(day) if day else P.default_day(self.x["daily"], m, self.today)
        df = P.collectors_period(self.x["coll"], pid, m, d, base or "prev")
        total = len(df)
        counts = df["الحالة"].value_counts().to_dict() if total else {}
        if status:
            df = df[df["الحالة"] == status]
        if name_contains:
            df = df[df["الموظف"].str.contains(str(name_contains), regex=False)]
        if sort in df.columns:
            df = df.sort_values(sort, ascending=bool(ascending), na_position="last")
        df = df.head(int(limit or 15))
        show = df.drop(columns=["آخر الشهور"])
        return {"المحفظة": self.names[pid], "الشهر": P.mlabel(m), "من يوم 1 لحد يوم": d,
                "الأساس": "نفس المدة في الشهر اللي قبله" if base != "avg" else "متوسط نفس المدة في آخر 3 شهور",
                "عدد الموظفين": total, "توزيع الحالات": counts,
                "تنبيهات": P.big_single_jumps(self.x["coll"], pid, m, d),
                "الموظفين": show.to_dict("records")}, show.set_index("الموظف")

    def daily_payments(self, start, end, portfolio=None):
        pid = self.pid(portfolio)
        a, b = pd.Timestamp(start).normalize(), pd.Timestamp(end).normalize()
        if (b - a).days > 92:
            a = b - pd.Timedelta(days=92)
        dd = self.x["daily"]
        d = dd if pid == E.ALL else dd[dd.pid == pid]
        g = d[(d.date >= a) & (d.date <= b)].groupby("date")[["amount", "n"]].sum()
        idx = pd.date_range(a, b, freq="D")
        g = g.reindex(idx, fill_value=0.0)
        ent = self.x["entry"].set_index("date")["n"].reindex(idx, fill_value=0) if not self.x["entry"].empty else None
        t = pd.DataFrame({"اليوم": [P.mlabel(i, False) + f" {i.day}" for i in idx],
                          "التاريخ": [i.strftime("%Y-%m-%d") for i in idx],
                          "التحصيل": g["amount"].values, "عدد الدفعات": g["n"].values,
                          "يوم عمل": (ent > 0).values if ent is not None else None}).set_index("التاريخ")
        return {"المحفظة": self.names[pid], "rows": t.reset_index().to_dict("records")}, t

    def run(self, name, args):
        fn = getattr(self, name, None)
        if name not in {t["name"] for t in TOOLS} or fn is None:
            raise ValueError(f"أداة غير معروفة: {name}")
        return fn(**(args or {}))


def _call(api_key, model, system, messages):
    r = requests.post(API_URL, timeout=120, headers={
        "x-api-key": api_key, "anthropic-version": "2023-06-01", "content-type": "application/json"},
        json={"model": model, "max_tokens": 2500, "system": system, "tools": TOOLS, "messages": messages})
    if r.status_code != 200:
        raise RuntimeError(f"خطأ من Claude API ({r.status_code}): {r.text[:300]}")
    return r.json()


def ask(question, history, toolbox: Toolbox, api_key, model=None, context=None):
    """بيرجّع (الإجابة، trace). trace = [{tool, input, table, error}] عشان زرار "إزاي اتحسب"."""
    ctx = dict(context or {})
    system = SYSTEM.format(**ctx)
    msgs = []
    for h in history[-6:]:
        msgs.append({"role": h["role"], "content": h["content"]})
    msgs.append({"role": "user", "content": question})
    trace = []
    for _ in range(MAX_STEPS):
        resp = _call(api_key, model or DEFAULT_MODEL, system, msgs)
        content = resp.get("content", [])
        msgs.append({"role": "assistant", "content": content})
        uses = [b for b in content if b.get("type") == "tool_use"]
        if resp.get("stop_reason") != "tool_use" or not uses:
            text = "\n".join(b.get("text", "") for b in content if b.get("type") == "text").strip()
            return text or "مقدرتش أطلع إجابة.", trace
        results = []
        for u in uses:
            item = {"tool": u["name"], "input": u.get("input") or {}, "table": None, "error": None}
            try:
                data, table = toolbox.run(u["name"], u.get("input") or {})
                item["table"] = table
                payload = json.dumps(_clean(data), ensure_ascii=False)
                if len(payload) > 30000:
                    payload = payload[:30000] + "...(اتقصّت)"
                results.append({"type": "tool_result", "tool_use_id": u["id"], "content": payload})
            except Exception as e:  # noqa: BLE001
                item["error"] = str(e)
                results.append({"type": "tool_result", "tool_use_id": u["id"], "content": f"خطأ: {e}",
                                "is_error": True})
            trace.append(item)
        msgs.append({"role": "user", "content": results})
    return "الأسئلة دي محتاجة خطوات أكتر من المسموح. جرّب تقسّم السؤال.", trace
