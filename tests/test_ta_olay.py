"""akd30_ta_olay: sentetik fiyat + seri ile fiyat olayları (giriş, kırılım, geri test, süpürme, hedef), K1-K8 ve tur()."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import akd30_alarm as AL  # noqa: E402
import akd30_ta_olay as T  # noqa: E402

GUN = "2026-11-09"
MN = 1e6


def t(s: str) -> int:
    return AL.dk(s)


def yol(parca: list[tuple[str, float]], son: str = "12:00") -> dict:
    """[(başlangıç an, fiyat), ...] → {dk: fiyat} (09:55'ten son'a, her dakika)."""
    out, i = {}, 0
    for m in range(t("09:55"), t(son) + 1):
        while i + 1 < len(parca) and m >= t(parca[i + 1][0]):
            i += 1
        out[m] = parca[i][1]
    return out


def akis_yol(parca: list[tuple[str, dict]], son: str = "12:00") -> dict:
    """[(an, {kurum: kümülatif net TL}), ...] basamak fonksiyonu → {dk: {kurum: net}}."""
    out, i = {}, 0
    for m in range(t("09:55"), t(son) + 1):
        while i + 1 < len(parca) and m >= t(parca[i + 1][0]):
            i += 1
        out[m] = parca[i][1]
    return out


def motor(bolgeler, kurallar=None):
    kur = [k for k in T.kural_yukle() if kurallar is None or k["ad"] in kurallar]
    tm = T.TaMotor(GUN, kur)
    tm.bolge_ayarla({"gun": GUN, "hisseler": {"TEST": {"atr": {"15m": 1.0, "5m": 0.6}, "bolgeler": bolgeler}}})
    return tm


def kos(tm, fiyat: dict, akis: dict | None = None, son: str = "12:00"):
    akis = akis or akis_yol([("09:55", {"MLB": 0.0})], son)
    for m in range(t("09:55"), t(son) + 1):
        tm.akis_ekle(m, {"TEST": [[k, 0, v] for k, v in akis[m].items()]}, {"TEST": 5 * MN * (m - t("09:55"))})
    f = {"TEST": {AL.an_str(m): p for m, p in fiyat.items()}}
    return tm.ilerle(t(son), f)


def olaylar(tm, ad):
    return [o for o in tm.olaylar if o["olay"] == ad]


TALEP = {"id": "TEST-1H-talep-100", "tur": "talep", "yon": "long", "tf": "1H", "lo": 100.0, "hi": 101.0, "guc": 4,
         "gecersiz": 99.0, "hedef": [104.0]}
ARZ = {"id": "TEST-1H-arz-105", "tur": "arz", "yon": "short", "tf": "1H", "lo": 105.0, "hi": 106.0, "guc": 4,
       "gecersiz": 107.0, "hedef": [102.0]}
DIRENC = {"id": "TEST-1H-direnc-100", "tur": "direnc", "yon": "short", "tf": "1H", "lo": 100.0, "hi": 101.0, "guc": 3}
LIK = {"id": "TEST-1H-pdl-100", "tur": "likidite_alt", "yon": "long", "tf": "1H", "lo": 100.0, "hi": 100.0, "guc": 2,
       "hedef": [102.0]}


# ---------------------------------------------------------------- fiyat olayları
def test_bolgeye_giris_ve_K1_alima_dondu():
    tm = motor([TALEP], ["K1"])
    f = yol([("09:55", 103.0), ("10:31", 100.5)])
    a = akis_yol([("09:55", {"MLB": 0.0}), ("10:36", {"MLB": 30 * MN}), ("11:00", {"MLB": 0.0}), ("11:20", {"MLB": 30 * MN})])
    al = kos(tm, f, a)
    g = olaylar(tm, "bolgeye_giris")
    assert g and g[0]["an"] == "10:35" and g[0]["yon"] == "long"
    assert len(al) == 1, [x["mesaj"] for x in al]   # 11:20 yeniden dönüş bekleme (60 dk) içinde
    x = al[0]
    assert x["an"] == "10:36" and x["tip"] == "ta_akd" and x["onem"] == "orta" and x["ta"]["kural"] == "K1"
    assert "BofA 15 dk +30 mn alıma döndü" in x["mesaj"] and x["mesaj"].endswith("(izleme)")
    assert "talep 100,0-101,0 içinde" in x["mesaj"] and "geçersiz 99,0" in x["mesaj"] and "hedef 104,0" in x["mesaj"]
    assert x["ta"]["akis"]["kova"] == "aynı" and x["ta"]["dokunus"] == 1
    for k in ("id", "an", "hisse", "kurum", "kurum_adi", "tip", "onem", "tepe_tl", "simdi_tl", "geri_pay", "son15_tl",
              "hacim_pay", "mesaj", "not"):
        assert k in x


def test_K1_akis_yoksa_sessiz():
    tm = motor([TALEP], ["K1"])
    assert kos(tm, yol([("09:55", 103.0), ("10:31", 100.5)])) == []


def test_K2_arzda_satisa_dondu():
    tm = motor([ARZ], ["K2"])
    al = kos(tm, yol([("09:55", 103.0), ("10:31", 105.5)]),
             akis_yol([("09:55", {"MLB": 0.0}), ("10:40", {"MLB": -40 * MN})]))
    assert len(al) == 1 and al[0]["ta"]["yon"] == "short" and "satışa döndü" in al[0]["mesaj"]


def test_kirilim_K3_tutma_ve_kova():
    tm = motor([DIRENC], ["K3"])
    al = kos(tm, yol([("09:55", 100.5), ("10:31", 101.5)]))
    k = olaylar(tm, "kirilim")
    assert k and k[0]["an"] == "10:45" and k[0]["yon"] == "long"
    assert len(al) == 1 and al[0]["an"] == "11:00" and al[0]["onem"] == "orta"   # 15 dk tuttu, akış nötr
    assert al[0]["ta"]["akis"]["kova"] == "nötr" and "yukarı kırıldı" in al[0]["mesaj"]


def test_K3_veto_ters_akis():
    tm = motor([DIRENC], ["K3"])
    a = akis_yol([("09:55", {"A": 0.0, "B": 0.0}), ("10:50", {"A": -60 * MN, "B": 5 * MN})])
    assert kos(tm, yol([("09:55", 100.5), ("10:31", 101.5)]), a) == []


def test_K3_bolgeye_donerse_yok_geri_test_var():
    tm = motor([DIRENC], ["K3"])
    al = kos(tm, yol([("09:55", 100.5), ("10:31", 101.5), ("10:48", 100.8), ("10:50", 101.6)]))
    assert al == []
    gt = olaylar(tm, "geri_test")
    assert gt and gt[0]["an"] == "10:50" and gt[0]["yon"] == "long"


def test_supurme_basarisiz_olay_yok():
    tm = motor([LIK], [])
    kos(tm, yol([("09:55", 100.5), ("10:31", 99.8)]))
    assert olaylar(tm, "supurme_geri_alim") == []


def test_supurme_K4_ve_K5():
    f = yol([("09:55", 100.5), ("10:31", 99.8), ("10:34", 100.4)])
    a = akis_yol([("09:55", {"MLB": 0.0}), ("10:35", {"MLB": 30 * MN})])
    tm = motor([LIK], ["K4", "K5"])
    al = kos(tm, f, a)
    s = olaylar(tm, "supurme_geri_alim")
    assert s and s[0]["an"] == "10:35" and s[0]["seviye"] == 100.0 and s[0]["uc"] == 99.8
    ad = sorted(x["ta"]["kural"] for x in al)
    assert ad == ["K4", "K5"]
    k4 = next(x for x in al if x["ta"]["kural"] == "K4")
    assert k4["onem"] == "orta" and "süpürüldü" in k4["mesaj"] and "alıma döndü" in k4["mesaj"]
    k5 = next(x for x in al if x["ta"]["kural"] == "K5")
    assert k5["onem"] == "orta" and k5["telegram"] is False


def test_K6_setup_yalniz_fiyat():
    z = {**TALEP, "id": "TEST-15m-setup", "tur": "setup_giris", "tf": "15m",
         "setup": {"saat": "09:40", "kurgu": "test", "giris": 100.5, "stop": 99.0, "hedef1": 104.0}}
    tm = motor([z], ["K6"])
    al = kos(tm, yol([("09:55", 103.0), ("10:31", 100.5)]))
    assert len(al) == 1 and al[0]["tip"] == "ta" and al[0]["onem"] == "yuksek" and al[0]["telegram"] is True
    assert "akış: BofA" in al[0]["mesaj"] and al[0]["ta"]["setup"]["kurgu"] == "test"


def test_hedefe_vardi_K7_dagitim():
    tm = motor([TALEP], ["K7"])
    f = yol([("09:55", 102.0), ("10:20", 100.5), ("10:30", 103.0), ("10:40", 104.2)])
    a = akis_yol([("09:55", {"A": 0.0}), ("10:38", {"A": -60 * MN, "B": 2 * MN})])
    al = kos(tm, f, a)
    h = olaylar(tm, "hedefe_vardi")
    assert h and h[0]["an"] == "10:40" and h[0]["hedef"] == 104.0
    assert len(al) == 1 and "hedefe vardı: 104" in al[0]["mesaj"] and "dağıtım" in al[0]["mesaj"]


def test_hedef_bolge_ziyaret_edilmeden_yok():
    tm = motor([TALEP], [])
    kos(tm, yol([("09:55", 102.0), ("10:40", 104.2)]))
    assert olaylar(tm, "hedefe_vardi") == []


def test_K8_emilim_arzda_alim_fiyat_ilerlemiyor():
    tm = motor([ARZ], ["K8"])
    f = yol([("09:55", 104.0), ("10:21", 105.5)])
    a = akis_yol([("09:55", {"MLB": 0.0}), ("10:40", {"MLB": 20 * MN})])
    al = kos(tm, f, a)
    assert len(al) == 1 and al[0]["ta"]["kural"] == "K8" and al[0]["ta"]["yon"] == "short"
    assert "emilim" in al[0]["mesaj"] and al[0]["ta"]["akis"]["kova"] == "ters"


def test_K8_fiyat_ilerlerse_emilim_yok():
    tm = motor([ARZ], ["K8"])
    f = yol([("09:55", 104.0), ("10:21", 105.1)] + [(AL.an_str(m), 105.1 + 0.1 * (m - t("10:35"))) for m in range(t("10:36"), t("10:50"))])
    # BofA alırken fiyat dakikada +0,1 ilerliyor (5 dk'da +0,5 > 0,1 × ATR5m 0,6)
    a = akis_yol([("09:55", {"MLB": 0.0}), ("10:40", {"MLB": 20 * MN})])
    assert kos(tm, f, a) == []


def test_sessiz_saat_ve_gecersiz():
    tm = motor([TALEP], ["K1"])   # 10:15 öncesi alarm yok
    al = kos(tm, yol([("09:55", 103.0), ("10:01", 100.5)]),
             akis_yol([("09:55", {"MLB": 0.0}), ("10:06", {"MLB": 30 * MN})]))
    assert all(t(x["an"]) >= T.SESSIZ for x in al)
    tm = motor([TALEP], ["K1"])   # geçersiz kırıldıktan sonra bölge alarmı yok
    al = kos(tm, yol([("09:55", 103.0), ("10:20", 98.5), ("10:31", 100.5)]),
             akis_yol([("09:55", {"MLB": 0.0}), ("10:40", {"MLB": 30 * MN})]))
    assert al == []


def test_kurallar_dosyasi_ve_bicim():
    k = {r["ad"]: r for r in T.kural_yukle()}
    assert {"K1", "K2", "K3", "K4", "K5", "K6", "K7", "K8"} <= set(k)
    assert k["K6"]["tip"] == "ta" and k["K6"]["telegram"] is True and k["K4"]["telegram"] is False
    assert T.fy(292.0) == "292,0" and T.fy(306.75) == "306,75" and T.fy(1234.5) == "1.234,5"
    assert T.tls(-0.2 * MN) == "0 mn"


# ---------------------------------------------------------------- canlı tur
@pytest.fixture
def kok(tmp_path, monkeypatch):
    for mod in (AL, T):
        monkeypatch.setattr(mod, "ANLIK", tmp_path / "anlik")
        monkeypatch.setattr(mod, "CIKTI", tmp_path / "pano")
    monkeypatch.setattr(AL, "LOG", tmp_path / "log.txt")
    monkeypatch.setattr(T, "_TM", None)
    (tmp_path / "pano").mkdir()
    return tmp_path


def _yaz(kok, son: str):
    g = kok / "anlik" / GUN
    (g / "seri").mkdir(parents=True, exist_ok=True)
    (g / "seri_hacim").mkdir(exist_ok=True)
    f = yol([("09:55", 103.0), ("10:31", 100.5)], son)
    (g / "fiyat_1dk.json").write_text(json.dumps({"f": {"TEST": {AL.an_str(m): p for m, p in f.items()}}}), encoding="utf-8")
    for m in range(t("09:55"), t(son) + 1):
        hhmm = AL.an_str(m).replace(":", "")
        net = 30 * MN if m >= t("10:36") else 0.0
        (g / "seri" / f"{hhmm}.json").write_text(json.dumps({"TEST": [["MLB", 0, net]]}), encoding="utf-8")
        (g / "seri_hacim" / f"{hhmm}.json").write_text(json.dumps({"TEST": 5 * MN * (m - t("09:55"))}), encoding="utf-8")
    (kok / "pano" / "ta_bolge.json").write_text(json.dumps(
        {"gun": GUN, "uretim": "09:41", "hisseler": {"TEST": {"atr": {"15m": 1.0}, "bolgeler": [TALEP]}}}), encoding="utf-8")


def test_tur_hata_sessiz_ve_bos(kok):
    yeni, d = T.tur("10:40", GUN)
    assert yeni == [] and "bölge yok" in d


def test_tur_bildirir_yeniden_baslatmada_tekrarlamaz(kok, monkeypatch):
    _yaz(kok, "10:36")
    monkeypatch.setattr(T, "_TM", None)
    yeni, d = T.tur("10:35", GUN)
    assert yeni == []
    yeni, d = T.tur("10:36", GUN)
    assert len(yeni) == 1 and yeni[0]["ta"]["kural"] == "K1", d
    durum = json.loads((kok / "pano" / "ta_durum.json").read_text(encoding="utf-8"))
    assert yeni[0]["id"] in durum["bildirilen"]
    satir = [json.loads(s) for s in (kok / "pano" / f"ta_olay_{GUN}.jsonl").read_text(encoding="utf-8").splitlines()]
    assert any(s["kayit"] == "alarm" for s in satir) and any(s["kayit"] == "olay" and "dokunus" in s for s in satir)
    _yaz(kok, "10:37")
    monkeypatch.setattr(T, "_TM", None)   # yeniden başlatma
    yeni, d = T.tur("10:37", GUN)
    assert yeni == [] and len(T.gun_alarmlari()) == 1
