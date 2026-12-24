"""akd30_ta_bolge: olgu -> bölge eşlemesi (sahte olgular), setup parse, seçim/birleştirme, yuvarlak/yaş alanları.
klon/numpy gerektirmez (saf fonksiyonlar)."""
import datetime as dt
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import akd30_ta_bolge as B  # noqa: E402


def _olgu(tf="1H", f=100.0, a=2.0, **ek):
    d = {"tf": tf, "fiyat": f, "atr": a, "kons": [], "talep": [], "arz": [], "lik": {"ust": [], "alt": []},
         "imb_ust": [], "imb_alt": [], "range": {"dis": None, "aktif": None}, "trend_destek": None, "trend_direnc": None}
    d.update(ek)
    return d


class Esleme(unittest.TestCase):
    def test_kons_taraf_fiyata_gore(self):
        d = _olgu(kons=[{"lo": 104, "hi": 106, "dokunus": 9, "onem": 5.4, "tarih": "01.11.2026 09:00"},
                        {"lo": 94, "hi": 96, "dokunus": 2, "onem": 2.0}])
        b = {x["lo"]: x for x in B.adaylar("X", d)}
        self.assertEqual((b[104]["tur"], b[104]["yon"]), ("arz", "short"))
        self.assertEqual((b[94]["tur"], b[94]["yon"]), ("talep", "long"))
        self.assertEqual(b[104]["guc"], 4)            # 1H ağırlık 4 - 1 + güçlü(+1)
        self.assertEqual(b[94]["guc"], 2)             # zayıf (-1)
        self.assertAlmostEqual(b[104]["gecersiz"], 106 + 0.25 * 2)
        self.assertAlmostEqual(b[94]["gecersiz"], 94 - 0.25 * 2)
        self.assertEqual(b[104]["dokunus"], 9)
        self.assertIsNotNone(b[104]["yas_gun"])
        self.assertIsNone(b[94]["yas_gun"])

    def test_lik_dar_bant_ve_imb_durum(self):
        d = _olgu(lik={"ust": [{"fiyat": 103.0, "tur": "eşit tepe/dip (clean)", "guc": 1}], "alt": [{"fiyat": 97.0, "tur": "old swing", "guc": 1}]},
                  imb_alt=[{"lo": 95, "hi": 96, "durum": "açık"}, {"lo": 92, "hi": 93, "durum": "yeni dolmuş (ilk ziyaret)"}],
                  imb_ust=[{"lo": 105, "hi": 106, "durum": "kısmen dolmuş"}])
        L = B.adaylar("X", d)
        ust = [x for x in L if x["tur"] == "likidite_ust"][0]
        self.assertAlmostEqual(ust["lo"], 103 - 0.2)
        self.assertAlmostEqual(ust["hi"], 103 + 0.2)
        self.assertEqual(ust["dokunus"], 2)
        imb = sorted((x["tur"], x["lo"]) for x in L if x["tur"].startswith("imb"))
        self.assertEqual(imb, [("imb_alt", 95), ("imb_ust", 105)])      # yeni dolmuş alınmaz

    def test_range_flip_ve_olculu_hedef(self):
        d = _olgu(f=112.0, range={"aktif": None, "dis": {"lo": 100.0, "hi": 110.0, "eq": 105.0}})
        L = {x["tur"]: x for x in B.adaylar("X", d)}
        self.assertEqual(L["range_ust"]["yon"], "long")                  # kırılan üst uç destek oldu
        self.assertIn("kırıldı", L["range_ust"]["not"])
        self.assertEqual(L["range_eq"]["yon"], "notr")
        self.assertAlmostEqual((L["hedef"]["lo"] + L["hedef"]["hi"]) / 2, 120.0)   # ölçülü hareket
        self.assertIsNone(L["hedef"]["gecersiz"])
        d2 = _olgu(f=105.0, range={"aktif": {"lo": 100.0, "hi": 105.1, "eq": 102.55}, "dis": None})
        L2 = {x["tur"]: x for x in B.adaylar("X", d2)}
        self.assertEqual(L2["range_ust"]["yon"], "short")                # fiyat bant içinde: asıl rol
        self.assertNotIn("hedef", L2)

    def test_trend_rolu_fiyata_gore(self):
        d = _olgu(trend_destek={"deger_simdi": 102.0, "temas": 4}, trend_direnc={"deger_simdi": 108.0, "temas": 2})
        L = B.adaylar("X", d)
        self.assertEqual(sorted(x["tur"] for x in L), ["direnc", "direnc"])  # fiyatın üstündeki destek çizgisi kırılmış
        self.assertEqual([x["dokunus"] for x in L if x["lo"] < 103][0], 4)

    def test_ob_yanlis_taraf_atilir(self):
        d = _olgu(talep=[{"lo": 101, "hi": 102, "durum": "taze (test edilmedi)"}], arz=[{"lo": 97, "hi": 98, "durum": "1 kez test edildi"}])
        self.assertEqual(B.adaylar("X", d), [])

    def test_hedef_yon_tarafi(self):
        b = {"yon": "long", "lo": 95, "hi": 96}
        self.assertEqual(B.hedef_ata(b, [90, 96.2, 103, 110, 105], 2.0), [103, 105])
        b = {"yon": "short", "lo": 104, "hi": 105}
        self.assertEqual(B.hedef_ata(b, [90, 103.8, 110, 98], 2.0), [98, 90])
        self.assertEqual(B.hedef_ata({"yon": "notr", "lo": 1, "hi": 2}, [5], 1), [])


class Secim(unittest.TestCase):
    def test_uzaklik_birlesme_tavan(self):
        ust = B._bolge("X", "1D", "talep", 95, 98, 5, "kons", "1D kons", 3)
        alt = B._bolge("X", "15m", "imb_alt", 96, 97, 3, "imb", "15m imb", 1)
        uzak_15 = B._bolge("X", "15m", "talep", 90, 91, 3, "kons", "uzak", 1)       # %9 uzak, 15m sınırı %3
        uzak_1d = B._bolge("X", "1D", "arz", 107, 108, 4, "kons", "%7", 3)            # 1D sınırı %8 içinde
        sec = B.secim([alt, ust, uzak_15, uzak_1d], 100.0)
        self.assertEqual(len(sec), 2)
        self.assertEqual(sec[0]["tf"], "1D")
        self.assertIn("+15m imb_alt", sec[0]["not"])
        many = [B._bolge("X", "5m", "likidite_alt", 99 - i * 0.2, 99 - i * 0.2 + 0.05, 2, "lik", "", 0.1) for i in range(12)]
        self.assertEqual(len(B.secim(many, 100.0)), B.TF_MAKS)

    def test_korunan_guc_sismez(self):
        k = dict(B._bolge("X", "1D", "talep", 95, 98, 4, "kons", "1D kons; +15m talep", 3), _korunan=True)
        alt = B._bolge("X", "15m", "talep", 96, 97, 3, "kons", "", 1)
        sec = B.secim([alt], 100.0, [k])
        self.assertEqual(sec[0]["guc"], 4)
        self.assertNotIn("_korunan", sec[0])


class Setup(unittest.TestCase):
    def test_sayi_ve_kosul(self):
        self.assertEqual(B.sayi_tr("332,75"), 332.75)
        self.assertEqual(B.sayi_tr("11.250,5"), 11250.5)
        self.assertEqual(B.kosul_bolge("332,75-335,50 (1H kons + 1H RTO 333,88-340) bölgesinde", 334.0), (332.75, 335.5))
        self.assertEqual(B.kosul_bolge("1H RTO 333,88-340 ve 332,75-335,50", 333.0), (332.75, 335.5))
        self.assertIsNone(B.kosul_bolge("31,38 eşit dipler süpürüldü; 16:15-16:30 arası kapat", 31.4))

    def test_setup_bolge_ve_dosya(self):
        st = {"tarih": "2026-11-06", "saat": "10:20", "kod": "VAKBN", "yon": "long", "kurgu": "A", "giris": 31.4,
              "stop": 31.14, "hedef1": 31.8, "hedef2": 32.0, "tf": "5m", "kosul": "31,38 üstü 5m kapanış"}
        b = B.setup_bolge(st, 0.08, "09:41")
        self.assertEqual((b["tur"], b["yon"], b["gecersiz"], b["hedef"]), ("setup_giris", "long", 31.14, [31.8, 32.0]))
        self.assertAlmostEqual(b["lo"], 31.38, places=4)
        self.assertEqual(b["setup"]["kurgu"], "A")
        with tempfile.TemporaryDirectory() as t:
            Path(t, "setup_20261106.json").write_text(json.dumps([st, dict(st, kod="ASELS", yon="short")]), encoding="utf-8")
            Path(t, "setup_20261106_1530.json").write_text(json.dumps([dict(st, stop=31.2)]), encoding="utf-8")
            o = B.setup_oku("20261106", Path(t))
        self.assertEqual(sorted(o), ["ASELS", "VAKBN"])
        self.assertEqual(len(o["VAKBN"]), 1)
        self.assertEqual(o["VAKBN"][0]["stop"], 31.2)       # sonraki dosya kazanır


class Yardimci(unittest.TestCase):
    def test_bolge_gunu(self):
        self.assertEqual(B.bolge_gunu(dt.datetime(2026, 11, 8, 12, 0)), dt.date(2026, 11, 9))    # pazar -> pazartesi
        self.assertEqual(B.bolge_gunu(dt.datetime(2026, 11, 9, 9, 30)), dt.date(2026, 11, 9))
        self.assertEqual(B.bolge_gunu(dt.datetime(2026, 11, 13, 19, 0)), dt.date(2026, 11, 16))  # cuma akşamı

    def test_yuvarlak_ve_yas(self):
        self.assertTrue(B.yuvarlak_mi(299.6, 301.0))       # 300
        self.assertTrue(B.yuvarlak_mi(49.95, 50.4))        # 50,00
        self.assertFalse(B.yuvarlak_mi(297.2, 298.0))
        self.assertTrue(B.yuvarlak_mi(10990, 11010))       # endeks 11.000
        self.assertEqual(B.yas_gun("01.11.2026 09:00", dt.date(2026, 11, 8)), 7)
        self.assertIsNone(B.yas_gun(None))

    def test_atomik_yaz(self):
        with tempfile.TemporaryDirectory() as t:
            y = Path(t, "a", "ta_bolge.json")
            B.yaz_atomik(y, {"gun": "2026-11-09", "hisseler": {}})
            self.assertEqual(json.loads(y.read_text(encoding="utf-8"))["gun"], "2026-11-09")
            self.assertFalse(y.with_suffix(".json.tmp").exists())


class TopluOnCekim(unittest.TestCase):
    """24.12.2026: Fintables saatlik kotası, sembol sembol çekimde her saatin 4. koşusunda bitiyordu."""

    def _kos(self, semboller, tfler, kip, hata=None, askida=True):
        import contextlib
        import io
        import os
        import types
        from unittest import mock
        cagri = []

        def toplu_tazele(kodlar, ek, parca_boy=60):
            cagri.append((len(kodlar), ek, parca_boy))
            if hata:
                raise hata
        paket, modul = types.ModuleType("tamotor"), types.ModuleType("tamotor.tvsiz")
        paket.tvsiz, modul.toplu_tazele = modul, toplu_tazele
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(sys.modules, {"tamotor": paket, "tamotor.tvsiz": modul}), \
                mock.patch.dict(os.environ), mock.patch.object(B, "TV_ASKIDA", Path(d) / "a.txt"), contextlib.redirect_stderr(io.StringIO()) as h:
            os.environ.pop("TVSIZ_TAZE_SN", None)
            if askida:
                (Path(d) / "a.txt").write_text("x")
            oldu = B.toplu_on_cekim(semboller, tfler, kip)
            return oldu, cagri, os.environ.get("TVSIZ_TAZE_SN"), h.getvalue()

    def test_tf_basina_tek_cagri(self):
        oldu, c, taze, _ = self._kos(B.SEMBOLLER, B.TF_HIZLI, "hizli")
        self.assertEqual((oldu, c, taze), (True, [(31, "15dk", 60), (31, "5dk", 20)], "600"))
        c = self._kos(B.SEMBOLLER, B.TF_TAM, "tam")[1]
        self.assertEqual([x[1:] for x in c], [("gunluk", 60), ("saatlik", 24), ("15dk", 7), ("5dk", 2)])

    def test_hatada_eski_yol(self):
        oldu, _, taze, uyari = self._kos(B.SEMBOLLER, B.TF_HIZLI, "hizli", RuntimeError("HTTP Error 429"))
        self.assertEqual((oldu, taze), (False, None))
        self.assertIn("tek tek", uyari)

    def test_tv_acikken_ve_tek_sembolde_yok(self):
        self.assertEqual(self._kos(B.SEMBOLLER, B.TF_HIZLI, "hizli", askida=False)[:2], (False, []))
        self.assertEqual(self._kos(["THYAO"], B.TF_HIZLI, "hizli")[:2], (False, []))


if __name__ == "__main__":
    unittest.main()
