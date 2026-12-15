"""A07 (16.12.2026): ta_bolge veri kaynağı etiketi gerçek kaynağı yazar (eskiden önbellek anahtarı "tv"den türüyordu,
TV askıdayken de hep "[tv]"). tamotor'a dokunulmaz: tvsiz.py'nin "kaynak" alanı okunur. Log satır biçimi aynı."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import akd30_ta_bolge as B  # noqa: E402
import tur_defteri as T  # noqa: E402


def tv(iv):
    return ("tv", "BIST:THYAO", iv, "60d")


FIN, FINY, YAH = "Fintables (TV askıda)", "Fintables+Yahoo (TV askıda)", "Yahoo (TV askıda)"


def et(cache, askida=True, iz=False):
    return B.kaynak_etiket(cache, askida=askida, yahoo_izi=iz)


def test_tv_acik_eski_etiketle_ayni():
    assert et({tv("5m"): {"kaynak": "TradingView"}, tv("1d"): {"kaynak": "TradingView"}}, askida=False) == "tv"
    assert et({tv("5m"): {"kaynak": "TradingView"}, tv("1d"): None}, askida=False) == "tv+yahoo"
    assert et({("THYAO.IS", "5m", "60d"): {"t": []}}, askida=False) == "yahoo"    # "tv" anahtarı hiç yok


def test_tvsiz_fintables():
    assert et({tv("5m"): {"kaynak": FIN}, tv("1d"): {"kaynak": FINY}}) == "fintables"   # Yahoo yalnız eski gövde


def test_tvsiz_yahoo_dususu():
    assert et({tv("5m"): {"kaynak": YAH}, tv("1d"): {"kaynak": FIN}}) == "fintables+yahoo"
    assert et({tv("5m"): {"kaynak": YAH}, tv("15m"): {"kaynak": YAH}}) == "yahoo"
    assert et({tv("5m"): None, tv("1d"): {"kaynak": FIN}, ("THYAO.IS", "5m", "60d"): {"t": []}}) == "fintables+yahoo"


def test_alan_yok_yedek():
    c = {tv("5m"): {"t": []}}
    assert et(c, askida=False) == "tv"
    assert et(c, askida=True, iz=False) == "fintables"
    assert et(c, askida=True, iz=True) == "yahoo"


def test_binance_ve_bilinmeyen():
    assert et({tv("5m"): {"kaynak": "Binance"}}) == "binance"
    assert et({tv("5m"): {"kaynak": "Garip Kaynak]"}}) == "garip"


def test_varsayilan_salter_okunur(tmp_path, monkeypatch):
    monkeypatch.setattr(B, "TV_ASKIDA", tmp_path / "TV_ASKIDA.txt")
    assert B.kaynak_etiket({tv("5m"): {"t": []}}, yahoo_izi=False) == "tv"
    (tmp_path / "TV_ASKIDA.txt").write_text("x", encoding="utf-8")
    assert B.kaynak_etiket({tv("5m"): {"t": []}}, yahoo_izi=False) == "fintables"


def test_olgu_al_gercek_etiket(monkeypatch):
    iv = {"1D": "1d", "1H": "60m", "15m": "15m", "5m": "5m"}

    class Kay:
        def __init__(self, sem):
            self.cache = {}

        def seri(self, tf):
            self.cache[tv(iv[tf])] = {"kaynak": YAH if tf == "5m" else FIN}
            return tf

    class K:
        class V:
            Kaynak = Kay

        @staticmethod
        def _hatali_mum_temizle(s):
            return s

        @staticmethod
        def olgular(s):
            return {"tf": s}

    monkeypatch.setattr(B, "_KLON", K)
    D, k = B.olgu_al("THYAO", ["15m", "5m"])
    assert set(D) == {"15m", "5m"} and k == "fintables+yahoo"


def test_log_satiri_bicimi_ve_sayilabilir(capsys):
    c = {"gun": "2026-12-16", "uretim": "10:01:12", "kip": "hizli", "sure_sn": 80.1, "import_sn": 9.0, "hatalar": {},
         "hisseler": {"THYAO": {"fiyat": 338.5, "veri": "fintables+yahoo", "bolgeler": [{"tf": "5m"}]}}}
    B.ozet(c, ["THYAO"])
    out = capsys.readouterr().out.splitlines()
    assert out[0].startswith("gün 2026-12-16 üretim 10:01:12 kip hizli süre 80.1 sn (import 9.0) hata 0")
    assert out[1] == "THYAO 338.5 [fintables+yahoo] bölge 1 {'5m': 1}"
    assert T._TA_SEM.match(out[1]).group(2) == "fintables+yahoo" and T._TA_BAS.match(out[0])


def test_docstring_guncel():
    assert "BIST mumları TradingView;" not in B.__doc__ and "TV askıda" in B.__doc__
