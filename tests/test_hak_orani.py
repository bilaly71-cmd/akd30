"""Hak günü düzeltmesi (24.12.2026): temettü ve bölünme günü eski fiyat/lot bugünkü ölçeğe çevrilir. Hepsi sentetik."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import akd30_evre_karne  # noqa: E402,F401  (import duman)
import akd30_olgu as O  # noqa: E402
import akd30_pano as PN  # noqa: E402
import akd30_strateji as S  # noqa: E402
import bolunme_prova as BP  # noqa: E402
import hak_orani as hak  # noqa: E402

G = ["2026-12-14", "2026-12-15", "2026-12-16", "2026-12-17"]


@pytest.fixture
def dunya(tmp_path, monkeypatch):
    """BBB 16.12'de 1'e 4 bölünür (takvimde), TTT 16.12'de %5 temettü verir, YYY 17.12'de takvimsiz bölünür, DDD düz."""
    fiy = {"BBB": [1000, 1040, 250, 260], "TTT": [100, 100, 96, 97], "YYY": [30, 30, 30, 10], "DDD": [50, 51, 52, 53]}
    onceki = {"BBB": [990, 1000, 260, 250], "TTT": [99, 100, 95, 96], "YYY": [30, 30, 30, 10], "DDD": [50, 50, 51, 52]}
    an = tmp_path / "anlik"
    for i, g in enumerate(G):
        (an / g).mkdir(parents=True)
        (an / g / "fiyat_1dk.json").write_text(json.dumps({
            "f": {h: {"10:01": v[i], "18:10": v[i]} for h, v in fiy.items()},
            "onceki": {h: v[i] for h, v in onceki.items()}, "onceki_tarih": {h: G[i - 1] if i else "2026-12-11" for h in onceki}}), encoding="utf-8")
    tk = tmp_path / "s.csv"
    tk.write_text("tarih,hisse,bedelsiz,bedelli,bitis,sermaye,dagitildi\n2026-12-16,BBB,300.0,0.0,,1,0\n2026-12-16,DDD,100.0,0.0,,1,0\n", encoding="utf-8")
    monkeypatch.setattr(hak, "ANLIK", an); monkeypatch.setattr(hak, "TAKVIM", tk)
    monkeypatch.setattr(hak, "_m", {"son": {}, "oran": {}, "disk": {}, "gun": None, "tak": None})
    monkeypatch.setitem(sys.modules, "akd30_alarm", None)
    return {h: dict(zip(G, v)) for h, v in fiy.items()}


def test_oran_ve_olcek(dunya):
    assert hak.oran("BBB", G[2]) == 0.25 and hak.oran("TTT", G[2]) == 0.95 and hak.oran("DDD", G[2]) == 1.0
    assert hak.fiyat_kat("TTT", G[0], G[3]) == 0.95 and hak.olcek("TTT", G[0], G[3]) == 1.0      # temettü eski kapanışı değiştirmez
    assert hak.olcek("BBB", G[0], G[3]) == 0.25 and hak.olcek("BBB", G[2], G[3]) == 1.0          # hak gününün kendisi yeni ölçekte


def test_lot_yalniz_bedelsizde(dunya):
    assert hak.lot_kat("BBB", G[1], G[2]) == 4.0 and hak.lot_kat("BBB", G[2], G[3]) == 1.0
    assert hak.lot_kat("TTT", G[0], G[3]) == 1.0
    assert hak.lot_kat("DDD", G[0], G[3]) == 1.0          # takvimde satır var ama dağıtılmadı ve fiyat bölünmedi: ertelenmiş işlem
    assert hak.lot_kat("YYY", G[0], G[3]) == pytest.approx(3.0, rel=1e-4) and hak.takvimsiz(G[3]) == ["YYY"] and hak.takvimsiz(G[2]) == []


def test_onceki_gun_dosyasi_yoksa_takvimden(dunya, monkeypatch):
    hak.TAKVIM.write_text("tarih,hisse,bedelsiz,bedelli,bitis,sermaye,dagitildi\n2026-12-14,ZZZ,100.0,0.0,,1,1\n", encoding="utf-8")
    monkeypatch.setitem(hak._m, "tak", None)
    assert hak.oran("ZZZ", G[0]) == 0.5 and hak.lot_kat("ZZZ", "2026-12-11", G[0]) == 2.0


def test_ilk_gunden_oncesi_olculmez(dunya):
    assert hak.oranlar("2026-11-05") == {}


def test_pano_degisim_kapanis_lot(dunya):
    veri = {"BBB": {g: [["MLB", 100 if g < G[2] else 400, dunya["BBB"][g], 1000, 5]] for g in G}, "TTT": {}, "DDD": {}}
    fiyat = {h: dict(v) for h, v in dunya.items()}
    deg = PN.bugunku_olcek(veri, fiyat, ("BBB", "TTT", "DDD"), G)
    assert deg[("BBB", G[2])] == pytest.approx(-3.85) and deg[("TTT", G[2])] == pytest.approx(1.05) and deg[("DDD", G[2])] == pytest.approx(1.96)
    assert [fiyat["BBB"][g] for g in G] == [250, 260, 250, 260] and fiyat["TTT"][G[1]] == 100
    assert [veri["BBB"][g][0][1] for g in G] == [400, 400, 400, 400]
    m = PN.maliyet_hesap({g: [["MLB", s[0][1], s[0][2], 1, s[0][2]]] for g, s in veri["BBB"].items()}, G, fiyat["BBB"])
    assert m[0]["net_lot"] == 1600 and m[0]["maliyet"] == pytest.approx(255.0)       # düzeltmesiz: 10x lot, 565 TL


def test_strateji_sonucu_giris_olceginde(dunya):
    sr = [("10:01", 96.0)]
    assert S._olcekli(sr, "TTT", G[1], G[2]) == [("10:01", pytest.approx(101.0526, abs=1e-3))]
    assert S._olcekli(sr, "DDD", G[1], G[2]) is sr and S._olcekli([], "TTT", G[1], G[2]) == []


def test_takas_teyidi_bolunme_araliginda_yazilmaz(monkeypatch):
    tk = [f"2026-12-{d:02d}" for d in (1, 2, 3, 4, 7, 8, 9, 10, 11, 14)]
    akd = {(g, "BBB"): [("MLB", 1000.0, 5000.0)] for g in tk}
    monkeypatch.setattr(O.b16, "ust_alici", lambda s: ("MLB", 1000.0, None)); monkeypatch.setattr(O.b16, "YB", {"MLB"})
    monkeypatch.setattr(O.b16, "takas_zinciri", lambda *a: {"durum": "ok", "delta": 900.0, "kaynak": "a"}); monkeypatch.setattr(O.b16, "arife_T", lambda *a: set())
    monkeypatch.setattr(O.hak, "lot_kat", lambda h, a, b: 4.0 if a < "2026-12-08" <= b else 1.0)
    r = O.takas_teyidi(akd, tk[:6], ["BBB"], tk, {}, "2026-12-14", Path("."))
    assert [x["gun"] for x in r] == ["2026-12-01", "2026-12-08"]                      # 02.12-07.12: T+4 bölünmenin öte yanında
    assert "net 4 bin lot" in r[0]["aciklama"] and "net 1 bin lot" in r[1]["aciklama"] and r[0]["oran"] == 0.9


def test_prova_cevirisi_tl_korur():
    s = BP.seri_metin('{"AAA":[["MLB",10,100]],"BBB":[["MLB",400,1000],["YKR",-40,-100]],"CCC":[]}', "BBB", 4)
    assert json.loads(s) == {"AAA": [["MLB", 10, 100]], "BBB": [["MLB", 100.0, 1000], ["YKR", -10.0, -100]], "CCC": []}
    assert BP.akd_satir(["MLB", 400, 2.5, 800, 2000], 4) == ["MLB", 100.0, 10.0, 200.0, 2000]
    x = BP.gecmis({"kod": "BBB", "tarihler": "20261216,20261215", "kurumlar": {"MLB": f"{BP.b36(400)},{BP.b36(-4)}"}}, "2026-12-16", 4)
    v = x["kurumlar"]["MLB"].split(","); assert int(v[0], 36) == 400 and int(v[0], 36) + int(v[1], 36) == 99
    t = BP.cevir_csv("tarih,hisse,kurum,net_lot,maliyet,islem_lot,islem_tl\n2026-12-15,BBB,MLB,400,2.5,800,2000\n2026-12-16,BBB,MLB,400,2.5,800,2000\n", "akd.csv", "BBB", 4, "2026-12-16")
    assert t.splitlines()[1] == "2026-12-15,BBB,MLB,100.0,10.0,200.0,2000" and t.splitlines()[2].endswith("400,2.5,800,2000")
    assert list(BP.fark({"a": [1, 2.0]}, {"a": [1, 2.5]})) == [(".a[1]", 2.0, 2.5)]


def test_nabiz_takvimsiz_bolunmeyi_soyler(monkeypatch):
    import datetime as dt
    import akd30_nabiz as N
    monkeypatch.setattr(hak, "takvimsiz", lambda g: ["YYY"] if g == G[3] else [])
    kod = lambda gun: [x["kod"] for x in N.kontrol(dt.datetime.fromisoformat(f"{gun}T12:00"), log_son=[]) if x["kod"].startswith("bolunme_")]  # noqa: E731
    assert kod(G[3]) == ["bolunme_YYY"] and kod(G[2]) == []
