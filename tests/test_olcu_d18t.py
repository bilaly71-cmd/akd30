"""17.12.2026: D18T puanlayıcı (araclar/olcu_d18t.py) kart AKD30-D18T-SATICI-1612 tanımına birebir; YALNIZ sentetik veri."""
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

ARACLAR = Path(__file__).resolve().parents[1] / "araclar"
sys.path.insert(0, str(ARACLAR))

import olcu_d18t as D  # noqa: E402
import onkayit as OK  # noqa: E402

KART = OK.kart_oku(D.KART)


def test_kart_sabitleri():
    assert KART["baslangic"] == "2026-12-17" and KART["aile_deneme"] == 53
    assert abs(OK.etkin_kapi(KART) - 2.818) < 1e-3
    assert "20, 60, 100" in KART["kapi"]["kural"] and D.BAKISLAR == (20, 60, 100) and D.SON_BAKIS == 100
    assert "%10,5" in " ".join(KART["haric"]) and D.HAK_T == 0.105
    assert (D.ASG_GUN, D.ASG_OLAY) == (20, 30) and KART["min_gun"] == 20
    assert D.IZ.Z_ESIK == 1.0 and (D.IZ.AC_PENCERE, D.IZ.AC_MIN) == (10, 5)


def test_isaretli_isaret():
    # hisse %1 düştü, XU030 yatay → XU030'un 100 bp gerisinde → işaretli +100 (fren tuttu)
    assert D.isaretli(100.0, 99.0, 10000.0, 10000.0) == pytest.approx(100.0)
    assert D.isaretli(100.0, 101.0, 10000.0, 10050.0) == pytest.approx(-50.0)


@pytest.mark.parametrize("gun,olay,ort,tG,beklenen", [
    (20, 30, 5.0, 3.0, "KABUL"),
    (20, 29, 5.0, 3.0, "BELİRSİZ"),          # olay < 30
    (60, 80, 5.0, 2.81, "BELİRSİZ"),         # kapı 2,818 gevşetilmez
    (20, 10, -1.0, -0.5, "RED"),             # olaylı gün ≥ 20 iken ort ≤ 0 (olay sayısı şartı yok)
    (20, 40, 0.0, 0.0, "RED"),
    (100, 150, 3.0, 0.9, "RED"),             # 100. günde tG < 1
    (19, 40, -5.0, -2.0, "BELİRSİZ"),        # 20 olaylı gün yok
])
def test_hukum_kart_kurali(gun, olay, ort, tG, beklenen):
    z = {"gun": gun, "olay": olay, "ort": ort, "tG": tG}
    assert D.hukum(z, OK.etkin_kapi(KART)) == beklenen


def test_hukum_kart_bitti():
    h = D.hukum({"gun": 100, "olay": 150, "ort": 3.0, "tG": 2.0}, 2.818)
    assert h.startswith("BELİRSİZ") and "yeni sürüm" in h


def test_pencere_bosluk_ve_sonraki_gun():
    tak = ["d01", "d02", "d03", "d04", "d05", "d06", "d07", "d08", "d09", "d10", "d11", "d12"]
    csv = set(tak) - {"d02"}
    assert D.pencere_bosluk("d12", tak, csv)            # d02 son 10 işlem gününde
    assert not D.pencere_bosluk("d13", tak + ["d13"], csv)   # d02 artık 11. gün
    assert D.sonraki_gun("d05", tak) == "d06" and D.sonraki_gun("d12", tak) is None


def test_ilk5_yon_pano_ilk5_ve_yuvarlama():
    satir = [["A", 100], ["B", 90], ["C", 80], ["D", 70], ["E", 60], ["F", 1000],
             ["G", -50], ["H", -40], ["I", -30], ["J", -20], ["K", -10], ["L", -5000]]
    # alıcı ilk 5: F,A,B,C,D (E dışarıda) = 1340; satıcı ilk 5: L,G,H,I,J = -5140 → satici
    g = {"XXX": {"T": satir}, "YYY": {"T": [["A", 10], ["B", -10]]}, "ZZZ": {"U": [["A", 5]]}}
    assert D.ilk5_yon_pano(g, "T", lambda s: s[1]) == {"XXX": "satici"}    # YYY toplam 0 → yönsüz, ZZZ o gün yok


# ---------------------------------------------------------------- sentetik dünya
def is_gunleri(bas, bit):
    d, out = date.fromisoformat(bas), []
    while d <= date.fromisoformat(bit):
        if d.weekday() < 5:
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


GUNLER = is_gunleri("2026-11-02", "2027-03-31")
XU = {f"{m // 60:02d}:{m % 60:02d}": 10000.0 for m in range(600, 1091)} | {"09:56": 10000.0}


class SVeri(D.Veri):
    def __init__(self, ac, fiyat, yon, tak=None, bugun="2027-03-31", simdi_dk=1200, hacim=None):
        self.bugun, self.simdi_dk = bugun, simdi_dk
        self.ac, self.cekildi, self.tak = ac, "2026-12-16T08:18:48", tak or {}
        self._f, self._y, self._h = fiyat, yon, hacim or {}

    def fiyat(self, g):
        return self._f.get(g, {})

    def fiyat_gunleri(self, bas):
        return sorted(g for g in self._f if g >= bas)

    def yon(self, T):
        return self._y.get(T, {})

    def hacim(self, T, hs):
        return self._h.get((T, hs))


def dunya(olay_gunleri, yon_ad="satici", degis=None, sil=()):
    """AAA ve BBB açığa oranı her gün doğrusal artar (z ≈ 1,8 > 1 her gün); CCC 0,100/0,101 salınır (z < 1).
    Olay günü = AAA/BBB'nin ilk-5 yönü olan gün. AAA kapanışı 99,0/99,4 (r +100/+60), BBB 99,5 (r +50), XU030 yatay."""
    ac = {"AAA": {}, "BBB": {}, "CCC": {}}
    fiyat, yon = {}, {}
    for i, g in enumerate(GUNLER):
        ac["AAA"][g] = 0.05 + 0.001 * i
        ac["BBB"][g] = 0.06 + 0.001 * i
        ac["CCC"][g] = 0.100 + 0.001 * (i % 2)
        fiyat[g] = {"XU030": XU, "AAA": {"09:56": 100.0, "12:00": 99.5, "18:10": 99.0 if i % 2 == 0 else 99.4},
                    "BBB": {"09:56": 100.0, "12:00": 99.8, "18:10": 99.5}, "CCC": {"09:56": 50.0, "18:10": 50.0}}
        yon[g] = {"CCC": "satici"} | ({"AAA": yon_ad, "BBB": yon_ad} if g in olay_gunleri else {})
    for (g, s), v in (degis or {}).items():
        fiyat[g][s] = v
    for g in sil:
        fiyat.pop(g, None)
    return ac, fiyat, yon


ILERI = [g for g in GUNLER if g >= "2026-12-17"]


def test_bakis_oncesi_getiri_hesaplanmaz(monkeypatch):
    def yasak(*a, **k):
        raise AssertionError("bakış öncesi puanla çağrıldı")
    monkeypatch.setattr(D, "puanla", yasak)
    ac, f, y = dunya(set(ILERI[:19]) | {"2026-12-15", "2026-12-16"})       # başlangıç öncesi olaylar sayılmaz
    o = D.kos(SVeri(ac, f, y), KART)
    assert o["durum"].startswith("SAYIM") and "sıradaki bakış 20" in o["durum"] and "rapor" not in o
    assert o["kollar"]["ana"]["olayli_gun"] == 19 and o["kollar"]["ana"]["olay"] == 38
    assert min(o["gunluk"]) == "2026-12-17"
    assert "SAYIM" in D.metin(o)


def test_bakis_20_yalniz_ilk_20_gun_ve_kabul():
    ac, f, y = dunya(set(ILERI[:25]))
    o = D.kos(SVeri(ac, f, y), KART)
    r = o["rapor"]
    assert o["bakis"] == 20 and r["birincil"]["gun"] == 20 and r["birincil"]["olay"] == 40   # 21-25. günler sızmaz
    assert o["durum"].endswith("KABUL") and r["hukum"] == "KABUL"                                # ort > 0, olay 40 ≥ 30
    # gün ortalaması: AAA +100 ya da +60, BBB +50 → (150/2 = 75) ya da (110/2 = 55), 10'ar gün → 65
    assert r["birincil"]["ort"] == pytest.approx(65.0) and r["ikincil"]["alici_fazla"]["olay"] == 0
    assert "BAKIŞ 20" in D.metin(o)


def test_sayim_zorla_ve_gecersiz_bakis():
    ac, f, y = dunya(set(ILERI[:25]))
    V = SVeri(ac, f, y)
    assert D.kos(V, KART, sayim_zorla=True)["bakis"] is None
    with pytest.raises(SystemExit):
        D.kos(V, KART, bakis=60)
    with pytest.raises(SystemExit):
        D.kos(V, KART, bakis=21)


def test_alici_kolu_ana_degil():
    ac, f, y = dunya(set(ILERI[:5]), yon_ad="alici")
    o = D.kos(SVeri(ac, f, y), KART)
    assert o["kollar"]["ana"]["olay"] == 0 and o["kollar"]["alici"]["olay"] == 10


@pytest.mark.parametrize("kapanis,eleme", [(112.0, "hak"), (109.0, None)])
def test_hak_esigi(kapanis, eleme):
    T, T1 = ILERI[0], ILERI[1]
    ac, f, y = dunya({T}, degis={(T1, "AAA"): {"09:56": 100.0, "12:00": 99.5, "18:10": kapanis}})
    o = D.kos(SVeri(ac, f, y), KART)
    assert o["kollar"]["ana"]["eleme"].get("hak") == (1 if eleme else None)
    assert o["kollar"]["ana"]["olay"] == (1 if eleme else 2)


def test_temettu_acilis_yok_ve_t1_fiyat_yok_kaydirmaz():
    T, T1 = ILERI[0], ILERI[1]
    ac, f, y = dunya({T}, degis={(T1, "BBB"): {"10:45": 100.0, "18:10": 99.0}})
    o = D.kos(SVeri(ac, f, y, tak={"AAA": [T1]}), KART)
    assert o["kollar"]["ana"]["eleme"] == {"ac_yok": 1, "temettu_sa": 1} and o["kollar"]["ana"]["olay"] == 0
    ac, f, y = dunya({T}, sil=(T1,))
    o = D.kos(SVeri(ac, f, y), KART)
    assert o["kollar"]["ana"]["eleme"] == {"t1_fiyat_yok": 2} and o["kollar"]["ana"]["olay"] == 0   # T+2'ye kaymaz


@pytest.mark.parametrize("simdi,bekliyor", [(1000, 2), (1100, 0)])
def test_t1_bugunse_1815_once_bekler(simdi, bekliyor):
    T, T1 = ILERI[0], ILERI[1]
    ac, f, y = dunya({T})
    f = {g: v for g, v in f.items() if g <= T1}
    o = D.kos(SVeri(ac, f, y, bugun=T1, simdi_dk=simdi), KART)
    assert o["kollar"]["ana"]["bekliyor"] == bekliyor and o["kollar"]["ana"]["olay"] == 2 - bekliyor


def test_look_ahead_yok_ve_pencere_boslugu():
    T = ILERI[0]
    ac, f, y = dunya({T})
    o1 = D.sayim(SVeri(ac, f, y), "2026-12-17")
    for g in ac["AAA"]:
        if g > T:
            ac["AAA"][g] = 5.0                       # T sonrası veri T'nin listesini değiştirmez
    o2 = D.sayim(SVeri(ac, f, y), "2026-12-17")
    assert [e["hs"] for e in o1["kollar"]["ana"]["olay"]] == [e["hs"] for e in o2["kollar"]["ana"]["olay"]] == ["AAA", "BBB"]
    ac, f, y = dunya({T})
    once = [g for g in GUNLER if g < T][-3]
    for k in ac:
        ac[k].pop(once)                              # SPK yasağı / kopukluk: z penceresinde açığa verisiz seans
    o = D.kos(SVeri(ac, f, y), KART)
    assert o["gun_eleme"].get("pencere_bosluk", 0) >= 1 and T not in o["gunluk"]


def test_aciga_geride_uyarisi():
    ac, f, y = dunya(set())
    son = ILERI[5]
    for k in ac:
        ac[k] = {g: v for g, v in ac[k].items() if g <= son}
    o = D.kos(SVeri(ac, f, y), KART)
    assert any("açığa verisi geride" in u for u in o["uyari"])
