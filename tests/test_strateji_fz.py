"""13.11: strateji karnesi XU030'a göre fazla getiri (fz)."""
import akd30_strateji as S


def test_ozet_fz_ortalama():
    o = S._ozet([(True, 1.0), (False, -0.5)], 2, 0, [0.4, -0.2])
    assert o["ort"] == 0.25 and o["fz"] == 0.1 and o["n_fz"] == 2


def test_xu_r_pencereler(monkeypatch):
    f = {"2026-11-10": {"XU030": {"17:59": 100.0, "18:10": 101.0}},
         "2026-11-11": {"XU030": {"09:56": 102.01, "12:00": 103.0, "18:10": 99.99}}}
    monkeypatch.setattr(S, "_fiyat", lambda g, b: f[g])
    k = {"gun": "2026-11-10"}
    assert round(S._xu_r(k, "S1", {"gun": "2026-11-11", "an": "09:56"}, "2026-11-13"), 3) == 1.0
    assert round(S._xu_r(k, "S2", {"gun": "2026-11-11"}, "2026-11-13"), 3) == -1.0
    assert round(S._xu_r(k, "S6", {"gun": "2026-11-11"}, "2026-11-13"), 3) == round((99.99 / 102.01 - 1) * 100, 3)
    assert S._xu_r({"gun": "2026-11-09"}, "S1", {"gun": "2026-11-11"}, "2026-11-13") is None
