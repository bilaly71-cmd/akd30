"""bt1511 sinyal ureticisi (15.11.2026). Backtestte BIST30'da bulunup diger 70 BIST100 hissesinde tutan kurallar (rapor:
C:/dev/_notlar/akd30/backtest_1511/RAPOR.md). LLM yok. Siteye BAGLI DEGIL (golge; hukum >=20 gun ~04.12).

Kurallar (her 5 dk, yalniz <= t verisi, giris t+1 dk):
  PS  patlama sonumu   : 15 dk hacim hizi >= 3x gun ici ortalama  &  son 15 dk XU030'a gore >= +%0,5  -> 60 dk kisa / uzun acma, kar al
  PD  patlama donusu   : ayni hacim kosulu & son 15 dk <= -%0,5                                    -> 60 dk uzun (ipucu)
  ED  emilim dibi      : son 15 dk <= -%0,5 & BofA pay15 >= +%2 & perakende-ters set net satici   -> 30-60 dk uzun (yalniz BIST30, ipucu)
Baglam: BofA pay15 (gun ici tek tutarli oncu kurum), perakende-ters set pay15 (MDS AYX IAZ GNI SKY OMD DZY GRM ZRY: alimlari ters isaret).
Ayni hisse + ayni kural 60 dk icinde tekrar etmez.
Kullanim: python bt1511_sinyal.py [GUN] [--hepsi]   (GUN yoksa son gun; --hepsi: onbellekteki tum gunlerin tekrar oynatimi + gun tablosu)
Cikti: veri/bt1511_sinyal_<GUN>.json (tekrar oynatimda sonuc_bp = XU030'a gore 60 dk, yon uyumlu)
"""
from __future__ import annotations
import json, sys
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parent))
import holding_analiz as H
from bt1511_dakika_veri import gun_oku, kur

VERI = Path(__file__).resolve().parents[1] / "veri"
TERS = ["MDS", "AYX", "IAZ", "GNI", "SKY", "OMD", "DZY", "GRM", "ZRY"]
G = np.arange(615, 1051, 5)
W = 15


def pay(s, k, g):
    if k not in s["kur"]: return np.zeros(len(g))
    L = np.nan_to_num(s["L"][s["kur"].index(k)].astype(float)); Hh = s["H"]
    with np.errstate(all="ignore"):
        dH = Hh[g] - Hh[g - W]; v = (L[g] - L[g - W]) * s["P"][g] / dH
    return np.clip(np.where(dH > 0, np.nan_to_num(v), 0), -1, 1)


def gun_sinyal(sd):
    out = []
    for s in sd:
        P, X, Hh = s["P"], s["X"], s["H"]
        with np.errstate(all="ignore"):
            e = np.log(P) - np.log(X)
        ok = np.isfinite(e[G]) & np.isfinite(e[G - 15]) & np.isfinite(Hh[G]) & np.isfinite(Hh[G - W])
        g = G[ok]
        if len(g) == 0: continue
        p15 = e[g] - e[g - 15]
        with np.errstate(all="ignore"):
            vr = np.nan_to_num(((Hh[g] - Hh[g - W]) / W) / (Hh[g] / np.maximum(g - 600, 1)), nan=0)
        mlb = pay(s, "MLB", g); ters = sum(pay(s, k, g) for k in TERS)
        son = {}
        for i, m in enumerate(g):
            kur_ = []
            if vr[i] >= 3 and p15[i] >= 0.005: kur_.append(("PS", -1))
            if vr[i] >= 3 and p15[i] <= -0.005: kur_.append(("PD", 1))
            if s["step"] == 1 and p15[i] <= -0.005 and mlb[i] >= 0.02 and ters[i] < 0: kur_.append(("ED", 1))
            for ad, yon in kur_:
                if ad in son and m - son[ad] < 60: continue
                son[ad] = m
                r = {"hs": s["hs"], "saat": f"{m//60:02d}:{m%60:02d}", "kural": ad, "yon": yon, "fiyat": round(float(P[m]), 4),
                     "son15_bp": round(float(p15[i]) * 1e4, 1), "hacim_hizi": round(float(vr[i]), 2), "bofa_pay15": round(float(mlb[i]), 4),
                     "perakende_pay15": round(float(ters[i]), 4), "evren": "BIST30" if s["step"] == 1 else "BIST100"}
                j = m + 1 + 60
                if j <= 1090 and np.isfinite(e[j]) and np.isfinite(e[m + 1]):
                    r["sonuc_bp"] = round(float(yon * (e[j] - e[m + 1])) * 1e4, 1)
                out.append(r)
    return sorted(out, key=lambda r: (r["saat"], r["kural"], r["hs"]))


def main():
    if "--hepsi" in sys.argv:
        V = kur(); tablo = []
        for gun in V["gunler"]:
            S = gun_sinyal([s for s in V["sd"] if s["gun"] == gun])
            satir = {"gun": gun}
            for ad in ("PS", "PD", "ED"):
                v = [r["sonuc_bp"] for r in S if r["kural"] == ad and "sonuc_bp" in r]
                satir[ad] = {"n": len(v), "ort_bp": round(float(np.mean(v)), 1) if v else None, "isabet": round(float(np.mean(np.array(v) > 0)), 2) if v else None}
            tablo.append(satir); print(json.dumps(satir, ensure_ascii=False))
        (VERI / "bt1511_sinyal_tekrar.json").write_text(json.dumps(tablo, ensure_ascii=False, indent=1), encoding="utf-8")
        return
    gun = next((a for a in sys.argv[1:] if not a.startswith("--")), None) or H.gunler()[-1]
    S = gun_sinyal(gun_oku(gun))
    (VERI / f"bt1511_sinyal_{gun}.json").write_text(json.dumps({"gun": gun, "sinyaller": S}, ensure_ascii=False, indent=1), encoding="utf-8")
    for r in S[-25:]:
        print(r["saat"], r["kural"], r["hs"], r["evren"], "son15", r["son15_bp"], "hiz", r["hacim_hizi"], "BofA", r["bofa_pay15"], "sonuc", r.get("sonuc_bp"))
    print(f"{gun}: {len(S)} sinyal")


if __name__ == "__main__":
    main()
