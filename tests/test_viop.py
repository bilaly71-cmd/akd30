import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import akd30_viop as v  # noqa: E402


def test_vade():
    b = dt.date(2026, 11, 5)
    assert v.vadeler(b) == [("1126", dt.date(2026, 11, 30)), ("1226", dt.date(2026, 12, 31))]
    assert v.vadeler(b, cift=True) == [("1226", dt.date(2026, 12, 31)), ("0227", dt.date(2027, 2, 26))]
    assert v.vadeler(dt.date(2026, 12, 1))[0][0] == "1226"
    assert v.vade_sonu(2027, 1) == dt.date(2027, 1, 29)


def _f(c, t=1_000_000):
    return {"t": [t], "c": [c], "rt": True}


def test_hesap():
    simdi = dt.datetime(2026, 11, 5, 14, 0)
    fiyat = {}
    for k in v.PAY:   # tümü %3 yakın, %6 t+1
        fiyat[k] = _f(100.0)
        fiyat[f"F_{k}1126"] = _f(103.0)
        fiyat[f"F_{k}1226"] = _f(106.0)
    fiyat["F_KCHOL1126"] = _f(101.0)   # faizin altında
    fiyat["XU030"] = _f(10000.0)
    fiyat["F_XU0301226"] = _f(10500.0)
    fiyat["F_XU0300227"] = _f(10900.0)
    kap = {"TCELL": [{"k": "TCELL", "t": "2026-12-09", "net": 3.0, "verim": 3, "kesin": True}]}
    s = v.hesapla(fiyat, simdi, kap, {"MGROS": {"aylar": [11], "gecmis": [], "verim": 0.7}})
    r = {x["k"]: x for x in s["satir"]}
    assert r["AKBNK"]["v"][0]["fark"] == 3.0 and r["AKBNK"]["v"][1]["fark"] == 6.0
    assert abs(r["AKBNK"]["roll"] - 2.913) < 0.01
    assert s["faiz"] == round(3.0 * 365 / 25, 2)
    assert r["KCHOL"]["etiket"]["tur"] == "ucuz" and r["KCHOL"]["v"][0]["ima_tl"] == 2.0
    assert r["TCELL"]["tem"][0]["vade"] == "t+1" and abs(r["TCELL"]["v"][1]["sapma"] - 2.28) < 0.01
    assert r["MGROS"]["pot"]["vade_ici"] is True
    assert r["XU030"]["v"][0]["fark"] == 5.0 and r["XU030"]["endeks"]
    assert r["AKBNK"]["etiket"]["tur"] == "normal"
    assert v.kademe(1.65) == 0.01 and v.kademe(301) == 0.25 and v.kademe(14000) == 2.5


def test_kademe_etiket():
    r = {"endeks": False, "kademe": 0.606, "tem": None,
         "v": [{"fark": 0.6, "bayat": False, "sapma": -1.2}]}
    assert v.etiket(r)["tur"] == "kademe"
    r["kademe"] = 0.05
    assert v.etiket(r)["tur"] == "ucuz"
