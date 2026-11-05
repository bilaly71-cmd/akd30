"""Yakın izleme (04.11.2026): dakika farkı, pencere, ivme, alarmlar (sentetik seri klasörü)."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import akd30_yakin as Y  # noqa: E402


def _gun(adimlar: list, fiyat: float | None = 10.0) -> Path:
    """adimlar: [(HHMM, {hisse: [[kurum, net_lot, net_tl], ...]}), ...]"""
    d = Path(tempfile.mkdtemp())
    (d / "seri").mkdir()
    for st, seri in adimlar:
        (d / "seri" / f"{st}.json").write_text(json.dumps(seri), encoding="utf-8")
    if fiyat:
        (d / "fiyat_1dk.json").write_text(json.dumps({"f": {"XXX": {f"{s[:2]}:{s[2:]}": fiyat for s, _ in adimlar}}}), encoding="utf-8")
    return d


def _kum(adimlar_lot: list[tuple[str, dict]]) -> list:
    """Her adım {kurum: ΔLOT}; kümülatife çevir."""
    top: dict = {}
    out = []
    for st, d in adimlar_lot:
        for k, v in d.items():
            top[k] = top.get(k, 0) + v
        out.append((st, {"XXX": [[k, v, v * 10] for k, v in top.items()]}))
    return out


class Fark(unittest.TestCase):
    def test_dakika_farki_lot_x_fiyat(self):
        g = _gun(_kum([("1000", {"A": 1000}), ("1001", {"A": 500, "B": -500}), ("1002", {"B": -200})]))
        anlar, akis = Y.dakika_akislari(g)
        self.assertEqual(anlar, ["10:01", "10:02"])
        self.assertAlmostEqual(akis["XXX"][0]["A"], 5000)
        self.assertAlmostEqual(akis["XXX"][0]["B"], -5000)
        self.assertAlmostEqual(akis["XXX"][1]["B"], -2000)
        self.assertNotIn("A", akis["XXX"][1])

    def test_fiyat_yoksa_tl_farki(self):
        g = _gun(_kum([("1000", {"A": 100}), ("1001", {"A": 100})]), fiyat=None)
        _, akis = Y.dakika_akislari(g)
        self.assertAlmostEqual(akis["XXX"][0]["A"], 1000)   # net_tl farkı

    def test_listeden_dusen_kurum_satis_sayilir(self):
        g = _gun([("1000", {"XXX": [["A", 100, 1000], ["B", -100, -1000]]}), ("1001", {"XXX": [["B", -100, -1000]]})])
        _, akis = Y.dakika_akislari(g)
        self.assertAlmostEqual(akis["XXX"][0]["A"], -1000)   # 100 lot × 10

    def test_seri_yok(self):
        self.assertIsNone(Y.hesapla(Path(tempfile.mkdtemp())))


class Hesap(unittest.TestCase):
    def test_pencere_ivme_ve_bin(self):
        adim = [("1000", {"A": 0})]
        for i in range(1, 11):   # 10 dakika: A önce satıcı (−), sonra alıcı (+)
            adim.append((f"10{i:02d}", {"A": -1000 if i <= 5 else 3000, "B": 1000 if i <= 5 else -3000}))
        v = Y.hesapla(_gun(_kum(adim)))
        h = v["h"]["XXX"]
        self.assertEqual(v["an"], "10:10")
        self.assertEqual(h["pen"]["5"]["a"][0], ["A", 150])   # 5 × 3000 lot × 10 TL = 150.000 TL → 150 bin
        self.assertEqual(h["pen"]["1"]["s"][0], ["B", -30])
        iv = {k: (a, b) for k, a, b in h["ivme"]}
        self.assertEqual(iv["A"], (150, -50))   # son 5 dk ↔ önceki 5 dk
        self.assertEqual(len(h["dk"]), 10)
        self.assertEqual(h["dk"][-1][0], "10:10")

    def test_son_30_dakika(self):
        adim = [("0900", {"A": 0})] + [(f"09{i:02d}" if i < 60 else f"10{i - 60:02d}", {"A": 10}) for i in range(1, 50)]
        h = Y.hesapla(_gun(_kum(adim)))["h"]["XXX"]
        self.assertEqual(len(h["dk"]), Y.DK_N)


class Alarm(unittest.TestCase):
    def _dakikalar(self, n, sonra: dict | None = None, taban=100):
        adim = [("1000", {"A": 0})]
        for i in range(1, n + 1):
            d = {"A": taban, "B": -taban}
            if sonra and i in sonra:
                d = sonra[i]
            adim.append((f"10{i:02d}", d))
        return adim

    def test_buyuk_dakika(self):
        # 15 dakika küçük akış (1.000 TL), 16. dakikada tek kurum 50.000 lot × 10 = 500.000 TL: taban 3 mn altında → alarm YOK
        v = Y.hesapla(_gun(_kum(self._dakikalar(16, {16: {"A": 50000}}))))
        self.assertFalse([a for a in v["h"]["XXX"]["al"] if a[1] == "buyuk"])
        # 400.000 lot × 10 = 4 mn ≥ 3 mn ve ≥ 6 × medyan → alarm
        v = Y.hesapla(_gun(_kum(self._dakikalar(16, {16: {"A": 400000}}))))
        b = [a for a in v["h"]["XXX"]["al"] if a[1] == "buyuk"]
        self.assertEqual(b[0][:3], ["10:16", "buyuk", "A"])
        self.assertEqual(b[0][3], 4000)

    def test_blok_devir(self):
        v = Y.hesapla(_gun(_kum(self._dakikalar(16, {16: {"A": 400000, "B": -400000}}))))
        b = [a for a in v["h"]["XXX"]["al"] if a[1] in ("blok", "buyuk")]
        self.assertEqual(b[0][1], "blok")

    def test_ust_uste(self):
        # A her dakika +150.000 lot × 10 = 1,5 mn ≥ 1 mn: 3. dakikada "seri"
        adim = [("1000", {"A": 0})] + [(f"10{i:02d}", {"A": 150000}) for i in range(1, 4)]
        a = Y.hesapla(_gun(_kum(adim)))["h"]["XXX"]["al"]
        self.assertTrue(any(x[1] == "seri" and x[2] == "A" and x[0] == "10:03" and x[3] == 4500 for x in a))

    def test_donus_ve_gurultu_siniri(self):
        # A 5 dk satıcı (−1 mn/dk), sonra 5 dk alıcı (+1 mn/dk): son 5 dk +5 mn, önceki −5 mn → "donus" (en çok bir)
        adim = [("1000", {"A": 0})] + [(f"10{i:02d}", {"A": -100000 if i <= 5 else 100000}) for i in range(1, 11)]
        a = [x for x in Y.hesapla(_gun(_kum(adim)))["h"]["XXX"]["al"] if x[1] == "donus" and x[2] == "A"]
        self.assertEqual(len(a), 1)
        self.assertGreater(a[0][3], 0)

    def test_eski_alarm_atilir(self):
        adim = [("1000", {"A": 0}), ("1001", {"A": 150000}), ("1002", {"A": 150000}), ("1003", {"A": 150000})]
        adim += [(f"11{i:02d}", {"A": 1}) for i in range(5, 12)] + [("1204", {"A": 1})]   # 2 saat sonra
        self.assertFalse(Y.hesapla(_gun(_kum(adim)))["h"]["XXX"]["al"])


if __name__ == "__main__":
    unittest.main()
