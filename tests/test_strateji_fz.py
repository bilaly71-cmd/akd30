"""13.11: strateji karnesi XU030'a göre fazla getiri (fz)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import akd30_strateji as S  # noqa: E402


def test_ozet_fz_ortalama():
    o = S._ozet([(True, 1.0), (False, -0.5)], 2, 0, [0.4, -0.2])
    assert o["ort"] == 0.25 and o["fz"] == 0.1 and o["n_fz"] == 2


def test_xu_r_pencereler(monkeypatch):
    f = {"2026-11-10": {"XU030": {"17:59": 100.0, "18:10": 101.0}},
         "2026-11-11": {"XU030": {"09:56": 102.01, "12:00": 103.0, "18:10": 99.99}}}
    monkeypatch.setattr(S, "_fiyat", lambda g, b: f[g])
    monkeypatch.setattr(S, "_XC", {})
    k = {"gun": "2026-11-10"}
    assert round(S._xu_r(k, "S1", {"gun": "2026-11-11", "an": "09:56"}, "2026-11-13"), 3) == 1.0
    assert round(S._xu_r(k, "S2", {"gun": "2026-11-11"}, "2026-11-13"), 3) == -1.0
    assert round(S._xu_r(k, "S6", {"gun": "2026-11-11"}, "2026-11-13"), 3) == round((99.99 / 102.01 - 1) * 100, 3)
    assert S._xu_r({"gun": "2026-11-09"}, "S1", {"gun": "2026-11-11"}, "2026-11-13") is None


def test_sekiz_gunden_eski_gun_de_hesaba_girer(tmp_path, monkeypatch):
    """23.12: 8 günlük önbellek dolunca eski gün yüklendiği anda atılıyor, KeyError yutuluyor, sonuç fz'ye hiç girmiyordu."""
    import json
    gunler = [f"2026-10-{g:02d}" for g in range(1, 13)]
    for i, g in enumerate(gunler):
        (tmp_path / g).mkdir()
        (tmp_path / g / "fiyat_1dk.json").write_text(json.dumps({"f": {"XU030": {"09:56": 100 + i, "18:10": 101 + i}, "AAA": {"09:56": 1.0}}}), encoding="utf-8")
    for ad, d in (("ANLIK", tmp_path), ("_FC", {}), ("_XC", {})):
        monkeypatch.setattr(S, ad, d)
    for tekrar in range(2):   # ikinci tur önbellekten
        for a, b in zip(gunler, gunler[1:]):
            assert S._xu_r({"gun": a}, "S1", {"gun": b, "an": "09:56"}, "2026-12-23") == 0.0
        assert S._fiyat(gunler[0], "2026-12-23")["AAA"] == {"09:56": 1.0}
    assert len(S._FC) <= 8 and len(S._XC) == 12
    okuma = []
    monkeypatch.setattr(S, "_oku", lambda y: okuma.append(y))
    S._xu_r({"gun": gunler[0]}, "S1", {"gun": gunler[1], "an": "09:56"}, "2026-12-23")
    assert okuma == []   # dosya yeniden okunmaz
