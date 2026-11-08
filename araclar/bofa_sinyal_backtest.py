"""BofA (MLB) erken uyarı / teyitli al backtesti, BIST30 dakikalık. ÖN KAYIT: C:/dev/_notlar/akd30/dakika/BACKTEST_KAYIT.md (koşudan önce yazıldı).
LLM'siz. Yükleme evrensel_analiz.yukle_hepsi (kopya yok). Kullanım: python bofa_sinyal_backtest.py [--perm 1000] [--asama olasilik|sinyal|hepsi]
Çıktı: veri/bofa_sinyal_olasilik.json, veri/bofa_sinyal_sonuc.json (+ özet stdout ≤40 satır)."""
from __future__ import annotations
import json, sys, time, pickle, os
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parent))
import holding_analiz as H
import evrensel_analiz as E
from bofa_davranis import BIST30

VERI = H.CIKTI
N = 1100
M_LO, M_HI = 630, 1020           # sinyal anı 10:30-17:00
MM = np.arange(M_LO, M_HI + 1)
NM = len(MM)
KAPANIS = 1090
SEED = 20261107
FN = ["f1_pay15", "f2_ivme", "f3_sureklilik", "f4_kum_pay", "f5_pasif", "f6_hacim", "f7a_sabah", "f7c_aksam", "f8_goreli", "f9_taban", "f10_oncekigetiri"]
NF = len(FN)
COST = 0.001
EXITS = ["h15", "h30", "h60", "kapanis", "stophedef"]


def pay_w(L, P, Hh, W):
    out = np.full(N, np.nan)
    with np.errstate(all="ignore"):
        dH = Hh[W:] - Hh[:-W]
        v = (L[W:] - L[:-W]) * P[W:] / dH
        v[~(dH > 0)] = np.nan
    out[W:] = v
    return out


def geri(a, k):          # out[m] = a[m-k]
    if k == 0: return a.copy()
    o = np.full_like(a, np.nan); o[k:] = a[:-k]; return o


def ileri(a, k):         # out[m] = a[m+k]
    if k == 0: return a.copy()
    o = np.full_like(a, np.nan); o[:-k] = a[k:]; return o


def yukle_yogun():
    onb = VERI / "bofa_sinyal_onbellek.pkl"
    if onb.exists(): return pickle.loads(onb.read_bytes())
    t0 = time.time()
    D = E.yukle_hepsi(set(BIST30))
    sds = []
    for hs in BIST30:
        for d in D.get(hs, []):
            t, L, Hh = d["t"], d["L"], d["H"]
            m = np.arange(N); j = np.searchsorted(t, m, side="right") - 1
            ok = (j >= 0) & (m - t[np.clip(j, 0, None)] <= 3)
            Ld = np.full((L.shape[0], N), np.nan); Ld[:, ok] = L[:, j[ok]]
            Hd = np.full(N, np.nan); Hd[ok] = Hh[j[ok]]
            sds.append({"hs": hs, "gun": d["gun"], "kur": d["kur"], "L": Ld.astype(np.float32), "H": Hd, "P": d["pmf"], "X": d["xmf"], "pm": d["pm"], "t0": int(t[0]) if len(t) else 0})
    out = {"sds": sds}
    onb.write_bytes(pickle.dumps(out)); print(f"yüklendi {len(sds)} hisse-gün, {time.time()-t0:.0f} sn")
    return out


class Veri:
    def __init__(self):
        self.sds = yukle_yogun()["sds"]
        self.S = len(self.sds)
        self.gunler = sorted({s["gun"] for s in self.sds})
        self.gi = np.array([self.gunler.index(s["gun"]) for s in self.sds])
        self.hs = [s["hs"] for s in self.sds]
        self.kurum = sorted({k for s in self.sds for k in s["kur"]})
        # ortak (kurum-bağımsız) diziler
        self.P = np.array([s["P"] for s in self.sds]); self.X = np.array([s["X"] for s in self.sds]); self.Hh = np.array([s["H"] for s in self.sds])
        self.LM = np.array([self.satir(s, "MLB") for s in self.sds])
        self.pay15 = np.array([pay_w(self.LM[i], self.P[i], self.Hh[i], 15) for i in range(self.S)])
        self.pay5 = np.array([pay_w(self.LM[i], self.P[i], self.Hh[i], 5) for i in range(self.S)])
        self.conc15 = np.full((self.S, N), np.nan)
        with np.errstate(all="ignore"):
            self.conc15[:, 15:] = ((self.P[:, 15:] / self.P[:, :-15] - 1) - (self.X[:, 15:] / self.X[:, :-15] - 1)) * 100
        self.rol_momentler()

    def satir(self, s, k):
        if k in s["kur"]: return s["L"][s["kur"].index(k)].astype(float)
        o = np.zeros(N); o[np.isnan(s["H"])] = np.nan; return o

    def rol_momentler(self):
        """(gün, kurum) -> [n, Σx, Σy, Σxx, Σyy, Σxy]; x=kurum pay15, y=eşzamanlı 15dk arındırılmış getiri; 5 dk ızgara, 10:30-17:00."""
        self.mom = {}
        m5 = np.arange(M_LO, M_HI + 1, 5)
        for i, s in enumerate(self.sds):
            P, Hh = self.P[i], self.Hh[i]
            y = self.conc15[i, m5]
            for r, k in enumerate(s["kur"]):
                if k == "MLB": continue
                L = s["L"][r].astype(float)
                x = pay_w(L, P, Hh, 15)[m5]
                ok = np.isfinite(x) & np.isfinite(y)
                if ok.sum() < 5: continue
                x = np.clip(x[ok], -1, 1); yy = y[ok]
                a = self.mom.setdefault((int(self.gi[i]), k), np.zeros(6))
                a += [len(x), x.sum(), yy.sum(), (x * x).sum(), (yy * yy).sum(), (x * yy).sum()]

    def pasif_set(self, egitim_gunleri):
        top = {}
        for (g, k), a in self.mom.items():
            if g in egitim_gunleri: top[k] = top.get(k, np.zeros(6)) + a
        out = []
        for k, a in top.items():
            n, sx, sy, sxx, syy, sxy = a
            if n < 300: continue
            r = (sxy - sx * sy / n) / np.sqrt(max((sxx - sx * sx / n) * (syy - sy * sy / n), 1e-18))
            if r <= -0.10: out.append(k)
        return sorted(out)

    def lp(self, i, kset):
        s = self.sds[i]; idx = [s["kur"].index(k) for k in kset if k in s["kur"]]
        if not idx: return np.where(np.isnan(self.Hh[i]), np.nan, 0.0)
        return s["L"][idx].astype(float).sum(0)

    def ozellik(self, d, kset):
        """F[S, NM, NF] (d-yönlü), ayrıca ham yardımcılar."""
        S = self.S
        F = np.full((S, NM, NF), np.nan)
        thr = 0.02
        breadth = np.zeros((self.S, N))
        cnt = {}
        for i in range(S):
            p = self.pay15[i]
            b = (d * p >= thr).astype(float); b[~np.isfinite(p)] = np.nan
            breadth[i] = b
        tab = np.full((len(self.gunler), N), np.nan)
        for g in range(len(self.gunler)):
            tab[g] = np.nansum(breadth[self.gi == g], axis=0)
        raw = {}
        for i in range(S):
            P, X, Hh, LM = self.P[i], self.X[i], self.Hh[i], self.LM[i]
            p15, p5 = self.pay15[i], self.pay5[i]
            f1 = np.clip(p15, -1, 1)
            f2 = f1 - geri(f1, 15)
            f3 = sum((d * geri(p5, 5 * j) > 0).astype(float) for j in range(3)); f3 = np.where(np.isfinite(p5), f3, np.nan)
            with np.errstate(all="ignore"):
                kum = np.clip(LM * P / Hh, -1, 1)
                lp = self.lp(i, kset)
                f5 = -np.clip(pay_w(lp, P, Hh, 15), -1, 1)
                hr = np.zeros(N); hr[15:] = (Hh[15:] - Hh[:-15]) / 15
                f6 = np.clip(hr / (Hh / np.maximum(np.arange(N) - 580, 1)), 0, 10)
                j0 = int(np.nanargmin(np.where(np.isfinite(P), np.arange(N), 1e9))); p0, x0 = P[j0], X[j0]
                f8 = ((P / p0 - 1) - (X / x0 - 1)) * 100
            f10 = self.conc15[i]
            m = MM
            cols = [d * f1, d * f2, f3, d * kum, d * f5, f6, (np.arange(N) < 720).astype(float), (np.arange(N) >= 840).astype(float), d * f8, tab[self.gi[i]], d * f10]
            for c, a in enumerate(cols): F[i, :, c] = a[m]
            raw[i] = {"kum": kum, "f5": d * f5, "f8": d * f8, "p15_geri": d * geri(p15, 15), "f6": f6, "f10": d * f10}
        return F, raw

    def hedefler(self, d):
        """YF, YR5/15/30: (S,NM) bool."""
        Y = {}
        yf = np.array([ileri(self.pay15[i], 15)[MM] for i in range(self.S)])
        Y["YF"] = np.where(np.isfinite(yf), d * yf >= 0.05, False)
        for h in (5, 15, 30):
            e = MM + 1
            r = ((self.P[:, e + h] / self.P[:, e] - 1) - (self.X[:, e + h] / self.X[:, e] - 1)) * d
            Y[f"YR{h}"] = r > 0
        return Y


def fit(X, y, lam=1.0, it=30):
    A = np.c_[np.ones(len(X)), X]; w = np.zeros(A.shape[1]); R = np.eye(A.shape[1]) * lam; R[0, 0] = 0
    for _ in range(it):
        z = np.clip(A @ w, -30, 30); p = 1 / (1 + np.exp(-z)); W = p * (1 - p) + 1e-6
        w = w + np.linalg.solve(A.T @ (A * W[:, None]) + R, A.T @ (y - p) - R @ w)
    return w


def skorla(w, mu, sd, X):
    Z = np.clip((X - mu) / sd, -4, 4)
    return 1 / (1 + np.exp(-np.clip(np.c_[np.ones(len(Z)), Z] @ w, -30, 30)))


def auc_rank(rk, y):
    n1 = y.sum(); n0 = len(y) - n1
    if n1 < 20 or n0 < 20: return np.nan
    return float((rk[y.astype(bool)].sum() - n1 * (n1 + 1) / 2) / (n1 * n0))


def ranks(s):
    o = np.argsort(s, kind="mergesort"); r = np.empty(len(s)); r[o] = np.arange(1, len(s) + 1); return r


def cv_skor(V, d, hedef_adlari, nperm):
    """Gün-dışı skorlar. Dönüş: skor{hedef}[S,NM], pasif setleri, Fkat[gün](F,raw), Y."""
    Y = V.hedefler(d)
    gun_n = len(V.gunler)
    skor = {h: np.full((V.S, NM), np.nan) for h in hedef_adlari}
    kat = {}
    for te in range(gun_n):
        egit = [g for g in range(gun_n) if g != te]
        kset = V.pasif_set(set(egit))
        F, raw = V.ozellik(d, kset)
        kat[te] = {"kset": kset, "raw": raw, "F": F}
        tr = np.isin(V.gi, egit); tst = V.gi == te
        grid = (np.arange(NM) % 5 == 0)
        Ftr = F[tr][:, grid].reshape(-1, NF)
        ok = np.isfinite(Ftr).all(1)
        mu = Ftr[ok].mean(0); sd = Ftr[ok].std(0) + 1e-9
        for h in hedef_adlari:
            ytr = Y[h][tr][:, grid].reshape(-1)[ok].astype(float)
            w = fit(np.clip((Ftr[ok] - mu) / sd, -4, 4), ytr)
            Fte = F[tst].reshape(-1, NF)
            s = np.full(len(Fte), np.nan); okt = np.isfinite(Fte).all(1)
            s[okt] = skorla(w, mu, sd, Fte[okt])
            skor[h][tst] = s.reshape(-1, NM)
            kat[te][f"mu"] = mu; kat[te]["sd"] = sd
            kat[te].setdefault("w", {})[h] = w
            # eğitim skorları (eşik için)
            str_ = skorla(w, mu, sd, Ftr[ok]); kat[te].setdefault("trskor", {})[h] = str_
    return skor, kat, Y


def perm_auc(skor, y, gi, nperm, rng_u):
    """Skor sabit; hedef gün içinde dairesel kaydırılır (hisseler arası ortak kesir)."""
    ok = np.isfinite(skor)
    rk = np.zeros(skor.shape); rk[ok] = ranks(skor[ok])
    def a(yy):
        m = ok
        r = rk[m]; yv = yy[m]
        n1 = yv.sum(); n0 = len(yv) - n1
        return (r[yv].sum() - n1 * (n1 + 1) / 2) / (n1 * n0)
    # rank'ı yalnız ok üzerinde yeniden sıralamak gerekmez: maske sabit
    obs = a(y)
    nulls = np.empty(nperm)
    for p in range(nperm):
        yy = y.copy()
        for g in np.unique(gi):
            s = int(rng_u[p, g] * NM)
            blk = y[gi == g]; yy[gi == g] = np.roll(blk, s, axis=1)
        nulls[p] = a(yy)
    return obs, nulls


def olasilik(V, nperm):
    rng_u = np.random.default_rng(SEED).random((nperm, len(V.gunler)))
    cikti = {}
    for d, ad in ((1, "long"), (-1, "short")):
        skor, kat, Y = cv_skor(V, d, ["YF", "YR5", "YR15", "YR30"], nperm)
        r = {"pasif_setleri": {int(k): v["kset"] for k, v in kat.items()}, "auc": {}}
        for h in ("YF", "YR5", "YR15", "YR30"):
            ok = np.isfinite(skor[h]); sh = skor[h]
            obs, nul = perm_auc(sh, Y[h], V.gi, nperm, rng_u)
            gun_auc = []
            for g in range(len(V.gunler)):
                mk = (V.gi == g)
                s_, y_ = sh[mk], Y[h][mk]; o = np.isfinite(s_)
                gun_auc.append(round(auc_rank(ranks(s_[o]), y_[o]), 3))
            p = float(((nul >= obs).sum() + 1) / (nperm + 1))
            tek = {}
            for c, fa in enumerate(FN):
                F = np.concatenate([kat[g]["F"][V.gi == g][:, :, c].reshape(-1) for g in range(len(V.gunler))])
                yy = np.concatenate([Y[h][V.gi == g].reshape(-1) for g in range(len(V.gunler))])
                o = np.isfinite(F)
                tek[fa] = round(auc_rank(ranks(F[o]), yy[o]), 3)
            r["auc"][h] = {"havuz": round(obs, 3), "p": round(p, 3), "null_ort": round(float(nul.mean()), 3), "null_sd": round(float(nul.std()), 4), "gunluk": gun_auc, "tek_ozellik": tek, "baz_orani": round(float(Y[h][ok].mean()), 3)}
        cikti[ad] = r
        cikti[ad + "_skor"] = (skor, kat, Y)
    return cikti


def getiri_dizileri(V, d):
    """Her (sd, giriş dk e) için d-yönlü getiri (kesir): ham ve XU-arındırılmış, 5 çıkış. R[ad][sd, e] (e ∈ 0..N-1, NaN dışı)."""
    P, X = V.P, V.X
    R, RA = {}, {}
    for h in (15, 30, 60):
        a = np.full((V.S, N), np.nan); b = np.full((V.S, N), np.nan)
        with np.errstate(all="ignore"):
            a[:, :-h] = d * (P[:, h:] / P[:, :-h] - 1)
            b[:, :-h] = a[:, :-h] - d * (X[:, h:] / X[:, :-h] - 1)
        R[f"h{h}"], RA[f"h{h}"] = a, b
    with np.errstate(all="ignore"):
        R["kapanis"] = d * (P[:, [KAPANIS]] / P - 1); RA["kapanis"] = R["kapanis"] - d * (X[:, [KAPANIS]] / X - 1)
    # stop -%0,6 / hedef +%1,0, 60 dk
    sh = np.lib.stride_tricks.sliding_window_view(P, 61, axis=1)       # (S, N-60, 61)
    with np.errstate(all="ignore"):
        g = d * (sh[:, :, 1:] / sh[:, :, :1] - 1)
    st = np.full((V.S, N), np.nan); sa = np.full((V.S, N), np.nan)
    n = g.shape[1]
    hit_s = g <= -0.006; hit_t = g >= 0.010
    first_s = np.where(hit_s.any(2), hit_s.argmax(2), 99); first_t = np.where(hit_t.any(2), hit_t.argmax(2), 99)
    res = np.where(first_s <= first_t, np.where(first_s < 99, -0.006, g[:, :, -1]), 0.010)
    res = np.where((first_s == 99) & (first_t == 99), g[:, :, -1], res)
    st[:, :n] = res
    R["stophedef"] = st
    # XU arındırma: stop/hedefte çıkış dakikası bazında
    kmin = np.minimum(first_s, first_t); kmin = np.where(kmin == 99, 59, kmin)
    shx = np.lib.stride_tricks.sliding_window_view(X, 61, axis=1)
    xr = np.take_along_axis(shx, (kmin + 1)[:, :, None], axis=2)[:, :, 0] / shx[:, :, 0] - 1
    sa[:, :n] = st[:, :n] - d * xr
    RA["stophedef"] = sa
    return R, RA


def olaylar(V, d, skor, kat, Y, q):
    """Tüm sinyal aileleri için olay listeleri: {ad: [(sd, t_minute)]} (gün-dışı). Durulma 30 dk."""
    ev = {}
    def ekle(ad, mask_sd_m, i):
        pass
    gun_n = len(V.gunler)
    kosul = {}
    for te in range(gun_n):
        k = kat[te]; raw = k["raw"]; trs = k["trskor"]["YF"]
        idx = np.where(V.gi == te)[0]
        thrs = {qq: np.quantile(trs, qq) for qq in (0.80, 0.90, 0.95)}
        for i in idx:
            sc = skor["YF"][i]; F = k["F"][i]                  # (NM, NF)
            r = raw[i]
            f10 = F[:, 10]; f5 = F[:, 4]; f9 = F[:, 9]
            p15g = r["p15_geri"][MM]; kum = d * r["kum"][MM]; f8 = F[:, 8]; f6 = F[:, 5]
            ok = np.isfinite(sc)
            c = {}
            for qq in (0.80, 0.90, 0.95):
                e = ok & (sc >= thrs[qq]) & (f10 <= 0.20)
                t1 = e & (f5 >= 0.02); t2 = e & (p15g >= 0.02); t3 = e & (f9 >= 6)
                nn = t1.astype(int) + t2 + t3
                tag = {0.80: "q80", 0.90: "q90", 0.95: "q95"}[qq]
                c[f"E_{tag}"] = e; c[f"T23_{tag}"] = e & (nn >= 2)
                if qq == 0.90: c["T1"], c["T2"], c["T3"] = t1, t2, t3
            c["G"] = np.isfinite(kum) & (kum >= 0.20) & (f8 >= 0.5)
            c["G2"] = np.isfinite(F[:, 0]) & (F[:, 0] >= 0.20) & (f10 >= 0.5)      # SAPMA-1: pencere payi >=%20 ve onceki 15dk >= +%0,5 (alip yukseldikten sonra)
            c["V"] = np.isfinite(f6) & (f6 >= 3)
            c["P"] = np.isfinite(f5) & (f5 >= 0.05)
            for ad, m in c.items():
                m = np.where(np.isfinite(m.astype(float)), m, False)
                ev.setdefault(ad, []).extend((int(i), int(MM[j])) for j in durulma(np.where(m)[0]))
    return ev


def durulma(js, gap=30):
    out, last = [], -10 ** 9
    for j in js:
        if j - last >= gap: out.append(j); last = j
    return out


# ===================== DEĞERLENDİRME =====================
SABIT_GIRIS_LO, SABIT_GIRIS_HI = M_LO + 1, 1030


def olcu(r, ra, sd, gi, hs):
    n = len(r)
    if n == 0: return {"n": 0}
    kaz = r[r > 0].sum(); kay = -r[r < 0].sum()
    gun_m = {}
    for g in np.unique(gi): gun_m[int(g)] = float(r[gi == g].mean())
    his = {}
    for h in set(hs): his[h] = float(r[np.array(hs) == h].mean())
    return {"n": int(n), "net_ort_%": round(float(r.mean() * 100), 3), "net_xu_ort_%": round(float(ra.mean() * 100), 3), "isabet_%": round(float((r > 0).mean() * 100), 1),
            "kar_carpani": round(float(kaz / kay), 2) if kay > 0 else None, "gun_poz": int(sum(v > 0 for v in gun_m.values())), "gun_sinyalli": len(gun_m),
            "hisse_n": len(his), "hisse_poz": int(sum(v > 0 for v in his.values()))}


def shift_null(ev_sd, ev_e, ev_g, Rx, nperm, rng_u, gun_n):
    L = SABIT_GIRIS_HI - SABIT_GIRIS_LO + 1
    sh = np.floor(rng_u * L).astype(int)          # (nperm, gun)
    out = np.empty(nperm)
    base = ev_e - SABIT_GIRIS_LO
    for p in range(nperm):
        e2 = SABIT_GIRIS_LO + (base + sh[p, ev_g]) % L
        v = Rx[ev_sd, e2]
        out[p] = np.nanmean(v)
    return out


def rastgele_taban(V, ev_counts, R, nperm, rng):
    """Her hisse-gün için rastgele zaman permütasyonu (paylaşılan); varyant sayımı kadar ilk c dakika."""
    return None


def degerlendir(V, d, ev, R, RA, nperm, rng_u):
    gun_n = len(V.gunler)
    sonuc = {}
    pl = []
    # rastgele permütasyonlar (paylaşılan)
    rng = np.random.default_rng(SEED + 7)
    sdler = sorted({s for lst in ev.values() for s, _ in lst})
    perm_rnd = {i: np.argsort(rng.random((nperm, NM)), axis=1).astype(np.int16) for i in sdler}
    for ad, lst in ev.items():
        if not lst: sonuc[ad] = {"n": 0}; continue
        sd = np.array([s for s, _ in lst]); t = np.array([x for _, x in lst]); e = t + 1
        gi = V.gi[sd]; hs = [V.hs[s] for s in sd]
        o = {"cikis": {}, "gecikme": {}, "maliyet": {}}
        for x in EXITS:
            r = R[x][sd, e] - COST; ra = RA[x][sd, e] - COST
            ok = np.isfinite(r) & np.isfinite(ra)
            if ok.sum() == 0: continue
            m = olcu(r[ok], ra[ok], sd[ok], gi[ok], [h for h, k in zip(hs, ok) if k])
            nul = shift_null(sd[ok], e[ok], gi[ok], R[x] - COST, nperm, rng_u, gun_n)
            obs = float(r[ok].mean())
            m["p_kayma"] = round(float(((nul >= obs).sum() + 1) / (nperm + 1)), 4)
            m["null_ort_%"] = round(float(nul.mean() * 100), 3)
            # rastgele zaman tabanı (aynı hisse-gün sayısı)
            cnt = {}
            for s_ in sd[ok]: cnt[int(s_)] = cnt.get(int(s_), 0) + 1
            tot = np.zeros(nperm); nt = 0
            for s_, c in cnt.items():
                idx = MM[perm_rnd[s_][:, :c].astype(int)] + 1
                v = (R[x] - COST)[s_][idx]
                tot += np.nansum(v, axis=1); nt += c
            rnd = tot / nt
            m["rastgele_ort_%"] = round(float(rnd.mean() * 100), 3); m["p_rastgele"] = round(float(((rnd >= obs).sum() + 1) / (nperm + 1)), 4)
            o["cikis"][x] = m
            pl.append((f"{d}|{ad}|{x}", m["p_kayma"]))
        # gecikme δ ve maliyet duyarlılığı (h30)
        for dl in (0, 1, 2, 3):
            r = R["h30"][sd, e + dl]
            ok = np.isfinite(r)
            o["gecikme"][f"d{dl}"] = round(float(r[ok].mean() * 100 - COST * 100), 3) if ok.any() else None
        r = R["h30"][sd, e]; ok = np.isfinite(r)
        for c in (0.0005, 0.001, 0.002): o["maliyet"][f"{c*100:.2f}%"] = round(float(r[ok].mean() * 100 - c * 100), 3) if ok.any() else None
        # gecikme maliyeti: önceki 30 dk hareket / sonraki 30 dk
        P = V.P
        pre = d * (P[sd, t] / P[sd, t - 30] - 1); post = R["h30"][sd, e]
        o["once30_%"] = round(float(np.nanmean(pre) * 100), 3); o["sonra30_%"] = round(float(np.nanmean(post) * 100), 3)
        o["gunluk_sinyal"] = round(len(lst) / len(V.sds) * 30 / 1, 2)   # hisse-gün başına ×30 = günlük toplam (30 hisse)
        o["hisse_gun"] = int(len(set(sd.tolist())))
        sonuc[ad] = o
    return sonuc, pl


def bh_say(pl, q=0.10):
    pl = sorted(pl, key=lambda x: x[1]); m = len(pl); cut = -1
    for r, (k, p) in enumerate(pl, 1):
        if p <= q * r / m: cut = r
    return {k for r, (k, p) in enumerate(pl, 1) if r <= cut}


def gec_vs_erken(V, d, ev, R):
    """G olayi icin onceki E (180 dk icinde): oncelik suresi ve giris farki."""
    E_ = {}
    for ad in ("E_q90", "T23_q90"):
        for s, t in ev.get(ad, []): E_.setdefault((ad, s), []).append(t)
    out = {}
    for gad in ("G", "G2"):
        G = ev.get(gad, [])
        for ad in ("E_q90", "T23_q90"):
            lead, diff, bul = [], [], 0
            for s, tg in G:
                ts = [x for x in E_.get((ad, s), []) if 0 <= tg - x <= 180]
                if ts:
                    te = max(ts); bul += 1; lead.append(tg - te); diff.append(d * (V.P[s, tg + 1] / V.P[s, te + 1] - 1) * 100)
            out[gad + "|" + ad] = {"G_n": len(G), "oncesinde_E": bul, "oran_%": round(100 * bul / max(len(G), 1), 1), "oncelik_dk_medyan": float(np.median(lead)) if lead else None,
                                   "G_giris_E_den_pahali_%_ort": round(float(np.mean(diff)), 3) if diff else None}
    return out


def ornekler(V, d, ev, skor, R):
    """Nesnel kural: her günün (03,05,06) en yüksek skorlu E_q90 olayı; sonuç iyi/kötü fark etmez."""
    out = []
    for gun in ("2026-11-03", "2026-11-05", "2026-11-06"):
        gix = V.gunler.index(gun)
        best = None
        for s, t in ev.get("E_q90", []):
            if V.gi[s] != gix: continue
            sc = skor["YF"][s, t - M_LO]
            if best is None or sc > best[0]: best = (sc, s, t)
        if not best: continue
        sc, s, t = best
        P = V.P[s]
        out.append({"gun": gun, "hisse": V.hs[s], "saat": f"{t//60:02d}:{t%60:02d}", "skor": round(float(sc), 3), "bofa_pay15_%": round(float(V.pay15[s, t] * 100), 1),
                    "bofa_kum_pay_%": round(float(V.LM[s, t] * P[t] / V.Hh[s, t] * 100), 1), "fiyat": round(float(P[t + 1]), 2),
                    "onceki30_%": round(float((P[t] / P[t - 30] - 1) * 100), 2), "ileri15_%": round(float(R["h15"][s, t + 1] * 100), 2), "ileri30_%": round(float(R["h30"][s, t + 1] * 100), 2),
                    "ileri60_%": round(float(R["h60"][s, t + 1] * 100), 2), "bofa_sonraki15_pay_%": round(float(ileri(V.pay15[s], 15)[t] * 100), 1),
                    "G_saati": next((f"{x//60:02d}:{x%60:02d}" for ss, x in sorted(ev.get('G', []), key=lambda z: z[1]) if ss == s and x >= t), None)})
    return out


# ===================== UFUK (U1-U3) =====================
def auc_perm_basit(skor, y, gi, nperm, rng_u):
    ok = np.isfinite(skor); rk = np.zeros(skor.shape); rk[ok] = ranks(skor[ok])
    def a(yy):
        r = rk[ok]; yv = yy[ok]; n1 = yv.sum(); n0 = len(yv) - n1
        return (r[yv].sum() - n1 * (n1 + 1) / 2) / (n1 * n0)
    obs = a(y); nul = np.empty(nperm)
    for p in range(nperm):
        yy = y.copy()
        for g in np.unique(gi):
            yy[gi == g] = np.roll(y[gi == g], int(rng_u[p, g] * y.shape[1]), axis=1)
        nul[p] = a(yy)
    return obs, float(((nul >= obs).sum() + 1) / (nperm + 1)), float(((nul <= obs).sum() + 1) / (nperm + 1))


def u1_sepet(V, kat_long, nperm, rng_u):
    gun_n = len(V.gunler)
    A = np.full((gun_n, NM), np.nan); B = np.full((gun_n, NM), np.nan)
    Xg = np.zeros((gun_n, N))
    for g in range(gun_n):
        idx = np.where(V.gi == g)[0]; Xg[g] = V.X[idx[0]]
        A[g] = np.nanmean(np.clip(V.pay15[idx][:, MM], -1, 1), axis=0)
        B[g] = np.nanmean(kat_long[g]["F"][idx][:, :, 4], axis=0)
    out = {}
    for h in (15, 30):
        e = MM + 1
        y = (Xg[:, e + h] / Xg[:, e] - 1) > 0
        for nm, s in (("BofA_sepet_pay15", A), ("pasif_yorgunluk(-f5)", B)):
            gi = np.arange(gun_n)
            ob, pu, pd_ = auc_perm_basit(s, y, gi, nperm, rng_u)
            out[f"{nm}->XU+{h}"] = {"auc": round(ob, 3), "p_ust": round(pu, 3), "p_alt": round(pd_, 3), "baz": round(float(y.mean()), 3)}
    return out


def u2_midas(V, nperm, rng_u, R_long, RA_long):
    """MDS asiri satis/alim (pay15 egitim q5/q95) -> hissenin sonraki +15/+30 getirisi (long yonlu). Esik gun-disi."""
    mds = np.array([V.satir(s, "MDS") if "MDS" in s["kur"] else np.full(N, np.nan) for s in V.sds])
    pm = np.array([pay_w(mds[i], V.P[i], V.Hh[i], 15) for i in range(V.S)])[:, MM]
    pm = np.clip(pm, -1, 1)
    gun_n = len(V.gunler)
    ev = {"MDS_asiri_satis": [], "MDS_asiri_alis": []}
    for te in range(gun_n):
        tr = np.isin(V.gi, [g for g in range(gun_n) if g != te]); v = pm[tr].reshape(-1); v = v[np.isfinite(v)]
        v = v[np.abs(v) > 0.001]
        lo, hi = np.quantile(v, 0.05), np.quantile(v, 0.95)
        for i in np.where(V.gi == te)[0]:
            for nm, m in (("MDS_asiri_satis", np.isfinite(pm[i]) & (pm[i] <= lo)), ("MDS_asiri_alis", np.isfinite(pm[i]) & (pm[i] >= hi))):
                ev[nm].extend((int(i), int(MM[j])) for j in durulma(np.where(m)[0]))
    out = {}; pl = []
    for nm, lst in ev.items():
        sd = np.array([s for s, _ in lst]); t = np.array([x for _, x in lst]); e = t + 1
        for x in ("h15", "h30"):
            r = R_long[x][sd, e]; ra = RA_long[x][sd, e]; ok = np.isfinite(r)
            obs = float(r[ok].mean())
            nul = shift_null(sd[ok], e[ok], V.gi[sd][ok], R_long[x], nperm, rng_u, gun_n)
            p_ust = float(((nul >= obs).sum() + 1) / (nperm + 1)); p_alt = float(((nul <= obs).sum() + 1) / (nperm + 1))
            out[f"{nm}|{x}"] = {"n": int(ok.sum()), "ham_%": round(obs * 100, 3), "xu_%": round(float(ra[ok].mean() * 100), 3), "null_%": round(float(nul.mean() * 100), 3), "p_ust": round(p_ust, 4), "p_alt": round(p_alt, 4)}
            pl.append((f"U2|{nm}|{x}", min(p_ust, p_alt) * 2))
    return out, pl


def u3_gunluk(nperm=2000):
    """Dunun BofA net alimi (pay) -> bugunun acilis farki (XU030a gore arindirilmis) ve acilis->kapanis. Gunluk veri, kac ay varsa."""
    import pandas as pd
    import akd30_kanit as K
    from bofa_davranis import gunluk_panel
    a = K.akd_yukle()
    pan = gunluk_panel(a, BIST30)
    oh = pd.read_csv(Path("C:/dev/takas-analiz/data/store/evren_ohlcv.csv")); oh["tarih"] = pd.to_datetime(oh.tarih)
    xu = pd.read_csv(VERI / "xu030_gunluk.csv"); xu["tarih"] = pd.to_datetime(xu.Date); xu = xu.sort_values("tarih")
    xu["xgap"] = xu.Open / xu.Close.shift(1) - 1; xu["xoc"] = xu.Close / xu.Open - 1
    d = pan.merge(oh, on=["tarih", "hisse"], how="inner").sort_values(["hisse", "tarih"])
    d["gap"] = d.acilis / d.groupby("hisse").kapanis.shift(1) - 1
    d["oc"] = d.kapanis / d.acilis - 1
    d["pay_dun"] = d.groupby("hisse").pay.shift(1)
    d["gun_fark"] = (d.tarih - d.groupby("hisse").tarih.shift(1)).dt.days
    d = d.merge(xu[["tarih", "xgap", "xoc"]], on="tarih", how="left")
    d = d[(d.gun_fark <= 4)].dropna(subset=["pay_dun", "gap", "xgap"])
    d["gap_a"] = d.gap - d.xgap; d["oc_a"] = d.oc - d.xoc
    out = {"n": int(len(d)), "hisse": int(d.hisse.nunique()), "tarih": [str(d.tarih.min().date()), str(d.tarih.max().date())]}
    rng = np.random.default_rng(SEED)
    pl = []
    gr = [g for _, g in d.groupby("hisse")]
    for hedef in ("gap_a", "oc_a", "gap", "oc"):
        x = d.pay_dun.rank().values; y = d[hedef].rank().values
        r = float(np.corrcoef(x, y)[0, 1])
        nul = np.empty(nperm)
        ys = pd.Series(np.concatenate([g[hedef].values for g in gr])).rank().values
        for p in range(nperm):
            xs = np.concatenate([np.roll(g.pay_dun.values, int(rng.integers(5, max(6, len(g) - 5)))) for g in gr])
            nul[p] = np.corrcoef(pd.Series(xs).rank().values, ys)[0, 1]
        p2 = float(((np.abs(nul) >= abs(r)).sum() + 1) / (nperm + 1))
        al = d[d.pay_dun >= 0.01][hedef].mean() * 100; sa = d[d.pay_dun <= -0.01][hedef].mean() * 100
        out[hedef] = {"spearman": round(r, 3), "p": round(p2, 4), "dun_alici_ort_%": round(float(al), 3), "n_alici": int((d.pay_dun >= 0.01).sum()), "dun_satici_ort_%": round(float(sa), 3), "n_satici": int((d.pay_dun <= -0.01).sum())}
        pl.append((f"U3|{hedef}", p2))
    # DENETIM (sapma-2): gun-kesit Spearman ortalamasi (ayni gun hisseler bagimsiz sayilmaz), yariya bolme, esik %5
    gs = []
    for tr_, g in d.groupby("tarih"):
        if len(g) >= 10: gs.append((tr_, g.pay_dun.rank().corr(g.oc_a.rank())))
    gs = pd.DataFrame(gs, columns=["t", "r"]).dropna()
    tt = float(gs.r.mean() / (gs.r.std() / np.sqrt(len(gs))))
    h1, h2 = gs.r[: len(gs) // 2], gs.r[len(gs) // 2:]
    d5 = d[d.pay_dun.abs() >= 0.05]
    out["denetim"] = {"gun_kesit_rho_ort": round(float(gs.r.mean()), 4), "gun_sayisi": int(len(gs)), "t": round(tt, 2), "ilk_yari": round(float(h1.mean()), 4), "ikinci_yari": round(float(h2.mean()), 4),
                      "pay>=5%_alici_ort_oc_a_%": round(float(d5[d5.pay_dun > 0].oc_a.mean() * 100), 3), "n_a5": int((d5.pay_dun > 0).sum()), "pay<=-5%_satici_ort_oc_a_%": round(float(d5[d5.pay_dun < 0].oc_a.mean() * 100), 3), "n_s5": int((d5.pay_dun < 0).sum())}
    return out, pl


def mtime_gecikme():
    """AKD dosya mtime: dosya adi (HHMM) dakikasindan kac saniye sonra yazildi."""
    import datetime as dt
    fark = []
    for g in ("2026-11-03", "2026-11-05", "2026-11-06"):
        for p in sorted((H.KOK / g / "seri").glob("*.json"))[::7]:
            m = dt.datetime.fromtimestamp(p.stat().st_mtime); hh, mm = int(p.stem[:2]), int(p.stem[2:])
            fark.append((m.hour * 60 + m.minute - (hh * 60 + mm)) * 60 + m.second)
    fark = np.array(fark)
    return {"n": len(fark), "medyan_sn": float(np.median(fark)), "p10": float(np.percentile(fark, 10)), "p90": float(np.percentile(fark, 90)), "maks": float(fark.max())}


# ===================== ANA =====================
def main():
    nperm = 1000; asama = "hepsi"
    if "--perm" in sys.argv: nperm = int(sys.argv[sys.argv.index("--perm") + 1])
    if "--asama" in sys.argv: asama = sys.argv[sys.argv.index("--asama") + 1]
    t0 = time.time()
    V = Veri(); print(f"yuk {time.time()-t0:.0f} sn; {V.S} hisse-gun, gunler {V.gunler}, kurum {len(V.kurum)}")
    rng_u = np.random.default_rng(SEED).random((nperm, len(V.gunler)))
    o = olasilik(V, nperm)
    kayit = {}
    for ad in ("long", "short"):
        kayit[ad] = o[ad]
        print(f"== OLASILIK {ad}: pasif set boyutlari (katlar) {[len(v) for v in o[ad]['pasif_setleri'].values()]}")
        for h, r in o[ad]["auc"].items():
            print(f"  {h}: AUC {r['havuz']} p={r['p']} (null {r['null_ort']}+-{r['null_sd']}) gun {r['gunluk']} baz {r['baz_orani']}")
    (VERI / "bofa_sinyal_olasilik.json").write_text(json.dumps(kayit, ensure_ascii=False, indent=1), encoding="utf-8")
    if asama == "olasilik": print(f"{time.time()-t0:.0f} sn"); return
    sonuc = {}; pl_all = []
    for d, ad in ((1, "long"), (-1, "short")):
        skor, kat, Y = o[ad + "_skor"]
        ev = olaylar(V, d, skor, kat, Y, 0.9)
        R, RA = getiri_dizileri(V, d)
        s, pl = degerlendir(V, d, ev, R, RA, nperm, rng_u)
        pl_all += [(f"{ad}|{k}", p) for k, p in pl]
        sonuc[ad] = {"varyant": s, "gec_vs_erken": gec_vs_erken(V, d, ev, R), "ornek": ornekler(V, d, ev, skor, R)}
        if d == 1: kat_long, R_long, RA_long = kat, R, RA
    uf = {"U1": u1_sepet(V, kat_long, nperm, rng_u)}
    u2, pl2 = u2_midas(V, nperm, rng_u, R_long, RA_long); uf["U2"] = u2; pl_all += pl2
    u3, pl3 = u3_gunluk(); uf["U3"] = u3; pl_all += pl3
    for k, v in uf["U1"].items(): pl_all.append((f"U1|{k}", min(v["p_ust"], v["p_alt"]) * 2))
    bh = bh_say(pl_all, 0.10)
    sonuc["ufuk"] = uf; sonuc["bh_gecen"] = sorted(bh); sonuc["denenen_test_sayisi"] = len(pl_all); sonuc["mtime_gecikme"] = mtime_gecikme()
    (VERI / "bofa_sinyal_sonuc.json").write_text(json.dumps(sonuc, ensure_ascii=False, indent=1), encoding="utf-8")
    ozet(sonuc)
    print(f"toplam {time.time()-t0:.0f} sn")


def ozet(S):
    print(f"== testler {S['denenen_test_sayisi']}; BH(q=.10) gecen: {len(S['bh_gecen'])} {S['bh_gecen'][:8]}")
    for ad in ("long", "short"):
        for v, r in S[ad]["varyant"].items():
            if not r.get("cikis"): print(f"{ad} {v}: n=0"); continue
            h30 = r["cikis"].get("h30", {}); kp = r["cikis"].get("kapanis", {})
            print(f"{ad[:1]} {v:9s} n={h30.get('n')} h30 net {h30.get('net_ort_%')}% xu {h30.get('net_xu_ort_%')}% isab {h30.get('isabet_%')} gun {h30.get('gun_poz')}/{h30.get('gun_sinyalli')} hisse {h30.get('hisse_poz')}/{h30.get('hisse_n')} p {h30.get('p_kayma')} rnd {h30.get('rastgele_ort_%')} | kap {kp.get('net_ort_%')}")


if __name__ == "__main__":
    main()
