"""strateji1811_ps.py: Patlama sonumu (PS) sinyalini kisa islem kartina cevirir (18.11.2026, LLM'siz).
On kayit: C:/dev/_notlar/akd30/strateji_1811/E_PS_KAYIT.md (degismez). bt1511_sinyal.gun_sinyal aynen import edilir.
BIST30: TV 1m OHLC (veri/oyun3_tv + veri/oyun4_tv; oyun4 oncelikli). 70 hisse: onbellek P (kapanis bazli, iyimser etiketli).
Onbellek yalniz okunur. 17.11 ve 18.11 disarida; 16.11 dk 760-883 maskeli.
Cikti: veri/strateji1811_ps.json. Kullanim: python strateji1811_ps.py
"""
from __future__ import annotations
import json, pickle, sys
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parent))
from bt1511_sinyal import gun_sinyal

AKD = Path(__file__).resolve().parents[1]
VERI = AKD / "veri"
ONB = VERI / "_onbellek" / "bt1511"
DIS = {"2026-11-17", "2026-11-18"}
BOZUK = {"2026-11-16": (760, 883)}
KAP = 1080
MALIYET = (0, 6, 12)
HEDEF = {"A": 1.0, "B": 1.5, "C": None}
FILTRE = ("yok", "F1", "F2", "F3")


def tv_yukle():
    """{hs: {gun: (o,h,l,c) her biri (1100,) dakika-of-day}} ; oyun4 oyun3'un ustune yazar."""
    out = {}
    for d in ("oyun3_tv", "oyun4_tv"):
        for p in (VERI / d).glob("*_1m.pkl"):
            hs = p.name.split("_")[0]
            x = pickle.loads(p.read_bytes())
            t = np.asarray(x["t"], dtype=np.int64) + int(x.get("tz") or 10800)
            gun = (t // 86400).astype("datetime64[D]").astype(str); dk = (t % 86400) // 60
            for g in np.unique(gun):
                k = gun == g
                arr = out.setdefault(hs, {}).setdefault(g, np.full((4, 1100), np.nan))
                for i, a in enumerate("ohlc"):
                    arr[i, dk[k]] = np.asarray(x[a], dtype=float)[k]
    return out


def gun_tv_tam(arr, a, b):
    return arr is not None and np.isfinite(arr[3, a:b]).all()


def kart(yol, giris, stop, hedef_R, j):
    """yol: liste (o,h,l,c) ya da (None,p,p,p) kapanis bazli. Kisa. Donus R (brut)."""
    R = stop - giris
    tgt = None if hedef_R is None else giris - hedef_R * R
    for o, h, l, c in yol:
        if h >= stop:
            fill = c if o is None else max(o, stop)
            return (giris - fill) / R, "stop"
        if tgt is not None and l <= tgt:
            return hedef_R, "hedef"
    return (giris - yol[-1][3]) / R, "zaman"


def ozet(rows, cost_bp, filt, hedef):
    v = [r for r in rows if filt == "yok" or r[filt]]
    if not v: return {"n": 0}
    R = np.array([r["R"][hedef] - cost_bp / 1e4 / r["sd"] for r in v])
    gun = np.array([r["gun"] for r in v]); gl = sorted(set(gun))
    gm = np.array([R[gun == g].mean() for g in gl])
    t = float(gm.mean() / (gm.std(ddof=1) / np.sqrt(len(gm)))) if len(gm) > 1 and gm.std(ddof=1) > 0 else None
    o = {"n": len(v), "isabet": round(float((R > 0).mean()), 3), "ortR": round(float(R.mean()), 3), "medR": round(float(np.median(R)), 3),
         "MFE": round(float(np.mean([r["mfe"] for r in v])), 2), "MAE": round(float(np.mean([r["mae"] for r in v])), 2),
         "gun": len(gl), "gun_ortR": round(float(gm.mean()), 3), "arti_gun": int((gm > 0).sum()), "t": None if t is None else round(t, 2),
         "cikis": {k: int(sum(r["neden"][hedef] == k for r in v)) for k in ("stop", "hedef", "zaman")}}
    o["gecer"] = bool(o["ortR"] > 0 and t is not None and t >= 2 and o["arti_gun"] >= 0.6 * len(gl))
    return o


def main():
    TV = tv_yukle()
    gunler = sorted(p.stem for p in ONB.glob("*.pkl") if p.stem not in DIS)
    islem, uzun, say, hiz = [], [], {"sinyal": 0, "bozuk_atilan": 0, "stop_disi": 0, "tv_eksik": 0, "veri_eksik": 0, "stop_dar": 0, "stop_genis": 0, "BIST30": 0, "BIST100": 0, "F1_tum": 0, "F2_tum": 0, "F3_tum": 0}, []
    for gun in gunler:
        sd = pickle.loads((ONB / f"{gun}.pkl").read_bytes())
        if gun in BOZUK:
            a, b = BOZUK[gun]
            for s in sd:
                s["P"] = s["P"].astype(float).copy(); s["H"] = s["H"].astype(float).copy()
                s["P"][a:b + 1] = np.nan; s["H"][a:b + 1] = np.nan
        byhs = {s["hs"]: s for s in sd}
        S = [r for r in gun_sinyal(sd) if r["kural"] == "PS"]
        for r in S:
            say["sinyal"] += 1
            s = byhs[r["hs"]]; P, X = s["P"], s["X"]
            m = int(r["saat"][:2]) * 60 + int(r["saat"][3:]); j = min(m + 61, KAP)
            if j - (m + 1) < 5: say["veri_eksik"] += 1; continue
            if gun in BOZUK and not (j < BOZUK[gun][0] or m - 15 > BOZUK[gun][1]): say["bozuk_atilan"] += 1; continue
            b30 = r["evren"] == "BIST30"
            x0 = X[np.isfinite(X) & (np.arange(len(X)) >= 600)]
            f3 = bool(len(x0) and np.isfinite(X[m]) and X[m] / x0[0] - 1 < 0)
            if b30:
                arr = TV.get(r["hs"], {}).get(gun)
                if not gun_tv_tam(arr, m - 15, j): say["tv_eksik"] += 1; continue
                o, h, l, c = arr
                giris = o[m + 1]; stop = np.max(h[m - 15:m]) * 1.001
                yol = [(o[k], h[k], l[k], c[k]) for k in range(m + 1, j)]
                hiz.append(c[m - 1] / P[m] - 1)
            else:
                seg = P[m - 15:j + 1]
                if not np.isfinite(seg).all(): say["veri_eksik"] += 1; continue
                giris = P[m + 1]; stop = np.max(P[m - 15:m + 1]) * 1.001
                yol = [(None, P[k], P[k], P[k]) for k in range(m + 2, j + 1)]
            sdist = (stop - giris) / giris
            # uzun kar al (betimsel): son 60 dk >= +%1
            if m - 60 >= 600 and np.isfinite(P[m - 60]) and P[m] / P[m - 60] - 1 >= 0.01:
                ex0 = giris; ex1 = yol[-1][3]
                xu = X[j] / X[m + 1] - 1 if np.isfinite(X[j]) and np.isfinite(X[m + 1]) else np.nan
                uzun.append({"gun": gun, "hs": r["hs"], "evren": r["evren"], "tut_bp": (ex1 / ex0 - 1) * 1e4, "tut_fazla_bp": ((ex1 / ex0 - 1) - xu) * 1e4,
                             "max_bp": (max(q[1] for q in yol) / ex0 - 1) * 1e4, "min_bp": (min(q[2] for q in yol) / ex0 - 1) * 1e4})
            say[r["evren"]] += 1; say["F1_tum"] += r["bofa_pay15"] > 0; say["F2_tum"] += r["perakende_pay15"] > 0; say["F3_tum"] += f3
            if not (0.005 <= sdist <= 0.015):
                say["stop_disi"] += 1; say["stop_dar" if sdist < 0.005 else "stop_genis"] += 1; continue
            Rd = stop - giris
            mfe = (giris - min(q[2] for q in yol)) / Rd; mae = (max(q[1] for q in yol) - giris) / Rd
            RR, NN = {}, {}
            for hk, hv in HEDEF.items():
                RR[hk], NN[hk] = kart(yol, giris, stop, hv, j)
            islem.append({"gun": gun, "hs": r["hs"], "saat": r["saat"], "evren": r["evren"], "sd": sdist, "R": RR, "neden": NN, "mfe": mfe, "mae": mae,
                          "F1": r["bofa_pay15"] > 0, "F2": r["perakende_pay15"] > 0, "F3": f3})
    out = {"on_kayit": "C:/dev/_notlar/akd30/strateji_1811/E_PS_KAYIT.md", "gunler": gunler, "sayac": say,
           "tv_P_uyum_medyan_bp": round(float(np.nanmedian(np.abs(hiz)) * 1e4), 2) if hiz else None, "tablo": {}, "uzun_kar_al": {}}
    for ev in ("BIST30", "BIST100"):
        rows = [x for x in islem if x["evren"] == ev]
        out["tablo"][ev] = {f"{h}|{c}|{f}": ozet(rows, c, f, h) for h in HEDEF for c in MALIYET for f in FILTRE}
        u = [x for x in uzun if x["evren"] == ev]
        if u:
            d = {}
            for k in ("tut_bp", "tut_fazla_bp"):
                v = np.array([x[k] for x in u if np.isfinite(x[k])]); g = np.array([x["gun"] for x in u if np.isfinite(x[k])])
                gm = np.array([v[g == q].mean() for q in sorted(set(g))])
                d[k] = {"n": len(v), "ort": round(float(v.mean()), 1), "med": round(float(np.median(v)), 1), "tut_iyi_oran": round(float((v > 0).mean()), 3),
                        "gun": len(gm), "arti_gun": int((gm > 0).sum()), "t": round(float(gm.mean() / (gm.std(ddof=1) / np.sqrt(len(gm)))), 2) if len(gm) > 1 else None}
            d["ort_max_bp"] = round(float(np.mean([x["max_bp"] for x in u])), 1); d["ort_min_bp"] = round(float(np.mean([x["min_bp"] for x in u])), 1)
            out["uzun_kar_al"][ev] = d
    out["sd_dagilim"] = {ev: {"n_islem": sum(x["evren"] == ev for x in islem),
                              "sd_medyan_pct": round(float(np.median([x["sd"] for x in islem if x["evren"] == ev])) * 100, 3) if any(x["evren"] == ev for x in islem) else None}
                         for ev in ("BIST30", "BIST100")}
    out["islemler"] = [{**x, "sd": round(x["sd"], 5), "R": {k: round(v, 3) for k, v in x["R"].items()}, "mfe": round(x["mfe"], 2), "mae": round(x["mae"], 2)} for x in islem]
    (VERI / "strateji1811_ps.json").write_text(json.dumps(out, ensure_ascii=False, indent=1, default=lambda o: bool(o) if isinstance(o, np.bool_) else float(o)), encoding="utf-8")
    print("sayac", say, "tvP_uyum_bp", out["tv_P_uyum_medyan_bp"], out["sd_dagilim"])
    for ev, T in out["tablo"].items():
        for k, o in T.items():
            if k.split("|")[1] == "6" and k.split("|")[2] == "yok":
                print(ev, k, {q: o.get(q) for q in ("n", "isabet", "ortR", "medR", "MFE", "MAE", "gun_ortR", "arti_gun", "gun", "t", "gecer")})
    print("uzun", json.dumps(out["uzun_kar_al"], ensure_ascii=False))


if __name__ == "__main__":
    main()
