"""BofA (MLB) davranış sınaması (06.11.2026). Ön kayıt: C:/dev/_notlar/akd30/tasarim2026/BOFA_KAYIT.md

A: BofA akışının kendisi (gün içi pilot + günler arası seri), B: fiyat etkisi, C: canlı ekran için durum.
Okuma yalnızdır; canlı dosyalara yazmaz. Mühürlü akd-backtest dosyalarına dokunmaz (akd_tum.csv yalnız okunur).

Kullanım:
  <takas venv python> C:/dev/akd30/araclar/bofa_davranis.py [--anlik DIR] [--xu030 CSV] [--cikti JSON] [--gunler 2026-11-02,...]
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import akd30_kanit as K  # noqa: E402

HISSE13 = ["ASELS", "ASTOR", "BIMAS", "EREGL", "KCHOL", "SAHOL", "SASA", "TCELL", "THYAO", "TOASO", "TRALT", "TUPRS", "YKBNK"]
BIST30 = ["AEFES", "AKBNK", "ASELS", "ASTOR", "BIMAS", "EKGYO", "ENKAI", "EREGL", "FROTO", "GARAN", "GUBRF", "ISCTR", "KCHOL",
          "KRDMD", "MGROS", "PETKM", "PGSUS", "SAHOL", "SASA", "SISE", "TAVHL", "TCELL", "THYAO", "TOASO", "TRALT", "TRMET",
          "TTKOM", "TUPRS", "VAKBN", "YKBNK"]
OLU = 0.01            # yön ölü bölgesi: |pay| < %1 nötr (ön kayıt)
UFUK = [1, 3, 5]
ASIRI = 0.25


# ---------------- istatistik yardımcıları (scipy yok) ----------------
def p_norm(z: float) -> float:
    return float(math.erfc(abs(z) / math.sqrt(2))) if np.isfinite(z) else float("nan")


def nw_t(s: pd.Series, lag: int) -> tuple[float, float]:
    """Tarih sıralı seri ortalaması için Newey-West t; (t, p)."""
    x = s.dropna().values.astype(float)
    n = len(x)
    if n < 5:
        return float("nan"), float("nan")
    e = x - x.mean()
    v = (e @ e) / n
    for L in range(1, lag + 1):
        if L >= n:
            break
        v += 2 * (1 - L / (lag + 1)) * (e[L:] @ e[:-L]) / n
    t = x.mean() / math.sqrt(max(v, 1e-18) / n)
    return float(t), p_norm(t)


def iki_oran(k1, n1, k2, n2) -> tuple[float, float]:
    if min(n1, n2) == 0:
        return float("nan"), float("nan")
    p1, p2 = k1 / n1, k2 / n2
    p = (k1 + k2) / (n1 + n2)
    se = math.sqrt(max(p * (1 - p) * (1 / n1 + 1 / n2), 1e-18))
    z = (p1 - p2) / se
    return float(z), p_norm(z)


def spearman(a, b) -> tuple[float, int]:
    d = pd.DataFrame({"a": a, "b": b}).dropna()
    if len(d) < 5:
        return float("nan"), len(d)
    return float(d.a.rank().corr(d.b.rank())), len(d)


def holm(ps: dict) -> dict:
    k = [(p, key) for key, p in ps.items() if np.isfinite(p)]
    k.sort()
    m, out, onceki = len(k), {}, 0.0
    for i, (p, key) in enumerate(k):
        q = min(1.0, max(onceki, (m - i) * p))
        out[key] = q
        onceki = q
    return out


def r3(x, n=3):
    return None if x is None or not np.isfinite(x) else round(float(x), n)


# ---------------- günlük veri ----------------
def gunluk_panel(a: pd.DataFrame, hisseler: list[str]) -> pd.DataFrame:
    a = a[a.hisse.isin(hisseler)]
    hv = a.groupby(["tarih", "hisse"]).hv.first()
    m = a[a.kurum == "MLB"].set_index(["tarih", "hisse"])
    d = pd.DataFrame({"hv": hv})
    d["net"] = m.net_tl.reindex(d.index)
    d["islem"] = m.islem_tl.reindex(d.index)
    d = d.dropna(subset=["net"])
    d["pay"] = d.net / d.hv
    d["ipay"] = d.islem / (2 * d.hv)
    d["yon"] = np.where(d.pay >= OLU, 1, np.where(d.pay <= -OLU, -1, 0))
    return d.reset_index().sort_values(["hisse", "tarih"])


def seri_ekle(d: pd.DataFrame) -> pd.DataFrame:
    """Her hisse için seri sayacı k (aynı yön art arda), seri yönü, bir önceki seri bilgisi."""
    out = []
    for h, g in d.groupby("hisse", sort=False):
        g = g.copy()
        k, prev, ks = 0, 0, []
        for y in g.yon.values:
            k = k + 1 if (y != 0 and y == prev) else (1 if y != 0 else 0)
            prev = y
            ks.append(k)
        g["k"] = ks
        g["k_onceki"] = g.k.shift(1).fillna(0).astype(int)
        g["yon_onceki"] = g.yon.shift(1).fillna(0).astype(int)
        g["yon_sonraki"] = g.yon.shift(-1)
        g["pay_onceki"] = g.pay.shift(1)
        g["ipay_onceki"] = g.ipay.shift(1)
        out.append(g)
    return pd.concat(out)


def fiyat_hazirla(hisseler, xu_yol: Path):
    e = pd.read_csv(K.KOK / "data/store/evren_ohlcv.csv", usecols=["tarih", "hisse", "acilis", "kapanis"])
    e = e[e.hisse.isin(set(hisseler))]
    C = e.pivot_table(index="tarih", columns="hisse", values="kapanis", aggfunc="last")
    O = e.pivot_table(index="tarih", columns="hisse", values="acilis", aggfunc="last")
    C.index = pd.to_datetime(C.index)
    O.index = pd.to_datetime(O.index)
    C, O = C.sort_index(), O.sort_index().reindex(C.index)
    x = pd.read_csv(xu_yol, index_col=0, parse_dates=True)
    x = x[x.index < pd.Timestamp.today().normalize()]
    XC = x.Close.reindex(C.index).ffill()
    XO = x.Open.reindex(C.index)
    gunluk = C.pct_change(fill_method=None)
    asiri = (gunluk.abs() > ASIRI)
    return C, O, XC, XO, asiri


def ileri(C, O, XC, XO, asiri, h, giris="kapanis"):
    """t için: giriş t kapanışı (ya da t+1 açılışı), çıkış t+h kapanışı. Hisse ve XU030 aynı ufuk."""
    if giris == "kapanis":
        r = C.shift(-h) / C - 1
        xr = XC.shift(-h) / XC - 1
    else:
        r = C.shift(-h) / O.shift(-1) - 1
        xr = XC.shift(-h) / XO.shift(-1) - 1
    kotu = sum(asiri.shift(-j).fillna(False).astype(bool) for j in range(1, h + 1)) > 0
    r = r.mask(kotu)
    return r, xr


def getiri_ekle(d, C, O, XC, XO, asiri):
    d = d.copy()
    for h in UFUK:
        for giris, ek in [("kapanis", ""), ("acilis", "_a")]:
            if giris == "acilis" and h not in UFUK:
                continue
            r, xr = ileri(C, O, XC, XO, asiri, h, giris)
            rs = r.stack().rename("r")
            idx = pd.MultiIndex.from_arrays([d.tarih, d.hisse])
            d[f"r{h}{ek}"] = rs.reindex(idx).values
            d[f"x{h}{ek}"] = xr.reindex(d.tarih).values
    d["r0"] = (C.pct_change(fill_method=None)).stack().reindex(pd.MultiIndex.from_arrays([d.tarih, d.hisse])).values
    return d


def yari_ekle(d):
    ort = d.tarih.sort_values().iloc[len(d) // 2]
    d = d.copy()
    d["yari"] = np.where(d.tarih < ort, 1, 2)
    return d, str(ort.date())


# ---------------- A ----------------
def a3_sureklilik(d: pd.DataFrame, etiket: str) -> dict:
    p = d.dropna(subset=["yon_sonraki"])
    out = {"etiket": etiket, "n_gecis": int(len(p))}
    ps = {}
    for y, ad in [(1, "alici"), (-1, "satici")]:
        sat = {}
        for yar in [0, 1, 2]:
            q = p if yar == 0 else p[p.yari == yar]
            a_ = q[q.yon == y]
            b_ = q[q.yon != y]
            k1, n1 = int((a_.yon_sonraki == y).sum()), len(a_)
            k2, n2 = int((b_.yon_sonraki == y).sum()), len(b_)
            z, pv = iki_oran(k1, n1, k2, n2)
            sat["tum" if yar == 0 else f"yari{yar}"] = {"n": n1, "devam_%": r3(100 * k1 / max(n1, 1), 1),
                                                       "kosulsuz_%": r3(100 * (q.yon_sonraki == y).mean(), 1),
                                                       "digergun_%": r3(100 * k2 / max(n2, 1), 1), "z": r3(z, 2), "p": r3(pv, 5)}
        out[ad] = sat
        ps[f"A3_{etiket}_{ad}"] = sat["tum"]["p"]
    nxt = d.groupby("hisse").pay.shift(-1)
    out["spearman_pay_t_t1"] = r3(spearman(d.pay, nxt)[0])
    out["spearman_yarilar"] = [r3(spearman(d.pay[d.yari == y], nxt[d.yari == y])[0]) for y in (1, 2)]
    hb = {}
    for h, g in d.groupby("hisse"):
        g2 = g.dropna(subset=["yon_sonraki"])
        a_ = g2[g2.yon == 1]
        s_ = g2[g2.yon == -1]
        hb[h] = {"n": int(len(g2)), "alici_devam_%": r3(100 * (a_.yon_sonraki == 1).mean(), 1) if len(a_) else None,
                 "satici_devam_%": r3(100 * (s_.yon_sonraki == -1).mean(), 1) if len(s_) else None,
                 "rho": r3(spearman(g.pay, g.pay.shift(-1))[0], 2)}
    out["hisse"] = hb
    return out, ps


def sepet_seri(d: pd.DataFrame, hisseler) -> pd.DataFrame:
    tam = d.groupby("tarih").hisse.nunique()
    q = d[d.tarih.isin(tam[tam == len(hisseler)].index)]
    s = q.groupby("tarih").agg(net=("net", "sum"), hv=("hv", "sum"), islem=("islem", "sum"))
    s["pay"] = s.net / s.hv
    s["ipay"] = s.islem / (2 * s.hv)
    s["yon"] = np.where(s.pay >= OLU, 1, np.where(s.pay <= -OLU, -1, 0))
    s = s.reset_index()
    s["hisse"] = "SEPET"
    return s


def a4_seri(d: pd.DataFrame) -> dict:
    out = {}
    for y, ad in [(1, "alici"), (-1, "satici")]:
        uz = []
        for h, g in d.groupby("hisse"):
            yon = g.yon.values
            i = 0
            while i < len(yon):
                if yon[i] == y:
                    j = i
                    while j + 1 < len(yon) and yon[j + 1] == y:
                        j += 1
                    if j + 1 < len(yon):            # sansürlü (veri sonunda süren) seri dışarıda
                        uz.append((j - i + 1, g.tarih.iloc[i]))
                    i = j + 1
                else:
                    i += 1
        L = pd.Series([u for u, _ in uz])
        T = pd.Series([t for _, t in uz])
        if L.empty:
            out[ad] = {"n_seri": 0}
            continue
        haz = {}
        for k in range(1, 8):
            n_k = int((L >= k).sum())
            haz[str(k)] = {"n": n_k, "devam_%": r3(100 * (L >= k + 1).sum() / max(n_k, 1), 1)}
        ort_t = T.sort_values().iloc[len(T) // 2]
        haz_y = {}
        for yar, m in [(1, T < ort_t), (2, T >= ort_t)]:
            Ly = L[m.values]
            haz_y[f"yari{yar}"] = {str(k): r3(100 * (Ly >= k + 1).sum() / max((Ly >= k).sum(), 1), 1) for k in range(1, 6)}
        out[ad] = {"n_seri": int(len(L)), "medyan": float(L.median()), "ort": r3(L.mean(), 2), "p75": float(L.quantile(.75)),
                   "p90": float(L.quantile(.9)), "en_uzun": int(L.max()),
                   "dagilim": {str(k): int((L == k).sum()) for k in range(1, 8)} | {"8+": int((L >= 8).sum())},
                   "devam": haz, "devam_yarilar": haz_y}
    return out


def a5_bitis(d: pd.DataFrame) -> tuple[dict, dict]:
    q = d[(d.k >= 2) & d.yon_sonraki.notna()].copy()
    q["bitti"] = (q.yon_sonraki != q.yon).astype(int)
    q["m_ivme"] = q.pay.abs() < q.pay_onceki.abs()
    q["m_ipay"] = q.ipay < q.ipay_onceki
    q["m_fiyat_ters"] = np.sign(q.r0) == -q.yon
    out, ps = {"n": int(len(q)), "taban_bitis_%": r3(100 * q.bitti.mean(), 1)}, {}
    for m in ["m_ivme", "m_ipay", "m_fiyat_ters"]:
        row = {}
        for yar in [0, 1, 2]:
            w = q if yar == 0 else q[q.yari == yar]
            a_, b_ = w[w[m]], w[~w[m]]
            z, pv = iki_oran(int(a_.bitti.sum()), len(a_), int(b_.bitti.sum()), len(b_))
            row["tum" if yar == 0 else f"yari{yar}"] = {"n_var": len(a_), "bitis_var_%": r3(100 * a_.bitti.mean(), 1),
                                                       "n_yok": len(b_), "bitis_yok_%": r3(100 * b_.bitti.mean(), 1),
                                                       "fark_puan": r3(100 * (a_.bitti.mean() - b_.bitti.mean()), 1), "p": r3(pv, 5)}
        out[m] = row
        ps[f"A5_{m}"] = row["tum"]["p"]
    # birleşik: ivme azalması + fiyat ters
    w = q[q.m_ivme & q.m_fiyat_ters]
    out["ivme+fiyat_ters"] = {"n": len(w), "bitis_%": r3(100 * w.bitti.mean(), 1)}
    return out, ps


# ---------------- B ----------------
def olay_ozet(ev: pd.DataFrame, d_all: pd.DataFrame, h: int, ek: str = "") -> dict:
    """ev: olay satırları (yon = olay yönü). Ham, kontrol farkı, XU030 arındırma; gün kümeli NW t (lag h-1)."""
    rc, xc = f"r{h}{ek}", f"x{h}{ek}"
    kont = d_all.groupby(["hisse", "yari"])[rc].mean()
    e = ev.dropna(subset=[rc, xc]).copy()
    if e.empty:
        return {"n": 0}
    s = e.yon.values
    e["ham"] = e[rc] * s
    e["kontrol"] = (e[rc] - kont.reindex(pd.MultiIndex.from_arrays([e.hisse, e.yari])).values) * s
    e["xu"] = (e[rc] - e[xc]) * s
    out = {"n": int(len(e)), "n_gun": int(e.tarih.nunique())}
    for c in ["ham", "kontrol", "xu"]:
        out[c + "_%"] = r3(100 * e[c].mean(), 3)
    g = e.groupby("tarih").xu.mean().sort_index()
    t, p = nw_t(g, max(h - 1, 0))
    out["t_xu"], out["p_xu"] = r3(t, 2), r3(p, 5)
    out["isabet_xu_%"] = r3(100 * (e.xu > 0).mean(), 1)
    out["yarilar_xu_%"] = [r3(100 * e.xu[e.yari == y].mean(), 3) for y in (1, 2)]
    out["yarilar_n"] = [int((e.yari == y).sum()) for y in (1, 2)]
    return out


def b1(d: pd.DataFrame) -> tuple[dict, dict]:
    out, ps = {}, {}
    olaylar = {
        "k2": d[d.k == 2],
        "k3": d[d.k == 3],
        "bitis": d[(d.k_onceki >= 3) & (d.yon != d.yon_onceki)].assign(yon=lambda x: x.yon_onceki),
    }
    for ad, ev in olaylar.items():
        for y, yad in [(1, "long"), (-1, "short")]:
            e = ev[ev.yon == y]
            for h in UFUK:
                key = f"B1_{ad}_{yad}_{h}g"
                out[key] = olay_ozet(e, d, h)
                if ad != "bitis" or True:
                    out[key]["t1_acilis_giris"] = {k: v for k, v in olay_ozet(e, d, h, "_a").items()
                                                   if k in ("n", "ham_%", "kontrol_%", "xu_%", "p_xu")}
                ps[key] = out[key].get("p_xu", float("nan"))
    return out, ps


def b3_karsi(a: pd.DataFrame, d: pd.DataFrame) -> tuple[dict, dict]:
    y = yaml.safe_load((K.KOK / "config/kurumlar.yaml").read_text(encoding="utf-8"))
    kur = y.get("kurumlar", y)
    per = {k for k, v in kur.items() if isinstance(v, dict) and v.get("grup") == "perakende_aday"}
    q = d[d.yon != 0][["tarih", "hisse", "yon", "yari"] + [c for c in d.columns if c[:1] in "rx" and c[1:2].isdigit()]]
    aa = a[a.hisse.isin(set(q.hisse)) & (a.kurum != "MLB")][["tarih", "hisse", "kurum", "net_tl"]]
    aa = aa.merge(q[["tarih", "hisse", "yon"]], on=["tarih", "hisse"])
    aa = aa[np.sign(aa.net_tl) == -aa.yon]
    aa["sinif"] = np.where(aa.kurum.isin(["YKR", "GRM"]), "YKRGRM", np.where(aa.kurum.isin(per), "perakende", "diger"))
    sh = aa.assign(m=aa.net_tl.abs()).pivot_table(index=["tarih", "hisse"], columns="sinif", values="m", aggfunc="sum").fillna(0)
    sh = sh.div(sh.sum(axis=1), axis=0)
    q = q.set_index(["tarih", "hisse"]).join(sh).reset_index()
    q["baskin"] = q[["YKRGRM", "perakende", "diger"]].idxmax(axis=1)
    out = {"n": int(len(q)), "baskin_dagilim": q.baskin.value_counts().to_dict(),
           "ort_pay": {c: r3(q[c].mean(), 3) for c in ["YKRGRM", "perakende", "diger"]}}
    ps = {}
    for yy, yad in [(1, "long"), (-1, "short")]:
        for h in UFUK:
            row = {}
            vals = {}
            for b in ["YKRGRM", "perakende", "diger"]:
                e = q[(q.yon == yy) & (q.baskin == b)].dropna(subset=[f"r{h}", f"x{h}"])
                xu = (e[f"r{h}"] - e[f"x{h}"]) * yy
                row[b] = {"n": int(len(e)), "xu_%": r3(100 * xu.mean(), 3),
                          "yarilar_%": [r3(100 * xu[e.yari == z].mean(), 3) for z in (1, 2)]}
                vals[b] = pd.Series(xu.values, index=e.tarih.values).groupby(level=0).mean()
            a_, b_ = vals["YKRGRM"], vals["perakende"]
            if len(a_) > 5 and len(b_) > 5:
                z = (a_.mean() - b_.mean()) / math.sqrt(a_.var() / len(a_) + b_.var() / len(b_))
                row["fark_YKRGRM_eksi_perakende_%"], row["p"] = r3(100 * (a_.mean() - b_.mean()), 3), r3(p_norm(z), 5)
            else:
                row["p"] = None
            key = f"B3_{yad}_{h}g"
            out[key] = row
            ps[key] = row["p"] if row["p"] is not None else float("nan")
    return out, ps


# ---------------- gün içi (pilot) ----------------
def hhmm(s: str) -> int:
    return int(s[:2]) * 60 + int(s[2:4]) if ":" not in s else int(s[:2]) * 60 + int(s[3:5])


def gun_ici_yukle(gun_dir: Path):
    seri, hac = {}, {}
    for f in sorted((gun_dir / "seri").glob("*.json")):
        t = hhmm(f.stem)
        if not (9 * 60 + 55 <= t <= 18 * 60 + 15):
            continue
        try:
            js = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            continue
        if len(js) < 25:
            continue
        seri[t] = {h: next((r[2] for r in rows if r[0] == "MLB"), 0.0) for h, rows in js.items()}
        seri[t]["_diger"] = {h: {r[0]: r[2] for r in rows if r[0] in ("YKR", "IYM", "AKM")} for h, rows in js.items()}
        hf = gun_dir / "seri_hacim" / f.name
        if hf.exists():
            try:
                hac[t] = json.loads(hf.read_text(encoding="utf-8"))
            except Exception:
                pass
    if not seri:
        return None
    diger = {t: v.pop("_diger") for t, v in seri.items()}
    S = pd.DataFrame(seri).T.sort_index()
    V = pd.DataFrame(hac).T.sort_index().reindex(S.index)
    fp = gun_dir / "fiyat_1dk.json"
    F = None
    if fp.exists():
        fj = json.loads(fp.read_text(encoding="utf-8"))["f"]
        F = pd.DataFrame({h: {hhmm(k): v for k, v in s.items()} for h, s in fj.items()}).sort_index()
    return S, V, F, diger


def anda(df: pd.DataFrame, t: int, tol: int = 10):
    """t anına en yakın (≤ t) satır; t'den tol dk'dan eski ise None."""
    if df is None:
        return None
    i = df.index[df.index <= t]
    if len(i) == 0 or t - i[-1] > tol:
        return None
    return df.loc[i[-1]]


def gun_ici(anlik: Path, gunler: list[str]) -> dict:
    A1, A2, A6r, A6k, B2 = [], [], [], [], []
    kapsam = {}
    for gun in gunler:
        r = gun_ici_yukle(anlik / gun)
        if r is None:
            continue
        S, V, F, diger = r
        hs = [h for h in S.columns if h in BIST30]
        kapsam[gun] = {"ilk": f"{S.index[0] // 60:02d}:{S.index[0] % 60:02d}", "son": f"{S.index[-1] // 60:02d}:{S.index[-1] % 60:02d}",
                       "anlik_sayisi": int(len(S))}
        son = S.iloc[-1]
        vson = V.iloc[-1] if V is not None and len(V) else None
        # A1
        if S.index[0] <= 10 * 60:
            for tt, ad in [(10 * 60 + 30, "30dk"), (11 * 60, "60dk")]:
                row = anda(S, tt)
                vr = anda(V, tt)
                if row is None:
                    continue
                for h in hs:
                    if son[h] == 0:
                        continue
                    A1.append({"gun": gun, "pencere": ad, "hisse": h, "erken": row[h], "son": son[h],
                               "erken_pay": row[h] / vr[h] if vr is not None and vr.get(h) else np.nan,
                               "son_pay": son[h] / vson[h] if vson is not None and vson.get(h) else np.nan})
        # A2 saatlik dilimler
        sinir = [10 * 60 + 60 * i for i in range(9)] + [18 * 60 + 14]
        akis = {}
        for i in range(len(sinir) - 1):
            b0, b1_ = anda(S, sinir[i], 6), anda(S, sinir[i + 1], 6)
            if b0 is None or b1_ is None or (i == 0 and S.index[0] > 10 * 60 + 2):
                continue
            akis[i] = b1_[hs] - b0[hs]
        for i in akis:
            if i + 1 in akis:
                for h in hs:
                    A2.append({"gun": gun, "dilim": i, "hisse": h, "a": akis[i][h], "b": akis[i + 1][h]})
        # A6 doğrusallık + kapanış payı (tam gün)
        if S.index[0] <= 10 * 60 + 2:
            sur = S[(S.index >= 10 * 60) & (S.index <= 18 * 60)]
            vsur = V.reindex(sur.index) if V is not None else None
            for h in hs:
                y = sur[h].values.astype(float)
                if len(y) < 30 or vson is None or not vson.get(h):
                    continue
                pay = son[h] / vson[h]
                x = sur.index.values.astype(float)
                r2t = np.corrcoef(x, y)[0, 1] ** 2 if np.std(y) > 0 else np.nan
                xv = vsur[h].values.astype(float) if vsur is not None else None
                r2v = np.corrcoef(xv, y)[0, 1] ** 2 if xv is not None and np.std(y) > 0 and np.isfinite(xv).all() else np.nan
                # kıyas kurumları
                kr = []
                for kk in ("YKR", "IYM", "AKM"):
                    yy = np.array([diger[t][h].get(kk, 0.0) for t in sur.index], float)
                    if np.std(yy) > 0:
                        kr.append(np.corrcoef(x, yy)[0, 1] ** 2)
                A6r.append({"gun": gun, "hisse": h, "pay": pay, "r2_zaman": r2t, "r2_hacim": r2v, "r2_kiyas": np.nanmean(kr) if kr else np.nan})
        b18 = anda(S, 18 * 60, 3)
        v18 = anda(V, 18 * 60, 3)
        if b18 is not None and v18 is not None and vson is not None:
            for h in hs:
                if son[h] == 0 or not vson.get(h):
                    continue
                A6k.append({"gun": gun, "hisse": h, "pay": son[h] / vson[h], "kap_net": son[h] - b18[h], "son": son[h],
                            "kap_hacim_pay": (vson[h] - v18[h]) / vson[h]})
        # B2 30 dk pencereler
        if F is not None:
            sin30 = [10 * 60 + 30 * i for i in range(17)]
            for i in range(len(sin30) - 1):
                b0, b1_ = anda(S, sin30[i], 5), anda(S, sin30[i + 1], 5)
                v0, v1 = anda(V, sin30[i], 5), anda(V, sin30[i + 1], 5)
                if b0 is None or b1_ is None or v0 is None or v1 is None:
                    continue
                p0 = anda(F, sin30[i + 1], 5)
                p30 = anda(F, sin30[i + 1] + 30, 5) if sin30[i + 1] + 30 <= 18 * 60 else anda(F, 18 * 60 + 10, 10)
                p60 = anda(F, sin30[i + 1] + 60, 5) if sin30[i + 1] + 60 <= 18 * 60 else None
                if p0 is None:
                    continue
                for h in hs:
                    dv = v1[h] - v0[h]
                    if not dv or dv <= 0 or h not in F.columns:
                        continue
                    rec = {"gun": gun, "t": sin30[i + 1], "hisse": h, "akis": (b1_[h] - b0[h]) / dv}
                    for ad, pp in [("r30", p30), ("r60", p60)]:
                        if pp is not None and np.isfinite(pp.get(h, np.nan)) and np.isfinite(p0.get(h, np.nan)):
                            rx = pp["XU030"] / p0["XU030"] - 1 if "XU030" in F.columns else 0.0
                            rec[ad] = pp[h] / p0[h] - 1
                            rec[ad + "_xu"] = rec[ad] - rx
                    B2.append(rec)
    out = {"kapsam": kapsam}
    a1 = pd.DataFrame(A1)
    if not a1.empty:
        o = {}
        for ad, g in a1.groupby("pencere"):
            hit = np.sign(g.erken) == np.sign(g.son)
            buyuk = g[g.erken_pay.abs() >= OLU]
            o[ad] = {"n": int(len(g)), "gun": int(g.gun.nunique()), "isabet_%": r3(100 * hit.mean(), 1),
                     "n_erken_pay>=%1": int(len(buyuk)),
                     "isabet_erken_pay>=%1_%": r3(100 * (np.sign(buyuk.erken) == np.sign(buyuk.son)).mean(), 1) if len(buyuk) else None,
                     "son_alici_%": r3(100 * (g.son > 0).mean(), 1),
                     "gun_bazinda_%": {k: r3(100 * v.mean(), 1) for k, v in hit.groupby(g.gun)}}
        out["A1"] = o
    a2 = pd.DataFrame(A2)
    if not a2.empty:
        a2 = a2[(a2.a != 0) & (a2.b != 0)]
        same = np.sign(a2.a) == np.sign(a2.b)
        out["A2"] = {"n": int(len(a2)), "gun": int(a2.gun.nunique()), "ayni_isaret_%": r3(100 * same.mean(), 1),
                     "spearman": r3(spearman(a2.a, a2.b)[0]), "gun_bazinda_%": {k: r3(100 * v.mean(), 1) for k, v in same.groupby(a2.gun)},
                     "dilim_bazinda_%": {str(k): r3(100 * v.mean(), 1) for k, v in same.groupby(a2.dilim)}}
    a6 = pd.DataFrame(A6r)
    if not a6.empty:
        b = a6[a6.pay.abs() >= OLU]
        out["A6_dogrusallik"] = {"n": int(len(a6)), "n_pay>=%1": int(len(b)), "r2_zaman_medyan": r3(b.r2_zaman.median()),
                                 "r2_hacim_medyan": r3(b.r2_hacim.median()), "r2>=0.9_%": r3(100 * (b.r2_zaman >= .9).mean(), 1),
                                 "kiyas_YKR_IYM_AKM_r2_medyan": r3(a6.r2_kiyas.median()),
                                 "kiyas_r2>=0.9_%": r3(100 * (a6.r2_kiyas >= .9).mean(), 1),
                                 "tum_r2_zaman_medyan": r3(a6.r2_zaman.median())}
    k6 = pd.DataFrame(A6k)
    if not k6.empty:
        b = k6[k6.pay.abs() >= OLU]
        oran = (b.kap_net / b.son)
        out["A6_kapanis"] = {"n": int(len(b)), "gun": int(b.gun.nunique()), "kapanis_net_payi_medyan_%": r3(100 * oran.median(), 1),
                             "kapanis_net_payi_ort_%": r3(100 * oran.clip(-2, 2).mean(), 1),
                             "kapanis_hacim_payi_medyan_%": r3(100 * b.kap_hacim_pay.median(), 1),
                             "kapanis_ayni_yon_%": r3(100 * (np.sign(b.kap_net) == np.sign(b.son)).mean(), 1)}
    b2 = pd.DataFrame(B2)
    if not b2.empty:
        o = {"n_pencere": int(len(b2)), "gun": int(b2.gun.nunique())}
        gl = sorted(b2.gun.unique())
        for c in ["r30", "r60", "r30_xu", "r60_xu"]:
            if c in b2:
                o[c] = {"rho": r3(spearman(b2.akis, b2[c])[0]), "n": spearman(b2.akis, b2[c])[1],
                        "ilk2gun": r3(spearman(b2.akis[b2.gun.isin(gl[:2])], b2[c][b2.gun.isin(gl[:2])])[0]),
                        "son2gun": r3(spearman(b2.akis[b2.gun.isin(gl[2:])], b2[c][b2.gun.isin(gl[2:])])[0])}
        q = b2.dropna(subset=["r30_xu"])
        if len(q) > 30:
            lab = pd.qcut(q.akis.rank(method="first"), 5, labels=False)
            o["r30_xu_besli_bp"] = {str(int(k)): r3(1e4 * v, 1) for k, v in q.groupby(lab).r30_xu.mean().items()}
        out["B2"] = o
    return out


# ---------------- C: bugünkü durum ----------------
def durum(d: pd.DataFrame, a4: dict) -> list[dict]:
    son = d.tarih.max()
    q = d[d.tarih == son]
    out = []
    for _, r in q.iterrows():
        if r.k == 0:
            continue
        ad = "alici" if r.yon == 1 else "satici"
        hz = a4.get(ad, {}).get("devam", {}).get(str(min(int(r.k), 7)), {})
        out.append({"tarih": str(son.date()), "hisse": r.hisse, "yon": ad, "gun": int(r.k), "pay_%": r3(100 * r.pay, 2),
                    "devam_%": hz.get("devam_%"), "n": hz.get("n")})
    return sorted(out, key=lambda x: -x["gun"])


def geri_dilim(veri: Path) -> dict:
    """Ön kayıt EK: dokunulmamış geri dilim (2023-12 → 2024-10) doğrulaması. Yalnız okur."""
    rows = []
    for h in HISSE13:
        f = veri / "akd_ham" / f"{h}_akd_ham_geri2.json"
        if not f.exists():
            continue
        js = json.loads(f.read_text(encoding="utf-8"))["hisseler"][h]["akd"]
        for g, rr in js.items():
            for r in rr:
                rows.append((g, h, r[0], r[1], r[2], r[3], r[4]))
    a = pd.DataFrame(rows, columns=["tarih", "hisse", "kurum", "net_lot", "maliyet", "islem_lot", "islem_tl"])
    a = K.akd_hazirla(a)
    fy = pd.concat([pd.read_csv(veri / "geri_fiyat" / f"{h}.csv") for h in HISSE13 + ["XU100"]
                    if (veri / "geri_fiyat" / f"{h}.csv").exists()])
    fy["tarih"] = pd.to_datetime(fy.tarih)
    C = fy.pivot_table(index="tarih", columns="hisse", values="kapanis_ham", aggfunc="last").sort_index()
    O = fy.pivot_table(index="tarih", columns="hisse", values="acilis", aggfunc="last").reindex(C.index)
    XC, XO = C.pop("XU100"), O.pop("XU100")
    asiri = C.pct_change(fill_method=None).abs() > ASIRI
    ol = pd.read_csv(veri / "geri_fiyat" / "OLAYLAR.csv")
    ol = ol[ol.tur == "temettu"]
    for _, r in ol.iterrows():                      # temettü hak kullanım günü: ham fiyatta düşüş → pencere dışlanır
        t = pd.Timestamp(r.tarih)
        if r.hisse in asiri.columns and t in asiri.index:
            asiri.loc[t, r.hisse] = True
    d = gunluk_panel(a, HISSE13)
    d = getiri_ekle(d, C, O, XC, XO, asiri)
    d, kesim = yari_ekle(d)
    d = seri_ekle(d)
    out = {"n_hisse_gun": int(len(d)), "ilk": str(d.tarih.min().date()), "son": str(d.tarih.max().date()), "yari_kesim": kesim,
           "endeks": "XU100", "yon_dagilim_%": {str(k): r3(100 * v, 1) for k, v in d.yon.value_counts(normalize=True).items()}}
    a3, _ = a3_sureklilik(d, "geri13")
    a3.pop("hisse", None)
    out["A3"] = a3
    out["A4"] = a4_seri(d)
    out["A5"], _ = a5_bitis(d)
    b, _ = b1(d)
    out["B1"] = b
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--geri", default="C:/dev/akd-backtest/veri", help="geri dilim verisi (yalnız okunur); '' = atla")
    ap.add_argument("--anlik", default=str(K.KOK / "data/raw/anlik"))
    ap.add_argument("--xu030", default=str(Path(__file__).resolve().parents[1] / "veri/xu030_gunluk.csv"))
    ap.add_argument("--cikti", default="C:/dev/_notlar/akd30/tasarim2026/bofa_davranis.json")
    ap.add_argument("--gunler", default="")
    ar = ap.parse_args(argv)

    a = K.akd_yukle()
    res = {"on_kayit": "C:/dev/_notlar/akd30/tasarim2026/BOFA_KAYIT.md", "olu_bolge": OLU}
    psA, psB = {}, {}

    # G: 13 hisse
    d = gunluk_panel(a, HISSE13)
    C, O, XC, XO, asiri = fiyat_hazirla(HISSE13 + BIST30, Path(ar.xu030))
    d = getiri_ekle(d, C, O, XC, XO, asiri)
    d, kesim = yari_ekle(d)
    d = seri_ekle(d)
    res["G"] = {"n_hisse_gun": int(len(d)), "ilk": str(d.tarih.min().date()), "son": str(d.tarih.max().date()), "yari_kesim": kesim,
                "yon_dagilim_%": {str(k): r3(100 * v, 1) for k, v in d.yon.value_counts(normalize=True).items()},
                "pay_mutlak_medyan_%": r3(100 * d.pay.abs().median(), 2)}
    res["A3_13"], p = a3_sureklilik(d, "13")
    psA |= p
    s = sepet_seri(d, HISSE13)
    s, _ = yari_ekle(s)
    s = seri_ekle(s)
    res["A3_sepet13"], p = a3_sureklilik(s, "sepet13")
    psA |= p
    res["A4_13"] = a4_seri(d)
    res["A4_sepet13"] = a4_seri(s)
    res["A5_13"], p = a5_bitis(d)
    psA |= p
    res["B1_13"], p = b1(d)
    psB |= p
    res["B3_13"], p = b3_karsi(a, d)
    psB |= p

    # G30 pilot
    d30 = gunluk_panel(a, BIST30)
    tam = d30.groupby("tarih").hisse.nunique()
    d30 = d30[d30.tarih >= tam[tam >= 28].index.min()]      # tarih düşürülmez: seri her hissenin kendi ardışık günlerinde
    d30, _ = yari_ekle(d30)
    d30 = seri_ekle(d30)
    res["G30"] = {"n_gun": int(d30.tarih.nunique()), "ilk": str(d30.tarih.min().date()), "son": str(d30.tarih.max().date())}
    res["A3_30_pilot"], _ = a3_sureklilik(d30, "30")
    res["A3_30_pilot"].pop("hisse", None)
    res["A4_30_pilot"] = a4_seri(d30)
    s30 = sepet_seri(d30[d30.tarih.isin(tam[tam == 30].index)], BIST30)
    if len(s30) > 10:
        s30, _ = yari_ekle(s30)
        s30 = seri_ekle(s30)
        res["A3_sepet30_pilot"], _ = a3_sureklilik(s30, "sepet30")

    # Holm
    res["holm_A"] = {k: r3(v, 4) for k, v in holm(psA).items()}
    res["holm_B"] = {k: r3(v, 4) for k, v in holm(psB).items()}

    # Gün içi pilot
    anlik = Path(ar.anlik)
    gunler = ar.gunler.split(",") if ar.gunler else sorted(p.name for p in anlik.iterdir() if p.is_dir() and (p / "seri").exists())
    res["gun_ici_pilot"] = gun_ici(anlik, gunler)

    if ar.geri and Path(ar.geri).exists():
        res["GERI"] = geri_dilim(Path(ar.geri))

    # C
    res["C_durum_13"] = durum(d, res["A4_13"])
    res["C_durum_30"] = durum(d30, res["A4_13"])

    Path(ar.cikti).parent.mkdir(parents=True, exist_ok=True)
    Path(ar.cikti).write_text(json.dumps(res, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    print(json.dumps(res, ensure_ascii=False, indent=1, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
