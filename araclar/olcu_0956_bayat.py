"""O9 madde 4 ölçümü (16.12.2026): 09:56 açılış fiyatı bayat mı? Salt okur; yalnız ölçüm JSON'u yazar (--yaz).

Soru: akd30_kitap._acilis (09:55-10:30 ilk anlık = fiyat_1dk "09:56", açılış seansı mumu) L1/L2/L4 sonuç gününün giriş
fiyatı. Açılış seansında eşleşme olmazsa kaynak önceki kapanışı (bayat) basabilir → giriş fiyatı gece boşluğunu içerir.

Ölçü (BIST30 = kitap arşivindeki mlb anahtarları, son 30 işlem günü, HARIC_GUN dışı):
  1. |P(10:01) − P(09:56)| ve |P(10:05) − P(09:56)| dağılımı (bp).
  2. P(09:56) == önceki kapanış hisse-gün sayısı; taban oran = P(10:05) == önceki kapanış (tesadüfi eşitlik vekili).
  3. Eşit olanlarda ilk değişen fiyat (10:01-10:30) ve sıçrama; eşit olmayanlarla kıyas.
  4. Arşivdeki L1/L2/L4 olaylarında üç açılış tanımıyla fz_bp (yalnız ölçü; karne/hüküm alanına dokunmaz, giriş tanımı ön kayıt):
       A0 = bugünkü (_acilis)   A1 = 10:01 (sürekli işlemin ilk mumu)   A2 = A0, ama önceki kapanışa eşitse ilk değişen fiyat
     XU030 aynı dakikadan alınır (pencere eşit).
Komut: python araclar/olcu_0956_bayat.py [--gun 30] [--yaz <json>]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import akd30_kitap as AK  # noqa: E402

YON = AK.YON


def _oku(p: Path) -> dict:
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {}


def _dk(k: str) -> int:
    return int(k[:2]) * 60 + int(k[-2:])


def bist30() -> list[str]:
    for p in sorted(AK.ARSIV.glob("*.json"), reverse=True):
        m = (_oku(p).get("mlb") or {})
        if len(m) >= 25:
            return sorted(h for h in m if h != "XU030")
    return []


def seri(d: dict) -> list[tuple[int, float]]:
    return sorted((_dk(k), float(x)) for k, x in (d or {}).items() if x)


def ac_tanim(d: dict, mod: str, c0: float | None) -> tuple[int, float] | None:
    s = [(m, x) for m, x in seri(d) if 595 <= m <= 630]
    if not s:
        return None
    if mod == "A0":
        return s[0]
    if mod == "A1":
        s1 = [(m, x) for m, x in s if m >= 601]
        return s1[0] if s1 else None
    # A2: bayat düzeltmeli
    m0, x0 = s[0]
    if c0 and abs(x0 - c0) < 1e-9:
        for m, x in s:
            if m >= 601 and abs(x - c0) >= 1e-9:
                return m, x
    return m0, x0


def _q(a, qs=(50, 75, 90, 95, 99)):
    a = np.asarray([v for v in a if v is not None and np.isfinite(v)], float)
    if not len(a):
        return {"n": 0}
    o = {"n": int(len(a)), "ort": round(float(a.mean()), 1)}
    for q in qs:
        o[f"p{q}"] = round(float(np.percentile(a, q)), 1)
    o["max"] = round(float(a.max()), 1)
    return o


def olc(ngun: int = 30) -> dict:
    gunler = [g for g in AK.islem_gunleri() if g not in AK.HARIC_GUN]
    son = gunler[-ngun:]
    evren = bist30()
    satir = []
    for g in son:
        j = _oku(AK.ANLIK / g / "fiyat_1dk.json")
        f, onc, ot = j.get("f") or {}, j.get("onceki") or {}, j.get("onceki_tarih") or {}
        beklenen = AK._onceki(g, AK.islem_gunleri())
        for hs in evren + ["XU030"]:
            d = f.get(hs)
            if not d:
                satir.append({"gun": g, "hs": hs, "yok": "seri"}); continue
            c0 = onc.get(hs)
            s = dict(seri(d))
            p956 = s.get(596)
            r = {"gun": g, "hs": hs, "c0": c0, "c0_tarih": ot.get(hs), "c0_beklenen": beklenen, "p956": p956,
                 "p1001": s.get(601), "p1005": s.get(605), "ilk": min(s) if s else None}
            if p956 is None:
                r["yok"] = "0956"
            if p956 and c0:
                r["esit"] = abs(p956 - c0) < 1e-9
                r["bosluk_bp"] = round((p956 / c0 - 1) * 1e4, 1)
            if p956:
                for k, m in (("d1001", 601), ("d1005", 605)):
                    if s.get(m):
                        r[k] = round(abs(s[m] / p956 - 1) * 1e4, 1)
                deg = next(((m, x) for m, x in sorted(s.items()) if 601 <= m <= 630 and abs(x - p956) >= 1e-9), None)
                if deg:
                    r["ilk_degisen"] = [deg[0], deg[1], round((deg[1] / p956 - 1) * 1e4, 1)]
            if c0:
                r["esit1005"] = bool(s.get(605)) and abs(s[605] - c0) < 1e-9
                r["esit1001"] = bool(s.get(601)) and abs(s[601] - c0) < 1e-9
            satir.append(r)
    return {"gunler": [son[0], son[-1], len(son)], "evren": len(evren), "satir": satir}


def ozet(o: dict) -> dict:
    hs = [r for r in o["satir"] if r["hs"] != "XU030" and "yok" not in r]
    xu = [r for r in o["satir"] if r["hs"] == "XU030" and "yok" not in r]
    yok = [r for r in o["satir"] if "yok" in r]
    esit = [r for r in hs if r.get("esit")]
    esit_degil = [r for r in hs if r.get("esit") is False]
    c0_kayik = [r for r in hs if r.get("c0_tarih") and r["c0_tarih"] != r["c0_beklenen"]]
    return {
        "gunler": o["gunler"], "evren": o["evren"], "hisse_gun": len(hs), "yok": {k: sum(1 for r in yok if r["yok"] == k)
                                                                              for k in ("seri", "0956")},
        "c0_tarih_kayik": len(c0_kayik),
        "d1001_bp": _q([r.get("d1001") for r in hs]), "d1005_bp": _q([r.get("d1005") for r in hs]),
        "xu030_d1001_bp": _q([r.get("d1001") for r in xu]), "xu030_esit": sum(1 for r in xu if r.get("esit")),
        "esit_0956": len(esit), "esit_1001": sum(1 for r in hs if r.get("esit1001")),
        "esit_1005": sum(1 for r in hs if r.get("esit1005")),
        "esit_d1005_bp": _q([r.get("d1005") for r in esit]), "esit_degil_d1005_bp": _q([r.get("d1005") for r in esit_degil]),
        "esit_ilk_degisen": [[r["gun"], r["hs"], r.get("c0"), r.get("p956"), r.get("p1001"), r.get("ilk_degisen")]
                             for r in esit],
        "bosluk_bp_esit_degil": _q([abs(r["bosluk_bp"]) for r in esit_degil if "bosluk_bp" in r]),
    }


def olay_etkisi() -> dict:
    """Arşiv L1/L2/L4 olaylarında A0/A1/A2 ile fz_bp (yalnız sonucu dolmuş ve haric olmayanlar)."""
    gunler = AK.islem_gunleri()
    out = {k: {"A0": [], "A1": [], "A2": [], "A0_kayit": [], "degisen_A2": [], "gun": []} for k in ("L1", "L2", "L4")}
    for p in sorted(AK.ARSIV.glob("*.json")):
        a = _oku(p)
        for kod in ("L1", "L2", "L4"):
            for x in ((a.get("liste") or {}).get(kod) or []):
                if "fz_bp" not in x or x.get("haric"):
                    continue
                s = x.get("sonuc_gun") or AK._sonraki(a["gun"], gunler, 1)
                j = _oku(AK.ANLIK / s / "fiyat_1dk.json")
                f, onc = j.get("f") or {}, j.get("onceki") or {}
                d, xu = f.get(x["hs"]) or {}, f.get("XU030") or {}
                if not d or not xu:
                    continue
                X = AK._vek(xu, 1090)
                c, xc = AK._kapanis(d), AK._kapanis(xu)
                v = {}
                for mod in ("A0", "A1", "A2"):
                    t = ac_tanim(d, mod, onc.get(x["hs"]))
                    if not t or not c or not xc:
                        break
                    m, o = t
                    xo = AK._acilis(xu, 1090) if mod == "A0" else (float(X[m]) if np.isfinite(X[m]) else None)
                    if not xo:
                        break
                    v[mod] = YON[kod] * ((c / o - 1) - (xc / xo - 1)) * 1e4
                if len(v) < 3:
                    continue
                R = out[kod]
                for mod in ("A0", "A1", "A2"):
                    R[mod].append(v[mod])
                R["A0_kayit"].append(x["fz_bp"]); R["gun"].append(s)
                if abs(v["A2"] - v["A0"]) > 0.05:
                    R["degisen_A2"].append([a["gun"], s, x["hs"], round(v["A0"], 1), round(v["A2"], 1)])
    son = {}
    for kod, R in out.items():
        n = len(R["A0"])
        if not n:
            son[kod] = {"n": 0}; continue
        a0, a1, a2, k = (np.array(R[m]) for m in ("A0", "A1", "A2", "A0_kayit"))
        g = np.array(R["gun"])

        def tg(v):   # gün kümeli t: gün ortalamaları üzerinden
            u = np.array([v[g == x].mean() for x in np.unique(g)])
            return round(float(u.mean() / (u.std(ddof=1) / np.sqrt(len(u)))), 2) if len(u) > 2 and u.std(ddof=1) > 0 else None

        son[kod] = {"n": n, "gun": int(len(np.unique(g))), "kayit_esles_A0": int(np.sum(np.abs(a0 - k) <= 1.01)),
                    "A0_ort": round(float(a0.mean()), 1), "A0_tG": tg(a0),
                    "A1_ort": round(float(a1.mean()), 1), "A1_tG": tg(a1),
                    "A2_ort": round(float(a2.mean()), 1), "A2_tG": tg(a2),
                    "A1_eksi_A0_ort": round(float((a1 - a0).mean()), 1), "A1_eksi_A0_mutlak_p50": round(float(np.median(np.abs(a1 - a0))), 1),
                    "A2_degisen": R["degisen_A2"]}
    return son


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--gun", type=int, default=30)
    ap.add_argument("--yaz", default=None)
    a = ap.parse_args()
    o = olc(a.gun)
    oz = ozet(o)
    ol = olay_etkisi()
    print(json.dumps({k: v for k, v in oz.items() if k != "esit_ilk_degisen"}, ensure_ascii=False))
    print("esit_0956 ayrinti (gun, hs, c0, p956, p1001, ilk_degisen[dk, fiyat, bp]):")
    for r in oz["esit_ilk_degisen"]:
        print("  ", r)
    for kod, v in ol.items():
        print(kod, json.dumps({k: x for k, x in v.items() if k != "A2_degisen"}, ensure_ascii=False))
        for r in v.get("A2_degisen") or []:
            print("    A2 degisen:", r)
    if a.yaz:
        Path(a.yaz).write_text(json.dumps({"ozet": oz, "olay": ol, "satir": o["satir"]}, ensure_ascii=False, indent=1), encoding="utf-8")
        print("yazildi", a.yaz)


if __name__ == "__main__":
    main()
