"""D14 boy karnesi (araclar/olcu_d14_boy.py): ağırlık şemaları ileriye bakmaz, istatistikler tanıma uyar; YALNIZ sentetik veri."""
import sys
from pathlib import Path

import numpy as np

ARACLAR = Path(__file__).resolve().parents[1] / "araclar"
sys.path.insert(0, str(ARACLAR))

import olcu_d14_boy as D  # noqa: E402

GUN = [f"2026-11-{i:02d}" for i in range(2, 30)]          # sentetik sıralı günler (takvim önemsiz)


def _sonuc(gunler):
    """Liste günü D'nin sonucu ertesi listede (D+1) belli olur."""
    return {g: gunler[i + 1] if i + 1 < len(gunler) else "9999-12-31" for i, g in enumerate(gunler)}


def test_kural_K_eksi_tam_arti_yarim():
    xu = {"a": -1.0, "b": 0.0, "c": 5.0, "d": -300.0}
    assert D.agirlik_K(["a", "b", "c", "d"], xu).tolist() == [1.0, 0.5, 0.5, 1.0]   # 0 = eksi değil → yarım (kitap: xu < 0)


def test_O_ileriye_bakmaz():
    """D gününden SONRA gelen getiriyi değiştirmek D'nin ve öncesinin ağırlığını değiştirmemeli (normalize öncesi oran)."""
    rng = np.random.default_rng(1)
    gp = {g: float(rng.normal(0, 50)) for g in GUN}
    son = _sonuc(GUN)
    w1 = D.agirlik_O(GUN, gp, son)
    assert np.all(np.isnan(w1[:10])) and np.all(np.isfinite(w1[10:]))   # 10 bilinen gün (sonucu belli) yoksa σ̂ yok
    gp2 = dict(gp)
    for g in GUN[20:]:
        gp2[g] = gp2[g] * 7 + 300
    w2 = D.agirlik_O(GUN, gp2, son)
    # ölçek (ort=1 normalizasyonu) değişebilir; D=20'ye dek ağırlıkların birbirine oranı aynı kalmalı
    oran1, oran2 = w1[10:21] / w1[10], w2[10:21] / w2[10]
    assert np.allclose(oran1, oran2)


def test_O_taban_ve_tavan():
    gp = {g: (0.001 if i < 12 else 200.0 * (-1) ** i) for i, g in enumerate(GUN)}   # neredeyse sıfır oynaklıkla başla
    w = D.agirlik_O(GUN, gp, _sonuc(GUN))
    m = np.isfinite(w)
    assert m.sum() == len(GUN) - 10 and abs(w[m].mean() - 1.0) < 1e-12
    # tavan genişleyen ortalamanın 2 katı: normalize sonrası tek gün ağırlığı, bilinen gün sayısı kadarını aşamaz
    assert w[m].max() <= 2.0 * m.sum()


def test_ozet_ve_welch():
    o = D.ozet(np.array([10.0, -10.0, 20.0, 0.0]))
    assert o["n"] == 4 and abs(o["ort"] - 5.0) < 1e-12 and abs(o["isabet"] - 0.5) < 1e-12
    assert abs(o["t"] - 5.0 / (o["sd"] / 2)) < 1e-12
    w = D.welch([1.0, 2.0, 3.0], [1.0, 2.0, 3.0])
    assert w["fark"] == 0.0 and w["t"] == 0.0
    assert D.welch([1.0], [2.0, 3.0]) == {"n_eksi": 1, "n_arti": 2}


def test_bootstrap_belirlenimci_ve_ozdes_sifir():
    rng = np.random.default_rng(3)
    a = rng.normal(0, 50, 30)
    f1, f2 = D.bootstrap_fark(a * 1.5, a), D.bootstrap_fark(a * 1.5, a)
    assert f1 == f2                                   # sabit tohum
    assert abs(f1["nokta"]) < 1e-12 and abs(f1["alt"]) < 1e-9 and abs(f1["ust"]) < 1e-9   # ölçek Sharpe'ı değiştirmez
