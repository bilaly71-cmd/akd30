"""Dört gün içi / takvim sorusu (23.12.2026, program 4x15): D3 ilk saat → kalan aralık ve hacim · D11 ABD sonrası açılış ·
D8 vade sonu haftası · D10 kur şoku günü. Salt okur, canlı zincire bağlı değil, yeni veri çekmez.
Ön kayıtlar koşudan önce mühürlü: C:/dev/_notlar/akd30/uygulama_D2312/ON_KAYIT_<kod>.md (mühür yoksa ya da sonuç zaten varsa koşmaz).
Kullanım: python olcu_d2312_takvim.py hazirlik         yalnız veri denetimi ve örnek sayısı; hiçbir sonuç hesaplamaz
          python olcu_d2312_takvim.py D3|D11|D8|D10    → uygulama_D2312/sonuc_<kod>.json
          python olcu_d2312_takvim.py ek               koşu sonrası otopsi ve ikinci yoldan doğrulama; hüküm değiştirmez"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import olcu_bant as B

NOT = Path("C:/dev/_notlar/akd30/uygulama_D2312")
UZUN = Path("C:/dev/robot/data/raw/korelasyon/uzun")
SON = pd.Timestamp("2026-12-22")      # 23.12 satırları yarım (ABD ve kur açık)
bp = 1e4


# ------------------------------------------------------------------ ortak
def uzun(s: str) -> pd.DataFrame:
    d = pd.read_csv(UZUN / f"{s}.csv", parse_dates=["gun"]).set_index("gun")
    return d[d.index <= SON]


def ort_t(x, hane=1):
    x = np.asarray(x, float); x = x[np.isfinite(x)]; n = len(x)
    return [None, None, n] if n < 3 else [round(float(x.mean()), hane), round(float(x.mean() / (x.std(ddof=1) / n ** .5)), 2), n]


def iki(a, b):
    """Ortalama farkı, Welch t, standart hata, n'ler."""
    a, b = (v[np.isfinite(v)] for v in (np.asarray(a, float), np.asarray(b, float)))
    if min(len(a), len(b)) < 3:
        return None, None, None, len(a), len(b)
    f = a.mean() - b.mean(); s = (a.var(ddof=1) / len(a) + b.var(ddof=1) / len(b)) ** .5
    return float(f), float(f / s), float(s), len(a), len(b)


def ekk(X, y, g=None):
    """En küçük kareler → katsayı, t. g verilirse gün kümeli, yoksa değişen varyansa dayanıklı."""
    b = np.linalg.lstsq(X, y, rcond=None)[0]; U = X * (y - X @ b)[:, None]; N, k = X.shape; duz = N / max(N - k, 1)
    if g is not None:
        ug = np.unique(g); U = np.stack([U[g == q].sum(0) for q in ug]); duz = len(ug) / max(len(ug) - 1, 1) * (N - 1) / max(N - k, 1)
    A = np.linalg.pinv(X.T @ X); V = A @ (U.T @ U) @ A * duz
    return b, b / np.sqrt(np.maximum(np.diag(V), 1e-30))


# ------------------------------------------------------------------ D3: ilk saat → kalan seans
BAS3, OG_BAS, KES3, ARA3 = "2024-09-01", "2024-11-01", "2026-06-01", "2026-09-01"
E4 = np.stack([np.log1p(np.array([.01, .02])), -np.log1p(-np.array([.01, .02]))])     # [yön, eşik]
SINIF = [.5, .8, 1.25, 2.]
AD3 = ["sabit", "dun", "5g", "20g", "xu_dun", "xu_5g", "bosluk", "kalan_20g", "hacim1", "aralik1", "hacim1_piyasa", "aralik1_piyasa"]


def saat_kutusu(S):
    """T [gün, hisse, saat 9..18, o h l c v]. Buçuklu mumu olan gün o hissede dışarıda."""
    import kurum_ikili as KI
    par = []
    for j, h in enumerate(S):
        d = KI.V.yukle(h, "1H"); t = pd.to_datetime(d["t"] + 10800, unit="s")
        x = pd.DataFrame({"g": t.normalize(), "s": t.hour, "dk": t.minute, **{k: np.asarray(d[k], float) for k in "ohlcv"}})
        x = x[(x.g >= BAS3) & (x.g <= SON) & x.s.between(9, 18)]
        x = x[~x.g.isin(x.g[x.dk > 0])].drop_duplicates(["g", "s"]); par.append(x.assign(j=j))
    X = pd.concat(par); D = pd.DatetimeIndex(sorted(X.g.unique())); T = np.full((len(D), len(S), 10, 5), np.nan)
    T[D.get_indexer(X.g), X.j.values, X.s.values - 9] = X[list("ohlcv")].values
    return D, T


def gun_ohlc(T):
    """log [açılış (varsa 09:55 müzayedesi), yüksek, düşük, kapanış]; 10..17 mumlarından biri eksikse (yarım gün) boş."""
    tam = np.isfinite(T[:, :, 1:9, 3]).all(2)
    A = np.stack([np.where(np.isfinite(T[:, :, 0, 0]), T[:, :, 0, 0], T[:, :, 1, 0]), np.fmax.reduce(T[..., 1], 2),
                  np.fmin.reduce(T[..., 2], 2), np.where(np.isfinite(T[:, :, 9, 3]), T[:, :, 9, 3], T[:, :, 8, 3])], 2)
    A[~tam] = np.nan
    return np.log(A)


def ilk_saat(T, xu, kop):
    """Karar anı 11:00. Özellikler: dün ve öncesi + bugünün açılışı ve 10:00 mumu. Sonuç: 11:00 fiyatından kapanışa.
    Hacim TL: ilk saat = 10:00 mumu; kalan = 11..16 mumları (müzayede ve 17:00 hacmi arşivde dönem dönem eksik, iki tarafa da girmez)."""
    n = T.shape[1]; R, X0 = B.ozellik(np.concatenate([gun_ohlc(T), xu[:, None]], 1))[:2]; o20 = lambda A: B.ort_onceki(A, 20, 15)
    P = T[:, :, 1, 3]; up = np.log(np.fmax(np.fmax.reduce(T[:, :, 2:, 1], 2), P) / P); dn = np.log(P / np.fmin(np.fmin.reduce(T[:, :, 2:, 2], 2), P))
    ok = np.isfinite(R[:, :n]); art = lambda A: np.where(ok & (A > 0), A, np.nan); TL = T[..., 3] * T[..., 4]
    K, V1, VK = art(up + dn), art(TL[:, :, 1]), art(TL[:, :, 2:8].sum(2)); R1 = art(np.maximum(np.log(T[:, :, 1, 1] / T[:, :, 1, 2]), 1e-4))
    bos = lambda A: np.where(kop, np.nan, A)      # sermaye artırımı sonrası 20 gün: fiyat düzeltilmiş, hacim düzeltilmemiş
    def piyasa(A):
        s = np.isfinite(A).sum(1, keepdims=True)
        return np.where(s >= 10, np.nansum(A, 1, keepdims=True) / np.maximum(s, 1), np.nan) * np.ones((1, n))
    K20, VK20 = o20(K), o20(VK); x1, x2 = bos(np.log(V1 / o20(V1))), np.log(R1 / o20(R1)); e = lambda *a: np.stack(a, 2)
    X = {"B0": np.concatenate([X0, e(np.log(K20))], 2)}
    X["B1"], X["B2"], X["B3"] = (np.concatenate([X["B0"], e(*a)], 2) for a in ((x1,), (x2,), (x1, x2)))
    X["B4"] = np.concatenate([X["B3"], e(piyasa(x1), piyasa(x2))], 2)
    v0 = (np.ones_like(x1), bos(np.log(B.ort_onceki(VK, 1, 1) / VK20)), bos(np.log(B.ort_onceki(VK, 5, 4) / VK20)))
    return {"X": X, "V": {"V0": e(*v0), "V1": e(*v0, x1), "V2": e(*v0, x1, x2)}, "x1": x1, "x2": x2, "y": np.log(K), "up": up, "dn": dn,
            "k20": np.log(K / K20), "yv": bos(np.log(VK / VK20)), "yt": bos(np.log((V1 + VK) / o20(V1 + VK)))}


def kur(X, y, up, dn):
    b = np.linalg.lstsq(X, y, rcond=None)[0]; s = np.exp(X @ b)
    return {"b": b, "u": [np.sort(up / s), np.sort(dn / s)]}


def kayip(M, X, y, up, dn):
    """→ satır Brier'i (±%1, ±%2), log aralık hatasının karesi, ihtimal, gerçekleşen."""
    s = np.exp(X @ M["b"]); p = np.stack([1 - np.searchsorted(M["u"][i], E4[i][None] / s[:, None], side="left") / len(M["u"][i]) for i in (0, 1)], 1)
    o = np.stack([up, dn], 1)[..., None] >= E4[None]
    return ((p - o) ** 2).mean((1, 2)), (y - np.log(s)) ** 2, p, o


def gun_fark(v, a, b, G):
    """Aynı günde a satırları − b satırları (log), günler eşit ağırlıklı → [×, t, gün]."""
    gl = np.intersect1d(np.unique(G[a]), np.unique(G[b]))
    if len(gl) < 5:
        return [None, None, len(gl)]
    f = np.array([v[a & (G == q)].mean() - v[b & (G == q)].mean() for q in gl])
    return [round(float(np.exp(f.mean())), 3), round(float(f.mean() / (f.std(ddof=1) / len(f) ** .5)), 2), len(f)]


def sinif_tablo(oran, art, F, sat, G):
    """Sınıf başına [n, gün, taban beklentisine göre ×, kendi 20 gününe göre ×, ±%1'e değen, ±%2'ye değen, kalan hacim ×]."""
    k = np.digitize(oran, SINIF); baz = art[sat & (k == 2)].mean(); r = []
    for i in range(5):
        j = sat & (k == i)
        d = [(F["up"][j] >= E4[0, q]) | (F["dn"][j] >= E4[1, q]) for q in (0, 1)]
        r.append([int(j.sum())] if j.sum() < 30 else [int(j.sum()), len(np.unique(G[j])), *(round(float(np.exp(v)), 2) for v in (art[j].mean() - baz, F["k20"][j].mean())),
                 *(round(float(v.mean()), 2) for v in d), round(float(np.exp(F["yv"][j].mean())), 2)])
    return {"siniflar_<.5_.8_1.25_2_ustu": r, "ust_sinif/orta": gun_fark(art, sat & (k == 4), sat & (k == 2), G)}


def kos3(D, T, xu, kop, perm=200, tohum=2312, gunluk=None):
    n = T.shape[1]; G = np.repeat(np.array(D.strftime("%Y-%m-%d"))[:, None], n, 1); F = ilk_saat(T, xu, kop); Xs, y, up, dn, yv = (F[k] for k in ("X", "y", "up", "dn", "yv"))
    m = np.isfinite(Xs["B4"]).all(2) & np.isfinite(y) & np.isfinite(yv) & np.isfinite(F["V"]["V2"]).all(2) & (G >= OG_BAS)
    og, sk = m & (G < KES3), m & (G >= KES3); g = G[sk]; ilk = g < ARA3; oz = lambda s: [int(s.sum()), len(np.unique(G[s])), G[s].min(), G[s].max()]
    M = {k: kur(X[og], y[og], up[og], dn[og]) for k, X in Xs.items()}; K = {k: kayip(M[k], X[sk], y[sk], up[sk], dn[sk]) for k, X in Xs.items()}
    r = {"ogrenme": oz(og), "sinama": oz(sk), "brier": {k: round(float(v[0].mean()), 5) for k, v in K.items()}, "log_hata": {k: round(float(v[1].mean()), 4) for k, v in K.items()}}

    def fark(d, l, taban):
        o, t, q = B.tgun(d, g); lo, lt, _ = B.tgun(l, g)
        return {"fark": round(o, 5), "t": round(t, 2), "gun": q, "yari": [round(B.tgun(d[s], g[s])[0], 5) for s in (ilk, ~ilk)], "log_hata_azalma_%": round(100 * lo / B.tgun(taban, g)[0], 1), "log_t": round(lt, 2)}
    r["fark"] = {f"{a}-{b}": fark(K[a][0] - K[b][0], K[a][1] - K[b][1], K[a][1]) for a, b in (("B0", "B3"), ("B0", "B1"), ("B0", "B2"), ("B2", "B3"), ("B3", "B4"))}
    r["katsayi_x_sd"] = {k: {a: round(float(b * s), 3) for a, b, s in zip(AD3, M[k]["b"], Xs["B4"][og].std(0))} for k in ("B0", "B3", "B4")}
    r["esneklik_B3"] = {a: round(float(b), 3) for a, b in zip(AD3[8:10], M["B3"]["b"][8:])}
    # kalan hacim
    H = {k: (yv[sk] - X[sk] @ np.linalg.lstsq(X[og], yv[og], rcond=None)[0]) ** 2 for k, X in F["V"].items()}
    r["kalan_hacim"] = {f"{a}-{b}": fark(H[a] - H[b], H[a] - H[b], H[a]) for a, b in (("V0", "V1"), ("V1", "V2"))}
    c = lambda a, b: round(float(np.corrcoef(a[sk], b[sk])[0, 1]), 3)
    r["hacim_tuzagi_kor"] = {"ilk saat ~ gunun toplami": c(F["x1"], F["yt"]), "ilk saat ~ kalan": c(F["x1"], yv)}
    # pratik kural: ilk saat oranı sınıfları (taban = B0 beklentisi)
    a0 = np.where(m, y - np.nan_to_num(Xs["B0"]) @ M["B0"]["b"], np.nan)
    r["kural"] = {f"{ad}_{dn_}": sinif_tablo(np.exp(np.where(m, F[x], 0)), a0, F, s, G) for ad, x in (("hacim", "x1"), ("aralik", "x2")) for dn_, s in (("sinama", sk), ("ogrenme", og))}
    v, a = np.exp(np.where(m, F["x1"], 0)), np.exp(np.where(m, F["x2"], 0)); orta = sk & (np.abs(np.log(v)) < np.log(1.25)) & (np.abs(np.log(a)) < np.log(1.25))
    r["ayristirma"] = {ad: [int(s.sum()), *gun_fark(a0, s, orta, G)] for ad, s in (("hacim>=2 aralik<1.25", sk & (v >= 2) & (a < 1.25)), ("hacim<1.25 aralik>=1.5", sk & (v < 1.25) & (a >= 1.5)), ("hacim>=2 aralik>=1.5", sk & (v >= 2) & (a >= 1.5)))}
    # gün düzeyi: bütün hisselerin ortalaması
    gl = np.unique(g); gun = {k: np.array([x[sk & (G == q)].mean() for q in gl]) for k, x in (("h", Xs["B4"][:, :, 10]), ("a", Xs["B4"][:, :, 11]), ("y", a0))}
    r["gun_duzeyi"] = {ad: {"[gun, x] <.8 / orta / >=1.25": [[int(s.sum()), round(float(np.exp(gun["y"][s].mean() - gun["y"].mean())), 2) if s.sum() else None] for s in (np.exp(gun[k]) < .8, (np.exp(gun[k]) >= .8) & (np.exp(gun[k]) < 1.25), np.exp(gun[k]) >= 1.25)],
                            "kor": round(float(np.corrcoef(gun[k], gun["y"])[0, 1]), 2)} for ad, k in (("piyasa hacmi", "h"), ("piyasa araligi", "a"))}
    # otopsi: en çok yarar / zarar eden günler, kalibrasyon
    d = K["B0"][0] - K["B3"][0]; gf = np.array([d[g == q].mean() for q in gl]); s = np.argsort(gf); hi = np.repeat(np.arange(n)[None], len(D), 0)[sk]; hf = np.array([d[hi == j].mean() if (hi == j).any() else np.nan for j in range(n)])
    r["otopsi"] = {"zarar": [[gl[i], round(float(gf[i]), 4), round(float(gun["y"][i]), 2)] for i in s[:4]], "yarar": [[gl[i], round(float(gf[i]), 4), round(float(gun["y"][i]), 2)] for i in s[-4:]],
                   "arti_gun_orani": round(float((gf > 0).mean()), 2), "arti_hisse_orani": round(float(np.nanmean(hf[np.isfinite(hf)] > 0)), 2), "ay": {a_: round(float(d[np.char.startswith(g.astype(str), a_)].mean()), 4) for a_ in sorted({q[:7] for q in gl})}}
    if gunluk is not None:
        gunluk.update(gun=gl, kazanc=gf, kalan=gun["y"], ilk_aralik=gun["a"], ilk_hacim=gun["h"])
    r["kalibrasyon_B3"] = B.sinif_puan(K["B3"][2].ravel(), K["B3"][3].ravel())
    # permütasyon: aynı gün içinde hisseler arasında karıştır → hisseye özgü kısım; kalan kazanç günün ortak kısmı
    ix = np.flatnonzero(m.ravel()); gi = np.repeat(np.arange(len(D))[:, None], n, 1).ravel()[ix]; al = lambda A: A.reshape(-1, *A.shape[2:])[ix]
    X0, Z, oi, yy, uu, dd, gg = al(Xs["B0"]), al(np.stack([F["x1"], F["x2"]], 2)), al(og), al(y), al(up), al(dn), al(G); rg = np.random.default_rng(tohum); bos = []
    for _ in range(perm):
        X = np.concatenate([X0, Z[np.lexsort((rg.random(len(ix)), gi))]], 1); Mp = kur(X[oi], yy[oi], uu[oi], dd[oi])
        bos.append(B.tgun(K["B0"][0] - kayip(Mp, X[~oi], yy[~oi], uu[~oi], dd[~oi])[0], gg[~oi])[0])
    if perm:
        bos = np.array(bos); ger = r["fark"]["B0-B3"]["fark"]; r["perm"] = {"n": perm, "p": round(float((1 + (bos >= ger).sum()) / (1 + perm)), 4), "bos_ort": round(float(bos.mean()), 5)}
    return r


def panel3(q):
    """Dakika paneli (35 gün, 1 dk kapanışları): q dakikasına kadarki hacim ve aralık → q sonrası. 20 günlük ortalama en az 10 gün."""
    import panel_dakika as PD
    p = PD.oku(); i = lambda dk: dk - PD.M0; P, H = p["P"].astype(float), p["H"].astype(float)
    ar = lambda u, v: np.log(np.fmax.reduce(P[:, :, i(u):i(v) + 1], 2) / np.fmin.reduce(P[:, :, i(u):i(v) + 1], 2))
    def oran(A):
        A = np.where(A > 0, A, np.nan); return np.log(A / B.ort_onceki(A, 20, 10))
    Rg = ar(595, 1090); X = np.stack([np.ones(Rg.shape), oran(H[:, :, i(q)] - H[:, :, i(600)]), oran(np.maximum(ar(600, q), 1e-4)), np.log(B.ort_onceki(Rg, 1, 1) / B.ort_onceki(Rg, 20, 10))], 2)
    y, yv = oran(ar(q, 1090)), oran(H[:, :, i(1080)] - H[:, :, i(q)]); G = np.repeat(np.array(p["gun"])[:, None], y.shape[1], 1); ana = np.isin(p["hs"], ANA52)[None] & np.ones(y.shape, bool); r = {}
    for ad, s in (("dis48", ~ana), ("hepsi", np.ones(y.shape, bool))):
        m = s & np.isfinite(X).all(2) & np.isfinite(y) & np.isfinite(yv); b, t = ekk(X[m], y[m], G[m]); bv, tv = ekk(X[m][:, :2], yv[m], G[m])
        r[ad] = {"n": int(m.sum()), "gun": len(np.unique(G[m])), "aralik~hacim": [round(b[1], 3), round(t[1], 2)], "aralik~aralik": [round(b[2], 3), round(t[2], 2)], "kalan_hacim~hacim": [round(bv[1], 3), round(tv[1], 2)]}
    return r


def hukum3(r):
    def h(f, esik, ek=True):
        return "RED" if f["fark"] <= 0 else "ILERI_TEST" if f["fark"] >= esik and f["t"] >= 2.4 and min(f["yari"]) > 0 and ek else "BELIRSIZ"
    f, pn = r["fark"], r.get("panel", {}).get("11:00", {}).get("dis48"); dis = pn is None or pn["aralik~hacim"][0] + pn["aralik~aralik"][0] > 0
    v = r["kalan_hacim"]["V0-V1"]
    return {"ilk_saat": h(f["B0-B3"], .001, f["B0-B3"]["log_hata_azalma_%"] > 0 and r.get("perm", {}).get("p", 0) <= .05 and dis), "hacim_araligin_ustune": h(f["B2-B3"], .0003),
            "piyasa_geneli": h(f["B3-B4"], .0003), "kalan_hacim": h(v, 0, v["log_hata_azalma_%"] >= 5)}


ANA52: list[str] = []


def veri3():
    import sinyal_f4 as F4
    akd, _ = F4._akd(); S = sorted(akd.hisse.unique()); D, T = saat_kutusu(S); ANA52[:] = S
    ciro = (akd.groupby(["tarih", "hisse"]).islem_tl.sum() / 2).unstack("hisse").reindex(index=D, columns=S).values
    return D, S, T, np.log(uzun("XU030").reindex(D)[["open", "high", "low", "close"]].values.astype(float)), ciro


def kopma_bul(D, S, T, ciro, esik=1.4):
    """1H TL / AKD cirosu düzeyi 8 günlük ortancada 1,4 kattan fazla sıçradığı gün = hacim ölçeği kırığı (sermaye artırımı düzeltmesi)."""
    k = np.log((T[:, :, 1:8, 3] * T[:, :, 1:8, 4]).sum(2) / ciro); out = []
    for j, h in enumerate(S):
        ix = np.flatnonzero(np.isfinite(k[:, j])); y = k[ix, j]; a = np.zeros(len(y))
        for t in range(8, len(y) - 7):
            a[t] = np.median(y[t:t + 8]) - np.median(y[t - 8:t])
        while len(a) and np.abs(a).max() > np.log(esik):
            t = int(np.abs(a).argmax()); out.append((h, str(D[ix[t]].date()), round(float(np.exp(a[t])), 2))); a[max(0, t - 12):t + 13] = 0
    return sorted(out, key=lambda q: q[1])


def kopma_maske(D, S, liste):
    m = np.zeros((len(D), len(S)), bool)
    for h, g, *_ in liste:
        i = D.searchsorted(pd.Timestamp(g)); m[max(0, i - 2):i + 22, S.index(h)] = True      # gün saptaması ±2 gün kayabilir
    return m


def kosu3():
    D, S, T, xu, _ = veri3(); L = pd.read_csv(NOT / "kopma_D3.csv").values.tolist(); r = kos3(D, T, xu, kopma_maske(D, S, L))
    r["panel"] = {"10:30": panel3(630), "11:00": panel3(660)}; r["hukum"] = hukum3(r)
    return r


# ------------------------------------------------------------------ D11: ABD sert artı + yukarı boşluk
KOVA = [25, 50, 75, 100, 150]


def son_kapanis(D, us: pd.Series):
    """Her BIST günü için AÇILIŞTAN ÖNCE kapanmış son ABD seansı (aynı takvim gününün ABD kapanışı BIST'ten sonradır, kullanılmaz)."""
    i = np.searchsorted(us.index.values, D.values, side="left") - 1
    return np.where(i >= 0, np.log(us.values.astype(float))[np.maximum(i, 0)], np.nan)


def abd_getiri(D, us):
    return np.r_[np.nan, np.diff(son_kapanis(D, us))] * bp      # önceki BIST gününden beri biriken ABD getirisi


def tablo11(xu, spx, tur):
    D = xu.index; L = np.log(xu[["open", "high", "low", "close"]].values.astype(float)) * bp; onc = np.r_[np.nan, L[:-1, 3]]; s = abd_getiri(D, spx)
    t = pd.DataFrame({"bos": L[:, 0] - onc, "gun": L[:, 3] - L[:, 0], "mfe": L[:, 1] - L[:, 0], "mae": L[:, 0] - L[:, 2], "spx": s, "tur": abd_getiri(D, tur),
                      "spx_ayni_gun": np.r_[s[1:], np.nan], "spx_bayat": np.r_[np.nan, s[:-1]], "once5": np.r_[[np.nan] * 6, L[5:-1, 3] - L[:-6, 3]]}, index=D)
    ara = np.r_[99, np.diff(D.values).astype("timedelta64[D]").astype(int)]
    return t[(ara <= 4) & (t.bos.abs() > .01).values & (D >= "2008-04-01")]      # uzun tatil ve açılışı "dünkü kapanış" yazılmış gün dışarıda


def esli(q, ol, ko, rep=2000, tohum=2312, alan="gun"):
    """Olay − aynı boşluk kovasındaki sıradan gün (kova + boşluk denetimli); t dayanıklı, p kova içi etiket karıştırma."""
    s = ol | ko; bos, y, o = q.bos.values[s], q[alan].values[s], ol[s].astype(float); k = np.digitize(bos, KOVA)
    Z = np.column_stack([k == i for i in np.unique(k)] + [bos]).astype(float); b, t = ekk(np.column_stack([Z, o]), y); rg = np.random.default_rng(tohum)
    Q = np.linalg.qr(Z)[0]; art = lambda v: v - Q @ (Q.T @ v); ya = art(y); say = 0; sira = np.lexsort((np.arange(len(k)), k)); os_ = o[sira]
    for _ in range(rep):
        p = np.empty_like(o); p[sira] = os_[np.lexsort((rg.random(len(k)), k[sira]))]; pa = art(p); say += abs(pa @ ya / (pa @ pa)) >= abs(b[-1])
    return [round(float(b[-1]), 1), round(float(t[-1]), 2), round((1 + say) / (1 + rep), 4)]


def pay11(t, rep=2000, tohum=2312):
    """ABD +%1 → açılış boşluğu ve açılış→kapanış (bp); boşluğun payı = boşluk / (boşluk + gündüz), gün yeniden örneklemeli %5-50-95."""
    q = t[["spx", "bos", "gun"]].dropna(); x = q.spx.values / 100; A = np.column_stack([np.ones(len(x)), x]); bb, tb = ekk(A, q.bos.values); bg, tg = ekk(A, q.gun.values)
    W = np.random.default_rng(tohum).multinomial(len(x), np.full(len(x), 1 / len(x)), rep).astype(float); sw = W.sum(1); eg = lambda y: (W @ (x * y) - (W @ x) * (W @ y) / sw) / (W @ (x * x) - (W @ x) ** 2 / sw)
    a, c = eg(q.bos.values), eg(q.gun.values)
    return {"n": len(q), "bosluk": [round(float(bb[1]), 1), round(float(tb[1]), 1)], "gunduz": [round(float(bg[1]), 1), round(float(tg[1]), 1)], "pay_%": round(float(100 * bb[1] / (bb[1] + bg[1]))), "pay_%5_50_95": np.round(100 * np.quantile(a / (a + c), [.05, .5, .95])).tolist(),
            "gunduz_%90": np.round(np.quantile(c, [.05, .95]), 1).tolist()}


def kos11(t, rep=2000):
    r = {}; don = {"A_2008-21": t.index < "2022-01-01", "B_2022-26": t.index >= "2022-01-01"}
    for ad, (x, e) in {"SPX>=1": ("spx", 100), "TUR>=2": ("tur", 200)}.items():
        for d, dm in don.items():
            q = t[dm & (t.bos > 0).values & t[x].notna().values]; ol, ko = q[x].values >= e, np.abs(q[x].values) < e; y = q.gun.values
            r[f"{ad}|{d}"] = {"n": [int(ol.sum()), int(ko.sum())], "bosluk": [round(float(q.bos[ol].mean()), 1), round(float(q.bos[ko].mean()), 1)], "acilis_kapanis": ort_t(y[ol]), "net10": ort_t(y[ol] - 10), "net20": ort_t(y[ol] - 20),
                              "siradan": ort_t(y[ko]), "fark_esli_t_p": esli(q, ol, ko, rep), "arti_gun": [round(float((y[s] > 0).mean()), 2) for s in (ol, ko)], "mfe_mae_ortanca": [round(float(np.median(q[k].values[ol]))) for k in ("mfe", "mae")]}
    return r


def otopsi11(t, sa=None):
    q = t[(t.index >= "2022-01-01") & (t.bos > 0) & (t.spx >= 100)]; s = q.gun.sort_values(); o = {}
    o["bosluk>=75 / <75"] = [ort_t(q.gun[q.bos >= 75]), ort_t(q.gun[q.bos < 75])]; o["once5 arti / eksi"] = [ort_t(q.gun[q.once5 > 0]), ort_t(q.gun[q.once5 <= 0])]
    o["yil"] = {str(y): ort_t(v) for y, v in q.gun.groupby(q.index.year)}; f = lambda v: [[str(g.date()), round(float(q.bos[g])), round(float(x))] for g, x in v.items()]; o["en_kotu"], o["en_iyi"] = f(s.head(5)), f(s.tail(5))
    k, z = q[q.gun > 0], q[q.gun <= 0]; o["kazanan / kaybeden"] = {c: [round(float(k[c].median())), round(float(z[c].median()))] for c in ("bos", "spx", "once5", "mfe", "mae")}
    if sa is not None:      # saatlik: açılış→11:00 ve 11:00→kapanış
        j = q.index.intersection(sa.index); o["acilis→11:00"], o["11:00→kapanis"] = ort_t(sa.ilk[j]), ort_t(sa.sonra[j])
    return o


def saat11():
    import kurum_ikili as KI
    d = KI.V.yukle("XU030", "1H"); t = pd.to_datetime(d["t"] + 10800, unit="s"); c = pd.Series(np.asarray(d["c"], float), index=t); c = c[c.index.hour == 10]; c.index = c.index.normalize()
    x = uzun("XU030"); c = c[~c.index.duplicated()].reindex(x.index); return pd.DataFrame({"ilk": np.log(c / x.open) * bp, "sonra": np.log(x.close / c) * bp}).dropna()


def hisse11(p, t):
    """O gün en çok boşluk yapan 10 hisse, açılıştan kapanışa, 52 hissenin eşit ağırlığına göre."""
    o, c = np.log(p["o"]), np.log(p["c"]); bos = (o - c.shift(1)) * bp; bos = bos.where(bos.abs() < 1200); gun = ((c - o) * bp).where(bos.notna()); ust = gun.where(bos.rank(axis=1, ascending=False) <= 10).mean(axis=1)
    f = (ust - gun.mean(axis=1))[bos.notna().sum(axis=1) >= 40]; q = t.reindex(f.index); ol, ko = (q.bos > 0) & (q.spx >= 100), (q.bos > 0) & (q.spx.abs() < 100); a = iki(f[ol], f[ko])
    return {"olay": ort_t(f[ol]), "siradan": ort_t(f[ko]), "fark_t": [round(a[0], 1), round(a[1], 2)], "olay_kendi_net10": ort_t(ust[f.index][ol] - 10)}


def hukum11(r):
    a, b = r["SPX>=1|A_2008-21"], r["SPX>=1|B_2022-26"]; f, t, p = b["fark_esli_t_p"]; n = b["net10"]
    return {"fren (ayni bosluktan kotu)": "RED" if f >= 0 else "ILERI_TEST" if f <= -10 and t <= -2.4 and p <= .05 and a["fark_esli_t_p"][0] < 0 else "BELIRSIZ",
            "kovalama kazandirir": "RED" if n[0] <= 0 else "ILERI_TEST" if n[1] >= 2.4 and a["net10"][0] > 0 else "BELIRSIZ"}


def veri11():
    return tablo11(uzun("XU030"), uzun("SPX").close, uzun("TUR").adj)


def kosu11():
    import birlesik_sinama as BS
    t = veri11(); r = kos11(t); k = lambda c: round(float(t.bos.corr(t[c])), 2)
    r["hiza_kor"] = {"dogru (bir onceki ABD seansi)": k("spx"), "yanlis (ayni takvim gunu)": k("spx_ayni_gun"), "bayat": k("spx_bayat")}
    r["fiyatlanan"] = {ad: pay11(t[a:b]) for ad, a, b in (("denetim 01.2024-09.2026", "2024-01-25", "2026-09-21"), ("2008-15", "2008", "2015"), ("2016-21", "2016", "2021"), ("2022-26", "2022", "2026"))}
    r["hisse_ust10"] = hisse11(BS.paket("ana"), t); r["otopsi"] = otopsi11(t, saat11()); r["hukum"] = hukum11(r)
    return r


# ------------------------------------------------------------------ D8: vade sonu haftası
YARIM = {"2010-10-28", "2011-08-29", "2017-08-31", "2021-10-28", "2023-06-27"}      # çift ayın son işlem günü yarım gün → vade bir önceki iş günü
KUR6 = ["MLB", "YKR", "IYM", "AKM", "HSY", "GRM"]


def bloklar(D):
    """Ayın son işlem gününden geriye örtüşmeyen 5'er gün: (son satır, blok no, çift ay). Çift ayın 0. bloğu = vade haftası. Son ay (bitmemiş) dışarıda."""
    ay = np.asarray(D.year * 12 + D.month - 1); out = []
    for a in np.unique(ay)[:-1]:
        ix = np.flatnonzero(ay == a); e = ix[-1] - (str(D[ix[-1]].date()) in YARIM)
        for b in range(4):
            j = e - 5 * b
            if j - 4 < ix[0]:
                break
            out.append((int(j), b, a % 12 % 2 == 1))
    return out


def tablo8(xu, akis=None):
    """Blok başına: günlük aralığın bloktan önceki 20 güne oranı (log ort.), 5 günlük getiri (bp), son günün aralığı, akış büyüklüğü."""
    D = xu.index; lr = np.log(xu.high.values / xu.low.values); lc = np.log(xu.close.values) * bp; s_ = []
    for j, no, cift in bloklar(D):
        s = j - 4
        if s < 20 or D[j] < pd.Timestamp("2005-02-01"):
            continue
        q = {"bitis": D[j], "no": no, "cift": cift, "aralik": np.log(lr[s:j + 1] / lr[s - 20:s].mean()).mean(), "getiri": lc[j] - lc[j - 5], "son_gun": np.log(lr[j] / lr[j - 20:j].mean()), "gunler": np.log(lr[s:j + 1] / lr[s - 20:s].mean())}
        for ad, a in (akis or {}).items():
            w, o = a[s:j + 1], a[s - 20:s]; q[ad] = np.log(np.nanmean(w) / np.nanmean(o)) if np.isfinite(w).sum() >= 4 and np.isfinite(o).sum() >= 15 else np.nan
        s_.append(q)
    return pd.DataFrame(s_)


def kos8(t, rep=5000, tohum=2312):
    v, tek = (t.cift & (t.no == 0)).values, (~t.cift & (t.no == 0)).values; dn = {"A_2005-15": (t.bitis < "2016-01-01").values, "B_2016-26": (t.bitis >= "2016-01-01").values, "hepsi": np.ones(len(t), bool)}; r = {}
    for alan in ("aralik", "son_gun", "getiri", *[c for c in t.columns if c in ("alti_kurum", "BofA")]):
        x = t[alan].values.astype(float); kat = alan != "getiri"; yz = (lambda f: round(float(np.exp(f)), 3)) if kat else (lambda f: round(float(f), 1))
        for d, s in dn.items():
            a, b = iki(x[s & v], x[s & ~v]), iki(x[s & v], x[s & tek])
            if a[0] is None:
                continue
            r[f"{alan}|{d}"] = {"n": [a[3], a[4], b[4]], "vade / diger": [yz(a[0]), round(a[1], 2)], "%95": [yz(a[0] - 1.96 * a[2]), yz(a[0] + 1.96 * a[2])], "vade / tek ay sonu": [yz(b[0]), round(b[1], 2)] if b[0] is not None else None}
    # rastgele blok: aynı çift ayın içinden
    c = t[t.cift]; P = [g.aralik.values for _, g in c.groupby(c.bitis.dt.to_period("M")) if (g.no == 0).any()]; rg = np.random.default_rng(tohum); g0 = np.mean([p[0] for p in P]); bos = np.array([np.mean([p[rg.integers(len(p))] for p in P]) for _ in range(rep)])
    r["perm_aralik_p"] = round(float((1 + (np.abs(bos - bos.mean()) >= abs(g0 - bos.mean())).sum()) / (1 + rep)), 4)
    q = t[v & dn["B_2016-26"]]; o = q.sort_values("aralik"); f = lambda z: [[str(a.date()), round(float(np.exp(b)), 2), round(float(c_))] for a, b, c_ in zip(z.bitis, z.aralik, z.getiri)]
    r["otopsi"] = {"ay_kat": {int(k): [round(float(np.exp(g.aralik.mean())), 2), round(float(g.getiri.mean())), len(g)] for k, g in q.groupby(q.bitis.dt.month)}, "gun_-4..0_kat": np.round(np.exp(np.stack(q.gunler).mean(0)), 2).tolist(),
                   "diger_gun_kat": np.round(np.exp(np.stack(t[~v & dn["B_2016-26"]].gunler).mean(0)), 2).tolist(), "en_dar": f(o.head(4)), "en_genis": f(o.tail(4))}
    r["ileri_kat_%20_50_80"] = np.round(np.exp(np.quantile(q.aralik, [.2, .5, .8])), 2).tolist()
    return r


def hukum8(r):
    a, b, h = (r[f"aralik|{d}"] for d in ("A_2005-15", "B_2016-26", "hepsi")); u = {}; yon = lambda x: x["vade / diger"][0] > 1
    u["aralik"] = "ILERI_TEST" if abs(b["vade / diger"][1]) >= 2.4 and yon(a) == yon(b) == (b["vade / tek ay sonu"][0] > 1) else "RED" if h["%95"][0] >= .9 and h["%95"][1] <= 1.1 else "BELIRSIZ"
    a, b, h = (r[f"getiri|{d}"]["vade / diger"] for d in ("A_2005-15", "B_2016-26", "hepsi")); u["getiri"] = "ILERI_TEST" if abs(b[1]) >= 2.4 and a[0] * b[0] > 0 else "RED" if a[0] * b[0] < 0 or abs(h[1]) < 1 else "BELIRSIZ"
    u["akis"] = "BELIRSIZ"      # 2024-10'dan beri 12-13 vade: n < 30
    return u


def akis8(D):
    import sinyal_f4 as F4
    a, _ = F4._akd(); a = a[(a.tarih != pd.Timestamp("2026-11-17")) & (a.tarih <= SON)]; c = a.groupby("tarih").islem_tl.sum() / 2; k = a[a.kurum.isin(KUR6)]; k = k.assign(m=k.net_tl.abs())
    return {"alti_kurum": (k.groupby("tarih").m.sum() / c).reindex(D).values, "BofA": (k[k.kurum == "MLB"].groupby("tarih").m.sum() / c).reindex(D).values}


def kosu8():
    x = uzun("XU030"); x = x[x.index >= "2004-12-01"]; r = kos8(tablo8(x, akis8(x.index))); r["hukum"] = hukum8(r); s = np.log(x.high / x.low)[-20:].mean() * 100; k = r["ileri_kat_%20_50_80"]
    r["ileri_31.12.2026"] = {"son20_gun_ort_aralik_%": round(float(s), 2), "beklenen_gunluk_aralik_%20_50_80": [round(float(s * q), 2) for q in k], "veri_sonu": str(x.index[-1].date())}
    return r


# ------------------------------------------------------------------ D10: kur şoku günü
BANKA = ["AKBNK", "GARAN", "ISCTR", "YKBNK", "VAKBN"]
YURTDISI = ["AEFES", "ENKAI", "FROTO", "PGSUS", "SISE", "THYAO"]      # yıllık yurt dışı satış payı ortancası >= %50 (Fintables, 2021-25)
EVREN30 = BANKA + YURTDISI + "ASELS ASTOR BIMAS EKGYO EREGL GUBRF KCHOL KRDMD MGROS PETKM SAHOL SASA TAVHL TCELL TOASO TRALT TRMET TTKOM TUPRS".split()


def kur_hareketi(D, fx: pd.Series):
    """BIST günü D boyunca USDTRY (bp). Yahoo günlük 'kapanış'ı 2011'den beri günün BAŞINDAKİ değer: D'nin hareketi = sonraki kur gününün değeri − D'nin değeri."""
    i = np.searchsorted(fx.index.values, D.values, side="right"); v = np.where(i < len(fx), np.log(fx.values.astype(float))[np.minimum(i, len(fx) - 1)], np.nan)
    return np.r_[np.nan, np.diff(v)] * bp


def sok_gunleri(m, pencere=250, q=.95, ara=5, taban=0.0):
    """Eşik = önceki 250 günün %95'i (bugün hariç); olaydan sonraki 5 gün yeni olay sayılmaz."""
    ol, esik, son = np.zeros(len(m), bool), np.full(len(m), np.nan), -99
    for t in range(pencere, len(m)):
        w = m[t - pencere:t]; w = w[np.isfinite(w)]
        if len(w) < 200:
            continue
        esik[t] = np.quantile(w, q)
        if np.isfinite(m[t]) and m[t] > taban and m[t] >= esik[t] and t - son > ara:
            ol[t] = True; son = t
    return ol, esik


def goreli(D, kutu, sepet):
    """(aynı gün, ertesi açılıştan 5. gün kapanışına) sepet − evren, bp; temettü düzeltilmiş."""
    a, k, o = (pd.DataFrame({h: np.log(d[c].reindex(D)) for h, d in kutu.items()}) for c in ("adj", "close", "open")); ayni = a - a.shift(1); ayni = ayni.where(ayni.abs() < .25)
    son = (k.shift(-1) - o.shift(-1)) + (a.shift(-5) - a.shift(-1)); s = [h for h in sepet if h in kutu]
    return [np.where(x[s].notna().sum(axis=1) >= 3, (x[s].mean(axis=1) - x.mean(axis=1)) * bp, np.nan) for x in (ayni, son)]


def kos10(D, m, seri, taban=0.0):
    """seri {ad: günlük dizi}; fark = şok günü − aynı dönemin öteki günleri."""
    ol, esik = sok_gunleri(m, taban=taban); w = np.asarray(D >= "2016-01-01"); r = {"esik_son_bp": round(float(esik[np.isfinite(esik)][-1]), 1)}
    dn = {"A_2016-21": w & np.asarray(D < "2022-01-01"), "B_2022-26": np.asarray(D >= "2022-01-01"), "hepsi": w}
    for ad, x in seri.items():
        r[ad] = {}
        for d, s in dn.items():
            baz = np.nanmean(x[s & ~ol]); r[ad][d] = ort_t(x[s & ol] - baz)
    r["n_yil"] = {str(y): int(c) for y, c in pd.Series(D[ol & w].year).value_counts().sort_index().items()}
    return r, ol & w


def hukum10(r):
    u = {}
    for ad in ("yurtdisi_ayni", "banka_ayni", "yurtdisi_5g", "banka_5g"):
        a, b, h = (r[ad][d] for d in ("A_2016-21", "B_2022-26", "hepsi"))
        if h[2] < 30 or a[0] is None or b[0] is None:
            u[ad] = "BELIRSIZ"
        else:
            u[ad] = "RED" if a[0] * b[0] < 0 or abs(h[1]) < 1 else "ILERI_TEST" if abs(h[1]) >= 2.4 and (ad.endswith("ayni") or abs(h[0]) > 20) else "BELIRSIZ"
    return u


def veri10():
    x = uzun("XU100"); x = x[x.index >= "2014-06-01"]; D = x.index; kutu = {h: uzun(h) for h in EVREN30}; m = kur_hareketi(D, uzun("USDTRY").close); lx, lo = np.log(x.close), np.log(x.open)
    seri = dict(zip(("yurtdisi_ayni", "yurtdisi_5g"), goreli(D, kutu, YURTDISI))); seri.update(zip(("banka_ayni", "banka_5g"), goreli(D, kutu, BANKA)))
    seri["XU100_ayni"], seri["XU100_5g"] = (lx.diff() * bp).values, ((lx.shift(-5) - lo.shift(-1)) * bp).values
    return D, m, seri


def kosu10():
    D, m, seri = veri10(); r, ol = kos10(D, m, seri); r["sert_>=%1"], ol1 = kos10(D, m, seri, taban=100.0); r["hukum"] = hukum10(r); o = {}
    for ad in ("yurtdisi_5g", "banka_5g", "banka_ayni"):
        x = pd.Series(seri[ad], D)[ol].dropna(); s = x.sort_values(); f = lambda v: [[str(g.date()), round(float(m[D.get_loc(g)])), round(float(q))] for g, q in v.items()]
        yil = [float(x[x.index.year != y].mean()) for y in sorted(set(x.index.year))]; o[ad] = {"en_kotu": f(s.head(4)), "en_iyi": f(s.tail(4)), "arti": round(float((x > 0).mean()), 2), "yil_cikarinca": [round(min(yil)), round(max(yil))]}
    r["otopsi"] = o
    return r


# ------------------------------------------------------------------ koşu
def hazirlik():
    D, S, T, xu, ciro = veri3(); L = kopma_bul(D, S, T, ciro); pd.DataFrame(L, columns=["hisse", "gun", "kat"]).to_csv(NOT / "kopma_D3.csv", index=False); F = ilk_saat(T, xu, kopma_maske(D, S, L))
    m = np.isfinite(F["X"]["B4"]).all(2) & np.isfinite(F["y"]) & np.isfinite(F["yv"]); G = np.asarray(D >= KES3); og = np.asarray((D >= OG_BAS) & (D < KES3)); r = {"D3_kopma": L, "D3_satir_gun": {"ogrenme": [int(m[og].sum()), int(m[og].any(1).sum())], "sinama": [int(m[G].sum()), int(m[G].any(1).sum())]}}
    t = veri11(); r["D11_olay"] = {f"{x}|{d}": int(((t.bos > 0) & (t[x] >= e) & s).sum()) for x, e in (("spx", 100), ("tur", 200)) for d, s in (("A", t.index < "2022"), ("B", t.index >= "2022"))}
    x = uzun("XU030"); b = tablo8(x[x.index >= "2004-12-01"]); v = b.cift & (b.no == 0); r["D8_vade"] = {"A": int((v & (b.bitis < "2016")).sum()), "B": int((v & (b.bitis >= "2016")).sum()), "diger": int((~v).sum()), "son": str(b.bitis[v].max().date())}
    D, m, seri = veri10(); ol, es = sok_gunleri(m); o1, _ = sok_gunleri(m, taban=100.0); w = D >= "2016-01-01"; r["D10_olay"] = {"tum": [int((ol & w & (D < "2022")).sum()), int((ol & (D >= "2022")).sum())], "sert": [int((o1 & w & (D < "2022")).sum()), int((o1 & (D >= "2022")).sum())], "esik_yil_ortanca_bp": {str(y): round(float(np.nanmedian(es[D.year == y])), 0) for y in range(2016, 2027)}}
    r["D10_evren_basi"] = {h: str(uzun(h).index.min().date()) for h in EVREN30 if uzun(h).index.min() > pd.Timestamp("2016-01-01")}
    return r


def ek():
    """Koşu SONRASI otopsi ve bağımsız doğrulama. Hüküm değiştirmez, yeni kural aramaz."""
    import kurum_ikili as KI
    r = {}; D, S, T, xu, _ = veri3(); kop = kopma_maske(D, S, pd.read_csv(NOT / "kopma_D3.csv").values.tolist()); g = {}; q = kos3(D, T, xu, kop, perm=0, gunluk=g); k = g["kazanc"]; s = np.argsort(k)[::-1]
    r["D3_tekrar_ayni"] = q["fark"]["B0-B3"]; r["D3_en_iyi_4_gun_payi_%"] = round(float(100 * k[s[:4]].sum() / k.sum())); r["D3_onlarsiz"] = ort_t(k[s[4:]], 5)
    r["D3_gunler [tarih, kazanc, ilk saat aralik x, kalan x]"] = [[g["gun"][i], round(float(k[i]), 4), round(float(np.exp(g["ilk_aralik"][i])), 2), round(float(np.exp(g["kalan"][i])), 2)] for i in [*s[:4], *s[-4:]]]
    F = ilk_saat(T, xu, kop); fark = 0.0      # ikinci yol: ham mumdan pandas ile aynı oranlar
    for h in ("THYAO", "GARAN", "ASELS"):
        d = KI.V.yukle(h, "1H"); t = pd.to_datetime(d["t"] + 10800, unit="s"); x = pd.DataFrame({"g": t.normalize(), "s": t.hour, **{c: np.asarray(d[c], float) for c in "ohlcv"}}); x = x[x.g.isin(D)]; j = S.index(h); tam = np.isfinite(F["y"][:, j])
        a = x[x.s == 10].set_index("g"); b = x[x.s >= 11].groupby("g").agg(h=("h", "max"), l=("l", "min")); v = (a.c * a.v).reindex(D).where(tam); K = np.log(np.maximum(b.h, a.c) / np.minimum(b.l, a.c)).reindex(D).where(tam)
        y1 = np.log(v / v.rolling(20, min_periods=15).mean().shift(1)); m = np.isfinite(F["x1"][:, j]) & y1.notna().values; fark = max(fark, float(np.abs(y1.values[m] - F["x1"][m, j]).max()), float(np.nanmax(np.abs(np.log(K).values - F["y"][:, j]))))
    r["D3_ikinci_yol_en_buyuk_fark"] = round(fark, 9)
    t = veri11(); e = t[(t.bos > 0) & (t.spx >= 100)]; r["D11_ornek [spx, bosluk, gun]"] = {a: t.loc[a, ["spx", "bos", "gun"]].round().tolist() for a in ("2022-11-11", "2022-11-07")}; w = e.index < "2022-01-01"
    r["D11_bosluk>=75 / <75"] = {ad: [ort_t(e.gun[z & (e.bos >= 75)]), ort_t(e.gun[z & (e.bos < 75)])] for ad, z in (("A", w), ("B", ~w))}; r["D11_siradan_>=75 / <75 (B)"] = [ort_t(z.gun) for z in (lambda c: (c[c.bos >= 75], c[c.bos < 75]))(t[(t.index >= "2022-01-01") & (t.bos > 0) & (t.spx.abs() < 100)])]
    D, m, seri = veri10(); ol, _ = sok_gunleri(m); w = np.asarray(D >= "2016-01-01"); ev = pd.DataFrame({h: np.log(uzun(h).adj.reindex(D)).diff() for h in EVREN30}); ev = (ev.where(ev.abs() < .25).mean(axis=1) * bp).values; x = seri["banka_ayni"]
    b = {}
    for ad, z in (("A", w & np.asarray(D < "2022")), ("B", np.asarray(D >= "2022"))):      # bankanın endeks betası çıkınca kalan
        n_ = z & ~ol & np.isfinite(x) & np.isfinite(ev); c = np.polyfit(ev[n_], x[n_], 1); o = z & ol; b[ad] = {"beta_farki": round(float(c[0]), 2), "evren": ort_t(ev[o]), "ham": ort_t(x[o] - x[n_].mean()), "betadan_arinmis": ort_t(x[o] - np.polyval(c, ev[o]))}
    r["D10_banka_ayni"] = b; O, C = (np.log(uzun("XU100")[c].reindex(D)).values for c in ("open", "close")); gap = np.r_[O[1:] - C[:-1], np.nan] * bp; cu = np.asarray(D.dayofweek == 4); r["D10_cuma_soku"] = [int((ol & w & cu).sum()), int((ol & w).sum())]
    r["D10_ertesi_acilis_XU100 cuma / oteki"] = [ort_t(gap[ol & w & cu]), ort_t(gap[ol & w & ~cu])]
    x = uzun("XU030"); r["XU030_22.12_var"] = bool(pd.Timestamp("2026-12-22") in x.index); b8 = tablo8(x[x.index >= "2004-12-01"]); v = b8[b8.cift & (b8.no == 0)]; r["D8_vade_aralik_yil"] = [int(len(v)), round(float((v.aralik < b8[~(b8.cift & (b8.no == 0))].aralik.mean()).mean()), 2)]
    return r


def muhurlu(kod):
    import onkayit
    f = NOT / f"ON_KAYIT_{kod}.md"
    return f.exists() and onkayit.sha256(f) in Path(onkayit.MUHUR).read_text(encoding="utf-8")


if __name__ == "__main__":
    kod = sys.argv[1]; t0 = time.time(); yol = NOT / f"sonuc_{kod}.json"
    if kod not in ("hazirlik", "ek") and (not muhurlu(kod) or yol.exists()):
        sys.exit(f"{kod}: ön kayıt mühürlü değil ya da sonuç zaten var (tek koşu)")
    r = {"hazirlik": hazirlik, "ek": ek, "D3": kosu3, "D11": kosu11, "D8": kosu8, "D10": kosu10}[kod](); r["sure_sn"] = round(time.time() - t0, 1); m = json.dumps(r, ensure_ascii=False, default=lambda v: v.item() if hasattr(v, "item") else str(v))
    if kod not in ("hazirlik", "ek"):
        yol.write_text(m, encoding="utf-8")
    print(m)
