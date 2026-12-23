"""Sessiz düşen bölüm tur satırında görünür ve nabız onu yakalar (23.12.2026; ağ yok)."""
import datetime as dt
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import akd30_nabiz as N  # noqa: E402
import akd30_portal as P  # noqa: E402
import akd30_sinyal as S  # noqa: E402

SEANS = dt.datetime(2026, 12, 24, 11, 0)


def test_sinyal_kural_dosyasi_bozuksa_satirda(tmp_path, monkeypatch):
    k = tmp_path / "k.json"
    k.write_text("{bozuk", encoding="utf-8")
    monkeypatch.setattr(S, "KURAL", k)
    m = S.tur("11:00")
    assert m == "sinyal kapalı | sinyal_kural JSONDecodeError"
    log = [f"[10:{d}] 30/30 hisse | {m}" for d in (50, 51, 52)]
    assert [x["kod"] for x in N._log_imza(log, 660)] == ["log_sinyal_kural"]          # nabız deseni aynı adı yakalar


def test_sinyal_f3_cogunluk_dusunce_yazilir(monkeypatch):
    import sinyal_f3
    k = {"aktif": True}
    panel = {f"H{i}": {} for i in range(20)}
    S._DUSEN.clear()
    monkeypatch.setattr(sinyal_f3, "skor", lambda sd, m, model: 1 / 0)
    assert S.f3_aday(panel, 600, k) == [] and S._DUSEN["f3"] == "ZeroDivisionError"
    S._DUSEN.clear()
    say = iter(range(20))
    monkeypatch.setattr(sinyal_f3, "skor", lambda sd, m, model: 1 / 0 if next(say) == 0 else 0.5)
    S.f3_aday(panel, 600, k)
    assert "f3" not in S._DUSEN                      # tek hisse düşmesi arıza sayılmaz


def _govde(tmp_path, monkeypatch, **dosya):
    monkeypatch.setattr(P, "CIKTI", tmp_path)
    for ad, m in {"anlik.json": "[]", "anlik_ozet.json": "[]", **dosya}.items():
        (tmp_path / ad.replace("__", ".")).write_text(m, encoding="utf-8")
    return P.govde_kur()


def test_portal_bozuk_bolum_yazilir_eksik_dosya_yazilmaz(tmp_path, monkeypatch):
    d = _govde(tmp_path, monkeypatch, kitap__json="{yarim")
    assert d["kitap"] is None and P.dusen_satiri() == " | portal_kitap JSONDecodeError"   # yok olan öbür dosyalar arıza değil
    (tmp_path / "kitap.json").write_text("{}", encoding="utf-8")
    P.govde_kur()
    assert P.dusen_satiri() == ""


@pytest.mark.parametrize("icerik,beklenen", [("{yarim", True), ('{"tarih": "2026-12-23"}', False), (None, False)])
def test_nabiz_okuyamadigi_dosyayi_soyler(tmp_path, icerik, beklenen):
    pano, veri = tmp_path / "pano", tmp_path / "veri"
    pano.mkdir(), veri.mkdir()
    if icerik is not None:
        (pano / "kurum_profil.json").write_text(icerik, encoding="utf-8")
    kod = {x["kod"] for x in N.kontrol(SEANS, pano=pano, veri=veri)}
    assert ("bozuk_kurum_profil.json" in kod) is beklenen


def test_bilanco_takvimi_geride_kalirsa(monkeypatch):
    import bilanco_takvim as bt
    monkeypatch.setattr(bt, "oku", lambda: (["2026Q2", "2026Q3"], {}))
    assert N._takvim(dt.datetime(2027, 2, 15)) == []                     # 4Ç26 yayınları sürüyor
    assert N._takvim(dt.datetime(2027, 3, 5))[0]["ayrinti"].startswith("son çeyrek 2026Q3, beklenen 2026Q4")
    monkeypatch.setattr(bt, "oku", lambda: (["2026Q4"], {}))
    assert N._takvim(dt.datetime(2027, 3, 5)) == []
    json.dumps(N._takvim(dt.datetime(2027, 6, 2)))                       # 1Ç27 bekleniyor
    assert N._takvim(dt.datetime(2027, 6, 2))
