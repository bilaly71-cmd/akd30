"""23.12.2026: tatil takvimi tek kaynak, yarım gün molası, ağ kopunca ağ adımlarını atlama, canlı dosyalarda gün damgası."""
import datetime as dt
import json
import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar")); sys.path.insert(1, str(Path(__file__).resolve().parent))
import akd30_alarm as alarm  # noqa: E402
import akd30_canli as canli  # noqa: E402
import akd30_nabiz as nabiz  # noqa: E402
import akd30_portal as portal  # noqa: E402
import akd30_ta_bolge as bolge  # noqa: E402
import akd30_viop as viop  # noqa: E402
import firsat_gunluk as fg  # noqa: E402
import xu030_gunluk as xu  # noqa: E402
from test_a02_faz import _Sahte  # noqa: E402

G = dt.date


def test_yilbasi_seans_sayilmaz():
    assert viop.sonraki_seans(G(2026, 12, 31)) == G(2027, 1, 4) and viop.sonraki_seans(G(2026, 12, 23)) == G(2026, 12, 24)
    assert viop.onceki_seans(G(2027, 1, 3)) == G(2026, 12, 31) and viop.onceki_seans(G(2027, 1, 4)) == G(2027, 1, 4)
    assert xu.beklenen(dt.datetime(2027, 1, 1, 19, 0)) == G(2026, 12, 31)                       # 01.01 mumu beklenmez
    assert bolge.bolge_gunu(dt.datetime(2026, 12, 31, 19, 0)) == G(2027, 1, 4)


def test_tatilden_onceki_aksam_bilancosu_ilk_seansa_yazilir():
    tak = fg.seans_takvimi(pd.Timestamp("2026-12-21"), pd.Timestamp("2027-01-12"))
    assert pd.Timestamp("2027-01-01") not in tak and pd.Timestamp("2026-12-31") in tak
    assert fg.tepki_gunu(pd.Timestamp("2026-12-31 19:00"), tak) == pd.Timestamp("2027-01-04")   # eskiden 01.01'e düşüp kayboluyordu
    assert fg.tepki_gunu(pd.Timestamp("2027-03-08 13:00"), fg.seans_takvimi("2027-03-01", "2027-03-31")) == pd.Timestamp("2027-03-12")   # arife + 3 gün bayram


def test_yarim_mola_saatleri():
    f = lambda g, s: viop.yarim_mola(dt.datetime.fromisoformat(f"{g} {s}"))                     # noqa: E731
    assert [f("2027-03-08", s) for s in ("12:49", "12:50", "18:04", "18:05")] == [False, True, True, False]
    assert not f("2027-03-05", "14:00")


def test_yarim_gun_dongusu_ogleden_sonra_cekmez(monkeypatch):
    s = _Sahte(monkeypatch, "12:48:05", [(5, True)] * 12)
    s.saat = dt.datetime(2027, 3, 8, 12, 48, 5)
    monkeypatch.setattr(canli.time, "sleep", lambda sn: setattr(s, "saat", s.saat + dt.timedelta(seconds=sn)))
    b = s.kos("18:08")
    assert b[:2] == ["12:48:05", "12:49:05"] and all(x < "12:51" or x >= "18:05" for x in b)
    assert sum(x >= "18:05" for x in b) >= 2                                                    # gün sonu turları olağan saatinde


@pytest.mark.parametrize("seri,hata,beklenen", [
    ({}, ["AEFES:TimeoutError: signal timed out"] * 30, True),
    ({}, ["AEFES:TypeError: Failed to fetch"] * 30, True),
    ({}, ["AEFES:boş"] * 30, False),                   # 09:55 seans öncesi
    ({}, ["AEFES:502"] * 30, False),
    ({"THYAO": []}, ["AEFES:TimeoutError: signal timed out"] * 29, False),
    ({}, [], False)])
def test_ag_kopuk(seri, hata, beklenen):
    assert canli.ag_kopuk(seri, hata) is beklenen


def test_piyasa_gun_damgasi_ve_bos_cekim(monkeypatch, tmp_path):
    monkeypatch.setattr(alarm, "CIKTI", tmp_path); y = tmp_path / "piyasa.json"; oku = lambda: json.loads(y.read_text(encoding="utf-8"))   # noqa: E731
    alarm._piyasa_yaz("piyasa.json", {"an": "18:12"}, "2026-12-23"); assert oku() == {"an": "18:12", "gun": "2026-12-23"}
    alarm._piyasa_yaz("piyasa.json", None, "2026-12-23"); assert oku()["an"] == "18:12"          # aynı gün boş çekim: son özet durur
    alarm._piyasa_yaz("piyasa.json", None, "2026-12-24"); assert oku() is None                   # yeni günün ilk boş turu: dünkü gitmez


def test_portal_dunku_akisi_yollamaz(monkeypatch, tmp_path):
    monkeypatch.setattr(portal, "CIKTI", tmp_path)
    y = lambda ad, d: (tmp_path / ad).write_text(json.dumps(d), encoding="utf-8")                # noqa: E731
    y("anlik.json", []); y("anlik_ozet.json", [{"gun": "2026-12-24", "saat": "10:01"}])
    y("piyasa.json", {"an": "18:12", "gun": "2026-12-23"}); y("yakin.json", {"an": "10:01", "gun": "2026-12-24"}); y("endeks.json", {"an": "10:01"})
    g = portal.govde_kur()
    assert g["piyasa"] is None and g["yakin"]["an"] == "10:01" and g["endeks"] == {"an": "10:01"}


def test_nabiz_dunden_kalani_gorur(tmp_path):
    y = lambda ad, d: (tmp_path / ad).write_text(json.dumps(d), encoding="utf-8")                # noqa: E731
    y("piyasa.json", {"gun": "2026-12-23"}); y("yakin.json", {"gun": "2026-12-24"})
    y("xu030.json", [{"gun": "2026-12-22"}, {"gun": "2026-12-23"}]); y("yorum.json", [{"bolum": "ozet", "gun": "2026-12-22"}])
    k = {x["kod"] for x in nabiz.kontrol(dt.datetime(2026, 12, 24, 11, 0), pano=tmp_path, veri=tmp_path)}
    assert {"eski_piyasa.json", "yorum_eski"} <= k and "eski_yakin.json" not in k
