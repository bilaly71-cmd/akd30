"""oyun_analiz.py: KCHOL / YKBNK / EKGYO dakikalık 4 kurum "oyun" çalışması (07.11.2026). LLM'siz.

ÖN KAYIT (sonuç görülmeden yazıldı):
- Evren: _notlar/akd30/dakika/oyun_backtest/veri/<H>.csv (02-06.11), fiyat + XU030: takas-analiz/data/raw/anlik/<GUN>/fiyat_1dk.json.
- Kurumlar: bofa (MLB), ykr (Yapı Kredi), grm (Garanti), iym (İş Yat.) + "dort" = 4'ünün toplamı.
- Sürekli seans 10:00-17:59 analiz; 18:00-18:14 (kapanış seansı) yalnız pay tablosunda.
- Dakika akışı f yalnız kesintisiz kayıtta (iki ardışık kayıt); pencere neti = ileri doldurulmuş kümülatif farkı (en çok 3 dk yaş).
- Getiri = XU030'a göre arındırılmış log fiyat E = lnP - beta*lnXU030 (beta: hisse başına 5 dk getirileri). Giriş t+1 dakikası fiyatı.
- Maliyet %0,20 gidiş-dönüş.
- Sıfır: seri ve kurum-fiyat testlerinde gün içi dairesel kaydırma (fiyat getirileri akışa göre), 1000 perm;
  olay çalışmasında saat-eşli (±15 dk) rastgele kontrol, 1000 set; lead-lag'da dairesel kaydırma 300 perm.
- Hareket: 15 dk ileri arındırılmış getiri, hisse içi %95 üstü (yukarı) / %5 altı (aşağı); 30 dk ayıklama (ilk geçiş).
- İmza kuralı: 4 kurum x 4 kalıp x 2 eşik x 2 yön, gün-dışı (leave-one-day-out) seçim, test günü dokunulmaz.
Çıktı: akd30/veri/oyun_ozet.json + oyun_backtest/grafik/*.png + stdout özet.
Koşu: takas venv python oyun_analiz.py
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd

VERI = Path(r"C:/dev/_notlar/akd30/dakika/oyun_backtest/veri")
GRAF = VERI.parent / "grafik"
ANLIK = Path(r"C:/dev/takas-analiz/data/raw/anlik")
OUT = Path(r"C:/dev/akd30/veri/oyun_ozet.json")
HIS = ["KCHOL", "YKBNK", "EKGYO"]
KUR = ["bofa", "ykr", "grm", "iym"]
KUR5 = KUR + ["dort"]
KAD = {"bofa": "BofA", "ykr": "YapıKredi", "grm": "Garanti", "iym": "İşYat", "dort": "4'ü toplam"}
B, L, TC = 600, 495, 480  # 10:00 tabanı, 18:14'e kadar, sürekli seans 480 dk
MALIYET = 0.20
NPERM = 1000
rng = np.random.default_rng(7)


def dk(s):
    s = str(s).replace(":", "")
    return int(s[:2]) * 60 + int(s[2:4])


def fiyat_vek(d):
    v = np.full(1100, np.nan)
    for k, x in d.items():
        m = dk(k)
        if m < 1100:
            v[m] = x
    last = np.nan
    for m in range(1100):
        if np.isnan(v[m]):
            v[m] = last
        else:
            last = v[m]
    return v


def ffill_yas(a, yas=3):
    o = a.copy(); last, age = np.nan, 99
    for i in range(len(a)):
        if not np.isnan(a[i]):
            last, age = a[i], 0
        else:
            age += 1
            o[i] = last if age <= yas else np.nan
    return o


def yukle():
    S = {}
    for h in HIS:
        d = pd.read_csv(VERI / f"{h}.csv", dtype={"an": str})
        gl = []
        for gun, x in d.groupby("gun"):
            fj = json.loads((ANLIK / gun / "fiyat_1dk.json").read_text(encoding="utf-8"))["f"]
            P = fiyat_vek(fj[h])[B:B + L]; X = fiyat_vek(fj["XU030"])[B:B + L]
            C = {k: np.full(L, np.nan) for k in KUR}; V = np.full(L, np.nan); R = np.zeros(L, bool)
            acilis = None
            for row in x.itertuples(index=False):
                m = dk(row.an) - B
                if m < 0:
                    acilis = {k: getattr(row, f"{k}_kum_tl") for k in KUR}; continue
                if m >= L:
                    continue
                R[m] = True
                for k in KUR:
                    C[k][m] = getattr(row, f"{k}_kum_tl")
                V[m] = row.hacim_kum_tl if row.hacim_kum_tl > 0 else np.nan
            C["dort"] = sum(C[k] for k in KUR)
            f = {}
            for k in KUR5:
                a = np.full(L, np.nan); ok = R[1:] & R[:-1]
                a[1:][ok] = (C[k][1:] - C[k][:-1])[ok]; f[k] = a
            v = np.full(L, np.nan); v[1:] = V[1:] - V[:-1]
            Cf = {k: ffill_yas(C[k]) for k in KUR5}
            gl.append(dict(gun=gun, P=P, X=X, C=C, Cf=Cf, f=f, V=V, Vf=ffill_yas(V), v=v, R=R, acilis=acilis))
        # beta
        rp, rx = [], []
        for g in gl:
            lp, lx = np.log(g["P"][:TC]), np.log(g["X"][:TC])
            a, b = lp[::5], lx[::5]
            rp += list(np.diff(a)); rx += list(np.diff(b))
        rp, rx = np.array(rp), np.array(rx); ok = ~np.isnan(rp) & ~np.isnan(rx)
        beta = float(np.cov(rp[ok], rx[ok])[0, 1] / np.var(rx[ok]))
        for g in gl:
            E = np.log(g["P"]) - beta * np.log(g["X"]); fv = int(np.argmax(~np.isnan(E)))
            g["E"] = (E - E[fv]) * 100  # yüzde; ilk geçerli dakikaya göre
            g["Eraw"] = np.log(g["P"] / g["P"][fv]) * 100; g["fv"] = fv
        # robust ölçek (TL / dk) kurum başına
        sc = {}
        for k in KUR5:
            a = np.concatenate([g["f"][k][:TC] for g in gl]); a = a[~np.isnan(a)]
            sc[k] = float(1.4826 * np.median(np.abs(a - np.median(a)))) or 1.0
        for g in gl:
            g["fz"] = {k: g["f"][k] / sc[k] for k in KUR5}
        S[h] = dict(gunler=gl, beta=beta, sc=sc)
    return S


def fwd(E, i, H):
    """Giriş t+1, çıkış t+1+H (sürekli seans içinde)."""
    j0, j1 = i + 1, i + 1 + H
    if j1 >= TC:
        return np.nan
    return E[j1] - E[j0]


def kaydir_E(E, s):
    r = np.diff(E[:TC]); r = np.nan_to_num(r)
    r2 = np.roll(r, s)
    return np.concatenate([[0], np.cumsum(r2)])


def zp(real, null):
    null = np.asarray(null); null = null[~np.isnan(null)]
    if len(null) < 10 or np.isnan(real):
        return np.nan, np.nan
    sd = null.std() or np.nan
    p = (np.sum(np.abs(null - null.mean()) >= abs(real - null.mean())) + 1) / (len(null) + 1)
    return float((real - null.mean()) / sd), float(p)


# ---------------------------------------------------------------- 1. ÜST ÜSTE ALIŞ / SATIŞ SERİLERİ
LS = [1, 2, 3, 4, 5, 6, 8, 10]
HS = [5, 15, 30]


def seri_olaylari(fk, L_):
    """fk: dakika akışı; L_: seri boyu. Döner: [(i, yon)] seri boyu tam L_'ye ulaştığı dakika."""
    out = []
    for yon in (1, -1):
        s = 0
        for i in range(TC):
            x = fk[i]
            if not np.isnan(x) and yon * x > 0:
                s += 1
                if s == L_:
                    out.append((i, yon))
            else:
                s = 0
    return out


def seri_analiz(S):
    res = {}
    NP = NPERM
    for h in HIS:
        gl = S[h]["gunler"]; res[h] = {}
        E = np.array([g["E"][:TC] for g in gl])  # (gün, TC)
        Esh = np.stack([np.array([kaydir_E(g["E"], int(rng.integers(30, TC - 30))) for g in gl]) for _ in range(NP)])  # (perm, gün, TC)
        # hareket eşiği (|15 dk getirisi| %90'lık): yönlü taban ≈ %5
        allM = (E[:, 16:] - E[:, 1:-15]).ravel(); allM = allM[~np.isnan(allM)]
        thr = float(np.quantile(np.abs(allM), 0.90))
        taban = {1: float(np.mean(allM >= thr) * 100), -1: float(np.mean(allM <= -thr) * 100)}

        def st(Ex, gi, ii, yon, L_):
            """Ex (..., gün, TC) → (..., n) eşzaman ve ileri getiriler (yön hizalı)."""
            con = yon * (Ex[..., gi, ii] - Ex[..., gi, np.maximum(ii - L_, 0)]); con = np.where(ii - L_ >= 0, con, np.nan)
            fw = {}
            for H in HS:
                j1 = np.minimum(ii + 1 + H, TC - 1)
                v = yon * (Ex[..., gi, j1] - Ex[..., gi, ii + 1]); fw[H] = np.where(ii + 1 + H < TC, v, np.nan)
            return con, fw
        for k in KUR5:
            res[h][k] = {}
            for L_ in LS:
                ev = [(gi, i, yon) for gi, g in enumerate(gl) for (i, yon) in seri_olaylari(g["f"][k], L_) if i + 1 < TC]
                row = {}
                for yon in (1, -1):
                    e = [(gi, i) for gi, i, y in ev if y == yon]
                    if len(e) < 5:
                        continue
                    gi = np.array([a for a, _ in e]); ii = np.array([b for _, b in e])
                    con, fw = st(E, gi, ii, yon, L_)
                    c2, f2 = st(Esh, gi, ii, yon, L_)
                    zc, _ = zp(np.nanmean(con), np.nanmean(c2, axis=1))
                    z15, p15 = zp(np.nanmean(fw[15]), np.nanmean(f2[15], axis=1)); z30, _ = zp(np.nanmean(fw[30]), np.nanmean(f2[30], axis=1))
                    row["al" if yon == 1 else "sat"] = dict(n=len(e), es=float(np.nanmean(con)), z_es=zc,
                        f5=float(np.nanmean(fw[5])), f15=float(np.nanmean(fw[15])), z15=z15, p15=p15,
                        isabet15=float(np.nanmean(fw[15][~np.isnan(fw[15])] > 0) * 100),
                        f30=float(np.nanmean(fw[30])), z30=z30,
                        hareket15=float(np.mean(fw[15][~np.isnan(fw[15])] >= thr) * 100), taban=taban[yon])
                res[h][k][L_] = row
        res[h]["_esik_hareket15"] = thr
    return res


# ---------------------------------------------------------------- 2. HAREKET OLAY ÇALIŞMASI
BINS = {"-60/-31": (-60, -31), "-30/-16": (-30, -16), "-15/-6": (-15, -6), "-5/0": (-5, 0), "+1/+15": (1, 15), "+16/+30": (16, 30)}


def hareketler(S, q=0.95):
    out = {}
    for h in HIS:
        gl = S[h]["gunler"]
        M = [np.array([fwd(g["E"], i, 15) if i >= 0 else np.nan for i in range(TC)]) for g in gl]
        # fwd(i,15) = E[i+16]-E[i+1]; hareket tanımı için doğrudan E[i+15]-E[i] kullan:
        M = [np.array([g["E"][i + 15] - g["E"][i] if i + 15 < TC else np.nan for i in range(TC)]) for g in gl]
        al = np.concatenate(M); al = al[~np.isnan(al)]
        up, dn = np.quantile(al, q), np.quantile(al, 1 - q)
        ev = []
        for gi, m in enumerate(M):
            for yon, thr in ((1, up), (-1, dn)):
                last = -999
                for i in range(30, TC - 15):  # ilk 30 dk ön pencere için
                    if not np.isnan(m[i]) and yon * m[i] >= yon * thr and i - last >= 30:
                        ev.append((gi, i, yon)); last = i
        out[h] = dict(ev=ev, up=float(up), dn=float(dn))
    return out


def ozellik(g, i, k):
    """Olay dakikası i etrafında kurum k için kutu toplamları (fz) + fiyat/hacim özellikleri."""
    o = {}
    for b, (a, c) in BINS.items():
        lo, hi = i + a, i + c
        if lo < 0 or hi >= TC:
            o[b] = np.nan; continue
        o[b] = float(np.nansum(g["fz"][k][lo:hi + 1])) if np.sum(~np.isnan(g["fz"][k][lo:hi + 1])) >= (hi - lo + 1) * 0.6 else np.nan
    return o


def olay_profili(S, H):
    """Her hisse, yön: kurum kutu ortalamaları - saat eşli kontrol; z, p. + fiyat ön-hareketi, hacim, aktiflik, işaret."""
    res = {}
    for h in HIS:
        gl = S[h]["gunler"]; ev = H[h]["ev"]; res[h] = {}
        evset = {(gi, i) for gi, i, _ in ev}
        for yon in (1, -1):
            e = [(gi, i) for gi, i, y in ev if y == yon]
            if len(e) < 4:
                continue
            # kontrol havuzu
            havuz = []
            for gi, i in e:
                c = [(gj, j) for gj in range(len(gl)) for j in range(max(30, i - 15), min(TC - 31, i + 15) + 1)
                     if all(abs(j - ii) > 20 for gg, ii in evset if gg == gj)]
                havuz.append(c)
            def feats(gi, i):
                g = gl[gi]; d = {}
                for k in KUR5:
                    for b, x in ozellik(g, i, k).items():
                        d[f"{k}|{b}"] = x
                    # aktiflik (|fz| toplamı) ve işaret değişimi ön 15 dk
                    seg = g["fz"][k][i - 14:i + 1]
                    d[f"{k}|aktif-15/0"] = float(np.nansum(np.abs(seg)))
                    s = np.sign(seg[~np.isnan(seg)]); d[f"{k}|zikzak-15/0"] = float(np.sum(s[1:] != s[:-1])) if len(s) > 1 else np.nan
                    # agresiflik: sign(f)*sign(r) ön 15 ve hareket içi
                    for nm, (a, c) in (("-15/0", (-14, 0)), ("+1/+15", (1, 15))):
                        lo, hi = i + a, i + c
                        if hi + 1 >= len(g["E"]):
                            d[f"{k}|agr{nm}"] = np.nan; continue
                        ff = g["f"][k][lo:hi + 1]; rr = np.diff(g["Eraw"][lo - 1:hi + 1])
                        ok = ~np.isnan(ff) & (np.abs(rr) > 1e-9) & (ff != 0)
                        d[f"{k}|agr{nm}"] = float(np.mean(np.sign(ff[ok]) * np.sign(rr[ok]))) if ok.sum() >= 3 else np.nan
                d["fiyat-30/0"] = float(g["E"][i] - g["E"][i - 30]); d["fiyat-10/0"] = float(g["E"][i] - g["E"][i - 10])
                vw = g["Vf"]; d["hacim-5/0"] = float((vw[i] - vw[i - 6]) / 6) if not np.isnan(vw[i] - vw[i - 6]) else np.nan
                d["hacim+1/+15"] = float((vw[i + 15] - vw[i]) / 15) if i + 15 < TC and not np.isnan(vw[i + 15] - vw[i]) else np.nan
                return d
            real = [feats(gi, i) for gi, i in e]
            keys = list(real[0].keys())
            rm = {k: float(np.nanmean([r[k] for r in real])) for k in keys}
            # kontrol özelliklerini önbellekle
            cache = {}
            def cf(gj, j):
                if (gj, j) not in cache:
                    cache[(gj, j)] = feats(gj, j)
                return cache[(gj, j)]
            nulls = {k: [] for k in keys}
            for _ in range(NPERM):
                pick = [hv[int(rng.integers(len(hv)))] for hv in havuz if hv]
                fs = [cf(*p) for p in pick]
                for k in keys:
                    nulls[k].append(np.nanmean([x[k] for x in fs]))
            tab = {}
            for k in keys:
                z, p = zp(rm[k], nulls[k])
                tab[k] = dict(olay=rm[k], kontrol=float(np.nanmean(nulls[k])), z=z, p=p)
            # işaret oranları: "önce ters yön" (ön -15/0 kutularında yon'a ters net)
            ters = {}
            for k in KUR:
                pre = np.array([np.nansum([r[f"{k}|-15/-6"], r[f"{k}|-5/0"]]) for r in real])
                ters[k] = float(np.mean(yon * pre < 0) * 100)
            # kontrolde aynı oran
            tersk = {k: [] for k in KUR}
            for _ in range(300):
                pick = [hv[int(rng.integers(len(hv)))] for hv in havuz if hv]
                fs = [cf(*p) for p in pick]
                for k in KUR:
                    pre = np.array([np.nansum([x[f"{k}|-15/-6"], x[f"{k}|-5/0"]]) for x in fs])
                    tersk[k].append(np.mean(yon * pre < 0) * 100)
            res[h]["yukari" if yon == 1 else "asagi"] = dict(n=len(e), tab=tab,
                ters_once=ters, ters_once_kontrol={k: float(np.mean(v)) for k, v in tersk.items()},
                profil={k: [float(np.nanmean([gl[gi]["fz"][k][i + r] if 0 <= i + r < TC else np.nan for gi, i in e])) for r in range(-60, 31)] for k in KUR},
                profil_k={k: [float(np.nanmean([gl[gj]["fz"][k][j + r] if 0 <= j + r < TC else np.nan for hv in havuz for (gj, j) in hv[::7]])) for r in range(-60, 31)] for k in KUR},
                fiyat=[float(np.nanmean([gl[gi]["E"][i + r] - gl[gi]["E"][i] if 0 <= i + r < TC else np.nan for gi, i in e])) for r in range(-60, 31)])
    return res


# ---------------------------------------------------------------- 3. LEAD-LAG + KARŞI TARAF + FİYAT ETKİSİ
try:
    from scipy.stats import rankdata as _rd
except Exception:  # yedek
    _rd = lambda x: pd.Series(x).rank().values


def rank(a):
    o = np.full(len(a), np.nan); ok = ~np.isnan(a)
    o[ok] = _rd(a[ok]); return o


def corr_lag(xs, ys, lag):
    """xs, ys: gün listesi; corr(x[t], y[t+lag])."""
    A, Bv = [], []
    for x, y in zip(xs, ys):
        n = min(len(x), len(y), TC); x, y = x[:n], y[:n]
        if lag >= 0:
            a, b = x[:n - lag], y[lag:n]
        else:
            a, b = x[-lag:n], y[:n + lag]
        ok = ~np.isnan(a) & ~np.isnan(b); A.append(a[ok]); Bv.append(b[ok])
    A, Bv = np.concatenate(A), np.concatenate(Bv)
    if len(A) < 30:
        return np.nan
    A, Bv = rank(A), rank(Bv)
    return float(np.corrcoef(A, Bv)[0, 1])


def agrega(a, w):
    n = TC // w
    x = a[:n * w].reshape(n, w)
    o = np.nansum(x, axis=1); o[np.sum(~np.isnan(x), axis=1) < w * 0.6] = np.nan
    return o


def leadlag(S):
    res = {}
    LAGS = list(range(-5, 6))
    for h in HIS:
        gl = S[h]["gunler"]; r = {}
        F = {k: [g["f"][k] for g in gl] for k in KUR5}
        R1 = [np.concatenate([[np.nan], np.diff(g["E"][:TC])]) for g in gl]
        # karşı taraf: eşzamanlı korelasyon
        r["eszaman"] = {f"{a}-{b}": corr_lag(F[a], F[b], 0) for i, a in enumerate(KUR) for b in KUR[i + 1:]}
        # kurum arası lead-lag (1 dk ve 5 dk)
        for w, nm in ((1, "1dk"), (5, "5dk")):
            Fw = {k: [agrega(x, w) if w > 1 else x for x in F[k]] for k in KUR5}
            Rw = [agrega(x, w) if w > 1 else x for x in R1]
            lags = [l for l in LAGS if abs(l) <= (5 if w == 1 else 3)]
            ll = {}
            for a in KUR:
                for b in KUR:
                    if a == b:
                        continue
                    ll[f"{a}->{b}"] = {l: corr_lag(Fw[a], Fw[b], l) for l in lags}
            # öncülük endeksi a→b: mean corr(a_t, b_t+1..L) - mean corr(b_t, a_t+1..L)
            li = {}
            for i, a in enumerate(KUR):
                for b in KUR[i + 1:]:
                    pos = np.nanmean([ll[f"{a}->{b}"][l] for l in lags if l > 0]); neg = np.nanmean([ll[f"{b}->{a}"][l] for l in lags if l > 0])
                    real = pos - neg
                    null = []
                    for _ in range(100 if w == 1 else 300):
                        sh = [np.roll(x, int(rng.integers(20 // w, TC // w - 20 // w))) for x in Fw[b]]
                        p2 = np.nanmean([corr_lag(Fw[a], sh, l) for l in lags if l > 0]); n2 = np.nanmean([corr_lag(sh, Fw[a], l) for l in lags if l > 0])
                        null.append(p2 - n2)
                    z, p = zp(real, null)
                    li[f"{a}>{b}"] = dict(endeks=float(real), z=z, p=p)
            # kurum → fiyat
            kf = {}
            for k in KUR5:
                kf[k] = {l: corr_lag(Fw[k], Rw, l) for l in lags}
            r[nm] = dict(kurum_kurum={k: {str(l): v for l, v in d.items()} for k, d in ll.items()}, oncu=li,
                         kurum_fiyat={k: {str(l): v for l, v in d.items()} for k, d in kf.items()})
        # fiyat etkisi (Kyle lambda): r_t ~ fz_4 kurum (1 dk, OLS)
        Xs, ys = [], []
        for g in gl:
            rr = np.concatenate([[np.nan], np.diff(g["E"][:TC])])
            X = np.column_stack([g["fz"][k][:TC] for k in KUR]); ok = ~np.isnan(rr) & ~np.isnan(X).any(1)
            Xs.append(X[ok]); ys.append(rr[ok])
        X, y = np.vstack(Xs), np.concatenate(ys); X1 = np.column_stack([np.ones(len(X)), X])
        bta, *_ = np.linalg.lstsq(X1, y, rcond=None)
        res_ = y - X1 @ bta; s2 = res_ @ res_ / (len(y) - 5); se = np.sqrt(np.diag(s2 * np.linalg.inv(X1.T @ X1)))
        r2 = 1 - (res_ @ res_) / np.sum((y - y.mean()) ** 2)
        r["etki"] = {k: dict(bps_birim=float(bta[j + 1] * 100), t=float(bta[j + 1] / se[j + 1])) for j, k in enumerate(KUR)}
        r["etki_r2"] = float(r2); r["etki_n"] = int(len(y))
        res[h] = r
    return res


# ---------------------------------------------------------------- 4. SEPET (BofA hisseler arası) + XU030
def sepet(S):
    out = {}
    for k in ["bofa", "ykr", "grm", "iym"]:
        d = {}
        for i, a in enumerate(HIS):
            for b in HIS[i + 1:]:
                xa = [g["f"][k] for g in S[a]["gunler"]]; xb = [g["f"][k] for g in S[b]["gunler"]]
                assert [g["gun"] for g in S[a]["gunler"]] == [g["gun"] for g in S[b]["gunler"]]
                real = corr_lag(xa, xb, 0)
                null = [corr_lag(xa, [np.roll(x, int(rng.integers(20, TC - 20))) for x in xb], 0) for _ in range(200)]
                z, p = zp(real, null)
                d[f"{a}-{b}"] = dict(r=real, z=z)
        # XU030 getirisi ile (eşzamanlı ve kurum önde 1 dk)
        for hh in HIS:
            gl = S[hh]["gunler"]
            rx = [np.concatenate([[np.nan], np.diff(np.log(g["X"][:TC]) * 100)]) for g in gl]
            d[f"{hh}~XU030"] = dict(r0=corr_lag([g["f"][k] for g in gl], rx, 0), r1=corr_lag([g["f"][k] for g in gl], rx, 1), rm1=corr_lag([g["f"][k] for g in gl], rx, -1))
        out[k] = d
    return out


# ---------------------------------------------------------------- 5. HİSSE DİNAMİĞİ (gün tablosu, kapanış seansı, saat)
def dinamik(S):
    out = {}
    for h in HIS:
        gl = S[h]["gunler"]; o = {"gunler": [], "saat": {}, "kapanis_pay": {}, "acilis": {}}
        for g in gl:
            son = {k: g["Cf"][k][~np.isnan(g["Cf"][k])][-1] if np.any(~np.isnan(g["Cf"][k])) else np.nan for k in KUR}
            c1759 = {k: g["Cf"][k][TC - 1] for k in KUR}
            vtot = g["Vf"][~np.isnan(g["Vf"])][-1] if np.any(~np.isnan(g["Vf"])) else np.nan
            o["gunler"].append(dict(gun=g["gun"], bas=f"{(B + g['fv']) // 60:02d}:{(B + g['fv']) % 60:02d}", getiri=float(g["Eraw"][TC - 1]),
                                     ar_getiri=float(g["E"][TC - 1]),
                                     net_mn={k: float(son[k] / 1e6) for k in KUR}, kapanis_mn={k: float((son[k] - c1759[k]) / 1e6) for k in KUR},
                                     acilis_mn={k: float(g["acilis"][k] / 1e6) if g["acilis"] else None for k in KUR},
                                     hacim_mn=float(vtot / 1e6) if not np.isnan(vtot) else None))
        # saat bazında aktiflik (|f| ortalaması / gün ortalaması) ve fiyatla aynı yön oranı
        for k in KUR:
            sa = {}
            for hr in range(10, 18):
                a, b = (hr - 10) * 60, (hr - 9) * 60
                act = np.nanmean(np.concatenate([np.abs(g["fz"][k][a:b]) for g in gl]))
                sa[hr] = float(act)
            tot = np.mean(list(sa.values())); o["saat"][k] = {hr: v / tot for hr, v in sa.items()}
        out[h] = o
    return out


# ---------------------------------------------------------------- 6. İMZA KURALI (gün-dışı)
def imza_testi(S):
    """Özellik t anında: a = net[t-4..t] (5 dk), b = net[t-29..t-5] (25 dk), p = fiyat[t-29..t] (arındırılmış).
    Kalıplar (long; short aynası): sade a>=qa; devam a>=qa & b>=qb; donus a>=qa & b<=-qb; emilim b<=-qb & p>=0 (satış var, fiyat düşmüyor)."""
    KAL = ["sade", "devam", "donus", "emilim"]; QS = [0.8, 0.9]; Hh = 15
    rows = []  # (h, gi, i, k, a, b, p, fwd15, fwd30)
    for h in HIS:
        for gi, g in enumerate(S[h]["gunler"]):
            for i in range(30, TC - Hh - 2):
                for k in KUR:
                    Cf = g["Cf"][k]
                    a = Cf[i] - Cf[i - 5]; b = Cf[i - 5] - Cf[i - 30]
                    if np.isnan(a) or np.isnan(b):
                        continue
                    rows.append((h, gi, i, k, a / S[h]["sc"][k], b / S[h]["sc"][k], g["E"][i] - g["E"][i - 30], fwd(g["E"], i, 15), fwd(g["E"], i, 30)))
    df = pd.DataFrame(rows, columns=["h", "gi", "i", "k", "a", "b", "p", "f15", "f30"])
    gunler = sorted(df.gi.unique())

    def sinyal(d, k, kal, q, yon, ref):
        r = ref[(ref.k == k)]
        qa = np.quantile(yon * r.a, q); qb = np.quantile(np.abs(r.b), q)
        x = d[d.k == k]; A, Bb, Pp = yon * x.a, yon * x.b, yon * x.p
        if kal == "sade": m = A >= qa
        elif kal == "devam": m = (A >= qa) & (Bb >= qb * 0.5)
        elif kal == "donus": m = (A >= qa) & (Bb <= -qb * 0.5)
        else: m = (Bb <= -qb) & (Pp >= 0)
        x = x[m]
        # çakışmasız: hisse-gün içinde 15 dk atla
        keep, last = [], {}
        for idx, rr in x.sort_values(["h", "gi", "i"]).iterrows():
            key = (rr.h, rr.gi)
            if rr.i - last.get(key, -999) >= Hh:
                keep.append(idx); last[key] = rr.i
        return x.loc[keep]

    def perf(sg, yon):
        f = yon * sg.f15.dropna()
        return len(f), (f.mean() if len(f) else np.nan), (np.mean(f > 0) * 100 if len(f) else np.nan)

    tam = []
    for k in KUR:
        for kal in KAL:
            for q in QS:
                for yon in (1, -1):
                    sg = sinyal(df, k, kal, q, yon, df); n, m, hit = perf(sg, yon)
                    tam.append(dict(kurum=k, kalip=kal, q=q, yon="long" if yon == 1 else "short", n=n, f15=m, isabet=hit, net=m - MALIYET if n else np.nan))
    # gün-dışı seçim
    oos = {1: [], -1: []}
    secimler = []
    for tg in gunler:
        tr, te = df[df.gi != tg], df[df.gi == tg]
        for yon in (1, -1):
            best, bm = None, -9
            for k in KUR:
                for kal in KAL:
                    for q in QS:
                        sg = sinyal(tr, k, kal, q, yon, tr); n, m, _ = perf(sg, yon)
                        if n >= 8 and m > bm:
                            best, bm = (k, kal, q), m
            if best is None:
                continue
            secimler.append(dict(test_gun=int(tg), yon=yon, kural=f"{best[0]}/{best[1]}/{best[2]}", egitim_f15=float(bm)))
            sg = sinyal(te, *best, yon, tr)
            oos[yon] += list(yon * sg.f15.dropna())
    # rastgele giriş kıyası: aynı gün sayısı kadar, her dakika
    base = df[df.k == "bofa"].f15.dropna()
    out = dict(tam=sorted(tam, key=lambda r: -(r["f15"] if r["f15"] == r["f15"] else -9))[:12],
               tam_hepsi=tam, secimler=secimler, rastgele_f15=float(base.mean()), rastgele_sd=float(base.std()))
    for yon in (1, -1):
        a = np.array(oos[yon])
        bs = [np.mean(rng.choice(yon * base.values, len(a))) for _ in range(2000)] if len(a) else []
        z, p = zp(a.mean(), bs) if len(a) else (np.nan, np.nan)
        out["oos_long" if yon == 1 else "oos_short"] = dict(n=int(len(a)), f15=float(a.mean()) if len(a) else None,
            isabet=float(np.mean(a > 0) * 100) if len(a) else None, net=float(a.mean() - MALIYET) if len(a) else None, z_rastgele=z, p=p)
    return out


# ---------------------------------------------------------------- GRAFİKLER
def grafikler(S, OP, LL, H):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    GRAF.mkdir(parents=True, exist_ok=True)
    renk = {"bofa": "#1f5fbf", "ykr": "#d4a017", "grm": "#2e8b57", "iym": "#c0392b"}
    x = np.arange(-60, 31)
    for yon in ("yukari", "asagi"):
        fig, ax = plt.subplots(3, 1, figsize=(10, 11), sharex=True)
        for j, h in enumerate(HIS):
            d = OP[h].get(yon)
            if not d:
                continue
            a = ax[j]
            for k in KUR:
                fark = np.nancumsum(np.array(d["profil"][k]) - np.array(d["profil_k"][k])) * S[h]["sc"][k] / 1e6
                a.plot(x, fark, color=renk[k], lw=2, label=KAD[k])
            a.axvline(0, color="k", ls="--", lw=1); a.axhline(0, color="gray", lw=0.6)
            a2 = a.twinx(); a2.plot(x, d["fiyat"], color="k", lw=1.2, alpha=0.6, label="fiyat (arındırılmış %)"); a2.set_ylabel("fiyat % (siyah)")
            a.set_ylabel("kümülatif net − kontrol (mn TL, olay başına)")
            a.set_title(f"{h}: {'YUKARI' if yon == 'yukari' else 'AŞAĞI'} hareket öncesi/sırası (n={d['n']}); 0 = hareket başı")
            if j == 0:
                a.legend(loc="upper left", fontsize=8)
        ax[-1].set_xlabel("dakika (olaya göre)")
        fig.tight_layout(); fig.savefig(GRAF / f"olay_{yon}.png", dpi=110); plt.close(fig)
    # lead-lag: kurum → fiyat (1 dk)
    fig, ax = plt.subplots(1, 3, figsize=(14, 4), sharey=True)
    for j, h in enumerate(HIS):
        for k in KUR:
            d = LL[h]["1dk"]["kurum_fiyat"][k]; ls = sorted(int(l) for l in d)
            ax[j].plot(ls, [d[str(l)] for l in ls], marker="o", color=renk[k], label=KAD[k])
        ax[j].axvline(0, color="k", lw=0.6); ax[j].axhline(0, color="gray", lw=0.6)
        ax[j].set_title(f"{h}: corr(akış t, getiri t+lag)"); ax[j].set_xlabel("lag dk (+ = akış önde)")
    ax[0].legend(fontsize=8); fig.tight_layout(); fig.savefig(GRAF / "kurum_fiyat_lag.png", dpi=110); plt.close(fig)
    # örnek gün: KCHOL en büyük yukarı hareketi olan gün
    h = "KCHOL"; ev = [e for e in H[h]["ev"] if e[2] == 1]
    gl = S[h]["gunler"]
    if ev:
        gi, i, _ = max(ev, key=lambda e: gl[e[0]]["E"][e[1] + 15] - gl[e[0]]["E"][e[1]])
        g = gl[gi]; t = np.arange(TC)
        fig, ax = plt.subplots(2, 1, figsize=(12, 7), sharex=True)
        ax[0].plot(t, g["P"][:TC], color="k"); ax[0].set_title(f"KCHOL {g['gun']}: fiyat (en büyük yukarı hareket {B // 60 + (i) // 60:02d}:{i % 60:02d})")
        for e in H[h]["ev"]:
            if e[0] == gi:
                ax[0].axvline(e[1], color="g" if e[2] == 1 else "r", ls="--", lw=0.8)
        for k in KUR:
            ax[1].plot(t, g["Cf"][k][:TC] / 1e6, color=renk[k], label=KAD[k])
        ax[1].axhline(0, color="gray", lw=0.6); ax[1].set_ylabel("kümülatif net mn TL"); ax[1].legend(fontsize=8)
        tick = list(range(0, TC, 60)); ax[1].set_xticks(tick); ax[1].set_xticklabels([f"{10 + q // 60}:00" for q in tick])
        fig.tight_layout(); fig.savefig(GRAF / "ornek_gun_KCHOL.png", dpi=110); plt.close(fig)


def yalniz_grafik():
    """Hızlı kip: profiller permütasyona bağlı değil; lead-lag JSON'dan. Tablo/JSON değişmez."""
    global NPERM
    NPERM = 4
    S = yukle(); H = hareketler(S); OP = olay_profili(S, H)
    LL = json.loads(OUT.read_text(encoding="utf-8"))["leadlag"]
    grafikler(S, OP, LL, H); print("grafikler yazildi", GRAF)


def main():
    import sys
    if "--grafik" in sys.argv:
        return yalniz_grafik()
    S = yukle()
    print("beta:", {h: round(S[h]["beta"], 2) for h in HIS})
    SR = seri_analiz(S); print("seri tamam")
    H = hareketler(S)
    print("hareket esik %:", {h: (round(H[h]["up"], 2), round(H[h]["dn"], 2), sum(1 for e in H[h]["ev"] if e[2] == 1), sum(1 for e in H[h]["ev"] if e[2] == -1)) for h in HIS})
    OP = olay_profili(S, H); print("olay tamam")
    LL = leadlag(S); print("leadlag tamam")
    SP = sepet(S)
    DN = dinamik(S)
    IM = imza_testi(S); print("imza tamam")
    grafikler(S, OP, LL, H)

    def cv(o):
        if isinstance(o, dict):
            return {str(k): cv(v) for k, v in o.items()}
        if isinstance(o, (list, tuple)):
            return [cv(v) for v in o]
        if isinstance(o, (np.floating, float)):
            return None if np.isnan(o) else round(float(o), 4)
        if isinstance(o, np.integer):
            return int(o)
        return o
    ozet = dict(beta={h: S[h]["beta"] for h in HIS}, olcek_tl={h: S[h]["sc"] for h in HIS}, seri=SR,
                hareket={h: dict(up=H[h]["up"], dn=H[h]["dn"], ev=[(S[h]["gunler"][gi]["gun"], f"{(B + i) // 60:02d}:{(B + i) % 60:02d}", y) for gi, i, y in H[h]["ev"]]) for h in HIS},
                olay={h: {y: {kk: vv for kk, vv in d.items() if kk not in ("profil", "profil_k", "fiyat")} for y, d in OP[h].items()} for h in HIS},
                leadlag=LL, sepet=SP, dinamik=DN, imza=IM)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(cv(ozet), ensure_ascii=False, indent=1), encoding="utf-8")
    print("yazildi", OUT)


if __name__ == "__main__":
    main()
