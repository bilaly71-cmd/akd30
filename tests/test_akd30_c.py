"""C işçisi (03.11.2026): karne eşzamanlı getiri / ters isabet / replay etiketi / ayrisma + strateji S6/S7."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import akd30_karne as K  # noqa: E402
import akd30_strateji as S  # noqa: E402


def _yaz(yol: Path, d) -> None:
    yol.parent.mkdir(parents=True, exist_ok=True)
    yol.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")


class KarneC(unittest.TestCase):
    def test_ayrisma_yon(self):
        self.assertEqual(K.beklenen_yon({"tip": "ayrisma", "beklenen": "yukari"}), 1)
        self.assertEqual(K.beklenen_yon({"tip": "ayrisma", "beklenen": "asagi"}), -1)
        self.assertIsNone(K.beklenen_yon({"tip": "ayrisma"}))
        self.assertEqual(K.beklenen_yon({"tip": "ani_alis"}), 1)   # eskiler değişmedi

    def test_es(self):
        f = {"X": {"11:00": 100.0, "11:30": 102.0, "11:31": 101.0}, "XU030": {"11:30": 1010.0}}
        a = {"tip": "satis_alisa", "hisse": "X", "an": "11:30", "etki": {"bas": "≤11:00"}}
        self.assertEqual(K.es_hesapla(a, f, {}), (2.0, "11:00"))
        a = {"tip": "alis_satisa", "hisse": "X", "an": "11:30", "mesaj": "alım başından (11:00) hisse +%2"}
        self.assertEqual(K.es_hesapla(a, f, {}), (2.0, "11:00"))
        a = {"tip": "ani_satis", "hisse": "X", "an": "11:31", "mesaj": "son 1 dk −86 mn"}
        self.assertEqual(K.es_hesapla(a, f, {}), (round((101 / 102 - 1) * 100, 3), "11:30"))
        a = {"tip": "faz_degisimi", "hisse": "X", "an": "11:30"}
        self.assertEqual(K.es_hesapla(a, f, {"X": 98.0}), (round((102 / 98 - 1) * 100, 3), "gun"))
        a = {"tip": "piyasa_donusu", "hisse": "PİYASA", "an": "11:30"}
        self.assertEqual(K.es_hesapla(a, f, {"XU030": 1000.0}), (1.0, "gun"))
        self.assertEqual(K.es_hesapla({"tip": "faz_degisimi", "hisse": "Y", "an": "11:30"}, f, {}), (None, None))

    def test_binom_bh(self):
        self.assertAlmostEqual(K.binom_ust(5, 5), 1 / 32)
        self.assertAlmostEqual(K.binom_ust(0, 7), 1.0)
        self.assertEqual([round(q, 3) for q in K.bh([0.01, 0.04, 0.03])], [0.03, 0.04, 0.04])

    def test_rp(self):
        log = [("12:22", "yuksek", "satis_alisa", "B", "Y", "m", True),
               ("12:30", "orta", "faz_degisimi", "P", "", "m", True), ("12:31", "orta", "faz_degisimi", "P", "", "m", False)]
        self.assertEqual(K._rp({"tip": "satis_alisa", "hisse": "B", "kurum": "Y", "an": "12:23"}, log, 0), 1)
        self.assertEqual(K._rp({"tip": "faz_degisimi", "hisse": "P", "kurum": "", "an": "12:30"}, log, 1), 0)   # canlı da var
        self.assertEqual(K._rp({"tip": "ani_alis", "hisse": "B", "kurum": "Y", "an": "12:23"}, log, 0), 0)

    def test_oku_ve_ozet(self):
        with tempfile.TemporaryDirectory() as td:
            t = Path(td)
            eski = K.PANO, K.LOG
            K.PANO, K.LOG = t, t / "a.log"
            try:
                _yaz(t / "alarm_durum.json", {"gun": "2026-11-02", "alarmlar": [
                    {"id": "1", "an": "12:00", "tip": "satis_alisa", "hisse": "X", "kurum": "Y"},
                    {"id": "2", "an": "13:00", "tip": "satis_alisa", "hisse": "X", "kurum": "Z"}]})
                K.LOG.write_text("2026-11-02 12:00 [orta] satis_alisa X Y | m (replay)\n"
                                 "2026-11-02 13:00 [orta] satis_alisa X Z | m\n", encoding="utf-8")
                al, kay = K.alarmlari_oku("2026-11-02")
            finally:
                K.PANO, K.LOG = eski
        self.assertEqual([a["rp"] for a in al], [1, 0])
        self.assertIn("replay etiketli 1", kay)
        f = {"X": {"11:00": 100.0, "12:00": 101.0, "12:15": 100.0, "12:30": 100.0, "13:00": 100.0, "13:15": 101.0,
                   "13:30": 101.0, "14:00": 101.0}}
        son, _ = K.puanla("2026-11-01", al, f, {"X": 100.0})   # geçmiş gün = kapalı
        self.assertEqual([r["rp"] for r in son], [1, 0])
        o = K.ozet(son)["15"]
        self.assertEqual(o["genel"]["n"], 2)
        self.assertEqual(o["genel_canli"]["n"], 1)
        self.assertEqual(o["n_replay"], 1)
        tp = o["tip"]["satis_alisa"]
        self.assertEqual((tp["isabet"], tp["ters"]), (1, 1))
        self.assertEqual(tp["es"]["n"], 2)
        self.assertIn("yorum", tp)

    def test_kontra(self):
        def r(g):
            return {"tip": "ani_alis", "kurum": "K", "yon": "yukari", "ilk": True, "es": 0.5,
                    "u": {"15": {"durum": "tamam", "getiri": g, "isabet": g > 0}}}
        son = [r(-0.3)] * 20 + [r(0.2)] * 2
        o = K.ozet(son)["15"]["tip"]["ani_alis"]
        self.assertEqual((o["ters"], o["n_puan"]), (20, 22))
        self.assertEqual(o["kontra"], "aday")
        self.assertIn("tersine", o["yorum"])
        az = K.ozet([r(-0.3)] * 5)["15"]["tip"]["ani_alis"]
        self.assertEqual(az["kontra"], "ipucu")   # n küçük: yalnız ipucu


def _anl(h, al, sa):
    out = []
    for i, (k, tl) in enumerate(al, 1):
        out.append({"hisse": h, "gun": "2026-11-02", "taraf": "alici", "sira": i, "kurum": k, "net_tl": tl, "net_lot": tl / 10})
    for i, (k, tl) in enumerate(sa, 1):
        out.append({"hisse": h, "gun": "2026-11-02", "taraf": "satici", "sira": i, "kurum": k, "net_tl": tl, "net_lot": tl / 10})
    return out


class StratejiC(unittest.TestCase):
    def setUp(self):
        self.anl = (_anl("AAA", [("MLB", 50), ("VUR", 40)], [("GRM", -10)]) +       # +%6, vurguncu 2. alıcı
                    _anl("BBB", [("XX", 10)], [("YY", -100), ("ZZ", -50)]) +        # skor −14
                    _anl("CCC", [("XX", 10)], [("YY", -80)]) +                      # taban, elenir
                    _anl("DDD", [("VUR", 10)], [("YY", -12)]))                      # +%10 tavan, vurguncu 1. alıcı
        self.oz = [{"hisse": "AAA", "gun": "2026-11-02", "son_fiyat": 10.0, "degisim": 6.0, "hacim_tl": 1000},
                   {"hisse": "BBB", "gun": "2026-11-02", "son_fiyat": 20.0, "degisim": -2.0, "hacim_tl": 1000},
                   {"hisse": "CCC", "gun": "2026-11-02", "son_fiyat": 5.0, "degisim": -9.9, "hacim_tl": 1000},
                   {"hisse": "DDD", "gun": "2026-11-02", "son_fiyat": 30.0, "degisim": 10.0, "hacim_tl": 1000}]

    def test_veri_yok(self):
        t, el, d = S.kontra_tetik(self.anl, self.oz, vurg=None)
        self.assertEqual(d, {"S6": "veri yok"})
        self.assertEqual(t["S6"], [])
        self.assertEqual([x["h"] for x in t["S7"]], ["BBB"])
        self.assertEqual(t["S7"][0]["sk"], -14.0)
        self.assertEqual([(x["h"], x["k"]) for x in el], [("CCC", "S7")])
        k = {"tetik": {"S1": [], "S2": [], "S3": [], **t}, "liste": [], "elenen": el, "liste_k": S.liste_k(t),
             "kontra_durum": d}
        m = S.tg_metin(k)
        # 17.11 T3-3 (T2_C #14/#15): S6/S7 GÖLGEDE -> Telegram satırına girmez; üretim + arşiv (liste_k) sürer
        self.assertNotIn("S6 kısa tutuş tersi", m)
        self.assertNotIn("S7 ters Top-5", m)
        self.assertEqual([x["h"] for x in k["liste_k"]["S7"]], ["BBB"])
        self.assertTrue(m.endswith(S.NOT))

    def test_vurguncu(self):
        t, _, d = S.kontra_tetik(self.anl, self.oz, vurg=lambda h, k: k == "VUR")
        self.assertEqual(d, {})
        self.assertEqual([(x["h"], x.get("tv")) for x in t["S6"]], [("AAA", None), ("DDD", 1)])
        self.assertEqual(S.liste_k(t)["S6"][0], {"h": "DDD", "k": ["VUR"], "tv": 1})

    def test_doldur_ve_karne(self):
        with tempfile.TemporaryDirectory() as td:
            t = Path(td)
            eski = S.ARSIV, S.ANLIK, S.PANO, S.KARNE_ARSIV
            S.ARSIV, S.ANLIK, S.PANO, S.KARNE_ARSIV = t / "ars", t / "anlik", t / "pano", t / "karne"
            S._FC.clear()
            try:
                _yaz(S.ANLIK / "2026-11-02/fiyat_1dk.json", {"f": {"AAA": {"18:00": 10.0}, "BBB": {"18:00": 20.0}}})
                _yaz(S.ANLIK / "2026-11-03/fiyat_1dk.json", {"f": {"AAA": {"09:56": 10.5, "12:00": 10.2, "18:00": 9.975},
                                                                  "BBB": {"09:56": 20.2, "18:00": 20.0}}})
                tet, _, _ = S.kontra_tetik(self.anl, self.oz, vurg=lambda h, k: k == "VUR")
                k = {"gun": "2026-11-02", "kapanis": True, "tetik": {"S1": [], "S2": [], "S3": [], **tet}}
                _yaz(S.ARSIV / "2026-11-02.json", k)
                S.sonuclari_doldur("10:00", "2026-11-05")
                s = json.loads((S.ARSIV / "2026-11-02.json").read_text(encoding="utf-8"))["sonuc"]
                kr = S.karne("2026-11-05")
            finally:
                S.ARSIV, S.ANLIK, S.PANO, S.KARNE_ARSIV = eski
                S._FC.clear()
        self.assertEqual(s["S6"]["AAA"]["r"], -5.0)       # 10,5 → 9,975
        self.assertEqual(s["S6"]["AAA"]["gap"], 5.0)      # 10,5 / 10
        self.assertEqual(s["S6"]["DDD"], {"gun": "2026-11-03", "yok": 1})
        self.assertEqual(s["S7"]["BBB"]["r"], 1.0)        # 20,2 / 20
        self.assertEqual((kr["S6"]["a"], kr["S6"]["b"], kr["S6"]["gap"]), (1, 1, [1, 1]))
        self.assertEqual((kr["S7"]["a"], kr["S7"]["b"]), (1, 1))
        self.assertEqual(kr["S1"]["n"], 0)


if __name__ == "__main__":
    unittest.main()
