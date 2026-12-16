"""Tur adim olcumu (18.11.2026).

Neden: 17.11'de 323 turun 21'i 5 dk'yi asti (en uzun 1.239,8 sn) ama log hangi adimin yedigini soylemiyordu;
"cikis kodu 0" saglik olcusu degil. Burada olculen: (1) hizli turda log'a tek kelime eklenmez, (2) esigi asan
turda en pahali adimlar log'a ve veri/saglik_tur.jsonl'e duser, (3) 1 sn altindaki adim log'u kalabalik etmez
ama dosyada durur, (4) saglik dosyasi yazilamazsa tur yine de devam eder.
"""
import json
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import akd30_canli as c  # noqa: E402


def _sifirla():
    c._adim.clear()


@pytest.fixture(autouse=True)
def _saglik_gecici(tmp_path, monkeypatch):
    """16.12 (O11): esik testi canli veri/saglik_tur.jsonl'e sahte satir yaziyordu (38 satir birikti). Her test gecici dosyaya yazar."""
    canli = c.AKD / "veri" / "saglik_tur.jsonl"
    once = canli.stat().st_size if canli.exists() else -1
    monkeypatch.setattr(c, "SAGLIK", tmp_path / "saglik_gecici.jsonl")
    yield
    sonra = canli.stat().st_size if canli.exists() else -1
    assert sonra == once, "test canli saglik dosyasina yazdi"


def test_dmg_biriktirir_ve_yeni_baslangic_dondurur():
    _sifirla()
    b = time.monotonic()
    b2 = c._dmg("akd", b)
    assert b2 >= b
    assert c._adim["akd"] >= 0
    c._dmg("akd", b2)
    assert len(c._adim) == 1, "ayni ad iki kez olculunce toplanir, ikinci anahtar acilmaz"


def test_hizli_turda_log_eki_yok():
    _sifirla()
    c._adim["akd"] = 5.0
    assert c._adim_ozet(30.0, "10:05", "2026-11-18") == ""


def test_yavas_turda_en_pahali_adimlar_yazilir(tmp_path, monkeypatch):
    _sifirla()
    monkeypatch.setattr(c, "SAGLIK", tmp_path / "saglik_tur.jsonl")
    c._adim.update({"akd": 700.0, "fiyat": 80.0, "portal": 2.0, "anlik": 0.4})
    ek = c._adim_ozet(800.0, "13:18", "2026-11-18")
    assert "YAVAS TUR" in ek
    assert ek.index("akd 700 sn") < ek.index("fiyat 80 sn"), "en pahali adim basta"
    assert "anlik" not in ek, "1 sn altindaki adim log'u kalabalik etmez"
    kayit = json.loads((tmp_path / "saglik_tur.jsonl").read_text(encoding="utf-8").strip())
    assert kayit["toplam_sn"] == 800.0 and kayit["an"] == "13:18"
    assert kayit["adim"]["anlik"] == 0.4, "dosyada tam kirilim durur (log'da kirpilir)"


def test_esik_sinirinda_davranis():
    _sifirla()
    c._adim["akd"] = 1.0
    assert c._adim_ozet(c.ADIM_ESIK_SN - 0.1, "10:00", "2026-11-18") == ""
    assert c._adim_ozet(c.ADIM_ESIK_SN, "10:00", "2026-11-18") != ""


def test_saglik_yazilamazsa_tur_devam_eder(tmp_path, monkeypatch):
    _sifirla()
    monkeypatch.setattr(c, "SAGLIK", tmp_path / "yok" / "s.jsonl")
    monkeypatch.setattr(c.Path, "mkdir", lambda *a, **k: (_ for _ in ()).throw(OSError("disk dolu")))
    c._adim["akd"] = 500.0
    assert "YAVAS TUR" in c._adim_ozet(500.0, "13:18", "2026-11-18"), "kayit basarisiz olsa da log eki doner"
