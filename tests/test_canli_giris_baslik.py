"""A06 + A11 (16.12.2026, akd30_canli).

A06: giriş düşünce (GirisYok) Telegram günde BİR kez; görev 5 dk'da bir yeniden başlasa da ikinci mesaj yok (bayrak dosyası).
     Gerçek Telegram'a gitmez: _uyar taklit edilir.
A11: satır biçimi değişmez; günün ilk sürecinde tek '[=== YYYY-MM-DD ===]' başlığı. Başlık nabız eski-satır korumasını
     (akd30_nabiz.py:61-63) ve tarama_4x20 ölçüm betiklerinin ^\\[HH:MM okumasını bozmaz.
"""
import datetime as dt
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import akd30_canli as c  # noqa: E402
import akd30_nabiz as N  # noqa: E402

GUN = dt.datetime(2026, 12, 16, 9, 55, 12)


def _taklit(monkeypatch):
    giden = []
    monkeypatch.setattr(c, "_uyar", lambda m: giden.append(m))
    c._giris["kontrol"] = False
    return giden


def test_girisyok_gunde_bir_kez(tmp_path, monkeypatch):
    giden = _taklit(monkeypatch)
    b = tmp_path / "giris_yok.json"
    hata = c.GirisYok("Fintables verisi gelmedi. Giriş düşmüş olabilir: `python -m takas_radar takas-giris`.")
    assert c.giris_yok_uyar(hata, b, GUN) is True
    assert c.giris_yok_uyar(hata, b, GUN + dt.timedelta(minutes=5)) is False   # görev 5 dk sonra yeniden başladı
    assert c.giris_yok_uyar(hata, b, GUN + dt.timedelta(minutes=10)) is False
    assert len(giden) == 1 and "giriş yok" in giden[0] and "takas-giris" in giden[0]
    d = json.loads(b.read_text(encoding="utf-8"))
    assert d["gun"] == "2026-12-16" and d["say"] == 3 and d["uyarildi"] == "09:55:12" and d["son"] == "10:05:12"


def test_ertesi_gun_yeniden_uyarir(tmp_path, monkeypatch):
    giden = _taklit(monkeypatch)
    b = tmp_path / "giris_yok.json"
    c.giris_yok_uyar(c.GirisYok("x"), b, GUN)
    assert c.giris_yok_uyar(c.GirisYok("x"), b, GUN + dt.timedelta(days=1)) is True
    assert len(giden) == 2 and json.loads(b.read_text(encoding="utf-8"))["say"] == 1


def test_duzeldi_bir_kez_ve_uyari_yoksa_sus(tmp_path, monkeypatch):
    giden = _taklit(monkeypatch)
    b = tmp_path / "giris_yok.json"
    assert c.giris_duzeldi(b, GUN) is False and giden == []          # bugün düşüş yok: sessiz
    c._giris["kontrol"] = False
    c.giris_yok_uyar(c.GirisYok("x"), b, GUN)
    assert c.giris_duzeldi(b, GUN + dt.timedelta(minutes=20)) is True
    c._giris["kontrol"] = False                                       # yeni süreç gibi
    assert c.giris_duzeldi(b, GUN + dt.timedelta(minutes=25)) is False
    assert c.giris_yok_uyar(c.GirisYok("x"), b, GUN + dt.timedelta(hours=2)) is False   # aynı gün yine düştü: tekrar yok
    assert len(giden) == 2 and "düzeldi" in giden[1]


def test_bayrak_bozuksa_yine_uyarir(tmp_path, monkeypatch):
    giden = _taklit(monkeypatch)
    b = tmp_path / "giris_yok.json"
    b.write_text("{bozuk", encoding="utf-8")
    assert c.giris_yok_uyar(c.GirisYok("x"), b, GUN) is True and len(giden) == 1


def test_gun_basligi_yalniz_gunun_ilk_surecinde(tmp_path, capsys):
    log = tmp_path / "akd30_canli.log"
    assert c.gun_basligi(log, GUN) == "[=== 2026-12-16 ===]"           # log yok
    log.write_text("[18:15:00] seans bitti, çıkılıyor\n", encoding="utf-8")
    dun = (GUN - dt.timedelta(days=1)).timestamp()
    os.utime(log, (dun, dun))
    assert c.gun_basligi(log, GUN) == "[=== 2026-12-16 ===]"           # son yazım dün
    bugun = GUN.timestamp()
    os.utime(log, (bugun, bugun))
    assert c.gun_basligi(log, GUN + dt.timedelta(minutes=5)) is None   # aynı gün yeniden başlayan süreç
    assert capsys.readouterr().out.splitlines() == ["[=== 2026-12-16 ===]"] * 2


def test_baslik_log_okuyucularini_bozmaz(tmp_path):
    s = "[=== 2026-12-16 ===]"
    # tarama_4x20/bosluk.py:5,10, imza.py:5,19,25, logparse.py:3 kalıpları: başlık hiçbirine uymaz
    for k in (r"^\[(\d\d):(\d\d)(?::(\d\d))?\]", r"^\[\d\d:\d\d\] \d+/30", r"^\[(\d\d):(\d\d)", r"^\[09:5\d\] "):
        assert not re.match(k, s)
    assert "hata:" not in s
    # nabız: başlık eklenince sonuç değişmez (eski-satır koruması s[3:4]==':' başlığı saatli satır sanmaz)
    v, p = tmp_path / "veri", tmp_path / "pano"
    v.mkdir(); p.mkdir()
    (v / "sinyal_durum.json").write_text(json.dumps({"gun": "2026-12-15", "son_m": 13 * 60 + 39}))
    (p / "kurum_profil.json").write_text(json.dumps({"uretim": "2026-12-15T09:00:00"}))
    an = dt.datetime(2026, 12, 15, 13, 40)
    eski = ["[11:00] x | kurum_profil: HATA OverflowError"]
    assert N.kontrol(an, p, v, log_son=[s] + eski) == N.kontrol(an, p, v, log_son=eski) == []
    assert N.kontrol(an, p, v, log_son=[s]) == []
