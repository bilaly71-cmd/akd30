"""akd30_kanit: look-ahead yok (giriş T+1 kapanışı), maliyet yönden sonra, FDR, büzülme, skor eşdeğerliği."""
import sys
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

AKD = Path(__file__).resolve().parents[1]
KOK = Path("C:/dev/takas-analiz")
sys.path.insert(0, str(KOK))
sys.path.insert(0, str(AKD / "araclar"))

import akd30_kanit as K  # noqa: E402


def _sentetik(gun=320, tohum=7):
    """10 hisse. 'BIL' (hisse 0-4) alımından sonraki gün (T→T+1 kapanış) +%5: bu bilgiyle T+1 kapanışında girilemez.
    'ONC' (hisse 5-9) alımından sonra T+1→T+2 kapanış +%5: girilebilir, yakalanmalı. 5 dolgu kurum rastgele."""
    rng = np.random.default_rng(tohum)
    tarih = pd.bdate_range("2024-01-01", periods=gun)
    hisse = [f"H{i}" for i in range(10)]
    r = rng.normal(0, 0.004, (gun, 10))
    satir = []
    son = [-10] * 10   # aynı hissede olaylar arası ≥4 gün (etkiler birbirine karışmasın)
    for t in range(gun - 3):
        for j, h in enumerate(hisse):
            kur = {f"K{i}": rng.normal(0, 0.006) for i in range(5)}
            if t - son[j] >= 4 and rng.random() < 0.15:
                son[j] = t
                ana = "BIL" if j < 5 else "ONC"
                kur[ana] = 0.10
                if ana == "BIL":
                    r[t + 1, j] += 0.05
                else:
                    r[t + 2, j] += 0.05
            hv = 1e7
            for k, o in kur.items():
                net_tl = o * hv
                satir.append([tarih[t], h, k, net_tl / 10, 10.0, 2 * hv / len(kur) / 10, 2 * hv / len(kur)])
    a = pd.DataFrame(satir, columns=["tarih", "hisse", "kurum", "net_lot", "maliyet", "islem_lot", "islem_tl"])
    P = pd.DataFrame(100 * np.cumprod(1 + r, axis=0), index=tarih, columns=hisse)
    B = pd.Series(1.0, index=tarih)
    return K.akd_hazirla(a), P, B


class Istatistik(unittest.TestCase):
    def test_bh_bilinen(self):
        p = [0.01, 0.04, 0.03, 0.20, np.nan]
        q = K.bh(p)
        # sıralı p: .01,.03,.04,.20 (m=4) → .04,.0533,.0533,.20
        np.testing.assert_allclose(q[:4], [0.04, 0.05333, 0.05333, 0.20], atol=1e-4)
        self.assertTrue(np.isnan(q[4]))

    def test_bh_bos_hipotez(self):
        rng = np.random.default_rng(1)
        q = K.bh(rng.uniform(size=2000))
        self.assertLessEqual(int((q < 0.10).sum()), 5)   # sıfır hipotezde neredeyse hiç keşif yok
        self.assertTrue(np.all(q >= 0) and np.all(q <= 1))

    def test_nw_ortusme_se_buyutur(self):
        rng = np.random.default_rng(2)
        e = rng.normal(0, 1, 3000)
        x = pd.Series(e).rolling(20).sum().dropna().values   # 20 günlük örtüşen toplam
        self.assertGreater(K.nw(x, 19)["se"], 2 * K.nw(x, 0)["se"])

    def test_buzulme(self):
        m = np.array([0.02, 0.02, -0.01, 0.0, 0.005])
        se = np.array([0.001, 0.01, 0.002, 0.002, 0.002])
        post, tau = K.buzulme(m, se, np.ones(5, bool))
        self.assertGreater(tau, 0)
        self.assertGreater(abs(post[0]), abs(post[1]) * 1.5)   # aynı ortalama; gürültülü (az örnek) grup 0'a çekilir
        self.assertLess(abs(post[1]), abs(m[1]))
        w = K.agirlik_hesap(post, tau)
        self.assertTrue(np.all((w >= 0) & (w <= 2)))
        self.assertLess(abs(w[1] - 1), abs(w[0] - 1))
        np.testing.assert_allclose(K.agirlik_hesap(post, 0.0), 1.0)   # dağılım yoksa hepsi nötr


class LookAhead(unittest.TestCase):
    def test_ileri_getiri_giris_t1_kapanis(self):
        idx = pd.bdate_range("2025-01-01", periods=6)
        B = pd.Series(1.0, index=idx)
        # T=idx[0]: giriş idx[1] kapanışı (11), çıkış idx[2] (12); T→T+1 hareketi (10→11) dışarıda
        P2 = pd.DataFrame({"A": [10, 11, 12, 13, 14, 15.0]}, index=idx)
        F2 = K.ileri_getiri(P2, B, 1, gecikme=1, maliyet=0.002)
        self.assertAlmostEqual(F2.loc[idx[0], "A"], 12 / 11 - 1 - 0.002)
        self.assertTrue(np.isnan(F2.loc[idx[-1], "A"]))

    def test_sermaye_sicramasi_dislanir(self):
        idx = pd.bdate_range("2025-01-01", periods=6)
        P = pd.DataFrame({"A": [10, 10, 10, 20, 20, 20.0]}, index=idx)   # idx[3]'te +%100 (bedelsiz vb.)
        F = K.ileri_getiri(P, pd.Series(1.0, index=idx), 2, gecikme=1, maliyet=0)
        self.assertTrue(np.isnan(F.loc[idx[0], "A"]))   # pencere idx[2..3] sıçramayı içerir
        self.assertAlmostEqual(F.loc[idx[2], "A"], 0.0)  # giriş idx[3] sonrası temiz

    def test_takas_giris_s_arti_1(self):
        idx = pd.bdate_range("2025-01-01", periods=8)
        P = pd.DataFrame({"A": np.arange(1, 9, dtype=float)}, index=idx)
        F = K.takas_giris_ileri(P, pd.Series(1.0, index=idx), pd.DatetimeIndex([idx[2]]), 2)
        self.assertAlmostEqual(F.loc[idx[2], "A"], P.A.iloc[5] / P.A.iloc[3] - 1 - K.MALIYET)

    def test_karne_uctan_uca(self):
        a, P, B = _sentetik()
        o = K.karne(yaz=False, a=a, P=P, B=B)
        bil, onc = o["kurum"]["BIL"], o["kurum"]["ONC"]
        # BIL'in bilgisi giriş kapanışından önce fiyatlanıyor → maliyet sonrası kazanç yok
        self.assertLess(bil["ort_1g"], 0.3)
        # ONC'nin bilgisi girişten sonra → yakalanır
        self.assertGreater(onc["ort_1g"], 3.0)
        self.assertLess(onc["q_1g"], 0.01)
        self.assertGreater(onc["agirlik"], bil["agirlik"])
        for k in ("K0", "K1", "K2"):
            self.assertLess(abs(o["kurum"][k]["ort_5g"] or 0), 1.0)
        self.assertIn("sinama", o["ozet"])

    def test_maliyet_yonden_sonra(self):
        a, P, B = _sentetik(gun=120, tohum=3)
        ev = K.olay_getirileri(K.olaylar(a, 0.05), P, B)
        F = K.ileri_getiri(P, B, 1, maliyet=0.0)
        r = ev.dropna(subset=["r1"]).iloc[0]
        ham = F.loc[r.tarih, r.hisse]
        self.assertAlmostEqual(r.r1, ham * r.yon - K.MALIYET)


class Skor(unittest.TestCase):
    def test_duz_skor_alarm_ile_ayni(self):
        try:
            import akd30_alarm as AL
        except Exception as e:  # noqa: BLE001
            self.skipTest(f"akd30_alarm içe aktarılamadı: {e}")
        a, _, _ = _sentetik(gun=40, tohum=5)
        sk = K.skorlar(a)
        for (t, h), g in list(a.groupby(["tarih", "hisse"]))[:30]:
            sat = [[r.kurum, r.net_lot, r.net_tl] for r in g.itertuples()]
            ref = AL.skor(sat, g.hv.iloc[0])[0]
            self.assertAlmostEqual(round(sk.loc[(t, h), "duz"], 1), ref, places=1)
            self.assertAlmostEqual(sk.loc[(t, h), "agr"], sk.loc[(t, h), "duz"])   # ağırlık yok → aynı

    def test_ucgen_penceresi_arifeyi_bilir(self):
        from takas_radar.takvim import Takvim
        pi = pd.DatetimeIndex([d for d in pd.bdate_range("2026-03-02", "2026-04-10") if d != pd.Timestamp("2026-03-20")])
        tk = Takvim(pi)
        g = lambda a, b: [d.strftime("%d.%m") for d in K.pencere_islem_gunleri(tk, pi, pd.Timestamp(a), pd.Timestamp(b))]  # noqa: E731
        self.assertEqual(g("2026-03-06", "2026-03-13"), ["05.03", "06.03", "09.03", "10.03", "11.03"])      # olağan hafta: her gün − 2
        self.assertEqual(g("2026-03-13", "2026-03-19"), ["12.03", "13.03", "16.03"])                        # bayram haftası: arife takassız
        self.assertEqual(g("2026-03-19", "2026-03-27"), ["17.03", "18.03", "19.03", "23.03", "24.03", "25.03"])

    def test_haftalik_akd_eksik_gun_dislanir(self):
        a, _, _ = _sentetik(gun=20, tohum=9)
        gunler = sorted(a.tarih.unique())[:5]
        b = a[~((a.hisse == "H0") & (a.tarih == gunler[2]))]
        s = K.haftalik_akd_skor(b, gunler)
        self.assertNotIn("H0", s.index)
        self.assertIn("H1", s.index)


class Haftalik(unittest.TestCase):
    """23.12.2026: karne 03.11'de kalmıştı (kimse çağırmıyordu). aksam.cmd her akşam --haftalik ile çağırır."""

    def _dosya(self, metin):
        import tempfile
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        p = Path(d.name) / "kurum_karne.json"
        if metin is not None:
            p.write_text(metin, encoding="utf-8")
        eski = K.CIKTI
        K.CIKTI = p
        self.addCleanup(setattr, K, "CIKTI", eski)
        return p

    def test_tazelik_icerikteki_gune_bakar_dosya_saatine_degil(self):
        import datetime as dt
        self._dosya('{"tarih": "2026-12-16"}')                                   # dosya şimdi yazıldı ama içi eski
        self.assertEqual(K.karne_taze(dt.date(2026, 12, 22)), "2026-12-16")      # 6 gün
        self.assertIsNone(K.karne_taze(dt.date(2026, 12, 23)))                   # 7 gün: yeniden üret

    def test_yok_ya_da_bozuk_dosya_bayat_sayilir(self):
        for m in (None, "{", "{}", '{"tarih": null}', "[]"):
            self._dosya(m)
            self.assertIsNone(K.karne_taze())

    def test_taze_karne_yeniden_uretilmez_bayatsa_uretilir(self):
        import datetime as dt
        import tempfile
        cagri = []
        ozet = {"Z": 0.02, "olay": 1, "kurum_sayisi": 1, "kurum_hisse": 0, "q_lt_010": {}, "stil_say": {}, "sinama": {}}
        eski_k, eski_r = K.karne, K.RAPOR
        K.karne = lambda **k: cagri.append(k) or {"ozet": ozet}
        with tempfile.TemporaryDirectory() as d:
            K.RAPOR = Path(d) / "rapor.json"
            try:
                self._dosya('{"tarih": "%s"}' % dt.date.today())
                self.assertEqual(K.main(["karne", "--haftalik"]), 0)
                self.assertEqual(cagri, [])
                self.assertFalse(K.RAPOR.exists())
                self._dosya('{"tarih": "2026-11-03"}')
                self.assertEqual(K.main(["karne", "--haftalik"]), 0)
                self.assertEqual(cagri, [{"yaz": True, "birlesik": True}])
            finally:
                K.karne, K.RAPOR = eski_k, eski_r


if __name__ == "__main__":
    unittest.main()
