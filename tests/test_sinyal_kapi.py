# -*- coding: utf-8 -*-
"""17.11 T3-3 sinyal dürüstlüğü: (a) ta_akd karne eşleşmesi · (b) Telegram iki kademeli kapı ·
(c) gölge kalemleri ekran/Telegram'da yok ama üretim/arşiv sürüyor · (d) S8 satırı kaybolmuyor (TUZAK)."""
import json
import sys
import types
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import akd30_alarm as AL  # noqa: E402
import akd30_karne as K  # noqa: E402
import akd30_strateji as S  # noqa: E402

GUN = "2026-01-02"   # geçmiş gün -> gun_kapali True, +30 dk puanlanır


# ------------------------------------------------------------------ (a) ta_akd eşleşmesi
def test_beklenen_yon_ta_akd():
    assert K.beklenen_yon({"tip": "ta_akd", "ta": {"yon": "long"}}) == 1
    assert K.beklenen_yon({"tip": "ta_akd", "ta": {"yon": "short"}}) == -1
    assert K.beklenen_yon({"tip": "ta", "ta": {"yon": "long"}}) == 1
    assert K.beklenen_yon({"tip": "ta_akd", "ta": {}}) is None       # yön yoksa uydurma yok
    assert K.beklenen_yon({"tip": "ta_akd"}) is None


def _seri(bas: int, n: int, adim: float, p0: float = 100.0) -> dict:
    return {K.an_str(bas + i): round(p0 + i * adim, 2) for i in range(n)}


def test_puanla_ta_akd_artik_puanlaniyor():
    """Eşleme düzeltmesinden önce ta_akd alarmları yön=None ile geliyor, +30 dk "yok" kalıyordu (karne n=0)."""
    f = {"AAA": _seri(600, 120, 0.1), "XU030": _seri(600, 120, 0.01, 1000.0)}
    al = [{"id": f"{GUN}-ta-K2-AAA-AAA-1D-kons-100-1000", "an": "10:00", "tip": "ta_akd", "hisse": "AAA",
           "kurum": "MLB", "onem": "orta", "mesaj": "x",
           "ta": {"yon": "long", "olay_an": "09:58", "kural": "K2"}}]
    s, kiyas = K.puanla(GUN, al, f)
    r = s[0]
    assert r["yon"] == "yukari" and kiyas == "XU030"
    u = r["u"]["30"]
    assert u["durum"] == "tamam" and u["isabet"] is True
    assert u["fazla"] is not None and u["fazla"] > 0        # XU030 fazlası ölçülebiliyor
    assert K.ozet(s)["30"]["tip"]["ta_akd"]["n"] == 1       # tip özeti artık boş değil

    kisa = [{**al[0], "ta": {"yon": "short", "olay_an": "09:58"}}]
    assert K.puanla(GUN, kisa, f)[0][0]["u"]["30"]["isabet"] is False   # yükselen fiyatta short ıska


def test_es_hesapla_ta_akd_olay_ani():
    f = {"AAA": _seri(600, 60, 0.1)}
    a = {"an": "10:10", "tip": "ta_akd", "hisse": "AAA", "ta": {"yon": "long", "olay_an": "10:00"}}
    assert K.es_hesapla(a, f, None) == (1.0, "10:00")
    bozuk = {"an": "10:10", "tip": "ta_akd", "hisse": "AAA", "ta": {"yon": "long", "olay_an": 610}}
    assert K.es_hesapla(bozuk, f, None)[1] == "gun"          # biçim bozuksa gün başı, hata değil


# ------------------------------------------------------------------ (b) Telegram iki kademeli kapı
@pytest.fixture
def tg(tmp_path, monkeypatch):
    monkeypatch.setattr(AL, "TG_TOPLU_EN_COK_MESAJ", 2)   # kuyruk mantığı 2 mesajla sınanır; canlı varsayılan 0 (V10)
    """Telegram kapısı için yalıtılmış ortam: gerçek mesaj gitmez, canlı veri dosyasına yazılmaz."""
    gonderilen: list[str] = []
    monkeypatch.setattr(AL, "CIKTI", tmp_path)
    monkeypatch.setattr(AL, "_tg_yolla", lambda metin, gun, an: gonderilen.append(metin))
    monkeypatch.setattr(AL, "_env", lambda ad, varsayilan: varsayilan)   # .env okumasın
    monkeypatch.setattr(AL, "kanit_tipleri", lambda: {"ani_alis"})       # kanıtlı tek tip (varsayım)
    return gonderilen


def _al(an, tip, onem="yuksek", hisse="AAA"):
    return {"id": f"{GUN}-{tip}-{hisse}-{an}", "an": an, "tip": tip, "hisse": hisse,
            "kurum": "MLB", "onem": onem, "mesaj": f"{hisse} {tip} mesaj"}


def test_gecer_uc_sonuc(tg, monkeypatch):
    monkeypatch.setattr(AL, "_env", lambda ad, varsayilan: varsayilan)
    kanit = {"ani_alis"}
    assert AL.telegram_gecer(_al("10:20", "ani_alis"), kanit) == "kanit"
    assert AL.telegram_gecer(_al("10:20", "ta_akd"), kanit) == "toplu"
    assert AL.telegram_gecer(_al("10:20", "ta_akd", onem="orta"), kanit) == ""   # bugünkü kapı aynen duruyor


def test_kanitli_tip_tek_tek_gider(tg):
    AL.telegram_kuyruk(GUN, "10:20", [_al("10:20", "ani_alis")])
    assert len(tg) == 1 and tg[0].startswith("AKD30 alarm (1)")
    assert "ani_alis mesaj" in tg[0]


def test_karnesiz_toplu_ve_en_cok_2_mesaj(tg):
    uc = [_al("10:20", "ta_akd", hisse=h) for h in ("AAA", "BBB", "CCC")]
    AL.telegram_kuyruk(GUN, "10:20", uc)
    assert len(tg) == 1
    assert tg[0].startswith("AKD30 · kanıtı yok (3 koşul)")
    assert "işlem sinyali değil" in tg[0] and "AAA" in tg[0] and "teknik × akış" in tg[0]
    assert "AKD30 alarm" not in tg[0]                      # tek tek bağırma yok

    AL.telegram_kuyruk(GUN, "10:25", uc)                   # aralık dolmadı -> gitmez
    assert len(tg) == 1
    AL.telegram_kuyruk(GUN, "12:30", uc)                   # 2. toplu
    assert len(tg) == 2
    AL.telegram_kuyruk(GUN, "14:40", uc)                   # kota doldu
    AL.telegram_kuyruk(GUN, "17:45", uc)
    assert len(tg) == 2, "gün içinde 2'den çok toplu mesaj gönderilemez"
    k = json.loads((AL.CIKTI / "tg_kuyruk.json").read_text(encoding="utf-8"))
    assert k["toplu_sayi"] == AL.TG_TOPLU_EN_COK_MESAJ and k["toplu"], "gönderilmeyenler durumda birikiyor"


def test_tek_kosul_gun_sonuna_dogru_gider(tg):
    AL.telegram_kuyruk(GUN, "11:00", [_al("11:00", "ta_akd")])
    assert tg == [], f"TG_TOPLU_MIN={AL.TG_TOPLU_MIN} dolmadan gitmez"
    AL.telegram_kuyruk(GUN, "17:35", [])                   # TG_TOPLU_SON_AN sonrası: kalan koşul kaybolmaz
    assert len(tg) == 1 and "1 koşul" in tg[0]


def test_dusuk_onem_hic_cikmaz(tg):
    AL.telegram_kuyruk(GUN, "10:20", [_al("10:20", "ta_akd", onem="orta")])
    assert tg == []


def test_kacis_kapisi_eski_davranis(tg, monkeypatch):
    monkeypatch.setattr(AL, "_env", lambda ad, v: "1" if ad == AL.TG_KANITSIZ_ENV else v)
    AL.telegram_kuyruk(GUN, "10:20", [_al("10:20", "ta_akd")])
    assert len(tg) == 1 and tg[0].startswith("AKD30 alarm (1)")


# ------------------------------------------------------------------ (c) gölge: ekran/Telegram yok, üretim sürüyor
def _t_kontra():
    return {"S1": [], "S2": [], "S3": [],
            "S6": [{"h": "SSS", "k": ["VUR"], "d": 3.0}],
            "S7": [{"h": "BBB", "sk": -14.0}],
            "S8": [{"h": "AAA", "p": 95.0}]}


def test_golge_s6_s7_arsivde_kalir_ekranda_yok():
    t = _t_kontra()
    lk = S.liste_k(t)
    assert "S6" in lk and "S7" in lk, "arşiv (gün dosyası) birebir aynı kalmalı"
    gor = S.k_gorunur(lk)
    assert "S6" not in gor and "S7" not in gor and gor["S8"] == [{"h": "AAA", "p": 95.0}]


def test_golge_s6_s7_telegramda_yok():
    k = {"tetik": _t_kontra(), "liste": [], "liste_k": S.liste_k(_t_kontra()), "kontra_durum": {}}
    m = S.tg_metin(k)
    assert "S6 kısa tutuş tersi" not in m and "S7 ters Top-5" not in m
    assert "S8 BIL-M1 MLB alıp yükseltiyor" in m


def test_evre_karne_gec_alim_satim_golgede():
    import akd30_evre_karne as E
    assert E.GOLGE_B == ("Son 45 dk büyük alım", "Son 45 dk büyük satış")
    r = {"A": [], "gunler": ["x"],
         "B": [{"etiket": "Son 45 dk büyük alım", "ert": {"n": 11}}, {"etiket": "Son 45 dk büyük satış", "ert": {"n": 10}},
               {"etiket": "BofA günü net alıcı kapattı (≥ hacmin %2'si)", "ert": {"n": 40}}]}
    b_gor = [x for x in r["B"] if x["etiket"] not in E.GOLGE_B]
    b_golge = [x for x in r["B"] if x["etiket"] in E.GOLGE_B]
    assert [x["etiket"] for x in b_gor] == ["BofA günü net alıcı kapattı (≥ hacmin %2'si)"]
    assert len(b_golge) == 2 and all(x["ert"]["n"] for x in b_golge), "ölçüm sürüyor, yalnız yer değişti"


def test_gunici_firsat_golge_ama_kayit_suruyor(tmp_path, monkeypatch):
    """#17: aday kartları susar (acik False) ama firsat_gunici.kaydet yine çağrılır (20 güne kadar ölçüm)."""
    import firsat_canli as FC
    assert FC.GUNICI_ACIK is False
    cagri: list[str] = []
    kural = {"hedef": 0.6, "stop": 0.4, "ufuk_dk": 60, "surum": 1, "kurumlar": {}}
    yol = tmp_path / "kural.json"
    yol.write_text(json.dumps(kural), encoding="utf-8")
    sahte = types.ModuleType("firsat_gunici")
    sahte.KURAL = yol
    sahte.KARNE = tmp_path / "karne.json"
    sahte.canli = lambda T, D, k: {"saat": "11:00", "uzun": [{"h": "AAA", "yon": 1}], "kisa": []}
    sahte.kaydet = lambda gun, c, T, D, k: cagri.append("kaydet")
    sahte.defter = lambda T, D, gun, k: {"ozet": {}, "satir": []}
    monkeypatch.setitem(sys.modules, "firsat_gunici", sahte)
    c = FC.gunici_oneri(None, None, GUN)
    assert cagri == ["kaydet"], "gölge = üretim ve kayıt sürer"
    assert c["acik"] is False and "gölge" in c["neden"]
    assert c["uzun"], "liste üretilmeye devam ediyor (ekran kapısı acik bayrağında)"


# ------------------------------------------------------------------ (d) TUZAK: S8 satırı kaybolmasın
def test_s8_veri_yok_satiri_kaybolmaz():
    """Eski koşul `"S7" in t` idi: S6/S7 gölgeye alınınca S8'in "veri yok" satırı da sessizce kayboluyordu."""
    t = {"S1": [], "S2": [], "S3": [], "S6": [], "S7": [], "S8": []}
    k = {"tetik": t, "liste": [], "liste_k": S.liste_k(t), "kontra_durum": {"S6": "veri yok", "S8": "veri yok"}}
    m = S.tg_metin(k)
    assert "S8 BIL-M1 MLB alıp yükseltiyor (kısa tutuş) veri yok" in m
    assert "S6" not in m and "S7" not in m


def test_kontra_satiri_gosterilecek_sey_yoksa_bos():
    t = {"S1": [], "S2": [], "S3": [], "S6": [{"h": "SSS", "k": ["VUR"], "d": 1.0}], "S7": []}
    k = {"tetik": t, "liste": [], "liste_k": S.liste_k(t), "kontra_durum": {}}
    assert S.kontra_satiri(k) == ""
    assert "Kontrarian" not in S.tg_metin(k)
    assert S.tg_metin(k).endswith(S.NOT)      # boş satır eklenmedi


# ------------------------------------------------------------------ (e) iki nüfus: kyn etiketi + genel_olay
# 17.11 ŞEF ŞARTI: görünen nüfus (alarm_durum + log + replay) ile üretilen nüfus (+ ta_olay jsonl) KARIŞMAZ.
# Log satırı aynı ta_akd alarmını `ta` yükü olmadan kurduğu için tekilleme anahtarını kapıyor ve yön kayboluyordu.
_LOG_SATIR = f"{GUN} 10:30 [yuksek] ta_akd BBB MLB | BBB 1D arz 100-102 icinde (izleme)\n"


def _olay_satir(an, hisse, tip="ta_akd", ta=True):
    a = {"kayit": "alarm", "gun": GUN, "an": an, "hisse": hisse, "kurum": "MLB", "tip": tip,
         "onem": "yuksek", "mesaj": f"{hisse} olay", "id": f"{GUN}-ta-K2-{hisse}-{an}"}
    if ta:
        a["ta"] = {"yon": "long", "olay_an": an, "kural": "K2"}
    return json.dumps(a, ensure_ascii=False) + "\n"


@pytest.fixture
def kaynaklar(tmp_path, monkeypatch):
    """PANO + LOG tmp'ye alınır (canlı veri okunmaz/yazılmaz). alarm_durum dolu -> replay dalı tetiklenmez."""
    monkeypatch.setattr(K, "PANO", tmp_path)
    monkeypatch.setattr(K, "LOG", tmp_path / "akd30_alarm.log")
    durum = {"gun": GUN, "alarmlar": [{"id": f"{GUN}-ani-AAA", "an": "10:00", "tip": "ani_alis", "hisse": "AAA",
                                       "kurum": "MLB", "onem": "yuksek", "mesaj": "AAA ani alım"}]}
    (tmp_path / "alarm_durum.json").write_text(json.dumps(durum, ensure_ascii=False), encoding="utf-8")
    (tmp_path / "akd30_alarm.log").write_text(_LOG_SATIR, encoding="utf-8")
    (tmp_path / f"ta_olay_{GUN}.jsonl").write_text(
        _olay_satir("10:30", "BBB")                      # log satırının eşi: yükü O taşıyor -> ayrı kayıt
        + _olay_satir("11:00", "CCC")                    # eşi yok -> yeni alarm
        + _olay_satir("10:00", "AAA", "ani_alis", ta=False),   # eşi var, yük yok -> düşer
        encoding="utf-8")
    return tmp_path


def test_olay_kaynagi_tekillemeye_takilmiyor(kaynaklar):
    al, kaynak = K.alarmlari_oku(GUN)
    kyn = sorted((a["an"], a["hisse"], a["kyn"]) for a in al)
    assert kyn == [("10:00", "AAA", "durum"),      # olay kopyası (yüksüz) düştü
                   ("10:30", "BBB", "log"),        # görünen satır yerinde kaldı
                   ("10:30", "BBB", "olay"),       # yükü taşıyan satır yanında durur
                   ("11:00", "CCC", "olay")]       # eşi olmayan alarm eklendi
    assert any("olay +1 (+1 yük tamamlama)" in x for x in kaynak)


def test_kyn_yoksa_durum_sayilir():
    f = {"AAA": _seri(600, 60, 0.1), "XU030": _seri(600, 60, 0.01, 1000.0)}
    a = {"id": "x", "an": "10:00", "tip": "ani_alis", "hisse": "AAA", "kurum": "MLB", "onem": "orta", "mesaj": "x"}
    assert K.puanla(GUN, [a], f)[0][0]["kyn"] == "durum"   # eski arşiv/çağrı: etiketsiz = görünen


def _iki_nufus():
    f = {h: _seri(600, 120, 0.1) for h in ("AAA", "BBB", "CCC")} | {"XU030": _seri(600, 120, 0.01, 1000.0)}
    gor = [{"id": "a", "an": "10:00", "tip": "ani_alis", "hisse": "AAA", "kurum": "MLB", "onem": "yuksek",
            "mesaj": "x", "kyn": "durum"},
           {"id": "b", "an": "10:30", "tip": "ta_akd", "hisse": "BBB", "kurum": "MLB", "onem": "yuksek",
            "mesaj": "x", "kyn": "log"}]                                   # `ta` YOK -> puanlanamaz
    olay = [{"id": "b2", "an": "10:30", "tip": "ta_akd", "hisse": "BBB", "kurum": "MLB", "onem": "yuksek",
             "mesaj": "x", "kyn": "olay", "ta": {"yon": "long", "olay_an": "10:25"}},
            {"id": "c", "an": "11:00", "tip": "ta_akd", "hisse": "CCC", "kurum": "MLB", "onem": "yuksek",
             "mesaj": "x", "kyn": "olay", "ta": {"yon": "long", "olay_an": "10:55"}}]
    return K.puanla(GUN, gor, f)[0], K.puanla(GUN, gor + olay, f)[0]


def test_genel_canli_geriye_uyumlu():
    """Yeni kaynak eklenmesi GÖRÜNEN nüfusun sayılarını değiştirmez (eski karne birebir aynı)."""
    yalniz_gor, tam = _iki_nufus()
    a, b = K.ozet(yalniz_gor)["30"], K.ozet(tam)["30"]
    for anahtar in ("genel", "genel_canli", "genel_ilk", "trend", "cfar", "bekliyor", "yok", "n_replay"):
        assert a[anahtar] == b[anahtar], anahtar
    assert b["genel"]["n"] == 1 and b["genel_canli"]["n"] == 1   # yalnız AAA; ta_akd log satırı yönsüz


def test_olay_alarmi_yalniz_genel_olayda():
    _, tam = _iki_nufus()
    o = K.ozet(tam)["30"]
    assert o["n_olay"] == 2 and o["n_uretilen"] == 3        # AAA + BBB(olay) + CCC; log BBB çift sayılmaz
    assert o["genel_olay"]["n"] == 3 > o["genel"]["n"]      # üretilen nüfusta ta_akd'ler puanlanıyor
    assert o["tip_olay"]["ta_akd"]["n"] == 2
    assert "ta_akd" not in {t for t, x in o["tip"].items() if x.get("n")}   # görünende puanlanan ta_akd yok


def test_v10_canli_varsayilan_toplu_mesaj_yok():
    import re
    from pathlib import Path
    m = re.search(r"^TG_TOPLU_EN_COK_MESAJ = (\d+)", Path(AL.__file__).read_text(encoding="utf-8"), re.M)
    assert m and m[1] == "0"
