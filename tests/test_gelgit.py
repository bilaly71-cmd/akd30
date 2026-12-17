"""gelgit.py saf fonksiyon testleri (17.12.2026). Gerçek veri testi dosya yoksa atlanır."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import gelgit as G  # noqa: E402


def _h(kod, al, sat, hacim):
    return {"kod": kod, "hacim": hacim, "alicilar": [{"tl": v} for v in al], "saticilar": [{"tl": v} for v in sat]}


def test_ilk5_net_yalniz_ilk_bes_ve_isaretten_bagimsiz():
    assert G.ilk5_net([{"tl": 100}] * 6, [{"tl": -60}] * 6) == 500 - 300
    assert G.ilk5_net([{"tl": 100}] * 5, [{"tl": 60}] * 5) == 200
    assert G.ilk5_net([], []) is None


def test_gun_gelgit_formul_banka_ve_az_veri():
    hs = [_h(f"H{i}", [100] * 5, [-60] * 5, 10000) for i in range(25)] + [_h(b, [0], [-500], 10000) for b in G.BANKA]
    g = G.gun_gelgit({"hisseler": hs, "piyasa": {"xu030": {"deg": -1.0}}})
    assert g["n"] == 30 and g["banka_n"] == 5 and g["xu"] == -1.0
    assert g["pct"] == pytest.approx((25 * 200 - 5 * 500) / 300000 * 100)
    assert g["banka"] == pytest.approx(-5.0)
    az = G.gun_gelgit({"hisseler": hs[:19]})
    assert az["pct"] is None and az["banka"] is None
    sifir = G.gun_gelgit({"hisseler": [_h("H", [1], [1], 0)] * 30})
    assert sifir["n"] == 0


def test_durum_ve_esik():
    assert G.durum(0.3, 1.0, 0.44) == "zayif"
    assert G.durum(0.5, 1.0, 0.44) == "uyum"
    assert G.durum(-0.5, 1.0, 0.44) == "ayrisma"
    assert G.durum(0.5, None, 0.44) == "xu-yok"
    assert G.durum(None, 1.0) is None
    assert G.esik(list(range(9))) is None
    assert G.esik([-3, 1, 2, -0.5, 4, 5, 6, 7, 8, 9]) == 3   # |x| sıralı .5 1 2 3 …; int(10/3) = 3 → 0 tabanlı 3. eleman


def test_esik_sirasi_acik():
    a = [0.5, 1, 2, 3, 4, 5, 6, 7, 8, 9]
    assert G.esik(a) == sorted(abs(x) for x in a)[int(len(a) / 3)]


def test_seri_haric_gun_ve_dosya_adi(tmp_path):
    hs = [_h(f"H{i}", [100], [-50], 1000) for i in range(30)]
    for d in ("2026-11-16", "2026-11-17", "2026-11-18"):
        (tmp_path / f"{d}.json").write_text(json.dumps({"hisseler": hs}), encoding="utf-8")
    (tmp_path / "liste.json").write_text("{}", encoding="utf-8")
    s = G.seri(tmp_path)
    assert [x["gun"] for x in s] == ["2026-11-16", "2026-11-18"]
    assert s[0]["pct"] == pytest.approx(5.0)


def test_gercek_veri_ozet():
    if not G.KOK.exists():
        pytest.skip("gunluk dizini yok")
    o = G.ozet()
    assert o["n_gun"] >= 20 and 0 < o["esik"] < 5
    assert o["son"] and abs(o["son"]["pct"]) < 10
