"""
توقّع التحصيل للشهور الجاية: 3 نماذج (متوسط متحرك، Holt باتجاه مُخمّد، موسمي سنوي)
بتتجمع بأوزان على حسب دقة كل واحد في اختبار رجوعي على الماضي (Backtest)، والمدى من أخطاء الاختبار نفسه.
"""
from __future__ import annotations

__version__ = "2026.12.03-3"

import numpy as np
import pandas as pd

from ui import fm


def _mean3(y, h):
    return np.repeat(np.mean(y[-3:]), h)


def _holt(y, h, phi=0.9):
    best = None
    for a in (0.2, 0.4, 0.6, 0.8):
        for b in (0.0, 0.1, 0.2):
            l, t, sse = y[0], (y[1] - y[0]) if len(y) > 1 else 0.0, 0.0
            for v in y[1:]:
                f = l + phi * t
                sse += (v - f) ** 2
                ln = a * v + (1 - a) * (l + phi * t)
                t = b * (ln - l) + (1 - b) * phi * t
                l = ln
            if best is None or sse < best[0]:
                best = (sse, l, t)
    _, l, t = best
    return np.array([max(0.0, l + sum(phi ** i for i in range(1, k + 1)) * t) for k in range(1, h + 1)])


def _seasonal(y, h):
    if len(y) < 15:
        return None
    last3, prev3 = np.sum(y[-3:]), np.sum(y[-15:-12])
    g = np.clip(last3 / prev3, 0.5, 2.0) if prev3 > 0 else 1.0
    return np.array([y[len(y) - 12 + k] * g for k in range(h)])


MODELS = {"متوسط آخر 3 شهور": _mean3, "اتجاه (Holt)": _holt, "موسمي سنوي": _seasonal}


def _backtest(y, h, origins=6):
    """أخطاء نسبية لكل نموذج ولكل أفق، من نقاط بداية مختلفة في الماضي."""
    err = {k: [[] for _ in range(h)] for k in MODELS}
    for o in range(origins, 0, -1):
        cut = len(y) - o
        if cut < 6:
            continue
        tr = y[:cut]
        for name, f in MODELS.items():
            p = f(tr, h)
            if p is None:
                continue
            for k in range(h):
                if cut + k < len(y) and y[cut + k] > 0:
                    err[name][k].append((p[k] - y[cut + k]) / y[cut + k])
    return err


def forecast(series: pd.Series, h: int = 3) -> dict | None:
    s = series.dropna()
    s = s[s.index >= s[s > 0].index.min()] if (s > 0).any() else s
    if len(s) < 8:
        return None
    y = s.values.astype(float)
    err = _backtest(y, h)
    mape = {k: np.mean([abs(e) for e in err[k][0]]) if err[k][0] else np.nan for k in MODELS}
    preds = {k: f(y, h) for k, f in MODELS.items()}
    preds = {k: v for k, v in preds.items() if v is not None and not np.isnan(mape[k])}
    if not preds:
        return None
    wts = {k: 1 / max(mape[k], 0.03) for k in preds}
    tot = sum(wts.values())
    wts = {k: v / tot for k, v in wts.items()}
    mid = sum(wts[k] * preds[k] for k in preds)
    # أخطاء التجميعة نفسها في الاختبار الرجوعي → المدى (80%)
    lo, hi, acc = [], [], []
    for k in range(h):
        es = []
        n_or = min(len(err[m][k]) for m in preds)
        for i in range(n_or):
            es.append(sum(wts[m] * err[m][k][-n_or + i] for m in preds))
        es = np.array(es) if es else np.array([0.15])
        q_lo, q_hi = (np.quantile(es, 0.1), np.quantile(es, 0.9)) if len(es) >= 3 else (-0.2, 0.2)
        lo.append(mid[k] / (1 + q_hi) if 1 + q_hi > 0 else mid[k] * 0.7)
        hi.append(mid[k] / (1 + q_lo) if 1 + q_lo > 0.05 else mid[k] * 1.5)
        acc.append(np.mean(np.abs(es)))
    months = pd.date_range(s.index[-1] + pd.DateOffset(months=1), periods=h, freq="MS")
    fc = pd.DataFrame({"mid": mid, "lo": np.minimum(lo, mid), "hi": np.maximum(hi, mid)}, index=months)
    return {"hist": s, "fc": fc, "weights": wts, "mape": mape, "acc": acc, "preds": preds}


def sentences(r: dict, label_of) -> list[str]:
    s, fc = r["hist"], r["fc"]
    last3 = s.iloc[-3:].mean()
    S = []
    m0 = fc.index[0]
    ch = fc["mid"].iloc[0] / last3 - 1 if last3 else 0
    S.append(f"المتوقّع لـ <b>{label_of(m0)}</b>: {fm(fc['mid'].iloc[0])} (غالباً بين {fm(fc['lo'].iloc[0])} و"
             f"{fm(fc['hi'].iloc[0])})، {'أعلى' if ch >= 0 else 'أقل'} من متوسط آخر 3 شهور بـ {abs(ch) * 100:.0f}%.")
    if len(fc) > 1:
        tot = fc["mid"].sum()
        S.append(f"إجمالي الـ {len(fc)} شهور الجاية المتوقّع: {fm(tot)} (من {label_of(fc.index[0])} لـ {label_of(fc.index[-1])}).")
    top = max(r["weights"], key=r["weights"].get)
    S.append(f"أكتر نموذج ماشي مع البيانات دي: <b>{top}</b> (وزنه {r['weights'][top] * 100:.0f}%). "
             f"متوسط خطأ التوقّع للشهر الجاي في الاختبار على الماضي: ±{r['acc'][0] * 100:.0f}%.")
    return S
