"""firsat_yon / firsat_karne / yon_cagri: sentetik veri, ag yok."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import firsat_canli as fc  # noqa: E402
import firsat_karne as fk  # noqa: E402
import firsat_yon as fy  # noqa: E402


def _P(n=60):
    idx = pd.bdate_range("2026-01-05", periods=n)
    C = pd.DataFrame({"XU100": np.linspace(100, 110, n), "AAA": np.linspace(50, 55, n)}, index=idx)
    return {"kapanis": C, "acilis": C.copy()}


def test_pencereler_sinir_ve_aykiri():
    P = _P()
    C, O = P["kapanis"], P["acilis"]
    assert fy.pencereler(C, O, "AAA", 3) is None            # baslangic disi
    assert fy.pencereler(C, O, "AAA", len(C) - 2) is None   # sonra penceresi tasar
    assert set(fy.pencereler(C, O, "AAA", 30)) == set(fy.PENCERE)
    O2 = O.copy(); O2.loc[O2.index[30], "AAA"] = 1.0         # %98 gap = veri kusuru
    assert fy.pencereler(C, O2, "AAA", 30) is None


def test_dakika_bacak_az_veri_bos():
    assert fy.dakika_bacak([]) == {}


def test_dakika_bacak_sinyalsiz_veri_maliyeti_asmaz():
    rng = np.random.default_rng(1)
    s = [{"gun": f"g{k % 5}", "hisse": f"H{k % 30}", "W": 15, "t": 600 + k % 300, "kons": float(rng.normal()), "gp": float(rng.normal() * 0.003),
          "algo": None, "r30": float(rng.normal() * 0.003)} for k in range(1500)]
    r = fy.dakika_bacak(s)
    assert r["uzun_net"] < 0 and r["kisa_net"] < 0 and len(r["bes"]) == 5


def test_karne_dondurma_oncesi_oos_sayilmaz(monkeypatch):
    P = _P()
    d0 = P["kapanis"].index[40]
    monkeypatch.setattr(fk.fg, "bilanco_olaylar", lambda: [("AAA", "2026Q3", d0 - pd.Timedelta(hours=1)), ("AAA", "2026Q4", P["kapanis"].index[50] - pd.Timedelta(hours=1))])
    k = fk.karne(P, {"dondurma": str(d0.date()), "kurallar": [{"id": "K_BILANCO_IC_KISA", "maliyet": 0.002}]}, uye=False)
    assert k["dondurma_gunu_gozlem"]["n"] == 1 and k["oos"]["n"] == 1
    assert fk.karne(P, {"dondurma": "2030-01-01", "kurallar": [{"id": "K_BILANCO_IC_KISA", "maliyet": 0.002}]}, uye=False)["durum"].startswith("bekliyor")


def test_yon_varsayilan_pozisyonsuz(monkeypatch, tmp_path):
    monkeypatch.setattr(fc, "AKD", tmp_path)
    monkeypatch.setattr(fc, "bugun_bilanco", lambda g: set())
    y = fc.yon_cagri([], "2026-11-10")
    assert y["varsayilan"] == "POZISYONSUZ" and y["cagri"] == []


def test_yon_bilanco_gunu_kisa(monkeypatch, tmp_path):
    monkeypatch.setattr(fc, "AKD", tmp_path)
    monkeypatch.setattr(fc, "bugun_bilanco", lambda g: {"ZZZ"})
    y = fc.yon_cagri([], "2026-11-10")
    assert [c["durum"] for c in y["cagri"]] == ["KISA"]
