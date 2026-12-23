"""AKD30-D2312 günlük ölçümler (program 4x15): D14 boy kuralı · D13 tek günlük vurguncu · D12 maliyet altı · D15 koşullu ilişki.
Salt okur, canlı zincire bağlı değil. Ön kayıtlar: C:/dev/_notlar/akd30/uygulama_D2312/ON_KAYIT_D1x.md; mühürsüz ön kayıtla koşmaz.
Zaman: karar yalnız D kapanışında bilinenle, giriş D+1 açılış. Göreli getiri = hisse − eşit ağırlıklı evren (gün gün); takvim portföyünde her gün bir kez sayılır.
Kullanım: python olcu_d2312_gunluk.py d14|d13|d12|d15   → uygulama_D2312/sonuc_D1x.json"""
from __future__ import annotations

import hashlib
import json
import math
import sys
import time
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import birlesik_sinama as BS

warnings.filterwarnings("ignore", category=RuntimeWarning)
NOT = Path("C:/dev/_notlar/akd30/uygulama_D2312")
MUHUR = Path("C:/dev/_notlar/akd30/ON_KAYIT_MUHUR.txt")
HAK = Path(__file__).resolve().parents[1] / "veri/d18_hak.json"
DONEM = {"kesif": ("ana", "2024-10-07", "2026-05-29"), "sinama1": ("ana", "2026-06-01", None), "sinama2": ("dis", "2025-10-06", None)}
HARIC = pd.Timestamp("2026-11-17")                       # akış günü (proje kararı)
MAL, STRES, TOHUM, KAPI = .0010, .0020, 2312, 2.4
KAT, PAY = 1.80, .080                                    # D13: keşif dağılımı (kendi 60 gününe oran %90 dilimi; pay %75 dilimi)
T0, TABAN, TAVAN, BLOK = .0329, .5, 2.0, 10              # D14: keşif ortanca 20g aralık; boy sınırı; blok gün


# ------------------------------------------------------------------ yardımcılar
def kay(X, n=1):
    o = np.full(np.shape(X), np.nan); o[n:] = X[:-n]
    return o


def dilim(X, kenar):
    return np.where(np.isfinite(X), np.digitize(np.nan_to_num(X), kenar), -1)


def sinir(v, bas, son):
    D = v["D"]; return int(D.searchsorted(pd.Timestamp(bas))), len(D) - 1 if son is None else int(D.searchsorted(pd.Timestamp(son), side="right")) - 1


def donem(v, bas, son, N=0):
    """Satır maskesi: D dönem içinde ve çıkış (D+N) dönem bitmeden."""
    i0, i1 = sinir(v, bas, son); i = np.arange(len(v["D"])); return (i >= i0) & (i + N <= i1)


def evren_ort(X, ev):
    m = np.isfinite(X) & ev; s = m.sum(1); return np.where(s >= 10, np.where(m, X, 0).sum(1) / np.maximum(s, 1), np.nan)


def bp(x, k=1): return round(float(x) * 1e4, k)
def tist(x): return float(x.mean() / x.std(ddof=1) * math.sqrt(len(x))) if len(x) > 2 and x.std(ddof=1) > 0 else 0.0


def welch(a, b):
    return float((a.mean() - b.mean()) / math.sqrt(a.var(ddof=1) / len(a) + b.var(ddof=1) / len(b))) if min(len(a), len(b)) > 2 else 0.0


# ------------------------------------------------------------------ veri
def kur(D, S, o, h, l, c, xc, akd, hak=None):
    """Ham girdilerden gün × hisse (× kurum) dizileri. akd: tarih hisse kurum net_lot maliyet islem_tl. net TL = net lot × net maliyet (ham)."""
    D = pd.DatetimeIndex(D); n, H = len(D), len(S); a = akd[akd.hisse.isin(S) & akd.tarih.isin(D)]; K = sorted(a.kurum.unique())
    ix = (D.get_indexer(a.tarih), pd.Index(S).get_indexer(a.hisse), pd.Index(K).get_indexer(a.kurum)); lot = a.net_lot.fillna(0).values
    LT, TL, ciro = np.zeros((n, H, len(K))), np.zeros((n, H, len(K))), np.zeros((n, H))
    np.add.at(LT, ix, lot); np.add.at(TL, ix, lot * a.maliyet.fillna(0).values); np.add.at(ciro, ix[:2], a.islem_tl.fillna(0).values / 2); ciro[ciro <= 0] = np.nan
    med = a[a.maliyet > 0].groupby(["tarih", "hisse"]).maliyet.median().unstack("hisse").reindex(index=D, columns=S).values.astype(float)
    ciro0 = ciro.copy(); j = D == HARIC; TL[j] = 0; LT[j] = 0; ciro[j] = np.nan
    return hazirla({"D": D, "S": list(S), "K": K, "o": o, "h": h, "l": l, "c": c, "xc": xc, "TL": TL, "LT": LT, "ciro": ciro, "ciro0": ciro0, "med": med,
                    "hak": np.zeros((n, H), bool) if hak is None else hak})


def hazirla(v):
    """Türetilenler. sup = hak günü ya da |günlük getiri| > %10,5 (limit dışı = veri/hak): o günün kapanış→kapanış getirisi kullanılmaz."""
    o, c = v["o"], v["c"]; g = c / kay(c) - 1; v["sup"] = v["hak"] | (np.abs(np.nan_to_num(g)) > .105); ev = np.isfinite(c); v["var"] = np.isfinite(v["ciro"])
    v["g1"] = np.where(v["sup"], np.nan, g); v["acik"] = c / o - 1; v["pz"] = evren_ort(v["g1"], ev)
    v["rc"] = v["g1"] - v["pz"][:, None]; v["ro"] = v["acik"] - evren_ort(v["acik"], ev)[:, None]
    gc = np.where(v["sup"], np.nan, o / kay(c) - 1); v["gece"] = gc - evren_ort(gc, ev)[:, None]
    lr = np.log(v["h"] / v["l"]); lr = np.where((lr > 0) & (lr < .25), lr, np.nan); v["r20"] = pd.DataFrame(lr).rolling(20, min_periods=15).mean().values
    return v


def veri(ev):
    import sinyal_f4 as F
    p = BS.paket(ev); S = list(p["S"]); akd, _ = F._akd()
    if ev == "dis": a, _ = F.KI.BG.yukle(); akd = BS._akd_tl(a[a.hisse.isin(S)])
    D = pd.DatetimeIndex(p["D"]); hak = np.zeros((len(D), len(S)), bool)
    for s in json.loads(HAK.read_text(encoding="utf-8"))["satir"]:
        i = D.searchsorted(pd.Timestamp(s["t"]))
        if s["k"] in S and i < len(D) and pd.Timestamp(s["t"]) >= D[0]: hak[i, S.index(s["k"])] = True
    v = kur(D, S, *(p[k].values.astype(float) for k in "ohlc"), p["xu_tam"].c, akd, hak); v["p"] = p
    return v


# ------------------------------------------------------------------ olay ölçüsü (D12, D13, D15)
def ileri(v, N):
    """[N, gün, hisse] olay gününe hizalı göreli günlük getiri; [0] = D+1 açılış→kapanış, sonrası kapanış→kapanış."""
    X = np.full((N,) + v["ro"].shape, np.nan); X[0, :-1] = v["ro"][1:]
    for j in range(1, N): X[j, :-(j + 1)] = v["rc"][j + 1:]
    return X


def hucre_fark(E, Kt, hc, X, m, yon=1, en_az=5):
    """Olay − aynı hücredeki kontrol satırlarının ortalaması. Döner: olay (gün, hisse), olay toplam farkı, takvim-gün serisi (gün başına bir gözlem)."""
    N, n, _ = X.shape; fin = np.isfinite(X).all(0) & (hc >= 0) & m[:, None]; hz = np.where(hc >= 0, hc, 0); q = int(hz.max()) + 1
    k = Kt & fin; say = np.bincount(hz[k], minlength=q); ort = np.stack([np.bincount(hz[k], X[j][k], minlength=q) for j in range(N)]) / np.maximum(say, 1)
    d, h = np.where(E & fin & (say[hz] >= en_az)); f = yon * (X[:, d, h] - ort[:, hz[d, h]])
    t = (d[None] + 1 + np.arange(N)[:, None]).ravel(); ad = np.bincount(t, minlength=n + N + 1); g = np.bincount(t, f.ravel(), minlength=n + N + 1)
    return d, h, f.sum(0), g[ad > 0] / ad[ad > 0]


def calis(E, Kt, hc, X, m, yon, perm=0, rng=None, en_az=5):
    """Özet + (gün, hisse, fark). p: olay ve kontrol etiketleri birlikte dönem içinde dairesel kaydırılır (kümelenme ve hücre hatası korunur), tek yönlü."""
    N = X.shape[0]; d, h, f, g = hucre_fark(E, Kt, hc, X, m, yon, en_az)
    if len(f) < 10: return {"n": int(len(f)), "net_bp": 0.0, "t_net": 0.0}, (d, h, f)
    r = {"n": int(len(f)), "gun": int(len(np.unique(d))), "brut_bp": bp(f.mean()), "net_bp": bp(f.mean() - MAL), "stres_bp": bp(f.mean() - STRES), "ortanca_net_bp": bp(np.median(f) - MAL),
         "isabet": round(float((f > MAL).mean()) * 100, 1), "t_brut": round(tist(g), 2), "t_net": round(tist(g - MAL / N), 2)}
    if perm:
        ix = np.flatnonzero(m); ts = []
        for q in rng.integers(10, len(ix) - 10, perm):
            E2, K2 = np.zeros_like(E), np.zeros_like(Kt); E2[ix], K2[ix] = np.roll(E[ix], q, 0), np.roll(Kt[ix], q, 0); ts.append(tist(hucre_fark(E2, K2, hc, X, m, yon, en_az)[3]))
        r["p"] = round(float((1 + (np.array(ts) >= tist(g)).sum()) / (perm + 1)), 4)
    return r, (d, h, f)


def hukum(k, s1, s2):
    """Ortak kapı: keşif t ≥ 2,4 ve p ≤ 0,02, iki sınamada net > 0. RED: keşif ya da Sınama-1 net ≤ 0. n < 30 → BELIRSIZ."""
    if min(k.get("n", 0), s1.get("n", 0)) < 30: return "BELIRSIZ"
    if k["net_bp"] <= 0 or s1["net_bp"] <= 0: return "RED"
    return "ILERI_TEST" if k["t_net"] >= KAPI and k.get("p", 1) <= .02 and s2.get("n", 0) >= 30 and s2["net_bp"] > 0 else "BELIRSIZ"


def otopsi(v, d, h, f, N, yon, ek):
    """Kazanan/kaybeden: ortak özellik ortancaları, MFE/MAE, likidite tercili, ay, hisse yoğunluğu."""
    if len(f) < 10: return {}
    net = f - MAL; kz = net > 0; o = v["o"][d + 1, h]; up = np.max([v["h"][d + j, h] for j in range(1, N + 1)], 0) / o - 1; dn = 1 - np.min([v["l"][d + j, h] for j in range(1, N + 1)], 0) / o
    oz = {"mfe": up if yon > 0 else dn, "mae": dn if yon > 0 else up, "gun_getirisi": v["g1"][d, h], "gece_boslugu": v["gece"][d + 1, h], "aralik20": v["r20"][d, h], **{k: x[d, h] for k, x in ek.items()}}
    r = {k: [round(float(np.nanmedian(x[kz])), 4), round(float(np.nanmedian(x[~kz])), 4)] for k, x in oz.items()}
    lik = np.nanmedian(v["ciro"], 0); tr = np.digitize(lik, np.nanquantile(lik, [1 / 3, 2 / 3]))[h]; r["likidite_tercil_net"] = [[int((tr == i).sum()), bp(net[tr == i].mean()) if (tr == i).any() else None] for i in range(3)]
    ay = v["D"][d].strftime("%Y-%m").values; r["ay_net"] = {a: [int((ay == a).sum()), bp(net[ay == a].mean(), 0)] for a in np.unique(ay)}
    s = pd.Series(net).groupby(np.array(v["S"])[h]).sum().sort_values(); r["hisse_uc"] = {k: bp(x, 0) for k, x in pd.concat([s.iloc[:3], s.iloc[-3:]]).items()}; r["arti_hisse"] = f"{int((s > 0).sum())}/{len(s)}"
    return r


# ------------------------------------------------------------------ D13 tek günlük vurguncu
def d13_olay(v):
    """Birinci net alıcının ciro payı ≥ PAY ve hissenin kendi önceki 60 günlük ortalamasının ≥ KAT katı (büyüklük etkisi burada elenir)."""
    pay = np.where(v["var"], v["TL"].max(2) / v["ciro"], np.nan); tb = pd.DataFrame(pay).shift().rolling(60, min_periods=40).mean().values; gec = np.isfinite(pay) & np.isfinite(tb)
    return {"E": gec & (pay >= PAY) & (pay / tb >= KAT), "gec": gec, "kb": v["TL"].argmax(2), "pay": pay, "orn": pay / tb}


def donme(v, o, m):
    """Birinci alıcı ertesi gün net satıcı mı? Taban: aynı kurumun yoğunlaşmasız birinci alıcı günleri (≥20 gözlem; yoksa genel)."""
    q = o["gec"].copy(); q[:-1] &= v["var"][1:]; q[-1] = False; d, h = np.where(q & m[:, None]); k = o["kb"][d, h]; e = o["E"][d, h]; bug, yar = v["TL"][d, h, k], v["TL"][np.minimum(d + 1, len(v["D"]) - 1), h, k]
    y = (yar < 0).astype(float); nk = len(v["K"]); s, z = np.bincount(k[~e], minlength=nk), np.bincount(k[~e], y[~e], minlength=nk); tb = np.where(s >= 20, z / np.maximum(s, 1), y[~e].mean())
    f = y[e] - tb[k[e]]; g = pd.Series(f).groupby(d[e]).mean().values; L = {}
    for i in np.unique(k[e]):
        j = e & (k == i)
        if j.sum() >= 15: L[v["K"][i]] = [int(j.sum()), round(float(y[j].mean()) * 100, 1), round(float(tb[i]) * 100, 1), round(float(np.median(-yar[j] / bug[j])), 2)]
    return {"n": int(e.sum()), "donen_%": round(float(y[e].mean()) * 100, 1), "taban_%": round(float(tb[k[e]].mean()) * 100, 1), "fark_puan": round(float(f.mean()) * 100, 1), "t": round(tist(g), 2),
            "iade_orani_ortanca": round(float(np.median(-yar[e] / bug[e])), 3), "donenlerde_iade": round(float(np.median((-yar / bug)[e & (y > 0)])), 2), "kurum": dict(sorted(L.items(), key=lambda x: -x[1][1]))}


def d13_hucre(v, kenar): b = dilim(v["rc"], kenar); return np.where(b >= 0, np.arange(b.shape[1])[None] * 10 + b, -1)


def kos_d13(V, perm=500):
    ka = V["ana"]; mk = donem(ka, *DONEM["kesif"][1:]); kenar = np.nanquantile(ka["rc"][mk], np.arange(.1, 1, .1)); r = {"kenar": kenar.round(4).tolist()}; rng = np.random.default_rng(TOHUM)
    for ad, (ev, b, s) in DONEM.items():
        v = V[ev]; o = d13_olay(v); hc = d13_hucre(v, kenar); Kt = o["gec"] & ~o["E"]; mlb = np.array(v["K"])[o["kb"]] == "MLB"; z = {"donme": donme(v, o, donem(v, b, s, 1))}
        for N in (1, 3):
            X, m = ileri(v, N), donem(v, b, s, N); E = BS.olay_sec(o["E"], N)
            for g, M in (("hepsi", E), ("bofa", E & mlb), ("diger", E & ~mlb)):
                z[f"{N}g_{g}"], (d, h, f) = calis(M, Kt, hc, X, m, -1, perm if g == "hepsi" or N == 1 else 0, rng)
                if N == 1 and g == "hepsi":
                    z["otopsi"] = otopsi(v, d, h, f, 1, -1, {"pay": o["pay"], "kat": o["orn"]}); yar = v["TL"][d + 1, h, o["kb"][d, h]] < 0
                    z["ertesi_gun_brut_donen/donmeyen"] = [bp(f[yar].mean()), bp(f[~yar].mean())] if yar.any() and (~yar).any() else None
                    gc = np.full((1,) + v["gece"].shape, np.nan); gc[0, :-1] = v["gece"][1:]; q = calis(M, Kt, hc, gc, m, 1)[0]; z["kacan_gece_boslugu"] = {k: q.get(k) for k in ("n", "brut_bp", "t_brut")}
        r[ad] = z
    r["hukum"] = {f"{N}g_{g}": hukum(*(r[a][f"{N}g_{g}"] for a in DONEM)) for N in (1, 3) for g in ("hepsi", "bofa", "diger")}
    return r


# ------------------------------------------------------------------ D12 maliyet altı
def d12_olay(v, W=10):
    """M = önceki W günün (D−W..D−1) en büyük net alıcısının net maliyeti (düzeltilmiş fiyat). Olay: dünkü kapanış ≥ M, bugünkü < M. Bekçiler sitedeki maliyet_hesap ile aynı."""
    c = v["c"]; typ = (v["h"] + v["l"] + c) / 3; f = v["med"] / typ; f = np.where(np.isfinite(f) & (np.abs(f - 1) > .05), f, 1.0); LA = v["LT"] * f[:, :, None]
    def pen(X):
        s = np.concatenate([np.zeros((1,) + X.shape[1:]), np.cumsum(X, 0)]); o = np.full(X.shape, np.nan); o[W:] = s[W:-1] - s[:-W - 1]; return o
    T, L, A = pen(v["TL"]), pen(LA), pen(np.abs(LA)); b = np.nan_to_num(T, nan=-np.inf).argmax(2); al = lambda X: np.take_along_axis(X, b[:, :, None], 2)[:, :, 0]; t, l, a = al(T), al(L), al(A)
    R = pd.DataFrame(c).shift().rolling(W, min_periods=W - 1); lo, hi = R.min().values, R.max().values
    M = np.where((pen(v["var"].astype(float)) >= W - 1) & (t > 0) & (l > 0) & (l >= .2 * a), t / np.where(l > 0, l, 1), np.nan); M = np.where((M >= .95 * lo) & (M <= 1.05 * hi), M, np.nan)
    tmz = pd.DataFrame(v["sup"].astype(float)).rolling(W, min_periods=1).sum().values == 0; dun = kay(c); ci = np.nan_to_num(v["ciro0"]); V = pen(ci) / pen(np.nan_to_num(ci / typ))
    g10 = np.where(tmz, c / kay(c, W) - 1, np.nan); g10 = g10 - evren_ort(g10, np.isfinite(c))[:, None]
    return {"M": M, "b": b, "E": tmz & (dun >= M) & (c < M), "ust": tmz & (c >= M), "EV": tmz & (dun >= V) & (c < V) & np.isfinite(M), "ustV": tmz & (c >= V) & np.isfinite(M), "g10": g10,
            "alici_payi": t / pen(ci), "uzaklik": c / M - 1, "alici_bugun": np.where(v["var"], al(v["TL"]) / v["ciro"], np.nan)}


def kos_d12(V, perm=500):
    ka = V["ana"]; mk = donem(ka, *DONEM["kesif"][1:]); o = d12_olay(ka); q = lambda X, k: np.nanquantile(X[mk], np.arange(1, k) / k); k10, k5, k3 = q(o["g10"], 10), q(o["g10"], 5), q(ka["rc"], 3)
    r = {"kenar10": k10.round(4).tolist()}; rng = np.random.default_rng(TOHUM)
    for ad, (ev, b, s) in DONEM.items():
        v = V[ev]; o = d12_olay(v); h1 = dilim(o["g10"], k10); a5, a3 = dilim(o["g10"], k5), dilim(v["rc"], k3); h2 = np.where((a5 >= 0) & (a3 >= 0), a5 * 3 + a3, -1); z = {}
        for N in (5, 1):
            X, m = ileri(v, N), donem(v, b, s, N); E = BS.olay_sec(o["E"], N); z[f"{N}g"], (d, h, f) = calis(E, o["ust"], h1, X, m, 1, perm, rng)
            if N == 5: z["otopsi"] = otopsi(v, d, h, f, 5, 1, {k: o[k] for k in ("g10", "alici_payi", "uzaklik", "alici_bugun")})
            z[f"{N}g_cift_eslesme"] = calis(E, o["ust"], h2, X, m, 1)[0]; Xh = X - np.nanmean(np.where((m[:, None] & (o["ust"] | o["E"]))[None], X, np.nan), 1, keepdims=True); z[f"{N}g_hisse_etkisi_cikmis"] = calis(E, o["ust"], h1, Xh, m, 1)[0]
            z[f"{N}g_plasebo_vwap"] = calis(BS.olay_sec(o["EV"], N), o["ustV"], h1, X, m, 1)[0]
        z["vwap_ortusme_%"] = round(float((o["EV"] & o["E"])[m].sum() / max(1, o["E"][m].sum())) * 100, 1); r[ad] = z
    r["hukum"] = {k: hukum(*(r[a][k] for a in DONEM)) for k in ("5g", "1g")}
    if r["hukum"]["5g"] == "ILERI_TEST" and min(r["kesif"]["5g_cift_eslesme"]["net_bp"], r["kesif"]["5g_hisse_etkisi_cikmis"]["net_bp"]) <= 0: r["hukum"]["5g"] = "BELIRSIZ"
    return r


# ------------------------------------------------------------------ D14 boy kuralı
def boy(v): return np.clip(T0 / v["r20"], TABAN, TAVAN)


def d14_olaylar(p):
    """15 birleşimin (T∧A∧R) olayları; çift birleşimi iki yarım bacak."""
    t, a = BS.teknik(p), BS.akis(p); cf = BS.ciftler(p["S"], t); L = []
    for k, (T, A, R) in BS.kosullar(p, t, a, cf).items():
        _, yon, N = BS.AD[k]; d, h = np.where(BS.olay_sec(T & A & R, N)); s = np.where(cf["z"][d, h] < 0, 1, -1) if k == "K14" else np.full(len(d), yon)
        L += [(d, x, y, np.full(len(d), N), np.full(len(d), b), np.full(len(d), k)) for x, y, b in (((cf["a"][h], s, .5), (cf["b"][h], -s, .5)) if k == "K14" else ((h, s, 1.),))]
    return dict(zip(("d", "h", "y", "N", "b", "kod"), (np.concatenate(x) for x in zip(*L))))


def islem(v, e, i0, i1):
    """Dönem içi, çıkışı bilinen, taşımada (D+2..D+N) hak/limit sapması olmayan işlemler + boy (w) ve yönlü ham getiri (r)."""
    W = boy(v)[e["d"], e["h"]]; q = (e["d"] >= i0) & (e["d"] + e["N"] <= i1) & np.isfinite(W); e = {k: x[q] for k, x in e.items()}; e["w"] = W[q]; d, h, N = e["d"], e["h"], e["N"]
    cs = np.vstack([np.zeros((1, v["sup"].shape[1])), np.cumsum(v["sup"], 0)]); r = v["c"][d + N, h] / v["o"][d + 1, h] - 1; q = (cs[d + N + 1, h] - cs[d + 2, h] == 0) & np.isfinite(r)
    e = {k: x[q] for k, x in e.items()}; e["r"] = e["y"] * r[q]; return e


def gun_seri(e, w, ro, rc, n, mal=MAL):
    """Günlük kâr/zarar ÷ o gün açık sermaye (her gün aynı toplam para); açık işlem < 5 olan gün yok. Maliyet yarısı girişte, yarısı çıkışta."""
    d, h, N, y = e["d"], e["h"], e["N"], e["y"]; P, C, A = np.zeros(n + 1), np.zeros(n + 1), np.zeros(n + 1)
    for j in range(1, int(N.max()) + 1):
        q = N >= j; t = d[q] + j; np.add.at(P, t, y[q] * w[q] * np.nan_to_num((ro if j == 1 else rc)[t, h[q]])); np.add.at(C, t, w[q]); np.add.at(A, t, 1)
    np.add.at(P, d + 1, -w * mal / 2); np.add.at(P, d + N, -w * mal / 2); return np.where(A >= 5, P / np.where(C > 0, C, 1), np.nan)[:n], A[:n]


def kuyruk(x, a=.01): return float(np.sort(x)[:max(1, math.ceil(len(x) * a))].mean())
def dusus(x): s = np.cumsum(x); return float((s - np.maximum.accumulate(np.maximum(s, 0))).min())


def boy_sayi(xE, xO, e, ix=None):
    """[eşit TL, oynaklığa göre] ölçüler. İşlem düzeyinde toplam para × gün eşitlenir (ölçek)."""
    b, w, N, y = (e[k] if ix is None else e[k][ix] for k in ("b", "w", "N", "r")); y = y - MAL; k = (b * N).sum() / (b * w * N).sum(); xE, xO = xE[np.isfinite(xE)], xO[np.isfinite(xO)]
    return {"en_kotu_gun": [xE.min(), xO.min()], "dusus": [dusus(xE), dusus(xO)], "oynaklik": [xE.std(), xO.std()], "kuyruk_islem": [kuyruk(b * y), kuyruk(b * w * k * y)],
            "sag_kuyruk": [-kuyruk(-b * y), -kuyruk(-b * w * k * y)], "net_islem": [(b * y).sum() / b.sum(), (b * w * y).sum() / (b * w).sum()], "net_gun": [xE.mean(), xO.mean()]}


RISK = ("kuyruk_islem", "en_kotu_gun", "dusus", "oynaklik")


def blok_boot(xE, xO, e, i0, i1, B, rng):
    """Aynı gün blokları (10 gün) hem gün serisini hem o günlerde açılan işlemleri taşır; oran O/E ve net fark dağılımı."""
    n = i1 - i0 + 1; s = np.argsort(e["d"], kind="stable"); e = {k: x[s] for k, x in e.items()}; bas = np.searchsorted(e["d"], np.arange(i0, i1 + BLOK + 2)); R = []
    for _ in range(B):
        a = rng.integers(0, n - BLOK + 1, math.ceil(n / BLOK)); g = i0 + (a[:, None] + np.arange(BLOK)).ravel(); ix = np.concatenate([np.arange(bas[q], bas[q + BLOK]) for q in a])
        if len(ix) < 30: continue
        z = boy_sayi(xE[g], xO[g], e, ix); R.append([z[k][1] / z[k][0] if z[k][0] else 1.0 for k in RISK] + [z["net_islem"][1] - z["net_islem"][0]])
    return np.array(R)


def boy_ozet(z, R, xE, xO):
    f = (xO - xE)[np.isfinite(xE)]; r = {k: {"esit_%": round(z[k][0] * 100, 2), "boylu_%": round(z[k][1] * 100, 2), "oran": round(z[k][1] / z[k][0], 3), "oran_%5-95": np.quantile(R[:, i], [.05, .95]).round(3).tolist(), "ust99": round(float(np.quantile(R[:, i], .99)), 3)} for i, k in enumerate(RISK)}
    r["sag_kuyruk_oran"] = round(z["sag_kuyruk"][1] / z["sag_kuyruk"][0], 3); r["net_islem_bp"] = [bp(x) for x in z["net_islem"]] + [bp(q) for q in np.quantile(R[:, 4], [.05, .95])]; r["net_gun_bp"] = [bp(x, 2) for x in z["net_gun"]] + [round(tist(f), 2)]
    return r


def rastgele(v, i0, i1, rng, k=8, N=5):
    ok = v["var"] & np.isfinite(v["r20"]); ok[:i0] = False; ok[i1 - N + 1:] = False; g = np.flatnonzero(ok.sum(1) >= 10); U = np.where(ok[g], rng.random((len(g), ok.shape[1])), 9.0); h = np.argsort(U, 1)[:, :k].ravel(); d = np.repeat(g, k)
    return {"d": d, "h": h, "y": np.ones(len(d), int), "N": np.full(len(d), N), "b": np.ones(len(d)), "kod": np.full(len(d), "R")}


def boy_otopsi(v, e, xE, xO, A):
    b, y = e["b"], e["r"] - MAL; d, h, N = e["d"], e["h"], e["N"]; a = v["r20"][d, h]; q = np.digitize(a, np.quantile(a, [.2, .4, .6, .8])); k = max(1, math.ceil(len(y) * .01)); kt = np.zeros(len(y), bool); kt[np.argsort(b * y)[:k]] = True; sg = np.zeros(len(y), bool); sg[np.argsort(-b * y)[:k]] = True
    up, dn = np.zeros(len(d)), np.zeros(len(d))
    for m in np.unique(N): j = N == m; o = v["o"][d[j] + 1, h[j]]; up[j] = np.nanmax([v["h"][d[j] + i, h[j]] for i in range(1, m + 1)], 0) / o - 1; dn[j] = 1 - np.nanmin([v["l"][d[j] + i, h[j]] for i in range(1, m + 1)], 0) / o
    mfe, mae = np.where(e["y"] > 0, up, dn), np.where(e["y"] > 0, dn, up); T = [{"n": int((q == i).sum()), "aralik": round(float(a[q == i].mean()), 4), "net_bp": bp(y[q == i].mean()), "en_kotu%1_payi": round(float(kt[q == i].sum() / k), 2), "en_iyi%1_payi": round(float(sg[q == i].sum() / k), 2),
         "mae_bp": bp(mae[q == i].mean(), 0), "mfe_bp": bp(mfe[q == i].mean(), 0), "mae/aralik": round(float((mae / a)[q == i].mean()), 2)} for i in range(5)]
    gun = lambda s: [[str(v["D"][i].date()), round(xE[i] * 100, 2), round(xO[i] * 100, 2), round(float(v["pz"][i]) * 100, 2), int(A[i])] for i in s]; f = xO - xE; s = np.argsort(np.where(np.isfinite(xE), xE, 9)); u = np.argsort(np.where(np.isfinite(f), f, 9))
    return {"aralik_beslik": T, "en_kotu_5_gun[gun,esit,boylu,piyasa,acik]": gun(s[:5]), "boyun_zarar_ettigi_3_gun": gun(u[:3]), "uzun_payi": round(float((b * (e["y"] > 0)).sum() / b.sum()), 2),
            "piyasa_korelasyonu": [round(float(np.corrcoef(x[np.isfinite(x)], v["pz"][np.isfinite(x)])[0, 1]), 2) for x in (xE, xO)]}


def kos_d14(V, B=1000, cek=300):
    r = {}; rng = np.random.default_rng(TOHUM)
    for ad, (ev, b, s) in DONEM.items():
        v = V[ev]; n = len(v["D"]); i0, i1 = sinir(v, b, s); e = islem(v, d14_olaylar(v["p"]), i0, i1); z = {"n": len(e["d"])}
        for g, (ro, rc) in {"ham": (v["acik"], v["g1"]), "goreli": (v["ro"], v["rc"])}.items():
            xE, A = gun_seri(e, e["b"], ro, rc, n); xO, _ = gun_seri(e, e["b"] * e["w"], ro, rc, n); z["gun"] = int(np.isfinite(xE).sum()); z["havuz_" + g] = boy_ozet(boy_sayi(xE, xO, e), blok_boot(xE, xO, e, i0, i1, B, rng), xE, xO)
            if g == "ham": z["otopsi"] = boy_otopsi(v, e, xE, xO, A)
        P, R = [], []
        for _ in range(cek):
            q = islem(v, rastgele(v, i0, i1, rng), i0, i1); xE, _ = gun_seri(q, q["b"], v["acik"], v["g1"], n); xO, _ = gun_seri(q, q["b"] * q["w"], v["acik"], v["g1"], n); y = boy_sayi(xE, xO, q); P.append([x for k in RISK for x in y[k]] + y["net_islem"]); R.append(blok_boot(xE, xO, q, i0, i1, 1, rng)[0])
        P, R = np.median(P, 0), np.array(R); z["rastgele"] = {k: {"esit_%": round(P[2 * i] * 100, 2), "boylu_%": round(P[2 * i + 1] * 100, 2), "oran": round(float(P[2 * i + 1] / P[2 * i]), 3), "oran_%5-95": np.quantile(R[:, i], [.05, .95]).round(3).tolist(), "ust99": round(float(np.quantile(R[:, i], .99)), 3)} for i, k in enumerate(RISK)}
        z["rastgele"]["net_islem_bp"] = [bp(P[8]), bp(P[9])] + [bp(x) for x in np.quantile(R[:, 4], [.05, .95])]; z["rastgele"]["n_cekilis_basi"] = len(q["d"]); r[ad] = z
    r["hat_denetimi_K12"] = d14_denetim(V["ana"]); r["hukum"] = hukum_d14(r); return r


def d14_denetim(v):
    """Kâr/zarar motoru, aynı girdilerle birlesik_sinama.takvim ile aynı günlük ortalamayı vermeli (K12, keşif, maliyetsiz)."""
    p = v["p"]; t, a = BS.teknik(p), BS.akis(p); G = BS.getiri(p, a["var"]); T, A, R = BS.kosullar(p, t, a)["K12"]; E = BS.olay_sec(T & A & R, 5); i0, i1 = sinir(v, *DONEM["kesif"][1:]); d1 = i1 + 1 - 5
    g = BS.takvim(E.sum(1).astype(float), -E.astype(float), G, 5, i0, d1)[0] + MAL / 5 * 1e4; d, h = np.where(E); q = (d >= i0) & (d < d1); d, h = d[q], h[q]; e = {"d": d, "h": h, "N": np.full(len(d), 5), "y": np.full(len(d), -1)}
    w = np.ones(len(d)); n = len(v["D"]); P, C = np.zeros(n + 1), np.zeros(n + 1)
    for j in range(1, 6): np.add.at(P, d + j, -np.nan_to_num((G["ro"] if j == 1 else G["rc"])[d + j, h])); np.add.at(C, d + j, 1)
    x, _ = gun_seri(e, w, G["ro"], G["rc"], n, 0.0); m = np.isfinite(x); return {"takvim_bp": round(g, 3), "motor_bp": round(float((P[C > 0] / C[C > 0]).mean()) * 1e4, 3), "gun_seri_en_buyuk_sapma": float(np.abs(x[m] - (P[:n] / np.maximum(C[:n], 1))[m]).max())}


def hukum_d14(r):
    """İLERİ TEST: Sınama-1'de havuz ve rastgelede işlem kuyruğu oranı ≤ 0,90 ve %99 üst sınır < 1; Sınama-2 oranı < 1; en kötü gün ve düşüş kötüleşmiyor; net fark t > −1,64. RED: Sınama-1'de oran ≥ 1."""
    a, c = r["sinama1"], r["sinama2"]; k = [a["havuz_ham"]["kuyruk_islem"], a["rastgele"]["kuyruk_islem"]]
    if max(x["oran"] for x in k) >= 1: return "RED"
    ok = all(x["oran"] <= .90 and x["ust99"] < 1 for x in k) and c["havuz_ham"]["kuyruk_islem"]["oran"] < 1 and max(a["havuz_ham"][q]["oran"] for q in ("en_kotu_gun", "dusus")) <= 1 and min(a["havuz_ham"]["net_gun_bp"][2], c["havuz_ham"]["net_gun_bp"][2]) > -1.64
    return "ILERI_TEST" if ok else "BELIRSIZ"


# ------------------------------------------------------------------ D15 koşullu ilişki
def d15_ic(v):
    """Gün içi kesit: BofA net payı ile aynı günün getirisi. c = sıra z'lerinin çarpımı, gün ortalaması = Spearman (IC)."""
    x = np.where(v["var"], v["TL"][:, :, v["K"].index("MLB")] / v["ciro"], np.nan); ok = np.isfinite(x) & np.isfinite(v["g1"]); ok &= ok.sum(1, keepdims=True) >= 15
    sr = lambda A: pd.DataFrame(np.where(ok, A, np.nan)).rank(axis=1); rx, ry = sr(x), sr(v["g1"]); z = lambda r: r.sub(r.mean(axis=1), axis=0).div(r.std(axis=1, ddof=0), axis=0).values
    c = z(rx) * z(ry); say = np.maximum(ok.sum(1), 1)[:, None]; return {"c": c, "ic": np.where(ok.any(1), np.nanmean(c, 1), np.nan), "px": rx.values / say, "py": ry.values / say, "x": x}


def kopus(ic): s = pd.Series(ic); q = s.shift().rolling(120, min_periods=60).quantile(.10); return (s <= q).values, q.notna().values


def rejimler(v, bil=None):
    """Sabit rejimler: {ad: (etiket [gün,hisse], tanımlı)}. Bilanço haftası yalnız takvimi bilinen hisseler: [ilk etkilenen seans −2, +2]."""
    D, H = v["D"], len(v["S"]); xg = v["xc"].pct_change(); oy = xg.rolling(20).std(); q = oy.shift().rolling(120, min_periods=60).quantile(.75); g = lambda s: np.broadcast_to(s.reindex(D).values[:, None], (len(D), H))
    R = {"endeks_dusus": (g((xg <= -.01).astype(float)) == 1, np.isfinite(g(xg))), "yuksek_oynaklik": (g((oy > q).astype(float)) == 1, np.isfinite(g(q)) & np.isfinite(g(oy)))}
    if bil:
        B, T = np.zeros((len(D), H), bool), np.zeros((len(D), H), bool)
        for s, L in bil.items():
            if s not in v["S"]: continue
            j = v["S"].index(s); T[:, j] = True
            for u in filter(None, L): t = pd.Timestamp(u) + pd.Timedelta(hours=3); i = D.searchsorted(t.normalize(), side="right" if t.hour >= 18 else "left"); B[max(0, i - 2):i + 3, j] |= i < len(D)
        R["bilanco_haftasi"] = (B, T)
    return R


def rejim_fark(c, R, T, m, perm, rng):
    ix = np.flatnonzero(m); c, R, ok = c[ix], R[ix], np.isfinite(c[ix]) & T[ix]
    f = lambda r: c[ok & r].mean() - c[ok & ~r].mean()
    if (ok & R).sum() < 30: return {"n": int((ok & R).sum())}
    d = f(R); bos = np.array([f(np.roll(R, q, 0)) for q in rng.integers(10, len(ix) - 10, perm)]); a, b = c[ok & R].mean(), c[ok & ~R].mean()
    return {"n": int((ok & R).sum()), "gun": int((ok & R).any(1).sum()), "ic_icinde": round(float(a), 3), "ic_disinda": round(float(b), 3), "fark": round(float(d), 3), "p_iki_yonlu": round(float((1 + (np.abs(bos) >= abs(d)).sum()) / (perm + 1)), 4)}


def uyari_gun(kop, s, m, perm, rng, N=5):
    """Kopuş gününden sonraki N gün ile öbür günler; günlük fark × N. Her gün bir kez sayılır. p tek yönlü (aşağı)."""
    ix = np.flatnonzero(m); k, s = kop[ix], s[ix]; ok = np.isfinite(s)
    def pen(k): w = np.zeros(len(k), bool); [w.__setitem__(slice(j, None), w[j:] | k[:-j]) for j in range(1, N + 1)]; return w
    w = pen(k); a, b = s[w & ok], s[~w & ok]
    if len(a) < 10: return {"n": int(k.sum()), "gun": int(len(a))}
    bos = [(lambda q: s[q & ok].mean() - s[~q & ok].mean())(pen(np.roll(k, j))) for j in rng.integers(10, len(ix) - 10, perm)]; d = a.mean() - b.mean()
    return {"n": int(k.sum()), "gun": int(len(a)), "sonra_5g_bp": bp(a.mean() * N), "obur_5g_bp": bp(b.mean() * N), "fark_5g_bp": bp(d * N), "t": round(welch(a, b), 2), "p": round(float((1 + (np.array(bos) <= d).sum()) / (perm + 1)), 4)}


def uyari_sepet(kop, E, X, m, perm, rng):
    """BofA'nın en çok aldığı %20'lik sepet: kopuş gününde kurulan ile öbür günlerde kurulan sepetin sonraki 5 gün göreli getirisi."""
    N, n, _ = X.shape; ix = np.flatnonzero(m); fin = np.isfinite(X).all(0) & m[:, None] & E; dd, hh = np.where(fin); x = X[:, dd, hh]; t = dd[None] + 1 + np.arange(N)[:, None]
    def ser(q): ad = np.bincount(t[:, q].ravel(), minlength=n + N + 1); return np.bincount(t[:, q].ravel(), x[:, q].ravel(), minlength=n + N + 1)[ad > 0] / ad[ad > 0]
    def f(k): z = np.zeros(n, bool); z[ix] = k; q = z[dd]; return ser(q), ser(~q)
    k = kop[ix]; a, b = f(k)
    if len(a) < 10: return {"n": int(k.sum())}
    bos = [(lambda u: u[0].mean() - u[1].mean() if len(u[0]) else 0)(f(np.roll(k, j))) for j in rng.integers(10, len(ix) - 10, perm)]; d = a.mean() - b.mean()
    return {"n": int(k.sum()), "gun": int(len(a)), "kopusta_5g_bp": bp(a.mean() * N), "obur_5g_bp": bp(b.mean() * N), "fark_5g_bp": bp(d * N), "t": round(welch(a, b), 2), "p": round(float((1 + (np.array(bos) <= d).sum()) / (perm + 1)), 4)}


def kos_d15(V, bil, perm=2000):
    r = {}; rng = np.random.default_rng(TOHUM)
    for ad, (ev, b, s) in DONEM.items():
        v = V[ev]; q = d15_ic(v); kop, tan = kopus(q["ic"]); m0, m5 = donem(v, b, s), donem(v, b, s, 5); X = ileri(v, 5); ic = q["ic"][m0]; z = {"ic_ort": round(float(np.nanmean(ic)), 3), "ic_gun": int(np.isfinite(ic).sum()), "ic_sifir_alti_%": round(float((ic[np.isfinite(ic)] <= 0).mean()) * 100, 1)}
        z["rejim"] = {k: rejim_fark(q["c"], R, T, m0, perm, rng) for k, (R, T) in rejimler(v, bil).items()}; mt = m0 & tan; al = (q["px"] > .8) & (q["x"] > 0)
        z["B1_piyasa"] = uyari_gun(kop, v["pz"], mt, perm, rng) if mt.sum() > 40 else {"n": 0}; z["B2_sepet"] = uyari_sepet(kop, al, X, m5 & tan, 500, rng) if mt.sum() > 40 else {"n": 0}
        E3 = al & (q["py"] <= .2); K3 = (q["py"] <= .2) & (q["px"] <= .8); gn = np.where(np.isfinite(q["c"]), np.arange(len(v["D"]))[:, None], -1); z["B3_hisse"], (d, h, f) = calis(BS.olay_sec(E3, 5), K3, gn, X, m5, -1, 500, rng, 2); z["B3_otopsi"] = otopsi(v, d, h, f, 5, -1, {"bofa_payi": q["x"]})
        kg = np.flatnonzero(kop & mt); pz = v["pz"]; z["kopus_gunleri"] = {"piyasa_ort_%": round(float(np.nanmean(pz[kg])) * 100, 2) if len(kg) else None, "obur_%": round(float(np.nanmean(pz[mt & ~kop])) * 100, 2) if (mt & ~kop).any() else None,
             "sonra5_en_kotu/en_iyi": [[str(v["D"][i].date()), round(float(np.nansum(pz[i + 1:i + 6])) * 100, 1)] for i in sorted(kg, key=lambda i: np.nansum(pz[i + 1:i + 6]))[:3] + sorted(kg, key=lambda i: -np.nansum(pz[i + 1:i + 6]))[:3]]}
        ay = v["D"][m0].strftime("%Y-%m"); z["ic_ay"] = {a: round(float(np.nanmean(ic[ay == a])), 2) for a in np.unique(ay) if np.isfinite(ic[ay == a]).any()}; r[ad] = z
    r["hukum"] = hukum_d15(r); return r


def hukum_d15(r):
    """A: kopuyor = iç IC ≤ dışın yarısı ve p ≤ 0,0167 (keşif) ve Sınama-1'de aynı işaret; zayıflıyor = p aynı, oran > 0,5. B1: keşif fark < 0, t ≤ −2,4, p ≤ 0,02, Sınama-1 fark < 0."""
    k, s = r["kesif"], r["sinama1"]; o = {}
    for a, x in k["rejim"].items():
        y = s["rejim"].get(a, {}); ayni = "fark" in x and "fark" in y and x["fark"] * y["fark"] > 0
        o["A_" + a] = "OLCULEMEDI" if "fark" not in x else ("KOPUYOR" if x["ic_icinde"] <= .5 * x["ic_disinda"] else "ZAYIFLIYOR" if x["fark"] < 0 else "GUCLENIYOR") if x["p_iki_yonlu"] <= .0167 and ayni else "KOPMUYOR"
    for b in ("B1_piyasa", "B2_sepet"):
        x, y = k[b], s[b]; nn = x.get("n", 0) < 30 or "fark_5g_bp" not in y
        o[b] = "RED" if "fark_5g_bp" in x and "fark_5g_bp" in y and (x["fark_5g_bp"] >= 0 or y["fark_5g_bp"] >= 0) else "BELIRSIZ" if nn else "ILERI_TEST" if x["t"] <= -KAPI and x["p"] <= .02 else "BELIRSIZ"
    o["B3_hisse"] = hukum(k["B3_hisse"], s["B3_hisse"], r["sinama2"]["B3_hisse"]); return o


# ------------------------------------------------------------------ koşu
def muhurlu(s): return hashlib.sha256((NOT / f"ON_KAYIT_{s}.md").read_bytes()).hexdigest() in MUHUR.read_text(encoding="utf-8")


if __name__ == "__main__":
    s = sys.argv[1].upper(); t0 = time.time()
    if not muhurlu(s): sys.exit(f"ON_KAYIT_{s}.md mühürlü değil: koşu yok")
    if (NOT / f"sonuc_{s}.json").exists(): sys.exit(f"sonuc_{s}.json var: tek koşu kuralı")
    V = {e: veri(e) for e in ("ana", "dis")}
    if s == "D15": import bilanco_takvim as BT; r = kos_d15(V, BT.oku()[1])
    else: r = {"D14": kos_d14, "D13": kos_d13, "D12": kos_d12}[s](V)
    r["sure_sn"] = round(time.time() - t0, 1); r["betik_sha256"] = hashlib.sha256(Path(__file__).read_bytes()).hexdigest(); (NOT / f"sonuc_{s}.json").write_text(json.dumps(r, ensure_ascii=False, indent=1, default=float), encoding="utf-8")
    print(s, r["hukum"], r["sure_sn"], "sn")
    for a in DONEM:
        print("==", a)
        for k, x in r[a].items():
            if "otopsi" not in k and k != "ic_ay": print("  ", k, json.dumps(x, ensure_ascii=False, default=float)[:620])
    print({k: x for k, x in r.items() if k not in DONEM})
