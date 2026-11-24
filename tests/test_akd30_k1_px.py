"""K6: k1.json px (hisse x gün [vwap, düşük, yüksek, kapanış]) = dakikalık fiyat + kümülatif hacim adımlarından hacim-ağırlıklı ortalama."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import akd30_k1 as k  # noqa: E402


def _kur(tmp: Path, fiyat: dict, hacim: dict):
    g = tmp / "2026-01-05"
    (g / "seri_hacim").mkdir(parents=True)
    (g / "fiyat_1dk.json").write_text(json.dumps({"kaynak": "t", "f": fiyat, "onceki": {}}))
    for hhmm, d in hacim.items():
        (g / "seri_hacim" / f"{hhmm}.json").write_text(json.dumps(d))
    return g


def test_vwap_hacim_adimlariyla_agirliklanir(tmp_path):
    # 10:00'da 100 TL hacim @10, 10:01'de +300 TL @20 -> vwap = (100*10+300*20)/400 = 17,5
    g = _kur(tmp_path, {"AAA": {"10:00": 10.0, "10:01": 20.0, "18:00": 15.0}}, {"1000": {"AAA": 100}, "1001": {"AAA": 400}, "1800": {"AAA": 400}})
    r = k.fiyat_gun(g, ["AAA"])[0]
    assert r == [17.5, 10.0, 20.0, 15.0]


def test_fiyat_yok_none_hacim_yoksa_kapanis(tmp_path):
    g = _kur(tmp_path, {"AAA": {"10:00": 10.0, "18:00": 12.0}}, {})
    assert k.fiyat_gun(g, ["AAA", "ZZZ"]) == [[12.0, 10.0, 12.0, 12.0], None]
    assert k.fiyat_gun(tmp_path / "yok", ["AAA"]) == [None]
