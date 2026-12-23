"""olcu_d2312_gunluk: geleceği bozma, tanımlar elle, takvim günü bir kez, gömülü etki bulunur, boş veride yok, dört koşu yapay veride uçtan uca."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import olcu_d2312_gunluk as O  # noqa: E402

SS = ("AKBNK GARAN HALKB ISCTR TSKB VAKBN YKBNK ALARK DOHOL ENKAI KCHOL SAHOL DOAS FROTO TOASO PGSUS TAVHL THYAO AKSEN ASTOR CANTE CWENE ENERY ZOREN TCELL TTKOM BIMAS MGROS SASA TUPRS").split()
KR = ["AKM", "AYX", "GRM", "IYM", "MLB", "YKR", "ZRY"]


def ham(tohum=5, etki=0.0, oynak=None, beta=0.0, kop=None):
    """Yapay ham girdi: fiyat, endeks, kurum tablosu. etki: D13 olayının ertesi günü eksi getiri. beta: BofA payının aynı gün etkisi (kop günlerinde 0)."""
    r = np.random.default_rng(tohum); D = pd.bdate_range("2024-09-02", "2026-12-22"); n, H, k = len(D), len(SS), len(KR); vol = np.full(H, .018) if oynak is None else oynak
    x = r.standard_t(3, (n, H, k)) * .022; x -= x.mean(2, keepdims=True); piy = r.normal(0, .012, (n, 1)); g = piy + r.normal(0, 1, (n, H)) * vol; ciro = np.exp(r.normal(20, .3, (n, H)) + np.linspace(0, 2, H))
    b = np.full((n, 1), beta)
    if kop is not None: b[kop] = 0
    g = g + b * x[:, :, KR.index("MLB")]
    if etki:
        pay = x.max(2); tb = pd.DataFrame(pay).shift().rolling(60, min_periods=40).mean().values; E = (pay >= O.PAY) & (pay / tb >= O.KAT); g[1:][E[:-1]] -= etki
    g = np.clip(g, -.095, .095); c = 100 * np.exp(np.cumsum(np.log1p(g), 0)); o = np.vstack([np.full((1, H), 100.), c[:-1]]) * np.exp(r.normal(0, .002, (n, H))); h, l = np.maximum(o, c) * (1 + .002 + np.abs(r.normal(0, .3, (n, H))) * vol), np.minimum(o, c) * (.998 - np.abs(r.normal(0, .3, (n, H))) * vol)
    typ = (h + l + c) / 3; i, j, q = np.meshgrid(np.arange(n), np.arange(H), np.arange(k), indexing="ij")
    akd = pd.DataFrame({"tarih": D.values[i.ravel()], "hisse": np.array(SS)[j.ravel()], "kurum": np.array(KR)[q.ravel()], "net_lot": (x * (ciro / typ)[:, :, None]).ravel(), "maliyet": np.repeat(typ[:, :, None], k, 2).ravel(), "islem_tl": np.repeat((ciro * 2 / k)[:, :, None], k, 2).ravel()})
    return {"D": D, "S": SS, "o": o, "h": h, "l": l, "c": c, "xc": pd.Series(100 * np.exp(np.cumsum(piy[:, 0])), index=D), "akd": akd}


def paket(q):
    f = lambda A: pd.DataFrame(A, index=q["D"], columns=SS); a = q["akd"].assign(net_tl=q["akd"].net_lot * q["akd"].maliyet); xu = pd.DataFrame({"o": q["xc"].shift().bfill(), "c": q["xc"]})
    top, net = O.BS._net(a, q["D"], SS); return {"D": q["D"], "S": SS, **{k: f(q[k]) for k in "ohlc"}, "top": top, "net": net, "xu": xu, "xu_tam": xu}


def kur(q):
    v = O.kur(q["D"], q["S"], q["o"], q["h"], q["l"], q["c"], q["xc"], q["akd"]); v["p"] = paket(q); return v


BIL = {s: [f"{y}T15:45" for y in ("2025-02-05", "2025-05-06", "2025-08-06", "2025-11-05", "2026-02-04", "2026-05-06", "2026-08-05", "2026-11-04")] for s in SS[:15]}


def kararlar(v):
    a, b, e = O.d13_olay(v), O.d12_olay(v), O.d14_olaylar(v["p"]); E = np.zeros(v["c"].shape); np.add.at(E, (e["d"], e["h"]), e["y"] * e["b"]); q = O.d15_ic(v); R = O.rejimler(v)
    return {"d13": a["E"], "d13_alici": np.where(a["E"], a["kb"], -1), "d12": b["E"], "d12_ust": b["ust"], "d12_M": b["M"], "d12_vwap": b["EV"], "d14": E, "boy": O.boy(v), "ic": q["c"], "kopus": O.kopus(q["ic"])[0], **{k: x[0] & x[1] for k, x in R.items()}}


def test_gelecek_bozulunca_karar_ayni():
    q = ham(); g = 420; b = dict(q); r = np.random.default_rng(1)
    for k in "ohlc": b[k] = q[k].copy(); b[k][g + 1:] *= r.uniform(.93, 1.07, b[k][g + 1:].shape)
    b["xc"] = q["xc"].copy(); b["xc"].iloc[g + 1:] *= r.uniform(.9, 1.1, len(b["xc"]) - g - 1); a = q["akd"].copy(); s = (a.tarih > q["D"][g]).values
    a.loc[s, "net_lot"] *= r.uniform(-4, 4, s.sum()); a.loc[s, "islem_tl"] *= r.uniform(.2, 3, s.sum()); b["akd"] = a; x, y = kararlar(kur(q)), kararlar(kur(b))
    for k in x:
        assert np.array_equal(np.asarray(x[k])[:g + 1], np.asarray(y[k])[:g + 1], equal_nan=True), k
        assert not np.array_equal(np.asarray(x[k])[g + 1:], np.asarray(y[k])[g + 1:], equal_nan=True), k


def test_d12_maliyet_elle_ve_bolunme():
    D = pd.bdate_range("2026-03-02", periods=14); S = ["A"]; c = np.array([10.] * 10 + [10.2, 9.6, 9.5, 9.7])[:, None]; w = lambda: c.copy()
    sat = [(d, "A", k, n * (2 if i < 5 else 1) ** -1, 10. * (2 if i < 5 else 1), 1000.) for i, d in enumerate(D) for k, n in (("MLB", 100.), ("YKR", -100.))]   # ilk 5 gün bölünme öncesi: fiyat 2 kat, lot yarım
    v = O.kur(D, S, w(), w() * 1.001, w() * .999, w(), pd.Series(1., index=D), pd.DataFrame(sat, columns=["tarih", "hisse", "kurum", "net_lot", "maliyet", "islem_tl"])); o = O.d12_olay(v)
    assert o["M"][10, 0] == pytest.approx(10., rel=2e-3) and o["b"][11, 0] == 0
    assert o["ust"][10, 0] and o["E"][11, 0] and not o["E"][12, 0] and not o["ust"][12, 0]        # 10,2 ≥ M → 9,6 < M olay; ertesi gün zaten altta


def test_takvim_her_gun_bir_kez_ve_kontrol_ortalamasi():
    X = np.zeros((3, 8, 2)); X[:, 1, 0], X[:, 2, 0], X[:, :, 1] = .03, .01, .005; E = np.zeros((8, 2), bool); E[1, 0] = E[2, 0] = True; K = np.zeros((8, 2), bool); K[:, 1] = True
    d, h, f, g = O.hucre_fark(E, K, np.zeros((8, 2), int), X, np.ones(8, bool), 1, 1)
    assert len(g) == 4 and np.allclose(f, [.075, .015]) and np.allclose(g, [.025, .015, .015, .005])      # 6 pencere günü, 4 takvim günü


def test_gomulu_vurguncu_bulunur_bos_veride_yok():
    V = lambda q: {"ana": kur(q), "dis": kur(q)}; a = O.kos_d13(V(ham(etki=.012)), 60); b = O.kos_d13(V(ham()), 60)
    assert a["kesif"]["1g_hepsi"]["t_net"] > 5 and a["kesif"]["1g_hepsi"]["p"] < .03 and a["hukum"]["1g_hepsi"] == "ILERI_TEST" and 70 < a["kesif"]["1g_hepsi"]["net_bp"] < 130
    assert abs(b["kesif"]["1g_hepsi"]["t_brut"]) < 2.4 and b["hukum"]["1g_hepsi"] != "ILERI_TEST" and abs(b["kesif"]["donme"]["fark_puan"]) < 6


def test_boy_kurali_oynak_hissede_kuyrugu_keser_esit_oynaklikta_degistirmez():
    def olc(vol):
        v = kur(ham(3, oynak=vol)); i0, i1 = O.sinir(v, "2024-10-07", "2026-05-29"); e = O.islem(v, O.rastgele(v, i0, i1, np.random.default_rng(1), 6), i0, i1); n = len(v["D"])
        xE, A = O.gun_seri(e, e["b"], v["acik"], v["g1"], n); xO, _ = O.gun_seri(e, e["b"] * e["w"], v["acik"], v["g1"], n); return e, O.boy_sayi(xE, xO, e)
    e, z = olc(np.linspace(.006, .034, 30)); k = (e["b"] * e["N"]).sum() / (e["b"] * e["w"] * e["N"]).sum(); assert (e["w"] * k * e["N"]).sum() == pytest.approx(e["N"].sum())   # toplam sermaye eşit
    assert z["kuyruk_islem"][1] / z["kuyruk_islem"][0] < .85 and z["oynaklik"][1] < z["oynaklik"][0]
    z = olc(np.full(30, .018))[1]; assert .93 < z["kuyruk_islem"][1] / z["kuyruk_islem"][0] < 1.05


def test_rejim_ve_kopus():
    D = pd.bdate_range("2024-09-02", "2026-12-22"); r = np.random.default_rng(2); kop = np.zeros(len(D), bool)
    for s in r.integers(100, len(D) - 10, 12): kop[s:s + 5] = True
    v = kur(ham(4, beta=.5, kop=kop)); q = O.d15_ic(v); R = np.broadcast_to(kop[:, None], q["c"].shape); m = np.ones(len(D), bool); z = O.rejim_fark(q["c"], R, np.ones_like(R), m, 200, r)
    assert z["ic_disinda"] > .3 and abs(z["ic_icinde"]) < .12 and z["p_iki_yonlu"] < .02
    s = np.zeros(len(D)); [s.__setitem__(slice(i + 1, i + 6), -.01) for i in np.flatnonzero(kop)]; u = O.uyari_gun(kop, s + r.normal(0, .003, len(D)), m, 100, r); assert u["fark_5g_bp"] < -400 and u["t"] < -5 and u["p"] < .05


def test_uctan_uca_ve_hukum_kapilari():
    q = ham(7); V = {"ana": kur(q), "dis": kur(ham(8))}; a, b, c = O.kos_d14(V, 60, 12), O.kos_d12(V, 20), O.kos_d15(V, BIL, 60)
    assert a["hat_denetimi_K12"]["takvim_bp"] == pytest.approx(a["hat_denetimi_K12"]["motor_bp"], abs=.02) and a["hat_denetimi_K12"]["gun_seri_en_buyuk_sapma"] < 1e-9
    assert b["hukum"]["5g"] != "ILERI_TEST" and c["hukum"]["B1_piyasa"] != "ILERI_TEST" and c["kesif"]["rejim"]["bilanco_haftasi"]["n"] > 200
    iyi = {"n": 100, "net_bp": 5., "t_net": 2.5, "p": .01}; assert O.hukum(iyi, iyi, iyi) == "ILERI_TEST" and O.hukum(dict(iyi, t_net=2.3), iyi, iyi) == "BELIRSIZ"
    assert O.hukum(iyi, dict(iyi, net_bp=-1.), iyi) == "RED" and O.hukum(iyi, dict(iyi, n=20), iyi) == "BELIRSIZ" and O.hukum(iyi, iyi, dict(iyi, net_bp=-1.)) == "BELIRSIZ"
