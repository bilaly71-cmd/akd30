import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import akd30_portal as ap  # noqa: E402
import hisse_bant  # noqa: E402

G = "2026-12-21"


@pytest.fixture(autouse=True)
def temiz(monkeypatch):
    monkeypatch.setattr(ap, "_BANT", {"gun": None, "d": None, "t": 0.0}); monkeypatch.setattr(ap, "_iz", lambda m: None)


def test_gunde_bir_kez_hesaplanir(monkeypatch):
    n = []; monkeypatch.setattr(hisse_bant, "site", lambda g: n.append(g) or {"gun": g, "h": {"AAA": [1, [1, 1, 1], [1, 1, 1]]}})
    assert ap.bant_yuk(G, "10:04") is None and not n
    assert ap.bant_yuk(G, "10:05") == ap.bant_yuk(G, "15:00") and n == [G]
    ap.bant_yuk("2026-12-22", "11:00"); assert len(n) == 2


@pytest.mark.parametrize("hata", [ValueError, OSError, KeyError])
def test_hata_turu_dusurmez_ve_hemen_yeniden_denemez(monkeypatch, hata):
    n = []

    def patla(g):
        n.append(g); raise hata("x")
    monkeypatch.setattr(hisse_bant, "site", patla)
    assert ap.bant_yuk(G, "10:05") is None and ap.bant_yuk(G, "10:06") is None and len(n) == 1


def test_acilis_yoksa_systemexit_degil(monkeypatch):
    with pytest.raises(ValueError):
        hisse_bant.bugun("2026-12-20")   # pazar


def test_kapatma(monkeypatch):
    monkeypatch.setattr(ap, "BANT", False); assert ap.bant_yuk(G, "12:00") is None
