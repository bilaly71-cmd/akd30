"""FIRSAT KARNE: veri/firsat_kural.json'daki donmus kural K_BILANCO_IC_KISA'yi yalniz dondurma tarihinden SONRAKI tepki gunlerinde puanlar (OOS).
Dondurma oncesi gozlemler ayri satir (sayilmaz). python firsat_karne.py [--yaz]  ->  veri/firsat_karne.json
Not: bilanco_tarih.txt'yi bilanco_tazele.py her aksam ve sabah tazeler (23.12); bos karne 'bekliyor' der, uydurmaz."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import evren  # noqa: E402
import firsat_gunluk as fg  # noqa: E402

AKD = Path(__file__).resolve().parents[1]
KURAL = AKD / "veri/firsat_kural.json"
CIKTI = AKD / "veri/firsat_karne.json"


def ic_getiri(P: dict, h: str, i: int) -> float | None:
    C, O = P["kapanis"], P["acilis"]
    try:
        v = float((C[h].iloc[i] / O[h].iloc[i] - 1) - (C["XU100"].iloc[i] / O["XU100"].iloc[i] - 1))
    except (ZeroDivisionError, ValueError, KeyError):
        return None
    return v if np.isfinite(v) and abs(v) <= 0.25 else None


def karne(P: dict, kural: dict | None = None, uye: bool = True) -> dict:
    kural = kural or json.loads(KURAL.read_text(encoding="utf-8"))
    don = pd.Timestamp(kural["dondurma"])
    mal = next(k["maliyet"] for k in kural["kurallar"] if k["id"] == "K_BILANCO_IC_KISA")
    C = P["kapanis"]
    oos, once = [], []
    for h, q, z in fg.bilanco_olaylar():
        if h not in C.columns:
            continue
        r = fg.tepki_gunu(z, C.index)
        if r is None or r not in C.index or r < don or (uye and h not in evren.liste(r)):   # kural BIST30 içindir: o günün listesi
            continue
        x = ic_getiri(P, h, C.index.get_loc(r))
        if x is None:
            continue
        (oos if r > don else once).append({"hisse": h, "gun": str(r.date()), "ic": round(x, 4), "kisa_net": round(-x - mal, 4)})
    def ozet(l):
        a = np.array([e["kisa_net"] for e in l])
        return {"n": len(l), "kisa_net_ort": round(float(a.mean()), 4) if len(a) else None, "isabet": round(float((a > 0).mean()), 3) if len(a) else None}
    return {"dondurma": kural["dondurma"], "oos": ozet(oos), "oos_olay": oos, "dondurma_gunu_gozlem": ozet(once), "dondurma_gunu_olay": once,
            "durum": "bekliyor (OOS olay yok)" if not oos else "puanlaniyor"}


def main(argv=None) -> int:
    arg = list(argv if argv is not None else sys.argv[1:])
    k = karne(fg.fiyat_yukle())
    print(json.dumps(k, ensure_ascii=False, indent=1))
    if "--yaz" in arg:
        CIKTI.write_text(json.dumps(k, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
