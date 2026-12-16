"""hak_tazele.birlestir: üst küme, 'ilk' damgası, kaybolan satır korunur (sentetik)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import hak_tazele as H  # noqa: E402


def test_ust_kume_ilk_ve_kaybolan():
    eski = {"cekildi": "2026-12-16T04:02:30",
            "satir": [{"k": "AAA", "t": "2026-05-01", "tur": "temettu"},
                      {"k": "BBB", "t": "2026-06-01", "tur": "sermaye", "ilk": "2026-06-01T18:00:00"}]}
    yeni = [{"k": "AAA", "t": "2026-05-01", "tur": "temettu"},
            {"k": "CCC", "t": "2026-12-20", "tur": "temettu"}]
    satir, eklenen, kaybolan = H.birlestir(eski, yeni, "2026-12-16T08:20:00")
    assert [(r["k"], r["ilk"]) for r in satir] == [("AAA", "2026-12-16T04:02:30"), ("BBB", "2026-06-01T18:00:00"),
                                                   ("CCC", "2026-12-16T08:20:00")]
    assert [r["k"] for r in eklenen] == ["CCC"]
    assert [r["k"] for r in kaybolan] == ["BBB"]        # Fintables'tan düştü ama dosyada korundu


def test_ayni_tarih_farkli_tur_ayri_satir():
    satir, eklenen, _ = H.birlestir({"satir": []}, [{"k": "AAA", "t": "2026-05-01", "tur": "temettu"},
                                                     {"k": "AAA", "t": "2026-05-01", "tur": "sermaye"}], "x")
    assert len(satir) == 2 and len(eklenen) == 2


def test_tavanli_sql_ust_sinirsiz():
    s = H._sql("hisse_senedi_temettuler", "temettu", ["AAA"], "2025-01-01", None)
    assert "<" not in s.split("WHERE")[1].split("ORDER")[0] and f"LIMIT {H.TAVAN}" in s
