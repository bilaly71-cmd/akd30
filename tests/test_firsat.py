"""firsat_gunluk / firsat_dakika / firsat_canli: ölçüm sağlamlığı (sentetik veri; ağ yok)."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import firsat_dakika as fd  # noqa: E402
import firsat_gunluk as fg  # noqa: E402


def test_bh_monoton_ve_sinirli():
    q = fg.bh(np.array([0.001, 0.01, 0.2, 0.9]))
    assert np.all(q <= 1) and np.all(q >= 0) and q[0] <= q[1] <= q[2] <= q[3]


def test_t_stat_sabit_seri_nan():
    assert np.isnan(fg.t_stat(np.array([1.0, 1.0, 1.0, 1.0])))


def test_tepki_gunu_seans_sonrasi_ertesi_gun():
    tak = pd.DatetimeIndex(pd.to_datetime(["2026-11-05", "2026-11-06", "2026-11-09"]))
    assert fg.tepki_gunu(pd.Timestamp("2026-11-05 18:30"), tak) == pd.Timestamp("2026-11-06")   # kapanış sonrası -> ertesi gün
    assert fg.tepki_gunu(pd.Timestamp("2026-11-06 07:30"), tak) == pd.Timestamp("2026-11-06")   # seans öncesi -> aynı gün
    assert fg.tepki_gunu(pd.Timestamp("2026-11-07 10:00"), tak) == pd.Timestamp("2026-11-09")   # hafta sonu -> pazartesi


def test_bilanco_tarih_dosyasi_tam():
    import bilanco_takvim as bt
    import evren
    c, t = bt.oku()
    assert {k for d in evren.DONEMLER for k in d[3]} <= set(t)          # her dönemin her üyesi (HALKB dahil) takvimde
    assert all(len(x) == len(c) for x in t.values()) and c == sorted(c)
    ol = fg.bilanco_olaylar()
    assert len(ol) >= 31 * 9 and all(isinstance(z, pd.Timestamp) for _, _, z in ol)


def test_ozellik_alicilar_baskin_pozitif_kons():
    n = 40
    hv = np.linspace(0, 4e7, n)
    net = {"A": np.linspace(0, 2e7, n), "B": np.linspace(0, 1e7, n), "S": np.linspace(0, -1e7, n)}
    kons, algo = fd.ozellik(net, hv, 30, 15)
    assert kons > 0.1                      # güçlü alıcılar - satıcı
    assert algo is not None and algo[0] == "A" and algo[3] == 1   # düzenli biriktiren en büyük kurum algo olarak yakalanır


def test_ozellik_hacim_yoksa_none():
    hv = np.zeros(40)
    assert fd.ozellik({"A": np.zeros(40)}, hv, 30, 15) is None


def test_kons_sifir_toplam_net_ile_sinirli():
    n = 40
    hv = np.linspace(0, 1e7, n)
    net = {"A": np.linspace(0, 5e6, n), "B": np.linspace(0, -5e6, n)}
    kons, _ = fd.ozellik(net, hv, 30, 15)
    assert abs(kons) <= 2.0   # pay hacimden büyük olamaz (alıcı + satıcı farkı ≤ 2× hacim)


def test_firsat_canli_kanit_ozeti_yoksa_cokmez(monkeypatch, tmp_path):
    import firsat_canli as fc
    monkeypatch.setattr(fc, "AKD", tmp_path)
    k = fc.kanit_ozet()
    assert k["hukum"] == "ipucu" and k["maliyet_bp"] == 20


def test_tepki_gunu_yarim_gun_12_30da_kapanir():
    tak = pd.DatetimeIndex(["2026-10-27", "2026-10-28", "2026-10-30"])                              # 28.10 yarım gün, 29.10 tatil
    t = lambda s: fg.tepki_gunu(pd.Timestamp(s), tak)                                               # noqa: E731
    assert t("2026-10-28 07:30") == t("2026-10-28 12:29") == tak[1]                                 # seans öncesi / içi -> aynı gün
    assert t("2026-10-28 12:30") == t("2026-10-28 14:00") == t("2026-10-28 20:02") == tak[2]        # kapanıştan sonra -> bayram sonrası ilk seans
    assert t("2026-10-27 14:00") == t("2026-10-27 17:59") == tak[0] and t("2026-10-27 18:00") == tak[1]   # tam gün eskisi gibi
