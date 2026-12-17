"""onkayit (D12) testleri: kapı t, beklenen en büyük t, DSR, MDE/gereken gün, kart denetimi, mühür/doğrula,
baslangic filtresi ve gerçek kartların mühür sonrası başlangıç kuralı. Canlı modüle dokunmaz; mühür testleri tmp'de."""
import json
import math
import random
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
              "kapi": {"t_min": 3.0, "kural": "KABUL bakış n'de t ≥ kapi_bakis eşiği", "asgari": "15 gün"},
              "kapi_bakis": O.cok_bakis_kapi(41, [[20, 40, 60, 80]]),
              "hacim_kontrol": O.HACIM_SATIRI + ": β", "baslangic": "2026-12-16", "kaynak": "test"})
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


# ---------------------------------------------------------------- çoklu bakış kapısı (Bilal 17.12)
def test_t_ust_ve_ters_bilinen_degerler():
    for p, df, ref in [(0.025, 19, 2.093024), (0.005, 19, 2.860935), (0.001, 9, 4.296806), (0.05, 1, 6.313752),
                       (0.05, 2, 2.919986), (0.025, 200, 1.971896)]:
        assert O.t_ters(p, df) == pytest.approx(ref, abs=2e-6)
    assert O.t_ust(1.0, 1) == pytest.approx(0.25)
    assert O.t_ust(-1.5, 7) == pytest.approx(1 - O.t_ust(1.5, 7))
    assert O.t_ust(0.0, 12) == pytest.approx(0.5)


def test_harcama_uclari_ve_tek_bakis():
    for y in O.KAPI2_YONTEM:
        assert O.harcama(0, 0.01, y) == 0 and O.harcama(1, 0.01, y) == pytest.approx(0.01)
        assert O.harcama(0.3, 0.01, y) < O.harcama(0.6, 0.01, y)
    assert O.z_sinirlari([80], 0.0025)[0] == pytest.approx(-O._N.inv_cdf(0.0025), abs=1e-9)


def test_z_sinirlari_obf_yayimlanmis_degerler():
    # Lan-DeMets O'Brien-Fleming, tek yönlü α 0,025, 4 eşit bakış (gsDesign sfLDOF: 4,3326 / 2,9631 / 2,3590 / 2,0141)
    assert O.z_sinirlari([1, 2, 3, 4], 0.025) == pytest.approx([4.3326, 2.9631, 2.3590, 2.0141], abs=2e-4)


def test_toplam_alfa_monte_carlo():
    # sınırlar eşit olmayan bakışlarda da toplam alfayı tutar (Brown hareketi, sabit tohum)
    bak, a = [20, 35, 60, 80], 0.025
    z = O.z_sinirlari(bak, a)
    rng, n, gec = random.Random(1712), 60_000, 0
    for _ in range(n):
        s, onceki = 0.0, 0
        for b, zk in zip(bak, z):
            s += rng.gauss(0, math.sqrt(b - onceki))
            onceki = b
            if s / math.sqrt(b) >= zk:
                gec += 1
                break
    assert abs(gec / n - a) < 4 * math.sqrt(a * (1 - a) / n)


def test_cok_bakis_kapi_alfa_ve_siralama():
    kb = O.cok_bakis_kapi(66, [[20, 40, 60, 80]])
    assert kb["alfa_toplam"] == pytest.approx(O.alfa_kart(66), rel=1e-5) and kb["N"] == 66
    e = kb["esik"][0]
    assert [r["n"] for r in e] == [20, 40, 60, 80]
    assert all(r["t"] > r["z"] for r in e)                          # t(n−1) kuyruğu z'den kalın
    assert e[-1]["z"] >= O.kapi_t(66) and e[0]["t"] > e[1]["t"] > e[2]["t"] > e[3]["t"]
    assert sum(r["alfa"] for r in e) >= kb["alfa_toplam"] * 0.999   # Bonferroni üst sınırı (marjinal p'ler)
    gi = O.cok_bakis_kapi(66, [[150], [20, 60]])                     # G + İ: Šidák bölüşümü
    a = O.alfa_kart(66)
    assert 1 - (1 - gi["alfa_orneklem"]) ** 2 == pytest.approx(a, rel=1e-4)
    assert gi["esik"][0][0]["alfa"] == pytest.approx(gi["alfa_orneklem"], rel=1e-4)
    for kotu in ([[19, 40]], [[40, 40]], [[20, 40.0]], [], [[]]):
        with pytest.raises(ValueError):
            O.cok_bakis_kapi(66, kotu)


def test_bakis_esigi_ve_kabul_mu():
    k = _dolu()
    r = O.bakis_esigi(k, 80)
    assert r["t"] == pytest.approx(max(3.0, k["kapi_bakis"]["esik"][0][-1]["t"]))
    assert O.kabul_mu(k, 80, t=r["t"]) and not O.kabul_mu(k, 80, t=r["t"] - 1e-6)
    assert O.kabul_mu(k, 60, p=k["kapi_bakis"]["esik"][0][2]["alfa"]) and not O.kabul_mu(k, 60, p=0.01)
    with pytest.raises(ValueError):
        O.bakis_esigi(k, 50)                                          # plan dışı bakış hüküm vermez
    k["kapi"]["t_min"] = 20.0
    assert O.bakis_esigi(k, 40)["t"] == 20.0                          # daha sıkı orijinal kapı geçerli
    with pytest.raises(ValueError):
        O.bakis_esigi({"kapi": {}}, 20)


def test_denetle_yeni_kart_kapi_bakis_ister_eski_kart_muaf():
    k = _dolu()
    del k["kapi_bakis"]
    assert any(h.startswith("eksik: kapi_bakis") for h in O.denetle(k))
    k["muhur_tarihi"] = "2026-12-17 04:04:15 +0300"                   # karardan önce mühürlü: kapısı değişmez
    assert O.eski_kart(k) and O.denetle(k) == []
    k["muhur_tarihi"] = "2026-12-17 08:00:01 +0300"
    assert not O.eski_kart(k) and O.denetle(k) != []
    k = _dolu()
    k["kapi_bakis"]["esik"][0][3]["t"] = 2.5                          # elle gevşetme yakalanır
    assert any("uyuşmuyor" in h for h in O.denetle(k))
    k = _dolu()
    k["aile_deneme"] = 42
    assert any("N ≠ aile_deneme" in h for h in O.denetle(k))
    k = _dolu()
    k["kapi"]["kural"] = "KABUL t ≥ 2,8"
    assert any("kapi.kural" in h for h in O.denetle(k))


def test_cli_kapi_taslaga_yazar_muhurluye_yazmaz(tmp_path, capsys):
    p = tmp_path / "k.json"
    k = _dolu()
    del k["kapi_bakis"]
    p.write_text(json.dumps(k, ensure_ascii=False), encoding="utf-8")
    assert O.main(["kapi", str(p), "--plan", "20,40,60,80"]) == 0
    assert O.denetle(json.loads(p.read_text(encoding="utf-8"))) == []
    assert O.main(["kapi", "--deneme", "66", "--plan", "150", "--plan", "20,60"]) == 0
    assert "örneklem 1" in capsys.readouterr().out
    k["muhur_tarihi"] = "2026-12-17 09:00:00 +0300"
    p.write_text(json.dumps(k, ensure_ascii=False), encoding="utf-8")
    assert O.main(["kapi", str(p), "--plan", "20,40"]) == 1
    assert O.main(["kapi", "--deneme", "66", "--plan", "10,40"]) == 1


GERCEK = sorted(O.KART_DIR.glob("*.json")) if O.KART_DIR.exists() else []
# Mühürlü olup denetle'den geçmeyen kart: değiştirilemez, bulgusu burada kilitli (yeni istisna EKLENMEZ).
# B07 (O28, 17.12 04:04): getirisiz sınıflama kartı; hacim satırı yok, başlangıç kural metni ("mühür günü ... 09:55").
# muhurle() denetle'siz mühürlemez: mühür satırı bu yoldan yazılmamış.
BILINEN = {"AKD30-B07-GERIALIM-1712.json": ["hacim kontrol satırı yok", "baslangic tarih değil"]}


@pytest.mark.skipif(not GERCEK, reason="onkayit/ kartı yok")
def test_gercek_kartlar_gecerli_ve_baslangic_muhurden_sonra():
    for p in GERCEK:
        k = json.loads(p.read_text(encoding="utf-8"))
        assert O.denetle(k) == BILINEN.get(p.name, []), p.name
        if k["tur"] == "hipotez":
            # keşif ile hüküm ayrı: başlangıç mühür gününden sonra, ya da aynı gün ve mühür seans açılışından (09:55) önce
            # (O20: B04 05:09 / B15 05:22 mühürlü, başlangıç 16.12; hükme giren ilk veri 09:55 sonrası, dakika düzeyinde sonra)
            mt = str(k["muhur_tarihi"])
            if p.name in BILINEN:
                assert str(k["baslangic"]).startswith("mühür günü") and mt[11:16] < "09:55", p.name
            else:
                assert k["baslangic"] > mt[:10] or (k["baslangic"] == mt[:10] and mt[11:16] < "09:55"), p.name
            assert O.etkin_kapi(k) >= O.kapi_t(k["aile_deneme"]) - 1e-9


@pytest.mark.skipif(not O.MUHUR.exists(), reason="mühür dosyası yok")
def test_gercek_muhurler_tamam():
    assert O.dogrula()["sorun"] == 0
