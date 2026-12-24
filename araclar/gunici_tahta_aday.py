"""TAHTA ADAYLARI (11.11.2026, oyun okuyucu oturumundan aktarim). Canli kurali DEGISTIRMEZ; yalniz OKUR.
Kaynak: referans/tahta_bilgisi.md (nego/toptan alim sinyal sayilmaz; Lefevre "yuklu alim + fiyat kipirdamiyor"; kapanis oyunu).
Canli v2+v4 girislerini 4 aday ayrimla boler: gec giris (>=16:30), emilim (|fiyat15|<%0,1), BLOK (grup 15 dk akisinin >%50'si tek dakikada), vurguncu cift.
python gunici_tahta_aday.py   -> ekrana (in-sample; hukum >=20 gun, ~04.12)
Bulgu 11.11 (8 gun, n97): gec n8 +8,5 (2/4 gun); emilim n16 +15,5; BLOK n35 +6,6 isabet %40 vs diger +29,9 %65 AMA ilk4 gun ters (+38,6 vs +22,6),
esik 0,3'te yok, 5 aday denendi (coklu test) -> KURAL DEGIL; golge: 12.11+ OOS, tek kural: blok_orani > 0,5."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import firsat_dakika as fd  # noqa: E402
import firsat_gunici as gi  # noqa: E402
import gunici_ogren as go  # noqa: E402

W = 15
ESIK = 0.5   # BLOK golge kurali: dondu 11.11, degistirme


def ozellik(v: dict, j: int, t: int) -> dict:
    fa = v["fiyat"]
    f15 = float(fa[j] / fa[j - W] - 1) if j >= W and fa[j - W] > 0 else float("nan")
    grp = sum(np.nan_to_num(v["net"][k]) for k in gi.KURUMLAR if k in v["net"])
    d = np.diff(grp[max(0, j - W):j + 1]); tot = float(d.sum())
    oran = float(d.max() / tot) if tot > 0 else 9.0
    return {"gec": t >= 16 * 60 + 30, "emilim": bool(abs(f15) < 0.001) if f15 == f15 else False, "blok_oran": oran, "blok": oran > ESIK}


def main() -> int:
    kural = json.loads(gi.KURAL.read_text(encoding="utf-8"))
    S = []
    for g in fd.gunler():
        T, D = fd.gun_yukle(g)
        if len(D) < 10:
            continue
        for s in go.gun_sim(g, T, D, kural):
            s.update(ozellik(D[s["h"]], s["j"], s["t"])); S.append(s)
    print("taban", go.ozet(S))
    for ad in ("gec", "emilim", "blok"):
        print(f"{ad:7s} EVET ", go.ozet([x for x in S if x[ad]]))
        print(f"{'':7s} HAYIR", go.ozet([x for x in S if not x[ad]]))
    gl = sorted({x["gun"] for x in S})
    for g in gl:
        a = [x["bp"] for x in S if x["gun"] == g and x["blok"]]; b = [x["bp"] for x in S if x["gun"] == g and not x["blok"]]
        print(g, "blok", len(a), round(float(np.mean(a)), 1) if a else None, "| diger", len(b), round(float(np.mean(b)), 1) if b else None)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
