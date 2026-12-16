"""Açılış seansı hacmi günlük kaydı (araclar/acilis_hacim.py) + gün sonu kancası + nabız uyarısı (17.12.2026). Ağ yok."""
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
    assert "XU030" not in istek[0] and m.startswith("2026-12-16: 2/30 hisse, açılış eşleşmesi 1, tam=hayır")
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
