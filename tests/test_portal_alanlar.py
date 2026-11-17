"""17.11 (T3-4, Omurga): hafif gövdenin yeni karar alanları — `taz` (tazelik), `snf` (kanıt sınıfı haritası),
`dun` (önceki iş günü tek olgu satırı) ve gürültü kalemlerinin ağıra taşınması (alarm `ta`, karnesiz tip, defter satırı).
Sözleşme: ön yüz saat/yüzde hesabı yapmaz; hiçbir üst düzey anahtar silinmez; kesilen her şey ağırda durur."""
import copy
import datetime as dt
import gzip
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import akd30_portal as ap  # noqa: E402


# ------------------------------------------------------------------ taz (tazelik)
def test_taz_esikleri():
    gun, kayit = "2026-11-17", "12:00"
    simdi = lambda dk: dt.datetime(2026, 11, 17, 12, 0) + dt.timedelta(minutes=dk)  # noqa: E731
    assert ap.tazelik(gun, kayit, simdi(0))["d"] == "taze"
    assert ap.tazelik(gun, kayit, simdi(ap.TAZE_DK))["d"] == "taze"
    assert ap.tazelik(gun, kayit, simdi(ap.TAZE_DK + 1))["d"] == "gecikmeli"
    assert ap.tazelik(gun, kayit, simdi(ap.GECIKMELI_DK))["d"] == "gecikmeli"
    assert ap.tazelik(gun, kayit, simdi(ap.GECIKMELI_DK + 1))["d"] == "bayat"
    t = ap.tazelik(gun, kayit, simdi(7))
    assert t["yas"] == 7 and t["s"] == "12:00" and t["ss"] is True, "yaşı sunucu hesaplar"


def test_taz_seans_disi_aksam_ve_bozuk_girdi():
    assert ap.tazelik("2026-11-17", "18:14", dt.datetime(2026, 11, 17, 19, 0))["d"] == "aksam", "seans dışı kırmızı değil"
    assert ap.tazelik("2026-11-17", "10:30", dt.datetime(2026, 11, 17, 9, 54))["ss"] is False, "seans 09:55'te başlar"
    cmt = ap.tazelik("2026-11-13", "18:14", dt.datetime(2026, 11, 14, 11, 0))   # dünün verisi, bugün seans içi
    assert cmt["d"] == "aksam" and cmt["yas"] > ap.GECIKMELI_DK, "başka günün kaydı seans içi sayılmaz"
    assert ap.tazelik("2026-11-15", "11:00", dt.datetime(2026, 11, 15, 11, 5))["d"] == "aksam", "cumartesi seans yok"
    for bos in ((None, "12:00"), ("2026-11-17", None), ("2026-11-17", "12"), ("bozuk", "12:00")):
        assert ap.tazelik(*bos) is None, "veri yoksa alan hiç yazılmaz"


# ------------------------------------------------------------------ snf (kanıt sınıfı haritası)
def _tk(n_gun, isabet, fazla, ga=None, n=10):
    return {"n_alarm": n, "n_gun": n_gun, "isabet_pct": isabet, "isabet_ga": ga, "fazla_bp": fazla}


def test_snf_kapisi_sunucuda_hesaplanir():
    tk = {"kural": _tk(22, 72.0, 30.0, [60.0, 84.0]),
          "ipucu_az_gun": _tk(9, 80.0, 40.0, [70.0, 90.0]),      # isabet yüksek ama n_gun < 20
          "ipucu_dusuk_isabet": _tk(25, 61.0, 30.0, [55.0, 67.0]),
          "ipucu_maliyet_alti": _tk(25, 75.0, 12.0, [70.0, 80.0]),   # fazla ≤ maliyet
          "yazi_tura": _tk(12, 58.5, 6.6, [41.6, 75.5]),         # aralık %50'yi içeriyor
          "karne_yok": _tk(0, None, None, None, n=0)}
    s = ap.sinif_haritasi(tk, None)
    assert s["kural"] == ap.SNF_KURAL
    assert s["ipucu_az_gun"] == s["ipucu_dusuk_isabet"] == s["ipucu_maliyet_alti"] == ap.SNF_IPUCU
    assert s["yazi_tura"] == s["karne_yok"] == ap.SNF_YOK
    assert set(s.values()) <= {"#", "~", "-"} and len(s) == 6


def test_snf_esikler_akd30_olaydan_gelir():
    import akd30_olay as olay
    tam = _tk(olay.KANIT_GUN, olay.KANIT_ISABET, olay.MALIYET_BP + 0.1, [60.0, 90.0])
    sinir = _tk(olay.KANIT_GUN - 1, olay.KANIT_ISABET, olay.MALIYET_BP + 0.1, [60.0, 90.0])
    assert ap.sinif_haritasi({"a": tam, "b": sinir}, None) == {"a": ap.SNF_KURAL, "b": ap.SNF_IPUCU}
    # sabit yazılmış sınıflama yok: eşik değişirse sınıf da değişir
    assert ap.sinif_haritasi({"a": _tk(olay.KANIT_GUN, olay.KANIT_ISABET - 0.1, 99.0, [60.0, 90.0])}, None)["a"] == ap.SNF_IPUCU


def test_snf_strateji_karnesini_de_siniflar():
    st = {"karne": {"S1": {"n": 70, "a": 31, "b": 68, "kume": 12, "pct": 45.6, "fz": 0.03},
                    "S9": {"n": 90, "a": 70, "b": 90, "kume": 25, "pct": 78.0, "fz": 0.9},   # 25 gün, %78, +90 bp
                    "S3": {"n": 11, "a": 6, "b": 0, "kume": 9},                              # puanlı sonuç yok
                    "S4": {"y": [144, 298], "gun": 12},                                      # pct yok
                    "kayit_gun": 12}}
    s = ap.sinif_haritasi(None, st)
    assert s["S1"] == ap.SNF_IPUCU and s["S9"] == ap.SNF_KURAL
    assert s["S3"] == ap.SNF_YOK and s["S4"] == ap.SNF_YOK
    assert "kayit_gun" not in s, "yalnız S<n> sinyalleri"
    assert ap.sinif_haritasi(None, None) is None and ap.sinif_haritasi({}, {}) is None


def test_snf_canli_karneyle_etiketle_uyumlu():
    import akd30_olay as olay
    try:
        tk = olay.tip_karne()
    except Exception:  # noqa: BLE001
        return   # karne arşivi yoksa (CI) atla
    if not tk:
        return
    s = ap.sinif_haritasi(tk, None)
    for t, k in tk.items():
        if k["etiket"] == "kanit":
            assert s[t] == ap.SNF_KURAL
        elif k["etiket"] == "yazi-tura" or not k["n_alarm"]:
            assert s[t] == ap.SNF_YOK, f"{t}: karne yok / yazı-tura ⇒ [-]"
        else:
            assert s[t] == ap.SNF_IPUCU


# ------------------------------------------------------------------ dun (önceki iş günü tek olgu)
def _arsiv(kok: Path, gun: str, tl: int, deg: float):
    (kok / "gunluk").mkdir(parents=True, exist_ok=True)
    d = {"gun": gun, "hisseler": [{"kod": "ASELS", "deg": deg,
                                   "alicilar": [{"k": "HSY", "ad": "HSBC", "tl": abs(tl) // 3}],
                                   "saticilar": [{"k": "MLB", "ad": "BofA", "tl": tl}]},
                                  {"kod": "THYAO", "deg": 1.0, "alicilar": [{"k": "AKM", "ad": "Ak", "tl": 10_000_000}],
                                   "saticilar": []}]}
    (kok / "gunluk" / f"{gun}.json").write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")


def test_dun_satiri_en_buyuk_kurum_neti(tmp_path, monkeypatch):
    monkeypatch.setattr(ap, "CIKTI", tmp_path)
    _arsiv(tmp_path, "2026-11-16", -896_000_000, -0.42)
    _arsiv(tmp_path, "2026-11-13", -100_000_000, 1.0)
    d = ap.dun_satiri("2026-11-17")
    assert d["g"] == "16.11", "bugünden önceki son arşiv günü"
    assert d["m"] == "ASELS: BofA 896 mn TL net sattı, hisse %0,4 düştü."
    assert len(json.dumps(d, ensure_ascii=False, separators=(",", ":")).encode()) <= 120, "tek satır, ~80 B"
    _arsiv(tmp_path, "2026-11-17", 500_000_000, 2.5)   # bugünün arşivi "dün" değildir
    assert ap.dun_satiri("2026-11-17")["g"] == "16.11"


def test_dun_satiri_veri_yoksa_none(tmp_path, monkeypatch):
    monkeypatch.setattr(ap, "CIKTI", tmp_path)
    assert ap.dun_satiri("2026-11-17") is None, "arşiv yok → alan hiç yazılmaz"
    _arsiv(tmp_path, "2026-11-16", -1, 0.0)
    assert ap.dun_satiri(None) is None
    (tmp_path / "gunluk" / "2026-11-16.json").write_text("{bozuk", encoding="utf-8")
    assert ap.dun_satiri("2026-11-17") is None
    (tmp_path / "gunluk" / "2026-11-16.json").write_text('{"gun":"2026-11-16","hisseler":[]}', encoding="utf-8")
    assert ap.dun_satiri("2026-11-17") is None, "hisse yoksa uydurma satır yok"


# ------------------------------------------------------------------ gürültü kalemleri ağıra (veri kaybı yok)
def _govde(n_alarm=6, n_satir=10):
    return {"gun": "2026-11-17", "saat": "12:00", "anlik": [], "anlik_ozet": [{"gun": "2026-11-17"}],
            "alarmlar": [{"id": f"2026-11-17-a{i}", "tip": "ta_akd" if i % 2 else "ayrisma", "mesaj": "m" * 40,
                          **({"ta": {"tf": "1h", "lo": 100.0, "hi": 101.0, "akis": {"net15_tl": 1e6}}} if i % 2 else {})}
                         for i in range(n_alarm)],
            "tip_karne": {"ayrisma": _tk(9, 58.5, 6.6, [41.6, 75.5], n=41), "ta_akd": _tk(0, None, None, None, n=0)},
            "firsat": {"gunici": {"defter": {"ozet": {"toplam": n_satir}, "satir": [{"i": i, "neden": "x" * 50} for i in range(n_satir)]}}},
            "pencere": {"an": "12:00", "p": {"5": {"bas": "11:55", "bit": "12:00", "kart": {}}}}}


def test_alarm_ta_agira_tasinir():
    d = _govde()
    once = copy.deepcopy(d)
    h, a = ap.bol(d)
    assert d == once, "girdi değişmemeli"
    assert not any("ta" in r for r in h["alarmlar"]), "hafifte ta alt sözlüğü kalmaz"
    assert len(a["alarm_ta"]) == 3 and set(a["alarm_ta"]) <= {r["id"] for r in d["alarmlar"]}
    for r in d["alarmlar"]:
        if "ta" in r:
            assert a["alarm_ta"][r["id"]] == r["ta"], "veri kaybı yok: ağırdan birebir geri okunur"
    assert [r["id"] for r in h["alarmlar"]] == [r["id"] for r in d["alarmlar"]], "alarm sayısı/sırası aynı"


def test_karnesiz_tip_agira_sinif_haritasinda_kalir():
    d = _govde()
    h, a = ap.bol(d)
    assert set(h["tip_karne"]) == {"ayrisma"} and set(a["tip_karne_eski"]) == {"ta_akd"}
    assert a["tip_karne_eski"]["ta_akd"] == d["tip_karne"]["ta_akd"]
    assert ap.sinif_haritasi(d["tip_karne"], None)["ta_akd"] == ap.SNF_YOK, "sınıfı snf taşır"


def test_defter_son_satirlar_hafifte_tamami_agirda():
    """18.11 (şef): T3-4 defteri tamamen ağıra atmıştı (757 B); geri alındı çünkü AG.lazim() defter sekmesini
    saymıyor → defteri açan kullanıcıda ağır inmiyor ve kart "Henüz kayıtlı öneri yok" yazıyordu. Sözleşme:
    hafifte SON HAFIF_DEFTER_SATIR satır + özet, ağırda tamamı; veri kaybı yok, boş cümle yok."""
    d = _govde(n_satir=10)
    h, a = ap.bol(d)
    df = h["firsat"]["gunici"]["defter"]
    assert len(df["satir"]) == ap.HAFIF_DEFTER_SATIR and ap.HAFIF_DEFTER_SATIR > 0, "kart boş kalmaz"
    assert df["satir"] == d["firsat"]["gunici"]["defter"]["satir"][-ap.HAFIF_DEFTER_SATIR:], "en yeniler hafifte"
    assert df["ozet"]["toplam"] == 10, "kart özeti hafifte kalır"
    assert a["defter_satir"] == d["firsat"]["gunici"]["defter"]["satir"], "tamamı ağırda"


def test_yeni_alanlar_butceyi_asmaz_ve_anahtar_silinmez():
    d = _govde(n_alarm=400, n_satir=200)
    d["anlik"] = [{"hisse": "H%03d" % i, "kurum": "K%02d" % (i % 40), "net_tl": i * 1000, "not": "dolgu " * 20} for i in range(900)]
    d["taz"] = ap.tazelik("2026-11-17", "12:00", dt.datetime(2026, 11, 17, 12, 2))
    d["snf"] = ap.sinif_haritasi(d["tip_karne"], None)
    d["dun"] = {"g": "16.11", "m": "ASELS: BofA 896 mn TL net sattı, hisse %0,4 düştü."}
    h, a = ap.bol(d)
    assert len(gzip.compress(ap._js(h), 6)) <= ap.HAFIF_BUTCE, "tavan 40.960 B gzip"
    assert set(d) - {"yakin"} <= set(h), "üst düzey anahtar silinmez"
    assert h["taz"] == d["taz"] and h["snf"] == d["snf"] and h["dun"] == d["dun"], "karar alanları kırpılmaz"


def test_govde_kur_alanlari_gercek_veride(monkeypatch):
    try:
        d = ap.govde_kur()
    except (OSError, ValueError):
        return   # pano dosyası yoksa (CI) atla
    if d.get("taz"):
        assert set(d["taz"]) == {"s", "yas", "d", "ss"} and d["taz"]["d"] in ("taze", "gecikmeli", "bayat", "aksam")
        assert isinstance(d["taz"]["yas"], int) and d["taz"]["yas"] >= 0
    if d.get("snf"):
        assert set(d["snf"].values()) <= {ap.SNF_KURAL, ap.SNF_IPUCU, ap.SNF_YOK}
        assert all(t in d["snf"] for t in (d.get("tip_karne") or {})), "her tipin sınıfı var"
    if d.get("dun"):
        assert d["dun"]["g"] < f"{d['gun'][8:10]}.{d['gun'][5:7]}" or d["dun"]["g"] != f"{d['gun'][8:10]}.{d['gun'][5:7]}"
        assert d["dun"]["m"].endswith(".") and 20 < len(d["dun"]["m"]) < 110
