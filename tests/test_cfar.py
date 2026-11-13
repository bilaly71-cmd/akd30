"""13.11 U2: CFAR gölge eşiği (akd30_cfar) + alarm etiketi + karne ayrımı (sentetik)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import akd30_alarm as A  # noqa: E402
import akd30_cfar as C  # noqa: E402
import akd30_karne as K  # noqa: E402

MN = 1e6
TABLO = {"esik": {"THYAO": {"ani": [0.02, 0.03, 0.04, 0.05], "donus": [None, 0.1, 0.1, 0.1]}},
         "havuz": {"30": {"donus": [0.2, 0.2, 0.2, 0.2], "faz": [0.3, 0.3, 0.3, 0.3]}}, "grup": {}}


def test_yuzdelik_ve_p():
    x = [i / 100 for i in range(100)]
    assert C.yuzdelik(x, 0.05) == 0.94
    assert C.yuzdelik(x, 0.001) == 0.99          # beklenen aşım < 1 → en büyük
    assert C.yuzdelik([], 0.1) is None
    # 1/gün ÷ (4 aile × 4 dilim) × W/dilim_dk
    assert abs(C.p_hedef("ani", 1) - 1 / 16 / 120) < 1e-12
    assert abs(C.p_hedef("donus", 1) - 15 / 16 / 120) < 1e-12
    assert C.p_hedef("ani", 1, "100") == 5 * C.p_hedef("ani", 1)
    assert C.dilim(10 * 60 + 14) is None and C.dilim(11 * 60) == 0 and C.dilim(18 * 60 + 5) == 3


def test_etiket_hisse_havuz_ve_disari(monkeypatch):
    monkeypatch.setattr(C, "TABLO_ZORLA", TABLO)
    a = {"an": "12:30", "tip": "ani_alis", "hisse": "THYAO", "hacim_pay": 0.035}
    assert C.etiket(a, 1e9) == {"esik": 0.03, "gecti": 1}
    assert C.etiket(dict(a, hacim_pay=0.01), 1e9)["gecti"] == 0
    # dönüş: |son15| / hacim; 10-12 diliminde hisse eşiği yok → havuz
    d = {"an": "10:30", "tip": "satis_alisa", "hisse": "THYAO", "son15_tl": -150 * MN, "hacim_pay": 0.5}
    assert C.etiket(d, 1e9) == {"esik": 0.2, "gecti": 0}
    assert C.etiket(dict(d, an="13:00"), 1e9) == {"esik": 0.1, "gecti": 1}
    assert C.etiket({"an": "12:00", "tip": "piyasa_donusu", "hisse": "PİYASA"}, 1e9) is None
    assert C.etiket(dict(a, an="10:00"), 1e9) is None                     # dilim dışı
    assert C.etiket({"an": "12:00", "tip": "ayrisma", "hisse": "X", "hacim_pay": 1}, 1e9) is None   # eşik yok


def test_motor_alarmi_cfar_alani(monkeypatch):
    monkeypatch.setattr(C, "TABLO_ZORLA", TABLO)
    m = A.Motor("2026-01-05")
    m.hv["THYAO"] = 1e9
    a = m._alarm("12:30", "ani_alis", "THYAO", "MLB", 80 * MN, None, 80 * MN, None, 0, 0.08, "deneme", "x")
    assert a["cfar"] == {"esik": 0.03, "gecti": 1}
    assert a["tip"] == "ani_alis" and a["hacim_pay"] == 0.08            # alarm kendisi aynı
    monkeypatch.setattr(C, "TABLO_ZORLA", None)
    monkeypatch.setattr(C, "ESIK_YOL", Path(__file__).parent / "_yok_cfar.json")
    b = m._alarm("12:31", "ani_alis", "THYAO", "MLB", 80 * MN, None, 80 * MN, None, 0, 0.08, "deneme", "y")
    assert "cfar" not in b                                               # tablo yoksa etiket yok, hata yok


def test_ornekler_sentetik():
    ciz = []
    for i in range(40):   # 11:00'den 40 dk; MLB her dk +10 mn, 20. dk'da +100 mn
        an = A.an_str(11 * 60 + i)
        net = 10 * MN * i + (90 * MN if i >= 20 else 0)
        ciz.append((an, {"THYAO": [["MLB", 0, net], ["GRM", 0, -net / 2]]}, {"THYAO": 1e9}, None))
    o = C.ornekler("x", ciz)
    ani = o[("THYAO", "ani", 0)]
    assert len(ani) == 39 and max(ani) == 0.1 and min(ani) == 0.01
    assert ("THYAO", "faz", 0) in o and ("THYAO", "ayr", 0) in o
    t = C.tablo_kur({"g": o}, ["g"])
    assert t["havuz"]["30"]["ani"][0] == 0.1                             # az örnek → havuz, uç = en büyük


def test_karne_cfar_ayri():
    def r(g, getiri, fazla):
        return {"yon": "yukari", "tip": "ani_alis", "cfar": {"esik": 0.1, "gecti": g},
                "u": {"30": {"durum": "tamam", "getiri": getiri, "fazla": fazla, "isabet": getiri > 0,
                             "isabet_fazla": fazla > 0}}}
    s = [r(1, 0.2, 0.1), r(1, -0.1, 0.05), r(0, -0.3, -0.2), {"yon": "asagi", "tip": "ta", "u": {}}]
    o = K.cfar_ozet(s, "30")
    assert o["1"]["n"] == 2 and o["1"]["isabet"] == 1 and o["1"]["ort_fazla_yonlu"] == 0.075
    assert o["0"]["n"] == 1 and o["etiketsiz"] == 1
    k = K._cfar_kisa(o)
    assert k["1"]["n"] == 2 and k["etiketsiz"] == 1
    assert K._cfar_kisa({"1": {"n": 0}, "0": {"n": 0}}) is None
