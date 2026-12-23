"""fikir_sina: tek koşul fonksiyonu yeter; sızıntı yakalanır, mühürsüz ve ikinci koşu olmaz, kart bakıştan önce sonuç söylemez."""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar")); sys.path.insert(0, str(Path(__file__).resolve().parent))
import birlesik_sinama as B  # noqa: E402
import fikir_sina as F  # noqa: E402
import onkayit as O  # noqa: E402
from test_birlesik_sinama import sahte  # noqa: E402

FIKIR = '''"""{id}: düşen hissede BofA alımı 3 gün içinde geri dönüş getiriyor mu?"""
FIKIR = {{"id": "{id}", "ad": "deneme", "konu": "deneme", "yon": {yon}, "N": 3, "mekanizma": "Alım baskısı sürer.", "itiraz": "Akış fiyata girmiştir."}}


def kosul(v):
    return v.t["rg5"] <= -0.02, v.pay("MLB", w=3) >= 0.01, v.t["xu_ma20"]
'''


@pytest.fixture
def yer(tmp_path, monkeypatch):
    for ad, y in (("FIKIR", tmp_path / "fikirler"), ("NOT", tmp_path / "not")):
        y.mkdir(); monkeypatch.setattr(F, ad, y)
    monkeypatch.setattr(O, "MUHUR", tmp_path / "MUHUR.txt"); monkeypatch.setattr(O, "KART_DIR", tmp_path / "kart"); (tmp_path / "kart").mkdir()
    D = pd.bdate_range("2024-10-01", periods=560); P = {"ana": sahte(560, 3), "dis": sahte(560, 4)}
    for p in P.values():
        for k in ("o", "h", "l", "c", "top", "xu"): p[k].index = D
        for x in p["net"].values(): x.index = D
        p["D"] = D
    monkeypatch.setattr(F, "paket", lambda ev="ana", son_gun=None: P[ev]); monkeypatch.setattr(F, "_dis", lambda *a: "tamam"); monkeypatch.setattr(F, "aile_sayisi", lambda: 120)
    return tmp_path


def yaz(yer, ad="F-DENEME", yon=1, metin=None):
    (yer / "fikirler" / f"{ad}.py").write_text(metin or FIKIR.format(id=ad, yon=yon), encoding="utf-8"); return ad


@pytest.mark.parametrize("ad,fn", [("yarın", lambda v: v.gecik(v.t["g1"], -1) > .01), ("dönem ortalaması", lambda v: v.t["rg5"] > np.nanmean(v.t["rg5"])),
                                   ("akış yarın", lambda v: (v.t["rg5"] < 0, v.gecik(v.pay("MLB"), -1) > .01))])
def test_gelecek_sizintisi_yakalanir(ad, fn):
    assert F.sizinti(fn, sahte())


def test_temiz_kosul_sizinti_vermez_ve_girdi_bozulmaz():
    p = sahte(); once = p["c"].copy()
    assert F.sizinti(lambda v: (v.sira(v.t["rg5"]) < .3, v.pay("MLB", "AKM", w=5) > 0, v.t["xu_ma20"]), p) == []
    pd.testing.assert_frame_equal(p["c"], once)


def test_fikir_disaridan_veri_okuyamaz():
    assert F.kaynak_denetle("import os\n") and F.kaynak_denetle("import pandas as pd\nx = pd.read_csv('a')\n") and F.kaynak_denetle("open('a')\n")
    assert F.kaynak_denetle("import numpy as np\nx = np.ones(3)\n") == []


def test_bool_olmayan_tablo_reddedilir():
    with pytest.raises(F.Hata): F.maskeler(lambda v: v.t["rg5"], F.Veri(sahte()))


def test_akis_karistirma_fiyata_dokunmaz():
    v = F.Veri(sahte()); q = np.random.default_rng(1).permutation(len(v.S)); w = v.karisik(q)
    assert np.array_equal(w.pay("MLB", w=3), v.pay("MLB", w=3)[:, q], equal_nan=True) and np.array_equal(w.a["m1"], v.a["m1"][:, q], equal_nan=True)
    assert w.t is v.t and w._q is not None and v._q is None


def test_tam_akis_muhur_tek_kosu_defter(yer, capsys):
    ad = yaz(yer)
    with pytest.raises(F.Hata): F.cmd_kos(ad)                                     # mühürsüz koşmaz
    F.cmd_muhurle(ad); assert F.muhurlu_mu(F.fikir_yukle(ad))
    kosu = F.kosu; F.kosu = lambda f, V: kosu(f, V, 60, 20)
    try: F.cmd_kos(ad)
    finally: F.kosu = kosu
    s = json.loads((yer / "not" / f"defter_{ad}.json").read_text(encoding="utf-8")); r = json.loads((yer / "not" / f"sonuc_{ad}.json").read_text(encoding="utf-8"))
    assert s["hukum"] in {"ILERI_TEST", "BELIRSIZ", "RED"} and all(str(s[k]).strip() for k in ("id", "soru", "neden", "kaybedenler_neden", "hoca_sonrasi")) and (s["basari_koku"] or s["basarisizlik_koku"])
    assert list(r["donem"]["kesif"]) == ["T", "TA", "TAR"] and r["katki"]["kesif"]["p"] > 0
    with pytest.raises(F.Hata): F.cmd_kos(ad)                                     # ikinci koşu yok
    (yer / "not" / f"sonuc_{ad}.json").unlink(); yaz(yer, metin=FIKIR.format(id=ad, yon=1).replace("0.01", "0.02"))
    with pytest.raises(F.Hata): F.cmd_kos(ad)                                     # mühürden sonra eşik değişti


def test_kapi_n_kurali_ve_isaret():
    k = lambda n, b, t=0.0, p=1.0: {"T": {"n": n, "net_bp": b, "tk_t": t, "p": p}}
    assert B.hukum(k(61, -73), k(6, -271), {"net_bp": 0, "t": None}, "T") == "RED"            # K08
    assert B.hukum(k(29, 122, 1.3), k(35, 131, 1.9), {"net_bp": 9, "t": 2}, "T").startswith("BELIRSIZ")   # K02
    assert B.hukum(k(61, 73, 2, .01), k(6, -271), {"net_bp": 9, "t": 2}, "T").startswith("BELIRSIZ")


def test_kart_bakistan_once_sonuc_soylemez(yer, monkeypatch):
    ad = yaz(yer, "F-KART"); f = F.fikir_yukle(ad); v = F.Veri(F.paket()); D = [str(d)[:10] for d in v.D]
    kart = F.kart_kur(f, v, D[300], 120, "sınama"); assert O.denetle({**kart, "muhur_tarihi": ""}) == [] and kart["fikir_sha"] == f["sha"]
    br, W, n = F.ileri_tasima(f, v, D[300]); assert not W[:300].any() and W.any() and n == br.sum()
    gun = F.gun_serisi(v, br, W, 3, 0)[0]; kis = F.Veri(F.boz(v.p, int(gun[F.PLAN[0] - 2]), "kes"))
    monkeypatch.setattr(F, "gun_serisi", lambda *a: pytest.fail("bakıştan önce getiri okundu")); z = F.ileri_durum(f, kart, kis)
    assert z["bakis"] == 0 and "ozet" not in z and z["siradaki"] == F.PLAN[0]
    monkeypatch.undo(); z = F.ileri_durum(f, kart, v); assert z["bakis"] in F.PLAN and z["ozet"]["gun"] == z["bakis"] and z["hukum"] in {"KABUL", "RED", "BELİRSİZ"}
    with pytest.raises(F.Hata): F.ileri_durum({**f, "sha": "x"}, kart, v)


def test_gun_serisi_takvimle_ayni():
    v = F.Veri(sahte()); G = B.getiri(v.p, v.a["var"], (4,)); E = B.olay_sec(v.t["rg5"] < -.03, 4); _, x = F.gun_serisi(v, E.sum(1).astype(float), -E.astype(float), 4, .001)
    ort, t, n, _ = B.takvim(E.sum(1).astype(float), -E.astype(float), G, 4, 0, len(v.D), (), .001)
    assert n == len(x) and abs(x.mean() - ort) < 1e-6


def test_puan_sirayi_olcer_ve_sizinti_yakalanir(yer):
    p = sahte(560, 9); v = F.Veri(p); G = B.getiri(p, v.a["var"], (3,)); r = np.random.default_rng(2); gur = r.normal(0, .02, v.c.shape); d = (100, 500)
    bilen = [np.where(np.isfinite(G["fz3"]), G["fz3"] + gur, np.nan)]; bos = [gur]
    a, b = F.olc(v, G, bilen, 1, 3, *d, 0.0)["PUAN"], F.olc(v, G, bos, 1, 3, *d, 0.0)["PUAN"]
    assert a["tk_t"] > 8 and a["dilim"] == sorted(a["dilim"]) and abs(b["tk_t"]) < 3 and F.olc(v, G, bilen, -1, 3, *d, 0.0)["PUAN"]["tk_t"] < -8
    br, W, n = F.tasima(bos, 1, 3); assert np.allclose(np.abs(W[br > 0]).sum(1), 1) and np.allclose(W.sum(1), 0) and n == len(v.D)
    assert F.sizinti(lambda v: v.gecik(v.t["g1"], -1), p) and F.sizinti(lambda v: v.t["rg5"] / np.nanstd(v.t["rg5"]), p) and F.sizinti(lambda v: v.sira(v.pay("MLB", w=5)) - v.sira(v.t["rg5"]), p) == []


def test_puan_fikri_bastan_sona(yer, monkeypatch):
    ad = yaz(yer, "F-PUAN", metin=FIKIR.format(id="F-PUAN", yon=1).split("def kosul")[0] + 'def kosul(v):\n    return v.pay("MLB", w=5) - v.t["rg5"]\n'); F.cmd_muhurle(ad); kosu = F.kosu; monkeypatch.setattr(F, "kosu", lambda f, V: kosu(f, V, 40, 10)); F.cmd_kos(ad)
    r = json.loads((yer / "not" / "sonuc_F-PUAN.json").read_text(encoding="utf-8")); assert r["bas"] == "PUAN" and len(r["donem"]["kesif"]["PUAN"]["dilim"]) == 5 and r["katki"]["kesif"] is None
    assert "beşte birden" in (yer / "not" / "RAPOR_F-PUAN.md").read_text(encoding="utf-8")
    f = F.fikir_yukle(ad); v = F.Veri(F.paket()); D = [str(d)[:10] for d in v.D]; z = F.ileri_durum(f, F.kart_kur(f, v, D[400], 120, "x"), v); assert z["bakis"] in F.PLAN and z["ozet"]["gun"] == z["bakis"]


def test_giris_suzgeci_yarinin_yalniz_acilisini_gorur(yer):
    ad = yaz(yer, "F-LIMIT", metin=FIKIR.format(id="F-LIMIT", yon=1).replace('"N": 3', '"N": 1, "plan": (60, 120)') + "\n\ndef giris(bosluk):\n    return bosluk <= 0\n")
    f = F.fikir_yukle(ad); v = F.Veri(F.paket()); M = F.tablo(f, v); b = F.basamaklar(M); assert list(b) == ["T", "TA", "TAR", "TARG"] and not b["TARG"][-1].any()
    d, h = np.where(b["TARG"]); assert len(d) and (v.o[d + 1, h] <= v.c[d, h]).all() and (b["TARG"] <= b["TAR"]).all()
    q = dict(v.p); q["c"] = q["c"].copy(); q["h"] = q["h"] * 1.0; g = 400; q["c"].iloc[g + 1:] *= 1.7                  # yarının kapanışı değişse de bugünkü karar ve giriş aynı
    assert np.array_equal(F.basamaklar(F.tablo(f, F.Veri(q)))["TARG"][:g + 1], b["TARG"][:g + 1])
    k = F.kart_kur(f, v, str(v.D[400])[:10], 120, "x"); assert k["kapi_bakis"]["plan"] == [[60, 120]] and "60, 120" in k["kapi"]["kural"] and O.denetle({**k, "muhur_tarihi": ""}) == []


def test_fikir_hatasi_aksam_zincirini_durdurmaz():
    assert issubclass(F.Hata, Exception) and not issubclass(F.Hata, SystemExit)


def test_aksam_ekrani_esik_fikrini_verir_getiri_okumaz(yer, monkeypatch):
    ad = yaz(yer, "F-EKRAN", metin=FIKIR.format(id="F-EKRAN", yon=1).replace("<= -0.02", "<= 0.02").replace('v.t["xu_ma20"]', 'v.c > 0')); yaz(yer, "F-KARTSIZ")
    f = F.fikir_yukle(ad); v = F.Veri(F.paket()); k = F.kart_kur(f, v, str(v.D[500])[:10], 120, "x"); O.kart_yolu(ad).write_text(json.dumps(k), encoding="utf-8")
    monkeypatch.setattr(B, "getiri", lambda *a: pytest.fail("getiri okundu")); z = F.ekran(v.p); assert list(z) == [ad]
    beklenen = [v.S[j] for j in np.where((v.t["rg5"][-1] <= .02) & (v.pay("MLB", w=3)[-1] >= .01) & v.var[-1])[0]]; assert z[ad]["hs"] == beklenen and z[ad]["kart"] == ad and z[ad]["canli"]["gun"] > 0
    yaz(yer, ad, metin=f["metin"] + "\n# oynandı\n")
    with pytest.raises(F.Hata): F.ekran(v.p)

def test_giris_kosullu_fikir_cumlesiz_ekrana_inmez(yer, capsys):
    ad = yaz(yer, "F-GIRIS", metin=FIKIR.format(id="F-GIRIS", yon=1).replace('"N": 3', '"N": 1, "plan": (60, 120)') + "\n\ndef giris(bosluk):\n    return bosluk <= 0\n")
    f = F.fikir_yukle(ad); v = F.Veri(F.paket()); O.kart_yolu(ad).write_text(json.dumps(F.kart_kur(f, v, str(v.D[500])[:10], 120, "x")), encoding="utf-8")
    assert F.ekran(v.p) == {} and "koşul cümlesi yok" in capsys.readouterr().err
    (F.FIKIR / "ekran.json").write_text(json.dumps({ad: {"kod": "E9", "sart": "Yalnız ucuz açılırsa."}}), encoding="utf-8")
    assert F.ekran(v.p)["E9"]["sart"] == "Yalnız ucuz açılırsa."
