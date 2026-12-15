"""A09 (16.12): portal POST'una tek kısa yeniden deneme. Yalnız ağ hatası; HTTPError denenmez; bütçe aşılırsa denenmez."""
import sys
import urllib.error
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import akd30_portal as ap  # noqa: E402


@pytest.fixture
def kur(monkeypatch):
    monkeypatch.setattr(ap, "_env", lambda ad, v="": "x" * 30 if ad == "AKD30_YAZ_ANAHTAR" else v)
    monkeypatch.setattr(ap, "govde_kur", lambda: {"gun": "2026-12-16", "saat": "10:01", "anlik": [], "anlik_ozet": []})
    monkeypatch.setattr(ap, "bol", lambda d: (dict(d), {}))
    monkeypatch.setattr(ap, "_ESKI_WORKER", {"t": 0.0})
    monkeypatch.setattr(ap, "_YENIDEN", {"gun": "", "deneme": 0, "kurtardi": 0})
    uyku = []
    monkeypatch.setattr(ap, "_uyu", uyku.append)
    return uyku


def _sahte(monkeypatch, sira):
    """sira: her çağrıda sırayla fırlatılacak istisna ya da döndürülecek yanıt. Çağrı zaman aşımlarını kaydeder."""
    cagri = []

    def post(url, sir, g, z):
        cagri.append(z)
        x = sira.pop(0)
        if isinstance(x, BaseException):
            raise x
        return x
    monkeypatch.setattr(ap, "_post", post)
    return cagri


def _saat(monkeypatch, d):   # sahte monotonic: sırayla, bitince son değer
    monkeypatch.setattr(ap.time, "monotonic", lambda: d.pop(0) if len(d) > 1 else d[0])


def test_bir_hata_sonra_basari(kur, monkeypatch, capsys):
    cagri = _sahte(monkeypatch, [urllib.error.URLError("getaddrinfo failed"), {"tamam": True, "agir": True}])
    ok, m = ap.gonder()
    assert ok and m.startswith("portal 10:01")
    assert cagri == [15, ap.YENIDEN_ZAMAN_SN]          # ikinci deneme kısa zaman aşımıyla
    assert kur == [ap.YENIDEN_BEKLE_SN]                 # tek kısa bekleme
    assert ap._YENIDEN["deneme"] == 1 and ap._YENIDEN["kurtardi"] == 1
    assert ap._ESKI_WORKER["t"] == 0.0                  # yeniden deneme eski-worker bayrağını değiştirmez
    assert "URLError → tamam" in capsys.readouterr().out   # canlı loga tek satır


def test_iki_hata_sonra_vazgecer(kur, monkeypatch, capsys):
    cagri = _sahte(monkeypatch, [urllib.error.URLError("getaddrinfo failed"), TimeoutError("The read operation timed out")])
    ok, m = ap.gonder()
    assert not ok and m.startswith("portal TimeoutError")
    assert len(cagri) == 2 and len(kur) == 1             # yalnız TEK yeniden deneme
    assert ap._YENIDEN == {"gun": ap._YENIDEN["gun"], "deneme": 1, "kurtardi": 0}
    assert "yine TimeoutError" in capsys.readouterr().out


def test_http_hatasi_yeniden_denenmez(kur, monkeypatch):
    cagri = _sahte(monkeypatch, [urllib.error.HTTPError("u", 401, "yetkisiz", {}, None)])
    ok, m = ap.gonder()
    assert (ok, m) == (False, "portal HTTP 401")
    assert len(cagri) == 1 and kur == []


def test_butce_asilirsa_denenmez(kur, monkeypatch, capsys):
    # ilk deneme 18 sn sürmüş gibi: 20 - 18 - 2 = 0 < 3 sn → yeniden deneme yok, tur uzamaz
    _saat(monkeypatch, [100.0, 118.0])
    cagri = _sahte(monkeypatch, [TimeoutError("The read operation timed out")])
    ok, m = ap.gonder()
    assert not ok and len(cagri) == 1 and kur == []
    assert "denenmedi" in capsys.readouterr().out


def test_zaman_asimi_sonrasi_kalan_sure_kadar(kur, monkeypatch):
    # ilk deneme 15 sn zaman aşımı: ikinci deneme min(8, 20-15-2) = 3 sn; toplam hata yolu ≤ 20 sn
    _saat(monkeypatch, [100.0, 115.0, 118.5])
    cagri = _sahte(monkeypatch, [TimeoutError("timed out"), {"tamam": True, "agir": True}])
    ok, _ = ap.gonder()
    assert ok and cagri == [15, 3.0]


def test_eski_worker_yolu_da_korunur(kur, monkeypatch):
    # yeni biçime yanıt 'agir'sız (eski worker) → aynı dakika eski biçim; eski biçim POST'u ağ hatasında da bir kez denenir
    cagri = _sahte(monkeypatch, [{"tamam": True}, urllib.error.URLError("EOF occurred in violation of protocol"), {"tamam": True}])
    ok, m = ap.gonder()
    assert ok and "eski bicim" in m and len(cagri) == 3
    assert ap._ESKI_WORKER["t"] > 0                     # bu değişim yeniden denemeden değil, eski worker tespitinden


def test_ag_hatasi_siniflari():
    assert ap._ag_hatasi(urllib.error.URLError("x")) and ap._ag_hatasi(TimeoutError()) and ap._ag_hatasi(ConnectionResetError())
    assert not ap._ag_hatasi(urllib.error.HTTPError("u", 503, "x", {}, None)) and not ap._ag_hatasi(ValueError())
