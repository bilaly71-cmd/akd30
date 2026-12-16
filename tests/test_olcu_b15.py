"""O20 (16.12.2026): B15 puanlayıcı (araclar/olcu_b15.py) kart AKD30-B15-MALIYET-1612 tanımına birebir; YALNIZ sentetik veri."""
import re
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

ARACLAR = Path(__file__).resolve().parents[1] / "araclar"
sys.path.insert(0, str(ARACLAR))

import karne_olcu as KO  # noqa: E402
import olcu_b15 as B  # noqa: E402
import onkayit as OK  # noqa: E402

S = KO.sozlesme()
SAB = KO.kitap_sabitleri()
KART = OK.kart_oku(B.KART)


def test_kart_evren_ve_sabitler():
    metin = KART["olay_tanimi"]["evren"]
    kodlar = re.search(r"\):\s*([A-Z ]+)\.", metin).group(1).split()
    assert tuple(kodlar) == B.EVREN and len(set(B.EVREN)) == 30
    assert KART["baslangic"] == B.BASLANGIC and KART["bakislar"] == [20, 40, 60, 80]
    assert abs(OK.etkin_kapi(KART) - 2.831) < 1e-3
    assert (B.BANT, B.PENCERE, B.TABAN, B.UFUK, B.GIR_DK) == (0.003, 10, 0.20, 60, 5)


# ---------------------------------------------------------------- dokunuş (M = 100: bant [99,7 ; 100,3])
@pytest.mark.parametrize("raw,beklenen", [
    ([(596, 101.0), (620, 100.5), (630, 100.2)], (630, None)),                         # yukarıdan ilk bant kapanışı
    ([(596, 100.3), (630, 100.2)], (None, "acilis_bant_ustu_degil")),                  # açılış = üst sınır: üstünde değil
    ([(640, 101.0)], (None, "acilis_bant_ustu_degil")),                                # 10:30 sonrası ilk fiyat: açılış yok
    ([(596, 101.0), (630, 99.5), (640, 100.0)], (None, "alttan_giris")),               # banda değmeden altı, sonra alttan
    ([(596, 101.0), (598, 100.1), (600, 100.0)], (None, "erken_bant")),                # 10:00 öncesi banda girip kalmış
    ([(596, 101.0), (598, 100.1), (605, 101.0), (620, 99.9)], (620, None)),            # erken bant → üste → 10:20 yukarıdan
    ([(596, 101.0), (1018, 101.0), (1019, 100.0)], (None, "dokunus_yok")),             # 16:59 pencere dışı
    ([(596, 101.0), (1018, 99.7)], (1018, None)),                                      # 16:58 alt sınır bant içi
])
def test_dokunus_kart_tanimi(raw, beklenen):
    m, neden, _ = B.dokunus(raw, 100.0)
    assert (m, neden) == beklenen


def test_giris_cikis_tasimasiz():
    raw = [(630, 100.2), (633, 100.25), (650, 100.6), (661, 100.7), (691, 101.0), (692, 105.0)]
    gir, c60, c30 = B.giris_cikis(raw, 630)
    assert gir == (633, 100.25) and c60 == (691, 101.0) and c30 == (661, 100.7)      # m+61 dahil, m+62 değil
    assert B.giris_cikis([(630, 100.2), (636, 100.0)], 630) == (None, None, None)     # m+1 … m+5 boş: m kapanışı taşınmaz
    gir, c60, _ = B.giris_cikis([(630, 100.2), (631, 100.0)], 630)
    assert gir == (631, 100.0) and c60 is None


def test_r_bp_kayma_net_ve_brut():
    r = B.r_bp(100.25, 101.0, 10000.0, 10010.0, S)
    assert r == pytest.approx(((101 / 100.25 - 1) - 0.001) * 1e4 - KO.kayma_bp(100.25, S))
    assert B.r_bp(100.25, 101.0, 10000.0, 10010.0, None) == pytest.approx(((101 / 100.25 - 1) - 0.001) * 1e4)


def test_taban_ve_vwap():
    gl = {"g1": [["AAA", 1000, None, 1200, 120000], ["BBB", -1000, None, 1200, 118800]],
          "g2": [["AAA", -200, None, 600, 60000], ["BBB", 200, None, 600, 59400]]}
    assert B.taban_orani(gl, ["g1", "g2"], "AAA", "alici") == pytest.approx(800 / ((1200 + 1000) / 2 + (600 - 200) / 2))
    assert B.taban_orani(gl, ["g1", "g2"], "BBB", "satici") == pytest.approx(800 / ((1200 + 1000) / 2 + (600 - 200) / 2))
    assert B.taban_orani(gl, ["g1"], "YOK", "alici") is None
    assert B.vwap(gl, ["g1", "g2"]) == pytest.approx((120000 + 118800 + 60000 + 59400) / 3600)


@pytest.mark.parametrize("z,beklenen", [
    ({"gun": 20, "olay": 30, "ort": 5.0, "tG": 2.9, "sdG": 9.0}, "KABUL"),
    ({"gun": 20, "olay": 30, "ort": 5.0, "tG": 2.8, "sdG": 9.0}, "BELİRSİZ"),
    ({"gun": 20, "olay": 30, "ort": -0.1, "tG": -0.1, "sdG": 9.0}, "RED"),
    ({"gun": 20, "olay": 29, "ort": -5.0, "tG": -3.0, "sdG": 9.0}, "BELİRSİZ"),
    ({"gun": 80, "olay": 90, "ort": 1.0, "tG": 0.9, "sdG": 9.0}, "RED"),
    ({"gun": 80, "olay": 90, "ort": 1.0, "tG": 1.1, "sdG": 9.0}, "BELİRSİZ (kapandı)"),
    ({"gun": 20, "olay": 30, "ort": 0.0, "tG": None, "sdG": 0.0}, "BELİRSİZ"),
])
def test_hukum_kart_kurali(z, beklenen):
    assert B.hukum(z, 2.831) == beklenen


# ---------------------------------------------------------------- uçtan uca (sahte veri, gerçek maliyet_hesap)
def _is_gunleri(bas: str, n: int) -> list[str]:
    out, d = [], date.fromisoformat(bas)
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


SATIR = [["AAA", 1000, None, 1200, 120000], ["BBB", -1000, None, 1200, 120000], ["MLB", 0, None, 100, 10000]]


class Sahte(B.Veri):
    def __init__(self, n_T: int, akd=None, tak=None, T_fiyat=None):
        self.gunler = _is_gunleri("2026-12-02", 10) + _is_gunleri("2026-12-16", n_T)
        assert self.gunler[10] == "2026-12-16"
        self.akd = akd if akd is not None else {"THYAO": {g: SATIR for g in self.gunler}}
        self.fk, self.cekildi, self.tak = {}, None, tak or {}
        self.F = {g: {"THYAO": {"10:00": 100.0, "18:00": 100.0}, "XU030": {"10:00": 1e4, "18:00": 1e4}} for g in self.gunler[:10]}
        for i, g in enumerate(self.gunler[10:]):
            cik = round(100.25 + 0.05 * (i % 5), 2)
            self.F[g] = (T_fiyat or {})[g] if g in (T_fiyat or {}) else {
                "THYAO": {"09:56": 101.0, "10:10": 100.6, "10:30": 100.2, "10:31": 100.25, "11:31": cik, "18:00": 100.0},
                "XU030": {"09:56": 1e4, "18:00": 1e4}}

    def fiyat(self, g):
        return self.F.get(g, {})

    def hacim(self, T, hs, m):
        return 1e6


def test_hisse_gun_ana_plasebo_plasebo2():
    V = Sahte(1)
    o, n = B.hisse_gun("2026-12-16", "THYAO", "ana", V, SAB)
    assert n is None and (o["kurum"], o["M"], o["m"], o["gir_dk"], o["cik_dk"]) == ("AAA", 100.0, 630, 631, 691)
    p, n = B.hisse_gun("2026-12-16", "THYAO", "plasebo", V, SAB)
    assert n is None and p["kurum"] == "BBB" and p["M"] == 100.0
    v, n = B.hisse_gun("2026-12-16", "THYAO", "plasebo2", V, SAB)
    assert n is None and v["M"] == pytest.approx(250000 / 2500)
    assert B.hisse_gun("2026-12-16", "ASELS", "ana", V, SAB) == (None, "akd_10_alti")


def test_hisse_gun_elemeler():
    V = Sahte(1, tak={"THYAO": ["2026-12-16"]})
    assert B.hisse_gun("2026-12-16", "THYAO", "ana", V, SAB) == (None, "temettu_sa")
    V = Sahte(1, tak={"THYAO": ["2026-12-02"]})                       # pencere ilk günü hariç: (ilk gün, T]
    assert B.hisse_gun("2026-12-16", "THYAO", "ana", V, SAB)[1] is None
    yarim = [["AAA", 100, None, 1000, 100000], ["BBB", -100, None, 1000, 100000]]   # 100 / 550 = 0,18 < 0,20
    V = Sahte(1, akd={"THYAO": {g: yarim for g in _is_gunleri("2026-12-02", 10)}})
    assert B.hisse_gun("2026-12-16", "THYAO", "ana", V, SAB) == (None, "b17_alti")
    V = Sahte(1, T_fiyat={"2026-12-16": {"THYAO": {"09:56": 101.0, "10:30": 100.2, "10:40": 100.1, "18:00": 100.0},
                                         "XU030": {"09:56": 1e4}}})
    assert B.hisse_gun("2026-12-16", "THYAO", "ana", V, SAB) == (None, "p_gir_yok")
    V = Sahte(1, T_fiyat={"2026-12-16": {"THYAO": {"09:56": 115.0, "10:30": 100.2, "10:31": 100.3, "11:00": 100.4},
                                         "XU030": {"09:56": 1e4}}})
    assert B.hisse_gun("2026-12-16", "THYAO", "ana", V, SAB) == (None, "hak")         # açılış / T−1 kapanışı = 1,15
    V = Sahte(1, T_fiyat={"2026-12-16": {}})
    assert B.hisse_gun("2026-12-16", "THYAO", "ana", V, SAB) == (None, "evren_kesilme")
    sab = dict(SAB, HARIC_ARALIK={"2026-12-16": (11 * 60, 11 * 60 + 5)})                # [m, m+61] = 10:30-11:31 değer
    assert B.hisse_gun("2026-12-16", "THYAO", "ana", Sahte(1), sab) == (None, "haric_aralik")


def test_bakis_oncesi_sayim_getiri_yok(monkeypatch):
    monkeypatch.setattr(B, "puanla_olay", lambda *a, **k: (_ for _ in ()).throw(AssertionError("getiri hesaplandı")))
    o = B.kos(Sahte(19), SAB, S, KART)
    assert o["kollar"]["ana"]["olayli_gun"] == 19 and o["bakis"] is None and "rapor" not in o
    assert o["kollar"]["ana"]["eleme"] == {"akd_10_alti": 19 * 29}                    # THYAO dışında AKD yok
    o = B.kos(Sahte(25), SAB, S, KART, dokunusa_kadar=True)
    assert "rapor" not in o and o["derinlik"] == "dokunuşa kadar"


def test_bakis_20_birincil_ve_kollar():
    o = B.kos(Sahte(22), SAB, S, KART)
    r = o["rapor"]
    assert o["kollar"]["ana"]["olayli_gun"] == 22 and r["bakis"] == 20 and r["birincil"]["gun"] == 20
    bek = [B.r_bp(100.25, round(100.25 + 0.05 * (i % 5), 2), 1e4, 1e4, S) for i in range(20)]
    assert r["birincil"]["ort"] == pytest.approx(sum(bek) / 20)
    assert r["hukum"] == "BELİRSİZ"                                                   # olay 20 < 30
    ik = r["ikincil"]
    assert ik["plasebo"]["gun"] == 20 and ik["plasebo2"]["gun"] == 20 and ik["esli"]["n"] == 20
    assert ik["esli"]["ortusme_06"] == 20 and ik["fark_p2"] == pytest.approx(0.0) and ik["fark_notu"]
    assert ik["kirilma_oran"] == 0.0 and ik["mlb"]["olay"] == 0
