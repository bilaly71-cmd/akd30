"""bt1511 ALGO IZLERI (15.11.2026; DAKIKA_KAYIT D+E, on kayit _notlar/akd30/backtest_1511/ALGO_KAYIT.md).
1) parmak izi  2) metaemir tespiti + surukleme/geri donus  3) kurum->kurum onculuk + zincir profili
4) VIOP baz onculugu  5) canli kural adaylari (K1 yuruyen-ileri metaemir takibi, K2 VIOP baz).
Calistir: C:/dev/takas-analiz/.venv/Scripts/python.exe bt1511_algo.py   -> veri/bt1511_algo.json
Look-ahead yok: karar t'de yalniz <=t, giris t+1 dk. LLM yok.
"""
from __future__ import annotations
import glob, json, sys, time
from pathlib import Path
import numpy as np
import math
import pandas as pd


def rankdata(a, axis=None):
    """ortalama-bagli sira (scipy yok)"""
    a = np.asarray(a, float)
    if a.ndim == 1: return pd.Series(a).rank(method="average").to_numpy()
    if axis == 0: return pd.DataFrame(a).rank(axis=0, method="average").to_numpy()
    return pd.DataFrame(a).rank(axis=1, method="average").to_numpy()


def _betacf(a, b, x):
    qab, qap, qam = a + b, a + 1, a - 1; c, d = 1.0, 1 - qab * x / qap
    d = 1 / (d if abs(d) > 1e-30 else 1e-30); h = d
    for m in range(1, 300):
        m2 = 2 * m; aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1 + aa * d; d = 1 / (d if abs(d) > 1e-30 else 1e-30); c = 1 + aa / c if abs(c) > 1e-30 else 1e30; h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1 + aa * d; d = 1 / (d if abs(d) > 1e-30 else 1e-30); c = 1 + aa / c if abs(c) > 1e-30 else 1e30; de = d * c; h *= de
        if abs(de - 1) < 1e-12: break
    return h


def _ibeta(a, b, x):
    if x <= 0: return 0.0
    if x >= 1: return 1.0
    bt = math.exp(math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b) + a * math.log(x) + b * math.log(1 - x))
    return bt * _betacf(a, b, x) / a if x < (a + 1) / (a + b + 2) else 1 - bt * _betacf(b, a, 1 - x) / b


class tdist:
    @staticmethod
    def sf(t, df):
        return 0.5 * _ibeta(df / 2, 0.5, df / (df + t * t))

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bt1511_dakika_veri import kur

T0 = time.time()
RNG = np.random.default_rng(1511)
OUT = Path(__file__).resolve().parents[1] / "veri" / "bt1511_algo.json"
VIOP = "C:/dev/takas-analiz/data/raw/akd30_pano/viop_seri_*.json"
COST = 0.0010
NPERM = 500
J = {}


def tt(x):
    """gun-kumeli t: x = gun ortalamalari"""
    x = np.asarray([v for v in x if np.isfinite(v)])
    if len(x) < 3: return np.nan, np.nan, len(x)
    s = x.std(ddof=1)
    if s == 0: return np.nan, np.nan, len(x)
    t = x.mean() / (s / np.sqrt(len(x)))
    return float(t), float(2 * tdist.sf(abs(t), len(x) - 1)), len(x)


def bh(p, q=0.10):
    p = np.asarray(p, float); ok = np.isfinite(p); res = np.zeros(len(p), bool)
    if ok.sum() == 0: return res
    pp = p[ok]; n = len(pp); o = np.argsort(pp); th = q * np.arange(1, n + 1) / n
    passed = pp[o] <= th; k = np.max(np.where(passed)[0]) + 1 if passed.any() else 0
    sel = np.zeros(n, bool); sel[o[:k]] = True; res[np.where(ok)[0]] = sel
    return res


def r2(x, n=4):
    return None if x is None or not np.isfinite(x) else round(float(x), n)


V = kur(); SD = V["sd"]; GUN = V["gunler"]; GI = {g: i for i, g in enumerate(GUN)}; ND = len(GUN)
print(f"veri {len(SD)} hisse-gun, {time.time()-T0:.0f} sn", flush=True)
for s in SD:
    s["ex"] = (np.log(s["P"]) - np.log(s["X"])).astype(float)
    s["d"] = GI[s["gun"]]
B30 = [i for i, s in enumerate(SD) if s["step"] == 1]
HS = sorted({s["hs"] for s in SD})
EXM = {h: np.full((ND, 1100), np.nan) for h in HS}       # saat-hisse sifiri icin
for s in SD: EXM[s["hs"]][s["d"]] = s["ex"]

# =============== 1. PARMAK IZI (BIST30 1 dk) ===============
rows = {}
for i in B30:
    s = SD[i]; L = s["L"].astype(float); Hh = s["H"]; P = s["P"]; ex = s["ex"]
    m = np.arange(601, 1091)
    dH = Hh[m] - Hh[m - 1]
    msk = np.isfinite(dH) & (dH > 0) & np.isfinite(L[0, m]) & np.isfinite(L[0, m - 1])
    mm = m[msk]
    if len(mm) < 60: continue
    F = L[:, mm] - L[:, mm - 1]; Pv = P[mm]; dHv = dH[msk]
    dex = ex[mm] - ex[mm - 1]
    nz = F != 0; nnz = nz.sum(1); aF = np.abs(F)
    aktif = nz.mean(1)
    Sg = np.sign(F); M = F.shape[1]
    idx = np.where(nz, np.arange(M)[None, :], -1); last = np.maximum.accumulate(idx, axis=1)
    prev = np.concatenate([np.full((len(F), 1), -1), last[:, :-1]], axis=1)
    has = nz & (prev >= 0)
    same = (Sg == np.take_along_axis(Sg, np.clip(prev, 0, None), axis=1)) & has
    sure = same.sum(1) / np.maximum(has.sum(1), 1)
    mu = aF.sum(1) / np.maximum(nnz, 1); var = (aF ** 2).sum(1) / np.maximum(nnz, 1) - mu ** 2
    dcv = np.sqrt(np.maximum(var, 0)) / np.where(mu > 0, mu, np.nan)
    blk = (mm - 600) // 15; nb = blk.max() + 1; Bm = np.zeros((M, nb)); Bm[np.arange(M), blk] = 1
    gb = (aF * Pv) @ Bm; hb = dHv @ Bm; ab = (nz.astype(float) @ Bm) > 0
    sh = np.where(ab & (hb > 0), gb / np.where(hb > 0, hb, np.nan), np.nan)
    cnt = np.isfinite(sh).sum(1)
    pcv = np.where(cnt >= 4, np.nanstd(sh, 1) / np.nanmean(sh, 1), np.nan)
    yon = np.abs(F.sum(1)) / np.maximum(aF.sum(1), 1e-9)
    pay = (aF * Pv).sum(1) / dHv.sum()
    b5 = (mm - 600) // 5; n5 = b5.max() + 1; B5 = np.zeros((M, n5)); B5[np.arange(M), b5] = 1
    f5 = F @ B5; r5 = dex @ B5; ok5 = (np.ones(M) @ B5) > 0
    f5 = f5[:, ok5]; r5 = r5[ok5]
    rf = rankdata(f5, axis=1); rr = rankdata(r5)
    rf = rf - rf.mean(1, keepdims=True); rr = rr - rr.mean()
    den = np.sqrt((rf ** 2).sum(1) * (rr ** 2).sum())
    ters = np.where(den > 0, (rf * rr).sum(1) / np.where(den > 0, den, 1), np.nan)
    tl = (aF * Pv).sum(1)
    for k, kd in enumerate(s["kur"]):
        rows.setdefault(kd, []).append((nnz[k], aktif[k], sure[k], dcv[k], pcv[k], yon[k], pay[k], ters[k], tl[k]))

PI = {}
for kd, rr_ in rows.items():
    a = np.array(rr_, float); tl = a[:, 8].sum(); a = a[a[:, 0] >= 20]
    if len(a) < 5: continue
    md = np.nanmedian(a[:, 1:8], axis=0)
    PI[kd] = dict(n=len(a), aktif=md[0], sure=md[1], dcv=md[2], pcv=md[3], yon=md[4], pay=md[5], ters=md[6], brut_mtl=tl / 1e6)


def sinif(p):
    if p["aktif"] >= 0.25 and p["yon"] < 0.20: return "piyasa yapici"
    if p["aktif"] >= 0.25 and p["sure"] >= 0.60 and p["yon"] >= 0.20: return "yonlu algo"
    if p["ters"] <= -0.10: return "perakende-ters"
    return "gurultu"


for kd in PI: PI[kd]["sinif"] = sinif(PI[kd])
top20 = sorted(PI, key=lambda k: -PI[k]["brut_mtl"])[:20]
print("\n[1] PARMAK IZI (BIST30 1dk, medyan) kurum n aktif sure dilimCV povCV yon pay ters brutMTL sinif")
for k in top20:
    p = PI[k]
    print(f"  {k:4s} {p['n']:3d} {p['aktif']:.2f} {p['sure']:.2f} {p['dcv']:.2f} {p['pcv']:.2f} {p['yon']:.2f} {p['pay']:.3f} {p['ters']:+.2f} {p['brut_mtl']:8.0f} {p['sinif']}")
J["parmak_izi"] = {k: {a: (r2(b) if isinstance(b, float) else b) for a, b in PI[k].items()} for k in top20}
algo5 = [k for k in top20 if PI[k]["sinif"] == "yonlu algo" and k not in ("MLB", "YKR", "IYM", "AKM", "DZY", "MDS")]
not_algo = ""
if len(algo5) < 5:
    ek = sorted([k for k in top20 if k not in algo5 and k not in ("MLB", "YKR", "IYM", "AKM", "DZY", "MDS")], key=lambda k: -PI[k]["sure"])
    not_algo = f"yonlu algo sinifi {len(algo5)} kurum; sureklilik sirasiyla tamamlandi: {ek[:5-len(algo5)]}"
    algo5 += ek[:5 - len(algo5)]
algo5 = algo5[:5]
KURM = ["MLB", "YKR", "IYM", "AKM", "DZY", "MDS"] + algo5
print("  metaemir kurumlari:", KURM, not_algo)

# =============== 2. METAEMIR ===============
LO, HI = 620, 1050


def tespit(X):
    ev = []   # (sdi, kur, t, s, e)
    for i in B30:
        s = SD[i]; L = s["L"].astype(float); Hh = s["H"]; P = s["P"]
        F = np.full_like(L, np.nan); F[:, 1:] = L[:, 1:] - L[:, :-1]
        pos = np.nan_to_num(F > 0).astype(int); neg = np.nan_to_num(F < 0).astype(int)
        bad = np.isnan(F).astype(int)
        cp = np.cumsum(pos, 1); cn = np.cumsum(neg, 1); cb = np.cumsum(bad, 1)
        t = np.arange(21, 1100)
        np_ = cp[:, t] - cp[:, t - 20]; nn_ = cn[:, t] - cn[:, t - 20]; nb_ = cb[:, t] - cb[:, t - 20]
        net = L[:, t] - L[:, t - 20]; h20 = Hh[t] - Hh[t - 20]
        sh = np.where(h20 > 0, net * P[t] / np.where(h20 > 0, h20, np.nan), np.nan)
        cbuy = (np_ >= 14) & (sh >= X) & (nb_ == 0); csel = (nn_ >= 14) & (sh <= -X) & (nb_ == 0)
        D10 = np.full_like(L, np.nan); D10[:, 10:] = L[:, 10:] - L[:, :-10]
        for sgn, C in ((1, cbuy), (-1, csel)):
            Cp = np.zeros_like(C); Cp[:, 1:] = C[:, :-1]
            on = C & ~Cp
            kk, tt_ = np.nonzero(on)
            ends = {}
            for k, ti in zip(kk, tt_):
                tm = t[ti]
                if tm < LO or tm > HI: continue
                if tm < ends.get(k, -1): continue
                row = sgn * D10[k, tm + 1:1091]
                w = np.flatnonzero(~(row > 0))      # durdu/dondu ya da veri yok
                e = tm + 1 + w[0] if len(w) else 1091
                if e <= 1090 and not np.isfinite(D10[k, e]): e = 1091
                ends[k] = e
                ev.append((i, s["kur"][k], tm, sgn, e))
    return ev


def olc(ev):
    n = len(ev)
    si = np.array([e[0] for e in ev]); tm = np.array([e[2] for e in ev]); sg = np.array([e[3] for e in ev], float)
    ee = np.array([e[4] for e in ev]); kd = np.array([e[1] for e in ev])
    EXa = np.stack([SD[i]["ex"] for i in B30]); pos = {i: j for j, i in enumerate(B30)}
    ri = np.array([pos[i] for i in si])
    def g(a, idx):
        idx = np.asarray(idx); ok = (idx >= 0) & (idx < 1100); out = np.full(len(idx), np.nan)
        out[ok] = EXa[ri[ok] if np.ndim(a) else ri[ok], idx[ok]]; return out
    R = {"kur": kd, "d": np.array([SD[i]["d"] for i in si]), "s": sg, "t": tm, "e": ee, "si": si}
    R["pre"] = sg * (g(1, tm) - g(1, tm - 20))
    for h in (15, 30, 60):
        a = g(1, tm + 1 + h); a[tm + 1 + h > 1090] = np.nan
        R[f"D{h}"] = sg * (a - g(1, tm + 1))
        nul = np.full(n, np.nan)
        for j in range(n):   # olay sayisi kadar (kurum x dakika degil)
            M_ = EXM[SD[si[j]]["hs"]]; o = [d for d in range(ND) if d != SD[si[j]]["d"]]
            if tm[j] + 1 + h <= 1090:
                nul[j] = sg[j] * np.nanmean(M_[o, tm[j] + 1 + h] - M_[o, tm[j] + 1]) if np.isfinite(M_[o, tm[j] + 1 + h] - M_[o, tm[j] + 1]).any() else np.nan
        R[f"A{h}"] = R[f"D{h}"] - nul
    for h in (30, 60):
        ok = ee + 1 + h <= 1090
        a = np.full(n, np.nan); a[ok] = sg[ok] * (EXa[ri[ok], ee[ok] + 1 + h] - EXa[ri[ok], ee[ok] + 1])
        R[f"R{h}"] = a
    L15 = np.full(n, np.nan)
    for j in range(n):
        s = SD[si[j]]; k = s["kur"].index(kd[j])
        if tm[j] + 15 < 1100: L15[j] = sg[j] * (s["L"][k, tm[j] + 15] - s["L"][k, tm[j]])
    R["surer"] = np.where(np.isfinite(L15), (L15 > 0).astype(float), np.nan)
    R["sure_dk"] = np.where(ee <= 1090, ee - tm, np.nan)
    return R, EXa, ri


def kaydir(R, EXa, ri, mask, key):
    """kurum-hisse-gun grubu basina ayni dairesel kaydirma; ortalama key dagilimi"""
    tm = R["t"][mask]; sg = R["s"][mask]; r = ri[mask]; si = R["si"][mask]
    h = int(key[1:]); W = 1030 - LO
    if key[0] == "R":
        tm = R["e"][mask]; ok = tm + 1 + h <= 1090; tm, sg, r, si = tm[ok], sg[ok], r[ok], si[ok]
    grp = np.unique(si, return_inverse=True)[1]
    U = RNG.integers(0, W, size=(NPERM, grp.max() + 1 if len(grp) else 1))
    t2 = LO + (np.clip(tm, LO, 1029) - LO + U[:, grp]) % W
    a = EXa[r[None, :], t2 + 1 + h] - EXa[r[None, :], t2 + 1]
    return np.nanmean(sg[None, :] * a, axis=1)


def kaydir_surer(R, mask):
    si = R["si"][mask]; kd = R["kur"][mask]; sg = R["s"][mask]
    grp, inv = np.unique(si, return_inverse=True); W = 1030 - LO
    U = RNG.integers(0, W, size=(NPERM, len(grp)))
    out = np.zeros(NPERM)
    rowsL = [SD[i]["L"][SD[i]["kur"].index(k)] for i, k in zip(si, kd)]
    Lm = np.stack(rowsL).astype(float)
    t2 = LO + (U[:, inv]) % W
    a = Lm[np.arange(len(si))[None, :], t2 + 15] - Lm[np.arange(len(si))[None, :], t2]
    v = sg[None, :] * a
    return np.nanmean(np.where(np.isfinite(v), (v > 0).astype(float), np.nan), axis=1)


MET = {}; TESTS = []
for X in (0.10, 0.05):
    ev = tespit(X); R, EXa, ri = olc(ev)
    tag = f"X{int(X*100)}"
    print(f"\n[2] METAEMIR {tag}: {len(ev)} olay ({time.time()-T0:.0f} sn)")
    print("  kurum   n  pre   D15   D30   D60  (anormal bp, t)  surer(kaydir)  R30  R60  sure_dk  netD30")
    MET[tag] = {}
    for k in KURM:
        m = R["kur"] == k
        if m.sum() < 5: print(f"  {k}: {m.sum()} olay"); MET[tag][k] = {"n": int(m.sum())}; continue
        o = {"n": int(m.sum()), "alim": int((R["s"][m] > 0).sum())}
        for key in ("pre", "A15", "A30", "A60", "R30", "R60", "D30"):
            v = R[key][m]; d = R["d"][m]
            dm = [np.nanmean(v[d == g]) if np.isfinite(v[d == g]).any() else np.nan for g in range(ND)]
            t_, p_, nd = tt(dm)
            h1 = np.nanmean(dm[:5]); h2 = np.nanmean(dm[5:])
            o[key] = dict(bp=r2(np.nanmean(v) * 1e4, 1), t=r2(t_, 2), p=r2(p_, 4), gun=nd, yari=bool(np.sign(h1) == np.sign(h2)),
                          gunluk=[r2(x * 1e4, 1) for x in dm])
        for key in ("D15", "D30", "D60", "R30", "R60"):
            dist = kaydir(R, EXa, ri, m, key); obs = np.nanmean(R[key][m])
            o.setdefault("kay", {})[key] = r2(float((1 + np.sum(np.abs(dist - dist.mean()) >= abs(obs - dist.mean()))) / (NPERM + 1)), 4)
            o.setdefault("kay_ort_bp", {})[key] = r2(dist.mean() * 1e4, 1)
        sd_ = kaydir_surer(R, m); obs = np.nanmean(R["surer"][m])
        o["surer"] = r2(obs, 3); o["surer_kay"] = r2(sd_.mean(), 3); o["surer_kay_p"] = r2(float((1 + np.sum(sd_ >= obs)) / (NPERM + 1)), 4)
        o["sure_dk"] = r2(np.nanmedian(R["sure_dk"][m]), 1)
        o["netD30_bp"] = r2((np.nanmean(R["D30"][m]) - COST) * 1e4, 1)
        MET[tag][k] = o
        if tag == "X10":
            for key in ("A15", "A30", "A60", "R30", "R60"):
                kk = key if key[0] == "R" else "D" + key[1:]
                TESTS.append((k, key, o[key]["p"] if o[key]["p"] is not None else np.nan, o[key]["yari"], o["kay"][kk]))
        print(f"  {k:4s} {o['n']:4d} {o['pre']['bp']} " + " ".join(f"{o[a]['bp']}({o[a]['t']})" for a in ("A15", "A30", "A60"))
              + f"  {o['surer']:.2f}({o['surer_kay']:.2f}) {o['R30']['bp']}({o['R30']['t']}) {o['R60']['bp']}({o['R60']['t']}) {o['sure_dk']} {o['netD30_bp']}")
    if tag == "X10": R10, EXa10, ri10 = R, EXa, ri
    MET[tag]["_toplam_olay"] = len(ev)
gec = bh([x[2] for x in TESTS])
ETK = []
for (k, key, p, yari, kp), g_ in zip(TESTS, gec):
    kps = kp is not None and kp < 0.05
    lab = "kanit" if (g_ and yari and kps) else ("ipucu" if (g_ or kps) else "yok")
    ETK.append(dict(kurum=k, olcu=key, p=r2(p), bh=bool(g_), yari=yari, kay_p=kp, etiket=lab))
print("  BH/etiket (X10):", [(e["kurum"], e["olcu"], e["etiket"]) for e in ETK if e["etiket"] != "yok"])
J["metaemir"] = MET; J["metaemir_etiket"] = ETK

# =============== 3. KURUM -> KURUM ONCULUK ===============
TG = np.arange(615, 1066, 5)
brut = {}
for s in SD:
    L = s["L"].astype(float); Lg = L[:, TG]; dL = np.abs(np.diff(Lg, axis=1)); Pg = s["P"][TG][1:]
    for k, kd in enumerate(s["kur"]): brut[kd] = brut.get(kd, 0) + np.nansum(dL[k] * Pg)
K12 = sorted(brut, key=lambda k: -brut[k])[:12]
print(f"\n[3] ONCULUK kurumlar: {K12} ({time.time()-T0:.0f} sn)")
PAY = np.full((ND, len(HS), len(TG), 12), np.nan); hix = {h: j for j, h in enumerate(HS)}
for s in SD:
    L = s["L"].astype(float); Hh = s["H"]; P = s["P"]
    a = np.zeros((12, len(TG)))
    for c, k in enumerate(K12):
        if k in s["kur"]: a[c] = L[s["kur"].index(k), TG]
    nanc = ~np.isfinite(L[0, TG]); a[:, nanc] = np.nan
    d15 = np.full_like(a, np.nan); d15[:, 3:] = a[:, 3:] - a[:, :-3]
    h15 = np.full(len(TG), np.nan); h15[3:] = Hh[TG][3:] - Hh[TG][:-3]
    PAY[s["d"], hix[s["hs"]]] = (d15 * P[TG] / np.where(h15 > 0, h15, np.nan)).T


def kismi(lag):
    ti_max = np.searchsorted(TG, 1035 if lag == 1 else 1020)
    RES = np.full((ND, 12, 12), np.nan)
    for d in range(ND):
        acc = [];
        for ti in range(3, ti_max + 1):
            Xa = PAY[d, :, ti, :]; Ya = PAY[d, :, ti + 3 * lag, :]
            ok = np.isfinite(Xa).all(1) & np.isfinite(Ya).all(1)
            if ok.sum() < 20: continue
            Z = np.concatenate([Xa[ok], Ya[ok]], axis=1); Z = rankdata(Z, axis=0)
            C = np.corrcoef(Z, rowvar=False); C = np.nan_to_num(C)
            rxy = C[:12, 12:]; rxx = C[:12, :12]; ryy = np.diag(C[12:, :12])   # r(x_j, y_j)
            # kismi: corr(x_i, y_j | x_j)
            num = rxy - rxx * ryy[None, :]
            den = np.sqrt(np.clip((1 - rxx ** 2) * (1 - ryy[None, :] ** 2), 1e-9, None))
            P_ = num / den; np.fill_diagonal(P_, np.diag(rxy))   # kosegen = kendi surekliligi (kontrolsuz)
            acc.append(P_)
        if acc: RES[d] = np.mean(acc, axis=0)
    return RES


ONC = {}
for lag in (1, 2):
    RES = kismi(lag); M_ = np.nanmean(RES, 0)
    T_ = np.full((12, 12), np.nan); Pp = np.full((12, 12), np.nan); Y_ = np.zeros((12, 12), bool)
    for i in range(12):
        for j in range(12):
            T_[i, j], Pp[i, j], _ = tt(RES[:, i, j])
            Y_[i, j] = np.sign(np.nanmean(RES[:5, i, j])) == np.sign(np.nanmean(RES[5:, i, j]))
    off = ~np.eye(12, dtype=bool); g = np.zeros((12, 12), bool); g[off] = bh(Pp[off])
    oklar = []
    for i in range(12):
        for j in range(12):
            if i == j: continue
            if g[i, j] or (Pp[i, j] < 0.01 and Y_[i, j]):
                oklar.append(dict(i=K12[i], j=K12[j], rho=r2(M_[i, j], 3), t=r2(T_[i, j], 2), p=r2(Pp[i, j], 4), bh=bool(g[i, j]), yari=bool(Y_[i, j]),
                                  etiket="kanit" if (g[i, j] and Y_[i, j]) else "ipucu"))
    oklar.sort(key=lambda o: -abs(o["t"] or 0))
    ONC[f"gecikme{lag}"] = dict(kurumlar=K12, rho=[[r2(x, 3) for x in r] for r in M_], t=[[r2(x, 2) for x in r] for r in T_], oklar=oklar,
                                bh_gecen=int(g.sum()), kosegen=[r2(M_[i, i], 3) for i in range(12)])
    print(f"  gecikme{lag}: BH gecen {g.sum()}/132; kosegen(kendi surek.) {[r2(M_[i,i],2) for i in range(12)]}")
    for o in oklar[:12]: print(f"    {o['i']}->{o['j']} rho {o['rho']} t {o['t']} bh {o['bh']} yari {o['yari']} {o['etiket']}")
J["onculuk"] = ONC

# zincir profili: MLB alim metaemiri (X10) onsetleri
m = (R10["kur"] == "MLB") & (R10["s"] > 0)
tau = np.arange(-60, 61, 5); PRO = {"MLB": [], "MDS": [], "ex": []}; TST = {"a": [], "b": [], "c": []}


def pay_win(s, k, a, b):
    if k not in s["kur"] or a < 0 or b > 1099: return np.nan
    L = s["L"][s["kur"].index(k)].astype(float); dh = s["H"][b] - s["H"][a]
    return (L[b] - L[a]) * s["P"][b] / dh if dh > 0 else np.nan


evz = list(zip(R10["si"][m], R10["t"][m]))
for si, t0 in evz:
    s = SD[si]
    PRO["MLB"].append([pay_win(s, "MLB", t0 + x - 5, t0 + x) for x in tau])
    PRO["MDS"].append([pay_win(s, "MDS", t0 + x - 5, t0 + x) for x in tau])
    PRO["ex"].append([s["ex"][t0 + x] - s["ex"][t0] if 0 <= t0 + x < 1100 else np.nan for x in tau])
    others = [o for o in SD if o["hs"] == s["hs"] and o["d"] != s["d"]]
    def nul(fn): v = [fn(o) for o in others]; v = [x for x in v if np.isfinite(x)]; return np.mean(v) if v else np.nan
    a = pay_win(s, "MDS", t0, t0 + 30) - nul(lambda o: pay_win(o, "MDS", t0, t0 + 30))
    b = pay_win(s, "MLB", t0 + 30, t0 + 60) - nul(lambda o: pay_win(o, "MLB", t0 + 30, t0 + 60))
    ce = lambda o: (o["ex"][t0 + 60] - o["ex"][t0 + 30]) if t0 + 60 <= 1090 else np.nan
    c = ce(s) - nul(ce)
    TST["a"].append((s["d"], a)); TST["b"].append((s["d"], b)); TST["c"].append((s["d"], c))
ZIN = {"n": len(evz), "tau": tau.tolist()}
for k in PRO: ZIN[k] = [r2(x, 4) for x in np.nanmean(np.array(PRO[k], float), 0)]
for k, lst in TST.items():
    d = np.array([x[0] for x in lst]); v = np.array([x[1] for x in lst], float)
    dm = [np.nanmean(v[d == g]) if np.isfinite(v[d == g]).any() else np.nan for g in range(ND)]
    t_, p_, nd = tt(dm); ZIN["test_" + k] = dict(ort=r2(np.nanmean(v), 5), t=r2(t_, 2), p=r2(p_, 4), gun=nd)
print(f"  ZINCIR MLB alim onset n={len(evz)}: (a) MDS pay[t,t+30] anormal {ZIN['test_a']}  (b) MLB pay[t+30,t+60] {ZIN['test_b']}  (c) ex(t+60)-ex(t+30) {ZIN['test_c']}")
print("   tau:", tau[::2].tolist()); print("   MLB:", ZIN["MLB"][::2]); print("   MDS:", ZIN["MDS"][::2]); print("   ex bp:", [r2(x * 1e4, 1) for x in ZIN["ex"][::2]])
J["zincir"] = ZIN

# =============== 4. VIOP BAZ ===============
print(f"\n[4] VIOP ({time.time()-T0:.0f} sn)")
SDK = {(s["hs"], s["gun"]): s for s in SD}
VO = {}
for f in sorted(glob.glob(VIOP)):
    g = Path(f).stem.split("_")[-1]
    if g in GI: VO[g] = json.loads(Path(f).read_text(encoding="utf-8"))


def seri(rows):
    m = np.array([int(r[0][:2]) * 60 + int(r[0][3:5]) for r in rows]); b = np.array([r[1] if r[1] is not None else np.nan for r in rows], float)
    o = np.argsort(m, kind="stable"); m, b = m[o], b[o]
    dm = np.diff(m); db = np.diff(b); mm = m[1:]
    ok = (dm >= 3) & (dm <= 8) & np.isfinite(db) & (mm >= 605) & (mm <= 1065)
    return mm[ok], db[ok], m[:-1][ok]


def kismi1(x, y, z):
    ok = np.isfinite(x) & np.isfinite(y) & np.isfinite(z)
    if ok.sum() < 15: return np.nan
    C = np.corrcoef(np.vstack([rankdata(x[ok]), rankdata(y[ok]), rankdata(z[ok])]))
    rxy, rxz, ryz = C[0, 1], C[0, 2], C[1, 2]
    return (rxy - rxz * ryz) / np.sqrt(max((1 - rxz ** 2) * (1 - ryz ** 2), 1e-9))


VIO = {"gunler": sorted(VO)}; VT = []
lnX = {g: np.log(next(s["X"] for s in SD if s["gun"] == g)) for g in VO}
for h in (5, 10, 15):
    sp, hs_ = [], []
    for g, j in VO.items():
        mm, db, m0 = seri(j["XU030"]); x = lnX[g]
        fut = np.where(mm + 1 + h <= 1090, x[np.clip(mm + 1 + h, 0, 1099)] - x[mm + 1], np.nan); past = x[mm] - x[m0]
        sp.append(kismi1(db, fut, past))
        xs, ys, zs = [], [], []
        for sym, rows in j.items():
            if sym == "XU030" or (sym, g) not in SDK: continue
            s = SDK[(sym, g)]; mm2, db2, m02 = seri(rows); e = s["ex"]
            xs.append(db2); ys.append(np.where(mm2 + 1 + h <= 1090, e[np.clip(mm2 + 1 + h, 0, 1099)] - e[mm2 + 1], np.nan)); zs.append(e[mm2] - e[m02])
        hs_.append(kismi1(np.concatenate(xs), np.concatenate(ys), np.concatenate(zs)) if xs else np.nan)
    for nm, arr in (("spot", sp), ("hisse", hs_)):
        t_, p_, nd = tt(arr); y = bool(np.sign(np.nanmean(arr[:3])) == np.sign(np.nanmean(arr[3:])))
        VIO[f"{nm}_h{h}"] = dict(rho=r2(np.nanmean(arr), 4), t=r2(t_, 2), p=r2(p_, 4), gun=nd, yari=y, gunluk=[r2(a, 3) for a in arr])
        VT.append((f"{nm}_h{h}", p_, y))
# BofA sepet
gb, jl = [], []; prevabs = []; JUMP = []
for g in sorted(VO):
    mm, db, m0 = seri(VO[g]["XU030"])
    ss = [s for s in SD if s["gun"] == g and s["step"] == 1 and "MLB" in s["kur"]]
    Lm = np.stack([s["L"][s["kur"].index("MLB")].astype(float) for s in ss])
    def gen(a, b):
        ok = (b <= 1099) & (a >= 0); out = np.full(len(a), np.nan)
        d = np.sign(Lm[:, b[ok]] - Lm[:, a[ok]]); out[ok] = np.nanmean(d, 0); return out
    after = gen(mm, mm + 5); before = gen(m0, mm)
    gb.append(kismi1(db, after, before))
    if prevabs:
        th = np.quantile(np.abs(np.concatenate(prevabs)), 0.9); j_ = np.abs(db) >= th
        JUMP.append((g, int(j_.sum()), np.nanmean(np.sign(db[j_]) * after[j_]) if j_.any() else np.nan, np.nanmean(np.sign(db[~j_]) * after[~j_])))
    prevabs.append(db)
t_, p_, nd = tt(gb); y = bool(np.sign(np.nanmean(gb[:3])) == np.sign(np.nanmean(gb[3:])))
VIO["bofa_sepet"] = dict(rho=r2(np.nanmean(gb), 4), t=r2(t_, 2), p=r2(p_, 4), gun=nd, yari=y, gunluk=[r2(a, 3) for a in gb],
                         sicrama=[dict(gun=a, n=b, sicrama_gen=r2(c, 3), diger_gen=r2(d, 3)) for a, b, c, d in JUMP])
VT.append(("bofa_sepet", p_, y))
gv = bh([v[1] for v in VT])
for (nm, p, y), g_ in zip(VT, gv):
    VIO[nm]["bh"] = bool(g_); VIO[nm]["etiket"] = "kanit" if (g_ and y) else ("ipucu" if (g_ or (p is not None and p < 0.05)) else "yok")
    print(f"  {nm}: rho {VIO[nm]['rho']} t {VIO[nm]['t']} p {VIO[nm]['p']} yari {VIO[nm]['yari']} -> {VIO[nm]['etiket']}")
print("  sicrama:", VIO["bofa_sepet"]["sicrama"])
J["viop"] = VIO

# =============== 5. CANLI KURAL ADAYLARI ===============
print(f"\n[5] KURALLAR ({time.time()-T0:.0f} sn)")
K1 = []
for d in range(3, ND):
    best, bv = None, 0
    for k in KURM:
        m = (R10["kur"] == k) & (R10["d"] < d)
        dm = [np.nanmean(R10["A30"][m & (R10["d"] == g)]) for g in range(d) if (m & (R10["d"] == g)).any()]
        dm = [x for x in dm if np.isfinite(x)]
        if len(dm) >= 3 and abs(np.mean(dm)) > abs(bv): best, bv = k, np.mean(dm)
    if best is None: K1.append(dict(gun=GUN[d], kurum=None)); continue
    m = (R10["kur"] == best) & (R10["d"] == d) & np.isfinite(R10["D30"])
    r = np.sign(bv) * R10["D30"][m] - COST
    K1.append(dict(gun=GUN[d], kurum=best, yon="takip" if bv > 0 else "ters", n=int(m.sum()), net_bp=r2(np.mean(r) * 1e4, 1) if m.any() else None,
                   isabet=r2(np.mean(r > 0), 2) if m.any() else None))
K2 = []; prevabs = []
for g in sorted(VO):
    mm, db, m0 = seri(VO[g]["XU030"]); x = lnX[g]
    if prevabs:
        th = np.quantile(np.abs(np.concatenate(prevabs)), 0.9); j_ = (np.abs(db) >= th) & (mm + 16 <= 1090)
        r = np.sign(db[j_]) * (x[mm[j_] + 16] - x[mm[j_] + 1]) - COST
        K2.append(dict(gun=g, n=int(j_.sum()), net_bp=r2(np.mean(r) * 1e4, 1) if j_.any() else None, brut_bp=r2((np.mean(r) + COST) * 1e4, 1) if j_.any() else None))
    prevabs.append(db)
# K3 (SAPMA, sonuca bakilarak eklendi): hisse bazi Δb isareti yonunde hisse fazla getirisi m+1 -> m+11; esik onceki gunlerin %90 dilimi
K3 = []; prevabs = []
for g in sorted(VO):
    xs, ys = [], []
    for sym, rows in VO[g].items():
        if sym == "XU030" or (sym, g) not in SDK: continue
        e = SDK[(sym, g)]["ex"]; mm2, db2, _ = seri(rows); ok = mm2 + 11 <= 1090
        xs.append(db2[ok]); ys.append(e[mm2[ok] + 11] - e[mm2[ok] + 1])
    xs = np.concatenate(xs); ys = np.concatenate(ys)
    if prevabs:
        th = np.quantile(np.abs(np.concatenate(prevabs)), 0.9); j_ = (np.abs(xs) >= th) & np.isfinite(ys)
        r = np.sign(xs[j_]) * ys[j_]
        K3.append(dict(gun=g, n=int(j_.sum()), brut_bp=r2(np.mean(r) * 1e4, 1), net_bp=r2((np.mean(r) - COST) * 1e4, 1), isabet=r2(np.mean(r > 0), 2)))
    prevabs.append(xs)
for nm, K in (("K1", K1), ("K2", K2), ("K3", K3)):
    v = [k["net_bp"] for k in K if k.get("net_bp") is not None]
    t_, p_, nd = tt(v)
    print(f"  {nm}: gunluk {[(k['gun'][5:], k.get('kurum',''), k.get('n'), k.get('brut_bp'), k.get('net_bp')) for k in K]}  ort {r2(np.mean(v),1) if v else None} t {r2(t_,2)} gun+ {sum(x>0 for x in v)}/{len(v)}")
J["kural"] = {"K1": K1, "K2": K2, "K3_SAPMA": K3}
J["meta"] = dict(tarih="2026-11-15", gunler=GUN, kurum_metaemir=KURM, not_algo=not_algo, nperm=NPERM, maliyet_bp=10, sure_sn=round(time.time() - T0))
OUT.write_text(json.dumps(J, ensure_ascii=False, default=lambda o: o.item() if hasattr(o, "item") else str(o)), encoding="utf-8")
print(f"\nyazildi {OUT} ({time.time()-T0:.0f} sn)")
