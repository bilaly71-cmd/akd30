import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import akd30_fiyat_doldur as fd  # noqa: E402


def _yaz(kok: Path, gun: str, f: dict, onceki: dict | None = None, ot: dict | None = None):
    d = kok / gun
    d.mkdir(parents=True)
    (d / "fiyat_1dk.json").write_text(json.dumps({"f": f, "onceki": onceki or {}, "onceki_tarih": ot or {}}), encoding="utf-8")


def test_resmi_onceki_yalniz_kapanis_kaydi_eksikse(tmp_path):
    _yaz(tmp_path, "2026-11-03", {"XU030": {"10:00": 100.0, "18:00": 101.0, "18:20": 999.0}, "TCELL": {"10:00": 80.0, "18:10": 81.55}})
    _yaz(tmp_path, "2026-11-04", {"XU030": {"10:00": 102.0, "18:11": 103.0}}, {"XU030": 101.5, "TCELL": 77.55},
         {"XU030": "2026-11-03", "TCELL": "2026-11-03"})
    k = fd.kapanislar(tmp_path)
    assert k["XU030"]["2026-11-03"] == 101.5   # 18:05 sonrası kayıt yok: ertesi günün resmi önceki kapanışı
    assert k["TCELL"]["2026-11-03"] == 81.55   # 24.12: temettü günü "onceki" düzeltilmiş gelir; ham kapanış tutulur
    assert k["XU030"]["2026-11-04"] == 103.0   # 18:15 sonrası (999) alınmaz; son gün için gün içi son değer


def test_var_olan_deger_degismez_yalniz_eksik_eklenir():
    fiyat = {"XU030": {"2026-10-30": 50.0}, "AEFES": {"2026-10-30": 15.4}}
    kap = {"XU030": {"2026-10-30": 1.0, "2026-11-02": 51.0}, "AEFES": {"2026-11-02": 16.0}, "YENI": {"2026-11-02": 9.0}}
    eklenen = fd.doldur(fiyat, kap)
    assert eklenen == ["2026-11-02"]
    assert fiyat["XU030"]["2026-10-30"] == 50.0
    assert fiyat["AEFES"]["2026-11-02"] == 16.0
    assert "YENI" not in fiyat


def test_bozuk_dosya_atlanir(tmp_path):
    (tmp_path / "2026-11-05").mkdir()
    (tmp_path / "2026-11-05" / "fiyat_1dk.json").write_text("{", encoding="utf-8")
    assert fd.kapanislar(tmp_path) == {}
