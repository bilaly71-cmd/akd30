"""AKD30-ILKSAAT-2312 kartının ölçüsü (23.12.2026). Salt okur.
Olay = veri/ilk_saat_kayit.jsonl'de oranı ≥ 2 olan (gün, hisse); yalnız ölçülen 52 hisse, 'gec' damgasız, T ≥ kartın başlangıcı.
Sonuç = 11:01-18:10 arasında 1 dakikalık yüksek ya da düşük, kayıttaki 11:00 fiyatının ±%2'sine değdi mi. Ölçü = değdi − kayıttaki "normal" ihtimal.
Varsayılan komut yalnız SAYIM basar; ortalama ancak kartın bakış gününde (--bakis) ve yalnız o güne kadarki ilk n olaylı günle hesaplanır.

Kullanım: python olcu_ilk_saat.py | --bakis | --gecmis (D3 döneminde aynı ölçü; kart yazılırken güç hesabı için)"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ilk_saat as I
from olcu_degme import tislem

KART = I.KOK / "onkayit/AKD30-ILKSAAT-2312.json"
RED_PUAN, KALIBRE_PUAN = .05, .12


def degdi(j: dict | None, h: str, P: float) -> bool | None:
    """None: gün yarım, dosya yok ya da hissenin dakikası eksik."""
    o = {k: v for k, v in (((j or {}).get("ohl") or {}).get(h) or {}).items() if "11:00" < k <= "18:10" and v}
    if len(o) < 200 or max(o) < "17:55":
        return None
    return bool(max(v[1] for v in o.values()) >= P * 1.02 - 1e-9 or min(v[2] for v in o.values()) <= P * .98 + 1e-9)


def olaylar(kayitlar: list[dict], kart: dict, S, oku=lambda g: I._oku(I.ANLIK / g / "fiyat_1dk.json")) -> list[dict]:
    """Kapanmış olaylar. Seansı bitmemiş gün ve verisi eksik hisse 'y': None ile döner."""
    out = []
    for k in sorted(kayitlar, key=lambda k: k["gun"]):
        if k["gun"] < kart["baslangic"] or k.get("gec") or k["gun"] in kart["haric"]:
            continue
        L = [(h, v) for h, v in k["h"].items() if v[0] >= I.ESIK_KAT and h in S]; j = oku(k["gun"]) if L else None
        out += [{"gun": k["gun"], "h": h, "oran": v[0], "p0": v[2] / 100, "p1": v[3] / 100, "y": degdi(j, h, v[1])} for h, v in L]
    return out


def olc(L: list[dict]) -> dict:
    g = np.array([x["gun"] for x in L]); y, p0, p1 = (np.array([x[k] for x in L], float) for k in ("y", "p0", "p1")); o, t, n = tislem(y - p0, g); ug = np.unique(g); ilk = g < ug[len(ug) // 2]
    return {"gun": n, "olay": len(L), "degen": round(y.mean(), 3), "normal": round(p0.mean(), 3), "bugun": round(p1.mean(), 3), "fark": round(o, 3), "t": round(t, 2),
            "yari": [round(float((y - p0)[s].mean()), 3) for s in (ilk, ~ilk)], "brier_normal_bugun": [round(float(((y - p) ** 2).mean()), 4) for p in (p0, p1)]}


def hukum(r: dict, t_esik: float) -> str:
    if r["fark"] <= RED_PUAN:
        return "RED"
    return "KABUL" if r["t"] >= t_esik and min(r["yari"]) > 0 else "BELIRSIZ"


def main() -> None:
    kart, M = I._oku(KART), I._oku(I.MODEL)
    if "--gecmis" in sys.argv:
        _, H = I.ogren(); b = np.array(M["b"]); X0 = H["X"].copy(); X0[..., 8:] = 0
        p0, p1 = (np.round(I.ihtimal(np.nan_to_num(X) @ b, M), 2) for X in (X0, H["X"])); s = H["m"] & (np.round(np.exp(np.nan_to_num(H["x2"])), 2) >= I.ESIK_KAT)
        for ad, q in (("ogrenme", s & H["og"]), ("sinama", s & ~H["og"])):
            print(ad, json.dumps(olc([{"gun": g, "y": y, "p0": a, "p1": c} for g, y, a, c in zip(H["G"][q], H["olay"][q], p0[q], p1[q])]), ensure_ascii=False))
        return
    try:
        kayit = [json.loads(x) for x in I.KAYIT.read_text(encoding="utf-8").splitlines() if x.strip()]
    except OSError:
        kayit = []
    L = [x for x in olaylar(kayit, kart, set(M["S"])) if x["y"] is not None]; gunler = sorted({x["gun"] for x in L}); plan = kart["kapi_bakis"]["plan"][0]
    print(f"kayıtlı gün {len(kayit)}, olaylı kapanmış gün {len(gunler)}, olay {len(L)}; bakışlar {plan}")
    n = max((p for p in plan if p <= len(gunler)), default=None)
    if "--bakis" in sys.argv:
        if n is None:
            raise SystemExit("bakış günü gelmedi; ortalama hesaplanmaz")
        r = olc([x for x in L if x["gun"] in set(gunler[:n])]); e = kart["kapi_bakis"]["esik"][0][plan.index(n)]["t"]
        print(json.dumps({**r, "t_esik": e, "hukum": hukum(r, e), "sayi_kalibre": abs(r["degen"] - r["bugun"]) <= KALIBRE_PUAN}, ensure_ascii=False))


if __name__ == "__main__":
    try: sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception: pass
    main()
