"""Profil sırası: bayat istek döngüyü sonsuza kilitlemesin (17.11.2026 kör gün dersi).

O gün olan: `takas_radar telegram-dinle` daemon'u 08:12'de profil istedi, hiç ölmediği için atexit'e gelmedi,
istek dosyası kaldı → gün içi döngü 09:57-18:15 bekledi, /akd30 sayfası bütün gün güncellenmedi.
"""
from __future__ import annotations

import datetime as dt
import importlib
import os
import sys
import time
from pathlib import Path

import pytest

KOK = Path(os.environ.get("TAKAS_KOK", "C:/dev/takas-analiz"))
sys.path.insert(0, str(KOK))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))

ps = importlib.import_module("takas_radar.profil_sira")


@pytest.fixture()
def istek(tmp_path, monkeypatch):
    y = tmp_path / "_canli.istek"
    monkeypatch.setattr(ps, "ISTEK", y)
    monkeypatch.setattr(ps, "PROFIL", tmp_path / "profil")   # lockfile yok → kilitli değil
    return y


def test_yasayan_taze_istek_gecerli(istek):
    istek.write_text(str(os.getpid()))
    assert ps.istek_var() is True
    assert istek.exists()


def test_olu_surec_istegi_silinir(istek):
    istek.write_text("999999")           # olmayan pid
    assert ps.istek_var() is False
    assert not istek.exists()


def test_yasayan_ama_bayat_istek_yok_sayilir(istek):
    """ASIL DÜZELTME: süreç yaşıyor (ölümsüz daemon) ama istek TTL'i aştı → döngü beklemez."""
    istek.write_text(str(os.getpid()))
    eski = time.time() - (ps.ISTEK_TTL_DK + 1) * 60
    os.utime(istek, (eski, eski))
    assert ps.istek_var() is False
    assert not istek.exists()


def test_ttl_sinirinin_altinda_hala_gecerli(istek):
    istek.write_text(str(os.getpid()))
    eski = time.time() - (ps.ISTEK_TTL_DK - 2) * 60
    os.utime(istek, (eski, eski))
    assert ps.istek_var() is True


def test_birak_istegi_siler(istek):
    """Bağlam kapanınca (toplu._baglam close kancası) istek atexit'i beklemeden gider."""
    istek.write_text(str(os.getpid()))
    ps.birak()
    assert not istek.exists()


def test_baglam_kapanisa_birak_bagliyor():
    """toplu._baglam, sira=True iken bağlamın close olayına birak()'ı bağlar."""
    kaynak = (KOK / "takas_radar" / "toplu.py").read_text(encoding="utf-8")
    assert 'baglam.on("close"' in kaynak and "birak()" in kaynak


def test_bos_bekle_uzun_beklemede_uyarir(monkeypatch, tmp_path):
    """Döngü 20 dk'dan uzun beklerse bir kez Telegram uyarısı; sessiz kör gün olmasın."""
    canli = importlib.import_module("akd30_canli")
    monkeypatch.setattr(canli.profil_sira, "ISTEK", tmp_path / "_canli.istek")
    monkeypatch.setattr(canli.profil_sira, "istek_var", lambda: True)       # hep meşgul
    monkeypatch.setattr(canli.profil_sira, "profil_kilitli", lambda: False)
    uyarilar: list[str] = []
    monkeypatch.setattr(canli, "_uyar", uyarilar.append)
    monkeypatch.setattr(canli.time, "sleep", lambda s: None)

    t = {"v": 1000.0}
    monkeypatch.setattr(canli.time, "time", lambda: t["v"])
    sayac = {"n": 0}
    bitis = dt.time(23, 59)

    class _DT(dt.datetime):
        @classmethod
        def now(cls):
            sayac["n"] += 1
            t["v"] += 60          # her turda 1 dk ilerle
            if sayac["n"] > 40:   # 40 dk sonra seansı bitir
                return cls.combine(dt.date.today(), dt.time(23, 59, 59))
            return cls.combine(dt.date.today(), dt.time(12, 0))

    monkeypatch.setattr(canli.dt, "datetime", _DT)
    assert canli._bos_bekle(bitis) is False
    assert len(uyarilar) == 1, uyarilar
    assert "güncellenmiyor" in uyarilar[0]
