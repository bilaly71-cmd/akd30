"""oyun2_dongu.py: OYUN-HAZINE-0711 — algo döngüsü (al→tut→sat), roller, YKR dönüş parçalaması (07.11.2026). LLM'siz.

ÖN KAYIT (sonuçlara bakmadan yazıldı):
 Evren: 14 kurum = MLB, YKR, GRM, IYM + BIST30'da 02-06.11 sürekli seans brüt |dakika net TL| payı en yüksek 10 kurum (oyun2_ortak.kur).
 Hisse: BIST30 (30) ve derin 3 (KCHOL, YKBNK, EKGYO). Getiri = XU030 beta-arındırılmış log %, giriş t+1. Maliyet %0,20 gidiş-dönüş.
 B. Döngü profili (kurum başına): (1) 1 dk akış özilişkisi lag 1-60 (en negatif lag = tutma imzası) + varyans oranı VR(5/15/30/60)
    (VR<1: alıp geri satıyor); (2) envanter (gün başından kümülatif net) 30 dk dönüş eğimi -> yarı ömür; devir = |gün sonu net|/brüt;
    (3) 5 dk patlama (|5 dk net| hisse içi q95, 15 dk çakışmasız, yön ayrı): sonraki 60 dk kendi akışıyla geri satma oranı RT60,
    %50 geri satılan dakika, döngü kârı = patlama ortalama fiyatı -> ters yönlü akışın ağırlıklı fiyatı (bps, arındırılmış) ve +15/+30/+60 MtM;
    (4) tetik: patlama penceresinden HEMEN önceki dakikada (t-5) 23 teknik özellik + 13 diğer kurumun 5 dk akışı, hisse içi standart
    -> olay ortalaması (SMD) ve 5 günün kaçında aynı işaret; saat kovası olay oranı / kontrol.
 C. Oyun matrisi: 14x14 eşzamanlı akış ρ (karşı taraf), öncülük endeksi (1-5 dk), fiyat etkisi (aynı dk), stil (önceki 5 dk getiriye ρ),
    kimin parası kime: kurum akışının seans sonuna MtM kârı ve 30 dk MtM kârı (TL ve bps/brüt), alış ve satış ayrı.
 D. YKR dönüş (orijinal tanım: [t-29,t-5] net <= -q70 ve [t-4,t] >= +q70, +15 dk): YKBNK, 3 hisse, 30 hisse, hisse hisse; 14 kurum; long/short;
    fiyat ve kendi/BofA akış yolu 1-60 dk; koşul bölmeleri (özellik medyanı altı/üstü); ızgara L{10,25,60} x B{1,5,15} x q{.5,.7,.9} x h{1,5,15,30,60};
    gün-dışı (eşik eğitim günlerinden, tanım sabit) ve hisse-dışı.
Çıktı: akd30/veri/oyun2_dongu.json + stdout özet. Grafikler: _notlar/akd30/dakika/oyun_backtest/grafik2/."""
from __future__ import annotations
import json, sys, time
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parent))
import oyun2_ortak as O
from oyun2_ortak import N, T0, T1, roll, geri, ileri

SEED = 20261107
GRAF = Path("C:/dev/_notlar/akd30/dakika/oyun_backtest/grafik2")


def zrow(F):
    m = np.nanmean(F, 1, keepdims=True); s = np.nanstd(F, 1, keepdims=True)
    with np.errstate(all="ignore"): return (F - m) / np.where(s > 0, s, np.nan)


def acf(z, lags):
    out = []
    for l in lags:
        a, b = z[:, :-l], z[:, l:]; ok = np.isfinite(a) & np.isfinite(b)
        out.append(float((a[ok] * b[ok]).mean() / np.nanmean(z ** 2)))
    return out


def profil(D, j, rows, R30):
    F = D["F"][j].astype(float)[rows]; A = D["A"][rows]; z = zrow(F)
    lags = list(range(1, 61)); ac = acf(z, lags)
    vr = {}
    for h in [5, 15, 30, 60]:
        s = roll(np.nan_to_num(z), h)[:, T0 + h:T1 + 1]; vr[h] = float(np.nanmean(s ** 2) / (h * np.nanmean(z[:, T0:T1 + 1] ** 2)))
    I = np.cumsum(np.nan_to_num(F), 1); sd = np.nanstd(I[:, T0:T1 + 1], 1, keepdims=True); Iz = I / np.where(sd > 0, sd, np.nan)
    m = np.arange(630, T1 - 30, 5); x = Iz[:, m].ravel(); y = (Iz[:, m + 30] - Iz[:, m]).ravel(); ok = np.isfinite(x) & np.isfinite(y)
    b = float(np.polyfit(x[ok], y[ok], 1)[0]); hl = float(30 * np.log(2) / -np.log(1 + b)) if -1 < b < 0 else np.inf
    devir = float(np.nansum(np.abs(I[:, T1])) / np.nansum(np.abs(F)))
    gr = float(np.nansum(np.abs(F)))
    neg = int(np.argmin(ac)) + 1
    return dict(acf1=ac[0], acf5=ac[4], acf_min_lag=neg, acf_min=float(min(ac)), acf_top1_60=float(sum(ac)), vr=vr, inv_b30=b,
                yari_omur=hl, devir=devir, brut_mn=gr / 1e6, acf=ac)


def patlama_dongu(D, j, rows, rbh, rng):
    F = D["F"][j].astype(float); A = D["A"]; FE = D["FE"]; S = F.shape[0]
    eg = np.zeros(S, bool); eg[rows] = True
    res = {}
    zF = {}
    for jj in range(len(D["K14"])):
        s5 = roll(D["F"][jj].astype(float), 5); s = np.full(S, np.nan)
        for h, ix in rbh.items(): s[ix] = np.nanstd(s5[ix][:, T0:T1 + 1])
        zF[jj] = s5 / s[:, None]
    fz = np.full(FE.shape, np.nan, np.float32)  # hisse içi standart özellik
    for h, ix in rbh.items():
        v = FE[ix][:, :, T0:T1 + 1]; mu = np.nanmean(v, (0, 2)); sd = np.nanstd(v, (0, 2))
        fz[ix] = (FE[ix] - mu[None, :, None]) / np.where(sd > 0, sd, np.nan)[None, :, None]
    R = {h: ileri(A, h) for h in [15, 30, 60]}
    for yon in (+1, -1):
        m = O.patlama(F, 5, 0.95, yon, rbh, eg); m[~eg] = False; m[:, T1 - 60:] = False
        ev = O.secim(m, R[60], 15)
        if not ev: res[yon] = dict(n=0); continue
        rt, th, kar, mtm = [], [], [], {15: [], 30: [], 60: []}
        for i, t in ev:
            s5 = np.nansum(F[i, t - 4:t + 1]); f = np.nan_to_num(F[i, t + 1:t + 61]); C = np.cumsum(f)
            rr = -C / s5; rt.append(rr[-1]); hit = np.flatnonzero(rr >= 0.5); th.append(hit[0] + 1 if len(hit) else np.nan)
            ab = np.nanmean(A[i, t - 4:t + 1]); w = np.clip(-yon * f, 0, None)
            if w.sum() > 0:
                a2 = A[i, t + 1:t + 61]; ok = np.isfinite(a2)
                if (w[ok]).sum() > 0: kar.append(yon * (np.sum(w[ok] * a2[ok]) / w[ok].sum() - ab) * 100)
            for h in mtm: mtm[h].append(yon * (A[i, t + h] - ab) * 100)
        th = np.array(th, float)
        # tetik: t-5 anındaki özellikler
        tz = np.array([[fz[i, k, t - 5] for k in range(len(O.FEAT))] for i, t in ev], float)
        gi = np.array([D["gunler"].index(D["gun"][i]) for i, _ in ev])
        tet = {}
        for k, ad in enumerate(O.FEAT):
            v = tz[:, k]; ok = np.isfinite(v)
            if ok.sum() < 10 or ad == "dk": continue
            gs = [np.nanmean(v[gi == g]) for g in range(5) if np.isfinite(v[gi == g]).sum() >= 3]
            tet[ad] = dict(smd=float(v[ok].mean()), z=float(v[ok].mean() * np.sqrt(ok.sum())), gun_ayni=int(sum(np.sign(gs) == np.sign(v[ok].mean()))), gun_n=len(gs))
        for jj, k2 in enumerate(D["K14"]):
            if jj == j: continue
            v = np.array([zF[jj][i, t - 5] for i, t in ev]); ok = np.isfinite(v)
            if ok.sum() < 10: continue
            gs = [np.nanmean(v[gi == g]) for g in range(5) if np.isfinite(v[gi == g]).sum() >= 3]
            # kontrol ortalaması ~0 (hisse içi standart); eşzamanlı (t) de ölç
            vt = np.array([zF[jj][i, t] for i, t in ev])
            tet["akis_" + k2] = dict(smd=float(v[ok].mean()), z=float(v[ok].mean() * np.sqrt(ok.sum())), gun_ayni=int(sum(np.sign(gs) == np.sign(v[ok].mean()))), gun_n=len(gs),
                                    esz=float(np.nanmean(vt)))
        dk = np.array([t for _, t in ev]); kov = {}
        for a, b, ad in [(600, 630, "10:00-10:30"), (630, 720, "10:30-12:00"), (720, 840, "12:00-14:00"), (840, 985, "14:00-16:25"),
                         (985, 1005, "16:25-16:45 ABD veri"), (1005, 1045, "16:45-17:25"), (1045, 1065, "17:25-17:45 ABD açılış"), (1065, 1080, "17:45-18:00")]:
            kov[ad] = float(((dk >= a) & (dk < b)).mean() / ((b - a) / (T1 - 60 - (T0 + 5))))
        res[yon] = dict(n=len(ev), rt60_med=float(np.median(rt)), rt60_ort=float(np.mean(np.clip(rt, -3, 3))), yarim_oran=float(np.isfinite(th).mean()),
                        yarim_dk_med=float(np.nanmedian(th)) if np.isfinite(th).any() else None, dongu_kar_bps=float(np.mean(kar)) if kar else None,
                        dongu_kar_poz=float(np.mean(np.array(kar) > 0)) if kar else None, mtm_bps={h: float(np.nanmean(v)) for h, v in mtm.items()},
                        tetik=tet, saat=kov)
    return res


def matris(D, rows):
    K = D["K14"]; F = D["F"][:, rows].astype(float); A = D["A"][rows]; Ar = D["Araw"][rows]; nk = len(K)
    Z = np.array([zrow(F[j]) for j in range(nk)])
    def rho(a, b):
        ok = np.isfinite(a) & np.isfinite(b); return float(np.corrcoef(a[ok], b[ok])[0, 1]) if ok.sum() > 100 else np.nan
    C = np.full((nk, nk), np.nan); LL = np.full((nk, nk), np.nan); LL5 = np.full((nk, nk), np.nan)
    Z5 = np.array([roll(np.nan_to_num(Z[j]), 5) for j in range(nk)])
    for a in range(nk):
        for b in range(nk):
            if a == b: continue
            C[a, b] = rho(Z[a].ravel(), Z[b].ravel())
            if b > a:
                f = np.mean([rho(Z[a][:, :-l].ravel(), Z[b][:, l:].ravel()) - rho(Z[b][:, :-l].ravel(), Z[a][:, l:].ravel()) for l in range(1, 6)])
                LL[a, b] = f; LL[b, a] = -f
                f5 = rho(Z5[a][:, T0:T1 - 5].ravel(), Z5[b][:, T0 + 5:T1].ravel()) - rho(Z5[b][:, T0:T1 - 5].ravel(), Z5[a][:, T0 + 5:T1].ravel())
                LL5[a, b] = f5; LL5[b, a] = -f5
    dA = np.full(A.shape, np.nan); dA[:, 1:] = A[:, 1:] - A[:, :-1]
    r5 = geri(A, 1) - geri(A, 6)
    rol = {}
    for j, k in enumerate(K):
        x = Z[j].ravel(); y = dA.ravel(); ok = np.isfinite(x) & np.isfinite(y)
        bb = np.polyfit(x[ok], y[ok], 1)[0]; res = y[ok] - bb * x[ok]; se = np.sqrt(res.var() / (x[ok].var() * ok.sum()))
        y1 = geri(dA, -1).ravel() if False else np.concatenate([dA[:, 1:], np.full((dA.shape[0], 1), np.nan)], 1).ravel()
        ok1 = np.isfinite(x) & np.isfinite(y1); b1 = np.polyfit(x[ok1], y1[ok1], 1)[0]; res1 = y1[ok1] - b1 * x[ok1]; se1 = np.sqrt(res1.var() / (x[ok1].var() * ok1.sum()))
        stil = rho(Z[j].ravel(), r5.ravel())
        f = F[j]; gr = np.nansum(np.abs(f))
        fin = Ar[:, T1][:, None]; fina = A[:, T1][:, None]
        with np.errstate(all="ignore"):
            pnl_raw = f * (np.exp((fin - Ar) / 100) - 1); pnl_adj = f * (fina - A) / 100
            A30 = np.concatenate([A[:, 30:], np.full((A.shape[0], 30), np.nan)], 1); pnl30 = f * (A30 - A) / 100
        al = f > 0; sa = f < 0
        rol[k] = dict(etki_bps_sd=float(bb * 100), etki_t=float(bb / se), sonraki_dk_bps=float(b1 * 100), sonraki_t=float(b1 / se1), stil=stil,
                      pnl_kapanis_mn=float(np.nansum(pnl_raw) / 1e6), pnl_kapanis_adj_mn=float(np.nansum(pnl_adj) / 1e6),
                      pnl_kapanis_bps=float(np.nansum(pnl_adj) / gr * 1e4), pnl30_bps=float(np.nansum(pnl30) / gr * 1e4),
                      pnl30_al_bps=float(np.nansum(np.where(al, pnl30, 0)) / np.nansum(np.where(al, np.abs(f), 0)) * 1e4),
                      pnl30_sat_bps=float(np.nansum(np.where(sa, pnl30, 0)) / np.nansum(np.where(sa, np.abs(f), 0)) * 1e4),
                      pnl_gun=[float(np.nansum(pnl_adj[[r for r in range(len(rows)) if D["gun"][rows[r]] == g]]) / 1e6) for g in D["gunler"]])
    return dict(K=K, rho=C.tolist(), oncul1=LL.tolist(), oncul5=LL5.tolist(), rol=rol)


def ykr_parcala(D, rbh, rng):
    K = D["K14"]; S = len(D["hs"]); A = D["A"]; FE = D["FE"]; hep = np.ones(S, bool)
    der = np.array([h in O.DERIN for h in D["hs"]]); yk = np.array([h == "YKBNK" for h in D["hs"]])
    R = {h: ileri(A, h) for h in O.HOLDS}
    out = {}
    def kos(j, L, Bw, q, h, yon, mask=hep, eg=hep):
        m = O.flip(D["F"][j].astype(float), L, Bw, q, yon, rbh, eg); m[~mask] = False
        ev = O.secim(m, R[h], h)
        r = O.olc(ev, R[h], yon); r["gun"] = len({D["gun"][i] for i, _ in ev}); r["hisse"] = len({D["hs"][i] for i, _ in ev})
        return ev, r
    jy = K.index("YKR"); jm = K.index("MLB")
    # 1) orijinal tanım
    o = {}
    for ad, mk in [("YKBNK", yk), ("3hisse", der), ("30hisse", hep)]:
        for yon in (+1, -1):
            ev, r = kos(jy, 25, 5, 0.70, 15, yon, mk)
            r["z"] = O.rastgele_z(ev, R[15], yon, T0 + 30, rng); o[f"{ad}_{'long' if yon > 0 else 'short'}"] = r
    out["orijinal"] = o
    # hisse hisse
    hh = {}
    for h, ix in rbh.items():
        mk = np.zeros(S, bool); mk[ix] = True
        ev, r = kos(jy, 25, 5, 0.70, 15, +1, mk); hh[h] = r
    out["hisse_hisse_long"] = hh
    # 2) 14 kurum
    kk = {}
    for j, k in enumerate(K):
        for yon in (+1, -1):
            for ad, mk in [("3", der), ("30", hep)]:
                ev, r = kos(j, 25, 5, 0.70, 15, yon, mk); r["z"] = O.rastgele_z(ev, R[15], yon, T0 + 30, rng, 1000)
                kk[f"{k}_{ad}_{'long' if yon > 0 else 'short'}"] = r
    out["kurum14"] = kk
    # 3) yol: fiyat, YKR kendi, BofA (30 hisse long olaylar)
    m = O.flip(D["F"][jy].astype(float), 25, 5, 0.70, +1, rbh, hep); ev = O.secim(m, R[60], 15)
    yol = {"n": len(ev)}
    if ev:
        Fy = D["F"][jy].astype(float); Fm = D["F"][jm].astype(float)
        fp = np.array([A[i, t + 1:t + 61] - A[i, t + 1] for i, t in ev]); yol["fiyat"] = np.nanmean(fp, 0).tolist()
        bs = np.array([np.nansum(Fy[i, t - 4:t + 1]) for i, t in ev])
        yy = np.array([np.cumsum(np.nan_to_num(Fy[i, t + 1:t + 61])) for i, t in ev]) / bs[:, None]; yol["ykr_kum"] = np.nanmean(yy, 0).tolist()
        mm = np.array([np.cumsum(np.nan_to_num(Fm[i, t + 1:t + 61])) for i, t in ev]) / np.abs(bs)[:, None]; yol["mlb_kum"] = np.nanmean(mm, 0).tolist()
        pre = np.array([A[i, t - 30:t + 1] - A[i, t] for i, t in ev]); yol["fiyat_once"] = np.nanmean(pre, 0).tolist()
        yp = np.array([np.cumsum(np.nan_to_num(Fy[i, t - 30:t + 1])) for i, t in ev]) / np.abs(bs)[:, None]; yol["ykr_once"] = np.nanmean(yp, 0).tolist()
        # zirve envanter dakikası (kendi alışını ne zaman satmaya başlıyor)
        yol["tepe_dk_med"] = float(np.median(np.argmax(yy, 1) + 1))
        yol["rt60_med"] = float(np.median(-yy[:, -1]))
    out["yol"] = yol
    # 4) koşul bölmeleri (30 hisse long, h15)
    m = O.flip(D["F"][jy].astype(float), 25, 5, 0.70, +1, rbh, hep); ev = O.secim(m, R[15], 15)
    r15 = np.array([R[15][i, t] for i, t in ev]); kb = {}
    cand = {ad: np.array([FE[i, k, t] for i, t in ev], float) for k, ad in enumerate(O.FEAT)}
    for j, k in enumerate(K):
        if j == jy: continue
        s5 = roll(D["F"][j].astype(float), 5); cand["akis5_" + k] = np.array([s5[i, t] for i, t in ev])
    sabit = {"vwap": 0, "ema21": 0, "ema9": 0, "ema50": 0, "ema21_5": 0, "ma20": 0, "ma50": 0, "rsi1": 50, "rsi5": 50, "rsi15": 50, "xu1": 0, "xu5": 0,
             "r5": 0, "r15": 0, "r60": 0, "acilis": 0, "onceki": 0, "aralik_konum": 0.5, "hacim5": 1.0, "dk": 840}
    for ad, v in cand.items():
        ok = np.isfinite(v)
        if ok.sum() < 20: continue
        e = sabit.get(ad, float(np.nanmedian(v)) if not ad.startswith("akis5_") else 0.0)
        lo = ok & (v <= e); hi = ok & (v > e)
        if lo.sum() < 5 or hi.sum() < 5: continue
        kb[ad] = dict(esik=e, alt_n=int(lo.sum()), alt=float(r15[lo].mean()), alt_isabet=float((r15[lo] > 0).mean()), ust_n=int(hi.sum()), ust=float(r15[hi].mean()),
                      ust_isabet=float((r15[hi] > 0).mean()), fark=float(r15[hi].mean() - r15[lo].mean()))
    out["kosul"] = kb
    gun = {}
    for g in D["gunler"]:
        rr = np.array([R[15][i, t] for i, t in ev if D["gun"][i] == g]); gun[g] = dict(n=len(rr), ort=float(rr.mean()) if len(rr) else None)
    out["gun"] = gun
    # 5) ızgara (YKR, 30 hisse + YKBNK) long/short
    iz = {}
    for L in [10, 25, 60]:
        for Bw in [1, 5, 15]:
            for q in [0.5, 0.7, 0.9]:
                for yon in (+1, -1):
                    m = O.flip(D["F"][jy].astype(float), L, Bw, q, yon, rbh, hep)
                    for h in O.HOLDS:
                        ev = O.secim(m, R[h], h); r = O.olc(ev, R[h], yon)
                        evk = [(i, t) for i, t in ev if yk[i]]; rk = O.olc(evk, R[h], yon)
                        iz[f"L{L}_B{Bw}_q{q}_h{h}_{'long' if yon > 0 else 'short'}"] = dict(n=r.get("n", 0), ort=r.get("ort"), isabet=r.get("isabet"),
                                                                                            yk_n=rk.get("n", 0), yk_ort=rk.get("ort"))
    out["izgara"] = iz
    # 6) gün-dışı (tanım sabit, eşik eğitim günlerinden) ve hisse-dışı (eşik diğer hisselerden olamaz: hisse içi kantil -> yalnız tanım taşınır)
    gd = {}
    for ad, mk in [("YKBNK", yk), ("30", hep)]:
        for yon in (+1, -1):
            evs = []
            for g in D["gunler"]:
                eg = np.array([x != g for x in D["gun"]]); te = np.array([x == g for x in D["gun"]]) & mk
                m = O.flip(D["F"][jy].astype(float), 25, 5, 0.70, yon, rbh, eg); m[~te] = False
                evs += O.secim(m, R[15], 15)
            r = O.olc(evs, R[15], yon); r["z"] = O.rastgele_z(evs, R[15], yon, T0 + 30, rng); gd[f"{ad}_{'long' if yon > 0 else 'short'}"] = r
    out["gun_disi"] = gd
    return out


def main():
    t0 = time.time(); rng = np.random.default_rng(SEED)
    D = O.kur(); K = D["K14"]; S = len(D["hs"]); rbh = O.hisse_satirlari(D["hs"])
    hep = list(range(S)); der = [i for i in range(S) if D["hs"][i] in O.DERIN]
    out = {"K14": K, "pay": D["pay"], "beta": D["beta"]}
    out["profil"] = {k: {"30": profil(D, j, hep, None), "3": profil(D, j, der, None)} for j, k in enumerate(K)}
    print(f"profil {time.time()-t0:.0f} sn", flush=True)
    out["patlama"] = {}
    for j, k in enumerate(K):
        out["patlama"][k] = {"30": patlama_dongu(D, j, hep, rbh, rng), "3": patlama_dongu(D, j, der, rbh, rng)}
    print(f"patlama {time.time()-t0:.0f} sn", flush=True)
    out["matris30"] = matris(D, hep)
    out["matris_hisse"] = {h: matris(D, [i for i in range(S) if D["hs"][i] == h]) for h in O.DERIN}
    print(f"matris {time.time()-t0:.0f} sn", flush=True)
    out["ykr"] = ykr_parcala(D, rbh, rng)
    print(f"ykr {time.time()-t0:.0f} sn", flush=True)
    Path(O.VERI / "oyun2_dongu.json").write_text(json.dumps(out, ensure_ascii=False, default=lambda x: None if x is None else float(x)), encoding="utf-8")
    # ---- özet ----
    print("\nKURUM PROFİLİ (30 hisse) | pay | acf1 | en neg lag (ρ) | VR5/15/60 | inv b30 → yarı ömür | devir | RT60 al/sat | %50 dk al | döngü kâr al/sat bps | mtm30 al/sat")
    for k in K:
        p = out["profil"][k]["30"]; b = out["patlama"][k]["30"]
        g = lambda y, f: (b[y].get(f) if b[y].get("n") else None)
        def fm(v, d=2): return "-" if v is None else f"{v:.{d}f}"
        print(f"{k:4} {D['pay'].get(k,0)*100:4.1f} {p['acf1']:+.2f} {p['acf_min_lag']:2d}({p['acf_min']:+.3f}) {p['vr'][5]:.2f}/{p['vr'][15]:.2f}/{p['vr'][60]:.2f} "
              f"{p['inv_b30']:+.3f}→{p['yari_omur']:.0f}dk dv{p['devir']:.2f} RT {fm(g(1,'rt60_med'))}/{fm(g(-1,'rt60_med'))} %50:{fm(g(1,'yarim_oran'))}@{fm(g(1,'yarim_dk_med'),0)} "
              f"kar {fm(g(1,'dongu_kar_bps'),1)}/{fm(g(-1,'dongu_kar_bps'),1)} mtm30 {fm((b[1].get('mtm_bps') or {}).get(30),1)}/{fm((b[-1].get('mtm_bps') or {}).get(30),1)} n{b[1].get('n')}/{b[-1].get('n')}")
    print("\nTETİK (30 hisse, alış patlaması, t-5; |z|>=3 ve gün>=4/5 olanlar, ilk 4)")
    for k in K:
        for yon in (1, -1):
            t = out["patlama"][k]["30"][yon].get("tetik", {})
            s = sorted([(a, v) for a, v in t.items() if abs(v["z"]) >= 3 and v["gun_ayni"] >= 4], key=lambda x: -abs(x[1]["z"]))[:4]
            print(f"{k:4} {'AL ' if yon>0 else 'SAT'} " + "; ".join(f"{a} {v['smd']:+.2f}(z{v['z']:+.1f},{v['gun_ayni']}/{v['gun_n']})" for a, v in s))
    M = out["matris30"]
    print("\nROL (30) | etki bps/sd (t) | sonraki dk (t) | stil ρ | MtM kapanış mn TL (bps) | 30dk bps al/sat")
    for k in K:
        r = M["rol"][k]
        print(f"{k:4} {r['etki_bps_sd']:+.2f}({r['etki_t']:+.0f}) {r['sonraki_dk_bps']:+.3f}({r['sonraki_t']:+.1f}) {r['stil']:+.3f} {r['pnl_kapanis_adj_mn']:+.0f}({r['pnl_kapanis_bps']:+.1f}) {r['pnl30_al_bps']:+.1f}/{r['pnl30_sat_bps']:+.1f}")
    print("\nÖNCÜLÜK 5dk (satır kurum, sütun kurum; + = satır önde) ve eşzamanlı ρ — MLB/YKR satırları")
    for k in ["MLB", "YKR"]:
        a = K.index(k); print(k, " ".join(f"{K[b]}:{M['oncul5'][a][b]:+.3f}/{M['rho'][a][b]:+.2f}" for b in range(len(K)) if b != a))
    y = out["ykr"]
    print("\nYKR DÖNÜŞ orijinal:", {a: (v.get('n'), round(v.get('ort') or 0, 3), round(v.get('isabet') or 0, 2), round(v.get('z') or 0, 1)) for a, v in y["orijinal"].items()})
    print("gün-dışı:", {a: (v.get('n'), round(v.get('ort') or 0, 3), round(v.get('isabet') or 0, 2), round(v.get('z') or 0, 1)) for a, v in y["gun_disi"].items()})
    print("gün gün:", y["gun"])
    print("yol: n", y["yol"].get("n"), "tepe dk", y["yol"].get("tepe_dk_med"), "rt60", y["yol"].get("rt60_med"), "fiyat 5/15/30/60:",
          [round(y["yol"]["fiyat"][h - 1], 3) for h in (5, 15, 30, 60)] if y["yol"].get("fiyat") else None)
    print("14 kurum (30h long/short n,ort,z):", {k: ((y['kurum14'][f'{k}_30_long'].get('n'), round(y['kurum14'][f'{k}_30_long'].get('ort') or 0, 3), round(y['kurum14'][f'{k}_30_long'].get('z') or 0, 1)),
                                                     (y['kurum14'][f'{k}_30_short'].get('n'), round(y['kurum14'][f'{k}_30_short'].get('ort') or 0, 3), round(y['kurum14'][f'{k}_30_short'].get('z') or 0, 1))) for k in K})
    kb = sorted(y["kosul"].items(), key=lambda x: -abs(x[1]["fark"]))[:10]
    print("koşul (en büyük fark):", [(a, round(v['esik'], 2), v['alt_n'], round(v['alt'], 3), v['ust_n'], round(v['ust'], 3)) for a, v in kb])
    print(f"bitti {time.time()-t0:.0f} sn")


if __name__ == "__main__":
    main()
