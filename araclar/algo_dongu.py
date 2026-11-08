"""Yükselişten önce algo döngüsü (MLB BofA, YKR YapıKredi + diğerleri). ÖN KAYIT: C:/dev/_notlar/akd30/dakika/DONGU_KAYIT.md
A: dakikalık olay çalışması + gün-dışı ileri test (5 gün, keşif). B: günlük AKD döngüsü (13+ ay, zaman-dışı ileri test).
Kullanım: python algo_dongu.py [--perm 1000] [--katman A|B|hepsi]. Çıktı veri/algo_dongu_A.json, _B.json + özet."""
from __future__ import annotations
import json, sys, time
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parent))
import bofa_sinyal_backtest as B
from bofa_sinyal_backtest import N, MM, NM, M_LO, pay_w, geri, ileri, fit, skorla, ranks, perm_auc, bh_say

K12 = ["MLB", "YKR", "AKM", "IYM", "TAC", "GRM", "YAT", "FNY", "MDS", "TBY", "VKY", "DZY"]
PENC = [(60, 30), (30, 15), (15, 0)]
SEED = 20261108
COST = 0.10  # %


def wpay(L, P, H, a, b):
    with np.errstate(all="ignore"):
        dH = geri(H, b) - geri(H, a); v = (geri(L, b) - geri(L, a)) * P / dH
    v[~(dH > 0)] = np.nan
    return np.clip(v, -1, 1)


def fwd(V, h, bas=0):
    P, X = V.P, V.X; o = np.full((V.S, N), np.nan)
    with np.errstate(all="ignore"):
        a = (np.log(P) - np.log(X)) * 100
    o[:, : N - h - bas] = a[:, h + bas:] - a[:, bas: N - h] if bas else a[:, h:] - a[:, :-h]
    return o


def ozellikler(V):
    S = V.S; ad = []; cols = []
    L = {k: np.array([V.satir(s, k) for s in V.sds]) for k in K12}
    p15 = {k: np.array([pay_w(L[k][i], V.P[i], V.Hh[i], 15) for i in range(S)]) for k in K12}
    for k in K12:
        for a, b in PENC:
            ad.append(f"{k}[-{a},-{b}]"); cols.append(np.array([wpay(L[k][i], V.P[i], V.Hh[i], a, b) for i in range(S)]))
    t = np.arange(N)
    with np.errstate(all="ignore"):
        hr = (V.Hh - np.array([geri(h, 15) for h in V.Hh])) / 15
        cols.append(np.clip(hr / (V.Hh / np.maximum(t - 580, 1)), 0, 10)); ad.append("hacim_hizi")
        sh = np.stack([np.array([geri(p, j) for p in V.P]) for j in range(31)])
        r30 = (np.nanmax(sh, 0) - np.nanmin(sh, 0)) / V.P * 100
        fin = np.isfinite(r30) & (t >= 615)
        cs = np.cumsum(np.where(fin, r30, 0), 1); cn = np.cumsum(fin, 1)
        cols.append(r30 / (cs / np.maximum(cn, 1))); ad.append("sikisma30")
        cols.append(np.array([(x / geri(x, 15) - 1) * 100 for x in V.X])); ad.append("xu_15dk")
        cols.append(np.array([((V.P[i] / geri(V.P[i], 60) - 1) - (V.X[i] / geri(V.X[i], 60) - 1)) * 100 for i in range(S)])); ad.append("goreli_60dk")
    alim = (p15["MLB"] >= 0.02).astype(float)
    tab = np.zeros((S, N))
    for g in range(len(V.gunler)):
        m = V.gi == g; tab[m] = alim[m].sum(0)
    cols.append(tab); ad.append("mlb_taban")
    cols.append(((p15["MLB"] >= 0.02) & (p15["YKR"] >= 0.02)).astype(float) - ((p15["MLB"] <= -0.02) & (p15["YKR"] <= -0.02)).astype(float)); ad.append("mlb_ykr_birlikte")
    cols.append(np.broadcast_to(t / 60.0, (S, N)).copy()); ad.append("saat")
    F = np.stack(cols, -1).astype(np.float64)
    return F, ad, L, p15


def olay_bul(f30, yon, esik=1.0):
    ev = []
    for i in range(f30.shape[0]):
        son = -999
        for m in MM:
            v = f30[i, m]
            if np.isfinite(v) and yon * v >= esik and m - son > 30:
                ev.append((i, m)); son = m
    return np.array(ev, dtype=int).reshape(-1, 2)


def katman_A(nperm):
    t0 = time.time(); V = B.Veri(); rng = np.random.default_rng(SEED)
    F, ad, L, p15 = ozellikler(V); nf = len(ad)
    f30 = fwd(V, 30)
    out = {"gunler": V.gunler, "S": V.S, "ozellik": ad}
    # --- algo profili (betimsel)
    prof = {}
    for k in K12:
        brut = net = 0.0; flip = [];
        for i, s in enumerate(V.sds):
            Lk = L[k][i]; P = V.P[i]; d = np.diff(Lk); ok = np.isfinite(d) & np.isfinite(P[1:])
            brut += np.abs(d[ok] * P[1:][ok]).sum()
            fl = Lk[np.isfinite(Lk)]
            if len(fl): net += abs(fl[-1]) * np.nanmean(P)
            p5 = pay_w(Lk, P, V.Hh[i], 5)[MM[::5]]; sg = np.sign(p5[np.isfinite(p5) & (np.abs(p5) >= 0.01)])
            if len(sg) > 3: flip.append((np.diff(sg) != 0).mean())
        x = p15[k][:, MM[::5]].ravel()
        y = np.array([ileri(p15["MLB"][i], 15) for i in range(V.S)])[:, MM[::5]].ravel()
        ok = np.isfinite(x) & np.isfinite(y)
        ll = float(np.corrcoef(ranks(x[ok]), ranks(y[ok]))[0, 1]) if k != "MLB" else None
        prof[k] = {"devir_net/brut": round(net / max(brut, 1), 3), "yon_degistirme_5dk": round(float(np.mean(flip)), 2) if flip else None, "pay15->MLB_sonraki15_rho": None if ll is None else round(ll, 3)}
    out["algo_profili"] = prof
    # --- olaylar
    EV = {"UP": olay_bul(f30, 1), "DOWN": olay_bul(f30, -1)}
    big = np.abs(np.nan_to_num(f30)) >= 1.0
    dil = np.zeros_like(big)
    for k in range(-30, 31): dil |= np.roll(big, k, axis=1)
    grid = np.zeros(N, bool); grid[MM[::5]] = True
    kont = (~dil) & grid[None, :] & np.isfinite(f30)
    ci, cm = np.nonzero(kont)
    Fc = F[ci, cm]; mu_c = np.nanmean(Fc, 0); sd_c = np.nanstd(Fc, 0) + 1e-9
    out["n"] = {"UP": len(EV["UP"]), "DOWN": len(EV["DOWN"]), "kontrol": int(len(ci))}
    u = rng.random((nperm, len(V.gunler)))
    pl = []; ot = {}
    for yon, ev in EV.items():
        ei, em = ev[:, 0], ev[:, 1]; eg = V.gi[ei]
        obs = (np.nanmean(F[ei, em], 0) - mu_c) / sd_c
        nul = np.empty((nperm, nf))
        for p in range(nperm):
            sh = (u[p, eg] * NM).astype(int)
            m2 = M_LO + ((em - M_LO + sh) % NM)
            nul[p] = (np.nanmean(F[ei, m2], 0) - mu_c) / sd_c
        pv = ((np.abs(nul - nul.mean(0)) >= np.abs(obs - nul.mean(0))).sum(0) + 1) / (nperm + 1)
        ot[yon] = {ad[j]: {"etki_sd": round(float(obs[j]), 3), "null_ort": round(float(nul[:, j].mean()), 3), "p": round(float(pv[j]), 4)} for j in range(nf)}
        pl += [(f"A|{yon}|{ad[j]}", float(pv[j])) for j in range(nf)]
    out["olay_izi"] = ot
    # --- profil: -90..+60, 15 dk pencere payı (pencere sonu t+o)
    ofs = list(range(-90, 61, 15)); pr = {}
    for k in ("MLB", "YKR", "MDS", "AKM", "IYM", "TAC"):
        pr[k] = {}
        for yon, ev in list(EV.items()) + [("KONTROL", np.c_[ci, cm])]:
            row = []
            for o in ofs:
                mm = ev[:, 1] + o; ok = (mm >= 0) & (mm < N)
                row.append(round(float(np.nanmean(p15[k][ev[ok, 0], mm[ok]]) * 100), 2))
            pr[k][yon] = row
    out["profil"] = {"ofset_dk": ofs, "pay15_%": pr}
    # --- fiyat profili (arındırılmış, t'ye göre)
    with np.errstate(all="ignore"):
        A_ = (np.log(V.P) - np.log(V.X)) * 100
    fp = {}
    for yon, ev in list(EV.items()) + [("KONTROL", np.c_[ci, cm])]:
        fp[yon] = [round(float(np.nanmean(A_[ev[:, 0], np.clip(ev[:, 1] + o, 0, N - 1)] - A_[ev[:, 0], ev[:, 1]])), 3) for o in ofs]
    out["profil"]["fiyat_%"] = fp
    # --- ileri test (gün-dışı) : hedef t+1 -> t+31 >= +1% (UP) / <= -1% (DOWN)
    f30e = np.array([ileri(f30[i], 1) for i in range(V.S)])
    Fm = F[:, MM]; ileri_out = {}
    for yon, sgn in (("UP", 1), ("DOWN", -1)):
        y = np.where(np.isfinite(f30e[:, MM]), sgn * f30e[:, MM] >= 1.0, False)
        skor = np.full((V.S, NM), np.nan); trq = {}
        for te in range(len(V.gunler)):
            tr = V.gi != te; ts = V.gi == te
            g5 = np.arange(NM) % 5 == 0
            Xtr = Fm[tr][:, g5].reshape(-1, nf); ytr = y[tr][:, g5].reshape(-1).astype(float)
            ok = np.isfinite(Xtr).all(1)
            mu = Xtr[ok].mean(0); sd = Xtr[ok].std(0) + 1e-9
            w = fit(np.clip((Xtr[ok] - mu) / sd, -4, 4), ytr[ok], lam=5.0)
            Xte = Fm[ts].reshape(-1, nf); okt = np.isfinite(Xte).all(1); s = np.full(len(Xte), np.nan)
            s[okt] = skorla(w, mu, sd, Xte[okt]); skor[ts] = s.reshape(-1, NM)
            trq[te] = float(np.quantile(skorla(w, mu, sd, Xtr[ok]), 0.95))
        obs, nul = perm_auc(skor, y, V.gi, nperm, u)
        p = float(((nul >= obs).sum() + 1) / (nperm + 1))
        gun = []
        for g in range(len(V.gunler)):
            m = (V.gi == g)[:, None] & np.isfinite(skor); yy = y[m]; ss = skor[m]
            if 20 <= yy.sum() <= len(yy) - 20:
                r = ranks(ss); gun.append(round(float((r[yy].sum() - yy.sum() * (yy.sum() + 1) / 2) / (yy.sum() * (len(yy) - yy.sum()))), 3))
            else: gun.append(None)
        # tek özellik AUC (betimsel, havuz)
        tek = {}
        okm = np.isfinite(Fm).all(2)
        for j in range(nf):
            x = Fm[..., j][okm]; yy = y[okm]; r = ranks(x)
            a = float((r[yy].sum() - yy.sum() * (yy.sum() + 1) / 2) / (yy.sum() * (len(yy) - yy.sum())))
            tek[ad[j]] = round(a, 3)
        tek = dict(sorted(tek.items(), key=lambda kv: -abs(kv[1] - 0.5))[:8])
        # işlem: skor >= eğitim q95, giriş t+1, çıkış 30/60, 30 dk durulma, yön sgn
        islem = {}
        for h in (30, 60):
            fh = fwd(V, h, bas=1)
            r_ham = np.full((V.S, N), np.nan)
            with np.errstate(all="ignore"):
                r_ham[:, : N - h - 1] = (np.log(V.P[:, 1 + h:]) - np.log(V.P[:, 1:N - h])) * 100
            evs = []
            for i in range(V.S):
                q = trq[V.gi[i]]; son = -999
                for jj, m in enumerate(MM):
                    if np.isfinite(skor[i, jj]) and skor[i, jj] >= q and m - son > 30 and np.isfinite(r_ham[i, m]):
                        evs.append((i, m)); son = m
            evs = np.array(evs, int).reshape(-1, 2)
            if len(evs) == 0: islem[f"h{h}"] = {"n": 0}; continue
            rh = sgn * r_ham[evs[:, 0], evs[:, 1]] - COST; ra = sgn * fh[evs[:, 0], evs[:, 1]] - COST
            gp = [float(np.mean(rh[V.gi[evs[:, 0]] == g])) for g in range(len(V.gunler)) if (V.gi[evs[:, 0]] == g).any()]
            # rastgele zaman tabanı: aynı hisse-gün, aynı sayıda
            rr = []
            for _r in range(200):
                mm = rng.integers(M_LO, B.M_HI + 1, len(evs)); v = sgn * r_ham[evs[:, 0], mm] - COST; rr.append(np.nanmean(v))
            rr = np.array(rr)
            islem[f"h{h}"] = {"n": int(len(evs)), "ham_net_%": round(float(rh.mean()), 3), "xu_arin_net_%": round(float(np.nanmean(ra)), 3), "isabet_%": round(float((rh > 0).mean() * 100), 1),
                              "gun_pozitif": f"{sum(x > 0 for x in gp)}/{len(gp)}", "rastgele_ort_%": round(float(rr.mean()), 3), "p_rastgele_ustu": round(float(((rr >= rh.mean()).sum() + 1) / 201), 3)}
        ileri_out[yon] = {"auc": round(float(obs), 3), "null_ort": round(float(nul.mean()), 3), "p": round(p, 4), "gunluk_auc": gun, "olay_orani_%": round(float(y.mean() * 100), 2), "tek_ozellik_auc_en_uc8": tek, "islem": islem}
        pl.append((f"A|ileri|{yon}", p))
    out["ileri_test"] = ileri_out
    out["bh_A"] = {"test": len(pl), "gecen": sorted(bh_say(pl))}
    out["sure_sn"] = round(time.time() - t0)
    return out, pl


# ---------------- KATMAN B: günlük ----------------
KB = ["MLB", "YKR", "AKM", "IYM", "TAC"]


def katman_B(nperm):
    import pandas as pd
    import akd30_kanit as K
    from bofa_davranis import BIST30
    t0 = time.time(); rng = np.random.default_rng(SEED)
    a = K.akd_yukle(); a = a[a.hisse.isin(BIST30)]
    hv = a.groupby(["tarih", "hisse"]).hv.first()
    net = a[a.kurum.isin(KB)].pivot_table(index=["tarih", "hisse"], columns="kurum", values="net_tl", aggfunc="sum").reindex(hv.index).fillna(0.0)
    d = pd.DataFrame({"hv": hv})
    for k in KB: d[k] = net.get(k, 0.0) / d.hv
    d["ALGO"] = d.MLB + d.YKR
    d = d.reset_index()
    oh = pd.read_csv(Path("C:/dev/takas-analiz/data/store/evren_ohlcv.csv")); oh["tarih"] = pd.to_datetime(oh.tarih)
    xu = pd.read_csv(B.VERI / "xu030_gunluk.csv"); xu["tarih"] = pd.to_datetime(xu.Date); xu = xu.sort_values("tarih")[["tarih", "Open", "Close"]].rename(columns={"Open": "xo", "Close": "xc"})
    d = d.merge(oh[["tarih", "hisse", "acilis", "kapanis"]], on=["tarih", "hisse"], how="inner").merge(xu, on="tarih", how="inner").sort_values(["hisse", "tarih"]).reset_index(drop=True)
    g = d.groupby("hisse")
    # hedef: giriş t+1 açılış, çıkış t+5 kapanış (AKD t günü 18:10 sonrası bilinir)
    d["ham5"] = (g.kapanis.shift(-5) / g.acilis.shift(-1) - 1) * 100
    d["xu5"] = (g.xc.shift(-5) / g.xo.shift(-1) - 1) * 100
    d["arin5"] = d.ham5 - d.xu5
    d["ret5"] = (d.kapanis / g.kapanis.shift(5) - 1) * 100 - (d.xc / g.xc.shift(5) - 1) * 100
    d["hv20"] = d.hv / g.hv.transform(lambda s: s.shift(1).rolling(20, min_periods=10).mean())
    d["bosluk"] = (d.tarih - g.tarih.shift(1)).dt.days
    d["FIYAT"] = (d.kapanis / g.kapanis.shift(1) - 1) - (d.xc / g.xc.shift(1) - 1)
    ad = []
    for k in KB + ["ALGO"]:
        x = d[k]; gk = d.groupby("hisse")[k]
        sgn = np.where(x >= 0.02, 1, np.where(x <= -0.02, -1, 0))
        seri = np.zeros(len(d)); prevh = None; c = 0
        for j, (h, s) in enumerate(zip(d.hisse.values, sgn)):
            if h != prevh: c = 0; prevh = h
            c = (c + s if (s != 0 and np.sign(c) == s) else s)
            seri[j] = c
        d[f"{k}_pay"] = x
        d[f"{k}_seri"] = seri
        d[f"{k}_kum5"] = gk.transform(lambda s: s.rolling(5, min_periods=3).sum())
        d[f"{k}_birikim"] = np.where(d.ret5 <= 0, d[f"{k}_kum5"], 0.0)
        d[f"{k}_ivme"] = x - gk.transform(lambda s: s.shift(1).rolling(5, min_periods=3).mean())
        es = "YKR" if k == "MLB" else "MLB" if k == "YKR" else None
        if es: d[f"{k}_ciftli"] = np.sign(x) * ((np.sign(x) == np.sign(d[es])) & (x.abs() >= 0.02) & (d[es].abs() >= 0.02))
        else: d[f"{k}_ciftli"] = np.sign(x) * ((np.sign(x) == np.sign(d.ALGO)) & (x.abs() >= 0.02) & (d.ALGO.abs() >= 0.02))
        ad += [f"{k}_{s}" for s in ("pay", "seri", "kum5", "birikim", "ivme", "ciftli")]
    d = d.dropna(subset=["arin5", "ret5"]).reset_index(drop=True)
    out = {"n": int(len(d)), "hisse": int(d.hisse.nunique()), "tarih": [str(d.tarih.min().date()), str(d.tarih.max().date())], "gun": int(d.tarih.nunique())}
    # --- olay çalışması: UP_g = arin5 >= +5 (önceki 5 günde olay yok)
    d["up"] = False
    for h, gg in d.groupby("hisse"):
        son = -99
        for j, (idx, v) in enumerate(zip(gg.index, gg.arin5.values)):
            if v >= 5 and j - son > 5: d.at[idx, "up"] = True; son = j
    out["n_up"] = int(d.up.sum())
    # profil: olay gününden (t) geriye 0..9 gün kurum payı
    prof = {}
    dd = d.set_index(["hisse"]).copy()
    for k in ("MLB", "YKR", "ALGO", "AKM", "IYM", "TAC", "FIYAT"):
        rows = {"UP": [], "kontrol": []}; pv = []
        lagm = np.stack([d.groupby("hisse")[k].shift(l).values for l in range(10)], 1)  # t, t-1..t-9
        up = d.up.values; okk = np.isfinite(lagm).all(1)
        dt_codes = d.tarih.factorize()[0]
        for l in range(10):
            x = lagm[okk, l]; uu = up[okk]; dc = dt_codes[okk]
            obs = x[uu].mean() - x[~uu].mean()
            nul = np.empty(nperm)
            order = np.argsort(dc, kind="stable"); xs = x[order]; us = uu[order]; bnd = np.flatnonzero(np.diff(dc[order])) + 1
            dcs = dc[order]
            for p in range(nperm):
                perm = np.lexsort((rng.random(len(xs)), dcs))
                u2 = us[perm]; nul[p] = xs[u2].mean() - xs[~u2].mean()
            pv.append(float(((np.abs(nul) >= abs(obs)).sum() + 1) / (nperm + 1)))
            rows["UP"].append(round(float(x[uu].mean() * 100), 2)); rows["kontrol"].append(round(float(x[~uu].mean() * 100), 2))
        prof[k] = {"gecikme_gun": list(range(10)), "UP_pay_%": rows["UP"], "kontrol_pay_%": rows["kontrol"], "p": [round(v, 4) for v in pv]}
    out["olay_profili"] = prof
    # fiyat-eşleşmeli fark (t günü arındırılmış getiri beşlisi içinde UP - kontrol): BofA satışı yalnız düşüşün yansıması mı?
    es = {}
    dq = d.dropna(subset=["FIYAT"]).copy(); dq["q"] = pd.qcut(dq.FIYAT, 5, labels=False)
    for k in ("MLB", "YKR", "ALGO"):
        fk = []
        for qq, gq in dq.groupby("q"):
            if gq.up.sum() >= 10: fk.append((gq[gq.up][k].mean() - gq[~gq.up][k].mean(), int(gq.up.sum())))
        es[k] = {"kova_fark_%": [round(float(f) * 100, 2) for f, _ in fk], "n_up": [n for _, n in fk]}
    es["UP_t_gunu_getiri_%"] = round(float(d[d.up].FIYAT.mean() * 100), 2); es["kontrol_t_gunu_getiri_%"] = round(float(d[~d.up].FIYAT.mean() * 100), 2)
    out["fiyat_eslesmeli"] = es
    pl = [(f"B|olay|{k}|l{l}", prof[k]["p"][l]) for k in prof for l in range(10)]
    # --- zaman-dışı ileri test
    tarihler = np.sort(d.tarih.unique()); kes = tarihler[int(len(tarihler) * 0.6)]
    tr = d[d.tarih < kes]; ts = d[d.tarih >= kes].copy()
    out["bolme"] = {"egitim_son": str(pd.Timestamp(kes).date()), "n_egitim": int(len(tr)), "n_test": int(len(ts))}
    ts_dc = ts.tarih.factorize()[0]; order = np.argsort(ts_dc, kind="stable"); bnd = np.flatnonzero(np.diff(ts_dc[order])) + 1
    parts = np.split(np.arange(len(ts)), bnd)
    yv = ts.arin5.values[order]; yr = ranks(yv)
    tek = {}
    for f in ad:
        x = ts[f].values[order]; ok = np.isfinite(x)
        if ok.sum() < 200 or np.nanstd(x) == 0: continue
        xr = ranks(np.where(ok, x, np.nanmedian(x)))
        rho = float(np.corrcoef(xr, yr)[0, 1])
        nul = np.empty(nperm)
        dcs = ts_dc[order]
        for p in range(nperm):
            perm = np.lexsort((rng.random(len(xr)), dcs)); nul[p] = np.corrcoef(xr[perm], yr)[0, 1]
        p2 = float(((np.abs(nul) >= abs(rho)).sum() + 1) / (nperm + 1))
        thr = np.nanquantile(tr[f].values, 0.90)
        top = ts[ts[f] >= thr] if thr > np.nanmin(tr[f].values) else ts[ts[f] > thr]
        # gün-ortalamalı üst kova (aynı gün çok hisse bağımsız sayılmaz)
        gtop = top.groupby("tarih")[["arin5", "ham5"]].mean()
        tek[f] = {"rho": round(rho, 3), "p": round(p2, 4), "ust10_n": int(len(top)), "ust10_arin5_%": round(float(top.arin5.mean()), 3), "ust10_ham5_net_%": round(float(top.ham5.mean() - COST), 3),
                  "ust10_gun_ort_arin_%": round(float(gtop.arin5.mean()), 3), "test_ort_arin5_%": round(float(ts.arin5.mean()), 3), "test_ort_ham5_%": round(float(ts.ham5.mean()), 3)}
        pl.append((f"B|ileri|{f}", p2))
    out["ileri_tek"] = dict(sorted(tek.items(), key=lambda kv: kv[1]["p"]))
    # birleşik lojistik: arin5 > 0
    Xtr = tr[ad].values; ok = np.isfinite(Xtr).all(1); mu = Xtr[ok].mean(0); sd = Xtr[ok].std(0) + 1e-9
    w = fit(np.clip((Xtr[ok] - mu) / sd, -4, 4), (tr.arin5.values[ok] > 0).astype(float), lam=5.0)
    Xte = ts[ad].values; okt = np.isfinite(Xte).all(1); s = np.full(len(ts), np.nan); s[okt] = skorla(w, mu, sd, Xte[okt]); ts["skor"] = s
    yy = (ts.arin5.values > 0); m = np.isfinite(s); r = ranks(s[m]); y1 = yy[m]
    auc = float((r[y1].sum() - y1.sum() * (y1.sum() + 1) / 2) / (y1.sum() * (len(y1) - y1.sum())))
    q = np.quantile(skorla(w, mu, sd, np.clip(Xtr[ok], -1e9, 1e9)), 0.9); top = ts[ts.skor >= q]
    out["ileri_birlesik"] = {"auc_test": round(auc, 3), "ust10_n": int(len(top)), "ust10_arin5_%": round(float(top.arin5.mean()), 3), "ust10_ham5_net_%": round(float(top.ham5.mean() - COST), 3),
                             "agirlik_en_buyuk6": dict(sorted({ad[j]: round(float(w[j + 1]), 3) for j in range(len(ad))}.items(), key=lambda kv: -abs(kv[1]))[:6])}
    out["bh_B"] = {"test": len(pl), "gecen": sorted(bh_say(pl))}
    out["sure_sn"] = round(time.time() - t0)
    return out, pl


def main():
    ar = sys.argv; nperm = int(ar[ar.index("--perm") + 1]) if "--perm" in ar else 1000
    kat = ar[ar.index("--katman") + 1] if "--katman" in ar else "hepsi"
    pl_all = []
    if kat in ("A", "hepsi"):
        A, pl = katman_A(nperm); pl_all += pl
        (B.VERI / "algo_dongu_A.json").write_text(json.dumps(A, ensure_ascii=False, indent=1), encoding="utf-8")
        print("A n:", A["n"], "sure", A["sure_sn"])
        for yon in ("UP", "DOWN"):
            it = A["olay_izi"][yon]; top = sorted(it.items(), key=lambda kv: kv[1]["p"])[:6]
            print(yon, "iz:", "; ".join(f"{k} {v['etki_sd']:+.2f} (p{v['p']})" for k, v in top))
            t = A["ileri_test"][yon]; print(yon, "ileri AUC", t["auc"], "null", t["null_ort"], "p", t["p"], "gun", t["gunluk_auc"], "islem", t["islem"])
        print("BH A:", A["bh_A"])
    if kat in ("B", "hepsi"):
        Bo, pl = katman_B(nperm); pl_all += pl
        (B.VERI / "algo_dongu_B.json").write_text(json.dumps(Bo, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
        print("B n:", Bo["n"], Bo["tarih"], "UP olay", Bo["n_up"], Bo["bolme"], "sure", Bo["sure_sn"])
        for k, v in Bo["olay_profili"].items(): print("prof", k, "UP", v["UP_pay_%"][:5], "kon", v["kontrol_pay_%"][:5], "p", v["p"][:5])
        for k, v in list(Bo["ileri_tek"].items())[:8]: print("ileri", k, v)
        print("birlesik", Bo["ileri_birlesik"]); print("BH B:", Bo["bh_B"])
    print("BH toplam:", len(pl_all), "test, geçen:", bh_say(pl_all))


if __name__ == "__main__":
    main()
