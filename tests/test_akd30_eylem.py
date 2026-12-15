"""19.11 (tur7 A8): akd30_eylem — omurga satırının neden yuvasına TEK eylem notu.
Sözleşme: hisse başına en çok 1 not; öncelik G1 > IYM > MLB (yalnız alım) > G2 > diğer ön kayıtlı kurum; şekil hücre
etiketinden (🟢 #, 🟡 ~); yön YALNIZ `taraf`tan (satıcı satırında pay işaretsiz); eşik tablodaki hücreden; n<30 ve
yönü önceden yazılmamış hücre not üretmez; ham JSON ≤ 1500 B; eksik veri → None ya da boş; metin ≤ 48 karakter."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import akd30_eylem as ae  # noqa: E402


@pytest.fixture(autouse=True)
def _mlb_karne_acik(monkeypatch):
    """Kural testleri canlı kitap karnesinden bağımsız: varsayılan L1 karnesi 'tutmuyor' değil, G1 karnesi 'tutuyor'."""
    monkeypatch.setattr(ae, "mlb_karne_tutmuyor", lambda: False)
    monkeypatch.setattr(ae, "g1_karne_tutuyor", lambda: True)


def test_g1_karnesi_tutmuyorsa_kar_al_susar_alt_siraya_duser(monkeypatch):
    # 16.12 Bilal: "G1 notu belirsizde sussun" → Kâr al yalnız karne 'tutuyor'da; susunca hisse G2/IYM/... sırasına düşer
    monkeypatch.setattr(ae, "g1_karne_tutuyor", lambda: False)
    a = [sat("AAA", "IYM", "alici", 7.0, "İş")]
    assert tek(a, kit(g1("AAA", "14:30"), g2("AAA", "14:50")))["kyn"] == "G2"
    assert tek(a, kit(g1("AAA", "14:30")))["kyn"] == "IYM"
    assert tek([sat("AAA", "YKR", "alici", 3.0)], kit(g1("AAA", "14:30"))) is None

GUN = "2026-11-19"


def hc(k, et="🟢", n=100, f1=0, f5=0, t1=0.0, t5=3.0):
    return {"k": k, "n": n, "itme_bp": 0, "f1_bp": f1, "f1x_bp": 0, "f5_bp": f5, "t1": t1, "t5": t5, "ay_ayni": "18/24",
            "etiket": et}


# A1 biçiminde yapay tablo: mantık testleri gerçek tablonun bugünkü değerlerine bağlı kalmasın
T = {"kurumlar": {
    "IYM": {"kovalar": [hc("(-10,-5]", f5=71), hc("(-5,-2]", et="🔴", f5=-5), hc("[2,5)", et="🔴", f5=-11),
                        hc("[5,10)", f5=-76)]},
    "MLB": {"kovalar": [hc("(-10,-5]", f5=-30), hc("[2,5)", et="🟡", f5=30),
                        hc("[5,10)", et="🟡", f1=16, f5=41, t1=2.7, t5=2.7), hc(">=10", et="🟡", f1=28, f5=48, t1=2.9, t5=1.8)]},
    "GRM": {"kovalar": [hc("(-10,-5]", f5=60), hc("[2,5)", n=29, f5=-40), hc("[5,10)", et="🟡", f5=-50), hc(">=10", f5=90)]},
    "IYF": {"kovalar": [hc("[5,10)", f5=-129)]},
    "AKM": {"kovalar": [hc("[5,10)", f5=67)]},
}}


def sat(hs, kurum, taraf, pay, ad=None):
    return {"hisse": hs, "gun": GUN, "saat": "15:00", "taraf": taraf, "sira": 1, "kurum": kurum, "kurum_adi": ad or kurum,
            "net_tl": 1e7 if taraf == "alici" else -1e7, "net_lot": 0, "pay": pay}


def kit(*olay, gun=GUN):
    return {"gun": gun, "saat": "15:00", "gunici": list(olay)}


def g1(hs, an, kosmus=True):
    return {"k": "G1", "hs": hs, "an": an, "p15": 0.8, "vr": 3.5, "kosmus": kosmus}


def g2(hs, an):
    return {"k": "G2", "hs": hs, "an": an, "dk": 22}


def tek(anlik, kitap=None, an="15:00", tablo=T):
    d = ae.hesapla(anlik, kitap, tablo, an)
    return (d or {}).get("h", {}).get("AAA")


def _b(d) -> int:
    return len(json.dumps(d, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def test_oncelik_sirasi_ilk_eslesen():
    a = [sat("AAA", "IYM", "alici", 7.0, "İş"), sat("AAA", "MLB", "alici", 6.0, "BofA"), sat("AAA", "GRM", "alici", 7.0, "Garanti")]
    # 19.11 şef sırası: G1 (60 dk fren) > G2 (15 dk fren) > IYM (5 gün) > MLB (yarın, yalnız ≥ %5) > diğer ön kayıtlı
    assert tek(a, kit(g1("AAA", "14:30"), g2("AAA", "14:50"))) == {"m": "Kâr al: koşmuş + patlama (60 dk)", "k": "#", "y": -1, "kyn": "G1"}
    assert tek(a, kit(g2("AAA", "14:50"))) == {"m": "Midas topluyor: 15 dk bekle", "k": "~", "y": -1, "kyn": "G2"}
    assert tek(a, kit()) == {"m": "İş %7 alıcı: 5 gün zayıf eğilim", "k": "#", "y": -1, "kyn": "IYM"}
    assert tek(a[1:], kit()) == {"m": "BofA %6 alıcı: yarın listede (hisse seçimi)", "k": "~", "y": 1, "kyn": "MLB"}
    assert tek(a[2:], kit(g2("AAA", "14:50"))) == {"m": "Midas topluyor: 15 dk bekle", "k": "~", "y": -1, "kyn": "G2"}
    assert tek(a[2:], kit()) == {"m": "Garanti %7 alıcı: 5 gün zayıf eğilim", "k": "~", "y": -1, "kyn": "GRM"}
    assert tek([sat("AAA", "YKR", "alici", 7.0)], kit()) is None
    # BofA %2-5 kovası ertesi gün +0 (A1, t 0,1): "yarın listede" notu basılmaz
    assert tek([sat("AAA", "MLB", "alici", 3.0, "BofA")], kit()) is None


def test_gunici_pencere_bugun_ve_seans_sonu():
    a = [sat("AAA", "YKR", "alici", 3.0)]
    assert tek(a, kit(g1("AAA", "14:00")))["kyn"] == "G1"            # tam 60 dk: içeride
    assert tek(a, kit(g1("AAA", "13:59"))) is None                   # 61 dk
    assert tek(a, kit(g1("AAA", "14:30", kosmus=False))) is None     # koşmamış G1 not değil
    assert tek(a, kit(g1("AAA", "15:05"))) is None                   # şimdiden sonraki olay sayılmaz
    assert tek(a, kit(g2("AAA", "14:45")))["kyn"] == "G2"            # tam 15 dk
    assert tek(a, kit(g2("AAA", "14:44"))) is None
    assert tek(a, kit(g1("AAA", "14:30"), gun="2026-11-18")) is None  # dünün kitap.json'u (bugünkü henüz yazılmadı)
    assert tek(a, kit(g1("AAA", "17:50")), an="18:10") is None        # sürekli işlem bitti: gün içi fiil yazılmaz
    assert tek([sat("AAA", "IYM", "alici", 7.0)], kit(g1("AAA", "17:50")), an="18:10")["kyn"] == "IYM"   # günlük hücre kapanışta geçerli


def test_isaret_satici_satiri_pay_isaretsiz():
    # anlik.json satıcı satırında pay işaretsiz gelir (+7,0): işaretten okunsa [5,10) alım hücresine düşüp "alıcı" derdi
    assert tek([sat("AAA", "IYM", "satici", 7.0, "İş")]) == {"m": "İş %7 satıcı: 5 gün güçlü eğilim", "k": "#", "y": 1, "kyn": "IYM"}
    assert tek([sat("AAA", "IYM", "satici", -7.0, "İş")])["m"] == "İş %7 satıcı: 5 gün güçlü eğilim"
    assert tek([sat("AAA", "MLB", "satici", 7.0)]) is None   # MLB satışı not üretmez (hücre 🟢 olsa da)
    assert tek([sat("AAA", "IYM", "alici", 7.0), sat("AAA", "IYM", "satici", 7.0)]) is None   # iki tarafta: bozuk veri


def test_esik_tablodaki_hucreden():
    assert tek([sat("AAA", "IYM", "alici", 4.9)]) is None            # [2,5) 🔴
    assert tek([sat("AAA", "IYM", "alici", 5.0)])["k"] == "#"        # [5,10) alt sınır dahil
    assert tek([sat("AAA", "IYM", "satici", 5.0)])["y"] == 1         # (−10,−5] üst sınır dahil: −5 içeride
    assert tek([sat("AAA", "IYM", "satici", 4.9)]) is None           # (−5,−2] 🔴
    assert tek([sat("AAA", "IYM", "alici", 12.0)]) is None           # ≥10 kovası tabloda yok
    t2 = json.loads(json.dumps(T))
    t2["kurumlar"]["IYM"]["kovalar"][2]["etiket"] = "🟢"             # aynı pay, hücre değişince karar değişir
    assert tek([sat("AAA", "IYM", "alici", 3.0)], tablo=t2)["m"] == "İş %3 alıcı: 5 gün zayıf eğilim"
    t2["kurumlar"]["IYM"]["kovalar"][3]["etiket"] = "🟡"             # şekil hücreden
    assert tek([sat("AAA", "IYM", "alici", 7.0)], tablo=t2)["k"] == "~"
    t2["kurumlar"]["IYM"]["kovalar"][3]["etiket"] = "🔴"
    assert tek([sat("AAA", "IYM", "alici", 7.0)], tablo=t2) is None


def test_n30_ve_yonsuz_hucre_not_uretmez():
    assert tek([sat("AAA", "GRM", "alici", 3.0, "Garanti")]) is None    # [2,5) 🟢 ama n = 29
    assert tek([sat("AAA", "IYF", "alici", 7.0)]) is None               # yönü önceden yazılmamış (🟢 olsa da)
    assert tek([sat("AAA", "AKM", "alici", 7.0)]) is None
    assert tek([sat("AAA", "GRM", "alici", 12.0, "Garanti")]) is None   # ≥10 🟢 ama f5 +90: ön kayıtlı yönün tersi
    assert tek([sat("AAA", "GRM", "satici", 7.0, "Garanti")]) is None   # GRM satış tarafı ön kayıtlı değil


def test_butce_1500_bayt_dusuk_oncelik_duser():
    a, olay = [], []
    for i in range(30):
        hs = f"H{i:02d}XX"
        a.append(sat(hs, "IYM", "alici", 5.0 + i * 0.15, "İş"))
        if i < 3:
            olay.append(g1(hs, "14:40"))
    d = ae.hesapla(a, kit(*olay), T, "15:00")
    assert _b(d) <= ae.BUTCE == 1500
    h = d["h"]
    assert 10 <= len(h) < 30
    assert all(h[f"H{i:02d}XX"]["kyn"] == "G1" for i in range(3))     # en yüksek öncelik kalır
    kalan = {i for i in range(3, 30) if f"H{i:02d}XX" in h}
    assert kalan == set(range(30 - len(kalan), 30))                  # aynı kuralda büyük |pay| kalır


def test_eksik_veri_bos_ya_da_none():
    assert ae.hesapla(None, None, None, "15:00") is None
    assert ae.hesapla([], kit(), T, "15:00") is None
    assert ae.hesapla([sat("AAA", "IYM", "alici", 7.0)], None, T, "saat yok") is None
    assert ae.hesapla([{"x": 1}, "bozuk", None], None, T, "15:00") is None
    assert ae.hesapla([sat("AAA", "IYM", "alici", 7.0)], None, None, "15:00") == {"surum": 1, "an": "15:00", "h": {}}
    bozuk = [sat("AAA", "IYM", "alici", None), sat("BBB", "IYM", "alici", "abc"), sat("CCC", "MLB", "alici", float("nan"))]
    assert ae.hesapla(bozuk, {"gun": GUN, "gunici": None}, T, "15:00")["h"] == {}
    tb = {"kurumlar": {"IYM": {"kovalar": [{"k": "??"}, {"k": None}, hc("[5,10)", f5=None)]}}}
    assert ae.hesapla([sat("AAA", "IYM", "alici", 7.0)], kit({"k": "G1"}, "x", None), tb, "15:00")["h"] == {}
    assert ae.tablo_yukle(Path(__file__).parent / "yok.json") is None


def test_metin_en_cok_48_karakter():
    uzun = "Çok Uzun Adlı Yatırım Menkul Değerler"
    a = [sat(f"K{i}", kur, taraf, pay, uzun)
         for i, (kur, taraf, pay) in enumerate([("IYM", "alici", 9.9), ("IYM", "satici", 9.9), ("MLB", "alici", 99.9), ("GRM", "alici", 9.9)])]
    a += [sat("G1H", "YKR", "alici", 1.0), sat("G2H", "YKR", "alici", 1.0)]
    d = ae.hesapla(a, kit(g1("G1H", "14:50"), g2("G2H", "14:55")), T, "15:00")
    ms = [n["m"] for n in d["h"].values()]
    assert len(ms) == 6 and all(len(m) <= ae.MAKS == 48 for m in ms), ms


def test_gercek_tablo_brief_ornekleri():
    t = ae.tablo_yukle()
    assert t and {"IYM", "MLB"} <= set(t["kurumlar"]), "veri/etki_gunluk.json (A1 kopyası) yüklenmeli"
    assert tek([sat("AAA", "IYM", "alici", 7.0, "İş")], tablo=t) == {"m": "İş %7 alıcı: 5 gün zayıf eğilim", "k": "#", "y": -1, "kyn": "IYM"}
    assert tek([sat("AAA", "IYM", "satici", 7.0, "İş")], tablo=t) == {"m": "İş %7 satıcı: 5 gün güçlü eğilim", "k": "#", "y": 1, "kyn": "IYM"}
    assert tek([sat("AAA", "MLB", "alici", 6.0, "BofA")], tablo=t) == {"m": "BofA %6 alıcı: yarın listede (hisse seçimi)", "k": "~", "y": 1, "kyn": "MLB"}
    for kur in ("IYF", "AKM", "HSY", "TBY", "GLB", "ZRY", "UNS", "GDK", "MDS"):   # 🟢/🟡 hücreli ama yönsüz kurumlar
        for p in (-12.0, -7.0, -3.0, 3.0, 7.0, 12.0):
            assert tek([sat("AAA", kur, "alici" if p > 0 else "satici", abs(p))], tablo=t) is None, (kur, p)


def test_canli_pano_dosyasi_isaret_tutarli_ve_butce():
    pano = Path(os.environ.get("TAKAS_KOK", "C:/dev/takas-analiz")) / "data/raw/akd30_pano"
    try:
        anlik = json.loads((pano / "anlik.json").read_text(encoding="utf-8"))
        kitap = json.loads((pano / "kitap.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pytest.skip("canlı pano dosyası yok")
    saat = max((r.get("saat") or "" for r in anlik if isinstance(r, dict)), default="")
    d = ae.hesapla(anlik, kitap, ae.tablo_yukle(), saat)
    assert d is not None and _b(d) <= ae.BUTCE
    taraf = {(r["hisse"], r["kurum"]): r["taraf"] for r in anlik}
    for hs, n in d["h"].items():
        assert len(n["m"]) <= ae.MAKS and n["k"] in ("#", "~") and n["y"] in (-1, 0, 1)
        if n["kyn"] not in ("G1", "G2"):
            assert ("alıcı" if taraf[(hs, n["kyn"])] == "alici" else "satıcı") in n["m"], (hs, n)


def test_mlb_notu_karne_tutmuyorsa_basilmaz(monkeypatch):
    """15.12.2026: kitap L1 ileri karnesi ≥20 günde tutmuyorsa 'BofA alıcı: yarın listede' notu yanıltır → basılmaz."""
    monkeypatch.setattr(ae, "mlb_karne_tutmuyor", lambda: True)
    assert tek([sat("AAA", "MLB", "alici", 6.0, "BofA")], kit()) is None
