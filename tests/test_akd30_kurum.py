"""AKD30 kurum profili (A1): vurguncu, yüzdelik, sınıf, blok, guncelle (sentetik veri, ağ/dosya dışı)."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import akd30_kurum as K  # noqa: E402

FIYAT = 100.0
DOLGU = 1_000_000          # dolgu kurumlarının işlem lotu (hacmi büyütür; neti 0)


def _gun(tarih, hisse, netler, dolgu=DOLGU):
    """netler: {kurum: net_lot}. Her kurumun işlem lotu |net| + 2×1000; iki dolgu kurumu hacmi büyütür."""
    satir = []
    for k, n in netler.items():
        il = abs(n) + 2000
        satir.append((tarih, hisse, k, float(n), FIYAT if n else None, float(il), il * FIYAT))
    for k in ("DL1", "DL2"):
        satir.append((tarih, hisse, k, 0.0, None, float(dolgu), dolgu * FIYAT))
    return satir


def _df(satirlar):
    return K.hazirla(pd.DataFrame(satirlar, columns=["tarih", "hisse", "kurum", "net_lot", "maliyet", "islem_lot", "islem_tl"]))


def _tarihler(n):
    return [f"2026-01-{i + 1:02d}" for i in range(n)]


class Vurguncu(unittest.TestCase):
    def setUp(self):
        t = _tarihler(12)
        rows = []
        for j, d in enumerate(t):
            net = {"TUT": 200_000}                                  # her gün yüklü alır, tutar
            if j in (0, 2, 4, 6):
                net["VUR"] = 200_000                                # yüklü alım (20 mn TL, pay ≈ %16)
            elif j in (1, 3, 5, 7):
                net["VUR"] = -190_000                               # ertesi gün %95'ini satar
            rows += _gun(d, "AAA", net)
        self.a = _df(rows)

    def test_olay_ve_etiket(self):
        ol = K.vurguncu_olaylar(self.a, 1)
        v = ol[ol["kurum"] == "VUR"]
        self.assertEqual(len(v), 4)
        self.assertTrue(v["olay"].all())
        self.assertFalse(ol.loc[ol["kurum"] == "TUT", "olay"].any())
        self.assertNotIn("2026-01-12", set(ol["tarih"]))         # T+1 yoksa sayılmaz
        cift, _, taban = K.vurguncu_ozet(ol)
        self.assertIn("AAA|VUR", cift)
        self.assertNotIn("AAA|TUT", cift)
        self.assertEqual(cift["AAA|VUR"]["n"], 4)
        self.assertAlmostEqual(taban, 4 / len(ol), places=6)

    def test_kucuk_alim_yuklu_degil(self):
        a = self.a.copy()
        m = a["kurum"] == "VUR"
        a.loc[m, "net_tl"] = a.loc[m, "net_tl"] / 100            # 0,2 mn TL < 10 mn eşik
        self.assertEqual((K.vurguncu_olaylar(a, 1)["kurum"] == "VUR").sum(), 0)

    def test_geri_alim_simetrik(self):
        t = _tarihler(6)
        rows = []
        for j, d in enumerate(t):
            rows += _gun(d, "BBB", {"GER": -200_000 if j % 2 == 0 else 180_000, "KAR": 0})
        ol = K.vurguncu_olaylar(_df(rows), -1)
        self.assertTrue(len(ol) >= 2 and ol["olay"].all())

    def test_binom(self):
        self.assertAlmostEqual(K.binom_ust(1, 1, 0.3), 0.3)
        self.assertAlmostEqual(K.binom_ust(0, 5, 0.3), 1.0)
        self.assertLess(K.binom_ust(5, 5, 0.14), 0.001)


class Yuzdelik(unittest.TestCase):
    def test_hesap(self):
        p = [-100, -50, -10, 0, 10, 50, 100]
        self.assertEqual(K.yuzdelik_hesap(p, 0), 50.0)
        self.assertEqual(K.yuzdelik_hesap(p, 10), 75.0)
        self.assertEqual(K.yuzdelik_hesap(p, 30), 82.5)
        self.assertEqual(K.yuzdelik_hesap(p, 1e9), 100.0)
        self.assertEqual(K.yuzdelik_hesap(p, -1e9), 0.0)
        self.assertIsNone(K.yuzdelik_hesap([], 5))

    def test_tablo_n_esigi(self):
        rows = []
        for j in range(50):
            d = f"2026-{1 + j // 28:02d}-{1 + j % 28:02d}"
            rows += _gun(d, "CCC", {"AKT": (j + 1) * 1000, "AZ": 1000 if j < 10 else 0})
        y = K.yuzdelik_tablo(_df(rows))
        self.assertIn("CCC|AKT", y)
        self.assertNotIn("CCC|AZ", y)                              # 10 aktif gün < 40
        self.assertEqual(y["CCC|AKT"]["n"], 50)
        self.assertEqual(y["CCC|AKT"]["p"][3], round(25.5 * 1000 * FIYAT))


class Sinif(unittest.TestCase):
    def test_birikim_ve_dagitim(self):
        rows = []
        for d in _tarihler(10):
            rows += _gun(d, "ACC", {"BUY": 300_000, "S1": -75_000, "S2": -75_000, "S3": -75_000, "S4": -75_000})   # tek el toplar
            rows += _gun(d, "DIS", {"SEL": -300_000, "B1": 75_000, "B2": 75_000, "B3": 75_000, "B4": 75_000})
        s = K.sinif_seri(_df(rows), 5)
        son = s.sort_values("i").groupby("hisse").tail(1).set_index("hisse")
        self.assertEqual(len(s), 12)                                # 2 hisse × (10−5+1)
        self.assertGreater(son.loc["ACC", "s3"], 0)                 # ilk 3 satıcı 225k < tek alıcı 300k
        self.assertAlmostEqual(son.loc["ACC", "s10"], 0)            # N=10: tüm taraflar → 0
        self.assertLess(son.loc["DIS", "s3"], 0)
        self.assertAlmostEqual(son.loc["ACC", "s3"], -son.loc["DIS", "s3"])
        es = [-0.02, -0.005, 0.005, 0.02]
        self.assertEqual(K.etiketle(0.0, es), "Notr")
        self.assertEqual(K.etiketle(0.03, es), "BigAcc")
        self.assertEqual(K.etiketle(-0.01, es), "Dist")


class Blok(unittest.TestCase):
    def test_blok_ve_dislama(self):
        rows = _gun("2026-01-01", "DDD", {"ALI": 1_000_000, "SAT": -1_050_000, "X": 50_000}, dolgu=500_000)
        rows += _gun("2026-01-02", "DDD", {"ALI": 10_000, "SAT": -10_000})       # küçük: pay < %30
        a = _df(rows)
        b = K.blok_bul(a)
        self.assertEqual(len(b), 1)
        r = b.iloc[0]
        self.assertEqual((r["alici"], r["satici"], r["tarih"]), ("ALI", "SAT", "2026-01-01"))
        self.assertEqual(r["lot"], 1_000_000)
        d = K.blok_disla(a, b)
        bac = d[(d["tarih"] == "2026-01-01") & d["kurum"].isin(["ALI", "SAT"])]
        self.assertTrue((bac["net_lot"] == 0).all() and (bac["net_tl"] == 0).all())
        self.assertEqual(float(d.loc[(d["tarih"] == "2026-01-02") & (d["kurum"] == "ALI"), "net_lot"].iloc[0]), 10_000)

    def test_esit_degilse_blok_yok(self):
        rows = _gun("2026-01-01", "EEE", {"ALI": 1_000_000, "SAT": -700_000, "Y": -300_000}, dolgu=500_000)
        self.assertTrue(K.blok_bul(_df(rows)).empty)


class Guncelle(unittest.TestCase):
    def test_uret_yaz_ve_api(self):
        rows = []
        for j, d in enumerate(_tarihler(12)):
            net = {"TUT": 200_000}
            net["VUR"] = 200_000 if j % 2 == 0 else -190_000
            rows += _gun(d, "AAA", net)
        with tempfile.TemporaryDirectory() as td:
            akd, cik = Path(td) / "akd.csv", Path(td) / "profil.json"
            pd.DataFrame(rows, columns=["tarih", "hisse", "kurum", "net_lot", "maliyet", "islem_lot", "islem_tl"]).to_csv(akd, index=False)
            m = K.guncelle(akd_yol=akd, cikti=cik)
            self.assertIn("2026-01-12", m)
            self.assertNotIn("HATA", m)
            d = json.loads(cik.read_text(encoding="utf-8"))
            for k in ("tarih", "uretim", "vurguncu", "vurguncu_kurum", "yuzdelik", "sinif", "blok"):
                self.assertIn(k, d)
            self.assertIn("AAA|VUR", d["vurguncu"])
            self.assertEqual(set(d["sinif"]["AAA"]), {"5g", "10g"})
            self.assertIn("güncel", K.guncelle(akd_yol=akd, cikti=cik))
            eski = K.PROFIL_JSON
            try:
                K.PROFIL_JSON = cik
                self.assertTrue(K.vurguncu_mu("AAA", "VUR"))
                self.assertFalse(K.vurguncu_mu("AAA", "TUT"))
                self.assertIsNone(K.yuzdelik_al("AAA", "VUR", 1e6))    # n < 40
            finally:
                K.PROFIL_JSON = eski
            self.assertIn("HATA", K.guncelle(zorla=True, akd_yol=Path(td) / "yok.csv", cikti=cik))


if __name__ == "__main__":
    unittest.main()


class TestBinomTasma(unittest.TestCase):
    """15.12.2026: math.comb büyük k'de float'a sığmıyordu → profil 02.12'den beri her sabah HATA, bayat kaldı."""

    def test_kucukte_kesin(self):
        import math
        ref = lambda n, k, p: sum(math.comb(k, j) * p ** j * (1 - p) ** (k - j) for j in range(n, k + 1))  # noqa: E731
        for n, k, p in [(3, 10, .2), (7, 7, .5), (40, 100, .3)]:
            self.assertAlmostEqual(K.binom_ust(n, k, p), ref(n, k, p), places=10)

    def test_buyukte_tasmaz(self):
        v = K.binom_ust(400, 2000, .15)
        self.assertTrue(0 < v < 1e-6)
        self.assertEqual(K.binom_ust(5, 3, .5), 0.0)


class TestBayatProfil(unittest.TestCase):
    """23.12.2026: telefon hesabı profili geri yazınca dosya saati akd.csv'den yeni oluyor, profil 21.12'de kalıyordu."""

    def _yaz(self, yol, gunler):
        pd.DataFrame([r for g in gunler for r in _gun(g, "AAA", {"VUR": 1000, "TUT": -1000})],
                     columns=["tarih", "hisse", "kurum", "net_lot", "maliyet", "islem_lot", "islem_tl"]).to_csv(yol, index=False)

    def test_dosya_saati_yeni_icerik_eski(self):
        import os
        with tempfile.TemporaryDirectory() as td:
            akd, cik = Path(td) / "akd.csv", Path(td) / "p.json"
            self._yaz(akd, ["2026-01-05", "2026-01-06"])
            self.assertIn("2026-01-06", K.guncelle(akd_yol=akd, cikti=cik))
            self._yaz(akd, ["2026-01-05", "2026-01-06", "2026-01-07"])
            ileri = akd.stat().st_mtime + 600
            os.utime(cik, (ileri, ileri))            # telefondan dönen kopya: saati yeni, içeriği eski
            K.guncelle(akd_yol=akd, cikti=cik)
            self.assertEqual(json.loads(cik.read_text(encoding="utf-8"))["tarih"], "2026-01-07")

    def test_degismeyen_kaynakta_yeniden_uretilmez(self):
        with tempfile.TemporaryDirectory() as td:
            akd, cik = Path(td) / "akd.csv", Path(td) / "p.json"
            self._yaz(akd, ["2026-01-05", "2026-01-06"])
            K.guncelle(akd_yol=akd, cikti=cik)
            ilk = cik.stat().st_mtime_ns
            self.assertIn("güncel", K.guncelle(akd_yol=akd, cikti=cik))
            self.assertEqual(cik.stat().st_mtime_ns, ilk)
