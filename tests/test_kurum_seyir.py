"""kurum_seyir birim testleri (sentetik; veri dosyasına bağımlı değil)."""
import sys
from pathlib import Path
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import kurum_seyir as ks


def test_bant_sinirlari():
    assert ks.bant(-0.01) == "altı" and ks.bant(0.0) == "0-3%" and ks.bant(0.03) == "3-8%" and ks.bant(0.08) == "8%+"


def test_nw_t_sabit_seri_pozitif():
    m, t = ks.nw_t(np.r_[np.random.default_rng(1).normal(5, 1, 200)])
    assert abs(m - 5) < 0.3 and t > 10


def test_nw_t_kisa_seri_nan():
    assert np.isnan(ks.nw_t([1, 2, 3])[1])


def test_kapi_artar():
    assert ks.kapi_t(116) > ks.kapi_t(69) > 2.5


def test_hukum_kapisi():
    assert ks.hukum(3.2, 3.0, 40) == "TERFI-ADAY"
    assert ks.hukum(2.5, 3.0, 40) == "ILERI_TEST"
    assert ks.hukum(3.5, 3.0, 10) == "BELIRSIZ"      # az gün
    assert ks.hukum(-1.0, 3.0, 40) == "RED"


def test_sinif_onceligi():
    fon = {"OYA", "AKM"}
    assert ks.sinif("MLB", fon) == "yabanci" and ks.sinif("AKM", fon) == "banka" and ks.sinif("OYA", fon) == "fon"
    assert ks.sinif("XXX", fon) == "diger"


def test_hucre_gun_esli_fark():
    d = pd.date_range("2025-01-01", periods=40)
    ev = pd.DataFrame({"tarih": np.repeat(d, 2), "net_bp": np.tile([10.0, 0.0], 40),
                       "mutlak_bp": 0.0, "devam": True, "bozulma": False})
    r = ks.hucre(ev, np.tile([True, False], 40))
    assert abs(r["fark"] - 10) < 1e-9 and r["n_gun_fark"] == 40


def test_aday_sec_esik():
    rows = [dict(hucre="a", n_gun_fark=40, t_fark=2.5, fark=10), dict(hucre="b", n_gun_fark=10, t_fark=4, fark=9),
            dict(hucre="c", n_gun_fark=50, t_fark=-2.1, fark=-5), dict(hucre="d", n_gun_fark=50, t_fark=1.0, fark=1)]
    ad = ks.aday_sec(rows, 100)
    assert [a["hucre"] for a in ad] == ["a", "c"] and ad[1]["yon"] == -1
