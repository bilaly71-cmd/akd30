"""oyun3_analiz.py: OYUN-SIM-0711 sonuç tabloları, rastgele kontrol z, gün-dışı / hisse-dışı doğrulama, ortak yön (LLM'siz).
Girdi: veri/oyun3_tv/oyun3_ham.pkl (oyun3_sim.py). Çıktı: özet stdout + veri/oyun3_tv/oyun3_tablo.pkl + NOT/sim_islemler.csv."""
from __future__ import annotations
import sys, pickle, time
from pathlib import Path
import numpy as np, pandas as pd
sys.path.insert(0, str(Path(__file__).resolve().parent))
import oyun3_sim as S

pd.set_option("display.width", 220); pd.set_option("display.max_rows", 300)
TV = S.TV


def rastgele_ekle(df, X):
    """her işlem için aynı hisse-gün, yön, stop%, hedef% ile 100 rastgele girişin R'si (rnd: (n,100))."""
    rng = np.random.default_rng(711)
    eler = {}
    cache = {}
    out = np.full((len(df), S.NRND), np.nan)
    for q, (h, g, y, sp, hp) in enumerate(zip(df.hs, df.gun, df.yon, df.stop_p, df.hedef_p)):
        if (h, g) not in eler: eler[(h, g)] = rng.integers(601, S.SON_GIRIS + 2, S.NRND)
        k = (h, g, y, round(sp, 2), round(hp, 2))
        if k not in cache:
            Mo, Mh, Ml, Mc, _ = X[h]["m1"][g]
            cache[k] = S.rastgele_R(Mo, Mh, Ml, Mc, y, k[3], k[4], eler[(h, g)])
        out[q] = cache[k]
    return out


def zskor(R, rnd):
    if len(R) == 0: return np.nan
    with np.errstate(all="ignore"): sims = np.nanmean(rnd, 0)
    return float((np.mean(R) - sims.mean()) / max(sims.std(), 1e-9))


def kotu_seri(d):
    s = d.sort_values(["gun", "e"]).R.values; m = c = 0
    for r in s:
        c = c + 1 if r < 0 else 0; m = max(m, c)
    return m


def ozet(d, rnd):
    if len(d) == 0: return dict(n=0)
    return dict(n=len(d), isabet=round((d.getiri > 0).mean() * 100), hedef=round((d.sonuc == "hedef").mean() * 100),
                stop=round((d.sonuc == "stop").mean() * 100), ortR=round(d.R.mean(), 3), ortG=round(d.getiri.mean(), 3),
                top=round(d.getiri.sum(), 1), z=round(zskor(d.R.values, rnd[d.index.values]), 2), seri=kotu_seri(d),
                gun_pos=int((d.groupby("gun").getiri.sum() > 0).sum()), stop_ort=round(d.stop_p.mean(), 2), hedef_ort=round(d.hedef_p.mean(), 2))


if __name__ == "__main__" and len(sys.argv) == 1:
    t0 = time.time()
    X = S.hazirla()
    ham = pd.read_pickle(TV / "oyun3_ham.pkl")
    df = S.tek_pozisyon(ham).reset_index(drop=True)
    print("tek pozisyon sonrası", len(df), "ham", len(ham))
    rnd = rastgele_ekle(df, X)
    np.save(TV / "oyun3_rnd.npy", rnd); df.to_pickle(TV / "oyun3_df.pkl")
    print("rastgele", f"{time.time()-t0:.0f}sn")


# ---------------- 2. aşama: doğrulama + ortak yön ----------------
def yukle():
    df = pd.read_pickle(TV / "oyun3_df.pkl"); rnd = np.load(TV / "oyun3_rnd.npy")
    df["exR"] = df.R - np.nanmean(rnd, 1)
    return df, rnd


HUCRE = ["bolge", "tetik", "hedef", "yon"]


def sec_ve_oyna(egit, test, rnd, nmin=15, top=5):
    g = egit.groupby(HUCRE).agg(n=("R", "size"), ortR=("R", "mean"), exR=("exR", "mean")).reset_index()
    g = g[g.n >= nmin]
    out = {}
    for olcut in ["ortR", "exR"]:
        sec = g.sort_values(olcut, ascending=False).head(top)
        key = set(map(tuple, sec[HUCRE].values))
        m = test[[tuple(r) in key for r in test[HUCRE].values]]
        m1 = test[[tuple(r) == tuple(sec[HUCRE].values[0]) for r in test[HUCRE].values]]
        out[olcut] = dict(en_iyi=tuple(sec[HUCRE].values[0]), egitimR=round(sec[olcut].values[0], 3), test1=ozet(m1, rnd), test5=ozet(m, rnd))
    return out


def dogrulama(df, rnd):
    k = df[~df.kapi]
    print("=== GÜN-DIŞI (4 günde seç, 5. günde oyna) ===")
    birik = {"ortR": [[], []], "exR": [[], []]}
    for g in sorted(k.gun.unique()):
        r = sec_ve_oyna(k[k.gun != g], k[k.gun == g], rnd)
        for ol, v in r.items():
            print(g, ol, "seçilen", v["en_iyi"], "eğitim", v["egitimR"], "| test1", {a: v["test1"].get(a) for a in ["n", "isabet", "ortR", "top", "z"]},
                  "| test5", {a: v["test5"].get(a) for a in ["n", "isabet", "ortR", "top", "z"]})
            m1 = k[(k.gun == g).values & np.array([tuple(x) == v["en_iyi"] for x in k[HUCRE].values])]
            birik[ol][0].append(m1)
    for ol in birik:
        m = pd.concat(birik[ol][0]); print("gün-dışı toplam (en iyi 1 hücre)", ol, ozet(m, rnd))
    print("=== HİSSE-DIŞI (A/B) ===")
    hs = sorted(k.hs.unique()); A_ = set(hs[0::2]); B_ = set(hs[1::2])
    for ad, e, t in [("A→B", A_, B_), ("B→A", B_, A_)]:
        r = sec_ve_oyna(k[k.hs.isin(e)], k[k.hs.isin(t)], rnd, nmin=20)
        for ol, v in r.items():
            print(ad, ol, v["en_iyi"], v["egitimR"], "| test1", {a: v["test1"].get(a) for a in ["n", "isabet", "ortR", "top", "z", "gun_pos"]},
                  "| test5", {a: v["test5"].get(a) for a in ["n", "isabet", "ortR", "top", "z"]})


OZ = ["saat_dk", "zB", "zYd", "zYo", "zQY", "xu15", "xug", "gunR", "vwapu", "hac5", "dokunus", "stop_ham", "hedef_p", "yas", "yuk"]


def agac(d, hedef="exR", nmin=40):
    """derinlik 2 eşik taraması: (özellik, eşik, yön) → kural; değer = ortalama hedef."""
    best = None
    for f in OZ:
        v = d[f].values
        for q in [0.2, 0.33, 0.5, 0.67, 0.8]:
            th = np.nanquantile(v, q)
            for s in (1, -1):
                m = (s * (v - th) > 0)
                if m.sum() < nmin: continue
                val = d[hedef].values[m].mean()
                if best is None or val > best[0]: best = (val, f, th, s, int(m.sum()))
    return best


def ortak(df, rnd):
    k = df[(~df.kapi) & (df.hedef == "yapi")].copy()
    k["saat_dk"] = k.t
    print("=== KAZANAN vs KAYBEDEN (hedef 'yapi', kapı açık, tüm tetikler; tekrar eden epizotlar tetik başına) ===")
    for y in (1, -1):
        d = k[(k.yon == y) & (k.tetik == "a")]
        w = d[d.sonuc == "hedef"]; l = d[d.sonuc == "stop"]
        print("yön", y, "n", len(d), "hedef", len(w), "stop", len(l))
        print(pd.DataFrame({"hedef_med": w[OZ].median(), "stop_med": l[OZ].median(), "hepsi_med": d[OZ].median()}).round(2).T.to_string())
        # tertil tablosu exR
        for f in OZ:
            try:
                b = pd.qcut(d[f], 3, duplicates="drop")
                t = d.groupby(b, observed=True).agg(n=("R", "size"), isabet=("getiri", lambda x: round((x > 0).mean() * 100)), ortR=("R", "mean"), exR=("exR", "mean"))
                print(" ", f, " | ".join(f"{iv}: n{r.n} %{r.isabet} R{r.ortR:+.2f} ex{r.exR:+.2f}" for iv, r in t.iterrows()))
            except Exception as e:
                pass
    print("=== EŞİK AĞACI gün-dışı (tetik a, yapi; 4 günde kural, 5. günde) ===")
    for y in (1, -1):
        d = k[(k.yon == y) & (k.tetik == "a")]
        tum = []
        for g in sorted(d.gun.unique()):
            e, t = d[d.gun != g], d[d.gun == g]
            b1 = agac(e)
            if b1 is None: continue
            _, f, th, s, n = b1
            e2 = e[s * (e[f] - th) > 0]; b2 = agac(e2, nmin=25)
            m = t[s * (t[f] - th) > 0]
            if b2: m = m[b2[3] * (m[b2[1]] - b2[2]) > 0]
            tum.append(m)
            print(y, g, f"{f}{'>' if s>0 else '<'}{th:.2f}", (f"{b2[1]}{'>' if b2[3]>0 else '<'}{b2[2]:.2f}" if b2 else ""), {a: ozet(m, rnd).get(a) for a in ["n", "isabet", "ortR", "z"]})
        m = pd.concat(tum); print("ağaç gün-dışı toplam", y, ozet(m, rnd))
        b1 = agac(d); e2 = d[b1[3] * (d[b1[1]] - b1[2]) > 0]; b2 = agac(e2, nmin=25)
        print("tüm veri kuralı", y, b1, b2)


if __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1] == "dogrula":
    df, rnd = yukle(); dogrulama(df, rnd); ortak(df, rnd)


# ---------------- 3. aşama: önceden sabit eşikli iki filtre (07.11, 1. aşama sonuçlarından SONRA eklendi; eşikler yuvarlak, veriye uydurulmadı) ----------------
# U "uzama": fiyat işlem yönünün tersine gün açılışından >= %0,5 uzamış (gunR <= −0,5).  G "BofA ters": BofA son 3 dk bölge yönünün TERSİNE (zB <= −1),
# OYUN2 hipotezi: "düşüş öncesi BofA alıcı (tepe yaratan alış)". Her gün ayrı raporlanır (seçim yok → her gün dışarıda sayılır).
def filtreler(df, rnd):
    k = df[(~df.kapi) & (df.tetik == "a")]
    sat = []
    for ad, m in [("hepsi", np.ones(len(k), bool)), ("U uzama", (k.gunR <= -0.5).values), ("G BofA ters", (k.zB <= -1).values),
                  ("U+G", ((k.gunR <= -0.5) & (k.zB <= -1)).values), ("U, Z3 hariç", ((k.gunR <= -0.5) & (k.bolge != "Z3")).values)]:
        for y in (1, -1):
            for hd in ["yapi", "s060"]:
                d = k[m & (k.yon == y).values & (k.hedef == hd).values]
                o = ozet(d, rnd); gz = [round(zskor(d[d.gun == g].R.values, rnd[d[d.gun == g].index.values]), 1) for g in sorted(k.gun.unique())]
                gr = [round(d[d.gun == g].R.mean(), 2) if (d.gun == g).any() else None for g in sorted(k.gun.unique())]
                sat.append(dict(filtre=ad, yon=y, hedef=hd, **{a: o.get(a) for a in ["n", "isabet", "ortR", "top", "z", "seri", "gun_pos"]}, gunR=gr, gunz=gz))
                hs = sorted(k.hs.unique())
    T = pd.DataFrame(sat); print(T.to_string()); T.to_pickle(TV / "oyun3_filtre.pkl")
    # hisse-dışı A/B (filtre sabit, seçim yok → yalnız iki yarının tutarlılığı)
    hs = sorted(k.hs.unique()); A_ = set(hs[0::2])
    for y in (1, -1):
        d = k[(k.gunR <= -0.5) & (k.yon == y) & (k.hedef == "yapi")]
        for ad, q in [("A", d[d.hs.isin(A_)]), ("B", d[~d.hs.isin(A_)])]:
            print("U yapi", y, ad, {a: ozet(q, rnd).get(a) for a in ["n", "isabet", "ortR", "z"]})
    # kapı etkisi
    for y in (1, -1):
        for kp in (False, True):
            d = df[(df.kapi == kp) & (df.tetik == "a") & (df.hedef == "yapi") & (df.yon == y)]
            print("kapı", "eledi" if kp else "geçti", y, {a: ozet(d, rnd).get(a) for a in ["n", "isabet", "ortR", "z"]})


if __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1] == "filtre":
    df, rnd = yukle(); filtreler(df, rnd)
