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


def test_rsi_motor_kapi_ve_gelecege_bakmaz():
    import random
    import rsi_motor as rm
    Y = [f"d{k}{s}" for k in range(8) for s in "so"]
    taban = [{"yarim": y, "gun": y[:-1], "bp": 10.0} for y in Y for _ in range(3)]
    gurultu = [{"yarim": y, "gun": y[:-1], "bp": 10.0 + (30 if k % 2 else -28)} for k, y in enumerate(Y) for _ in range(3)]
    tutarli = [{"yarim": y, "gun": y[:-1], "bp": 16.0 + (k % 3)} for k, y in enumerate(Y) for _ in range(3)]
    assert not rm.kapi(taban, gurultu, Y)["gecti"] and rm.kapi(taban, tutarli, Y)["gecti"]
    # motor: k. yarim seansta yalniz onceki yarimlarla ogrenir. Rakip yalniz SON 2 yarimda iyi -> gecmise bakan motor terfi ettiremez
    G0 = rm.canli_genom()
    def degerle(G):
        if G == G0:
            return taban
        return [{"yarim": y, "gun": y[:-1], "bp": (90.0 if k >= 14 else 10.0)} for k, y in enumerate(Y) for _ in range(3)]
    sec = []
    orj = rm.ogren
    def casus(d, G, gecmis, *a, **k):
        sec.append(len(gecmis)); return orj(d, G, gecmis, *a, **k)
    rm.ogren = casus
    try:
        m = rm.meta_test(degerle, G0, Y, (), nesil=1, rakip=8)
    finally:
        rm.ogren = orj
    assert sec == list(range(rm.ILK, len(Y))) and all(not a["terfi"] for a in m["adimlar"][:9])
