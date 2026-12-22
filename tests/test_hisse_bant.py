import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import hisse_bant as H  # noqa: E402
import olcu_bant as B  # noqa: E402

M = {"b": [-1.0, .13, .29, .36, .05, -.08, .25], "up": np.linspace(0, 3, 1001).tolist(), "dn": np.linspace(0, 3, 1001).tolist()}


def _L(n=60, h=4, tohum=1):
    r = np.random.default_rng(tohum); k = np.cumsum(r.normal(0, .01, (n, h)), 0) + 3; o = k + r.normal(0, .003, k.shape)
    return np.stack([o, np.maximum(o, k) + .01, np.minimum(o, k) - .008, k], 2)


def test_bugunun_sonucu_ihtimali_degistirmez():
    L = _L(); a = H.ihtimal(B.ozellik(L)[1][-1], M)[0]
    Z = L.copy(); Z[-1, :, 1] += .05; Z[-1, :, 2] -= .05; Z[-1, :, 3] += .03
    assert np.isfinite(a).all() and np.allclose(a, H.ihtimal(B.ozellik(Z)[1][-1], M)[0])


def test_uzak_esik_daha_dusuk_ihtimal():
    p = H.ihtimal(B.ozellik(_L())[1][-1], M)[0]
    assert (np.diff(p, axis=-1) <= 0).all() and (p >= 0).all() and (p <= 1).all()


def test_oynak_hisse_daha_yuksek_ihtimal():
    L = _L(); Z = L.copy(); Z[:, 0, 1] += .02; Z[:, 0, 2] -= .02
    a, b = (H.ihtimal(B.ozellik(x)[1][-1], M)[0] for x in (L, Z))
    assert (b[0] >= a[0]).all() and b[0, 0, 1] > a[0, 0, 1]


def test_hak_gunu_bandi_bos():
    L = _L(); L[-1, 1] -= .5
    p = H.ihtimal(B.ozellik(L)[1][-1], M)[0]
    assert np.isnan(p[1]).all() and np.isfinite(p[0]).all()
