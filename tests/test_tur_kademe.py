"""A12 tur kademesi (16.12.2026): ağır adımlar ardışık turlara, AYNI iş parçacığında dağılır.
Ölçülen: (1) kapanış bloğu karne -> gün sonu -> arsi üç tura bölünür, sıra ve her adım bir kez; (2) bekleyen varken
aynı turda ikinci ağır adım (düz 5 dk karnesi dahil) çalışmaz -> aynı dosyaya aynı anda iki yazıcı olamaz;
(3) kademe hiç iş parçacığı açmaz; (4) süreç biterken bekleyen adımlar sırayla biter; (5) hata kademeyi durdurmaz;
(6) taze oturumun ilk turunda BIST100 kurum ucu bir tur sonraya kalır; (7) kapanış öncesi davranış eskisiyle aynı.
Gerçek modüller çağrılmaz: akd30_karne / akd30_gunsonu / akd30_rsi_alarm sys.modules'te taklit edilir (canlı dosya yok).
"""
import sys
import threading
import types
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import akd30_canli as c  # noqa: E402

BIST30 = list(c.akd30_anlik.BIST30)


@pytest.fixture
def kayit(monkeypatch):
    olay = []   # (ad, "gir"/"cik", iş parçacığı adı)

    def sahte(ad, donus, hata=False):
        def f(*a, **k):
            olay.append((ad, "gir", threading.current_thread().name))
            if hata:
                olay.append((ad, "cik", threading.current_thread().name))
                raise RuntimeError("deneme")
            olay.append((ad, "cik", threading.current_thread().name))
            return donus
        return f

    def kur(gunsonu_hata=False):
        monkeypatch.setitem(sys.modules, "akd30_karne", types.SimpleNamespace(guncelle=sahte("karne", "karne ok")))
        monkeypatch.setitem(sys.modules, "akd30_gunsonu", types.SimpleNamespace(tur=sahte("gunsonu", "gün sonu ok", gunsonu_hata)))
        monkeypatch.setitem(sys.modules, "akd30_rsi_alarm", types.SimpleNamespace(gunluk=sahte("arsi", "arsi ok")))
        return olay

    monkeypatch.setattr(c, "_karne", {"ilk": False, "kapanis": False, "bekleyen": []})
    monkeypatch.setattr(c, "_kademe", {"taze": True})
    return kur


def _adlar(olay):
    return [a for a, y, _ in olay if y == "gir"]


def test_kapanis_uc_tura_dagilir_sira_ayni(kayit):
    olay = kayit()
    m1 = c.karne_tur("18:10")
    assert _adlar(olay) == ["karne"] and "karne ok" in m1 and "gün sonu" not in m1
    m2 = c.karne_tur("18:11")
    assert _adlar(olay) == ["karne", "gunsonu"] and m2 == " | gün sonu ok"
    m3 = c.karne_tur("18:12")
    assert _adlar(olay) == ["karne", "gunsonu", "arsi"] and m3 == " | arsi ok"
    assert c.karne_tur("18:13") == "" and len(_adlar(olay)) == 3   # kapanış bir kez
    assert c.kapanis_bitir() == ""


def test_bekleyen_varken_tur_basina_tek_agir_adim_ve_ic_ice_yazici_yok(kayit):
    olay = kayit()
    c.karne_tur("18:14")
    c.karne_tur("18:15")   # %5 dakikası: düz karne ile gün sonu AYNI turda çalışmaz, yalnız bekleyen
    assert _adlar(olay) == ["karne", "gunsonu"]
    # gir/çık hep ardışık: bir adım bitmeden diğeri başlamadı (aynı anda iki yazıcı yok)
    assert [y for _, y, _ in olay] == ["gir", "cik"] * (len(olay) // 2)
    assert all(a == b for (a, _, _), (b, _, _) in zip(olay[::2], olay[1::2]))


def test_kademe_is_parcacigi_acmaz(kayit):
    olay = kayit()
    once = set(threading.enumerate())
    for an in ("18:10", "18:11", "18:12"):
        c.karne_tur(an)
    assert set(threading.enumerate()) == once
    assert {t for _, _, t in olay} == {threading.current_thread().name}


def test_cikista_bekleyen_sirayla_biter(kayit):
    olay = kayit()
    c.karne_tur("18:14")
    assert c.kapanis_bitir() == " | gün sonu ok | arsi ok"
    assert _adlar(olay) == ["karne", "gunsonu", "arsi"]
    assert c.kapanis_bitir() == "" and c._karne["bekleyen"] == []


def test_gun_sonu_hatasi_kademeyi_durdurmaz(kayit):
    olay = kayit(gunsonu_hata=True)
    c.karne_tur("18:10")
    assert c.karne_tur("18:11") == " | gün sonu RuntimeError"
    assert c.karne_tur("18:12") == " | arsi ok"
    assert _adlar(olay) == ["karne", "gunsonu", "arsi"]


def test_kapanis_oncesi_davranis_ayni(kayit):
    olay = kayit()
    c._karne["ilk"] = True
    assert "karne ok" in c.karne_tur("10:01")     # ilk tur
    assert c.karne_tur("10:02") == ""             # 5'in katı değil
    assert "karne ok" in c.karne_tur("10:05")
    assert _adlar(olay) == ["karne", "karne"] and c._karne["bekleyen"] == []


def test_taze_oturumda_bist100_bir_tur_sonra(kayit):
    assert c.yuz_vakti(BIST30) is False    # süreç başı / devir / hata dönüşü: ilk tur hafif
    assert c.yuz_vakti(BIST30) is True     # sonraki tur olağan (kurum_tur kendi 5 dk kuralını uygular)
    assert c.yuz_vakti(BIST30) is True
    c._kademe["taze"] = True               # main(): yeni Oturum açılınca
    assert c.yuz_vakti(BIST30) is False


def test_bist30_kapsamayan_koşuda_bist100_yok(kayit):
    c._kademe["taze"] = False
    assert c.yuz_vakti(BIST30[:5]) is False
