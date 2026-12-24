"""Net kart ileri testi: akşam kaydı, günlük sonuç, kontrol, hüküm kapısı, mühürdeki sabitler (24.12.2026)."""
import datetime as dt
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import akd30_kart as K  # noqa: E402
import olcu_kart_ileri as I  # noqa: E402
import onkayit as O  # noqa: E402


def test_sonuc_elle():
    """100'den AL, ATR 2: stop 98, hedef 103. Maliyet 10 bp."""
    assert I.sonuc(100, 102, 99, 101, 2, 1) == pytest.approx(90)
    assert I.sonuc(100, 104, 97, 101, 2, 1) == pytest.approx(-210)      # ikisi de değdi → stop
    assert I.sonuc(100, 103, 99, 101, 2, 1) == pytest.approx(290)
    assert I.sonuc(100, 101, 96, 99, 2, -1) == pytest.approx(290)
    assert I.sonuc(100, 102, 99, 99, 2, -1) == pytest.approx(-210)


def test_aksam_kaydi_gec_ve_son_gecerli(tmp_path, monkeypatch):
    monkeypatch.setattr(K, "AKSAM", tmp_path / "a.jsonl")
    k = {"hs": "AKBNK", "yon": -1}
    K.aksam_kaydet("2026-12-24", "2026-12-25", {"AKBNK": [-.05, .03, 2, 100]}, [k], dt.datetime(2026, 12, 24, 20, 31))
    K.aksam_kaydet("2026-12-24", "2026-12-25", {"AKBNK": [-.06, .03, 2, 100]}, [k], dt.datetime(2026, 12, 25, 9, 39))
    K.aksam_kaydet("2026-12-24", "2026-12-25", {"AKBNK": [-.09, .03, 2, 100]}, [k], dt.datetime(2026, 12, 25, 9, 40))
    r = K.aksam_oku()
    assert len(r) == 1 and r[0]["h"]["AKBNK"][0] == -.06 and r[0]["kart"] == [["AKBNK", -1]]
    assert K.aksam_oku("2026-12-25") == []


def _f(o):
    n = len(o)
    return {"D": ["2026-12-24", "2026-12-25"], "S": list("ABCDEFGH")[:n], "o": np.array([[1.] * n, o]), "h": np.array([[1.] * n, [x + .5 for x in o]]),
            "l": np.array([[1.] * n, [x - .5 for x in o]]), "c": np.array([[100.] * (n - 1) + [50.], [x - .2 for x in o]])}


def test_kart_ve_kontrol_ayrimi():
    """A kart; B ucuz açıldı (girmez); C-G sinyalsiz kontrol; H hak günü (dünkü kapanış değişmiş)."""
    F = _f([100.5, 99.0, 100, 100, 100, 100, 100, 100])
    kay = [{"gun": "2026-12-24", "islem_gun": "2026-12-25", "kart": [["A", -1], ["B", -1]],
            "h": {h: [-.05 if h in "AB" else 0.0, .03, 2.0, 100.0] for h in "ABCDEFGH"}}]
    S = I.satirlar(kay, F)
    sat = [s for s in S if s["y"] == -1]
    assert [s["h"] for s in sat if s["grup"] == "kart"] == ["A"]
    assert [s["h"] for s in sat if s["grup"] == "kontrol"] == list("CDEFG")
    f = I.gunluk(S, -1)
    assert list(I.fark(S, -1, f)) == ["2026-12-25"]
    assert I.fark([s for s in S if s["h"] != "G"], -1, f) == {}          # 4 kontrol yetmez


def test_ertesi_gun_yoksa_sayilmaz():
    assert I.satirlar([{"gun": "2026-12-25", "islem_gun": "2026-12-28", "kart": [], "h": {}}], _f([100., 100.])) == []


def test_hukum_kapisi():
    iyi = {"ort": 30, "karar_t": 4, "yari": [20, 40]}
    assert I.hukum(iyi, {"ort": 20, "karar_t": 2.1}, 3.2) == "KABUL"
    assert I.hukum(iyi, {"ort": 20, "karar_t": 1.9}, 3.2) == "BELİRSİZ"      # kazanç kontrolden ayrılmıyor
    assert I.hukum(iyi, {"ort": -1, "karar_t": -.1}, 3.2) == "RED"
    assert I.hukum({**iyi, "ort": -1}, {"ort": 20, "karar_t": 3}, 7) == "RED"
    assert I.hukum({**iyi, "yari": [-1, 61]}, {"ort": 20, "karar_t": 3}, 3.2) == "BELİRSİZ"
    assert I.hukum(iyi, {"gun": 3}, 3.2) == "BELİRSİZ"                       # kontrol ölçülemedi: ne KABUL ne RED


@pytest.mark.parametrize("y", [-1, 1])
def test_muhurlu_kart_koddaki_kurali_tasir(y):
    k = O.kart_oku(I.KARTLAR[y])
    assert O.denetle(k) == [] and "2026-12-24" <= k["muhur_tarihi"] < "2026-12-24 20:30"
    assert k["sabitler"] == I.sabitler() and k["kapi_bakis"]["plan"] == [list(I.PLAN)] and k["ilk_sinyal"] == I.ILK_SINYAL


def test_sabit_degisirse_olcu_durur(monkeypatch):
    monkeypatch.setattr(K, "STOP_ATR", 0.5)
    with pytest.raises(SystemExit):
        I.sabit_denetle(O.kart_oku(I.KARTLAR[-1]))


def test_bist30_sat_karti_kendi_gecmisini_yazar():
    a = K.kart("AKBNK", -1, "2026-12-23", "2026-12-24", 100., 2., -.05, .05, [])
    b = K.kart("ALARK", -1, "2026-12-23", "2026-12-24", 100., 2., -.05, .05, [])
    c = K.kart("AKBNK", 1, "2026-12-23", "2026-12-24", 100., 2., .1, .05, [])
    assert "BIST30" in a["kanit"] and a["guc"] == "zayıf" and b["kanit"] == K.KANIT[-1] and b["guc"] == "orta" and c["kanit"] == K.KANIT[1]
    assert not K.bist30_mu("ASTOR", "2027-01-04") and K.bist30_mu("HALKB", "2027-01-04")      # liste işlem gününe göre
