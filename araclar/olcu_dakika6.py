"""Zincir 6 ölçüleri (22.12.2026, PROMPT_2212_DEVAM6): A VİOP baz sapması, B KAP sonrası dakika yolu, C emir saati haritası.
Hücreler koşudan önce _notlar/akd30/dakika_2212/HUCRELER6.md'ye yazıldı; burada değişiklik = yeni deneme. Canlı zincir import etmez.
Kullanım: python olcu_dakika6.py viop | kap | kap_hepsi | emir | emir_ohl"""
import concurrent.futures as cf
import datetime as dt
import json
import sys
import warnings
from pathlib import Path

import numpy as np

import karne_olcu as KO
import olcu_d19_kap as K19
import panel_dakika as PD

warnings.filterwarnings("ignore", category=RuntimeWarning)
NOT = Path("C:/dev/_notlar/akd30/dakika_2212")
PANO = Path("C:/dev/takas-analiz/data/raw/akd30_pano")
KESIF_SON, M0, TEKRAR = "2026-11-30", PD.M0, 2000


def t(x) -> float:
    x = np.asarray(x, float); x = x[np.isfinite(x)]
    return float(x.mean() / x.std(ddof=1) * len(x) ** .5) if len(x) > 2 and x.std() > 0 else float("nan")


def adim(p: np.ndarray) -> np.ndarray:
    a = np.full(p.shape, np.nan)
    for alt, x in sorted(KO.sozlesme()["fiyat_adim_tablosu"]):
        a = np.where(p >= alt - 1e-9, x, a)
    return a


def yukle(hepsi=False):
    d = PD.oku(); b = np.arange(len(d["hs"])) if hepsi else np.where(d["b30"])[0]; P = d["P"][:, b].astype(float)
    return d["gun"], [d["hs"][i] for i in b], P, np.array(d["gun"]) <= KESIF_SON


# ---------------------------------------------------------------- A
def viop_dizi():
    """[gün, hisse, görüntü]: zaman, sapma, spot ve vadeli son adım getirisi, vadeli fiyat."""
    G, hs, P, kes = yukle(); NS = 110; sh = (len(G), len(hs), NS)
    T = np.full((len(G), NS), -1); B = np.full(sh, np.nan)
    for gi, g in enumerate(G):
        y = PANO / f"viop_seri_{g}.json"
        if not y.exists():
            continue
        v = json.loads(y.read_text(encoding="utf-8")); dk = lambda s: int(s[:2]) * 60 + int(s[3:])
        z = sorted({dk(x[0]) for h in hs for x in v.get(h, []) if 600 <= dk(x[0]) <= 1075})[:NS]; yer = {m: i for i, m in enumerate(z)}; T[gi, :len(z)] = z
        for i, h in enumerate(hs):
            for x in v.get(h, []):
                if dk(x[0]) in yer and x[1] is not None:
                    B[gi, i, yer[dk(x[0])]] = x[1]
    gx = np.arange(len(G))[:, None, None]; hx = np.arange(len(hs))[None, :, None]
    S = np.where(T[:, None] >= 0, P[gx, hx, np.clip(T - M0, 0, None)[:, None]], np.nan); F = S * (1 + B / 100)
    D = np.full(sh, np.nan)
    for k in range(6, NS):
        w = B[:, :, max(0, k - 12):k]; D[:, :, k] = np.where(np.isfinite(w).sum(2) >= 6, B[:, :, k] - np.nanmedian(w, 2), np.nan)
    ds, df = np.full(sh, np.nan), np.full(sh, np.nan); ds[:, :, 1:] = np.diff(np.log(S), axis=2); df[:, :, 1:] = np.diff(np.log(F), axis=2)
    D = np.where(np.isfinite(ds) & (np.abs(D) < 3), D, np.nan)
    return G, hs, P, kes, T, D, ds, df, F, S


def spot_getiri(P, T, u):
    a = np.clip(T - M0 + 1, 0, PD.NM - 1); b = np.clip(a + u, 0, 1080 - M0); gx = np.arange(len(T))[:, None, None]; hx = np.arange(P.shape[1])[None, :, None]
    return np.where((T[:, None] >= 0) & (b > a)[:, None], (P[gx, hx, b[:, None]] / P[gx, hx, a[:, None]] - 1) * 1e4, np.nan)


def viop_isaret(D, ds, df, T, es):
    out = []; vad = np.abs(df) > np.abs(ds)
    for y in (1, -1):
        for kay in ("vadeli", "spot"):
            I = (y * D >= es) & (vad if kay == "vadeli" else ~vad); son = np.full(I.shape[:2], -999); J = np.zeros_like(I)
            for k in range(I.shape[2]):
                x = I[:, :, k] & (T[:, None, k] - son >= 30); J[:, :, k] = x; son = np.where(x, T[:, None, k], son)
            out.append((y, kay, J))
    return out, np.abs(D) >= es


def viop_t(I, En, R):
    g = np.isfinite(R) & ~En; n = g.sum(1); o = np.where(n >= 10, np.where(g, R, 0).sum(1) / np.maximum(n, 1), np.nan)
    f = np.where(I, R - o[:, None], np.nan); return np.nanmean(f, (1, 2)), f


def viop_perm(a):
    tohum, n = a; rg = np.random.default_rng(tohum); G, hs, P, kes, T, D, ds, df, F, S = viop_dizi(); es = np.nanquantile(np.abs(D[kes]), .9)
    X, En = viop_isaret(D, ds, df, T, es); X = [x[2][kes] for x in X]; En = En[kes]; R = [spot_getiri(P, T, u)[kes] for u in (5, 15, 60)]; gi = np.arange(kes.sum())[:, None]; out = []
    for _ in range(n):
        p = np.argsort(rg.random((kes.sum(), len(hs))), 1); out.append(np.nanmax([abs(t(viop_t(I[gi, p], En[gi, p], r)[0])) for I in X for r in R]))
    return out


def viop():
    G, hs, P, kes, T, D, ds, df, F, S = viop_dizi(); es = float(np.nanquantile(np.abs(D[kes]), .9)); X, En = viop_isaret(D, ds, df, T, es)
    with cf.ProcessPoolExecutor(5) as ex:
        mx = np.concatenate(list(ex.map(viop_perm, [(s, TEKRAR // 5) for s in range(5)])))
    kapi = float(np.quantile(mx, .95)); sat = []; gx = np.arange(len(G))[:, None, None]; hx = np.arange(len(hs))[None, :, None]
    A = adim(S) / S * 1e4
    for y, kay, I in X:
        for u in (5, 15, 60):
            m, f = viop_t(I, En, spot_getiri(P, T, u)); a = np.nanmean(np.where(np.isfinite(f), A, np.nan), (1, 2)); yn = np.sign(np.nanmean(m[kes]))
            sat.append(dict(ad=f"vadeli {'pahalı' if y > 0 else 'ucuz'} · {kay} oynadı · {u} dk", n=int(np.isfinite(f[kes]).sum()), n2=int(np.isfinite(f[~kes]).sum()), k=float(np.nanmean(m[kes])), tk=t(m[kes]),
                            nk=float(np.nanmean(yn * m[kes] - a[kes])), d=float(np.nanmean(m[~kes])), td=t(m[~kes]), nd=float(np.nanmean(yn * m[~kes] - a[~kes])), adim=float(np.nanmean(a))))
    mk = max(abs(s["tk"]) for s in sat); print(f"VİOP: {sum((T >= 0).any(1))} gün, eşik {es:.3f} puan, kapı |t| {kapi:.2f}, en büyük {mk:.2f}, p {(mx >= mk).mean():.3f}")
    for s in sorted(sat, key=lambda s: -abs(s["tk"])):
        print(f"| {s['ad']} | {s['n']}/{s['n2']} | {s['k']:+.1f} ({s['tk']:+.2f}) net {s['nk']:+.1f} | {s['d']:+.1f} ({s['td']:+.2f}) net {s['nd']:+.1f} | adım {s['adim']:.0f} |")
    print("Aynı an: 5 dk vadeli-spot kor", round(np.corrcoef(*[z[np.isfinite(ds) & np.isfinite(df)] for z in (ds, df)])[0, 1], 3))
    bet = []
    for y, kay, I in X:   # kim kapatıyor: işaret anından k görüntü sonra (≈5, 15 dk), piyasa ortalaması düşülmüş
        for k in (1, 3):
            r = {}
            for ad_, Z in (("spot", S), ("vadeli", F)):
                L = np.log(Z); q = np.full(L.shape, np.nan); q[:, :, :-k] = (L[:, :, k:] - L[:, :, :-k]) * 1e4; q -= np.nanmean(q, 1, keepdims=True); r[ad_] = np.nanmean(np.where(I, q, np.nan), (1, 2))
            bet.append(dict(y=y, kay=kay, dk=5 * k, sapma=float(np.nanmean(np.where(I, D, np.nan)) * 100), spot=float(np.nanmean(r["spot"])), vadeli=float(np.nanmean(r["vadeli"]))))
            print(f"kapanış: {'pahalı' if y > 0 else 'ucuz'} {kay} {5*k} dk · sapma {bet[-1]['sapma']:+.0f} bp · spot {bet[-1]['spot']:+.1f} (t {t(r['spot']):+.1f}) · vadeli {bet[-1]['vadeli']:+.1f} (t {t(r['vadeli']):+.1f})")
    (NOT / "viop6.json").write_text(json.dumps(dict(esik=es, kapi=kapi, p=float((mx >= mk).mean()), hucre=sat, kapanis=bet), ensure_ascii=False, indent=1), encoding="utf-8")


# ---------------------------------------------------------------- B
def kap(hepsi=False):
    G, hs, P, kes = yukle(hepsi); L = np.log(P); X = np.full(L.shape, np.nan); b30 = PD.oku()["b30"] if hepsi else np.ones(len(hs), bool)
    for kat in (b30, ~b30):   # hisse − aynı kattaki diğer hisselerin ortalaması (10:00'a göre değişim: eksik hisse ortalamayı kaydırmaz)
        if kat.any():
            l = L[:, kat] - L[:, kat][:, :, 5:6]; n = np.isfinite(l).sum(1, keepdims=True); X[:, kat] = (l - (np.nansum(l, 1, keepdims=True) - np.nan_to_num(l)) / np.maximum(n - 1, 1)) * 1e4
    A = adim(P) / P * 1e4; ol, son = [], {}
    for x in sorted(K19.kap_yukle()[0], key=lambda x: x["t"]):
        if not K19.TANIM["icerik"](x) or x["kodlar"][0] not in hs or x["t"].date().isoformat() not in G:
            continue
        m = x["t"].hour * 60 + x["t"].minute; h = x["kodlar"][0]
        if not 605 <= m <= 1025 or (h in son and (x["t"] - son[h]) < dt.timedelta(minutes=60)):
            continue
        son[h] = x["t"]; ol.append((G.index(x["t"].date().isoformat()), hs.index(h), m - M0, x["konu"], x["ozet"]))   # anahtar = mumun bitişi → P[m] m:00'da kapandı, yayından önceki son fiyat
    gi, hi, mi = (np.array([o[k] for o in ol]) for k in range(3)); print(len(ol), "olay", len(set(gi)), "gün", len(set(hi)), "hisse")
    r = lambda g, h, a, b: X[g, h, b] - X[g, h, a]
    dig = {}
    for i, (g, h, m) in enumerate(zip(gi, hi, mi)):   # plasebo: aynı hisse, aynı dakika, o dakikanın ±60 dk'sında KAP olmayan günler
        dig[i] = [z for z in range(len(G)) if z != g and not ((gi == z) & (hi == h) & (np.abs(mi - m) <= 60)).any()]
    res = {}
    for ad_, a, b in (("-15..0", -15, 0), ("-5..0", -5, 0), ("0..1", 0, 1), ("0..5", 0, 5), ("0..15", 0, 15), ("0..60", 0, 60), ("1..5", 1, 5), ("5..15", 5, 15), ("15..60", 15, 60)):
        aa = np.maximum(mi + a, 5); v = np.abs(r(gi, hi, aa, mi + b)); pl = np.array([np.nanmean(np.abs(X[dig[i], hi[i], mi[i] + b] - X[dig[i], hi[i], aa[i]])) for i in range(len(ol))])
        f = v - pl; res[ad_] = dict(v=float(np.nanmean(v)), med=float(np.nanmedian(v)), pl=float(np.nanmean(pl)), t=t([np.nanmean(f[gi == g]) for g in set(gi)]))
        v2 = np.nanmean(v ** 2) - np.nanmean([np.nanmean((X[dig[i], hi[i], mi[i] + b] - X[dig[i], hi[i], aa[i]]) ** 2) for i in range(len(ol))]); res[ad_]["var"] = float(v2)
        print(f"| {ad_} | ort |g| {res[ad_]['v']:.1f} · medyan {res[ad_]['med']:.1f} · plasebo {res[ad_]['pl']:.1f} | fazla {res[ad_]['v']-res[ad_]['pl']:+.1f} (t {res[ad_]['t']:+.2f}) | fazla varyans {v2:+.0f} |")
    huc = [(w, y, u) for w in (1, 5) for y in (1, -1) for u in (15, 60)]
    def kos(gg):
        out = []
        for w, y, u in huc:
            ilk = r(gg, hi, mi, mi + w); I = y * ilk >= A[gg, hi, mi]; q = r(gg, hi, mi + w + 1, np.minimum(mi + w + 1 + u, 1080 - M0)); q = np.where(I & np.isfinite(q), q, np.nan); out.append((q, I))
        return out
    gun_t = lambda q, gg, m: t([np.nanmean(q[(gg == g) & m]) for g in set(gg[m]) if np.isfinite(q[(gg == g) & m]).any()])
    kk = kes[gi]; T0 = kos(gi); rg = np.random.default_rng(0); mx = []; ek, ed = np.where(kes)[0], np.where(~kes)[0]
    for _ in range(TEKRAR):
        gg = np.array([rg.choice([z for z in dig[i] if kes[z]]) for i in np.where(kk)[0]]); hh = np.where(kk)[0]; mxi = []
        for w, y, u in huc:
            a, h = mi[hh], hi[hh]; ilk = X[gg, h, a + w] - X[gg, h, a]; I = y * ilk >= A[gg, h, a]; q = X[gg, h, np.minimum(a + w + 1 + u, 1080 - M0)] - X[gg, h, a + w + 1]; q = np.where(I, q, np.nan); ok = np.isfinite(q)
            s = np.bincount(gg[ok], q[ok], len(G)); c = np.bincount(gg[ok], minlength=len(G)); mxi.append(abs(t(s[c > 0] / c[c > 0])) if (c > 0).sum() >= 10 else 0.0)
        mx.append(np.nanmax(mxi))
    kapi = float(np.quantile(mx, .95)); sat = []
    for (w, y, u), (q, I) in zip(huc, T0):
        a = float(np.nanmean(np.where(np.isfinite(q), A[gi, hi, mi], np.nan))); mk_ = np.nanmean(q[kk]); s = np.sign(mk_)
        sat.append(dict(gun=len(set(gi[kk & np.isfinite(q)])), ad=f"ilk {w} dk {'artı' if y > 0 else 'eksi'} → {u} dk", n=int(np.isfinite(q[kk]).sum()), n2=int(np.isfinite(q[~kk]).sum()), k=float(mk_), tk=gun_t(q, gi, kk), nk=float(s * mk_ - a), d=float(np.nanmean(q[~kk])), td=gun_t(q, gi, ~kk), nd=float(s * np.nanmean(q[~kk]) - a)))
    m0 = max([abs(s["tk"]) for s in sat if s["gun"] >= 10] or [0.0]); p = float((np.array(mx) >= m0).mean()); print(f"KAP: kapı |t| {kapi:.2f} en büyük {m0:.2f} p {p:.3f}")
    for s in sorted(sat, key=lambda s: -abs(s["tk"])):
        print(f"| {s['ad']} | {s['n']} ({s['gun']} gün)/{s['n2']} | {s['k']:+.1f} ({s['tk']:+.2f}) net {s['nk']:+.1f} | {s['d']:+.1f} ({s['td']:+.2f}) net {s['nd']:+.1f} |")
    b = np.argsort(-np.abs(r(gi, hi, mi, mi + 60)))[:8]
    for i in b:
        print("büyük:", G[gi[i]], hs[hi[i]], f"{(mi[i]+M0)//60}:{(mi[i]+M0)%60:02d}", [round(float(r(gi[i], hi[i], mi[i], mi[i] + u))) for u in (1, 5, 15, 60)], ol[i][3][:40], "|", (ol[i][4] or "")[:60])
    (NOT / f"kap6{'_hepsi' if hepsi else ''}.json").write_text(json.dumps(dict(yol=res, kapi=kapi, p=p, hucre=sat), ensure_ascii=False, indent=1), encoding="utf-8")


# ---------------------------------------------------------------- C
def emir():
    G, hs, P, kes = yukle(); T = adim(P); BP = 1e4; out = {}; gr = np.arange(600, 1065, 15)
    for W in (5, 15, 30):
        mm = np.arange(600 - M0, 1080 - M0 - W); p0 = P[:, :, mm]; a0 = T[:, :, mm]; pe = P[:, :, mm + W]
        fut = np.lib.stride_tricks.sliding_window_view(P[:, :, 1:], W, axis=2)[:, :, mm]; lo, hi = fut.min(3), fut.max(3); e = a0 * .01
        for sinir, kay in (("iyimser", 0), ("temkinli", 1)):
            Z, D = [], []
            for yon in (1, -1):
                for taban in (0, 1):   # 1: son fiyat satış kademesinde (alış bir altta); 0: son fiyat alış kademesinde. yon=-1 ayna
                    lim = p0 - yon * taban * a0; hemen = lim + yon * a0
                    dol = (lo <= lim - kay * a0 + e) if yon > 0 else (hi >= lim + kay * a0 - e)
                    # dolmazsa W sonunda karşı kademe: son fiyat ± yarım adım (iki hâlin ortalaması)
                    ode = np.where(dol, lim, pe + yon * .5 * a0); z = yon * (hemen - ode) / p0 * BP; Z.append(z); D.append(np.where(np.isfinite(z), dol, np.nan))
            Z, D = np.mean(Z, 0), np.mean(D, 0)
            for g0 in gr:
                s = (mm + M0 >= g0) & (mm + M0 < g0 + 15)
                if s.sum():
                    out[(W, sinir, int(g0))] = (np.nanmean(Z[:, :, s], (1, 2)), float(np.nanmean(D[:, :, s])), float(np.nanmean((a0 / p0 * BP)[:, :, s])))
    sat = []
    sira = lambda x: np.argsort(np.argsort(x)).astype(float)
    for W in (5, 15, 30):
        for s in ("iyimser", "temkinli"):
            k = [g for g in gr if (W, s, int(g)) in out]; a, b = ([np.nanmean(out[(W, s, int(g))][0][m]) for g in k] for m in (kes, ~kes)); tum = np.nanmean([out[(W, s, int(g))][0] for g in k], 0)
            print(f"W={W} {s}: ortalama kazanç {np.nanmean(tum):+.2f} bp (t {t(tum):+.1f}) · saat sırası keşif~doğrulama Spearman {np.corrcoef(sira(a), sira(b))[0, 1]:+.2f}")
    print("| grup | adım bp | 15 dk dolma iyimser/temkinli | kazanç iyimser (t) | kazanç temkinli (t) | 5 dk temkinli | 30 dk temkinli |")
    for g in gr:
        x, y = (out.get((15, s, int(g))) for s in ("iyimser", "temkinli")); f, q = out.get((5, "temkinli", int(g))), out.get((30, "temkinli", int(g)))
        if x:
            print(f"| {g//60}:{g%60:02d} | {x[2]:.1f} | %{100*x[1]:.0f}/%{100*y[1]:.0f} | {np.nanmean(x[0]):+.1f} ({t(x[0]):+.1f}) | {np.nanmean(y[0]):+.1f} ({t(y[0]):+.1f}) | {np.nanmean(f[0]):+.1f} | {np.nanmean(q[0]) if q else float('nan'):+.1f} |")
            sat.append(dict(grup=f"{g//60}:{g%60:02d}", adim=x[2], dol_i=x[1], dol_t=y[1], kaz_i=float(np.nanmean(x[0])), kaz_t=float(np.nanmean(y[0])), t_t=t(y[0])))
    (NOT / "emir6.json").write_text(json.dumps(sat, ensure_ascii=False, indent=1), encoding="utf-8")


def emir_ohl():
    """C3: 1 dk en yüksek/en düşükle gerçek sınırlar (10.12'den beri). Yalnız salt okur."""
    import akd30_kitap as A
    G, hs, P, _ = yukle(); L, H, gun = [], [], []
    for gi, g in enumerate(G):
        o = json.loads((A.ANLIK / g / "fiyat_1dk.json").read_text(encoding="utf-8")).get("ohl")
        if not o:
            continue
        l, h = P[gi].copy(), P[gi].copy()   # işlemsiz dakika: ileri dolu kapanış
        for i, k in enumerate(hs):
            for an, v in o.get(k, {}).items():
                m = int(an[:2]) * 60 + int(an[3:]) - M0
                if 0 <= m < PD.NM and v[1] is not None and v[2] is not None:
                    h[i, m], l[i, m] = v[1], v[2]
        L.append(l); H.append(h); gun.append(gi)
    L, H, P = np.array(L), np.array(H), P[gun]; T = adim(P); gen = np.nanmedian(T / P * 1e4, (0, 2)); q = np.quantile(gen, [1 / 3, 2 / 3]); sat = []
    dlm = [("hepsi", gen > 0), ("ince", gen <= q[0]), ("orta", (gen > q[0]) & (gen <= q[1])), ("kalın", gen > q[1])]; print(len(gun), "gün;", {a: (round(float(gen[m].mean()), 1), " ".join(h for h, z in zip(hs, m) if z)) for a, m in dlm[1:]})
    dil = {"10:00-10:15": (600, 615), "10:15-11:15": (615, 675), "11:15-13:30": (675, 810), "13:30-15:30": (810, 930), "15:30-17:45": (930, 1065), "gün": (600, 1065)}
    for W in (5, 15, 30):
        mm = np.arange(601 - M0, 1080 - M0 - W); p0, a0, pe = P[:, :, mm], T[:, :, mm], P[:, :, mm + W]; e = a0 * .01
        pen = lambda X: np.lib.stride_tricks.sliding_window_view(X[:, :, 1:], W, axis=2)[:, :, mm]
        lo, hi = pen(L).min(3), pen(H).max(3); K = {}
        for kay in (0, 1):
            Z, D = [], []
            for yon in (1, -1):
                for tb in (0, 1):
                    lim = p0 - yon * tb * a0; dol = (lo <= lim - kay * a0 + e) if yon > 0 else (hi >= lim + kay * a0 - e)
                    Z.append(yon * (lim + yon * a0 - np.where(dol, lim, pe + yon * .5 * a0)) / p0 * 1e4); D.append(dol)
            K[kay] = np.mean(Z, 0), np.mean(D, 0)
        for d, (x, y) in dil.items():
            s = (mm + M0 >= x) & (mm + M0 < y); out = []
            for n, m in dlm:
                r = [np.nanmean(K[k][0][:, m][:, :, s], (1, 2)) for k in (0, 1)]; z = [float(K[k][1][:, m][:, :, s].mean()) for k in (0, 1)]
                sat.append(dict(W=W, dilim=d, adim=n, iyimser=float(r[0].mean()), t_i=t(r[0]), temkinli=float(r[1].mean()), t_t=t(r[1]), dol=z)); out.append(f"{n} {r[1].mean():+.1f}..{r[0].mean():+.1f} (t {t(r[1]):+.1f}/{t(r[0]):+.1f}; %{100*z[1]:.0f}-{100*z[0]:.0f})")
            print(f"| {W} dk | {d} | " + " | ".join(out) + " |")
    (NOT / "emir6_ohl.json").write_text(json.dumps(sat, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    {"viop": viop, "kap": kap, "kap_hepsi": lambda: kap(True), "emir": emir, "emir_ohl": emir_ohl}[sys.argv[1]]()
