"""sinyal_f4: F4 ailesi - gun sonu kurum AKD'si + gunluk teknik -> T+1/T+3/T+5 XU030 fazlasi (ON_KAYIT 03.12, aile F4).
On kayit: C:/dev/_notlar/akd30/sinyal_0312/ON_KAYIT.md (kapi G1-G8; F4: ay kumeli t, >=12 ay; kasa 2026-09-01-> tek bakis, 1 aday).
Zamanlama (G1): ozellikler d gunu KAPANISINDA bilinen veri (AKD 18:10 sonrasi kesinlesir) -> giris d+1 ACILIS (ilk 1H mum acilisi),
cikis d+N kapanis (N=1,3,5). Maliyet 10 bp gidis-donus (stres 20 bp), islem basina.
Yurume: aylik yuruyen-ileri; M ayi skoru yalniz cikisi M'den ONCE biten etiketlerle egitilir (temizleme/purge).
Kesif: sinyal gunu <= 2026-08-31 ve cikis <= 2026-08-31. Kasa: sinyal gunu >= 2026-09-01; yalniz kesifte G2-G6 + G8 gecen TEK aday acar.
Hayatta kalma yanliligi: evren = bugunku 52 hisse (akd_geri_2511.csv); gecmis endeks uyeleri degil -> sonuclar iyimser olabilir.
Kullanim: python sinyal_f4.py            (kesif + kapi + kasa + rapor)
          python -c "import sinyal_f4 as F; print(F.gun_sonu_sinyal('2026-12-02'))"
"""
from __future__ import annotations
import json, math, sys, functools
from pathlib import Path
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
try: sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception: pass
import kurum_ikili as KI          # bar_yukle, GERI, BG (AKD deposu), tstat_gun kalibi
from sinyal_lab import kapi_t      # ortak kapi t (deneme cezali, en az 3)

CIKTI = Path(r"C:\dev\akd30\veri\sinyal_f4.json")
RAPOR = Path(r"C:\dev\_notlar\akd30\sinyal_0312\F4_RAPOR.md")
MAL = 0.0010; STRES = 0.0020
UFUK = (1, 3, 5); KS = (3, 5)
KESIF_SON = pd.Timestamp("2026-08-31"); KASA_BAS = pd.Timestamp("2026-09-01")
EGITIM_MIN_AY = 6; ALFA = 0.05
TEKIL = ["MLB", "HSY", "YKR", "IYM", "AKM", "GRM", "MDS", "IYF", "DZY"]
YAB = ["MLB", "HSY", "BOF", "DEU", "JPM", "CIY", "GSI", "MSY", "UBS", "WFC"]     # veri setinde yalniz MLB, HSY var
PER = ["MDS", "GRM", "IYM", "IYF", "SKY", "KVY", "TKY", "GNI"]                  # brief + gunici_hisse_analiz perakende grubu
KUKLA = ["iym_doz", "mlb_5", "per_kur"]


# ------------------------------------------------------------------ veri
def _akd():
    a, _ = KI.BG.yukle()
    g = pd.read_csv(KI.GERI, parse_dates=["tarih"])
    hs = sorted(g.hisse.unique())
    akd = pd.concat([a, g], ignore_index=True).drop_duplicates(["tarih", "hisse", "kurum"], keep="first")
    akd = akd[akd.hisse.isin(hs)].copy()
    akd["tarih"] = pd.to_datetime(akd.tarih).dt.normalize()
    fiy = akd.maliyet.where(akd.maliyet > 0)
    yed = akd.islem_tl / akd.islem_lot.replace(0, np.nan)
    akd["net_tl"] = akd.net_lot * fiy.fillna(yed).fillna(0)
    return akd, hs


def _gunluk(hs):
    import xu030_gunluk
    B = KI.bar_yukle(hs)
    G = {s: d.groupby("g").agg(o=("o", "first"), h=("h", "max"), l=("l", "min"), c=("c", "last")) for s, d in B.items()}
    G["XU030"] = xu030_gunluk.uzat(G["XU030"], acilis="kapanis")   # 23.12: panelin günleri XU030'dan gelir; seri 18.12'de bitince hisselerin son günleri düşüyordu
    return G


@functools.lru_cache(maxsize=1)
def panel():
    """Uzun panel (tarih, hisse) -> ham ozellikler + hedefler + yardimci kolonlar."""
    akd, hs = _akd()
    G = _gunluk(hs)
    X = G["XU030"]; D = X.index
    S = [s for s in hs if s in G]
    W = lambda col: pd.DataFrame({s: G[s][col].reindex(D) for s in S})
    O, Hh, L, C = W("o"), W("h"), W("l"), W("c")
    top = (akd.groupby(["tarih", "hisse"]).islem_tl.sum() / 2).unstack("hisse").reindex(index=D, columns=S)
    var = top.notna() & (top > 0)
    piv = akd.pivot_table(index=["tarih", "hisse"], columns="kurum", values="net_tl", aggfunc="sum")

    def net(kods):
        kods = [k for k in kods if k in piv.columns]
        x = piv[kods].sum(axis=1).unstack("hisse").reindex(index=D, columns=S)
        return x.fillna(0)  # o gun kurum yok = 0 akis; AKD'siz gun pay()'de NaN

    topf = top.where(var, 0).fillna(0)
    def pay(n, w):
        a = n.rolling(w, min_periods=1).sum(); b = topf.rolling(w, min_periods=1).sum()
        return (a / b.replace(0, np.nan)).where(var)

    F = {}
    for k in TEKIL:
        n = net([k]); F[f"{k}_1"] = pay(n, 1); F[f"{k}_5"] = pay(n, 5)
    ny, npr = net(YAB), net(PER)
    for w in (1, 3, 5, 10):
        F[f"yab_{w}"] = pay(ny, w); F[f"per_{w}"] = pay(npr, w)
    F["akp_1"] = F["yab_1"] - F["per_1"]; F["akp_5"] = F["yab_5"] - F["per_5"]
    # yogunlasma: ilk 5 alici / ilk 5 satici payi
    a2 = akd[["tarih", "hisse", "net_tl"]].copy()
    a2["ra"] = a2.groupby(["tarih", "hisse"]).net_tl.rank(ascending=False, method="first")
    a2["rs"] = a2.groupby(["tarih", "hisse"]).net_tl.rank(ascending=True, method="first")
    al5 = a2[(a2.ra <= 5) & (a2.net_tl > 0)].groupby(["tarih", "hisse"]).net_tl.sum().unstack("hisse").reindex(index=D, columns=S).fillna(0)
    st5 = -a2[(a2.rs <= 5) & (a2.net_tl < 0)].groupby(["tarih", "hisse"]).net_tl.sum().unstack("hisse").reindex(index=D, columns=S).fillna(0)
    F["yog_al"] = (al5 / top).where(var); F["yog_sat"] = (st5 / top).where(var); F["yog_fark"] = F["yog_al"] - F["yog_sat"]
    # bilinen kural kuklalari (gun d payi)
    F["iym_doz"] = ((F["IYM_1"] >= 0.05) & (F["IYM_1"] < 0.10)).astype(float).where(var)
    F["mlb_5"] = (F["MLB_1"] >= 0.05).astype(float).where(var)
    F["per_kur"] = (((F["GRM_1"] >= 0.03) | (F["IYM_1"] >= 0.03)) & ((F["MLB_1"] <= -0.03) | (F["AKM_1"] <= -0.03))
                    & (F["MLB_1"] <= 0)).astype(float).where(var)
    # teknik
    for n in (5, 20, 50): F[f"ma{n}"] = C / C.rolling(n).mean() - 1
    d = C.diff(); up = d.clip(lower=0).ewm(alpha=1 / 14, adjust=False).mean(); dn = (-d.clip(upper=0)).ewm(alpha=1 / 14, adjust=False).mean()
    F["rsi14"] = 100 - 100 / (1 + up / dn.replace(0, np.nan))
    F["kir20"] = C / Hh.shift(1).rolling(20).max() - 1
    F["konum20"] = (C - L.rolling(20).min()) / (Hh.rolling(20).max() - L.rolling(20).min()).replace(0, np.nan)
    tr = pd.concat({"a": Hh - L, "b": (Hh - C.shift()).abs(), "c": (L - C.shift()).abs()}).groupby(level=1).max().reindex(D)
    F["atr_har"] = (C - C.shift()) / tr.rolling(14).mean().shift(1)
    F["hacim_or"] = top / topf.shift(1).rolling(20, min_periods=10).mean().replace(0, np.nan)
    xc = X.c
    F["rg5"] = (C / C.shift(5)).sub(xc / xc.shift(5), axis=0)
    F["rg20"] = (C / C.shift(20)).sub(xc / xc.shift(20), axis=0)
    # hedefler: giris d+1 acilis, cikis d+N kapanis
    T = {}
    for N in UFUK:
        r = C.shift(-N) / O.shift(-1) - 1
        rx = xc.shift(-N) / X.o.shift(-1) - 1
        # NOT: XU030 1H ilk mum acilisi = onceki kapanis (gunlerin %99'unda |gap|<1 bp) -> XU030 'acilistan' getirisi aslinda kapanis->kapanis;
        # hisseler gece ort. ~+20 bp gap'li acar -> XU030 fazlasi kisalari ~20 bp/gun SISIRIR. Ana hedef/olcu = esit agirlikli 52 hisse evreni fazlasi
        # (ayni acilis->kapanis penceresi; G2 kontrolu). XU030 bazli olcu yalniz bilgi (xf).
        T[f"r{N}"] = r; T[f"fz{N}"] = r.sub(r.mean(axis=1), axis=0); T[f"xf{N}"] = r.sub(rx, axis=0)
        hmax = pd.concat([Hh.shift(-j) for j in range(1, N + 1)]).groupby(level=0).max().reindex(D)
        lmin = pd.concat([L.shift(-j) for j in range(1, N + 1)]).groupby(level=0).min().reindex(D)
        T[f"up{N}"] = hmax / O.shift(-1) - 1; T[f"dn{N}"] = 1 - lmin / O.shift(-1)
    W2 = pd.concat({**F, **T}, axis=1)
    try: Lp = W2.stack(future_stack=True)
    except TypeError: Lp = W2.stack(dropna=False)
    Lp.index.names = ["tarih", "hisse"]
    Lp["var"] = var.stack().reindex(Lp.index).fillna(False).values
    Lp = Lp[Lp["var"] & Lp["ma20"].notna()].drop(columns="var")
    tarihler = pd.Series(D)
    for N in UFUK:
        cik = pd.Series(tarihler.shift(-N).values, index=D)
        Lp[f"cik{N}"] = cik.reindex(Lp.index.get_level_values(0)).values
    xr = (xc > xc.rolling(20).mean()).reindex(Lp.index.get_level_values(0)).values
    Lp["rejim"] = np.where(xr, "yukari", "asagi")
    Lp["ay"] = Lp.index.get_level_values(0).to_period("M")
    return Lp.sort_index()


def ozellikler(Lp):
    return [c for c in Lp.columns if c[:2] not in ("r1", "r3", "r5", "fz", "xf", "up", "dn", "ci") and c not in ("rejim", "ay")]


def siralar(Lp, oz):
    """gunluk kesit sira (merkezli -0,5..0,5); kuklalar gunluk ortalamadan fark; eksik = 0."""
    g = Lp.groupby(level=0)
    R = {}
    for c in oz:
        R[c] = (Lp[c] - g[c].transform("mean")) if c in KUKLA else (g[c].rank(pct=True) - 0.5)
    return pd.DataFrame(R).fillna(0.0)


# ------------------------------------------------------------------ model
def wf_skor(Lp, Xr, N, yontem, alfa=ALFA, aylar=None):
    y = Lp.groupby(level=0)[f"fz{N}"].rank(pct=True) - 0.5
    tum = sorted(Lp.ay.unique()); ilk = tum[0]
    out = np.full(len(Lp), np.nan); kats = []
    for M in (aylar or tum):
        if (M - ilk).n < EGITIM_MIN_AY: continue
        bas = M.start_time
        tr = (Lp[f"cik{N}"] < bas).values & y.notna().values
        te = (Lp.ay == M).values
        if tr.sum() < 500 or te.sum() == 0: continue
        A = Xr.values[tr]; b = y.values[tr]
        if yontem == "ridge":
            w = np.linalg.solve(A.T @ A + alfa * len(A) * np.eye(A.shape[1]), A.T @ b)
        else:  # ic: ozellik basina havuzlanmis sira korelasyonu agirligi
            w = (A * b[:, None]).mean(0) / (A.std(0) * b.std() + 1e-12)
        out[te] = Xr.values[te] @ w; kats.append(w)
    return pd.Series(out, index=Lp.index), (np.mean(kats, 0) if kats else None), (np.mean(np.sign(kats), 0) if kats else None)


def ust_alt(Lp, skor, N, k, yon):
    """her gun skora gore ust k (AL) / alt k (SAT); yon: L, S, LS."""
    d = pd.DataFrame({"s": skor}).dropna()
    d["rk"] = d.groupby(level=0).s.rank(ascending=False, method="first")
    d["rka"] = d.groupby(level=0).s.rank(ascending=True, method="first")
    parca = []
    if yon in ("L", "LS"): parca.append(pd.Series(1, index=d.index[d.rk <= k]))
    if yon in ("S", "LS"): parca.append(pd.Series(-1, index=d.index[d.rka <= k]))
    return pd.concat(parca)


def islemler(Lp, sec, N):
    """sec: Series (tarih,hisse)->yon. Islem tablosu (getirisi bilinmeyen dusulur)."""
    x = Lp.loc[sec.index, [f"r{N}", f"fz{N}", f"xf{N}", f"up{N}", f"dn{N}", f"cik{N}", "rejim", "ay"]].copy()
    x.columns = ["r", "fz", "xf", "up", "dn", "cik", "rejim", "ay"]
    x["yon"] = sec.values
    return x[x.r.notna()]


def ozet(T):
    if len(T) < 3: return {"n": int(len(T))}
    T = T.assign(net=T.yon * T.fz - MAL, net20=T.yon * T.fz - STRES, xuf=T.yon * T.xf - MAL, ham=T.yon * T.r - MAL,
                 mfe=np.where(T.yon > 0, T.up, T.dn), mae=np.where(T.yon > 0, T.dn, T.up))
    gd = T.groupby(level=0)[["net"]].mean(); gd["ay"] = gd.index.to_period("M")
    am = gd.groupby("ay").net.mean()
    t = float(am.mean() / (am.std(ddof=1) / math.sqrt(len(am)))) if len(am) >= 3 and am.std(ddof=1) > 0 else np.nan
    tg, ng = KI.tstat_gun(gd.net.values, np.arange(len(gd)))  # gun kumeli (bilgi)
    h = len(am) // 2
    hs = T.groupby(level=1).net.sum().sort_values(ascending=False)
    top3 = float(hs.iloc[:3].sum() / hs.sum()) if hs.sum() > 0 else None
    rj = T.groupby("rejim").net.mean()
    bp = lambda v: round(float(v) * 1e4, 1)
    return {"n": int(len(T)), "gun": int(len(gd)), "ay": int(len(am)), "net_bp": bp(T.net.mean()), "t_ay": round(t, 2) if np.isfinite(t) else None,
            "t_gun": round(tg, 2) if np.isfinite(tg) else None, "ay_arti": f"{int((am > 0).sum())}/{len(am)}",
            "isabet": round(float((T.net > 0).mean()) * 100, 1), "y1_bp": bp(am.iloc[:h].mean()) if h else None, "y2_bp": bp(am.iloc[h:].mean()),
            "stres_bp": bp(T.net20.mean()), "xu30_bp": bp(T.xuf.mean()), "ham_bp": bp(T.ham.mean()),
            "top3": round(top3, 2) if top3 is not None else None,
            "yukari_bp": bp(rj.get("yukari", np.nan)), "asagi_bp": bp(rj.get("asagi", np.nan)),
            "mfe_bp": bp(T.mfe.mean()), "mae_bp": bp(T.mae.mean())}


# ------------------------------------------------------------------ kurallar (mekanizmali, egitimsiz)
def kural(Lp, ad, s=1.0):
    rk = lambda c: Lp.groupby(level=0)[c].rank(pct=True)
    if ad == "K1":   # yabanci 5g birikim ust dilim + perakende 5g satici + fiyat 20 MA ustu -> AL
        m = (rk("yab_5") >= 1 - 0.2 * s) & (Lp.per_5 < 0) & (Lp.ma20 > 0); y = 1
    elif ad == "K2":  # perakende 5g alim ust dilim + yabanci satici + fiyat 20 MA alti -> SAT (dagitim)
        m = (rk("per_5") >= 1 - 0.2 * s) & (Lp.yab_5 < 0) & (Lp.ma20 < 0); y = -1
    else:            # K3: yabanci alici + 20 gun kirilim + hacim >= 1,5x -> AL
        m = (rk("yab_5") >= 1 - 0.4 * s) & (Lp.yab_5 > 0) & (Lp.kir20 > 0) & (Lp.hacim_or >= 1.5 * s); y = 1
    idx = Lp.index[m.fillna(False).values]
    return pd.Series(y, index=idx)


def pencere(T, a=None, b=None, kesif=True):
    if kesif:
        return T[(T.index.get_level_values(0) <= KESIF_SON) & (T.cik <= KESIF_SON)]
    return T[T.index.get_level_values(0) >= KASA_BAS]


def kapi(o, deneme, plato=None):
    g = {"G1": True}
    g["G2"] = o.get("net_bp") is not None and o["net_bp"] + MAL * 1e4 > 0   # brut evren fazlasi > 0 (rastgele k = evren ort.)
    g["G3"] = (o.get("t_ay") or 0) >= kapi_t(deneme) and o["n"] >= 30 and o.get("ay", 0) >= 12
    g["G4"] = o.get("net_bp", -1) > 0 and o.get("stres_bp", -1) >= 0
    g["G5"] = True
    g["G6"] = (o.get("y1_bp") or -1) > 0 and (o.get("y2_bp") or -1) > 0 and o.get("top3") is not None and o["top3"] < 0.5
    g["G8"] = plato
    return g


# ------------------------------------------------------------------ ana
def calis():
    Lp = panel(); oz = ozellikler(Lp); Xr = siralar(Lp, oz)
    print(f"panel {len(Lp)} hisse-gun, {Lp.index.get_level_values(1).nunique()} hisse, {Lp.ay.min()}..{Lp.ay.max()}, ozellik {len(oz)}")
    aday = []; skorlar = {}; katsayi = {}
    for yontem in ("ridge", "ic"):
        for N in UFUK:
            sk, w, sg = wf_skor(Lp, Xr, N, yontem); skorlar[(yontem, N)] = sk
            if yontem == "ridge" and N == 5: katsayi = {"w": {c: round(float(v), 4) for c, v in zip(oz, w)}, "isaret": {c: round(float(v), 2) for c, v in zip(oz, sg)}}
            for k in KS:
                for yon in ("L", "S", "LS"):
                    T = islemler(Lp, ust_alt(Lp, sk, N, k, yon), N)
                    aday.append({"ad": f"{yontem}_T{N}_k{k}_{yon}", "tip": "model", "yontem": yontem, "N": N, "k": k, "yon": yon,
                                 **ozet(pencere(T))})
    for ad in ("K1", "K2", "K3"):
        for N in UFUK:
            T = islemler(Lp, kural(Lp, ad), N)
            aday.append({"ad": f"{ad}_T{N}", "tip": "kural", "kural": ad, "N": N, **ozet(pencere(T))})
    # tek etken tani (T+5, kesif, gunluk sira IC, ay kumeli t) -> deneme sayacina girer
    y5 = Lp.groupby(level=0)["fz5"].rank(pct=True) - 0.5
    ks = (Lp.index.get_level_values(0) <= KESIF_SON) & (Lp.cik5 <= KESIF_SON).values & y5.notna().values
    ic = {}
    Z = Xr[ks].copy(); Z["y"] = y5[ks]
    gic = Z.groupby(level=0).apply(lambda d: d[oz].corrwith(d.y))
    gic["ay"] = gic.index.to_period("M"); aic = gic.groupby("ay")[oz].mean()
    for c in oz:
        s = aic[c].dropna()
        ic[c] = {"ic": round(float(gic[c].mean()), 4), "t_ay": round(float(s.mean() / (s.std(ddof=1) / math.sqrt(len(s)))), 2) if len(s) > 2 else None}
    deneme = len(aday) + len(oz)
    kt = kapi_t(deneme)
    for a in aday: a["kapi"] = kapi(a, deneme)
    gecen = [a for a in aday if a["n"] >= 3 and all(a["kapi"][g] for g in ("G2", "G3", "G4", "G6"))]
    secim = max(gecen, key=lambda a: a["t_ay"]) if gecen else None
    plato = None; kasa = None; hukum = "RED"
    if secim:
        kom = []
        if secim["tip"] == "model":
            for kk in sorted({max(1, secim["k"] - 1), secim["k"] + 1}):
                kom.append(ozet(pencere(islemler(Lp, ust_alt(Lp, skorlar[(secim["yontem"], secim["N"])], secim["N"], kk, secim["yon"]), secim["N"]))))
            if secim["yontem"] == "ridge":
                for af in (ALFA * 0.75, ALFA * 1.25):
                    sk2, _, _ = wf_skor(Lp, Xr, secim["N"], "ridge", af)
                    kom.append(ozet(pencere(islemler(Lp, ust_alt(Lp, sk2, secim["N"], secim["k"], secim["yon"]), secim["N"]))))
        else:
            for s in (0.75, 1.25):
                kom.append(ozet(pencere(islemler(Lp, kural(Lp, secim["kural"], s), secim["N"]))))
        deneme += len(kom); kt = kapi_t(deneme)
        plato = all(c.get("net_bp", -1) > 0 for c in kom)
        secim["kapi"] = kapi(secim, deneme, plato); secim["plato_komsu"] = kom
        if all(secim["kapi"].values()):
            # KASA: tek bakis. On kayitli olcut: net(10bp) > 0 ve stres(20bp) >= 0 -> ILERI_TEST, aksi RED
            if secim["tip"] == "model":
                T = islemler(Lp, ust_alt(Lp, skorlar[(secim["yontem"], secim["N"])], secim["N"], secim["k"], secim["yon"]), secim["N"])
            else:
                T = islemler(Lp, kural(Lp, secim["kural"]), secim["N"])
            kasa = ozet(pencere(T, kesif=False))
            hukum = "ILERI_TEST" if kasa.get("net_bp", -1) > 0 and kasa.get("stres_bp", -1) >= 0 else "RED"
    # otopsi: en iyi t'li model adayi (secim yoksa da) - kazanan/kaybeden ortak ozellik
    ref = secim or max([a for a in aday if a.get("t_ay") is not None], key=lambda a: a["t_ay"])
    if ref["tip"] == "model":
        sec = ust_alt(Lp, skorlar[(ref["yontem"], ref["N"])], ref["N"], ref["k"], ref["yon"])
    else:
        sec = kural(Lp, ref["kural"])
    T = pencere(islemler(Lp, sec, ref["N"]))
    T["net"] = T.yon * T.fz - MAL
    R = Xr.loc[T.index]
    kaz, kay = R[(T.net > 0).values], R[(T.net <= 0).values]
    fark = (kaz.mean() - kay.mean()).sort_values()
    otopsi = {"ref": ref["ad"], "kazanan_n": int(len(kaz)), "kaybeden_n": int(len(kay)),
              "kazanan_lehine": {c: round(float(v), 3) for c, v in fark.tail(5).items()},
              "kaybeden_lehine": {c: round(float(v), 3) for c, v in fark.head(5).items()},
              "mfe_kaz_bp": round(float(np.where(T.yon > 0, T.up, T.dn)[(T.net > 0).values].mean()) * 1e4, 1),
              "mae_kay_bp": round(float(np.where(T.yon > 0, T.dn, T.up)[(T.net <= 0).values].mean()) * 1e4, 1),
              "rejim": T.groupby("rejim").net.agg(["count", "mean"]).round(5).to_dict()}
    son = Lp.index.get_level_values(0).max()
    sonuc = {"tarih_uretim": pd.Timestamp.now().isoformat(timespec="minutes"), "deneme": deneme, "kapi_t": round(kt, 3),
             "panel": {"satir": int(len(Lp)), "hisse": int(Lp.index.get_level_values(1).nunique()), "ilk": str(Lp.index.get_level_values(0).min().date()), "son": str(son.date())},
             "adaylar": aday, "secim": secim["ad"] if secim else None, "plato": plato, "kasa": kasa, "hukum": hukum,
             "tek_etken_ic_T5": ic, "ridge_T5_katsayi": katsayi, "otopsi": otopsi,
             "canli": {"aday": ({k: secim[k] for k in ("tip", "yontem", "N", "k", "yon", "kural") if k in secim} if secim else
                                {"tip": "model", "yontem": "ridge", "N": 5, "k": 5, "yon": "LS"}), "etiket": "AL/SAT" if hukum == "ILERI_TEST" else "izleme"}}
    CIKTI.write_text(json.dumps(sonuc, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    rapor(sonuc)
    return sonuc


def rapor(S):
    L = ["# F4 RAPOR - gun sonu AKD + gunluk teknik (03.12.2026, `araclar/sinyal_f4.py`)", "",
         f"Panel {S['panel']['satir']} hisse-gun, {S['panel']['hisse']} hisse, {S['panel']['ilk']}..{S['panel']['son']}. Giris d+1 ACILIS, cikis d+N kapanis; 10 bp (stres 20 bp).",
         f"Deneme **{S['deneme']}** (aday {len(S['adaylar'])} + tek etken tanisi + plato) -> kapi t >= {S['kapi_t']}. Net = esit agirlikli 52 hisse EVREN fazlasi - maliyet (ayni acilis->kapanis); t_ay = ay kumeli. XU30* = XU030 bazli (bilgi; XU030 1H acilisi onceki kapanis oldugundan kisalari ~20 bp sisirir).", "",
         "| aday | n | ay | net bp | t_ay | t_gun | ay+ | isabet | y1/y2 | stres | XU30* | ham | ilk3 | yukari/asagi | G2 G3 G4 G6 |", "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for a in sorted(S["adaylar"], key=lambda a: -(a.get("t_ay") or -99)):
        if a["n"] < 3: L.append(f"| {a['ad']} | {a['n']} | | | | | | | | | | | | | |"); continue
        g = a["kapi"]; ok = " ".join("✓" if g[x] else "✗" for x in ("G2", "G3", "G4", "G6"))
        L.append(f"| {a['ad']} | {a['n']} | {a['ay']} | {a['net_bp']:+.1f} | {a['t_ay']} | {a['t_gun']} | {a['ay_arti']} | {a['isabet']} | {a['y1_bp']}/{a['y2_bp']} | {a['stres_bp']:+.1f} | {a['xu30_bp']:+.1f} | {a['ham_bp']:+.1f} | {a['top3']} | {a['yukari_bp']}/{a['asagi_bp']} | {ok} |")
    L += ["", f"**Secim (kasaya giden tek aday):** {S['secim'] or 'yok - kesifte G2-G6 gecen aday yok, kasa ACILMADI (mühür korunur)'} · plato {S['plato']}",
          f"**Kasa (2026-09-01->):** {json.dumps(S['kasa'], ensure_ascii=False) if S['kasa'] else 'acilmadi'}", "",
          "## Tek etken (T+5, kesif, gunluk sira IC, ay kumeli t) - en guclu 10", "| etken | IC | t_ay |", "|---|---|---|"]
    for c, v in sorted(S["tek_etken_ic_T5"].items(), key=lambda kv: -abs(kv[1]["t_ay"] or 0))[:10]:
        L.append(f"| {c} | {v['ic']:+.4f} | {v['t_ay']} |")
    w = S["ridge_T5_katsayi"]
    if w:
        top = sorted(w["w"].items(), key=lambda kv: -abs(kv[1]))[:8]
        L += ["", "Ridge T+5 ortalama katsayi (isaret kararliligi): " + " · ".join(f"{c} {v:+.4f} ({w['isaret'][c]:+.2f})" for c, v in top)]
    o = S["otopsi"]
    L += ["", f"## Otopsi ({o['ref']}; kazanan {o['kazanan_n']} / kaybeden {o['kaybeden_n']})",
          "Kazanan lehine (sira farki): " + ", ".join(f"{k} {v:+.3f}" for k, v in o["kazanan_lehine"].items()),
          "Kaybeden lehine: " + ", ".join(f"{k} {v:+.3f}" for k, v in o["kaybeden_lehine"].items()),
          f"Kazanan ort. MFE {o['mfe_kaz_bp']} bp · kaybeden ort. MAE {o['mae_kay_bp']} bp · rejim {json.dumps(o['rejim'])}", "",
          ACIKLAMA,
          f"**Hüküm: {S['hukum']}** - gun sonu AKD + gunluk teknik birlesimi 10 bp sonrasi kapiyi gecmedi (en iyi t_ay < kapi t, ilk3 >= %50); canli etiket: {S['canli']['etiket']}.", "", "Eğitim amaçlıdır, yatırım tavsiyesi değildir."]
    RAPOR.write_text("\n".join(L) + "\n", encoding="utf-8")


ACIKLAMA = """## Varsayimlar, duzeltme, kasa aciklamasi (03.12 kosusu)
- **G1:** ozellik d kapanisinda bilinen (AKD 18:10 sonrasi) -> giris d+1 ACILIS (1H ilk mum), cikis d+N kapanis. 17:55 anlik AKD'yle kapanis girisi TEST EDILMEDI.
- **Hayatta kalma:** evren bugunku 52 hisse (akd_geri_2511.csv); gecmis XU030 uyeleri degil -> sonuclar iyimser olabilir.
- **Gruplar:** yabanci = veri setinde yalniz MLB + HSY (baktim: 63 kurum kodu; BOF/DEU/JPM/CIY yok). Perakende = MDS GRM IYM IYF SKY KVY TKY GNI.
- **XU030 acilis kaymasi (yeni bulgu):** XU030 1H ilk mum acilisi = onceki kapanis (gunlerin %99'u |gap|<1 bp); hisseler ort. +19..+23 bp gap'li acar
  (THYAO/AKBNK/ASELS) -> "XU030 fazlasi" T+1'de evren ortalamasi -19 bp, kisalari ~20 bp SISIRIR, uzunlari ezer. Ana olcu bu yuzden esit agirlikli evren fazlasi.
  Hipotez: KARAR_KARTI'ndaki "Is %5-10 -> evrene -76, XU030'a -98" arasindaki ~22 bp fark bu kaymadir; XU030 bazli diger olculer de kontrol edilmeli.
- **Kasa durust notu:** ilk kosu hatali olcuyle (XU030 fazlasi) ic_T1_k3_S'yi sectı (t_ay 6,3) ve kasaya BIR KEZ bakti: evren net -15,8 bp, XU030* -9,5 bp,
  n 195, 4 ay, ay+ 1/4 -> o aday kasada da coker. Duzeltilmis olcuyle kapiyi gecen aday yok; kasa yeniden acilmadi. F4 kasasi "bir kez goruldu" sayilmali.

## Otopsi ozeti
- Taşıyan etkenler (tek etken T+5 IC, ay kumeli t): AKM_5 +2,60 · MLB_1 +2,58 · yab_1 +2,55 · mlb_5 (BofA >=%5) +2,35 · yog_sat +2,13 -> yabanci/Ak ALIMI 5 gunde evrenin onunde
  (bilinen BofA >=%5 ile ayni yon) ama hicbiri t>=3 degil; ridge/IC birlesimi bunu buyutmuyor (ridge_T5_k5_LS +11,4 bp, t 0,63, y2 ~0).
- Bilinen Is dozu (iym_doz) bu orneklemde zayif: t -1,45 (ayni yon). Perakende/kurum catismasi (per_kur) t -0,43.
- En iyi aday ic_T1_k3_S (kisa-yalniz, T+1): kaybedenlerde yabanci/MLB 1 gun ALIMI ve YKR 5 gun alimi yuksek (yabanciya karsi aciga satis sikisir);
  kazananlarda Ak alimi + yuksek hacim. Ort. MFE ~230 bp / MAE ~234 bp: kenar (+10,8 bp) gurultunun %5'i; kar ilk 3 hissede %61.
- Uzun taraf beta: ridge_T5_k5_L ham +46,6 bp ama evren fazlasi +3,1 bp. Mekanizmali kurallar K1-K3 hepsi <= 0 (t -0,9..+0,15).
"""

# ------------------------------------------------------------------ canli
def gun_sonu_sinyal(tarih, cfg=None):
    """O gunun AKD'si + mumu ile AL/SAT listesi (giris ertesi acilis). Veri yoksa bos. Etiket ILERI_TEST degilse 'izleme'."""
    try:
        Lp = panel()
    except Exception as e:
        return {"tarih": str(tarih), "AL": [], "SAT": [], "not": f"veri yok: {e}"}
    t = pd.Timestamp(tarih).normalize()
    if t not in Lp.index.get_level_values(0):
        return {"tarih": str(t.date()), "AL": [], "SAT": [], "not": "o gun AKD/mum yok"}
    etiket = "izleme"
    if cfg is None:
        cfg = {"tip": "model", "yontem": "ridge", "N": 5, "k": 5, "yon": "LS"}
        if CIKTI.exists():
            j = json.loads(CIKTI.read_text(encoding="utf-8")); cfg = j["canli"]["aday"]; etiket = j["canli"]["etiket"]
    gun = Lp.xs(t, level=0, drop_level=False)
    if cfg["tip"] == "kural":
        s = kural(Lp.loc[[t]], cfg["kural"])
        al = [h for (_, h), y in s.items() if y > 0]; sat = [h for (_, h), y in s.items() if y < 0]
    else:
        oz = ozellikler(Lp); Xr = siralar(Lp, oz); N = cfg["N"]
        y = Lp.groupby(level=0)[f"fz{N}"].rank(pct=True) - 0.5
        tr = (Lp[f"cik{N}"] <= t).values & y.notna().values
        A, b = Xr.values[tr], y.values[tr]
        w = (np.linalg.solve(A.T @ A + ALFA * len(A) * np.eye(A.shape[1]), A.T @ b) if cfg["yontem"] == "ridge"
             else (A * b[:, None]).mean(0) / (A.std(0) * b.std() + 1e-12))
        sk = pd.Series(Xr.loc[gun.index].values @ w, index=gun.index.get_level_values(1)).sort_values(ascending=False)
        al = list(sk.index[:cfg["k"]]) if cfg["yon"] in ("L", "LS") else []
        sat = list(sk.index[::-1][:cfg["k"]]) if cfg["yon"] in ("S", "LS") else []
    return {"tarih": str(t.date()), "AL": al, "SAT": sat, "ufuk": f"T+{cfg['N']}", "giris": "ertesi gun acilis", "etiket": etiket}


if __name__ == "__main__":
    S = calis()
    print("deneme", S["deneme"], "kapi_t", S["kapi_t"], "secim", S["secim"], "plato", S["plato"], "hukum", S["hukum"])
    for a in sorted(S["adaylar"], key=lambda a: -(a.get("t_ay") or -99))[:12]:
        print(a["ad"], a["n"], a.get("ay"), a.get("net_bp"), a.get("t_ay"), a.get("y1_bp"), a.get("y2_bp"), a.get("stres_bp"), a.get("xu30_bp"), a.get("top3"))
    print("kasa", S["kasa"])
    print("son gun sinyali", gun_sonu_sinyal(S["panel"]["son"]))
