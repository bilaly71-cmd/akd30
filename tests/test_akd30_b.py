"""B (03.11.2026): akış–fiyat ayrışması alarmı, emilim, yoğun giriş, vurguncusuz skor, yüzdelik (sentetik seri)."""
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import akd30_alarm as A  # noqa: E402
import akd30_pencere as P  # noqa: E402

MN = 1e6
HV = 1e9   # eşik = max(30 mn, %1 × 1 mr = 10 mn) = 30 mn


def _motor(fiyat: dict) -> A.Motor:
    m = A.Motor("2099-01-01")
    m.fiyat = {"XXX": fiyat}
    return m


def _oyna(m: A.Motor, adimlar: list) -> list:
    out = []
    for an, n in adimlar:
        out += m._ayrisma(an, "30", {"XXX": [["AAA", 1, n]]}, {"XXX": HV}, A.dk(an) >= A.SESSIZ)
    return out


class Ayrisma(unittest.TestCase):
    def test_tepe_dusuk_akis_asagi(self):
        m = _motor({"10:20": 100, "10:30": 99.5, "10:40": 100.5})
        al = _oyna(m, [("10:20", 200 * MN), ("10:30", 210 * MN), ("10:40", 150 * MN)])
        self.assertEqual(len(al), 1)
        a = al[0]
        self.assertEqual((a["tip"], a["beklenen"], a["onem"], a["hisse"], a["kurum"]), ("ayrisma", "asagi", "orta", "XXX", ""))
        self.assertEqual(a["ref"], ["10:20", 100, 200.0, 100.5, 150.0])
        self.assertIn("ipucu", a["mesaj"])

    def test_fark_kucukse_alarm_yok(self):
        m = _motor({"10:20": 100, "10:30": 99.5, "10:40": 100.5})
        self.assertEqual(_oyna(m, [("10:20", 200 * MN), ("10:30", 210 * MN), ("10:40", 190 * MN)]), [])

    def test_geri_cekilme_yoksa_alarm_yok(self):   # kesintisiz tırmanış: ayrı salınım değil
        m = _motor({"10:20": 100, "10:30": 100.1, "10:40": 100.5})
        self.assertEqual(_oyna(m, [("10:20", 200 * MN), ("10:30", 210 * MN), ("10:40", 150 * MN)]), [])

    def test_gun_tepesi_degilse_alarm_yok(self):   # seri geç başladı, gün içinde daha yüksek fiyat görülmüştü
        m = _motor({"10:00": 101, "10:20": 100, "10:30": 99.5, "10:40": 100.5})
        self.assertEqual(_oyna(m, [("10:20", 200 * MN), ("10:30", 210 * MN), ("10:40", 150 * MN)]), [])

    def test_dip_yuksek_akis_yukari(self):
        m = _motor({"10:20": 100, "10:30": 100.5, "10:40": 99.5})
        al = _oyna(m, [("10:20", -200 * MN), ("10:30", -210 * MN), ("10:40", -150 * MN)])
        self.assertEqual([a["beklenen"] for a in al], ["yukari"])

    def test_sessiz_saat_ve_hacim_tabani(self):
        m = _motor({"09:58": 100, "10:05": 99.5, "10:14": 100.5})
        self.assertEqual(_oyna(m, [("09:58", 200 * MN), ("10:05", 210 * MN), ("10:14", 150 * MN)]), [])
        m = _motor({"10:20": 100, "10:30": 99.5, "10:40": 100.5})
        out = []
        for an, n in [("10:20", 200 * MN), ("10:30", 210 * MN), ("10:40", 150 * MN)]:
            out += m._ayrisma(an, "30", {"XXX": [["AAA", 1, n]]}, {"XXX": 50 * MN}, True)
        self.assertEqual(out, [])

    def test_bekleme_ve_gunluk_sinir(self):
        f = {"10:20": 100, "10:30": 99.5, "10:40": 100.5, "10:50": 100, "11:00": 101}
        m = _motor(f)
        al = _oyna(m, [("10:20", 200 * MN), ("10:30", 210 * MN), ("10:40", 150 * MN), ("10:50", 150 * MN), ("11:00", 100 * MN)])
        self.assertEqual(len(al), 1)   # 11:00 ikinci ayrışma 90 dk beklemeye takılır
        m.ayr_son.clear()
        m.ayr_say["XXX"] = A.AYR_GUN
        m.fiyat["XXX"].update({"11:10": 100.5, "11:30": 101.5})
        self.assertEqual(_oyna(m, [("11:10", 100 * MN), ("11:30", 0)]), [])

    def test_top5_tl(self):
        sat = [[k, 1, v * MN] for k, v in zip("abcdefg", (10, 9, 8, 7, 6, 5, -20))]
        self.assertEqual(A.top5_tl(sat), (10 + 9 + 8 + 7 + 6 - 20) * MN)


class PencereB(unittest.TestCase):
    SAT = [["MLB", 1, 60 * MN], ["YKR", 1, 30 * MN], ["GRM", 1, 10 * MN], ["IYM", -1, -50 * MN], ["ZRY", -1, -50 * MN]]

    def test_emilim(self):
        self.assertEqual(P.emilim(self.SAT, "ts"), ["MLB", 60, "a"])
        self.assertEqual(P.emilim(self.SAT, "td"), ["MLB", 60, "a"])
        self.assertEqual(P.emilim(self.SAT, "ds"), ["IYM", 50, "s"])
        self.assertIsNone(P.emilim(self.SAT, "ty"))   # fiyat yönünde: emilim değil
        self.assertIsNone(P.emilim(self.SAT, ""))

    def test_yogun_giris(self):
        self.assertEqual(P.yogun(self.SAT, 200 * MN), ["MLB", 30.0])
        self.assertIsNone(P.yogun(self.SAT, 300 * MN))   # %20 < %25
        self.assertEqual(P.yogun([["IYM", -1, -80 * MN]], 300 * MN), ["IYM", -26.7])
        self.assertIsNone(P.yogun(self.SAT, 0))

    def test_vurguncusuz_skor_ve_yuzdelik(self):
        prof = {"vurguncu": {"XXX|MLB": {"n": 5, "oran": 0.6, "son": "2026-10-30"}},
                "yuzdelik": {"XXX|MLB": {"p": [-10, -5, 0, 10, 20, 40, 60], "n": 120, "olcu": "net_tl"}}}
        with mock.patch.dict(sys.modules, {"akd30_kurum": None}):   # A1 modülü yokmuş gibi: dosya şeması yolu
            sk = A.skor(self.SAT, 200 * MN)[0]
            skt = P._skt(prof, "XXX", self.SAT, 200 * MN, sk)
            self.assertEqual(sk, 0.0)
            self.assertEqual(skt, -30.0)            # MLB çıkınca (30 + 10 − 100) / 200
            self.assertIsNone(P._skt(prof, "YYY", self.SAT, 200 * MN, sk))   # vurguncu yok → alan yok
            self.assertIsNone(P._skt(None, "XXX", self.SAT, 200 * MN, sk))
            self.assertEqual(P._yuzdelik(prof, "XXX", "MLB", 15), 62.5)
            self.assertEqual(P._yuzdelik(prof, "XXX", "MLB", 100), 95.0)
            self.assertEqual(P._yuzdelik(prof, "XXX", "MLB", -50), 5.0)
            self.assertIsNone(P._yuzdelik(prof, "XXX", "YKR", 1))
            self.assertTrue(P._vurguncu(prof, "XXX", "MLB"))
            self.assertFalse(P._vurguncu(prof, "XXX", "YKR"))


if __name__ == "__main__":
    unittest.main()
