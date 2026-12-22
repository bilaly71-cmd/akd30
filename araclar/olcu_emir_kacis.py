"""C4 (22.12.2026, HUCRELER6): fiyat emir yönünde kaçarken sabırlı limit emir ne kazandırır/kaybettirir? BIST30, 1 dk OHLC (10.12'den beri). Salt okur.
Kullanım: python olcu_emir_kacis.py"""
import json

import numpy as np

import akd30_kitap as A
import olcu_dakika6 as O

G, hs, P, _ = O.yukle(); M0, NM = O.M0, P.shape[2]; L, H, gun = [], [], []
for gi, g in enumerate(G):
    o = json.loads((A.ANLIK / g / "fiyat_1dk.json").read_text(encoding="utf-8")).get("ohl")
    if not o:
        continue
    l, h = P[gi].copy(), P[gi].copy()
    for i, k in enumerate(hs):
        for an, v in o.get(k, {}).items():
            m = int(an[:2]) * 60 + int(an[3:]) - M0
            if 0 <= m < NM and v[1] is not None and v[2] is not None:
                h[i, m], l[i, m] = v[1], v[2]
    L.append(l); H.append(h); gun.append(gi)
L, H, P = np.array(L), np.array(H), P[gun]; T = O.adim(P)
KOVA = [("kaçıyor ≥+3", 2.99, 1e9), ("hafif +1..+3", .99, 2.99), ("yatay", -.99, .99), ("geliyor ≤-1", -1e9, -.99)]
for W in (5, 15):
    mm = np.arange(606 - M0, 1080 - M0 - W); p0, a0, pe = P[:, :, mm], T[:, :, mm], P[:, :, mm + W]; e = a0 * .01
    pen = lambda X: np.lib.stride_tricks.sliding_window_view(X[:, :, 1:], W, axis=2)[:, :, mm]
    lo, hi = pen(L).min(3), pen(H).max(3); once = (p0 - P[:, :, mm - 5]) / a0
    for ad, x, y in KOVA:
        sat = []
        for kay in (1, 0):
            pay, say, dl = np.zeros(len(gun)), np.zeros(len(gun)), 0.0
            for yon in (1, -1):
                s = (yon * once >= x) & (yon * once < y) & np.isfinite(pe)
                for tb in (0, 1):
                    lim = p0 - yon * tb * a0; dol = (lo <= lim - kay * a0 + e) if yon > 0 else (hi >= lim + kay * a0 - e)
                    z = yon * (lim + yon * a0 - np.where(dol, lim, pe + yon * .5 * a0)) / p0 * 1e4
                    pay += np.where(s, z, 0).sum((1, 2)); say += s.sum((1, 2)); dl += (dol & s).sum()
            d = pay / say; sat.append(f"{d.mean():+.1f} (t {O.t(d):+.1f}, eksi gün {int((d < 0).sum())}/{len(d)}, dolma %{100 * dl / say.sum():.0f})")
        print(f"| {W} dk | {ad} | an {int(say.sum() / 2)} | en kötü {sat[0]} | en iyi {sat[1]} |")
