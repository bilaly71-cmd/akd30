"""B20 fon kolu: saf fonksiyon testleri (ağ yok)."""
from __future__ import annotations

import datetime as dt
import json
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import b20_fon_kolu as b  # noqa: E402


def test_kisa_ad_turkce():
    assert b.kisa_ad("ZİRAAT PORTFÖY YÖNETİMİ A.Ş.") == "Ziraat Portföy"
    assert b.kisa_ad("İŞ PORTFÖY YÖNETİMİ A.Ş.") == "İş Portföy"
    assert b.kisa_ad("MARMARA CAPİTAL PORTFÖY YÖNETİMİ A.Ş.") == "Marmara Capital Portföy"


def test_ayristir_tablo_ve_bos():
    y = json.dumps({"row_count": 2, "table": "| hisse | t | zpy |\n| --- | --- | --- |\n| AKBNK | 24299 | -1500 |\n| SISE | 24300 |  |"})
    r = b.ayristir(y)
    assert r == [{"hisse": "AKBNK", "t": 24299.0, "zpy": -1500.0}, {"hisse": "SISE", "t": 24300.0, "zpy": None}]
    assert b.ayristir("{}") == []


def test_ay_indeksi_gidis_donus():
    for g in ("2024-11-05", "2025-12-31", "2026-01-02"):
        assert b.ix_ay(b.ay_ix(g)) == g[:7]
    assert b.ay_ix("2026-11-30") - b.ay_ix("2026-10-01") == 1


def test_beklenen_gun_tatil_dusulur():
    tam = b.beklenen_gun(b.ay_ix("2025-09-01"), set())
    assert tam == 22
    assert b.beklenen_gun(b.ay_ix("2025-09-01"), {dt.date(2025, 9, 1)}) == 21


def test_spearman_isaret_fonpayi():
    x = [1, 2, 3, 4, 5, 6, -1, -2]
    r, p, n = b.spearman(x, [v * 10 for v in x])
    assert n == 8 and r == pytest.approx(1.0) and p == 0.0
    k, m = b.isaret_uyumu([1, -1, 2, 0], [3, 1, 5, 7])
    assert m == 3 and k == pytest.approx(2 / 3)
    # aynı yönde örtüşen kısım / toplam |net|
    assert b.fon_payi([10, -5, 4], [20, 5, -4]) == pytest.approx(10 / 29)


def test_etiket_esikleri():
    iyi = {"kanit": "A", "n": 100, "r": 0.4, "p": 0.001, "isaret": 0.65, "fark": 0.3, "sira": 1}
    assert b.etiket(iyi) == "FON_KOLU"
    assert b.etiket({**iyi, "kanit": "X"}) == "YOK"            # eşlenmemiş çift asla etiket almaz
    assert b.etiket({**iyi, "n": 59}) == "ZAYIF"              # n eşiği
    assert b.etiket({**iyi, "sira": 4}) == "ZAYIF"            # kurum özgüllüğü
    assert b.etiket({**iyi, "r": 0.1, "fark": 0.05}) == "YOK"
    assert b.etiket({**iyi, "r": float("nan")}) == "YOK"


def _akd(gunler, hisse="AAA", kurumlar=("K1", "K2"), net=1):
    return pd.DataFrame([{"tarih": g.isoformat(), "hisse": hisse, "kurum": k, "net_lot": net} for g in gunler for k in kurumlar])


def test_aylik_akd_eksik_ay_ve_kapsama():
    eyl = [dt.date(2025, 9, d) for d in range(1, 31) if dt.date(2025, 9, d).weekday() < 5]   # 22 gün
    eki = [g for g in (dt.date(2025, 10, d) for d in range(1, 32)) if g.weekday() < 5][:10]    # yarım ay
    akd = pd.concat([_akd(eyl), _akd(eki), _akd(eyl[:15], hisse="BBB")])
    net, kal = b.aylik_akd(akd, set(), ["AAA", "BBB"])
    ix9, ix10 = b.ay_ix("2025-09-01"), b.ay_ix("2025-10-01")
    assert bool(kal.loc[ix9, "tam"]) and not bool(kal.loc[ix10, "tam"])
    assert ("AAA", ix9) in net.index and ("AAA", ix10) not in net.index
    assert ("BBB", ix9) not in net.index                       # hisse ayın %95'inden azında var
    assert net.loc[("AAA", ix9), "K1"] == 22


def test_aylik_akd_takvim_kucugu_alir():
    eyl = [dt.date(2025, 9, d) for d in range(1, 31) if dt.date(2025, 9, d).weekday() < 5][1:]  # 21 gün (1 Eylül tatil say)
    net, kal = b.aylik_akd(_akd(eyl), set(), ["AAA"], takvim={b.ay_ix("2025-09-01"): 21})
    assert bool(kal.iloc[0].tam)


def test_olc_kendi_kurum_plaseboya_karsi():
    rng = np.random.default_rng(3)
    idx = pd.MultiIndex.from_tuples([(f"H{i % 10}", 24300 + i // 10) for i in range(200)], names=["hisse", "ix"])
    dfon = pd.Series(rng.normal(size=200), index=idx)
    delta = pd.DataFrame({"P1": dfon})
    net = pd.DataFrame({"K1": dfon * 3 + rng.normal(size=200) * 0.5, **{f"Z{j}": rng.normal(size=200) for j in range(8)}}, index=idx)
    s = b.olc(delta, net, "P1", "K1", list(net.columns), set())
    assert s["n"] == 200 and s["r"] > 0.8 and s["sira"] == 1 and s["fark"] > 0.6
    assert {"r_ilk", "r_son"} <= set(s)
    # dışlanan hisse-aylar ölçüye girmez
    s2 = b.olc(delta, net, "P1", "K1", list(net.columns), set(idx[:50]))
    assert s2["n"] == 150


def test_sql_delta_dengeli_panel_ve_limit():
    q = b.sql_delta(24299, 24303, ["AKBNK", "SISE"], ["ZPY", "AKP"])
    assert "b.t = a.t - 1" in q and "UNION ALL" in q and "rn = 1" in q
    assert q.rstrip().endswith(f"LIMIT {b.TAVAN}")
    assert "BETWEEN 24298 AND 24303" in q
    assert "AS zpy" in q and "AS akp" in q


def test_esleme_tutarli():
    pys = [e[0] for e in b.ESLEME]
    assert len(pys) == len(set(pys))
    assert all(e[2] in ("A", "B", "X") and e[3] for e in b.ESLEME)
    assert "VKO" not in b.PYS_OLCU                             # ad benzer, grup kanıtsız → ölçüye girmez
    assert b.PENCERE * 52 < b.TAVAN                           # 52 hisse × pencere < sunucu tavanı
