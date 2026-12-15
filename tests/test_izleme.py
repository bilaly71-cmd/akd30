"""akd30_izleme: kapanış itişi listesi + işaretli sonuç, endeks3 alış tetiği, açığa z × ilk 5, gün-kümeli t, look-ahead yok."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import akd30_izleme as iz  # noqa: E402

H = [f"H{i}" for i in range(22)]


def _gun(kok: Path, gun: str, itis: dict, acilis: dict, xu=(100.0, 100.0, 100.0), mlb=0.0, xu_onceki=100.0):
    """itis: {h: 18:10/17:58 oranı}, acilis: {h: bu günün 10:00 fiyatı}. xu = (10:00, 17:58, 18:10)."""
    d = kok / gun
    (d / "seri").mkdir(parents=True)
    (d / "seri_hacim").mkdir()
    f = {"f": {"XU030": {"10:00": xu[0], "17:58": xu[1], "18:10": xu[2]}}, "onceki": {"XU030": xu_onceki}}
    for h in H:
        f["f"][h] = {"10:00": acilis.get(h, 100.0), "17:58": 100.0, "18:10": 100.0 * itis.get(h, 1.0)}
    (d / "fiyat_1dk.json").write_text(json.dumps(f), encoding="utf-8")
    seri = {h: [["MLB", 0, mlb / len(H)]] for h in H}
    (d / "seri" / "1810.json").write_text(json.dumps(seri), encoding="utf-8")
    (d / "seri_hacim" / "1810.json").write_text(json.dumps({h: 1e9 for h in H}), encoding="utf-8")


def test_kapanis_liste_ve_isaretli_sonuc(tmp_path):
    itis = {"H0": 1.01, "H1": 1.005, "H2": 0.99}
    _gun(tmp_path, "2026-11-02", itis, {})
    # ertesi sabah: H0 geri verdi (-%1), H1 devam etti (+%1), H2 toparladı (+%2); XU030 sabit
    _gun(tmp_path, "2026-11-03", {}, {"H0": 101.0 * 0.99, "H1": 100.5 * 1.01, "H2": 99.0 * 1.02})
    s = iz.guncelle([], "2026-11-03", anlik=tmp_path, fg={}, akd=[], ac={})
    li = s[0]["kapanis"]["liste"]
    assert [r["h"] for r in li] == ["H0", "H1", "H2"]
    assert li[0]["itis_bp"] == 100.0 and li[2]["itis_bp"] == -100.0
    fz = {r["h"]: r["fz_bp"] for r in li}
    assert fz["H0"] == 100.0 and fz["H1"] == -100.0 and fz["H2"] == 200.0   # artı = beklenen ters dönüş
    assert s[0]["kapanis"]["sonuc_gun"] == "2026-11-03"
    k = iz.kapanis_karne(s)
    assert k["gun"] == 1 and k["n"] == 3 and k["ayni_yon"] == "1/1" and k["t_gun"] is None


def test_look_ahead_yok_liste_degismez(tmp_path):
    _gun(tmp_path, "2026-11-02", {"H0": 1.02}, {})
    s1 = iz.guncelle([], "2026-11-02", anlik=tmp_path, fg={}, akd=[], ac={})
    assert s1[0]["kapanis"]["sonuc_gun"] is None and len(s1) == 1
    _gun(tmp_path, "2026-11-03", {"H5": 1.03}, {"H0": 100.0})
    s2 = iz.guncelle(json.loads(json.dumps(s1)), "2026-11-03", anlik=tmp_path, fg={}, akd=[], ac={})
    assert [r["h"] for r in s2[0]["kapanis"]["liste"]] == ["H0"]          # eski liste aynı
    assert s2[0]["kapanis"]["sonuc_gun"] == "2026-11-03" and len(s2) == 2
    # hedef eski gün: sonraki gün verisi kullanılmaz
    s3 = iz.guncelle([], "2026-11-02", anlik=tmp_path, fg={}, akd=[], ac={})
    assert len(s3) == 1 and s3[0]["kapanis"]["sonuc_gun"] is None


def test_endeks3_alis_tetigi_ve_3gun(tmp_path):
    # gün 1: XU030 -%1, BofA +%1 al → tetik; sonra 3 gün
    _gun(tmp_path, "2026-11-02", {}, {}, xu=(100, 99, 99), mlb=2.2e8, xu_onceki=100.0)
    _gun(tmp_path, "2026-11-03", {}, {}, xu=(100, 101, 101))
    _gun(tmp_path, "2026-11-04", {}, {}, xu=(101, 102, 102))
    _gun(tmp_path, "2026-11-05", {}, {}, xu=(102, 103, 103))
    s = iz.guncelle([], "2026-11-05", anlik=tmp_path, fg={}, akd=[], ac={})
    e = s[0]["endeks3"]
    assert e["tetik"] == 1 and e["o1_bp"] == 100.0 and e["o3_bp"] == 300.0
    assert s[1]["endeks3"]["tetik"] == 0          # endeks yükseldi: alış tarafı değil
    k = iz.endeks_karne(s)
    assert k["n"] == 1 and k["ort3_bp"] == 300.0


def test_aciga_z_ve_ilk5_yonu():
    gunler = [f"2026-11-0{i}" for i in range(1, 8)]
    ac = {"A": {g: 0.10 + 0.001 * (i % 2) for i, g in enumerate(gunler)}, "B": {g: 0.10 + 0.001 * (i % 2) for i, g in enumerate(gunler)}}
    ac["A"]["2026-11-07"] = 0.20            # sıçrama
    akd = [{"gun": "2026-11-07", "hisse": "A", "net_tl": -5.0}, {"gun": "2026-11-07", "hisse": "A", "net_tl": 2.0},
           {"gun": "2026-11-07", "hisse": "B", "net_tl": 1.0}]
    li = iz.aciga_liste(ac, "2026-11-07", iz.ilk5_yon(akd, "2026-11-07"))
    assert [r["h"] for r in li] == ["A"] and li[0]["ilk5"] == "satici" and li[0]["z"] > 1
    assert iz.aciga_liste(ac, "2026-11-09", {}) is None   # o gün veri yok → None
    # açığa verisi var ama ilk-5 yönü yok (akd.json penceresi dışı) → None, boş liste DEĞİL (kalıcı damga olmasın)
    assert iz.aciga_liste(ac, "2026-11-07", {}) is None
    fg = {"XU030": {"2026-11-07": 100, "2026-11-08": 101}, "A": {"2026-11-07": 10, "2026-11-08": 10.3}}
    assert iz.aciga_sonuc(li, "2026-11-07", "2026-11-08", fg)
    assert li[0]["fz_bp"] == 200.0          # satıcı → +1 × (300 − 100)


def test_aciga_yon_arsivden_ve_bos_gun_damgalanmaz(tmp_path):
    gunler = [f"2026-11-0{i}" for i in range(1, 8)]
    ac = {h: {g: 0.10 + 0.001 * (i % 2) for i, g in enumerate(gunler)} for h in ("H0", "H1")}
    ac["H0"]["2026-11-07"] = 0.20
    for g in gunler:
        _gun(tmp_path, g, {}, {})
    # 07: arşivde H0 ilk 5 satıcı ağır (6 satıcı: 6.'sı ilk 5'e girmez), H1 alıcı
    sat = [{"kurum": f"K{i}", "net_tl": -10.0} for i in range(6)] + [{"kurum": "A", "net_tl": 30.0}]
    (tmp_path / "2026-11-07" / "hisse_H0.json").write_text(json.dumps({"satirlar": sat}), encoding="utf-8")
    (tmp_path / "2026-11-07" / "hisse_H1.json").write_text(json.dumps({"satirlar": [{"kurum": "A", "net_tl": 5.0}]}), encoding="utf-8")
    assert iz.ilk5_yon_arsiv(tmp_path / "2026-11-07") == {"H0": "satici", "H1": "alici"}   # −50+30 < 0
    s = iz.guncelle([], "2026-11-07", anlik=tmp_path, fg={}, akd=[], ac=ac)
    S = {x["gun"]: x for x in s}
    assert [r["h"] for r in S["2026-11-07"]["aciga"]["liste"]] == ["H0"]
    assert S["2026-11-07"]["aciga"]["liste"][0]["ilk5"] == "satici"
    assert S["2026-11-06"]["aciga"] is None          # arşivde yön yok → boş liste yazılmaz, sonra doldurulabilir


def test_gun_t():
    assert iz.gun_t([1.0]) is None
    assert iz.gun_t([1.0, 3.0]) == 2.0


def test_izleme_sozlesme():
    s = [{"gun": "2026-11-02", "kapanis": {"liste": [{"h": "X", "itis_bp": 50.0}], "sonuc_gun": None},
          "endeks3": {"tetik": 0, "pay": 1.0, "xu": 1.0, "o1_bp": None, "o3_bp": None}, "aciga": None}]
    o = iz.izleme(s, "2026-11-02")
    assert set(o) >= {"gun", "uretim", "kapanis", "endeks3", "aciga"}
    assert o["aciga"] is None and "aciga" in o["notlar"]
    assert set(o["kapanis"]["karne"]) == {"gun", "n", "ort_bp", "fazla_bp", "t_gun", "ayni_yon"}
    assert {"n", "ort1_bp", "ort3_bp", "t3"} <= set(o["endeks3"]["karne"])
    assert o["endeks3"]["bugun"] == {"tetik": 0, "pay": 1.0, "xu": 1.0}
