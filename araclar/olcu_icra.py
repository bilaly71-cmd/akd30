"""İcra ölçüsü (22.12.2026, PROMPT_2212_STRATEJI madde 4c). Sinyal yok: BIST100'ün her hisse-günü için "alacaksan / satacaksan ne zaman" maliyeti.
Müzayede tek fiyatlı (yarım spread 0); sürekli seansta piyasa emri yarım fiyat adımı öder (sözleşme veri/islem_maliyet.json).
A) Giriş: 09:56 müzayedede al ↔ 10:01, 10:15, 10:30, 11:00'de piyasa emriyle al. fark = geç alış maliyeti − müzayede maliyeti (bp; + = müzayede ucuz).
B) Çıkış: 18:05 müzayedede sat ↔ 17:30, 17:55'te piyasa emriyle sat. fark = müzayede geliri − erken satış geliri (+ = müzayede iyi).
Fiyat kayması XU030'dan arındırılmış da yazılır (endeksin o günkü yönü icra başarısı sanılmasın). Kapasite: emir ≤ müzayede TL'sinin %10'u.
Kullanım: python olcu_icra.py. Canlı zincir import etmez."""
from __future__ import annotations

import json

import numpy as np

import acilis_hacim as AH
import akd30_kitap as A
import karne_olcu as KO

GIRIS, CIKIS = (601, 615, 630, 660), (1050, 1075)


def _satir(x: dict) -> dict:
    v = np.array(list(x.values()))
    return {"gun": len(v), "ort": round(float(v.mean()), 1), "t": round(KO.t_ort(v) or 0, 2), "sd": round(float(v.std(ddof=1)), 1)}


def olc() -> dict:
    S = KO.sozlesme(); R: dict = {}; kap = {"a": [], "k": []}; adim = []; yutma = {}
    for g in A.islem_gunleri():
        if g in A.HARIC_GUN or g < "2026-11-02":
            continue
        f = A.fiyat(g); X = A._vek(f.get("XU030") or {}, 1090)
        if not np.isfinite(X[1075]):
            continue
        by: dict = {}
        for h, d in f.items():
            if h == "XU030":
                continue
            P = A._vek(d, 1090); o, c = A._acilis(d, 600), P[1090]
            s = KO.adim_bp(float(P[700]), S) if np.isfinite(P[700]) else None
            if not (o and s and np.isfinite(c) and np.isfinite(X[596])):
                continue
            ys = s / 2; adim.append(s)
            for m in GIRIS:
                if np.isfinite(P[m]):
                    w = (P[m] / o - 1) * 1e4; xu = (X[m] / X[596] - 1) * 1e4
                    by.setdefault(("giris", m, "ham"), []).append(w + ys); by.setdefault(("giris", m, "xu"), []).append(w - xu + ys)
            for m in CIKIS:
                w = (c / P[m] - 1) * 1e4; xu = (X[1090] / X[m] - 1) * 1e4
                by.setdefault(("cikis", m, "ham"), []).append(w + ys); by.setdefault(("cikis", m, "xu"), []).append(w - xu + ys)
        for k, v in by.items():
            R.setdefault(k, {})[g] = float(np.mean(v)); yutma.setdefault(k, []).append(float(np.std(v)))
        for h, r in (AH.oku(g) or {}).items():
            if isinstance(r, dict):
                for a in ("a", "k"):
                    if r.get(a + "_tl"):
                        kap[a].append(float(r[a + "_tl"]))
    out = {"adim_bp_medyan": round(float(np.median(adim)), 1), "hisse_gun": len(adim)}
    for k in sorted(R):
        out[f"{k[0]} {A._an(k[1])} {k[2]}"] = {**_satir(R[k]), "hisse_ici_sd": round(float(np.mean(yutma[k])), 0)}
    for a, ad in (("a", "açılış"), ("k", "kapanış")):
        v = np.array(kap[a])
        if len(v):
            out[f"kapasite {ad}"] = {"n": len(v), "p10_tl": round(float(np.quantile(v, .1))), "p50_tl": round(float(np.median(v))),
                                     **{f"emir_{e // 1000}K_sigar": round(float((e <= .1 * v).mean()), 2) for e in AH.EMIR_MERDIVEN}}
    return out


if __name__ == "__main__":
    for k, v in olc().items():
        print(k, json.dumps(v, ensure_ascii=False))
