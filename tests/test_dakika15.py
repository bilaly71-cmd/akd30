"""15 dk grup sınaması: ileriye bakmama, tekillik, giriş anı, kıyas (sentetik)."""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import olcu_dakika15 as O  # noqa: E402
import panel_dakika as PD  # noqa: E402


def veri(gun=3, hs=40, tohum=0):
    r = np.random.default_rng(tohum); H = np.cumsum(r.uniform(1, 2, (gun, hs, PD.NM)), 2)
    F = np.cumsum(r.normal(0, 1.5, (gun, hs, PD.NM, 5)), 2)
    return H, F, np.arange(hs) < 15


def test_kirk_hucre():
    h = O.hucreler(); assert len(h) == 40 and len({O.ad(c) for c in h}) == 40


def test_isaret_gelecegi_gormez():
    H, F, b = veri(); k = 14; m = O.E[k] + 1; H2, F2 = H.copy(), F.copy(); H2[:, :, m:] *= 3; F2[:, :, m:] = 7
    for tip in ("buyuk", "bitti"):
        a = O.isaret(F, H, b, "BofA", 0, tip, 1, "gun"); z = O.isaret(F2, H2, b, "BofA", 0, tip, 1, "gun")
        assert a[:, :, :k + 1].any() and (a[:, :, :k + 1] == z[:, :, :k + 1]).all()


def test_tekil_60dk():
    out = O.tekil(np.ones((1, 1, 32), bool))[0, 0]; assert np.where(out)[0].tolist() == list(range(0, 32, 4))


def test_giris_grup_sonundan_sonra():
    P = np.ones((1, 1, PD.NM)); k = 3; P[0, 0, O.E[k] + 1:] = 1.01   # sıçrama giriş dakikasında: getiriye girmez
    assert O.getiri(P, 15)[0, 0, k] == 0 and O.getiri(P, 15)[0, 0, k - 1] > 99


def test_fark_ekilen_etki_ve_engel():
    I = np.zeros((1, 40, 32), bool); I[0, 0, 5] = True; En = I.copy(); En[0, 1, 5] = True
    R = np.zeros((1, 40, 32)); R[0, 0, 5] = 30; R[0, 1, 5] = 999
    f = O.fark(I, R, np.arange(40) < 15, En); assert f[0, 0, 5] == 30 and np.isfinite(f).sum() == 1


def test_bosluk_isaret_vermez():
    H, F, b = veri(); H[:, :, O.E[6]] = np.nan; assert not O.isaret(F, H, b, "Ak", 1, "buyuk", 1, "sabah")[:, :, 6].any()
