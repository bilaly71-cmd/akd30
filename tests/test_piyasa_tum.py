"""piyasa_ozet.tum: ilk 5'e girmeyen kurumun da tam toplamı gövdede (23.12.2026)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import akd30_alarm as A  # noqa: E402


def test_ilk_besin_disindaki_kurumun_tam_toplami():
    seri = {"AAA": [[f"K{i}", 1, 1e6 * (i + 2)] for i in range(6)] + [["MLB", 1, 1_400_000.4], ["ZZZ", 1, 100.0]], "BBB": [["MLB", 1, -300_000.0]]}
    d = A.piyasa_ozet([seri], "BIST30", "18:12")
    assert "MLB" not in [r["kurum"] for r in d["alici"]] and d["tum"]["MLB"] == 1_100_000 and "ZZZ" not in d["tum"]
    assert all(d["tum"][r["kurum"]] == r["net_tl"] for r in d["alici"])
