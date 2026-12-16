"""B15S puanlayıcı (araclar/olcu_b15s.py) kart AKD30-B15S-SAVUNMA-1712 tanımına birebir; YALNIZ sentetik veri."""
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

ARACLAR = Path(__file__).resolve().parents[1] / "araclar"
sys.path.insert(0, str(ARACLAR))

import karne_olcu as KO  # noqa: E402
import olcu_b15 as B  # noqa: E402
import olcu_b15s as BS  # noqa: E402
import onkayit as OK  # noqa: E402

S = KO.sozlesme()
SAB = KO.kitap_sabitleri()
KART = OK.kart_oku(BS.KART)


def _is_gunleri(bas: str, n: int) -> list[str]:
    out, d = [], date.fromisoformat(bas)
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


SATIR = [["AAA", 1000, None, 1200, 120000], ["BBB", -1000, None, 1200, 120000], ["MLB", 0, None, 100, 10000]]
HS = ("THYAO", "ASELS")          # THYAO: baskın alıcı AAA dokunuşa giderken alıyor (S) · ASELS: satıyor (Ç)


def _gun_fiyat(i: int) -> dict:
    cik = round(100.25 + 0.05 * (i % 5), 2)
    yol = {"09:56": 101.0, "10:10": 100.6, "10:30": 100.2, "10:31": 100.25, "18:00": 100.0}
    return {"THYAO": dict(yol, **{"11:31": cik}), "ASELS": dict(yol, **{"11:31": 100.25}),
            "XU030": {"09:56": 1e4, "18:00": 1e4}}


def _seri_varsayilan() -> dict:
    return {599: {"THYAO": [["AAA", 0, 0]], "ASELS": [["AAA", 0, 0]]},
            629: {"THYAO": [["AAA", 500, 50000], ["BBB", -500, -50000]],
                  "ASELS": [["AAA", -500, -50000], ["BBB", 500, 50000]]}}


class Sahte(BS.Veri):
    def __init__(self, n_T: int, seri=None, hacim=None, ikinci=None):
        self.gunler = _is_gunleri("2026-12-03", 10) + _is_gunleri("2026-12-17", n_T)
        assert self.gunler[10] == "2026-12-17"
        self.akd = {hs: {g: SATIR for g in self.gunler} for hs in HS}
        self.fk, self.cekildi, self.tak = {}, None, {}
        dz = {hs: {"10:00": 100.0, "18:00": 100.0} for hs in HS}
        self.F = {g: dict(dz, XU030={"10:00": 1e4, "18:00": 1e4}) for g in self.gunler[:10]}
        for i, g in enumerate(self.gunler[10:]):
            self.F[g] = _gun_fiyat(i)
        self._seri = {g: (seri if seri is not None else _seri_varsayilan()) for g in self.gunler[10:]}
        self._hacim = {g: (hacim or {}) for g in self.gunler[10:]}
        self._ikinci = ikinci

    def fiyat(self, g):
        return self.F.get(g, {})

    def hacim(self, T, hs, m):
        return 1e6

    def seri_son(self, T, t, klasor, hs):
        d = (self._seri if klasor == "seri" else self._hacim).get(T) or {}
        et = sorted(e for e in d if e <= t and hs in d[e])
        return (et[-1], d[et[-1]][hs]) if et else (None, None)

    def ikinci_alici(self, T, hs):
        return self._ikinci


def test_kart_ve_sabitler():
    assert KART["baslangic"] == BS.BASLANGIC and KART["bakislar"] == [20, 40, 60, 80]
    assert KART["aile_deneme"] == 57 and abs(OK.etkin_kapi(KART) - 2.844) < 1e-3
    assert (BS.ACIK, BS.PAY_DK, BS.PEN_DK, BS.YAS_DK, BS.WELCH_ESIK) == (595, 1, 30, 5, 1.96)
    s = KART["olay_tanimi"]["siniflama"]
    assert "u = m − 1" in s and "b = m − 31" in s


def test_N_at_etiket_bayatlik_ve_yokluk():
    V = Sahte(1, seri={600: {"THYAO": [["AAA", 10, 1000]]}, 610: {"THYAO": [["BBB", 5, 500]]}, 611: {"ASELS": []}})
    T = "2026-12-17"
    assert BS.N_at(V, T, "THYAO", "AAA", 594) == (0.0, 0.0)          # seans öncesi
    assert BS.N_at(V, T, "THYAO", "AAA", 596) == (None, None)        # ≤ t etiket yok (600 > 596)
    assert BS.N_at(V, T, "THYAO", "AAA", 605) == (10.0, 1000.0)      # yaş 5: geçerli
    assert BS.N_at(V, T, "THYAO", "AAA", 606) == (None, None)        # yaş 6: bayat
    assert BS.N_at(V, T, "THYAO", "AAA", 612) == (0.0, 0.0)          # 611'de THYAO yok (çekim hatası) → 610; kurum yok → 0
    assert BS.N_at(V, T, "THYAO", "AAA", 616) == (None, None)        # THYAO'lu son dosya 610: yaş 6 → bayat


def test_sinif_ileriye_bakmaz_ve_siniflar():
    T = "2026-12-17"
    # m = 630: u = 629, b = 599. 630 etiketindeki büyük alım SAYILMAZ (dokunuş dakikası).
    V = Sahte(1, seri={599: {"THYAO": [["AAA", 0, 0]]}, 629: {"THYAO": [["AAA", -100, -10000]]},
                       630: {"THYAO": [["AAA", 99999, 9999900]]}})
    assert BS.sinif(V, T, "THYAO", "AAA", 630)["sinif"] == "C"
    V = Sahte(1, seri={599: {"THYAO": [["AAA", 40, 4000]]}, 629: {"THYAO": [["AAA", 40, 4000]]}})
    assert BS.sinif(V, T, "THYAO", "AAA", 630)["sinif"] == "P"
    V = Sahte(1, seri={605: {"THYAO": [["AAA", 7, 700]]}})        # m = 610: b = 579 < 09:55 → N(b) = 0
    r = BS.sinif(V, T, "THYAO", "AAA", 610)
    assert (r["sinif"], r["D"], r["D_tl"], r["Nu"]) == ("S", 7.0, 700.0, 7.0)
    V = Sahte(1, seri={590: {}, 629: {"THYAO": [["AAA", 5, 500]]}})  # b = 599 için ≤ 599 son etiket 590 → yaş 9 → B
    assert BS.sinif(V, T, "THYAO", "AAA", 630)["sinif"] == "B"
    assert BS.sinif(V, T, "THYAO", None, 630)["sinif"] == "B"


def test_doz_payi():
    V = Sahte(1, hacim={599: {"THYAO": 1e6}, 629: {"THYAO": 1.5e6}})
    o = {"gun": "2026-12-17", "hs": "THYAO", "m": 630, "D_tl": 50000.0}
    assert BS.doz_payi(V, o) == pytest.approx(0.1)
    assert BS.doz_payi(Sahte(1), o) is None                          # seri_hacim yok


@pytest.mark.parametrize("fark,wt,bek", [
    (None, None, "ayrım belirsiz (Welch t yok)"),
    (-1.0, 5.0, "AKD şartı ayırmıyor"),
    (0.0, -0.1, "AKD şartı ayırmıyor"),
    (-1.0, None, "ayrım belirsiz (Welch t yok)"),
    (3.0, 1.96, "AKD ayırıyor"),
    (3.0, 1.95, "ayrım belirsiz: savunma"),
    (3.0, None, "ayrım belirsiz (Welch t yok)"),
])
def test_yorum_kurali(fark, wt, bek):
    assert BS.yorum(fark, wt).startswith(bek)


def test_welch():
    assert BS.welch([1.0], [0.0, 1.0]) is None
    assert BS.welch([1.0, 3.0], [0.0, 0.0, 0.0]) == pytest.approx(2.0 / (2.0 / 2) ** 0.5)


def test_sayim_siniflar_ve_bakis_oncesi_getiri_yok(monkeypatch):
    monkeypatch.setattr(B, "puanla_olay", lambda *a, **k: (_ for _ in ()).throw(AssertionError("getiri hesaplandı")))
    o = BS.kos(Sahte(19), SAB, S, KART)
    assert o["sinif"] == {"S": 19, "C": 19, "P": 0, "B": 0} and o["sinif_gun"]["S"] == 19
    assert o["bakis"] is None and "rapor" not in o and o["durum"].startswith("SAYIM")
    o = BS.kos(Sahte(25), SAB, S, KART, dokunusa_kadar=True)
    assert "rapor" not in o and o["derinlik"] == "dokunuşa kadar"
    o = BS.kos(Sahte(25), SAB, S, KART, sayim_zorla=True)
    assert "rapor" not in o


def test_bakis_20_birincil_cikis_ve_yorum():
    o = BS.kos(Sahte(22, ikinci="BBB"), SAB, S, KART)
    r = o["rapor"]
    assert o["sinif_gun"]["S"] == 22 and r["bakis"] == 20 and r["birincil"]["gun"] == 20
    bekS = [B.r_bp(100.25, round(100.25 + 0.05 * (i % 5), 2), 1e4, 1e4, S) for i in range(20)]
    bekC = B.r_bp(100.25, 100.25, 1e4, 1e4, S)
    assert r["birincil"]["ort"] == pytest.approx(sum(bekS) / 20)
    assert r["ikincil"]["cikis"]["gun"] == 20 and r["ikincil"]["cikis"]["ort"] == pytest.approx(bekC)
    assert r["hukum"] == "BELİRSİZ"                                    # S olay 20 < 30
    y = r["yorum"]
    assert y["fark_C"] == pytest.approx(sum(bekS) / 20 - bekC) and y["welch_t"] > BS.WELCH_ESIK
    assert y["karar"].startswith("AKD ayırıyor") and y["ortak_gun"] == 20
    assert y["fark_ana"] == pytest.approx(sum(bekS) / 20 - (sum(bekS) / 20 + bekC) / 2)
    s2 = r["ikincil"]["plasebo_s2"]                                    # BBB: THYAO'da satıyor (Ç2), ASELS'te alıyor (S2)
    assert s2["S2"]["gun"] == 20 and s2["fark_C2"] == pytest.approx(-y["fark_C"]) and s2["not"] is None
    assert r["ikincil"]["sayi"] == {"S": 20, "C": 20}
    assert r["otopsi"]["kazanan"]["n"] + r["otopsi"]["kaybeden"]["n"] == 20
