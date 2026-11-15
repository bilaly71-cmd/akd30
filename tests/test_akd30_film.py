"""Günün filmi (S4): biçim, delta çözümü ve SIZINTI testi (kare k yalnız t_k'ya kadarki veriden kurulur)."""
import datetime as dt
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import akd30_film as f  # noqa: E402

GUN = "2026-01-05"


def _kur(tmp: Path) -> Path:
    """Sentetik gün: 2 hisse, 10:00-18:14 dakikalık kümülatif seri; 14:00'te A yönü döner (gelecek bilgisi tuzağı)."""
    g = tmp / "data/raw/anlik" / GUN
    (g / "seri").mkdir(parents=True)
    (g / "seri_hacim").mkdir()
    fiyat = {"AAA": {}, "BBB": {}, "XU030": {}}
    (g / "seri" / "0753.json").write_text(json.dumps({"AAA": [["ZZZ", 1, 9e12]]}))   # seans öncesi bayat kayıt: kullanılmamalı
    for m in range(600, 18 * 60 + 15):
        i = m - 600
        a = 1e6 * i if m < 840 else 1e6 * 240 - 5e6 * (m - 840)   # A 14:00'e kadar alır, sonra satar
        rows_a = [["MLB", 0, a], ["BBX", 0, -a], ["CCC", 0, 2e5]]
        rows_b = [["MLB", 0, -3e5 * i], ["DDD", 0, 3e5 * i]]
        (g / "seri" / f"{m // 60:02d}{m % 60:02d}.json").write_text(json.dumps({"AAA": rows_a, "BBB": rows_b}))
        (g / "seri_hacim" / f"{m // 60:02d}{m % 60:02d}.json").write_text(json.dumps({"AAA": 1e9 + 1e7 * i, "BBB": 1e9}))
        fiyat["AAA"][f"{m // 60:02d}:{m % 60:02d}"] = 100 + i * 0.02 if m < 840 else 104.8 - (m - 840) * 0.03
        fiyat["BBB"][f"{m // 60:02d}:{m % 60:02d}"] = 50.0
        fiyat["XU030"][f"{m // 60:02d}:{m % 60:02d}"] = 10000 + i
    (g / "fiyat_1dk.json").write_text(json.dumps({"f": fiyat, "onceki": {"AAA": 100, "BBB": 50, "XU030": 10000}}))
    k = tmp / "data/raw/akd30_karne"
    k.mkdir(parents=True)
    k.joinpath(f"{GUN}.json").write_text(json.dumps({"sonuclar": [
        {"an": "11:02", "tip": "ani_alis", "hisse": "AAA", "kurum": "MLB", "onem": "orta"},
        {"an": "11:02", "tip": "ani_alis", "hisse": "AAA", "kurum": "MLB", "onem": "orta"},   # tekrar: birleşir
        {"an": "15:31", "tip": "alis_satisa", "hisse": "AAA", "kurum": "MLB", "onem": "yuksek"},
        {"an": "16:00", "tip": "piyasa_donusu", "hisse": "PİYASA", "kurum": "MLB", "onem": "orta"}]}))
    return tmp


def coz(d: dict) -> list[dict]:
    """Sayfanın yaptığı çözüm: kare başına {hisse: (p, alıcı, bn, satıcı, sn, mlb)} + görünür olaylar."""
    g = f._geri
    out = []
    P = {h: g(d["p"][i]) for i, h in enumerate(d["h"])}
    BN = {h: g(d["bn"][i]) for i, h in enumerate(d["h"])}
    SN = {h: g(d["sn"][i]) for i, h in enumerate(d["h"])}
    M = {h: g(d["kn"][0][i]) for i, h in enumerate(d["h"])}
    KN = {(kf, h): g(d["kn"][a][i]) for a, kf in enumerate(d["kf"]) for i, h in enumerate(d["h"])}
    X, SA = g(d["x"]), g(d["sa"])
    for j in range(d["n"]):
        kare = {"x": X[j] if j >= d["x0"] else None, "sa": SA[j], "olay": [],
                "kn": {a: v[j] for a, v in KN.items()},
                "hm": [(o[0], d["h"][o[1]], d["k"][o[2]], o[3], o[4], o[5]) for o in d["hm"] if o[0] <= j * d["adim"]]}
        for i, h in enumerate(d["h"]):
            bk, sk = d["bk"][i][j], d["sk"][i][j]
            kare[h] = (P[h][j] if j >= d["p0"][i] else None, d["k"][bk] if bk >= 0 else None, BN[h][j],
                       d["k"][sk] if sk >= 0 else None, SN[h][j], M[h][j])
        for o in d["o"]:
            if o[0] <= j * d["adim"]:
                kare["olay"].append((o[0], d["h"][o[1]] if o[1] >= 0 else None, d["k"][o[2]] if o[2] >= 0 else None, d["ot"][o[3]]))
        out.append(kare)
    return out


@pytest.fixture(autouse=True)
def _esik(monkeypatch):
    """Sentetik günün akışı küçük: hamle eşiği ölçeğe indirilir (AAA 15 dk hacmi 150 mn, MLB 15 / 75 mn)."""
    monkeypatch.setattr(f, "HME", {"mn": 10, "pay": 5, "buyuk": 1000})


def test_bicim_ve_cozum(tmp_path):
    kok = _kur(tmp_path)
    d = f.uret(GUN, kok)
    assert d["v"] == 2 and "m" not in d and d["kf"] == ["MLB", "YKR", "GRM", "IYM"] and len(d["kn"]) == 4
    assert d["n"] == 101 and d["t0"] == "09:55" and d["h"] == ["AAA", "BBB"]
    k = coz(d)
    # 09:55 karesi: seri ve fiyat yok (veri 10:00'da başlıyor); 07:53 bayat kaydı kullanılmadı
    assert k[0]["AAA"] == (None, None, 0, None, 0, 0) and k[0]["sa"] == -1
    assert "ZZZ" not in d["k"]
    # 14:00 karesi (j=49): A'nın alıcısı MLB +240 mn
    j = (840 - f.T0) // 5
    p, al, bn, sat, sn, mlb = k[j]["AAA"]
    assert al == "MLB" and bn == 2400 and sat == "BBX" and sn == -2400 and mlb == 2400
    assert p == round((104.8 / 100 - 1) * 1e4)
    assert k[j]["kn"][("MLB", "AAA")] == 2400 and k[j]["kn"][("YKR", "AAA")] == 0
    # son kare: MLB artık net satıcı
    assert k[-1]["AAA"][3] == "MLB"
    # tekrarlı alarm birleşti; piyasa alarmı hisse -1
    assert len(d["o"]) == 3 and any(o[1] == -1 for o in d["o"])


def test_hamleler(tmp_path):
    kok = _kur(tmp_path)
    d = f.uret(GUN, kok)
    hm = [(o[0], d["h"][o[1]], d["k"][o[2]], o[3], o[4], o[5]) for o in d["hm"]]
    assert d["hme"] == {"mn": 10, "pay": 5, "buyuk": 1000}
    mlb = [x for x in hm if x[1] == "AAA" and x[2] == "MLB"]
    al, sat = [x for x in mlb if x[3] > 0], [x for x in mlb if x[3] < 0]
    # 10:15: son 15 dk +15 mn, hacim 150 mn -> %10, fiyat 100 -> 100,30 (30 bp)
    assert al[0] == (10 * 60 + 15 - f.T0, "AAA", "MLB", 150, 10, 30)
    # yön 14:00'te döner: satış hamlesi dönüşten önce görünmez, -75 mn / %50
    assert sat and sat[0][0] > 14 * 60 - f.T0 and min(x[3] for x in sat) == -750 and sat[-1][4] == 50
    # aynı (hisse, kurum, yön) 30 dk içinde tekrar etmez
    for seri in (al, sat):
        assert all(b[0] - a[0] >= f.HM_TEKRAR for a, b in zip(seri, seri[1:]))
    assert not any(x[2] in ("CCC", "DDD") for x in hm), "eşik altı kurum hamle değil"


def test_sizinti_yok(tmp_path):
    """Veri T'de kesilince, T'ye kadarki her kare birebir aynı kalır: kare gelecekten bilgi taşımaz."""
    kok = _kur(tmp_path)
    tam = coz(f.uret(GUN, kok))
    for T in (10 * 60 + 3, 11 * 60, 11 * 60 + 2, 13 * 60 + 59, 14 * 60, 15 * 60 + 30, 17 * 60 + 47):
        kesik = coz(f.uret(GUN, kok, kesik=T))
        n = (T - f.T0) // f.ADIM + 1
        assert kesik[:n] == tam[:n], f"T={f.saat(T)}"   # kn ve hm (dk <= T) dahil
        d_tam, d_kes = f.uret(GUN, kok), f.uret(GUN, kok, kesik=T)
        a = [(o[0], d_tam["h"][o[1]], d_tam["k"][o[2]], *o[3:]) for o in d_tam["hm"] if o[0] <= T - f.T0]
        b = [(o[0], d_kes["h"][o[1]], d_kes["k"][o[2]], *o[3:]) for o in d_kes["hm"] if o[0] <= T - f.T0]
        assert a == b, f"hm T={f.saat(T)}"
        # olay, dakikası gelmeden karede görünmez
        for j, kr in enumerate(tam):
            assert all(o[0] <= j * f.ADIM for o in kr["olay"])


def test_gunun_olayi_ve_yazim(tmp_path):
    kok = _kur(tmp_path)
    d = f.uret(GUN, kok)
    go = d["go"]
    # AAA fiyatı 14:00'te +%4,8 tepe, sonra düşer; MLB neti kapanışta hacme oranla büyük -> kurum olayı
    assert go and d["h"][go["hisse"]] == "AAA" and go["tur"] in ("kurum", "ikisi")
    cikti = tmp_path / "film"
    yeni, b, gz = f.yaz(GUN, d, cikti)
    assert yeni and gz < 150 * 1024
    yeni2, _, _ = f.yaz(GUN, f.uret(GUN, kok), cikti)
    assert not yeni2, "aynı içerik yeniden yazılmaz (gereksiz commit yok)"
    idx = f.index_yaz(cikti)
    assert idx[0]["gun"] == GUN and idx[0]["bos_kare"] == 1


def test_tamamlanmis_gun():
    assert f.tamam_mi("2026-01-05", dt.datetime(2026, 1, 5, 17, 0)) is False
    assert f.tamam_mi("2026-01-05", dt.datetime(2026, 1, 5, 18, 30)) is True
    assert f.tamam_mi("2026-01-05", dt.datetime(2026, 1, 6, 9, 0)) is True


@pytest.mark.skipif(not (f.KOK / "data/raw/anlik/2026-11-13/seri").is_dir(), reason="gerçek veri yok")
def test_gercek_gun_sizinti_ve_butce():
    tam = f.uret("2026-11-13")
    import gzip
    assert len(gzip.compress(json.dumps(tam, separators=(",", ":")).encode(), 9)) < 150 * 1024
    a, b = coz(tam), coz(f.uret("2026-11-13", kesik=13 * 60 + 2))
    n = (13 * 60 + 2 - f.T0) // f.ADIM + 1
    assert b[:n] == a[:n]


@pytest.mark.skipif(not (f.KOK / "data/raw/anlik/2026-11-13/seri").is_dir(), reason="gerçek veri yok")
def test_gercek_gun_hamle_sizintisi(monkeypatch):
    monkeypatch.setattr(f, "HME", {"mn": 100, "pay": 25, "buyuk": 400})
    tam = f.uret("2026-11-13")
    assert 3 <= len(tam["hm"]) <= 60
    for T in (11 * 60 + 7, 14 * 60 + 33):
        kes = f.uret("2026-11-13", kesik=T)
        a = [(o[0], tam["h"][o[1]], tam["k"][o[2]], *o[3:]) for o in tam["hm"] if o[0] <= T - f.T0]
        b = [(o[0], kes["h"][o[1]], kes["k"][o[2]], *o[3:]) for o in kes["hm"] if o[0] <= T - f.T0]
        assert a == b and a, f"T={f.saat(T)}"
