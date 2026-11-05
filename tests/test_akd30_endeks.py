import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import akd30_endeks as e  # noqa: E402


def _gun(tmp: Path, gun="2026-11-03", xu_son=14100.0, mlb=(-2e8, -9e8)):
    d = tmp / gun
    (d / "seri").mkdir(parents=True)
    (d / "seri_hacim").mkdir()
    f = {"f": {"XU030": {"10:01": 14000.0, "17:20": 14050.0, "18:09": xu_son, "18:16": 1.0}}, "onceki": {"XU030": 14000.0}}
    (d / "fiyat_1dk.json").write_text(json.dumps(f), encoding="utf-8")
    for an, m, hv in (("1720", mlb[0], 4e10), ("1814", mlb[1], 6e10)):
        s = {"THYAO": [["MLB", 1, m / 2], ["YKR", -1, -m / 2]], "AKBNK": [["MLB", 1, m / 2]]}
        (d / "seri" / f"{an}.json").write_text(json.dumps(s), encoding="utf-8")
        (d / "seri_hacim" / f"{an}.json").write_text(json.dumps({"THYAO": hv / 2, "AKBNK": hv / 2, "BASKA": 9e12}), encoding="utf-8")
    return d


def test_ayrisma_ve_son30(tmp_path):
    o = e.hesapla(_gun(tmp_path), an="18:15")
    assert o["an"] == "18:14" and o["xu030"] == 14100.0                     # 18:16 yazımı okunmaz
    assert o["pay"] == -1.5 and o["xu_deg"] == 0.71 and o["durum"] == "ayrisma"   # seride olmayan hisse hacmi sayılmaz
    assert o["son30"]["bas"] == "17:20" and o["son30"]["pay"] == -3.5      # (−9e8 − −2e8) / 2e10
    assert o["yarin"]["yon"] == -1 and "düşüş oranı %66" in o["yarin"]["metin"]


def test_olu_bolge_ve_uyum():
    assert e.durum(0.4, -0.3) == "zayif" and e.yarin(0.4, -0.3)["yon"] == 0
    assert "%0,5'inden az" in e.yarin(0.4, -0.3)["metin"]
    assert e.durum(-1.0, -2.0) == "uyum" and e.yarin(-1.0, -2.0)["yon"] == 0
    y = e.yarin(-0.8, 3.0)
    assert y["yon"] == 1 and y["guclu"] and "yükseliş oranı %62" in y["metin"] and "+%0,22" in y["metin"]


def test_baz_viop():
    v = {"saat": "16:52", "satir": [{"k": "AKBNK", "v": [{}]},
                                    {"k": "XU030", "spot": 14195.1, "v": [{"kod": "1226", "f": 14814.0, "fark": 4.36, "beklenen": 4.144, "sapma": 0.216}]}]}
    assert e.baz(v)["sapma"] == 0.216 and e.baz(v)["vade"] == "1226" and e.baz(None) is None


def test_karne_sonuc_doldurur(tmp_path, monkeypatch):
    monkeypatch.setattr(e, "ANLIK", tmp_path)
    monkeypatch.setattr(e, "CIKTI", tmp_path)
    _gun(tmp_path, "2026-11-03")
    d2 = tmp_path / "2026-11-04"
    d2.mkdir()
    (d2 / "fiyat_1dk.json").write_text(json.dumps({"f": {"XU030": {"09:56": 1.0, "10:00": 14000.0, "18:10": 13860.0, "18:14": 2.0}}}),
                                       encoding="utf-8")
    defter = e.karne_yaz("2026-11-03", [])
    defter.append({"gun": "2026-11-04", "yon": 0})
    defter = e.karne_yaz("2026-11-05", defter)                             # 05.11 verisi yok: yalnız sonuç doldurulur
    assert defter[0]["yon"] == -1 and defter[0]["sonuc"] == {"gun": "2026-11-04", "oc": -1.0}
    o = e.karne_ozet(defter)
    assert o["sinyal"] == 1 and o["isabet"] == 1
