"""VIOP duvar-saati butcesi (16.11.2026).

Neden: 16.11'de canli dongunun 53 kosusunun 10'u 5 dk'yi asti (en uzun 1.177 sn), sebep VIOP cekiminde asili
kalan fetch'ler; page.evaluate'in zaman asimi yok. Burada olculen sey: (1) butce asilinca VIOP soguyor ve
sonraki turlar ana donguyu hic bekletmiyor, (2) normal hizda hicbir sey degismiyor, (3) JS'e gercekten bir
son tarih gidiyor, (4) "butce" isaretli kodlar hata sayisindan ayri raporlaniyor.
"""
import datetime as dt
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import akd30_viop as v  # noqa: E402


class _Sayfa:
    """page.evaluate taklidi: istenen sure kadar oyalanir, cagrilan argumani saklar."""

    def __init__(self, gecikme=0.0, sonuc=None):
        self.gecikme, self.sonuc, self.arg = gecikme, sonuc, None

    def evaluate(self, js, arg):
        self.arg = (js, arg)
        if self.gecikme:
            time.sleep(self.gecikme)
        return self.sonuc if self.sonuc is not None else {"hata": "baslik yok"}


class _O:
    def __init__(self, sayfa):
        self.page = sayfa


def _sifirla():
    v._durum.update({"son": None, "soguma": None, "atlanan": 0})


def test_butce_sabitleri_makul():
    _sifirla()
    assert 30 <= v.BUTCE_SN <= 180          # 5 dk'lik turun icine sigmali
    assert v.BUTCE_SN < v.ARALIK_DK * 60    # butce tur araligindan kisa
    assert v.SOGUMA_DK >= v.ARALIK_DK       # soguma en az bir tur atlatmali


def test_js_son_tarih_gonderiliyor():
    """JS'e Date.now() ile kiyaslanacak bir bitis damgasi gider ve ~BUTCE_SN sonrasidir."""
    _sifirla()
    s = _Sayfa()
    once = time.time() * 1000
    v.tur(_O(s), "14:00", "KULLANILMAYAN", zorla=True)
    js, arg = s.arg
    assert "butce" in js and "Date.now()" in js       # kendi butceli snippet'i, akd30_canli._FIYAT degil
    assert js is v._FIYAT_BUTCE
    bitis = arg[4]
    assert once + (v.BUTCE_SN - 5) * 1000 <= bitis <= once + (v.BUTCE_SN + 5) * 1000


def test_hizli_turda_soguma_yok():
    """Normal hizda davranis degismez: soguma kurulmaz, sonraki tur calisir."""
    _sifirla()
    s = _Sayfa(gecikme=0.0)
    v.tur(_O(s), "14:00", "x", zorla=True)
    assert v._durum["soguma"] is None


def test_butce_asilinca_soguma_ve_atlama():
    """Adim butceyi asarsa: soguma kurulur, sonraki turlar '' doner (ana dongu beklemez)."""
    _sifirla()
    butce_yedek, seans_yedek = v.BUTCE_SN, v.SEANS
    try:
        v.BUTCE_SN = 0.05                      # testi hizlandirmak icin butceyi kucult
        v.SEANS = (dt.time(0, 0), dt.time(23, 59))   # test saat kacta kosarsa kossun seans kapisi gecsin
        s = _Sayfa(gecikme=0.2)
        m = v.tur(_O(s), "14:00", "x", zorla=True)
        assert "BUTCE ASILDI" in m
        assert v._durum["soguma"] is not None and v._durum["soguma"] > dt.datetime.now()
        # Gercek bir sonraki tik: 5 dk kapisi (daha ucuz oldugu icin once bakilir) gecer, soguma kapisi tutar.
        v._durum["son"] = dt.datetime.now() - dt.timedelta(minutes=v.ARALIK_DK)
        s2 = _Sayfa(gecikme=0.0)
        assert v.tur(_O(s2), "14:06", "x") == ""   # zorla=False: soguma kapisi
        assert s2.arg is None                      # sayfaya hic gidilmedi
        assert v._durum["atlanan"] == 1
    finally:
        v.BUTCE_SN, v.SEANS = butce_yedek, seans_yedek
        _sifirla()


def test_soguma_bitince_devam():
    _sifirla()
    v._durum["soguma"] = dt.datetime.now() - dt.timedelta(seconds=1)   # suresi dolmus
    s = _Sayfa()
    v.tur(_O(s), "14:00", "x", zorla=True)
    assert s.arg is not None                   # soguma gecti, cekim yapildi
    assert v._durum["soguma"] is None          # hizli kostugu icin temizlendi


def test_soguma_kur_esikte():
    _sifirla()
    assert v._soguma_kur(v.BUTCE_SN - 0.01) == ""
    assert v._durum["soguma"] is None
    assert "BUTCE ASILDI" in v._soguma_kur(v.BUTCE_SN + 1)
    assert v._durum["soguma"] is not None
    _sifirla()
