"""strateji1811_kartc.py: Kart C = BofA akşam listesi (yön) × Kart B gün içi giriş (zamanlama) (18.11.2026, LLM'siz).
Ön kayıt: C:/dev/_notlar/akd30/strateji_1811/C_KART_C_KAYIT.md (koşudan önce yazıldı).
oyun3_sim / oyun3_analiz / oyun4_oos / bt1511_* DEĞİŞMEZ: import edilir; mevcut sim çıktıları (oyun3_df, oyun4_oos_df) yalnız OKUNUR.
veri/_onbellek ve veri/bt1511_*.json'a yazılmaz. Çıktı: veri/strateji1811_kartc.json + C_KART_C.md.
Günler 02–16.11 (17.11 ve 18.11 yok); 16.11'de karar dakikası 12:40–14:43 dışarıda."""
from __future__ import annotations
import sys, json, pickle
from pathlib import Path
import numpy as np, pandas as pd
sys.path.insert(0, str(Path(__file__).resolve().parent))
import oyun3_sim as S
import oyun3_analiz as A
import bt1511_sinyal as PSM

VERI = Path("C:/dev/akd30/veri")
CACHE = VERI / "_onbellek" / "bt1511"
AKD = Path("C:/dev/takas-analiz/data/store/akd.csv")
NOT = Path("C:/dev/_notlar/akd30/strateji_1811")
GUN = ["2026-11-02", "2026-11-03", "2026-11-04", "2026-11-05", "2026-11-06", "2026-11-09", "2026-11-10", "2026-11-11",
       "2026-11-12", "2026-11-13", "2026-11-16"]
ONCEKI = dict(zip(GUN, ["2026-10-30"] + GUN[:-1]))
BOZUK, B0, B1 = "2026-11-16", 760, 883  # 12:40–14:43 karar yok
VAR = ["i", "ii", "iii"]
VAD = {"i": "(i) sim stop/hedef", "ii": "(ii) +PS kârla kapat", "iii": "(iii) stop, hedefsiz 17:59"}


# ---------------- akşam listesi ----------------
def pay_csv():
    a = pd.read_csv(AKD)
    a = a[(a.tarih >= "2026-10-30") & (a.tarih <= "2026-11-13")]
    tam = {g for g, n in a.groupby("tarih").size().items() if n >= 3000}
    fiy = a.maliyet.where(a.maliyet > 0); yed = a.islem_tl / a.islem_lot.replace(0, np.nan)
    a["net_tl"] = a.net_lot * fiy.fillna(yed).fillna(0)
    a["pay"] = a.net_tl / (a.groupby(["tarih", "hisse"]).islem_tl.transform("sum") / 2)
    out = {}
    for (g, h), x in a[a.tarih.isin(tam)].groupby(["tarih", "hisse"]):
        p = dict(zip(x.kurum, x.pay)); out[(g, h)] = (p.get("MLB", 0.0), sum(p.get(k, 0.0) for k in ("IYM", "GRM", "AYX")))
    return out, sorted(tam)


def pay_cache(g):
    out = {}
    for s in pickle.loads((CACHE / f"{g}.pkl").read_bytes()):
        if s["step"] != 1: continue
        H, P = s["H"], s["P"]; f = np.flatnonzero(np.isfinite(H))
        if not len(f): continue
        son = f[-1]; dH = np.diff(np.r_[0.0, np.nan_to_num(H)]); ok = np.isfinite(P) & (dH > 0)
        vw = (dH[ok] * P[ok]).sum() / dH[ok].sum() if ok.any() else np.nan
        def p(k):
            if k not in s["kur"]: return 0.0
            L = s["L"][s["kur"].index(k)]; return float(np.nan_to_num(L[son]) * vw / H[son])
        out[s["hs"]] = (p("MLB"), p("IYM") + p("GRM") + p("AYX"), int(son))
    return out


def listeler(B30):
    csv, tam = pay_csv()
    L, kaynak, kars = {}, {}, {}
    for g in GUN:
        pg = ONCEKI[g]
        if pg in tam:
            L[g] = sorted(h for h in B30 if (pg, h) in csv and csv[(pg, h)][0] >= 0.02 and not csv[(pg, h)][1] >= 0.02); kaynak[g] = f"akd.csv {pg}"
            if (CACHE / f"{pg}.pkl").exists():  # çapraz kontrol
                c = pay_cache(pg); lc = sorted(h for h in B30 if h in c and c[h][0] >= 0.02 and not c[h][1] >= 0.02)
                kars[pg] = dict(csv=len(L[g]), cache=len(lc), fark=sorted(set(L[g]) ^ set(lc)))
        else:
            c = pay_cache(pg)
            L[g] = sorted(h for h in B30 if h in c and c[h][0] >= 0.02 and not c[h][1] >= 0.02)
            kaynak[g] = f"önbellek {pg} (son dk {max(v[2] for v in c.values())})"
    return L, kaynak, kars


# ---------------- PS olayları ----------------
def ps_olay():
    out = {}
    for g in GUN:
        rows = [s for s in pickle.loads((CACHE / f"{g}.pkl").read_bytes()) if s["step"] == 1]
        for r in PSM.gun_sinyal(rows):
            if r["kural"] != "PS": continue
            m = int(r["saat"][:2]) * 60 + int(r["saat"][3:])
            if g == BOZUK and B0 <= m <= B1: continue
            out.setdefault((r["hs"], g), []).append(m)
    return {k: sorted(v) for k, v in out.items()}


# ---------------- çıkış ----------------
def cik(m1, e, giris, sp, hp, ps):
    Mo, Mh, Ml, Mc, _ = m1
    s, px, k, _, _ = S.cikis(Mo, Mh, Ml, Mc, e, 1, giris, sp, hp)
    r1 = (px / giris - 1) * 100
    px2 = px
    for m in ps:
        if m < e: continue
        if m >= k or m + 1 > S.SEANS_SON: break
        if np.isfinite(Mc[m]) and Mc[m] > giris and np.isfinite(Mo[m + 1]): px2 = Mo[m + 1]; break
    _, px3, _, _, _ = S.cikis(Mo, Mh, Ml, Mc, e, 1, giris, sp, 1e6)
    return r1, (px2 / giris - 1) * 100, (px3 / giris - 1) * 100


def kartb(d):
    return (~d.kapi) & (d.tetik == "a") & (d.hedef == "yapi") & (d.yon == 1) & (d.gunR <= -0.5)


def hazirla_parca(dfp, rndp, X, PS, kal):
    """dfp: tüm sim çıktısı (rastgele dakika sırası için), rndp: mevcut rnd. -> Kart B satırları + 3 varyant R + rastgele (n,100,3)."""
    rng = np.random.default_rng(711); eler = {}
    for h, g in zip(dfp.hs, dfp.gun):
        if (h, g) not in eler: eler[(h, g)] = rng.integers(601, S.SON_GIRIS + 2, S.NRND)
    m = kartb(dfp) & dfp.gun.isin(GUN) & ~((dfp.gun == BOZUK) & dfp.t.between(B0, B1))
    d = dfp[m].copy(); idx = d.index.values
    R = np.zeros((len(d), 3)); G = np.zeros((len(d), 3)); RN = np.full((len(d), S.NRND, 3), np.nan); cache = {}
    for q, (h, g, e, gi, sp, hp) in enumerate(zip(d.hs, d.gun, d.e, d.giris, d.stop_p, d.hedef_p)):
        m1 = X[h]["m1"][g]; ps = PS.get((h, g), [])
        G[q] = cik(m1, e, gi, sp, hp, ps); R[q] = G[q] / sp
        k = (h, g, round(sp, 2), round(hp, 2))
        if k not in cache:
            rr = np.full((S.NRND, 3), np.nan)
            for j, er in enumerate(eler[(h, g)]):
                if g == BOZUK and B0 <= er - 1 <= B1: continue
                g0 = m1[0][er]
                if not np.isfinite(g0): continue
                rr[j] = np.array(cik(m1, er, g0, k[2], k[3], ps)) / k[2]
            cache[k] = rr
        RN[q] = cache[k]
    kal["sim_R_eslesme"] = kal.get("sim_R_eslesme", 0) + int(np.isclose(R[:, 0], d.R.values, atol=1e-3).sum())  # stop_p df'te 3 haneye yuvarlı: |ΔR| <= 0,0008 ölçüldü
    kal["satir"] = kal.get("satir", 0) + len(d)
    ref = rndp[idx]; okk = ~(d.gun == BOZUK).values
    kal["rnd_i_eslesme"] = kal.get("rnd_i_eslesme", 0) + int(np.isclose(RN[okk, :, 0], ref[okk], equal_nan=True).all(1).sum())
    kal["rnd_i_satir"] = kal.get("rnd_i_satir", 0) + int(okk.sum())
    for j, v in enumerate(VAR): d[f"R_{v}"] = R[:, j]; d[f"g_{v}"] = G[:, j]
    return d, RN


def olc(d, RN, v, gunler=GUN):
    j = VAR.index(v)
    if len(d) == 0: return dict(n=0, gun_n={g[8:10]: 0 for g in gunler})
    R = d[f"R_{v}"].values; rn = RN[d["_q"].values, :, j]
    with np.errstate(all="ignore"): sims = np.nanmean(rn, 0)
    z = float((R.mean() - np.nanmean(sims)) / max(np.nanstd(sims), 1e-9))
    gm = d.groupby("gun")[f"R_{v}"].mean(); G = len(gm)
    t = float(gm.mean() / (gm.std(ddof=1) / np.sqrt(G))) if G >= 2 and gm.std(ddof=1) > 0 else float("nan")
    gp = int((d.groupby("gun")[f"g_{v}"].sum() > 0).sum())
    gecti = bool(R.mean() > 0 and z >= 2 and gp >= G / 2)
    return dict(n=len(d), isabet=round(float((d[f"g_{v}"] > 0).mean() * 100)), ortR=round(float(R.mean()), 3), z=round(z, 2),
                t_gun=round(t, 2), gun_pos=gp, gun_say=G, gecti=gecti, uc_olcut=int(R.mean() > 0) + int(z >= 2) + int(gp >= G / 2),
                gun_n={g[8:10]: int((d.gun == g).sum()) for g in gunler})


def main():
    X3 = pickle.loads((VERI / "oyun3_tv" / "oyun3_hazir.pkl").read_bytes())
    X4 = pickle.loads((VERI / "oyun4_tv" / "oyun4_hazir.pkl").read_bytes())
    B30 = sorted(set(X3) - {"XU030"})
    LS, kaynak, kars = listeler(B30)
    PS = ps_olay()
    kal = {}
    d3, r3 = hazirla_parca(pd.read_pickle(VERI / "oyun3_tv" / "oyun3_df.pkl"), np.load(VERI / "oyun3_tv" / "oyun3_rnd.npy"), X3, PS, kal)
    d4, r4 = hazirla_parca(pd.read_pickle(VERI / "oyun4_tv" / "oyun4_oos_df.pkl"), np.load(VERI / "oyun4_tv" / "oyun4_oos_rnd.npy"), X4, PS, kal)
    d = pd.concat([d3, d4], ignore_index=True); RN = np.concatenate([r3, r4]); d["_q"] = np.arange(len(d))
    d["liste"] = [h in LS[g] for h, g in zip(d.hs, d.gun)]
    # XU030 gün işareti
    xs = {}
    for g in GUN:
        X = X3 if g in X3["XU030"]["m1"] else X4
        xo, _, _, xc, _ = X["XU030"]["m1"][g]; ac = xo[595] if np.isfinite(xo[595]) else xo[600]
        xs[g] = round(float((xc[np.isfinite(xc)][-1] / ac - 1) * 100), 2)
    up = [g for g in GUN if xs[g] > 0]; dn = [g for g in GUN if xs[g] <= 0]
    C, Bd = d[d.liste], d[~d.liste]
    sat = [("Kart C (liste ∩ Kart B)", C), ("Kart C · Z6", C[C.bolge == "Z6"]), ("Kontrol: liste DIŞI Kart B", Bd),
           ("Kontrol: filtresiz Kart B", d), ("Kontrol: filtresiz Z6", d[d.bolge == "Z6"]),
           ("Betimsel: Kart C 02–06.11 (IS)", C[C.gun <= "2026-11-06"]), ("Betimsel: Kart C 09–16.11 (OOS)", C[C.gun >= "2026-11-09"]),
           (f"Betimsel: Kart C XU030 artı gün ({len(up)})", C[C.gun.isin(up)]), (f"Betimsel: Kart C XU030 eksi gün ({len(dn)})", C[C.gun.isin(dn)]),
           (f"Betimsel: filtresiz Kart B XU030 artı gün", d[d.gun.isin(up)]), (f"Betimsel: filtresiz Kart B XU030 eksi gün", d[d.gun.isin(dn)])]
    tab = {ad: {v: olc(x, RN, v) for v in VAR} for ad, x in sat}
    hc = tab["Kart C (liste ∩ Kart B)"]
    if hc["i"].get("gecti"): hk = "🟢 geçti"
    elif hc["ii"].get("gecti") or hc["iii"].get("gecti") or hc["i"].get("uc_olcut", 0) == 2: hk = "🟡 ipucu"
    else: hk = "🔴 çöktü"
    out = dict(hukum=hk, kalibrasyon=kal, liste=LS, liste_kaynak=kaynak, liste_kaynak_karsilastirma=kars, xu030_ac_kap=xs,
               ps_olay_sayisi=sum(len(v) for v in PS.values()), liste_hisse_kartb=sorted(set(C.hs)), tablo=tab,
               islemler=C[["gun", "hs", "saat", "bolge", "giris", "stop_p", "hedef_p", "R_i", "R_ii", "R_iii"]].round(3).to_dict("records"))
    (VERI / "strateji1811_kartc.json").write_text(json.dumps(out, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    # md tablo
    L = ["| Satır | çıkış | n | isabet | ort R | z (rastgele) | gün-kümeli t | artı gün | gün başı n (02 03 04 05 06 09 10 11 12 13 16) |",
         "|---|---|---|---|---|---|---|---|---|"]
    for ad, _ in sat:
        for v in VAR:
            o = tab[ad][v]; gn = " ".join(str(x) for x in o["gun_n"].values())
            if o["n"] == 0: L.append(f"| {ad} | {v} | 0 | | | | | | {gn} |"); continue
            L.append(f"| {ad} | {v} | {o['n']} | %{o['isabet']} | {o['ortR']:+.3f} | {o['z']:+.2f} | {o['t_gun']:+.2f} | {o['gun_pos']}/{o['gun_say']} | {gn} |")
    print("\n".join(L)); print("HÜKÜM", hk); print("kal", kal); print("liste", {g[8:10]: len(v) for g, v in LS.items()}, kaynak); print("kars", kars)
    print("xu", xs, "PS", out["ps_olay_sayisi"])


if __name__ == "__main__":
    main()
