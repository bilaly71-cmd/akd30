"""Seviyeye değdikten sonra devam mı dönüş mü (22.12.2026, HUCRELER8.md). Günlük mum, 30 hisse × 498 gün. Salt okur.
Kullanım: python olcu_degme.py → _notlar/akd30/dakika_2212/degme8.json"""
import json
from pathlib import Path

import numpy as np

import hisse_bant as H
import karne_olcu as KO
import olcu_bant as B


def tislem(x, g):
    """İşlem başına eşit para: havuz ortalaması, gün kümeli t. (Gün eşit ağırlığı, değme anında bilinmeyen 'bugün kaç hisse değecek'i kullanır.)"""
    ug, i = np.unique(g, return_inverse=True); o = x.mean(); e = np.bincount(i, x - o); k = len(ug)
    return float(o), float(o / ((e ** 2).sum() * k / (k - 1)) ** .5 * len(x)), k


def dakika():
    """35 gün, değme anı belli: o dakikadan sonraki dakikada gir, 18:00'de çık; ham ve aynı andaki BIST30 ortalamasına göre."""
    import panel_dakika as PD
    d = PD.oku(); P = np.log(d["P"][:, d["b30"]].astype(float)); gl = np.array(d["gun"]); i0, i1 = 601 - PD.M0, 1080 - PD.M0; ac = P[:, :, i0 - 5]; son = {}
    ort = np.nanmean(P, 1)
    for yon, ad in ((1, "yukarı"), (-1, "aşağı")):
        for e in (.01, .02, .03):
            r = []
            for t in range(len(gl)):
                for j in range(P.shape[1]):
                    w = np.flatnonzero(yon * (P[t, j, i0:i1 - 15] - ac[t, j]) >= e)
                    if len(w):
                        q = i0 + w[0] + 1; r.append((gl[t], yon * (P[t, j, i1] - P[t, j, q]) * 1e4, yon * (P[t, j, i1] - P[t, j, q] - ort[t, i1] + ort[t, q]) * 1e4))
            g = np.array([z[0] for z in r]); v = np.array([z[1:] for z in r]); f = np.isfinite(v).all(1); son[f"{ad} %{e * 100:.0f}"] = dict(n=int(f.sum()), ham=[round(z, 2) for z in tislem(v[f, 0], g[f])], endekse_gore=[round(z, 2) for z in tislem(v[f, 1], g[f])])
    return son


def ana():
    gl, hs, L = B.gunluk(); n = len(hs); R, X, *_ = B.ozellik(L); M = json.loads(H.MODEL.read_text(encoding="utf-8")); _, s = H.ihtimal(X, M)
    O, Y, D, K = (L[:, :n, i] for i in range(4)); G = np.repeat(gl[:, None], n, 1); ok = np.isfinite(R[:, :n]) & np.isfinite(s)
    S = KO.sozlesme(); adim = np.vectorize(lambda f: KO.adim_bp(f, S) if np.isfinite(f) else np.nan, otypes=[float])(np.exp(K))
    xo = (L[:, n, 3] - L[:, n, 0])[:, None]; ert = {}
    for ad, i in (("ertesi açılış", 0), ("ertesi kapanış", 3)):
        r = np.full_like(K, np.nan); r[:-1] = L[1:, :n, i] - K[:-1]; r[np.abs(r) > .12] = np.nan; ert[ad] = r - np.nanmean(np.where(ok, r, np.nan), 1, keepdims=True)
    hucre = {}
    for yon, ad in ((1, "yukarı"), (-1, "aşağı")):
        uc = Y - O if yon > 0 else O - D; ka = yon * (K - O)
        for sv, e in (("%1", np.full_like(s, .01)), ("%2", np.full_like(s, .02)), ("%3", np.full_like(s, .03)), ("1s", s)):
            m = ok & (uc >= e); hucre[f"A {ad} {sv}"] = (m, ka - e, dict(arindirilmis=ka - e - yon * xo, mfe=uc - e, oran=m))
        m = ok & (uc >= s)
        for tut, mm in (("tuttu", m & (ka >= s)), ("geri verdi", m & (ka < s))):
            for u, r in ert.items():
                hucre[f"B {ad} {tut} {u}"] = (mm, yon * r, {})
    son = {}
    for ad, (m, r, ek) in hucre.items():
        x = {}
        for d, k in (("öğr", m & (G < B.KES) & np.isfinite(r)), ("saklı", m & (G >= B.KES) & np.isfinite(r))):
            oe, te, _ = B.tgun(r[k] * 1e4, G[k]); o, t, ng = tislem(r[k] * 1e4, G[k]); a = float(np.nanmean(adim[k])); x[d] = dict(gun_esit=[round(oe, 1), round(te, 2)], n=int(k.sum()), gun=ng, bp=round(o, 1), t=round(t, 2), net=round(abs(o) - a, 1), isabet=round(float((r[k] > 0).mean()), 3), medyan=round(float(np.median(r[k]) * 1e4), 1))
            if "arindirilmis" in ek:
                o2, t2, _ = tislem(ek["arindirilmis"][k] * 1e4, G[k]); x[d]["endekssiz"] = [round(o2, 1), round(t2, 2)]; w = r[k] > 0; x[d]["mfe_kazanan_kaybeden"] = [round(float(ek["mfe"][k][w].mean() * 1e4)), round(float(ek["mfe"][k][~w].mean() * 1e4))]
        k = m & np.isfinite(r); x["yarıyıl"] = {q: round(float(r[k & z].mean() * 1e4), 1) for q, z in (("25/1", G < "2025-07"), ("25/2", (G >= "2025-07") & (G < "2026-01")), ("26/1", (G >= "2026-01") & (G < "2026-07")), ("26/2", G >= "2026-07"))}
        ug = np.unique(G[k]); g = np.sort(np.array([r[k & (G == q)].mean() for q in ug]) * 1e4 * np.sign(x["öğr"]["bp"]))[::-1]; x["en iyi 5 günsüz"] = round(float(g[5:].mean()), 1)
        x["kapı"] = bool(abs(x["öğr"]["t"]) >= 2.95 and x["öğr"]["net"] > 0); x["geçti"] = bool(x["kapı"] and x["saklı"]["bp"] * x["öğr"]["bp"] > 0 and x["saklı"]["net"] > 0 and abs(x["saklı"]["t"]) >= 1.65); son[ad] = x
    return son


if __name__ == "__main__":
    s = ana(); s["dakika"] = dakika(); Path("C:/dev/_notlar/akd30/dakika_2212/degme8.json").write_text(json.dumps(s, ensure_ascii=False, indent=1), encoding="utf-8")
    for k, v in s.items():
        if k == "dakika":
            print(*v.items(), sep="\n"); continue
        o, t = v["öğr"], v["saklı"]; print(f"{k:34} öğr n{o['n']:5} {o['bp']:+6.1f} t{o['t']:+5.2f} net{o['net']:+5.1f} | saklı {t['bp']:+6.1f} t{t['t']:+5.2f} net{t['net']:+5.1f} isb{t['isabet']:.2f} med{t['medyan']:+.0f} | gün-eşit {o['gun_esit']} {t['gun_esit']} | endekssiz {o.get('endekssiz')} {t.get('endekssiz')} | {v['yarıyıl']} | {v['en iyi 5 günsüz']} {'KAPI' if v['kapı'] else ''} {'GEÇTİ' if v['geçti'] else ''}")
