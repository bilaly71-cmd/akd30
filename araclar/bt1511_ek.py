"""bt1511 ek testler (15.11.2026) — A/B/C/G sonuclarindan turetilen somut kurallar. SAPMA: bu kurallar BIST30 (1 dk) sonucuna
bakilarak yazildi; DOGRULAMA = diger 70 BIST100 hissesi (5 dk, bagimsiz hisseler) + zaman yarilari. On kayit DAKIKA_KAYIT.md altinda.
R1 emilim dibi long, R2 hacim patlamasi sonumu, R3 perakende kovalamasi, R4 canli kural (5 kurum grup), C2 yukselis/dusus simetrisi,
S sabah akisi -> kapanis (gunde 1 islem), X MLB sepet -> XU030.
Kullanim: python bt1511_ek.py   Cikti: veri/bt1511_ek.json
"""
from __future__ import annotations
import json, sys
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parent))
from bt1511_dakika_veri import kur
import bt1511_dakika as D

CIKTI = Path(__file__).resolve().parents[1] / "veri" / "bt1511_ek.json"
TERS = ["MDS", "AYX", "IAZ", "GNI", "SKY", "OMD", "DZY", "GRM", "ZRY"]   # A'da ters cikanlar (BIST30 + 100 birlesik, kesif)
GRUP5 = ["MLB", "YKR", "DZY", "AKM", "IYM"]                            # canli kural grubu (firsat_gunici v2)
COST = 0.0010


def kol(T, k):
    return T["pay"][:, T["kurumlar"].index(k)] if k in T["kurumlar"] else np.zeros(len(T["gun"]))


def kural_olc(T, msk, yon=1, h=(30, 60), ad=""):
    gun = T["gun"]; nd = int(gun.max()) + 1
    r = {"ad": ad, "n": int(msk.sum())}
    for hh in h:
        y = yon * T[f"f{hh}"]
        g = [float(np.nanmean(y[msk & (gun == d)])) * 1e4 for d in range(nd) if (msk & (gun == d)).sum() >= 2]
        gb = [float(np.nanmean(y[msk & (gun == d)]) - yon * np.nanmean(T[f"f{hh}"][gun == d])) * 1e4 for d in range(nd) if (msk & (gun == d)).sum() >= 2]
        r[f"h{hh}"] = {"brut_bp": round(float(np.nanmean(y[msk])) * 1e4, 1) if msk.any() else None,
                       "gun_ort_bp": round(float(np.mean(g)), 1) if g else None, "t_gun": round(D.tstat(g), 2) if len(g) > 2 else None,
                       "gun+": int(np.sum(np.array(g) > 0)), "gun": len(g),
                       "gune_gore_bp": round(float(np.mean(gb)), 1) if gb else None, "t_gune": round(D.tstat(gb), 2) if len(gb) > 2 else None,
                       "net_bp": round(float(np.mean(g)) - COST * 1e4, 1) if g else None,
                       "isabet": round(float(np.mean(y[msk] > 0)), 3) if msk.any() else None,
                       "y1": round(float(np.mean(g[:len(g) // 2])), 1) if len(g) > 1 else None, "y2": round(float(np.mean(g[len(g) // 2:])), 1) if len(g) > 1 else None}
    return r


def kurallar(T):
    p15 = T["past15"]; vr = T["vr"]
    mlb = kol(T, "MLB"); ters = sum(kol(T, k) for k in TERS); grp = sum(kol(T, k) for k in GRUP5)
    q90 = np.quantile(grp, 0.90)
    R = []
    # R1 emilim dibi: son 15 dk XU'ya gore <= -%0,5 dusmus + BofA net alici (>= %2) + ters set net satici
    R.append(kural_olc(T, (p15 <= -0.005) & (mlb >= 0.02) & (ters < 0), 1, ad="R1 emilim dibi long"))
    R.append(kural_olc(T, (p15 <= -0.005) & (mlb >= 0.02), 1, ad="R1b dip + BofA alim (ters sarti yok)"))
    R.append(kural_olc(T, (p15 <= -0.005), 1, ad="R1c yalniz dip (kontrol)"))
    R.append(kural_olc(T, (p15 <= -0.005) & (mlb <= -0.02), 1, ad="R1d dip + BofA satiyor (kontrol)"))
    # R2 hacim patlamasi sonumu
    R.append(kural_olc(T, (vr >= 3) & (p15 >= 0.005), -1, ad="R2 patlama+yukselis -> short"))
    R.append(kural_olc(T, (vr >= 3) & (p15 <= -0.005), 1, ad="R2b patlama+dusus -> long"))
    R.append(kural_olc(T, (vr >= 3) & (p15 >= 0.005) & (ters >= 0.03), -1, ad="R2c patlama+yukselis+perakende alim -> short"))
    # R3 perakende kovalamasi
    R.append(kural_olc(T, (ters >= 0.05) & (p15 > 0), -1, ad="R3 ters set >=%5 alim + yukselis -> short"))
    R.append(kural_olc(T, (ters <= -0.05) & (p15 < 0), 1, ad="R3b ters set >=%5 satim + dusus -> long"))
    # R4 canli kural cekirdegi (VWAP yakinligi haric): grup5 pay15 >= q90
    R.append(kural_olc(T, grp >= q90, 1, ad=f"R4 canli grup5 >= q90 ({q90:.3f}) long"))
    R.append(kural_olc(T, (grp >= q90) & (p15 <= 0), 1, ad="R4b grup5 >= q90 + fiyat kosmamis"))
    R.append(kural_olc(T, (grp >= q90) & (p15 > 0.005), 1, ad="R4c grup5 >= q90 + fiyat kosmus"))
    return R


def C2(T, esik=0.015, dd=0.004):
    """yukselis ve dusus olaylari icin ayni ozelliklerle yuruyen-ileri AUC: simetrikse model oynakligi buluyor, yonu degil."""
    gun = T["gun"]; nd = int(gun.max()) + 1
    mb, up = D.sepet(T)
    F = [T["past15"], T["past60"], T["xpast15"], T["vr"], T["brd"], T["hhi"], mb, up, T["m"] / 60.0, kol(T, "MLB"), sum(kol(T, k) for k in TERS), kol(T, "AKM")]
    Xf = np.nan_to_num(np.column_stack(F))
    out = {}
    for ad, y in (("yukari", (T["f60"] >= esik) & (T["dd60"] > -dd)), ("asagi", (T["f60"] <= -esik))):
        auc = []
        for d in range(3, nd):
            tr = gun < d; te = gun == d
            w, mu, sd = D.ridge(Xf[tr], y[tr].astype(float), 1.0)
            s = ((Xf[te] - mu) / sd) @ w; yt = y[te]
            if yt.sum() < 3: continue
            r = D.rk(s); auc.append(float((r[yt].mean() - (yt.sum() - 1) / 2) / (len(s) - yt.sum())))
        out[ad] = {"auc": round(float(np.mean(auc)), 3), "t": round(D.tstat(np.array(auc) - 0.5), 2)}
    # yon: yukari olaylarini asagi olaylarindan ayirabiliyor mu (yalniz buyuk hareketlerde)
    big = (np.abs(T["f60"]) >= esik)
    yy = T["f60"] > 0
    auc = []
    for d in range(3, nd):
        tr = (gun < d) & big; te = (gun == d) & big
        if te.sum() < 6: continue
        w, mu, sd = D.ridge(Xf[tr], yy[tr].astype(float), 1.0)
        s = ((Xf[te] - mu) / sd) @ w; yt = yy[te]
        if yt.sum() < 2 or (~yt).sum() < 2: continue
        r = D.rk(s); auc.append(float((r[yt].mean() - (yt.sum() - 1) / 2) / (len(s) - yt.sum())))
    out["yon_buyuk_hareket"] = {"auc": round(float(np.mean(auc)), 3) if auc else None, "t": round(D.tstat(np.array(auc) - 0.5), 2) if auc else None, "gun": len(auc)}
    return out


def sabah(V, step):
    """S: 11:00 / 12:00'de gun basindan beri kumulatif BofA payi - ters set payi -> o andan 17:55'e fazla getiri. Gunde kesit."""
    sd = [s for s in V["sd"] if s["step"] == step]
    gunler = V["gunler"]
    out = {}
    for m in (660, 720):
        rows = []
        for s in sd:
            P, X, H, L = s["P"], s["X"], s["H"], s["L"]
            b = 605
            if not (np.isfinite(P[[m + 1, 1075]]).all() and np.isfinite(X[[m + 1, 1075]]).all() and np.isfinite(H[[b, m]]).all()) or H[m] - H[b] <= 0: continue
            def cum(k):
                if k not in s["kur"]: return 0.0
                Lr = np.nan_to_num(L[s["kur"].index(k)].astype(float)); return float((Lr[m] - Lr[b]) * P[m] / (H[m] - H[b]))
            sk = cum("MLB") - sum(cum(k) for k in TERS)
            ret = (np.log(P[1075] / P[m + 1]) - np.log(X[1075] / X[m + 1]))
            past = (np.log(P[m] / P[b]) - np.log(X[m] / X[b]))
            rows.append((gunler.index(s["gun"]), sk, ret, past, cum("MLB")))
        A = np.array(rows)
        if len(A) == 0: continue
        res = {"ust": [], "alt": [], "ic": [], "ic_mlb": [], "ic_kismi": []}
        for d in np.unique(A[:, 0]):
            a = A[A[:, 0] == d]
            if len(a) < 10: continue
            k = max(2, int(0.2 * len(a))); o = np.argsort(a[:, 1])
            res["ust"].append((a[o[-k:], 2].mean() - a[:, 2].mean()) * 1e4); res["alt"].append((a[o[:k], 2].mean() - a[:, 2].mean()) * 1e4)
            res["ic"].append(D.spear(a[:, 1], a[:, 2])); res["ic_mlb"].append(D.spear(a[:, 4], a[:, 2]))
            res["ic_kismi"].append(D.kismi(a[:, 1], a[:, 2], a[:, 3]) if len(a) >= 30 else np.nan)
        out[f"{m//60}:00"] = {k: {"ort": round(float(np.nanmean(v)), 3 if k.startswith("ic") else 1), "t": round(D.tstat(v), 2), "gun+": int(np.nansum(np.array(v) > 0)), "gun": len(v)} for k, v in res.items()}
    return out


def sepet_xu(T, V):
    """X: BofA sepet net yonu (30 hissede pay15 > %2 olan oran - < -%2 olan oran) -> XU030 sonraki 30/60 dk (ham)."""
    gun = T["gun"]; nd = int(gun.max()) + 1
    mb, _ = D.sepet(T)
    xs = {g: s["X"] for s in V["sd"] for g in [s["gun"]]}
    out = {}
    for h in (15, 30, 60):
        c = []
        for d in range(nd):
            X = xs[V["gunler"][d]]; q = gun == d
            mm, idx = np.unique(T["m"][q], return_index=True)
            x = mb[q][idx]; y = np.log(X[np.minimum(mm + 1 + h, 1090)] / X[mm + 1])
            ok = np.isfinite(y) & (mm + 1 + h <= 1090)
            c.append(D.spear(x[ok], y[ok]) if ok.sum() >= 30 else np.nan)
        out[f"h{h}"] = {"ic": round(float(np.nanmean(c)), 3), "t": round(D.tstat(c), 2), "gun+": int(np.nansum(np.array(c) > 0))}
    return out


def main():
    V = kur()
    S = {"ters_set": TERS, "grup5": GRUP5}
    try:
        sys.path.insert(0, "C:/dev/takas-analiz"); from takas_radar import kurum_adi as ka
        S["adlar"] = {k: ka(k) for k in sorted(set(TERS + GRUP5 + ["MLB", "UNS", "MSA", "EFG", "COL", "GDK", "HLY", "TAC", "INM", "TKY", "ACP", "PHC", "VKY", "BIY", "GLB", "YAT", "INF", "TEB", "ELP"]))}
    except Exception as e:
        S["adlar"] = {"hata": str(e)}
    for e, step in (("30", 1), ("100", 5)):
        T = D.tablo(V, e)
        S[f"R_{e}"] = kurallar(T)
        S[f"C2_{e}"] = C2(T)
        S[f"S_{e}"] = sabah(V, step)
        if e == "30": S["X_30"] = sepet_xu(T, V)
        print(f"== {e}")
        for r in S[f"R_{e}"]:
            print(f"  {r['ad']}: n {r['n']} | 30dk gun_ort {r['h30']['gun_ort_bp']} t {r['h30']['t_gun']} ({r['h30']['gun+']}/{r['h30']['gun']}) gune {r['h30']['gune_gore_bp']} isabet {r['h30']['isabet']} | 60dk {r['h60']['gun_ort_bp']} t {r['h60']['t_gun']} ({r['h60']['gun+']}/{r['h60']['gun']}) net {r['h60']['net_bp']} y1/y2 {r['h60']['y1']}/{r['h60']['y2']}")
        print("  C2", S[f"C2_{e}"]); print("  S", json.dumps(S[f"S_{e}"], ensure_ascii=False))
    print("  X", S.get("X_30")); print("adlar", S["adlar"])
    CIKTI.write_text(json.dumps(S, ensure_ascii=False, indent=1, default=float), encoding="utf-8")


if __name__ == "__main__":
    main()
