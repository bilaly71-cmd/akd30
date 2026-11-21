"""BofA (MLB) takip backtesti + karşı kurumlar (21.11.2026, Bilal: "son verilere göre BofA sinyallerinin başarı oranı, karşısındaki
büyük kurumlar, simülatörde BofA tetik/toplama alanları").
A) Günlük (2 yıl, akd.csv + akd_tum.csv, bt1511_gunluk.panel): BofA günlük net payı dozları -> ertesi gün (t+1 açılış->kapanış) ve 5 gün,
   evren medyanına göre fazla; karşı taraf = o gün o hissede en büyük net satıcı (BofA alırken) / alıcı (BofA satarken).
B) Gün içi (dakika, 02-20.11, BIST30, bt1511_dakika_veri önbelleği): 4 olay tipi
   TETIK_AL  : 15 dk pay >= %14 ve fiyat 15 dk >= +%0,3   (BofA itiyor)
   TOPLAMA   : 60 dk pay >= %10 ve fiyat 60 dk <= +%0,2   (BofA alıyor, fiyat kaçmıyor)
   DAGITIM   : 60 dk pay <= -%10 ve fiyat 60 dk >= -%0,2  (BofA satıyor, fiyat düşmüyor)
   TETIK_SAT : 15 dk pay <= -%14 ve fiyat 15 dk <= -%0,3
   Giriş olaydan sonraki dakika (m+1); ileri 15/30/60 dk, kapanış ve ertesi gün kapanışı; ham ve XU030'a göre; isabet = olay yönünde.
   Bekleme: aynı tipte aynı hissede pencere boyu (çakışmasız). 17.11 ve 16.11 12:40-14:43 dışarıda. 18-20.11 = "yeni" (tur 7 sonrası).
   Karşı kurum = pencerede en büyük ters akışlı kurum.
C) Simülatör motoru (araclar/simulator/motor.py, TV 5m) ile her TOPLAMA/TETIK olayına kural emri: giriş olay mumunun kapanışı (piyasa,
   mod=acilis), stop pencere dibi -%0,1 (risk %0,5-%2 arası kırpılır), hedef 1,5R, tutma 1 gün. R ve isabet motorun kendisinden.
D) Simülatör oturumları: oturumlar/bofa_<HS>.json (dikdörtgen bölgeler + etiket + emirler).
Kullanım (cwd C:/dev/akd30/araclar): C:/dev/takas-analiz/.venv/Scripts/python.exe bofa2111.py [--gunluk-yok] [--oturum-yok]
Çıktı: C:/dev/_notlar/akd30/bofa_2111/{SONUC.json, olaylar.json}. LLM yok.
"""
from __future__ import annotations
import json, math, sys, time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
try: sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception: pass

NOT = Path(r"C:\dev\_notlar\akd30\bofa_2111"); NOT.mkdir(parents=True, exist_ok=True)
SIM = Path(r"C:\dev\robot\araclar\simulator")
BP = 1e4
DISLA = {"2026-11-17"}; DELIK = ("2026-11-16", 760, 883); YENI = {"2026-11-18", "2026-11-19", "2026-11-20"}
TIPLER = {  # ad: (pencere, pay eşiği, fiyat koşulu, yön)
    "TETIK_AL": (15, 0.14, lambda r: r >= 0.003, 1),
    "TOPLAMA": (60, 0.10, lambda r: r <= 0.002, 1),
    "DAGITIM": (60, -0.10, lambda r: r >= -0.002, -1),
    "TETIK_SAT": (15, -0.14, lambda r: r <= -0.003, -1),
}
KAPANIS_M = 1080   # 18:00 (kapanış seansı öncesi son sürekli fiyat)
MALIYET_GI = 14    # bp, simülatör motoruyla aynı (2x0,05 + 2x0,02)


def tstat(x, grp):
    """gün kümeli t: gün ortalamalarının t'si."""
    x = np.asarray(x, float); grp = np.asarray(grp)
    ok = np.isfinite(x)
    if ok.sum() < 3: return float("nan"), 0
    g = defaultdict(list)
    for v, k in zip(x[ok], grp[ok]): g[k].append(v)
    m = np.array([np.mean(v) for v in g.values()])
    if len(m) < 3: return float("nan"), len(m)
    s = m.std(ddof=1)
    return (float(m.mean() / (s / math.sqrt(len(m)))) if s > 0 else float("nan")), len(m)


def ozet(vals, grp, yon=1, maliyet=0.0):
    v = np.asarray(vals, float) * yon
    ok = np.isfinite(v)
    if ok.sum() == 0: return {"n": 0}
    t, ng = tstat(v, grp)
    return {"n": int(ok.sum()), "gun": ng, "ort_bp": round(float(np.nanmean(v)) * BP, 1),
            "isabet_%": round(float((v[ok] > 0).mean()) * 100, 1),
            "isabet_net_%": round(float((v[ok] * BP > maliyet).mean()) * 100, 1) if maliyet else None,
            "t": round(t, 2) if np.isfinite(t) else None}


# ------------------------------------------------------------------ A) GÜNLÜK
def gunluk():
    import pandas as pd
    import bt1511_gunluk as BG
    akd, px = BG.yukle()
    P = BG.panel(akd, px, 0.095)
    cal, hs, kur = P["cal"], P["hisseler"], P["kurumlar"]
    S = P["S"]; ki = kur.index("MLB")
    r1 = P["ret"][1].values; r5 = P["ret"][5].values; raw1 = P["raw"][1].values
    son = cal[P["U"].values.any(1)].max()
    T = len(cal)
    tsel = np.asarray(cal >= son - pd.Timedelta(days=730))
    s_mlb = S[:, :, ki]
    karsi_isim = np.array(kur)
    rows = []
    for t in np.where(tsel)[0]:
        for n in range(len(hs)):
            v = s_mlb[t, n]
            if not np.isfinite(v) or abs(v) < 0.02: continue
            diger = S[t, n, :].copy(); diger[ki] = np.nan
            if np.all(~np.isfinite(diger)): continue
            j = int(np.nanargmin(diger)) if v > 0 else int(np.nanargmax(diger))
            rows.append((t, n, v, karsi_isim[j], diger[j], r1[t, n], r5[t, n], raw1[t, n]))
    tarih = np.array([cal[r[0]].date().isoformat() for r in rows])
    v = np.array([r[2] for r in rows]); kp = np.array([r[4] for r in rows]); kk = np.array([r[3] for r in rows])
    f1 = np.array([r[5] for r in rows]); f5 = np.array([r[6] for r in rows]); ham1 = np.array([r[7] for r in rows])
    son120 = tarih >= (son - pd.Timedelta(days=120)).date().isoformat()
    son30 = tarih >= (son - pd.Timedelta(days=30)).date().isoformat()
    out = {"donem": [min(tarih), max(tarih)], "doz": {}, "karsi_al": {}, "karsi_sat": {}, "karsi_buyuk": {}}
    dozlar = [("al [2,5)", (v >= .02) & (v < .05), 1), ("al [5,10)", (v >= .05) & (v < .10), 1), ("al >=10", v >= .10, 1),
              ("sat (-5,-2]", (v <= -.02) & (v > -.05), -1), ("sat (-10,-5]", (v <= -.05) & (v > -.10), -1), ("sat <=-10", v <= -.10, -1)]
    for ad, m, yon in dozlar:
        out["doz"][ad] = {"2y_f1": ozet(f1[m], tarih[m], yon), "2y_f5": ozet(f5[m], tarih[m], yon),
                          "2y_ham1_net20": ozet(ham1[m], tarih[m], yon, 20),
                          "son120_f1": ozet(f1[m & son120], tarih[m & son120], yon), "son120_f5": ozet(f5[m & son120], tarih[m & son120], yon),
                          "son30_f1": ozet(f1[m & son30], tarih[m & son30], yon), "son30_f5": ozet(f5[m & son30], tarih[m & son30], yon)}
    # karşı taraf: BofA >= %5 alırken en büyük satıcı kim
    for anah, maske, yon in (("karsi_al", v >= .05, 1), ("karsi_sat", v <= -.05, -1)):
        sayac = defaultdict(int)
        for k in kk[maske]: sayac[k] += 1
        for k, c in sorted(sayac.items(), key=lambda x: -x[1])[:10]:
            m = maske & (kk == k)
            out[anah][k] = {"n": c, "f1": ozet(f1[m], tarih[m], yon), "f5": ozet(f5[m], tarih[m], yon),
                            "karsi_pay_ort_%": round(float(np.nanmean(kp[m])) * 100, 1)}
    # karşı tarafın büyüklüğü: BofA >=5 alırken karşı satıcı payı >= BofA'nın yarısı (tek büyük karşı) vs dağınık
    m = v >= .05
    tek = m & (np.abs(kp) >= 0.5 * np.abs(v)); dag = m & (np.abs(kp) < 0.5 * np.abs(v))
    out["karsi_buyuk"] = {"tek_buyuk_satici": {"f1": ozet(f1[tek], tarih[tek]), "f5": ozet(f5[tek], tarih[tek])},
                          "dagnik_satici": {"f1": ozet(f1[dag], tarih[dag]), "f5": ozet(f5[dag], tarih[dag])}}
    # son 10 işlem günündeki BofA >= %5 alımları (canlı izleme)
    gunler = sorted(set(tarih))[-10:]
    canli = []
    for i in np.where(np.isin(tarih, gunler) & (np.abs(v) >= .05))[0]:
        r = rows[i]
        canli.append({"tarih": tarih[i], "hisse": hs[r[1]], "bofa_%": round(v[i] * 100, 1), "karsi": kk[i],
                      "karsi_%": round(kp[i] * 100, 1),
                      "f1_bp": None if not np.isfinite(f1[i]) else round(f1[i] * BP), "f5_bp": None if not np.isfinite(f5[i]) else round(f5[i] * BP)})
    out["canli_son10"] = sorted(canli, key=lambda x: (x["tarih"], -abs(x["bofa_%"])))
    return out


# ------------------------------------------------------------------ B) GÜN İÇİ
def pay(L, P, H, m, W):
    dH = H[m] - H[m - W]
    if not (dH > 0) or not np.isfinite(P[m]): return None
    return (L[:, m] - L[:, m - W]) * P[m] / dH


def gunici():
    import bt1511_dakika_veri as DV
    from bofa_davranis import BIST30
    V = DV.kur(is_=2)
    sd = [s for s in V["sd"] if s["hs"] in BIST30 and s["gun"] not in DISLA and "MLB" in s["kur"]]
    gunler = sorted({s["gun"] for s in sd})
    idx = {(s["hs"], s["gun"]): s for s in sd}
    olay = []
    for s in sd:
        L, H, P, X = s["L"].astype(float), s["H"], s["P"], s["X"]
        kur = s["kur"]; ki = kur.index("MLB")
        son_m = {t: -999 for t in TIPLER}
        gi = gunler.index(s["gun"])
        ertesi = idx.get((s["hs"], gunler[gi + 1])) if gi + 1 < len(gunler) else None
        pk = P[KAPANIS_M] if np.isfinite(P[KAPANIS_M]) else np.nan
        for m in range(615, 1061):
            if s["gun"] == DELIK[0] and DELIK[1] - 60 <= m <= DELIK[2] + 60: continue
            for tip, (W, esik, fk, yon) in TIPLER.items():
                if m - son_m[tip] < W or m - W < 600: continue
                py = pay(L, P, H, m, W)
                if py is None or not np.isfinite(py[ki]): continue
                b = py[ki]
                if (esik > 0 and b < esik) or (esik < 0 and b > esik): continue
                r = P[m] / P[m - W] - 1
                if not np.isfinite(r) or not fk(r): continue
                son_m[tip] = m
                diger = py.copy(); diger[ki] = np.nan
                j = int(np.nanargmin(diger)) if yon > 0 else int(np.nanargmax(diger))
                e = P[m + 1] if np.isfinite(P[m + 1]) else P[m]; xe = X[m + 1]
                f = {}
                for h in (15, 30, 60):
                    k = min(m + 1 + h, KAPANIS_M)
                    f[f"h{h}"] = P[k] / e - 1; f[f"x{h}"] = f[f"h{h}"] - (X[k] / xe - 1)
                f["kap"] = pk / e - 1; f["xkap"] = f["kap"] - (X[KAPANIS_M] / xe - 1)
                if ertesi is not None and np.isfinite(ertesi["P"][KAPANIS_M]):
                    f["ertesi"] = ertesi["P"][KAPANIS_M] / e - 1
                    f["xertesi"] = f["ertesi"] - (ertesi["X"][KAPANIS_M] / xe - 1)
                pw = P[m - W:m + 1]
                olay.append({"tip": tip, "hs": s["hs"], "gun": s["gun"], "m": m, "W": W, "bofa_%": round(b * 100, 1),
                             "r_%": round(r * 100, 2), "karsi": kur[j], "karsi_%": round(float(diger[j]) * 100, 1),
                             "alt": float(np.nanmin(pw)), "ust": float(np.nanmax(pw)), "giris": float(e),
                             **{k: (None if not np.isfinite(v) else float(v)) for k, v in f.items()}})
    out = {"gunler": gunler, "tip": {}, "karsi": {}}
    for tip, (W, _, _, yon) in TIPLER.items():
        O = [o for o in olay if o["tip"] == tip]
        g = np.array([o["gun"] for o in O]); yeni = np.isin(g, list(YENI))
        d = {}
        for k in ("h15", "x15", "h30", "x30", "h60", "x60", "kap", "xkap", "ertesi", "xertesi"):
            a = np.array([np.nan if o.get(k) is None else o[k] for o in O])
            d[k] = {"tum": ozet(a, g, yon, MALIYET_GI if k[0] != "x" else 0), "eski": ozet(a[~yeni], g[~yeni], yon),
                    "yeni": ozet(a[yeni], g[yeni], yon)}
        out["tip"][tip] = d
        sayac = defaultdict(list)
        for o in O: sayac[o["karsi"]].append(o)
        kt = {}
        for k, L_ in sorted(sayac.items(), key=lambda x: -len(x[1]))[:8]:
            if len(L_) < 5: continue
            gg = np.array([o["gun"] for o in L_])
            kt[k] = {"n": len(L_), "karsi_pay_ort_%": round(float(np.mean([o["karsi_%"] for o in L_])), 1),
                     "x60": ozet([np.nan if o["x60"] is None else o["x60"] for o in L_], gg, yon),
                     "xkap": ozet([np.nan if o["xkap"] is None else o["xkap"] for o in L_], gg, yon)}
        out["karsi"][tip] = kt
    return out, olay


# ------------------------------------------------------------------ C) SİMÜLATÖR MOTORU
def utc(gun, m):
    d = datetime.strptime(gun, "%Y-%m-%d").replace(tzinfo=timezone.utc)
    return int(d.timestamp()) + (m - 180) * 60


def sim_motor(olay):
    sys.path.insert(0, str(SIM))
    import veri as SV, motor as SM
    seri = {}
    sonuc = defaultdict(list)
    for o in olay:
        if o["tip"] not in ("TOPLAMA", "TETIK_AL", "DAGITIM", "TETIK_SAT"): continue
        if o["hs"] not in seri:
            d = SV.yukle(o["hs"], "5m"); seri[o["hs"]] = d
        S = seri[o["hs"]]
        if S is None: continue
        t_ol = utc(o["gun"], o["m"])
        i = int(np.searchsorted(S["t"], t_ol, side="right"))   # olay anını içeren 5m mum kapanınca, sonraki mumun açılışı
        if i >= len(S["t"]) or S["t"][i] - t_ol > 1800: continue
        yon = 1 if o["tip"] in ("TOPLAMA", "TETIK_AL") else -1
        g = float(S["o"][i])
        st = (o["alt"] * 0.999) if yon > 0 else (o["ust"] * 1.001)
        risk = abs(g - st) / g
        risk = min(max(risk, 0.005), 0.02)
        st = g * (1 - yon * risk)
        tp = g * (1 + yon * 1.5 * risk)
        emir = {"yon": "long" if yon > 0 else "short", "giris": g, "stop": st, "tp": [tp], "i0": i, "mod": "acilis",
                "bekle": 1, "tutma": 102, "pay": "esit"}   # 102 x 5m ~ bir seans
        r = SM.simule(emir, S, len(S["t"]) - 1)
        if not r["kapali"]: continue
        o["sim_R"] = round(float(r["R"]), 3)
        o["sim_emir"] = {"giris": round(g, 4), "stop": round(st, 4), "tp": round(tp, 4), "t": int(S["t"][i])}
        sonuc[o["tip"]].append((r["R"], o["gun"]))
    out = {}
    for tip, L_ in sonuc.items():
        R = np.array([x[0] for x in L_]); g = np.array([x[1] for x in L_]); yeni = np.isin(g, list(YENI))
        def ist(Rx):
            if len(Rx) == 0: return {"n": 0}
            cum = np.cumsum(Rx); dd = float(np.max(np.maximum.accumulate(cum) - cum)) if len(cum) else 0
            return {"n": int(len(Rx)), "isabet_%": round(float((Rx > 0).mean()) * 100, 1), "ort_R": round(float(Rx.mean()), 3),
                    "top_R": round(float(Rx.sum()), 2), "max_dd_R": round(dd, 2)}
        out[tip] = {"tum": ist(R), "eski": ist(R[~yeni]), "yeni": ist(R[yeni])}
    return out


# ------------------------------------------------------------------ D) SİMÜLATÖR OTURUMLARI
RENK = {"TOPLAMA": "#22c55e", "TETIK_AL": "#3b82f6", "DAGITIM": "#ef4444", "TETIK_SAT": "#f59e0b"}
AD = {"TOPLAMA": "BofA toplama", "TETIK_AL": "BofA tetik ↑", "DAGITIM": "BofA dağıtım", "TETIK_SAT": "BofA tetik ↓"}


def oturum_yaz(olay, hisseler):
    sys.path.insert(0, str(SIM))
    import oturum as SO
    yazilan = []
    for hs in hisseler:
        O = [o for o in olay if o["hs"] == hs]
        if not O: continue
        d = SO.bos(f"bofa_{hs}", hs, "5m", tf="5m")
        d["imlec_t"] = int(utc(max(o["gun"] for o in O), 1080))
        d["yazar"] = "claude"
        d["gruplar"] = [{"id": "g1", "ad": "Ana", "gizli": False}] + [{"id": f"g_{t}", "ad": f"{AD[t]} (akd30 21.11)", "gizli": False} for t in TIPLER]
        cz, em = [], []
        # bölge = aynı gün aynı tipte, pencereleri değen/üst üste binen olayların birleşimi (ekran sade; istatistik olay başına)
        bolge = []
        for o in sorted(O, key=lambda x: (x["tip"], x["gun"], x["m"])):
            b = bolge[-1] if bolge else None
            if b and b["tip"] == o["tip"] and b["gun"] == o["gun"] and o["m"] - o["W"] <= b["m2"] + 15:
                b["m2"] = o["m"]; b["alt"] = min(b["alt"], o["alt"]); b["ust"] = max(b["ust"], o["ust"]); b["ol"].append(o)
            else:
                bolge.append({"tip": o["tip"], "gun": o["gun"], "m1": o["m"] - o["W"], "m2": o["m"], "alt": o["alt"], "ust": o["ust"], "ol": [o]})
        for i, b in enumerate(bolge):
            t1, t2 = utc(b["gun"], b["m1"]), utc(b["gun"], b["m2"])
            ol = b["ol"]; ilk = ol[0]
            yon = 1 if b["tip"] in ("TOPLAMA", "TETIK_AL") else -1
            bmax = max((o["bofa_%"] for o in ol), key=abs)
            karsi = defaultdict(int)
            for o in ol: karsi[o["karsi"]] += 1
            kk = max(karsi, key=karsi.get)
            xk = "" if ilk.get("xkap") is None else f" · kapanışa dek BofA yönünde {ilk['xkap']*BP*yon:+.0f} bp (XU030'a göre)"
            sr = [o["sim_R"] for o in ol if o.get("sim_R") is not None]
            sonuc = f" · sim {np.mean(sr):+.2f}R" if sr else ""
            cz.append({"id": f"b{i}", "tur": "dikdortgen", "yazar": "claude", "grup": f"g_{b['tip']}", "tf": "5m", "tfSn": 300, "kilit": True,
                       "renk": RENK[b["tip"]], "uzat": False,
                       "noktalar": [{"t": t1, "p": round(b["ust"], 4)}, {"t": t2, "p": round(b["alt"], 4)}]})
            cz.append({"id": f"bm{i}", "tur": "metin", "yazar": "claude", "grup": f"g_{b['tip']}", "tf": "5m", "tfSn": 300, "kilit": True,
                       "renk": RENK[b["tip"]],
                       "noktalar": [{"t": t1, "p": round(b["ust"] * 1.002, 4)}],
                       "metin": f"{AD[b['tip']]} {bmax:+.0f}% · karşı {kk}"})
            o = ilk
            if o.get("sim_emir"):
                se = o["sim_emir"]; yon = "long" if o["tip"] in ("TOPLAMA", "TETIK_AL") else "short"
                em.append({"id": f"e{i}", "yazar": "claude", "yon": yon, "giris": se["giris"], "stop": se["stop"], "tp": [se["tp"]],
                           "t_olusturma": se["t"] - 300, "mod": "acilis", "pay": "esit", "bekle_sn": 300, "tutma_sn": 102 * 300,
                           "gerekce": f"{AD[o['tip']]} kural emri (akd30 bofa2111): BofA {o['bofa_%']:+.0f}% / {o['W']} dk, karşı {o['karsi']}",
                           "kurgu": "A", "hata": [], "tf": "5m", "tfSn": 300, "risk_pct": 1.0})
        d["cizimler"], d["emirler"] = cz, em
        SO.yaz(d["ad"], d)
        yazilan.append((hs, len(O), len(em)))
    return yazilan


def main():
    t0 = time.time()
    R = {"uretim": datetime.now().isoformat(timespec="seconds")}
    if "--gunluk-yok" not in sys.argv:
        R["gunluk"] = gunluk(); print(f"gunluk tamam {time.time()-t0:.0f} sn", flush=True)
    R["gunici"], olay = gunici(); print(f"gunici tamam {time.time()-t0:.0f} sn, olay {len(olay)}", flush=True)
    R["sim"] = sim_motor(olay); print(f"sim tamam {time.time()-t0:.0f} sn", flush=True)
    sayi = defaultdict(int)
    for o in olay: sayi[o["hs"]] += 1
    R["olay_sayisi_hisse"] = dict(sorted(sayi.items(), key=lambda x: -x[1]))
    if "--oturum-yok" not in sys.argv:
        R["oturumlar"] = oturum_yaz(olay, list(R["olay_sayisi_hisse"])[:30])
    (NOT / "SONUC.json").write_text(json.dumps(R, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    (NOT / "olaylar.json").write_text(json.dumps(olay, ensure_ascii=False, default=str), encoding="utf-8")
    print(f"bitti {time.time()-t0:.0f} sn -> {NOT}")


if __name__ == "__main__":
    main()
