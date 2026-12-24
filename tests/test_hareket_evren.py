"""araclar/hareket_evren.py: site listesi fiyat dosyasının gerisinde kalınca "hareket edenler" bir gün eski yazılıyordu (23.12.2026)."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import hareket_evren as H  # noqa: E402

BAS = "tarih,hisse,acilis,yuksek,dusuk,kapanis,hacim_tl\n"


def dosya(satirlar):
    p = Path(tempfile.mkdtemp()) / "evren.csv"
    p.write_text(BAS + "".join(f"{t},{k},1,1,1,{c},5\n" for t, k, c in satirlar), encoding="utf-8")
    return p


class Ilerlet(unittest.TestCase):
    LISTE = [{"k": "AAA", "t": "2026-12-22", "g1": 3.0, "c": 10.0}, {"k": "BBB", "t": "2026-12-22", "g1": -1.0, "c": 20.0},
             {"k": "KAP", "t": "2026-12-21", "g1": None, "c": 5.0}]
    GUN = [("2026-12-22", "AAA", 10), ("2026-12-22", "BBB", 20), ("2026-12-21", "KAP", 5)]

    def test_bir_gun_ileri(self):
        l, gun = H.ilerlet(self.LISTE, dosya(self.GUN + [("2026-12-23", "AAA", 11), ("2026-12-23", "BBB", 19)]))
        self.assertEqual(gun, "2026-12-23")
        self.assertEqual([(x["k"], x["t"], x["g1"]) for x in l[:2]], [("AAA", "2026-12-23", 10.0), ("BBB", "2026-12-23", -5.0)])
        self.assertIsNone(l[2]["g1"])                       # işleme kapalı hisse eski değişimiyle listeye giremez
        self.assertEqual([x["k"] for x in l], ["AAA", "BBB", "KAP"])

    def test_ayni_gun_dokunmaz(self):
        l, gun = H.ilerlet(self.LISTE, dosya(self.GUN))
        self.assertIsNone(gun)
        self.assertIs(l, self.LISTE)

    def test_kismi_gun_sayilmaz(self):
        """Fiyat adımı dosyaya yalnız topladığı birkaç hissenin bugününü ekleyebiliyor (18.11.2026: 627'den 3)."""
        coklu = self.GUN + [("2026-12-22", f"H{i}", 1) for i in range(8)]
        self.assertIsNone(H.ilerlet(self.LISTE, dosya(coklu + [("2026-12-23", "AAA", 11)]))[1])

    def test_dosya_yoksa(self):
        self.assertIsNone(H.ilerlet(self.LISTE, Path("yok.csv"))[1])

    def test_yarim_yukari(self):
        self.assertEqual((H.yuvarla(0.125), H.yuvarla(-0.125), H.yuvarla(2.675001)), (0.13, -0.12, 2.68))


if __name__ == "__main__":
    unittest.main()
