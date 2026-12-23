"""A20 (16.12.2026): BIST30 tek kaynak araclar/evren.py. Kopyaların hepsi ondan gelir; dönem sonu uyarısı nabızda."""
import datetime as dt
import sys
from pathlib import Path

ARACLAR = Path(__file__).resolve().parents[1] / "araclar"
sys.path.insert(0, str(ARACLAR))

import evren  # noqa: E402


def test_evren_otuz_tekil_ve_degismez():
    assert len(evren.BIST30) == 30 and len(set(evren.BIST30)) == 30
    assert isinstance(evren.BIST30, tuple)
    assert all(k.isalnum() and k.isupper() for k in evren.BIST30)
    dt.date.fromisoformat(evren.DOGRULANDI); dt.date.fromisoformat(evren.DONEM_SON)
    assert evren.DOGRULANDI <= evren.DONEM_SON


def test_dort_modul_ayni_liste_ve_kopya():
    import akd30_anlik, akd30_pano, akd30_ta_bolge, bofa_davranis  # noqa: E401
    for m in (akd30_anlik, akd30_pano, akd30_ta_bolge, bofa_davranis):
        assert list(m.BIST30) == list(evren.BIST30), m.__name__
        assert isinstance(m.BIST30, list) and m.BIST30 is not evren.BIST30, m.__name__
    assert akd30_ta_bolge.SEMBOLLER == list(evren.BIST30) + ["XU030"]


def test_kaynakta_sabit_kopya_kalmadi():
    # 30'luk sabit liste yalnız evren.py'de (olcu_b17 ölçtüğü evreni belgeleyen donmuş kopyayı bilerek tutar)
    for ad in ("akd30_anlik.py", "akd30_pano.py", "akd30_ta_bolge.py", "bofa_davranis.py"):
        metin = (ARACLAR / ad).read_text(encoding="utf-8-sig")
        assert "AEFES AKBNK" not in metin and '"AEFES", "AKBNK"' not in metin, ad


def test_donem_tablosu_bitisik_ve_donmus_kopyayla_ayni():
    import olcu_d18t as D
    T = evren.DONEMLER
    for a, b in zip(T, T[1:]):
        assert dt.date.fromisoformat(b[0]) == dt.date.fromisoformat(a[1]) + dt.timedelta(days=1), "dönemler arasında boşluk"
    for bas, bit, dog, kod in T:
        assert len(kod) == 30 == len(set(kod)) and bas < bit and dt.date.fromisoformat(dog) and list(kod) == sorted(kod)
        assert (bas, bit, set(kod)) in [(x[0], x[1], set(x[3])) for x in D.EVREN_DONEM], f"{bas}: olcu_d18t.EVREN_DONEM'e aynı listeyi ekle"


def test_gecis_kendiliginden():
    assert "ASTOR" in evren.liste("2026-12-31") and "HALKB" not in evren.liste("2026-12-31")
    assert "HALKB" in evren.liste("2027-01-04") and "ASTOR" not in evren.liste(dt.date(2027, 1, 4))
    assert set(evren.liste("2027-01-01")) ^ set(evren.liste("2026-12-31")) == {"ASTOR", "HALKB"}
    assert evren.BIST30 == evren.liste() and evren.liste("2020-01-01") == evren.DONEMLER[0][3]


def test_donem_gecti():
    son = dt.date.fromisoformat(evren.TABLO_SON)
    assert not evren.donem_gecti(son) and not evren.donem_gecti(evren.DOGRULANDI)
    assert evren.donem_gecti(son + dt.timedelta(days=1))
    assert evren.donem_gecti(dt.datetime.combine(son + dt.timedelta(days=2), dt.time(10, 30)))


def test_nabiz_donem_uyarisi(tmp_path):
    import akd30_nabiz as N
    son = dt.date.fromisoformat(evren.TABLO_SON)
    kodlar = lambda g: {s["kod"] for s in N.kontrol(dt.datetime.combine(g, dt.time(21, 0)), pano=tmp_path)}  # noqa: E731
    assert "evren_donem" not in kodlar(son) and "evren_donem" not in kodlar(dt.date(2027, 1, 4))
    assert "evren_donem" in kodlar(son + dt.timedelta(days=2))


def test_bist100_tarihli():
    import akd30_alarm as A
    a, b = A.bist100("2026-12-31"), A.bist100("2027-01-04")
    assert len(a) == len(b) == 100 == len(set(b)) and "ASTOR" in a and "ASTOR" not in b and {"SKBNK", "HALKB"} <= set(b)
    assert set(evren.liste("2026-12-31")) <= set(a) and set(evren.liste("2027-01-04")) <= set(b)


def test_yeni_giren_hissenin_kapanisi_dolar():
    import akd30_fiyat_doldur as F
    f = {"XU030": {"2026-12-22": 1.0}, "AKBNK": {}}
    F.doldur(f, {"HALKB": {"2026-12-22": 40.0}, "BILINMEYEN": {"2026-12-22": 9.0}})
    assert f["HALKB"] == {"2026-12-22": 40.0} and "BILINMEYEN" not in f


def test_seans_gunu_ve_yil_gecisi(tmp_path, monkeypatch):
    import akd30_kitap, akd30_strateji, akd30_viop, karne_olcu  # noqa: E401
    sg = akd30_viop.seans_gunu
    assert not sg(dt.date(2027, 1, 1)) and not sg(dt.date(2027, 1, 2)) and sg(dt.date(2027, 1, 4)) and sg(dt.date(2026, 5, 26)) and sg(dt.date(2027, 3, 8))
    for g in ("2026-12-31", "2027-01-01", "2027-01-04"):
        (tmp_path / g).mkdir(); (tmp_path / g / "fiyat_1dk.json").write_text("{}", encoding="utf8")
    for m, f in ((akd30_kitap, "islem_gunleri"), (akd30_strateji, "_islem_gunleri")):
        monkeypatch.setattr(m, "ANLIK", tmp_path); assert getattr(m, f)() == ["2026-12-31", "2027-01-04"], m.__name__
    monkeypatch.setattr(karne_olcu, "ANLIK", tmp_path); assert "2027-01-04" in karne_olcu._islem_gunleri()
    kalip = [p.name for p in ARACLAR.glob("*.py") if 'glob("2026-' in p.read_text(encoding="utf-8-sig")]
    assert not kalip, f"yıla sabit dosya kalıbı 2027'de günleri düşürür: {kalip}"
