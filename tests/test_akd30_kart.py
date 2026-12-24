"""Net kart: seçim, seviye, gün içi durum, olay, karne (24.12.2026)."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import akd30_kart as K  # noqa: E402


def kart(yon=1, kapanis=100.0, atr=2.0, h="AKBNK"):
    return K.kart(h, yon, "2026-12-23", "2026-12-24", kapanis, atr, .1 * yon, .05, [["2026-12-23", 99, 101, 98, 100]])


def dk(*f):
    """(ss:dd, a, y, d, k)"""
    return list(f)


def test_secim_esik_ve_tavan():
    pay = {"A": .20, "B": .08, "C": .079, "D": -.02, "E": -.05, "F": .3, "G": .1, "H": -.019}
    ters = {"D": .02, "E": .019, "H": .5}
    assert K.sec(pay, ters) == [("D", -1), ("F", 1), ("A", 1), ("G", 1)]


@pytest.mark.parametrize("yon,stop,hedef", [(1, 98.0, 103.0), (-1, 102.0, 97.0)])
def test_seviye(yon, stop, hedef):
    k = kart(yon)
    assert (k["stop"], k["hedef"]) == (stop, hedef)


def test_fiyat_adimi():
    assert K.yuvarla(281.31) == 281.25 and K.yuvarla(16.143) == 16.14 and K.yuvarla(26.737) == 26.74


def test_al_pahali_acilinca_giris_yok():
    k = K.ilerlet(kart(1), dk(("09:56", 100.5, 100.5, 100.5, 100.5), ("10:01", 90, 90, 90, 90)), "18:30")
    assert k["durum"] == "iptal" and "pahalı" in k["durum_metin"] and k["sonuc"] is None


def test_sat_ucuz_acilinca_giris_yok():
    assert K.ilerlet(kart(-1), dk(("09:56", 99.5, 99.5, 99.5, 99.5)), "10:00")["durum"] == "iptal"


def test_hak_gunu_ve_gec_acilis_giris_yok():
    assert "ayarlandı" in K.ilerlet(kart(1), dk(("09:56", 50, 50, 50, 50)), "10:00", onceki=50.0)["durum_metin"]
    assert K.ilerlet(kart(1), dk(("11:20", 99, 99, 99, 99)), "11:25")["durum"] == "iptal"


def test_ayni_dakikada_ikisi_de_degerse_stop():
    k = K.ilerlet(kart(1), dk(("09:56", 100, 100, 100, 100), ("10:01", 100, 110, 90, 105)), "10:02")
    assert k["durum"] == "stop" and k["cikis_fiyat"] == 98.0 and k["sonuc"] == -2.0


def test_stopun_otesinde_acilirsa_gercek_fiyat():
    assert K.ilerlet(kart(-1), dk(("09:56", 100, 100, 100, 100), ("10:01", 104, 105, 103, 104)), "10:02")["cikis_fiyat"] == 104


def test_sat_hedef_yonlu_sonuc():
    k = K.ilerlet(kart(-1), dk(("09:56", 100, 100, 100, 100), ("11:00", 98, 98, 96.5, 97)), "11:01")
    assert k["durum"] == "hedef" and k["sonuc"] == 3.0 and k["sonuc_net"] == 2.9


def test_seviye_gercek_giristen_yeniden():
    k = K.ilerlet(kart(1), dk(("09:56", 99, 99, 99, 99), ("10:01", 99, 99.5, 98.9, 99.4)), "10:02")
    assert (k["durum"], k["giris"], k["stop"], k["hedef"]) == ("acik", 99, 97.0, 102.0)


def test_kapanis_ancak_kapanis_aninda():
    d = dk(("09:56", 100, 100, 100, 100), ("18:10", 101, 101, 101, 101))
    assert K.ilerlet(kart(1), d, "18:11")["durum"] == "acik"
    assert K.ilerlet(kart(1), d, "18:12")["durum"] == "kapandi"


def test_arife_erken_kapanir():
    assert K.kapanis_ani("2026-10-28") == "12:52" and K.kapanis_ani("2026-12-24") == "18:12"


def test_bastan_hesap_ayni_sonuc():
    d = dk(("09:56", 100, 100, 100, 100), ("10:01", 100, 101, 99, 100), ("10:02", 100, 103.5, 100, 103))
    adimli = K.ilerlet({**K.ilerlet(kart(1), d[:2], "10:01"), "durum": "bekliyor", "giris": 100.0}, d, "10:02")
    assert adimli == K.ilerlet(kart(1), d, "10:02")


def test_olay_ayni_turda_iki_gecis():
    a = kart(1); b = K.ilerlet(a, dk(("09:56", 100, 100, 100, 100), ("10:01", 100, 104, 100, 104)), "10:02")
    o = K.olaylar(a, b, "10:02")
    assert [x["tur"] for x in o] == ["giris", "hedef"] and o[1]["sesli"] and "+%3,00" in o[1]["metin"]
    assert K.olaylar(b, b, "10:03") == []


def test_mum5_bitis_dakikasi():
    m = K.mum5([("10:01", 1, 2, 1, 2), ("10:05", 2, 3, 2, 3), ("10:06", 3, 4, 0, 1)])
    assert m == [["10:00", 1, 3, 1, 3], ["10:05", 3, 4, 0, 1]]


def test_karne_kaybeden_de_sayilir():
    r = [{"yon": -1, "durum": "hedef", "sonuc_net": 3.0}, {"yon": -1, "durum": "stop", "sonuc_net": -2.0}, {"yon": 1, "durum": "iptal"}]
    sat, al = K.karne(r)
    assert sat["n"] == 2 and "1 kazandı" in sat["metin"] and "örnek az" in sat["metin"] and "1 giriş olmadı" in al["metin"]


def test_tur_uctan_uca(tmp_path, monkeypatch):
    for ad, y in (("DURUM", "d.json"), ("CIKTI", "k.json"), ("KAYIT", "r.jsonl")):
        monkeypatch.setattr(K, ad, tmp_path / y)
    monkeypatch.setattr(K, "ANLIK", tmp_path)
    (tmp_path / "2026-12-24").mkdir()
    yol = tmp_path / "2026-12-24" / "fiyat_1dk.json"
    K._yaz(K.DURUM, {"sinyal_gun": "2026-12-23", "islem_gun": "2026-12-24", "kartlar": [kart(-1)], "olay": []})
    assert "bekliyor" in json.dumps(K._oku(K.DURUM)) and K.tur("09:50", "2026-12-24") .startswith("kart")
    yol.write_text(json.dumps({"f": {"AKBNK": {"09:56": 100.5}}, "onceki": {"AKBNK": 100.0}}), encoding="utf-8")
    K.tur("09:57", "2026-12-24"); K.tur("09:58", "2026-12-24")
    yol.write_text(json.dumps({"f": {"AKBNK": {"09:56": 100.5, "10:10": 97}}, "ohl": {"AKBNK": {"10:10": [98, 98, 97]}}, "onceki": {"AKBNK": 100.0}}), encoding="utf-8")
    K.tur("10:11", "2026-12-24"); K.tur("10:12", "2026-12-24")
    o = K._oku(K.CIKTI)
    assert [x["tur"] for x in o["olay"]] == ["giris", "hedef"] and o["kartlar"][0]["durum"] == "hedef"
    assert len(K.kayit_oku()) == 1 and "mum" not in K.kayit_oku()[0]


def test_baska_gunun_karti_sessiz(tmp_path, monkeypatch):
    monkeypatch.setattr(K, "DURUM", tmp_path / "yok.json")
    assert K.tur("10:00", "2026-12-24") == "kart -"


def test_emir_ve_carpan():
    """AL açılış limiti; vadeli SAT ancak spot açılış görülünce (vadeli 09:30'da açılır); vadelisi yoksa lot yok."""
    a, s = kart(1), kart(-1)
    y = K.kart("YOKXX", -1, "2026-12-23", "2026-12-24", 100.0, 2.0, -.05, .05, [])
    assert (a["carpan"], s["carpan"], y["carpan"]) == (1, 100, None)
    assert a["emir"] == "Açılışa 100,00 limitli AL emri" and "09:55" in s["emir"] and "en az 100,00" in s["emir"] and y["emir"].startswith("Elinde varsa")


def test_yakin_tatil():
    assert K.yakin_tatil("2026-12-25") == ["2027-01-01"] and K.yakin_tatil("2027-02-15") == ["2027-03-09", "2027-03-10", "2027-03-11"]


def test_uyari_ve_durum_adlari():
    assert K.UYARI == "Eğitim amaçlıdır, yatırım tavsiyesi değildir." and set(K.OLAY) | {"bekliyor"} == set(K.DURUM_AD)


def test_seans_alani(tmp_path, monkeypatch):
    """Uygulama seans=False görünce izlemeyi durdurur: seansta True, kapanışta ve yarım günde False; kartsız günde iki kez yazılır."""
    assert K.seans_mi("2026-12-24", "10:05", "2026-12-24") and not K.seans_mi("2026-12-24", "18:12", "2026-12-24")
    assert not K.seans_mi("2026-12-25", "10:05", "2026-12-24") and not K.seans_mi("2027-03-08", "13:00", "2027-03-08")
    for a in ("DURUM", "CIKTI", "KAYIT"):
        monkeypatch.setattr(K, a, tmp_path / f"{a}.json")
    monkeypatch.setattr(K, "ANLIK", tmp_path)
    K.yaz({"islem_gun": "2026-12-24", "kartlar": [], "olay": []}, "20:31")
    assert K._oku(K.CIKTI)["seans"] is False
    assert K.tur("09:56", "2026-12-24", yolla=False) == "kart yok" and K._oku(K.CIKTI)["seans"] is True
    assert K.tur("12:00", "2026-12-24", yolla=False) == "kart -"
    assert K.tur("18:12", "2026-12-24", yolla=False) == "kart yok" and K._oku(K.CIKTI)["seans"] is False


def test_instagram_seti_kurum_verisi_tasimaz(tmp_path):
    """Herkese açık sette kurum adı/oranı yok, ibare var, görsel 4:5 JPEG; asıl kart değişmez."""
    from PIL import Image
    mum = [[f"2026-12-{g:02d}", 100, 102, 99, 101] for g in range(1, 24)]
    k = K.kart("AKBNK", -1, "2026-12-23", "2026-12-24", 101.0, 2.0, -.05, .08, mum)
    acik = json.dumps(K.herkese_acik(k), ensure_ascii=False)
    assert not any(x in acik for x in ("BofA", "Garanti", "Ahlatcı", "cironun")) and "BofA" in k["neden"][0]
    kl = K.instagram([k], tmp_path)
    m = (kl / "altyazi.txt").read_text(encoding="utf-8")
    assert "AKBNK SAT" in m and K.UYARI in m and "BofA" not in m
    with Image.open(kl / "1.jpg") as im:
        assert im.format == "JPEG" and im.size == (1080, 1350)
    assert not list(kl.glob("*.png"))
    v, tur = K.album(tmp_path, -100, 7)
    assert tur.startswith("multipart/form-data; boundary=") and v.count(b"Content-Type: image/jpeg") == 1
    assert b'attach://1' in v and b'message_thread_id' in v
    assert [x["yon"] for x in K.paylasilacak([{"yon": -1}, {"yon": 1}, {"yon": -1}])] == [-1, -1]
