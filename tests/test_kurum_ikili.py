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


def _ileri_evren(sonra=6):
    """2 olaylı küçük evren: A, B kurala uyar; C uymaz (gap<0); D kontrol."""
    g = pd.Timestamp("2026-12-01")
    X = pd.DataFrame({"hisse": list("ABCD"), "t": g - pd.Timedelta(days=1), "g1": g, "sonra": sonra, **{k: 0.0 for k in K.KUR},
                      "gap": [0.01, 0.01, -0.01, 0.01], "konum_20g": 0.5, "R_S1": [0.8, -1.2, 0.8, -1.2], "s5": [100.0, 0.0, 0.0, 100.0]})
    X.loc[:2, "GRM"] = 0.04; X.loc[:2, "AKM"] = -0.05
    return X


def test_ileri_satir_bir_kez_yazar_ve_dondurur():
    y = K.ileri_satir(_ileri_evren(), [], en_az=4)
    assert [x["tip"] for x in y] == ["seri", "sinyal", "sonuc", "sinyal", "sonuc"]
    a = next(x for x in y if x["tip"] == "sonuc")
    assert a["id"].endswith("|A|2026-11-30") and abs(a["fazlaR"] - 1.0) < 1e-9 and a["f5g"] == 50.0
    E2 = _ileri_evren(); E2["R_S1"] = 5.0; E2["s5"] = 7.0            # veri sonradan değişse de sonuç donuk
    assert K.ileri_satir(E2, y, en_az=4) == []


def test_ileri_yarim_gun_ve_eksik_hisse_bekler():
    assert [x["tip"] for x in K.ileri_satir(_ileri_evren(sonra=0), [], en_az=4)] == ["seri"]      # ertesi seans yok
    assert [x["tip"] for x in K.ileri_satir(_ileri_evren(), [], en_az=45)] == ["seri"]            # kontrol evreni eksik
    y = K.ileri_satir(_ileri_evren(sonra=2), [], en_az=4)
    assert all(x["f5g"] is None for x in y if x["tip"] == "sonuc")
    z = K.ileri_satir(_ileri_evren(sonra=5), y, en_az=4)                                          # 5g sonra dolar, fazlaR aynı kalır
    assert [x["tip"] for x in z] == ["sonuc", "sonuc"] and z[0]["fazlaR"] == 1.0 and z[0]["f5g"] == 50.0


def test_ileri_capadan_onceki_gun_girmez():
    E = _ileri_evren(); E["g1"] = K.ILERI_CAPA
    assert [x["tip"] for x in K.ileri_satir(E, [], en_az=1)] == ["seri"]
