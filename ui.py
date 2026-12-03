"""
مكوّنات التصميم: CSS عام، كروت، مؤشرات، جداول، ورسومات SVG.
كل دالة بترجع HTML جاهز، والعرض بيتم بـ show().
"""
from __future__ import annotations

__version__ = "2026.12.03-3"

from html import escape

import numpy as np
import pandas as pd

INK, MUTED, LINE, BG, SURF = "#13232B", "#5B6E78", "#E2E8EC", "#F4F6F8", "#FFFFFF"
UP, UP_S = "#1B8A4B", "#E1F4E8"
DOWN, DOWN_S = "#C23B2A", "#FBE4E0"
WARN, WARN_S = "#A8691A", "#FBF0DC"
NEW, NEW_S = "#2F5FA8", "#E2EBF8"
FLAT, FLAT_S = "#6B7C85", "#EBF0F2"
GREYS = ["#C9D3D9", "#B4C1C8", "#A0AFB8", "#8C9DA7", "#7A8C97", "#697C87",
         "#D4DCE0", "#BFCAD0", "#ABB9C1", "#97A7B0", "#84959F", "#72858F"]
FONT = "'IBM Plex Sans Arabic','Segoe UI',Tahoma,Arial,sans-serif"

TONES = {"good": (UP, UP_S), "bad": (DOWN, DOWN_S), "warn": (WARN, WARN_S),
         "new": (NEW, NEW_S), "flat": (FLAT, FLAT_S)}
LEVEL_TONE = {"green": "good", "yellow": "warn", "red": "bad", "new": "new", "dormant": "flat", "gray": "flat"}
STATUS_TONE = {"نمو": "good", "هبوط": "bad", "ثبات": "flat", "جديد": "new", "متوقف": "warn"}


# ---------------------------------------------------------------- أساسيات
def e(x) -> str:
    return escape(str(x))


def fm(x, nd=0) -> str:
    if x is None or (isinstance(x, float) and np.isnan(x)):
        return "—"
    try:
        if pd.isna(x):
            return "—"
    except (TypeError, ValueError):
        pass
    return f"{x:,.{nd}f}"


def pct(x, sign=True, nd=1) -> str:
    if x is None or pd.isna(x):
        return "—"
    return f"{x:+.{nd}f}%" if sign else f"{x:.{nd}f}%"


def short(v) -> str:
    v = float(v)
    a = abs(v)
    if a >= 1e6:
        return f"{v / 1e6:.1f}".rstrip("0").rstrip(".") + "M"
    if a >= 1e3:
        return f"{v / 1e3:.1f}".rstrip("0").rstrip(".") + "k"
    return f"{v:.0f}"


def num(s) -> str:
    return f'<span class="num">{e(s)}</span>'


def tone_of(p, up=0.05, down=-0.05) -> str:
    if p is None or pd.isna(p):
        return "flat"
    return "good" if p >= up else ("bad" if p <= down else "flat")


def show(st, html: str):
    """st.markdown بيعامل السطور الفاضية والمسافات كـ Markdown، فبنضغط الـ HTML في سطر واحد."""
    st.markdown(" ".join(line.strip() for line in html.splitlines() if line.strip()), unsafe_allow_html=True)


def css(accent: str) -> str:
    return f"""<style>
@import url('https://fonts.googleapis.com/css2?family=IBM+Plex+Sans+Arabic:wght@400;500;600;700&display=swap');
:root{{--accent:{accent};--accent-soft:{accent}18;--accent-mid:{accent}40;--ink:{INK};--muted:{MUTED};--line:{LINE};
--bg:{BG};--surf:{SURF};--font:{FONT}}}
.stApp{{direction:rtl;background:var(--bg)}}
.stApp,.stApp [data-testid="stMarkdownContainer"],.stApp [data-testid="stWidgetLabel"],.stApp input,.stApp textarea,
.stApp button,.stApp h1,.stApp h2,.stApp h3,.stApp [data-baseweb="select"],.stApp [data-testid="stCaptionContainer"],
.stApp [data-testid="stChatMessageContent"]{{font-family:var(--font)!important}}
[data-testid="stHeader"]{{background:transparent}}
#MainMenu,footer,[data-testid="stDecoration"]{{visibility:hidden;height:0}}
.block-container,[data-testid="stMainBlockContainer"]{{padding:1.4rem 2.2rem 4rem;max-width:100%}}
[data-testid="stSidebarCollapsedControl"],[data-testid="stSidebar"]{{display:none}}
[data-testid="stBaseButton-segmented_control"],[data-testid="stBaseButton-pills"]{{background:var(--surf)!important;
color:var(--ink)!important;border-color:var(--line)!important}}
[data-testid="stBaseButton-segmented_control"]:hover,[data-testid="stBaseButton-pills"]:hover{{color:var(--accent)!important}}
[data-testid="stBaseButton-segmented_controlActive"]{{background:var(--accent)!important;border-color:var(--accent)!important}}
[data-testid="stBaseButton-segmented_controlActive"] *{{color:#fff!important}}
[data-testid="stBaseButton-pillsActive"]{{background:var(--accent-soft)!important;border-color:var(--accent)!important}}
[data-testid="stBaseButton-pillsActive"] *{{color:var(--accent)!important}}
.stApp [data-baseweb="select"]>div,.stApp [data-baseweb="input"],.stApp [data-baseweb="base-input"],
.stApp [data-baseweb="textarea"]{{background:var(--surf)!important;border-color:var(--line)!important;border-radius:10px!important}}
[data-testid="stPopoverBody"]{{direction:rtl;min-width:min(620px,92vw)}}
[data-testid="stPopover"] button{{border-radius:10px;background:var(--surf);border:1px solid var(--line)}}
[data-testid="stSidebar"]{{direction:rtl;background:var(--surf);border-left:1px solid var(--line)}}
[data-testid="stSidebar"] [data-testid="stExpander"]{{border:1px solid var(--line);border-radius:12px;background:var(--surf)}}
[data-testid="stVerticalBlockBorderWrapper"]:has(> div > [data-testid="stVerticalBlock"] .pcard){{border-radius:14px}}
.stButton>button{{border-radius:10px;border:1px solid var(--line);background:var(--surf);color:var(--ink);font-weight:500}}
.stButton>button:hover{{border-color:var(--accent);color:var(--accent)}}
[data-testid="stExpander"] details{{border-radius:12px;border-color:var(--line);background:var(--surf)}}
[data-testid="stChatMessage"]{{background:var(--surf);border:1px solid var(--line);border-radius:14px;padding:14px 16px}}
.num{{font-variant-numeric:tabular-nums;direction:ltr;unicode-bidi:isolate;display:inline-block}}
.ehead{{display:flex;flex-wrap:wrap;gap:12px;align-items:flex-end;justify-content:space-between;margin:0 0 14px}}
.ehead h1{{font-size:26px;font-weight:700;margin:0;padding:0;color:var(--ink);line-height:1.3}}
.ehead .s{{color:var(--muted);font-size:13.5px;margin-top:4px}}
.chip{{display:inline-flex;gap:6px;align-items:center;font-size:12.5px;color:var(--muted);background:var(--surf);
border:1px solid var(--line);border-radius:999px;padding:4px 12px}}
.chip i{{width:8px;height:8px;border-radius:50%;background:var(--accent);display:inline-block}}
.card{{background:var(--surf);border:1px solid var(--line);border-radius:16px;padding:18px 20px;margin:0 0 14px;color:var(--ink);max-width:100%;overflow-x:auto}}
.card h3{{font-size:16.5px;font-weight:700;margin:0 0 2px;padding:0;color:var(--ink)}}
.card .s{{font-size:13px;color:var(--muted);margin:0 0 12px}}
.verdict{{display:flex;gap:16px;align-items:stretch}}
.verdict .bar{{width:6px;border-radius:6px;flex:none}}
.verdict .t{{font-size:21px;font-weight:700;line-height:1.4;margin:0 0 6px}}
.verdict p{{margin:5px 0;color:var(--muted);font-size:14.5px;line-height:1.75}}
.kpis{{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px;margin:0 0 14px}}
.kpi{{background:var(--surf);border:1px solid var(--line);border-radius:14px;padding:14px 16px}}
.kpi .l{{font-size:12.5px;color:var(--muted)}}
.kpi .v{{font-size:24px;font-weight:700;margin-top:2px;color:var(--ink);line-height:1.35}}
.kpi .d{{font-size:12.5px;margin-top:2px;color:var(--muted)}}
.t-good{{color:{UP}}}.t-bad{{color:{DOWN}}}.t-warn{{color:{WARN}}}.t-new{{color:{NEW}}}.t-flat{{color:{FLAT}}}
.pill{{display:inline-block;font-size:12px;font-weight:600;padding:2px 10px;border-radius:999px;white-space:nowrap}}
.p-good{{background:{UP_S};color:{UP}}}.p-bad{{background:{DOWN_S};color:{DOWN}}}.p-warn{{background:{WARN_S};color:{WARN}}}
.p-new{{background:{NEW_S};color:{NEW}}}.p-flat{{background:{FLAT_S};color:{FLAT}}}
.tbl{{overflow-x:auto;max-width:100%}}
.tbl table{{width:100%;border-collapse:collapse;font-size:13.5px;color:var(--ink)}}
.tbl th,.tbl td{{padding:9px 10px;text-align:right;border:0;border-bottom:1px solid var(--line);white-space:nowrap}}
.tbl th{{font-weight:600;color:var(--muted);font-size:12px;background:transparent}}
.tbl td.n,.tbl th.n{{text-align:left}}
.tbl tr.hl td{{background:var(--accent-soft);font-weight:600}}
.tbl tr:last-child td{{border-bottom:0}}
.tbl tbody tr:hover td{{background:#F7F9FA}}
.tbl tr.hl:hover td{{background:var(--accent-soft)}}
.chart svg{{display:block;width:100%;height:auto;max-height:460px;direction:ltr}}
.chart{{overflow-x:auto}}
.legend{{display:flex;flex-wrap:wrap;gap:6px 16px;font-size:12.5px;color:var(--muted);margin-top:8px}}
.legend i{{display:inline-block;width:10px;height:10px;border-radius:3px;margin-inline-end:6px;vertical-align:-1px}}
.pcard{{color:var(--ink)}}
.pcard .top{{display:flex;justify-content:space-between;align-items:flex-start;gap:8px}}
.pcard .nm{{font-size:15.5px;font-weight:700;line-height:1.4}}
.pcard .big{{font-size:22px;font-weight:700;margin:8px 0 0}}
.pcard .sm{{font-size:12.5px;color:var(--muted)}}
.pcard svg{{display:block;margin-top:8px;width:100%;height:34px}}
.movers{{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin:0 0 14px}}
.mv{{background:var(--surf);border:1px solid var(--line);border-radius:14px;padding:12px 16px}}
.mv h4{{font-size:13.5px;margin:0 0 6px;padding:0;color:var(--ink);font-weight:700}}
.mv .r{{display:flex;justify-content:space-between;gap:8px;font-size:13.5px;padding:4px 0;border-bottom:1px dashed var(--line);color:var(--ink)}}
.mv .r:last-child{{border-bottom:0}}
.note{{font-size:12.5px;color:var(--muted);line-height:1.8;margin:6px 0 0}}
.alert{{display:flex;gap:10px;align-items:flex-start;background:{WARN_S};color:#7A4D12;border-radius:12px;padding:10px 14px;
font-size:13.5px;margin:0 0 8px}}
.steps{{counter-reset:s;margin:6px 0 0;padding:0;list-style:none}}
.steps li{{counter-increment:s;position:relative;padding:8px 40px 8px 0;font-size:14px;color:var(--ink);line-height:1.8}}
.steps li::before{{content:counter(s);position:absolute;right:0;top:8px;width:26px;height:26px;border-radius:50%;
background:var(--accent-soft);color:var(--accent);font-weight:700;display:flex;align-items:center;justify-content:center;font-size:13px}}
.steps code{{direction:ltr;unicode-bidi:isolate;background:#F1F4F6;border-radius:6px;padding:1px 6px;font-size:12.5px}}
.heat td.h{{text-align:center;font-variant-numeric:tabular-nums}}
.alist{{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px;margin:0 0 14px}}
.agrp{{background:var(--surf);border:1px solid var(--line);border-radius:14px;padding:14px 16px;border-top:4px solid}}
.agrp h4{{margin:0 0 8px;padding:0;font-size:15px;font-weight:700}}
.agrp .it{{font-size:13.5px;line-height:1.75;padding:7px 0;border-bottom:1px dashed var(--line);color:var(--ink)}}
.agrp .it:last-child{{border-bottom:0}}
.bcards{{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:12px;margin:0 0 14px}}
.bc{{background:var(--surf);border:1px solid var(--line);border-radius:14px;padding:12px 14px;border-top:4px solid #B4C1C8}}
.bc.on{{border-top-color:var(--accent);background:linear-gradient(180deg,var(--accent-soft),var(--surf) 40%)}}
.bc .h{{display:flex;justify-content:space-between;align-items:baseline;font-size:12px;color:var(--muted)}}
.bc .h b{{font-size:14.5px;color:var(--ink)}}
.bc .big{{font-size:22px;font-weight:700;margin:6px 0 8px}}
.bc .r{{display:flex;justify-content:space-between;font-size:12.5px;padding:3px 0;border-bottom:1px dashed var(--line);color:var(--muted)}}
.bc .r span:last-child{{color:var(--ink);font-weight:600}}
.hero{{background:linear-gradient(120deg,var(--accent),#0B4F4B);color:#fff;border-radius:18px;padding:20px 24px;margin:0 0 14px}}
.hero h2{{font-size:20px;margin:0 0 6px;padding:0;color:#fff}} .hero p{{margin:4px 0;opacity:.92;font-size:14px;line-height:1.8}}
@media (max-width:1100px){{.alist{{grid-template-columns:1fr}}}}
@media (max-width:820px){{.kpis{{grid-template-columns:repeat(2,minmax(0,1fr))}}.movers{{grid-template-columns:1fr}}
.verdict .t{{font-size:18px}}}}
</style>"""


# ---------------------------------------------------------------- مكوّنات
def header(title, sub="", chip=""):
    c = f'<span class="chip"><i></i>{e(chip)}</span>' if chip else ""
    return f'<div class="ehead"><div><h1>{e(title)}</h1><div class="s">{e(sub)}</div></div>{c}</div>'


def card(inner, title=None, sub=None):
    h = f"<h3>{e(title)}</h3>" if title else ""
    s = f'<div class="s">{e(sub)}</div>' if sub else ""
    return f'<div class="card">{h}{s}{inner}</div>'


def verdict(title, lines, tone="flat"):
    c = TONES[tone][0]
    body = "".join(f"<p>{ln}</p>" for ln in lines)
    return (f'<div class="card"><div class="verdict"><div class="bar" style="background:{c}"></div><div>'
            f'<div class="t" style="color:{c}">{e(title)}</div>{body}</div></div></div>')


def kpis(items):
    """items: [(label, value_html, sub_html)]"""
    return '<div class="kpis">' + "".join(
        f'<div class="kpi"><div class="l">{e(l)}</div><div class="v">{v}</div><div class="d">{d or "&nbsp;"}</div></div>'
        for l, v, d in items) + "</div>"


def delta(p, label="", sign=True):
    """p = نسبة عشرية (0.12 = 12%)"""
    if p is None or pd.isna(p):
        return '<span class="t-flat">—</span>'
    t = tone_of(p)
    return f'<span class="t-{t}">{num(pct(p * 100, sign))}</span> {e(label)}'


def pill(text, tone):
    return f'<span class="pill p-{tone}">{e(text)}</span>'


def table(cols, rows, hl=None):
    """cols: [(title, numeric?)]; rows: [[cell_html,...]]; hl: set of row indexes to highlight"""
    hl = hl or set()
    th = "".join(f'<th class="{"n" if n else ""}">{e(t)}</th>' for t, n in cols)
    body = "".join(
        f'<tr class="{"hl" if i in hl else ""}">' + "".join(
            f'<td class="{"n" if cols[j][1] else ""}">{c}</td>' for j, c in enumerate(r)) + "</tr>"
        for i, r in enumerate(rows))
    return f'<div class="tbl"><table><thead><tr>{th}</tr></thead><tbody>{body}</tbody></table></div>'


def df_table(df: pd.DataFrame, hl=None, index=True):
    """جدول عام من DataFrame: الأرقام بفواصل والنسب بعلامة."""
    d = df.reset_index() if (index and not isinstance(df.index, pd.RangeIndex)) else df
    cols, rows = [], []
    numeric = {c: pd.api.types.is_numeric_dtype(d[c]) and not pd.api.types.is_bool_dtype(d[c]) for c in d.columns}
    for c in d.columns:
        cols.append((str(c), numeric[c]))
    for _, r in d.iterrows():
        row = []
        for c in d.columns:
            v = r[c]
            if isinstance(v, (list, tuple, np.ndarray)):
                row.append(spark(list(v)))
            elif numeric[c]:
                if "%" in str(c):
                    sign = "نسبة المحصّل" not in str(c)
                    cls = f't-{tone_of(v / 100)}' if sign and pd.notna(v) else ""
                    row.append(f'<span class="{cls}">{num(pct(v, sign))}</span>')
                else:
                    row.append(num(fm(v)))
            elif isinstance(v, bool) or isinstance(v, np.bool_):
                row.append("✓" if v else "—")
            elif str(c) == "الحالة" and str(v) in STATUS_TONE:
                row.append(pill(v, STATUS_TONE[str(v)]))
            else:
                row.append(e("—" if v is None or (isinstance(v, float) and np.isnan(v)) else v))
        rows.append(row)
    return table(cols, rows, hl)


def movers(title_up, ups, title_down, downs):
    def block(t, items, tone):
        rs = "".join(f'<div class="r"><span>{e(n)}</span><span class="t-{tone}">{num(v)}</span></div>' for n, v in items)
        return f'<div class="mv"><h4>{e(t)}</h4>{rs or "<div class=r><span>—</span></div>"}</div>'
    return f'<div class="movers">{block(title_up, ups, "good")}{block(title_down, downs, "bad")}</div>'


def alert(text):
    return f'<div class="alert"><span>⚠️</span><span>{text}</span></div>'


def legend(items):
    return '<div class="legend">' + "".join(f'<span><i style="background:{c}"></i>{e(t)}</span>' for t, c in items) + "</div>"


# ---------------------------------------------------------------- رسومات SVG
def spark(vals, accent=None, w=74, h=24):
    vals = [0.0 if v is None or pd.isna(v) else float(v) for v in vals] or [0.0]
    mx = max(max(vals), 1.0)
    bw = (w - 2 * (len(vals) - 1)) / len(vals)
    out = []
    for i, v in enumerate(vals):
        bh = max(1.5, v / mx * (h - 2))
        c = "var(--accent)" if i == len(vals) - 1 else "#B4C1C8"
        out.append(f'<rect x="{i * (bw + 2):.1f}" y="{h - bh:.1f}" width="{bw:.1f}" height="{bh:.1f}" rx="2" fill="{c}"/>')
    return f'<svg width="{w}" height="{h}" viewBox="0 0 {w} {h}" style="direction:ltr;vertical-align:middle">{"".join(out)}</svg>'


def spark_line(vals, color, w=300, h=34):
    vals = [0.0 if v is None or pd.isna(v) else float(v) for v in vals] or [0.0]
    lo, hi = min(vals), max(vals)
    span = (hi - lo) or 1.0
    step = w / max(1, len(vals) - 1)
    pts = [(i * step, h - 4 - (v - lo) / span * (h - 8)) for i, v in enumerate(vals)]
    p = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)
    area = f"0,{h} " + p + f" {pts[-1][0]:.1f},{h}"
    return (f'<svg viewBox="0 0 {w} {h}" preserveAspectRatio="none"><polygon points="{area}" fill="{color}" opacity=".10"/>'
            f'<polyline points="{p}" fill="none" stroke="{color}" stroke-width="2" stroke-linejoin="round" '
            f'vector-effect="non-scaling-stroke"/></svg>')


def _nice(raw):
    if raw <= 0:
        return 1.0
    p = 10 ** np.floor(np.log10(raw))
    f = raw / p
    return (1 if f <= 1 else 2 if f <= 2 else 2.5 if f <= 2.5 else 5 if f <= 5 else 10) * p


def bars(labels, values, hl=(), color="var(--accent)", base="#C9D3D9", sub=None, W=720, H=260, value_fmt=None):
    """أعمدة: hl = indexes تتلوّن بلون أساسي، والباقي رمادي. sub = سطر تاني تحت كل عمود."""
    n = len(values)
    if n == 0:
        return ""
    vals = [0.0 if v is None or pd.isna(v) else float(v) for v in values]
    ml, mr, mt, mb = 8, 8, 26, 44 if sub else 30
    mx = max(max(vals), 1.0) * 1.1
    bw = (W - ml - mr) / n
    vf = value_fmt or (fm if n <= 8 else short)
    fs = 11 if n <= 12 else 9.5
    g = [f'<line x1="{ml}" x2="{W - mr}" y1="{H - mb}" y2="{H - mb}" stroke="{LINE}"/>']
    for i, v in enumerate(vals):
        h = (H - mt - mb) * v / mx
        w = bw * (0.62 if n <= 12 else 0.7)
        x = ml + i * bw + (bw - w) / 2
        y = H - mb - h
        on = i in hl
        g.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{max(h, 0.5):.1f}" rx="4" '
                 f'fill="{color if on else base}"><title>{e(labels[i])}: {fm(v)}</title></rect>')
        g.append(f'<text x="{x + w / 2:.1f}" y="{y - 6:.1f}" text-anchor="middle" font-size="{fs}" '
                 f'font-weight="{700 if on else 500}" fill="{INK if on else MUTED}">{e(vf(v))}</text>')
        g.append(f'<text x="{x + w / 2:.1f}" y="{H - mb + 17:.1f}" text-anchor="middle" font-size="{fs}" '
                 f'font-weight="{700 if on else 400}" fill="{INK if on else MUTED}">{e(labels[i])}</text>')
        if sub:
            g.append(f'<text x="{x + w / 2:.1f}" y="{H - mb + 33:.1f}" text-anchor="middle" font-size="10" '
                     f'fill="{MUTED}">{e(sub[i])}</text>')
    return f'<div class="chart"><svg viewBox="0 0 {W} {H}" font-family="{FONT}">{"".join(g)}</svg></div>'


def grouped(labels, a, b, na="الفترة أ", nb="الفترة ب", W=720, H=260, fmt=None):
    n = len(labels)
    if n == 0:
        return ""
    A = [0.0 if v is None or pd.isna(v) else float(v) for v in a]
    B = [0.0 if v is None or pd.isna(v) else float(v) for v in b]
    ml, mr, mt, mb = 8, 8, 24, 30
    mx = max(max(A + B), 1.0) * 1.12
    gw = (W - ml - mr) / n
    bw = min(34, gw * 0.34)
    g = [f'<line x1="{ml}" x2="{W - mr}" y1="{H - mb}" y2="{H - mb}" stroke="{LINE}"/>']
    for i in range(n):
        cx = ml + i * gw + gw / 2
        for j, (v, c, nm) in enumerate([(A[i], "var(--accent)", na), (B[i], "#A0AFB8", nb)]):
            h = (H - mt - mb) * v / mx
            x = cx - bw - 2 if j == 0 else cx + 2
            g.append(f'<rect x="{x:.1f}" y="{H - mb - h:.1f}" width="{bw:.1f}" height="{max(h, .5):.1f}" rx="4" fill="{c}">'
                     f'<title>{e(nm)} · {e(labels[i])}: {fm(v)}</title></rect>')
            if n <= 12 and v:
                g.append(f'<text x="{x + bw / 2:.1f}" y="{H - mb - h - 5:.1f}" text-anchor="middle" font-size="10" '
                         f'fill="{MUTED}">{e((fmt or short)(v))}</text>')
        g.append(f'<text x="{cx:.1f}" y="{H - mb + 18:.1f}" text-anchor="middle" font-size="11" fill="{MUTED}">{e(labels[i])}</text>')
    return (f'<div class="chart"><svg viewBox="0 0 {W} {H}" font-family="{FONT}">{"".join(g)}</svg></div>'
            + legend([(na, "var(--accent)"), (nb, "#A0AFB8")]))


def cumulative(series, cut=None, W=760, H=360, accent="var(--accent)", xlab="يوم", tip_fmt=None):
    """series: [(label, [قيم يومية أو None])]، أول واحدة هي الحالية (الملوّنة)."""
    if not series:
        return ""
    ml, mr, mt, mb = 46, 118, 14, 30
    allv = [v for _, vs in series for v in vs if v is not None and not pd.isna(v)]
    mx = max(allv) if allv else 1.0
    step = _nice(mx / 4)
    top = np.ceil(mx / step) * step or 1.0
    nd = max(len(vs) for _, vs in series)
    X = lambda i: ml + i / max(nd - 1, 1) * (W - ml - mr)  # noqa: E731
    Y = lambda v: mt + (1 - v / top) * (H - mt - mb)  # noqa: E731
    g = []
    v = 0.0
    while v <= top + 1e-6:
        g.append(f'<line x1="{ml}" x2="{W - mr}" y1="{Y(v):.1f}" y2="{Y(v):.1f}" stroke="{LINE}"/>')
        g.append(f'<text x="{ml - 8}" y="{Y(v) + 4:.1f}" text-anchor="end" font-size="11" fill="{MUTED}">{short(v)}</text>')
        v += step
    step_t = 5 if nd <= 35 else (10 if nd <= 70 else 15)
    for d in range(1, nd + 1):
        if d == 1 or d % step_t == 0 or d == nd or d == cut:
            g.append(f'<text x="{X(d - 1):.1f}" y="{H - 10}" text-anchor="middle" font-size="11" '
                     f'fill="{INK if d == cut else MUTED}" font-weight="{700 if d == cut else 400}">{d}</text>')
    if cut:
        g.append(f'<line x1="{X(cut - 1):.1f}" x2="{X(cut - 1):.1f}" y1="{mt}" y2="{H - mb}" stroke="{MUTED}" '
                 f'stroke-dasharray="3 4"/>')
    cols = [accent] + GREYS
    ends = []
    for k in range(len(series) - 1, -1, -1):
        lab, vs = series[k]
        pts = [(X(i), Y(v)) for i, v in enumerate(vs) if v is not None and not pd.isna(v)]
        if not pts:
            continue
        cur = k == 0
        g.append(f'<polyline points="{" ".join(f"{x:.1f},{y:.1f}" for x, y in pts)}" fill="none" stroke="{cols[k]}" '
                 f'stroke-width="{3.2 if cur else 1.8}" stroke-linejoin="round" stroke-linecap="round"/>')
        last = [v for v in vs if v is not None and not pd.isna(v)][-1]
        g.append(f'<circle cx="{pts[-1][0]:.1f}" cy="{pts[-1][1]:.1f}" r="{4.5 if cur else 2.6}" fill="{cols[k]}"/>')
        ends.append({"k": k, "y": pts[-1][1], "x": pts[-1][0], "lab": lab, "v": last})
    # تسميات آخر كل خط من غير تداخل (على اليمين)
    lab_ends = sorted(ends, key=lambda d: d["y"])
    for i in range(1, len(lab_ends)):
        if lab_ends[i]["y"] - lab_ends[i - 1]["y"] < 14:
            lab_ends[i]["y"] = lab_ends[i - 1]["y"] + 14
    for d in lab_ends:
        cur = d["k"] == 0
        g.append(f'<text x="{W - mr + 10}" y="{d["y"] + 4:.1f}" font-size="{12.5 if cur else 11}" '
                 f'font-weight="{700 if cur else 500}" fill="{cols[0] if cur else MUTED}">'
                 f'{e(d["lab"])} ⁦{short(d["v"])}⁩</text>')
    # مناطق hover لكل يوم (tooltip بالقيم)
    for i in range(nd):
        tip = [f"لحد {xlab} {i + 1}"] + [f"{lab}: {(tip_fmt or fm)(vs[i])}" for lab, vs in series
                                         if i < len(vs) and vs[i] is not None and not pd.isna(vs[i])]
        if len(tip) > 1:
            w = (W - ml - mr) / max(nd - 1, 1)
            g.append(f'<rect x="{X(i) - w / 2:.1f}" y="{mt}" width="{w:.1f}" height="{H - mt - mb}" fill="transparent">'
                     f'<title>{e(chr(10).join(tip))}</title></rect>')
    return f'<div class="chart"><svg viewBox="0 0 {W} {H}" font-family="{FONT}">{"".join(g)}</svg></div>'


def heat(df: pd.DataFrame, fmt=lambda v: f"{v:.0f}%", first_col="الشهر"):
    """جدول حراري: كل خلية لونها على قد قيمتها (نسبة من صفها)."""
    if df.empty:
        return ""
    mx = float(np.nanmax(df.values)) or 1.0
    th = f"<th>{e(first_col)}</th>" + "".join(f'<th style="text-align:center">{num(c)}</th>' for c in df.columns)
    rows = []
    for idx, r in df.iterrows():
        tds = []
        for v in r.values:
            if pd.isna(v):
                tds.append('<td class="h">—</td>')
                continue
            a = max(4, min(85, v / mx * 85))
            col = "#fff" if a > 55 else INK
            tds.append(f'<td class="h" style="background:color-mix(in srgb,var(--accent) {a:.0f}%,white);color:{col}">'
                       f'{num(fmt(v))}</td>')
        rows.append(f"<tr><td>{e(idx)}</td>{''.join(tds)}</tr>")
    return f'<div class="tbl heat"><table><thead><tr>{th}</tr></thead><tbody>{"".join(rows)}</tbody></table></div>'


def waterfall(steps, W=760, H=300):
    """steps: [(label, value, 'total'|'delta')] بالترتيب."""
    if not steps:
        return ""
    ml, mr, mt, mb = 10, 10, 30, 40
    run, bars_ = 0.0, []
    for lab, v, k in steps:
        if k == "total":
            bars_.append((lab, 0.0, v, k, v))
            run = v
        else:
            bars_.append((lab, run, run + v, k, v))
            run += v
    hi = max(max(b[1], b[2]) for b in bars_) * 1.1
    lo = min(0.0, min(min(b[1], b[2]) for b in bars_))
    Y = lambda v: mt + (hi - v) / (hi - lo) * (H - mt - mb)  # noqa: E731
    n = len(bars_)
    bw = (W - ml - mr) / n
    g = [f'<line x1="{ml}" x2="{W - mr}" y1="{Y(0):.1f}" y2="{Y(0):.1f}" stroke="{LINE}"/>']
    for i, (lab, a, b, k, v) in enumerate(bars_):
        x = ml + i * bw + bw * 0.2
        w = bw * 0.6
        top, bot = Y(max(a, b)), Y(min(a, b))
        c = "#7A8C97" if k == "total" else (UP if v >= 0 else DOWN)
        g.append(f'<rect x="{x:.1f}" y="{top:.1f}" width="{w:.1f}" height="{max(bot - top, 1):.1f}" rx="4" fill="{c}">'
                 f'<title>{e(lab)}: {fm(v)}</title></rect>')
        txt = fm(v) if k == "total" else (("+" if v >= 0 else "") + fm(v))
        g.append(f'<text x="{x + w / 2:.1f}" y="{top - 7:.1f}" text-anchor="middle" font-size="12" font-weight="700" '
                 f'fill="{c}">{e(txt)}</text>')
        g.append(f'<text x="{x + w / 2:.1f}" y="{H - mb + 18:.1f}" text-anchor="middle" font-size="12" fill="{INK}">{e(lab)}</text>')
        if i < n - 1:
            g.append(f'<line x1="{x + w:.1f}" x2="{x + bw:.1f}" y1="{Y(b):.1f}" y2="{Y(b):.1f}" stroke="{MUTED}" '
                     f'stroke-dasharray="3 3"/>')
    return f'<div class="chart"><svg viewBox="0 0 {W} {H}" font-family="{FONT}">{"".join(g)}</svg></div>'


def alert_groups(groups):
    """groups: [(title, tone, [html items])]"""
    out = []
    for title, tone, items in groups:
        c = TONES[tone][0]
        body = "".join(f'<div class="it">{it}</div>' for it in items) or '<div class="it" style="color:var(--muted)">مفيش حاجة هنا 👌</div>'
        out.append(f'<div class="agrp" style="border-top-color:{c}"><h4 style="color:{c}">{e(title)} '
                   f'<span class="pill p-{tone}">{len(items)}</span></h4>{body}</div>')
    return '<div class="alist">' + "".join(out) + "</div>"


def fc_chart(hist_labels, hist, fc_labels, mid, lo, hi, W=1100, H=340):
    """تاريخ (خط) + توقّع (خط متقطع) + مدى (منطقة)."""
    n1, n2 = len(hist), len(mid)
    n = n1 + n2
    allv = [v for v in list(hist) + list(hi) if v is not None and not pd.isna(v)]
    mx = max(allv) if allv else 1.0
    step = _nice(mx / 4)
    top = np.ceil(mx / step) * step or 1.0
    ml, mr, mt, mb = 56, 20, 20, 34
    X = lambda i: ml + i / max(n - 1, 1) * (W - ml - mr)  # noqa: E731
    Y = lambda v: mt + (1 - v / top) * (H - mt - mb)  # noqa: E731
    g = []
    v = 0.0
    while v <= top + 1e-6:
        g.append(f'<line x1="{ml}" x2="{W - mr}" y1="{Y(v):.1f}" y2="{Y(v):.1f}" stroke="{LINE}"/>')
        g.append(f'<text x="{ml - 8}" y="{Y(v) + 4:.1f}" text-anchor="end" font-size="11" fill="{MUTED}">{short(v)}</text>')
        v += step
    x0 = X(n1 - 1)
    g.append(f'<rect x="{x0:.1f}" y="{mt}" width="{W - mr - x0:.1f}" height="{H - mt - mb}" fill="var(--accent-soft)"/>')
    g.append(f'<text x="{x0 + 8:.1f}" y="{mt + 14}" font-size="11.5" font-weight="700" fill="var(--accent)">التوقّع</text>')
    band = [(X(n1 - 1), Y(hist[-1]))] + [(X(n1 + i), Y(hi[i])) for i in range(n2)] + \
           [(X(n1 + i), Y(lo[i])) for i in range(n2 - 1, -1, -1)] + [(X(n1 - 1), Y(hist[-1]))]
    g.append(f'<polygon points="{" ".join(f"{x:.1f},{y:.1f}" for x, y in band)}" fill="var(--accent)" opacity=".16"/>')
    hp = " ".join(f"{X(i):.1f},{Y(v):.1f}" for i, v in enumerate(hist))
    g.append(f'<polyline points="{hp}" fill="none" stroke="#5C717C" stroke-width="2.2" stroke-linejoin="round"/>')
    fp = f"{X(n1 - 1):.1f},{Y(hist[-1]):.1f} " + " ".join(f"{X(n1 + i):.1f},{Y(v):.1f}" for i, v in enumerate(mid))
    g.append(f'<polyline points="{fp}" fill="none" stroke="var(--accent)" stroke-width="3" stroke-dasharray="7 5"/>')
    labs = list(hist_labels) + list(fc_labels)
    every = max(1, n // 14)
    for i, lab in enumerate(labs):
        if i % every == 0 or i >= n1:
            g.append(f'<text x="{X(i):.1f}" y="{H - 10}" text-anchor="middle" font-size="10.5" '
                     f'fill="{"var(--accent)" if i >= n1 else MUTED}" font-weight="{700 if i >= n1 else 400}">{e(lab)}</text>')
    for i, v in enumerate(hist):
        g.append(f'<circle cx="{X(i):.1f}" cy="{Y(v):.1f}" r="2.6" fill="#5C717C"><title>{e(labs[i])}: {fm(v)}</title></circle>')
    for i, v in enumerate(mid):
        g.append(f'<circle cx="{X(n1 + i):.1f}" cy="{Y(v):.1f}" r="5" fill="var(--accent)">'
                 f'<title>{e(fc_labels[i])}: {fm(v)} (بين {fm(lo[i])} و{fm(hi[i])})</title></circle>')
        g.append(f'<text x="{X(n1 + i):.1f}" y="{Y(hi[i]) - 8:.1f}" text-anchor="middle" font-size="12" font-weight="700" '
                 f'fill="var(--accent)">{short(v)}</text>')
    return f'<div class="chart"><svg viewBox="0 0 {W} {H}" font-family="{FONT}">{"".join(g)}</svg></div>'


def capture_chart(cap, W=620, H=320):
    """منحنى الالتقاط: النموذج مقابل العشوائي."""
    ml, mr, mt, mb = 44, 16, 16, 40
    X = lambda v: ml + v / 100 * (W - ml - mr)  # noqa: E731
    Y = lambda v: mt + (1 - v / 100) * (H - mt - mb)  # noqa: E731
    g = []
    for v in range(0, 101, 20):
        g.append(f'<line x1="{ml}" x2="{W - mr}" y1="{Y(v):.1f}" y2="{Y(v):.1f}" stroke="{LINE}"/>')
        g.append(f'<text x="{ml - 6}" y="{Y(v) + 4:.1f}" text-anchor="end" font-size="11" fill="{MUTED}">{v}%</text>')
        g.append(f'<text x="{X(v):.1f}" y="{H - 22}" text-anchor="middle" font-size="11" fill="{MUTED}">{v}%</text>')
    g.append(f'<text x="{(ml + W - mr) / 2:.1f}" y="{H - 4}" text-anchor="middle" font-size="11.5" fill="{INK}">'
             f'نسبة المطالبات اللي اشتغلنا عليها (مرتبة بالنموذج)</text>')
    g.append(f'<line x1="{X(0)}" y1="{Y(0)}" x2="{X(100)}" y2="{Y(100)}" stroke="#A0AFB8" stroke-dasharray="5 5"/>')
    sub = cap.iloc[::max(1, len(cap) // 200)]
    for col, c, wdt in (("amount", "#A8691A", 2), ("payers", "var(--accent)", 3)):
        pts = " ".join(f"{X(a):.1f},{Y(b):.1f}" for a, b in zip(sub["claims"], sub[col]))
        g.append(f'<polyline points="{X(0)},{Y(0)} {pts}" fill="none" stroke="{c}" stroke-width="{wdt}"/>')
    for p in (10, 20, 30):
        r = cap[cap["claims"] >= p].iloc[0]
        g.append(f'<circle cx="{X(p):.1f}" cy="{Y(r["payers"]):.1f}" r="4.5" fill="var(--accent)"/>')
        g.append(f'<text x="{X(p) + 6:.1f}" y="{Y(r["payers"]) - 7:.1f}" font-size="11.5" font-weight="700" '
                 f'fill="var(--accent)">{r["payers"]:.0f}%</text>')
    return (f'<div class="chart"><svg viewBox="0 0 {W} {H}" font-family="{FONT}">{"".join(g)}</svg></div>'
            + legend([("الدافعين", "var(--accent)"), ("المبالغ المسددة", "#A8691A"), ("عشوائي", "#A0AFB8")]))


def hbars(items, fmt=lambda v: f"{v:.2f}", max_v=None):
    """items: [(label, value, tone, sub_html)] أعمدة أفقية بالـ HTML (RTL)."""
    mv = max_v or max([v for _, v, _, _ in items] + [1e-9])
    rows = []
    for lab, v, tone, sub in items:
        w = max(1.5, v / mv * 100)
        c = TONES[tone][0] if tone in TONES else "var(--accent)"
        rows.append(f'<div style="display:grid;grid-template-columns:minmax(120px,30%) 1fr 90px;gap:10px;align-items:center;'
                    f'padding:6px 0;border-bottom:1px dashed var(--line)"><div style="font-size:13.5px;font-weight:600">{e(lab)}'
                    f'</div><div style="background:#F1F4F6;border-radius:6px;height:14px"><div style="width:{w:.1f}%;height:14px;'
                    f'border-radius:6px;background:{c}"></div></div><div style="font-size:12.5px;text-align:left">'
                    f'{num(fmt(v))} {sub or ""}</div></div>')
    return "".join(rows)


def lift_table(t):
    """جدول فئات حقل: النسبة، معدل السداد بعمود، والـ Lift."""
    mx = max(t["rate"].max(), 1e-9)
    rows = []
    for idx, r in t.iterrows():
        lf = r["lift"]
        tone = "good" if lf >= 1.2 else ("bad" if lf <= 0.8 else "flat")
        c = TONES[tone][0]
        bar = (f'<div style="background:#F1F4F6;border-radius:5px;height:12px;width:160px;display:inline-block;vertical-align:middle">'
               f'<div style="width:{r["rate"] / mx * 100:.0f}%;height:12px;border-radius:5px;background:{c}"></div></div>')
        rows.append([f"<b>{num(idx)}</b>", num(f"{r['n']:,.0f}"), num(f"{r['share']:.1f}%"),
                     bar + " " + num(f"{r['rate']:.1f}%"), pill(f"×{lf:.2f}", tone), num(fm(r["paid"])),
                     num(f"{r['recovery']:.2f}%" if pd.notna(r["recovery"]) else "—")])
    return table([("الفئة", False), ("مطالبات", True), ("النسبة", True), ("نسبة اللي دفعوا", False),
                  ("مقارنة بالمتوسط", False), ("المسدد", True), ("المسدد ÷ المديونية", True)], rows)


def batch_cards(rows, hl_bid=None):
    """rows: list of dicts من assign.at_day"""
    out = []
    for r in rows:
        on = " on" if r["bid"] == hl_bid else ""
        cmp_ = r.get("مقارنة بالأعلى %")
        pv = r.get("من المديونية %")
        pct_txt = f"{pv:.2f}%" if pv is not None and not pd.isna(pv) else "—"
        out.append(
            f'<div class="bc{on}"><div class="h"><b>{e(r["الإسناد"])}</b><span>من {r["البداية"].strftime("%d/%m")}</span></div>'
            f'<div class="big">{num(fm(r["المحصّل"]))} <span style="font-size:12px;color:var(--muted)">ريال</span></div>'
            f'<div class="r"><span>لحد يوم</span><span>{num(int(r["لحد يوم"]))}{"" if r["كامل"] else " (لسه)"}</span></div>'
            f'<div class="r"><span>مطالبات / مديونية</span><span>{num(fm(r["مطالبات"]))} / {num(short(r["مديونية"]))}</span></div>'
            f'<div class="r"><span>عمليات السداد</span><span>{num(fm(r["عمليات السداد"]))}</span></div>'
            f'<div class="r"><span>متوسط السداد</span><span>{num(fm(r["متوسط السداد"]))}</span></div>'
            f'<div class="r"><span>متوسط يومي</span><span>{num(fm(r["متوسط يومي"]))}</span></div>'
            f'<div class="r"><span>من المديونية</span><span>{num(pct_txt)}</span></div>'
            f'<div class="r"><span>مقارنة بالأعلى</span><span>{num(f"{cmp_:.0f}%" if cmp_ is not None and not pd.isna(cmp_) else "—")}</span></div></div>')
    return '<div class="bcards">' + "".join(out) + "</div>"


def hero(title, lines):
    return f'<div class="hero"><h2>{e(title)}</h2>' + "".join(f"<p>{x}</p>" for x in lines) + "</div>"
