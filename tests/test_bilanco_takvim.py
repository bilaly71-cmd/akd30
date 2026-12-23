"""Bilanço takvimi: başlıktan çeyrek, boş hücre, yeni sütun, dolu hücre korunur (23.12.2026; ağ yok)."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import bilanco_takvim as bt  # noqa: E402
import bilanco_tazele as tz  # noqa: E402
import firsat_canli as fc  # noqa: E402
import firsat_gunluk as fg  # noqa: E402

C = ["2026Q2", "2026Q3"]
T = {"AAA": ["2026-08-01T15:00", "2026-11-01T15:00"], "BBB": ["2026-08-02T15:00", None]}


def _s(k, y, a, t):
    return {"hisse_senedi_kodu": k, "yil": str(y), "ay": str(a), "yayinlanma_tarihi_utc": t}


def test_dorduncu_ceyrek_kesilmez(tmp_path, monkeypatch):
    yol = tmp_path / "t.txt"
    bt.yaz(C + ["2026Q4"], {"AAA": T["AAA"] + ["2027-02-01T19:30"], "BBB": T["BBB"] + [None]}, yol)
    assert bt.oku(yol)[1]["BBB"] == ["2026-08-02T15:00", None, None]
    monkeypatch.setattr(fg, "BIL_TARIH", yol)
    ol = {(h, q): str(z) for h, q, z in fg.bilanco_olaylar()}
    assert ol[("AAA", "2026Q4")] == "2027-02-01 22:30:00" and ("BBB", "2026Q3") not in ol and len(ol) == 4


def test_basliktan_uzun_satir_sessiz_gecmez(tmp_path):
    yol = tmp_path / "t.txt"
    yol.write_text("# KOD ceyrekler 2026Q3\nAAA 2026-11-01T15:00 2027-02-01T15:00\n", encoding="utf-8")
    with pytest.raises(ValueError):
        bt.oku(yol)


def test_birlestir_dolu_hucreyi_korur_yenisini_ekler():
    c, t, ek = tz.birlestir(C, T, [_s("AAA", 2026, 9, "2026-12-20T10:00:00.000Z"), _s("BBB", 2026, 12, "2027-01-30T15:15:07.000Z"),
                                   _s("CCC", 2026, 9, "2026-11-06T15:17:14.000Z"), _s("AAA", 2026, 10, "2026-12-01T10:00:00Z")], ["AAA", "BBB", "CCC"])
    assert c == C + ["2026Q4"]
    assert t["AAA"] == ["2026-08-01T15:00", "2026-11-01T15:00", None]     # düzeltme bildirimi ilk yayını ezmez
    assert t["BBB"][-1] == "2027-01-30T15:15" and t["CCC"] == [None, "2026-11-06T15:17", None]
    assert ek == ["BBB 2026Q4", "CCC 2026Q3"] and T["BBB"] == ["2026-08-02T15:00", None]


def _yanit(satirlar):
    b = "| hisse_senedi_kodu | yil | ay | yayinlanma_tarihi_utc |\n| --- | --- | --- | --- |\n"
    return json.dumps({"row_count": len(satirlar), "table": b + "\n".join(f"| {' | '.join(r.values())} |" for r in satirlar)})


def test_main_hata_dosyaya_dokunmaz_ve_yeni_yayini_yazar(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr("b18_anlik.ARALIK", 0)
    yol = tmp_path / "t.txt"
    bt.yaz(C, T, yol)
    once = yol.read_bytes()

    def patla(_):
        raise RuntimeError("TOKEN_BITTI")
    assert tz.main([], sorgu=patla, yol=yol) == 5 and yol.read_bytes() == once
    sorgu = lambda s: _yanit([_s("AAA", 2026, 12, "2027-02-01T19:30:00.000Z")] if "yil > 2026 OR" in s and "'AAA'" in s else [])  # noqa: E731
    assert tz.main(["--kuru"], sorgu=sorgu, yol=yol) == 0 and yol.read_bytes() == once
    assert tz.main([], sorgu=sorgu, yol=yol) == 0
    assert bt.oku(yol)[1]["AAA"][-1] == "2027-02-01T19:30" and "AAA 2026Q4" in capsys.readouterr().out


def test_cok_iyi_bilanco_taze_ve_uye(tmp_path):
    yol = tmp_path / "s.json"
    yol.write_text(json.dumps({"TOASO": {"sapma_yuzde": 74.0, "acik_tarih": "2026-11-05"}, "TRALT": {"sapma_yuzde": 96.1, "acik_tarih": "2026-11-09"},
                               "EREGL": {"sapma_yuzde": 12.2, "acik_tarih": "2026-11-08"}, "TTRAK": {"sapma_yuzde": None, "acik_tarih": "2026-11-08"},
                               "OZKGY": {"sapma_yuzde": 155, "acik_tarih": "2026-11-08"}}), encoding="utf-8")
    assert fc.iyi_bilanco("2026-11-10", yol) == ["TRALT +%96", "TOASO +%74"]
    assert fc.iyi_bilanco("2026-12-23", yol) == [] and fc.iyi_bilanco("2026-12-23", tmp_path / "yok.json") == []


def test_kanit_metni_olcumden():
    ay = {"ort": 0.0002, "gun_pozitif": "27/37", "perm_p": 0.0}
    m = fc.kanit_metin(ay, {"ort": 0.0001}, {"ort": 0.0}, 0.4)
    assert "27/37 günde" in m and "2 baz puan" in m and "Tek başına akış ve algo imzası" in m and "7/7" not in m
    assert "ayrışmıyor" in fc.kanit_metin({**ay, "perm_p": 0.3}, {}, {}, None)
    assert "hesaplanmadı" in fc.kanit_metin({}, {}, {}, None)
