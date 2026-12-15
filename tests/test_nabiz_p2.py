"""16.12 P2 (W6): A04 genel modül imzası, A08 Fintables anahtarı, B01 site geride (portal damgası), B03 seri içerik donması.
Her kural için en az bir "yakalar" ve bir "yanlış alarm vermez" testi."""
import datetime as dt
import json
import sys
import urllib.error
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "araclar"))
import akd30_nabiz as N  # noqa: E402
import akd30_portal as ap  # noqa: E402

SIMDI = dt.datetime(2026, 12, 15, 13, 40)   # Salı seans içi
CMT = dt.datetime(2026, 12, 19, 13, 40)     # Cumartesi


def _kur(tmp):
    v, p = tmp / "veri", tmp / "pano"; v.mkdir(); p.mkdir()
    (v / "sinyal_durum.json").write_text(json.dumps({"gun": "2026-12-15", "son_m": 13 * 60 + 39}))
    return v, p


def _kodlar(simdi=SIMDI, **kw):
    return {s["kod"] for s in N.kontrol(simdi, **kw)}


# ------------------------------------------------------------------ A04
def _satir(hhmm, ek):
    return f"[{hhmm}] 30/30 hisse, 5.1 sn | fiyat 31/31{ek}"


def test_a04_kod_hatasi_3_kez_yakalanir(tmp_path):
    v, p = _kur(tmp_path)
    log = [_satir(f"13:{m}", " | strateji KeyError | kitap -") for m in (20, 30, 39)]
    s = [x for x in N.kontrol(SIMDI, p, v, log_son=log) if x["kod"] == "log_strateji"]
    assert s and "KeyError ×3/30" in s[0]["ayrinti"]


def test_a04_eski_sabit_imzalar_genelde_kalir(tmp_path):   # alarm "KeyError: msg" ve yakın (Türkçe harf) da imza
    v, p = _kur(tmp_path)
    log = [_satir(f"13:{m}", " | alarm KeyError: 'x'") for m in (37, 38, 39)] + [_satir(f"13:{m}", " | yakın TypeError") for m in (37, 38, 39)]
    assert {"log_alarm", "log_yakın"} <= _kodlar(pano=p, veri=v, log_son=log)


def test_a04_iki_kez_ve_eski_satir_uyari_vermez(tmp_path):
    v, p = _kur(tmp_path)
    log = [_satir("12:50", " | sinyal OverflowError"), _satir("13:05", " | sinyal OverflowError"),   # 30 dk dışı
           _satir("13:30", " | sinyal OverflowError"), _satir("13:39", " | sinyal OverflowError"),
           "sinyal OverflowError | sinyal OverflowError | sinyal OverflowError"]                     # saatsiz satır genel imzaya sayılmaz
    assert _kodlar(pano=p, veri=v, log_son=log) == set()


def test_a04_ag_blibi_ve_portal_ag_uyari_vermez(tmp_path):   # 29 seansta 2 kez görülen 3 dk'lık DNS kopması
    v, p = _kur(tmp_path)
    log = [_satir(f"13:{m}", " | kurum URLError: x") for m in (36, 37, 38)]
    log += [_satir(f"13:{m}", " | portal URLError: <urlopen error> | portal TimeoutError") for m in range(20, 40)]
    log += [_satir("13:39", " | sorun: AEFES:TimeoutError: signal timed out")]                    # Fintables çekimi: bayat_* işi
    assert _kodlar(pano=p, veri=v, log_son=log) == set()


def test_a04_kalici_ag_hatasi_10_kez_yakalanir(tmp_path):
    v, p = _kur(tmp_path)
    log = [_satir(f"13:{m}", " | kurum URLError") for m in range(30, 40)]
    assert "log_kurum" in _kodlar(pano=p, veri=v, log_son=log)


def test_a04_portal_http_kod_hatasi_sayilir(tmp_path):
    v, p = _kur(tmp_path)
    assert "log_portal" in _kodlar(pano=p, veri=v, log_son=[_satir(f"13:{m}", " | portal HTTP 401") for m in (37, 38, 39)])


# ------------------------------------------------------------------ A08
def _anahtar(tmp, kalan_sa, simdi=SIMDI):
    a = tmp / "token.json"
    a.write_text(json.dumps({"alinma": simdi.timestamp() - (168 - kalan_sa) * 3600, "expires_in": 168 * 3600, "access_token": "gizli"}))
    return a


def test_a08_24_saat_kala_yakalar_ve_komut_verir(tmp_path):
    v, p = _kur(tmp_path)
    s = [x for x in N.kontrol(SIMDI, p, v, anahtar=_anahtar(tmp_path, 18)) if x["kod"] == "fintables_anahtar"]
    assert s and s[0]["ne"].endswith("bitiyor") and "fintables_dogrudan.py giris" in s[0]["ayrinti"] and "gizli" not in json.dumps(s)


def test_a08_bitmis_ve_dosya_yok(tmp_path):
    v, p = _kur(tmp_path)
    assert N.kontrol(SIMDI, p, v, anahtar=_anahtar(tmp_path, -5))[0]["ne"].endswith("bitti")
    assert "fintables_anahtar" in _kodlar(pano=p, veri=v, anahtar=tmp_path / "yok.json")


def test_a08_taze_anahtar_ve_test_ciktisi_uyari_vermez(tmp_path, monkeypatch):
    v, p = _kur(tmp_path)
    assert _kodlar(pano=p, veri=v, anahtar=_anahtar(tmp_path, 161)) == set()
    monkeypatch.setattr(N, "ANAHTAR", _anahtar(tmp_path, 2))   # geçici cikti: gerçek/varsayılan anahtara bakılmaz
    assert N.tur("13:40", simdi=SIMDI, cikti=tmp_path / "n.json", pano=p, veri=v) == "nabız ✓"


# ------------------------------------------------------------------ B01
def _damga(v, dk_once):
    (v / "portal_son.json").write_text(json.dumps({"t": SIMDI.timestamp() - dk_once * 60, "gun": "2026-12-15", "saat": "13:00"}))


def test_b01_kalici_portal_hatasi_yakalanir(tmp_path):   # 10 dk başarı yok, iki önceki nabız (2 dk önce) damgadan sonra
    v, p = _kur(tmp_path); _damga(v, 10)
    s = N.kontrol(SIMDI, p, v, iki_onceki_t=SIMDI.timestamp() - 120)
    assert [x["kod"] for x in s] == ["site_geride"] and "10 dk" in s[0]["ayrinti"]


def test_b01_devir_ya_da_ag_boslugu_sonrasi_uyari_vermez(tmp_path):
    v, p = _kur(tmp_path)
    _damga(v, 15)   # 10:37 başarı, 10:38 tek başarısız tur, 10:52 toparlanma (29 seans oynatmasında eski kural 2 kez öterdi)
    assert _kodlar(pano=p, veri=v, iki_onceki_t=SIMDI.timestamp() - 16 * 60) == set()
    _damga(v, 5)    # 8 dk eşiğin altı
    assert _kodlar(pano=p, veri=v, iki_onceki_t=SIMDI.timestamp() - 60) == set()
    _damga(v, 30)   # seans dışı (Cumartesi) ve iki önceki nabız bilinmiyor
    assert _kodlar(CMT, pano=p, veri=v, iki_onceki_t=SIMDI.timestamp()) == set()
    assert _kodlar(pano=p, veri=v, iki_onceki_t=None) == set()


def test_b01_damga_yoksa_bakmaz(tmp_path):
    v, p = _kur(tmp_path)
    assert _kodlar(pano=p, veri=v, iki_onceki_t=SIMDI.timestamp() - 60) == set()


def test_b01_tur_zinciri_t_t0(tmp_path):   # üç ardışık nabız; portal ilk turdan sonra hiç başaramadı
    v, p = _kur(tmp_path); c = tmp_path / "n.json"; msgs = []
    _damga(v, 12)
    for dk in (2, 1, 0):
        an = SIMDI - dt.timedelta(minutes=dk)
        (v / "sinyal_durum.json").write_text(json.dumps({"gun": "2026-12-15", "son_m": an.hour * 60 + an.minute}))
        N.tur(f"{an:%H:%M}", uyar=msgs.append, simdi=an, cikti=c, pano=p, veri=v)
    d = json.loads(c.read_text())
    assert d["t0"] == round((SIMDI - dt.timedelta(minutes=1)).timestamp(), 1) and len(msgs) == 1 and "site geride" in msgs[0]


def test_b01_portal_basarida_damga_yazar_hatada_yazmaz(tmp_path, monkeypatch):
    assert ap.PORTAL_SON is None   # pytest altında gerçek veri/portal_son.json yazılmaz
    d = tmp_path / "portal_son.json"
    monkeypatch.setattr(ap, "PORTAL_SON", d)
    monkeypatch.setattr(ap, "_env", lambda ad, v="": "x" * 30 if ad == "AKD30_YAZ_ANAHTAR" else v)
    monkeypatch.setattr(ap, "govde_kur", lambda: {"gun": "2026-12-16", "saat": "10:01", "anlik": [], "anlik_ozet": []})
    monkeypatch.setattr(ap, "bol", lambda g: (dict(g), {}))
    monkeypatch.setattr(ap, "_ESKI_WORKER", {"t": 0.0})
    monkeypatch.setattr(ap, "_YENIDEN", {"gun": "", "deneme": 0, "kurtardi": 0})
    monkeypatch.setattr(ap, "_uyu", lambda s: None)

    def hata(*a):
        raise urllib.error.URLError("getaddrinfo failed")
    monkeypatch.setattr(ap, "_post", hata)
    assert ap.gonder()[0] is False and not d.exists()
    monkeypatch.setattr(ap, "_post", lambda *a: {"tamam": True, "agir": True})
    assert ap.gonder()[0] is True and json.loads(d.read_text())["saat"] == "10:01"


# ------------------------------------------------------------------ B03
def _seri(p, gun, dosyalar):
    sd = p.parent / "anlik" / gun / "seri"; sd.mkdir(parents=True)
    for ad, icerik in dosyalar:
        (sd / f"{ad}.json").write_text(json.dumps(icerik, separators=(",", ":")))


def test_b03_uc_tur_ozdes_yakalanir(tmp_path):
    v, p = _kur(tmp_path)
    x = {"AKBNK": [["BofA", 100, 5000]], "THYAO": [["YKB", -3, -900]]}
    y = {"THYAO": [["YKB", -3, -900]], "AKBNK": [["BofA", 100, 5000]]}   # anahtar sırası farklı, içerik aynı
    _seri(p, "2026-12-15", [("1336", {"AKBNK": [["BofA", 90, 4500]]}), ("1337", x), ("1338", y), ("1339", x)])
    s = [z for z in N.kontrol(SIMDI, p, v) if z["kod"] == "icerik_donuk"]
    assert s and "13:37-13:39 3 tur" in s[0]["ayrinti"]


def test_b03_iki_ozdes_ve_pencere_disi_uyari_vermez(tmp_path):
    v, p = _kur(tmp_path)
    x = {"AKBNK": [["BofA", 100, 5000]]}
    _seri(p, "2026-12-15", [("1337", x), ("1338", x), ("1339", {"AKBNK": [["BofA", 101, 5050]]})])
    assert "icerik_donuk" not in _kodlar(pano=p, veri=v)
    _seri(p, "2026-12-16", [("1003", x), ("1004", x), ("1005", x)])   # açılış öncesi dosyalar: 10:05 penceresi dışı
    assert "icerik_donuk" not in _kodlar(dt.datetime(2026, 12, 16, 10, 6), pano=p, veri=v)
    _seri(p, "2026-12-19", [("1337", x), ("1338", x), ("1339", x)])   # Cumartesi
    assert "icerik_donuk" not in _kodlar(CMT, pano=p, veri=v)


def test_cokme_sessiz_kalmaz(tmp_path, monkeypatch):
    v, p = _kur(tmp_path)
    monkeypatch.setattr(N, "seri_donuk", lambda sd: 1 / 0)
    assert "nabiz_seri" in _kodlar(pano=p, veri=v)
