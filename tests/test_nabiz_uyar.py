"""O6 W6 (16.12.2026): nabız/A06 uyarısı ağ kesintisinde kaybolmasın, spam da olmasın.

_uyar gönderim sonucunu döndürür; nabız kodu yalnız gidince 'uyarildi'ya ekler, gitmeyeni sonraki turda yeniden dener
(kod başına günde en çok UYARI_DENEME). Gerçek Telegram'a gitmez: takas_radar.telegram sys.modules'te sahtelenir.
"""
from __future__ import annotations

import datetime as dt
import json
import sys
import types
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import akd30_canli as c  # noqa: E402
import akd30_nabiz as N  # noqa: E402

BUGUN = dt.datetime(2026, 12, 15, 13, 40)   # Salı seans içi
GUN = dt.datetime(2026, 12, 16, 9, 55, 12)


def _kur(tmp):   # test_nabiz._kur kalıbı: ileri atlamış sinyal durumu -> tek sorun "sinyal_ileri"
    v, p = tmp / "veri", tmp / "pano"; v.mkdir(); p.mkdir()
    (v / "sinyal_durum.json").write_text(json.dumps({"gun": "2026-12-15", "son_m": 1080}))
    (p / "kurum_profil.json").write_text(json.dumps({"uretim": "2026-12-15T09:00:00"}))
    return v, p


def _gonderici(sonuclar):
    """Sıradaki sonucu döner (False = gitmedi); bitince True. Çağrıları kaydeder."""
    giden = []

    def uyar(m):
        giden.append(m)
        return sonuclar.pop(0) if sonuclar else True
    return uyar, giden


def _tur(tmp, uyar, v, p, dk=0):
    c_ = tmp / "nabiz.json"
    nm = N.tur("13:40", uyar=uyar, simdi=BUGUN + dt.timedelta(minutes=dk), cikti=c_, pano=p, veri=v)
    return nm, json.loads(c_.read_text(encoding="utf-8"))


# --- akd30_nabiz.tur ---------------------------------------------------------------------------------------------------

def test_gitmeyen_uyarildiya_girmez_aralik_dolunca_yeniden_denenir(tmp_path):
    v, p = _kur(tmp_path)
    uyar, giden = _gonderici([False, True])
    nm, d = _tur(tmp_path, uyar, v, p)
    assert len(giden) == 1 and d["uyarildi"] == [] and d["deneme"] == {"sinyal_ileri": [1, round(BUGUN.timestamp())]}
    assert "gitmedi" not in nm
    for dk in (1, 4):                                           # aralık (5 dk) dolmadan: denenmez, hakkı yanmaz
        _, d = _tur(tmp_path, uyar, v, p, dk)
        assert len(giden) == 1 and d["deneme"]["sinyal_ileri"][0] == 1
    nm, d = _tur(tmp_path, uyar, v, p, 5)                       # aralık doldu: yeniden dener, bu kez gider
    assert len(giden) == 2 and d["uyarildi"] == ["sinyal_ileri"]
    _tur(tmp_path, uyar, v, p, 11)                              # gittikten sonra tekrar yok
    assert len(giden) == 2


def test_uc_deneme_10_dkya_yayilir_sonra_durur_ve_loga_not_duser(tmp_path):
    v, p = _kur(tmp_path)
    zaman = []
    uyar0, giden = _gonderici([False] * 10)

    def uyar(m):
        zaman.append(dk)
        return uyar0(m)
    notlar = []
    for dk in range(31):                                        # her dakika bir tur (tur p50 1 dk)
        notlar.append(_tur(tmp_path, uyar, v, p, dk)[0])
    d = json.loads((tmp_path / "nabiz.json").read_text(encoding="utf-8"))
    assert zaman == [0, 5, 10] and len(giden) == N.UYARI_DENEME == 3            # 3 deneme 10 dk'ya yayıldı
    assert d["uyarildi"] == [] and d["deneme"]["sinyal_ileri"][0] == 3
    assert [i for i, n in enumerate(notlar) if "3 denemede gitmedi: sinyal_ileri" in n] == [10]   # tek kez, 3. denemede
    assert d["sorun"] and notlar[-1] == "nabız 1 sorun"


def test_basarida_bir_kez_ve_deneme_alani_yazilmaz(tmp_path):
    v, p = _kur(tmp_path)
    uyar, giden = _gonderici([])
    for i in range(3):
        _, d = _tur(tmp_path, uyar, v, p, i)
    assert len(giden) == 1 and d["uyarildi"] == ["sinyal_ileri"] and "deneme" not in d   # alanlar eskisiyle aynı
    assert set(d) == {"gun", "an", "sorun", "uyarildi", "t", "t0"}


def test_turda_ilk_gonderim_duserse_kalan_kodlar_denenmez_sayilmaz(tmp_path):
    v, p = _kur(tmp_path)
    (p / "kurum_profil.json").write_text(json.dumps({"uretim": "2026-12-02T09:00:00"}))   # + profil_bayat: iki sorun
    uyar, giden = _gonderici([False])
    _, d = _tur(tmp_path, uyar, v, p)
    assert len(d["sorun"]) == 2 and len(giden) == 1 and list(d["deneme"]) == [d["sorun"][0]["kod"]] and d["uyarildi"] == []
    _, d = _tur(tmp_path, uyar, v, p, 5)                        # aralık doldu, ağ geldi: ikisi de gider
    assert len(giden) == 3 and d["uyarildi"] == sorted(s["kod"] for s in d["sorun"])


def test_ertesi_gun_deneme_sifirlanir_ve_bozuk_alan_dusurmez(tmp_path):
    v, p = _kur(tmp_path)
    c_ = tmp_path / "nabiz.json"
    c_.write_text(json.dumps({"gun": "2026-12-14", "uyarildi": [], "deneme": {"sinyal_ileri": [3, 0]}}), encoding="utf-8")
    uyar, giden = _gonderici([])
    _, d = _tur(tmp_path, uyar, v, p)
    assert len(giden) == 1 and d["uyarildi"] == ["sinyal_ileri"]
    c_.write_text(json.dumps({"gun": "2026-12-15", "uyarildi": [], "deneme": ["bozuk"]}), encoding="utf-8")
    _, d = _tur(tmp_path, uyar, v, p)
    assert len(giden) == 2 and d["uyarildi"] == ["sinyal_ileri"]


# --- akd30_canli._uyar -------------------------------------------------------------------------------------------------

def _sahte_telegram(monkeypatch, mesaj):
    m = types.ModuleType("takas_radar.telegram")
    m.mesaj = mesaj
    monkeypatch.setitem(sys.modules, "takas_radar.telegram", m)


def test_uyar_basari_true(monkeypatch):
    giden = []
    _sahte_telegram(monkeypatch, lambda metin: giden.append(metin))   # gerçek sözleşme: başarıda None döner
    assert c._uyar("deneme") is True and giden == ["AKD30 gün içi döngü: deneme"]


def test_uyar_ag_hatasi_false_istisna_yok(monkeypatch, capsys):
    def ag_yok(metin):
        raise TimeoutError("timed out")
    _sahte_telegram(monkeypatch, ag_yok)
    assert c._uyar("deneme") is False
    assert "uyarı gönderilemedi: TimeoutError" in capsys.readouterr().out


def test_uyar_telegram_modulu_import_edilemezse_false_istisna_yok(monkeypatch, capsys):
    monkeypatch.setitem(sys.modules, "takas_radar.telegram", None)   # import -> ImportError
    assert c._uyar("deneme") is False
    assert "uyarı gönderilemedi: ModuleNotFoundError" in capsys.readouterr().out


def test_nabiz_gercek_uyar_ile_ag_yokken_dongu_durmaz(tmp_path, monkeypatch):
    def ag_yok(metin):
        raise OSError("ağ yok")
    _sahte_telegram(monkeypatch, ag_yok)
    v, p = _kur(tmp_path)
    for i in range(4):
        _, d = _tur(tmp_path, c._uyar, v, p, 5 * i)
    assert d["uyarildi"] == [] and d["deneme"]["sinyal_ileri"][0] == 3


# --- A06 giris_yok_uyar ------------------------------------------------------------------------------------------------

def _giris_taklit(monkeypatch, sonuclar):
    uyar, giden = _gonderici(sonuclar)
    monkeypatch.setattr(c, "_uyar", uyar)
    c._giris["kontrol"] = False
    return giden


def test_girisyok_gitmezse_sonraki_baslatmada_tekrar_dener_ucte_durur(tmp_path, monkeypatch):
    giden = _giris_taklit(monkeypatch, [False] * 10)
    b = tmp_path / "giris_yok.json"
    sonuc = [c.giris_yok_uyar(c.GirisYok("x"), b, GUN + dt.timedelta(minutes=5 * i)) for i in range(5)]
    d = json.loads(b.read_text(encoding="utf-8"))
    assert sonuc == [False] * 5 and len(giden) == c.GIRIS_DENEME == 3
    assert d["uyarildi"] is None and d["deneme"] == 3 and d["say"] == 5
    assert c.giris_duzeldi(b, GUN + dt.timedelta(minutes=30)) is False and len(giden) == 3   # düşüş gitmediyse "düzeldi" de yok


def test_girisyok_bir_gitmeyip_sonra_gider_ve_duzeldi_bir_kez(tmp_path, monkeypatch):
    giden = _giris_taklit(monkeypatch, [False])
    b = tmp_path / "giris_yok.json"
    assert c.giris_yok_uyar(c.GirisYok("x"), b, GUN) is False
    assert c.giris_yok_uyar(c.GirisYok("x"), b, GUN + dt.timedelta(minutes=5)) is True
    assert c.giris_yok_uyar(c.GirisYok("x"), b, GUN + dt.timedelta(minutes=10)) is False
    d = json.loads(b.read_text(encoding="utf-8"))
    assert len(giden) == 2 and d["uyarildi"] == "10:00:12" and d["deneme"] == 2
    assert c.giris_duzeldi(b, GUN + dt.timedelta(minutes=20)) is True and "düzeldi" in giden[-1]
