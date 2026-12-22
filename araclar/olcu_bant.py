"""Hisse bandı ölçümü (22.12.2026, HUCRELER7.md). Yön değil mesafe: ±%1/2/3'e dokunma ihtimali. Salt okur, canlıya dokunmaz.
Kullanım: python olcu_bant.py   → JSON _notlar/akd30/dakika_2212/bant7.json"""
import json
from pathlib import Path

import numpy as np

KOK = Path(__file__).resolve().parents[1]
CIK = Path("C:/dev/_notlar/akd30/dakika_2212/bant7.json")
KES = "2026-07-01"
ESIK = np.log1p([0.01, 0.02, 0.03])
U_GR = np.linspace(0, 6, 601)


def tgun(x, g):
    """Gün kümeli ortalama ve t."""
    ug = np.unique(g); m = np.array([np.nanmean(x[g == k]) for k in ug]); m = m[np.isfinite(m)]
    return float(m.mean()), float(m.mean() / (m.std(ddof=1) / len(m) ** .5)), len(m)


def ort_onceki(X, n, en_az):
    """Satır = gün. t günü için t-n..t-1 ortalaması (bugün yok)."""
    o = np.full_like(X, np.nan)
    for t in range(en_az, len(X)):
        w = X[max(0, t - n):t]; k = np.isfinite(w).sum(0)
        with np.errstate(invalid="ignore"):
            o[t] = np.where(k >= en_az, np.nansum(w, 0) / np.maximum(k, 1), np.nan)
    return o


def gunluk():
    d = json.loads((KOK / "veri/b06_mum.json").read_text(encoding="utf-8")); hs = sorted(d["hisse"])
    gl = [r[0] for r in d["xu030"]]; ix = {g: i for i, g in enumerate(gl)}
    A = np.full((len(gl), len(hs) + 1, 4), np.nan)
    for j, v in enumerate([d["hisse"][h] for h in hs] + [d["xu030"]]):
        for r in v:
            if r[0] in ix:
                A[ix[r[0]], j] = r[1:5]
    return np.array(gl), hs, np.log(A)


def sinif_puan(p, y):
    """Onluk kalibrasyon: (n, söylenen, gerçekleşen)."""
    k = np.minimum((p * 10).astype(int), 9)
    return [[int((k == i).sum()), round(float(p[k == i].mean()), 3), round(float(y[k == i].mean()), 3)] for i in range(10) if (k == i).sum() >= 100]


def ozellik(L):
    """L = log [gün, hisse+XU030, OHLC] → R aralık, X özellikler (yalnız dün ve bugünün açılışı), up/dn. Bugünün satırında yalnız açılış yeter."""
    O, Y, D, K = (L[:, :, i] for i in range(4)); n = L.shape[1] - 1
    bos = np.full_like(O, np.nan); bos[1:] = O[1:] - K[:-1]
    ok = np.isfinite(L).all(2) & (np.abs(np.nan_to_num(bos, nan=9)) < .12); ok &= (np.nan_to_num(Y - D) < .25) & (np.nan_to_num(Y - D) > 0)
    R = np.where(ok, Y - D, np.nan); s1, s0, s5 = ort_onceki(R, 20, 15), ort_onceki(R, 250, 60), ort_onceki(R, 5, 4); dun = ort_onceki(R, 1, 1)
    bir = np.ones((1, n + 1)); bos = np.where(np.abs(bos) < .12, bos, np.nan)
    f = [np.log(np.maximum(dun, 1e-4)), np.log(s5), np.log(s1), np.log(np.maximum(dun[:, n:], 1e-4)) * bir, np.log(s5[:, n:]) * bir, np.abs(bos) / s1]
    X = np.stack([np.ones_like(R)] + f, 2)[:, :n]
    return R, X, s0, s1, Y - O, O - D


def bolum_a():
    gl, hs, L = gunluk(); n = len(hs); R, X, s0, s1, up, dn = ozellik(L); hed = np.log(R[:, :n]); G = np.repeat(gl[:, None], n, 1)
    m = np.isfinite(X).all(2) & np.isfinite(hed) & np.isfinite(s0[:, :n]); og = m & (G < KES); sk = m & (G >= KES)
    b = np.linalg.lstsq(X[og], hed[og], rcond=None)[0]
    S = {"M0_250g": s0[:, :n], "M1_20g": s1[:, :n], "M2_regresyon": np.exp(np.where(m, (np.nan_to_num(X) @ b), np.nan)),
         "M3_sabit": np.full((len(gl), n), np.nanmean(R[:, :n][og]))}
    son = {"ogrenme": [int(og.sum()), len(np.unique(G[og]))], "sakli": [int(sk.sum()), len(np.unique(G[sk]))], "katsayi": b.round(3).tolist()}
    kayip = {}; P_ = {}
    for ad, s in S.items():
        r = {}; q = []; yy = []; kap = []
        for yon, e in (("yukari", up[:, :n]), ("asagi", dn[:, :n])):
            u = np.sort(e[og] / s[og]); us = e[sk] / s[sk]
            p = 1 - np.searchsorted(u, ESIK[None] / s[sk][:, None], side="left") / len(u); y = e[sk][:, None] >= ESIK[None]
            q.append(p); yy.append(y); a, c = np.quantile(u, [.1, .9])
            r[yon] = {"soylenen": p.mean(0).round(3).tolist(), "olan": y.mean(0).round(3).tolist(), "kapsama80": round(float(((us >= a) & (us <= c)).mean()), 3)}
        a = np.quantile((R[:, :n] / s)[og], [.1, .9]); z = (R[:, :n] / s)[sk]; r["aralik_kapsama80"] = round(float(((z >= a[0]) & (z <= a[1])).mean()), 3)
        p, y = np.hstack(q), np.hstack(yy); kayip[ad] = ((p - y) ** 2).mean(1); P_[ad] = (p, y)
        r["brier"] = round(float(kayip[ad].mean()), 5); r["onluk"] = sinif_puan(p.ravel(), y.ravel())
        r["en_kotu_onluk"] = max(abs(x[1] - x[2]) for x in r["onluk"])
        r["r2_log"] = round(float(1 - np.var(hed[sk] - np.log(s[sk])) / np.var(hed[sk])), 3); son[ad] = r
    for a, c in (("M1_20g", "M2_regresyon"), ("M0_250g", "M2_regresyon"), ("M3_sabit", "M2_regresyon"), ("M3_sabit", "M1_20g"), ("M0_250g", "M1_20g")):
        x = tgun(kayip[a] - kayip[c], G[sk]); son[f"{a} - {c}"] = [round(x[0], 5), round(x[1], 2), x[2]]
    # ay ay kararlılık
    son["ay_brier_farki_M1-M2"] = {a: round(float((kayip["M1_20g"] - kayip["M2_regresyon"])[np.char.startswith(G[sk].astype(str), a)].mean()), 5) for a in sorted({g[:7] for g in gl if g >= KES})}
    return son


def bolum_bc():
    import panel_dakika as PD
    d = PD.oku(); P = np.log(d["P"][:, d["b30"]].astype(float)); H = d["H"][:, d["b30"]]; F = d["F"][..., 0][:, d["b30"]]
    hs = [h for h, k in zip(d["hs"], d["b30"]) if k]; gl = np.array(d["gun"]); ng, nh, _ = P.shape
    i0, i1 = 601 - PD.M0, 1080 - PD.M0; gun_ara = np.nanmax(P[:, :, i0:i1 + 1], 2) - np.nanmin(P[:, :, i0:i1 + 1], 2)
    tam = np.isfinite(P[:, :, i0:i1 + 1]).all(2) & (gun_ara > 0); gun_ara = np.where(tam, gun_ara, np.nan)
    s = ort_onceki(gun_ara, 20, 5); G = np.repeat(gl[:, None], nh, 1); son = {}
    for an in (630, 690, 780, 900):
        i = an - PD.M0; sf = np.nanmax(P[:, :, i0:i + 1], 2) - np.nanmin(P[:, :, i0:i + 1], 2)
        kl = P[:, :, i:i1 + 1]; up, dn = np.nanmax(kl, 2) - P[:, :, i], P[:, :, i] - np.nanmin(kl, 2)
        pay = np.abs(F[:, :, i]) / np.maximum(H[:, :, i], 1); kr = up + dn
        m = tam & np.isfinite(s) & (sf > 0) & (kr > 0); og = m & (G < "2026-12-01"); sk = m & (G >= "2026-12-01")
        c0 = np.log(kr / s)[og].mean(); prof = np.log(sf / s)[og].mean()
        with np.errstate(divide="ignore", invalid="ignore"):
            x = np.log(sf / s) - prof; y = np.log(kr / s) - c0
        b = float((x[og] * y[og]).sum() / (x[og] ** 2).sum()); r = {"b": round(b, 3), "n": [int(og.sum()), int(sk.sum())], "gun": [len(np.unique(G[og])), len(np.unique(G[sk]))]}
        ky = {}
        for ad, sc in (("dunku", s * np.exp(c0)), ("dunku+bugun", s * np.exp(c0 + b * np.where(np.isfinite(x), x, 0)))):
            q, yy = [], []
            for e in (up, dn):
                u = np.sort(e[og] / sc[og]); q.append(1 - np.searchsorted(u, ESIK[None, :2] / sc[sk][:, None]) / len(u)); yy.append(e[sk][:, None] >= ESIK[None, :2])
            p, v = np.hstack(q), np.hstack(yy); ky[ad] = ((p - v) ** 2).mean(1); o = sinif_puan(p.ravel(), v.ravel())
            r[ad] = {"brier": round(float(ky[ad].mean()), 5), "onluk": o, "en_kotu": max(abs(a[1] - a[2]) for a in o), "soylenen": p.mean(0).round(3).tolist(), "olan": v.mean(0).round(3).tolist()}
        r["fark"] = [round(v, 4) for v in tgun(ky["dunku"] - ky["dunku+bugun"], G[sk])]
        # BofA hücresi: artık × (pay, gün içinde ortalanmış)
        mm = m & np.isfinite(pay); rez = y - b * x; kat = []
        for t in range(ng):
            k = mm[t]
            if k.sum() >= 15:
                a = np.column_stack([np.ones(k.sum()), x[t, k], np.log(s[t, k]), pay[t, k] / pay[t, k].std()]); kat.append(np.linalg.lstsq(a, y[t, k], rcond=None)[0][3])
        kat = np.array(kat); r["bofa_pay_katsayi"] = [round(float(kat.mean()), 4), round(float(kat.mean() / (kat.std(ddof=1) / len(kat) ** .5)), 2), len(kat)]
        son[f"{an // 60}:{an % 60:02d}"] = r
    c = {}
    for ad, u in (("60dk", 60), ("gun", i1 - i0)):
        w = P[:, :, i0:i0 + u + 1] - P[:, :, i0:i0 + 1]; al, sat = np.nanmin(w, 2) <= -.006, np.nanmax(w, 2) >= .006
        c[ad] = {h: round(float((al[tam[:, j], j].mean() + sat[tam[:, j], j].mean()) / 2), 2) for j, h in enumerate(hs)}
    son["stop60bp"] = c
    return son


if __name__ == "__main__":
    s = {"A": bolum_a(), "B": bolum_bc()}
    CIK.write_text(json.dumps(s, ensure_ascii=False, indent=1), encoding="utf-8"); print(json.dumps(s, ensure_ascii=False))
