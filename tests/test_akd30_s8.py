"""S8 = BIL-M1 (04.11.2026): MLB net alımı kendi geçmişinde üst %10 + gün ≥ +%1; 3 iş günü, iki yönlü; kâğıt defter."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import akd30_strateji as S  # noqa: E402


def _yaz(yol: Path, d) -> None:
    yol.parent.mkdir(parents=True, exist_ok=True)
    yol.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")


def _oz(h, dg, mlb, fy=10.0):
    return {"hisse": h, "gun": "2026-11-02", "son_fiyat": fy, "degisim": dg, "hacim_tl": 1000, "mlb_net_tl": mlb}


YUZ = {"AAA": 95.0, "BBB": 85.0, "CCC": 92.0, "DDD": 99.0, "EEE": None, "FFF": 52.9}   # tur6: gerçek ölçek 0-100 (akd30_kurum.yuzdelik_hesap)


def yuz_fn(h, k, net):
    assert k == "MLB"
    return YUZ.get(h)


class S8(unittest.TestCase):
    def setUp(self):
        self.oz = [_oz("AAA", 2.0, 500),      # tetik
                   _oz("BBB", 3.0, 500),      # yüzdelik 85 < 90
                   _oz("CCC", 0.5, 500),      # gün < +%1
                   _oz("DDD", 9.8, 500),      # tavan yakını → elenir
                   _oz("EEE", 2.0, 500),      # yüzdelik yok
                   _oz("FFF", 2.0, -300)]     # MLB net satıcı

    def test_tetik_ve_tavan_elemesi(self):
        t, el, d = S.kontra_tetik([], self.oz, vurg=None, yuz=yuz_fn)
        self.assertEqual([x["h"] for x in t["S8"]], ["AAA"])
        self.assertEqual(t["S8"][0]["p"], 95.0)
        self.assertEqual([(x["h"], x["k"]) for x in el if x["k"] == "S8"], [("DDD", "S8")])
        self.assertNotIn("S8", d)
        self.assertEqual(S.liste_k(t)["S8"], [{"h": "AAA", "p": 95.0}])

    def test_veri_yok(self):
        t, el, d = S.kontra_tetik([], self.oz, vurg=None, yuz=None)
        self.assertEqual(t["S8"], [])
        self.assertEqual(d["S8"], "veri yok")
        # her hissede yüzdelik None → yine veri yok
        t2, _, d2 = S.kontra_tetik([], self.oz, vurg=None, yuz=lambda h, k, n: None)
        self.assertEqual((t2["S8"], d2["S8"]), ([], "veri yok"))
        k = {"tetik": {"S1": [], "S2": [], "S3": [], **t}, "liste": [], "elenen": el, "liste_k": S.liste_k(t),
             "kontra_durum": d}
        self.assertIn("S8 BIL-M1 MLB alıp yükseltiyor (kısa tutuş) veri yok", S.tg_metin(k))
        self.assertNotIn("vurguncu", S.tg_metin(k).split("S8")[-1])

    def test_eski_cagri_degismez(self):
        t, _, d = S.kontra_tetik([], self.oz, vurg=None)
        self.assertNotIn("S8", t)
        self.assertNotIn("S8", d)
        self.assertNotIn("S8", S.liste_k(t))

    def test_en_cok_3_ve_kural(self):
        oz = [_oz(h, 2.0, 100) for h in "ABCDE"]
        t, _, _ = S.kontra_tetik([], oz, vurg=None, yuz=lambda h, k, n: 90.0 + "ABCDE".index(h))
        self.assertEqual(len(t["S8"]), 5)
        self.assertEqual([x["h"] for x in S.liste_k(t)["S8"]], ["E", "D", "C"])
        self.assertEqual(S.KURAL["S8"], ("BIL-M1 MLB alıp yükseltiyor", "hipotez"))
        self.assertIn("S8", S.SONUC_KURAL)

    def test_sonuc_3gun(self):
        with tempfile.TemporaryDirectory() as td:
            t = Path(td)
            eski = S.ARSIV, S.ANLIK, S.PANO, S.KARNE_ARSIV
            S.ARSIV, S.ANLIK, S.PANO, S.KARNE_ARSIV = t / "ars", t / "anlik", t / "pano", t / "karne"
            S._FC.clear()
            try:
                _yaz(S.ANLIK / "2026-11-02/fiyat_1dk.json", {"f": {"AAA": {"18:00": 10.0}}})
                _yaz(S.ANLIK / "2026-11-03/fiyat_1dk.json", {"f": {"AAA": {"10:00": 10.05, "18:00": 10.1}}})
                _yaz(S.ANLIK / "2026-11-04/fiyat_1dk.json", {"f": {"AAA": {"10:00": 10.2, "18:00": 10.3}}})
                _yaz(S.ANLIK / "2026-11-05/fiyat_1dk.json", {"f": {"AAA": {"10:00": 10.4, "18:00": 10.6}}})
                tet, _, _ = S.kontra_tetik([], self.oz, vurg=None, yuz=yuz_fn)
                _yaz(S.ARSIV / "2026-11-02.json", {"gun": "2026-11-02", "kapanis": True,
                                                    "tetik": {"S1": [], "S2": [], "S3": [], **tet}})
                S.sonuclari_doldur("10:00", "2026-11-06")
                k = json.loads((S.ARSIV / "2026-11-02.json").read_text(encoding="utf-8"))
                kr = S.karne("2026-11-06")
                oz = S.s8_ozet()
            finally:
                S.ARSIV, S.ANLIK, S.PANO, S.KARNE_ARSIV = eski
                S._FC.clear()
        v = k["sonuc"]["S8"]["AAA"]
        self.assertEqual((v["gun"], v["y"], v["r"]), ("2026-11-05", "yukari", 6.0))   # 10,6 / 10; ilk ±%1 yukarı
        self.assertNotIn("S8", kr)   # portal yükü değişmedi
        self.assertEqual((oz["tetik"], oz["bitti"], oz["yukari"], oz["ort_r"]), (1, 1, 1, 6.0))


if __name__ == "__main__":
    unittest.main()
