"""F3 meta skor (03.12.2026, ON_KAYIT aile F3): akis + teknik + alarm etkenleri yuruyen-ileri tek skorda.
Ust dilim -> AL, alt dilim -> SAT; 10 bp maliyet sonrasi AL-yalniz / SAT-yalniz / uzun-kisa ayri olculur.

Gelecegi gormez (G1):
- karar m'de ozellikler yalniz <=m (sinyal_lab.teknik/akis; alarm 'an' <= m), giris m+1 dk fiyati, cikis min(18:00, m+1+ufuk).
- gun d'nin modeli yalniz d'den ONCEKI gunlerle egitilir (standardizasyon, IC isareti, yuzdelik tablosu, esik dahil).
- esik: egitim gunlerinin skor dagiliminin ust/alt %p'si (gunun kendi dagilimi KULLANILMAZ: gunun ilerisini gorur).
Kasa 26.11-02.12 muhurlu: yalniz kesifte secilen TEK aday icin, en sonda bir kez hesaplanir.
Calistirma: python sinyal_f3.py  (ilk kosu ozellik tablosunu kurar ~3-4 dk; sonra onbellekten).
"""
from __future__ import annotations

import datetime as dt
import json
import math
import sys
from pathlib import Path

import warnings

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sinyal_lab as L  # noqa: E402

warnings.filterwarnings("ignore", category=RuntimeWarning)

VERI = Path("C:/dev/akd30/veri")
ONB = VERI / "_onbellek" / "sinyal_f3_oz.pkl"
CIKTI = VERI / "sinyal_f3.json"
MODEL = VERI / "sinyal_f3_model.json"
RAPOR = Path("C:/dev/_notlar/akd30/sinyal_0312/F3_RAPOR.md")
KESIF0, KASA0 = "2026-11-03", "2026-11-26"
IZGARA = range(630, 1051, 5)          # 10:30-17:30, 5 dk
MIN_EGITIM, LAM, CD, REP, SEED = 6, 0.5, 60, 300, 3122026
UFUK = {"30": 30, "60": 60, "k": "kapanis"}
KIRP = {"30": 150.0, "60": 200.0, "k": 400.0}
PLIST = (0.0375, 0.05, 0.0625, 0.075, 0.10, 0.125)

TEK = ["r_acilis", "rs_acilis", "r5", "r15", "r30", "r60", "rs5", "rs15", "rs30", "rs60", "vwap_bp", "konum", "orb",
       "ema5", "ema15", "rsi5", "rsi15", "rvol15", "oyn1", "bosluk", "og_ust_bp", "og_alt_bp"]
AKIS_W = (5, 15, 30)
TIPGRUP = {"ta_akd": "ta", "ta": "ta", "satis_alisa": "donus", "alis_satisa": "donus", "piyasa_donusu": "piyasa",
           "ani_alis": "ani", "ani_satis": "ani", "ayrisma": "ayrisma", "faz_degisimi": "faz"}
AL_GRUP = ["ta", "donus", "piyasa", "ani", "ayrisma", "faz"]
OZ = TEK + [f"{a}{w}" for w in AKIS_W for a in ("yab", "mlb", "netsay", "baspay")] + \
    ["al_tum", "al_yuksek", "al_gun"] + [f"al_{g}" for g in AL_GRUP]


# ---------------------------------------------------------------- ozellikler
def alarm_index(A=None) -> dict:
    idx: dict = {}
    for a in (A if A is not None else L.alarmlar()):
        idx.setdefault((a["hs"], a["gun"]), []).append((a["m"], a["yon"], TIPGRUP.get(a["tip"], "diger"), a["onem"]))
    return idx


def alarm_oz(lst, m: int) -> dict:
    """Son 30 dk (m-30, m] ayni hissede alarm yonu toplami, tip grubu bazinda + gun ici toplam (an <= m)."""
    o = {f"al_{g}": 0.0 for g in AL_GRUP}
    o.update(al_tum=0.0, al_yuksek=0.0, al_gun=0.0)
    for am, y, g, on in lst:
        if am > m:
            continue
        o["al_gun"] += y
        if am > m - 30:
            o["al_tum"] += y
            if g in AL_GRUP:
                o[f"al_{g}"] += y
            if on == "yuksek":
                o["al_yuksek"] += y
    return o


def oz_satir(sd: dict, m: int, al_lst) -> dict | None:
    t = L.teknik(sd, m)
    if not t:
        return None
    a = L.akis(sd, m, AKIS_W)
    o = {k: float(t.get(k, np.nan)) for k in TEK}
    for w in AKIS_W:
        o[f"yab{w}"] = a.get(f"yab{w}", np.nan)
        o[f"mlb{w}"] = a.get(f"mlb{w}", np.nan)
        o[f"netsay{w}"] = (a[f"alici{w}"] - a[f"satici{w}"]) if f"alici{w}" in a else np.nan
        o[f"baspay{w}"] = a.get(f"bas{w}_pay", np.nan)
    o.update(alarm_oz(al_lst, m))
    return o


def hedef(sd: dict, m: int) -> dict | None:
    """islem() ile ayni tanim (stopsuz): giris P[m+1], cikis P[min(18:00, m+1+h)] (ffill'li); ham ve XU030 fazlasi bp."""
    P, X = sd["P"], sd["X"]
    if m + 1 > L.SON_GIRIS:
        return None
    e, xe = P[m + 1], X[m + 1]
    if np.isnan(e) or e <= 0:
        return None
    o = {}
    for ad, h in UFUK.items():
        j = L.KAPANIS if isinstance(h, str) else min(L.KAPANIS, m + 1 + h)
        q = P[j]
        xq = X[j] if not np.isnan(X[j]) else xe
        ham = 1e4 * (q / e - 1)
        o[f"h{ad}"] = ham
        o[f"f{ad}"] = ham - (1e4 * (xq / xe - 1) if xe else 0.0)
    return o


def tablo() -> pd.DataFrame:
    if ONB.exists():
        return pd.read_pickle(ONB)
    P, AI, rows = L.panel(), alarm_index(), []
    for (hs, gun), sd in P.items():
        al = AI.get((hs, gun), [])
        X = sd["X"]
        xg = 1e4 * (X[L.KAPANIS] / X[L.ACILIS] - 1) if X[L.ACILIS] == X[L.ACILIS] and X[L.ACILIS] else np.nan
        for m in IZGARA:
            o = oz_satir(sd, m, al)
            h = hedef(sd, m) if o else None
            if not h:
                continue
            o.update(h)
            o.update(hs=hs, gun=gun, m=m, xgun=xg)   # xgun yalniz otopsi (rejim) icin, ozellik DEGIL
            rows.append(o)
    df = pd.DataFrame(rows).replace([np.inf, -np.inf], np.nan)
    ONB.parent.mkdir(parents=True, exist_ok=True)
    df.to_pickle(ONB)
    return df


# ---------------------------------------------------------------- modeller (numpy)
def gunluk_ic(df: pd.DataFrame, hz: str) -> pd.DataFrame:
    """Gun bazinda Spearman IC (o gunun tum hisse x zaman noktalari), satir=gun, sutun=ozellik."""
    out = {}
    for g, d in df.groupby("gun"):
        R = d[OZ + [f"f{hz}"]].rank()
        out[g] = R[OZ].corrwith(R[f"f{hz}"])
    return pd.DataFrame(out).T.sort_index()


def fit(tip: str, tr: pd.DataFrame, hz: str, icg: pd.DataFrame | None = None, lam: float = LAM) -> dict:
    Xr = tr[OZ].to_numpy(float)
    if tip == "ridge":
        mu = np.nan_to_num(np.nanmean(Xr, 0))
        sdv = np.nan_to_num(np.nanstd(Xr, 0))
        sdv[~(sdv > 0)] = 1.0
        Z = np.clip(np.nan_to_num((Xr - mu) / sdv), -5, 5)
        y = np.clip(tr[f"f{hz}"].to_numpy(float), -KIRP[hz], KIRP[hz])
        ok = ~np.isnan(y)
        Z, y = Z[ok], y[ok]
        yb = float(y.mean())
        w = np.linalg.solve(Z.T @ Z + lam * len(Z) * np.eye(Z.shape[1]), Z.T @ (y - yb))
        return {"tip": "ridge", "hz": hz, "lam": lam, "mu": mu, "sd": sdv, "w": w, "b": yb}
    gun_tr = sorted(tr["gun"].unique())
    sgn = np.sign(np.nan_to_num(icg.loc[gun_tr, OZ].mean().to_numpy(float)))
    q = np.full((101, len(OZ)), np.nan)
    for j in range(len(OZ)):
        c = Xr[:, j][~np.isnan(Xr[:, j])]
        if len(c):
            q[:, j] = np.quantile(c, np.linspace(0, 1, 101))
    return {"tip": "sira", "hz": hz, "isaret": sgn, "q": q}


def puan(M: dict, Xr: np.ndarray) -> np.ndarray:
    if M["tip"] == "ridge":
        Z = np.clip(np.nan_to_num((Xr - M["mu"]) / M["sd"]), -5, 5)
        return Z @ M["w"] + M["b"]
    pc = np.zeros_like(Xr)
    for j in range(Xr.shape[1]):
        qj = M["q"][:, j]
        if np.isnan(qj).any() or M["isaret"][j] == 0:
            continue
        x = Xr[:, j]
        r = (np.searchsorted(qj, x, "left") + np.searchsorted(qj, x, "right")) / 2 / 101 - 0.5   # orta sira (esitlik)
        r[np.isnan(x)] = 0.0
        pc[:, j] = r * M["isaret"][j]
    k = max(1, int((M["isaret"] != 0).sum()))
    return pc.sum(1) / k


def wf(df: pd.DataFrame, tip: str, hz: str, test_gun, icg=None, lam: float = LAM) -> dict:
    """Yuruyen-ileri: gun d -> egitim gun < d (>= MIN_EGITIM gun). Esikler egitim skor dagilimindan."""
    res = {}
    for d in test_gun:
        tr = df[df["gun"] < d]
        if tr["gun"].nunique() < MIN_EGITIM:
            continue
        M = fit(tip, tr, hz, icg, lam)
        te = df[df["gun"] == d]
        s_tr = puan(M, tr[OZ].to_numpy(float))
        res[d] = {"idx": te.index.to_numpy(), "s": puan(M, te[OZ].to_numpy(float)), "M": M,
                  "q": {round(p, 4): (float(np.quantile(s_tr, 1 - p)), float(np.quantile(s_tr, p))) for p in PLIST}}
    return res


# ---------------------------------------------------------------- sinyal + olcu
def secim(df: pd.DataFrame, W: dict, hz: str, p: float, yonler=(1, -1), filtre: bool = False, cd: int = CD) -> list:
    tr = []
    for d, r in W.items():
        te = df.loc[r["idx"]]
        s = r["s"]
        hi, lo = r["q"][round(p, 4)]
        for yon in yonler:
            mask = (s >= hi) if yon == 1 else (s <= lo)
            if filtre:
                mask &= te["ema15"].to_numpy() == yon
            c = te[mask].assign(skor_=s[mask]).sort_values(["hs", "m"])
            son: dict = {}
            for row in c.itertuples():
                if row.hs in son and row.m - son[row.hs] < cd:
                    continue
                son[row.hs] = row.m
                tr.append({"gun": d, "hs": row.hs, "m": int(row.m), "yon": yon, "skor": float(row.skor_), "i": row.Index,
                           "brut_bp": yon * getattr(row, f"h{hz}"), "fazla_bp": yon * getattr(row, f"f{hz}")})
    return tr


def havuz(df: pd.DataFrame, hz: str) -> dict:
    return {g: d[f"h{hz}"].to_numpy(float) for g, d in df.groupby("gun")}


def rastgele(trades: list, hv: dict, rng) -> dict:
    """Ayni gun, ayni yon, ayni sayida rastgele izgara noktasi (REP tekrar) -> ortalama net dagilimi."""
    if not trades:
        return {}
    say: dict = {}
    for t in trades:
        say[(t["gun"], t["yon"])] = say.get((t["gun"], t["yon"]), 0) + 1
    top = np.zeros(REP)
    for (g, yon), k in say.items():
        a = hv[g]
        top += (yon * a[rng.integers(0, len(a), size=(REP, k))]).sum(1)
    rnet = top / len(trades) - L.MALIYET
    gercek = float(np.mean([t["brut_bp"] for t in trades])) - L.MALIYET
    return {"rast_net": round(float(rnet.mean()), 1), "fark": round(gercek - float(rnet.mean()), 1),
            "p_rast": round(float((rnet >= gercek).mean()), 3)}


def yogun(trades: list) -> float | None:
    by: dict = {}
    for t in trades:
        by[t["hs"]] = by.get(t["hs"], 0.0) + t["brut_bp"] - L.MALIYET
    tot = sum(by.values())
    if tot <= 0:
        return None
    return round(sum(sorted(by.values(), reverse=True)[:3]) / tot, 2)


def olc(trades: list, hv: dict, rng) -> dict:
    o = L.ozet(trades, "brut_bp")
    o["fazla"] = L.ozet(trades, "fazla_bp")
    o.update(rastgele(trades, hv, rng))
    o["ilk3_pay"] = yogun(trades)
    return o


def ic_seri(df: pd.DataFrame, W: dict, hz: str) -> dict:
    ic = {}
    for d, r in W.items():
        te = df.loc[r["idx"]]
        ic[d] = round(float(pd.Series(r["s"]).rank().corr(te[f"f{hz}"].reset_index(drop=True).rank())), 4)
    v = list(ic.values())
    t = float(np.mean(v) / (np.std(v, ddof=1) / math.sqrt(len(v)))) if len(v) > 2 and np.std(v) > 0 else float("nan")
    return {"gun": ic, "ort": round(float(np.mean(v)), 4) if v else None, "t": round(t, 2)}


def kapi(o: dict, deneme: int, plato_ok: bool | None) -> dict:
    g = {"G1": True}
    g["G2"] = bool(o.get("fark", -1) > 0 and o.get("p_rast", 1) < 0.05)
    g["G3"] = bool((o.get("t_gun") or 0) >= L.kapi_t(deneme) and o.get("n", 0) >= 30 and o.get("gun", 0) >= 10)
    g["G4"] = bool((o.get("net_bp") or -1) > 0 and (o.get("stres_bp") or -1) >= 0)
    g["G5"] = True
    f = o.get("fazla", {})
    g["G6"] = bool((o.get("y1") or -1) > 0 and (o.get("y2") or -1) > 0 and o.get("ilk3_pay") is not None
                   and o["ilk3_pay"] < 0.5 and (f.get("net_bp") or -1) > 0)
    g["G8"] = plato_ok
    return g


# ---------------------------------------------------------------- canli kullanim
def _ser(M: dict) -> dict:
    return {k: (v.tolist() if isinstance(v, np.ndarray) else v) for k, v in M.items()}


def _deser(M: dict) -> dict:
    return {k: (np.asarray(v, dtype=float) if isinstance(v, list) else v) for k, v in M.items()}


def skor(sd: dict, m: int, model: dict, alarm_listesi: list | None = None, hal: str = "son") -> dict:
    """Canli: karar ani m'de skor + yon (esik ustu AL +1, alti SAT -1, arasi 0). model = sinyal_f3_model.json icerigi.
    alarm_listesi: sinyal_lab.alarmlar() bicimi (verilmezse arsivden; canlida o gunun alarmlari verilmeli)."""
    A = alarm_listesi if alarm_listesi is not None else [a for a in L.alarmlar() if a["gun"] == sd["gun"]]
    al = alarm_index(A).get((sd["hs"], sd["gun"]), [])
    o = oz_satir(sd, m, al)
    if o is None:
        return {"skor": None, "yon": 0}
    blk = model[hal]
    M = _deser(blk["model"])
    s = float(puan(M, np.array([[o[k] for k in model["ozellikler"]]], dtype=float))[0])
    yon = 1 if s >= blk["esik_al"] else (-1 if s <= blk["esik_sat"] else 0)
    if (model.get("yan") == "AL" and yon == -1) or (model.get("yan") == "SAT" and yon == 1):
        yon = 0                                                  # aday yalniz tek yonde olculdu
    if model.get("filtre_ema15") and yon and o["ema15"] != yon:
        yon = 0
    return {"skor": s, "yon": yon, "etiket": model.get("etiket", "izleme"), "ufuk": model["ufuk"]}


# ---------------------------------------------------------------- ana akis
def main():
    t0 = dt.datetime.now()
    df = tablo().reset_index(drop=True)
    gunler = sorted(df["gun"].unique())
    kesif = [g for g in gunler if KESIF0 <= g < KASA0]
    kasa = [g for g in gunler if g >= KASA0]
    dk = df[df["gun"] < KASA0]                                   # kasa gunleri kesifte hic gorulmez
    rng = np.random.default_rng(SEED)
    ICG = {hz: gunluk_ic(dk, hz) for hz in UFUK}
    hv = havuz(df, "30"), havuz(df, "60"), havuz(df, "k")
    HV = dict(zip(UFUK, hv))
    sonuc, Wk, ics = [], {}, {}
    for tip in ("ridge", "sira"):
        for hz in UFUK:
            W = wf(dk, tip, hz, kesif, ICG[hz])
            Wk[(tip, hz)] = W
            ics[f"{tip}_{hz}"] = ic_seri(dk, W, hz)
            for p in (0.05, 0.10):
                for filt in (False, True):
                    al = secim(dk, W, hz, p, (1,), filt)
                    sat = secim(dk, W, hz, p, (-1,), filt)
                    for yan, tr in (("AL", al), ("SAT", sat), ("LS", al + sat)):
                        sonuc.append({"tip": tip, "hz": hz, "p": p, "filtre": filt, "yan": yan,
                                      **olc(tr, HV[hz], rng)})
    deneme = len(sonuc)
    test_gun = sorted(set().union(*[set(W) for W in Wk.values()]))
    ok = [r for r in sonuc if r.get("n", 0) >= 30 and r.get("gun", 0) >= 10 and r.get("t_gun") is not None]
    en = max(ok, key=lambda r: r["t_gun"])
    yon_of = {"AL": (1,), "SAT": (-1,), "LS": (1, -1)}[en["yan"]]

    # G8 plato: esik p, bekleme, lambda (ridge) +-%25
    pl = {}
    for ad, kw in (("p-25%", {"p": en["p"] * 0.75}), ("p+25%", {"p": en["p"] * 1.25}), ("cd45", {"cd": 45}),
                   ("cd75", {"cd": 75})):
        tr = secim(dk, Wk[(en["tip"], en["hz"])], en["hz"], kw.get("p", en["p"]), yon_of, en["filtre"],
                   kw.get("cd", CD))
        pl[ad] = L.ozet(tr).get("net_bp")
    if en["tip"] == "ridge":
        for ad, lam in (("lam-25%", LAM * 0.75), ("lam+25%", LAM * 1.25)):
            W2 = wf(dk, "ridge", en["hz"], kesif, ICG[en["hz"]], lam)
            pl[ad] = L.ozet(secim(dk, W2, en["hz"], en["p"], yon_of, en["filtre"])).get("net_bp")
    plato_ok = all(v is not None and np.sign(v) == np.sign(en["net_bp"]) for v in pl.values())
    kp = kapi(en, deneme, plato_ok)

    # en iyi adayin islemleri: islem() ile dogrulama + MAE/MFE + otopsi
    P = L.panel()
    tr_en = secim(dk, Wk[(en["tip"], en["hz"])], en["hz"], en["p"], yon_of, en["filtre"])
    fark_max = 0.0
    for t in tr_en:
        r = L.islem(P[(t["hs"], t["gun"])], t["m"], t["yon"], ufuk=UFUK[en["hz"]])
        fark_max = max(fark_max, abs(r["brut_bp"] - t["brut_bp"]))
        t["mae"], t["mfe"] = r["mae"], r["mfe"]
    otopsi = otopsi_yap(dk, tr_en)

    # ozellik tablosu: tek degiskenli gunluk IC (kesif, f60 ve en iyi ufuk) + ridge katsayi isaret kararliligi
    oz_t = []
    W_r = Wk[("ridge", en["hz"])]
    kats = np.array([W_r[d]["M"]["w"] for d in sorted(W_r)])
    son_w = fit("ridge", dk, en["hz"])["w"]
    sgn_s = fit("sira", dk, en["hz"], ICG[en["hz"]])["isaret"]
    for j, k in enumerate(OZ):
        row = {"oz": k}
        for hz in ("60", en["hz"]):
            v = ICG[hz].loc[kesif, k].dropna()
            row[f"ic{hz}"] = round(float(v.mean()), 4) if len(v) else None
            row[f"t{hz}"] = round(float(v.mean() / (v.std() / math.sqrt(len(v)))), 2) if len(v) > 2 and v.std() > 0 else None
            row[f"arti{hz}"] = f"{int((v > 0).sum())}/{len(v)}"
        row["ridge_w"] = round(float(son_w[j]), 2)
        row["w_isaret_kararli"] = round(float((np.sign(kats[:, j]) == np.sign(son_w[j])).mean()), 2)
        row["sira_isaret"] = int(sgn_s[j])
        oz_t.append(row)
    oz_t.sort(key=lambda r: -abs(r.get(f"t{en['hz']}") or 0))

    # G7: muhurlu kasa, tek aday, tek bakis
    Wkasa = wf(df, en["tip"], en["hz"], kasa, gunluk_ic(df, en["hz"]))
    tr_k = secim(df, Wkasa, en["hz"], en["p"], yon_of, en["filtre"])
    kasa_o = olc(tr_k, HV[en["hz"]], rng)
    kasa_o["ic"] = ic_seri(df, Wkasa, en["hz"])
    # G7: kasada ayni G4 cubugu (net > 0 VE 20 bp stres >= 0). Ilk kodda yalniz net > 0 idi; kasa goruldukten sonra
    # G4 ile esitlendi (rapora yazildi): net +1,6 / stres -8,4 -> eski olcutle de "cokus" (kesif net 52,8'in %3'u).
    kp["G7"] = bool((kasa_o.get("net_bp") or -1) > 0 and (kasa_o.get("stres_bp") or -1) >= 0)
    kesif_gecti = all(kp[g] for g in ("G1", "G2", "G3", "G4", "G5", "G6", "G8"))
    if kesif_gecti and kp["G7"]:
        hukum = "ILERI_TEST"
    elif kesif_gecti:
        hukum = "RED (kasada coktu)"
    elif (en.get("net_bp") or -1) > 0 and (en.get("t_gun") or 0) >= 2:
        hukum = "BELIRSIZ"
    else:
        hukum = "RED"
    ilk_x = next((g for g in ("G1", "G2", "G3", "G4", "G5", "G6", "G7", "G8") if not kp[g]), None)

    # canli model: kasa oncesi (<26.11) ve son (tum gunler)
    mdl = {"surum": "F3-1", "olusturma": dt.datetime.now().isoformat(timespec="seconds"), "ozellikler": OZ,
           "tip": en["tip"], "ufuk": UFUK[en["hz"]], "p": en["p"], "yan": en["yan"], "filtre_ema15": en["filtre"],
           "bekleme_dk": CD, "hukum": hukum, "etiket": "AL/SAT" if hukum == "ILERI_TEST" else "izleme",
           "alarm_tipgrup": TIPGRUP, "not": "skor(sd, m, model) -> sinyal_f3.py; esik egitim skor dagiliminin ust/alt %p'si"}
    for hal, veri in (("kasa_oncesi", dk), ("son", df)):
        icg = gunluk_ic(veri, en["hz"]) if en["tip"] == "sira" else None
        M = fit(en["tip"], veri, en["hz"], icg)
        s = puan(M, veri[OZ].to_numpy(float))
        mdl[hal] = {"egitim_gun": [min(veri["gun"]), max(veri["gun"])], "model": _ser(M),
                    "esik_al": float(np.quantile(s, 1 - en["p"])), "esik_sat": float(np.quantile(s, en["p"]))}
    MODEL.write_text(json.dumps(mdl, ensure_ascii=False, indent=1), encoding="utf-8")

    out = {"olusturma": mdl["olusturma"], "izgara": {"nokta": len(df), "kesif_nokta": len(dk), "gunler": gunler,
           "test_gun_kesif": test_gun, "kasa": kasa}, "deneme": deneme, "kapi_t": L.kapi_t(deneme),
           "sonuclar": sonuc, "en_iyi": en, "plato": pl, "kapi": kp, "ilk_x": ilk_x, "kasa_sonuc": kasa_o,
           "ic": ics, "ozellik": oz_t, "otopsi": otopsi, "islem_dogrulama_max_fark_bp": round(fark_max, 4),
           "hukum": hukum, "sure_sn": (dt.datetime.now() - t0).seconds}
    CIKTI.write_text(json.dumps(out, ensure_ascii=False, indent=1, default=float), encoding="utf-8")
    rapor(out)
    print(f"nokta {len(df)} | deneme {deneme} | en iyi {en['tip']} {en['hz']} p{en['p']} filt{int(en['filtre'])} "
          f"{en['yan']}: n {en.get('n')} net {en.get('net_bp')} t {en.get('t_gun')} | kasa n {kasa_o.get('n')} "
          f"net {kasa_o.get('net_bp')} | ilk_x {ilk_x} | {hukum} | {out['sure_sn']} sn")


def otopsi_yap(dk: pd.DataFrame, tr: list) -> dict:
    if not tr:
        return {}
    T = pd.DataFrame(tr)
    T["net"] = T["brut_bp"] - L.MALIYET
    T["kazan"] = T["net"] > 0
    T["saat"] = T["m"] // 60
    T["xgun"] = dk.loc[T["i"], "xgun"].to_numpy()
    mu, sdv = dk[OZ].mean(), dk[OZ].std().replace(0, np.nan)
    Z = ((dk.loc[T["i"], OZ].reset_index(drop=True) - mu) / sdv)
    Z = Z.mul(T["yon"].to_numpy(), axis=0)                       # yonlu z: islem yonune gore
    fk = (Z[T["kazan"].to_numpy()].mean() - Z[~T["kazan"].to_numpy()].mean()).dropna()
    fk = fk.reindex(fk.abs().sort_values(ascending=False).index)[:8]

    def grp(col):
        return {str(k): {"n": int(len(v)), "net": round(float(v["net"].mean()), 1), "isabet": round(float(100 * v["kazan"].mean()))}
                for k, v in T.groupby(col)}
    T["rejim"] = np.where(T["xgun"] > 0, "XU30_yukari_gun", "XU30_asagi_gun")
    T["yon_ad"] = np.where(T["yon"] == 1, "AL", "SAT")
    return {"kazanan_n": int(T["kazan"].sum()), "kaybeden_n": int((~T["kazan"]).sum()),
            "yonlu_z_fark_kazanan_eksi_kaybeden": {k: round(float(v), 2) for k, v in fk.items()},
            "saat": grp("saat"),
            "rejim": {f"{a}|{b}": {"n": int(len(g)), "net": round(float(g["net"].mean()), 1),
                                   "isabet": round(float(100 * g["kazan"].mean()))}
                      for (a, b), g in T.groupby(["yon_ad", "rejim"])},
            "hisse_en": T.groupby("hs")["net"].sum().sort_values().round(0).iloc[[0, 1, 2, -3, -2, -1]].to_dict(),
            "mae_medyan": {"kazanan": round(float(T.loc[T.kazan, "mae"].median()), 1),
                           "kaybeden": round(float(T.loc[~T.kazan, "mae"].median()), 1)},
            "mfe_medyan": {"kazanan": round(float(T.loc[T.kazan, "mfe"].median()), 1),
                           "kaybeden": round(float(T.loc[~T.kazan, "mfe"].median()), 1)}}


# ---------------------------------------------------------------- rapor
def _tbl(rows: list, cols: list) -> str:
    s = "| " + " | ".join(cols) + " |\n|" + "---|" * len(cols) + "\n"
    for r in rows:
        s += "| " + " | ".join("" if r.get(c) is None else str(r.get(c)) for c in cols) + " |\n"
    return s


def rapor(o: dict) -> None:
    en, kp, ks = o["en_iyi"], o["kapi"], o["kasa_sonuc"]
    cols = ["tip", "hz", "p", "filtre", "yan", "n", "gun", "net_bp", "t_gun", "isabet", "pf", "y1", "y2", "stres_bp",
            "fazla_net", "rast_net", "fark", "p_rast", "ilk3_pay"]
    rows = [{**r, "fazla_net": r.get("fazla", {}).get("net_bp")} for r in o["sonuclar"]]
    model_k = []
    for tip in ("ridge", "sira"):
        for hz in UFUK:
            rr = [r for r in rows if r["tip"] == tip and r["hz"] == hz and r.get("net_bp") is not None]
            ic = o["ic"][f"{tip}_{hz}"]
            model_k.append({"model": tip, "ufuk": hz, "IC_ort": ic["ort"], "IC_t": ic["t"],
                            "en_iyi_net": max((r["net_bp"] for r in rr), default=None),
                            "ort_net": round(float(np.mean([r["net_bp"] for r in rr])), 1) if rr else None,
                            "t>=3": sum(1 for r in rr if (r.get("t_gun") or 0) >= 3)})
    kap = [{"kapi": g, "sonuc": {True: "✓", False: "✗", None: "-"}[kp.get(g)]} for g in
           ("G1", "G2", "G3", "G4", "G5", "G6", "G7", "G8")]
    ks_r = [{**ks, "fazla_net": ks.get("fazla", {}).get("net_bp")}]
    md = f"""# F3 META SKOR — RAPOR (otomatik, {o['olusturma']})
Kod: `C:\\dev\\akd30\\araclar\\sinyal_f3.py` · çıktı `veri\\sinyal_f3.json` · model `veri\\sinyal_f3_model.json` · ön kayıt `ON_KAYIT.md` (F3).

**Hüküm: {o['hukum']}** (ilk ✗: {o['ilk_x'] or 'yok'}) — en iyi aday `{en['tip']} / ufuk {en['hz']} / p {en['p']} / ema15 filtre {en['filtre']} / {en['yan']}`.

## Kurulum
- Izgara: BIST30 hisse-gün × 10:30-17:30 her 5 dk = {o['izgara']['nokta']} nokta (keşif+eğitim {o['izgara']['kesif_nokta']}); günler {o['izgara']['gunler'][0]}..{o['izgara']['gunler'][-1]} (17.11 dışlı). 02.11 yalnız eğitim.
- Özellik {len(OZ)}: teknik 22 (sinyal_lab.teknik) + akış 12 (yab/mlb pay, alıcı−satıcı sayısı, baskın pay; 5/15/30 dk) + alarm 9 (son 30 dk yön toplamı: tüm/yüksek önem/6 tip grubu + gün içi toplam; `an ≤ m`).
- Hedef: XU030 fazlası (eğitim), ölçü ham `brut_bp` ve `fazla_bp`; giriş m+1 dk, çıkış min(18:00, m+1+ufuk) = `islem()` stopsuz (doğrulama max fark {o['islem_dogrulama_max_fark_bp']} bp).
- Yürüyen-ileri: gün d için eğitim < d (≥{MIN_EGITIM} gün, genişleyen); z-ölçek, IC işareti, yüzdelik tablosu ve eşik yalnız eğitimden. Keşif test günleri: {', '.join(o['izgara']['test_gun_kesif'])} ({len(o['izgara']['test_gun_kesif'])} gün).
- Eşik: eğitim skor dağılımının üst/alt %p'si (brief'teki "günlük kesitte %p" günün tamamını görür = G1 ihlali; kullanılmadı). Aynı hisse+yön 60 dk bekleme (çakışmasız).
- Modeller: ridge (λ={LAM}·n, hedef ±kırpık) ve sıra-ortalaması (geçmiş günlük IC işaretiyle eşit ağırlık, eğitim yüzdeliği). Rastgele kontrol: aynı gün/yön/sayıda rastgele ızgara noktası, {REP} tekrar.
- **Deneme sayacı: {o['deneme']}** (2 model × 3 ufuk × 2 eşik × 2 filtre × 3 yan) → kapı t = {o['kapi_t']:.2f}. G8 komşuları ayrıca {len(o['plato'])} kontrol.

## Model kıyası (keşif, IC = günlük Spearman skor×fazla getiri)
{_tbl(model_k, ['model', 'ufuk', 'IC_ort', 'IC_t', 'ort_net', 'en_iyi_net', 't>=3'])}
## Tüm varyantlar (keşif, net = brüt − 10 bp; stres = −20 bp; fazla_net = XU030 fazlası − 10 bp)
{_tbl(rows, cols)}
## Kapı (en iyi aday)
{_tbl(kap, ['kapi', 'sonuc'])}
G8 plato (net bp): {json.dumps(o['plato'], ensure_ascii=False)}

## Kasa (26.11-02.12, tek bakış, yalnız en iyi aday)
{_tbl(ks_r, ['n', 'gun', 'net_bp', 't_gun', 'isabet', 'pf', 'stres_bp', 'fazla_net', 'rast_net', 'fark', 'p_rast', 'ilk3_pay'])}
Kasa IC: {json.dumps(ks.get('ic', {}), ensure_ascii=False)}

## Özellikler (keşif günlük IC; ridge son katsayı; WF işaret kararlılığı; sıra modeli işareti) — ilk 20
{_tbl(o['ozellik'][:20], ['oz', 'ic60', 't60', 'arti60', f"ic{en['hz']}", f"t{en['hz']}", 'ridge_w', 'w_isaret_kararli', 'sira_isaret'])}
## Otopsi (en iyi aday, keşif)
```
{json.dumps(o['otopsi'], ensure_ascii=False, indent=1)}
```
## IC günlük seriler
```
{json.dumps(o['ic'], ensure_ascii=False)}
```
"""
    RAPOR.write_text(md + YORUM, encoding="utf-8")


# 03.12 kosusuna ait elle yorum (veri degisirse yeniden yazilmali; sayilar sinyal_f3.json'dan)
YORUM = """
## Yorum ve otopsi okuması (03.12 koşusu, elle)
- **Kazanan aday yön rejimi:** keşif günlerinde rastgele SAT bile kapanışa +37,6 bp net; adayın +52,8'inin ~%71'i piyasa düşüşü.
  XU030 fazlası net +0,5 bp (t 0,23) ≈ 0 (G6 harfiyen ✓, ruhen sınırda). Rejim kırılımı: XU30 düşen günde SAT +80,1 bp (n 287), yükselen günde +0,6 (n 150).
  24 SAT varyantının 16'sı pozitif, 24 AL varyantının **0**'ı pozitif → keşfin tamamı düşen piyasa.
- **Kasa (piyasa yükseldi, rastgele SAT −13,7):** aday net +1,6 (t 0,5), stres −8,4, fazla −16,6 (t −2,9) → çöküş (keşif netinin %3'ü).
  Ama rastgeleye göre fark keşifte +15,2, kasada +15,3 (p 0,017): skorun seçim içeriği iki dönemde aynı (~15 bp), maliyet + rejimi taşımıyor.
  Ham pozitif + fazla negatif → seçilen anlar XU030'un kapanışa düştüğü anlara denk: havuzlanmış eşik kısmen endeks zamanlaması yapıyor, hisse seçimi değil.
- **Kısa ufuk (30/60 dk):** IC gerçek ve kararlı (ridge 30 dk 0,032 t 5,4; sıra 60 dk 0,054 t 3,6) ama üst/alt dilimde rastgeleye göre −6…+8 bp (çoğu +2…+8);
  tüm 30/60 dk AL ve LS varyantları 10 bp sonrası negatif (t −2…−5). bt1511 B bulgusunun 21 günde tekrarı: sinyal var, maliyeti geçmiyor.
- **Taşıyan etkenler (keşif günlük IC):** (1) kısa vadeli dönüş r15/r30/r60 (kapanış IC t −3,4…−4,0, 16 günün 12-14'ünde negatif);
  (2) gün içi alarm yön toplamı `al_gun` (60 dk IC −0,057, t −3,56, 16 günün 15'inde negatif; ridge'in en büyük katsayısı −6,2) = **alarmlar kontra**;
  (3) ema5/rsi5 aşırılığı (kapanış IC t −2,4/−2,9; ridge katsayı işareti WF boyunca kararlı). Yani etkenler "yönü teyit" değil "hareket olmuş, geri verir" diyor.
- **ema15 teyit filtresi:** işlem sayısını 3-10 kat düşürdü, ortalama neti kötüleştirdi (−14,6 vs −8,2): skor dönüş derken ema15 trend istiyor, çelişik.
- **Kazanan/kaybeden (aday SAT, kapanış):** kazananlar r60/rs60'ı daha yüksek (yönlü z +0,3: daha çok yükselmiş hisseyi satmak) ve oynak (oyn1 +0,22);
  kaybedenlerin MAE medyanı −127 bp (kazanan −26) → stopsuz kapanış tutmak kuyruk riski taşıyor; ASTOR tek başına −1.357 bp toplam.
  Saat: 13:00 dilimi en iyi (+103,5), 17:00 en zayıf (+10,9) — hepsi düşen piyasa içinde, ayrı sonuç sayılmaz.
- **G7 notu:** kodda başta "kasa net > 0" idi; kasa görüldükten sonra G4 çubuğuna (net > 0 ve stres ≥ 0) eşitlendi.
  Eski ölçütle G7 ✓ olurdu; ancak net +1,6 / stres −8,4 / fazla t −2,9 ile "kasada çöktü" yorumu iki ölçütte de aynı.
- **Sonraki deneme önerisi (yeni deneme sayılır, ön kayıtla):** eşiği her karar anının 30 hisselik kesitinde uygula + hedefi beta-ayarlı fazla yap
  (endeks zamanlamasını sök); `al_gun` kontra etkenini F1'e ters yön uyarısı olarak bildir.

**Tek satır hüküm: RED** — meta skor gerçek ama küçük (IC 0,03-0,05, rastgeleye +15 bp); 10 bp'yi geçen tek aday (sıra/kapanış/SAT) yön rejimiydi, kasada çöktü (net +1,6, stres −8,4, fazla −16,6).
"""


if __name__ == "__main__":
    main()
