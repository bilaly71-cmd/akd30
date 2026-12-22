"""BofA geri alım ölçüsü: seçim, tekillik, ileriye bakmama, hüküm, bakıştan önce getiri basmama."""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import olcu_bofa_geri_alim as G  # noqa: E402


def al(an, hisse="AAA", tip="satis_alisa", kurum="MLB", **ek):
    return {"an": an, "hisse": hisse, "tip": tip, "kurum": kurum, **ek}


def test_secim_ve_tekil():
    s = [al("11:00"), al("11:30"), al("12:00"), al("11:05", "BBB", kyn="olay"), al("11:06", "CCC", kurum="AKM"), al("11:07", "BBB", tip="alis_satisa"), al("17:10"), al("11:08", "ZZZ")]
    assert G.alarm_sec(s, {"AAA", "BBB", "CCC"}) == [(660, "AAA"), (720, "AAA")]


def vek(n=30, sicrama=None):
    V = {f"H{i}": np.full(1100, 100.0) for i in range(n)}
    if sicrama:
        h, m, x = sicrama; V[h][m:] = x
    return V


def test_getiri_giristen_sonrasi_ve_pencere():
    assert abs(G.olay_getiri(vek(sicrama=("H0", 720, 101.0)), 700, "H0", {"H0"})["r"] - 100) < 1e-6
    assert G.olay_getiri(vek(sicrama=("H0", 701, 101.0)), 700, "H0", {"H0"})["r"] == 0      # giriş dakikasındaki sıçrama sayılmaz
    assert G.olay_getiri(vek(sicrama=("H0", 762, 150.0)), 700, "H0", {"H0"})["r"] == 0      # an+61'den sonrası görünmez


def test_isaretli_kontrol_disi_ve_asgari():
    V = vek(sicrama=("H1", 720, 200.0)); assert G.olay_getiri(V, 700, "H0", {"H0", "H1"})["r"] == 0
    assert G.olay_getiri(vek(20), 700, "H0", {"H0"}) is None


def test_hukum():
    z = lambda ort, t, yari=(1, 1), olay=99: {"olay": olay, "_ham": {"ort": ort, "tG": t, "yari": list(yari)}}
    assert G.hukum(z(10, 5), 40, 4.9) == "KABUL" and G.hukum(z(10, 5, (-1, 2)), 40, 4.9) == "BELİRSİZ" and G.hukum(z(-1, -1), 20, 9) == "BELİRSİZ"
    assert G.hukum(z(-1, -1), 40, 4.9) == "RED" and G.hukum(z(2, .9), 80, 3) == "RED" and G.hukum(z(10, 5, olay=29), 40, 4.9) == "BELİRSİZ"


def test_bakistan_once_getiri_basilmaz(monkeypatch, capsys):
    cagri = []
    monkeypatch.setattr(G, "olaylar", lambda bas=None, son=None, getiri=True: cagri.append(getiri) or [{"gun": "2026-12-23", "hs": "AAA", "an": "11:00"}])
    monkeypatch.setattr(sys, "argv", ["x"]); G.main(); assert cagri == [False] and "bakış 20" in capsys.readouterr().out


def test_sonradan_uretilen_olay_olmaz_ama_kontrolden_dusurur():
    s = [al("11:00", rp=1), al("11:50", rp=0)]
    assert G.alarm_sec(s, {"AAA"}) == [(710, "AAA")] and [x[0] for x in G.gorunen(s, {"AAA"})] == [660, 710]


def _gun(monkeypatch, tmp_path, alarmlar, son_dk):
    import json
    kod = sorted(G.donem_b30("2026-12-23")); (tmp_path / "2026-12-23.json").write_text(json.dumps({"sonuclar": [dict(a, hisse=kod[int(a["hisse"])]) for a in alarmlar]}), encoding="utf-8")
    fiyat = {h: {f"{m // 60:02d}:{m % 60:02d}": 100 + (i == 1 and m > 730) * 50 for m in range(600, son_dk + 1)} for i, h in enumerate(kod)}
    monkeypatch.setattr(G.K, "ARSIV", tmp_path); monkeypatch.setattr(G.A, "fiyat", lambda g, bugun=None: fiyat)
    return G.olaylar(bas="2026-12-23")


def test_kontrol_ham_alarmla_elenir(monkeypatch, tmp_path):   # 1 no'lu hisse 11:00 ve 11:50'de alarm aldı; 12:05'teki olayın kontrolüne giremez
    ol = _gun(monkeypatch, tmp_path, [al("11:00", "1"), al("11:50", "1"), al("12:05", "0")], 1090); assert [round(o["r"], 6) for o in ol if o["an"] == "12:05"] == [0]


def test_yarim_gun_olay_uretmez(monkeypatch, tmp_path):
    assert [o["an"] for o in _gun(monkeypatch, tmp_path, [al("11:00", "0"), al("12:20", "2"), al("15:00", "3")], 750)] == ["11:00"]


def test_donem_listesi_yoksa_hata():
    import pytest
    assert len(G.donem_b30("2026-12-31")) == 30
    with pytest.raises(ValueError):
        G.donem_b30("2031-01-05")


def _ileri(monkeypatch, capsys, r):
    ol = [{"gun": f"2027-{1 + i // 28:02d}-{1 + i % 28:02d}", "hs": h, "an": "11:00", "r": r(i)} for i in range(63) for h in "AB"]
    monkeypatch.setattr(G, "olaylar", lambda bas=None, son=None, getiri=True: ol); monkeypatch.setattr(sys, "argv", ["x"]); G.main(); return capsys.readouterr().out


def test_ilk_hukum_nihai(monkeypatch, capsys):   # 20 belirsiz, 40 RED; 60. bakış basılmaz
    c = _ileri(monkeypatch, capsys, lambda i: (-5 if i < 40 else 90) + i % 3); assert "bakış 20" in c and "bakış 40" in c and "RED" in c and "bakış 60" not in c


def test_alarm_tanimi_degisirse_hukum_yok(monkeypatch, capsys):
    import akd30_alarm as AL
    monkeypatch.setattr(AL, "DONUS_ILK", 0.3); c = _ileri(monkeypatch, capsys, lambda i: 50 + i % 3); assert "TANIMI DEĞİŞTİ" in c and "bakış" not in c
