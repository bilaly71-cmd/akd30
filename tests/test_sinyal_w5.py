"""16.12.2026 W5 (GELISIM_4x20 bağlama 4-5; D03 + D04 + D10): sinyal karnesi tek maliyet sözleşmesine bağlandı. Korur:
1) hisse başı kayma veri/islem_maliyet.json'dan (komisyon + gidiş-dönüş fiyat adımı, giriş fiyatına göre);
2) sözleşme yok / bozuk / eksik ya da ölçü modülü yok → eski 10 bp taban, 20 bp stres; istisna atılmaz (canlı döngü);
3) karne manşeti = XU030 fazlası kayma-net, gün portföyü (karne_olcu ile aynı sayı); ham ikinci satır;
4) karar yolu değerleri değişmedi: MALIYET/STRES, islem().R, ozet eski alanları (sinyal_f* kapıları),
   karne hakem alanları (ON_KAYIT sinyal_0312:43-45), kayıt net_bp (eski 10 bp tabanı).
"""
import json
import math
import statistics as st
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import sinyal_lab as L  # noqa: E402
import akd30_sinyal as S  # noqa: E402
import karne_olcu as KO  # noqa: E402

FIYAT = (14.42, 87.3, 355.0, 1520.0)


@pytest.fixture(autouse=True)
def _onbellek():
    L.sozlesme.cache_clear()
    yield
    L.sozlesme.cache_clear()


def _kayitlar(aile="F1T"):
    rng = np.random.default_rng(7)
    out = []
    for d in range(6):
        for j, f in enumerate(FIYAT):
            b = float(rng.normal(3, 40))
            out.append({"gun": f"2026-12-{d + 1:02d}", "aile": aile, "seviye": "İZLEME", "durum": "kapandi", "giris": f,
                        "brut_bp": round(b, 1), "fazla_bp": round(b - float(rng.normal(0, 15)), 1)})
    return out


# ---- 16.12 öncesi sinyal_lab.gun_t / ozet: donmuş birebir kopya (karar yolu referansı)
def _eski_gun_t(x, g):
    by = {}
    for v, d in zip(x, g):
        by.setdefault(d, []).append(v)
    gm = [st.mean(v) for v in by.values()]
    if len(gm) < 3:
        return float("nan"), len(gm)
    s = st.stdev(gm)
    return (st.mean(gm) / (s / math.sqrt(len(gm))) if s > 0 else float("nan")), len(gm)


def _eski_ozet(islemler, alan="brut_bp", maliyet=10.0):
    x = [r[alan] - maliyet for r in islemler if r.get(alan) is not None]
    g = [r["gun"] for r in islemler if r.get(alan) is not None]
    if len(x) < 5:
        return {"n": len(x)}
    t, ng = _eski_gun_t(x, g)
    gs = sorted(set(g))
    yari = gs[len(gs) // 2] if gs else ""
    a = [v for v, d in zip(x, g) if d < yari]
    b = [v for v, d in zip(x, g) if d >= yari]
    kaz, kay = sum(v for v in x if v > 0), -sum(v for v in x if v < 0)
    stres = [v - (20.0 - maliyet) for v in x]
    return {"n": len(x), "gun": ng, "net_bp": round(st.mean(x), 1), "medyan": round(st.median(x), 1),
            "t_gun": round(t, 2) if t == t else None, "isabet": round(100 * sum(v > 0 for v in x) / len(x)),
            "pf": round(kaz / kay, 2) if kay else None, "y1": round(st.mean(a), 1) if a else None,
            "y2": round(st.mean(b), 1) if b else None, "stres_bp": round(st.mean(stres), 1),
            "gun_arti": sum(1 for d in gs if st.mean([v for v, e in zip(x, g) if e == d]) > 0)}


def _sd(fiyat=100.0):
    i = np.arange(1100)
    P = fiyat * (1 + 0.004 * np.sin(i / 37.0))
    return {"hs": "TEST", "gun": "2026-12-01", "P": P, "X": 10000 * (1 + 0.001 * np.sin(i / 53.0))}


# ---------------------------------------------------------------- 1) sözleşmeden maliyet
def test_kayma_sozlesmeden():
    Sz = KO.sozlesme()
    assert L.sozlesme() is not None
    for f in FIYAT:
        assert L.kayma(f) == pytest.approx(float(Sz["komisyon_bp"]) + KO.kayma_bp(f, Sz))
    assert L.stres_listesi() == [float(s) for s in Sz["stres_bp"]]


def test_kayma_sozlesme_degerini_okur(monkeypatch, tmp_path):
    Sz = KO.sozlesme()
    Sz["komisyon_bp"], Sz["kayma"]["gidis_donus_adim"], Sz["stres_bp"] = 2.0, 2.0, [0, 7]
    (tmp_path / "s.json").write_text(json.dumps(Sz), encoding="utf-8")
    monkeypatch.setattr(L, "SOZLESME", tmp_path / "s.json")
    assert L.kayma(100.0) == pytest.approx(2.0 + 2 * 0.10 / 100.0 * 1e4)   # 100 TL bandı adım 0,10
    assert L.stres_listesi() == [0.0, 7.0]
    assert L.kayma(0) is None and L.kayma(None) is None                     # sözleşme var, fiyat yok → ozet medyana düşer


# ---------------------------------------------------------------- 2) sözleşme yokken eski 10/20
@pytest.mark.parametrize("icerik", [None, "{", json.dumps({"komisyon_bp": 0})])
def test_sozlesme_yokken_eski_10_20(monkeypatch, tmp_path, icerik):
    yol = tmp_path / "islem_maliyet.json"
    if icerik is not None:
        yol.write_text(icerik, encoding="utf-8")
    monkeypatch.setattr(L, "SOZLESME", yol)
    assert L.sozlesme() is None
    assert L.kayma(355.0) == 10.0 and L.stres_listesi() == [10.0, 20.0]
    o = L.ozet(_kayitlar(), "brut_bp")
    assert o["kn_bp"] == o["net_bp"] and o["kayma_ort"] == 10.0
    assert [s["bp"] for s in o["stres_gp"]] == [10.0, 20.0]
    assert S.manset(_kayitlar())["net_bp"] == L.ozet(_kayitlar(), "fazla_bp", 10.0)["gp_bp"]


def test_olcu_modulu_yokken_eski(monkeypatch):
    monkeypatch.setattr(L, "_KO", None)
    assert L.kayma(355.0) == 10.0
    o = L.islem(_sd(), 650, 1, 30, 2, 60)
    assert o["kayma_bp"] == 10.0 and o["R_kn"] == pytest.approx(o["R"])


# ---------------------------------------------------------------- 3) manşet = fazla kayma-net (gün portföyü)
def test_manset_fazla_kayma_net(tmp_path):
    R = _kayitlar()
    yol = tmp_path / "k.jsonl"
    yol.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in R), encoding="utf-8")
    K = S.karne(yol)["F1T|İZLEME"]
    Sz = KO.sozlesme()
    olay = [{"gun": r["gun"], "fz": r["fazla_bp"], "ham": r["brut_bp"], "k": KO.kayma_bp(r["giris"], Sz)} for r in R]
    for o in olay:
        o["kn"], o["hkn"] = o["fz"] - o["k"], o["ham"] - o["k"]
    gp = list(KO.gun_portfoyu(olay, "kn").values())
    hgp = list(KO.gun_portfoyu(olay, "hkn").values())
    m = K["manset"]
    assert m["net_bp"] == round(float(np.mean(gp)), 1) and m["tG"] == round(KO.t_ort(gp), 2)
    assert m["ham_bp"] == round(float(np.mean(hgp)), 1) and m["ham_tG"] == round(KO.t_ort(hgp), 2)
    assert m["tN"] == round(KO.t_ort([o["kn"] for o in olay]), 2) and m["n"] == len(R) and m["gun"] == 6
    assert m["net_bp"] != K["net_bp"]                                      # manşet artık eski ham-10 değil


def test_manset_hata_dongu_durdurmaz(monkeypatch):
    monkeypatch.setattr(L, "ozet", lambda *a, **k: 1 / 0)
    assert S.manset(_kayitlar()) is None


# ---------------------------------------------------------------- 4) karar yolu değerleri değişmedi
def test_karar_sabitleri_ayni_ve_sozlesmeyle_uyumlu():
    assert L.MALIYET == 10.0 and L.STRES == 20.0
    Sz = KO.sozlesme()
    assert float(Sz["eski_net_bp"]) == L.MALIYET and max(float(s) for s in Sz["stres_bp"]) == L.STRES


@pytest.mark.parametrize("alan,maliyet", [("brut_bp", None), ("brut_bp", 10.0), ("fazla_bp", 0.0), ("fazla_bp", 10.0)])
def test_ozet_eski_alanlar_birebir(alan, maliyet):
    R = _kayitlar()
    yeni = L.ozet(R, alan) if maliyet is None else L.ozet(R, alan, maliyet)
    eski = _eski_ozet(R, alan) if maliyet is None else _eski_ozet(R, alan, maliyet)
    assert set(eski) == set(L.OZET_ESKI)
    assert {k: yeni[k] for k in eski} == eski
    assert yeni["tG"] == eski["t_gun"]                                    # ≥3 gün: tG = eski gün kümeli t
    assert L.ozet(R[:4], alan) == {"n": 4}                                 # n<5 davranışı aynen


def test_karne_hakem_alanlari_birebir(tmp_path):
    R = _kayitlar() + _kayitlar("F1")
    R.append(dict(R[0], kaynak="replay", brut_bp=999.0))                   # replay sayılmaz (aynen)
    yol = tmp_path / "k.jsonl"
    yol.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in R), encoding="utf-8")
    K = S.karne(yol)
    for aile in ("F1T", "F1"):
        v = [r for r in R if r["aile"] == aile and r.get("kaynak") != "replay"]
        eski = _eski_ozet(v, "brut_bp") | {"fazla": _eski_ozet(v, "fazla_bp", 0.0).get("net_bp")}
        assert {k: x for k, x in K[f"{aile}|İZLEME"].items() if k != "manset"} == eski


def test_islem_R_ayni_R_kn_ek():
    o = L.islem(_sd(355.0), 650, 1, 30, 2, 60)
    assert o["R"] == pytest.approx((o["brut_bp"] - 10.0) / 30)
    assert o["kayma_bp"] == pytest.approx(L.kayma(o["giris"]))
    assert o["R_kn"] == pytest.approx((o["brut_bp"] - o["kayma_bp"]) / 30)
    assert "R" not in L.islem(_sd(), 650, 1, None, None, 60)


def _ac_kapat(monkeypatch, tmp_path):
    monkeypatch.setattr(S, "KAYIT", tmp_path / "kayit.jsonl")
    s = {"durum": "acik", "aile": "F1T", "hs": "TEST", "yon": 1, "giris": 355.0, "x_giris": 10000.0}
    sd = {"P": np.full(1100, 357.0), "X": np.full(1100, 10010.0)}
    S.kapat(s, sd, 700, "zaman")
    return s, json.loads((tmp_path / "kayit.jsonl").read_text(encoding="utf-8").splitlines()[-1])


def test_kapat_net_bp_eski_taban_yeni_alanlar(monkeypatch, tmp_path):
    s, kayit = _ac_kapat(monkeypatch, tmp_path)
    brut, fz, k = 1e4 * (357 / 355 - 1), 1e4 * (357 / 355 - 1) - 10.0, 0.25 / 355.0 * 1e4
    assert s["net_bp"] == round(brut - 10.0, 1) and s["fazla_bp"] == round(fz, 1) and s["brut_bp"] == round(brut, 1)
    assert s["kayma_bp"] == round(k, 1) and s["fazla_kn_bp"] == round(fz - k, 1) and s["net_kn_bp"] == round(brut - k, 1)
    assert kayit["net_bp"] == s["net_bp"] and kayit["fazla_kn_bp"] == s["fazla_kn_bp"]
    assert {"fazla_kn_bp", "kayma_bp", "net_bp"} <= set(S._kisa(s))


def test_kapat_kayma_hatasinda_kayit_yine_yazilir(monkeypatch, tmp_path):
    monkeypatch.setattr(L, "kayma", lambda f: 1 / 0)
    s, kayit = _ac_kapat(monkeypatch, tmp_path)
    assert s["durum"] == "kapandi" and kayit["net_bp"] == round(1e4 * (357 / 355 - 1) - 10.0, 1)
    assert s["kayma_bp"] is None and s["fazla_kn_bp"] is None


# ---------------------------------------------------------------- gerçek veri: karne_olcu ile aynı sayı
@pytest.mark.skipif(not KO.REPLAY.exists(), reason="replay dosyası yok")
def test_manset_karne_olcu_ile_tutarli():
    Sz, sab = KO.sozlesme(), KO.kitap_sabitleri()
    olay = KO.sinyal_olaylari(KO.REPLAY, "replay", sab, Sz)
    R = [json.loads(x) for x in KO.REPLAY.read_text(encoding="utf-8").splitlines() if x.strip()]
    for aile in ("F1", "F1T"):
        v = [r for r in R if r.get("aile") == aile and r.get("durum") == "kapandi" and r.get("fazla_bp") is not None
             and r.get("brut_bp") is not None and r["gun"] not in sab["HARIC_GUN"]]
        ko = KO.olcu(olay[f"{aile} replay"], Sz)
        m = S.manset(v)
        assert m["net_bp"] == pytest.approx(ko["kayma_net"], abs=0.051)
        assert m["tG"] == pytest.approx(ko["tG_kn"], abs=0.006)
