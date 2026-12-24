"""ilk_saat ve olcu_ilk_saat: 11:00 sonrasına bakmama, elle hesap, bayat sabit, tek kayıt, kör sayım (23.12.2026). Canlı veriye dokunmaz."""
import datetime as dt
import json
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import ilk_saat as I  # noqa: E402
import olcu_ilk_saat as O  # noqa: E402

M = I._oku(I.MODEL)
G = "2027-01-05"


def dakikalar():
    return ["09:56"] + [f"{m // 60:02d}:{m % 60:02d}" for m in range(601, 1081)] + ["18:10"]


def gun(n=45, ilk=.01, sonra=.004, onceki="2027-01-04"):
    """n hisse; ilk saat aralığı `ilk` (log), sonrası 100 çevresinde `sonra`."""
    f, o = {}, {}
    for i in range(n):
        h = f"H{i:02d}"; f[h], o[h] = {}, {}
        for j, k in enumerate(dakikalar()):
            a = (ilk if "10:00" < k <= "11:00" else sonra) / 2 * (1 if j % 2 else -1); p = 100 * np.exp(a); f[h][k] = 100.0; o[h][k] = [100.0, max(p, 100.0), min(p, 100.0)]
    return {"f": f, "ohl": o, "onceki_tarih": {h: onceki for h in f}}


def sabit(n=45, son="2027-01-04", r20=.005):
    return {"son_gun": son, "h": {f"H{i:02d}": [100.0, -3.9, .03, r20] for i in range(n)}}


def test_oran_ve_ihtimal_elle():
    d = I.bugun(G, sabit(), M, gun()); oran, P, p0, p1 = d["h"]["H00"]; x2 = np.log(2)
    assert oran == 2.0 and P == 100.0
    z = np.maximum.accumulate(M["z"]); q = np.linspace(0, 1, len(z)); f = lambda s: round(100 * float(1 - np.interp(1 / np.exp(s), z, q)))
    assert p0 == f(-3.9) and p1 == f(-3.9 + M["b"][8] * x2 + M["b"][9] * (x2 - np.log(1.25))) and p1 > p0


def test_onbirden_sonrasi_sonucu_degistirmez():
    a, b = gun(), gun(sonra=.09)
    for h in b["f"]:
        for k in b["f"][h]:
            if k > "11:00":
                b["f"][h][k] = 140.0
    assert I.bugun(G, sabit(), M, a) == I.bugun(G, sabit(), M, b)


def test_ilk_saat_bitmeden_ve_bayat_sabitle_yazmaz():
    j = gun()
    for h in j["f"]:
        j["f"][h] = {k: v for k, v in j["f"][h].items() if k <= "11:00"}
    assert I.bugun(G, sabit(), M, j) is None
    with pytest.raises(ValueError):
        I.bugun(G, sabit(son="2026-12-31"), M, gun())


def test_bolunme_ve_eksik_dakika_atlanir():
    s = sabit(); s["h"]["H00"][0] = 200.0; j = gun(); j["ohl"]["H01"] = {k: v for k, v in j["ohl"]["H01"].items() if k > "10:45"}
    h = I.bugun(G, s, M, j)["h"]; assert "H00" not in h and "H01" not in h and "H02" in h


def test_site_yalniz_esigi_gecen_ve_istenen_hisse():
    d = {"gun": G, "h": {"A": [1.99, 1, 40, 50], "B": [2.0, 1, 40, 60], "C": [3.0, 1, 40, 70]}}
    assert list(I.site(d)["h"]) == ["B", "C"] and list(I.site(d, {"A", "C"})["h"]) == ["C"]


def test_dakikadan_saate_bitis_dakikasi():
    j = {"f": {"A": {"09:56": 9, "10:01": 10, "11:00": 11, "11:01": 12, "18:10": 13}}, "ohl": {"A": {"09:56": [9, 9, 9], "10:01": [10, 10.5, 9.9], "11:00": [11, 11.2, 10.8], "11:01": [12, 12, 12], "18:10": [13, 13, 13]}}}
    A = I.saat_dok(j, "A"); assert A[0, 0] == 9 and A[9, 3] == 13 and A[2, 0] == 12
    assert A[1, :4].tolist() == [10, 11.2, 9.9, 11]


def test_kayit_bir_kez_ve_gec_damgasi(tmp_path):
    y = tmp_path / "k.jsonl"; d = {"gun": G, "h": {"A": [2.1, 10.0, 40, 60]}}
    assert I.kaydet(d, y, dt.datetime(2027, 1, 5, 11, 17)) and not I.kaydet({**d, "h": {}}, y, dt.datetime(2027, 1, 5, 11, 22))
    assert I.kaydet({**d, "gun": "2027-01-06"}, y, dt.datetime(2027, 1, 6, 12, 0)); a, b = map(json.loads, y.read_text(encoding="utf-8").splitlines())
    assert "gec" not in a and a["h"] == d["h"] and b["gec"] == 1
    assert I.kaydet(d) is False          # testte gerçek kayda yazılmaz


def test_degme_ve_kor_sayim():
    j = gun(sonra=.004); assert O.degdi(j, "H00", 100.0) is False
    j["ohl"]["H00"]["15:30"] = [100, 102.0, 100]; assert O.degdi(j, "H00", 100.0) is True and O.degdi(j, "H00", 101.0) is False
    j["ohl"]["H01"] = {k: v for k, v in j["ohl"]["H01"].items() if k < "13:00"}; assert O.degdi(j, "H01", 100.0) is None
    kart = {"baslangic": "2027-01-05", "haric": []}; v = {"H00": [2.5, 100.0, 40, 60], "H02": [1.4, 100.0, 40, 45], "DIS": [3.0, 100.0, 40, 70]}
    K = [{"gun": "2027-01-04", "h": v}, {"gun": G, "h": v}, {"gun": "2027-01-06", "h": v, "gec": 1}]
    assert [(x["gun"], x["h"], x["y"]) for x in O.olaylar(K, kart, {"H00", "H02"}, lambda g: j)] == [(G, "H00", True)]


def test_hukum_kapisi():
    r = {"fark": .2, "t": 4.0, "yari": [.1, .3]}
    assert O.hukum(r, 3.2) == "KABUL" and O.hukum(r, 4.1) == "BELIRSIZ" and O.hukum({**r, "yari": [-.01, .4]}, 3.2) == "BELIRSIZ" and O.hukum({**r, "fark": .05}, 3.2) == "RED"


def test_portal_alani_bir_kez_hesaplanir(monkeypatch):
    import akd30_portal as P
    say = []; monkeypatch.setattr(I, "canli", lambda g: say.append(g) or {"gun": g, "h": {}}); monkeypatch.setattr(P, "_ILKS", {"gun": None, "d": None, "t": 0.0})
    assert P.ilks_yuk(G, "11:00") is None and P.ilks_yuk(None, "12:00") is None and not say
    assert P.ilks_yuk(G, "11:20") == P.ilks_yuk(G, "11:25") == {"gun": G, "h": {}} and say == [G]


def test_portal_hatada_susar_ve_bekler(monkeypatch):
    import akd30_portal as P
    say = []
    def boz(g): say.append(g); raise ValueError("sabit yok")
    monkeypatch.setattr(I, "canli", boz); monkeypatch.setattr(P, "_iz", lambda m: None); monkeypatch.setattr(P, "_ILKS", {"gun": None, "d": None, "t": 0.0})
    assert P.ilks_yuk(G, "11:20") is None and P.ilks_yuk(G, "11:25") is None and len(say) == 1


def test_model_kartin_muhurledigi_model():
    import hashlib
    kart = I._oku(O.KART); assert hashlib.sha256(I.MODEL.read_bytes()).hexdigest() == kart["model_sha256"]
    assert f"{M['ogrenme'][2]:,}".replace(",", ".") in kart["metrik"] and kart["baslangic"] == "2026-12-24"
