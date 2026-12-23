"""akd30_ta_karne saf yardımcıları: ölçüm, XU030 arındırma, hedef/geçersiz sırası, kaydırma, kesim (look-ahead), hüküm kapısı."""
import random
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import akd30_ta_karne as KR  # noqa: E402


def _s(d):
    return KR.seri(d)


def test_olcum_yon_ve_xu030_arindirma():
    sh = _s({"10:30": 100, "10:45": 101, "11:00": 102, "11:30": 103, "18:00": 99})
    sx = _s({"10:30": 1000, "10:45": 1000, "11:00": 1010, "11:30": 1010, "18:00": 1000})
    o = KR.olcum(sh, sx, KR.AL.dk("10:30"), "long")
    assert o["r15"] == 1.0
    assert abs(o["r30"] - 1.0) < 1e-9            # %2 hisse − %1 endeks
    assert abs(o["r60"] - 2.0) < 1e-9
    assert abs(o["rkap"] - (-1.0)) < 1e-9
    s = KR.olcum(sh, sx, KR.AL.dk("10:30"), "short")
    assert abs(s["r30"] + 1.0) < 1e-9            # short işareti ters
    assert KR.olcum(sh, sx, KR.AL.dk("10:30"), "notr") is None


def test_olcum_ufuk_kapanisi_asmaz():
    sh = _s({"17:30": 100, "18:00": 101})
    o = KR.olcum(sh, None, KR.AL.dk("17:30"), "long")
    assert o["r30"] == 1.0 and o["r60"] is None   # 18:30 yok: gece taşınmaz


def test_olcum_hedef_gecersiz_sirasi_ve_mfe_mae():
    sh = _s({"10:00": 100, "10:05": 98, "10:10": 105, "10:20": 101})
    o = KR.olcum(sh, None, KR.AL.dk("10:00"), "long", atr=2.0, hedef=[104], gecersiz=99)
    assert o["ilk"] == "gecersiz"                # 98 önce geldi
    assert o["mfe"] == 2.5 and o["mae"] == -1.0
    o2 = KR.olcum(sh, None, KR.AL.dk("10:00"), "long", atr=2.0, hedef=[104], gecersiz=97)
    assert o2["ilk"] == "hedef"


def test_olcum_kirilim_ice_donus():
    sh = _s({"11:00": 105, "11:10": 104, "11:20": 106})
    assert KR.olcum(sh, None, KR.AL.dk("11:00"), "long", lo=100, hi=104, kirilim=True)["ice_donus"] is True
    assert KR.olcum(sh, None, KR.AL.dk("11:00"), "long", lo=100, hi=103, kirilim=True)["ice_donus"] is False


def test_sonuc_icin_sonraki_fiyat_olay_aninda_kullanilmaz():
    sh = _s({"10:00": 100, "10:01": 200, "10:20": 200})
    o = KR.olcum(sh, None, KR.AL.dk("10:00"), "long")
    assert o["r15"] == 100.0                      # giriş = olay dakikasının kapanışı, sonraki değil


def test_kaydir():
    bd = {"gun": "g", "hisseler": {"X": {"atr": {"1H": 2.0}, "bolgeler": [
        {"id": "a", "lo": 10, "hi": 12, "gecersiz": 9, "hedef": [15], "setup": {"giris": 11, "stop": 9, "kosul": "x"}}]}}}
    k = KR.kaydir(bd, -1)
    z = k["hisseler"]["X"]["bolgeler"][0]
    assert (z["lo"], z["hi"], z["gecersiz"], z["hedef"]) == (8, 10, 7, [13])
    assert z["setup"]["giris"] == 9 and z["setup"]["kosul"] == "x" and z["id"] == "a~-1"
    assert bd["hisseler"]["X"]["bolgeler"][0]["lo"] == 10    # asıl dosya değişmez


def test_kes_look_ahead_yok():
    t0 = (KR.dt.datetime(2026, 11, 5) - KR.dt.datetime(1970, 1, 1)).total_seconds() - KR.TZ
    d = {"t": np.array([t0 - 300, t0, t0 + 300]), "c": np.array([1.0, 2.0, 3.0]), "tz": KR.TZ}
    c = KR.kes(d, "2026-11-05")
    assert list(c["c"]) == [1.0]


def test_sentetik_1dk_kapanis_korunur():
    t = (KR.dt.datetime(2026, 11, 5, 10, 0) - KR.dt.datetime(1970, 1, 1)).total_seconds() - KR.TZ
    f = KR.sentetik_1dk({"t": [t], "o": [10.0], "h": [12.0], "l": [9.0], "c": [11.0]}, "2026-11-05")
    assert f == {"10:01": 10.0, "10:02": 9.0, "10:03": 12.0, "10:04": 11.0, "10:05": 11.0}


def test_kural_eslesir():
    r = {"fiyat": "kirilim", "bolge_tur": ["direnc"], "tf": [], "yon": "long"}
    assert KR.kural_eslesir(r, {"olay": "kirilim", "tur": "direnc", "yon": "long"})
    assert not KR.kural_eslesir(r, {"olay": "kirilim", "tur": "direnc", "yon": "short"})
    assert not KR.kural_eslesir(r, {"olay": "kirilim", "tur": "talep", "yon": "long"})


def test_z_ve_ozet():
    a = KR.ozet([1.0, 2.0, 3.0])
    b = KR.ozet([0.0, 0.0, 0.0, 0.0])
    assert a["n"] == 3 and a["ort"] == 2.0 and a["isabet"] == 1.0
    assert KR.z_fark(a, KR.ozet([0.1, -0.1, 0.0])) > 2
    assert KR.z_fark(a, {"n": 1}) is None
    assert b["sd"] == 0.0


def test_hukum_kapisi_20_gun():
    m = {"alarm": {"r30": {"n": 100, "ort": 1.0}}, "z_kaydir": {"r30": 5.0}, "olay": {"r30": {"ort": 0.0}}}
    assert KR.hukum("K4", 19, m).startswith("izleme")
    assert KR.hukum("K4", 20, m) == "geçti"
    assert KR.hukum("K4", 20, {**m, "alarm": {"r30": {"n": 10, "ort": 1.0}}}).startswith("n=10")
    assert KR.hukum("K4", 20, {**m, "z_kaydir": {"r30": 1.0}}) == "geçmedi"


def test_rastgele_r30_tekrarlanabilir():
    sh = _s({KR.AL.an_str(m): 100 + (m % 7) for m in range(600, 1081)})
    a = KR.rastgele_r30(sh, None, "long", random.Random(1))
    b = KR.rastgele_r30(sh, None, "long", random.Random(1))
    assert a == b and a is not None


def test_dokunus_kova():
    assert [KR.dokunus_kova(x) for x in (0, 1, 2, 3, 7)] == ["1", "1", "2", "3+", "3+"]


def test_canli_gun_jsonl_olcer(tmp_path, monkeypatch):
    import json
    j = tmp_path / "ta_olay_2026-11-09.jsonl"
    al = {"id": "a1", "kayit": "alarm", "an": "10:30", "hisse": "THYAO",
          "ta": {"kural": "K4", "olay": "supurme_geri_alim", "bolge_id": "z", "yon": "long", "lo": 99, "hi": 100,
                 "gecersiz": 98, "hedef": [103], "akis": {"kova": "aynı"}, "dokunus": 1}}
    j.write_text(json.dumps(al) + "\n" + json.dumps(al) + "\n", encoding="utf-8")
    f = {"THYAO": {"10:30": 100, "11:00": 101, "11:30": 103.5, "18:00": 102}, "XU030": {"10:30": 10, "18:00": 10}}
    monkeypatch.setattr(KR.TO, "olay_yolu", lambda g: j)
    monkeypatch.setattr(KR.TO, "bolge_oku", lambda *a: None)
    monkeypatch.setattr(KR.AL, "fiyat_oku", lambda g: f)
    monkeypatch.setattr(KR, "BOLGE_ARSIV", tmp_path / "ars")
    monkeypatch.setitem(KR.GUN_DIZ, "canli", tmp_path / "gun")
    assert "1 alarm" in KR.canli_gun("2026-11-09")
    d = json.loads((tmp_path / "gun" / "2026-11-09.json").read_text(encoding="utf-8"))
    r = d["satir"][0]
    assert r["kural"] == "K4" and r["r30"] == 1.0 and r["ilk"] == "hedef" and r["kova"] == "aynı"


def test_hukum_ilk_20_gunle_kilitli(tmp_path, monkeypatch):
    """23.12: 20. günden sonra gelen iyi günler hükmü değiştirmemeli (ön kayıt: süre uzatılmaz)."""
    gunler = [f"2026-11-{i:02d}" for i in range(1, 26)]
    satir = [{"gun": g, "r": -1.0 if i < 20 else 50.0} for i, g in enumerate(gunler)]
    monkeypatch.setattr(KR, "_oku_kip", lambda kip: (satir, gunler) if kip == "canli" else ([], []))
    monkeypatch.setattr(KR.TO, "kural_yukle", lambda: [{"ad": "K4"}])
    monkeypatch.setattr(KR, "CIKTI", tmp_path)
    monkeypatch.setattr(KR, "KARNE", tmp_path / "k.json")
    monkeypatch.setattr(KR, "KARNE_MD", tmp_path / "k.md")
    monkeypatch.setattr(KR, "md_yaz", lambda K: "")
    for r in satir:
        r.update(kume="gercek", kayit="alarm")

    def ozet(L, _):
        o = sum(r["r"] for r in L) / len(L)
        return {"gun": len({r["gun"] for r in L}), "kural": {"K4": {"alarm": {"r30": {"n": 40, "ort": o}}, "z_kaydir": {"r30": 3.0 if o > 0 else -3.0},
                                                                  "olay": {"r30": {"ort": 0}}}}}
    monkeypatch.setattr(KR, "kip_ozet", ozet)
    K = KR.birlestir()["canli"]
    assert K["kural"]["K4"]["alarm"]["r30"]["ort"] > 0 and K["kural"]["K4"]["hukum"] == "geçmedi"
    assert K["hukum_gunleri"] == gunler[:20]
