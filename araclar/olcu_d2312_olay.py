"""AKD30 4x15 olay ölçümleri (23.12.2026): D6 setup × fren · D7 bilanço tepkisi × BofA · D9 BIST30'a giren/çıkan. Salt okur, canlı zincire bağlı değil.
Ön kayıtlar (koşudan önce mühürlü): C:/dev/_notlar/akd30/uygulama_D2312/ON_KAYIT_D6.md, ON_KAYIT_D7.md, ON_KAYIT_D9.md. Tanım ve eşik değişmez.
Kullanım: python olcu_d2312_olay.py d6|d7|d9 [--veri | --kor] · otopsi     --veri: yalnız kapsam + hat denetimi · --kor: sonuçlar karıştırılmış kod sınaması, hiçbir sayı basılmaz.
Çıktı: _notlar/akd30/uygulama_D2312/sonuc_<D6|D7|D9>.json (+ eslesme_D6.csv, olaylar_D7.csv, olaylar_D9.csv)"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time
import warnings
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import birlesik_sinama as BS

warnings.filterwarnings("ignore", category=RuntimeWarning)
NOT = Path("C:/dev/_notlar/akd30/uygulama_D2312")
SETUP = Path("C:/dev/robot/kayit/setuplar.jsonl")
TA = Path("C:/dev/temel-analiz")
MAL, STRES, HAK = BS.MAL, BS.STRES, .115
YARIM = {"2024-10-28", "2025-06-05", "2025-10-28", "2026-03-19", "2026-05-26", "2026-10-28"}     # XU030 saatlik mum sayısından (4 mum)
HARIC_AKIS = pd.Timestamp("2026-11-17")
FREN = ("K12", "K02", "L2")
ESIK_TEPKI, ESIK_PAY, ESIK_SURPRIZ = .01, .02, 20.0
nan = float("nan")


# ------------------------------------------------------------------ zaman
def kapanis_dk(g) -> int:
    """Sürekli işlemin bittiği dakika: tam gün 18:00, yarım gün 12:30."""
    return 12 * 60 + 30 if str(g)[:10] in YARIM else 18 * 60


def son_kapanis(an, D) -> int:
    """an'dan ÖNCE kapanmış son seansın sırası (−1 = yok). Gün sonu akışı kapanıştan 15 dk sonra bilinir sayılır."""
    an = pd.Timestamp(an); g = an.normalize(); i = int(D.searchsorted(g))
    return i if i < len(D) and D[i] == g and an.hour * 60 + an.minute >= kapanis_dk(g) + 15 else i - 1


def tepki_seansi(z, D):
    """Açıklamanın fiyatlandığı ilk seans: seans öncesi/içi → aynı gün; kapanıştan sonra ya da tatilde → sonraki seans."""
    z = pd.Timestamp(z); g = z.normalize(); i = int(D.searchsorted(g))
    if i < len(D) and D[i] == g and z.hour * 60 + z.minute >= kapanis_dk(g): i += 1
    return i if i < len(D) else None


# ------------------------------------------------------------------ istatistik
def ort_t(x, g):
    """Ortalama ve küme dayanıklı t."""
    x = np.asarray(x, float); n = len(x); _, j = np.unique(np.asarray(g), return_inverse=True)
    if n < 2 or j.max() < 1: return (float(x.mean()) if n else nan), nan
    s = np.bincount(j, weights=(x - x.mean()) / n); k = len(s); se = math.sqrt((s ** 2).sum() * k / (k - 1))
    return float(x.mean()), float(x.mean() / se) if se > 0 else nan


def fark_t(y, d, g):
    """ort(y|d) − ort(y|¬d) ve küme dayanıklı t. g: küme etiketi."""
    y, d = np.asarray(y, float), np.asarray(d, bool); a, b = int(d.sum()), int((~d).sum())
    if min(a, b) < 2: return (float(y[d].mean() - y[~d].mean()) if min(a, b) else nan), nan
    f = y[d].mean() - y[~d].mean(); u = np.where(d, (y - y[d].mean()) / a, -(y - y[~d].mean()) / b)
    _, j = np.unique(np.asarray(g), return_inverse=True); s = np.bincount(j, weights=u); k = len(s)
    if k < 2: return float(f), nan                                                                      # tek küme: t tanımsız
    se = math.sqrt((s ** 2).sum() * k / (k - 1))
    return float(f), float(f / se) if se > 0 else nan


def karistir_p(y, d, blok, n=5000, tohum=2312) -> float:
    """Etiket blok içinde karışır; p = P(karışık fark ≥ gerçek fark)."""
    y, d, blok = np.asarray(y, float), np.asarray(d, bool), np.asarray(blok); rg = np.random.default_rng(tohum)
    ix = [np.flatnonzero(blok == b) for b in np.unique(blok)]; f = lambda q: y[q].mean() - y[~q].mean(); g, k = f(d), 0
    for _ in range(n):
        q = d.copy()
        for i in ix: q[i] = d[rg.permutation(i)]
        k += f(q) >= g - 1e-12
    return (1 + k) / (1 + n)


def pencere(p, N) -> np.ndarray:
    """Karar günü kapanışı → giriş sonraki açılış, çıkış N. kapanış; fiyatı olan hisselerin eşit ağırlıklı ortalamasından fark."""
    r = p["c"].shift(-N) / p["o"].shift(-1) - 1
    return r.sub(r.mean(axis=1), axis=0).values


def mfe_mae(p, N):
    g = p["o"].shift(-1).values; k = range(1, N + 1)
    up, dn = np.stack([p["h"].shift(-j).values for j in k]), np.stack([p["l"].shift(-j).values for j in k])
    return up.max(0) / g - 1, 1 - dn.min(0) / g


_b = lambda v, n=1: None if v is None or not np.isfinite(v) else round(float(v), n)
bp = lambda v: _b(v * 1e4 if v is not None else None)


# ------------------------------------------------------------------ D6: setuplar × fren
def frenler(p):
    """Seans KAPANIŞINDA bilinen frenler (gün×hisse). K12/K02 = teknik ∧ akış (AKD30-FRENHAVUZ-2312 kartıyla aynı), L2 = akd30_kitap eşiği."""
    t, a = BS.teknik(p), BS.akis(p); K = BS.kosullar(p, t, a); top = p["top"].where(p["top"] > 0)
    m, k = np.nan_to_num((p["net"]["MLB"] / top).values), np.nan_to_num((sum(p["net"][x] for x in BS.KARSI) / top).values)
    F = {x: K[x][0] & K[x][1] for x in ("K12", "K02")}; F["L2"] = (k >= .02) & (m <= -.02)
    return F, (a["var"] == 1) & (pd.DatetimeIndex(p["D"]) != HARIC_AKIS)[:, None], t, a


def setup_oku(yol=SETUP) -> list[dict]:
    """Yalnız sayı ve etiket alanları alınır; serbest metin (neden, koşul, ders, not) okunmaz."""
    L = []
    for s in Path(yol).read_text(encoding="utf-8").splitlines():
        if not s.strip(): continue
        s = json.loads(s); z = s.get("sonuc") or {}; an = lambda v: None if not v else v if len(v) > 5 else f"{s['tarih']} {v}"
        dol, cik, R, r = an((z.get("dolum") or {}).get("saat")), an((z.get("cikis") or {}).get("saat")), z.get("R"), abs(s["giris"] - s["stop"])
        if R is not None and dol is None: dol, cik = f"{s['tarih']} 10:00", None if z["durum"] == "acik" else f"{z['tarih']} 18:10"    # 22.10: günlük mumla puanlanan
        L.append({"kod": s["kod"], "yon": s["yon"], "tarih": s["tarih"], "karar": f"{s['tarih']} {s.get('saat') or '09:30'}", "kaynak": (s.get("kaynak") or "elle").split()[0],
                  "tf": s["tf"], "rr": s.get("rr"), "stop_y": r / s["giris"], "durum": z.get("durum"), "R": R, "Rnet": None if R is None else R - MAL * s["giris"] / r,
                  "MFE": z.get("MFE_R"), "MAE": z.get("MAE_R"), "dolum": dol if R is not None else None, "cikis": cik})
    return L


def etiketle(L, P) -> list[dict]:
    """fren: karar anından önceki son kapanışın frenleri · fren_dolum: dolumdan önceki son kapanışınki. None = etiket yok (havuz dışı / akış yok)."""
    for x in L:
        e = next((e for e in P if x["kod"] in P[e]["S"]), None); x.update(evren=e, i=None, fren=None, fren_dolum=None)
        if e is None: continue
        z = P[e]; j = z["S"].index(x["kod"])
        for al, an in (("fren", x["karar"]), ("fren_dolum", x["dolum"])):
            i = son_kapanis(an, z["D"]) if an else -1
            if al == "fren": x["i"] = i
            if i >= 0 and z["var"][i, j]: x[al] = [k for k in FREN if z["F"][k][i, j]]
    return L


def ortusmesiz(L) -> list[dict]:
    """Aynı hissede sayılan bir önceki setup hâlâ açıkken dolan yenisi sayılmaz."""
    son, out = {}, []
    for x in sorted(L, key=lambda x: (x["dolum"], x["kod"], x["karar"])):
        if son.get(x["kod"], "") > x["dolum"]: continue
        son[x["kod"]] = x["cikis"] or "9999"; out.append(x)
    return out


def d6_kiyas(L, al="fren", perm=5000) -> dict:
    """fark = R(frensiz) − R(frenli); artı = fren haklı."""
    L = [x for x in L if x[al] is not None]; o = {}
    for ad, q in (("frenli", True), ("frensiz", False)):
        z = [x for x in L if bool(x[al]) == q]; y = np.array([x["Rnet"] for x in z], float); mf = np.array([x["MFE"] for x in z if x["MFE"] is not None], float)
        ma = np.array([x["MAE"] for x in z if x["MAE"] is not None], float)
        o[ad] = {"n": len(z), "hisse": len({x["kod"] for x in z}), "gun": len({x["tarih"] for x in z})} | ({} if not len(z) else {
            "R": _b(y.mean(), 2), "medyan": _b(np.median(y), 2), "toplam": _b(y.sum(), 1), "stop": _b(np.mean([x["durum"] == "stop" for x in z]), 2), "arti": _b((y > 0).mean(), 2),
            "MFE": _b(mf.mean(), 2) if len(mf) else None, "MAE": _b(ma.mean(), 2) if len(ma) else None, "calismadi": _b((mf < .5).mean(), 2) if len(mf) else None})
    y = np.array([x["Rnet"] for x in L], float); d = np.array([not x[al] for x in L], bool); a, b = int(d.sum()), int((~d).sum())
    if min(a, b) >= 2:
        f, t1 = fark_t(y, d, [x["kod"] for x in L]); _, t2 = fark_t(y, d, [x["tarih"] for x in L])
        o["fark"] = {"R": _b(f, 2), "t_hisse": _b(t1, 2), "t_gun": _b(t2, 2), "p": _b(karistir_p(y, d, np.zeros(len(y)), perm), 3), "mde": _b(2.8 * y.std(ddof=1) * math.sqrt(1 / a + 1 / b), 2)}
    return o


def d6_goreli(L, P, N=5) -> tuple[dict, list]:
    """Dolsun dolmasın her setup: karar kapanışından sonraki açılış → N. kapanış, evrene göre. Aynı hissede pencere açıkken yenisi sayılmaz."""
    bos, S = {}, []
    for x in sorted((x for x in L if x["fren"] is not None), key=lambda x: (x["karar"], x["kod"])):
        z = P[x["evren"]]; j = z["S"].index(x["kod"]); v = z["fz"][x["i"], j]
        if not np.isfinite(v) or bos.get(x["kod"], 0) > x["i"]: continue
        bos[x["kod"]] = x["i"] + N; S.append({"kod": x["kod"], "gun": str(z["D"][x["i"]])[:10], "fren": x["fren"], "fz": v, "up": z["up"][x["i"], j], "dn": z["dn"][x["i"], j]})
    d = np.array([not s["fren"] for s in S], bool); y = np.array([s["fz"] for s in S], float); o = {}
    for ad, q in (("frenli", ~d), ("frensiz", d)):
        if q.any(): o[ad] = {"n": int(q.sum()), "ort_bp": bp(y[q].mean()), "medyan_bp": bp(np.median(y[q])), "mfe_bp": bp(np.mean([s["up"] for s, k in zip(S, q) if k])), "mae_bp": bp(np.mean([s["dn"] for s, k in zip(S, q) if k]))}
    if min(d.sum(), (~d).sum()) >= 2:
        f, t = fark_t(y, d, [s["gun"] for s in S]); o["fark_bp"], o["t_gun"], o["p"] = bp(f), _b(t, 2), _b(karistir_p(y, d, np.zeros(len(y))), 3)
    return o, S


def d6_hukum(b, ik) -> str:
    f = b.get("fark") or {}
    if b["frenli"]["n"] < 30 or b["frensiz"]["n"] < 30: return "BELIRSIZ (n)"
    if f["R"] <= 0: return "RED"
    return "ILERI_TEST" if min(f["t_hisse"], f["t_gun"]) >= 2.4 and f["p"] <= .05 and (ik.get("fark") or {}).get("R", -1) > 0 else "BELIRSIZ"


def d6_havuz() -> dict:
    P = {}
    for e in ("ana", "dis"):
        p = BS.paket(e); F, var, t, a = frenler(p); up, dn = mfe_mae(p, 5)
        P[e] = {"D": pd.DatetimeIndex(p["D"]), "S": list(p["S"]), "F": F, "var": var, "fz": pencere(p, 5), "up": up, "dn": dn, "t": t, "a": a}
    return P


def d6(veri=False, kor=False) -> dict:
    P = d6_havuz(); L = etiketle(setup_oku(), P); uz = [x for x in L if x["yon"] == "long"]; dolu = [x for x in uz if x["R"] is not None and x["fren"] is not None]; rg = np.random.default_rng(0)
    if kor:                                                                                            # sonuçlar karıştırılır: kod sınanır, gerçek sonuç görülmez
        for x, s in zip(dolu, [{k: dolu[q][k] for k in ("R", "Rnet", "MFE", "MAE", "durum")} for q in rg.permutation(len(dolu))]): x.update(s)
        for z in P.values(): z["fz"] = z["fz"][:, rg.permutation(z["fz"].shape[1])]
    B = ortusmesiz(dolu)
    say = lambda X, al="fren": [sum(bool(x[al]) for x in X), sum(x[al] is not None and not x[al] for x in X)]; z = P["ana"]; w = z["D"] >= "2026-10-21"; hep = z["F"]["K12"] | z["F"]["K02"] | z["F"]["L2"]
    r = {"sayim": {"satir": len(L), "uzun": len(uz), "uzun_dolu": sum(x["R"] is not None for x in uz), "etiketsiz": sorted({x["kod"] for x in uz if x["fren"] is None}), "etiketli_uzun [frenli, frensiz]": say(uz),
                   "dolu [frenli, frensiz]": say(dolu), "BIRINCIL ortusmesiz [frenli, frensiz]": say(B), "tek tek": {k: sum(k in x["fren"] for x in B) for k in FREN},
                   "evrende fren orani 21.10-22.12": {k: _b(m[w][z["var"][w]].mean(), 3) for k, m in (*z["F"].items(), ("herhangi", hep))}}}
    if veri: return r
    kis = ortusmesiz([x for x in L if x["yon"] == "short" and x["R"] is not None and x["fren"] is not None]); g5, S5 = d6_goreli(uz, P)
    r["birincil"] = d6_kiyas(B)
    r["ikincil"] = {"dolum_gunu_freni": d6_kiyas(B, "fren_dolum"), "hepsi (ortusen dahil)": d6_kiyas(dolu), "yalniz_kapanan": d6_kiyas([x for x in B if x["durum"] != "acik"]), "goreli_5g": g5, "ayna_kisa": d6_kiyas(kis)}
    r["donem"] = {"≤30.11": d6_kiyas([x for x in B if x["tarih"] <= "2026-11-30"], perm=500), "≥01.12": d6_kiyas([x for x in B if x["tarih"] > "2026-11-30"], perm=500)}
    r["kaynak"] = {k: d6_kiyas([x for x in B if x["kaynak"] == k], perm=500) for k in sorted({x["kaynak"] for x in B})}
    for x in B:
        q, j = P[x["evren"]], P[x["evren"]]["S"].index(x["kod"]); i = x["i"]
        x.update(rg5=q["t"]["rg5"][i, j], rg20=q["t"]["rg20"][i, j], b5=q["a"]["b5"][i, j], k5=q["a"]["k5"][i, j], m1=q["a"]["m1"][i, j], xu20=int(q["t"]["xu_ma20"][i]), fz5=q["fz"][i, j], bekleme=(pd.Timestamp(x["dolum"][:10]) - pd.Timestamp(x["tarih"])).days)
    oz = ("rr", "stop_y", "bekleme", "rg5", "rg20", "b5", "k5", "m1", "xu20", "MFE", "MAE", "fz5"); ort = lambda X: {k: _b(np.nanmean([nan if x[k] is None else x[k] for x in X]), 4) for k in oz}
    r["otopsi"] = {"kazanan": [sum(x["Rnet"] > 0 for x in B), ort([x for x in B if x["Rnet"] > 0])], "kaybeden": [sum(x["Rnet"] <= 0 for x in B), ort([x for x in B if x["Rnet"] <= 0])],
                   "frenli_liste": [[x["kod"], x["tarih"], x["kaynak"], "+".join(x["fren"]), x["durum"], _b(x["Rnet"], 2), x["MFE"], x["MAE"], bp(x["fz5"])] for x in B if x["fren"]]}
    r["hukum"] = d6_hukum(r["birincil"], r["ikincil"]["dolum_gunu_freni"])
    if not kor: pd.DataFrame([{k: ("+".join(v) if isinstance(v, list) else v) for k, v in x.items()} for x in B]).to_csv(NOT / "eslesme_D6.csv", index=False, encoding="utf-8")
    return r


# ------------------------------------------------------------------ D7: bilanço tepkisi × BofA
def bilanco_olaylari(ek=NOT / "bilanco_ek_D7.csv"):
    """{(kod, çeyrek): İstanbul yayın anı}; üç kaynak da Fintables. Yer tutucu (23:59) ve iki döneme aynı damga düşer."""
    import bilanco_takvim as bt
    T, cel = {}, 0; ist = lambda s: pd.Timestamp(str(s).replace("Z", "")[:16]) + pd.Timedelta(hours=3)
    def koy(k, q, s):
        nonlocal cel
        if s in (None, "-", "") or "23:59" in str(s): return
        z = ist(s)
        if (k, q) in T: cel += abs((T[k, q] - z).total_seconds()) > 3600
        else: T[k, q] = z
    for x in pd.read_csv(TA / "data/ham/bist100/bilanco_zamanlari.csv", comment="#").itertuples(index=False): koy(x.k, f"{x.yil}Q{int(x.ay) // 3}", str(x.utc))
    cq, tab = bt.oku(BS.ONB.parents[1] / "veri/bilanco_tarih.txt")
    for k, v in tab.items():
        for q, s in zip(cq, v): koy(k, q, s)
    for s in ek.read_text(encoding="utf-8").splitlines():
        if s[:2] in ("A ", "D "):
            t, k, *v = s.split()
            for q, x in zip(("2024Q3", "2024Q4") if t == "A" else ("2025Q3", "2025Q4", "2026Q1", "2026Q2", "2026Q3"), v): koy(k, q, x)
    for k in {k for k, _ in T}:
        g = {}
        for q in sorted(q for kk, q in T if kk == k): g.setdefault(T[k, q], []).append(q)
        for v in g.values():
            for q in v[:-1]: del T[k, q]
    return T, cel


def olay_tablosu(p, evren, T, gy=(1, 5, 10)):
    """Karar alanları (tepki, pay, kosu) yalnız ≤ T0 kapanışı; sonuç alanları (f1, f5, f10, up5, dn5) T0+1 açılışından sonrası."""
    D, S, C = pd.DatetimeIndex(p["D"]), list(p["S"]), p["c"]; g1 = C / C.shift() - 1; ham, rel = g1.values, g1.sub(g1.mean(axis=1), axis=0).values
    g5 = C / C.shift(5) - 1; kosu = g5.sub(g5.mean(axis=1), axis=0).values; pay = (p["net"]["MLB"] / p["top"].where(p["top"] > 0)).values
    F = {N: pencere(p, N) for N in gy}; up, dn = mfe_mae(p, 5); out, el = [], Counter()
    for (k, q), z in sorted(T.items()):
        if k not in S: continue
        j, i = S.index(k), tepki_seansi(z, D)
        if i is None or i < 6 or (D[i] - z.normalize()).days > 10: el["takvim"] += 1; continue
        if D[i] == HARIC_AKIS or not np.isfinite(pay[i, j]): el["akis_yok"] += 1; continue
        if not np.isfinite(rel[i, j]): el["fiyat_yok"] += 1; continue
        if np.nanmax(np.abs(ham[i:i + 11, j])) > HAK: el["hak"] += 1; continue
        out.append({"evren": evren, "kod": k, "ceyrek": q, "an": str(z)[:16], "gun": str(D[i])[:10], "i": i, "ici": int(D[i] == z.normalize() and z.hour >= 10), "tepki": rel[i, j], "pay": pay[i, j], "kosu": kosu[i - 1, j],
                    **{f"f{N}": F[N][i, j] for N in gy}, "up5": up[i, j], "dn5": dn[i, j]})
    return out, dict(el)


def surprizler() -> dict:
    """PEAD-SURPRIZ-20261223 tablosu: {(kod, çeyrek): (net kâr sürprizi %, o testin tepki günü)}."""
    es = os.getcwd(); sys.path.insert(0, str(TA / "pipeline"))
    try:
        os.chdir(TA); import suruklenme as SR; E = pd.DataFrame(SR.olaylar())
    finally: os.chdir(es)
    return {(r.kod, f"{r.donem[:4]}Q{int(r.donem[5:]) // 3}"): (float(r.s), str(r.g)[:10]) for r in E.itertuples()}


def d7_sec(E, f="f5", yon="tepki", esik=ESIK_TEPKI, kati=False):
    """destekli = BofA payı yön ile aynı işarette ve ≥ %2. kati: yalnız |pay| ≥ %2 (destekli ↔ karşıt)."""
    g = E[(E[yon].abs() >= esik) & E[f].notna()]; g = g[g.pay.abs() >= ESIK_PAY] if kati else g; s = np.sign(g[yon].values)
    return g, s * g[f].values, s * g.pay.values >= ESIK_PAY


def d7_kiyas(E, f="f5", yon="tepki", esik=ESIK_TEPKI, perm=5000, kati=False) -> dict:
    """y = yön × sonraki göreli getiri; fark = destekli − desteksiz (kati: karşıt)."""
    g, y, d = d7_sec(E, f, yon, esik, kati); o = {"n": [int(d.sum()), int((~d).sum())], "gun": int(g.gun.nunique())}
    if min(o["n"]) < 3: return o
    fr, t = fark_t(y, d, g.gun); _, tc = fark_t(y, d, g.ceyrek)
    return o | {"destekli_bp": bp(y[d].mean()), "desteksiz_bp": bp(y[~d].mean()), "fark_bp": bp(fr), "t_gun": _b(t, 2), "t_ceyrek": _b(tc, 2), "p": _b(karistir_p(y, d, g.ceyrek.values, perm), 4) if perm else None}


def d7_hucre(E, f="f5") -> dict:
    """Yön çevrilmeden: hissenin sonraki göreli getirisi (al_net = −10 bp, stres = −20 bp)."""
    out = {}
    for a, s in (("tepki+", 1), ("tepki-", -1)):
        for b, m in (("BofA al", E.pay >= ESIK_PAY), ("BofA sat", E.pay <= -ESIK_PAY), ("BofA az", E.pay.abs() < ESIK_PAY)):
            g = E[(E.tepki * s >= ESIK_TEPKI) & m & E[f].notna()]
            if len(g) < 3: out[f"{a} {b}"] = {"n": len(g)}; continue
            o, t = ort_t(g[f], g.gun); out[f"{a} {b}"] = {"n": len(g), "gun": int(g.gun.nunique()), "goreli_bp": bp(o), "t": _b(t, 2), "medyan_bp": bp(g[f].median()), "al_net_bp": bp(o - MAL), "stres_bp": bp(o - STRES), "onde": _b((g[f] > MAL).mean(), 2), "mfe_bp": bp(g.up5.mean()), "mae_bp": bp(g.dn5.mean())}
    return out


def d7_hukum(k, s1, s2) -> str:
    if min(k["n"]) < 30 or "fark_bp" not in k: return "BELIRSIZ (n)"
    v = [s.get("fark_bp") for s in (s1, s2)]
    if k["fark_bp"] <= 0 or all(x is not None and x <= 0 for x in v): return "RED"
    return "ILERI_TEST" if min(k["t_gun"], k["t_ceyrek"]) >= 2.4 and k["p"] <= .05 and all(x is not None and x > 0 for x in v) else "BELIRSIZ"


def d7(veri=False, kor=False) -> dict:
    T, cel = bilanco_olaylari(); E, el = [], {}
    for e in ("ana", "dis"):
        x, el[e] = olay_tablosu(BS.paket(e), e, T); E += x
    E = pd.DataFrame(E); sp = surprizler(); E["surpriz"] = [sp.get((k, q), (nan,))[0] for k, q in zip(E.kod, E.ceyrek)]
    E["donem"] = np.where(E.evren == "dis", "sinama2", np.where(E.gun <= str(BS.KESIF_SON)[:10], "kesif", "sinama1"))
    ort = [(g, sp[k, q][1]) for k, q, g in zip(E.kod, E.ceyrek, E.gun) if (k, q) in sp]; b, s = E[E.surpriz >= ESIK_SURPRIZ], E[E.surpriz <= -ESIK_SURPRIZ]
    r = {"sayim": {"tarih": len(T), "kaynak_celiski": cel, "olay": len(E), "elenen": el, "donem": E.donem.value_counts().to_dict(), "seans_ici": int(E.ici.sum()), "ceyrek": E.ceyrek.value_counts().sort_index().to_dict(),
                   "kol [destekli, desteksiz]": {d: [int(q.sum()), int((~q).sum())] for d in ("kesif", "sinama1", "sinama2") for q in [d7_sec(E[E.donem == d])[2]]},
                   "kati [ayni, karsit]": {d: [int(q.sum()), int((~q).sum())] for d in ("kesif", "sinama1", "sinama2") for q in [d7_sec(E[E.donem == d], kati=True)[2]]}},
         "hat_denetimi": {"surprizli": len(ort), "tepki_gunu_ayni": sum(a == c for a, c in ort), "farkli_ornek": [x for x in ort if x[0] != x[1]][:4], "ilk_gun_surpriz>%20": [len(b), bp(b.tepki.mean())], "ilk_gun_surpriz<-%20": [len(s), bp(s.tepki.mean())]}}
    if veri: return r
    if kor: c = ["f1", "f5", "f10", "up5", "dn5"]; E[c] = E[c].sample(frac=1, random_state=1).values
    D = {d: E[E.donem == d] for d in ("kesif", "sinama1", "sinama2")}; r["birincil"] = {d: d7_kiyas(g) for d, g in D.items()}; r["birincil"]["hepsi"] = d7_kiyas(E)
    r["kati_karsit"] = {"hepsi": d7_kiyas(E, kati=True), "kesif": d7_kiyas(D["kesif"], kati=True, perm=0), "sinama1+2": d7_kiyas(E[E.donem != "kesif"], kati=True, perm=0)}
    r["ufuk"] = {f: {d: d7_kiyas(g, f, perm=0) for d, g in D.items()} for f in ("f1", "f10")}
    r["hucre"] = {"kesif": d7_hucre(D["kesif"]), "sinama1+2": d7_hucre(E[E.donem != "kesif"]), "hepsi": d7_hucre(E)}
    r["surpriz"] = {"hepsi": d7_kiyas(E, yon="surpriz", esik=ESIK_SURPRIZ), "kesif": d7_kiyas(D["kesif"], yon="surpriz", esik=ESIK_SURPRIZ, perm=0), "sinama1": d7_kiyas(D["sinama1"], yon="surpriz", esik=ESIK_SURPRIZ, perm=0)}
    r["otopsi"] = {"ceyrek": {q: d7_kiyas(g, perm=0) for q, g in E.groupby("ceyrek")}, "buyuk_tepki>=%3": d7_kiyas(E, esik=.03, perm=0), "seans_ici": d7_kiyas(E[E.ici == 1], perm=0), "seans_disi": d7_kiyas(E[E.ici == 0], perm=0),
                   "banka": d7_kiyas(E[E.kod.isin(BS.SEKTOR["banka"])], perm=0), "banka_disi": d7_kiyas(E[~E.kod.isin(BS.SEKTOR["banka"])], perm=0)}
    g, y, d = d7_sec(E); g = g.assign(y=y, destekli=d); u = lambda X: [[x.kod, x.gun, bp(x.tepki), bp(x.pay), bp(x.y)] for x in X.itertuples()]
    oz = lambda X: {"n": len(X), "|tepki|": bp(X.tepki.abs().mean()), "|pay|": bp(X.pay.abs().mean()), "kosu_yonlu": bp((X.kosu * np.sign(X.tepki)).mean()), "mfe": bp(np.where(X.tepki > 0, X.up5, X.dn5).mean()), "mae": bp(np.where(X.tepki > 0, X.dn5, X.up5).mean())}
    r["otopsi"] |= {k: {"kazanan": oz(X[X.y > 0]), "kaybeden": oz(X[X.y <= 0]), "en_iyi": u(X.nlargest(4, "y")), "en_kotu": u(X.nsmallest(4, "y"))} for k, X in (("destekli", g[g.destekli]), ("desteksiz", g[~g.destekli]))}
    r["hukum"] = d7_hukum(r["birincil"]["kesif"], r["birincil"]["sinama1"], r["birincil"]["sinama2"])
    if not kor: E.drop(columns="i").round(5).to_csv(NOT / "olaylar_D7.csv", index=False, encoding="utf-8")
    return r


# ------------------------------------------------------------------ D9: BIST30'a giren / çıkan
PEN = ("once20", "bosluk", "ara", "sonra5", "sonra20")


def endeks_olay(yol=NOT / "endeks_olay_D9.csv") -> list[dict]:
    return pd.read_csv(yol, comment="#").to_dict("records")


def d9_olc(O, C, X, net, top, ol, k=5) -> list[dict]:
    """a = duyurudan önceki son kapanış, e = yürürlük seansı (açık olayda son dolu kapanış). once20: a−20→a · bosluk: a kapanış→a+1 açılış · ara: a+1 açılış→e−1 kapanış · sonraN: e açılış→N. kapanış.
    Fark: kıyas evreni ortalaması; _k: duyurudan önceki 20 günü en yakın k hisse ("zaten koşmuştu" payını ayırır)."""
    C = C.ffill(limit=1); D, n, out = C.index, len(C), []; oran = lambda A, i, B, j: A.iloc[i] / B.iloc[j] - 1
    for o in ol:
        a, e, h = son_kapanis(o["duyuru"], D), int(D.searchsorted(pd.Timestamp(o["yururluk"]))), o["kod"]; ev = [x for x in X if x not in {q["kod"] for q in ol if q["donem"] == o["donem"]}]
        r = {"once20": oran(C, a, C, a - 20) if a >= 20 else None, "bosluk": oran(O, a + 1, C, a), "ara": oran(C, min(e, n) - 1, O, a + 1),
             "sonra5": oran(C, e + 4, O, e) if e + 4 < n else None, "sonra20": oran(C, e + 19, O, e) if e + 19 < n else None}
        z = {**{q: o[q] for q in ("donem", "kod", "yon")}, "a": str(D[a])[:10], "yururluk_oncesi": str(D[min(e, n) - 1])[:10], "seans": min(e, n) - 1 - a, "acik": int(e >= n)}
        kom = (r["once20"][ev] - r["once20"][h]).abs().nsmallest(k).index if r["once20"] is not None and np.isfinite(r["once20"][h]) else None
        for ad in PEN:
            v = r[ad]; z[ad] = nan if v is None else float(v[h] - v[ev].mean()); z[ad + "_k"] = nan if v is None or kom is None else float(v[h] - v[kom].mean())
        for ad, T in net.items():
            for w, (i, j) in {"once": (a - 19, a + 1), "ara": (a + 1, min(e, n)), "son": (min(e, n) - 1, min(e, n))}.items():
                q = top[h].iloc[max(i, 0):j].sum() if h in top.columns else 0; z[f"{ad}_{w}"] = float(T[h].iloc[max(i, 0):j].sum() / q) if q > 0 else nan
        out.append(z)
    return out


def d9(veri=False, kor=False) -> dict:
    ol = endeks_olay(); p = BS.paket("ana"); O, C = p["o"].copy(), p["c"].copy(); ek = sorted({o["kod"] for o in ol} - set(p["S"]))
    q = pd.read_csv(BS.STORE / "evren_ohlcv.csv", usecols=["tarih", "hisse", "acilis", "kapanis"], parse_dates=["tarih"]); q = q[q.hisse.isin(ek)]
    for T, c in ((O, "acilis"), (C, "kapanis")):
        g = q.pivot_table(index="tarih", columns="hisse", values=c).reindex(index=C.index, columns=ek)
        for k in ek: T[k] = g[k]
    if kor: O.columns = C.columns = np.random.default_rng(0).permutation(C.columns)
    top = p["top"].where(p["top"] > 0); net = {"BofA": p["net"]["MLB"], "karsi": sum(p["net"][k] for k in BS.KARSI)}; Z = pd.DataFrame(d9_olc(O, C, list(p["S"]), net, top, ol))
    if veri: return {"olay": len(Z), "tablo": Z[["donem", "kod", "yon", "a", "yururluk_oncesi", "seans", "acik"]].values.tolist(), "fiyat_eksik": [k for k in ek if C[k].notna().sum() < 50]}
    r = {"grup": {}}; K = Z[Z.acik == 0]
    for y, g in K.groupby("yon"):
        r["grup"][y] = {"n": len(g)} | {ad: {"ort_%": _b(g[ad].mean() * 100, 2), "medyan_%": _b(g[ad].median() * 100, 2), "arti": f"{int((g[ad] > 0).sum())}/{int(g[ad].notna().sum())}", "kontrole_gore_%": _b(g[ad + "_k"].mean() * 100, 2)} for ad in PEN}
        r["grup"][y] |= {k: _b(g[k].mean() * 100, 2) for k in Z.columns if k.startswith(("BofA_", "karsi_"))}
    m = K.dropna(subset=["ara_k"]); f, t = fark_t(m.ara_k, m.yon == "giren", m.donem); r["birincil giren−cikan (ara, kontrole gore)"] = {"n": [int((m.yon == "giren").sum()), int((m.yon != "giren").sum())], "fark_%": _b(f * 100, 2), "t_donem": _b(t, 2)}
    m = K.dropna(subset=["sonra20_k"]); f, t = fark_t(m.sonra20_k, m.yon == "giren", m.donem); r["ikincil sonra20"] = {"n": len(m), "fark_%": _b(f * 100, 2), "t_donem": _b(t, 2)}
    r["guncel"] = Z[Z.acik == 1][["kod", "yon", "a", "yururluk_oncesi", *PEN[:3], "BofA_once", "BofA_ara", "karsi_ara"]].round(4).values.tolist(); r["hukum"] = "BELIRSIZ (n)"
    if not kor: Z.round(5).to_csv(NOT / "olaylar_D9.csv", index=False, encoding="utf-8")
    r["tablo"] = Z[["donem", "kod", "yon", *PEN, "ara_k", "BofA_ara", "BofA_son"]].round(4).values.tolist()
    return r


# ------------------------------------------------------------------ otopsi: koşudan SONRA yazıldı, hüküm vermez; bulduğu her şey keşif sayılır
def regres(y, X, g) -> list:
    """EKK katsayıları [bp, küme dayanıklı t]; ilk satır sabit."""
    X = np.column_stack([np.ones(len(y)), *X]); B = np.linalg.pinv(X.T @ X); b = B @ X.T @ y; e = y - X @ b; _, j = np.unique(g, return_inverse=True); k = j.max() + 1
    S = np.zeros((k, X.shape[1])); np.add.at(S, j, X * e[:, None]); V = np.diag(B @ (S.T @ S) @ B) * k / (k - 1); return [[bp(v), _b(v / math.sqrt(q), 2)] for v, q in zip(b, V)]


def otopsi() -> dict:
    r = {}; kir = lambda x: float(np.sort(x)[int(len(x) * .1):len(x) - int(len(x) * .1)].mean()) if len(x) else nan
    # D6
    P = d6_havuz(); uz = [x for x in etiketle(setup_oku(), P) if x["yon"] == "long"]; _, S = d6_goreli(uz, P); f = np.array([x["fz"] for x in S]); o, t = ort_t(f, [x["gun"] for x in S])
    B = pd.read_csv(NOT / "eslesme_D6.csv", keep_default_na=False, na_values=[""]); oz = lambda X: [len(X), _b(X.Rnet.mean(), 2), _b((X.durum == "stop").mean(), 2), bp(X.fz5.mean())]; st = B[B.durum == "stop"]
    r["D6"] = {"secim: setup hissesi 5 seans göreli": {"n": len(f), "gun": len({x["gun"] for x in S}), "ort_bp": bp(o), "t_gun": _b(t, 2), "medyan_bp": bp(np.median(f)), "arti": _b((f > 0).mean(), 2)}, "[n, R, stop payı, 5g göreli bp]": {
        "endeks MA20 üstü": oz(B[B.xu20 == 1]), "endeks MA20 altı": oz(B[B.xu20 == 0]), "dün BofA ≥ +%2": oz(B[B.m1 >= .02]), "dün BofA ±%2": oz(B[B.m1.abs() < .02]), "dün BofA ≤ −%2": oz(B[B.m1 <= -.02]),
        "stop olanlar": oz(st)}, "stop olanda 5 seans göreli > 0 payı": _b((st.fz5.dropna() > 0).mean(), 2), "stop olanda MFE<0,5": _b((st.MFE.dropna() < .5).mean(), 2), "dolum günü = karar günü": oz(B[B.bekleme == 0]), "sonra dolan": oz(B[B.bekleme > 0])}
    # D7
    E = pd.read_csv(NOT / "olaylar_D7.csv"); g, y, d = d7_sec(E); g = g.assign(y=y, d=d, b=g.tepki.abs() * 100, k=g.kosu * np.sign(g.tepki) * 100, sp=g.pay * np.sign(g.tepki)); A = g[g.evren == "ana"]; r["D7"] = q = {}
    q["regresyon [bp,t]: sabit, destekli, tepki boyu (puan başına), önceki 5 seans koşusu (puan başına)"] = {ad: regres(X.y.values, [X.d.values.astype(float), (X.b - X.b.mean()).values, X.k.values], X.gun.values) for ad, X in (("52 hisse", A.dropna(subset=["k"])), ("kesif", A[A.donem == "kesif"].dropna(subset=["k"])), ("92 hisse", g.dropna(subset=["k"])))}
    q["[n, ort, medyan, %10 kırpık] bp"] = {f"{z} {'destekli' if m else 'desteksiz'}": [len(X), bp(X.y.mean()), bp(X.y.median()), bp(kir(X.y.values))] for z in ("kesif", "sinama1", "sinama2") for m in (True, False) for X in [g[(g.donem == z) & (g.d == m)]]}
    q["en uç 3+3 olay çıkınca fark bp"] = {z: bp(np.sort(X[X.d].y)[:-3].mean() - np.sort(X[~X.d].y)[3:].mean()) for z in ("kesif", "sinama1") for X in [g[g.donem == z]]}
    q["BofA payı kademesi (tepki yönünde) [n, y bp, t]"] = {z: {ad: [len(W), *(lambda c: (bp(c[0]), _b(c[1], 2)))(ort_t(W.y, W.gun))] for ad, a, b in (("≤−%2", -9, -.02), ("±%2", -.02, .02), ("%2-5", .02, .05), ("%5-10", .05, .1), (">%10", .1, 9)) for W in [X[(X.sp > a) & (X.sp <= b)]]} for z, X in (("kesif", A[A.donem == "kesif"]), ("sinama1", A[A.donem == "sinama1"]))}
    q["tepki boyuna göre fark (52 hisse) [n, bp, t]"] = {ad: [len(W), *(lambda c: (bp(c[0]), _b(c[1], 2)))(fark_t(W.y, W.d, W.gun))] for ad, a, b in (("%1-2", 1, 2), ("%2-4", 2, 4), (">%4", 4, 99)) for W in [A[(A.b >= a) & (A.b < b)]]}
    al = A[(A.tepki > 0) & (A.pay >= ESIK_PAY)]; q["tepki+ BofA al, çeyrek [n, göreli bp]"] = {c: [len(W), bp(W.f5.mean())] for c, W in al.groupby("ceyrek")}
    q["2026Q3 [n, fark bp, t]"] = {ad: [len(W), *(lambda c: (bp(c[0]), _b(c[1], 2)))(fark_t(W.y, W.d, W.gun))] for ad, W in (("52 hisse", A[A.ceyrek == "2026Q3"]), ("40 dış", g[(g.evren == "dis") & (g.ceyrek == "2026Q3")]))}
    # D9
    Z = pd.read_csv(NOT / "olaylar_D9.csv"); p = BS.paket("ana"); pay = p["net"]["MLB"] / p["top"].where(p["top"] > 0); K = Z[Z.acik == 0]; r["D9"] = w = {}
    w["son seans BofA payı − o gün evren ort. (%)"] = [[x.donem, x.kod, x.yon, _b(x.BofA_son * 100, 1), _b((x.BofA_son - pay.loc[x.yururluk_oncesi].mean()) * 100, 1)] for x in K.itertuples()]
    w["DSTKF'siz ort. % [n, ara, ara kontrol, sonra5, sonra20]"] = {yn: [len(X), *(_b(X[c].mean() * 100, 1) for c in ("ara", "ara_k", "sonra5", "sonra20"))] for yn, X in K[K.kod != "DSTKF"].groupby("yon")}
    f = pd.read_csv(BS.STORE / "evren_ohlcv.csv", usecols=["tarih", "hisse", "kapanis"]); f = f[f.hisse.isin(["DSTKF", "HALKB", "ASTOR"])].pivot(index="tarih", columns="hisse", values="kapanis"); h = f.pct_change(fill_method=None)
    w["DSTKF en büyük günlük hareket"] = {a: [_b(h.DSTKF[a:b].min() * 100, 1), _b(h.DSTKF[a:b].max() * 100, 1), _b((f.DSTKF[a:b].iloc[-1] / f.DSTKF[a:b].iloc[0] - 1) * 100, 1)] for a, b in (("2025-09-12", "2025-10-31"), ("2026-09-15", "2026-10-30"))}
    w["guncel kapanış"] = {k: f[k]["2026-12-16":].round(2).to_dict() for k in ("HALKB", "ASTOR")}; w["guncel BofA payı %"] = {k: (pay[k]["2026-12-16":] * 100).round(1).rename(lambda t: str(t)[:10]).to_dict() for k in ("HALKB", "ASTOR")}
    for k, v in r.items(): (NOT / f"otopsi_{k}.json").write_text(json.dumps(v, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    return r


if __name__ == "__main__":
    try: sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception: pass
    ap = argparse.ArgumentParser(); ap.add_argument("soru", choices=("d6", "d7", "d9", "otopsi")); ap.add_argument("--veri", action="store_true"); ap.add_argument("--kor", action="store_true"); a = ap.parse_args(); t0 = time.time()
    if a.soru == "otopsi":
        for k, v in otopsi().items():
            for q, z in v.items(): print(k, q, json.dumps(z, ensure_ascii=False, default=str))
        sys.exit()
    r = {"d6": d6, "d7": d7, "d9": d9}[a.soru](a.veri, a.kor); r["sure_sn"] = round(time.time() - t0, 1)
    if a.kor: print("KÖR KOŞU TAMAM (sonuç basılmaz):", a.soru, {k: len(json.dumps(v, ensure_ascii=False, default=str)) for k, v in r.items()}); sys.exit()
    if not a.veri: (NOT / f"sonuc_{a.soru.upper()}.json").write_text(json.dumps(r, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    for k, v in r.items(): print(f"{k}: {json.dumps(v, ensure_ascii=False, default=str)}")
