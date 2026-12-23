"""olcu_d2312_olay: geleceği bozma, açıklama saati ve yarım gün, örtüşme, küme t'si, gömülü etki, endeks pencereleri, kişisel metin sızmaz."""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import olcu_d2312_olay as O  # noqa: E402

GUN = pd.DatetimeIndex(["2026-10-26", "2026-10-27", "2026-10-28", "2026-10-30", "2026-11-02"])      # 28.10 yarım gün, 29.10 tatil


def sahte(gun=170, n=30, tohum=7):
    r = np.random.default_rng(tohum); D = pd.bdate_range("2026-01-05", periods=gun); S = [f"H{i:02d}" for i in range(n)]; T = lambda X: pd.DataFrame(X, index=D, columns=S)
    C = 100 * np.exp(np.cumsum(r.normal(0, .015, (gun, n)), 0)); A = C * np.exp(r.normal(0, .004, (gun, n)))
    x = pd.DataFrame({"o": 100.0, "c": 100 * np.exp(np.cumsum(r.normal(0, .01, gun)))}, index=D)
    return {"D": D, "S": S, "o": T(A), "c": T(C), "h": T(np.maximum(C, A) * 1.003), "l": T(np.minimum(C, A) * .997), "top": T(np.full((gun, n), 1e8)),
            "net": {k: T(r.normal(0, 4e6, (gun, n))) for k in ("MLB", "AKM", "IYM", "GRM", "AYX")}, "xu": x, "xu_tam": x}


def boz(p, i):
    q = {**p, "net": {k: v.copy() for k, v in p["net"].items()}}; x = p["xu"].copy(); x.iloc[i + 1:] *= .8; q["xu"] = q["xu_tam"] = x
    for k in ("o", "h", "l", "c", "top"): q[k] = p[k].copy(); q[k].iloc[i + 1:] *= np.random.default_rng(len(k) + ord(k[0])).uniform(.996, 1.004, q[k].iloc[i + 1:].shape)
    for k in q["net"]: q["net"][k].iloc[i + 1:] *= -3
    return q


def test_gelecek_bozulunca_fren_ayni():
    p, i = sahte(), 120; a, b = O.frenler(p), O.frenler(boz(p, i))
    for k in O.FREN:
        assert a[0][k][:i + 1].any(), k
        assert np.array_equal(a[0][k][:i + 1], b[0][k][:i + 1]), k
        assert not np.array_equal(a[0][k][i + 1:], b[0][k][i + 1:]), k


def test_gelecek_bozulunca_bilanco_karari_ayni():
    p = sahte(); D = p["D"]; T = {(f"H{h:02d}", "2026Q1"): D[119] + pd.Timedelta(hours=19) for h in range(12)}
    a, b = (pd.DataFrame(O.olay_tablosu(q, "ana", T)[0]) for q in (p, boz(p, 120)))
    assert len(a) == 12 and (a.gun == str(D[120])[:10]).all()
    for k in ("tepki", "pay", "kosu"): assert np.array_equal(a[k], b[k]), k
    for k in ("f1", "f5", "f10"): assert not np.allclose(a[k], b[k]), k


def test_aciklama_saati_ve_yarim_gun():
    t = lambda s: O.tepki_seansi(s, GUN)
    assert [t("2026-10-27 07:30"), t("2026-10-27 17:59"), t("2026-10-27 18:00")] == [1, 1, 2]
    assert [t("2026-10-28 11:00"), t("2026-10-28 13:16"), t("2026-10-29 10:00"), t("2026-10-31 12:00"), t("2026-11-02 18:05")] == [2, 3, 3, 4, None]
    k = lambda s: O.son_kapanis(s, GUN)
    assert [k("2026-10-26 09:30"), k("2026-10-27 10:00"), k("2026-10-27 18:05"), k("2026-10-27 21:30"), k("2026-10-28 13:00"), k("2026-10-29 10:00"), k("2026-11-01 21:30")] == [-1, 0, 0, 1, 2, 2, 3]


def test_ortusme():
    x = lambda k, d, c: {"kod": k, "dolum": d, "cikis": c, "karar": d}
    L = [x("A", "2026-11-02 11:00", "2026-11-05 10:00"), x("A", "2026-11-04 10:30", "2026-11-06 10:00"), x("A", "2026-11-05 10:05", None), x("A", "2026-11-20 10:00", None), x("B", "2026-11-04 10:30", None)]
    assert [(q["kod"], q["dolum"][8:10]) for q in O.ortusmesiz(L)] == [("A", "02"), ("B", "04"), ("A", "05")]


def test_kume_t_elle_ve_gomulu_etki():
    y, d = np.array([1., 3, 2, 4]), np.array([True, True, False, False]); f, t = O.fark_t(y, d, [0, 1, 2, 3])
    assert np.isclose(f, -1) and np.isclose(t, -1 / np.sqrt(4 * .25 * 4 / 3))                        # her gözlemin etkisi ±0,5 → Σ² = 1
    assert np.isnan(O.fark_t(y, d, [5, 5, 5, 5])[1])                                                  # tek küme: t tanımsız
    r = np.random.default_rng(3); n = 400; s, b = r.choice([-1, 1], n), r.choice([-1, 1], n)
    E = pd.DataFrame({"tepki": .03 * s, "pay": .05 * b, "gun": r.integers(0, 80, n), "ceyrek": r.integers(0, 8, n)}); g = r.normal(0, .03, n)
    a, z = O.d7_kiyas(E.assign(f5=.02 * s * (b == s) + g), perm=300), O.d7_kiyas(E.assign(f5=g), perm=300)
    assert a["t_gun"] > 2.4 and a["p"] < .02 and a["fark_bp"] > 100 and abs(z["t_gun"]) < 2.4 and z["p"] > .02
    assert O.d7_hukum(a, {"fark_bp": 5}, {"fark_bp": 5}) in ("ILERI_TEST", "BELIRSIZ") and O.d7_hukum(a, {"fark_bp": -5}, {"fark_bp": -1}) == "RED" and O.d7_hukum({"n": [40, 9]}, {}, {}) == "BELIRSIZ (n)"


def test_setup_metni_sizmaz_ve_etiket_karar_anindan(tmp_path):
    s = {"tarih": "2026-05-15", "kod": "H03", "yon": "long", "giris": 100., "stop": 98., "hedef1": 104., "hedef2": 106., "tf": "1D", "rr": 2., "kosul": "GIZLI", "neden": "GIZLI", "ders": "GIZLI",
         "sonuc": {"durum": "stop", "tarih": "2026-05-18", "R": -1., "dolum": {"saat": "2026-05-15 11:00", "fiyat": 100.}, "cikis": {"saat": "2026-05-18 10:30"}, "MFE_R": .2, "MAE_R": 1., "not": "GIZLI"}}
    yol = tmp_path / "s.jsonl"; yol.write_text(json.dumps(s) + "\n", encoding="utf-8"); L = O.setup_oku(yol); assert "GIZLI" not in json.dumps(L) and np.isclose(L[0]["Rnet"], -1.05)
    p = sahte(); F, var, t, a = O.frenler(p); D = p["D"]; i = D.get_loc("2026-05-14"); F = {k: np.zeros_like(v) for k, v in F.items()}; F["L2"][i, 3] = True; F["K12"][i + 1, 3] = True
    x = O.etiketle(L, {"ana": {"D": D, "S": p["S"], "F": F, "var": var}})[0]
    assert x["i"] == i and x["fren"] == ["L2"] and x["fren_dolum"] == ["L2"]                         # aynı günün freni karar anında bilinmez
    y = lambda k, R: {"kod": k, "tarih": k, "Rnet": R, "MFE": 1., "MAE": 1., "durum": "stop"}
    b = O.d6_kiyas([{**y(f"a{q}", -1.), "fren": ["L2"]} for q in range(5)] + [{**y(f"b{q}", 1. + q / 9), "fren": []} for q in range(5)], perm=200)
    assert b["fark"]["R"] > 2 and O.d6_hukum(b, b) == "BELIRSIZ (n)"


def test_endeks_pencereleri_elle():
    D = pd.bdate_range("2026-03-02", periods=60); X = [f"X{i}" for i in range(8)]; C = pd.DataFrame(100., index=D, columns=[*X, "G"]); A = C.copy()
    C.iloc[30:, 8] = 110.; A.iloc[31:, 8] = 111.; C.iloc[31:40, 8] = 116.55; C.iloc[40:, 8] = 105.45     # duyuru günü kapanışı 110 · ertesi açılış 111 · yürürlük öncesi kapanış 116,55
    net = {"BofA": pd.DataFrame(2., index=D, columns=C.columns)}; top = pd.DataFrame(100., index=D, columns=C.columns)
    z = O.d9_olc(A, C, X, net, top, [{"donem": "q", "kod": "G", "yon": "giren", "duyuru": f"{str(D[30])[:10]} 19:00", "yururluk": str(D[40])[:10]}])[0]
    assert np.allclose([z["once20"], z["bosluk"], z["ara"], z["sonra5"]], [.10, 111 / 110 - 1, .05, 105.45 / 111 - 1]) and z["seans"] == 9 and np.isclose(z["BofA_ara"], .02) and z["acik"] == 0
    C2, A2 = C.copy(), A.copy(); C2.iloc[31:] *= 1.3; A2.iloc[31:] *= .7                                    # duyurudan sonrası bozuk → önceki koşu aynı
    assert O.d9_olc(A2, C2, X, net, top, [{"donem": "q", "kod": "G", "yon": "giren", "duyuru": f"{str(D[30])[:10]} 19:00", "yururluk": str(D[40])[:10]}])[0]["once20"] == z["once20"]


def test_destekli_tanimi():
    E = pd.DataFrame({"tepki": [.02, .02, .02, -.02, .005], "pay": [.03, -.03, .01, -.03, .05], "f5": [.01, .02, .03, .04, .05], "gun": list("abcde"), "ceyrek": list("aabbb")})
    g, y, d = O.d7_sec(E); assert list(d) == [True, False, False, True] and np.allclose(y, [.01, .02, .03, -.04])
    assert len(O.d7_sec(E, kati=True)[0]) == 3 and O.d7_hucre(E)["tepki+ BofA al"] == {"n": 1}


def test_tepki_gunu_tek_tanim():
    """firsat_gunluk ile aynı kapanış bilgisi: 23.12'ye kadar o dosya yarım günü 18:00'e kadar açık sayıyordu."""
    import akd30_viop as V
    import firsat_gunluk as fg
    assert O.kapanis_dk is V.kapanis_dk
    for g in ("2026-10-27", "2026-10-28", "2026-10-29", "2026-10-31", "2026-11-02"):
        for dk in range(0, 1440, 10):
            z = pd.Timestamp(g) + pd.Timedelta(minutes=dk); i = O.tepki_seansi(z, GUN)
            assert fg.tepki_gunu(z, GUN) == (None if i is None else GUN[i]), z
