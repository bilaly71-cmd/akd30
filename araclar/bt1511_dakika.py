"""bt1511 dakika backtesti (15.11.2026). ON KAYIT: C:/dev/_notlar/akd30/backtest_1511/DAKIKA_KAYIT.md
A kurum oncu karnesi, B yuruyen-ileri birlesik skor, C yukselis baslangici, G hacim soku x kim. LLM yok.
Kullanim: python bt1511_dakika.py [--evren 30|100|hepsi]   Cikti: veri/bt1511_dakika.json (+ ozet stdout)
"""
from __future__ import annotations
import json, sys, time
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parent))
from bt1511_dakika_veri import kur

CIKTI = Path(__file__).resolve().parents[1] / "veri" / "bt1511_dakika.json"
G = np.arange(615, 1051, 5)           # 10:15-17:30
HS = (15, 30, 60)
W = 15
COST = 0.0010
KMAX = 60
SEED = 20261115


def rk(a):
    o = np.empty(len(a)); o[np.argsort(a, kind="mergesort")] = np.arange(len(a)); return o


def spear(x, y):
    if len(x) < 30: return np.nan
    a, b = rk(x), rk(y); a -= a.mean(); b -= b.mean()
    d = np.sqrt((a * a).sum() * (b * b).sum()); return float((a * b).sum() / d) if d > 0 else np.nan


def kismi(x, y, z):
    """rank(x) ve rank(y)'den rank(z) cikarilmis korelasyon."""
    if len(x) < 30: return np.nan
    a, b, c = rk(x), rk(y), rk(z)
    a -= a.mean(); b -= b.mean(); c -= c.mean(); cc = (c * c).sum()
    if cc <= 0: return spear(x, y)
    a = a - c * (a @ c) / cc; b = b - c * (b @ c) / cc
    d = np.sqrt((a * a).sum() * (b * b).sum()); return float((a * b).sum() / d) if d > 0 else np.nan


def tstat(v):
    v = np.asarray([x for x in v if np.isfinite(x)])
    if len(v) < 2 or v.std(ddof=1) == 0: return float("nan")
    return float(v.mean() / (v.std(ddof=1) / np.sqrt(len(v))))


def bh(p, q=0.10):
    p = np.asarray(p); n = len(p); o = np.argsort(p); ok = np.zeros(n, bool)
    th = q * np.arange(1, n + 1) / n; passed = np.where(p[o] <= th)[0]
    if len(passed): ok[o[:passed.max() + 1]] = True
    return ok


def p_from_t(t, df):
    from math import erf, sqrt
    if not np.isfinite(t): return 1.0
    # t dagilimi yaklasimi (df kucuk): Student-t cdf icin basit seri yerine normal + df duzeltmesi
    z = t * (1 - 1 / (4 * df)) / np.sqrt(1 + t * t / (2 * df))
    return float(2 * (1 - 0.5 * (1 + erf(abs(z) / sqrt(2)))))


# ------------------------------------------------------------------ satir tablosu
def tablo(V, evren):
    sd = V["sd"]
    if evren == "30": sd = [s for s in sd if s["step"] == 1]
    elif evren == "100": sd = [s for s in sd if s["step"] == 5]
    gunler = V["gunler"]; gix = {g: i for i, g in enumerate(gunler)}
    # kurum sozlugu: toplam |net TL| en buyuk KMAX
    top = {}
    for s in sd:
        P = s["P"]; L = s["L"]
        if not np.isfinite(P).any(): continue
        pm = np.nanmedian(P)
        for r, k in enumerate(s["kur"]):
            d = np.diff(L[r][np.isfinite(L[r])])
            top[k] = top.get(k, 0.0) + float(np.abs(d).sum()) * pm
    kurumlar = [k for k, _ in sorted(top.items(), key=lambda x: -x[1])[:KMAX]]
    ki = {k: i for i, k in enumerate(kurumlar)}
    rows = {"gun": [], "hs": [], "m": [], "step": [], "past15": [], "past60": [], "xpast15": [], "vr": [], "brd": [], "hhi": []}
    for h in HS: rows[f"f{h}"] = []; rows[f"dd{h}"] = []
    PAY = []; PAY5 = []
    for s in sd:
        P, X, H, L = s["P"], s["X"], s["H"], s["L"]
        with np.errstate(all="ignore"):
            e = np.log(P) - np.log(X); lx = np.log(X)
        ok = np.isfinite(e[G]) & np.isfinite(H[G]) & np.isfinite(H[G - W]) & ((H[G] - H[G - W]) > 0)
        for h in HS: ok &= np.isfinite(e[np.minimum(G + 1 + h, 1099)]) & (G + 1 + h <= 1090)
        g = G[ok]
        if len(g) == 0: continue
        dH = H[g] - H[g - W]
        pay = np.zeros((len(g), KMAX), np.float32); pay5 = np.zeros((len(g), KMAX), np.float32)
        dH5 = H[g] - H[g - 5]
        for r, k in enumerate(s["kur"]):
            if k not in ki: continue
            Lr = np.nan_to_num(L[r].astype(float))
            pay[:, ki[k]] = (Lr[g] - Lr[g - W]) * P[g] / dH
            with np.errstate(all="ignore"):
                pay5[:, ki[k]] = np.where(dH5 > 0, (Lr[g] - Lr[g - 5]) * P[g] / dH5, 0)
        pay = np.clip(pay, -1, 1); pay5 = np.clip(np.nan_to_num(pay5), -1, 1)
        PAY.append(pay); PAY5.append(pay5)
        n = len(g)
        rows["gun"] += [gix[s["gun"]]] * n; rows["hs"] += [s["hs"]] * n; rows["m"] += g.tolist(); rows["step"] += [s["step"]] * n
        rows["past15"] += (e[g] - e[g - 15]).tolist(); rows["past60"] += (e[g] - e[np.maximum(g - 60, 0)]).tolist()
        rows["xpast15"] += (lx[g] - lx[g - 15]).tolist()
        # hacim hizi: son 15 dk / gun ici ortalama hiz (10:00'dan beri)
        t0 = 600
        with np.errstate(all="ignore"):
            ort = H[g] / np.maximum(g - t0, 1)
            rows["vr"] += np.nan_to_num((dH / W) / ort, nan=1.0).tolist()
        bpos = np.clip(pay, 0, None)
        rows["brd"] += (pay > 0.01).sum(1).tolist()
        sb = bpos.sum(1); rows["hhi"] += np.where(sb > 0, (bpos ** 2).sum(1) / np.maximum(sb ** 2, 1e-12), 0).tolist()
        for h in HS:
            a = e[g + 1]
            rows[f"f{h}"] += (e[g + 1 + h] - a).tolist()
            # yol boyunca en dusuk (giristen)
            mins = np.array([np.nanmin(e[x + 1:x + 2 + h]) for x in g]) - a
            rows[f"dd{h}"] += mins.tolist()
    T = {k: np.asarray(v) for k, v in rows.items()}
    T["pay"] = np.vstack(PAY) if PAY else np.zeros((0, KMAX)); T["pay5"] = np.vstack(PAY5) if PAY5 else np.zeros((0, KMAX))
    T["kurumlar"] = kurumlar; T["gunler"] = gunler
    # piyasa capinda: ayni gun-dakika icin MLB sepet genisligi (kac hissede MLB pay15 > %2) ve endeks genisligi
    return T


def sepet(T):
    key = T["gun"] * 2000 + T["m"]
    kM = T["kurumlar"].index("MLB") if "MLB" in T["kurumlar"] else None
    out = np.zeros(len(key)); up = np.zeros(len(key))
    uk, inv = np.unique(key, return_inverse=True)
    if kM is not None:
        b = (T["pay"][:, kM] > 0.02).astype(float) - (T["pay"][:, kM] < -0.02).astype(float)
        s = np.bincount(inv, weights=b); c = np.bincount(inv); out = (s / np.maximum(c, 1))[inv]
    u = (T["past15"] > 0).astype(float); up = (np.bincount(inv, weights=u) / np.maximum(np.bincount(inv), 1))[inv]
    return out, up


# ------------------------------------------------------------------ A: kurum karnesi
def A(T):
    gun = T["gun"]; nd = int(gun.max()) + 1
    res = []
    for j, k in enumerate(T["kurumlar"]):
        x = T["pay"][:, j]
        akt = (x != 0)
        if akt.mean() < 0.15: continue
        r = {"kurum": k, "aktif": round(float(akt.mean()), 3)}
        es = [spear(x[gun == d], T["past15"][gun == d]) for d in range(nd)]
        r["esz"] = round(float(np.nanmean(es)), 4)  # eszamanli (fiyat itici mi)
        for h in HS:
            y = T[f"f{h}"]
            c = [kismi(x[gun == d], y[gun == d], T["past15"][gun == d]) for d in range(nd)]
            r[f"k{h}"] = round(float(np.nanmean(c)), 4); r[f"t{h}"] = round(tstat(c), 2)
            r[f"y1_{h}"] = round(float(np.nanmean(c[:nd // 2])), 4); r[f"y2_{h}"] = round(float(np.nanmean(c[nd // 2:])), 4)
            r[f"gun+_{h}"] = int(np.nansum(np.sign(c) == np.sign(np.nanmean(c))))
            # anlamli alim (pay >= %3) -> gun-ici ortalamaya gore fazla getiri, bp
            ev = []
            for d in range(nd):
                m = gun == d
                if (m & (x >= 0.03)).sum() >= 5:
                    ev.append((np.nanmean(y[m & (x >= 0.03)]) - np.nanmean(y[m])) * 1e4)
            r[f"al3_{h}"] = round(float(np.mean(ev)), 1) if ev else None; r[f"al3t_{h}"] = round(tstat(ev), 2) if len(ev) > 2 else None
            ev = []
            for d in range(nd):
                m = gun == d
                if (m & (x <= -0.03)).sum() >= 5:
                    ev.append((np.nanmean(y[m & (x <= -0.03)]) - np.nanmean(y[m])) * 1e4)
            r[f"sat3_{h}"] = round(float(np.mean(ev)), 1) if ev else None; r[f"sat3t_{h}"] = round(tstat(ev), 2) if len(ev) > 2 else None
        res.append(r)
    p = [p_from_t(r["t30"], nd - 1) for r in res]
    okk = bh(p) if res else []
    for r, pp, o in zip(res, p, okk):
        r["p30"] = round(pp, 4); r["bh30"] = bool(o)
        istikrar = np.sign(r["y1_30"]) == np.sign(r["y2_30"])
        r["sinif"] = ("bilgili+" if r["k30"] > 0 else "ters") if (o and istikrar) else ("ipucu+" if (r["k30"] > 0 and istikrar and abs(r["t30"]) >= 2) else ("ipucu-" if (istikrar and abs(r["t30"]) >= 2) else "gurultu"))
        r["rol"] = "itici" if r["esz"] > 0.05 else ("ters akim" if r["esz"] < -0.05 else "notr")
    res.sort(key=lambda r: -abs(r["t30"]) if np.isfinite(r["t30"]) else 0)
    return res


# ------------------------------------------------------------------ B: yuruyen-ileri birlesik skor
def ridge(Xtr, ytr, lam):
    mu = Xtr.mean(0); sd = Xtr.std(0) + 1e-9
    Z = (Xtr - mu) / sd; yc = ytr - ytr.mean()
    w = np.linalg.solve(Z.T @ Z + lam * len(Z) * np.eye(Z.shape[1]), Z.T @ yc)
    return w, mu, sd


def B(T, h=30, ufuklar=(30, 60), lam=0.5, min_egitim=3, ust=0.10):
    gun = T["gun"]; nd = int(gun.max()) + 1
    Xf = np.column_stack([T["pay"], T["past15"], T["past60"], T["vr"]])
    ad = T["kurumlar"] + ["past15", "past60", "vr"]
    y = T[f"f{h}"]
    gunluk = []; sonw = None
    rng = np.random.default_rng(SEED)
    for d in range(min_egitim, nd):
        tr = gun < d; te = gun == d
        ok = tr & np.isfinite(y) & np.isfinite(Xf).all(1)
        w, mu, sd = ridge(Xf[ok], np.clip(y[ok], -0.05, 0.05), lam)
        sonw = w
        Zt = (Xf[te] - mu) / sd; sk = np.nan_to_num(Zt @ w)
        mm = T["m"][te]
        sat = {"gun": T["gunler"][d]}
        for hh in ufuklar:
            yt = T[f"f{hh}"][te]
            L_, S_, A_, R_ = [], [], [], []
            for t in np.unique(mm):
                q = mm == t
                if q.sum() < 8: continue
                kk = max(2, int(round(ust * q.sum())))
                o = np.argsort(sk[q]); yy = yt[q]
                L_ += yy[o[-kk:]].tolist(); S_ += yy[o[:kk]].tolist(); A_ += yy.tolist()
                R_ += yy[rng.choice(q.sum(), kk, replace=False)].tolist()
            sat[f"ust{hh}_bp"] = round(float(np.mean(L_)) * 1e4, 1); sat[f"alt{hh}_bp"] = round(float(np.mean(S_)) * 1e4, 1)
            sat[f"hepsi{hh}_bp"] = round(float(np.mean(A_)) * 1e4, 1); sat[f"rast{hh}_bp"] = round(float(np.mean(R_)) * 1e4, 1)
            sat[f"n{hh}"] = len(L_)
            sat[f"isabet{hh}"] = round(float(np.mean(np.array(L_) > 0)), 3)
        sat["auc_ic"] = round(spear(sk, T[f"f{h}"][te]), 4)
        gunluk.append(sat)
    ozet = {}
    for hh in ufuklar:
        u = [g[f"ust{hh}_bp"] - g[f"hepsi{hh}_bp"] for g in gunluk]
        ls = [g[f"ust{hh}_bp"] - g[f"alt{hh}_bp"] for g in gunluk]
        ozet[f"ust_eksi_hepsi_{hh}"] = {"ort_bp": round(float(np.mean(u)), 1), "t": round(tstat(u), 2), "gun+": int(np.sum(np.array(u) > 0)), "gun": len(u)}
        ozet[f"ust_eksi_alt_{hh}"] = {"ort_bp": round(float(np.mean(ls)), 1), "t": round(tstat(ls), 2), "gun+": int(np.sum(np.array(ls) > 0))}
        net = [g[f"ust{hh}_bp"] - COST * 1e4 for g in gunluk]
        ozet[f"ust_net_fazla_{hh}"] = {"ort_bp": round(float(np.mean(net)), 1), "t": round(tstat(net), 2)}
    ic = [g["auc_ic"] for g in gunluk]
    ozet["ic_spearman"] = {"ort": round(float(np.nanmean(ic)), 4), "t": round(tstat(ic), 2)}
    agir = sorted(zip(ad, sonw.tolist()), key=lambda x: -abs(x[1]))[:15] if sonw is not None else []
    return {"gunluk": gunluk, "ozet": ozet, "son_agirlik": [(a, round(b, 5)) for a, b in agir]}


# ------------------------------------------------------------------ C: yukselis baslangici
def C(T, esik=0.015, dd=-0.004, h=60):
    gun = T["gun"]; nd = int(gun.max()) + 1
    y = (T[f"f{h}"] >= esik) & (T[f"dd{h}"] > dd)
    mb, up = sepet(T)
    kur = T["kurumlar"]
    sec = [k for k in ("MLB", "YKR", "MDS", "IYM", "AKM", "DZY", "GRM", "TEB", "HLY", "YAT", "BIY", "GLB", "VKY", "ZRY", "SKY", "INF") if k in kur]
    F = {"past15": T["past15"], "past60": T["past60"], "xpast15": T["xpast15"], "vr": T["vr"], "brd": T["brd"], "hhi": T["hhi"],
         "mlb_sepet": mb, "endeks_genislik": up, "saat": T["m"] / 60.0}
    for k in sec:
        F[f"pay15_{k}"] = T["pay"][:, kur.index(k)]
        F[f"pay5_{k}"] = T["pay5"][:, kur.index(k)]
    # saat-hisse kontrollu fark: olay ozelligi - ayni hisse ayni saat (+-10dk) diger gunlerin ortalamasi
    key_hs = T["hs"]; mm = T["m"]
    fark = {}
    idx_ev = np.where(y)[0]
    # declustering: ayni hisse-gun icinde 60 dk icinde ilk olay
    son = {}
    sec_ev = []
    for i in idx_ev:
        kk = (key_hs[i], gun[i])
        if kk in son and mm[i] - son[kk] < 60: continue
        son[kk] = mm[i]; sec_ev.append(i)
    sec_ev = np.array(sec_ev)
    by = {}
    for i in range(len(key_hs)): by.setdefault(key_hs[i], []).append(i)
    by = {k: np.array(v) for k, v in by.items()}
    for ad, f in F.items():
        dif, gunf = [], []
        for i in sec_ev:
            c = by[key_hs[i]]; c = c[(gun[c] != gun[i]) & (np.abs(mm[c] - mm[i]) <= 10)]
            if len(c) < 3: continue
            sdv = np.nanstd(f[c]) + 1e-9
            dif.append((f[i] - np.nanmean(f[c])) / sdv); gunf.append(gun[i])
        dif = np.array(dif); gunf = np.array(gunf)
        gm = [dif[gunf == d].mean() for d in range(nd) if (gunf == d).sum() >= 3]
        fark[ad] = {"etki_sd": round(float(np.mean(dif)), 3), "t_gun": round(tstat(gm), 2), "gun+": int(np.sum(np.array(gm) > 0)), "gun": len(gm)}
    # yuruyen-ileri model (lojistik yerine ridge-dogrusal olasilik; rank AUC)
    Xf = np.column_stack([F[k] for k in F]); Xf = np.nan_to_num(Xf)
    auc, tr_top = [], []
    for d in range(3, nd):
        tr = gun < d; te = gun == d
        w, mu, sd = ridge(Xf[tr], y[tr].astype(float), 1.0)
        s = ((Xf[te] - mu) / sd) @ w
        yt = y[te]
        if yt.sum() < 3: continue
        r = rk(s); auc.append(float((r[yt].mean() - (yt.sum() - 1) / 2) / (len(s) - yt.sum())))
        kk = max(3, int(0.05 * te.sum())); o = np.argsort(s)[-kk:]
        tr_top.append(float(np.mean(T["f60"][te][o]) * 1e4 - COST * 1e4))
    return {"olay_sayisi": int(len(sec_ev)), "olay_orani": round(float(y.mean()), 4), "fark": dict(sorted(fark.items(), key=lambda x: -abs(x[1]["t_gun"]) if np.isfinite(x[1]["t_gun"]) else 0)),
            "wf_auc": [round(a, 3) for a in auc], "wf_auc_ort": round(float(np.mean(auc)), 3) if auc else None, "wf_auc_t": round(tstat(np.array(auc) - 0.5), 2) if auc else None,
            "wf_ust5_net60_bp": [round(a, 1) for a in tr_top], "wf_ust5_ort": round(float(np.mean(tr_top)), 1) if tr_top else None, "wf_ust5_t": round(tstat(tr_top), 2) if tr_top else None}


# ------------------------------------------------------------------ G: hacim soku x kim
def Gsok(T, karne):
    gun = T["gun"]; nd = int(gun.max()) + 1; kur = T["kurumlar"]
    sok = T["vr"] >= 3
    out = {"n": int(sok.sum())}
    for ad in ("MLB", "MDS", "YKR", "IYM", "AKM"):
        if ad not in kur: continue
        x = T["pay"][:, kur.index(ad)]
        for yon, msk in (("al", x >= 0.03), ("sat", x <= -0.03)):
            for h in (30, 60):
                ev = []
                for d in range(nd):
                    m = (gun == d) & sok & msk
                    if m.sum() >= 3: ev.append((np.nanmean(T[f"f{h}"][m]) - np.nanmean(T[f"f{h}"][gun == d])) * 1e4)
                out[f"{ad}_{yon}_{h}"] = {"bp": round(float(np.mean(ev)), 1) if ev else None, "t": round(tstat(ev), 2) if len(ev) > 2 else None, "gun": len(ev),
                                         "n": int((sok & msk).sum())}
    # sok + yon: fiyat yukari mi asagi mi (devam mi donus mu)
    for yon, msk in (("yukari", T["past15"] > 0.005), ("asagi", T["past15"] < -0.005)):
        for h in (30, 60):
            ev = []
            for d in range(nd):
                m = (gun == d) & sok & msk
                if m.sum() >= 3: ev.append((np.nanmean(T[f"f{h}"][m]) - np.nanmean(T[f"f{h}"][gun == d])) * 1e4)
            out[f"fiyat_{yon}_{h}"] = {"bp": round(float(np.mean(ev)), 1) if ev else None, "t": round(tstat(ev), 2) if len(ev) > 2 else None, "gun": len(ev), "n": int((sok & msk).sum())}
    return out


def main():
    ev = sys.argv[sys.argv.index("--evren") + 1] if "--evren" in sys.argv else "hepsi"
    t0 = time.time()
    V = kur()
    S = {"evren": ev, "gunler": V["gunler"]}
    evrenler = ["30", "100"] if ev == "hepsi" else [ev]
    for e in evrenler:
        T = tablo(V, e)
        print(f"[{e}] satir {len(T['gun'])}, kurum {len(T['kurumlar'])}, {time.time()-t0:.0f} sn", flush=True)
        a = A(T); S[f"A_{e}"] = a
        b = B(T); S[f"B_{e}"] = b
        c = C(T); S[f"C_{e}"] = c
        g = Gsok(T, a); S[f"G_{e}"] = g
        print(f"[{e}] A ilk8:", [(r['kurum'], r['k30'], r['t30'], r['sinif'], r['rol']) for r in a[:8]], flush=True)
        print(f"[{e}] B:", json.dumps(b["ozet"], ensure_ascii=False), flush=True)
        print(f"[{e}] C: olay {c['olay_sayisi']} wfAUC {c['wf_auc_ort']} t {c['wf_auc_t']} ust5 {c['wf_ust5_ort']} t {c['wf_ust5_t']}", flush=True)
        print(f"[{e}] C fark ilk6:", list(c["fark"].items())[:6], flush=True)
    CIKTI.write_text(json.dumps(S, ensure_ascii=False, indent=1, default=float), encoding="utf-8")
    print(f"bitti {time.time()-t0:.0f} sn -> {CIKTI}")


if __name__ == "__main__":
    main()
