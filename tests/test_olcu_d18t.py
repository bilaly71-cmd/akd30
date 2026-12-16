"""17.12.2026: D18T puanlayıcı (araclar/olcu_d18t.py) kart AKD30-D18T-SATICI-1612 tanımına birebir; YALNIZ sentetik veri.
v2 (hakem REVISE 17.12): nokta-zaman evren + liste defteri, hüküm kilidi, bağımsız T+1 takvimi, SPK yasağı açık tanımı."""
import inspect
import json
import sys
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

ARACLAR = Path(__file__).resolve().parents[1] / "araclar"
sys.path.insert(0, str(ARACLAR))

import evren as EVR  # noqa: E402
import olcu_b15  # noqa: E402
import olcu_d18t as D  # noqa: E402
import onkayit as OK  # noqa: E402

KART = OK.kart_oku(D.KART)
GERCEK_DONEM = D.EVREN_DONEM          # sentetik dünya fikstürü değiştirmeden önceki gerçek tablo


@pytest.fixture(autouse=True)
def sentetik_evren(monkeypatch):
    """Sentetik kodlar (AAA BBB CCC) hem 2026-Ç4 donmuş tablosunda hem evren.py'nin 2027-Ç1 listesinde."""
    monkeypatch.setattr(D, "EVREN_DONEM", (("2026-10-01", "2026-12-31", "2026Q4", ("AAA", "BBB", "CCC")),))
    monkeypatch.setattr(D, "EV", SimpleNamespace(BIST30=("AAA", "BBB", "CCC"), DONEM_SON="2027-03-31"))


def test_kart_sabitleri():
    assert KART["baslangic"] == "2026-12-17" and KART["aile_deneme"] == 53
    assert abs(OK.etkin_kapi(KART) - 2.818) < 1e-3
    assert "20, 60, 100" in KART["kapi"]["kural"] and D.BAKISLAR == (20, 60, 100) and D.SON_BAKIS == 100
    assert "%10,5" in " ".join(KART["haric"]) and D.HAK_T == 0.105
    assert (D.ASG_GUN, D.ASG_OLAY) == (20, 30) and KART["min_gun"] == 20
    assert D.IZ.Z_ESIK == 1.0 and (D.IZ.AC_PENCERE, D.IZ.AC_MIN) == (10, 5)
    assert "ilk 10 işlem günü hariç" in KART["veri_riski"] and D.YASAK_SONRA == 10


def test_isaretli_isaret():
    # hisse %1 düştü, XU030 yatay → XU030'un 100 bp gerisinde → işaretli +100 (fren tuttu)
    assert D.isaretli(100.0, 99.0, 10000.0, 10000.0) == pytest.approx(100.0)
    assert D.isaretli(100.0, 101.0, 10000.0, 10050.0) == pytest.approx(-50.0)


@pytest.mark.parametrize("gun,olay,ort,tG,beklenen", [
    (20, 30, 5.0, 3.0, "KABUL"),
    (20, 29, 5.0, 3.0, "BELİRSİZ"),          # olay < 30
    (60, 80, 5.0, 2.81, "BELİRSİZ"),         # kapı 2,818 gevşetilmez
    (20, 10, -1.0, -0.5, "RED"),             # olaylı gün ≥ 20 iken ort ≤ 0 (kart metninde olay sayısı şartı yok)
    (20, 40, 0.0, 0.0, "RED"),
    (100, 150, 3.0, 0.9, "RED"),             # 100. günde tG < 1
    (19, 40, -5.0, -2.0, "BELİRSİZ"),        # 20 olaylı gün yok
])
def test_hukum_kart_kurali(gun, olay, ort, tG, beklenen):
    z = {"gun": gun, "olay": olay, "ort": ort, "tG": tG}
    assert D.hukum(z, OK.etkin_kapi(KART)) == beklenen


def test_hukum_kart_100_sonrasi():
    h = D.hukum({"gun": 100, "olay": 150, "ort": 3.0, "tG": 2.0}, 2.818)
    assert h.startswith("BELİRSİZ") and "100 sonrası bakış tanımlı değil" in h      # hakem N3: "kart biter" kartta yok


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


# ---------------------------------------------------------------- gerçek tablolar (makine kuralları)
def test_evren_donem_bosluksuz():
    """evren.py yeni döneme geçince biten dönemin listesi EVREN_DONEM'e eklenmeli; yoksa eski günler 'evren_yok' olur."""
    son_bit = max(b for _, b, _, _ in GERCEK_DONEM)
    ertesi = (date.fromisoformat(son_bit) + timedelta(days=1)).isoformat()
    assert D.ceyrek_basi(EVR.DONEM_SON) <= ertesi, "evren.py ilerledi: biten dönemin 30 kodunu olcu_d18t.EVREN_DONEM'e ekle"
    assert tuple(D.EVREN_2026Q4) == tuple(olcu_b15.EVREN)          # mühür anı listesi = B15 kartının donmuş kopyası
    assert all(len(set(k)) == 30 for _, _, _, k in GERCEK_DONEM)
    if EVR.DONEM_SON == "2026-12-31":
        assert set(EVR.BIST30) == set(D.EVREN_2026Q4)


def test_tatil_takvimi():
    for y in (2026, 2027):
        for a, g in ((1, 1), (4, 23), (5, 1), (5, 19), (7, 15), (8, 30), (10, 29)):   # 2429 sayılı kanun sabit tatilleri
            d = date(y, a, g)
            if d.weekday() < 5:
                assert d in D.TATIL, d
    for s in ("2027-03-09", "2027-03-10", "2027-03-11", "2027-05-17", "2027-05-18", "2027-05-19"):   # Diyanet 2027 bayramları
        assert date.fromisoformat(s) in D.TATIL, s
    assert date(2027, 3, 8) not in D.TATIL and date(2027, 10, 28) not in D.TATIL                     # arife: yarım gün işlem
    assert D.sonraki_gun("2026-12-31", D.is_gunleri("2026-12-01", "2027-01-31")) == "2027-01-04"


def test_donem_evreni(monkeypatch):
    assert D.donem_evreni("2026-12-17") == (("AAA", "BBB", "CCC"), "2026Q4")
    ev, et = D.donem_evreni("2027-02-01")
    assert ev == ("AAA", "BBB", "CCC") and "evren.py" in et
    monkeypatch.setattr(D, "EV", SimpleNamespace(BIST30=("XXX",), DONEM_SON="2027-06-30"))
    assert D.donem_evreni("2027-02-01")[0] is None                   # 2027-Ç1 dondurulmadan evren.py Ç2'ye geçmiş
    ev, et = D.donem_evreni("2027-07-02")
    assert ev == ("XXX",) and "doğrulanmamış" in et                  # dönem geçti, evren.py güncellenmedi


def test_pano_kod_listesi_gecici(monkeypatch):
    import akd30_pano as P
    asil = P.yukle
    src = inspect.getsource(asil)
    assert "for k in BIST30" in src and 'in BIST30 and r["tarih"]' in src      # yükleyici modül listesini okuyor
    gor = []
    monkeypatch.setattr(P, "yukle", lambda: gor.append(list(P.BIST30)) or {"ZZZ": {}})
    eski = list(P.BIST30)
    V = D.Veri.__new__(D.Veri)
    V._gunluk, V._net_tl = {}, None
    assert V._pano(("ZZZ", "AKBNK")) == {"ZZZ": {}} and gor == [["ZZZ", "AKBNK"]] and P.BIST30 == eski
    V._pano(("ZZZ", "AKBNK"))
    assert len(gor) == 1                                                   # kod listesi başına bir kez yüklenir


# ---------------------------------------------------------------- sentetik dünya
GUNLER = D.is_gunleri("2026-11-02", "2027-03-31")
XU = {f"{m // 60:02d}:{m % 60:02d}": 10000.0 + (m % 13) for m in range(601, 1090)} \
    | {"10:00": 10000.0, "18:10": 10000.0, "09:56": 10000.0}      # gün içi oynar, açılış = kapanış = 10000


class SVeri(D.Veri):
    def __init__(self, ac, fiyat, yon, tak=None, bugun="2027-03-31", simdi_dk=1200, hacim=None, defter_yol=None,
                 izleme=None):
        self.bugun, self.simdi_dk, self.defter_yol = bugun, simdi_dk, defter_yol
        self.ac, self.cekildi, self.tak = ac, "2026-12-16T08:18:48", tak or {}
        self._f, self._y, self._h, self._iz = fiyat, yon, hacim or {}, izleme or {}

    def fiyat(self, g):
        return self._f.get(g, {})

    def fiyat_gunleri(self, bas):
        return sorted(g for g in self._f if g >= bas)

    def yon(self, T, kodlar):
        return self._y.get(T, {}), "pano"

    def izleme(self):
        return self._iz

    def hacim(self, T, hs):
        return self._h.get((T, hs))


def dunya(olay_gunleri, yon_ad="satici", degis=None, sil=()):
    """AAA ve BBB açığa oranı her gün doğrusal artar (z ≈ 1,8 > 1 her gün); CCC 0,100/0,101 salınır (z < 1).
    Olay günü = AAA/BBB'nin ilk-5 yönü olan gün. AAA kapanışı 99,0/99,4 (r +100/+60), BBB 99,5 (r +50), XU030 aç = kap."""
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


def kapanis(k):
    return {"09:56": 100.0, "12:00": 100.0, "18:10": k}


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
    assert o["durum"].startswith("HÜKÜM KİLİTLİ: KABUL (bakış 20") and r["rol"] == "NİHAİ"
    # gün ortalaması: AAA +100 ya da +60, BBB +50 → (150/2 = 75) ya da (110/2 = 55), 10'ar gün → 65
    assert r["birincil"]["ort"] == pytest.approx(65.0) and r["ikincil"]["alici_fazla"]["olay"] == 0
    assert "BAKIŞ 20" in D.metin(o) and r["bayrak"] is None


def test_hukum_kilidi_20_red_60_yeniden_puanlanmaz():
    """20. bakışta RED → 60. bakış (tek başına KABUL olurdu) hükmü değiştirmez, yalnız bilgi."""
    deg = {}
    for i in range(1, 21):
        deg |= {(ILERI[i], "AAA"): kapanis(101.0), (ILERI[i], "BBB"): kapanis(101.0)}      # ilk 20 olay: r = −100
    for i in range(21, 66):
        deg |= {(ILERI[i], "AAA"): kapanis(95.0), (ILERI[i], "BBB"): kapanis(95.0)}        # sonrası: r = +500
    ac, f, y = dunya(set(ILERI[:65]), degis=deg)
    o = D.kos(SVeri(ac, f, y), KART)
    r20, r60 = o["raporlar"]
    assert (r20["bakis"], r20["hukum"], r20["rol"]) == (20, "RED", "NİHAİ")
    assert r60["hukum"] == "KABUL" and r60["rol"].startswith("bilgi")
    assert o["nihai"] == {"bakis": 20, "hukum": "RED", "kesim": ILERI[19]} and o["rapor"] is r20
    assert o["durum"] == f"HÜKÜM KİLİTLİ: RED (bakış 20, ≤ {ILERI[19]})"


def test_hukum_belirsiz_20_ise_60_karar_verir():
    deg = {}
    for i in range(1, 21):
        k = 101.0 if i % 2 else 98.9                                                       # −100 / +110: ort > 0, t küçük
        deg |= {(ILERI[i], "AAA"): kapanis(k), (ILERI[i], "BBB"): kapanis(k)}
    for i in range(21, 66):
        deg |= {(ILERI[i], "AAA"): kapanis(95.0), (ILERI[i], "BBB"): kapanis(95.0)}
    ac, f, y = dunya(set(ILERI[:65]), degis=deg)
    o = D.kos(SVeri(ac, f, y), KART)
    r20, r60 = o["raporlar"]
    assert r20["hukum"] == "BELİRSİZ" and r20["rol"] == "ara"
    assert r60["hukum"] == "KABUL" and r60["rol"] == "NİHAİ" and o["nihai"]["bakis"] == 60


def test_red_az_olay_bayragi():
    ana = [{"gun": f"2027-01-{i + 1:02d}", "r": -10.0 - i, "cc": None, "fazla": 10.0 + i, "ln_hacim": None, "abs_rT": None,
            "z": 1.5, "oran": 1.0, "mfe": None, "mae": None} for i in range(20)]
    r = D.bakis_raporu(ana, [], KART, 20)
    assert r["hukum"] == "RED" and "olay 20 < 30" in r["bayrak"]                         # hakem N2: kural değişmez


def test_sayim_zorla():
    ac, f, y = dunya(set(ILERI[:25]))
    o = D.kos(SVeri(ac, f, y), KART, sayim_zorla=True)
    assert o["bakis"] is None and "raporlar" not in o


def test_alici_kolu_ana_degil():
    ac, f, y = dunya(set(ILERI[:5]), yon_ad="alici")
    o = D.kos(SVeri(ac, f, y), KART)
    assert o["kollar"]["ana"]["olay"] == 0 and o["kollar"]["alici"]["olay"] == 10


@pytest.mark.parametrize("kapanis_,eleme", [(112.0, "hak"), (109.0, None)])
def test_hak_esigi(kapanis_, eleme):
    T, T1 = ILERI[0], ILERI[1]
    ac, f, y = dunya({T}, degis={(T1, "AAA"): {"09:56": 100.0, "12:00": 99.5, "18:10": kapanis_}})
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


def test_look_ahead_yok():
    T = ILERI[0]
    ac, f, y = dunya({T})
    o1 = D.sayim(SVeri(ac, f, y), "2026-12-17")
    for g in ac["AAA"]:
        if g > T:
            ac["AAA"][g] = 5.0                       # T sonrası veri T'nin listesini değiştirmez
    o2 = D.sayim(SVeri(ac, f, y), "2026-12-17")
    assert [e["hs"] for e in o1["kollar"]["ana"]["olay"]] == [e["hs"] for e in o2["kollar"]["ana"]["olay"]] == ["AAA", "BBB"]


def test_aciga_geride_uyarisi():
    ac, f, y = dunya(set())
    son = ILERI[5]
    for k in ac:
        ac[k] = {g: v for g, v in ac[k].items() if g <= son}
    o = D.kos(SVeri(ac, f, y), KART)
    assert any("açığa verisi geride" in u for u in o["uyari"])


# ---------------------------------------------------------------- Bulgu 3: bağımsız T+1 takvimi
def test_tatil_klasoru_t1_olmaz_ve_takvim_bosluk():
    T, tatil = "2026-12-31", "2027-01-01"
    ac, f, y = dunya({T})
    f[tatil] = {"XU030": {k: 10000.0 for k in XU}, "AAA": kapanis(150.0), "BBB": kapanis(150.0)}   # bayat, sabit veri
    o = D.sayim(SVeri(ac, f, y), "2026-12-17")
    assert [e["t1"] for e in o["kollar"]["ana"]["olay"] if e["gun"] == T] == ["2027-01-04", "2027-01-04"]
    assert tatil not in o["seans"] and not o["celiski"]
    f[tatil]["XU030"] = XU                       # takvimin tatil sandığı GERÇEK işlem günü: T+1 kaydırılmaz, olay atılır
    o = D.sayim(SVeri(ac, f, y), "2026-12-17")
    assert o["kollar"]["ana"]["eleme"].get("takvim_bosluk") == 2 and T not in {e["gun"] for e in o["kollar"]["ana"]["olay"]}
    assert o["celiski"] == [tatil]
    assert any("takvim çelişkisi" in u for u in D.uyarilar(o, SVeri(ac, f, y)))


# ---------------------------------------------------------------- Bulgu 4: SPK yasağı + sıradan boşluk
def test_tek_gun_bosluk_yalniz_o_gun():
    olay = set(ILERI[:15])
    ac, f, y = dunya(olay)
    g = ILERI[5]
    for k in ac:
        ac[k].pop(g)
    o = D.kos(SVeri(ac, f, y), KART)
    assert o["gun_eleme"] == {"aciga_yok": 1} and sorted(o["gunluk"]) == sorted(olay - {g})
    assert o["bilgi"]["pencere_bosluk"] == 10                       # z penceresi boşluğu yalnız bilgi, eleme değil
    assert any("ortası boşluk: 1 iş günü" in u for u in o["uyari"])


@pytest.mark.parametrize("n_bos,yasak", [(2, False), (4, True)])
def test_yasak_ardisik_bosluk_ve_sonraki_10_gun(n_bos, yasak):
    ac, f, y = dunya(set(ILERI[:30]))
    bos = ILERI[3:3 + n_bos]
    for k in ac:
        for g in bos:
            ac[k].pop(g)
    o = D.kos(SVeri(ac, f, y), KART)
    if yasak:
        assert o["gun_eleme"] == {"yasak": 4, "yasak_sonrasi": 10} and o["yasak"] == bos
        assert sorted(o["gunluk"]) == ILERI[:3] + ILERI[17:30]       # yasak BİTİŞİNDEN sonraki 10 iş günü elenir
        assert any("SPK yasağı algılandı" in u for u in o["uyari"])
    else:
        assert o["gun_eleme"] == {"aciga_yok": 2} and not o["yasak"]
        assert sorted(o["gunluk"]) == ILERI[:3] + ILERI[5:30]


def test_yasak_sifir_oran():
    ac, f, y = dunya(set(ILERI[:30]))
    for g in ILERI[3:5]:
        for k in ac:
            ac[k][g] = 0.0                           # aciga_doldur yasakta 0,0 satırı yazar: boşluk oluşmaz
    o = D.kos(SVeri(ac, f, y), KART)
    assert o["gun_eleme"] == {"yasak": 2, "yasak_sonrasi": 10} and o["yasak"] == ILERI[3:5]
    assert sorted(o["gunluk"]) == ILERI[:3] + ILERI[15:30]


# ---------------------------------------------------------------- Bulgu 1: nokta-zaman evren + defter
def test_evren_degisimi_aralik_listesi_ayni(monkeypatch, tmp_path):
    olay = set(ILERI[:20])
    ac, f, y = dunya(olay)
    # DDD 2027-Ç1'de evrene girer; aciga_doldur geçmişini Aralık'a da yazar (z penceresi), yönü ve fiyatı her gün var
    ac["DDD"] = {g: 0.07 + 0.001 * i for i, g in enumerate(GUNLER)}
    for g in GUNLER:
        f[g]["DDD"] = {"09:56": 100.0, "12:00": 99.8, "18:10": 99.5}
        if g in olay:
            y[g]["DDD"] = "satici"
    aralik = [g for g in ILERI if g <= "2026-12-31"]
    ocak = [g for g in ILERI[:19] if g > "2026-12-31"]
    defter = tmp_path / "d18t_liste.jsonl"
    monkeypatch.setattr(D, "EV", SimpleNamespace(BIST30=("AAA", "BBB", "CCC"), DONEM_SON="2026-12-31"))
    assert D.kaydet(SVeri(ac, f, y, bugun="2026-12-31", defter_yol=defter), KART) == aralik      # Aralık akşamları
    monkeypatch.setattr(D, "EV", SimpleNamespace(BIST30=("AAA", "CCC", "DDD"), DONEM_SON="2027-03-31"))  # BBB çıktı
    for yol in (defter, None):                   # defterden de, donmuş dönem listesiyle yeniden kurulumdan da aynı
        o = D.sayim(SVeri(ac, f, y, defter_yol=yol), "2026-12-17")
        ev = o["kollar"]["ana"]["olay"]
        assert all(sorted(e["hs"] for e in ev if e["gun"] == g) == ["AAA", "BBB"] for g in aralik)
        assert all(sorted(e["hs"] for e in ev if e["gun"] == g) == ["AAA", "DDD"] for g in ocak)
    assert o["kiyas"]["defter"] == 0
    o = D.sayim(SVeri(ac, f, y, defter_yol=defter), "2026-12-17")
    assert o["kiyas"]["defter"] == len(aralik) and o["kiyas"]["yeniden_fark"] == []
    monkeypatch.setattr(D, "EVREN_DONEM", ())    # dönem listesi dondurulmasaydı: yeni listeyle sessiz kurulum YOK
    o = D.sayim(SVeri(ac, f, y), "2026-12-17")
    assert o["gun_eleme"]["evren_yok"] == len(aralik) and not [e for e in o["kollar"]["ana"]["olay"] if e["gun"] in aralik]


def test_defter_bir_kez_yazilir_ve_oncelikli(tmp_path):
    ac, f, y = dunya(set(ILERI[:3]))
    yol = tmp_path / "d18t_liste.jsonl"
    elle = {"T": ILERI[0], "liste": [{"h": "AAA", "z": 9.9, "oran": 1.0, "ilk5": "satici"}], "evren": "test"}
    yol.write_text(json.dumps(elle, ensure_ascii=False) + "\n", encoding="utf-8")
    V = SVeri(ac, f, y, bugun=ILERI[2], defter_yol=yol)
    assert D.kaydet(V, KART) == [ILERI[1], ILERI[2]]                 # var olan T'ye dokunulmaz; T > bugün yazılmaz
    b1 = yol.read_bytes()
    assert b1.startswith(json.dumps(elle, ensure_ascii=False).encode("utf-8"))
    assert D.kaydet(V, KART) == [] and yol.read_bytes() == b1       # ikinci koşu hiçbir şey değiştirmez
    satir = D.defter_oku(yol)[ILERI[1]]
    assert satir["evren"] == "2026Q4" and satir["yon_kaynak"] == "pano" and len(satir["evren_kod"]) == 3
    o = D.sayim(SVeri(ac, f, y, defter_yol=yol), "2026-12-17")
    assert [e["hs"] for e in o["kollar"]["ana"]["olay"] if e["gun"] == ILERI[0]] == ["AAA"]   # defter öncelikli
    assert o["kiyas"]["defter"] == 3 and o["kiyas"]["yeniden_fark"] == [ILERI[0]]


@pytest.mark.parametrize("simdi,yazilan", [(1000, 0), (1100, 1)])
def test_kaydet_gun_kapanmadan_yazmaz(tmp_path, simdi, yazilan):
    ac, f, y = dunya({ILERI[0]})
    V = SVeri(ac, f, y, bugun=ILERI[0], simdi_dk=simdi, defter_yol=tmp_path / "d.jsonl")
    assert len(D.kaydet(V, KART)) == yazilan


def test_izleme_kiyasi():
    ac, f, y = dunya(set(ILERI[:3]))
    iz = {ILERI[0]: [{"h": "AAA", "ilk5": "satici"}, {"h": "BBB", "ilk5": "satici"}],
          ILERI[1]: [{"h": "AAA", "ilk5": "satici"}]}
    o = D.kos(SVeri(ac, f, y, izleme=iz), KART)
    assert o["liste_kaynak"]["izleme_ayni"] == 1 and o["liste_kaynak"]["izleme_fark"] == [ILERI[1]]
    assert any("liste kıyası" in u for u in o["uyari"]) and "izleme aynı 1" in D.metin(o)
