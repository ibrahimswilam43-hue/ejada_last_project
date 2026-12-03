import json
import os

import numpy as np
import pandas as pd
import streamlit as st

import ai as AI
import assign as AS
import buckets as BK
import claims as CL
import data
import drivers as DR
import forecast as FC
import engine as E
import insights as I
import pace as P
import ui as U
from odoo_rpc import Odoo

# ====== إعدادات قابلة للتعديل ======
STATE_LABELS = {
    "accounting_approval": "اعتماد المحاسبة",
    "supervisor_approval": "اعتماد المشرف",
    "employee_approval": "اعتماد موظف العمليات",
    "operation_specialist": "أخصائي العمليات",
    "operation_approval_manager": "اعتماد مدير العمليات",
}
DEFAULT_STATES = ["accounting_approval", "supervisor_approval"]
DEFAULT_COLOR = "#0A7A74"
DEBT_EDGES = "1000, 3000, 5000, 10000, 20000, 50000"
PAY_EDGES = "100, 250, 500, 1000, 2500, 5000"
PAGES = ["نظرة عامة", "التنبيهات", "نبض الشهر", "تحليل الإسناد", "مين بيدفع؟", "التوقعات", "شركة",
         "فئات المديونية", "مقارنة فترات", "اسأل بياناتك"]
# ===================================

st.set_page_config(page_title="صحة التحصيل", page_icon="📈", layout="wide", initial_sidebar_state="collapsed")

APP_VERSION = "2026.12.03-3"
_old = [m.__name__ + ".py" for m in (U, AI, data, P, E, BK, I, CL, DR, AS, FC)
        if getattr(m, "__version__", None) != APP_VERSION]
if _old:
    st.error("ملفات قديمة على GitHub: " + "، ".join(_old) + ". ارفع كل الملفات اللي في الـ zip الأخير (مش app.py بس)، "
             "وبعدين من Manage app دوس Reboot app.")
    st.stop()


def show(html, where=None):
    U.show(where or st, html)


def secret(section, key):
    try:
        return (st.secrets.get(section) or {}).get(key)
    except Exception:  # noqa: BLE001
        return None


def parse_edges(txt, fallback):
    try:
        v = sorted({float(x) for x in str(txt).replace("،", ",").split(",") if x.strip()})
        return tuple(x for x in v if x > 0) or tuple(fallback)
    except ValueError:
        return tuple(fallback)


# ---------------------------------------------------------------- البيانات
@st.cache_resource
def get_odoo():
    s = st.secrets["odoo"]
    return Odoo(s["url"], s["db"], s["user"], s["password"])


@st.cache_data(ttl=1800, show_spinner="جاري سحب السلاسل الشهرية من Odoo (أول مرة بتاخد شوية)...")
def fetch_frames(states):
    return data.fetch(get_odoo(), states)


@st.cache_data(ttl=1800, show_spinner="جاري سحب البيانات اليومية من Odoo (أول مرة بتاخد شوية)...")
def fetch_extra(states):
    return data.fetch_extra(get_odoo(), states)


@st.cache_data(ttl=3600, show_spinner=False)
def fetch_links():
    return data.link_candidates(get_odoo())


@st.cache_data(ttl=1800, show_spinner="جاري سحب فئات المبالغ من Odoo...")
def fetch_buckets(states, debt_edges, pay_edges, link):
    return data.fetch_buckets(get_odoo(), states, debt_edges, pay_edges, link)


@st.cache_data(ttl=3600, show_spinner=False)
def fetch_lead_fields():
    return CL.lead_fields(get_odoo())


@st.cache_data(ttl=1800, show_spinner="جاري سحب أيام الإسناد...")
def fetch_assign_days(since):
    return CL.fetch_assign_days(get_odoo(), since)


@st.cache_data(ttl=1800, show_spinner=False)
def fetch_batch_pays(link, states, pid, start, end):
    return CL.fetch_batch_payments(get_odoo(), link, states, pid, start, end)


@st.cache_data(ttl=1800, show_spinner=False)
def fetch_batch_prof(field, pid, start, end):
    meta = {m["name"]: m for m in fetch_lead_fields()}.get(field, {})
    return CL.fetch_batch_profile(get_odoo(), field, pid, start, end, meta.get("type"), meta.get("selection"))


@st.cache_data(ttl=12 * 3600, show_spinner=False, max_entries=6)
def run_training(link, states, pids, d_from, d_to, horizon, limit, field_names, debt_edges):
    metas = [m for m in fetch_lead_fields() if m["name"] in field_names]
    od = get_odoo()
    smp = CL.fetch_sample(od, metas, pids, d_from, d_to, limit)
    if smp.empty:
        return None
    pays = CL.fetch_payments_for(od, link, smp["lead_id"].tolist(), states)
    df = DR.build_label(smp, pays, horizon)
    if df.empty:
        return None
    res = DR.train(df, metas, debt_edges)
    res["metas"] = metas
    res["params"] = {"pids": pids, "from": d_from, "to": d_to, "horizon": horizon}
    return res


@st.cache_data(ttl=3600, show_spinner=False)
def fetch_open_claims(field_names, pids, d_from, limit):
    metas = [m for m in fetch_lead_fields() if m["name"] in field_names]
    today = pd.Timestamp.today().normalize() + pd.Timedelta(days=1)
    return CL.fetch_sample(get_odoo(), metas, pids, d_from, today, limit, extra=("name", "debitor_id"))


# ---------------------------------------------------------------- الهيدر + زرار الإعدادات
h_col, g_col = st.columns([7, 1.25], vertical_alignment="center")
head_ph = h_col.empty()
with g_col:
    pop = st.popover("⚙️ الإعدادات", use_container_width=True)
T_DATA, T_JUDGE, T_BUCKETS, T_AI, T_BRAND = pop.tabs(["البيانات", "الحكم", "فئات المبالغ", "الذكاء الاصطناعي", "الهوية"])

with T_BRAND:
    company = st.text_input("اسم الشركة", "إجادة", key="cfg_company")
    color = st.color_picker("اللون الرئيسي", DEFAULT_COLOR, key="cfg_color")
with T_DATA:
    states = st.multiselect("حالات الدفع المحسوبة كتحصيل", list(STATE_LABELS), default=DEFAULT_STATES,
                            format_func=STATE_LABELS.get, key="cfg_states")
    snap_file = st.file_uploader("اختياري: ملف لقطة (odoo_metadata_7.json) بدل Odoo", type=["json"], key="cfg_snap")
    if st.button("🔄 تحديث البيانات من Odoo دلوقتي", use_container_width=True):
        st.cache_data.clear()
        st.rerun()

show(U.css(color))

if not states:
    st.info("اختار حالة دفع واحدة على الأقل من ⚙️ الإعدادات ← البيانات.")
    st.stop()

snap_path = os.environ.get("EJADA_SNAPSHOT")
SNAPSHOT = snap_file is not None or bool(snap_path and os.path.exists(snap_path))
try:
    if snap_file is not None:
        frames = data.from_snapshot(json.load(snap_file))
    elif SNAPSHOT:
        frames = data.from_snapshot(json.load(open(snap_path, encoding="utf-8")))
    else:
        frames = fetch_frames(tuple(sorted(states)))
except Exception as ex:  # noqa: BLE001
    st.error(f"تعذّر تحميل البيانات: {ex}")
    st.stop()

names = dict(frames["names"])
names[E.ALL] = "الشركة كلها"
last_data_month = frames["pay"]["month"].max()
default_asof = min((pd.Timestamp.today().normalize().replace(day=1) - pd.DateOffset(months=1)), last_data_month)
all_months = list(pd.date_range(last_data_month - pd.DateOffset(months=47), last_data_month, freq="MS"))

with T_JUDGE:
    asof = st.selectbox("آخر شهر محسوب", all_months, index=all_months.index(default_asof), key="cfg_asof",
                        format_func=P.mlabel, help="الشهر الناقص بيضلل المقارنة، فالافتراضي آخر شهر كامل.")
    j1, j2 = st.columns(2)
    window = j1.slider("الشهور الأخيرة اللي بنحكم عليها", 1, 6, 3, key="cfg_window")
    baseline = j2.slider("الشهور السابقة للمقارنة", 3, 24, 12, key="cfg_baseline")
    green = j1.slider("أخضر لو ≥ % من المتوسط السابق", 100, 150, 110, key="cfg_green")
    red = j2.slider("أحمر لو < % من المتوسط السابق", 50, 100, 85, key="cfg_red")
    min_hist = j1.slider("أقل تاريخ (شهور) للحكم", 2, 12, 4, key="cfg_minhist")
    min_monthly = j2.number_input("أقل متوسط شهري يتحسب (ريال)", 0, 1_000_000, 10_000, step=5_000, key="cfg_minmonthly")

with T_BUCKETS:
    debt_edges = parse_edges(st.text_input("حدود فئات مبلغ المديونية (ريال، مفصولة بفاصلة)", DEBT_EDGES,
                                           key="cfg_debt_edges"), [float(x) for x in DEBT_EDGES.split(",")])
    pay_edges = parse_edges(st.text_input("حدود فئات مبلغ الدفعة (ريال)", PAY_EDGES, key="cfg_pay_edges"),
                            [float(x) for x in PAY_EDGES.split(",")])
    link_opts = ["auto", "none"]
    link_names = {"auto": "تلقائي", "none": "مفيش ربط (فئات الدفعة بس)"}
    if not SNAPSHOT:
        try:
            for k, lab in fetch_links():
                link_opts.append(k)
                link_names[k] = f"{lab} ({k})"
        except Exception as ex:  # noqa: BLE001
            st.caption(f"مقدرتش أقرا حقول الدفعة من Odoo: {ex}")
    link_sel = st.selectbox("حقل ربط الدفعة بالمطالبة (عشان نعرف مبلغ مديونيتها)", link_opts,
                            format_func=lambda k: link_names.get(k, k), key="cfg_link")
    link = (link_opts[2] if len(link_opts) > 2 else None) if link_sel == "auto" else (None if link_sel == "none" else link_sel)

with T_AI:
    st.caption("التطبيق بيجرب الموديلات بالترتيب، ولو واحد خلصت حصته المجانية بينقل للي بعده لوحده. "
               "كل ما تضيف مفاتيح أكتر، الحصة اليومية تكبر. الأفضل تحطهم في Secrets تحت [ai].")
    ai_keys = {}
    for prov, meta in AI.PROVIDERS.items():
        sk = secret("ai", prov) or (secret("huggingface", "token") if prov == "huggingface" else None)
        if sk:
            st.markdown(f"✅ **{meta['label']}**: متسجّل في Secrets")
            ai_keys[prov] = sk
        else:
            ai_keys[prov] = st.text_input(f"مفتاح {meta['label']} (للتجربة، بيتنسي لما تقفل الصفحة)", type="password",
                                          key=f"cfg_key_{prov}", placeholder=meta["prefix"] + "...").strip()
    chain_txt = st.text_area("ترتيب الموديلات (مزوّد | موديل) — غيّره لو موديل اتشال أو عاوز تقدّم واحد",
                             AI.DEFAULT_CHAIN, height=190, key="cfg_chain")
    ai_chain = AI.parse_chain(chain_txt, ai_keys)

S = E.Settings(window=window, baseline=baseline, green=green / 100, red=red / 100,
               min_history=min_hist, min_monthly=float(min_monthly))


# ---------------------------------------------------------------- مساعدات
def go(pid):
    st.session_state["view"] = "شركة"
    st.session_state["_last_view"] = "شركة"
    st.session_state["pid"] = pid


def keep_view():
    if st.session_state.get("view") is None:
        st.session_state["view"] = st.session_state.get("_last_view", PAGES[0])
    st.session_state["_last_view"] = st.session_state["view"]


def load_extra():
    """البيانات اليومية: من Odoo بس (ملف اللقطة مفيهوش بيانات يومية)."""
    if SNAPSHOT:
        return None
    try:
        return fetch_extra(tuple(sorted(states)))
    except Exception as ex:  # noqa: BLE001
        st.error(f"تعذّر سحب البيانات اليومية: {ex}")
        return None


def load_buckets():
    if SNAPSHOT:
        return None
    try:
        return fetch_buckets(tuple(sorted(states)), debt_edges, pay_edges, link)
    except Exception as ex:  # noqa: BLE001
        st.error(f"تعذّر سحب فئات المبالغ: {ex}")
        return None


def mlab(m, n):
    m = pd.Timestamp(m)
    return P.mlabel(m, year=False) if n <= 12 else f"{m.month:02d}/{m.year % 100:02d}"


def segmented(label, options, key, fmt=None, default=None):
    """segmented_control لو متاح، وإلا radio. ومايرجعش None أبداً."""
    fmt = fmt or (lambda x: x)
    st.session_state.setdefault(key, default if default is not None else options[0])
    if st.session_state[key] not in options:
        st.session_state[key] = options[0]
    if hasattr(st, "segmented_control"):
        v = st.segmented_control(label, options, key=key, format_func=fmt, label_visibility="collapsed")
    else:
        v = st.radio(label, options, key=key, format_func=fmt, horizontal=True, label_visibility="collapsed")
    return v if v is not None else options[0]


def pid_select(col=st):
    opts = list(overview.pid)
    if st.session_state.get("pid") not in opts:
        st.session_state["pid"] = opts[0]
    return col.selectbox("المحفظة", opts, key="pid", format_func=lambda p: names.get(p, str(p)))


# ---------------------------------------------------------------- الهيدر والتنقل
show(U.header(f"صحة التحصيل · {company}",
              f"الحكم على آخر {S.window} شهور حتى {P.mlabel(asof)} مقابل المتوسط السابق لنفس المحفظة",
              f"آخر بيانات: {P.mlabel(last_data_month)}"), head_ph)

st.session_state.setdefault("view", PAGES[0])
if st.session_state["view"] not in PAGES:
    st.session_state["view"] = PAGES[0]
if hasattr(st, "segmented_control"):
    view = st.segmented_control("العرض", PAGES, key="view", on_change=keep_view, label_visibility="collapsed")
else:
    view = st.radio("العرض", PAGES, key="view", horizontal=True, label_visibility="collapsed")
view = view or st.session_state.get("_last_view", PAGES[0])

overview = E.evaluate_all(frames, asof, S)

# ================================================================ نظرة عامة
if view == "نظرة عامة":
    hero_lines = []
    try:
        rf = FC.forecast(E.build_series(frames, E.ALL, asof)["collected"], 2)
    except Exception:  # noqa: BLE001
        rf = None
    Xo = load_extra()
    if Xo is not None and not Xo["daily"].empty:
        cm = P.months_available(Xo["daily"])[-1]
        po = P.pace(Xo["daily"], Xo["entry"], E.ALL, cm, P.default_day(Xo["daily"], cm), 6)
        if po["vs_avg"] is not None:
            hero_lines.append(f"<b>{P.mlabel(cm, False)}</b> لحد يوم {po['day']}: {U.fm(po['cum'])}، "
                              f"{'أعلى' if po['vs_avg'] >= 0 else 'أقل'} من المعتاد في نفس المدة بـ {abs(po['vs_avg']) * 100:.0f}%"
                              + (f"، ومتوقّع يقفل على <b>{U.fm(po['forecast'])}</b>." if po["forecast"] else "."))
    if rf is not None:
        nm = [m for m in rf["fc"].index if Xo is None or Xo["daily"].empty or m > P.months_available(Xo["daily"])[-1]]
        if nm:
            hero_lines.append(f"توقّع <b>{P.mlabel(nm[0], False)}</b>: {U.fm(rf['fc'].loc[nm[0], 'mid'])} "
                              f"(بين {U.fm(rf['fc'].loc[nm[0], 'lo'])} و{U.fm(rf['fc'].loc[nm[0], 'hi'])}).")
    cnt_ = overview[overview.pid != E.ALL].level.value_counts()
    hero_lines.append(f"{int(cnt_.get('red', 0))} محفظة في تراجع و{int(cnt_.get('green', 0))} ماشية فوق المعتاد. "
                      "التفاصيل في التنبيهات، وتحليل الإسناد، ومين بيدفع؟")
    show(U.hero(f"ملخص للإدارة · {pd.Timestamp.today().strftime('%d/%m/%Y')}", hero_lines))
    top = overview[overview.pid == E.ALL]
    counts = overview[overview.pid != E.ALL].level.value_counts()
    if not top.empty:
        t = top.iloc[0]
        r = t["ratio"]
        show(U.kpis([
            (f"تحصيل الشركة (متوسط آخر {S.window} شهور)", U.num(U.fm(t["cur_avg"])),
             U.delta(r - 1 if r else None, "عن المعتاد")),
            ("المتوسط السابق", U.num(U.fm(t["base_avg"])), f"آخر {S.baseline} شهر قبل الفترة"),
            ("محافظ ماشية كويس", f'<span class="t-good">{U.num(int(counts.get("green", 0)))}</span>',
             f"من {len(overview) - 1} محفظة"),
            ("محافظ في تراجع", f'<span class="t-bad">{U.num(int(counts.get("red", 0)))}</span>',
             f'{int(counts.get("yellow", 0))} حول المعتاد'),
        ]))
    levels = list(E.LEVELS)
    defaults = ["red", "yellow", "green", "new", "dormant"]
    lab = lambda x: f"{E.LEVELS[x][1]} ({int(counts.get(x, 0))})"  # noqa: E731
    if hasattr(st, "pills"):
        show_lv = st.pills("إظهار", levels, selection_mode="multi", default=defaults, format_func=lab,
                           label_visibility="collapsed") or []
    else:
        show_lv = st.multiselect("إظهار", levels, default=defaults, format_func=lab)
    rest = overview[(overview.pid != E.ALL) & overview.level.isin(show_lv)]
    if rest.empty:
        st.info("مفيش محافظ بالتصفية دي.")
    for i in range(0, len(rest), 4):
        cols = st.columns(4, gap="medium")
        for col, (_, row) in zip(cols, rest.iloc[i:i + 4].iterrows()):
            tone = U.LEVEL_TONE[row["level"]]
            c = U.TONES[tone][0]
            ratio = (f'<span class="t-{tone}">{U.num(f"{row.ratio * 100:.0f}%")} من المعتاد</span>'
                     if row["ratio"] else '<span class="sm">مفيش مقارنة</span>')
            with col:
                with st.container(border=True):
                    show(f'<div class="pcard"><div class="top"><div class="nm">{U.e(row["name"])}</div>'
                         f'{U.pill(E.LEVELS[row["level"]][1], tone)}</div>'
                         f'<div class="big">{U.num(U.fm(row["cur_avg"]))}</div>'
                         f'<div class="sm">متوسط شهري آخر {S.window} شهور · {ratio}</div>'
                         f'{U.spark_line(row["spark"], c)}</div>')
                    st.button("عرض التفاصيل", key=f"btn_{row['pid']}", on_click=go, args=(row["pid"],),
                              use_container_width=True)

# ================================================================ شركة
elif view == "شركة":
    pid = pid_select()
    df = E.build_series(frames, pid, asof)
    ev = E.evaluate(df, asof, S)
    tone = U.LEVEL_TONE[ev["level"]]
    show(U.verdict(f"{names[pid]} · {E.LEVELS[ev['level']][1]}", ev["sentences"], tone))
    if df.empty:
        st.stop()
    win = pd.date_range(E.mshift(asof, -(S.window - 1)), asof, freq="MS")
    cur = df.reindex(win)
    drv = {d["col"]: d["pct"] / 100 for d in ev["drivers"]}
    show(U.kpis([
        (f"متوسط التحصيل (آخر {S.window})", U.num(U.fm(ev["cur_avg"])),
         U.delta(ev["ratio"] - 1 if ev["ratio"] else None, "عن المتوسط السابق")),
        ("المتوسط السابق", U.num(U.fm(ev["base_avg"])), f"{ev['base_months']} شهر"),
        ("الموظفين الشغالين (متوسط)", U.num(U.fm(cur.workers.mean())), U.delta(drv.get("workers"), "عن السابق")),
        ("المطالبات المُسندة (شهرياً)", U.num(U.fm(cur.assigned_n.mean())), U.delta(drv.get("assigned_n"), "عن السابق")),
    ]))
    last = df.tail(24)
    labels = [mlab(m, len(last)) for m in last.index]
    hl = {i for i, m in enumerate(last.index) if m in win}
    show(U.card(U.bars(labels, last.collected.tolist(), hl, W=1500, H=320), "التحصيل الشهري",
                f"آخر {len(last)} شهر · الأعمدة الملوّنة هي فترة الحكم"))
    c1, c2 = st.columns(2, gap="medium")
    with c1:
        show(U.card(U.bars(labels, last.workers.fillna(0).tolist(), hl, color="#5C717C", W=760, H=240),
                    "الموظفين الشغالين"))
    with c2:
        show(U.card(U.bars(labels, last.assigned_n.tolist(), hl, color="#5C717C", W=760, H=240),
                    "المطالبات المُسندة"))
    dec = I.decompose(df, asof, S)
    if dec:
        c1, c2 = st.columns([1.5, 1], gap="medium")
        with c1:
            show(U.card(U.waterfall(dec["steps"]), "ليه الرقم اتغيّر؟",
                        "متوسط التحصيل الشهري = الموظفين × الدفعات لكل موظف × متوسط الدفعة"))
        with c2:
            show(U.card("".join(f'<p class="note" style="font-size:14px;color:var(--ink)">{x}</p>' for x in dec["lines"]),
                        "التفسير بالأرقام"))
    recs = E.recommendations(df, asof, S, ev)
    if recs:
        show(U.card("".join(f'<p class="note" style="font-size:14px;color:var(--ink)">• {r}</p>' for r in recs),
                    "ملاحظات وتوصيات"))
    c1, c2 = st.columns(2, gap="medium")
    with c1:
        b = E.best_months(df, S)
        if not b.empty:
            rows = [[P.mlabel(m), U.num(U.fm(r.collected)), U.num(U.fm(r.workers)), U.num(U.fm(r.assigned_n)),
                     f'<span class="t-good">{U.num(U.pct(r["أعلى من الوسيط بـ %"]))}</span>'] for m, r in b.iterrows()]
            show(U.card(U.table([("الشهر", False), ("التحصيل", True), ("موظفين", True), ("مُسند", True),
                                 ("عن الوسيط", True)], rows), "أفضل الشهور"))
    with c2:
        sm = E.similar_months(df, asof, S)
        if not sm.empty:
            rows = [[P.mlabel(m), U.num(U.fm(r.collected)), U.num(U.fm(r.workers)), U.num(U.fm(r.assigned_n)),
                     f'<span class="t-{U.tone_of(r["مقارنة بالحالي %"] / 100)}">{U.num(U.pct(r["مقارنة بالحالي %"]))}</span>']
                    for m, r in sm.iterrows()]
            show(U.card(U.table([("الشهر", False), ("التحصيل", True), ("موظفين", True), ("مُسند", True),
                                 ("عن الحالي", True)], rows), "أقرب الشهور للوضع الحالي",
                        "شهور كان فيها عدد موظفين وحجم إسناد قريب من دلوقتي"))
    show('<p class="note">الموظف الشغّال = أكبر عدد محصّلين مختلفين ظهروا في الدفعات أو في المتابعات (غير المستوردة) في الشهر. '
         'المتابعات المسجّلة بدأت سبتمبر 2025 وبتكبر مع الوقت، فمقارنتها بالماضي القريب ممكن تبالغ. '
         'الملاحظات مرتبطة بالأرقام ومش إثبات إنها السبب.'
         + (" الشركة كلها: عدد الموظفين مجموع المحافظ (الموظف الواحد ممكن يتكرر)." if pid == E.ALL else "") + "</p>")

# ================================================================ مقارنة فترات
elif view == "مقارنة فترات":
    pid = pid_select()
    df = E.build_series(frames, pid, asof)
    if df.empty:
        st.info("مفيش بيانات للمحفظة دي.")
        st.stop()
    opts = list(df.index)
    a_def = (max(E.mshift(asof, -(S.window - 1)), opts[0]), asof)
    b_def = (E.mshift(a_def[0], -12), E.mshift(asof, -12))
    if b_def[0] < opts[0]:
        b_def = (E.mshift(a_def[0], -S.window), E.mshift(a_def[0], -1))
    b_def = (max(b_def[0], opts[0]), max(b_def[1], opts[0]))
    ca, cb = st.columns(2, gap="large")
    A = ca.select_slider("الفترة (أ)", options=opts, value=a_def, format_func=P.mlabel)
    B = cb.select_slider("الفترة (ب)", options=opts, value=b_def, format_func=P.mlabel)
    cmp_ = E.compare_periods(df, A, B)
    chg = cmp_.loc["متوسط التحصيل الشهري", "التغير (أ عن ب) %"]
    pa = f"{P.mlabel(A[0])} ← {P.mlabel(A[1])}" if A[0] != A[1] else P.mlabel(A[0])
    pb = f"{P.mlabel(B[0])} ← {P.mlabel(B[1])}" if B[0] != B[1] else P.mlabel(B[0])
    if pd.notna(chg):
        word = "أعلى" if chg > 0 else "أقل"
        show(U.verdict(f"الفترة (أ) {word} من (ب) بـ {abs(chg):.0f}% في متوسط التحصيل الشهري",
                       [f"(أ) {pa} · (ب) {pb}"], U.tone_of(chg / 100)))
    rows = []
    for k, r in cmp_.iterrows():
        v = r["التغير (أ عن ب) %"]
        fa = U.fm(r["الفترة أ"]) if k != "عدد الشهور" else U.fm(r["الفترة أ"])
        rows.append([U.e(k), U.num(fa), U.num(U.fm(r["الفترة ب"])),
                     f'<span class="t-{U.tone_of(v / 100) if pd.notna(v) else "flat"}">{U.num(U.pct(v))}</span>'])
    c1, c2 = st.columns([1, 1.2], gap="medium")
    with c1:
        show(U.card(U.table([("المقياس", False), ("الفترة أ", True), ("الفترة ب", True), ("التغير", True)], rows),
                    "المقارنة"))
    with c2:
        xa = df.reindex(pd.date_range(A[0], A[1], freq="MS")).collected.fillna(0).tolist()
        xb = df.reindex(pd.date_range(B[0], B[1], freq="MS")).collected.fillna(0).tolist()
        n = max(len(xa), len(xb))
        xa += [None] * (n - len(xa))
        xb += [None] * (n - len(xb))
        show(U.card(U.grouped([f"شهر {i + 1}" for i in range(n)], xa, xb, f"(أ) {pa}", f"(ب) {pb}"),
                    "التحصيل شهر بشهر", "الشهر الأول من كل فترة جنب الأول، وهكذا"))

# ================================================================ نبض الشهر
elif view == "نبض الشهر":
    X = load_extra()
    if X is None or X["daily"].empty:
        st.info("نبض الشهر محتاج البيانات اليومية من Odoo مباشرة (ملف اللقطة مفيهوش بيانات يومية).")
        st.stop()
    months = P.months_available(X["daily"])
    c1, c2, c3, c4 = st.columns([2, 1.3, 0.9, 1.5], gap="medium")
    pid = pid_select(c1)
    m = c2.selectbox("الشهر", months, index=len(months) - 1, format_func=P.mlabel)
    day = int(c3.number_input("لحد يوم", 1, P.dim(m), P.default_day(X["daily"], m)))
    n_hist = c4.slider("شهور المقارنة", 2, 12, 6)
    with st.expander("🎯 تارجت الشهر (اختياري)"):
        target = st.number_input("التارجت بالريال", 0, 1_000_000_000, 0, step=10_000)
    r = P.pace(X["daily"], X["entry"], pid, m, day, n_hist, target or None)

    v = r["vs_avg"]
    tone = "flat" if v is None else ("good" if v >= 0.05 else ("bad" if v <= -0.10 else "warn"))
    head = {"good": "الشهر ماشي أعلى من المعتاد", "warn": "الشهر ماشي قريب من المعتاد",
            "bad": "الشهر ماشي أقل من المعتاد", "flat": "مفيش مقارنة كفاية"}[tone]
    show(U.verdict(f"{P.mlabel(m)} · {head}", r["sentences"], tone))

    tab = r["table"]
    if not tab.empty:
        cur = tab.iloc[0]
        if r["complete"]:
            k3 = ("إجمالي الشهر", U.num(U.fm(cur["إجمالي الشهر"])), "الشهر مكتمل")
        elif r["forecast"] is not None:
            k3 = ("توقّع نهاية الشهر", U.num(U.fm(r["forecast"])),
                  f'بين {U.num(U.short(r["fc_low"]))} و{U.num(U.short(r["fc_high"]))}')
        else:
            k3 = ("توقّع نهاية الشهر", "—", "محتاج شهور سابقة أكتر")
        show(U.kpis([
            (f"التحصيل لحد يوم {r['day']}", U.num(U.fm(r["cum"])), U.delta(v, "عن متوسط نفس المدة")),
            ("لكل يوم عمل", U.num(U.fm(cur["لكل يوم عمل"])), U.delta(r["vs_avg_pd"], "عن المتوسط")),
            k3,
            (f"أيام العمل لحد يوم {r['day']}", U.num(U.fm(cur["أيام العمل"])) + ' <span style="font-size:14px">يوم</span>',
             f"من {r['day']} يوم تقويم"),
        ]))
        cv = r["curves"]
        series = [(P.mlabel(mm, year=False), cv[P.mlabel(mm)].tolist()) for mm in tab.index]
        heavy = ("الأيام اللي بتجيب أكبر نسبة من التحصيل تاريخياً: "
                 + "، ".join(f"يوم {d_} (حوالي {s_ * 100:.0f}%)" for d_, s_ in r["heavy"])) if r["heavy"] else None
        c1, c2 = st.columns([1.35, 1], gap="medium")
        with c1:
            show(U.card(U.cumulative(series, r["day"]) + (f'<p class="note">{heavy}</p>' if heavy else ""),
                        "تراكم السداد يوم بيوم", "كل خط شهر، والخط الملوّن هو الشهر المختار. وقّف الماوس على الرسمة تشوف الأرقام."))
        with c2:
            metric = segmented("المقياس", ["total", "perday"], "pace_metric",
                               lambda x: "إجمالي لحد اليوم" if x == "total" else "لكل يوم عمل")
            col = "التحصيل لحد اليوم" if metric == "total" else "لكل يوم عمل"
            labs = [P.mlabel(mm, year=False) for mm in tab.index][::-1]
            vals = tab[col].tolist()[::-1]
            subs = [f"{int(w)} يوم عمل" if pd.notna(w) else "" for w in tab["أيام العمل"].tolist()[::-1]]
            show(U.card(U.bars(labs, vals, {len(vals) - 1}, sub=subs, W=520, H=290), "الشهور جنب بعض",
                        f"من يوم 1 لحد يوم {r['day']}"))
        rows = []
        for i, (mm, rr) in enumerate(tab.iterrows()):
            d_tot = None if i == 0 else (r["cum"] / rr["التحصيل لحد اليوم"] - 1 if rr["التحصيل لحد اليوم"] else None)
            d_pd = None if i == 0 or pd.isna(rr["لكل يوم عمل"]) or pd.isna(cur["لكل يوم عمل"]) else \
                cur["لكل يوم عمل"] / rr["لكل يوم عمل"] - 1
            rows.append([U.e(rr["الشهر"]), U.num(U.fm(rr["التحصيل لحد اليوم"])), U.num(U.fm(rr["أيام العمل"])),
                         U.num(U.fm(rr["لكل يوم عمل"])), U.num(U.fm(rr["إجمالي الشهر"])),
                         U.num(U.pct(rr["نسبة المحصّل من الشهر %"], sign=False, nd=0)),
                         "—" if i == 0 else U.delta(d_tot), "—" if i == 0 else U.delta(d_pd)])
        show(U.card(U.table([("الشهر", False), ("لحد اليوم", True), ("أيام العمل", True), ("لكل يوم عمل", True),
                             ("إجمالي الشهر", True), ("نسبة المحصّل لحد اليوم", True),
                             (f"{P.mlabel(m, False)} مقابله", True), ("مقابله لكل يوم عمل", True)], rows, hl={0}),
                    "أيام العمل ومقارنة الشهور",
                    "يوم العمل = يوم فيه إدخال سداد في السيستم (بتاريخ الإدخال). الإجمالي محسوب بتاريخ السداد."))

    # ---- مين السبب؟
    prev_months = [x for x in months if x < m]
    if prev_months:
        w1, w2 = st.columns([1.2, 4], vertical_alignment="bottom")
        cmp_m = w1.selectbox("قارن بـ", prev_months[::-1], format_func=P.mlabel, key="who_cmp")

        def who_table(t, title, sub):
            if t.empty:
                return U.card('<p class="note">مفيش بيانات.</p>', title)
            rows = []
            for _, x in t.head(10).iterrows():
                tn = "good" if x["الفرق"] > 0 else ("bad" if x["الفرق"] < 0 else "flat")
                rows.append([U.e(x["الاسم"]), U.num(U.fm(x["الشهر الحالي"])), U.num(U.fm(x["شهر المقارنة"])),
                             f'<span class="t-{tn}">{U.num(("+" if x["الفرق"] > 0 else "") + U.fm(x["الفرق"]))}</span>',
                             f'<span class="t-{tn}">{U.num(U.pct(x["التغير %"]))}</span>',
                             U.num(U.pct(x["من الفرق الكلي %"], sign=False, nd=0))])
            return U.card(U.table([("الاسم", False), (P.mlabel(m, False), True), (P.mlabel(cmp_m, False), True),
                                   ("الفرق", True), ("التغير", True), ("من الفرق الكلي", True)], rows), title, sub)

        tp = P.contributions(X["daily"], "pid", lambda k: names.get(int(k), str(k)), m, cmp_m, day) if pid == E.ALL else None
        cn = X["coll"].drop_duplicates("collector_id").set_index("collector_id")["collector"] if not X["coll"].empty else {}
        tc = P.contributions(X["coll"], "collector_id", lambda k: cn.get(k, str(k)), m, cmp_m, day, pid)
        base_t = tp if tp is not None else tc
        tot_a, tot_b = base_t["الشهر الحالي"].sum(), base_t["شهر المقارنة"].sum()
        dlt = tot_a - tot_b
        lines = [f"من يوم 1 لحد يوم {day}: {P.mlabel(m, False)} {U.fm(tot_a)} مقابل {P.mlabel(cmp_m, False)} {U.fm(tot_b)} "
                 f"(فرق {'+' if dlt >= 0 else ''}{U.fm(dlt)})."]
        for lab, tt in (("محفظة", tp), ("موظف", tc)):
            if tt is not None and not tt.empty and dlt:
                x = tt.iloc[0]
                lines.append(f"أكبر {lab} عملت الفرق: <b>{U.e(x['الاسم'])}</b> "
                             f"({'+' if x['الفرق'] >= 0 else ''}{U.fm(x['الفرق'])}، يعني {x['من الفرق الكلي %']:.0f}% من الفرق).")
        show(U.verdict(f"مين السبب؟ {P.mlabel(m, False)} مقابل {P.mlabel(cmp_m, False)}", lines,
                       "good" if dlt > 0 else ("bad" if dlt < 0 else "flat")))
        if tp is not None:
            c1, c2 = st.columns(2, gap="medium")
            with c1:
                show(who_table(tp, "حسب المحفظة", "مرتّبة من أكبر مساهم في الفرق"))
            with c2:
                show(who_table(tc, "حسب الموظف", "مرتّبة من أكبر مساهم في الفرق"))
        else:
            show(who_table(tc, "حسب الموظف", "مرتّبة من أكبر مساهم في الفرق"))

    # ---- الموظفين
    show(f'<div class="card" style="margin-bottom:8px"><h3>الموظفين من يوم 1 لحد يوم {r["day"]}</h3>'
         f'<div class="s" style="margin:0">سداد كل موظف في نفس المدة مقارنةً بالشهور اللي قبلها</div></div>')
    if X["coll"].empty:
        st.info("مفيش بيانات موظفين يومية.")
    else:
        t1, t2, t3 = st.columns([1.6, 1.2, 1.2], gap="medium")
        with t1:
            base = segmented("الأساس", ["prev", "avg"], "coll_base",
                             lambda x: "مقابل الشهر اللي قبله" if x == "prev" else "مقابل متوسط آخر 3 شهور")
        q = t2.text_input("بحث بالاسم", placeholder="اسم الموظف", label_visibility="collapsed")
        sort = t3.selectbox("ترتيب", ["الفرق", "النسبة %", "الشهر الحالي", "الموظف"], label_visibility="collapsed",
                            format_func=lambda x: "رتّب حسب: " + {"الفرق": "الفرق", "النسبة %": "النسبة",
                                                                   "الشهر الحالي": "التحصيل", "الموظف": "الاسم"}[x])
        cd = P.collectors_period(X["coll"], pid, m, day, base)
        if cd.empty:
            st.info("مفيش سداد للموظفين في المدة دي.")
        else:
            cnt = cd["الحالة"].value_counts()
            sts = ["الكل", "نمو", "ثبات", "هبوط", "جديد", "متوقف"]
            stl = lambda x: f"{x} ({len(cd) if x == 'الكل' else int(cnt.get(x, 0))})"  # noqa: E731
            stt = segmented("الحالة", sts, "coll_status", stl)
            for w in P.big_single_jumps(X["coll"], pid, m, day):
                show(U.alert(U.e(w)))
            ok = cd[cd["الحالة"].isin(["نمو", "ثبات", "هبوط"])]
            ups = [(x["الموظف"], "+" + U.fm(x["الفرق"])) for _, x in ok[ok["الفرق"] > 0].nlargest(5, "الفرق").iterrows()]
            downs = [(x["الموظف"], U.fm(x["الفرق"])) for _, x in ok[ok["الفرق"] < 0].nsmallest(5, "الفرق").iterrows()]
            show(U.movers("أكبر 5 زيادة (بالقيمة)", ups, "أكبر 5 نقص (بالقيمة)", downs))
            view_df = cd if stt == "الكل" else cd[cd["الحالة"] == stt]
            if q:
                view_df = view_df[view_df["الموظف"].str.contains(q, regex=False)]
            view_df = view_df.sort_values(sort, ascending=(sort == "الموظف"), na_position="last")
            rows = []
            for _, x in view_df.iterrows():
                tn = U.STATUS_TONE[x["الحالة"]]
                rows.append([U.e(x["الموظف"]), U.spark(x["آخر الشهور"]), U.num(U.fm(x["الشهر الحالي"])),
                             U.num(U.fm(x["الأساس"]) if x["الأساس"] else "—"),
                             f'<span class="t-{tn if pd.notna(x["الفرق"]) else "flat"}">'
                             f'{U.num(("+" if (x["الفرق"] or 0) > 0 else "") + U.fm(x["الفرق"]))}</span>',
                             f'<span class="t-{tn}">{U.num(U.pct(x["النسبة %"]))}</span>',
                             U.pill(x["الحالة"], tn), U.num(x["عدد العمليات"])])
            show(U.card(U.table([("الموظف", False), ("آخر 4 شهور", False), ("الحالي", True), ("الأساس", True),
                                 ("الفرق", True), ("النسبة", True), ("الحالة", False), ("العمليات", True)], rows)
                        if rows else '<p class="note">مفيش نتائج بالتصفية دي.</p>'))
            show('<p class="note">النمو = زيادة 10% أو أكتر، الهبوط = نقص 10% أو أكتر، وغير كده ثبات. "جديد" = مفيش سداد '
                 'في فترة المقارنة، و"متوقف" = كان بيحصّل ومفيش سداد في المدة دي. الموظف اللي ابتدى في نص الشهر '
                 'هيبان في الهبوط أو الجديد، فخد بالك قبل الحكم. الشارت الصغير بالترتيب من أقدم شهر لأحدث شهر.</p>')

# ================================================================ التنبيهات
elif view == "التنبيهات":
    X = load_extra()
    groups = I.alerts(frames, X, overview, S, asof, names)
    n_bad = len(groups[0][2])
    show(U.verdict("ملخص النهارده" if n_bad else "مفيش حاجة مقلقة النهارده",
                   [f"{len(groups[0][2])} حاجة محتاجة انتباه، {len(groups[1][2])} خبر كويس، {len(groups[2][2])} للعلم.",
                    "التنبيهات بتتحسب لوحدها من الأرقام: المحافظ اللي في تراجع، الشهر الجاري مقارنةً بنفس المدة، "
                    "الموظفين اللي وقفوا، الدفعات الاستثنائية، والأيام اللي مفيهاش إدخال."],
                   "bad" if n_bad else "good"))
    show(U.alert_groups(groups))
    if X is None:
        show('<p class="note">تنبيهات الشهر الجاري والموظفين محتاجة اتصال مباشر بـ Odoo (مش ملف لقطة).</p>')

# ================================================================ فئات المديونية
elif view == "فئات المديونية":
    if SNAPSHOT:
        st.info("فئات المبالغ محتاجة اتصال مباشر بـ Odoo (ملف اللقطة مفيهوش التفاصيل دي).")
        st.stop()
    Bk = load_buckets()
    if Bk is None:
        st.stop()
    ms = set()
    for k in ("debt_pay", "debt_cl", "pay_size"):
        if Bk[k] is not None and not Bk[k].empty:
            ms |= set(Bk[k]["month"])
    months = sorted(ms)
    if not months:
        st.info("مفيش بيانات في الفترة المتاحة.")
        st.stop()
    c1, c2, c3 = st.columns([1.6, 2.6, 1.8], gap="medium", vertical_alignment="bottom")
    pid = pid_select(c1)
    last_full = max([m for m in months if m <= asof] or [months[-1]])
    i_end = months.index(last_full)
    rng = c2.select_slider("الفترة", options=months, value=(months[max(0, i_end - 2)], last_full), format_func=P.mlabel)
    with c3:
        kind = segmented("النوع", ["debt", "pay"], "bk_kind",
                         lambda x: "حسب مبلغ المديونية" if x == "debt" else "حسب مبلغ الدفعة")
    if kind == "debt" and not BK.available(Bk, "debt"):
        show(U.card(
            "<p class='note' style='font-size:14px;color:var(--ink)'>عشان أعرف السداد جاي من أنهي مبلغ مديونية، لازم الدفعة "
            "تكون مربوطة بالمطالبة في Odoo. ملقتش حقل في <code>request.collection</code> بيشاور على <code>crm.lead</code>. "
            "لو فيه حقل ربط باسم تاني، اختاره من ⚙️ الإعدادات ← فئات المبالغ.</p>"
            "<p class='note'>لحد كده تقدر تشوف التحصيل حسب مبلغ الدفعة نفسها من الاختيار اللي فوق.</p>",
            "مفيش ربط بين الدفعة والمطالبة"))
        st.stop()
    a, b = rng
    L = len(pd.date_range(a, b, freq="MS"))
    pa, pb = E.mshift(a, -L), E.mshift(a, -1)
    t = BK.summary(Bk, pid, a, b, kind)
    prev = BK.summary(Bk, pid, pa, pb, kind)
    per = P.mlabel(a) if a == b else f"{P.mlabel(a)} ← {P.mlabel(b)}"
    show(U.verdict(f"التحصيل جاي منين؟ · {names[pid]}", [per] + BK.sentences(t, prev, kind), "new"))
    tot = t["التحصيل"].sum()
    npay = t["عدد الدفعات"].sum()
    if kind == "debt":
        debt = t["مديونية مُسندة"].sum()
        show(U.kpis([
            ("التحصيل في الفترة", U.num(U.fm(tot)), f"من مطالبات مربوطة بفئة"),
            ("المديونية المُسندة في الفترة", U.num(U.fm(debt)), f"{U.fm(t['مطالبات مُسندة'].sum())} مطالبة"),
            ("التحصيل ÷ المديونية المُسندة", U.num(U.pct(tot / debt * 100 if debt else None, sign=False)),
             "مؤشر تقريبي (مش نفس المطالبات)"),
            ("متوسط الدفعة", U.num(U.fm(tot / npay if npay else None)), f"{U.fm(npay)} دفعة"),
        ]))
    else:
        show(U.kpis([
            ("التحصيل في الفترة", U.num(U.fm(tot)), ""),
            ("عدد الدفعات", U.num(U.fm(npay)), ""),
            ("متوسط الدفعة", U.num(U.fm(tot / npay if npay else None)), ""),
            ("أكبر فئة", U.e(t.loc[t["التحصيل"].idxmax(), "الفئة"]) if tot else "—", "من حيث المبلغ"),
        ]))
    labels = t["الفئة"].tolist()
    c1, c2 = st.columns(2, gap="medium")
    with c1:
        if kind == "debt":
            show(U.card(U.grouped(labels, t["من التحصيل %"].tolist(), t["من المديونية %"].tolist(),
                                  "نصيبها من التحصيل", "نصيبها من المديونية المُسندة", W=640, H=280,
                                  fmt=lambda v: f"{v:.0f}%"),
                        "نصيب كل فئة: تحصيل مقابل مديونية",
                        "لو العمود الملوّن أعلى من الرمادي، الفئة بتجيب أكتر من حجمها"))
        else:
            show(U.card(U.grouped(labels, t["من التحصيل %"].tolist(), t["من عدد الدفعات %"].tolist(),
                                  "نصيبها من المبلغ", "نصيبها من عدد الدفعات", W=640, H=280,
                                  fmt=lambda v: f"{v:.0f}%"), "نصيب كل فئة: مبلغ مقابل عدد"))
    with c2:
        show(U.card(U.bars(labels, t["التحصيل"].tolist(), {int(t["التحصيل"].values.argmax())} if tot else set(),
                           W=640, H=280, value_fmt=U.short), "التحصيل لكل فئة", "بالريال"))
    rows = []
    for _, r in t.iterrows():
        base = [f"<b>{U.num(r['الفئة'])}</b>", U.num(U.fm(r["التحصيل"])), U.num(U.pct(r["من التحصيل %"], sign=False)),
                U.num(U.fm(r["عدد الدفعات"])), U.num(U.fm(r["متوسط الدفعة"]))]
        if kind == "debt":
            ef = r["الكفاءة"]
            tn = "flat" if pd.isna(ef) else ("good" if ef >= 1.15 else ("bad" if ef <= 0.85 else "flat"))
            base += [U.num(U.fm(r["مطالبات مُسندة"])), U.num(U.fm(r["مديونية مُسندة"])),
                     U.num(U.pct(r["من المديونية %"], sign=False)), U.num(U.pct(r["التحصيل ÷ المديونية %"], sign=False, nd=2)),
                     U.pill("—" if pd.isna(ef) else f"×{ef:.2f}", tn)]
        else:
            base += [U.num(U.pct(r["من عدد الدفعات %"], sign=False))]
        rows.append(base)
    cols = [("الفئة", False), ("التحصيل", True), ("من التحصيل", True), ("عدد الدفعات", True), ("متوسط الدفعة", True)]
    cols += ([("مطالبات مُسندة", True), ("مديونية مُسندة", True), ("من المديونية", True), ("تحصيل ÷ مديونية", True),
              ("الكفاءة", False)] if kind == "debt" else [("من عدد الدفعات", True)])
    show(U.card(U.table(cols, rows), "التفاصيل لكل فئة"))
    first = Bk["pay_size" if kind == "pay" else "debt_pay"]["month"].min()
    hs = BK.monthly_share(Bk, pid, first, b, kind)
    if not hs.empty:
        hs.index = [P.mlabel(m) for m in hs.index]
        show(U.card(U.heat(hs), "نصيب كل فئة من التحصيل شهر بشهر",
                    "كل صف = 100%. اللون الأغمق = النصيب الأكبر. بيبيّن لو التحصيل بيتحرك من فئة لفئة مع الوقت"))
    show('<p class="note">مبلغ المديونية = مبلغ المطالبة (crm.lead) اللي الدفعة مربوطة بيها. "المديونية المُسندة" = المطالبات اللي '
         'اتسندت في نفس الفترة، فـ"التحصيل ÷ المديونية" مؤشر تقريبي لأن الدفعة ممكن تكون على مطالبة اتسندت قبل كده. '
         'الكفاءة = نصيب الفئة من التحصيل ÷ نصيبها من المديونية (أكبر من 1 = الفئة بتجيب أكتر من حجمها). '
         'تقدر تغيّر حدود الفئات من ⚙️ الإعدادات ← فئات المبالغ.</p>')

# ================================================================ تحليل الإسناد
elif view == "تحليل الإسناد":
    if SNAPSHOT:
        st.info("تحليل الإسناد محتاج اتصال مباشر بـ Odoo.")
        st.stop()
    if not link:
        show(U.card("<p class='note' style='font-size:14px;color:var(--ink)'>تحليل الإسناد محتاج حقل يربط الدفعة بالمطالبة "
                    "(عشان نعرف كل دفعة تبع أنهي إسناد). اختاره من ⚙️ الإعدادات ← فئات المبالغ.</p>", "مفيش ربط بين الدفعة والمطالبة"))
        st.stop()
    c1, c2, c3, c4 = st.columns([1.6, 1, 1, 1.2], gap="medium")
    pid = pid_select(c1)
    lookback = c2.selectbox("الفترة", [90, 180, 365], index=1, format_func=lambda d: f"آخر {d} يوم")
    horizon = c3.selectbox("نتابع كل إسناد لحد", [30, 60, 90], index=1, format_func=lambda d: f"يوم {d}")
    with c4:
        with st.popover("إعدادات الدُفعات", use_container_width=True):
            gap = st.slider("أيام الإسناد اللي بينها فرق ≤ كام يوم تبقى نفس الدُفعة", 0, 7, 3)
            min_claims = st.number_input("أقل عدد مطالبات للدُفعة", 1, 100000, 50, step=10)
            max_b = st.slider("أقصى عدد دُفعات في العرض", 3, 12, 6)
    since = (pd.Timestamp.today().normalize() - pd.Timedelta(days=lookback)).strftime("%Y-%m-%d")
    try:
        days_df = fetch_assign_days(since)
    except Exception as ex:  # noqa: BLE001
        st.error(f"تعذّر سحب أيام الإسناد: {ex}")
        st.stop()
    batches = AS.detect_batches(days_df, pid, gap, min_claims).tail(max_b).reset_index(drop=True)
    if batches.empty:
        st.info("مفيش دُفعات إسناد بالحجم ده في الفترة دي. جرّب تقلّل أقل عدد مطالبات من إعدادات الدُفعات.")
        st.stop()
    pays = {}
    with st.spinner("جاري حساب سداد كل دُفعة..."):
        for _, b in batches.iterrows():
            pays[int(b["bid"])] = fetch_batch_pays(link, tuple(sorted(states)), None if pid == E.ALL else int(pid),
                                                   b["start"].strftime("%Y-%m-%d"), b["end"].strftime("%Y-%m-%d"))
    cv = AS.curves(batches, pays, horizon)
    max_k = max(c["avail"] for c in cv.values())
    k = st.slider("عدد الأيام من بداية الإسناد", 1, int(max_k), int(min(max_k, cv[int(batches["bid"].iloc[-1])]["avail"]
                                                                       if int(batches["bid"].iloc[-1]) in cv else max_k)))
    t = AS.at_day(batches, cv, k)
    show(U.verdict(f"تحليل الإسناد · {names[pid]}",
                   [" · ".join(f"{r['label']}: {r['start'].strftime('%d/%m')} – {r['end'].strftime('%d/%m')}" for _, r in batches.iterrows())]
                   + AS.sentences(t, cv, k), "new"))
    show(U.batch_cards(t.to_dict("records"), int(t["bid"].iloc[-1])))
    mode = segmented("العرض", ["amount", "pct", "per1k"], "as_mode",
                     lambda x: {"amount": "المبلغ التراكمي", "pct": "% من مديونية الدُفعة",
                                "per1k": "لكل 1000 مطالبة"}[x])
    series = []
    for bid in reversed(batches["bid"].tolist()):
        c = cv.get(int(bid))
        if c is None:
            continue
        vals = c["cum"][:k]
        if mode == "pct":
            vals = vals / c["debt"] * 100 if c["debt"] else vals * np.nan
        elif mode == "per1k":
            vals = vals / c["n"] * 1000 if c["n"] else vals * np.nan
        series.append((batches.set_index("bid").loc[bid, "label"], [None if pd.isna(v) else float(v) for v in vals]))
    c1, c2 = st.columns([1.4, 1], gap="medium")
    with c1:
        fmt_ = (lambda v: f"{v:.2f}%") if mode == "pct" else U.fm
        show(U.card(U.cumulative(series, None, W=820, H=380, tip_fmt=fmt_), "تراكم التحصيل من يوم بداية كل إسناد",
                    "الخط الملوّن = آخر إسناد. % من المديونية بتشيل فرق حجم الدُفعات وبتقارن الجودة بإنصاف."))
    with c2:
        labs = [r["الإسناد"] for _, r in t.iterrows()]
        show(U.card(U.bars(labs, t["من المديونية %"].tolist(), {len(labs) - 1}, W=560, H=380,
                           value_fmt=lambda v: f"{v:.2f}%",
                           sub=[f"{U.short(x)} ريال" for x in t["المحصّل"]]),
                    f"نسبة التحصيل من المديونية لحد يوم {k}"))
    rows = []
    for d in range(1, k + 1):
        cells = []
        vals = []
        for _, b in batches.iterrows():
            c = cv.get(int(b["bid"]))
            if c is None or d > c["avail"]:
                cells.append("—")
                vals.append(-1)
                continue
            a, n = c["daily"][d - 1], c["daily_n"][d - 1]
            vals.append(a)
            cells.append(f"{U.num(f'{int(n)} / {U.fm(a)}')}")
        mx = max(vals)
        cells = [f"<b>{x}</b>" if v == mx and mx > 0 else x for x, v in zip(cells, vals)]
        rows.append([f"يوم {d}"] + cells)
    show(U.card(U.table([("اليوم", False)] + [(b, True) for b in batches["label"]], rows),
                "تفصيل يوم بيوم", "كل خانة: عدد عمليات السداد / المبلغ. أعلى مبلغ في اليوم بالخط العريض."))
    # ---- ليه إسناد أحسن من إسناد؟
    try:
        lf = [m for m in fetch_lead_fields() if m["type"] in ("selection", "many2one", "boolean") and not m["leak_name"]]
    except Exception:  # noqa: BLE001
        lf = []
    if lf and len(t) >= 2:
        lab_of = {m["name"]: m["label"] for m in lf}
        pick = st.multiselect("قارن تكوين الدُفعات حسب (حقول من المطالبة)", [m["name"] for m in lf],
                              default=[n for n in (st.session_state.get("dr_res") or {}).get("used", [])
                                       if n in lab_of][:3] or [m["name"] for m in lf][:3],
                              format_func=lambda n: lab_of.get(n, n), max_selections=6, key="as_prof")
        full = t[t["كامل"]] if t["كامل"].any() else t
        best_l = full.loc[full["من المديونية %"].idxmax(), "الإسناد"]
        worst_l = full.loc[full["من المديونية %"].idxmin(), "الإسناد"]
        prof = {}
        cols_ = st.columns(2, gap="medium")
        for i, f in enumerate(pick):
            parts = {}
            for _, b in batches.iterrows():
                pr = fetch_batch_prof(f, None if pid == E.ALL else int(pid), b["start"].strftime("%Y-%m-%d"),
                                      b["end"].strftime("%Y-%m-%d"))
                if not pr.empty:
                    parts[b["label"]] = pr.set_index("value")["n"] / pr["n"].sum() * 100
            if not parts:
                continue
            tab = pd.DataFrame(parts).T.fillna(0)
            tab = tab[tab.mean().sort_values(ascending=False).index[:7]]
            prof[lab_of[f]] = tab
            with cols_[i % 2]:
                show(U.card(U.heat(tab, first_col="الإسناد"), f"تكوين الدُفعات حسب {lab_of[f]}",
                            "نسبة كل قيمة من مطالبات الدُفعة"))
        ins = AS.composition_insight(prof, best_l, worst_l)
        if ins:
            show(U.verdict(f"إيه الفرق بين أحسن دُفعة ({best_l}) وأضعف دُفعة ({worst_l})؟", ins, "new"))
    show('<p class="note">الدُفعة = أيام إسناد متتالية لنفس المحفظة (الفرق بينها ≤ أيام الإعداد). يوم 1 = أول يوم إسناد في الدُفعة. '
         'المحصّل = الدفعات على مطالبات الدُفعة دي بس (عن طريق ربط الدفعة بالمطالبة)، بالحالات المختارة كتحصيل.</p>')

# ================================================================ مين بيدفع؟
elif view == "مين بيدفع؟":
    if SNAPSHOT or not link:
        show(U.card("<p class='note' style='font-size:14px;color:var(--ink)'>النموذج محتاج اتصال مباشر بـ Odoo وحقل ربط الدفعة "
                    "بالمطالبة (⚙️ الإعدادات ← فئات المبالغ).</p>", "مين بيدفع؟"))
        st.stop()
    try:
        lf = fetch_lead_fields()
    except Exception as ex:  # noqa: BLE001
        st.error(f"مقدرتش أقرا حقول المطالبة: {ex}")
        st.stop()
    show(U.hero("مين بيدفع؟ النموذج بيتعلّم من حقول المطالبة نفسها",
                ["بياخد عيّنة مطالبات اتسندت قبل كده، ويشوف مين دفع منهم خلال فترة محددة، ويحسب تأثير كل حقل "
                 "(الجنسية، عمر الدين، أرقام التواصل، حالة الخدمة، المدينة… أي حقل موجود في Odoo).",
                 "وبعدين يرتّب المطالبات المفتوحة حسب احتمال السداد، عشان الفريق يبدأ بالأهم."]))
    lab_of = {m["name"]: m["label"] for m in lf}
    pf_opts = [p_ for p_ in overview.pid if p_ != E.ALL]
    c1, c2, c3, c4 = st.columns([2, 1.2, 1, 1], gap="medium")
    pids = c1.multiselect("المحافظ (فاضي = الكل)", pf_opts, format_func=lambda p_: names.get(p_, str(p_)), key="dr_pids")
    win = c2.selectbox("مطالبات اتسندت في", [180, 365, 730], index=1, format_func=lambda d: f"آخر {d} يوم")
    horizon = c3.selectbox("دفع خلال", [30, 60, 90], index=1, format_func=lambda d: f"{d} يوم")
    limit = c4.selectbox("حجم العيّنة", [5000, 10000, 20000, 40000], index=1, format_func=lambda n: f"{n:,} مطالبة")
    default_f = [m["name"] for m in lf if not m["leak_name"]][:30]
    with st.expander(f"الحقول اللي النموذج هيتعلّم منها ({len(default_f)} حقل افتراضياً من {len(lf)})"):
        fsel = st.multiselect("الحقول", [m["name"] for m in lf], default=default_f,
                              format_func=lambda n: f"{lab_of.get(n, n)} ({n})", key="dr_fields")
        st.caption("الحقول اللي اسمها بيقول إنها بتتحدّث بعد السداد (مدفوع، متبقي، مرحلة…) مش متعلّمة افتراضياً. "
                   "وحتى لو اخترتها، النموذج بيكشف التسريب من البيانات ويشيلها.")
    d_to = (pd.Timestamp.today().normalize() - pd.Timedelta(days=horizon)).strftime("%Y-%m-%d")
    d_from = (pd.Timestamp.today().normalize() - pd.Timedelta(days=win + horizon)).strftime("%Y-%m-%d")
    params = (link, tuple(sorted(states)), tuple(sorted(pids)), d_from, d_to, horizon, limit, tuple(sorted(fsel)),
              tuple(debt_edges))
    if st.button("🚀 تدريب سريع", type="primary", use_container_width=True):
        with st.spinner("بسحب العيّنة من Odoo وبتعلّم... (أول مرة ممكن تاخد دقيقة)"):
            try:
                st.session_state["dr_res"] = run_training(*params)
                st.session_state["dr_params"] = params
            except Exception as ex:  # noqa: BLE001
                st.error(f"التدريب وقف: {ex}")
    res = st.session_state.get("dr_res")
    if res is None:
        st.info("اختار الإعدادات ودوس 🚀 تدريب سريع. النتيجة بتتحفظ 12 ساعة لأي حد يفتح الصفحة بنفس الإعدادات.")
        st.stop()
    if st.session_state.get("dr_params") != params:
        st.caption("⚠️ النتيجة اللي قدامك من إعدادات قديمة. دوس تدريب تاني عشان تتحدّث.")
    show(U.verdict("إيه اللي بيأثر على السداد؟", DR.sentences(res), "good" if res["capture"] is not None else "flat"))
    cap = res["capture"]
    p10 = DR.capture_at(cap, 10) if cap is not None else (None, None)
    p20 = DR.capture_at(cap, 20) if cap is not None else (None, None)
    show(U.kpis([
        ("حجم التدريب", U.num(U.fm(res["n"])), f"{res['rate0'] * 100:.1f}% منهم دفعوا خلال {res['params']['horizon']} يوم"),
        ("دقة الترتيب (AUC)", U.num(f"{res['auc']:.2f}" if pd.notna(res["auc"]) else "—"),
         "0.5 عشوائي · 0.7 كويس · 0.8+ ممتاز"),
        ("أعلى 10% بالنموذج", U.num(f"{p10[0]:.0f}%" if p10[0] else "—"), "من كل الدافعين"),
        ("أعلى 20% بالنموذج", U.num(f"{p20[0]:.0f}%" if p20[0] else "—"),
         f"من الدافعين و{p20[1]:.0f}% من المبالغ" if p20[1] else ""),
    ]))
    c1, c2 = st.columns([1, 1], gap="medium")
    with c1:
        items = []
        for f in res["features"][:18]:
            tone = "flat" if f["leak"] else ("good" if f["iv"] >= 0.1 else ("new" if f["iv"] >= 0.02 else "flat"))
            sub = U.pill("تسريب؟", "warn") if f["leak"] else U.pill(DR.iv_label(f["iv"]), tone)
            items.append((f["label"], min(f["iv"], 2.0), tone, sub))
        show(U.card(U.hbars(items), "قوة تأثير كل حقل على السداد (IV)",
                    "أقل من 0.02 ضعيف · 0.02–0.1 متوسط · 0.1–0.3 قوي · أكبر من 0.3 قوي جداً"))
    with c2:
        if cap is not None:
            show(U.card(U.capture_chart(cap), "لو اشتغلنا بترتيب النموذج، هنمسك كام؟",
                        "على 25% من البيانات النموذج ماشافهاش وهو بيتعلّم"))
    good_feats = [f for f in res["features"] if not f["leak"]][:8]
    cols_ = st.columns(2, gap="medium")
    for i, f in enumerate(good_feats):
        with cols_[i % 2]:
            show(U.card(U.lift_table(f["table"]), f"{f['label']} · IV {f['iv']:.2f}",
                        f"نسبة السداد في كل فئة مقارنة بالمتوسط ({res['rate0'] * 100:.1f}%)"))
    # ---- ترتيب المطالبات المفتوحة
    if res.get("model"):
        show('<div class="card" style="margin-bottom:8px"><h3>قايمة الأولوية: المطالبات المفتوحة مرتبة باحتمال السداد</h3>'
             '<div class="s" style="margin:0">مطالبات اتسندت حديثاً ومحدش دفع عليها لسه. ابدأوا من فوق.</div></div>')
        oc1, oc2 = st.columns([1, 3])
        recent = oc1.selectbox("اتسندت في", [30, 60, 90], index=1, format_func=lambda d: f"آخر {d} يوم")
        if oc2.button("رتّب المطالبات المفتوحة", use_container_width=True):
            with st.spinner("بسحب المطالبات وبرتّبها..."):
                try:
                    used = res["model"]["feats"]
                    meta_used = tuple(sorted(n for n in used if n != "amount"))
                    oc = fetch_open_claims(meta_used, tuple(sorted(pids)),
                                           (pd.Timestamp.today().normalize() - pd.Timedelta(days=recent)).strftime("%Y-%m-%d"),
                                           20000)
                    if not oc.empty:
                        pays_o = CL.fetch_payments_for(get_odoo(), link, oc["lead_id"].tolist(), states)
                        oc = oc[~oc["lead_id"].isin(set(pays_o["lead_id"]))].copy()
                        oc["احتمال السداد %"] = DR.score(res, oc) * 100
                        st.session_state["dr_open"] = oc.sort_values("احتمال السداد %", ascending=False)
                except Exception as ex:  # noqa: BLE001
                    st.error(f"تعذّر الترتيب: {ex}")
        oc = st.session_state.get("dr_open")
        if oc is not None and not oc.empty:
            top_ = oc.head(150)
            rows = [[U.num(r["_name"] or r["lead_id"]), U.e(r["_debitor_id"]), U.e(names.get(r["pid"], "")),
                     U.num(U.fm(r["amount"])), U.num(f"{r['احتمال السداد %']:.1f}%"),
                     U.pill("عالي" if r["احتمال السداد %"] >= res["rate0"] * 200 else
                            ("متوسط" if r["احتمال السداد %"] >= res["rate0"] * 100 else "منخفض"),
                            "good" if r["احتمال السداد %"] >= res["rate0"] * 200 else
                            ("warn" if r["احتمال السداد %"] >= res["rate0"] * 100 else "flat"))]
                    for _, r in top_.iterrows()]
            show(U.card(U.table([("المطالبة", False), ("المدين", False), ("المحفظة", False), ("المديونية", True),
                                 ("احتمال السداد", True), ("الأولوية", False)], rows),
                        f"أعلى {len(top_)} من {len(oc):,} مطالبة مفتوحة"))
            exp = oc.rename(columns={"_name": "المطالبة", "_debitor_id": "المدين", "amount": "المديونية"})
            exp["المحفظة"] = exp["pid"].map(names)
            st.download_button("⬇️ تنزيل القايمة كاملة (CSV)", exp[["lead_id", "المطالبة", "المدين", "المحفظة", "المديونية",
                                                                  "احتمال السداد %"]].to_csv(index=False).encode("utf-8-sig"),
                               "priority_list.csv", "text/csv", use_container_width=True)
    show('<p class="note">IV (Information Value) هو مقياس بنوك الائتمان لقوة تأثير المتغير. النموذج Logistic على WOE '
         '(نفس فكرة بطاقات التقييم). الأرقام علاقات في البيانات ومش إثبات سبب: لو فئة بتدفع أكتر، ده معناه إنها أولى بالمجهود، '
         'مش إن الحقل نفسه هو اللي بيخلّيها تدفع.</p>')

# ================================================================ التوقعات
elif view == "التوقعات":
    c1, c2 = st.columns([2, 1], gap="medium")
    pid = pid_select(c1)
    h = c2.selectbox("كام شهر قدام", [3, 6], format_func=lambda n: f"{n} شهور")
    df = E.build_series(frames, pid, asof)
    r = FC.forecast(df["collected"], h) if not df.empty else None
    if r is None:
        st.info("المحفظة دي تاريخها أقل من 8 شهور، مش كفاية لتوقّع محترم.")
        st.stop()
    X = load_extra()
    now_line = []
    if X is not None and not X["daily"].empty:
        cm = P.months_available(X["daily"])[-1]
        if cm in r["fc"].index:
            pr = P.pace(X["daily"], X["entry"], pid, cm, P.default_day(X["daily"], cm), 6)
            if pr["forecast"]:
                now_line.append(f"الشهر الجاري ({P.mlabel(cm, False)}) من نبض الشهر الفعلي: متوقّع يقفل على "
                                f"<b>{U.fm(pr['forecast'])}</b> (بين {U.fm(pr['fc_low'])} و{U.fm(pr['fc_high'])})، "
                                f"والنموذج الشهري كان متوقّع {U.fm(r['fc'].loc[cm, 'mid'])}.")
    show(U.verdict(f"توقّع التحصيل · {names[pid]}", FC.sentences(r, P.mlabel) + now_line, "new"))
    hist = r["hist"].tail(24)
    show(U.card(U.fc_chart([mlab(m, 24) for m in hist.index], hist.tolist(), [mlab(m, 24) for m in r["fc"].index],
                           r["fc"]["mid"].tolist(), r["fc"]["lo"].tolist(), r["fc"]["hi"].tolist()),
                "التحصيل الشهري والتوقّع", "المنطقة المظللة = المدى المتوقّع (80%) محسوب من أخطاء النموذج على الماضي"))
    c1, c2 = st.columns([1.2, 1], gap="medium")
    with c1:
        rows = [[P.mlabel(m), U.num(U.fm(x["mid"])), U.num(U.fm(x["lo"])), U.num(U.fm(x["hi"])),
                 U.num(f"±{r['acc'][i] * 100:.0f}%")] for i, (m, x) in enumerate(r["fc"].iterrows())]
        show(U.card(U.table([("الشهر", False), ("المتوقّع", True), ("أقل", True), ("أعلى", True),
                             ("خطأ الاختبار", True)], rows), "أرقام التوقّع"))
    with c2:
        rows = [[U.e(k), U.num(f"{r['weights'].get(k, 0) * 100:.0f}%"),
                 U.num(f"±{r['mape'][k] * 100:.0f}%" if pd.notna(r["mape"][k]) else "—")] for k in FC.MODELS]
        show(U.card(U.table([("النموذج", False), ("الوزن", True), ("خطأ الشهر الجاي", True)], rows),
                    "النماذج المستخدمة", "كل نموذج وزنه على قد دقته في الاختبار على آخر 6 شهور"))
    # ---- كل المحافظ
    rows, tot_next = [], 0.0
    for _, o in overview[(overview.pid != E.ALL) & (~overview.level.isin(["dormant"]))].iterrows():
        dd = E.build_series(frames, o["pid"], asof)
        rr = FC.forecast(dd["collected"], 2) if not dd.empty else None
        if rr is None:
            continue
        nx = rr["fc"]["mid"].iloc[0]
        l3 = rr["hist"].iloc[-3:].mean()
        ch = nx / l3 - 1 if l3 else np.nan
        tot_next += nx
        rows.append((nx, [U.e(o["name"]), U.num(U.fm(l3)), U.num(U.fm(nx)),
                          f'<span class="t-{U.tone_of(ch)}">{U.num(U.pct(ch * 100))}</span>',
                          U.num(U.fm(rr["fc"]["mid"].iloc[1])), U.num(f"±{rr['acc'][0] * 100:.0f}%"),
                          U.pill("طالع" if ch >= 0.05 else ("نازل" if ch <= -0.05 else "ثابت"), U.tone_of(ch))]))
    rows.sort(key=lambda x: -x[0])
    if rows:
        show(U.card(U.table([("المحفظة", False), ("متوسط آخر 3", True), (P.mlabel(r["fc"].index[0], False), True),
                             ("عن آخر 3", True), (P.mlabel(r["fc"].index[1], False) if len(r["fc"]) > 1 else "بعده", True),
                             ("دقة", True), ("الاتجاه", False)], [x[1] for x in rows]),
                    f"توقّع كل المحافظ · المجموع {U.fm(tot_next)}", "مرتبة من الأكبر للأصغر"))

# ================================================================ اسأل بياناتك
elif view == "اسأل بياناتك":
    if not ai_chain:
        show(U.card(
            '<ol class="steps">'
            '<li><b>Groq (الأساسي، الأقوى):</b> سجّل في <b>console.groq.com</b> ← API Keys ← Create API Key. '
            'بيبدأ بـ <code>gsk_</code>. مجاني ومن غير كارت.</li>'
            '<li><b>Google Gemini (احتياطي):</b> من <b>aistudio.google.com</b> ← Get API key. بيبدأ بـ <code>AIza</code>.</li>'
            '<li><b>OpenRouter (احتياطي):</b> من <b>openrouter.ai</b> ← Keys. بيبدأ بـ <code>sk-or-</code>.</li>'
            '<li><b>Hugging Face (احتياطي أخير):</b> Access Tokens ← Fine-grained بصلاحية Inference Providers.</li>'
            '<li>للتجربة: الصق المفاتيح في ⚙️ الإعدادات ← الذكاء الاصطناعي. للدايم: في Streamlit Secrets:<br>'
            '<code>[ai]</code><br><code>groq = "gsk_..."</code><br><code>gemini = "AIza..."</code><br>'
            '<code>openrouter = "sk-or-..."</code><br><code>huggingface = "hf_..."</code></li></ol>'
            '<p class="note">مفيش موديل قوي مجاني من غير أي حدود، فالتطبيق بيجمع الحصص المجانية: بيبدأ بأقوى موديل، '
            'ولو حصته خلصت بينقل للي بعده لوحده. المفاتيح سرّية: متحطهاش في الكود ولا على GitHub.</p>',
            "اسأل بياناتك محتاجة مفتاح مجاني واحد على الأقل", "Groq لوحده كفاية للبداية، والباقي احتياطي"))
        st.stop()
    X = load_extra() or data.empty_extra()
    tb = AI.Toolbox(frames, X, S, asof, frames["names"], buckets=load_buckets(), drivers=st.session_state.get("dr_res"))
    dmin = X["daily"]["date"].min() if not X["daily"].empty else None
    ctx = dict(company=company, today=pd.Timestamp.today().strftime("%Y-%m-%d"), asof=E.ym(asof),
               daily_from=dmin.strftime("%Y-%m-%d") if dmin is not None else "غير متاحة",
               states="، ".join(STATE_LABELS.get(x, x) for x in states), fu_start=E.ym(frames["fu_start"]),
               window=S.window, baseline=S.baseline, green=green, red=red)
    chat = st.session_state.setdefault("chat", [])

    def show_trace(trace):
        if not trace:
            return
        with st.expander("🔎 إزاي اتحسب"):
            for it in trace:
                st.caption(f"الحسبة: {it['tool']} · {json.dumps(it['input'], ensure_ascii=False)}")
                if it["error"]:
                    st.error(it["error"])
                elif it["table"] is not None and not it["table"].empty:
                    tt = it["table"]
                    if "التحصيل" in tt.columns and len(tt) > 2:
                        lb = [str(i) for i in tt.index]
                        show(U.bars(lb, tt["التحصيل"].tolist(), {len(lb) - 1}, W=1000, H=240))
                    show(U.df_table(tt))

    c1, c2 = st.columns([5, 1], vertical_alignment="center")
    c1.caption(f"{len(ai_chain)} موديل جاهز بالترتيب، أولهم {ai_chain[0]['model']} · الأرقام كلها بتتحسب بالكود من Odoo، "
               "والموديل بيختار الحسبة ويكتب الإجابة. مفيش أي بيانات مديونين بتتبعت له.")
    if c2.button("محادثة جديدة", use_container_width=True):
        st.session_state["chat"] = []
        st.rerun()
    if not chat:
        sugg = ["الشهر ده ماشي إزاي مقارنة بالشهور اللي فاتت؟ وهنقفل على كام؟",
                "مين أكتر 5 موظفين زادوا ومين أكتر 5 نزلوا الشهر ده؟",
                "أنهي محافظ في تراجع وليه؟",
                "السدادات جاية من أنهي فئات مديونية في آخر 3 شهور؟"]
        cols = st.columns(2, gap="small")
        for i, sg in enumerate(sugg):
            if cols[i % 2].button(sg, key=f"sg{i}", use_container_width=True):
                st.session_state["pending"] = sg
                st.rerun()
    for msg in chat:
        with st.chat_message(msg["role"]):
            st.markdown(msg["content"])
            if msg.get("used"):
                st.caption(f"جاوب: {msg['used']}")
            show_trace(msg.get("trace"))
    q = st.chat_input("اسأل أي حاجة عن التحصيل...") or st.session_state.pop("pending", None)
    if q:
        with st.chat_message("user"):
            st.markdown(q)
        with st.chat_message("assistant"):
            with st.spinner("بحسب..."):
                used, fails = None, []
                try:
                    ans, trace, used, fails = AI.ask(q, chat, tb, ai_chain, ctx)
                except Exception as ex:  # noqa: BLE001
                    ans, trace = f"حصلت مشكلة: {ex}", []
            st.markdown(ans)
            if used:
                st.caption(f"جاوب: {used}" + (f" · اتخطّى {len(fails)} موديل خلصت حصته أو وقع" if fails else ""))
            show_trace(trace)
        chat += [{"role": "user", "content": q}, {"role": "assistant", "content": ans, "trace": trace,
                  "used": used}]
