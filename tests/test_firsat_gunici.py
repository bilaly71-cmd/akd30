import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import firsat_gunici as gi  # noqa: E402


def test_sonuc_hedef_stop_sure():
    fa = np.array([100.0] + [100.0 + 0.1 * k for k in range(1, 70)])
    assert gi.sonuc(fa, 0, 1)[1] == "hedef"             # +0,6% gelir
    assert gi.sonuc(fa, 0, -1, 0.004) == (-0.004, "stop")  # kisa: yukari gidince stop, getiri -stop
    d = np.full(70, 100.0)
    assert gi.sonuc(d, 0, 1)[1] == "sure"
    assert gi.sonuc(d[:30], 0, 1) is None                 # ufuk yetmiyor


def test_canli_pencere_disi():
    T = np.arange(8 * 60, 8 * 60 + 100)
    k = {"kons_ort": 0, "kons_std": 1, "gp_ort": 0, "gp_std": 1, "skor_ust": 1, "skor_alt": -1, "hz_min": 0.8, "vol60_medyan": 0.01, "hedef": 0.006, "stop": 0.004}
    c = gi.canli(T, {}, k)
    assert c["uzun"] == [] and c["kisa"] == [] and "disi" in c["not"]


def test_karne_bos(tmp_path, monkeypatch):
    monkeypatch.setattr(gi, "KAYIT", tmp_path / "yok.jsonl")
    r = gi.karne({"dondurma": "2026-11-10", "stop": 0.004})
    assert r["puanlanan"] == 0 and "bekliyor" in r["durum"]


def test_merdiven_basamak():
    # TP'ye varir (+%0,6) sonra basa doner: stop 0'a cekilmis olmali -> getiri 0, 1 adim
    fa = np.array([100.0, 100.3, 100.7, 100.2, 99.0] + [99.0] * 70)
    r, adim = gi.merdiven(fa, 0, 1)
    assert adim == 1 and abs(r) < 1e-12
    # dogrudan stop: -%0,6, adim yok
    fa2 = np.array([100.0, 99.0] + [99.0] * 70)
    r2, a2 = gi.merdiven(fa2, 0, 1)
    assert a2 == 0 and abs(r2 + 0.006) < 1e-12
    # kisa yon aynalanir
    r3, a3 = gi.merdiven(np.array([100.0, 99.3] + [99.4] * 70), 0, -1)
    assert a3 >= 1
    # 2. TP (3 adim): stop 1 adima cikar
    fa4 = np.array([100.0, 100.7, 101.9, 100.3] + [100.3] * 70)
    r4, a4 = gi.merdiven(fa4, 0, 1)
    assert a4 == 2 and abs(r4 - 0.006) < 1e-9


def test_golge_stop_ilk_tp_sonrasi():
    fa = np.array([100.0, 100.7, 99.9] + [99.9] * 70)
    r0, a0 = gi.merdiven(fa, 0, 1)                      # mevcut: stop 0'a cekilir -> ~0
    assert a0 == 1 and abs(r0) < 1e-12
    r1, a1 = gi.merdiven(fa, 0, 1, sl1=0.5)             # golge: stop +%0,3
    assert a1 == 1 and abs(r1 - 0.003) < 1e-9
    # TP gormezse H=30'da cik
    d = np.array([100.0] + [100.1] * 80)
    r2, a2 = gi.merdiven(d, 0, 1, H=30, sl1=0.5)
    assert a2 == 0 and abs(r2 - 0.001) < 1e-9


def test_fvg_geri():
    # 5 dk barlar: dusuk ~100, sonra gap yukari (bar k-2 tepesi 100,2 < bar k dibi 101), fiyat bosluga (100,5) geri doner
    fa = np.concatenate([np.full(5, 100.0), np.full(5, 100.2), np.full(5, 101.5), np.full(5, 101.0), np.array([100.9, 100.8, 100.6, 100.5, 100.5])])
    assert gi.fvg_geri(fa, len(fa) - 1) is True
    # bosluk yok: duz seri
    assert gi.fvg_geri(np.full(60, 100.0), 59) is False


def test_kurum_durum_bos():
    v = {"fiyat": np.full(100, 10.0), "hacim": np.arange(100) * 1e5, "net": {"XXX": np.zeros(100)}}
    assert gi.kurum_durum(v, 80) is None


def test_kurum_durum_hsy_ek_ve_tutarlilik():
    n = 100
    mlb = np.cumsum(np.full(n, 1e6)); hsy = np.cumsum(np.full(n, 5e5))
    v = {"fiyat": np.linspace(10, 10.1, n), "hacim": np.arange(1, n + 1) * 1e7, "net": {"MLB": mlb, "HSY": hsy}}
    d = gi.kurum_durum(v, 80)
    assert d["kurum"]["HSY"]["net_mn"] > 0 and d["kurum"]["MLB"]["tutarlilik"] == 1.0
    assert d["kurum"]["MLB"]["pay"] > 0


def test_kural_v3_kisa_kapali():
    k = gi.kural_v3({"surum": 2, "stop": 0.006})
    assert k["surum"] == 3 and k["kisa_kapali"] and k["hedef_esnek"] == 0.005


def test_cikis_detay_durumlar():
    T = np.arange(600, 600 + 80)
    # TP1 sonra geri dönüş: kâr kilidi, başabaş
    fa = np.array([100.0, 100.7, 99.9] + [99.9] * 77)
    r = gi.cikis_detay(fa, T, 0, 1)
    assert r["durum"] == "kapandi" and r["adim"] == 1 and "Kâr kilidi" in r["cikis_neden"] and abs(r["getiri_bp"]) < 0.1
    # doğrudan stop
    r2 = gi.cikis_detay(np.array([100.0, 99.0] + [99.0] * 78), T, 0, 1)
    assert r2["adim"] == 0 and r2["getiri_bp"] == -60.0 and r2["cikis_neden"].startswith("Stop")
    # 60 dk hiç hedef/stop yok: süre
    r3 = gi.cikis_detay(np.full(80, 100.0), T, 0, 1)
    assert r3["cikis_neden"].startswith("Süre") and r3["cikis_saat"] == "11:00"
    # veri henüz yetmiyor: açık
    r4 = gi.cikis_detay(np.full(20, 100.0), T[:20], 0, 1)
    assert r4["durum"] == "acik" and r4["stop_simdi"] == 99.4 and r4["sonraki_hedef"] == 100.6


def test_tekrar_izni_kapaninca_yeniden():
    T = np.arange(600, 600 + 200)
    kural = {"merdiven": [2, 1], "ufuk_dk": 60}
    # 0. dk giris, 5. dk stop (-%1) -> kapandi; 10 dk bekleme sonra yeniden giris serbest
    fa = np.concatenate([[100.0], np.full(4, 100.0), np.full(195, 99.0)])
    D = {"X": {"fiyat": fa, "hacim": np.arange(len(fa), dtype=float), "net": {}}}
    onc = [{"gun": "g", "t": 600, "h": "X", "yon": 1, "no": 1}]
    assert gi.tekrar_izni([], 700, T, D, kural, "X") is True
    assert gi.tekrar_izni(onc, 606, T, D, kural, "X") is False       # bekleme dolmadi (stop 601'de, +10 dk)
    assert gi.tekrar_izni(onc, 640, T, D, kural, "X") is True
    # acik pozisyon (veri yok: sadece 3 dk) -> izin yok
    assert gi.tekrar_izni(onc, 640, T[:4], {"X": {"fiyat": fa[:4], "hacim": np.arange(4.0), "net": {}}}, kural, "X") is False
    # ust uste 2 stop -> dur
    onc2 = onc + [{"gun": "g", "t": 620, "h": "X", "yon": 1, "no": 2}]
    fb = np.concatenate([np.full(1, 100.0), np.full(19, 99.0), [100.0], np.full(179, 98.0)])
    assert gi.tekrar_izni(onc2, 700, T, {"X": {"fiyat": fb, "hacim": np.arange(len(fb), dtype=float), "net": {}}}, kural, "X") is False


def test_golge_cikis_sl1():
    T = np.arange(600, 600 + 80)
    fa = np.array([100.0, 100.7, 100.1] + [100.1] * 77)
    g = gi.cikis_detay(fa, T, 0, 1, 2, 1, 30, 240, gi.HEDEF, True, 0.5)
    assert g["durum"] == "kapandi" and g["adim"] == 1 and abs(g["getiri_bp"] - 30.0) < 0.5


def _v(fa, nb=None):
    n = len(fa)
    return {"fiyat": np.asarray(fa, float), "hacim": np.arange(n, dtype=float) * 100.0, "net": {"MLB": np.zeros(n) if nb is None else np.asarray(nb, float)}}


def test_cikis_v4_sinyal_stop_iz_acik():
    T = np.arange(600, 600 + 120)
    # fiyat +%0,3 gider, sabit hedef/sure cikisi YOK; grup neti 40. dk'dan sonra duser (satici) -> 5 dk sonra SINYAL
    n = 120; fa = np.full(n, 100.3); fa[0] = 100.0
    nb = np.concatenate([np.arange(40) * 50.0, 40 * 50.0 - np.arange(80) * 200.0])
    d = gi.cikis_v4(_v(fa, nb), T, 0, True)
    assert d["tur"] == "sinyal" and d["durum"] == "kapandi" and 640 <= int(d["cikis_saat"][:2]) * 60 + int(d["cikis_saat"][3:]) <= 700
    # 60+ dk boyunca hedef/stop yok, sinyal yok -> hala ACIK (eski kural 60 dk'da disari atardi)
    fb = np.full(90, 100.2); fb[0] = 100.0
    d = gi.cikis_v4(_v(fb, np.arange(90) * 50.0), T[:90], 0, False)
    assert d["durum"] == "acik" and d["sinyal_dk"] == 0
    # stop -%0,6
    fc = np.array([100.0] + [99.0] * 50)
    d = gi.cikis_v4(_v(fc, np.arange(51) * 50.0), T[:51], 0, True)
    assert d["tur"] == "stop" and abs(d["getiri_bp"] + 60.0) < 0.5
    # iz suren stop: +%1,2 tepe sonra -%0,8 geri cekilme (tepe 101.2 -> 100.4)
    fd_ = np.array([100.0, 100.6, 101.2, 100.8, 100.4] + [100.4] * 20)
    d = gi.cikis_v4(_v(fd_, np.arange(25) * 50.0), T[:25], 0, True)
    assert d["tur"] == "iz" and d["getiri_bp"] > 30
    # seans sonu
    d = gi.cikis_v4(_v(np.full(25, 100.1), np.arange(25) * 50.0), T[:25], 0, True)
    assert d["tur"] == "eod"


def test_hisse_analiz_karakter_ve_denge():
    import gunici_hisse_analiz as ha
    T = np.arange(595, 595 + 400)
    n = len(T)
    fa = np.linspace(100, 102, n)                       # +%2 gun
    v = {"fiyat": fa, "hacim": np.arange(1, n + 1) * 1e6,
         "net": {"MLB": np.linspace(0, 50e6, n), "SKY": np.linspace(0, -20e6, n), "MDS": np.linspace(0, -30e6, n)}}
    r = ha.hisse("XXX", v, T, [])
    assert r["karakter"].startswith("KURUM BİRİKİMİ") and r["denge"] == 0.0 and r["alici"][0][0] == "BofA"
    assert r["grup_mn"] == 50.0 and r["perakende_mn"] == -20.0 and len(r["dilim"]) == 4


def test_hisse_analiz_kurum_adlari_kaynakla_ayni():
    """AD sözlüğü tek eşleme noktasıyla (takas_radar.kurum_adi, kaynağı Fintables araci_kurumlar) çelişmez; 23.12'de 16 satır yanlıştı."""
    import os
    import gunici_hisse_analiz as ha
    sys.path.insert(0, os.environ.get("TAKAS_KOK", "C:/dev/takas-analiz"))
    from takas_radar.kurum_adi import bilinen, kisa_ad30
    duz = lambda s: s.replace("İ", "i").replace("I", "i").replace("ı", "i").lower().replace(" yat.", "").replace(" ", "")      # noqa: E731
    cift = {k: (a, kisa_ad30(k)) for k, a in ha.AD.items() if bilinen(k)}
    assert len(cift) >= 40 and not {k: c for k, c in cift.items() if not (duz(c[1]).startswith(duz(c[0])) or duz(c[0]).startswith(duz(c[1])))}
    assert set(ha.AD) - set(cift) == {"OYY", "INF", "A1C"}                     # kaynakta da AKD verisinde de olmayan kodlar: adı kanıtlanamaz
    assert (ha.ad("AYX"), ha.ad("ADY"), ha.ad("AMK")) == ("Ahlatcı", "Anadolu", "Alternatif")
