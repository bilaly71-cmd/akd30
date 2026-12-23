"""akd30_rsi_alarm: birim karnesi, otopsi sınıfı, yürüyen pencere sızıntısızlığı, kapı, silmeme ilkesi (30.11)."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import akd30_rsi_alarm as R  # noqa: E402


def _alarm(i, tip, kurum, an, yon, f15, f30, f60, ta_kural=None):
    aid = f"x-x-x-ta-{ta_kural}-H" if ta_kural else f"x-{i}"
    u = {k: {"durum": "tamam", "fazla": v / 100} for k, v in (("15", f15), ("30", f30), ("60", f60))}
    return {"id": aid, "an": an, "tip": tip, "kurum": kurum, "yon": "yukari" if yon > 0 else "asagi", "trend": "ters",
            "ilk": True, "es": 0.1 * yon, "u": u, "kyn": "durum"}


def _arsiv(tmp: Path, gunler: dict) -> Path:
    for g, al in gunler.items():
        (tmp / f"{g}.json").write_text(json.dumps({"gun": g, "sonuclar": al}), encoding="utf-8")
    return tmp


def test_haric_ve_seans_sonu(tmp_path):
    a = _arsiv(tmp_path, {
        "2026-11-17": [_alarm(1, "satis_alisa", "MLB", "11:00", 1, 1, 1, 1)],
        "2026-11-16": [_alarm(2, "satis_alisa", "MLB", "13:00", 1, 1, 1, 1), _alarm(3, "satis_alisa", "MLB", "10:00", 1, 1, 1, 1)],
        "2026-11-18": [_alarm(4, "satis_alisa", "MLB", "18:05", 1, 1, 1, 1), _alarm(5, "ta_akd", "MLB", "11:00", -1, 1, 1, 1, "K8")],
    })
    r = R.satirlar(a)
    assert [x["g"] for x in r] == ["2026-11-16", "2026-11-18"]   # 17.11, 16.11 öğle boşluğu, 18:05 düşer
    assert r[1]["birim"] == "ta_akd|K8" and r[0]["birim"] == "satis_alisa|MLB"
    assert r[1]["f30"] == 1.0 * -1 * 100 / 100 * 1   # yönlü: aşağı alarm, fazla +%0,01 → −1 bp


def test_sinif():
    assert R.sinif({"f15": 1, "f30": 2, "f60": 3}) == "temiz"
    assert R.sinif({"f15": -1, "f30": -2, "f60": 3}) == "gec"
    assert R.sinif({"f15": 1, "f30": -2, "f60": -3}) == "geri_aldi"
    assert R.sinif({"f15": 0, "f30": -2, "f60": 0}) == "hic"


def _yapay(n_gun=16, etki=True):
    import random
    rnd = random.Random(1)
    R_ = []
    for d in range(n_gun):
        g = f"2026-10-{d + 1:02d}"
        for i in range(30):
            iyi = i % 2 == 0
            v = (25 if iyi else -25) * (1 if etki else 0) + rnd.gauss(0, 10)
            R_.append({"g": g, "an": "11:00", "tip": "satis_alisa" if iyi else "alis_satisa", "kurum": "MLB", "yon": 1,
                       "trend": "ters", "ilk": True, "es": 0.1, "birim": ("satis_alisa" if iyi else "alis_satisa") + "|MLB",
                       "f15": v, "f30": v, "f60": v})
    return R_


def test_yuru_gercek_etkiyi_bulur_gurultuyu_bulmaz():
    G = {"oz": ["birim"], "K": 10, "tavan": 30, "ufuk": "30"}
    s = R.yuru(_yapay(etki=True), G)
    assert s["n_gun"] == 16 - R.ILK_GUN and s["t"] > 5 and R.gecer(s, 1)
    s0 = R.yuru(_yapay(etki=False), G)
    assert not R.gecer(s0, 1)


def test_yuru_gelecegi_gormez():
    """Test günü sonuçları bozulunca önceki günlerin notları değişmemeli (kart yalnız < g günlerinden öğrenir)."""
    G = {"oz": ["birim"], "K": 10, "tavan": 30, "ufuk": "30"}
    A = _yapay(etki=True)
    son = max(r["g"] for r in A)
    B = [dict(r, f30=-r["f30"]) if r["g"] == son else r for r in A]
    gunler = sorted({r["g"] for r in A})
    for g in gunler[R.ILK_GUN:-1]:
        ma = R.egit([r for r in A if r["g"] < g], G)
        mb = R.egit([r for r in B if r["g"] < g], G)
        assert ma["T"] == mb["T"]


def test_kapi_coklu_deneme_yukselir():
    assert R.kapi_t(1) == R.KAPI_T and R.kapi_t(1000) > R.kapi_t(10)


def test_sampiyon_dusunce_silinmez(tmp_path, monkeypatch):
    """Kapıdan düşen şampiyon adaylar listesinde kalır (çalışmadı diye silme)."""
    G = {"oz": ["birim"], "K": 10, "tavan": 30, "ufuk": "30"}
    eski = {"sampiyon": {"genom": G, "sonuc": {}}, "deneme": 5, "agirlik": {}, "adaylar": []}
    N = R.nesil(_yapay(etki=False), eski, rakip=3, tohum=1)
    assert N["sampiyon"] is None
    assert any(a["genom"] == G for a in N["adaylar"]) and N["olay"]
    assert all(v >= 0.2 for v in N["agirlik"].values())


def test_ozet_ve_gunluk(tmp_path, monkeypatch):
    a = _arsiv(tmp_path / "k" if (tmp_path / "k").mkdir() is None else tmp_path, {
        f"2026-10-{d:02d}": [_alarm(i, "satis_alisa", "MLB", "11:00", 1, 5, 5, 5) for i in range(3)] for d in range(1, 8)})
    monkeypatch.setattr(R, "KARNE", a)
    monkeypatch.setattr(R, "CIKTI", tmp_path / "alarm_rsi.json")
    # gunluk() alarm_teknik.jsonl'yi yeniler ve hatayı yutar: sahtesiz test CANLI dosyayı baştan yazıyordu (22.12)
    import sinyal_f1
    import sinyal_lab
    yenileme = []
    panel = lambda: {"sahte": 1}  # noqa: E731
    panel.cache_clear = lambda: None
    monkeypatch.setattr(sinyal_lab, "panel", panel)
    monkeypatch.setattr(sinyal_f1, "alarm_teknik", yenileme.append)
    monkeypatch.setattr(R, "ARAMA_DONDU", "")   # arama AÇIKKEN davranış (23.12'de donduruldu; anahtar "" olunca bu test o yolu korur)
    m = R.gunluk("2026-10-08")
    assert yenileme == [{"sahte": 1}]
    assert m.startswith("arsi:") and (tmp_path / "alarm_rsi.json").exists()
    assert R.gunluk(json.loads((tmp_path / "alarm_rsi.json").read_text(encoding="utf-8"))["tarih"][:10]) == "arsi: bugün koştu"
    o = R.ozet()
    assert o["_birim"]["satis_alisa|MLB"]["g"] == 7 and "metin" in o["_rsi"]


def test_kosu_gelecegi_gormez():
    """on30/konum yalnız alarm anı ve öncesinden: an sonrası fiyat değişince özellik aynı kalmalı (30.11)."""
    f = {f"H{i}": {f"10:{m:02d}": 100 + m * (i % 3) for m in range(0, 60)} for i in range(12)}
    a = R._kosu(f, "H1", "10:40", 1)
    g = {h: {k: (v * 2 if k > "10:40" else v) for k, v in s.items()} for h, s in f.items()}
    assert a == R._kosu(g, "H1", "10:40", 1) and a["on30"] is not None and a["konum"] == 1.0
    assert R._kosu(f, "H1", "10:40", -1)["konum"] == 0.0 and R._kosu(f, "YOK", "10:40", 1)["on30"] is None
    assert R.ozellik({"on30": None}, "on30") == "yok" and R.ozellik({"konum": 0.9}, "konum") == "yuk"


# ------------------------------------------------------------------ C10 (23.12): aramanın dondurulması
_DONUK = {"tarih": "2026-10-07 18:12", "sampiyon": None, "deneme": 268, "kapi_t": 3.11, "agirlik": {"K": 0.41, "ufuk": 0.2}, "olay": [],
          "adaylar": [{"genom": {"oz": ["birim"], "K": 80, "tavan": 5, "ufuk": "15"}, "tur": "K",
                       "sonuc": {"t": 1.79, "oran": 0.59, "n_gun": 32, "yari": [1.0, 2.0]}}],
          "soy": [{"tarih": "2026-10-06 18:12", "en_iyi_t": 1.51}, {"tarih": "2026-10-07 18:12", "en_iyi_t": 1.79}]}


def _donma_ortam(tmp_path, monkeypatch, dondu):
    """7 günlük sahte karne + yalıtılmış yollar + dünkü arama durumu. Döner: alarm_teknik tazelemesinin çağrı listesi."""
    k = tmp_path / "karne"
    k.mkdir(exist_ok=True)
    _arsiv(k, {f"2026-10-{d:02d}": [_alarm(i, "satis_alisa", "MLB", "11:00", 1, 5, 5 if i else -5, 5) for i in range(3)] for d in range(1, 8)})
    for ad, yol in (("KARNE", k), ("CIKTI", tmp_path / "alarm_rsi.json"), ("ANLIK", tmp_path / "anlik"), ("XU_DOSYA", tmp_path / "yok.jsonl")):
        monkeypatch.setattr(R, ad, yol)
    monkeypatch.setattr(R, "ARAMA_DONDU", dondu)
    R.CIKTI.write_text(json.dumps(_DONUK), encoding="utf-8")
    import sinyal_f1
    import sinyal_lab
    panel = lambda: {"sahte": 1}  # noqa: E731
    panel.cache_clear = lambda: None
    yenileme = []
    monkeypatch.setattr(sinyal_lab, "panel", panel)
    monkeypatch.setattr(sinyal_f1, "alarm_teknik", yenileme.append)
    return yenileme


def test_donukken_karne_surer_arama_durur(tmp_path, monkeypatch):
    """Hiçbir genom sınanmaz; sayaç, kapı, adaylar, ağırlık ve soy aynen kalır; birim karnesi her akşam yazılır; günlük bunu söyler."""
    yenileme = _donma_ortam(tmp_path, monkeypatch, "23.12.2026")

    def yasak(*a, **k):
        raise AssertionError("arama donmuşken genom sınandı")
    monkeypatch.setattr(R, "nesil", yasak)
    monkeypatch.setattr(R, "yuru", yasak)
    for aksam in ("2026-10-08", "2026-10-09"):
        m = R.gunluk(aksam)
        assert m.startswith("arsi: 21 alarm") and "alarm araması donduruldu (23.12.2026)" in m and "deneme 268" in m
        d = json.loads(R.CIKTI.read_text(encoding="utf-8"))
        assert {k: d[k] for k in _DONUK if k != "tarih"} == {k: v for k, v in _DONUK.items() if k != "tarih"}
        assert d["birim"]["satis_alisa|MLB"]["n_gun"] == 7 and d["tarih"] > _DONUK["tarih"]
    assert yenileme == []   # alarm_teknik.jsonl'yi yalnız arama okur


def test_dondurma_sayfadaki_karneyi_degistirmez(tmp_path, monkeypatch):
    """Canlı davranış: sayfanın okuduğu `_birim` arama açıkken ve donmuşken birebir aynı; yalnız `_rsi` metni dondurmayı söyler."""
    o = {}
    for dondu in ("", "23.12.2026"):
        _donma_ortam(tmp_path, monkeypatch, dondu)
        R.calistir(yaz=True, rakip=3, tohum=1)
        o[dondu] = R.ozet()
    assert o[""]["_birim"] and o[""]["_birim"] == o["23.12.2026"]["_birim"]
    assert "donduruldu" in o["23.12.2026"]["_rsi"]["metin"] and "henüz kendini kanıtlamadı" in o[""]["_rsi"]["metin"]


def test_geri_acilinca_sayac_kaldigi_yerden(tmp_path, monkeypatch):
    """Anahtar "" olunca arama 268'den sürer (çoklu deneme hafızası silinmez) ve girdisi önce tazelenir."""
    yenileme = _donma_ortam(tmp_path, monkeypatch, "")
    R.CIKTI.write_text(json.dumps({**_DONUK, "arama_dondu": "23.12.2026"}), encoding="utf-8")
    m = R.gunluk("2026-10-08")
    d = json.loads(R.CIKTI.read_text(encoding="utf-8"))
    assert d["deneme"] > 268 and d["kapi_t"] >= 3.11 and len(d["soy"]) == 3 and "arama_dondu" not in d
    assert yenileme == [{"sahte": 1}] and "donduruldu" not in m
