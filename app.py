import json
import os

import pandas as pd
import streamlit as st

import ai as AI
import data
import engine as E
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
PAGES = ["نظرة عامة", "نبض الشهر", "شركة", "مقارنة فترات", "اسأل بياناتك"]
# ===================================

st.set_page_config(page_title="صحة التحصيل", page_icon="📈", layout="wide")


def show(html):
    U.show(st, html)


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


with st.sidebar:
    st.markdown("#### ⚙️ الإعدادات")
    with st.expander("الهوية"):
        company = st.text_input("اسم الشركة", "إجادة")
        color = st.color_picker("اللون الرئيسي", DEFAULT_COLOR)
    with st.expander("مصدر البيانات"):
        states = st.multiselect("حالات الدفع المحسوبة كتحصيل", list(STATE_LABELS),
                                default=DEFAULT_STATES, format_func=STATE_LABELS.get)
        snap_file = st.file_uploader("اختياري: ملف لقطة (odoo_metadata_7.json) بدل Odoo", type=["json"])

show(U.css(color))

if not states:
    st.info("اختار حالة دفع واحدة على الأقل من الإعدادات.")
    st.stop()

snap_path = os.environ.get("EJADA_SNAPSHOT")
try:
    if snap_file is not None:
        frames = data.from_snapshot(json.load(snap_file))
    elif snap_path and os.path.exists(snap_path):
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

with st.sidebar:
    with st.expander("الحكم على الحالة"):
        asof = st.selectbox("آخر شهر محسوب", all_months, index=all_months.index(default_asof),
                            format_func=P.mlabel, help="الشهر الناقص بيضلل المقارنة، فالافتراضي آخر شهر كامل.")
        window = st.slider("عدد الشهور الأخيرة اللي بنحكم عليها", 1, 6, 3)
        baseline = st.slider("عدد الشهور السابقة للمقارنة", 3, 24, 12)
        green = st.slider("أخضر لو التحصيل ≥ % من المتوسط السابق", 100, 150, 110)
        red = st.slider("أحمر لو التحصيل < % من المتوسط السابق", 50, 100, 85)
        min_hist = st.slider("أقل تاريخ (شهور) للحكم", 2, 12, 4)
        min_monthly = st.number_input("أقل متوسط شهري يتحسب (ريال)", 0, 1_000_000, 10_000, step=5_000)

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
    if snap_file is not None or (snap_path and os.path.exists(snap_path)):
        return None
    try:
        return fetch_extra(tuple(sorted(states)))
    except Exception as ex:  # noqa: BLE001
        st.error(f"تعذّر سحب البيانات اليومية: {ex}")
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
              f"آخر بيانات: {P.mlabel(last_data_month)}"))

st.session_state.setdefault("view", PAGES[0])
if st.session_state["view"] not in PAGES:
    st.session_state["view"] = PAGES[0]
if hasattr(st, "segmented_control"):
    view = st.segmented_control("العرض", PAGES, key="view", on_change=keep_view, label_visibility="collapsed")
else:
    view = st.radio("العرض", PAGES, key="view", horizontal=True, label_visibility="collapsed")
view = view or st.session_state.get("_last_view", PAGES[0])
st.write("")

overview = E.evaluate_all(frames, asof, S)

# ================================================================ نظرة عامة
if view == "نظرة عامة":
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
    for i in range(0, len(rest), 3):
        cols = st.columns(3, gap="medium")
        for col, (_, row) in zip(cols, rest.iloc[i:i + 3].iterrows()):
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
    show(U.card(U.bars(labels, last.collected.tolist(), hl, W=1120, H=300), "التحصيل الشهري",
                f"آخر {len(last)} شهر · الأعمدة الملوّنة هي فترة الحكم"))
    c1, c2 = st.columns(2, gap="medium")
    with c1:
        show(U.card(U.bars(labels, last.workers.fillna(0).tolist(), hl, color="#5C717C", W=520, H=220),
                    "الموظفين الشغالين"))
    with c2:
        show(U.card(U.bars(labels, last.assigned_n.tolist(), hl, color="#5C717C", W=520, H=220),
                    "المطالبات المُسندة"))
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

# ================================================================ اسأل بياناتك
elif view == "اسأل بياناتك":
    cfg = st.secrets.get("anthropic", {}) if hasattr(st, "secrets") else {}
    api_key = cfg.get("api_key") if cfg else None
    if not api_key:
        show(U.card(
            '<ol class="steps">'
            '<li>افتح <b>platform.claude.com</b> واعمل حساب (أو سجّل دخول).</li>'
            '<li>من <b>Settings ← Billing</b> اشحن رصيد (Buy credits). الخدمة مدفوعة مقدماً بالاستهلاك، '
            'ومن غير رصيد المفتاح مش هيشتغل.</li>'
            '<li>من <b>Settings ← API keys</b> دوس <b>Create key</b>، سمّيه مثلاً ejada-app، وانسخه فوراً '
            '(بيبدأ بـ <code>sk-ant-</code> وبيظهر مرة واحدة بس).</li>'
            '<li>في Streamlit Cloud: افتح التطبيق ← <b>Settings ← Secrets</b> وضيف تحت بيانات Odoo:'
            '<br><code>[anthropic]</code><br><code>api_key = "sk-ant-..."</code></li>'
            '<li>احفظ، والتطبيق هيعيد التشغيل لوحده والصفحة دي هتشتغل.</li></ol>'
            '<p class="note">المفتاح سرّي زي باسورد Odoo: متحطهوش في الكود ولا على GitHub، مكانه الـ Secrets بس.</p>',
            "اسأل بياناتك محتاجة مفتاح Claude API",
            "خطوات مرة واحدة، حوالي 5 دقايق"))
        st.stop()
    X = load_extra() or data.empty_extra()
    tb = AI.Toolbox(frames, X, S, asof, frames["names"])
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
                    t = it["table"]
                    if "التحصيل" in t.columns and len(t) > 2:
                        lb = [str(i) for i in t.index]
                        show(U.bars(lb, t["التحصيل"].tolist(), {len(lb) - 1}, W=1000, H=240))
                    show(U.df_table(t))

    c1, c2 = st.columns([5, 1])
    c1.caption("الأرقام كلها بتتحسب بالكود من Odoo، والموديل بيختار الحسبة ويكتب الإجابة. "
               "مفيش أي بيانات مديونين بتتبعت له.")
    if c2.button("محادثة جديدة", use_container_width=True):
        st.session_state["chat"] = []
        st.rerun()
    if not chat:
        sugg = ["الشهر ده ماشي إزاي مقارنة بالشهور اللي فاتت؟ وهنقفل على كام؟",
                "مين أكتر 5 موظفين زادوا ومين أكتر 5 نزلوا الشهر ده؟",
                "أنهي محافظ في تراجع وليه؟",
                "قارن آخر 3 شهور بنفس الفترة السنة اللي فاتت للشركة كلها"]
        cols = st.columns(2, gap="small")
        for i, sg in enumerate(sugg):
            if cols[i % 2].button(sg, key=f"sg{i}", use_container_width=True):
                st.session_state["pending"] = sg
                st.rerun()
    for msg in chat:
        with st.chat_message(msg["role"]):
            st.markdown(msg["content"])
            show_trace(msg.get("trace"))
    q = st.chat_input("اسأل أي حاجة عن التحصيل...") or st.session_state.pop("pending", None)
    if q:
        with st.chat_message("user"):
            st.markdown(q)
        with st.chat_message("assistant"):
            with st.spinner("بحسب..."):
                try:
                    ans, trace = AI.ask(q, [{"role": h["role"], "content": h["content"]} for h in chat], tb,
                                        api_key, cfg.get("model"), ctx)
                except Exception as ex:  # noqa: BLE001
                    ans, trace = f"حصلت مشكلة: {ex}", []
            st.markdown(ans)
            show_trace(trace)
        chat += [{"role": "user", "content": q}, {"role": "assistant", "content": ans, "trace": trace}]
