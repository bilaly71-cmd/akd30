"""oyun3_duyarlilik.py: OYUN-SIM-0711 iki bulgunun parametre sağlamlığı (07.11.2026, LLM'siz). oyun3_sim.py / oyun3_analiz.py DEĞİŞMEZ;
fonksiyonlar parametreli kopya olarak burada (yalnız Z3 short + tetik e hesaplanır, ileriye bakma kuralı aynı).
Bulgu 1: Z3 süpürme SHORT, tetik e (robot herhangi), kapı açık, hedef yapi ve 1R.
  Izgara: robot z eşiği {0,5;1;1,5} (b, c2, d'nin '>=1' eşikleri; c1 <= −0,5 sabit) · BofA penceresi {1,3,5} dk · silah {5,10,20} dk
          · stop tabanı {%0,8;%1;%1,5} (tavan %2) · Z3 yaşı {y1: hepsi 1 gün, taban: fraktal 2 / önceki gün 1, y2: hepsi 2 gün}
          · AKD gecikmesi {1 dk (taban), 2 dk (tüm akış serileri +1 dk geri)}. Tam çarpım = 486 varyant.
Bulgu 2: oyun3_df.pkl'den (tetik a, kapı açık, short, hedef yapi; tüm bölgeler) zB eşiği {−0,5;−1;−1,5} × gunR eşiği {−0,3;−0,5;−1,0}.
Rastgele kontrol: oyun3_analiz.rastgele_ekle ile aynı yöntem ve aynı rastgele dakikalar (rng 711, oyun3_df sırası) → taban birebir çıkmalı.
Çıktı: stdout özet + veri/oyun3_tv/oyun3_duyarlilik.pkl."""
from __future__ import annotations
import sys, time, itertools
from pathlib import Path
import numpy as np, pandas as pd
sys.path.insert(0, str(Path(__file__).resolve().parent))
import oyun3_sim as S
import oyun3_analiz as A
import oyun2_ortak as O

N = S.N; SON = S.SON_GIRIS


def akis_z(D, wb, lag):
    """oyun3_sim.akis_z kopyası; BofA penceresi wb, tüm serilere ek gecikme lag dk."""
    K = D["K14"]; F = np.nan_to_num(D["F"]); var = ~np.isnan(D["F"][0])
    iM, iY, iQ = K.index("MLB"), K.index("YKR"), K.index("FNY")
    out = {}
    for h in sorted(set(D["hs"])):
        rows = sorted([i for i in range(len(D["hs"])) if D["hs"][i] == h], key=lambda i: D["gun"][i])
        seri = {}
        for ad, kur, w, gecik in [("b", [iM], wb, 0), ("c2", [iY], 3, 0), ("c1", [iY], 15, 3), ("d", [iY, iQ], 5, 0)]:
            vals = []
            for i in rows:
                f = F[kur].sum(0)[i]; f[~var[i]] = np.nan
                r = O.roll(f[None], w)[0]
                if gecik + lag: r = O.geri(r[None], gecik + lag)[0]
                vals.append(r)
            Vv = np.array(vals); flat = Vv.reshape(-1); ok = np.isfinite(flat)
            x = np.where(ok, flat, 0.0); c1 = np.cumsum(ok); s1 = np.cumsum(x); s2 = np.cumsum(x * x)
            with np.errstate(all="ignore"):
                mu = s1 / c1; sd = np.sqrt(np.maximum(s2 / c1 - mu * mu, 0))
                z = np.where((c1 >= 120) & (sd > 0) & ok, flat / sd, np.nan)
            seri[ad] = z.reshape(Vv.shape)
        for k, i in enumerate(rows): out[(h, D["gun"][i])] = {ad: -seri[ad][k] for ad in seri}  # short: yön işaretli
    return out


def z3_short(BZ, x, mod):
    """Z3 short bölgeleri; yaş moduna göre bitiş ve 5m dokunuş zamanları yeniden (bolgeler_5m ile aynı formül)."""
    t, c, h = x["t5"], x["c5"], x["h5"]; n = len(t); gunler = BZ["gunler"]; out = []
    for z in BZ["Z"]:
        if z["tur"] != "Z3" or z["yon"] != -1: continue
        pd_ = "önceki gün" in z["bilgi"]
        yas = {"y1": 1, "y2": 2, "taban": 1 if pd_ else 2}[mod]
        s0 = np.searchsorted(t, z["olus"])
        if s0 >= n: continue
        bad = np.flatnonzero(c[s0:] > z["hi"])
        oldu = int(t[s0 + bad[0]] + 5) if len(bad) else 10 ** 12
        gson = z["gi"] + yas
        yasbit = S.gun_epoch(gunler[gson + 1]) if gson + 1 < len(gunler) else 10 ** 12
        bit = min(oldu, yasbit)
        e = np.searchsorted(t, bit) if bit < 10 ** 12 else n
        hh_ = h[s0:e]; dk = (hh_ >= z["lo"]) & np.r_[True, hh_[:-1] < z["lo"]]
        out.append(dict(lo=z["lo"], hi=z["hi"], olus=z["olus"], bitis=bit, dk5=(t[s0:e][dk] + 5).astype(np.int64)))
    return out


def baglam(X, BZs, gunler):
    C = {}
    for h in S.B30:
        x = X[h]; BZ = BZs[h]
        frl = [(BZ["t"][BZ["ix"][f[0]]] + 5, f[2], BZ["t"][BZ["ix"][f[1]]], f[4]) for f in BZ["fr_l"]]
        lz = [(q["olus"], q["bitis"], q["hi"]) for q in BZ["Z"] if q["yon"] == 1 and q["tur"] in ("Z1", "Z2")]
        for g in gunler:
            if g not in x["m1"]: continue
            Mo, Mh, Ml, Mc, Mv = x["m1"][g]; ep = S.gun_epoch(g)
            gi_ = BZ["gunler"].index(g); pg = BZ["gunler"][gi_ - 1]
            ok = np.isfinite(Mc); v = np.where(ok, Mv, 0.0); tp_ = np.where(ok, (Mh + Ml + Mc) / 3, 0.0)
            cv = np.cumsum(v); cpv = np.cumsum(v * tp_)
            with np.errstate(all="ignore"): vw = cpv / cv
            gl = np.fmin.accumulate(np.where(ok, Ml, np.inf))
            C[(h, g)] = dict(M=(Mo, Mh, Ml, Mc), ok=ok, vw=vw, gl=gl, ep=ep, PDL=BZ["GL"][pg], Ss=BZ["HTF"][g][1],
                             frl=[f for f in frl if ep - 3 * 1440 <= f[2] < ep + 1440], lz=lz)
    return C


def epizotlar(C, Z3s, mod):
    E = {}
    for (h, g), c in C.items():
        Mo, Mh, Ml, Mc = c["M"]; ep = c["ep"]; ok = c["ok"]; tt = np.arange(N); L = []
        for zz in Z3s[(h, mod)]:
            if zz["olus"] >= ep + 1440 or zz["bitis"] <= ep + 595: continue
            akt = (ep + tt >= zz["olus"]) & (ep + tt + 1 <= zz["bitis"]) & ok & (tt >= 595) & (tt <= SON)
            dok = akt & (Mh >= zz["lo"]) & np.r_[False, Mc[:-1] < zz["lo"]]
            gecmis = int(np.sum(zz["dk5"] < ep + 595))
            for k_, t in enumerate(np.flatnonzero(dok)):
                if gecmis + k_ + 1 > 3: break
                L.append((t, zz))
        E[(h, g)] = L
    return E


def oyna(C, E, Zs, th, arm, taban):
    rows = []
    for (h, g), L in E.items():
        if not L or (h, g) not in Zs: continue
        c = C[(h, g)]; Mo, Mh, Ml, Mc = c["M"]; ok = c["ok"]; z = Zs[(h, g)]; ep = c["ep"]
        for (t0, zz) in L:
            lo, hi = zz["lo"], zz["hi"]; tsec = None
            for t in range(t0, min(t0 + arm, SON) + 1):
                if not ok[t]: continue
                if Mc[t] > hi or Mc[t] < lo * 0.997: break
                if z["b"][t] >= th or ((z["c1"][t] <= -0.5) and (z["c2"][t] >= th)) or z["d"][t] >= th: tsec = t; break
            if tsec is None: continue
            e = tsec + 1
            if not np.isfinite(Mo[e]): continue
            giris = Mo[e]; stp = hi * 1.001; sp = (stp - giris) / giris * 100
            if sp <= 0: continue
            sp = max(sp, taban)
            if sp > 2.0: continue
            tm = ep + tsec + 1
            cand = [c["PDL"], c["gl"][tsec] if np.isfinite(c["gl"][tsec]) else np.nan, c["vw"][tsec]]
            mn = np.nanmin(np.r_[Ml[595:tsec + 1], np.inf])
            cand += [f[1] for f in c["frl"] if f[0] <= tm and f[3] > tm and f[1] < giris and mn > f[1]]
            cand += [q[2] for q in c["lz"] if q[0] <= tm < q[1]]
            cand = sorted((cc for cc in cand if np.isfinite(cc) and cc <= giris * 0.994), reverse=True)
            hy = (1 - cand[0] * 1.0005 / giris) * 100 if cand and cand[0] >= giris * 0.96 else None
            Ss = c["Ss"]; kapi = bool(len(Ss) and np.any((Ss < giris) & (Ss > giris * 0.994)))
            for hd, hp in (("yapi", hy if hy is not None else sp), ("1R", sp)):
                s, px, kdk, _, _ = S.cikis(Mo, Mh, Ml, Mc, e, -1, giris, sp, hp)
                gt = -(px / giris - 1) * 100
                rows.append(dict(gun=g, hs=h, e=e, cikis_dk=kdk, hedef=hd, stop_p=sp, hedef_p=hp, sonuc=s, getiri=gt, R=gt / sp, kapi=kapi))
    return rows


def tek(df):
    df = df.sort_values(["hedef", "hs", "gun", "e"]); keep = np.zeros(len(df), bool); son = {}
    for q, (k, e, c) in enumerate(zip(zip(df.hedef, df.hs, df.gun), df.e, df.cikis_dk)):
        if e > son.get(k, -1): keep[q] = True; son[k] = c
    return df[keep]


def main():
    t0 = time.time()
    X = S.hazirla(); D = O.kur(); gunler = D["gunler"]
    # rastgele dakikalar: oyun3_analiz.rastgele_ekle ile birebir (rng 711, oyun3_df satır sırası)
    df0, rnd0 = A.yukle(); rng = np.random.default_rng(711); ELER = {}
    for h, g in zip(df0.hs, df0.gun):
        if (h, g) not in ELER: ELER[(h, g)] = rng.integers(601, SON + 2, S.NRND)
    RC = {}

    def rnd_of(d):
        out = np.full((len(d), S.NRND), np.nan)
        for q, (h, g, sp, hp) in enumerate(zip(d.hs, d.gun, d.stop_p, d.hedef_p)):
            k = (h, g, -1, round(sp, 2), round(hp, 2))
            if k not in RC:
                Mo, Mh, Ml, Mc, _ = X[h]["m1"][g]; RC[k] = S.rastgele_R(Mo, Mh, Ml, Mc, -1, k[3], k[4], ELER[(h, g)])
            out[q] = RC[k]
        return out

    BZs = {h: S.bolgeler_5m(X[h]) for h in S.B30}
    C = baglam(X, BZs, gunler)
    Z3s = {(h, m): z3_short(BZs[h], X[h], m) for h in S.B30 for m in ("y1", "taban", "y2")}
    EP = {m: epizotlar(C, Z3s, m) for m in ("y1", "taban", "y2")}
    print(f"hazırlık {time.time()-t0:.0f}sn", flush=True)
    sat = []
    for wb, lag in itertools.product((1, 3, 5), (0, 1)):
        Zs = akis_z(D, wb, lag)
        for mod, th, arm, tb in itertools.product(("y1", "taban", "y2"), (0.5, 1.0, 1.5), (5, 10, 20), (0.8, 1.0, 1.5)):
            r = pd.DataFrame(oyna(C, EP[mod], Zs, th, arm, tb))
            if len(r) == 0: continue
            r = tek(r); r = r[~r.kapi].reset_index(drop=True); rr = rnd_of(r)
            for hd in ("yapi", "1R"):
                d = r[r.hedef == hd]; o = A.ozet(d, rr)
                gr = d.groupby("gun").R.mean()
                sat.append(dict(th=th, wb=wb, arm=arm, taban=tb, yas=mod, gecik=lag + 1, hedef=hd, n=o["n"], isabet=o.get("isabet"),
                                ortR=o.get("ortR"), z=o.get("z"), gun_pos=o.get("gun_pos"), gun_say=d.gun.nunique(),
                                g0611=round(gr.get("2026-11-06", np.nan), 2)))
        print(f"wb{wb} gecik{lag+1} bitti {time.time()-t0:.0f}sn", flush=True)
    T = pd.DataFrame(sat); T.to_pickle(S.TV / "oyun3_duyarlilik.pkl")
    pd.set_option("display.width", 220)
    taban = (T.th == 1.0) & (T.wb == 3) & (T.arm == 10) & (T.taban == 1.0) & (T.yas == "taban") & (T.gecik == 1)
    print("=== BULGU 1 TABAN (beklenen yapi n45 ortR .227 z3.25 · 1R n42 .285 z3.61) ===")
    print(T[taban].to_string(index=False))
    print("=== TEK TEK DEĞİŞİM (diğerleri taban) ===")
    tb = dict(th=1.0, wb=3, arm=10, taban=1.0, yas="taban", gecik=1)
    for p, vals in [("th", (0.5, 1.5)), ("wb", (1, 5)), ("arm", (5, 20)), ("taban", (0.8, 1.5)), ("yas", ("y1", "y2")), ("gecik", (2,))]:
        for v in vals:
            m = np.ones(len(T), bool)
            for k2, v2 in tb.items(): m &= (T[k2] == (v if k2 == p else v2)).values
            for _, rw in T[m].iterrows():
                print(f"{p}={v} {rw.hedef:4s} n{rw.n} %{rw.isabet} R{rw.ortR:+.3f} z{rw.z:.2f} gün+{rw.gun_pos}/{rw.gun_say} 06.11 {rw.g0611}")
    print("=== TAM ÇARPIM (486 varyant/hedef) ===")
    for hd in ("yapi", "1R"):
        d = T[T.hedef == hd]
        print(hd, "varyant", len(d), "| z>2 & ortR>0:", int(((d.z > 2) & (d.ortR > 0)).sum()), "| ortR>0:", int((d.ortR > 0).sum()),
              "| z>3,55:", int((d.z > 3.55).sum()), "| z yüzdelik 10/50/90:", np.nanpercentile(d.z, [10, 50, 90]).round(2),
              "| ortR 10/50/90:", np.nanpercentile(d.ortR, [10, 50, 90]).round(3), "| n 10/50/90:", np.percentile(d.n, [10, 50, 90]).astype(int),
              "| gün+>=4/5:", int((d.gun_pos >= 4).sum()))
        for p in ("th", "wb", "arm", "taban", "yas", "gecik"):
            g = d.groupby(p).agg(z_med=("z", "median"), R_med=("ortR", "median"), n_med=("n", "median"),
                                 ok=("z", lambda s: int(((s > 2) & (d.loc[s.index, "ortR"] > 0)).sum())), say=("z", "size"))
            print("  ", p, " | ".join(f"{i}: z{r.z_med:.2f} R{r.R_med:+.3f} n{r.n_med:.0f} ok{r.ok}/{r.say}" for i, r in g.iterrows()))
        print("  en kötü 5:", d.sort_values("z").head(5)[["th", "wb", "arm", "taban", "yas", "gecik", "n", "ortR", "z"]].values.tolist())
    # ---- Bulgu 2 ----
    print("=== BULGU 2 (tetik a, kapı açık, short, yapi; zB × gunR) ===")
    k = df0[(~df0.kapi) & (df0.tetik == "a") & (df0.yon == -1) & (df0.hedef == "yapi")]
    s2 = []
    for zb, gr in itertools.product((-0.5, -1.0, -1.5), (-0.3, -0.5, -1.0)):
        d = k[(k.zB <= zb) & (k.gunR <= gr)]; o = A.ozet(d, rnd0)
        s2.append(dict(zB=zb, gunR=gr, **{a: o.get(a) for a in ["n", "isabet", "ortR", "z", "gun_pos"]}, gun_say=d.gun.nunique()))
    T2 = pd.DataFrame(s2); print(T2.to_string(index=False))
    print("B2 z>2 & ortR>0:", int(((T2.z > 2) & (T2.ortR > 0)).sum()), "/ 9")
    hep = A.ozet(k, rnd0); print("B2 referans (filtresiz short yapi):", {a: hep.get(a) for a in ["n", "isabet", "ortR", "z"]})
    T2.to_pickle(S.TV / "oyun3_duyarlilik_b2.pkl")
    print(f"toplam {time.time()-t0:.0f}sn")


if __name__ == "__main__":
    main()
