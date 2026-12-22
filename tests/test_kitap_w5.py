"""16.12.2026 (GELISIM_4x20 W5 bağlama 1-3, _notlar/akd30/uygulama_O3/W5_olcu.md:113-127): kitap karnesi ölçü sözleşmesine bağlı.
1) olaylara giriş fiyatı p0; 2) _seri W5 alanları (gp_bp, kayma_bp, kayma_net_gp_bp, tN, basabas_adim, kayma_n);
3) hüküm birimi gün portföyü (fren G1/G2 brüt, giriş G3/L* kayma-net), eski hüküm durum_eski'de; 4) sözleşme/karne_olcu
okunamazsa eski davranış. Sentetik testler tmp arşivle; gerçek arşiv yalnız okunur (G1 sağlaması, ≤ 15.12 kopyası)."""
from __future__ import annotations

import datetime as dt
import json
import shutil
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import akd30_kitap as ak  # noqa: E402

GERCEK_ARSIV = ak.ARSIV   # import anındaki gerçek yol (fixture monkeypatch eder)
S = {"komisyon_bp": 0.0, "kayma": {"gidis_donus_adim": 1.0},
     "fiyat_adim_tablosu": [[0.0, 0.01], [20.0, 0.02], [50.0, 0.05], [100.0, 0.10]]}
w5 = pytest.mark.skipif(ak.KO is None, reason="karne_olcu import edilemedi")


def _gunler(n: int, bas: str = "2026-11-19") -> list[str]:
    g, out = dt.date.fromisoformat(bas), []
    while len(out) < n:
        if g.weekday() < 5 and g.isoformat() not in ak.HARIC_GUN:
            out.append(g.isoformat())
        g += dt.timedelta(days=1)
    return out


@pytest.fixture
def arsiv(tmp_path, monkeypatch):
    for ad in ("KOK", "ANLIK", "PANO", "ARSIV"):
        monkeypatch.setattr(ak, ad, tmp_path / ad.lower())
    ak.ARSIV.mkdir(parents=True)

    def yaz(gunler, gunici, liste):
        for i, g in enumerate(gunler):
            (ak.ARSIV / f"{g}.json").write_text(json.dumps({"gun": g, "gunici": gunici(i), "liste": liste(i)}), encoding="utf-8")
    return yaz


def _l2(i):   # gün başı tek L2: +13 / −7 dönüşümlü (olay ort +2,6 → 3), p0 10 TL → 1 adım = 10 bp kayma
    return {"L2": [{"k": "L2", "hs": "AAA", "fz_bp": 13 if i % 2 else -7, "p0": 10.0}]}


# ---------------------------------------------------------------- 1) p0
def test_p0_giris_dakikasi_m_arti_1_yoksa_m():
    P = np.full(ak.N, np.nan); P[600] = 10.0; P[601] = 10.5
    assert ak._p0(P, 600) == 10.5                       # _sonuc girişi m+1
    assert ak._p0(P, 601) == 10.5                       # m+1 yok (canlı kenar) → olay anı m
    assert ak._p0(np.full(ak.N, np.nan), 600) is None


def test_g3_olayina_p0(monkeypatch):
    fj = {"XU030": {"09:55": 1000.0, "10:10": 1000.0}, "AAA": {"09:55": 100.0, "10:10": 99.0, "10:11": 98.0}}
    monkeypatch.setattr(ak, "fiyat", lambda gun, bugun=None: fj)
    o = ak.g3("2026-12-16", 700, ["AAA"])[0]
    assert o["an"] == "10:10" and o["p0"] == 98.0       # giriş m+1 (10:11)
    assert ak.g3("2026-12-16", 610, ["AAA"])[0]["p0"] == 99.0   # 10:11 henüz yok → olay anı fiyatı


def test_g2_olayina_p0():
    L = np.full((1, ak.N), np.nan); L[0, 600:701] = 1000 + np.arange(101) * 100      # 20 dk kesintisiz MDS alımı
    H = np.full(ak.N, np.nan); H[600:701] = 5000 + np.arange(101) * 1000
    P = 10 + np.arange(ak.N) * 0.001
    s = {"hs": "AAA", "step": 1, "kur": ["MDS"], "L": L, "H": H, "P": P, "X": np.full(ak.N, 1000.0)}
    o = ak.g2([s], 700, "2026-12-16")[0]
    assert o["an"] == "10:20" and o["p0"] == round(10 + 621 * 0.001, 4)


def test_liste_p0_olay_ani_son_fiyati():
    liste = {"L1": [{"k": "L1", "hs": "AAA"}], "L2": [], "L3": [{"k": "L3", "hs": "BBB", "seri": 3}],
             "L4": [{"k": "L4", "hs": "YOK", "not": "x"}]}
    ak._liste_p0(liste, {"AAA": {"10:00": 50.0, "18:05": 51.0, "18:20": 60.0}, "BBB": {"17:00": 7.25}}, 1090)
    assert liste["L1"][0]["p0"] == 51.0 and liste["L3"][0]["p0"] == 7.25 and "p0" not in liste["L4"][0]


@w5
def test_gorunum_p0_sizmaz_w5_ayrintisi_inmez(arsiv, monkeypatch):
    monkeypatch.setattr(ak.KR, "gizli", lambda *a: False)   # p0 sızıntısı liste satırı varken sınanır (22.12 gizleme ayrı testte)
    G = _gunler(2)
    arsiv(G, lambda i: [{"k": "G1", "hs": "AAA", "an": "11:00", "fz_bp": 5, "p0": 40.0}],
          lambda i: {"L1": [{"k": "L1", "hs": "BBB", "mlb": 3.0, "ters": 0.0, "boy": "tam", "p0": 12.5}]})
    monkeypatch.setattr(ak, "_sozlesme", lambda: S)
    a = json.loads((ak.ARSIV / f"{G[-1]}.json").read_text(encoding="utf-8"))
    d = ak.gorunum(G[-1], "18:15", a)
    assert '"p0"' not in json.dumps(d, ensure_ascii=False) and d["gunici"] and d["yarin"]
    k = {r["k"]: r["karne"] for r in d["kurallar"]}
    assert k["G1"]["hukum_alan"] == "gp_bp" and k["G1"]["durum_eski"] == "izleme"
    assert not set(ak.W5_DETAY) & (set(k["G1"]) | set(k["G1"]["oos"]))
    assert ak.karne()["G1"]["gp_bp"] == 5.0             # karne() tam kalır


def test_gorunum_hk_hukum_alani_sayisi(arsiv, monkeypatch):
    """16.12 O7: kitap.json kartına kompakt hk = [hüküm alanı tüm dönem değeri, gün-t 1 ondalık]; eski birimde (fz_bp) hk yok."""
    G = _gunler(2)
    arsiv(G, lambda i: [{"k": "G1", "hs": "AAA", "an": "11:00", "fz_bp": 5, "p0": 40.0}],
          lambda i: {"L1": [{"k": "L1", "hs": "BBB", "mlb": 3.0, "ters": 0.0, "boy": "tam", "p0": 12.5}]})
    monkeypatch.setattr(ak, "_sozlesme", lambda: S)
    tam = ak.karne()
    d = ak.gorunum(G[-1], "18:15", json.loads((ak.ARSIV / f"{G[-1]}.json").read_text(encoding="utf-8")))
    k = {r["k"]: r["karne"] for r in d["kurallar"]}
    g1 = tam["G1"]
    t = g1.get(ak.HUKUM_ALAN["gp_bp"][1])
    assert k["G1"]["hk"] == [g1["gp_bp"], None if t is None else round(t, 1)]
    for kod, c in k.items():                             # hk yalnız hüküm alanı ölçülmüşse; durum/hüküm aynen
        assert ("hk" in c) == (c["hukum_alan"] in ak.HUKUM_ALAN and tam[kod].get(c["hukum_alan"]) is not None)
        assert c["durum"] == tam[kod]["durum"]
    assert ak._hk({"hukum_alan": "fz_bp", "fz_bp": 3}) == {}
    assert ak._hk({"hukum_alan": "kayma_net_gp_bp", "kayma_net_gp_bp": -3.6, "t_kn": -0.204}) == {"hk": [-3.6, -0.2]}


# ---------------------------------------------------------------- 2) _seri W5 alanları
@w5
def test_seri_w5_alanlari_elle_hesap():
    r = [("d1", 10, None, 100.0), ("d1", 30, None, 100.0), ("d2", -10, None, 40.0), ("d3", 20, None, None)]
    d = ak._seri(r, False, S)
    eski = ak._seri([x[:3] for x in r], False)
    assert {k: d[k] for k in eski} == eski and d["fz_bp"] == 12 and d["t"] == 1.0   # eski alanlar aynen
    # gün ort. 20, −10, 20 → gp 10; kayma 10, 10, 5 (d3 fiyatsız dışarıda); kayma-net gün 10, −15 → −2,5, t −0,2
    assert d["gp_bp"] == 10.0 and d["kayma_bp"] == 8.3 and d["kayma_n"] == 1 and d["kn_gun"] == 2
    assert d["kayma_net_gp_bp"] == -2.5 and d["t_kn"] == -0.2 and d["tN"] == 1.46 and d["basabas_adim"] == 1.2
    d3 = ak._seri([x[:3] for x in r], False, S)          # fiyatsız eski satır biçimi: kayma-net ölçülemez
    assert d3["kayma_n"] == 4 and d3["kayma_net_gp_bp"] is None and d3["kn_gun"] == 0 and d3["gp_bp"] == 10.0


# ---------------------------------------------------------------- 3) hüküm birimi
def test_hukum_birimi_fren_brut_giris_kayma_net():
    tum = {"gun": 31, "fz_bp": 10, "t": 2.35, "gp_bp": 16.2, "kn_gun": 31, "kayma_net_gp_bp": -9.9, "t_kn": -1.43}
    oos = {"gun": 21, "fz_bp": 6, "t": 1.01, "gp_bp": 8.4, "kn_gun": 21, "kayma_net_gp_bp": -21.2, "t_kn": -2.53}
    assert ak.hukum(tum, oos, "G1") == "belirsiz" and ak.hukum_alani("G1", tum) == "gp_bp"      # fren: kayma yok
    assert ak.hukum(tum, oos, "G3") == "tutmuyor" and ak.hukum_alani("G3", tum) == "kayma_net_gp_bp"
    assert ak.hukum(tum, oos) == "belirsiz"                                                     # k yok: eski birim
    t2 = dict(tum, fz_bp=5, gp_bp=-1.0)       # olay ort. > 0 ama gün portföyü ≤ 0 → artık tutmuyor
    assert ak.hukum(t2, oos, "G2") == "tutmuyor" and ak.hukum(t2, oos) == "belirsiz"
    assert ak.hukum(dict(tum, kn_gun=19), oos, "L2") == "izleme"     # kayma-net serisi < GUN_MIN gün
    t3 = {k: v for k, v in tum.items() if k != "kayma_net_gp_bp"}    # alan ölçülemedi → eski birim
    assert ak.hukum_alani("L1", t3) is None and ak.hukum(t3, oos, "L1") == ak.hukum(t3, oos)


@w5
def test_karne_l2_belirsizden_tutmuyora_g1_fren_brutten(arsiv, monkeypatch):
    G = _gunler(25)
    arsiv(G, lambda i: [{"k": "G1", "hs": "AAA", "an": "11:00", "fz_bp": 10 + i % 3, "p0": 5.0},
                        {"k": "G1", "hs": "BBB", "an": "12:00", "fz_bp": 10 + i % 3, "p0": 5.0}], _l2)
    monkeypatch.setattr(ak, "_sozlesme", lambda: S)
    k = ak.karne()
    assert k["L2"]["durum_eski"] == "belirsiz" and k["L2"]["durum"] == "tutmuyor"
    assert k["L2"]["hukum_alan"] == "kayma_net_gp_bp" and k["L2"]["fz_bp"] == 3 and k["L2"]["kayma_net_gp_bp"] == -7.4
    g1 = k["G1"]               # 5 TL'de 1 adım = 20 bp kayma: kayma-net < 0, ama fren kartı brütten → tutuyor
    assert g1["hukum_alan"] == "gp_bp" and g1["kayma_net_gp_bp"] < 0 and g1["durum"] == g1["durum_eski"] == "tutuyor"


# ---------------------------------------------------------------- 4) sözleşme yok → eski davranış
@pytest.mark.parametrize("bozuk", ["modul_yok", "dosya_okunamaz", "alan_eksik", "w5_hata"])
def test_sozlesme_okunamazsa_eski_hukum(arsiv, monkeypatch, bozuk):
    arsiv(_gunler(25), lambda i: [], _l2)
    if bozuk == "modul_yok":                       # karne_olcu import hatası yolu (KO = None)
        monkeypatch.setattr(ak, "KO", None)
    elif ak.KO is None:
        pytest.skip("karne_olcu yok")
    elif bozuk == "dosya_okunamaz":
        monkeypatch.setattr(ak.KO, "sozlesme", lambda *a: json.loads((ak.ARSIV / "yok.json").read_text()))
    elif bozuk == "alan_eksik":
        monkeypatch.setattr(ak.KO, "sozlesme", lambda *a: {"komisyon_bp": 0.0})
    else:                                          # sözleşme var, W5 hesabında beklenmedik hata
        monkeypatch.setattr(ak, "_sozlesme", lambda: S)
        monkeypatch.setattr(ak, "_w5", lambda *a: 1 / 0)
    if bozuk != "w5_hata":
        assert ak._sozlesme() is None
    L2 = ak.karne()["L2"]
    assert L2["durum"] == L2["durum_eski"] == "belirsiz" and L2["hukum_alan"] == "fz_bp"
    assert not set(ak.W5_DETAY) & set(L2) and L2["fz_bp"] == 3 and L2["t"] is not None


# ---------------------------------------------------------------- önbellek (karne her turda)
@w5
def test_gecmis_gun_onbellek_ikinci_turda_okumaz(arsiv, monkeypatch):
    G = _gunler(3)
    arsiv(G, lambda i: [{"k": "G1", "hs": "AAA", "an": "11:00", "fz_bp": 5}], lambda i: None)   # p0'sız eski olay
    for g in G:
        (ak.ANLIK / g).mkdir(parents=True)
        (ak.ANLIK / g / "fiyat_1dk.json").write_text(json.dumps({"f": {"AAA": {"10:00": 40.0, "11:01": 40.0}}}), encoding="utf-8")
    monkeypatch.setattr(ak, "_sozlesme", lambda: S)
    say, oku = [], ak._oku
    monkeypatch.setattr(ak, "_oku", lambda yol: (say.append(Path(yol).name), oku(yol))[1])
    k1 = ak.karne(); n1 = len(say)
    assert n1 == 6 and k1["G1"]["kayma_bp"] == 5.0 and k1["G1"]["kayma_n"] == 0   # 3 arşiv + 3 fiyat_1dk (karne_olcu yolu)
    assert ak.karne() == k1 and len(say) == n1                                      # ikinci tur hiçbirini okumaz
    p = ak.ARSIV / f"{G[-1]}.json"                   # bugünün dosyası değişti → yalnız o (p0'lı: fiyat_1dk okunmaz)
    p.write_text(json.dumps({"gun": G[-1], "gunici": [{"k": "G1", "hs": "AAA", "an": "11:00", "fz_bp": 7, "p0": 40.0}]}),
                 encoding="utf-8")
    ak.karne()
    assert say[n1:] == [p.name]


# ---------------------------------------------------------------- gerçek arşiv sağlaması (≤ 15.12, W5_olcu.md:108-111)
@pytest.mark.skipif(not GERCEK_ARSIV.exists() or ak.KO is None, reason="gerçek arşiv / karne_olcu yok")
def test_gercek_arsiv_g1_saglama(tmp_path, monkeypatch):
    for p in GERCEK_ARSIV.glob("2026-*.json"):
        if p.stem <= "2026-12-15":
            shutil.copy2(p, tmp_path / p.name)
    monkeypatch.setattr(ak, "ARSIV", tmp_path)
    assert ak._sozlesme()["komisyon_bp"] == 0.0
    g1 = ak.karne()["G1"]
    assert abs(g1["gp_bp"] - 16.2) <= 0.2 and abs(g1["t"] - 2.35) <= 0.2   # gün portföyü brüt +16,2, tG 2,35
    assert abs(g1["fz_bp"] - 10.3) <= 0.5 and g1["hukum_alan"] == "gp_bp" and g1["kayma_n"] == 0
