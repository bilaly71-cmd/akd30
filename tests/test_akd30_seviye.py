"""AKD30 teknik seviye eki: pivot, sağlık süzgeci, mesafe/ref kuralları, gerçek csv smoke."""
import sys
import unittest
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import akd30_seviye as S  # noqa: E402


def _df(close, spread=1.0):
    return pd.DataFrame({"tarih": pd.date_range("2026-01-01", periods=len(close)).strftime("%Y-%m-%d"),
                         "acilis": close, "yuksek": [c + spread for c in close], "dusuk": [c - spread for c in close],
                         "kapanis": close})


def _dalga():
    # 100 etrafında salınım: tepe ~110, dip ~90
    import math
    return [100 + 10 * math.sin(i / 4) for i in range(70)]


class Seviye(unittest.TestCase):
    def test_pivot_bulma(self):
        c = [100.0] * 30
        c[15] = 120.0  # belirgin tepe
        c[22] = 80.0   # belirgin dip
        sev = S.seviyeler(_df(c, 0.5))
        self.assertTrue(any(abs(v - 120.5) < 0.01 for v in sev["d"]))
        self.assertTrue(any(abs(v - 79.5) < 0.01 for v in sev["s"]))

    def test_saglik_sahte_sabit_seri(self):
        self.assertFalse(S.saglik(_df([50.0] * 70, 0.0)))
        self.assertTrue(S.saglik(_df(_dalga())))

    def test_saglik_ani_sicrama(self):
        c = _dalga()
        c[40] = c[39] * 1.3
        self.assertFalse(S.saglik(_df(c)))

    def test_uzak_seviye_eklenmez(self):
        self.assertEqual(S.yakin(100.0, {"d": [103.0], "s": [96.0]}), "")

    def test_yakin_metin(self):
        m = S.yakin(260.0, {"d": [262.1, 290.0], "s": [256.4, 200.0]})
        self.assertEqual(m, " · yakın direnç 262,1 (+%0,8) · destek 256,4 (-%1,4)")

    def test_tek_taraf(self):
        self.assertEqual(S.yakin(100.0, {"d": [101.0], "s": []}), " · yakın direnç 101,0 (+%1,0)")

    def test_ref_asildi_sessiz(self):
        # direnç 101 iken ref 102 -> direnç tarafı sessiz; destek 101 > ref 100.5 -> destek sessiz
        self.assertEqual(S.yakin(102.0, {"d": [101.0], "s": []}), "")
        self.assertEqual(S.yakin(100.5, {"d": [], "s": [101.0]}), "")

    def test_bos_ve_hata(self):
        self.assertEqual(S.yakin(None, {"d": [1]}), "")
        self.assertEqual(S.yakin(100.0, None), "")
        self.assertEqual(S.ek("YOKHISSE", 10.0, "2000-01-01"), "")   # bayat -> boş

    def test_gercek_csv_smoke(self):
        if not S.CSV.exists():
            self.skipTest("csv yok")
        o = S.yukle(kuvvet=True)
        for h in ("THYAO", "ASELS"):
            self.assertIn(h, o["sev"])
            sev = o["sev"][h]
            self.assertTrue(sev["d"] and sev["s"])
        self.assertIsInstance(S.ek("THYAO", 265.0, o["son"]), str)
        # ikinci çağrı önbellekten (aynı nesne)
        self.assertIs(S.yukle(), o)


if __name__ == "__main__":
    unittest.main()
