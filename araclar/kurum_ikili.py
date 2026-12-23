"""kurum_ikili: 6 ana kurumun (MLB YKR IYM AKM HSY GRM) gün sonu AKD durumu (tekil + ikili) -> ertesi seans +-%0,70 yarışı.
Ön kayıt: C:/dev/_notlar/akd30/kurum_ikili_2511/PROMPT.md (testten önce yazıldı).
Aşamalar:
  kesif   : tüm aileler yalnız keşif penceresinde -> aday listesi + otopsi + meta-filtre (otomatik, ön kayıtlı kural) -> ADAY.json (mühür)
  holdout : ADAY.json'daki dondurulmuş adaylar holdout'ta TEK açılış -> HOLDOUT.json
  ileri   : mühürlü PERAKENDE kuralının (25.11) çapa sonrası olayları -> veri/ileri_perakende.jsonl; yalnız SAYAÇ basar,
            hüküm ileri_kapi.py'de (kapı açılmadan ortalama hesaplanmaz)
Giriş t+1 ilk 1H mum açılışı (AKD t kapanışından sonra bilinir). 1R = %0,70. Aynı mumda hedef+stop -> kayıp. Maliyet 0,20R.
Kullanım: C:/dev/takas-analiz/.venv/Scripts/python.exe kurum_ikili.py kesif|holdout
"""
from __future__ import annotations
import hashlib, json, math, sys
from collections import defaultdict
from itertools import combinations, permutations
from pathlib import Path
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, r"C:\dev\backtest-simulator")
try: sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception: pass
import bt1511_gunluk as BG
import veri as V

NOT = Path(r"C:\dev\_notlar\akd30\kurum_ikili_2511"); NOT.mkdir(parents=True, exist_ok=True)
ONB = Path(r"C:\dev\akd30\_tmp\kurum_ikili"); ONB.mkdir(parents=True, exist_ok=True)
KUR = ["MLB", "YKR", "IYM", "AKM", "HSY", "GRM"]
AD = {"MLB": "BofA", "YKR": "YapıKredi", "IYM": "İş", "AKM": "Ak", "HSY": "HSBC", "GRM": "Garanti"}
ESIK = 0.007; MAL = 0.20; DOZ = (0.03, 0.06); UFUK = (1, 3)
KESIF = ("2024-11-06", "2026-05-29"); HOLD = ("2026-06-01", "2026-11-25")
BANKA = {"AKBNK", "GARAN", "ISCTR", "YKBNK", "HALKB", "VAKBN", "SKBNK", "TSKB"}
OZ = ["getiri_5g", "konum_20g", "oynak_20g", "gap", "xu_trend", "xu_g", "hisse_g", "kosul_guc", "diger4", "hacim_oran"]


# ------------------------------------------------------------------ veri
GERI = Path(r"C:\dev\akd30\veri\akd_geri_2511.csv")


def geri_doldur_yaz():
    """_tmp/kurum_ikili/cikti_*.json (Fintables barbar akd, tarihsel) -> veri/akd_geri_2511.csv (kalıcı)."""
    rows = []
    for p in sorted(ONB.glob("cikti_[0-9]*.json")):
        d = json.loads(p.read_text(encoding="utf-8"))
        for k, v in d.items():
            if not isinstance(v, list) or not v: continue
            h, g, _ = k.split("|")
            for ku, nl, mal, hac in v:
                rows.append((g, h, ku, nl, mal, np.nan, hac))
    df = pd.DataFrame(rows, columns=["tarih", "hisse", "kurum", "net_lot", "maliyet", "islem_lot", "islem_tl"])
    if len(df): df.to_csv(GERI, index=False)
    print("geri doldurma satır:", len(df), "hisse-gün:", df.groupby(["tarih", "hisse"]).ngroups if len(df) else 0)
    return df


def akd_pay():
    akd, _ = BG.yukle()
    if GERI.exists():
        g = pd.read_csv(GERI, parse_dates=["tarih"])
        akd = pd.concat([akd, g], ignore_index=True).drop_duplicates(["tarih", "hisse", "kurum"], keep="first")
    fiy = akd.maliyet.where(akd.maliyet > 0)
    yed = akd.islem_tl / akd.islem_lot.replace(0, np.nan)
    akd["net_tl"] = akd.net_lot * fiy.fillna(yed).fillna(0)
    top = akd.groupby(["tarih", "hisse"]).islem_tl.sum() / 2
    k = akd[akd.kurum.isin(KUR)].groupby(["tarih", "hisse", "kurum"]).net_tl.sum().unstack("kurum")
    k = k.reindex(columns=KUR)
    P = k.div(top.reindex(k.index), axis=0)
    # o gün AKD'si olan ama 6 kurumdan biri olmayan -> 0 (işlem yok)
    idx = top.index
    P = P.reindex(idx).fillna(0.0)
    P["hacim_tl"] = top
    return P.reset_index()


def bar_yukle(hisseler):
    out = {}
    for s in hisseler + ["XU030"]:
        try:
            d = V.yukle(s, "1H")
        except Exception:
            continue
        if d is None or len(d["t"]) < 500: continue
        g = pd.to_datetime(d["t"] + 10800, unit="s").normalize()
        df = pd.DataFrame({"g": g, "o": d["o"], "h": d["h"], "l": d["l"], "c": d["c"]})
        df = df[df.g >= "2024-09-01"]
        out[s] = df
    return out


def gun_tablosu(df):
    """hisse için gün listesi + o günün mum dizileri."""
    gunler, mum = [], []
    for g, x in df.groupby("g", sort=True):
        gunler.append(g); mum.append(x[["o", "h", "l", "c"]].values)
    return gunler, mum


def yaris(mum, i, H, yon):
    """i. gün açılışında gir, H seans; yon +1 long / -1 short. dön: R(brüt), sinif, mfe, mae, belirsiz."""
    E = mum[i][0, 0]
    if not np.isfinite(E) or E <= 0: return None
    hd = E * (1 + yon * ESIK); st = E * (1 - yon * ESIK)
    mfe = mae = 0.0
    son = None
    for j in range(i, min(i + H, len(mum))):
        for o, h, l, c in mum[j]:
            fav = (h / E - 1) if yon > 0 else (1 - l / E)
            adv = (1 - l / E) if yon > 0 else (h / E - 1)
            ht = (h >= hd) if yon > 0 else (l <= hd)
            hs = (l <= st) if yon > 0 else (h >= st)
            if ht and hs:
                # OHLC yol varsayımı: yükselen mum O->L->H->C (önce dip), düşen O->H->L->C (önce tepe)
                dip_once = c >= o
                kaz = (not dip_once) if yon > 0 else dip_once
                return (1.0 if kaz else -1.0), "belirsiz", max(mfe, fav) / ESIK, max(mae, adv) / ESIK, int(kaz)
            if hs:
                return -1.0, "stop", max(mfe, fav) / ESIK, 1.0, 0
            if ht:
                return 1.0, "hedef", 1.0, max(mae, adv) / ESIK, 0
            mfe = max(mfe, fav); mae = max(mae, adv); son = c
    if son is None: return None
    r = yon * (son / E - 1) / ESIK
    return float(r), "sure", mfe / ESIK, mae / ESIK, 0


def evren_kur(bas=None, hisseler=None):
    """bas verilirse yalnız o günden sonraki AKD günleri, önbelleksiz (ileri test); verilmezse backtest evreni (önbellekli)."""
    pk = ONB / "evren.pkl"
    if bas is None and pk.exists():
        return pd.read_pickle(pk)
    P = akd_pay()
    if hisseler: P = P[P.hisse.isin(hisseler)]
    hs = sorted(P.hisse.unique())
    B = bar_yukle(hs)
    xu = B.pop("XU030")
    xg = xu.groupby("g").agg(c=("c", "last"))
    xg["sma20"] = xg.c.rolling(20).mean(); xg["g1"] = xg.c.pct_change()
    satir = []
    for s, df in B.items():
        gunler, mum = gun_tablosu(df)
        gi = {g: k for k, g in enumerate(gunler)}
        C = np.array([m[-1, 3] for m in mum]); O = np.array([m[0, 0] for m in mum])
        Hh = np.array([m[:, 1].max() for m in mum]); Ll = np.array([m[:, 2].min() for m in mum])
        Ps = P[P.hisse == s]
        hac_med = Ps.set_index("tarih").hacim_tl.rolling(20, min_periods=5).median().shift(1)
        if bas is not None: Ps = Ps[Ps.tarih >= bas]
        for _, r in Ps.iterrows():
            t = r.tarih
            if t not in gi: continue
            k = gi[t]
            if k < 21 or k + 1 >= len(mum): continue
            i = k + 1  # t+1
            if (gunler[i] - t).days > 5: continue  # veri deliği
            rec = {"t": t, "g1": gunler[i], "hisse": s, "sonra": len(mum) - 1 - i,
                   "s5": -(C[i + 4] / O[i] - 1) * 1e4 if i + 4 < len(mum) else np.nan}   # 5. seans kapanışına short, bp
            for ku in KUR: rec[ku] = float(r[ku])
            rec["toplam6"] = float(sum(r[ku] for ku in KUR))
            rec["getiri_5g"] = C[k] / C[k - 5] - 1
            hi20, lo20 = Hh[k - 19:k + 1].max(), Ll[k - 19:k + 1].min()
            rec["konum_20g"] = (C[k] - lo20) / (hi20 - lo20) if hi20 > lo20 else 0.5
            rec["oynak_20g"] = float(np.std(np.diff(np.log(C[k - 20:k + 1]))))
            rec["gap"] = O[i] / C[k] - 1
            rec["hisse_g"] = C[k] / C[k - 1] - 1
            x = xg.loc[t] if t in xg.index else None
            rec["xu_trend"] = float(x.c > x.sma20) if x is not None and np.isfinite(x.sma20) else np.nan
            rec["xu_g"] = float(x.g1) if x is not None else np.nan
            hm = hac_med.get(t, np.nan)
            rec["hacim_oran"] = float(r.hacim_tl / hm) if hm and np.isfinite(hm) and hm > 0 else np.nan
            rec["banka"] = int(s in BANKA); rec["haftagun"] = t.dayofweek
            for H in UFUK:
                for yon, ys in ((1, "L"), (-1, "S")):
                    y = yaris(mum, i, H, yon)
                    if y is None:
                        rec[f"R_{ys}{H}"] = np.nan; continue
                    R, sn, mfe, mae, bel = y
                    rec[f"R_{ys}{H}"] = R - MAL; rec[f"c_{ys}{H}"] = sn
                    rec[f"Rk_{ys}{H}"] = (-1.0 if sn == "belirsiz" else R) - MAL  # temkinli duyarlılık
                    rec[f"mfe_{ys}{H}"] = mfe; rec[f"mae_{ys}{H}"] = mae
            satir.append(rec)
    E = pd.DataFrame(satir)
    # aynı gün kontrol (g1 gününde evrenin ort R'si; olayın kendisi dahil, n büyük -> etkisi küçük)
    for H in UFUK:
        for ys in "LS":
            E[f"K_{ys}{H}"] = E.groupby("g1")[f"R_{ys}{H}"].transform("mean")
            E[f"KI_{ys}{H}"] = (E[f"R_{ys}{H}"] + MAL > 0).astype(float).where(E[f"R_{ys}{H}"].notna()).groupby(E["g1"]).transform("mean")
    if bas is None: E.to_pickle(pk)
    return E


# ------------------------------------------------------------------ aileler
def kosullar():
    K = []
    for d in DOZ:
        for a in KUR:
            K.append((f"T1 {a} AL≥{d:.0%}", "T1", d, ((a, 1),)))
            K.append((f"T1 {a} SAT≥{d:.0%}", "T1", d, ((a, -1),)))
        for a, b in permutations(KUR, 2):
            K.append((f"T2 {a} AL + {b} SAT ≥{d:.0%}", "T2", d, ((a, 1), (b, -1))))
        for a, b in combinations(KUR, 2):
            K.append((f"T3 {a}+{b} AL ≥{d:.0%}", "T3", d, ((a, 1), (b, 1))))
            K.append((f"T3 {a}+{b} SAT ≥{d:.0%}", "T3", d, ((a, -1), (b, -1))))
    return K


def maske(E, kosul, d):
    m = np.ones(len(E), bool)
    for ku, s in kosul:
        m &= (E[ku].values >= d) if s > 0 else (E[ku].values <= -d)
    return m


def cakismasiz(E, m, H):
    """H>1: aynı hissede açık pozisyon varken yeni olay sayılmaz."""
    if H == 1: return m
    m = m.copy(); idx = np.where(m)[0]
    son = {}
    gsira = E["g1"].rank(method="dense").astype(int).values
    for i in idx:
        s = E.hisse.values[i]
        if s in son and gsira[i] - son[s] < H: m[i] = False
        else: son[s] = gsira[i]
    return m


def tstat_gun(x, g):
    df = pd.DataFrame({"x": x, "g": g}).dropna()
    if len(df) < 3: return np.nan, 0
    m = df.groupby("g").x.mean()
    if len(m) < 3 or m.std(ddof=1) == 0: return np.nan, len(m)
    return float(m.mean() / (m.std(ddof=1) / math.sqrt(len(m)))), len(m)


def olc(E, m, ys, H):
    R = E[f"R_{ys}{H}"].values[m]; K = E[f"K_{ys}{H}"].values[m]; g = E["g1"].values[m]
    ok = np.isfinite(R)
    R, K, g = R[ok], K[ok], g[ok]
    if len(R) == 0: return {"n": 0}
    fz = R - K
    t, ng = tstat_gun(fz, g)
    cls = E[f"c_{ys}{H}"].values[m][ok]
    Rk = E[f"Rk_{ys}{H}"].values[m][ok]
    return {"n": int(len(R)), "gun": ng, "isabet": round(float((R + MAL > 0).mean()) * 100, 1),
            "isabet_temkinli": round(float((Rk + MAL > 0).mean()) * 100, 1), "netR_temkinli": round(float(Rk.mean()), 3),
            "belirsiz_%": round(float((cls == "belirsiz").mean()) * 100, 1),
            "netR": round(float(R.mean()), 3), "medR": round(float(np.median(R)), 3),
            "kontrolR": round(float(K.mean()), 3), "fazlaR": round(float(fz.mean()), 3),
            "t": round(t, 2) if np.isfinite(t) else None,
            "kontrol_isabet": round(float(np.nanmean(E[f"KI_{ys}{H}"].values[m][ok])) * 100, 1)}


def pencere(E, a, b):
    g = E["g1"].dt.strftime("%Y-%m-%d")
    return E[(g >= a) & (g <= b)].reset_index(drop=True)


# keşif sonrası, holdout AÇILMADAN tanımlanan birleşik aday (25.11, keşif otopsisinden: "perakende GRM alır, kurumsal MLB/AKM satar")
EK_ADAY = [{"ad": "B1 GRM AL + (MLB|AKM) SAT ≥3%", "aile": "B", "doz": 0.03, "kos": [["GRM", 1], ["MLB", -1]],
            "alt": [[["GRM", 1], ["MLB", -1]], [["GRM", 1], ["AKM", -1]]], "yon": "S", "H": 1, "meta": None,
            "not": "keşifte otopsiden türetildi (post-hoc), meta yok"}]


def maske_a(E, a):
    kos = tuple(tuple(x) for x in a["kos"])
    if a.get("alt"):
        m = np.zeros(len(E), bool)
        for al in a["alt"]: m |= maske(E, tuple(tuple(x) for x in al), a["doz"])
        return m, kos
    return maske(E, kos, a["doz"]), kos


# ------------------------------------------------------------------ otopsi
def ek_oz(E, kos):
    """koşula bağlı özellikler: kosul_guc = koşuldaki kurumların en küçük |pay|ı; diger4 = kalan 4 kurumun net payı
    (koşulun ilk kurumunun yönüyle işaretli: + = diğerleri de aynı yönde)."""
    E = E.copy()
    E["kosul_guc"] = np.min(np.vstack([np.abs(E[k].values) for k, _ in kos]), axis=0)
    kal = [k for k in KUR if k not in {x for x, _ in kos}]
    E["diger4"] = E[kal].sum(axis=1) * kos[0][1]
    return E


def otopsi(E, m, ys, H, kos):
    X = ek_oz(E, kos)[m].copy()
    X = X[np.isfinite(X[f"R_{ys}{H}"])]
    c = X[f"c_{ys}{H}"]; R = X[f"R_{ys}{H}"]; mfe = X[f"mfe_{ys}{H}"]; mae = X[f"mae_{ys}{H}"]
    tak = {
        "kazanan_temiz (MAE<0,3R)": int(((c == "hedef") & (mae < 0.3)).sum()),
        "kazanan_acili (MAE≥0,3R)": int(((c == "hedef") & (mae >= 0.3)).sum()),
        "sure_arti": int(((c == "sure") & (R > 0)).sum()),
        "sure_eksi": int(((c == "sure") & (R <= 0)).sum()),
        "kayip_hic_calismadi (MFE<0,3R)": int(((c == "stop") & (mfe < 0.3)).sum()),
        "kayip_yarim (0,3≤MFE<0,8R)": int(((c == "stop") & (mfe >= 0.3) & (mfe < 0.8)).sum()),
        "kayip_verdi_geri_aldi (MFE≥0,8R)": int(((c == "stop") & (mfe >= 0.8)).sum()),
        "belirsiz_ayni_mum": int((c == "belirsiz").sum()),
    }
    genel = float(R.mean())
    oz = {}
    for f in OZ + ["banka"]:
        v = X[f]
        if v.notna().sum() < 30: continue
        if v.nunique() <= 2:
            kov = [(str(int(u)), R[v == u]) for u in sorted(v.dropna().unique())]
            kes = None
        else:
            q = v.quantile([1 / 3, 2 / 3]).values
            kov = [("düşük", R[v <= q[0]]), ("orta", R[(v > q[0]) & (v <= q[1])]), ("yüksek", R[v > q[1]])]
            kes = [float(q[0]), float(q[1])]
        ort = [float(r.mean()) if len(r) else np.nan for _, r in kov]
        mono = len(ort) == 2 or (all(np.diff(ort) >= 0) or all(np.diff(ort) <= 0))
        fark = float(np.nanmax(ort) - np.nanmin(ort))
        oz[f] = {"kova": [(k, len(r), round(o, 3)) for (k, r), o in zip(kov, ort)], "mono": bool(mono),
                 "fark": round(fark, 3), "kes": kes}
    return {"taksonomi": tak, "genelR": round(genel, 3), "ozellik": oz}


def meta_filtre(ot):
    """Ön kayıtlı kural: monoton ve fark ≥0,15R olan en büyük farklı özellik; en kötü uç kova atılır."""
    en = None
    for f, d in ot["ozellik"].items():
        if not d["mono"] or d["fark"] < 0.15: continue
        if d["kes"] is None and min(k[1] for k in d["kova"]) < 15: continue
        if en is None or d["fark"] > ot["ozellik"][en]["fark"]: en = f
    if en is None: return None
    d = ot["ozellik"][en]
    kotu = min(range(len(d["kova"])), key=lambda i: d["kova"][i][2])
    if d["kes"] is None:
        return {"oz": en, "tip": "esit_degil", "deger": float(d["kova"][kotu][0])}
    if kotu == 0: return {"oz": en, "tip": ">", "deger": d["kes"][0]}
    if kotu == 2: return {"oz": en, "tip": "<=", "deger": d["kes"][1]}
    return None


def filtre_uygula(E, m, f, kos):
    if f is None: return m
    v = ek_oz(E, kos)[f["oz"]].values
    if f["tip"] == ">": return m & (v > f["deger"])
    if f["tip"] == "<=": return m & (v <= f["deger"])
    return m & (v != f["deger"])


# ------------------------------------------------------------------ aşamalar
def kesif():
    E = evren_kur()
    print("evren:", len(E), "hisse-gün", E.hisse.nunique(), "hisse", E.g1.min().date(), E.g1.max().date())
    Ek = pencere(E, *KESIF)
    orta = Ek.g1.sort_values().iloc[len(Ek) // 2]
    taban = {f"{ys}{H}": olc(Ek, np.ones(len(Ek), bool), ys, H) for H in UFUK for ys in "LS"}
    print("taban (keşif, tüm hisse-gün):", json.dumps(taban, ensure_ascii=False))
    sat = []
    for ad, aile, d, kos in kosullar():
        m0 = maske(Ek, kos, d)
        for H in UFUK:
            m = cakismasiz(Ek, m0, H)
            for ys in "LS":
                o = olc(Ek, m, ys, H)
                if o["n"] < 10: continue
                y1 = olc(Ek, m & (Ek.g1 < orta).values, ys, H); y2 = olc(Ek, m & (Ek.g1 >= orta).values, ys, H)
                o.update({"ad": ad, "aile": aile, "doz": d, "kos": kos, "yon": ys, "H": H,
                          "y1_fz": y1.get("fazlaR"), "y2_fz": y2.get("fazlaR")})
                sat.append(o)
    ntest = len(sat)
    gur = math.sqrt(2 * math.log(ntest)) if ntest > 1 else 1.96
    print(f"test sayısı {ntest}, gürültü eşiği E[max|t|] ≈ {gur:.2f}")
    uygun = [s for s in sat if s["n"] >= 40 and s["gun"] >= 25 and s["y1_fz"] is not None and s["y2_fz"] is not None
             and np.sign(s["y1_fz"]) == np.sign(s["y2_fz"]) == np.sign(s["fazlaR"]) and s["fazlaR"] > 0 and s["t"] is not None]
    by_t = sorted(uygun, key=lambda s: -s["t"])[:6]
    by_is = sorted([s for s in uygun if s["netR"] > 0], key=lambda s: -s["isabet"])[:3]
    aday = []; gor = set()
    for s in by_t + by_is:
        k = (s["ad"], s["yon"], s["H"])
        if k in gor: continue
        gor.add(k)
        m = cakismasiz(Ek, maske(Ek, s["kos"], s["doz"]), s["H"])
        ot = otopsi(Ek, m, s["yon"], s["H"], s["kos"])
        mf = meta_filtre(ot)
        s2 = dict(s); s2["otopsi"] = ot; s2["meta"] = mf
        if mf:
            s2["meta_kesif"] = olc(Ek, filtre_uygula(Ek, m, mf, s["kos"]), s["yon"], s["H"])
        aday.append(s2)
    for a in EK_ADAY:
        m0, kos = maske_a(Ek, a)
        m = cakismasiz(Ek, m0, a["H"])
        o = olc(Ek, m, a["yon"], a["H"])
        y1 = olc(Ek, m & (Ek.g1 < orta).values, a["yon"], a["H"]); y2 = olc(Ek, m & (Ek.g1 >= orta).values, a["yon"], a["H"])
        o.update(a); o.update({"y1_fz": y1.get("fazlaR"), "y2_fz": y2.get("fazlaR"), "otopsi": otopsi(Ek, m, a["yon"], a["H"], kos)})
        aday.append(o)
    out = {"taban": taban, "ntest": ntest, "gurultu_t": round(gur, 2), "aday": aday,
           "tum": sorted(sat, key=lambda s: -(s["t"] or -9))}
    txt = json.dumps(out, ensure_ascii=False, indent=1, default=str)
    (NOT / "KESIF.json").write_text(txt, encoding="utf-8")
    don = [{k: a.get(k) for k in ("ad", "aile", "doz", "kos", "alt", "yon", "H", "meta")} for a in aday]
    dt = json.dumps(don, ensure_ascii=False, sort_keys=True, default=str)
    (NOT / "ADAY.json").write_text(json.dumps({"aday": don, "sha256": hashlib.sha256(dt.encode()).hexdigest()},
                                              ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    print("ADAY sha256", hashlib.sha256(dt.encode()).hexdigest()[:16])
    for a in aday:
        print(f"- {a['ad']} {a['yon']}{a['H']}: n{a['n']} gün{a['gun']} isabet %{a['isabet']} netR {a['netR']} "
              f"fazla {a['fazlaR']} t {a['t']} | yarılar {a['y1_fz']}/{a['y2_fz']} | meta {a['meta']} -> {a.get('meta_kesif', {}).get('fazlaR')}")


def holdout():
    E = evren_kur()
    D = json.loads((NOT / "ADAY.json").read_text(encoding="utf-8"))
    Eh = pencere(E, *HOLD)
    taban = {f"{ys}{H}": olc(Eh, np.ones(len(Eh), bool), ys, H) for H in UFUK for ys in "LS"}
    res = []
    for a in D["aday"]:
        m0, kos = maske_a(Eh, a)
        m = cakismasiz(Eh, m0, a["H"])
        o = olc(Eh, m, a["yon"], a["H"]); o["ot"] = otopsi(Eh, m, a["yon"], a["H"], kos) if o["n"] >= 10 else None
        r = {"ad": a["ad"], "yon": a["yon"], "H": a["H"], "duz": o}
        if a["meta"]:
            mf = filtre_uygula(Eh, m, a["meta"], kos); r["meta"] = olc(Eh, mf, a["yon"], a["H"])
        for k in ("duz", "meta"):
            x = r.get(k)
            if not x or x["n"] == 0: continue
            if x["netR"] > 0 and x["fazlaR"] > 0 and (x["t"] or 0) >= 1.96: x["hukum"] = "ILERI_TEST"
            elif x["fazlaR"] > 0 and x["netR"] > 0: x["hukum"] = "BELIRSIZ"
            else: x["hukum"] = "RED"
        res.append(r)
        print(f"- {a['ad']} {a['yon']}{a['H']}: düz n{o['n']} isabet %{o.get('isabet')} netR {o.get('netR')} fazla {o.get('fazlaR')} "
              f"t {o.get('t')} {o.get('hukum')} | meta {r.get('meta', {}).get('n')} {r.get('meta', {}).get('fazlaR')} {r.get('meta', {}).get('hukum')}")
    (NOT / "HOLDOUT.json").write_text(json.dumps({"taban": taban, "sonuc": res, "aday_sha": D["sha256"]},
                                                 ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    print("taban holdout:", json.dumps(taban, ensure_ascii=False))


# ------------------------------------------------------------------ ileri test (23.12.2026)
# Kart AKD30-PERAKENDE-0412 25.11'de mühürlendi ama ileri olayları toplayan kod yoktu (kapı "JSONL degil" diyordu).
# Kural mühürdekiyle aynı; eski pencerede n/gün/fazla R/t birebir üretildi (892/292/+0,059/0,97 ve 288/99/+0,182/4,70).
ILERI = Path(__file__).resolve().parents[1] / "veri" / "ileri_perakende.jsonl"
ILERI_CAPA = pd.Timestamp("2026-11-25")
ILERI_KURAL = ("AKD t: (GRM|IYM net AL >=%3) & (MLB|AKM net SAT >=%3); gap>0 & konum_20g<0,67; t+1 acilis short; kontrol = ayni gun 52 hisse; "
               "fazlaR: +-%0,70 yarisi (brut fark), f5g: 5. seans kapanisina short fazlasi bp; sonuc bir kez dondurulur")
ILERI_EVREN = ("AEFES AKBNK AKSEN ALARK ASELS ASTOR BIMAS BRSAN BTCIM CANTE CCOLA CIMSA CVKMD CWENE DOAS DOHOL ECILC EKGYO ENERY ENKAI "
               "EREGL FROTO GARAN GLRMK GUBRF HALKB HEKTS ISCTR KCHOL KRDMD MAVI MGROS OYAKC PETKM PGSUS SAHOL SASA SISE TAVHL TCELL "
               "THYAO TOASO TRALT TRMET TSKB TTKOM TUPRS TURSG ULKER VAKBN YKBNK ZOREN").split()
ILERI_EN_AZ = 45      # kontrol ortalaması için o gün en az bu kadar hisse; altındaki gün bekletilir


def perakende(E):
    al = (E.GRM >= 0.03) | (E.IYM >= 0.03)
    sat = (E.MLB <= -0.03) | (E.AKM <= -0.03)
    return al & sat & (E.gap > 0) & (E.konum_20g < 0.67)


def ileri_satir(E, eski, en_az=ILERI_EN_AZ):
    """Deftere eklenecek satırlar. Olay günü ancak ertesi seansın mumu da varsa kapanmış sayılır (yarım gün donmasın)."""
    h = hashlib.sha256(ILERI_KURAL.encode()).hexdigest()[:8]
    var = {x["id"]: x for x in eski if x.get("tip") == "sinyal"}
    son = {}
    for x in eski:
        if x.get("tip") == "sonuc": son[x["id"]] = x
    yeni = []
    if not any(x.get("tip") == "seri" and x.get("hash") == h for x in eski):
        yeni.append({"tip": "seri", "hash": h, "aile": "akd-perakende", "capa_gun": (ILERI_CAPA - pd.Timestamp(0)).days, "kural": ILERI_KURAL})
    E = E[E.g1 > ILERI_CAPA]
    for g1, X in E.groupby("g1", sort=True):
        R, S5 = X[X.sonra >= 1], X[X.sonra >= 5]
        kR = R.R_S1.mean() if len(R) >= en_az else None
        k5 = S5.s5.mean() if len(S5) >= en_az else None
        if kR is None: continue
        for r in R[perakende(R)].itertuples():
            i = f"{h}|{r.hisse}|{r.t:%Y-%m-%d}"
            if i not in var:
                yeni.append({"tip": "sinyal", "id": i, "varyant": "PERAKENDE", "gun": (g1 - pd.Timestamp(0)).days, "hisse": r.hisse})
            o = son.get(i, {})
            f, f5 = o.get("fazlaR"), o.get("f5g")
            if f is None: f = round(float(r.R_S1 - kR), 4)
            if f5 is None and k5 is not None and r.sonra >= 5: f5 = round(float(r.s5 - k5), 2)
            if o.get("fazlaR") != f or o.get("f5g") != f5:
                yeni.append({"tip": "sonuc", "id": i, "fazlaR": f, "f5g": f5})
    return yeni


def ileri():
    eski = [json.loads(x) for x in ILERI.read_text(encoding="utf-8").splitlines() if x.strip()] if ILERI.exists() else []
    E = evren_kur(ILERI_CAPA, ILERI_EVREN)
    yeni = ileri_satir(E, eski)
    if yeni:
        with open(ILERI, "a", encoding="utf-8", newline="\n") as f:
            f.writelines(json.dumps(x, ensure_ascii=False) + "\n" for x in yeni)
    hep = eski + yeni
    say = E[E.sonra >= 1].groupby("g1").hisse.nunique()
    eksik = [f"{g:%d.%m}" for g, n in say.items() if n < ILERI_EN_AZ and g > ILERI_CAPA]
    print(f"ileri_perakende: {sum(x['tip'] == 'sinyal' for x in hep)} olay ({sum(x['tip'] == 'sinyal' for x in yeni)} yeni), "
          f"5g'si dolan {len({x['id'] for x in hep if x['tip'] == 'sonuc' and x['f5g'] is not None})}, son gün {E[E.sonra >= 1].g1.max():%d.%m.%Y}"
          + (f", hisse eksik gün: {', '.join(eksik)}" if eksik else ""))


if __name__ == "__main__":
    {"kesif": kesif, "holdout": holdout, "geri": geri_doldur_yaz, "ileri": ileri}[sys.argv[1]]()
