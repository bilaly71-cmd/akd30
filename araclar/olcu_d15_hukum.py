"""D15 hüküm ölçüsü (16.12.2026, GELISIM_4x20 D15): bekleyen gölge kurallara ön kayıtlı kapılarıyla hüküm.

SALT OKUR. Canlı modüle bağlı değil, canlı dosya yazmaz; yalnız `_tmp/d15_blok.json` önbelleği (BLOK gün simi yavaş).
Ölçü sözleşmesi (karne_olcu.py yardımcıları, değiştirilmeden import): getiri XU030 fazlası, yönlü bp; kayma-net =
fazla − komisyon(0) − 1 fiyat adımı gidiş-dönüş (veri/islem_maliyet.json); birim GÜN PORTFÖYÜ (günün olayları eşit
ağırlık → bir gözlem), tG = gün serisinin t'si; MDE20 = 2,80·sdG/√20. 17.11 tamamı ve 16.11 12:40-14:43 yok
(akd30_kitap HARIC_*; pencere değen olay atılır).

HÜKÜM KURALI (veri görülmeden yazıldı, 16.12 03:20; 5 aday çoklu test → t ≥ 2,5):
  işlem kartı (kapanış itişi):  OOS gün < 20 → BELİRSİZ (kalan gün) · kayma-net gün ort > 0 VE tG(kayma-net) ≥ 2,5 → TERFİ
                                ÖNERİSİ · kayma-net ≤ 0 → RED · arada → BELİRSİZ.
  süzgeç (CFAR, BLOK):          fark = tutulan kol − atılan kol (gün-eşli, kayma-net), önceden yazılı yönde.
                                OOS gün < 20 → BELİRSİZ · fark > 0 VE t(fark) ≥ 2,5 VE tutulan kol kayma-net > 0 → TERFİ
                                ÖNERİSİ · fark ≤ 0 → RED · arada → BELİRSİZ.
OOS başlangıcı = mühür: kapanış itişi 13.11 (02-12.11 geri dolduruldu = in-sample), CFAR 16.11 (eşik tablosu 13.11 akşamı),
BLOK 12.11 (TAHTA_AKTARIM.md:16-17).

Kullanım: python araclar/olcu_d15_hukum.py [--json] [--blok-yeniden]
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import karne_olcu as KO  # noqa: E402

AKD = Path(__file__).resolve().parents[1]
IZLEME = AKD / "veri/izleme_karne.jsonl"
ONB = AKD / "_tmp/d15_blok.json"
TG_KAPI, GUN_MIN = 2.5, 20
MUHUR = {"itis": "2026-11-13", "cfar": "2026-11-16", "blok": "2026-11-12"}


def _dk(s: str) -> int:
    h, m = s.split(":")[:2]
    return int(h) * 60 + int(m)


def _son_le(d: dict | None, an: str):
    if not d:
        return None
    k = [x for x in d if x <= an]
    return d[max(k)] if k else None


def _medyan(x):
    x = [v for v in x if v is not None and np.isfinite(v)]
    return float(np.median(x)) if x else None


def _kuyruksuz(olay: list[dict], alan: str = "kn", k: int = 5) -> float | None:
    """§10 eki (b): en iyi k olay çıkarılınca gün portföyü ortalaması."""
    s = sorted(olay, key=lambda o: o[alan], reverse=True)[k:]
    g = KO.gun_portfoyu(s, alan)
    return float(np.mean(list(g.values()))) if g else None


def kart(olay: list[dict], S: dict) -> dict:
    """KO.olcu + medyan + kuyruksuz + MAE/MFE medyanı (kazanan/kaybeden ayrı)."""
    if not olay:
        return {"n": 0, "gun": 0}
    d = KO.olcu(olay, S)
    d["medyan_olay_kn"] = _medyan([o["kn"] for o in olay])
    d["kuyruksuz5_kn"] = _kuyruksuz(olay)
    for ad, sec in (("kaz", [o for o in olay if o["fz"] > 0]), ("kay", [o for o in olay if o["fz"] <= 0])):
        d[f"{ad}_n"] = len(sec)
        d[f"{ad}_mae"] = _medyan([o.get("mae") for o in sec])
        d[f"{ad}_mfe"] = _medyan([o.get("mfe") for o in sec])
    return d


def fark(tut: list[dict], at: list[dict]) -> dict:
    """Gün-eşli fark (kayma-net ve brüt): yalnız iki kolun da olduğu günler."""
    a, b = KO.gun_portfoyu(tut, "kn"), KO.gun_portfoyu(at, "kn")
    ab, bb = KO.gun_portfoyu(tut, "fz"), KO.gun_portfoyu(at, "fz")
    ort = sorted(set(a) & set(b))
    x = [a[g] - b[g] for g in ort]
    xb = [ab[g] - bb[g] for g in ort]
    return {"gun": len(ort), "fark_kn": float(np.mean(x)) if x else None, "t_fark": KO.t_ort(x),
            "fark_brut": float(np.mean(xb)) if xb else None, "t_fark_brut": KO.t_ort(xb),
            "arti_gun": int(sum(v > 0 for v in x)),
            "mde20": 2.80 * float(np.std(x, ddof=1)) / math.sqrt(20) if len(x) > 1 else None}


def hukum_islem(d: dict) -> str:
    if d.get("gun", 0) < GUN_MIN:
        return f"BELİRSİZ (OOS {d.get('gun', 0)} gün; {GUN_MIN - d.get('gun', 0)} gün kaldı)"
    if d["kayma_net"] > 0 and (d.get("tG_kn") or 0) >= TG_KAPI:
        return "TERFİ ÖNERİSİ"
    return "RED" if d["kayma_net"] <= 0 else "BELİRSİZ"


def hukum_suzgec(f: dict, tut: dict) -> str:
    if f["gun"] < GUN_MIN:
        return f"BELİRSİZ (eşli OOS {f['gun']} gün; {GUN_MIN - f['gun']} gün kaldı)"
    if f["fark_kn"] > 0 and (f["t_fark"] or 0) >= TG_KAPI and tut.get("kayma_net", -1) > 0:
        return "TERFİ ÖNERİSİ"
    return "RED" if f["fark_kn"] <= 0 else "BELİRSİZ"


# ---------------------------------------------------------------- a) kapanış itişi (akd30_izleme.py:3-7)
def itis_olaylari(S: dict, sab: dict) -> list[dict]:
    gunler = KO._islem_gunleri()
    sonraki = {g: gunler[i + 1] for i, g in enumerate(gunler[:-1])}
    out = []
    for sat in IZLEME.read_text(encoding="utf-8").splitlines():
        if not sat.strip():
            continue
        s = json.loads(sat)
        g = s["gun"]
        # sonuç ertesi gün 10:00: o gün ya da ertesi gün dışlıysa (17.11) olay yok; 16.11 kapanış penceresi deliğe değmez
        if g in sab["HARIC_GUN"] or sonraki.get(g) in sab["HARIC_GUN"]:
            continue
        f = KO.fiyat_gun(g)
        x0, x1 = _son_le(f.get("XU030"), "18:10"), None
        for i, r in enumerate((s.get("kapanis") or {}).get("liste") or []):
            if r.get("fz_bp") is None:
                continue
            y = 1 if r["itis_bp"] > 0 else -1
            p = _son_le(f.get(r["h"]), "18:10")
            o = {"kart": "itis", "gun": g, "hs": r["h"], "sira": i, "yon": -y, "fz": float(r["fz_bp"]),
                 "ham": float(r["gece_bp"]), "itis": float(r["itis_bp"]), "xg": (float(r["fz_bp"]) - float(r["gece_bp"])) / y,
                 "fiyat": p}
            o["kayma"], o["adim_bp"] = KO.kayma_bp(p, S), KO.adim_bp(p, S)
            out.append(o)
    return out


# ---------------------------------------------------------------- b) CFAR (U_U2_alarm.md:20-31; +30 dk, XU030 fazlası yönlü)
def cfar_olaylari(S: dict, sab: dict, ufuk: str = "30") -> list[dict]:
    out, gor = [], set()
    for p in sorted(KO.ALARM.glob("20??-??-??.json")):
        d = json.loads(p.read_text(encoding="utf-8"))
        g = d.get("gun") or p.stem
        for i, r in enumerate(d.get("sonuclar") or []):
            if r.get("id") in gor or not r.get("an") or r.get("yon") not in ("yukari", "asagi") or not r.get("cfar"):
                continue
            u = (r.get("u") or {}).get(ufuk) or {}
            m = _dk(r["an"])
            if u.get("durum") != "tamam" or u.get("fazla") is None or KO.haric_mi(g, m, int(ufuk), sab):
                continue
            gor.add(r.get("id"))
            yon = 1 if r["yon"] == "yukari" else -1
            o = {"kart": "cfar", "gun": g, "hs": r.get("hisse"), "m": m, "sira": (m, i), "yon": yon, "tip": r.get("tip"),
                 "gecti": int(r["cfar"].get("gecti") or 0), "fz": yon * float(u["fazla"]) * 100,
                 "ham": yon * float(u["getiri"]) * 100 if u.get("getiri") is not None else None,
                 "fiyat": r.get("fiyat") or u.get("fiyat")}
            P = KO.vek(KO.fiyat_gun(g).get(o["hs"]))
            i1 = min(m + int(ufuk), KO.KAP)
            if m < KO.N and np.isfinite(P[m]) and P[m] > 0:
                yol = yon * (P[m:i1 + 1] / P[m] - 1) * 1e4
                yol = yol[np.isfinite(yol)]
                if len(yol):
                    o["mae"], o["mfe"] = float(yol.min()), float(yol.max())
            o["kayma"], o["adim_bp"] = KO.kayma_bp(o["fiyat"], S), KO.adim_bp(o["fiyat"], S)
            out.append(o)
    return out


# ---------------------------------------------------------------- c) BLOK (TAHTA_AKTARIM.md:9-17; v2+v4 girişleri, oran > 0,5)
def blok_ham(yeniden: bool = False) -> list[dict]:
    if ONB.exists() and not yeniden:
        return json.loads(ONB.read_text(encoding="utf-8"))
    import firsat_dakika as fd  # noqa: PLC0415
    import firsat_gunici as gi  # noqa: PLC0415
    import gunici_ogren as go  # noqa: PLC0415
    import gunici_tahta_aday as ta  # noqa: PLC0415
    kural = json.loads(gi.KURAL.read_text(encoding="utf-8"))
    haric = KO.kitap_sabitleri()["HARIC_GUN"]
    out = []
    for g in fd.gunler():   # yalnız OOS (12.11+); in-sample 02-11.11 TAHTA_AKTARIM.md:9'da (gün başına ~45 sn)
        if g < MUHUR["blok"] or g in haric:
            continue
        T, D = fd.gun_yukle(g)
        if len(D) < 10:
            continue
        for s in go.gun_sim(g, T, D, kural):
            s.update(ta.ozellik(D[s["h"]], s["j"], s["t"]))
            c = s["cikis"]
            out.append({"gun": g, "t": int(s["t"]), "h": s["h"], "f": s.get("f"), "bp": float(s["bp"]), "tur": s.get("tur"),
                        "cikis_saat": c.get("cikis_saat"), "blok_oran": float(s["blok_oran"]), "blok": bool(s["blok"])})
        print("blok sim", g, len(out), file=sys.stderr, flush=True)
    ONB.parent.mkdir(parents=True, exist_ok=True)
    ONB.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    return out


def blok_olaylari(S: dict, sab: dict, ham: list[dict]) -> list[dict]:
    out = []
    for i, s in enumerate(ham):
        g, t = s["gun"], s["t"]
        cm = _dk(s["cikis_saat"]) if s.get("cikis_saat") else KO.KAP
        if KO.haric_mi(g, t, max(cm - t, 0), sab):
            continue
        f = KO.fiyat_gun(g)
        X, P = KO.vek(f.get("XU030")), KO.vek(f.get(s["h"]))
        cm = min(cm, KO.KAP)
        if not (np.isfinite(X[t]) and np.isfinite(X[cm]) and X[t] > 0):
            continue
        xg = (X[cm] / X[t] - 1) * 1e4
        o = {"kart": "blok", "gun": g, "hs": s["h"], "m": t, "sira": (t, i), "yon": 1, "fz": s["bp"] - xg, "ham": s["bp"],
             "blok": s["blok"], "oran": s["blok_oran"], "tur": s.get("tur"), "fiyat": s.get("f") or (P[t] if np.isfinite(P[t]) else None)}
        if np.isfinite(P[t]) and P[t] > 0:
            yol = (P[t:cm + 1] / P[t] - 1) * 1e4
            yol = yol[np.isfinite(yol)]
            if len(yol):
                o["mae"], o["mfe"] = float(yol.min()), float(yol.max())
        o["kayma"], o["adim_bp"] = KO.kayma_bp(o["fiyat"], S), KO.adim_bp(o["fiyat"], S)
        out.append(o)
    return out


def _yuvar(d):
    if isinstance(d, dict):
        return {k: _yuvar(v) for k, v in d.items() if k != "stres"}
    if isinstance(d, float):
        return round(d, 2)
    return d


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    S, sab = KO.sozlesme(), KO.kitap_sabitleri()
    R: dict = {}

    it = itis_olaylari(S, sab)
    it_oos = [o for o in it if o["gun"] >= MUHUR["itis"]]
    R["itis"] = {"oos": kart(it_oos, S), "is": kart([o for o in it if o["gun"] < MUHUR["itis"]], S)}
    R["itis"]["hukum"] = hukum_islem(R["itis"]["oos"])
    for ad, f in (("itilen", lambda o: o["itis"] > 0), ("cekilen", lambda o: o["itis"] < 0),
                  ("buyuk_itis", lambda o: abs(o["itis"]) >= _medyan([abs(x["itis"]) for x in it_oos])),
                  ("xu_gece_arti", lambda o: o["xg"] > 0), ("xu_gece_eksi", lambda o: o["xg"] <= 0)):
        R["itis"][ad] = kart([o for o in it_oos if f(o)], S)
    kz, ky = [o for o in it_oos if o["fz"] > 0], [o for o in it_oos if o["fz"] <= 0]
    R["itis"]["otopsi"] = {"kaz_itis_abs_med": _medyan([abs(o["itis"]) for o in kz]), "kay_itis_abs_med": _medyan([abs(o["itis"]) for o in ky]),
                           "kaz_itilen_pay": float(np.mean([o["itis"] > 0 for o in kz])) if kz else None,
                           "kay_itilen_pay": float(np.mean([o["itis"] > 0 for o in ky])) if ky else None,
                           "kaz_fz_med": _medyan([o["fz"] for o in kz]), "kay_fz_med": _medyan([o["fz"] for o in ky])}

    cf = cfar_olaylari(S, sab)
    oos = [o for o in cf if o["gun"] >= MUHUR["cfar"]]
    g1, g0 = [o for o in oos if o["gecti"]], [o for o in oos if not o["gecti"]]
    R["cfar"] = {"gecti": kart(g1, S), "gecmedi": kart(g0, S), "tumu": kart(oos, S), "fark": fark(g1, g0),
                 "is_gecti": kart([o for o in cf if o["gun"] < MUHUR["cfar"] and o["gecti"]], S),
                 "is_gecmedi": kart([o for o in cf if o["gun"] < MUHUR["cfar"] and not o["gecti"]], S)}
    R["cfar"]["hukum"] = hukum_suzgec(R["cfar"]["fark"], R["cfar"]["gecti"])
    tips = sorted({o["tip"] for o in oos})
    R["cfar"]["tip"] = {t: {"gecti": kart([o for o in g1 if o["tip"] == t], S), "gecmedi": kart([o for o in g0 if o["tip"] == t], S)} for t in tips}
    R["cfar"]["gecti_hisse_gun_cok"] = int(sum(v > 1 for v in _say(g1).values()))
    R["cfar"]["gecti_hisse_gun"] = len(_say(g1))

    if "--blok-atla" not in argv:
        bh = blok_olaylari(S, sab, blok_ham("--blok-yeniden" in argv))
        boos = [o for o in bh if o["gun"] >= MUHUR["blok"]]
        b1, b0 = [o for o in boos if o["blok"]], [o for o in boos if not o["blok"]]
        R["blok"] = {"blok": kart(b1, S), "diger": kart(b0, S), "tumu": kart(boos, S), "fark": fark(b0, b1),
                     "is_blok": kart([o for o in bh if o["gun"] < MUHUR["blok"] and o["blok"]], S),
                     "is_diger": kart([o for o in bh if o["gun"] < MUHUR["blok"] and not o["blok"]], S)}
        R["blok"]["hukum"] = hukum_suzgec(R["blok"]["fark"], R["blok"]["diger"])
        R["blok"]["tur"] = {k: {"blok": sum(o["tur"] == k for o in b1), "diger": sum(o["tur"] == k for o in b0)}
                            for k in sorted({str(o["tur"]) for o in boos})}
        R["blok"]["oran_med"] = {"kaz": _medyan([o["oran"] for o in boos if o["fz"] > 0]), "kay": _medyan([o["oran"] for o in boos if o["fz"] <= 0])}
    print(json.dumps(_yuvar(R), ensure_ascii=False, indent=None if "--json" in argv else 1))
    return 0


def _say(olay: list[dict]) -> dict:
    c: dict = {}
    for o in olay:
        c[(o["gun"], o["hs"])] = c.get((o["gun"], o["hs"]), 0) + 1
    return c


if __name__ == "__main__":
    raise SystemExit(main())
