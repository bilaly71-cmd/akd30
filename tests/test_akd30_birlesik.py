"""akd30_birlesik: dakikadan günlük mum, eksik gün ekleme, kayıt bir kez ve sonuçtan önce, ortalama 20 günden önce yok, karttaki birleşim gizli."""
import datetime as dt
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar")); sys.path.insert(0, str(Path(__file__).resolve().parent))
import akd30_birlesik as A  # noqa: E402
import birlesik_sinama as B  # noqa: E402
from test_birlesik_sinama import sahte  # noqa: E402


def dakika(h, o, hi, lo, c, son="18:10"):
    return {"ohl": {h: {"09:56": [o, o, o], "12:00": [o, hi, lo], son: [c, c, c]}}, "f": {h: {"09:56": o, "12:00": lo, son: c}}}


def test_gun_mumu_ve_yarim_gun():
    assert A.gun_mumu(dakika("AAA", 10, 12, 9, 11), "AAA") == {"o": 10, "h": 12, "l": 9, "c": 11}
    assert A.gun_mumu(dakika("AAA", 10, 12, 9, 11, son="14:00"), "AAA") is None     # seans ortası dosyası gün sayılmaz
    assert A.gun_mumu(dakika("AAA", 10, 12, 9, 11), "BBB") is None


def test_gun_ekle(tmp_path):
    for g, d in (("2026-12-21", dakika("AAA", 10, 12, 9, 11)), ("2026-12-22", dakika("AAA", 11, 12, 10, 12)), ("2026-12-23", dakika("AAA", 24, 25, 23, 24))):
        (tmp_path / g).mkdir(); (tmp_path / g / "fiyat_1dk.json").write_text(json.dumps(d), encoding="utf8")
    ix = pd.DatetimeIndex(["2026-12-18", "2026-12-21"]); x = pd.DataFrame({"o": [9.0, 10], "h": [10, 11.0], "l": [9, 9.5], "c": [10.0, 10.5]}, index=ix)
    X = pd.DataFrame({"o": [1.0], "c": [1.0]}, index=pd.DatetimeIndex(["2026-12-23"]))
    G, _ = A.gun_ekle({"AAA": x}, X, "2026-12-23", tmp_path); y = G["AAA"]
    assert [str(d)[:10] for d in y.index] == ["2026-12-18", "2026-12-21", "2026-12-22"]     # 23.12 iki katı: bedelsiz şüphesi, eklenmez
    assert y.c.tolist() == [10, 11, 12] and x.c.tolist() == [10.0, 10.5]                       # yarım kalan son gün düzelir, girdi değişmez


def test_kayit_bir_kez_ve_gec_damgasi(tmp_path):
    y = tmp_path / "k.jsonl"; an = dt.datetime(2026, 12, 23, 20, 50)
    assert A.kaydet("2026-12-23", {"K12": [["AAA", 1]]}, {}, {}, y, an) and not A.kaydet("2026-12-23", {"K12": []}, {}, {}, y, an)
    assert A.kaydet("2026-12-24", {}, {}, {}, y, dt.datetime(2026, 12, 25, 11, 0))
    k = A.kayit_oku(y); assert k[0]["olay"] == {"K12": [["AAA", 1]]} and "gec" not in k[0] and k[1]["gec"] == 1


def dunya():
    p = sahte(); t, a = B.teknik(p), B.akis(p); cf = B.ciftler(p["S"], t); K = B.kosullar(p, t, a, cf)
    kay = [{"gun": str(p["D"][i])[:10], "olay": A.eslesme(p, K, cf, i)} for i in range(150, 300)]
    return p, t, a, cf, K, kay


def test_puan_sinamayla_ayni_ve_kart_gizli():
    p, t, a, cf, K, kay = dunya(); G = B.getiri(p, a["var"])
    for kod in ("K11", "K12", "K14"):
        _, yon, N = B.AD[kod]; T, Ak, _ = K[kod]; M = np.zeros_like(T); M[150:300] = (T & Ak)[150:300]
        z = B.olay_ozet(B.olay_sec(M, N), yon, G, N, 150, 300, cf if kod == "K14" else None, p["S"])
        L = [x["r"] for x in A.olay_getirileri(p, G, kay, kod) if x["r"] is not None]
        assert len(L) == z["n"] and abs(np.mean(L) * 1e4 - (z["net_bp"] + (10 if yon < 0 else 0))) < .11, kod     # SAT = kaçınma: maliyetsiz
    c = A.canli_karne(p, kay)
    assert c["K11"]["gun"] >= 20 and "ort_bp" in c["K11"] and "ort_bp" not in c["K12"] and "ort_bp" not in c["K02"]
    az = A.canli_karne(p, kay[:12]); assert all("ort_bp" not in v for v in az.values())
    assert A.canli_karne(p, [dict(k, gec=1) for k in kay])["K11"]["n"] == 0


def test_uret_eksik_gunu_reddeder(tmp_path):
    p = sahte(); p["xu_tam"] = p["xu"]; g = str(p["D"][-1])[:10]; y = tmp_path / "k.jsonl"
    d = A.uret(g, p, y, yaz=True, simdi=dt.datetime.fromisoformat(g) + dt.timedelta(hours=21))
    assert d["gun"] == g and len(d["h"]) == len(p["S"]) and len(A.kayit_oku(y)) == 1 and set(d["aday"]) >= set(A.ADAY)
    fikir = {k for k, z in d["aday"].items() if "sart" in z}; assert set(d["aday"]) - fikir == set(A.ADAY)      # kartı açık fikirler (fikir_sina) aynı şemayla eklenir, kayda girmez
    assert {e[0] for h in d["h"].values() for e in h.get("a", [])} - fikir == set(A.kayit_oku(y)[0]["olay"])
    q = dict(p, top=p["top"].copy()); q["top"].iloc[-1, :20] = np.nan
    with pytest.raises(ValueError, match="eksik"): A.uret(g, q, y, yaz=True)
    with pytest.raises(ValueError, match="yok"): A.uret("2030-01-01", p, y)


def test_ekran_eki():
    p = sahte(); S = list(p["S"][:30]); g = str(p["D"][-1])[:10]; an = "2026-02-02T15:25"
    C = [f"{y}Q{q}" for y in (2024, 2025, 2026) for q in (1, 2, 3, 4)]
    T = {S[0]: [an] * 11 + [None], S[1]: [an] * 3 + [None] * 9, S[2]: [None] * 12, S[3]: [an] * 7 + ["2026-02-02T21:30", an, an, an, None]}
    d = A.ekran_eki(p, g, S, (C, T)); x = d["gecmis20"]
    assert x["g"][-1] == g and len(x["g"]) == len(x["MLB"]) == len(x["AKM"]) == 21
    assert abs(x["MLB"][-1] - p["net"]["MLB"][S].iloc[-1].sum() / 1e6) < .06
    assert d["bl"] == {S[0]: ["4Ç26", "2026-02-02"], S[3]: ["4Ç26", "2026-02-03"]}      # UTC 21:30 = ertesi gün; geçen yılı bilinmeyen ve hiç kaydı olmayan yazılmaz
    q = dict(p, top=p["top"].copy()); q["top"].loc[q["D"][-3], S[:5]] = np.nan
    assert str(p["D"][-3])[:10] not in A.ekran_eki(q, g, S, (C, T))["gecmis20"]["g"]      # eksik gün toplam sayılmaz


def test_ekran_sektoru_her_donemde_dolu():
    import evren
    ad = {h: k for k, v in A.EKRAN_SEKTOR.items() for h in v.split()}
    for _, _, _, L in evren.DONEMLER:
        assert sum(h not in ad for h in L) <= 5, [h for h in L if h not in ad]
