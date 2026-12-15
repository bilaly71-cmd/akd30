"""karne_olcu (W5: D03/D04/D06/D10) birim testleri: sentetik veride bilinen tG/tN, NW, tavan, maliyet stresi
monotonluğu, başabaş kayma, şişirme bayrağı, ±%0,6 dokunuş, sözleşme ve kitap sabitleri. Canlı veri okumaz."""
import math
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import karne_olcu as K  # noqa: E402

S = {"komisyon_bp": 0.0, "eski_net_bp": 10.0, "stres_bp": [0, 5, 10, 15, 20], "bilal_esik_bp": 60.0,
     "kayma": {"model": "fiyat_adimi", "gidis_donus_adim": 1.0},
     "fiyat_adim_tablosu": [[0.0, 0.01], [20.0, 0.02], [50.0, 0.05], [100.0, 0.10], [250.0, 0.25], [500.0, 0.50],
                            [1000.0, 1.00], [2500.0, 2.50]]}


def _olay(gun, fz, sira=0, fiyat=40.0, ham=None, h06=None, r06=None):
    o = {"gun": gun, "fz": float(fz), "sira": sira, "fiyat": fiyat, "ham": ham, "h06": h06, "r06": r06}
    o["kayma"], o["adim_bp"] = K.kayma_bp(fiyat, S), K.adim_bp(fiyat, S)
    return o


def _sentetik():
    # gün ortalamaları 20, 10, 40 → tG 2,6458 ; olaylar [10,30,0,20,30,50] → tN 3,2638
    return [_olay("2026-12-01", 10, 1), _olay("2026-12-01", 30, 2), _olay("2026-12-02", 0, 1), _olay("2026-12-02", 20, 2),
            _olay("2026-12-03", 30, 1), _olay("2026-12-03", 50, 2)]


def test_tG_tN_bilinen_deger():
    d = K.olcu(_sentetik(), S)
    assert d["gun"] == 3 and d["n"] == 6
    assert d["brut"] == pytest.approx(23.3333, abs=1e-3)
    assert d["tG"] == pytest.approx(2.6458, abs=1e-3)
    assert d["tN"] == pytest.approx(3.2638, abs=1e-3)
    # tasarım etkisi = (sdG / (sd_olay/√m))²
    assert d["deff"] == pytest.approx((15.2753 / (17.5119 / math.sqrt(2))) ** 2, rel=1e-3)


def test_tN_gun_kumesinde_sisiyor():
    # aynı gün içinde birbirine benzeyen 10 olay × 4 gün: tN ≫ tG
    r = [_olay(f"2026-12-0{g}", v + 0.1 * i, i) for g, v in zip(range(1, 5), (30, -10, 25, 5)) for i in range(10)]
    d = K.olcu(r, S)
    assert d["tN"] > 2.5 * d["tG"]


def test_gun_tavani_ilk_k_olay():
    r = [_olay("2026-12-01", v, i) for i, v in enumerate([10, 20, 90, 90, 90])] + [_olay("2026-12-02", 0, 0)]
    gp = K.gun_portfoyu(r, "fz", tavan=2)
    assert gp["2026-12-01"] == pytest.approx(15.0)
    assert K.olcu(r, S, tavan=2)["n"] == 3


def test_newey_west_bilinen():
    assert K.nw_t([1, 2, 3, 4], 1) == pytest.approx(4.0)
    x = np.repeat([1.0, 5.0, 2.0, 8.0, 3.0, 6.0], 5)   # 5'li bloklar: güçlü pozitif özilinti → NW t < naif (1/T) t
    naif = x.mean() / math.sqrt(x.var() / len(x))
    assert K.nw_t(x, 4) < naif


def test_stres_monoton():
    d = K.olcu(_sentetik(), S)
    nets = [x["net"] for x in d["stres"]]
    ts = [x["tG"] for x in d["stres"]]
    assert [x["bp"] for x in d["stres"]] == [0, 5, 10, 15, 20]
    assert all(a > b for a, b in zip(nets, nets[1:]))
    assert all(a > b for a, b in zip(ts, ts[1:]))
    assert nets[0] == pytest.approx(d["brut"]) and nets[2] == pytest.approx(d["eski_net"])


def test_basabas_kayma():
    # 40 TL → adım 0,02 → 1 adım = 5 bp gidiş-dönüş; fz hep 15 → kayma-net 10, başabaş 15 bp = 3 adım
    r = [_olay(f"2026-12-0{g}", 15, 0) for g in (1, 2, 3)]
    d = K.olcu(r, S)
    assert d["kayma_net"] == pytest.approx(10.0)
    assert d["basabas_bp"] == pytest.approx(15.0) and d["basabas_adim"] == pytest.approx(3.0)
    S2 = dict(S, kayma={"model": "fiyat_adimi", "gidis_donus_adim": d["basabas_adim"]})
    r2 = [_olay(f"2026-12-0{g}", 15, 0) for g in (1, 2, 3)]
    for o in r2:
        o["kayma"] = K.kayma_bp(40.0, S2)
    assert K.olcu(r2, S2)["kayma_net"] == pytest.approx(0.0, abs=1e-9)


def test_adim_tablosu():
    t = S["fiyat_adim_tablosu"]
    assert K.adim(19.99, t) == 0.01 and K.adim(20.0, t) == 0.02 and K.adim(99.95, t) == 0.05
    assert K.adim(100.0, t) == 0.10 and K.adim(334.75, t) == 0.25 and K.adim(2600, t) == 2.5
    assert K.adim_bp(100.0, S) == pytest.approx(10.0)


def test_sisirme_bayragi():
    assert K.sisirme(0.29, -9.1, 0.42, -20.2) is True       # K2 F1T: stop 40 → 1σ (4_basari.md:34-35)
    assert K.sisirme(0.29, -9.1, 0.42, -5.0) is False       # isabet ↑, EV ↑: meşru iyileşme
    assert K.sisirme(0.29, -9.1, 0.25, -20.0) is False      # isabet ↓
    assert K.sisirme(None, -9.1, 0.42, -20.2) is False


def test_sisirme_olcu_icinde():
    # ham çıkış: 3 gün +30 (isabet %50 değil: 2 kazanç 1 kayıp) ; ±0,6 çerçevesi hep +60/-60 ama EV düşük
    r = [_olay("2026-12-01", 10, 0, ham=80, h06=1, r06=60), _olay("2026-12-02", 10, 0, ham=-20, h06=1, r06=60),
         _olay("2026-12-03", 10, 0, ham=50, h06=0, r06=-60), _olay("2026-12-04", 10, 0, ham=-30, h06=1, r06=60),
         _olay("2026-12-05", 10, 0, ham=200, h06=0, r06=-60)]
    d = K.olcu(r, S)
    assert d["isabet06"] == pytest.approx(0.6) and d["isabet_ham"] == pytest.approx(0.6)
    assert d["sisirme"] is False                              # isabet eşit → bayrak yok
    r[4]["h06"], r[4]["r06"] = 1, 60
    d = K.olcu(r, S)
    assert d["isabet06"] > d["isabet_ham"] and d["ev06"] < d["ev_ham"] and d["sisirme"] is True


def test_dokunus():
    P = np.array([100.0, 100.3, 100.7, 99.0])
    assert K.dokunus(P, 0, 3, 1) == (1, 60.0)                # önce +%0,6
    assert K.dokunus(P[[0, 3, 2]], 0, 2, 1) == (0, -60.0)     # önce −%0,6
    h, r = K.dokunus(np.array([100.0, 100.2, 99.8]), 0, 2, 1)
    assert h is None and r == pytest.approx(-20.0)
    assert K.dokunus(P, 0, 3, -1) == (0, -60.0)               # kısa yönde yükseliş stop
    assert K.dokunus(np.array([np.nan, 1.0]), 0, 1, 1) == (None, None)


def test_d03_manset_fazla_ham_ikinci():
    r = [_olay(f"2026-12-0{g}", -8, 0, ham=13) for g in (1, 2, 3)]
    d = K.olcu(r, S)
    assert d["brut"] == pytest.approx(-8) and d["ham_kayma_net"] == pytest.approx(13 - 5)


def test_sozlesme_dosyasi():
    s = K.sozlesme()
    assert s["komisyon_bp"] == 0 and s["eski_net_bp"] == 10 and s["stres_bp"] == [0, 5, 10, 15, 20]
    assert s["bilal_esik_bp"] == 60 and s["kayma"]["gidis_donus_adim"] == 1.0


def test_kitap_sabitleri_importsuz(monkeypatch):
    monkeypatch.delitem(sys.modules, "akd30_kitap", raising=False)   # başka test dosyası yüklemiş olabilir (sıra bağımsız)
    sab = K.kitap_sabitleri()
    assert "2026-11-17" in sab["HARIC_GUN"] and sab["HARIC_ARALIK"]["2026-11-16"] == (760, 883)
    assert sab["UFUK"]["G1"] == 60 and sab["YON"]["G1"] == -1 and sab["KESIF_BITIS"]["G1"] == "2026-11-13"
    assert "akd30_kitap" not in sys.modules
    assert K.haric_mi("2026-11-16", 700, 60, sab) and not K.haric_mi("2026-11-16", 600, 60, sab)
