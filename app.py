import json
import os

import pandas as pd
import streamlit as st

import altair as alt

import ai as AI
import data
import engine as E
import pace as P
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
# ===================================

st.set_page_config(page_title="صحة التحصيل", page_icon="📈", layout="wide")
st.markdown("<style>.stApp{direction:rtl}</style>", unsafe_allow_html=True)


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
    st.header("الهوية")
    company = st.text_input("اسم الشركة", "إجادة")
    color = st.color_picker("اللون الرئيسي", "#0b5cab")
    st.header("مصدر البيانات")
    states = st.multiselect("حالات الدفع المحسوبة كتحصيل", list(STATE_LABELS),
                            default=DEFAULT_STATES, format_func=STATE_LABELS.get)
    snap_file = st.file_uploader("اختياري: ملف لقطة (odoo_metadata_7.json) بدل Odoo", type=["json"])

if not states:
    st.info("اختار حالة دفع واحدة على الأقل.")
    st.stop()

snap_path = os.environ.get("EJADA_SNAPSHOT")
try:
    if snap_file is not None:
        frames = data.from_snapshot(json.load(snap_file))
    elif snap_path and os.path.exists(snap_path):
        frames = data.from_snapshot(json.load(open(snap_path, encoding="utf-8")))
    else:
        frames = fetch_frames(tuple(sorted(states)))
except Exception as e:  # noqa: BLE001
    st.error(f"تعذّر تحميل البيانات: {e}")
    st.stop()

names = dict(frames["names"])
names[E.ALL] = "الشركة كلها"
last_data_month = frames["pay"]["month"].max()
default_asof = min((pd.Timestamp.today().normalize().replace(day=1) - pd.DateOffset(months=1)), last_data_month)
all_months = list(pd.date_range(last_data_month - pd.DateOffset(months=47), last_data_month, freq="MS"))

with st.sidebar:
    st.header("الحكم على الحالة")
    asof = st.selectbox("آخر شهر محسوب", all_months, index=all_months.index(default_asof),
                        format_func=E.ym, help="الشهر الناقص بيضلل المقارنة، فالافتراضي آخر شهر كامل.")
    window = st.slider("عدد الشهور الأخيرة اللي بنحكم عليها", 1, 6, 3)
    baseline = st.slider("عدد الشهور السابقة للمقارنة", 3, 24, 12)
    green = st.slider("أخضر لو التحصيل ≥ % من المتوسط السابق", 100, 150, 110)
    red = st.slider("أحمر لو التحصيل < % من المتوسط السابق", 50, 100, 85)
    min_hist = st.slider("أقل تاريخ (شهور) للحكم", 2, 12, 4)
    min_monthly = st.number_input("أقل متوسط شهري يتحسب (ريال)", 0, 1_000_000, 10_000, step=5_000)

S = E.Settings(window=window, baseline=baseline, green=green / 100, red=red / 100,
               min_history=min_hist, min_monthly=float(min_monthly))

# ---------------------------------------------------------------- مكوّنات العرض
def spark_svg(vals, c, w=130, h=30):
    vals = [float(v) for v in vals] or [0.0]
    lo, hi = min(vals), max(vals)
    span = (hi - lo) or 1.0
    step = w / max(1, len(vals) - 1)
    pts = " ".join(f"{i * step:.1f},{h - 3 - (v - lo) / span * (h - 6):.1f}" for i, v in enumerate(vals))
    return (f'<svg width="{w}" height="{h}" viewBox="0 0 {w} {h}"><polyline points="{pts}" fill="none" '
            f'stroke="{c}" stroke-width="2" stroke-linejoin="round"/></svg>')


def go(pid):
    st.session_state["view"] = "شركة"
    st.session_state["pid"] = pid


def card(row, key):
    emoji, label, c = E.LEVELS[row["level"]]
    with st.container(border=True):
        st.markdown(f"<div style='border-right:6px solid {c};padding-right:10px'>"
                    f"<div style='font-size:17px;font-weight:700'>{emoji} {row['name']}</div>"
                    f"<div style='color:{c};font-weight:600'>{label}"
                    + (f" · {row['ratio'] * 100:.0f}% من المعتاد" if row["ratio"] else "") + "</div>"
                    f"<div style='opacity:.75;font-size:13px'>متوسط آخر {S.window} شهور: {E.fm(row['cur_avg'])}</div>"
                    f"{spark_svg(row['spark'], c)}</div>", unsafe_allow_html=True)
        st.button("التفاصيل", key=f"btn_{key}", on_click=go, args=(row["pid"],))


def load_extra():
    """البيانات اليومية: من Odoo بس (ملف اللقطة مفيهوش بيانات يومية)."""
    if snap_file is not None or (snap_path and os.path.exists(snap_path)):
        return None
    try:
        return fetch_extra(tuple(sorted(states)))
    except Exception as e:  # noqa: BLE001
        st.error(f"تعذّر سحب البيانات اليومية: {e}")
        return None


def styled(df):
    """تنسيق أرقام للعرض مع الحفاظ على الفرز الصحيح."""
    f = {}
    for c in df.columns:
        if pd.api.types.is_numeric_dtype(df[c]) and not pd.api.types.is_bool_dtype(df[c]):
            if "نسبة المحصّل" in str(c):
                f[c] = lambda x: "—" if pd.isna(x) else f"{x:.0f}%"
            elif "%" in str(c):
                f[c] = lambda x: "—" if pd.isna(x) else f"{x:+.1f}%"
            else:
                f[c] = lambda x: "—" if pd.isna(x) else f"{x:,.0f}"
    return df.style.format(f)


def fmt_table(df, pct_cols=()):
    out = df.copy()
    out.index = [E.ym(i) for i in out.index]
    for c in out.columns:
        out[c] = out[c].map(lambda x: ("—" if pd.isna(x) else (f"{x:+.0f}%" if c in pct_cols else f"{x:,.0f}")))
    return out


# ---------------------------------------------------------------- الصفحات
st.title(f"📈 صحة التحصيل — {company}")
st.caption(f"التحصيل = الدفعات في الحالات المختارة · الحكم على آخر {S.window} شهور حتى {E.ym(asof)} "
           f"مقابل المتوسط السابق لنفس المحفظة")

view = st.radio("العرض", ["نظرة عامة", "نبض الشهر", "شركة", "مقارنة فترات", "🤖 اسأل بياناتك"], horizontal=True, key="view", label_visibility="collapsed")

overview = E.evaluate_all(frames, asof, S)

if view == "نظرة عامة":
    counts = overview[overview.pid != E.ALL].level.value_counts()
    cols = st.columns(len(E.LEVELS))
    for col, (lv, (emoji, label, c)) in zip(cols, E.LEVELS.items()):
        col.metric(f"{emoji} {label}", int(counts.get(lv, 0)))
    show = st.multiselect("إظهار", list(E.LEVELS), default=["red", "yellow", "green", "new", "dormant"],
                          format_func=lambda x: E.LEVELS[x][1])
    top = overview[overview.pid == E.ALL]
    if not top.empty:
        card(top.iloc[0], "all")
    rest = overview[(overview.pid != E.ALL) & overview.level.isin(show)]
    for i in range(0, len(rest), 3):
        for col, (_, row) in zip(st.columns(3), rest.iloc[i:i + 3].iterrows()):
            with col:
                card(row, row["pid"])

elif view == "شركة":
    pid = st.selectbox("الشركة (المحفظة)", list(overview.pid), key="pid", format_func=lambda p: names.get(p, str(p)))
    df = E.build_series(frames, pid, asof)
    ev = E.evaluate(df, asof, S)
    emoji, label, c = E.LEVELS[ev["level"]]
    st.markdown(f"<div style='background:{c}22;border-right:8px solid {c};padding:14px 18px;border-radius:8px'>"
                f"<div style='font-size:22px;font-weight:800'>{emoji} {names[pid]} — {label}</div>"
                + "".join(f"<div style='margin-top:6px'>{t}</div>" for t in ev["sentences"]) + "</div>",
                unsafe_allow_html=True)
    if df.empty:
        st.stop()
    win = pd.date_range(E.mshift(asof, -(S.window - 1)), asof, freq="MS")
    cur = df.reindex(win)
    m = st.columns(4)
    m[0].metric(f"متوسط التحصيل (آخر {S.window})", E.fm(ev["cur_avg"]))
    m[1].metric("المتوسط السابق", E.fm(ev["base_avg"]))
    m[2].metric("الموظفين الشغالين (متوسط)", E.fm(cur.workers.mean()))
    m[3].metric("المطالبات المُسندة (متوسط شهري)", E.fm(cur.assigned_n.mean()))
    st.subheader("التحصيل الشهري (آخر 24 شهر)")
    st.bar_chart(df.collected.tail(24).rename("التحصيل"), color=color)
    st.subheader("الموظفين الشغالين والمطالبات المُسندة")
    st.line_chart(df[["workers", "assigned_n"]].tail(24).rename(
        columns={"workers": "موظفين شغالين", "assigned_n": "مطالبات مُسندة"}))

    recs = E.recommendations(df, asof, S, ev)
    if recs:
        st.subheader("💡 ملاحظات وتوصيات")
        for r in recs:
            st.markdown(f"- {r}")
    c1, c2 = st.columns(2)
    with c1:
        st.subheader("🏆 أفضل الشهور")
        b = E.best_months(df, S)
        if not b.empty:
            st.dataframe(fmt_table(b[["collected", "workers", "assigned_n", "pay_n", "أعلى من الوسيط بـ %"]]
                                   .rename(columns={"collected": "التحصيل", "workers": "موظفين",
                                                    "assigned_n": "مُسند", "pay_n": "دفعات"}),
                                   pct_cols=("أعلى من الوسيط بـ %",)))
    with c2:
        st.subheader("🔎 أقرب الشهور للوضع الحالي")
        sm = E.similar_months(df, asof, S)
        if not sm.empty:
            st.dataframe(fmt_table(sm[["collected", "workers", "assigned_n", "مقارنة بالحالي %"]]
                                   .rename(columns={"collected": "التحصيل", "workers": "موظفين",
                                                    "assigned_n": "مُسند"}), pct_cols=("مقارنة بالحالي %",)))
    st.caption("الموظف الشغّال = أكبر عدد محصّلين مختلفين ظهروا في الدفعات أو في المتابعات (غير المستوردة) في الشهر. "
               "المتابعات المسجّلة بدأت سبتمبر 2025 وبتكبر مع الوقت، فمقارنتها بالماضي القريب ممكن تبالغ. "
               "الملاحظات مرتبطة بالأرقام ومش إثبات إنها السبب."
               + (" الشركة كلها: عدد الموظفين مجموع المحافظ (الموظف الواحد ممكن يتكرر)." if pid == E.ALL else ""))

elif view == "مقارنة فترات":
    pid = st.selectbox("الشركة (المحفظة)", list(overview.pid), key="pid", format_func=lambda p: names.get(p, str(p)))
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
    ca, cb = st.columns(2)
    A = ca.select_slider("الفترة (أ)", options=opts, value=a_def, format_func=E.ym)
    B = cb.select_slider("الفترة (ب)", options=opts, value=b_def, format_func=E.ym)
    cmp_ = E.compare_periods(df, A, B)
    tab = cmp_.copy()
    for col in ("الفترة أ", "الفترة ب"):
        tab[col] = tab[col].map(lambda x: "—" if pd.isna(x) else f"{x:,.0f}")
    tab["التغير (أ عن ب) %"] = cmp_["التغير (أ عن ب) %"].map(lambda x: "—" if pd.isna(x) else f"{x:+.0f}%")
    st.dataframe(tab)
    chg = cmp_.loc["متوسط التحصيل الشهري", "التغير (أ عن ب) %"]
    if pd.notna(chg):
        word = "أعلى" if chg > 0 else "أقل"
        st.markdown(f"**متوسط التحصيل الشهري في الفترة (أ) {word} من (ب) بنسبة {abs(chg):.0f}%.**")
    xa = df.reindex(pd.date_range(A[0], A[1], freq="MS")).collected.fillna(0).tolist()
    xb = df.reindex(pd.date_range(B[0], B[1], freq="MS")).collected.fillna(0).tolist()
    n = max(len(xa), len(xb))
    chart = pd.DataFrame({"الفترة أ": xa + [None] * (n - len(xa)), "الفترة ب": xb + [None] * (n - len(xb))},
                         index=[f"شهر {i + 1}" for i in range(n)])
    st.bar_chart(chart)

elif view == "نبض الشهر":
    X = load_extra()
    if X is None or X["daily"].empty:
        st.info("نبض الشهر محتاج البيانات اليومية من Odoo مباشرة (ملف اللقطة مفيهوش بيانات يومية).")
        st.stop()
    months = P.months_available(X["daily"])
    c1, c2, c3, c4 = st.columns([2, 1.3, 1, 1.4])
    pid = c1.selectbox("الشركة (المحفظة)", list(overview.pid), key="pid", format_func=lambda p: names.get(p, str(p)))
    m = c2.selectbox("الشهر", months, index=len(months) - 1, format_func=P.mlabel)
    day = int(c3.number_input("لحد يوم", 1, P.dim(m), P.default_day(X["daily"], m)))
    n_hist = c4.slider("عدد الشهور السابقة للمقارنة", 2, 12, 6)
    target = st.number_input("تارجت الشهر (اختياري، ريال)", 0, 1_000_000_000, 0, step=10_000)
    r = P.pace(X["daily"], X["entry"], pid, m, day, n_hist, target or None)

    v = r["vs_avg"]
    lv = "gray" if v is None else ("green" if v >= 0.05 else ("red" if v <= -0.10 else "yellow"))
    _, _, c = E.LEVELS[lv]
    head = {"green": "الشهر ماشي أعلى من المعتاد في نفس المدة", "yellow": "الشهر ماشي قريب من المعتاد",
            "red": "الشهر ماشي أقل من المعتاد في نفس المدة", "gray": "مفيش مقارنة كفاية"}[lv]
    st.markdown(f"<div style='background:{c}22;border-right:8px solid {c};padding:14px 18px;border-radius:8px'>"
                f"<div style='font-size:22px;font-weight:800'>{names[pid]} · {P.mlabel(m)}: {head}</div>"
                + "".join(f"<div style='margin-top:6px'>{t}</div>" for t in r["sentences"]) + "</div>",
                unsafe_allow_html=True)

    tab = r["table"]
    if not tab.empty:
        cur = tab.iloc[0]
        k = st.columns(4)
        k[0].metric(f"التحصيل لحد يوم {r['day']}", E.fm(r["cum"]),
                    None if v is None else f"{v * 100:+.1f}% عن المتوسط")
        k[1].metric("لكل يوم عمل", E.fm(cur["لكل يوم عمل"]),
                    None if r["vs_avg_pd"] is None else f"{r['vs_avg_pd'] * 100:+.1f}% عن المتوسط")
        if r["complete"]:
            k[2].metric("إجمالي الشهر", E.fm(cur["إجمالي الشهر"]))
        else:
            k[2].metric("توقّع نهاية الشهر", E.fm(r["forecast"]),
                        help=None if r["forecast"] is None else f"بين {E.fm(r['fc_low'])} و{E.fm(r['fc_high'])}")
        k[3].metric(f"أيام العمل لحد يوم {r['day']}", E.fm(cur["أيام العمل"]))

        st.subheader("تراكم السداد يوم بيوم")
        cv = r["curves"].copy()
        cv.index.name = "اليوم"
        long = cv.reset_index().melt("اليوم", var_name="الشهر", value_name="التراكمي").dropna()
        labels = list(cv.columns)
        greys = ["#9DADB6", "#8A9BA5", "#7F929C", "#6F838E", "#5C717C", "#4D6270",
                 "#B5C2C9", "#A6B5BD", "#93A4AD", "#82949E", "#71848F", "#617582"]
        rng = [color] + greys[:len(labels) - 1]
        long["الحالي"] = (long["الشهر"] == labels[0]).map({True: "1", False: "0"})
        base = alt.Chart(long).encode(
            x=alt.X("اليوم:Q", scale=alt.Scale(domain=[1, 31]), title="يوم الشهر"),
            y=alt.Y("التراكمي:Q", title=None, axis=alt.Axis(format="~s")),
            color=alt.Color("الشهر:N", scale=alt.Scale(domain=labels, range=rng), sort=labels,
                            legend=alt.Legend(orient="bottom", title=None)),
            tooltip=["الشهر", "اليوم", alt.Tooltip("التراكمي:Q", format=",.0f")])
        lines = base.mark_line().encode(size=alt.Size("الحالي:N", scale=alt.Scale(domain=["1", "0"], range=[3.5, 1.6]),
                                                      legend=None))
        rule = alt.Chart(pd.DataFrame({"x": [r["day"]]})).mark_rule(strokeDash=[4, 4], color="#888").encode(x="x:Q")
        st.altair_chart((lines + rule).properties(height=360), use_container_width=True)

        st.subheader(f"الشهور جنب بعض (من يوم 1 لحد يوم {r['day']})")
        show = tab.set_index("الشهر")
        if v is not None:
            show["الحالي مقابله %"] = (r["cum"] / show["التحصيل لحد اليوم"].replace(0, float("nan")) - 1) * 100
            show.iloc[0, show.columns.get_loc("الحالي مقابله %")] = float("nan")
        st.dataframe(styled(show), use_container_width=True)
        if r["heavy"]:
            st.caption("الأيام اللي بتجيب أكبر نسبة من التحصيل تاريخياً: "
                       + "، ".join(f"يوم {d_} (~{s_ * 100:.0f}%)" for d_, s_ in r["heavy"]))

    st.subheader(f"الموظفين من يوم 1 لحد يوم {r['day']}")
    if X["coll"].empty:
        st.info("مفيش بيانات موظفين يومية.")
    else:
        t1, t2, t3 = st.columns([1.6, 1.2, 1.2])
        b = t1.radio("الأساس", ["prev", "avg"], horizontal=True,
                     format_func=lambda x: "نفس المدة في الشهر اللي قبله" if x == "prev" else "متوسط آخر 3 شهور")
        stt = t2.selectbox("الحالة", ["الكل", "نمو", "ثبات", "هبوط", "جديد", "متوقف"])
        q = t3.text_input("بحث بالاسم")
        cd = P.collectors_period(X["coll"], pid, m, day, b)
        for w in P.big_single_jumps(X["coll"], pid, m, day):
            st.warning("⚠️ " + w)
        if not cd.empty:
            cnt = cd["الحالة"].value_counts()
            st.caption(" · ".join(f"{k_}: {int(cnt.get(k_, 0))}" for k_ in ["نمو", "ثبات", "هبوط", "جديد", "متوقف"]))
            ok = cd[cd["الحالة"].isin(["نمو", "ثبات", "هبوط"])]
            mv1, mv2 = st.columns(2)
            with mv1:
                st.markdown("**أكبر 5 زيادة**")
                for _, rr in ok[ok["الفرق"] > 0].nlargest(5, "الفرق").iterrows():
                    st.markdown(f"- {rr['الموظف']}: :green[+{E.fm(rr['الفرق'])}]")
            with mv2:
                st.markdown("**أكبر 5 نقص**")
                for _, rr in ok[ok["الفرق"] < 0].nsmallest(5, "الفرق").iterrows():
                    st.markdown(f"- {rr['الموظف']}: :red[{E.fm(rr['الفرق'])}]")
            if stt != "الكل":
                cd = cd[cd["الحالة"] == stt]
            if q:
                cd = cd[cd["الموظف"].str.contains(q, regex=False)]
            st.dataframe(styled(cd.set_index("الموظف")), use_container_width=True,
                         column_config={"آخر الشهور": st.column_config.BarChartColumn(
                             "آخر الشهور", help="نفس المدة في آخر 4 شهور، الأخير هو الشهر المختار")})
        st.caption("النمو = زيادة 10% أو أكتر، الهبوط = نقص 10% أو أكتر. جديد = مفيش سداد في فترة المقارنة. "
                   "الموظف اللي ابتدى في نص الشهر هيبان في الهبوط أو الجديد، فخد بالك قبل الحكم.")

elif view == "🤖 اسأل بياناتك":
    cfg = st.secrets.get("anthropic", {})
    api_key = cfg.get("api_key") if cfg else None
    if not api_key:
        st.warning("حط مفتاح Claude API في Settings > Secrets تحت [anthropic] باسم api_key.")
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
                st.caption(f"الأداة: {it['tool']} · المدخلات: {it['input']}")
                if it["error"]:
                    st.error(it["error"])
                elif it["table"] is not None and not it["table"].empty:
                    st.dataframe(styled(it["table"].drop(columns=["آخر الشهور"], errors="ignore")),
                                 use_container_width=True)
                    if "التحصيل" in it["table"].columns and len(it["table"]) > 2:
                        st.bar_chart(it["table"]["التحصيل"], color=color)

    top = st.columns([4, 1])
    top[0].caption("الأرقام كلها بتتحسب بالكود من Odoo، والموديل بيختار الحسبة ويكتب الإجابة. "
                   "مفيش أي بيانات مديونين بتتبعت له.")
    if top[1].button("محادثة جديدة"):
        st.session_state["chat"] = []
        st.rerun()
    if not chat:
        sugg = ["الشهر ده ماشي إزاي مقارنة بالشهور اللي فاتت؟ وهنقفل على كام؟",
                "مين أكتر 5 موظفين زادوا ومين أكتر 5 نزلوا الشهر ده؟",
                "أنهي محافظ في تراجع ولي إيه؟",
                "قارن آخر 3 شهور بنفس الفترة السنة اللي فاتت للشركة كلها"]
        cols = st.columns(2)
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
                except Exception as e:  # noqa: BLE001
                    ans, trace = f"حصلت مشكلة: {e}", []
            st.markdown(ans)
            show_trace(trace)
        chat += [{"role": "user", "content": q}, {"role": "assistant", "content": ans, "trace": trace}]
