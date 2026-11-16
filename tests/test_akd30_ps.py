"""S5 PS golge: patlama sonumu sinyali (karar yalniz t anina kadarki veriyle, giris t+1), karne ve sizinti testleri."""
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import akd30_ps as PS  # noqa: E402

N = 1100
M = 700          # 11:40, karar ani (T0 + W'den buyuk)


def _seri(p15=0.006, hiz=6.0, x15=0.0, sonra=-0.01):
    """Sentetik hisse-gun: m aninda 15 dk fazla getiri p15, hacim hizi ~hiz, m+1 sonrasi 60 dk 'sonra' kadar hareket.
    X (XU030) m-15..m arasinda x15 kadar yukselir; boylece fazla getiri = p15 - x15 olur."""
    P = np.full(N, np.nan); X = np.full(N, np.nan); Hh = np.full(N, np.nan)
    ort = 1_000_000.0                              # TL/dk taban hiz
    for m in range(PS.T0, N):
        X[m] = 100.0
        Hh[m] = ort * (m - PS.T0 + 1)
    # m-15..m: hacim hizlanmasi
    for i, m in enumerate(range(M - PS.W + 1, M + 1)):
        Hh[m] = Hh[M - PS.W] + ort * hiz * (i + 1)
    for m in range(M + 1, N):
        Hh[m] = Hh[M] + ort * (m - M)
    P[PS.T0:M - PS.W + 1] = 10.0
    for i, m in enumerate(range(M - PS.W + 1, M + 1)):
        P[m] = 10.0 * np.exp(p15 * (i + 1) / PS.W)
    for i, m in enumerate(range(M - PS.W + 1, M + 1)):
        X[m] = 100.0 * np.exp(x15 * (i + 1) / PS.W)
    X[M + 1:] = X[M]
    P[M + 1:] = P[M]
    for m in range(M + 1, min(M + 1 + PS.UFUK, N)):
        P[m] = P[M] * np.exp(sonra * (m - M) / PS.UFUK)
    P[M + 1 + PS.UFUK:] = P[min(M + PS.UFUK, N - 1)]
    return P, X, Hh


# ---------------------------------------------------------------- karar kosulu
def test_ps_tetiklenir():
    r = PS.karar(*_seri(), M)
    assert r and r["kural"] == "PS" and r["yon"] == -1 and r["an"] == M and r["saat"] == "11:40"
    assert r["hacim_hizi"] >= PS.HIZ and r["son15_bp"] >= 50


@pytest.mark.parametrize("kw", [{"hiz": 1.5}, {"p15": 0.002}, {"p15": -0.01}])
def test_ps_kosul_saglanmazsa_yok(kw):
    assert PS.karar(*_seri(**kw), M) is None


def test_getiri_xu030a_gore_fazla():
    """Endeks de ayni kadar kostuysa fazla getiri esigin altinda -> sinyal yok (ham getiri degil, fazla getiri)."""
    assert PS.karar(*_seri(p15=0.006, x15=0.006), M) is None


def test_erken_ve_gec_anlarda_karar_yok():
    P, X, Hh = _seri()
    assert PS.karar(P, X, Hh, PS.T0 + PS.W - 1) is None
    assert PS.karar(P, X, Hh, PS.SON_M + 5) is None


# ---------------------------------------------------------------- SIZINTI (look-ahead)
def test_sizinti_karar_t_sonrasi_veriden_etkilenmez():
    """m sonrasi butun veri bozulsa (NaN / absurt deger) karar birebir ayni kalmali."""
    P, X, Hh = _seri()
    once = PS.karar(P, X, Hh, M)
    P2, X2, H2 = P.copy(), X.copy(), Hh.copy()
    P2[M + 1:] = 1e6; X2[M + 1:] = np.nan; H2[M + 1:] = -1e12
    assert PS.karar(P2, X2, H2, M) == once
    P3, X3, H3 = P.copy(), X.copy(), Hh.copy()
    P3[M + 1:] = np.nan; X3[M + 1:] = 1e-6; H3[M + 1:] = np.nan
    assert PS.karar(P3, X3, H3, M) == once


def test_sizinti_getiri_t_arti_1_girisle_olculur():
    """Karar anindaki (m) fiyat sonucu DEGISTIRMEZ; m+1 ve m+1+60 fiyatlari degistirir."""
    P, X, Hh = _seri(sonra=-0.01)
    temel = PS.sonuc(P, X, M, -1)
    assert temel is not None and temel > 0            # kisa yon, fiyat dustu -> arti fazla getiri
    Pm = P.copy(); Pm[M] *= 1.5                        # yalniz karar ani
    assert PS.sonuc(Pm, X, M, -1) == temel
    Pg = P.copy(); Pg[M + 1] *= 1.02                   # giris fiyati
    assert PS.sonuc(Pg, X, M, -1) != temel
    Pc = P.copy(); Pc[M + 1 + PS.UFUK] *= 0.98         # cikis fiyati
    assert PS.sonuc(Pc, X, M, -1) != temel


def test_ufuk_tasarsa_sonuc_yok():
    P, X, Hh = _seri()
    assert PS.sonuc(P, X, PS.SON_M - PS.UFUK, -1) is None


# ---------------------------------------------------------------- gun sinyali
def test_ayni_hissede_60_dk_icinde_tekrar_yok():
    P, X, Hh = _seri()
    # m ve m+5'te kosul saglanacak sekilde: hacim hizi m+5'te de yuksek, fiyat yukari
    Hh2 = Hh.copy()
    for m in range(M + 1, M + 6):
        Hh2[m] = Hh2[M] + 6e6 * (m - M)
    P2 = P.copy()
    P2[M + 1:M + 6] = P[M] * 1.004
    P2[M + 6:] = P2[M + 5]
    s = [{"hs": "TEST", "gun": "2026-11-16", "step": 1, "P": P2, "X": X, "H": Hh2}]
    S = PS.gun_sinyal(s)
    anlar = [r["an"] for r in S]
    assert anlar and all(b - a >= PS.TEKRAR for a, b in zip(anlar, anlar[1:]))


# ---------------------------------------------------------------- karne
def _sg(gun, bp):
    return {"gun": gun, "hs": "X", "evren": "BIST30", "fazla_bp": bp, "an": M, "saat": "11:40", "yon": -1, "kural": "PS"}


def test_karne_gun_kumeli_t_ve_maliyet_ayri():
    S = [_sg("2026-11-02", 40), _sg("2026-11-02", 20), _sg("2026-11-03", 30), _sg("2026-11-04", -10),
         _sg("2026-11-05", 50)]
    k = PS.karne(S, maliyet_bp=20.0)
    gm = np.array([30.0, 30.0, -10.0, 50.0])
    t = gm.mean() / (gm.std(ddof=1) / np.sqrt(len(gm)))
    assert k["n"] == 5 and k["n_gun"] == 4 and k["gun_arti"] == "3/4"
    assert k["ort_bp"] == 26.0 and k["net_bp"] == 6.0 and k["maliyet_bp"] == 20.0
    assert k["t_gun"] == round(float(t), 2)
    assert k["sinyal_gun_basina"] == round(5 / 4, 1)


def test_karne_hukum_ipucu_ve_bagirmaz():
    S = [_sg(f"2026-11-{d:02d}", 30) for d in range(2, 12)]        # 10 gun < 20
    k = PS.karne(S)
    assert k["hukum"] == "ipucu" and k["bagirir"] is False
    S2 = [_sg(f"2026-%02d-01" % mo, 30 if i % 3 else -10) for mo, i in zip(range(1, 25), range(24))]
    k2 = PS.karne(S2)
    assert k2["n_gun"] >= PS.HUKUM_GUN and k2["bagirir"] == (k2["isabet"] >= PS.BAGIR_ISABET)


def test_karne_bos():
    assert PS.karne([])["hukum"] == "veri yok"
