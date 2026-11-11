import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import gunici_ogren as go  # noqa: E402


def _s(g, bp, **k):
    d = {"gun": g, "bp": bp, "vwap_ust": True, "ema_yukari": True, "konum": 0.6, "rsi": 55.0, "gun_ret": 0.01, "fvg": False, "perakende15": -0.01}
    d.update(k); return d


def test_yuruyen_ileri_gelecege_bakmaz():
    # ilk 3 gun vwap_alt cok iyi gorunur, 4. gun tersine doner: WF filtreyi yalniz gecmisten secer
    S = []
    for g in ("d1", "d2", "d3"):
        S += [_s(g, 50, vwap_ust=False) for _ in range(8)] + [_s(g, -10) for _ in range(8)]
    S += [_s("d4", -40, vwap_ust=False) for _ in range(5)] + [_s("d4", 30) for _ in range(5)]
    r = go.yuruyen_ileri(S, ["d1", "d2", "d3", "d4"], ilk=3, n_min=15)
    assert r["gunler"][0]["filtre"] == "vwap_alt"
    assert r["wf"]["ort_bp"] == -40.0 and r["filtresiz_ayni_gunler"]["ort_bp"] == -5.0
    o = go.ozet([_s("a", 10), _s("a", -20), _s("b", 30)])
    assert o["n"] == 3 and o["isabet"] == 0.67 and o["gun_arti"] == "1/2"


def test_rsi_seri_cutler():
    import numpy as np
    import gunici_ogren2 as g2
    x = np.arange(100, dtype=float)                    # surekli yukselis -> RSI 100
    r = g2.rsi_seri(x, adim=5, n=14)
    assert np.isnan(r[:70]).all() and r[70] == 100.0
    y = np.r_[np.arange(50.0), np.arange(50.0, 0, -1)]  # yukselis sonra dusus -> sonda RSI 0
    assert g2.rsi_seri(y, 1, 14)[-1] == 0.0
