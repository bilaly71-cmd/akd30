"""A10b altın dosya fikstürü (16.12.2026): testsiz 6 canlı modülün saf fonksiyon çıktısını sabitler.
Girdi: 2026-12-15'in 1 dk paneli (bt1511_dakika_veri.gun_oku, salt okur) -> 2 hisse, yalnız gereken kurum satırları
(MLB + perakende TERS + sinyal_f2.CANLI kurumları) -> altin_panel.npz (~küçük). Diğerleri elle yazılmış küçük girdiler.
Beklenen çıktılar altin_beklenen.json. Testler (tests/test_altin_*.py) aynı hesap_* fonksiyonlarını çağırıp karşılaştırır.
Bilerek yeniden üretmek (davranış BİLEREK değiştiyse): python tests/fikstur/uret_altin.py --yaz
Ağ/MCP yok; canlı dosyaya yazmaz (akd30_anlik.main geçici klasöre yönlendirilir).
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

import numpy as np

AKD = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(os.environ.get("TAKAS_KOK", "C:/dev/takas-analiz"))))
sys.path.insert(0, str(AKD / "araclar"))
D = Path(__file__).resolve().parent
PANEL, BEKLENEN = D / "altin_panel.npz", D / "altin_beklenen.json"
GUN = "2026-12-15"


def _js(x):
    """numpy/NaN -> JSON karşılaştırılabilir (NaN -> None, float 6 hane)."""
    if isinstance(x, dict):
        return {str(k): _js(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_js(v) for v in x]
    if isinstance(x, np.ndarray):
        return _js(x.tolist())
    if isinstance(x, (float, np.floating)):
        return None if x != x else round(float(x), 6)
    if isinstance(x, np.integer):
        return int(x)
    return x


def panel_oku() -> list[dict]:
    z = np.load(PANEL, allow_pickle=False)
    meta = json.loads(str(z["meta"]))
    return [{"hs": m["hs"], "gun": m["gun"], "step": m["step"], "kur": m["kur"], "L": z[f"L{i}"], "H": z[f"H{i}"],
             "P": z[f"P{i}"], "X": z[f"X{i}"]} for i, m in enumerate(meta)]


def sd_yap(s: dict) -> dict:   # akd30_sinyal panel biçimi (f2/f3 girdisi)
    return {"hs": s["hs"], "gun": s["gun"], "L": s["L"], "H": s["H"], "P": s["P"], "X": s["X"],
            "kur": s["kur"], "ki": {k: i for i, k in enumerate(s["kur"])}}


# ---------------------------------------------------------------- hesaplar (test ve üretici ortak)
def hesap_bt1511_sinyal(S):
    import bt1511_sinyal as BS
    return _js(BS.gun_sinyal(S))


def hesap_sinyal_f2(S):
    import sinyal_f2
    return _js([r for s in S for m in range(600, 1091) for r in sinyal_f2.canli_tespit(sd_yap(s), m)])


ALARMLAR = [{"hs": "X", "gun": GUN, "m": 640, "yon": 1, "tip": "bofa_alim", "onem": "yuksek"},
            {"hs": "X", "gun": GUN, "m": 700, "yon": -1, "tip": "yabanci_satis", "onem": "orta"},
            {"hs": "X", "gun": GUN, "m": 705, "yon": 1, "tip": "bilinmeyen", "onem": "yuksek"},
            {"hs": "Y", "gun": GUN, "m": 650, "yon": -1, "tip": "bofa_alim", "onem": "orta"}]


# Önceki gün (açılış, yüksek, düşük, kapanış), 16.12.2026'da altın dosya üretilirken okunan değer. Canlı 5 dk dosyası
# sonradan düzeltilince (SASA 14.12: düşük 1,26 -> 1,29, kapanış 1,29 -> 1,30) test kod değişmeden kırılıyordu (22.12).
# Açılış hesapta kullanılmaz, altın dosyadan geri çıkarılamadı -> NaN.
ONCEKI_GUN = {"SASA": {"g": ["2026-12-14", GUN], "b": {"2026-12-14": (float("nan"), 1.33, 1.26, 1.29)}}}


def hesap_sinyal_f3(S):
    import sinyal_f3 as F3
    import sinyal_lab as L
    eski, L.gunluk = L.gunluk, ONCEKI_GUN.__getitem__     # canlı data/raw/tv5m yerine sabit gün
    try:
        return _hesap_sinyal_f3(F3, S)
    finally:
        L.gunluk = eski


def _hesap_sinyal_f3(F3, S):
    idx = F3.alarm_index(ALARMLAR)
    oz = {m: F3.alarm_oz(idx[("X", GUN)], m) for m in (639, 640, 690, 705, 735, 800)}
    s = sd_yap(S[0])
    sat = {m: F3.oz_satir(s, m, []) for m in (700, 850, 1000)}
    return _js({"idx": {f"{k[0]}|{k[1]}": v for k, v in idx.items()}, "alarm_oz": oz, "oz_satir": sat})


def hesap_bt1511_dakika_veri():
    from bt1511_dakika_veri import N, yogun
    t = np.array([600, 601, 605, 640, 700])
    L = np.arange(10, dtype=float).reshape(2, 5)
    Hh = np.array([10., 20., 30., 40., 50.])
    o = {}
    for step in (1, 5):
        Ld, Hd = yogun(t, L, Hh, step)
        sec = [599, 600, 601, 602, 604, 605, 608, 609, 612, 640, 643, 644, 647, 648, 700, 707, 708, N - 1]
        o[str(step)] = {"N": N, "L": Ld[:, sec], "H": Hd[sec]}
    return _js(o)


def hesap_holding_analiz():
    import holding_analiz as H
    d = {"10:00": 1.0, "1002": 2.0, "10:07": 3.0, "18:09": 4.0, "18:25": 9.0}
    v, f = H.dakika_vektor(d), H.ffill_tam(d)
    sec = [599, 600, 601, 602, 603, 605, 606, 607, 610, 611, 1089, 1090, 1095, 1099]
    t = np.array([600, 605, 610])
    return _js({"dk": [H.dk(x) for x in ("09:55", "1810", "10:00:30")], "dakika_vektor": v[sec], "ffill_tam": f[sec],
                "idx_onceki": H.idx_onceki(t, np.array([599, 600, 603, 606, 609, 611, 640]), 3)})


ANLIK_GIRDI = {
    "fiyat": {"fiyat": {"AKBNK": {"son_fiyat": 61.5, "degisim": 1.2}, "THYAO": {"son_fiyat": 300.25, "degisim": -0.4}}},
    "hisse": {
        "AKBNK": {"veri_gunu": GUN, "okuma": f"{GUN}T13:05:42", "satirlar": [
            {"kurum": "MLB", "net_lot": 1000, "mal": 61.4, "hacim": 900000},
            {"kurum": "YKR", "net_lot": -800, "mal": 61.6, "hacim": 500000},
            {"kurum": "GRM", "net_lot": 300, "net_mal": 61.2, "hacim": 200000},
            {"kurum": "IYM", "net_lot": -500, "mal": 61.5, "hacim": 400000},
            {"kurum": "ZRY", "net_lot": 0, "mal": 61.5, "hacim": 0}]},
        "THYAO": {"veri_gunu": "2026-12-14", "okuma": "2026-12-14T18:10:00", "satirlar": [   # eski gün: sayılmaz
            {"kurum": "MLB", "net_lot": 10, "mal": 300, "hacim": 3000}]}}}


def hesap_akd30_anlik():
    import akd30_anlik as A
    with tempfile.TemporaryDirectory() as td:
        an, ck = Path(td) / "anlik", Path(td) / "pano"
        (an / GUN).mkdir(parents=True); ck.mkdir()
        (ck / "anlik_fiyat.json").write_text(json.dumps(ANLIK_GIRDI["fiyat"]), encoding="utf-8")
        for k, v in ANLIK_GIRDI["hisse"].items():
            (an / GUN / f"hisse_{k}.json").write_text(json.dumps(v), encoding="utf-8")
        eski = A.ANLIK, A.CIKTI
        A.ANLIK, A.CIKTI = an, ck
        try:
            A.main(["AKBNK", "THYAO", "SASA"], GUN)
        finally:
            A.ANLIK, A.CIKTI = eski
        return {ad: json.loads((ck / f"{ad}.json").read_text(encoding="utf-8")) for ad in ("anlik", "anlik_ozet")}


def hepsi(S) -> dict:
    return {"bt1511_sinyal": hesap_bt1511_sinyal(S), "sinyal_f2": hesap_sinyal_f2(S), "sinyal_f3": hesap_sinyal_f3(S),
            "bt1511_dakika_veri": hesap_bt1511_dakika_veri(), "holding_analiz": hesap_holding_analiz(),
            "akd30_anlik": hesap_akd30_anlik()}


def beklenen() -> dict:
    return json.loads(BEKLENEN.read_text(encoding="utf-8"))


def _panel_yaz():
    import bt1511_dakika_veri as V
    import bt1511_sinyal as BS
    import sinyal_f2
    tum = V.gun_oku(GUN)
    gerek = {"MLB", *BS.TERS, *sinyal_f2.CANLI["kurumlar"]}
    say = {s["hs"]: (len(BS.gun_sinyal([s])), len([1 for m in range(600, 1091) for _ in sinyal_f2.canli_tespit(sd_yap(s), m)]))
           for s in tum}
    b30 = max((s for s in tum if s["step"] == 1), key=lambda s: say[s["hs"]])
    b70 = max((s for s in tum if s["step"] != 1), key=lambda s: say[s["hs"]])
    meta, ar = [], {}
    for i, s in enumerate((b30, b70)):
        sec = [j for j, k in enumerate(s["kur"]) if k in gerek]
        meta.append({"hs": s["hs"], "gun": s["gun"], "step": s["step"], "kur": [s["kur"][j] for j in sec]})
        ar.update({f"L{i}": np.asarray(s["L"])[sec], f"H{i}": np.asarray(s["H"]), f"P{i}": np.asarray(s["P"]),
                   f"X{i}": np.asarray(s["X"])})
    np.savez_compressed(PANEL, meta=np.array(json.dumps(meta)), **ar)
    print("panel:", [(m["hs"], m["step"], len(m["kur"]), say[m["hs"]]) for m in meta])


if __name__ == "__main__" and "--yaz" in sys.argv:
    if "--panel" in sys.argv or not PANEL.exists():
        _panel_yaz()
    b = hepsi(panel_oku())
    BEKLENEN.write_text(json.dumps(b, ensure_ascii=False, indent=0, sort_keys=True), encoding="utf-8")
    print({k: (len(v) if isinstance(v, (list, dict)) else v) for k, v in b.items()}, "->", BEKLENEN)
