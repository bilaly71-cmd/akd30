"""Açılış seansı hacmi günlük kaydı (araclar/acilis_hacim.py) + gün sonu kancası + nabız uyarısı (17.12.2026). Ağ yok.
17.12 ek: kapanış seansı alanları (sürüm 2), müzayede ayağı okuma/kayma, karne_olcu müzayede yan tablosu."""
import datetime as dt
import json
import sys
import types
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "araclar"))
import acilis_hacim as AH  # noqa: E402
import akd30_nabiz as N  # noqa: E402

KODLAR = [f"K{i:02d}" for i in range(30)]
YANIT = json.dumps({"row_count": 2, "table": (
    "| kod | a_mum | a_fiyat | a_fiyat_min | a_lot | a_tl | d1_fiyat | d1_lot | d1_tl | gun_lot | gun_tl | n_mum |\n"
    "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |\n"
    "| K00 | 1 | 332.75 | 332.75 | 96394 | 32075104.25 | 329.5 | 303567 | 100441767.5 | 40813497 | 13634530378 | 484 |\n"
    "| K01 | 0 | null | null | null | null | 10.1 | 500 | 5050 | 90000 | 909000 | 470 |")})


def _evren(anlik: Path, gun: str, kod=KODLAR):
    d = anlik / gun
    d.mkdir(parents=True, exist_ok=True)
    (d / "fiyat_1dk.json").write_text(json.dumps({"f": {k: {"10:01": 1} for k in kod + ["XU030"]}}), encoding="utf-8")


def test_sql_utc_pencere_ve_filter_yok():
    q = AH.sql("2026-12-16", ["THYAO", "GARAN"])
    assert "FILTER" not in q and "CASE WHEN" in q   # sunucu FILTER reddediyor (17.12)
    assert "zaman_utc < TIMESTAMP '2026-12-16 07:00:00'" in q          # 10:00 TR öncesi = açılış seansı
    assert "zaman_utc = TIMESTAMP '2026-12-16 07:00:00'" in q          # 10:00 mumu
    assert ">= TIMESTAMP '2026-12-16 06:00:00'" in q and "< TIMESTAMP '2026-12-16 16:00:00'" in q
    assert "ARRAY['THYAO','GARAN']" in q and "LIMIT 300" in q


def test_ayristir_sayilar_ve_null():
    r = AH.ayristir(YANIT)
    assert r[0]["kod"] == "K00" and r[0]["a_lot"] == 96394 and r[0]["a_fiyat"] == 332.75
    assert r[1]["a_fiyat"] is None and r[1]["a_mum"] == 0


def test_gun_cek_yazar_pay_ve_tam(tmp_path):
    _evren(tmp_path, "2026-12-16")
    istek = []
    m = AH.gun_cek("2026-12-16", dt.datetime(2026, 12, 16, 18, 12), tmp_path, sorgu=lambda q: istek.append(q) or YANIT)
    assert "XU030" not in istek[0] and m.startswith("2026-12-16: 2/30 hisse, açılış eşleşmesi 1, kapanış eşleşmesi 0, tam=hayır")
    d = json.loads(AH.yol("2026-12-16", tmp_path).read_text(encoding="utf-8"))
    k0, k1 = d["h"]["K00"], d["h"]["K01"]
    assert d["tam"] is False and "a_fiyat_min" not in k0 and k0["a_tl"] == 32075104 and k0["a_pay"] == round(32075104 / 13634530378, 4)
    assert k1["a_pay"] is None and k1["a_tl"] is None
    AH.gun_cek("2026-12-16", dt.datetime(2026, 12, 17, 18, 12), tmp_path, sorgu=lambda q: YANIT)
    assert json.loads(AH.yol("2026-12-16", tmp_path).read_text(encoding="utf-8"))["tam"] is True


def test_gun_cek_veri_yoksa_yazmaz(tmp_path):
    _evren(tmp_path, "2026-11-27")
    m = AH.gun_cek("2026-11-27", dt.datetime(2026, 12, 17, 1, 0), tmp_path, sorgu=lambda q: json.dumps({"table": ""}))
    assert "veri yok" in m and not AH.yol("2026-11-27", tmp_path).exists()


def test_kodlar_onceki_gune_duser_ve_kucuk_evreni_almaz(tmp_path):
    _evren(tmp_path, "2026-12-15")
    _evren(tmp_path, "2026-12-16", kod=["A", "B"])   # yarım dosya (25'ten az) atlanır
    assert AH.kodlar("2026-12-17", tmp_path) == sorted(KODLAR)
    assert AH.kodlar("2026-12-01", tmp_path) == []


def test_eksik_tam_olmayan_ve_bugun_kurali(tmp_path):
    tatil = {dt.date(2026, 12, 15)}
    AH.yaz({"gun": "2026-12-14", "tam": True, "h": {}}, tmp_path)
    AH.yaz({"gun": "2026-12-16", "tam": False, "h": {}}, tmp_path)
    sabah = AH.eksik(dt.datetime(2026, 12, 17, 9, 0), tmp_path, n=4, tatil=tatil)
    assert sabah == ["2026-12-11", "2026-12-16"]                     # 14.12 tam, 15.12 tatil, 17.12 henüz erken
    aksam = AH.eksik(dt.datetime(2026, 12, 17, 18, 12), tmp_path, n=4, tatil=tatil)
    assert aksam == ["2026-12-11", "2026-12-16", "2026-12-17"]        # n=4: 11,14,16,17; 17.12 artık bakılır


def test_doldur_anahtar_yoksa_durur(tmp_path):
    for g in ("2026-12-15", "2026-12-16"):
        _evren(tmp_path, g)
    sayac = []

    def patla(q):
        sayac.append(q)
        raise RuntimeError("TOKEN_BITTI: yeniden 'giris' gerekli")
    m = AH.doldur(dt.datetime(2026, 12, 16, 9, 0), tmp_path, sorgu=patla)
    assert len(sayac) == 1 and "RuntimeError" in m


def test_gunsonu_kancasi_yalniz_canli_turda(monkeypatch):
    import akd30_gunsonu as G
    cagri = []
    monkeypatch.setitem(sys.modules, "acilis_hacim", types.SimpleNamespace(arka_baslat=lambda: cagri.append(1) or "açılış hacmi arka planda"))
    monkeypatch.setattr(G, "uret", lambda gun=None: None)
    assert G.tur() == "gün sonu: veri yok | açılış hacmi arka planda" and cagri == [1]
    assert G.tur("2026-12-16") == "gün sonu: veri yok" and cagri == [1]   # elle geçmiş gün: tetiklemez


def _nabiz_kur(tmp, onceki: str, acilis: bool):
    v, p = tmp / "veri", tmp / "pano"
    v.mkdir(); p.mkdir()
    gd = tmp / "anlik" / onceki
    gd.mkdir(parents=True)
    (gd / "fiyat_1dk.json").write_text("{}")
    if acilis:
        (gd / "acilis_hacim.json").write_text("{}")
    return v, p


def test_nabiz_onceki_gun_eksikse_uyarir(tmp_path):
    v, p = _nabiz_kur(tmp_path, "2026-12-11", acilis=False)   # Pazartesi 14.12 -> Cuma 11.12
    kod = [s["kod"] for s in N.kontrol(dt.datetime(2026, 12, 14, 11, 0), p, v)]
    assert kod == ["acilis_hacim_eksik"]
    assert N.kontrol(dt.datetime(2026, 12, 14, 9, 30), p, v) == []   # seans dışı bakılmaz


def test_nabiz_kayit_varsa_ya_da_dongu_kosmadiysa_sessiz(tmp_path):
    v, p = _nabiz_kur(tmp_path, "2026-12-11", acilis=True)
    assert N.kontrol(dt.datetime(2026, 12, 14, 11, 0), p, v) == []
    assert N._acilis(tmp_path / "anlik", dt.datetime(2026, 12, 16, 11, 0)) == []   # 15.12 klasörü yok: döngü koşmamış


# ---------------------------------------------------------------- 17.12: kapanış seansı + müzayede ayağı (kayma bağlantısı)
YANIT2 = json.dumps({"row_count": 2, "table": (
    "| kod | a_mum | a_fiyat | a_lot | a_tl | d1_fiyat | k_mum | k_fiyat | k_fiyat_min | k_lot | k_tl | kf_lot | kf_tl | gun_lot | gun_tl | n_mum |\n"
    "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |\n"
    "| K00 | 1 | 332.75 | 96394 | 32075104.25 | 329.5 | 1 | 327.75 | 327.75 | 373714 | 122484763.5 | 61507 | 20158919.25 | 40813497 | 13634530378 | 484 |\n"
    "| K01 | 1 | 10.1 | 500 | 5050 | 10.1 | 0 | null | null | null | null | null | null | 90000 | 909000 | 470 |")})


def test_sql_kapanis_seansi_penceresi():
    q = AH.sql("2026-12-16", ["THYAO"])
    assert "zaman_utc >= TIMESTAMP '2026-12-16 15:01:00' AND zaman_utc < TIMESTAMP '2026-12-16 15:08:00'" in q   # 18:01-18:07 TR
    assert "zaman_utc >= TIMESTAMP '2026-12-16 15:08:00' AND zaman_utc < TIMESTAMP '2026-12-16 15:11:00'" in q   # 18:08-18:10 TR
    assert "AS k_tl" in q and "AS kf_tl" in q and "FILTER" not in q


def test_kayit_kapanis_alanlari_surum2(tmp_path):
    _evren(tmp_path, "2026-12-16")
    m = AH.gun_cek("2026-12-16", dt.datetime(2026, 12, 16, 19, 0), tmp_path, sorgu=lambda q: YANIT2)
    assert "açılış eşleşmesi 2, kapanış eşleşmesi 1, tam=evet" in m
    d = json.loads(AH.yol("2026-12-16", tmp_path).read_text(encoding="utf-8"))
    k0, k1 = d["h"]["K00"], d["h"]["K01"]
    assert d["surum"] == 2 and "k_fiyat_min" not in k0 and k0["k_tl"] == 122484764 and k0["kf_tl"] == 20158919
    assert k0["k_pay"] == round(122484764 / 13634530378, 4) and k1["k_pay"] is None and k1["k_mum"] == 0


def test_gun_cek_daha_dolu_kaydi_ezmez(tmp_path):
    _evren(tmp_path, "2026-12-16")
    AH.gun_cek("2026-12-16", dt.datetime(2026, 12, 16, 19, 0), tmp_path, sorgu=lambda q: YANIT2)     # 2 hisse
    tek = json.dumps({"table": json.loads(YANIT2)["table"].rsplit("\n", 1)[0]})            # yalnız K00
    m = AH.gun_cek("2026-12-16", dt.datetime(2026, 12, 17, 1, 0), tmp_path, sorgu=lambda q: tek)
    assert "yazılmadı" in m and len(json.loads(AH.yol("2026-12-16", tmp_path).read_text(encoding="utf-8"))["h"]) == 2


def _mz_dosya(anlik: Path, gun: str, h: dict):
    AH.yaz({"gun": gun, "tam": True, "h": h}, anlik)


def test_ayak_esles_fiyat_ve_fintables_duzeltmesi(tmp_path):
    f = 369.15319014529376                   # Fintables sonradan düzeltilmiş fiyat (BIMAS 01.12 vakası); yerel 371.5
    oran = 371.5 / f
    _mz_dosya(tmp_path, "2026-12-01", {
        "BIM": {"a_mum": 1, "a_fiyat": f, "a_tl": 900_000, "d1_fiyat": 368.0, "k_mum": 1, "k_fiyat": 370.0, "k_tl": 5_000_000},
        "ESK": {"a_mum": 1, "a_fiyat": 10.0, "a_tl": 1_000_000, "d1_fiyat": 10.0},                       # sürüm 1: kapanış alanı yok
        "YOK": {"a_mum": 0, "a_fiyat": None, "a_tl": None, "d1_fiyat": 5.0, "k_mum": 1, "k_fiyat": 5.0, "k_tl": 1}})
    ham = AH.ayak("2026-12-01", "BIM", "acilis", 371.5, tmp_path)
    assert ham["esles"] and ham["fiyat_esit"] is False and ham["duzeltme"] is None
    duz = AH.ayak("2026-12-01", "BIM", "acilis", 371.5, tmp_path, yerel_d1=368.0 * oran)
    assert duz["fiyat_esit"] is True and duz["duzeltme"] == round(oran, 6) and duz["tl"] == 900_000
    assert AH.ayak("2026-12-01", "BIM", "acilis", 380.0, tmp_path, yerel_d1=368.0 * oran)["fiyat_esit"] is False
    assert AH.ayak("2026-12-01", "ESK", "kapanis", 10.0, tmp_path) is None          # kapanış alanı yok -> ölçülemez
    assert AH.ayak("2026-12-01", "ESK", "acilis", 10.0, tmp_path)["fiyat_esit"] is True
    assert AH.ayak("2026-12-01", "YOK", "acilis", 5.0, tmp_path)["esles"] is False  # açılışta eşleşme yok
    assert AH.ayak("2026-12-02", "BIM", "acilis", 1.0, tmp_path) is None and AH.ayak(None, "BIM", "acilis") is None
    AH.yaz({"gun": "2026-12-03", "tam": False, "h": {"BIM": {"a_mum": 1, "a_fiyat": 1.0, "a_tl": 9, "k_mum": 0, "k_tl": None}}}, tmp_path)
    assert AH.ayak("2026-12-03", "BIM", "kapanis", 1.0, tmp_path) is None             # 18:11 çekimi: kapanış oturmadı
    assert AH.ayak("2026-12-03", "BIM", "acilis", 1.0, tmp_path)["esles"] is True      # açılış ayağı geçerli


def test_muzayede_kayma_ayak_basi_yarim_spread():
    iyi = {"tl": 1_000_000, "esles": True, "fiyat_esit": True}
    ince = {"tl": 100_000, "esles": True, "fiyat_esit": True}
    bayat = {"tl": 1_000_000, "esles": True, "fiyat_esit": False}   # ölçü fiyatı sürekli işlemden: spread öder
    assert AH.sigar(1_000_000, 100_000) and not AH.sigar(1_000_000, 100_001) and not AH.sigar(None, 1)
    assert AH.muzayede_kayma(10.0, iyi, iyi, 50_000) == 0.0
    assert AH.muzayede_kayma(10.0, iyi, ince, 50_000) == 5.0          # 50K > %10 x 100K
    assert AH.muzayede_kayma(10.0, ince, ince, 5_000) == 0.0
    assert AH.muzayede_kayma(10.0, bayat, iyi, 50_000) == 5.0
    assert AH.muzayede_kayma(10.0, None, iyi, 50_000) is None and AH.muzayede_kayma(None, iyi, iyi, 1) is None


def test_karne_muzayede_tablosu_ust_satira_dokunmaz():
    import karne_olcu as KO
    iyi = {"tl": 5_000_000, "esles": True, "fiyat_esit": True, "duzeltme": None}
    ince = {"tl": 300_000, "esles": True, "fiyat_esit": True, "duzeltme": 1.01}
    K = {"L1": [{"gun": "2026-12-01", "sira": (0, 0), "fz": 30.0, "kayma": 10.0, "mz": (iyi, iyi)},
                {"gun": "2026-12-01", "sira": (0, 1), "fz": -20.0, "kayma": 10.0, "mz": (ince, iyi)},
                {"gun": "2026-12-02", "sira": (0, 0), "fz": 10.0, "kayma": 10.0, "mz": (iyi, iyi)},
                {"gun": "2026-12-02", "sira": (0, 1), "fz": 50.0, "kayma": 10.0},                      # kayıt yok
                {"gun": "2026-12-02", "sira": (0, 2), "fz": 5.0, "kayma": None, "mz": (iyi, iyi)}],     # fiyatsız
         "L3": [{"gun": "2026-12-01", "sira": (0, 0), "fz": 99.0, "kayma": 10.0, "mz": (iyi, iyi)}]}
    M = {m["kart"]: m for m in KO.muzayede_tablosu(K, {"komisyon_bp": 0.0}, merdiven=(20_000, 250_000))}
    assert set(M) == {"L1", "L2", "L4"}                                   # L3 girişi 18:10 sonrası: tabloda yok
    m = M["L1"]
    assert (m["olculen_n"], m["kayitli_n"], m["iki_ayak_muzayede_n"], m["duzeltmeli_n"]) == (4, 3, 3, 1)
    e20, e250 = m["emir"]
    assert (e20["sigan_n"], e20["sigmayan_n"], e20["sigan_gun"]) == (3, 0, 2)
    assert e20["sigan_kn"] == ((20 + -30) / 2 + 0) / 2                    # sözleşme: fz - 10, gün portföyü
    assert e20["sigan_mz_net"] == ((30 + -20) / 2 + 10) / 2               # iki ayak müzayede: kayma 0
    assert (e250["sigan_n"], e250["sigmayan_n"]) == (2, 1)                 # 250K > %10 x 300K
    assert e250["sigan_mz_net"] == (30 + 10) / 2 and e250["sigmayan_kn"] == -30.0
    assert all("_kn_mz" not in o and "_kn_soz" not in o for o in K["L1"])   # geçici alan kalmaz
    assert KO._md_muzayede(KO.muzayede_tablosu(K, {"komisyon_bp": 0.0}))[1].startswith("Müzayede ayağı")


def test_sorgu_parcali_ve_parca_duserse_yazilmaz(tmp_path):
    """23.12.2026: 100 hisselik tek sorgu 504 verdi, 17-22.12 eksik kaldı. En çok PARCA hisse sorulur; bir parça düşerse gün yazılmaz."""
    import re
    kod = [f"H{i:03d}" for i in range(60)]
    (tmp_path / "2026-12-16").mkdir()
    (tmp_path / "2026-12-16" / "fiyat_1dk.json").write_text(json.dumps({"f": {k: {} for k in kod}}), encoding="utf-8")
    boy = []

    def sor(q, dus=99):
        k = re.findall(r"'(H\d{3})'", q)
        boy.append(len(k))
        if len(boy) == dus:
            raise RuntimeError("504")
        return json.dumps({"table": "| kod | a_tl | gun_tl |\n| --- | --- | --- |\n" + "\n".join(f"| {x} | 10 | 100 |" for x in k)})
    an = dt.datetime(2026, 12, 17, 1, 0)
    try:
        AH.gun_cek("2026-12-16", an, tmp_path, sorgu=lambda q: sor(q, 2))
        raise AssertionError("hata yükselmeliydi")
    except RuntimeError:
        assert not AH.yol("2026-12-16", tmp_path).exists()
    boy.clear()
    assert "60/60 hisse" in AH.gun_cek("2026-12-16", an, tmp_path, sorgu=sor)
    assert boy == [25, 25, 10]
