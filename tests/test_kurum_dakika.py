"""kurum_dakika: site dosyası (4 kurum + günün büyük oyuncuları x, hizalı) ve canlı fark kodlaması (08.11.2026)."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import kurum_dakika as K  # noqa: E402


def kur(kok: Path, gun: str):
    s = kok / "data/raw/anlik" / gun / "seri"
    s.mkdir(parents=True)
    # 3 kayıt; AAA 2. kayıtta yok (hizalama), ZZZ büyük oyuncu (≥1 mn), KKK küçük (<1 mn)
    kay = {
        "1000": {"AAA": [["MLB", 10, 1_000_000], ["ZZZ", 5, 2_000_000], ["KKK", 1, 10_000]], "BBB": [["MLB", 1, 5_000]]},
        "1001": {"BBB": [["MLB", 2, 9_000]]},
        "1003": {"AAA": [["MLB", 20, 3_000_000], ["ZZZ", 9, -4_000_000]], "BBB": [["MLB", 3, 12_000], ["ZZZ", 1, 1_500_000]]},
    }
    for k, v in kay.items():
        (s / f"{k}.json").write_text(json.dumps(v), encoding="utf-8")
    (s.parent / "fiyat_1dk.json").write_text(json.dumps({"f": {"AAA": {"10:00": 5.0}}, "onceki": {"AAA": 4.9}}), encoding="utf-8")


class T(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.eski = K.KOK
        K.KOK = Path(self.td.name)
        kur(K.KOK, "2026-01-02")

    def tearDown(self):
        K.KOK = self.eski
        self.td.cleanup()

    def test_site_ek_oyuncu_hizali(self):
        r = K.gun_isle("2026-01-02")
        s = K.site_dosyasi(r, lot=False)
        a = s["h"]["AAA"]
        self.assertEqual(a["MLB"]["t"], [1000, 1000, 3000])       # AAA 10:01'de yok → genel eksene hizalı, son bilinen
        self.assertEqual(a["p"], [5.0, None, None])
        self.assertEqual(a["x"], {"ZZZ": [2000, 2000, -4000]})    # KKK < 1 mn: oyuncu değil
        self.assertNotIn("l", a["MLB"])
        b = s["h"]["BBB"]
        self.assertEqual(b["x"]["ZZZ"], [0, 0, 1500])             # sonradan gelen kurum başta 0
        self.assertEqual(s["bosluk"], [["10:01", "10:03"]])
        self.assertIn("ZZZ", s["adlar"])

    def test_canli_fark_ve_ayni_icerik(self):
        m1 = K.canli_tur("2026-01-02", gonder=False)
        self.assertIn("yollanmadı", m1)
        d = json.loads((K.KOK / "data/raw/akd30_pano/kurum_canli.json").read_text(encoding="utf-8"))
        self.assertEqual(d["fark"], 1)
        self.assertEqual(d["h"]["BBB"]["MLB"]["t"], [5, 4, 3])    # 5, 9, 12 bin → fark
        (K.KOK / "data/raw/akd30_pano/kurum_canli.iz").write_text(
            __import__("hashlib").sha1((K.KOK / "data/raw/akd30_pano/kurum_canli.json").read_bytes()).hexdigest(), encoding="utf-8")
        self.assertIn("aynı", K.canli_tur("2026-01-02", gonder=False))


    def test_hacim_hizali_ve_fark(self):
        self.assertNotIn("v", K.site_dosyasi(K.gun_isle("2026-01-02"), lot=False, hacim=True)["h"]["AAA"])   # hacim klasörü yok → alan yok
        hd = K.KOK / "data/raw/anlik/2026-01-02/seri_hacim"
        hd.mkdir()
        for k, v in {"1000": {"AAA": 5_000_000}, "1003": {"AAA": 9_000_400, "BBB": 70_000}}.items():       # 10:01 dosyası eksik
            (hd / f"{k}.json").write_text(json.dumps(v), encoding="utf-8")
        r = K.gun_isle("2026-01-02")
        s = K.site_dosyasi(r, lot=False, hacim=True)
        self.assertEqual(s["h"]["AAA"]["v"], [5000, 5000, 9000])
        self.assertEqual(s["h"]["BBB"]["v"], [0, 0, 70])
        self.assertNotIn("v", K.site_dosyasi(r)["h"]["AAA"])                # arşiv dosyası büyümez
        K.canli_tur("2026-01-02", gonder=False)
        d = json.loads((K.KOK / "data/raw/akd30_pano/kurum_canli.json").read_text(encoding="utf-8"))
        self.assertEqual(d["h"]["AAA"]["v"], [5000, 0, 4000])

    def test_kuyruk_ve_imza(self):
        r = K.gun_isle("2026-01-02")
        s = K.site_dosyasi(r, lot=False, alarmlar=[{"an": "10:03", "hisse": "AAA", "tip": "x"}, {"an": "10:00", "hisse": "BBB", "tip": "y"}])
        s["imza"] = K.imza(s)
        self.assertEqual([a[0] for a in s["alarm"]], ["10:00", "10:03"])   # saat sırası (sayfa birleştirmesi buna dayanır)
        q = K.kuyruk(s, n=2)
        self.assertEqual((q["i0"], q["onc"], q["t"]), (1, "10:00", ["10:01", "10:03"]))
        self.assertEqual(q["h"]["AAA"]["MLB"]["t"], [1000, 3000])          # kümülatif, fark kodsuz
        self.assertEqual(q["h"]["AAA"]["x"]["ZZZ"], [2000, -4000])
        self.assertEqual([a[0] for a in q["alarm"]], ["10:03"])
        s2 = dict(s, h={k: dict(v, x={}) for k, v in s["h"].items()})
        self.assertNotEqual(K.imza(s2), s["imza"])                         # ek oyuncu değişirse tam dosya


if __name__ == "__main__":
    unittest.main()


def test_ak_her_hissede_sabit_kurum_ve_sonda():
    """23.12: Ak eskiden yalnız hissenin ilk 3 oyuncusuysa geliyordu; sabit kuruma geçince x'te ikinci kez yazılmaz, renk sırası bozulmaz."""
    assert list(K.KURUM)[:4] == ["MLB", "YKR", "GRM", "IYM"] and list(K.KURUM)[-1] == "AKM"
