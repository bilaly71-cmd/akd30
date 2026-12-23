"""Kıyas tabanı: kısa kuralların farkı XU030'a mı, aynı anda aynı pencerede işaretsiz hisselere mi karşı? (22.12; 23.12 akşam zincirinde)

Kullanım: python olcu_evren_taban.py [--yaz]
--yaz → akd30_pano/evren_fark.json {gun, uretim, kural: {kod: [fark bp, gün-t, gün]}}: keşif sonrası günler, + = liste geride kaldı.
Okuyan: akd30_kitap.evren_fark (Kitap karnesi + karar şeridinin FREN şartı). Eskiden akd30_karar.EVREN elle yazılıyordu.
"""
from __future__ import annotations

import datetime as dt
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import akd30_kitap as A  # noqa: E402

KURALLAR = ("L1", "L2", "G1", "G2")
MIN_GUN = 10     # daha az günle yazılmaz: okuyan eldeki eski değerle sürer


def t(v):
    v = np.array(v, dtype=float)
    return (round(float(v.mean()), 1), round(float(v.mean() / (v.std(ddof=1) / len(v) ** .5)), 2)) if len(v) > 2 and v.std(ddof=1) > 0 else None


def olc() -> dict[str, list[tuple]]:
    """{kod: [(gün, XU030'a göre bp, işaretsiz hisselere göre bp)]}; gün portföyü, kuralın yönüyle işaretli."""
    R: dict[str, list[tuple]] = {k: [] for k in KURALLAR}
    for p in sorted(A.ARSIV.glob("*.json")):
        a = A._oku(p)
        D = (a or {}).get("gun")
        if not D or D in A.HARIC_GUN:
            continue
        for k in ("L1", "L2"):
            x = [o for o in ((a.get("liste") or {}).get(k) or []) if o.get("fz_bp") is not None and not o.get("haric")]
            if not x:
                continue
            f = A.fiyat(x[0]["sonuc_gun"])
            al = {o["hs"] for o in x}
            ev = [v for v in (A._oc(f, h) for h in (a.get("mlb") or {}) if h != "XU030" and h not in al) if v is not None]
            r = [v for v in (A._oc(f, o["hs"]) for o in x) if v is not None]
            xu = A._oc(f, "XU030")
            if ev and r and xu is not None:
                R[k].append((D, A.YON[k] * (np.mean(r) - xu) * 1e4, A.YON[k] * (np.mean(r) - np.mean(ev)) * 1e4))
        V = None
        for k in ("G1", "G2"):
            ol = [o for o in a.get("gunici") or [] if o["k"] == k and o.get("fz_bp") is not None and not o.get("haric")]
            if not ol:
                continue
            if V is None:
                V = {h: A._vek(d, 1090) for h, d in A.fiyat(D).items()}
            u = []
            for o in ol:
                m = A._dk(o["an"]) + 1
                j = min(m + A.UFUK[k], 1090)

                def g(h, m=m, j=j):
                    return V[h][j] / V[h][m] - 1
                uni = [h for h in (a.get("mlb") or V) if h in V and h not in ("XU030", o["hs"])]
                e = [v for v in (g(h) for h in uni) if np.isfinite(v)]
                if o["hs"] in V and e and np.isfinite(g(o["hs"])):
                    u.append((A.YON[k] * (g(o["hs"]) - g("XU030")) * 1e4, A.YON[k] * (g(o["hs"]) - np.mean(e)) * 1e4))
            if u:
                R[k].append((D, *np.mean(u, 0)))
    return R


def ozet(R: dict[str, list[tuple]]) -> dict[str, list]:
    """Sayfaya inen: keşif sonrası günlerde işaretsiz hisselere göre fark. L1 uzun kural, FREN şartına girmez: yazılmaz."""
    out = {}
    for k in ("L2", "G1", "G2"):
        x = [r[2] for r in R[k] if r[0] > A.KESIF_BITIS[k]]
        s = t(x) if len(x) >= MIN_GUN else None
        if s:
            out[k] = [s[0], s[1], len(x)]
    return out


def main(argv: list[str]) -> int:
    R = olc()
    for k, v in R.items():
        o = [x for x in v if x[0] > A.KESIF_BITIS[k]]
        print(k, "tüm gün", len(v), "XU", t([x[1] for x in v]), "evren", t([x[2] for x in v]),
              "| ileri", len(o), "XU", t([x[1] for x in o]), "evren", t([x[2] for x in o]))
    if "--yaz" in argv:
        oz, gun = ozet(R), max((r[0] for v in R.values() for r in v), default=None)
        if not oz:
            print("evren_fark: yeterli gün yok, dosya yazılmadı")
            return 1
        A._yaz(A.PANO / "evren_fark.json", {"gun": gun, "uretim": dt.datetime.now().isoformat(timespec="seconds"), "kural": oz})
        print("evren_fark:", gun, json.dumps(oz))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
