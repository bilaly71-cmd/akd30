"""19.11 (tur7 A8): akd30_kitap — canlı döngü güvenliği, kitap.json bütçesi, gün içi sızıntı yok, dil düzeltmesi.
akd30_canli her 5 dk tur(an) çağırır: hiçbir koşulda istisna fırlatmamalı. Gerçek veri testleri 19.11 yoksa atlanır."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import akd30_kitap as ak  # noqa: E402

GUN = "2026-11-19"


def test_tur_bos_takas_kokunde_istisna_firlatmaz(tmp_path, monkeypatch):
    for ad in ("KOK", "ANLIK", "PANO", "ARSIV"):   # gerçek PANO/ARSIV'e yazılmasın
        monkeypatch.setattr(ak, ad, tmp_path / ad.lower())
    monkeypatch.setattr(ak, "_DURUM", {"son": None})
    monkeypatch.setattr(ak, "_C", {})
    monkeypatch.setattr(ak, "_FC", {})
    for an in ("09:59", "12:00", "18:15"):          # açılış öncesi, gün içi, liste dalı
        s = ak.tur(an, GUN)
        assert isinstance(s, str) and s.startswith("kitap"), s


def test_kural_dili():
    ey = {k: e for k, _, _, _, _, e in ak.KURAL}
    assert ey["G2"] == "Midas topluyor: 15 dk bekle"
    assert ey["L1"] == "Yarın uzun açacaksan: bunlar (hisse seçimi, endeks değil). Boy: tam / yarım"
    assert all("kısa uyarı" not in e and "uzun adayı" not in e for e in ey.values())


@pytest.fixture(scope="module")
def a1810():
    if not (ak.ANLIK / GUN).is_dir():
        pytest.skip("19.11 anlık verisi yok")
    return ak.hesapla(GUN, "18:10")


def test_gorunum_19_11_gercek_veride_butce_icinde(a1810):
    d = ak.gorunum(GUN, "18:10", a1810)
    b = len(json.dumps(d, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    assert b <= ak.BUTCE == 8000, b
    assert {r["k"]: r["eylem"] for r in d["kurallar"]}["G2"] == "Midas topluyor: 15 dk bekle"


def test_sizinti_yok_1200_olaylari_1810_hesabinda_ayni(a1810):
    a12 = ak.hesapla(GUN, "12:00")
    assert a12["gunici"], "12:00'ye kadar olay yok: test boş geçerdi"
    idx = {(o["k"], o["hs"], o["an"]): o for o in a1810["gunici"]}
    for o in a12["gunici"]:
        o18 = idx.get((o["k"], o["hs"], o["an"]))
        assert o18 is not None, f"12:00 olayı 18:10'da yok (ileriye bakma ya da tekilleştirme kayması): {o}"
        for k, v in o.items():
            if k == "dk":   # G2 süresi: 12:00'de sürüyorsa o ana kadarki kısım (ileriye bakma değil)
                assert o18["dk"] >= v, (o, o18)
            else:
                assert o18.get(k) == v, (k, o, o18)
