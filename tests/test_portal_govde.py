"""13.11 (U6): canlı gövde hafif + ağır bölmesi (akd30_portal.bol) ve eski worker'a geri uyum (gonder)."""
import copy
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import akd30_portal as ap  # noqa: E402


def _govde():
    w = lambda n: {"bas": "10:00", "bit": "10:0" + n, "kart": {"THYAO": [[["BOA", 1e6, 10]], []]},  # noqa: E731
                   "piyasa30": {"x": 1}, "piyasa100": {"x": 2}, "isi": {"h": ["THYAO"], "s": []}}
    return {"gun": "2026-11-13", "saat": "10:17", "anlik": [{"h": "THYAO"}], "anlik_ozet": [{"gun": "2026-11-13"}],
            "alarmlar": [], "firsat": {"liste": []},
            "yakin": {"an": "10:17", "h": {"THYAO": {"dk": [1, 2, 3]}}},
            "pencere": {"an": "10:17", "adlar": {"BOA": "BofA"}, "isi": {"h": [], "s": []},
                        "p": {"1": w("1"), "5": w("5"), "60": w("6")},
                        "skor": {"g": {"THYAO": [5]}, "5": {"THYAO": [7]}, "60": {"THYAO": [9]}}}}


def test_bol_hafif_agir():
    d = _govde()
    once = copy.deepcopy(d)
    h, a = ap.bol(d)
    assert d == once, "girdi değişmemeli"
    assert "yakin" not in h and a["yakin"] == d["yakin"]
    # hafif: dilim düğmeleri için bas/bit, "Şimdi" şeridi için yalnız 5 dk kart
    assert h["pencere"]["p"]["1"] == {"bas": "10:00", "bit": "10:01"}
    assert h["pencere"]["p"]["5"] == {"bas": "10:00", "bit": "10:05", "kart": d["pencere"]["p"]["5"]["kart"]}
    assert set(h["pencere"]["p"]) == {"1", "5", "60"}
    assert h["pencere"]["skor"] == {"g": {"THYAO": [5]}}
    assert h["pencere"]["adlar"] == {"BOA": "BofA"} and h["firsat"] == d["firsat"]
    # ağır + hafif birleşince (sayfa: pencere.p = agir.p, skor = {...hafif, ...agir}) eski gövde birebir
    birles = {**h, "yakin": a["yakin"],
              "pencere": {**h["pencere"], "p": a["p"], "skor": {**h["pencere"]["skor"], **a["skor"]}}}
    assert birles == d


def test_bol_eksik_alanlar():
    h, a = ap.bol({"gun": "2026-11-13", "anlik": [], "anlik_ozet": [], "pencere": None, "yakin": None})
    # 16.11 (S6): agir'e yeni kesinti anahtarları eklendi (alarmlar_eski, defter_satir, etki) — hepsi None kalmalı
    assert all(v is None for v in a.values()) and {"yakin", "p", "skor"} <= set(a)
    assert h["pencere"] is None and "yakin" not in h


def test_hafif_gercek_veride_kucuk():
    try:
        d = ap.govde_kur()
    except (OSError, ValueError):
        return   # pano dosyası yoksa (CI) atla
    if not isinstance(d.get("pencere"), dict) or not d.get("yakin"):
        return
    h, _ = ap.bol(d)
    assert len(ap._js(h)) < 0.7 * len(ap._js(d))


def test_gonder_yeni_ve_eski_worker(monkeypatch):
    d = _govde()
    giden = []
    monkeypatch.setattr(ap, "govde_kur", lambda: copy.deepcopy(d))
    monkeypatch.setattr(ap, "_env", lambda ad, v="": "x" * 30 if ad == "AKD30_YAZ_ANAHTAR" else v)
    monkeypatch.setattr(ap, "_ESKI_WORKER", {"t": 0.0})

    yanit = {"tamam": True, "agir": True}
    monkeypatch.setattr(ap, "_post", lambda url, sir, g, z: (giden.append(json.loads(g)), dict(yanit))[1])
    ok, _ = ap.gonder()
    assert ok and len(giden) == 1 and "agir" in giden[0] and "yakin" not in giden[0]

    # eski worker: yanıtta 'agir' yok → aynı turda eski biçimle yeniden (yakin + tam pencere), sonraki tur doğrudan eski biçim
    giden.clear(); yanit.pop("agir")
    ok, m = ap.gonder()
    assert ok and len(giden) == 2 and "agir" in giden[0] and giden[1] == d and "eski" in m
    giden.clear()
    ok, _ = ap.gonder()
    assert ok and len(giden) == 1 and giden[0] == d
