import sys
from pathlib import Path
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import kurum_ikili as K  # noqa: E402


def m(*rows):
    return np.array(rows, float)


def test_hedef_stop_sure():
    gun = [m([100, 100.8, 99.9, 100.5]), m([100, 100.1, 99.0, 99.5])]
    assert K.yaris(gun, 0, 1, 1)[:2] == (1.0, "hedef")
    assert K.yaris(gun, 0, 1, -1)[:2] == (-1.0, "stop")
    r, c, *_ = K.yaris([m([100, 100.3, 99.8, 100.1], [100.1, 100.4, 99.9, 100.2])], 0, 1, 1)
    assert c == "sure" and abs(r - 0.2 / 0.7) < 1e-9


def test_ayni_mum_yol_varsayimi():
    yuk = [m([100, 100.8, 99.2, 100.5])]   # yükselen: önce dip
    assert K.yaris(yuk, 0, 1, 1)[0] == -1.0 and K.yaris(yuk, 0, 1, -1)[0] == 1.0
    dus = [m([100, 100.8, 99.2, 99.5])]    # düşen: önce tepe
    assert K.yaris(dus, 0, 1, 1)[0] == 1.0 and K.yaris(dus, 0, 1, -1)[0] == -1.0


def test_ufuk_disi_mum_sonucu_degistirmez():
    a = [m([100, 100.3, 99.8, 100.1]), m([100.1, 100.2, 99.2, 99.5])]
    b = [a[0], m([100.1, 105, 90, 95])]
    assert K.yaris(a, 0, 1, 1) == K.yaris(b, 0, 1, 1)


def test_maske_ikili():
    E = pd.DataFrame({k: [0.0, 0.0] for k in K.KUR})
    E.loc[0, "GRM"] = 0.04; E.loc[0, "MLB"] = -0.05
    E.loc[1, "GRM"] = 0.04; E.loc[1, "MLB"] = -0.01
    mk = K.maske(E, (("GRM", 1), ("MLB", -1)), 0.03)
    assert mk.tolist() == [True, False]
