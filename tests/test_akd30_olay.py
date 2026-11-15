"""15.11 S2: karar alanları (gunun_olayi, olaylar, tip_karne) + ölçüm kayıtları (akd30_olcum) + ham mesaj koruması."""
import copy
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import akd30_alarm as A  # noqa: E402
import akd30_karne as K  # noqa: E402
import akd30_olay as O  # noqa: E402
import akd30_olcum as M  # noqa: E402
import akd30_portal as P  # noqa: E402

GUN = "2026-11-13"
YON_DILI = ("yükselir", "düşer", "Bak", "al!", "sat!")


def _al(an, tip, hisse="ASELS", kurum="MLB", **ek):
    a = {"id": f"{GUN}-{tip}-{hisse}-{kurum}-{an}", "an": an, "tip": tip, "hisse": hisse, "kurum": kurum,
         "kurum_adi": "BofA", "tepe_tl": -351e6, "simdi_tl": 7e6, "geri_pay": 1.0, "mesaj": "ham mesaj"}
    a.update(ek)
    return a


# ---------------------------------------------------------------- olaylar
def test_olaylar_pencere_ile_birlesir_ve_kisa_tek_satir():
    al = [_al("12:02", "satis_alisa"), _al("12:10", "satis_alisa"), _al("12:28", "satis_alisa"),
          _al("14:00", "satis_alisa"),                     # 92 dk ara > 60 → yeni olay
          _al("12:05", "alis_satisa", tepe_tl=188e6, simdi_tl=74e6),   # karşı taraf → ayrı olay
          _al("12:06", "ani_alis", simdi_tl=50e6)]          # aynı aile + aynı taraf (alış) → 12:02 olayına katılır
    o = O.olaylar(al, GUN)
    ilk = [x for x in o if x["ilk"] == "12:02"][0]
    assert ilk["say"] == 4 and ilk["son"] == "12:28" and ilk["taraf"] == "alis" and ilk["tipler"] == ["satis_alisa", "ani_alis"]
    assert any(x["ilk"] == "14:00" and x["say"] == 1 for x in o)
    assert any(x["taraf"] == "satis" and x["tip"] == "alis_satisa" for x in o)
    for x in o:
        assert len(x["kisa"]) <= 90 and "\n" not in x["kisa"]
        assert not any(w in x["kisa"] for w in YON_DILI)
        assert set(x) >= {"id", "hisse", "kurum", "tip", "taraf", "ilk", "son", "say", "kisa"}
    assert [x["son"] for x in o] == sorted((x["son"] for x in o), reverse=True)


def test_olaylar_ham_mesaji_degistirmez():
    al = [_al("12:02", "satis_alisa"), _al("12:10", "satis_alisa", mesaj="x" * 400)]
    once = copy.deepcopy(al)
    O.olaylar(al, GUN)
    assert al == once


def test_karne_ayristiricisi_ham_mesaji_okumaya_devam_eder():
    """akd30_karne.py:175: piyasa_donusu yönü log mesajından ("net alıcıydı"/"net satıcıydı"); faz "toplama"/"dağıtım".
    Alarm metni bu ifadeleri taşımaya devam etmeli; yeni alanlar mesaja dokunmaz."""
    m_al = A.donus_mesaj("BofA", "PİYASA (BIST100)", "al", 578e6, 228e6, 0.61, -50e6, 2, toplam=True)
    m_sat = A.donus_mesaj("Vakıf", "PİYASA (BIST100)", "sat", 619e6, -491e6, 0.21, 103e6, 0, toplam=True)
    assert "net alıcıydı" in m_al and "net satıcıydı" in m_sat
    for m, beklenen in ((m_al, -1), (m_sat, 1)):
        satir = A._log_satir(GUN, {"an": "15:23", "onem": "yuksek", "tip": "piyasa_donusu", "hisse": "PİYASA",
                                   "kurum": "MLB", "mesaj": m})
        g = K._LOG_RE.match(satir)
        assert g and g.group(7) == m
        tepe = 1 if ("net alıcıydı" in m or "kadar aldı" in m) else -1 if ("net satıcıydı" in m or "kadar sattı" in m) else None
        assert K.beklenen_yon({"tip": "piyasa_donusu", "tepe_tl": tepe}) == beklenen


# ---------------------------------------------------------------- günün olayı
def _gun_kur(kok: Path, fiyat: dict, kurum: dict):
    g = kok / GUN
    g.mkdir(parents=True)
    f = {"f": {h: {"18:10": p1} for h, (p0, p1) in fiyat.items()}, "onceki": {h: p0 for h, (p0, p1) in fiyat.items()}}
    (g / "fiyat_1dk.json").write_text(json.dumps(f), encoding="utf-8")
    for h, rows in kurum.items():   # rows: [(kurum, net_lot, mal, hacim)]
        sat = [{"kurum": k, "net_lot": l, "mal": m, "hacim": v} for k, l, m, v in rows]
        (g / f"hisse_{h}.json").write_text(json.dumps({"veri_gunu": GUN, "satirlar": sat}), encoding="utf-8")


def test_gunun_olayi_kural_ve_toplamlar(tmp_path, monkeypatch):
    monkeypatch.setattr(O, "ANLIK", tmp_path)
    # ASTOR: −%7,56, BofA −864 / hacim 10.283 mn = %8,4 → ikisi. EREGL: BofA +183 / 2.968 = %6,2 → yalnız kurum.
    _gun_kur(tmp_path, {"ASTOR": (177.2, 163.8), "EREGL": (100.0, 102.0)},
             {"ASTOR": [("MLB", -5_277_000, 163.8, 10_000e6), ("IYM", 1_000_000, 163.8, 10_566e6)],
              "EREGL": [("MLB", 1_829_000, 100.0, 3_000e6), ("IYM", -100_000, 100.0, 2_936e6)]})
    v = O.gunun_olayi(GUN)
    assert v["hisse"] == "ASTOR" and v["tur"] == "ikisi" and v["kurum"] == "MLB" and v["degisim_pct"] == -7.56
    assert v["kurum_net_mn_tl"] == round(-5_277_000 * 163.8 / 1e6, 1)
    assert v["kurum_toplam_mn_tl"] == round((-5_277_000 * 163.8 + 1_829_000 * 100.0) / 1e6, 1)
    assert v["kurum_toplam_haric_mn_tl"] == round(1_829_000 * 100.0 / 1e6, 1)
    assert "\n" not in v["metin"] and not any(w in v["metin"] for w in YON_DILI)


def test_gunun_olayi_esik_alti_null(tmp_path, monkeypatch):
    monkeypatch.setattr(O, "ANLIK", tmp_path)
    _gun_kur(tmp_path, {"ASTOR": (100.0, 104.9)}, {"ASTOR": [("MLB", 49_000, 100.0, 100e6), ("IYM", -49_000, 100.0, 100e6)]})
    assert O.gunun_olayi(GUN) is None          # %4,9 fiyat, %4,9 kurum: ikisi de eşik altı
    assert O.gunun_olayi("2026-01-01") is None  # veri yok → null, uydurma yok


# ---------------------------------------------------------------- tip karnesi
def test_gun_kumeli_aralik_ve_etiket():
    p, ga = O.gun_kumeli([(6, 10), (4, 10), (5, 10)])
    assert p == 50.0 and ga[0] < 50 < ga[1]
    p, ga = O.gun_kumeli([(9, 10)])
    assert p == 90.0 and ga is None               # tek gün: aralık kurulmaz
    assert O.etiket(25, 75.0, [71.0, 79.0], 30.0) == "kanit"
    assert O.etiket(25, 75.0, [71.0, 79.0], 15.0) == "ipucu"   # maliyet (20 bp) altı
    assert O.etiket(10, 75.0, [45.0, 95.0], 30.0) == "yazi-tura"
    assert O.etiket(10, 75.0, [60.0, 90.0], 30.0) == "ipucu"   # n_gun < 20


def test_tip_karne_arsivden_gun_bazli(tmp_path):
    def r(tip, yon, getiri, fazla):
        return {"tip": tip, "yon": yon, "u": {"30": {"durum": "tamam", "getiri": getiri, "fazla": fazla, "isabet": getiri * (1 if yon == "yukari" else -1) > 0}}}
    for i, g in enumerate(("2026-11-12", "2026-11-13")):
        s = [r("satis_alisa", "yukari", 0.2, 0.1)] * 30 + [r("satis_alisa", "yukari", -0.2, -0.1)] * (30 if i else 10) \
            + [r("ta_akd", None, 0, None)] + [r("satis_alisa", "yukari", 0, 0)]   # ta_akd puansız, nötr sayılmaz
        (tmp_path / f"{g}.json").write_text(json.dumps({"gun": g, "sonuclar": s}), encoding="utf-8")
    t = O.tip_karne(tmp_path)
    s = t["satis_alisa"]
    assert s["n_alarm"] == 100 and s["n_gun"] == 2 and s["isabet_pct"] == 60.0
    assert s["etiket"] in ("yazi-tura", "ipucu") and s["etiket"] != "kanit"
    assert t["ta_akd"] == {"n_alarm": 0, "n_gun": 0, "isabet_pct": None, "isabet_ga": None, "fazla_bp": None, "etiket": "ipucu"}


# ---------------------------------------------------------------- portal gövdesi
def test_portal_karar_alanlari_hafif_govdede(monkeypatch):
    monkeypatch.setattr(O, "alanlar", lambda gun, al: {"gunun_olayi": {"hisse": "ASTOR"}, "olaylar": [], "tip_karne": {}})
    ek = P.karar_alanlari(GUN)
    assert set(ek) == {"gunun_olayi", "olaylar", "tip_karne"}
    hafif, agir = P.bol({"gun": GUN, "anlik": [], "anlik_ozet": [], **ek, "yakin": {}, "pencere": {"p": {}, "skor": {}}})
    assert hafif["gunun_olayi"] == {"hisse": "ASTOR"} and "gunun_olayi" not in agir
    assert P.karar_alanlari(None) == {"gunun_olayi": None, "olaylar": None, "tip_karne": None}


def test_portal_karar_alanlari_hata_govdeyi_dusurmez(monkeypatch):
    def patla(gun, al):
        raise RuntimeError("x")
    monkeypatch.setattr(O, "alanlar", patla)
    assert P.karar_alanlari(GUN) == {"gunun_olayi": None, "olaylar": None, "tip_karne": None}


# ---------------------------------------------------------------- ölçüm kayıtları
def _olcum_gun(kok: Path, bas="0955", son="1814"):
    g = kok / GUN
    for d in ("seri", "seri_hacim"):
        (g / d).mkdir(parents=True)
    anlar = [bas] + (["1030"] if bas < "1030" else []) + ["1730", son]   # geç başlayan günde 10:30 anlığı yok
    net = {bas: 0, "1030": 100e6, "1730": 150e6, son: 120e6}
    for a in anlar:
        (g / "seri" / f"{a}.json").write_text(json.dumps({"ASTOR": [["MLB", 0, net[a]], ["IYM", 0, -net[a]]]}), encoding="utf-8")
        (g / "seri_hacim" / f"{a}.json").write_text(json.dumps({"ASTOR": {bas: 0, "1030": 1000e6, "1730": 4000e6, son: 5000e6}[a]}), encoding="utf-8")
    f = {"f": {"ASTOR": {"10:30": 99.0, "17:30": 100.0, "18:10": 101.0}, "XU030": {"10:30": 10.0, "17:30": 10.0, "18:10": 10.1}},
         "onceki": {"ASTOR": 100.0, "XU030": 10.0}}
    (g / "fiyat_1dk.json").write_text(json.dumps(f), encoding="utf-8")


def test_ilk30_son30_satir_ve_yarim(tmp_path, monkeypatch):
    monkeypatch.setattr(M, "ANLIK", tmp_path)
    _olcum_gun(tmp_path)
    r = [x for x in M.ilk30_son30(GUN) if x["hisse"] == "ASTOR"][0]
    assert r["yarim"] is False and r["ilk30_getiri"] == -1.0 and r["son30_getiri"] == 1.0 and r["xu_son30"] == 1.0
    assert r["mlb_ilk30_tl"] == 100e6 and r["skor5_ilk30"] == 0.0            # alıcı = satıcı → skor 0
    assert r["mlb_son30_tl"] == -30e6 and r["hacim_son30"] == 1000e6         # yalnız 17:30 → kapanış penceresi
    t2 = tmp_path / "yarim"
    monkeypatch.setattr(M, "ANLIK", t2)
    _olcum_gun(t2, bas="1113")
    r2 = M.ilk30_son30(GUN)[0]
    assert r2["yarim"] is True and "11:13" in r2["neden"]


def test_olcum_yaz_idempotent(tmp_path):
    y = tmp_path / "k.jsonl"
    M.yaz(y, "2026-11-12", [{"gun": "2026-11-12", "hisse": "A", "x": 1}])
    M.yaz(y, GUN, [{"gun": GUN, "hisse": "A", "x": 1}])
    M.yaz(y, GUN, [{"gun": GUN, "hisse": "A", "x": 2}])
    s = [json.loads(x) for x in y.read_text(encoding="utf-8").splitlines()]
    assert [(r["gun"], r["x"]) for r in s] == [("2026-11-12", 1), (GUN, 2)]
