"""onkayit (D12) testleri: kapı t, beklenen en büyük t, DSR, MDE/gereken gün, kart denetimi, mühür/doğrula,
baslangic filtresi ve gerçek kartların mühür sonrası başlangıç kuralı. Canlı modüle dokunmaz; mühür testleri tmp'de."""
import json
import math
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import onkayit as O  # noqa: E402


def test_kapi_t_taban_ve_aile():
    assert O.kapi_t(1) == 2.5
    assert O.kapi_t(10) == 2.5                      # √(2 ln 10) = 2,15 < 2,5
    assert O.kapi_t(40) == pytest.approx(math.sqrt(2 * math.log(40)))
    assert O.kapi_t(40) == pytest.approx(2.716, abs=1e-3)
    assert O.kapi_t(100) > O.kapi_t(40)


def test_beklenen_max_z_monoton_ve_aralik():
    assert 2.0 < O.beklenen_max_z(40) < 2.4
    assert O.beklenen_max_z(10) < O.beklenen_max_z(40) < O.beklenen_max_z(1000)


def test_dsr_sinirda_yarim():
    T, N = 40, 40
    sr0 = O.dsr(0.0, T, N)["sr0"]
    assert O.dsr(sr0, T, N)["dsr"] == pytest.approx(0.5, abs=1e-9)
    assert O.dsr(sr0 + 0.3, T, N)["dsr"] > 0.5 > O.dsr(sr0 - 0.3, T, N)["dsr"]
    assert O.dsr(0.1, 2, N)["dsr"] is None


def test_mde_ve_gereken_gun_ayrinti_ile_ayni():
    assert O.mde(38.4, 20) == pytest.approx(24.0, abs=0.1)          # ayrinti: G1 MDE@20 24 bp
    assert 462 <= O.gereken_gun(38.4, 5) <= 463                     # ayrinti: 5 bp için 462 gün


def test_etkin_kapi_gevsetmez():
    assert O.etkin_kapi({"kapi": {"t_min": 3.0}, "aile_deneme": 40}) == 3.0
    assert O.etkin_kapi({"kapi": {"t_min": 2.5}, "aile_deneme": 40}) == pytest.approx(O.kapi_t(40))
    assert O.etkin_kapi({"kapi": {"t_min": None}, "aile_deneme": 44}) == pytest.approx(O.kapi_t(44))


def _dolu(ad="T-1"):
    k = O.sablon(ad, deneme=41, sdG=38.4)
    k.update({"hipotez": "H1", "h0": "ort ≤ 0", "metrik": "kayma-net", "ufuk": "60 dk", "stop": "yok",
              "kapi": {"t_min": 3.0, "kural": "KABUL t ≥ 3", "asgari": "15 gün"}, "hacim_kontrol": O.HACIM_SATIRI + ": β",
              "baslangic": "2026-12-16", "kaynak": "test"})
    return k


def test_sablon_doldur_reddedilir_dolu_gecer():
    assert "DOLDUR kalmış" in O.denetle(O.sablon("X", deneme=40))
    assert O.denetle(_dolu()) == []
    k = _dolu()
    k["min_gun"] = 19
    assert any("min_gun" in h for h in O.denetle(k))
    k = _dolu()
    k["hacim_kontrol"] = "yok"
    assert "hacim kontrol satırı yok" in O.denetle(k)


def test_muhurle_dogrula_bozulma(tmp_path):
    muhur = tmp_path / "MUHUR.txt"
    p = tmp_path / "k.json"
    p.write_text(json.dumps(_dolu(), ensure_ascii=False), encoding="utf-8")
    r = O.muhurle(p, muhur, simdi="2026-12-16 03:00:00 +0300")
    assert r["durum"] == "muhurlendi" and json.loads(p.read_text(encoding="utf-8"))["muhur_tarihi"]
    assert O.muhurle(p, muhur)["durum"] == "zaten"
    d = O.dogrula(muhur, tmp_path)
    assert d["sorun"] == 0 and d["satir"][0]["durum"] == "TAMAM"
    p.write_text(p.read_text(encoding="utf-8").replace("H1", "H1 değişti"), encoding="utf-8")
    assert O.dogrula(muhur, tmp_path)["sorun"] == 1
    with pytest.raises(ValueError):
        O.muhurle(p, muhur)                           # düzeltme = yeni dosya


def test_muhursuz_sablon_muhurlenmez(tmp_path):
    p = tmp_path / "s.json"
    p.write_text(json.dumps(O.sablon("S", deneme=40), ensure_ascii=False), encoding="utf-8")
    with pytest.raises(ValueError):
        O.muhurle(p, tmp_path / "M.txt")
    assert not (tmp_path / "M.txt").exists()


def test_cli_yeni_uzerine_yazmaz(tmp_path, monkeypatch):
    monkeypatch.setattr(O, "KART_DIR", tmp_path)
    assert O.main(["yeni", "AKD30-X", "--deneme", "44"]) == 0
    k = json.loads((tmp_path / "AKD30-X.json").read_text(encoding="utf-8"))
    assert k["kapi_t"] == pytest.approx(O.kapi_t(44), abs=1e-3) and O.HACIM_SATIRI in k["hacim_kontrol"]
    assert O.main(["yeni", "AKD30-X"]) == 1


def test_sayilan_gunler_mühür_oncesi_ve_haric():
    k = {"baslangic": "2026-11-16", "haric": O.HARIC}
    g = ["2026-11-13", "2026-11-16", "2026-11-17", "2026-11-18"]
    assert O.sayilan_gunler(k, g) == ["2026-11-16", "2026-11-18"]   # 16.11 aralık dışlaması olay düzeyinde


GERCEK = sorted(O.KART_DIR.glob("*.json")) if O.KART_DIR.exists() else []


@pytest.mark.skipif(not GERCEK, reason="onkayit/ kartı yok")
def test_gercek_kartlar_gecerli_ve_baslangic_muhurden_sonra():
    for p in GERCEK:
        k = json.loads(p.read_text(encoding="utf-8"))
        assert O.denetle(k) == [], p.name
        if k["tur"] == "hipotez":
            # keşif ile hüküm ayrı: başlangıç mühür gününden sonra, ya da aynı gün ve mühür seans açılışından (09:55) önce
            # (O20: B04 05:09 / B15 05:22 mühürlü, başlangıç 16.12; hükme giren ilk veri 09:55 sonrası, dakika düzeyinde sonra)
            mt = str(k["muhur_tarihi"])
            assert k["baslangic"] > mt[:10] or (k["baslangic"] == mt[:10] and mt[11:16] < "09:55"), p.name
            assert O.etkin_kapi(k) >= O.kapi_t(k["aile_deneme"]) - 1e-9


@pytest.mark.skipif(not O.MUHUR.exists(), reason="mühür dosyası yok")
def test_gercek_muhurler_tamam():
    assert O.dogrula()["sorun"] == 0
