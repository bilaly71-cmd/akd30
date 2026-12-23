"""birlesik_sinama: nedensellik (geleceği bozma), açık işlem kuralı, takvim portföyü ve boş veride yanlış alarm."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import birlesik_sinama as B  # noqa: E402


def sahte(gun=320, tohum=7):
    r = np.random.default_rng(tohum); S = [x for u in B.SEKTOR.values() for x in u] + ["TCELL", "TTKOM"]
    D = pd.bdate_range("2025-01-01", periods=gun); n = len(S)
    df = lambda x: pd.DataFrame(x, index=D, columns=S)
    piy = r.normal(0, .012, (gun, 1)); c = 100 * np.exp(np.cumsum(piy + r.normal(0, .015, (gun, n)), 0)); o = c * np.exp(r.normal(0, .004, (gun, n)))
    h, l = np.maximum(o, c) * 1.005, np.minimum(o, c) * .995
    top = np.full((gun, n), 1e9); net = {k: df(r.normal(0, 4e7, (gun, n))) for k in B.BUYUK + B.KARSI}
    x = 1000 * np.exp(np.cumsum(piy[:, 0])); xu = pd.DataFrame({"o": np.r_[1000, x[:-1]], "c": x}, index=D)
    return {"D": D, "S": S, "o": df(o), "h": df(h), "l": df(l), "c": df(c), "top": df(top), "net": net, "xu": xu}


def kos(p):
    t, a = B.teknik(p), B.akis(p)
    return B.kosullar(p, t, a, B.ciftler(p["S"], t))


def test_gelecek_bozulunca_karar_ayni():
    p = sahte(); q = sahte(); g = 260
    for k in "ohlc": q[k].iloc[g + 1:] *= 3.0
    for k in q["net"]: q["net"][k].iloc[g + 1:] *= -5.0
    q["xu"].iloc[g + 1:] *= 2.0
    a, b = kos(p), kos(q)
    assert set(a) == set(B.AD)
    for k in a:
        for x, y in zip(a[k], b[k]):
            assert np.array_equal(np.asarray(x)[:g + 1], np.asarray(y)[:g + 1]), k


def test_acik_islem_varken_yeni_sinyal_yok():
    M = np.zeros((12, 2), bool); M[[1, 2, 5, 6, 7], 0] = True; M[3, 1] = True
    E = B.olay_sec(M, 5)
    assert list(np.where(E[:, 0])[0]) == [1, 6] and list(np.where(E[:, 1])[0]) == [3]


def test_takvim_portfoyu_elle_hesap():
    n, N = 30, 3; W = np.zeros((n, 1)); W[5:25:5, 0] = 1.0
    G = {"ro": np.full((n, 1), .002), "rc": np.full((n, 1), .001)}; G["rc"][::2] += 1e-6
    ort, t, gun, _ = B.takvim(W.sum(1), W, G, N, 0, n)
    assert gun == 12 and abs(ort - ((.002 + .001 + .001) / 3 - B.MAL / 3) * 1e4) < .1 and t > 0


def test_rastgele_veride_kenar_yok():
    ts = []
    for s in range(4):
        r = B.olc(sahte(tohum=s), pd.Timestamp("2025-01-01"), pd.Timestamp("2026-06-01"))
        ts += [o["T"]["tk_t"] for o in r["K"].values() if o["T"].get("tk_t") is not None]
    # maliyet −: ortalama t sıfırın altında, uçlar makul
    assert len(ts) > 40 and np.mean(ts) < .3 and max(ts) < 4


def test_hukum_kurallari():
    iyi = {"TAR": {"n": 50, "net_bp": 20, "tk_t": 2.1, "p": .02}}; s = {"TAR": {"n": 20, "net_bp": 9, "tk_t": 1.2}}
    assert B.hukum(iyi, s, {"net_bp": 8, "t": 1.7}) == "ILERI_TEST"
    assert B.hukum(iyi, {"TAR": {"n": 20, "net_bp": -1, "tk_t": -.1}}, {"net_bp": 8, "t": 1.7}) == "RED"
    assert B.hukum({"TAR": {"n": 12, "net_bp": 90, "tk_t": 3, "p": .01}}, s, {"net_bp": 8, "t": 3}).startswith("BELIRSIZ")
