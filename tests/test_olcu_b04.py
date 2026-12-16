"""O20 (16.12.2026): B04 puanlayıcı (araclar/olcu_b04.py) kart AKD30-B04-KONTROL-1612 tanımına birebir; YALNIZ sentetik veri.
Gerçek veride getiri hesaplanmaz (bakış kuralı): sayım yolunun fiyat yoluna/getiriye dokunmadığı da sınanır."""
import json
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

ARACLAR = Path(__file__).resolve().parents[1] / "araclar"
sys.path.insert(0, str(ARACLAR))

import karne_olcu as KO  # noqa: E402
import olcu_b04 as B  # noqa: E402
import onkayit as OK  # noqa: E402

S = KO.sozlesme()
SAB = KO.kitap_sabitleri()
KART = OK.kart_oku(B.KART)


def _akd(dk, ilk5, coz="1dk", yol=None, hac=None):
    return {"coz": coz, "dk": list(dk), "ilk5": list(ilk5), "yol": yol or [""] * len(dk), "hac": hac or []}


# ---------------------------------------------------------------- tanım parçaları
def test_kart_ve_sabitler():
    assert KART["kart"] == B.KART and KART["muhur_tarihi"].startswith(B.MUHUR) and KART["baslangic"] == B.BASLANGIC
    assert KART["bakislar"] == [20, 40, 60, 80]
    assert abs(OK.etkin_kapi(KART) - 2.825) < 1e-9
    assert (B.TETIK_SON, B.CIKIS_SON) == (17 * 60 + 58, 18 * 60)


def test_ilk5_toplam_bes_alici_bes_satici():
    rows = [["A", 0, 10], ["B", 0, 9], ["C", 0, 8], ["D", 0, 7], ["E", 0, 6], ["F", 0, 5],      # 6 alıcı: F dışarıda
            ["S1", 0, -20], ["S2", 0, -1], ["S3", 0, -1], ["S4", 0, -1], ["S5", 0, -1], ["S6", 0, -100]]
    assert B.ilk5(rows) == (10 + 9 + 8 + 7 + 6) + (-100 - 20 - 1 - 1 - 1)
    assert B.ilk5([["A", 0, 5], ["S", 0, -3]]) == 2          # 5'ten az: olanlar
    assert B.ilk5([["A", 0, 5], ["S", 0, -5]]) == 0           # tam 0 → A yanlış (A_dizi < 0)
    assert B.ilk5([["A", 5]]) == 0                             # net TL yok → sayılmaz


def test_A_dizi_yalniz_gecmis_dosya():
    A = B.A_dizi(_akd([600, 610, 620], [5.0, -1.0, 2.0]))
    assert not A[599] and not A[600] and not A[605]
    assert A[610] and A[615] and A[619]
    assert not A[620] and not A[1000]
    assert not B.A_dizi(None).any() and not B.A_dizi(_akd([], [])).any()


def test_gun_akd_kaynak_onceligi_ve_ilk5(tmp_path):
    g = tmp_path / "2026-12-16"
    (g / "seri").mkdir(parents=True)
    (g / "seri100").mkdir()
    (g / "seri_hacim").mkdir()
    (g / "seri" / "1000.json").write_text(json.dumps({"AAA": [["X", 1, 100], ["Y", -1, -300]]}), encoding="utf-8")
    (g / "seri" / "1001.json").write_text(json.dumps({"AAA": [["X", 1, 500], ["Y", -1, -300]]}), encoding="utf-8")
    (g / "seri_hacim" / "1000.json").write_text(json.dumps({"AAA": 1e6}), encoding="utf-8")
    (g / "seri100" / "1000.json").write_text(json.dumps({"seri": {"AAA": [["X", 1, -9]], "BBB": [["Z", 1, -50]]},
                                                         "hacim": {"BBB": 5e5}}), encoding="utf-8")
    B._AKC.clear()
    d = B.gun_akd("2026-12-16", tmp_path)
    assert d["AAA"]["coz"] == "1dk" and d["AAA"]["dk"] == [600, 601] and d["AAA"]["ilk5"] == [-200.0, 200.0]
    assert d["AAA"]["hac"] == [(600, 1e6)]
    assert d["BBB"]["coz"] == "5dk" and d["BBB"]["ilk5"] == [-50.0] and d["BBB"]["hac"] == [(600, 5e5)]


def test_bosluk_15_dk():
    assert B.bosluk(_akd([600, 610, 620], [0, 0, 0]), 596, 630) == 10
    assert B.bosluk(_akd([600, 700], [0, 0]), 596, 710) == 100
    assert B.bosluk(None, 596, 610) == 14
    assert B.bosluk(_akd([500], [0]), 596, 600) == 4            # giriş öncesi dosya sayılmaz


# ---------------------------------------------------------------- havuz + eleme
def _fiyat(gunler_f):
    return lambda g: gunler_f.get(g, {})


def test_havuz_ilk_giris_oncelik_ve_kapsam():
    gunler = ["2026-12-14", "2026-12-15", "2026-12-16"]
    arsiv = {"2026-12-15": {"liste": {"an": "18:14", "L1": [{"hs": "AAA"}, {"hs": "BBB"}], "L3": [{"hs": "AAA"}, {"hs": "NOP"}],
                                      "L2": [{"hs": "SHO"}]}},
             "2026-12-14": {"liste": {"an": "18:05", "L1": [{"hs": "ZZZ"}]}}}
    fy = _fiyat({"2026-12-16": {"AAA": {"09:56": 50.0}, "BBB": {"09:58": 20.0}, "NOP": {"10:40": 9.0}, "SHO": {"09:56": 5.0}}})
    sin = [{"gun": "2026-12-16", "hs": "AAA", "yon": 1, "m": 595, "giris": 50.1, "aile": "F1T"},   # aynı dakika: L1 kazanır
           {"gun": "2026-12-16", "hs": "CCC", "yon": 1, "m": 700, "giris": 30.0, "aile": "F5"},
           {"gun": "2026-12-16", "hs": "DDD", "yon": -1, "m": 700, "giris": 30.0, "aile": "F1T"},  # short kapsam dışı
           {"gun": "2026-12-15", "hs": "EEE", "yon": 1, "m": 700, "giris": 30.0, "aile": "F1T"},   # başlangıç öncesi
           {"gun": "2026-12-16", "hs": "BBB", "yon": 1, "m": 590, "giris": 20.0, "aile": "F1"},    # L1'den önce: sinyal ilk
           {"gun": "2026-12-16", "hs": "FFF", "yon": 1, "m": 640, "aile": "F1"}]                   # giriş fiyatı yok
    ev, say = B.havuz(gunler, arsiv, sin, fy)
    assert [(o["hs"], o["kaynak"], o["giris_dk"]) for o in ev] == [("AAA", "L1", 596), ("BBB", "F1", 591), ("CCC", "F5", 701)]
    assert say["tekrar"] == 3 and say["giris_yok"] == 2 and not say["muhur_oncesi"]   # NOP (10:30 sonrası) + FFF
    assert ev[0]["P_giris"] == 50.0 and ev[1]["P_giris"] == 20.0
    ev2, say2 = B.havuz(gunler, arsiv, sin, fy, muhur="2026-12-16 09:57:00")
    assert [(o["hs"], o["kaynak"]) for o in ev2] == [("BBB", "L1"), ("CCC", "F5")] and say2["muhur_oncesi"] == 4   # AAA L1+L3+sinyal 09:56, BBB sinyal 09:51


def test_eleme_sirasi_ve_etiketler():
    gunler = ["2026-12-15", "2026-12-16"]
    fy = _fiyat({"2026-12-15": {"AAA": {"18:05": 50.0}, "HHH": {"18:05": 40.0}, "BOS": {"18:05": 50.0}},
                 "2026-12-16": {"AAA": {"09:56": 50.0, "18:05": 49.0}, "HHH": {"09:56": 50.0, "18:05": 50.0},
                                "TTT": {"09:56": 10.0, "18:05": 10.0}, "BOS": {"09:56": 50.0, "18:05": 50.0},
                                "XU030": {"09:56": 10000.0, "18:05": 9950.0}},
                 "2026-11-17": {"AAA": {"09:56": 50.0, "18:05": 50.0}, "XU030": {"09:56": 1.0, "18:05": 1.0}}})
    sik = list(range(600, 1079, 10))                             # 10 dk'da bir dosya: en uzun boşluk 10 dk
    akd = {"AAA": _akd(sik, [1] * len(sik)), "BOS": _akd([600, 700], [1, 1])}
    o = lambda hs, gun="2026-12-16", g0=596, P=50.0: {"gun": gun, "hs": hs, "giris_dk": g0, "P_giris": P, "kaynak": "L1"}
    ev = [o("AAA"), o("HHH"), o("TTT", P=10.0), o("YOK"), o("AAA", gun="2026-11-17"), o("BOS")]
    kal, say = B.eleme(ev, gunler, fy, {"TTT": ["2026-12-16"]}, SAB, akd=lambda g: akd)
    assert [x["hs"] for x in kal] == ["AAA", "BOS"]
    assert dict(say) == {"hak": 1, "temettu_sa": 1, "giris_kapanis_yok": 1, "haric_gun": 1}
    a = kal[0]
    assert (a["P_kap"], a["X_kap"], a["X_giris"], a["c0"], a["coz"], a["veri_boslugu"]) == (49.0, 9950.0, 10000.0, 50.0, "1dk", False)
    assert kal[1]["veri_boslugu"] is True                       # 600 → 700 arası 100 dk dosya yok
    # 16.11 12:40-14:43: giriş-kapanış penceresi değiyorsa hariç
    fy2 = _fiyat({"2026-11-16": {"AAA": {"09:56": 50.0, "18:05": 50.0}, "XU030": {"09:56": 1.0, "18:05": 1.0}}})
    kal2, say2 = B.eleme([o("AAA", gun="2026-11-16")], ["2026-11-16"], fy2, {}, SAB, akd=lambda g: {})
    assert not kal2 and say2["haric_aralik"] == 1


# ---------------------------------------------------------------- puan (yalnız bakışta)
def _olay(hs="AAA", g0=596, P=50.0, P_kap=49.0, X_kap=9950.0, X_giris=10000.0):
    return {"gun": "2026-12-16", "hs": hs, "giris_dk": g0, "P_giris": P, "P_kap": P_kap, "X_kap": X_kap,
            "X_giris": X_giris, "c0": 50.0, "kaynak": "L1", "coz": "1dk", "veri_boslugu": False}


FT = {"AAA": {"09:56": 50.0, "10:00": 50.0, "10:10": 49.96, "10:20": 49.90, "10:22": 49.85, "18:05": 49.0},
      "XU030": {"09:56": 10000.0, "10:22": 9990.0, "18:05": 9950.0}}


def test_puan_tetik_m_arti_1_bossa_sonraki_dolu_ve_stres():
    r = B.puanla_olay(_olay(), FT, _akd([600, 615, 630], [5e6, -1e6, -2e6]), S)
    # A 10:15'ten, B 10:20'den (49,90 < 50 − 0,05) → m 10:20; 10:21 boş → 10:22 (49,85), XU030 10:22 = 9990
    assert r["tetik"] and r["m"] == 620 and r["cik_dk"] == 622 and not r["yurutulemedi"]
    beklenen = ((49.85 - 49.0) / 50 - (9990 - 9950) / 10000) * 1e4 - 0.02 / 49.85 * 1e4
    assert r["d"] == pytest.approx(beklenen) and r["d_ss"] == pytest.approx(beklenen + 0.02 / 49.85 * 1e4)
    # yalnız-A kolu: A 10:15 → 10:16 boş → 10:20 (49,90), XU030 10:20'ye kadar son dolu = 10000
    assert r["d_A"] == pytest.approx(((49.90 - 49.0) / 50 - (10000 - 9950) / 10000) * 1e4 - 0.02 / 49.90 * 1e4)
    assert r["d_B"] == pytest.approx(beklenen)                  # B ilk 10:20 = A&B
    assert r["A_giris"] is False and r["sure_dk"] == 24 and r["saat"] == "10-12"


def test_puan_esik_tam_bir_adim_tetiklemez():
    ft = {"AAA": {"09:56": 50.0, "10:20": 49.95, "18:05": 49.0}, "XU030": {"09:56": 1.0, "18:05": 1.0}}
    r = B.puanla_olay(_olay(X_kap=1.0, X_giris=1.0), ft, _akd([600], [-1.0]), S)
    assert not r["tetik"] and r["d"] == 0.0 and r["m"] is None     # 49,95 = giriş − 1 adım: bölge içi, B yanlış
    assert r["d_A"] != 0.0                                          # yalnız-A kolu yine de çıkar


def test_puan_tetiksiz_sifir_ve_yurutulemedi():
    ft = {"BBB": {"09:56": 50.0, "12:00": 51.0, "18:05": 52.0}, "XU030": {"09:56": 1.0, "18:05": 1.0}}
    r = B.puanla_olay(_olay("BBB", X_kap=1.0, X_giris=1.0), ft, _akd([600], [-1.0]), S)
    assert not r["tetik"] and r["d"] == 0.0 and r["d_ss"] == 0.0 and not r["yurutulemedi"]
    ft = {"CCC": {"09:56": 50.0, "17:58": 49.0, "18:05": 48.0}, "XU030": {"09:56": 1.0, "18:05": 1.0}}
    r = B.puanla_olay(_olay("CCC", X_kap=1.0, X_giris=1.0), ft, _akd([600], [-1.0]), S)
    assert r["m"] == 1078 and r["yurutulemedi"] and not r["tetik"] and r["d"] == 0.0   # 17:59-18:00 dolu dakika yok
    ft = {"DDD": {"09:56": 50.0, "17:59": 49.0, "18:05": 48.0}, "XU030": {"09:56": 1.0, "18:05": 1.0}}
    r = B.puanla_olay(_olay("DDD", X_kap=1.0, X_giris=1.0), ft, _akd([600], [-1.0]), S)
    assert r["m"] is None and r["d"] == 0.0                     # 17:59 tetik penceresi dışında (≤ 17:58)


def test_puan_giris_anindaki_bilgi_ileri_bakmaz():
    # tetik m'de; m dakikasında yazılan AKD dosyası sayılır, m+1 dosyası sayılmaz
    ft = {"AAA": {"09:56": 50.0, "10:20": 49.90, "10:21": 49.80, "18:05": 49.0}, "XU030": {"09:56": 1.0, "18:05": 1.0}}
    r = B.puanla_olay(_olay(X_kap=1.0, X_giris=1.0), ft, _akd([600, 621], [1.0, -1.0]), S)
    assert r["m"] == 621 and r["yurutulemedi"] and r["d"] == 0.0     # 10:22 … 18:00 dolu dakika yok


# ---------------------------------------------------------------- kapı
@pytest.mark.parametrize("z,tet,beklenen", [
    ({"gun": 20, "olay": 30, "ort": 5.0, "tG": 3.0, "sdG": 10.0}, 15, "KABUL"),
    ({"gun": 20, "olay": 30, "ort": 5.0, "tG": 2.0, "sdG": 10.0}, 15, "BELİRSİZ"),
    ({"gun": 20, "olay": 30, "ort": -1.0, "tG": -0.5, "sdG": 10.0}, 15, "RED"),
    ({"gun": 20, "olay": 30, "ort": -1.0, "tG": -0.5, "sdG": 10.0}, 14, "BELİRSİZ"),      # tetik asgarisi yok
    ({"gun": 20, "olay": 29, "ort": 5.0, "tG": 9.0, "sdG": 10.0}, 15, "BELİRSİZ"),        # olay asgarisi yok
    ({"gun": 80, "olay": 99, "ort": 5.0, "tG": 9.0, "sdG": 10.0}, 14, "UYGULANAMAZ (seyrek)"),
    ({"gun": 80, "olay": 99, "ort": 1.0, "tG": 0.5, "sdG": 10.0}, 20, "RED"),
    ({"gun": 80, "olay": 99, "ort": 1.0, "tG": 1.5, "sdG": 10.0}, 20, "BELİRSİZ (kapandı)"),
    ({"gun": 20, "olay": 30, "ort": 0.0, "tG": None, "sdG": 0.0}, 15, "BELİRSİZ"),
])
def test_hukum_kart_kurali(z, tet, beklenen):
    assert B.hukum(z, tet, 2.825) == beklenen


# ---------------------------------------------------------------- bakış kuralı (uçtan uca, sentetik)
def _is_gunleri(bas: str, n: int) -> list[str]:
    out, d = [], date.fromisoformat(bas)
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


def _evren(n_gun: int):
    gunler = ["2026-12-15"] + _is_gunleri("2026-12-16", n_gun)
    F = {"2026-12-15": {"AAA": {"18:05": 49.5}, "XU030": {"18:05": 10000.0}}}
    sin = []
    for i, g in enumerate(gunler[1:]):
        F[g] = {"AAA": {"09:56": 50.0, "10:20": 49.9, "10:30": round(49.6 + 0.03 * (i % 7), 2), "18:05": 49.5},
                "XU030": {"09:56": 10000.0, "18:05": 10000.0}}
        sin.append({"gun": g, "hs": "AAA", "yon": 1, "m": 595, "giris": 50.0, "aile": "F1T"})
    return gunler, sin, (lambda g: F.get(g, {})), (lambda g: {"AAA": _akd([600], [-1.0])})


def test_bakis_oncesi_yalniz_sayim_getiri_hesaplanmaz(monkeypatch):
    gunler, sin, fy, akd = _evren(19)
    monkeypatch.setattr(B, "puanla_olay", lambda *a, **k: (_ for _ in ()).throw(AssertionError("getiri hesaplandı")))
    o = B.kos(gunler, {}, sin, fy, {}, SAB, S, KART, akd=akd)
    assert o["olayli_gun"] == 19 and o["bakis"] is None and "rapor" not in o and o["durum"].startswith("SAYIM")
    o = B.kos(gunler + _is_gunleri("2027-01-12", 1), {}, sin, fy, {}, SAB, S, KART, akd=akd, sayim=True)
    assert "rapor" not in o


def test_bakis_20_yalniz_ilk_20_olayli_gun():
    gunler, sin, fy, akd = _evren(23)
    o = B.kos(gunler, {}, sin, fy, {}, SAB, S, KART, akd=akd)
    r = o["rapor"]
    assert o["olayli_gun"] == 23 and r["bakis"] == 20 and r["birincil"]["gun"] == 20 and r["birincil"]["olay"] == 20
    assert r["tetik"] == 20 and r["tetik_oran"] == 1.0
    beklenen = [((round(49.6 + 0.03 * (i % 7), 2) - 49.5) / 50) * 1e4 - KO.adim_bp(round(49.6 + 0.03 * (i % 7), 2), S)
                for i in range(20)]
    assert r["birincil"]["ort"] == pytest.approx(sum(beklenen) / 20)
    assert r["hukum"] == "BELİRSİZ"                                 # olay 20 < 30 asgarisi
    with pytest.raises(SystemExit):
        B.kos(gunler, {}, sin, fy, {}, SAB, S, KART, akd=akd, bakis=40)
