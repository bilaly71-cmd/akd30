import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import akd30_hikaye as h  # noqa: E402


def test_bolumle_sat_sonra_al():
    # önce -100'e iner, sonra +300'e çıkar; küçük titreşimler evre sayılmaz
    y = [0, -20, -60, -55, -100, -90, 0, 100, 95, 200, 300]
    ev = h.bolumle(y, 40)
    assert ev == [(0, 4), (4, 10)]


def test_bolumle_tek_yon():
    y = [0, 10, 5, 30, 25, 60]
    assert h.bolumle(y, 20) == [(0, 5)]


def test_bicim():
    assert h.tl(1.76e9) == "+1,76 mr TL"
    assert h.tl(-4.1e6) == "−4,1 mn TL"
    assert h.yuzde(-1.07) == "−%1,07"
    assert h.lot(23_680_000) == "23,68 mn lot"
    assert h.tarih_metni("2026-11-06") == "6 Kasım 2026, Cuma"


def test_hisse_analiz_evre_ve_karsi_taraf():
    # 10:00-10:30 A sattı (B aldı), 10:30-11:00 A aldı (C sattı); fiyat 100 -> 98 -> 103
    seri, hacim, f = {}, {}, {}
    for i in range(61):
        t = 600 + i
        a = -100000 * i if i <= 30 else -3000000 + 200000 * (i - 30)
        b = 100000 * min(i, 30)
        c = -200000 * max(i - 30, 0)
        seri[t] = {"XXX": [["A", a, a * 100.0], ["B", b, b * 100.0], ["C", c, c * 100.0]]}
        hacim[t] = {"XXX": 2e7 * (i + 1)}
        f[t] = 100 - 2 * i / 30 if i <= 30 else 98 + 5 * (i - 30) / 30
    r = h.hisse_analiz("XXX", {"XXX": f}, {"XXX": 100}, seri, hacim)
    a = next(x for x in r["aktorler"] if x["k"] == "A")
    assert [e["yon"] for e in a["evreler"]] == ["sat", "al"]
    assert a["evreler"][0]["karsi"][0]["k"] == "B"
    assert a["evreler"][1]["karsi"][0]["k"] == "C"
    assert a["fark"] and a["fark"][0]["sira"] == "önce sat, sonra geri al"


def test_karne_etkin_sayi_gun_kumesinden():
    import akd30_evre_karne as k
    # 25 gün × 10 olay, isabet %60. Bağımsız: her gün 6/10. Bağlı: 15 gün hep tutmuş, 10 gün hiç tutmamış → bilgi 25 olaylık.
    assert k.etkin_n([(6, 10)] * 25) == 250
    assert 20 <= k.etkin_n([(10, 10)] * 15 + [(0, 10)] * 10) <= 25
    assert k.etkin_n([(5, 5)] * 4) == 20 and k.etkin_n([(1, 2)]) == 2            # hepsi tutmuş / tek gün: düzeltme yok
    b, d = k.Kova("bağlı"), k.Kova("dağınık")
    for g in range(25):
        for i in range(10):
            b.ekle("kap", 1.0 if g < 15 else -1.0, f"g{g:02d}")
            d.ekle("kap", 1.0 if i < 6 else -1.0, f"g{g:02d}")
    bo, do = b.ozet()["kap"], d.ozet()["kap"]
    assert bo["isabet"] == do["isabet"] == 0.6 and (bo["hukum"], do["hukum"]) == ("belirsiz", "işaret var")
    assert bo["etkin"] < 26 and do["etkin"] == 250


def test_karne_anlatimi_20_gunden_sonra_erken_demez():
    import akd30_evre_karne as k
    sat = lambda ad: {"etiket": ad, "kap": {"n": 40, "isabet": 0.5, "hukum": "belirsiz"}}
    A = [sat("Fiyata karşı (düşerken toplama)"), sat("Fiyatla aynı yön")]
    az, cok = (" ".join(k.anlatim({"gunler": ["g"] * n, "A": A, "B": []}, {})) for n in (12, 37))
    assert "erken" in az and "hüküm değil" in az
    assert "erken" not in cok and "hüküm değil" not in cok and "37 günde" in cok and "(n=40, belirsiz)" in cok


def test_karne_hukum_gun_kapisi():
    import akd30_evre_karne as k
    assert k.hukum(150, 200, 5) == "erken"          # çok evre ama 5 gün: hüküm yok
    assert k.hukum(150, 200, 25) == "işaret var"
    assert k.hukum(50, 200, 25) == "ters işaret"
    assert k.hukum(100, 200, 25) == "belirsiz"
    assert k.hukum(150, 200, 25, 12.0) == "işaret var" and k.hukum(120, 200, 25) == "işaret var" and k.hukum(120, 200, 25, 25.0) == "belirsiz"
    lo, hi = k.wilson(60, 100)
    assert 0.5 < lo < 0.6 < hi < 0.7
