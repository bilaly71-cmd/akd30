"""F2 - Algo erken binme (03.12.2026, ON_KAYIT aile F2).
Mekanizma: metaemir yururken fiyati iter (kare kok etki); ilk 3-8 dk'da tespit + kurum durunca cik = itmenin kalanini al.
Onceki bulgu (ALGO_RAPOR 15.11): 20 dk'lik gec tespitte hareket penceresinde (+18,9 bp), sonrasi ~0.

ON KAYIT (kosudan once yazildi; sonuca gore degismez)
- Kurumlar: MLB HSY MSA (yabanci), YKR AKM (yerli kurumsal), IYM GRM MDS (perakende agirlikli); BOF/DEU/JPM/CIT/GSI panelde YOK.
  + havuz YAB = MLB+HSY+MSA. Yon onseli: yabanci/kurumsal = akis yonunde; perakende = akis yonu VE ters yon ayri test.
- Tespit (m'de yalniz <=m): son w dk (w 3/5/8) gecerli 1 dk farklarin >= ceil(0,7w)'si ayni isaret, w dakikanin HEPSI gecerli,
  pencere payi = kurum net lot x P[m] / pencere hacmi TL >= esik (%10/%20); yalniz baslangic (m'de var, m-1'de yok).
  Gecerli fark: L[j] ve L[j-1] dolu, j>=601 (acilis seansi farki yok), j ve j-1 "bayat" degil
  (bayat = tum kurum farklari 0 iken hacim artmis: anlik goruntu donmus, sonraki fark iki dakikayi tasir).
- Giris m+1 dk; ayni (hisse, gun, birim) icin acik islem varken yeni giris yok.
- Cikis: s2/s3 = kurumun son s dk akis payi (yonlu) < %2 (durdu/dondu) -> i'de goruldu, i+1'de cik;
  iz = iz suren stop 2xoyn1 (akis cikisi yok); hepsinde guvenlik stopu max(10, 2,5xoyn1) bp (kapanisla), tavan 60 dk, 18:00.
- Kontrol: ikiz = ayni hisse-gun rastgele 5 dakika, ayni yon, ayni sure, ayni stop; gec tespit = w20, >=14/20, %10.
- Aday secimi: kesif (02.11-25.11) varyantlarindan n>=30, gun>=10 olanlar icinde en yuksek gun kumeli t (net, brut-10 bp).
- Kasa 26.11-02.12: YALNIZ aday G1-G6 + G8'i kesifte gecerse, tek bakis.
- Deneme = 9 birim x 3 w x 2 esik x 3 cikis + 3 perakende x 18 ters = 216 (kontroller ve plato komsulari sayilmaz).
"""
from __future__ import annotations

import json
import math
import statistics as st
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sinyal_lab as S  # noqa: E402

KESIF_SON, KASA_ILK = "2026-11-25", "2026-11-26"
KURUMLAR = ("MLB", "HSY", "MSA", "YKR", "AKM", "IYM", "GRM", "MDS")
YAB = ("MLB", "HSY", "MSA")
PERAKENDE = ("IYM", "GRM", "MDS")
WS, ESIKLER, CIKISLAR = (3, 5, 8), (0.10, 0.20), ("s2", "s3", "iz")
DUR_PAY, STOP_K, IZ_K, STOP_TABAN, TAVAN = 0.02, 2.5, 2.0, 10.0, 60
CIKTI = Path("C:/dev/akd30/veri/sinyal_f2.json")
RAPOR = Path("C:/dev/_notlar/akd30/sinyal_0312/F2_RAPOR.md")
# canli varsayilan: ON KAYITLI ana tanim (aday kosudan sonra rapora yazilir; canli etiket ILERI_TEST degilse 'izleme')
CANLI = {"kurumlar": YAB, "w": 5, "esik": 0.10, "s": 3, "ters": ()}


def ihtiyac(w: int) -> int:
    return math.ceil(0.7 * w - 1e-9)


# ---------------------------------------------------------------- gecerli 1 dk farklar
def farklar(L: np.ndarray, H: np.ndarray):
    """F (K,N) 1 dk kurum farki, V (K,N) gecerli mi. Yalniz j ve j-1 kullanir -> m'ye kadar kesilmis diziyle ayni sonuc."""
    K, N = L.shape
    F = np.full((K, N), np.nan)
    F[:, 1:] = L[:, 1:] - L[:, :-1]
    dH = np.full(N, np.nan)
    dH[1:] = H[1:] - H[:-1]
    with np.errstate(invalid="ignore"):
        dolu = ~np.isnan(F).all(axis=0)
        mx = np.nanmax(np.abs(np.where(np.isnan(F), 0, F)), axis=0)
        bayat = dolu & (mx == 0) & (dH > 0)
    onb = np.zeros(N, bool)
    onb[1:] = bayat[:-1]
    V = ~np.isnan(F) & ~bayat[None, :] & ~onb[None, :]
    V[:, :601] = False
    return F, V, int(bayat[600:1081].sum())


def _roll(a: np.ndarray, w: int) -> np.ndarray:
    c = np.concatenate([[0], np.cumsum(a)])
    o = np.zeros(len(a), int)
    o[w - 1:] = c[w:] - c[:-w]
    return o


def kosul(Lk, Fk, Vk, P, H, w, need, esik):
    """+1/-1/0 dizisi: m'de son w dk kosulu (yalniz <=m)."""
    N = len(P)
    val = _roll(Vk.astype(int), w)
    pos = _roll(((Fk > 0) & Vk).astype(int), w)
    neg = _roll(((Fk < 0) & Vk).astype(int), w)
    pay = np.full(N, np.nan)
    a = np.arange(w, N)
    hac = H[a] - H[a - w]
    with np.errstate(invalid="ignore", divide="ignore"):
        pay[a] = np.where(hac > 0, (Lk[a] - Lk[a - w]) * P[a] / hac, np.nan)
    c = np.zeros(N, int)
    tam = val == w
    c[tam & (pos >= need) & (pay >= esik)] = 1
    c[tam & (neg >= need) & (pay <= -esik)] = -1
    return c, pay


def durdu(Lk, Vk, P, H, sg, s):
    """i'de kurumun son s dk yonlu akis payi < DUR_PAY (gecerli pencere) -> True."""
    N = len(P)
    val = _roll(Vk.astype(int), s)
    o = np.zeros(N, bool)
    a = np.arange(s, N)
    hac = H[a] - H[a - s]
    with np.errstate(invalid="ignore", divide="ignore"):
        pay = np.where(hac > 0, sg * (Lk[a] - Lk[a - s]) * P[a] / np.where(hac > 0, hac, 1), 0.0)
    o[a] = (val[a] == s) & (pay < DUR_PAY)
    return o


def oyn1(P, m):
    seg = P[max(S.ACILIS, m - 30): m + 1]
    seg = seg[~np.isnan(seg)]
    return float(1e4 * np.mean(np.abs(np.diff(seg) / seg[:-1]))) if len(seg) > 5 else float("nan")


# ---------------------------------------------------------------- canli
def canli_tespit(sd: dict, m: int, ayar: dict | None = None) -> list[dict]:
    """Canli: karar dakikasi m'de YALNIZ <=m veriyle metaemir baslangici. Giris m+1. Donus: sinyal sozlukleri."""
    a = ayar or CANLI
    L, P, H = np.asarray(sd["L"], float)[:, : m + 1], np.asarray(sd["P"], float)[: m + 1], np.asarray(sd["H"], float)[: m + 1]
    if m + 1 > S.SON_GIRIS or m < 600 + a["w"]:
        return []
    F, V, _ = farklar(L, H)
    out = []
    need = ihtiyac(a["w"])
    for kod in a["kurumlar"]:
        k = sd["ki"].get(kod)
        if k is None:
            continue
        c, pay = kosul(L[k], F[k], V[k], P, H, a["w"], need, a["esik"])
        if c[m] == 0 or c[m - 1] == c[m]:
            continue
        oy = oyn1(P, m)
        if oy != oy:
            continue
        akis_yon = int(c[m])
        yon = -akis_yon if kod in a.get("ters", ()) else akis_yon
        out.append({"hs": sd["hs"], "gun": sd["gun"], "m": m, "saat": f"{m // 60:02d}:{m % 60:02d}", "kurum": kod,
                    "akis_yon": akis_yon, "yon": yon, "sinyal": "ALGO AL" if yon > 0 else "ALGO SAT",
                    "pay": round(float(pay[m]), 3), "w": a["w"], "oyn1": round(oy, 1),
                    "stop_bp": round(max(STOP_TABAN, STOP_K * oy), 1), "giris_dk": m + 1,
                    "cikis": f"{a['s']} dk akis payi < %{int(DUR_PAY * 100)} ya da stop ya da {TAVAN} dk",
                    "etiket": "izleme"})
    return out


# ---------------------------------------------------------------- simulasyon
def sim(sd, m, yon, stop, son, dur=None, iz=None):
    P, X = sd["P"], sd["X"]
    if m + 1 > S.SON_GIRIS:
        return None
    e, xe = P[m + 1], X[m + 1]
    if not e > 0:
        return None
    son = min(son, S.KAPANIS)
    idx = np.arange(m + 2, son + 1)
    r = yon * 1e4 * (P[idx] / e - 1)
    cand = [(son, 3, "zaman")]
    h = np.flatnonzero(r <= -stop)
    if len(h):
        cand.append((int(idx[h[0]]), 0, "stop"))
    if iz:
        en = np.maximum.accumulate(np.maximum(r, 0))
        h = np.flatnonzero((en >= iz) & (r <= en - iz))
        if len(h):
            cand.append((int(idx[h[0]]), 1, "iz"))
    if dur is not None:
        h = np.flatnonzero(dur[m + 1: son])
        if len(h):
            cand.append((m + 2 + int(h[0]), 2, "akis"))
    ci, _, neden = min(cand)
    rr = r[: ci - (m + 2) + 1]
    brut = yon * 1e4 * (P[ci] / e - 1)
    fz = None
    if xe > 0 and X[ci] > 0:
        fz = brut - yon * 1e4 * (X[ci] / xe - 1)
    return {"brut_bp": float(brut), "fazla_bp": None if fz is None else float(fz),
            "mae": float(min(0, rr.min())) if len(rr) else 0.0, "mfe": float(max(0, rr.max())) if len(rr) else 0.0,
            "sure": ci - m - 1, "neden": neden, "ci": ci}


PRE: dict = {}
_DUR: dict = {}
_KOS: dict = {}


def hazirla():
    for key, sd in S.panel().items():
        F, V, nb = farklar(sd["L"].astype(float), sd["H"])
        PRE[key] = (F, V, nb)


def birim(u):
    return YAB if u == "YAB" else (u,)


def _kos(key, sd, k, w, need, esik):
    kk = (key, k, w, need, esik)
    if kk not in _KOS:
        F, V, _ = PRE[key]
        _KOS[kk] = kosul(sd["L"][k].astype(float), F[k], V[k], sd["P"], sd["H"], w, need, esik)
    return _KOS[kk]


def _dur(key, sd, k, sg, s):
    kk = (key, k, sg, s)
    if kk not in _DUR:
        _, V, _ = PRE[key]
        _DUR[kk] = durdu(sd["L"][k].astype(float), V[k], sd["P"], sd["H"], sg, s)
    return _DUR[kk]


def kos(gunsec, u, w, esik, cikis, ters=False, need=None, stopk=STOP_K, izk=IZ_K, s_kay=0, otopsi=False):
    need = need or ihtiyac(w)
    tr = []
    for key, sd in S.panel().items():
        if key[1] not in gunsec:
            continue
        ev = []
        for kod in birim(u):
            k = sd["ki"].get(kod)
            if k is None:
                continue
            c, pay = _kos(key, sd, k, w, need, esik)
            on = (c != 0) & (np.concatenate([[0], c[:-1]]) != c)
            for m in np.flatnonzero(on):
                if 600 + w <= m <= S.SON_GIRIS - 1:
                    ev.append((int(m), kod, k, int(c[m]), float(pay[m])))
        ev.sort()
        mesgul = -1
        for m, kod, k, sg, pay in ev:
            if m < mesgul:
                continue
            oy = oyn1(sd["P"], m)
            if oy != oy:
                continue
            yon = -sg if ters else sg
            stop = max(STOP_TABAN, stopk * oy)
            dur = _dur(key, sd, k, sg, int(cikis[1]) + s_kay) if cikis.startswith("s") else None
            r = sim(sd, m, yon, stop, m + 1 + TAVAN, dur, izk * oy if cikis == "iz" else None)
            if r is None:
                continue
            mesgul = r["ci"]
            r.update({"gun": key[1], "hs": key[0], "m": m, "kurum": kod, "akis": sg, "yon": yon, "pay": pay,
                      "oyn1": oy, "stop": stop})
            if otopsi:
                r.update(otopsi_ozellik(key, sd, k, m, sg, w))
            tr.append(r)
    return tr


def otopsi_ozellik(key, sd, k, m, sg, w):
    """Ex-ante: tespit oncesi akis suresi ve itme; ex-post (YALNIZ otopsi): metaemir sonu, bitmis oran, kalan itme."""
    P = sd["P"]
    d3 = _dur(key, sd, k, sg, 3)
    _, V, _ = PRE[key]
    bas = m - w
    while bas - 1 >= 603 and V[k, bas - 1] and not d3[bas - 1]:
        bas -= 1
    bas = max(600, bas - 2)
    sonr = np.flatnonzero(d3[m + 1: 1081])
    son = m + 1 + int(sonr[0]) if len(sonr) else 1080
    Lf = S._ffill(sd["L"][k].astype(float))
    tot = Lf[son] - Lf[bas]
    return {"once_dk": m - bas, "once_bp": float(sg * 1e4 * (P[m] / P[bas] - 1)),
            "meta_dk": son - bas, "bitmis": float((Lf[m] - Lf[bas]) / tot) if tot and tot == tot else float("nan"),
            "kalan_bp": float(sg * 1e4 * (P[son] / P[m + 1] - 1)), "saat": m // 60}


# ---------------------------------------------------------------- olcu
def oz(tr):
    return {"brut": S.ozet(tr, "brut_bp"), "fazla": S.ozet(tr, "fazla_bp"),
            "sure": round(st.mean([r["sure"] for r in tr]), 1) if tr else None,
            "mae": round(st.mean([r["mae"] for r in tr]), 1) if tr else None,
            "mfe": round(st.mean([r["mfe"] for r in tr]), 1) if tr else None,
            "cikis": {n: sum(r["neden"] == n for r in tr) for n in ("akis", "stop", "iz", "zaman")}}


def ikiz(tr, rng, adet=5):
    """Ayni hisse-gun rastgele dakikada ayni yon/sure/stop -> fark (gun kumeli t)."""
    P = S.panel()
    fark = []
    for r in tr:
        sd = P[(r["hs"], r["gun"])]
        v = []
        for m2 in rng.integers(606, S.SON_GIRIS, adet):
            q = sim(sd, int(m2), r["yon"], r["stop"], int(m2) + 1 + max(1, r["sure"]))
            if q:
                v.append(q["brut_bp"])
        if v:
            fark.append({"gun": r["gun"], "d": r["brut_bp"] - st.mean(v), "ikiz": st.mean(v)})
    t, ng = S.gun_t([f["d"] for f in fark], [f["gun"] for f in fark])
    return {"n": len(fark), "fark_bp": round(st.mean([f["d"] for f in fark]), 1) if fark else None,
            "ikiz_net_bp": round(st.mean([f["ikiz"] for f in fark]) - S.MALIYET, 1) if fark else None,
            "t_gun": round(t, 2) if t == t else None}


def yogunluk(tr):
    by = {}
    for r in tr:
        by[r["hs"]] = by.get(r["hs"], 0) + r["brut_bp"] - S.MALIYET
    top = sorted(by.values(), reverse=True)[:3]
    tot = sum(by.values())
    return round(sum(top) / tot, 2) if tot > 0 else None


def g1_testi(ayar, gunsec, rng, n=400):
    """canli_tespit gelecegi gorur mu: m sonrasi rastgele cop ile doldurulmus sd'de sonuc backtest kosuluyla ayni mi."""
    P = S.panel()
    keys = [k for k in P if k[1] in gunsec]
    uyum = top = olay = 0
    olaylar = []
    for key in keys:
        for kod in ayar["kurumlar"]:
            k = P[key]["ki"].get(kod)
            if k is None:
                continue
            c, _ = _kos(key, P[key], k, ayar["w"], ihtiyac(ayar["w"]), ayar["esik"])
            olaylar += [(key, int(m)) for m in np.flatnonzero((c != 0) & (np.concatenate([[0], c[:-1]]) != c))
                        if 610 <= m < S.SON_GIRIS - 1]
    secim = [olaylar[i] for i in rng.permutation(len(olaylar))[: n // 2]]
    secim += [(keys[rng.integers(len(keys))], int(rng.integers(610, S.SON_GIRIS - 1))) for _ in range(n - len(secim))]
    for key, m in secim:
        sd = P[key]
        cop = dict(sd)
        cop["L"] = sd["L"].astype(float).copy()
        cop["L"][:, m + 1:] = rng.normal(0, 1e7, cop["L"][:, m + 1:].shape)
        cop["P"] = sd["P"].copy()
        cop["P"][m + 1:] = rng.uniform(1, 1e3, len(cop["P"]) - m - 1)
        cop["H"] = sd["H"].copy()
        cop["H"][m + 1:] = 0
        a = {(s["kurum"], s["akis_yon"]) for s in canli_tespit(cop, m, ayar)}
        b = set()
        for kod in ayar["kurumlar"]:
            k = sd["ki"].get(kod)
            if k is None:
                continue
            c, _ = _kos(key, sd, k, ayar["w"], ihtiyac(ayar["w"]), ayar["esik"])
            if c[m] != 0 and c[m - 1] != c[m] and oyn1(sd["P"], m) == oyn1(sd["P"], m):
                b.add((kod, int(c[m])))
        top += 1
        uyum += a == b
        olay += len(b)
    return {"ornek": top, "uyum": uyum, "olayli": olay, "gecti": uyum == top}


def satir(ad, o, ik=None):
    b, f = o["brut"], o["fazla"]
    if b.get("n", 0) < 5:
        return f"| {ad} | {b.get('n', 0)} | | | | | | | | | | |"
    return (f"| {ad} | {b['n']} | {b['gun']} | {b['net_bp']} | {b['t_gun']} | {b['isabet']} | {b['pf']} | {b['y1']} / {b['y2']} "
            f"| {b['stres_bp']} | {f.get('net_bp')} | {o['sure']} | {o['mae']} / {o['mfe']} | "
            f"{'' if not ik else str(ik['fark_bp']) + ' (t ' + str(ik['t_gun']) + ')'} |")


BASLIK = ("| varyant | n | gün | net bp | t_gün | isabet % | PF | y1 / y2 | stres | fazla net | süre dk | MAE / MFE | ikiz farkı (t) |\n"
          "|---|---|---|---|---|---|---|---|---|---|---|---|---|")


def ana():
    t0 = time.time()
    rng = np.random.default_rng(3122026)
    hazirla()
    gun = S.gunler()
    kesif = {g for g in gun if g <= KESIF_SON}
    kasa = {g for g in gun if g >= KASA_ILK}
    bayat = sum(v[2] for v in PRE.values())
    sonuc, var = {}, []
    units = list(KURUMLAR) + ["YAB"]
    for u in units:
        for w in WS:
            for es in ESIKLER:
                for c in CIKISLAR:
                    for ters in ((False, True) if u in PERAKENDE else (False,)):
                        ad = f"{u}{'-TERS' if ters else ''} w{w} %{int(es * 100)} {c}"
                        o = oz(kos(kesif, u, w, es, c, ters))
                        sonuc[ad] = o
                        var.append((ad, u, w, es, c, ters))
    deneme = len(var)
    kt = S.kapi_t(deneme)
    uygun = [v for v in var if sonuc[v[0]]["brut"].get("n", 0) >= 30 and sonuc[v[0]]["brut"].get("gun", 0) >= 10
             and sonuc[v[0]]["brut"].get("t_gun") is not None]
    sira = sorted(uygun, key=lambda v: -sonuc[v[0]]["brut"]["t_gun"])
    aday = sira[0]
    ad, u, w, es, c, ters = aday
    tr = kos(kesif, u, w, es, c, ters, otopsi=True)
    o = sonuc[ad]
    ik = ikiz(tr, rng)
    ust_ik = {v[0]: ikiz(kos(kesif, *v[1:]), rng) for v in sira[1:6]}
    # gec tespit (ALGO_RAPOR tanimi) ayni birim/cikis + tum kurumlar s3
    gec = {f"GEC {u}{'-TERS' if ters else ''} w20 {c}": oz(kos(kesif, u, 20, 0.10, c, ters, need=14))}
    for uu in units:
        gec[f"GEC {uu} w20 s3"] = oz(kos(kesif, uu, 20, 0.10, "s3", need=14))
    # plato
    komsu = {}
    for wk in sorted({max(2, round(w * 0.75)), round(w * 1.25)} - {w}):
        komsu[f"w{wk}"] = oz(kos(kesif, u, wk, es, c, ters))
    for ek in (es * 0.75, es * 1.25):
        komsu[f"esik%{ek * 100:.1f}"] = oz(kos(kesif, u, w, ek, c, ters))
    if c.startswith("s"):
        for sk in (-1, 1):
            komsu[f"s{int(c[1]) + sk}"] = oz(kos(kesif, u, w, es, c, ters, s_kay=sk))
    else:
        for ik_ in (IZ_K * 0.75, IZ_K * 1.25):
            komsu[f"iz{ik_}"] = oz(kos(kesif, u, w, es, c, ters, izk=ik_))
    for sk in (STOP_K * 0.75, STOP_K * 1.25):
        komsu[f"stop{sk}"] = oz(kos(kesif, u, w, es, c, ters, stopk=sk))
    ayar = {"kurumlar": birim(u), "w": w, "esik": es, "s": int(c[1]) if c.startswith("s") else 3,
            "ters": birim(u) if ters else ()}
    g1 = g1_testi(ayar, kesif, rng)
    b = o["brut"]
    yog = yogunluk(tr)
    kapi = {
        "G1 gelecek görme yok (canli_tespit = backtest, m sonrası çöp)": g1["gecti"],
        "G2 ikiz farkı > 0 ve t ≥ 2": bool(ik["fark_bp"] and ik["fark_bp"] > 0 and (ik["t_gun"] or 0) >= 2),
        f"G3 t_gün ≥ {kt:.2f}, n ≥ 30, gün ≥ 10": bool(b["t_gun"] >= kt and b["n"] >= 30 and b["gun"] >= 10),
        "G4 net > 0 ve stres ≥ 0": bool(b["net_bp"] > 0 and b["stres_bp"] >= 0),
        "G5 deneme yazıldı": True,
        "G6 iki yarı > 0, ilk 3 hisse < %50, fazla > 0": bool((b["y1"] or 0) > 0 and (b["y2"] or 0) > 0 and yog is not None
                                                              and yog < 0.5 and (o["fazla"].get("net_bp") or -1) > 0),
        "G8 plato (komşuların hepsi net > 0)": all(v["brut"].get("net_bp", -1) > 0 for v in komsu.values()),
    }
    ilk_x = next((k for k, v in kapi.items() if not v), None)
    kasa_o = None
    if ilk_x is None:
        kasa_o = oz(kos(kasa, u, w, es, c, ters))
        kapi["G7 kasa net > 0 ve fazla > 0"] = bool(kasa_o["brut"].get("net_bp", -1) > 0
                                                    and (kasa_o["fazla"].get("net_bp") or -1) > 0)
    hukum = ("ILERI_TEST" if all(kapi.values()) else
             "RED" if (b["net_bp"] <= 0 or (ik["fark_bp"] or 0) <= 0 or (kasa_o and not kapi.get("G7 kasa net > 0 ve fazla > 0")))
             else "BELIRSIZ")
    # kirilimlar
    saat = {}
    for h in range(10, 18):
        x = [r for r in tr if r["m"] // 60 == h]
        saat[h] = S.ozet(x, "brut_bp")
    kurum_en = {}
    for v in var:
        kk = v[1] + ("-TERS" if v[5] else "")
        bb = sonuc[v[0]]["brut"]
        if bb.get("t_gun") is None:
            continue
        if kk not in kurum_en or bb["t_gun"] > sonuc[kurum_en[kk]]["brut"]["t_gun"]:
            kurum_en[kk] = v[0]
    # otopsi
    alan = ("once_dk", "once_bp", "meta_dk", "bitmis", "kalan_bp", "oyn1", "pay", "sure", "mfe", "mae")
    kaz = [r for r in tr if r["brut_bp"] - S.MALIYET > 0]
    kay = [r for r in tr if r["brut_bp"] - S.MALIYET <= 0]

    def med(x, a):
        z = [r[a] for r in x if r[a] == r[a]]
        return round(st.median(z), 2) if z else None

    def rkor(a):
        z = [(r[a], r["brut_bp"]) for r in tr if r[a] == r[a]]
        if len(z) < 10:
            return None
        x = np.argsort(np.argsort([q[0] for q in z])); y = np.argsort(np.argsort([q[1] for q in z]))
        return round(float(np.corrcoef(x, y)[0, 1]), 3)
    otop = {a: {"kazanan": med(kaz, a), "kaybeden": med(kay, a), "spearman_net": rkor(a)} for a in alan}
    # bitmis orana gore kova
    kova = {}
    for lo, hi in ((-9, 0.25), (0.25, 0.5), (0.5, 0.75), (0.75, 9)):
        x = [r for r in tr if lo <= r["bitmis"] < hi]
        kova[f"{lo}-{hi}"] = S.ozet(x, "brut_bp")
    netler = [sonuc[v[0]]["brut"].get("net_bp") for v in var if sonuc[v[0]]["brut"].get("net_bp") is not None]
    dagilim = {"varyant": len(netler), "net_arti": sum(x > 0 for x in netler), "brut_arti": sum(x > -S.MALIYET for x in netler),
               "net_max": max(netler), "net_medyan": round(st.median(netler), 1)}
    out = {"tarih": "2026-12-03", "deneme": deneme, "dagilim": dagilim, "kapi_t": round(kt, 3), "bayat_dk": bayat,
           "kesif": sorted(kesif), "kasa": sorted(kasa), "aday": ad, "aday_ozet": o, "ikiz": ik, "ust5_ikiz": ust_ik,
           "gec": gec, "plato": komsu, "g1": g1, "yogunluk_ilk3": yog, "kapi": kapi, "ilk_x": ilk_x,
           "kasa_ozet": kasa_o, "hukum": hukum, "saat": saat, "kurum_en": kurum_en, "otopsi": otop,
           "bitmis_kova": kova, "varyantlar": sonuc, "sira_ilk15": [v[0] for v in sira[:15]], "sure_sn": round(time.time() - t0)}
    CIKTI.write_text(json.dumps(out, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    rapor(out, sira, sonuc, ust_ik, ik)
    print(f"deneme {deneme} kapi_t {kt:.2f} bayat_dk {bayat} | aday {ad} | hukum {hukum} | ilk_x {ilk_x} | {out['sure_sn']} sn")
    print(BASLIK.splitlines()[0])
    for v in sira[:8]:
        print(satir(v[0], sonuc[v[0]], ik if v[0] == ad else ust_ik.get(v[0])))
    print("ikiz", ik, "| G1", g1, "| yog", yog)
    for k_, v in kapi.items():
        print(("OK " if v else "X  ") + k_)
    for k_, v in gec.items():
        if k_.startswith(f"GEC {u}"):
            print(satir(k_, v))
    print("plato", {k_: v["brut"].get("net_bp") for k_, v in komsu.items()})
    print("dagilim", dagilim)
    print("kasa", None if not kasa_o else kasa_o["brut"], None if not kasa_o else kasa_o["fazla"].get("net_bp"))
    print("otopsi", json.dumps(otop, ensure_ascii=False))
    print("bitmis_kova", {k_: (v.get("n"), v.get("net_bp"), v.get("t_gun")) for k_, v in kova.items()})


def rapor(out, sira, sonuc, ust_ik, ik):
    eski = RAPOR.read_text(encoding="utf-8") if RAPOR.exists() else ""
    el = eski.split("<!-- EL -->", 1)[1] if "<!-- EL -->" in eski else "\n## Yorum, otopsi okuması ve hüküm\n(doldurulacak)\n"
    L = ["# F2 — Algo erken binme: RAPOR (otomatik bölüm `sinyal_f2.py`, 03.12.2026)", "",
         f"Kod `C:/dev/akd30/araclar/sinyal_f2.py` · JSON `C:/dev/akd30/veri/sinyal_f2.json` · ön kayıt betik başlığında + `ON_KAYIT.md` F2.",
         f"Keşif {out['kesif'][0]}..{out['kesif'][-1]} ({len(out['kesif'])} gün) · kasa {out['kasa'][0]}..{out['kasa'][-1]} · "
         f"**deneme {out['deneme']}**, kapı t {out['kapi_t']} · bayat (donmuş) dakika {out['bayat_dk']} (dışlandı).",
         f"Net = brüt − 10 bp; stres = brüt − 20 bp; fazla = XU030'a göre, net. **Aday: `{out['aday']}` → hüküm {out['hukum']}**"
         f" (ilk ✗: {out['ilk_x'] or 'yok'}).",
         f"Varyant dağılımı (keşif): {json.dumps(out['dagilim'], ensure_ascii=False)} (brut_arti = brüt > 0, maliyet öncesi).", "",
         "## 1. Varyant tablosu (keşif; t sırası ilk 15)", BASLIK]
    for v in sira[:15]:
        L.append(satir(v[0], sonuc[v[0]], ik if v[0] == out["aday"] else ust_ik.get(v[0])))
    L += ["", "## 2. Kurum başına en iyi varyant (keşif)", BASLIK]
    for k, a in sorted(out["kurum_en"].items()):
        L.append(satir(f"{k}: {a}", sonuc[a]))
    L += ["", "## 3. Geç tespit (≥20 dk, ALGO_RAPOR tanımı) kıyası (keşif)", BASLIK]
    for k, v in out["gec"].items():
        L.append(satir(k, v))
    L += ["", "## 4. Kapı", "| kapı | sonuç |", "|---|---|"]
    for k, v in out["kapi"].items():
        L.append(f"| {k} | {'✓' if v else '✗'} |")
    L += [f"", f"G1 testi: {out['g1']} · ikiz: {out['ikiz']} · ilk 3 hisse payı: {out['yogunluk_ilk3']}",
          f"Plato (net bp): {json.dumps({k: v['brut'].get('net_bp') for k, v in out['plato'].items()}, ensure_ascii=False)}",
          f"Kasa: {'AÇILMADI (keşifte kapı düştü; mühür korunuyor)' if not out['kasa_ozet'] else json.dumps(out['kasa_ozet']['brut'], ensure_ascii=False) + ' fazla net ' + str(out['kasa_ozet']['fazla'].get('net_bp'))}",
          "", "## 5. Saat kırılımı (aday, keşif, net bp)", "| saat | n | gün | net | t_gün |", "|---|---|---|---|---|"]
    for h, v in out["saat"].items():
        L.append(f"| {h}:00 | {v.get('n')} | {v.get('gun', '')} | {v.get('net_bp', '')} | {v.get('t_gun', '')} |")
    L += ["", "## 6. Otopsi (aday; medyan kazanan / kaybeden; Spearman ρ özellik↔brüt)",
          "| özellik | kazanan | kaybeden | ρ |", "|---|---|---|---|"]
    ack = {"once_dk": "tespit öncesi akış süresi dk", "once_bp": "tespit öncesi itme bp (akış yönü)",
           "meta_dk": "metaemir toplam süre dk (ex-post)", "bitmis": "tespitte akışın bitmiş oranı (ex-post)",
           "kalan_bp": "tespit→metaemir sonu itme bp (ex-post)", "oyn1": "oyn1 bp", "pay": "tespit payı",
           "sure": "işlem süresi dk", "mfe": "MFE bp", "mae": "MAE bp"}
    for k, v in out["otopsi"].items():
        L.append(f"| {ack[k]} | {v['kazanan']} | {v['kaybeden']} | {v['spearman_net']} |")
    L += ["", "Bitmiş orana göre (ex-post kova, yalnız otopsi): " + json.dumps(
        {k: (v.get("n"), v.get("net_bp"), v.get("t_gun")) for k, v in out["bitmis_kova"].items()}, ensure_ascii=False), "",
          "<!-- EL -->"]
    RAPOR.write_text("\n".join(L) + el, encoding="utf-8")


if __name__ == "__main__":
    ana()
