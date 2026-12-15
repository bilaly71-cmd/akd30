"""O8 bedelsiz bekçisi (16.12.2026): L3 çok günlü ham getirisine bedelsiz/bölünme boşluğu girmesin.
BIST günlük marj ±%10 (fiyat_1dk 3.131 hisse-gün tam [0,90, 1,10]; Fintables BIST100 2024-26 72.689 hisse-gün) → ±%12 eşik."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import akd30_kitap as K  # noqa: E402
import karne_olcu as KO  # noqa: E402


def _gun(p0: float, p1: float | None = None, ilk: float | None = None, bozuk: float | None = None) -> dict:
    """09:56-18:10 dakika fiyatları: p0'dan p1'e doğrusal; ilk = bayat 09:56 baskısı, bozuk = 12:00'de tek hatalı baskı."""
    p1 = p0 if p1 is None else p1
    d = {}
    for i, m in enumerate(range(596, 1091, 30)):
        d[f"{m // 60:02d}:{m % 60:02d}"] = round(p0 + (p1 - p0) * i / 16, 4)
    if ilk is not None:
        d["09:56"] = ilk
    if bozuk is not None:
        d["12:00"] = bozuk
    return d


def test_esik_ve_marj_sinirlari():
    assert K.HAK_ESIK == KO.HAK_ESIK == 0.12
    assert K.hak_suphe([("g1", _gun(90.0))], 100.0) is None                      # taban günü (−%10) normal
    assert K.hak_suphe([("g1", _gun(110.0))], 100.0) is None                     # tavan günü normal
    assert K.hak_suphe([("g1", _gun(87.5))], 100.0) == ("g1", 0.875)             # −%12,5: marj dışı → hak
    assert K.hak_suphe([("g1", _gun(113.0))], 100.0) == ("g1", 1.13)             # sermaye azaltımı/birleşme yönü
    assert K.hak_suphe([], 100.0) is None and K.hak_suphe([("g1", _gun(50.0))], None) is None


def test_bedelsiz_yakalanir_bayat_ve_bozuk_baski_tetiklemez():
    # %100 bedelsiz: baz 50; açılış baskısı bayat (önceki kapanış 100) olsa da medyan ≈ 0,5
    g, q = K.hak_suphe([("g1", _gun(100.0, 101.0)), ("g2", _gun(50.0, 54.0, ilk=100.0))], 100.0)
    assert g == "g2" and q == round(52.25 / 101.0, 4)                            # medyan 52,25 / g1 kapanışı 101
    # %25 bedelsiz (baz 80) + tavan günü bile yakalanır (0,8 × 1,1 = 0,88)
    assert K.hak_suphe([("g1", _gun(80.0, 88.0))], 100.0) is not None
    # normal gün, tek hatalı baskı (12:00'de 30) ve bayat ilk fiyat → tetiklemez
    assert K.hak_suphe([("g1", _gun(99.0, 97.0, ilk=100.0, bozuk=30.0))], 100.0) is None
    # önceki kapanış zincirlenir: iki ardışık −%9,5 günü (toplam −%18) hak değildir
    assert K.hak_suphe([("g1", _gun(95.0, 90.5)), ("g2", _gun(86.0, 81.9))], 100.0) is None
    # veri olmayan gün atlanır, sonraki gün son mevcut kapanışa göre ölçülür
    assert K.hak_suphe([("g1", {}), ("g2", _gun(50.0))], 100.0) == ("g2", 0.5)


def test_karne_olcu_kopyasi_ayni():
    girdiler = [
        ([("a", _gun(100.0, 101.0)), ("b", _gun(50.0, 54.0, ilk=100.0))], 100.0),
        ([("a", _gun(99.0, 97.0, ilk=100.0, bozuk=30.0))], 100.0),
        ([("a", _gun(95.0, 90.5)), ("b", _gun(86.0, 81.9))], 100.0),
        ([("a", {}), ("b", _gun(113.0))], 100.0),
        ([("a", None), ("b", _gun(87.9))], 100.0),
    ]
    for gf, c0 in girdiler:
        assert K.hak_suphe([(g, d or {}) for g, d in gf], c0) == KO.hak_suphe(gf, c0)


def _yaz(kl: Path, gun: str, f: dict) -> None:
    (kl / gun).mkdir(parents=True, exist_ok=True)
    (kl / gun / "fiyat_1dk.json").write_text(json.dumps({"f": f}), encoding="utf-8")


def test_sonuc_doldur_l3_bedelsiz_haric_normal_dolar(tmp_path, monkeypatch):
    anlik, arsiv = tmp_path / "anlik", tmp_path / "arsiv"
    arsiv.mkdir()
    monkeypatch.setattr(K, "ANLIK", anlik)
    monkeypatch.setattr(K, "ARSIV", arsiv)
    monkeypatch.setattr(K, "_FC", {})
    D, ara, bugun = "2026-11-02", ["2026-11-03", "2026-11-04", "2026-11-05", "2026-11-06", "2026-11-09"], "2026-11-10"
    _yaz(anlik, D, {"AAA": _gun(100.0), "BBB": _gun(40.0), "XU030": _gun(10000.0)})
    for i, g in enumerate(ara):
        aaa = _gun(100.0) if i == 0 else _gun(50.0, 52.0, ilk=100.0 if i == 1 else None)   # 04.11 %100 bedelsiz
        _yaz(anlik, g, {"AAA": aaa, "BBB": _gun(40.0 + i * 0.2), "XU030": _gun(10000.0 + i * 10)})
    _yaz(anlik, bugun, {"AAA": _gun(52.0), "BBB": _gun(41.0), "XU030": _gun(10050.0)})
    liste = {"L1": [], "L2": [], "L3": [{"k": "L3", "hs": "AAA", "seri": 3}, {"k": "L3", "hs": "BBB", "seri": 2}], "L4": []}
    (arsiv / f"{D}.json").write_text(json.dumps({"gun": D, "liste": liste}), encoding="utf-8")

    n = K.sonuc_doldur(bugun, "18:12")
    a = json.loads((arsiv / f"{D}.json").read_text(encoding="utf-8"))
    aaa, bbb = a["liste"]["L3"]
    assert aaa["haric"] == 1 and aaa["haric_neden"] == "hak" and aaa["hak"] == ["2026-11-04", round(51.125 / 100.0, 4)]
    assert "fz_bp" not in aaa and aaa["sonuc_gun"] == "2026-11-09"
    # BBB: 40 → 40,8 (+%2), XU030 10000 → 10040 (+%0,4) → +160 bp, normal doldurulur
    assert bbb["fz_bp"] == 160 and not bbb.get("haric") and n == 1
    # ikinci tur: haric olay yeniden işlenmez, karne satırına girmez
    assert K.sonuc_doldur(bugun, "18:20") == 0
