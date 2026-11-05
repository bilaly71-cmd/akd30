import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import akd30_pano as pano  # noqa: E402

GUN = ["2026-11-02", "2026-11-03", "2026-11-04"]
FIYAT = {"2026-11-02": 100.0, "2026-11-03": 104.0, "2026-11-04": 110.0}


def _s(kurum, net_lot, fiyat, islem_lot=None):
    """ham AKD satırı: işlem fiyatı = islem_tl / islem_lot."""
    il = islem_lot or abs(net_lot) or 1
    return [kurum, net_lot, fiyat, il, il * fiyat]


def test_maliyet_kumulatif_net_tl_bolu_net_lot():
    gunluk = {
        GUN[0]: [_s("MLB", 1000, 100.0), _s("GRM", -500, 100.0)],
        GUN[1]: [_s("MLB", 1000, 104.0), _s("GRM", -500, 104.0)],
        GUN[2]: [_s("MLB", 2000, 110.0)],
    }
    out = pano.maliyet_hesap(gunluk, GUN, FIYAT)
    mlb = next(r for r in out if r["kurum"] == "MLB")
    # (1000*100 + 1000*104 + 2000*110) / 4000 = 106
    assert mlb["taraf"] == "alici" and mlb["sira"] == 1
    assert mlb["net_lot"] == 4000 and mlb["net_tl"] == 424000
    assert mlb["maliyet"] == 106.0
    assert mlb["son_kapanis"] == 110.0
    assert mlb["uzaklik_pct"] == round((110 / 106 - 1) * 100, 2)
    assert mlb["seri"] == [[GUN[0], 100.0], [GUN[1], 102.0], [GUN[2], 106.0]]
    grm = next(r for r in out if r["kurum"] == "GRM")
    # net satıcı: (-50000 - 52000) / -1000 = 102 (ortalama satış)
    assert grm["taraf"] == "satici" and grm["maliyet"] == 102.0 and grm["net_lot"] == -1000
    assert grm["seri"][-1] == [GUN[2], 102.0]   # 3. gün işlem yok, kümülatif aynı kalır
    assert "karisik" not in mlb and "karisik" not in grm


def test_karisik_kapi_alip_satmis_kurum():
    # 1000 al, 900 sat, 100 al: net 200, Σ|lot| 2000 → %10 < %20 → maliyet yok
    gunluk = {GUN[0]: [_s("YKR", 1000, 100.0)], GUN[1]: [_s("YKR", -900, 104.0)], GUN[2]: [_s("YKR", 100, 110.0)]}
    r = pano.maliyet_hesap(gunluk, GUN, FIYAT)[0]
    assert r["kurum"] == "YKR" and r["maliyet"] is None and r["karisik"] is True and r["uzaklik_pct"] is None
    assert "seri" not in r


def test_kapi_bant_disi_maliyet_karisik():
    # 1000 @100 al, 500 @150 sat: net 500 lot, net TL 25000 → "maliyet" 50, kapanış bandı (95..115,5) dışında → karışık
    f = {GUN[0]: 100.0, GUN[1]: 105.0, GUN[2]: 110.0}
    gunluk = {GUN[0]: [_s("ZRY", 1000, 100.0)], GUN[1]: [_s("ZRY", -500, 150.0)]}
    r = pano.maliyet_hesap(gunluk, GUN, f)[0]
    assert r["maliyet"] is None and r["karisik"] is True


def test_ilk_uc_alici_ilk_uc_satici():
    gunluk = {GUN[0]: [_s(f"A{i}", 100 * i, 100.0) for i in range(1, 6)] + [_s(f"S{i}", -100 * i, 100.0) for i in range(1, 6)]}
    out = pano.maliyet_hesap(gunluk, GUN, FIYAT)
    assert [r["kurum"] for r in out if r["taraf"] == "alici"] == ["A5", "A4", "A3"]
    assert [r["kurum"] for r in out if r["taraf"] == "satici"] == ["S5", "S4", "S3"]
    assert sum("seri" in r for r in out) == 2
