"""
اسأل بياناتك: الموديل بيختار حسبة، والكود هو اللي بيحسب، والموديل بيصيغ الإجابة.
شغال مع أي API متوافق مع OpenAI، والافتراضي Hugging Face Inference Providers (فيه رصيد مجاني شهري صغير).
الموديل مش بيشوف أي بيانات مديونين، بس أرقام مجمّعة وأسماء المحافظ والموظفين.
"""
from __future__ import annotations

import json
import re

import numpy as np
import pandas as pd
import requests

import buckets as BK
import engine as E
import pace as P

HF_BASE = "https://router.huggingface.co/v1"
# مزوّدين مجانيين متوافقين مع OpenAI. كل مزوّد (وكل موديل في Groq) ليه حصة مجانية لوحده،
# فبنمشي على السلسلة بالترتيب: لو واحد خلصت حصته أو وقع، بننقل للي بعده تلقائياً.
PROVIDERS = {
    "groq": {"label": "Groq", "base": "https://api.groq.com/openai/v1", "prefix": "gsk_"},
    "gemini": {"label": "Google Gemini", "base": "https://generativelanguage.googleapis.com/v1beta/openai", "prefix": "AIza"},
    "openrouter": {"label": "OpenRouter", "base": "https://openrouter.ai/api/v1", "prefix": "sk-or-"},
    "huggingface": {"label": "Hugging Face", "base": HF_BASE, "prefix": "hf_"},
}
DEFAULT_CHAIN = """groq | openai/gpt-oss-120b
groq | moonshotai/kimi-k2-instruct
groq | llama-3.3-70b-versatile
groq | qwen/qwen3-32b
gemini | gemini-flash-latest
gemini | gemini-flash-lite-latest
openrouter | openrouter/free
huggingface | openai/gpt-oss-120b"""
DEFAULT_MODEL = "openai/gpt-oss-120b"
MAX_STEPS = 6
MAX_PAYLOAD = 6000  # حروف نتيجة كل حسبة اللي بتروح للموديل (توفير للحصة المجانية)


def parse_chain(text, keys):
    """'provider | model' في كل سطر → [{name, label, base, key, model}] للمزوّدين اللي ليهم مفتاح بس."""
    out = []
    for line in str(text or "").splitlines():
        if "|" not in line:
            continue
        prov, model = [x.strip() for x in line.split("|", 1)]
        prov = prov.lower()
        if prov in PROVIDERS and model and keys.get(prov):
            out.append({"name": prov, "label": PROVIDERS[prov]["label"], "base": PROVIDERS[prov]["base"],
                        "key": keys[prov], "model": model})
    return out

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
    {"name": "amount_buckets",
     "description": "التحصيل جاي منين: توزيع التحصيل على فئات مبلغ المديونية (kind=debt) مع المديونية المُسندة والكفاءة، "
                    "أو على فئات مبلغ الدفعة نفسها (kind=payment). الفترة من شهر لشهر.",
     "input_schema": {"type": "object", "properties": {
         "portfolio": {"type": "string"},
         "kind": {"type": "string", "enum": ["debt", "payment"]},
         "start": {"type": "string", "description": "YYYY-MM"},
         "end": {"type": "string", "description": "YYYY-MM"}}}},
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
    def __init__(self, frames, extra, settings, asof, names, today=None, buckets=None):
        self.f, self.x, self.S, self.asof = frames, extra, settings, asof
        self.B = buckets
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

    def amount_buckets(self, portfolio=None, kind="debt", start=None, end=None):
        pid = self.pid(portfolio)
        kind = "payment" if kind == "payment" else "debt"
        k = "debt" if kind == "debt" else "pay"
        if self.B is None:
            raise ValueError("بيانات الفئات مش محمّلة. افتح صفحة فئات المديونية مرة الأول.")
        if not BK.available(self.B, k):
            raise ValueError("مفيش ربط بين الدفعة والمطالبة، فمتاح بس kind=payment.")
        b = _month(end, self.asof)
        a = _month(start, P.mstart(b - pd.DateOffset(months=2)))
        t = BK.summary(self.B, pid, a, b, k)
        return {"المحفظة": self.names[pid], "الفترة": f"{E.ym(a)} → {E.ym(b)}",
                "النوع": "حسب مبلغ المديونية" if k == "debt" else "حسب مبلغ الدفعة",
                "الجدول": t.to_dict("records")}, t.set_index("الفئة")

    def run(self, name, args):
        fn = getattr(self, name, None)
        if name not in {t["name"] for t in TOOLS} or fn is None:
            raise ValueError(f"أداة غير معروفة: {name}")
        return fn(**(args or {}))


class ApiError(RuntimeError):
    pass


def _post(base, token, body):
    r = requests.post(base.rstrip("/") + "/chat/completions", timeout=150,
                      headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"}, json=body)
    if r.status_code == 200:
        return r.json()
    txt = r.text[:400]
    if r.status_code == 401:
        raise ApiError("401: المفتاح غلط أو منتهي.")
    if r.status_code == 402:
        raise ApiError("402: الرصيد المجاني خلص.")
    if r.status_code == 429:
        raise ApiError("429: الحصة المجانية خلصت أو طلبات كتير في وقت قصير.")
    raise ApiError(f"{r.status_code}: {txt}")


def _oa_tools():
    return [{"type": "function", "function": {"name": t["name"], "description": t["description"],
                                              "parameters": t["input_schema"]}} for t in TOOLS]


def _args(a):
    if isinstance(a, dict):
        return a
    try:
        v = json.loads(a or "{}")
        return v if isinstance(v, dict) else {}
    except (TypeError, ValueError):
        return {}


def _exec(toolbox, name, args, trace):
    item = {"tool": name, "input": args, "table": None, "error": None}
    try:
        data, table = toolbox.run(name, args)
        item["table"] = table
        payload = json.dumps(_clean(data), ensure_ascii=False)
        if len(payload) > MAX_PAYLOAD:
            payload = payload[:MAX_PAYLOAD] + "...(اتقصّت)"
    except Exception as ex:  # noqa: BLE001
        item["error"] = str(ex)
        payload = f"خطأ: {ex}"
    trace.append(item)
    return payload


def _ask_native(q, history, toolbox, token, model, base, system):
    msgs = [{"role": "system", "content": system}] + history + [{"role": "user", "content": q}]
    trace = []
    for _ in range(MAX_STEPS):
        resp = _post(base, token, {"model": model, "messages": msgs, "tools": _oa_tools(), "tool_choice": "auto",
                                   "max_tokens": 1800, "temperature": 0.2})
        msg = resp["choices"][0]["message"]
        calls = msg.get("tool_calls") or []
        if not calls:
            return (msg.get("content") or "").strip() or "مقدرتش أطلع إجابة.", trace
        msgs.append({"role": "assistant", "content": msg.get("content") or "", "tool_calls": calls})
        for c in calls:
            fn = c.get("function", {})
            payload = _exec(toolbox, fn.get("name", ""), _args(fn.get("arguments")), trace)
            msgs.append({"role": "tool", "tool_call_id": c.get("id", ""), "name": fn.get("name", ""), "content": payload})
    return "السؤال محتاج خطوات أكتر من المسموح. جرّب تقسّمه.", trace


JSON_RULES = """
مش هتقدر تنادي أدوات مباشرة. بدلها رد بـ JSON بس ومن غير أي كلام تاني، بواحد من الشكلين:
{"calls": [{"tool": "اسم_الأداة", "args": {...}}]}   ← لو محتاج حسبة
{"answer": "الإجابة النهائية بالعامية المصرية"}       ← لما يبقى عندك الأرقام
الأدوات المتاحة:
"""


def _ask_json(q, history, toolbox, token, model, base, system):
    tools_txt = "\n".join(f"- {t['name']}: {t['description']} | المدخلات: "
                           f"{json.dumps(t['input_schema'].get('properties', {}), ensure_ascii=False)}" for t in TOOLS)
    msgs = [{"role": "system", "content": system + JSON_RULES + tools_txt}] + history + [{"role": "user", "content": q}]
    trace = []
    for _ in range(MAX_STEPS):
        resp = _post(base, token, {"model": model, "messages": msgs, "max_tokens": 1800, "temperature": 0.1})
        txt = (resp["choices"][0]["message"].get("content") or "").strip()
        m = re.search(r"\{.*\}", txt, re.S)
        try:
            obj = json.loads(m.group(0)) if m else None
        except ValueError:
            obj = None
        if not isinstance(obj, dict):
            return txt or "مقدرتش أطلع إجابة.", trace
        if obj.get("answer"):
            return str(obj["answer"]), trace
        calls = obj.get("calls") or []
        if not calls:
            return txt, trace
        msgs.append({"role": "assistant", "content": txt})
        res = [{"tool": c.get("tool"), "result": _exec(toolbox, str(c.get("tool")), _args(c.get("args")), trace)}
               for c in calls if isinstance(c, dict)]
        msgs.append({"role": "user", "content": "نتايج الحسبات:\n" + json.dumps(res, ensure_ascii=False)})
    return "السؤال محتاج خطوات أكتر من المسموح. جرّب تقسّمه.", trace


def ask(question, history, toolbox: Toolbox, chain, context=None):
    """بيجرب المزوّدين بالترتيب. بيرجّع (الإجابة، trace، اسم الموديل اللي جاوب، ملاحظات الفشل)."""
    system = SYSTEM.format(**dict(context or {}))
    hist = [{"role": h["role"], "content": h["content"]} for h in history[-4:]]
    fails = []
    for c in chain:
        tag = f"{c['label']} · {c['model']}"
        try:
            try:
                ans, trace = _ask_native(question, hist, toolbox, c["key"], c["model"], c["base"], system)
            except ApiError as ex:
                if "tool" not in str(ex).lower() or str(ex)[:3] in ("401", "402", "429"):
                    raise
                ans, trace = _ask_json(question, hist, toolbox, c["key"], c["model"], c["base"], system)
            return ans, trace, tag, fails
        except ApiError as ex:
            fails.append(f"{tag}: {str(ex)[:160]}")
            continue
        except (requests.RequestException, KeyError, IndexError, ValueError) as ex:
            fails.append(f"{tag}: {str(ex)[:160]}")
            continue
    raise ApiError("كل الموديلات المتاحة رفضت أو خلصت حصتها النهارده:\n- " + "\n- ".join(fails or ["مفيش مفاتيح متسجّلة"]))
