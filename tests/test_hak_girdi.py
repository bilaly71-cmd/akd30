"""Hak gününde girdi ölçeği (24.12.2026): bant ve ilk saat göstergesi bölünmede hisse düşürmez, temettü boşluğu ihtimali şişirmez;
arşivin ham mı düzeltilmiş mi olduğu kapanıştan anlaşılır; günün dosyası değişmedikçe bir kez okunur. Canlı veriye dokunmaz."""
import json
import os
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import akd30_strateji as S  # noqa: E402
import hak_orani as hak  # noqa: E402
import hisse_bant as HB  # noqa: E402
import ilk_saat as I  # noqa: E402

G = ["2026-11-16", "2026-11-17", "2026-11-18", "2026-11-19", "2026-11-20"]     # AAA 18.11'de 1'e 4 bölünür, BBB 19.11'de %5 temettü, CCC düz
HAM = {"AAA": [400.0, 400.0, 100.0, 100.0, 100.0], "BBB": [100.0, 100.0, 100.0, 95.0, 95.0], "CCC": [50.0] * 5}


@pytest.fixture
def dunya(tmp_path, monkeypatch):
    for i, g in enumerate(G):
        (tmp_path / g).mkdir()
        f = {h: {"10:01": v[i], "18:10": v[i]} for h, v in HAM.items()}
        onc = {} if not i else {"AAA": 100.0 if g == G[2] else HAM["AAA"][i - 1], "BBB": 95.0 if g == G[3] else HAM["BBB"][i - 1], "CCC": 50.0}
        (tmp_path / g / "fiyat_1dk.json").write_text(json.dumps({
            "f": f, "ohl": {h: {a: [p, p * 1.01, p * .99] for a, p in x.items()} for h, x in f.items()},
            "onceki": onc, "onceki_tarih": {h: G[i - 1] for h in onc}}), encoding="utf-8")
    tk = tmp_path / "s.csv"
    tk.write_text("tarih,hisse,bedelsiz,bedelli,bitis,sermaye,dagitildi\n2026-11-18,AAA,300,0,,1,1\n", encoding="utf-8")
    for m in (hak, HB, I, S):
        monkeypatch.setattr(m, "ANLIK", tmp_path)
    monkeypatch.setattr(hak, "TAKVIM", tk)
    monkeypatch.setattr(hak, "_m", {"son": {}, "oran": {}, "disk": {}, "gun": None, "tak": None})
    monkeypatch.setitem(sys.modules, "akd30_alarm", None)
    return tmp_path


def test_arsivin_olcegi_kapanistan_anlasilir(dunya):
    k = lambda h, g, c: round(hak.kaynak_kat(h, g, G[4], c), 6)
    assert k("AAA", G[1], 400.0) == .25 and k("AAA", G[1], 100.0) == 1 and k("AAA", G[3], 100.0) == 1      # ham · düzeltilmiş · haktan sonra
    assert hak.kaynak_kat("AAA", G[0], G[1], 100.0) == 4 and hak.kaynak_kat("AAA", G[0], G[1], 400.0) == 1   # hak günü sabahı tazelenmiş arşiv, dünkü sabit
    assert k("BBB", G[2], 100.0) == .95 and k("BBB", G[2], 95.2) == 1                                     # küçük fark en yakın olasılığa gider
    assert hak.kaynak_kat("CCC", G[0], G[4], 49.0) == 1                                                  # hak yoksa kapanış uyuşmasa da çarpan yok
    assert hak.kaynak_kat("AAA", "2026-11-13", G[4], 400.0, .5) == .5 and k("AAA", "2026-11-13", None) == .25    # ham kapanış yok


def test_bant_tablosu_tek_olcekte(dunya, monkeypatch):
    duz = np.log(np.array([[[400.0] * 4, [100.0] * 4, [50.0] * 4, [9.0] * 4]]))
    monkeypatch.setattr(HB.B, "gunluk", lambda: (np.array([G[0]]), ["AAA", "BBB", "CCC"], duz.copy()))
    gl, hs, L = HB.veri(G[4])
    assert list(gl) == G and np.allclose(np.exp(L[:, :3, 3]), [[100.0, 95.0, 50.0]] * 5)
    monkeypatch.setattr(HB.B, "gunluk", lambda: (np.array([G[0]]), ["AAA", "BBB", "CCC"], duz + np.log([.25, .95, 1, 1])[None, :, None]))
    assert np.allclose(HB.veri(G[4])[2], L, equal_nan=True)                                                # donmuş kısım zaten düzeltilmişse ikinci kez ölçeklenmez
    monkeypatch.setattr(HB.B, "gunluk", lambda: (np.array([G[0]]), ["AAA", "BBB", "CCC"], duz.copy()))
    assert np.allclose(np.exp(HB.veri(G[1])[2][:, 0, 3]), 400.0)                                           # hak gününden önce sorulursa eski ölçek


def test_ilk_saat_kutusu_tek_olcekte(dunya, monkeypatch):
    """İlk üç gün saatlik arşivden (AAA ham), son iki gün dakika dosyasından."""
    import datetime as dt
    import types
    t, p = [], {"AAA": [], "BBB": [], "CCC": []}
    for i, g in enumerate(G[:3]):
        for s in range(9, 19):
            t.append(int(dt.datetime.fromisoformat(f"{g}T{s:02d}:00:00+03:00").timestamp()))
            for h in p:
                p[h].append(HAM[h][i])
    V = types.SimpleNamespace(yukle=lambda h, tf: {"t": np.array(t), **{q: np.array(p[h]) for q in "ohlc"}, "v": np.ones(len(t))})
    monkeypatch.setitem(sys.modules, "kurum_ikili", types.SimpleNamespace(V=V))
    monkeypatch.setattr(I, "saat_dok", lambda j, h: np.full((10, 5), j["f"][h]["18:10"]))
    D, T = I.kutu(["AAA", "BBB", "CCC"], G[4])
    assert D == G and np.allclose(T[:, :, 1:9, 3], np.array([100.0, 95.0, 50.0])[None, :, None])


def test_hak_gunu_ilk_saat_dunku_kapanisi_kaynaktan_alir():
    import test_ilk_saat as TI
    j, s = TI.gun(), TI.sabit()
    j["onceki"] = {h: 100.0 for h in j["f"]}
    taban = I.bugun(TI.G, TI.sabit(), TI.M, j)["h"]["H00"]
    s["h"]["H00"][0], s["h"]["H01"][0] = 400.0, 105.0                       # dün akşam ham yazılmış: 1'e 4 bölünme ve %5 temettü
    h = I.bugun(TI.G, s, TI.M, j)["h"]
    assert h["H00"] == taban and h["H01"] == taban
    del j["onceki"]
    assert "H00" not in I.bugun(TI.G, s, TI.M, j)["h"]                      # kaynak düzeltmediyse eskisi gibi atlanır


def test_gunun_dosyasi_degismedikce_bir_kez_okunur(dunya, monkeypatch):
    class Bugun(hak.dt.date):
        @classmethod
        def today(cls):
            return cls.fromisoformat(G[4])
    say, oku = [], hak._oku
    monkeypatch.setattr(hak, "dt", type("dt", (), {"date": Bugun}))
    monkeypatch.setattr(hak, "_oku", lambda g: say.append(g) or oku(g))
    assert [hak.oran("AAA", G[4]) for _ in range(50)] == [1.0] * 50 and say.count(G[4]) == 1
    y = dunya / G[4] / "fiyat_1dk.json"
    j = json.loads(y.read_text(encoding="utf-8")); j["onceki"]["AAA"] = 50.0
    y.write_text(json.dumps(j), encoding="utf-8"); os.utime(y, ns=(1, 1))
    assert hak.oran("AAA", G[4]) == .5 and say.count(G[4]) == 2             # dosya değişti: yeni oran


def test_seviye_eki_ve_yedek_bolge_hak_gunu_olceginde(dunya, monkeypatch):
    import datetime as dt
    import math
    import akd30_seviye as SV
    import akd30_ta_bolge as TB
    y = dunya / "ohlcv.csv"
    gunler = [(dt.date(2026, 11, 17) - dt.timedelta(days=i)).isoformat() for i in range(69, -1, -1)]          # dosya hak gününden önceki akşam yazılmış
    y.write_text("tarih,hisse,acilis,yuksek,dusuk,kapanis,hacim_tl\n" + "".join(
        f"{g},AAA,{c},{c + 2},{c - 2},{c},1\n" for g, c in ((g, 400 + 8 * math.sin(i / 4)) for i, g in enumerate(gunler))), encoding="utf-8")
    monkeypatch.setattr(SV, "CSV", y); monkeypatch.setattr(SV, "_onbellek", {"mtime": None, "son": None, "sev": {}})
    dun, bugun = SV.ek("AAA", 404.0, G[1]), SV.ek("AAA", 101.0, G[2])                                         # 404 / 4 = 101: aynı uzaklık
    yuzde = lambda m: [x.split(")")[0] for x in m.split("(")[1:]]
    assert dun and yuzde(dun) == yuzde(bugun) and SV.ek("AAA", 404.0, G[2]) == ""
    monkeypatch.setattr(TB, "bolge_gunu", lambda s: dt.date.fromisoformat(G[2]))
    assert 95 < TB.yedek_pivot("AAA", "09:55")["fiyat"] < 105


def test_strateji_eski_sonuc_duzeltilir_ve_eskisi_saklanir(dunya, tmp_path, monkeypatch):
    ars = tmp_path / "ars"; ars.mkdir()
    k = {"gun": G[2], "kapanis": True, "tamam": True, "tetik": {"S1": [{"h": "BBB", "g": 100.0}, {"h": "CCC", "g": 50.0}]},
         "sonuc": {"S1": {"BBB": {"gun": G[3], "c": 95.0, "an": "10:01", "r": -5.0}, "CCC": {"gun": G[3], "c": 50.0, "an": "10:01", "r": 0.0}}}}
    y = ars / f"{G[2]}.json"; y.write_text(json.dumps(k), encoding="utf-8")
    monkeypatch.setattr(S, "ARSIV", ars); monkeypatch.setattr(S, "_islem_gunleri", lambda: G); monkeypatch.setattr(S, "_FC", {}); monkeypatch.setattr(S, "_XC", {})
    assert len(S.hak_duzelt()) == 1 and json.loads(y.read_text(encoding="utf-8")) == k                    # yaz=False dokunmaz
    S.hak_duzelt(True); s = json.loads(y.read_text(encoding="utf-8"))["sonuc"]["S1"]
    assert s["BBB"]["r"] == 0.0 and s["BBB"]["eski"]["r"] == -5.0 and s["CCC"] == k["sonuc"]["S1"]["CCC"]
    assert S.hak_duzelt(True) == []                                        # ikinci koşu bir şey yapmaz
