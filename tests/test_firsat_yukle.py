"""firsat_dakika.gun_yukle: bellekten okuma soğuk okumayla aynı; değişen dakika dosyası yeniden okunur; yeni gün eskisini atar."""
import json
import os
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import firsat_dakika as F  # noqa: E402


def _gun(kok, g, n=120):
    for a in ("seri", "seri_hacim"):
        (kok / g / a).mkdir(parents=True)
    f = {}
    for i in range(n):
        s = f"{10 + i // 60:02d}{i % 60:02d}"
        f[s[:2] + ":" + s[2:]] = 10 + i / 100
        sat = [["MLB", 5, 1000 * i]] + ([["AKM", 1, -50 * i]] if i % 3 else [])   # AKM üç dakikada bir listeden düşer
        (kok / g / "seri" / f"{s}.json").write_text(json.dumps({"AAA": sat}))
        (kok / g / "seri_hacim" / f"{s}.json").write_text(json.dumps({"AAA": 1e6 * i}))
    (kok / g / "fiyat_1dk.json").write_text(json.dumps({"f": {"AAA": f}}))


def test_bellek_ve_yenileme(tmp_path, monkeypatch):
    monkeypatch.setattr(F, "KOK", tmp_path)
    for g in ("2026-01-05", "2026-01-06"):
        _gun(tmp_path, g)
    T, a = F.gun_yukle("2026-01-05")
    _, b = F.gun_yukle("2026-01-05")
    for q in ("MLB", "AKM"):
        assert np.array_equal(a["AAA"]["net"][q], b["AAA"]["net"][q], equal_nan=True)
    assert np.isnan(a["AAA"]["net"]["AKM"][0]) and a["AAA"]["net"]["AKM"][3] == -100 and a["AAA"]["net"]["MLB"][-1] == 119000
    p = tmp_path / "2026-01-05/seri/1159.json"
    p.write_text(json.dumps({"AAA": [["MLB", 5, 7777777]]})); os.utime(p, ns=(1, 1))
    assert F.gun_yukle("2026-01-05")[1]["AAA"]["net"]["MLB"][-1] == 7777777
    F.gun_yukle("2026-01-06")
    assert F._GUN["g"] == "2026-01-06" and len(F._GUN["d"]) == 240


def test_kaydirici_np_roll_ile_ayni():
    import numpy as np
    x = np.random.default_rng(1).normal(size=60)
    grup = [[0, 3, 6, 9, 12], [1, 4, 7], [2, 5, 8, 11, 14, 17, 20], list(range(30, 60))]     # üçlü grup yerinde kalır
    k = F.Kaydirici(grup)
    kay = [2, 5, 11]
    bek = x.copy()
    for ix, s in zip([g for g in grup if len(g) > 3], kay):
        bek[ix] = np.roll(x[ix], s)
    assert np.array_equal(k(x, kay), bek)
    y = k(x)
    assert np.array_equal(y[[1, 4, 7]], x[[1, 4, 7]]) and sorted(y) == sorted(x) and not np.array_equal(y, x)


def test_gun_onbellegi_ham_degisince_yenilenir(tmp_path, monkeypatch):
    monkeypatch.setattr(F, "KOK", tmp_path / "anlik")
    monkeypatch.setattr(F, "ONB", tmp_path / "onb")
    monkeypatch.setattr(F, "gunler", lambda: ["2026-01-05"])
    d = tmp_path / "anlik/2026-01-05/seri"
    d.mkdir(parents=True)
    (d / "1000.json").write_text("{}", encoding="utf-8")
    sayac = []
    monkeypatch.setattr(F, "gun_satir", lambda g: sayac.append(g) or [{"gun": g, "gp": float("nan"), "r30": 0.1 + 0.2}])
    a, b = F.topla(), F.topla()
    assert len(sayac) == 1 and a[0]["r30"] == b[0]["r30"] == 0.1 + 0.2
    (d / "1001.json").write_text("{}", encoding="utf-8")
    F.topla()
    assert len(sayac) == 2
