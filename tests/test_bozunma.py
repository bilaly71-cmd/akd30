"""bozunma (D09) testleri: CUSUM mekaniği ve ARL (tek yönlü), tG10, haftalık değerlendirme, bölüm/yanlış alarm,
mühürsüz eşik reddi, öneri metni; otomatik kapatma/Telegram yok. Sentetik veri; gerçek eşik kartı yalnız okunur."""
import datetime as dt
import json
import math
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import bozunma as B  # noqa: E402
import onkayit as O  # noqa: E402

E = {"t_esik": -2.0, "pencere": 10, "asgari": 6, "k": 0.5, "h": 4.0, "faz1": 10}


def _gunler(n, bas="2026-11-02"):
    d, out = dt.date.fromisoformat(bas), []
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d.isoformat())
        d += dt.timedelta(days=1)
    return out


def test_cusum_mekanigi_ve_sifirlama():
    C, al = B.cusum_alt([0.0] * 20, 0.0, 1.0, 0.5, 4.0)
    assert al == [] and max(C) == 0.0
    C, al = B.cusum_alt([-2.0] * 6, 0.0, 1.0, 0.5, 4.0)     # her adım +1,5 → 3. adımda 4,5 > 4
    assert al == [2, 5] and C[0] == pytest.approx(1.5)


def _arl(kayma, n=1500, seed=7):
    rng = np.random.default_rng(seed)
    uz = []
    for _ in range(n):
        c, t = 0.0, 0
        while True:
            t += 1
            c = max(0.0, c - (rng.standard_normal() + kayma) - 0.5)
            if c > 4.0:
                uz.append(t)
                break
    return float(np.mean(uz))


def test_arl_tek_yonlu_siegmund_ile_uyumlu():
    # Siegmund: tek yönlü k=0,5 h=4 → ARL0 ≈ 336 (Montgomery'nin 168'i İKİ yönlü şema); 1σ aşağı kaymada ≈ 8,4
    a0 = _arl(0.0, n=800)
    assert 290 < a0 < 390
    assert 7.5 < _arl(-1.0) < 9.5


def test_tg10_asgari_ve_nw():
    assert B.tg10([1, 2, 3, 4, 5]) is None
    x = [5, -3, 8, 1, -2, 7, 4, 0, 6, -1]
    assert B.tg10(x) == pytest.approx(np.mean(x) / (np.std(x, ddof=1) / math.sqrt(10)))
    assert B.tg10(x, nw=4) == pytest.approx(B.K.nw_t(x, 4))


def test_degerlendir_bozulan_kural_bayrak_ve_dogru_alarm():
    g = _gunler(30)
    x = [10.0, 30.0] * 5 + [-40.0, -20.0] * 10                 # Faz I ort +20, sonra −30
    D = B.degerlendir(dict(zip(g, x)), E)
    assert D["mu0"] == pytest.approx(20.0)
    assert D["bolum"] and D["bolum"][0]["hukum"] == "DOĞRU"
    assert D["hafta"][-1]["bayrak"]


def test_degerlendir_saglam_kural_bayraksiz():
    g = _gunler(30)
    D = B.degerlendir(dict(zip(g, [10.0, 30.0] * 15)), E)
    assert D["bolum"] == [] and not any(s["bayrak"] for s in D["hafta"])


def test_degerlendir_yanlis_alarm_sayimi():
    g = _gunler(40)
    x = [10.0, 30.0] * 5 + [-40.0, -40.0, -40.0, -30.0, -40.0] + [60.0, 40.0] * 12 + [50.0]
    D = B.degerlendir(dict(zip(g, x)), E)
    assert D["yanlis"] == 1 and D["bolum"][0]["ileri_ort"] > 0


def test_haftalik_tek_satir_her_hafta():
    g = _gunler(15)
    D = B.degerlendir(dict(zip(g, [1.0, -1.0] * 7 + [1.0])), E)
    assert len(D["hafta"]) == 3 and len({s["hafta"] for s in D["hafta"]}) == 3


def test_oneri_metni_ve_bos():
    assert B.oneri("G1", True) == "Bilal'e öneri: G1 izlemeye alınsın mı?"
    assert B.oneri("G1", False) == ""


def test_esik_muhursuz_ve_degismis_reddedilir(tmp_path):
    p = tmp_path / "e.json"
    p.write_text(B.ESIK_KART.read_text(encoding="utf-8"), encoding="utf-8")
    m = tmp_path / "M.txt"
    with pytest.raises(ValueError):
        B.esik_yukle(p, m)
    O.muhurle(p, m, simdi="2026-12-16 03:00:00 +0300")
    assert B.esik_yukle(p, m)["h"] == 4.0
    p.write_text(p.read_text(encoding="utf-8").replace('"h": 4.0', '"h": 6.0'), encoding="utf-8")
    with pytest.raises(ValueError):
        B.esik_yukle(p, m)


@pytest.mark.skipif(not B.ESIK_KART.exists(), reason="eşik kartı yok")
def test_gercek_esik_muhurlu():
    e = B.esik_yukle()
    assert (e["t_esik"], e["k"], e["h"], e["asgari"]) == (-2.0, 0.5, 4.0, 6)


def test_otomatik_kapatma_ve_telegram_yok():
    src = Path(B.__file__).read_text(encoding="utf-8").lower()
    assert "telegram" not in src.replace("telegram yok", "")
    assert "import akd30_" not in src and "from akd30_" not in src
