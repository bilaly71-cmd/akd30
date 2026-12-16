"""A02 (16.12.2026): devir ek yükü (BOS_SN 120→30) + faz hizalama.

15.12 logu: devir biter 10:27:54 → ilk tur 11,6 sn, dakika sınırını aşar → eski hedef (şimdi + 1 dk, :05) 10:29:05 → 10:28 boş.
131 kısa atlamanın 128'i bu kalıp (tarama_4x20/2_sistem.md). Kural: kısa tur dakikayı aştıysa ve yeni dakikada tur yoksa,
dakikanın ilk 30 sn'sinde hemen koş. Uzun tur (yük) ve boş çekim (ağ kopuk) eski hizada kalır.
"""
from __future__ import annotations

import datetime as dt
import importlib
import os
import sys
from pathlib import Path

import pytest

KOK = Path(os.environ.get("TAKAS_KOK", "C:/dev/takas-analiz"))
sys.path.insert(0, str(KOK))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))

canli = importlib.import_module("akd30_canli")
GUN = dt.date.today()


def _an(s: str) -> dt.datetime:
    return dt.datetime.combine(GUN, dt.time.fromisoformat(s))


def test_bos_sn_30():
    assert canli.BOS_SN == 30
    assert canli._bos_bekle.__defaults__[0] == 30   # varsayılan argüman tanım anında bağlanır


@pytest.mark.parametrize("simdi, son_an, sure, aralik, beklenen", [
    ("10:28:06", "10:27", 11.6, 1, True),    # 15.12 10:27:54 devir sonrası: dakika aşıldı → hemen
    ("10:28:15", "10:28", 5.0, 1, False),    # olağan tur: aynı dakika
    ("13:30:08", "13:29", 52.3, 1, False),   # uzun tur (yük): eski hiza
    ("10:28:40", "10:27", 20.0, 1, False),   # dakikanın ikinci yarısı: eski hiza
    ("10:28:06", "10:27", 11.6, 5, False),   # yalnız 1 dk aralık
    ("10:28:06", None, 11.6, 1, False),      # önceki an yok (boş çekim / ilk tur boş)
])
def test_faz_kaymasi(simdi, son_an, sure, aralik, beklenen):
    assert canli.faz_kaymasi(_an(simdi), aralik, son_an, sure) is beklenen


class _Sahte:
    """Sahte saat + tur: tur başlangıçlarını kaydeder; main() döngüsünü Chrome'suz koşar."""

    def __init__(self, monkeypatch, bas: str, turlar: list[tuple[float, bool]]):
        self.saat = _an(bas)
        self.turlar = list(turlar)     # (süre sn, veri geldi mi)
        self.baslar: list[str] = []
        s = self

        class _DT(dt.datetime):
            @classmethod
            def now(cls, tz=None):
                return cls.combine(s.saat.date(), s.saat.time())

        class _Sayfa:
            def wait_for_timeout(self, ms):
                s.saat += dt.timedelta(milliseconds=ms)

        class _Oturum:
            def __init__(self, *a, **k):
                self.page = _Sayfa()

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        def _tur(o, kodlar, onceki):
            self.baslar.append(f"{self.saat:%H:%M:%S}")
            sure, dolu = self.turlar.pop(0)
            an = (self.saat + dt.timedelta(seconds=2)).strftime("%H:%M")   # gerçek: etiket çekimden sonra
            self.saat += dt.timedelta(seconds=sure)
            return (an, {"X": []}) if dolu else onceki

        monkeypatch.setattr(canli.dt, "datetime", _DT)
        monkeypatch.setattr(canli.time, "time", lambda: s.saat.timestamp())
        monkeypatch.setattr(canli.time, "sleep", lambda sn: None)
        monkeypatch.setattr(canli, "Oturum", _Oturum)
        monkeypatch.setattr(canli, "tur", _tur)
        monkeypatch.setattr(canli, "baslik_yakala", lambda o: None)
        monkeypatch.setattr(canli, "giris_duzeldi", lambda: False)
        monkeypatch.setattr(canli, "_log", lambda m: None)
        monkeypatch.setattr(canli.profil_sira, "istek_var", lambda: False)
        monkeypatch.setattr(canli.profil_sira, "profil_kilitli", lambda: False)
        monkeypatch.setattr(canli.profil_sira, "tutuyorum", lambda e: None)

    def kos(self, bitis: str) -> list[str]:
        canli.main(["X"], 1.0, dt.time.fromisoformat(bitis))
        return self.baslar


def test_devir_sonrasi_dakika_bos_kalmaz(monkeypatch):
    """10:27:54'te başlayan 12 sn'lik tur dakikayı aşar → 10:28'de hemen ikinci tur (önce 10:29:05'e kayıyordu)."""
    s = _Sahte(monkeypatch, "10:27:54", [(12, True), (5, True), (5, True), (5, True)])
    assert s.kos("10:30:30") == ["10:27:54", "10:28:06", "10:29:05", "10:30:05"]


def test_bos_cekim_art_arda_tur_dondurmez(monkeypatch):
    """Ağ kopuk: tur önceki anı döndürür; dakika başında olsa da hemen tekrar YOK, :05 hizası."""
    s = _Sahte(monkeypatch, "10:27:54", [(3, True), (3, False), (3, False), (3, True)])
    assert s.kos("10:30:30") == ["10:27:54", "10:28:05", "10:29:05", "10:30:05"]


def test_uzun_tur_eski_hizada(monkeypatch):
    """Yük altında 52 sn'lik tur: makineyi sıkıştırmamak için hemen tekrar yok (eski davranış)."""
    s = _Sahte(monkeypatch, "13:29:16", [(52, True), (5, True), (5, True)])
    assert s.kos("13:32:30") == ["13:29:16", "13:31:05", "13:32:05"]
