"""Kurum akışı yarınki ARALIĞI söylüyor mu? (AKD30-ARALIK-2312, program 4x15 D2). Yön değil mesafe; salt okur, canlı zincire bağlı değil.
Ön kayıt (koşudan önce mühürlü): C:/dev/_notlar/akd30/uygulama_ARALIK2312/ON_KAYIT_ARALIK.md. Basamaklar: B0 bant özellikleri → B1 +hacim → B2 +akış → B3 +piyasa geneli akış.
Satır t = tahmin günü (D+1): akış ve hacim t-1'den ve öncesinden, t'den yalnız açılış.
Kullanım: python olcu_aralik_akis.py [--perm 200]   → _notlar/akd30/uygulama_ARALIK2312/sonuc.json"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import olcu_bant as B

NOT = Path("C:/dev/_notlar/akd30/uygulama_ARALIK2312")
KES = "2026-07-01"
HARIC_AKIS = "2026-11-17"
BUYUK, KARSI = ("MLB", "AKM"), ("IYM", "GRM", "AYX")
E6 = np.stack([np.log1p(np.array([1, 2, 3]) / 100), -np.log1p(-np.array([1, 2, 3]) / 100)])   # [yön, eşik] hisse_bant ile aynı
AKIS = ("devir", "tek", "bofa", "karsit")


# ------------------------------------------------------------------ özellikler
def akis_ham(akd: pd.DataFrame, D, S) -> tuple[np.ndarray, np.ndarray]:
    """(ciro [gün,hisse], akış [gün,hisse,4]); o gün AKD yoksa nan."""
    a = akd[akd.hisse.isin(S)]
    tablo = lambda s: s.unstack("hisse").reindex(index=D, columns=S)
    g = a.groupby(["tarih", "hisse"]); ciro = tablo(g.islem_tl.sum() / 2); ciro = ciro.where(ciro > 0)
    devir = tablo(a.net_tl.clip(lower=0).groupby([a.tarih, a.hisse]).sum()) / ciro
    tek = tablo(a.net_tl.abs().groupby([a.tarih, a.hisse]).max()) / ciro
    pay = lambda ks: (tablo(a[a.kurum.isin(ks)].groupby(["tarih", "hisse"]).net_tl.sum()).fillna(0) / ciro)
    bofa, b, k = pay(("MLB",)).abs(), pay(BUYUK), pay(KARSI)
    kar = pd.DataFrame(np.where(b.values * k.values < 0, np.minimum(b.abs().values, k.abs().values), 0.0), index=D, columns=S).where(ciro.notna())
    F = np.stack([x.values for x in (devir, tek, bofa, kar)], 2)
    j = np.flatnonzero(pd.DatetimeIndex(D) == pd.Timestamp(HARIC_AKIS)); F[j] = np.nan
    return ciro.values, F


def onceki_sapma(X, n=20, en_az=15):
    """Gün D değeri − D'den ÖNCEKİ n günün ortalaması."""
    return X - np.stack([B.ort_onceki(X[:, :, i], n, en_az) for i in range(X.shape[2])], 2)


def ozellikler(L, ciro, F):
    """L [gün, hisse+XU030, OHLC log] → R, {B0..B3: X}, up, dn. Akış ve hacim bir satır aşağı kayar (dün bilinen)."""
    R, X0, _, _, up, dn = B.ozellik(L); n = L.shape[1] - 1
    kay = lambda A: np.concatenate([np.full_like(A[:1], np.nan), A[:-1]])
    w5 = B.ort_onceki(np.concatenate([ciro, np.full_like(ciro[:1], np.nan)]), 5, 4)[1:]   # D dahil son 5 gün
    o20 = B.ort_onceki(ciro, 20, 15); V = np.log(np.stack([ciro / o20, w5 / o20], 2))
    S = onceki_sapma(F)
    with np.errstate(invalid="ignore"):
        say = np.isfinite(S).sum(1, keepdims=True); G = np.where(say >= 10, np.nansum(S, 1, keepdims=True) / np.maximum(say, 1), np.nan) * np.ones((1, n, 1))
    X1 = np.concatenate([X0, kay(V)], 2); X2 = np.concatenate([X1, kay(S)], 2)
    return R[:, :n], {"B0": X0, "B1": X1, "B2": X2, "B3": np.concatenate([X2, kay(G)], 2)}, up[:, :n], dn[:, :n]


# ------------------------------------------------------------------ model
def kur(X, y, up, dn):
    """Öğrenme satırlarından katsayı + (hareket / ölçek) dağılımı."""
    b = np.linalg.lstsq(X, y, rcond=None)[0]; s = np.exp(X @ b)
    return {"b": b, "u": [np.sort(up / s), np.sort(dn / s)]}


def ihtimal(M, X):
    s = np.exp(X @ M["b"])
    return np.stack([1 - np.searchsorted(M["u"][i], E6[i][None] / s[:, None], side="left") / len(M["u"][i]) for i in (0, 1)], 1), s   # [satır, yön, eşik]


def kayip(M, X, up, dn):
    p, s = ihtimal(M, X); y = np.stack([up, dn], 1)[..., None] >= E6[None]
    return ((p - y) ** 2).mean((1, 2)), p, y, s


def maske(R, Xs, up, dn):
    """Bütün modeller aynı satırlarda ölçülsün."""
    return np.isfinite(Xs["B3"]).all(2) & np.isfinite(R) & np.isfinite(up) & np.isfinite(dn)


def fark(a, b, g):
    o, t, n = B.tgun(a - b, g)
    return [round(o, 6), round(t, 2), n]


# ------------------------------------------------------------------ veri
def _ohlc(p):
    return np.log(np.stack([p[k].values.astype(float) for k in "ohlc"], 2))


def endeks_ohlc(D):
    """XU030 günlük OHLC (log), resmî günlük mumdan. Saatlik mumdan KURULMAZ: ilk saatlik mum önceki kapanıştan açıldığı için 581 günün
    154'ünde yüksek/düşük 1 puandan çok şişiyordu (23.12). Mühürlü sonuc.json eski kaynakla üretildi; hüküm aynı (RAPOR.md sonu)."""
    from akd30_iliski import xu_gunluk
    D = pd.DatetimeIndex(D); x = xu_gunluk(str(D[-1])[:10]).reindex(D); eksik = D[x.isna().any(axis=1).values]
    if len(eksik):
        print(f"UYARI endeks_ohlc: {len(eksik)} günün endeks mumu yok ({eksik[0]:%d.%m.%Y} … {eksik[-1]:%d.%m.%Y})", file=sys.stderr)
    return np.log(x[list("ohlc")].values.astype(float))[:, None]


def veri(evren):
    import birlesik_sinama as BS, sinyal_f4 as F4
    p = BS.paket(evren); D, S = p["D"], p["S"]
    if evren == "ana":
        akd, _ = F4._akd()
    else:
        a, _ = F4.KI.BG.yukle(); akd = BS._akd_tl(a[a.hisse.isin(S)])
    ciro, F = akis_ham(akd, D, S)
    return pd.DatetimeIndex(D), S, np.concatenate([_ohlc(p), endeks_ohlc(D)], 1), ciro, F


# ------------------------------------------------------------------ koşu
def kos(ana, dis=None, perm=200, tohum=2312, b30=None):
    D, S, L, ciro, F = ana; gun = np.array(D.strftime("%Y-%m-%d")); G = np.repeat(gun[:, None], len(S), 1)
    R, Xs, up, dn = ozellikler(L, ciro, F); m = maske(R, Xs, up, dn); og, sk = m & (G < KES), m & (G >= KES); y = np.log(np.where(m, R, 1.0))
    r = {"ogrenme": [int(og.sum()), len(np.unique(G[og])), G[og].min(), G[og].max()], "sinama1": [int(sk.sum()), len(np.unique(G[sk])), G[sk].min(), G[sk].max()]}
    M = {k: kur(X[og], y[og], up[og], dn[og]) for k, X in Xs.items()}; K = {k: kayip(M[k], X[sk], up[sk], dn[sk]) for k, X in Xs.items()}; g = G[sk]
    r["brier"] = {k: round(float(v[0].mean()), 5) for k, v in K.items()}
    r["r2_log"] = {k: round(float(1 - np.var(y[sk] - np.log(v[3])) / np.var(y[sk])), 3) for k, v in K.items()}
    adim = (("B0", "B1"), ("B1", "B2"), ("B2", "B3")); r["fark"] = {f"{a}-{b}": fark(K[a][0], K[b][0], g) for a, b in adim}
    if b30:
        j = np.isin(np.repeat(np.array(S)[None], len(gun), 0)[sk], b30); r["hat_denetimi_B0_30hisse"] = round(float(K["B0"][0][j].mean()), 5)
    ad = ["sabit", "dun", "5g", "20g", "xu_dun", "xu_5g", "bosluk", "hacim_gun", "hacim_5g", *AKIS, *(a + "_piyasa" for a in AKIS)]
    sd = Xs["B3"][og].std(0); r["katsayi_x_sd"] = {k: {a: round(float(b * s), 3) for a, b, s in zip(ad, M[k]["b"], sd)} for k in ("B1", "B2", "B3")}
    r["ay"] = {a: [round(float((K["B1"][0] - K["B2"][0])[np.char.startswith(g.astype(str), a)].mean()), 5)] for a in sorted({x[:7] for x in g})}
    # otopsi: devir sapması onda birliklerinde gerçekleşen / söylenen aralık (B1 ölçeğine göre)
    dv, orn = Xs["B2"][sk][:, 9], np.log(R[sk]) - np.log(K["B1"][3]); c = np.minimum((pd.Series(dv).rank(pct=True).values * 10).astype(int), 9)
    r["otopsi_devir_onluk"] = [round(float(np.exp(orn[c == i].mean() - orn.mean())), 3) for i in range(10)]
    d12 = K["B1"][0] - K["B2"][0]; gl = np.unique(g); gf = np.array([d12[g == q].mean() for q in gl]); s = np.argsort(gf)
    r["otopsi_gun"] = {"en_zarar": [[gl[i], round(float(gf[i]), 4)] for i in s[:4]], "en_yarar": [[gl[i], round(float(gf[i]), 4)] for i in s[-4:]], "arti_gun_orani": round(float((gf > 0).mean()), 3)}
    r["yon_fark_B1-B2"] = {a: fark(((K["B1"][1] - K["B1"][2]) ** 2)[:, i].mean(1), ((K["B2"][1] - K["B2"][2]) ** 2)[:, i].mean(1), g) for i, a in enumerate(("yukari", "asagi"))}
    r["kalibrasyon_B2"] = B.sinif_puan(K["B2"][1].ravel(), K["B2"][2].ravel())
    # permütasyon: akış tablosunun hisse sütunları karışır, günler ve hacim yerinde kalır
    rg = np.random.default_rng(tohum); ger = float(d12.mean()); kb = K["B1"][0].mean(); X1 = Xs["B1"]; A = Xs["B2"][:, :, 9:]; bos = []
    for _ in range(perm):
        X = np.concatenate([X1, A[:, rg.permutation(len(S))]], 2); mm = np.isfinite(X).all(2); o2, s2 = og & mm, sk & mm
        q = kayip(kur(X[o2], y[o2], up[o2], dn[o2]), X[s2], up[s2], dn[s2])[0]; b1 = K["B1"][0][mm[sk]]
        bos.append(float(b1.mean() - q.mean()))
    if perm:
        bos = np.array(bos); r["perm"] = {"n": perm, "p": round(float((1 + (bos >= ger).sum()) / (1 + perm)), 4), "bos_ort": round(float(bos.mean()), 6), "bos_%95": round(float(np.quantile(bos, .95)), 6)}
    if dis is not None:
        D2, S2, L2, c2, F2 = dis; G2 = np.repeat(np.array(D2.strftime("%Y-%m-%d"))[:, None], len(S2), 1)
        R2, X2, u2, d2 = ozellikler(L2, c2, F2); m2 = maske(R2, X2, u2, d2) & (G2 >= KES)
        k2 = {k: kayip(M[k], X[m2], u2[m2], d2[m2])[0] for k, X in X2.items()}
        r["sinama2"] = {"n": [int(m2.sum()), len(np.unique(G2[m2]))], "brier": {k: round(float(v.mean()), 5) for k, v in k2.items()}, "fark": {f"{a}-{b}": fark(k2[a], k2[b], G2[m2]) for a, b in adim}}
    r["hukum"] = hukum(r)
    return r


def hukum(r):
    out = {}
    for a, (o, t, _) in r["fark"].items():
        p = r.get("perm", {}).get("p", 1) if a == "B1-B2" else 0; s2 = r.get("sinama2", {}).get("fark", {}).get(a, [0])[0]
        out[a] = "RED" if o <= 0 else "ILERI_TEST" if o >= .0003 and t >= 2.4 and p <= .05 and s2 > 0 else "BELIRSIZ"
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--perm", type=int, default=200); a = ap.parse_args(); t0 = time.time()
    b30 = sorted(json.loads((B.KOK / "veri/b06_mum.json").read_text(encoding="utf-8"))["hisse"])
    r = kos(veri("ana"), veri("dis"), a.perm, b30=b30); r["sure_sn"] = round(time.time() - t0, 1)
    NOT.mkdir(parents=True, exist_ok=True); (NOT / "sonuc.json").write_text(json.dumps(r, ensure_ascii=False, indent=1, default=str), encoding="utf-8"); print(json.dumps(r, ensure_ascii=False, default=str))
