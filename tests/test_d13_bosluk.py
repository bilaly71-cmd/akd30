"""D13 (GELISIM_4x20.md:99): penceresinde ≥3 dk ham veri boşluğu olan işlem/olay bayraklı, ana sonuçtan ayrı satırda.
Boşluk ileri doldurma ÖNCESİ ham 1 dk anahtarlarından (fiyat_1dk.json); hüküm alanı değişmez."""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import akd30_kitap as ak  # noqa: E402
import akd30_sinyal as AS  # noqa: E402
import karne_olcu as K  # noqa: E402
import sinyal_lab as SL  # noqa: E402


def _hm(m: int) -> str:
    return f"{m // 60:02d}:{m % 60:02d}"


def _seri(bas=596, son=1091, eksik=()):
    return {_hm(m): 100.0 for m in range(bas, son + 1) if m not in set(eksik)}


# ---------------------------------------------------------------- tanım
def test_bosluk_tanimi():
    assert K.BOSLUK_DK == 3 and K.SEANS_BOSLUK == (600, 1079)
    assert K.bosluk_dk(_seri(), 610, 700) == 0
    assert K.bosluk_dk(_seri(eksik=(650, 651)), 610, 700) == 2                     # 2 dk: bayrak değil
    assert K.bosluk_dk(_seri(eksik=(650, 651, 652)), 610, 700) == 3                # 3 dk: bayrak
    assert K.bosluk_dk(_seri(eksik=(650, 651, 652)), 653, 700) == 0                # pencere dışı
    assert K.bosluk_dk(_seri(eksik=range(1080, 1091)), 1000, 1090) == 0            # 18:00-18:10 kapanış seansı yapısal
    assert K.bosluk_dk(_seri(son=900), 850, 960) == 60                             # veri erken bitti: ileri doldurulan kuyruk
    assert K.bosluk_dk(_seri(), 610, 700, xu=_seri(eksik=(660, 661, 662, 663))) == 4   # XU030 kaynak boşluğu da sayılır
    assert K.bosluk_dk({}, 610, 700) is None and K.bosluk_dk(None, 610, 700) is None  # ölçülemedi
    assert K.bosluk_dk(_seri(), 700, 610) == 0
    assert K.bosluk_dk({m for m in range(600, 700)}, 600, 710) == 11                   # küme girdisi
    assert K.bosluk_dk({"10:00": 0, "10:01": 5.0}, 600, 601) == 1                       # 0 fiyat = veri yok


# ---------------------------------------------------------------- karne_olcu: olay bayrağı + ayrı satır
def test_ek_gunici_bayrak(monkeypatch):
    f = {"AAA": _seri(eksik=range(720, 725)), "BBB": _seri(), "XU030": _seri()}
    monkeypatch.setattr(K, "_FC", {"2026-12-01": f})
    monkeypatch.setattr(K, "_DKC", {})
    monkeypatch.setattr(K, "_EVC", {})
    o = {"hs": "AAA", "m": 700, "yon": -1}
    K._ek_gunici(o, "2026-12-01", 701, 761)
    assert o["bos"] == 5 and o["bos_xu"] == 0
    o2 = {"hs": "BBB", "m": 700, "yon": -1}
    K._ek_gunici(o2, "2026-12-01", 701, 761)
    assert o2["bos"] == 0 and o2["fz_ev"] == pytest.approx(0.0)


def test_olcu_bosluk_sayimi_ust_alanlar_aynen():
    S = K.sozlesme()
    def ol(g, fz, bos):
        o = {"gun": g, "fz": float(fz), "sira": 0, "fiyat": 40.0, "ham": None, "h06": None, "r06": None, "bos": bos}
        o["kayma"], o["adim_bp"] = K.kayma_bp(40.0, S), K.adim_bp(40.0, S)
        return o
    a = [ol("2026-12-01", 10, 0), ol("2026-12-01", 90, 4), ol("2026-12-02", -5, 0), ol("2026-12-03", 20, None)]
    d = K.olcu(copy.deepcopy(a), S)
    d0 = K.olcu([{k: v for k, v in o.items() if k != "bos"} for o in copy.deepcopy(a)], S)
    assert d["bos_olcu_n"] == 3 and d["bos_n"] == 1 and d0["bos_olcu_n"] == 0
    for k in ("n", "gun", "brut", "kayma_net", "tG", "tG_kn", "sdG", "mde20", "isabet"):
        assert d[k] == d0[k]                                             # boşluk bayrağı manşeti değiştirmez


# ---------------------------------------------------------------- kitap: yan alan, hüküm aynı
@pytest.mark.skipif(ak.KO is None, reason="karne_olcu yok")
def test_kitap_d13_yan_alan_hukum_ayni():
    S = ak._sozlesme()
    gun = [f"2026-11-{i:02d}" for i in range(1, 26)]
    r = [(g, 30.0 if i % 5 == 0 else 2.0, None, 40.0, 7 if i % 5 == 0 else 0) for i, g in enumerate(gun)]
    d = ak._seri(r, False, S)
    oos = d
    d["hukum_alan"] = ak.hukum_alani("G1", d) or "fz_bp"
    d["durum"] = ak.hukum(d, oos, "G1")
    once = copy.deepcopy(d)
    ek = ak._guc_d13("G1", r, d, None, S)
    assert d == once and ak.hukum(d | ek, oos, "G1") == once["durum"]
    b = ek["d13"]
    assert b["olcu_n"] == 25 and b["bos_n"] == 5 and b["temiz_n"] == 20 and b["temiz_deger"] == pytest.approx(2.0)
    assert ak._gk(d | ek)["bos"] == [5, b["temiz_deger"]]
    # 4 öğeli eski satır (boşluk ölçülmemiş): d13 yok, kompakt "bos" yok
    assert "d13" not in ak._guc_d13("G1", [x[:4] for x in r], d, None, S)


@pytest.mark.skipif(ak.KO is None, reason="karne_olcu yok")
def test_kitap_arsiv_satiri_bosluk(tmp_path, monkeypatch):
    anlik = tmp_path / "anlik" / "2026-12-01"
    anlik.mkdir(parents=True)
    (anlik / "fiyat_1dk.json").write_text(json.dumps({"f": {"AAA": _seri(eksik=range(720, 726)), "XU030": _seri()}}), encoding="utf-8")
    arsiv = tmp_path / "arsiv"
    arsiv.mkdir()
    p = arsiv / "2026-12-01.json"
    p.write_text(json.dumps({"gun": "2026-12-01", "gunici": [{"k": "G1", "hs": "AAA", "an": "11:40", "fz_bp": -12, "p0": 40.0}]}),
                 encoding="utf-8")
    monkeypatch.setattr(ak, "ANLIK", tmp_path / "anlik")
    monkeypatch.setattr(ak, "_KC", {})
    monkeypatch.setattr(ak, "_BZC", {})
    out = ak._arsiv_satir(p, True)
    assert out == [("G1", ("2026-12-01", -12, None, 40.0, 6))]
    assert ak._BZC == {("2026-12-01", "AAA", 701, 761): 6}                                # olay önbelleği (gün dosyası tutulmaz)
    monkeypatch.setattr(ak, "_KC", {})
    assert ak._arsiv_satir(p, False) == [("G1", ("2026-12-01", -12, None, 40.0, None))]   # sözleşmesiz yol: ölçülmez


# ---------------------------------------------------------------- sinyal karnesi
def _kayit(i, gun, net, bos=None, cikis_m=700):
    r = {"id": f"{gun}-F1-{i}", "aile": "F1", "seviye": "İZLEME", "hs": "AAA", "yon": 1, "m": 640, "gun": gun, "durum": "kapandi",
         "giris": 40.0, "brut_bp": float(net), "fazla_bp": float(net), "net_bp": float(net) - 10, "cikis_m": cikis_m}
    if bos is not None:
        r["bosluk"] = bos
    return r


def test_ozet_d13_eski_alanlar_aynen():
    R = [_kayit(i, f"2026-12-{i % 4 + 1:02d}", v) for i, v in enumerate([10, -20, 35, 5, 60, -15, 25, 0])]
    Rb = [dict(r, bosluk=(i == 4)) for i, r in enumerate(R)]
    a, b = SL.ozet(R, "fazla_bp", 0.0), SL.ozet(Rb, "fazla_bp", 0.0)
    assert {k: a[k] for k in SL.OZET_ESKI if k in a} == {k: b[k] for k in SL.OZET_ESKI if k in b}
    assert "bos_n" not in a and b["bos_n"] == 1 and b["n_temiz"] == 7 and "kn_mde" in b


def test_sinyal_bosluk_isaretle(tmp_path, monkeypatch):
    d = tmp_path / "anlik" / "2026-12-02"
    d.mkdir(parents=True)
    (d / "fiyat_1dk.json").write_text(json.dumps({"f": {"AAA": _seri(eksik=range(660, 664)), "XU030": _seri()}}), encoding="utf-8")
    monkeypatch.setattr(AS.L, "KOK", tmp_path)
    monkeypatch.setattr(AS, "_BOS", {})
    R = [_kayit(1, "2026-12-02", 10, cikis_m=700), _kayit(2, "2026-12-02", 10, cikis_m=655), _kayit(3, "2026-12-09", 5)]
    AS._bosluk_isaretle(R)
    assert R[0]["bosluk"] is True and R[1]["bosluk"] is False and "bosluk" not in R[2]   # 12-09 dosyası yok → bayrak yok
    yol = tmp_path / "kayit.jsonl"
    yol.write_text("\n".join(json.dumps(r) for r in [_kayit(i, "2026-12-02", v) for i, v in enumerate([10, -5, 20, 8, -3, 12])]),
                   encoding="utf-8")
    monkeypatch.setattr(AS, "_BOS", {})                                                  # aynı id'ler: önbellek sıfır
    k = AS.karne(yol)["F1|İZLEME"]
    monkeypatch.setattr(AS, "_bosluk_isaretle", lambda R: None)
    k0 = AS.karne(yol)["F1|İZLEME"]
    assert {a: v for a, v in k.items() if a != "manset"} == {a: v for a, v in k0.items() if a != "manset"}   # hakem aynen
    assert k["manset"]["bos_n"] == 6 and all(k["manset"][a] == k0["manset"][a] for a in k0["manset"])
