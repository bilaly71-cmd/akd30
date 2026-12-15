"""16.12 (GELISIM_4x20 W5 bağlama 6-7): alarm karnesi bp + kayma-net + gün portföyü tG; 20 bp sabitleri sözleşmeden.

6: akd30_karne._ozet_grup eski % alanlarını AYNEN bırakır, yanına `bp`, `kayma_net_bp`, `tG` ekler (karne_olcu.olcu
   ile aynı tanım). Sözleşme ya da karne_olcu yoksa yeni alanlar düşer, karne durmaz.
7: akd30_kanit.MALIYET, akd30_kurum.MALIYET_GD, akd30_olay.MALIYET_BP = islem_maliyet.json `stres_bp` en büyüğü (20 bp);
   dosya okunamazsa eski 20 bp. Karar yolu (olay.etiket eşiği) birebir aynı.
"""
import copy
import gzip
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import akd30_kanit as KN  # noqa: E402
import akd30_karne as K  # noqa: E402
import akd30_kurum as KR  # noqa: E402
import akd30_olay as O  # noqa: E402
import karne_olcu as KO  # noqa: E402

ESKI = {"n", "isabet", "n_puan", "isabet_pct", "notr", "ort_getiri", "ort_yonlu", "n_fazla", "isabet_fazla_pct",
        "ort_fazla_yonlu", "son_fiyat", "ters", "ters_pct", "p_ters", "es", "yetersiz"}
YENI = {"bp", "kayma_net_bp", "tG"}


# ---------------------------------------------------------------- 7: 20 bp sözleşmeden
def test_sabitler_sozlesmeden_ve_birebir_ayni():
    S = KO.sozlesme()
    assert max(S["stres_bp"]) == 20
    assert KN.MALIYET == 0.002 and KR.MALIYET_GD == 0.002 and O.MALIYET_BP == 20.0
    for m in (KN, KR, O):
        assert m._sozlesme_bp() == 20.0


@pytest.mark.parametrize("icerik", [None, "{bozuk", json.dumps({"stres_bp": []}), json.dumps({"x": 1}),
                                    json.dumps({"stres_bp": [0]}), json.dumps({"stres_bp": ["a"]})])
def test_sozlesme_okunamazsa_20(tmp_path, monkeypatch, icerik):
    if icerik is not None:
        (tmp_path / "veri").mkdir()
        (tmp_path / "veri/islem_maliyet.json").write_text(icerik, encoding="utf-8")
    for m in (KN, KR, O):
        monkeypatch.setattr(m, "AKD", tmp_path)
        assert m._sozlesme_bp() == 20.0, m.__name__


def test_sozlesme_kaynak_gercekten_dosya(tmp_path, monkeypatch):
    (tmp_path / "veri").mkdir()
    (tmp_path / "veri/islem_maliyet.json").write_text(json.dumps({"stres_bp": [0, 5, 25]}), encoding="utf-8")
    for m in (KN, KR, O):
        monkeypatch.setattr(m, "AKD", tmp_path)
        assert m._sozlesme_bp() == 25.0


def test_olay_etiket_esigi_ayni():
    ga = [60.0, 80.0]
    assert O.etiket(20, 70.0, ga, 20.0) == "ipucu", "20 bp eşiği: eşit olan kanıt değil (> 20)"
    assert O.etiket(20, 70.0, ga, 20.01) == "kanit"
    assert O.etiket(19, 90.0, ga, 99.0) == "ipucu"


def test_kanit_ileri_getiri_varsayilan_maliyet():
    import inspect
    assert inspect.signature(KN.ileri_getiri).parameters["maliyet"].default == 0.002


# ---------------------------------------------------------------- 6: alarm karnesi
def _satir(gun, yon, fazla, fiyat=50.0, durum="tamam", u="60", kyn="durum"):
    return {"id": f"{gun}-{yon}-{fazla}-{fiyat}", "an": "10:00", "tip": "faz_degisimi", "hisse": "THYAO", "kurum": "MLB",
            "yon": yon, "ilk": True, "fiyat": fiyat, "kyn": kyn, "gun": gun,
            "u": {u: {"durum": durum, "getiri": fazla + 0.05, "fazla": fazla, "isabet": True, "isabet_fazla": True}}}


def _ornek():
    return [_satir("2026-12-01", "yukari", 0.20, 50.0), _satir("2026-12-01", "asagi", 0.10, 12.34),
            _satir("2026-12-02", "yukari", -0.30, 260.0), _satir("2026-12-02", "yukari", 0.05, None),
            _satir("2026-12-03", "asagi", -0.15, 1500.0), _satir("2026-12-03", "yukari", 0.0, 99.99)]


def test_yeni_alanlar_karne_olcu_olcu_ile_ayni():
    """Aynı olaylar karne_olcu.olcu'ya verilince brut / kayma_net / tG birebir (yuvarlama içinde) aynı."""
    S = KO.sozlesme()
    rows = _ornek()
    o = K._ozet_grup(rows, "60")
    ol = []
    for i, r in enumerate(rows):
        y = 1 if r["yon"] == "yukari" else -1
        ol.append({"gun": r["gun"], "sira": (0, i), "fz": y * r["u"]["60"]["fazla"] * 100,
                   "kayma": KO.kayma_bp(r["fiyat"], S)})
    ref = KO.olcu(ol, S)
    assert o["bp"] == round(ref["brut"], 1)
    assert o["kayma_net_bp"] == round(ref["kayma_net"], 1)
    assert o["tG"] == round(ref["tG"], 2)


def test_eski_yuzde_alanlari_birebir(monkeypatch):
    rows = _ornek()
    yeni = K._ozet_grup(copy.deepcopy(rows), "60")
    monkeypatch.setattr(K, "_KO", None)
    eski = K._ozet_grup(copy.deepcopy(rows), "60")
    assert not (YENI & set(eski)), "karne_olcu yoksa yeni alan yok"
    assert {k: v for k, v in yeni.items() if k not in YENI} == eski, "% alanları değişmedi"
    assert set(eski) <= ESKI


def test_tek_gun_tG_yok_bp_olay_ortalamasi():
    rows = [dict(r, gun="") for r in _ornek()[:2]]   # puanla satırı: gun yok → tek gün
    for r in rows:
        r.pop("gun")
    o = K._ozet_grup(rows, "60")
    assert "tG" not in o
    assert o["bp"] == round(100 * o["ort_fazla_yonlu"], 1), "tek günde gün portföyü = olay ortalaması"


def test_sozlesme_yoksa_kayma_net_duser_karne_durmaz(monkeypatch, tmp_path):
    monkeypatch.setattr(K, "SOZLESME", tmp_path / "yok.json")
    K._SZ.clear()
    o = K._ozet_grup(_ornek(), "60")
    assert "kayma_net_bp" not in o and "bp" in o and "tG" in o
    K._SZ.clear()


def test_bozuk_fiyat_ve_fazlasiz_satir_hata_vermez():
    fazlasiz = _satir("2026-12-04", "yukari", 0.1)
    fazlasiz["u"]["60"]["fazla"] = None
    rows = _ornek() + [_satir("2026-12-04", "asagi", 0.1, "x"), fazlasiz]
    o = K._ozet_grup(rows, "60")
    assert YENI <= set(o) and o["n_fazla"] == 7


def test_kisa_yeni_alanlari_tasir_coklu_gun_etiketi(tmp_path, monkeypatch):
    for g, sat in (("2026-12-01", _ornek()[:2]), ("2026-12-02", _ornek()[2:4]), ("2026-12-03", _ornek()[4:])):
        for r in sat:
            r.pop("gun")
        (tmp_path / f"{g}.json").write_text(json.dumps({"gun": g, "sonuclar": sat}), encoding="utf-8")
    monkeypatch.setattr(K, "ARSIV", tmp_path)
    c = K.coklu_ozet()
    g = c["ozet"]["60"]["genel"]
    assert g["bp"] == K._ozet_grup(_ornek(), "60")["bp"] and "tG" in g
    k = K._kisa(g, w5=True)
    assert YENI <= set(k) and k["ort_fazla_yonlu"] == g["ort_fazla_yonlu"]
    assert not (YENI & set(K._kisa(g))) and not (YENI & set(K._kisa(g, True, True))), "tip/trend/cfar panoda w5'siz"


def test_pano_yuku_olculu():
    """Yeni alanlar grup başına ≤ 45 B ham; 3 ufuk × ~40 grup ≈ 5 KB ham, gzip'te çok daha az."""
    g = K._ozet_grup(_ornek(), "60")
    ek = len(json.dumps({k: g[k] for k in YENI}, separators=(",", ":")))
    assert ek <= 45
    k = K._kisa(g, w5=True)
    assert len(gzip.compress(json.dumps(k).encode())) < 400
    # panoda w5 alanı taşıyan satır sayısı: 3 ufuk × (gun_ozet 3 + cok_gun 3) = 18 → ≤ 18 × 45 B ham
    assert 18 * ek <= 810
