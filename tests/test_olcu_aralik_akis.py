"""olcu_aralik_akis: geleceği bozma, akış tanımları elle, gömülü etki bulunur, boş veride kazanç yok."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import olcu_aralik_akis as A  # noqa: E402


def sahte(etki=0.0, gun=460, n=30, tohum=5):
    r = np.random.default_rng(tohum); D = pd.bdate_range("2025-01-01", periods=gun); S = [f"H{i:02d}" for i in range(n)]
    F = np.abs(r.normal(.05, .02, (gun, n, 4))); ciro = np.exp(r.normal(20, .3, (gun, n)))
    dun = np.vstack([np.zeros((1, n)), F[:-1, :, 0] - .05]); olc = .012 * np.exp(r.normal(0, .15, (gun, 1)) + etki * dun / .02)
    def ohlc(s):
        o = np.zeros_like(s); y, d = np.abs(r.normal(0, 1, s.shape)) * s + 1e-4, np.abs(r.normal(0, 1, s.shape)) * s + 1e-4; c = o + (y - d) / 2
        return np.stack([o, o + y, o - d, c], 2)   # günler kopuk: önceki kapanış ~ 0 düzeyinde, boşluk küçük
    return D, S, np.concatenate([ohlc(olc * np.ones((1, n))), ohlc(olc.mean(1, keepdims=True))], 1), ciro, F


def test_gelecek_bozulunca_ozellik_ayni():
    D, S, L, c, F = sahte(); g = 300; L2, c2, F2 = L.copy(), c.copy(), F.copy()
    L2[g, :, 1:] += .05; L2[g + 1:] += .02; c2[g:] *= 9; F2[g:] *= -7        # tahmin gününün açılışı dışında her şey bozuk
    a, b = A.ozellikler(L, c, F)[1], A.ozellikler(L2, c2, F2)[1]
    for k in a:
        assert np.array_equal(a[k][:g + 1], b[k][:g + 1], equal_nan=True), k
        assert not np.array_equal(a[k][g + 1], b[k][g + 1], equal_nan=True), k


def test_akis_tanimlari_elle():
    D = pd.DatetimeIndex(["2026-01-05", "2026-11-17"]); sat = [("MLB", 30.), ("AKM", 10.), ("IYM", -25.), ("GRM", -5.), ("ZRY", -10.)]
    akd = pd.DataFrame([{"tarih": t, "hisse": "X", "kurum": k, "net_tl": v, "islem_tl": 80.} for t in D for k, v in sat])
    ciro, F = A.akis_ham(akd, D, ["X"])
    assert ciro[0, 0] == 200 and np.allclose(F[0, 0], [40 / 200, 30 / 200, 30 / 200, 30 / 200])   # karşıt: min(40, 30)
    assert np.isnan(F[1]).all()                                                                  # 17.11 hariç


def test_gomulu_etki_bulunur_ve_bos_veride_yok():
    a = A.kos(sahte(etki=.35), perm=20); b = A.kos(sahte(etki=0.0), perm=20)
    assert a["fark"]["B1-B2"][1] > 2.4 and a["perm"]["p"] < .06 and a["katsayi_x_sd"]["B2"]["devir"] > .1
    assert b["fark"]["B1-B2"][1] < 2.4 and b["hukum"]["B1-B2"] != "ILERI_TEST" and b["perm"]["p"] > .05


def test_hukum():
    r = {"fark": {"B1-B2": [.0004, 2.5, 100]}, "perm": {"p": .02}, "sinama2": {"fark": {"B1-B2": [.0001, .3, 80]}}}
    assert A.hukum(r) == {"B1-B2": "ILERI_TEST"}
    r["perm"]["p"] = .2; assert A.hukum(r) == {"B1-B2": "BELIRSIZ"}
    r["fark"]["B1-B2"][0] = -.0001; assert A.hukum(r) == {"B1-B2": "RED"}


def test_endeks_saatlik_mumdan_kurulmaz(monkeypatch, capsys):
    """Saatlik XU030'un ilk mumu önceki kapanıştan açılıyor: 581 günün 154'ünde yüksek/düşük > 1 puan şişiyordu."""
    import akd30_iliski as I, kurum_ikili as KI
    D = pd.to_datetime(["2026-12-21", "2026-12-22", "2026-12-23"])
    x = pd.DataFrame({"o": [100., 110.], "h": [105., 112.], "l": [99., 108.], "c": [104., 111.]}, index=D[:2])
    saatlik = pd.DataFrame({"g": D.repeat(2), "o": 90., "h": 120., "l": 80., "c": 100.})
    monkeypatch.setattr(I, "xu_gunluk", lambda son: x); monkeypatch.setattr(KI, "bar_yukle", lambda h: {"XU030": saatlik})
    L = A.endeks_ohlc(D)
    assert L.shape == (3, 1, 4) and np.allclose(np.exp(L[:2, 0]), x.values) and np.isnan(L[2]).all()
    assert "1 günün endeks mumu yok" in capsys.readouterr().err                # eksik gün sessizce düşmez
