"""akd30_iliski: geleceği bozma, elle hesaplanan küçük örnekler, 'beklenen' karıştırması, az gözlem, donuk hüküm. Canlı veriye dokunmaz."""
import json
import math
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import akd30_iliski as I

KUR = ["MLB", "AKM", "IYM", "GRM", "YKR", "TAC", "DZY", "FNY", "ZRY", "VKY", "YAT", "TBY", "MDS", "COL", "HLY", "GDK"]


def akis(rng, satir, s):
    """Bağımsız akış + 'alınan = satılan': rastgele dünyanın kendisi. s: kapatmadan önceki değişkenlik."""
    z = rng.normal(size=(satir, len(s))) * np.sqrt(s)
    return z - z.sum(1, keepdims=True) * (s / s.sum())


def dunya(gun=330, hisse=36, tohum=7):
    rng = np.random.default_rng(tohum); D = pd.bdate_range("2025-01-01", periods=gun); s = np.linspace(9, 1, len(KUR)) * 1e-4
    X = akis(rng, gun * hisse, s).reshape(gun, hisse, len(KUR)); T = rng.uniform(1e8, 2e8, (gun, hisse))
    xr = rng.normal(0, .015, gun); g = xr[:, None] + rng.normal(0, .02, (gun, hisse)) + 0.5 * X[:, :, 0]
    c = 100 * np.cumprod(1 + g, 0); o = np.vstack([c[:1], c[:-1]]) * (1 + rng.normal(0, .003, (gun, hisse)))
    xc = 1000 * np.cumprod(1 + xr); xo = np.r_[xc[0], xc[:-1]]; ust = 1 + np.abs(rng.normal(0, .004, gun))
    xu = pd.DataFrame({"o": xo, "h": np.maximum(xo, xc) * ust, "l": np.minimum(xo, xc) / ust, "c": xc}, index=D)
    return {"D": D, "S": [f"H{i}" for i in range(hisse)], "K": list(KUR), "X": X, "T": T, "o": o, "c": c, "xu": xu, "gun": str(D[-1].date()),
            "ciro": pd.Series(np.linspace(.12, .02, len(KUR)), index=KUR)}


def boz(d, t):
    """t. günden SONRAKİ her şeyi bozar."""
    rng = np.random.default_rng(99); b = {k: (v.copy() if hasattr(v, "copy") else v) for k, v in d.items()}; n = len(d["D"]) - t - 1
    for k in ("X", "T", "o", "c"): b[k][t + 1:] = b[k][t + 1:] * rng.uniform(.2, 5, b[k][t + 1:].shape)
    b["xu"].iloc[t + 1:] = b["xu"].iloc[t + 1:].values * rng.uniform(.5, 2, (n, 1))
    return b


# ------------------------------------------------------------------ geleceği bozma
def test_gelecek_bozulunca_benzer_gunler_ve_bantlar_ayni_kalir():
    d = dunya(); F, Y = I.ozellik_tablosu(d)
    for t in (290, 300, 315):
        Fb, Yb = I.ozellik_tablosu(boz(d, t)); a, b = I.bantlar(F, Y, t), I.bantlar(Fb, Yb, t)
        assert np.allclose(F[t], Fb[t])
        for k in ("aday", "komsu", "uzaklik", "benzer", "siradan"): assert np.allclose(a[k], b[k]), k
        assert a["aday"].max() == t - 1 and not np.allclose(Y[t], Yb[t])      # dünün sonucu bilinir; bugünün ertesi günü gerçekten bozuldu


def test_olcek_yalniz_gecmisten():
    F = np.array([[0., 0.], [1., 10.], [2., 20.], [3., 30.], [1.1, 19.], [1e6, -1e6]]); a = np.arange(4); k, u = I.komsu(F, a, 4, 2)
    s = F[:4].std(0); elle = np.sqrt((((F[:4] - F[4]) / s) ** 2).mean(1))
    assert list(k) == list(np.argsort(elle)[:2]) == [2, 1] and np.allclose(u, np.sort(elle)[:2])
    F[5] = 0; assert np.allclose(I.komsu(F, a, 4, 2)[1], u)      # gelecekteki uç değer ölçeği değiştirmez


# ------------------------------------------------------------------ elle hesap
def test_kesit_sira_elle():
    P = np.array([[1., 2, 3, 4, 5], [1, 2, 3, 4, 5], [1, 2, 3, 4, 5], [0, 0, 0, 0, 0], [1, 2, 3, np.nan, np.nan]])
    Y = np.array([[.1, .2, .3, .4, 9.], [5, 4, 3, 2, 1], [2, 1, 3, 4, 5], [1, 2, 3, 4, 5], [1, 2, 3, 4, 5]])
    r = I.kesit_sira(P, Y, 5)
    assert np.allclose(r[:3], [1, -1, 1 - 6 * 2 / (5 * 24)])      # uç getiri (9) sırayı değiştirmez; iki komşu yer değişince 0,9
    assert np.isnan(r[3]) and np.isnan(r[4])                       # hiç işlem yok ya da az hisse: 0 değil, boş


def test_hac_elle_ve_dar_olmaz():
    m, se, n = I.hac([0, 1, 2, 3], 1)      # e = -1,5 -0,5 0,5 1,5 → g0 1,25 · g1 0,3125 → v = 1,25 + 2·0,5·0,3125
    assert (m, n) == (1.5, 4) and math.isclose(se, math.sqrt(1.5625 / 3))
    x = np.tile([1., -1.], 50); assert math.isclose(I.hac(x, 5)[1], x.std() / math.sqrt(99))      # ters ardışıklık aralığı daraltamaz
    w = np.repeat(np.random.default_rng(1).normal(size=60), 5); assert I.hac(w, 10)[1] > 1.7 * w.std() / math.sqrt(300)      # üst üste binen pencere bağımsız sayılmaz


def test_getiri_tanimi_elle():
    c = np.array([[100.], [110], [121], [121], [121], [121], [242]]); o = np.array([[100.], [100], [110], [121], [121], [121], [121]]); xc = np.array([10., 10.5, 10.5, 10.5, 10.5, 10.5, 10.5])
    c2, o2 = np.hstack([c, np.full_like(c, 50)]), np.hstack([o, np.full_like(o, 50)]); bir, bes = I.getiriler(o2, c2, xc, np.ones_like(c2, bool))
    assert math.isclose(bir[1, 0], .10 - .05) and math.isclose(bes[1, 0], (242 / 110 - 1) / 2) and math.isclose(bes[1, 1], -(242 / 110 - 1) / 2)
    assert np.isnan(bes[2]).all() and np.isnan(bir[0]).all()


def test_yuzdelik_bant_ve_puan_elle():
    assert np.allclose(I.ceyrek(np.arange(1., 11), I.UC), [1.1, 2.75, 8.25, 9.9])
    b = np.array([0., 1, 3, 4]); assert math.isclose(I.bant_puani(b, 2.), (.1 * 2 + .25 * 1 + .25 * 1 + .1 * 2) / 4)
    assert math.isclose(I.bant_puani(b, 6.), (.1 * 6 + .25 * 5 + .75 * 3 + .9 * 2) / 4)
    r = I.olc(np.tile(b, (4, 1)), np.array([2., .5, 6, 3])); assert (r["icerme50"], r["icerme80"], r["genislik50"], r["genislik80"]) == (50, 75, 200, 400)
    x = np.random.default_rng(3).normal(size=(4000, 11)); q = I.ceyrek(x[:, :10], I.UC).T      # 10 günlük bant söylediği kadar içerir
    assert abs(((x[:, 10] > q[:, 1]) & (x[:, 10] < q[:, 2])).mean() - .5) < .03 and abs(((x[:, 10] > q[:, 0]) & (x[:, 10] < q[:, 3])).mean() - .8) < .03


# ------------------------------------------------------------------ beklenen (aritmetik eksi)
def test_beklenen_rastgele_dunyayi_aciklar():
    rng = np.random.default_rng(5); s = np.array([30., 12, 10, 6, 4, 3, 2, 2, 1, 1]); n, h = 400, 12
    X = akis(rng, n * h, s).reshape(n, h, len(s)); var = np.ones((n, h), bool); ix = list(range(5))
    kapali = -np.sqrt(np.outer(s, s) / np.outer(s.sum() - s, s.sum() - s))[:5, :5]; E, R = I.beklenen(X, var, ix, 20), np.corrcoef(X.reshape(-1, len(s))[:, ix].T)
    u = np.triu_indices(5, 1); assert np.abs(E - kapali)[u].max() < .02 and np.abs(R - E)[u].max() < .06
    assert kapali[0, 1] < -.3                                       # büyük iki kurum hiçbir bilgi yokken de 'zıt' görünür
    y = I.karistir(I.hazirla(X, var), range(len(s)), rng); assert np.abs(y.sum(1)).max() < 1e-9 and np.allclose(y.var(0), X.reshape(-1, len(s)).var(0), rtol=.08)      # alınan = satılan, büyüklük korunur


def test_belirgin_yalniz_gercek_cifti_bulur():
    d = dunya(gun=300); rng = np.random.default_rng(8); e = rng.normal(0, .03, d["T"].shape); d["X"][:, :, 3] -= e; d["X"][:, :, 6] += e      # GRM ile DZY gerçekten karşı karşıya
    t = I.cift_tablosu(d["X"], d["T"], list(range(8)), KUR[:8], 12)
    assert t["belirgin"] == [[3, 6]] and "GRM–DZY −" in t["ozet"] and "MLB" not in t["ozet"] and t["ozet"].count(".") == 1
    d = dunya(gun=300); t = I.cift_tablosu(d["X"], d["T"], list(range(8)), KUR[:8], 12)
    assert t["belirgin"] == [] and t["ozet"].endswith("çift yok.") and t["gercek"][0][1] < -.05


# ------------------------------------------------------------------ kurum seçimi, az gözlem, şema
def test_kurum_secimi_ve_az_gozlem():
    c = pd.Series(np.linspace(.2, .01, 16), index=KUR[::-1]); k = I.kurum_sec(c, 5); assert set(I.SABIT) <= set(k) and len(k) == 9 and k == [x for x in c.index if x in k]
    d = dunya(); d["X"][:-20, :, 5] = 0; r = I.ayna(d, ["MLB", "TAC"])
    assert r[0]["ayni"][1] > .15 and r[0]["son5"][1] < 0 < r[0]["son5"][2] and r[0]["gun"] == 329 and r[0]["gun5"] == 325
    assert r[1]["az_gozlem"] and r[1]["ayni"] is None and r[1]["gun"] == 20


def test_json_ve_donuk_hukum(tmp_path, monkeypatch):
    d = dunya(gun=430); j = I.uret(d, None, tekrar=3); m = json.dumps(j, ensure_ascii=False)
    assert len(m.encode()) < 40_000 and j["gun"] == d["gun"] and all(j[k]["not"] for k in ("ayna", "karsi", "benzer")) and "NaN" not in m
    b = j["benzer"]; assert b["ustun"] is False and b["kalibrasyon"] is None and len(b["gunler"]) == 10 and list(b["ertesi"]) == ["en_dusuk", "c25", "orta", "c75", "en_yuksek"]
    e = sorted(g["ertesi"] for g in b["gunler"]); assert (b["ertesi"]["en_dusuk"], b["ertesi"]["en_yuksek"]) == (e[0], e[-1])
    F, Y = I.ozellik_tablosu(d); s, t = I.kalibrasyon(F, Y, d["D"], 5); assert s["getiri"]["sinama1"]["n"] == 120 and s["getiri"]["sinama2"]["n"] > 20 and s["getiri"]["ustun"] is False      # gürültüde 10 gün, 250 günü yenemez
    yol = tmp_path / "SONUC_B8.json"; yol.write_text(json.dumps({"uretim": "x", "sonuc": s}), encoding="utf-8"); b = I.uret(d, I.donuk_oku(yol), tekrar=2)["benzer"]
    assert b["ustun"] is False and b["kalibrasyon"]["getiri"]["n"] == s["getiri"]["sinama1"]["n"] and "daha isabetli" not in b["not"] and "Yön söylemez" in b["not"] and not re.search(r"-0\.0+(?!\d)", m)
    monkeypatch.setattr(I, "SONUC", yol); monkeypatch.setattr(I, "veri", lambda: pytest.fail("tek koşu: sonuç varken yeniden ölçülmez")); assert I.main(["--kalibrasyon"]) == 2


def test_benzerlik_bilgi_tasiyorsa_olcum_gorur():
    """Güç denetimi: sakin ve sert iki rejimin özelliklerden okunduğu dünyada benzer günler sıradan bandı yener; yoksa 'üstün değil' hükmü ölçünün
    körlüğü olabilirdi."""
    rng = np.random.default_rng(11); n = 560; sert = rng.random(n) < .5; F = rng.normal(size=(n, 6)) + 3 * sert[:, None]; s = np.where(sert, .04, .002)
    Y = np.column_stack([s * rng.normal(size=n), s * (1 + np.abs(rng.normal(size=n)))]); Y[-1] = np.nan      # son günün ertesi günü henüz yok
    r, _ = I.kalibrasyon(F, Y, pd.bdate_range("2024-10-07", periods=n), 5)
    for ad in I.SONUC_AD: assert r[ad]["ustun"] and r[ad]["sinama1"]["rastgeleye_t"] > 2 and 35 <= r[ad]["sinama1"]["benzer"]["icerme50"] <= 65, ad


def test_yarin_yalniz_ertesi_seansin_ici():
    o = np.array([[10., 20], [11, 21], [12, 22]]); c = np.array([[10.5, 20], [12.1, 21], [12, 24.2]]); y = I.yarin(o, c, np.ones((3, 2), bool))
    assert np.allclose(y[0], [.05, -.05]) and np.allclose(y[1], [-.05, .05]) and np.isnan(y[2]).all()          # gece boşluğu (10,5 → 11) girmez
