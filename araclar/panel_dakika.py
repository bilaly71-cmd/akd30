"""Dakika paneli (22.12.2026, PROMPT_2212_DAKIKA iş 1). Bir kez kurulur, veri/dakika2212/*.npy (git'e girmez).
Diziler [gün, hisse, dakika 09:55..18:10]: P fiyat (ileri dolu), H gün başından işlem TL, F [.., oyuncu] gün başından net TL.
Anlık görüntü yoksa NaN (BIST30 en çok 3 dk, diğerleri 7 dk eski görüntü kullanılır): boşluk akış sanılmaz.
Seri dosyası HHMM = görüntünün alındığı dakika; P[m] = m dakikasında kapanan 1 dk mum. İleriye bakan sütun yok.
Kullanım: python panel_dakika.py   (4 süreç, ~1 dk)"""
import concurrent.futures as cf
import json
from pathlib import Path

import numpy as np

import akd30_kitap as A
import evren
from kurum_seyir import YABANCI

YER = Path(__file__).resolve().parents[1] / "veri/dakika2212"
M0, M1 = 595, 1090
NM = M1 - M0 + 1
OYUNCU = {"BofA": ("MLB",), "Ak": ("AKM",), "Ters": ("IYM", "GRM", "AYX"), "Midas": ("MDS",), "Yabanci": tuple(sorted(YABANCI))}


def gun_panel(a: tuple[str, list[str]]) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    g, hs = a
    c = A.gun_veri(g, M1); fj = A.fiyat(g, bugun="-")
    P = np.full((len(hs), NM), np.nan, "f4"); H = P.copy(); F = np.full((len(hs), NM, len(OYUNCU)), np.nan, "f4")
    m = np.arange(M0, M1 + 1)
    for i, h in enumerate(hs):
        if h in fj:
            P[i] = A._vek(fj[h], M1)[M0:M1 + 1]
        kay, tol = (c["s1"], 3) if h in c["s1"] else (c["s5"], 7)
        sn = sorted((v for v in kay.get(h, {}).values() if v[0] <= M1), key=lambda v: v[0])
        if len(sn) < 3:
            continue
        hac = np.array([v[1] for v in sn]); tut = hac >= np.r_[0.0, np.maximum.accumulate(hac)[:-1]]
        sn = [v for v, k in zip(sn, tut) if k]; hac = hac[tut]
        t = np.array([v[0] for v in sn]); j = np.searchsorted(t, m, side="right") - 1
        ok = (j >= 0) & (m - t[np.clip(j, 0, None)] <= tol)
        net = np.array([[sum(v[3].get(k, (0, 0))[1] for k in ks) for ks in OYUNCU.values()] for v in sn], float)
        H[i, ok] = hac[j[ok]]; F[i, ok] = net[j[ok]]
    if g in A.HARIC_ARALIK:
        x, y = (q - M0 for q in A.HARIC_ARALIK[g]); H[:, x:y + 1] = np.nan; F[:, x:y + 1] = np.nan; P[:, x:y + 1] = np.nan
    return P, H, F


def kur() -> None:
    gl = [g for g in A.islem_gunleri() if "2026-11-02" <= g < "2026-12-22" and g not in A.HARIC_GUN]
    hs = sorted({h for g in (gl[0], gl[-1]) for h in A.fiyat(g, bugun="-")} - {"XU030"})
    with cf.ProcessPoolExecutor(4) as ex:
        r = list(ex.map(gun_panel, [(g, hs) for g in gl]))
    YER.mkdir(parents=True, exist_ok=True)
    for ad, k in (("P", 0), ("H", 1), ("F", 2)):
        np.save(YER / f"{ad}.npy", np.stack([x[k] for x in r]))
    xu = np.stack([A._vek(A.fiyat(g, bugun="-").get("XU030", {}), M1)[M0:M1 + 1] for g in gl]); np.save(YER / "XU.npy", xu)
    (YER / "eksen.json").write_text(json.dumps({"gun": gl, "hs": hs, "b30": [h in evren.BIST30 for h in hs], "oyuncu": list(OYUNCU)}), encoding="utf-8")


def oku() -> dict:
    d = {k: np.load(YER / f"{k}.npy") for k in ("P", "H", "F", "XU")}
    d.update(json.loads((YER / "eksen.json").read_text(encoding="utf-8"))); d["b30"] = np.array(d["b30"])
    return d


if __name__ == "__main__":
    kur(); d = oku(); print(len(d["gun"]), "gün", len(d["hs"]), "hisse", d["b30"].sum(), "BIST30", {k: (d[k].shape, round(float(np.isfinite(d[k]).mean()), 3)) for k in ("P", "H", "F")})
