"""olcu_d2312_takvim: geleceği bozma (dört soru), ABD ve kur gününün doğru güne bağlanması, vade günü istisnası, gömülü etki bulunur / boş veride çıkmaz."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import olcu_d2312_takvim as T_  # noqa: E402


def sahte3(etki=0.0, gun=480, n=24, tohum=3):
    r = np.random.default_rng(tohum); D = pd.bdate_range("2025-01-01", periods=gun); T = np.full((gun, n, 10, 5), np.nan); P = 100.0
    z = r.normal(0, .5, (gun, n)); s1, s2 = .006 * np.exp(z), .012 * np.exp(etki * z); a = np.abs(r.normal(0, 1, (4, gun, n))) + .05
    T[:, :, 1:9, :4] = P; T[:, :, 1:9, 4] = 1e6 * np.exp(r.normal(0, .2, (gun, n, 8))); T[:, :, 1, 4] *= np.exp(z)
    T[:, :, 1, 1], T[:, :, 1, 2] = P * np.exp(s1 * a[0]), P * np.exp(-s1 * a[1]); T[:, :, 4, 1], T[:, :, 4, 2] = P * np.exp(s2 * a[2]), P * np.exp(-s2 * a[3])
    T[:, :, 0, :4] = P * np.exp(r.normal(0, .003, (gun, n)))[..., None]; u = np.abs(r.normal(.008, .002, (2, gun)))
    return D, T, np.stack([np.zeros(gun), u[0], -u[1], np.zeros(gun)], 1), np.zeros((gun, n), bool)


# ---------------------------------------------------------------- D3
def test_d3_11den_sonrasi_bozulunca_ozellik_ayni():
    D, T, xu, k = sahte3(); g = 300; T2, xu2 = T.copy(), xu.copy()
    T2[g, :, 2:, 1] *= 1.05; T2[g, :, 2:, 2:4] *= .97; T2[g, :, 2:, 4] *= 5; T2[g + 1:, :, :, 1] *= 1.06; T2[g + 1:, :, :, 4] *= 4; xu2[g:, 1] += .03
    a, b = T_.ilk_saat(T, xu, k), T_.ilk_saat(T2, xu2, k)
    for grup in ("X", "V"):
        for ad in a[grup]:
            assert np.array_equal(a[grup][ad][:g + 1], b[grup][ad][:g + 1], equal_nan=True), ad
            assert not np.array_equal(a[grup][ad][g + 1], b[grup][ad][g + 1], equal_nan=True), ad
    assert not np.array_equal(a["y"][g], b["y"][g], equal_nan=True) and not np.array_equal(a["yv"][g], b["yv"][g], equal_nan=True)      # sonuç gerçekten bozuldu


def test_d3_kalan_hacim_ilk_saati_ve_muzayedeyi_icermez():
    D, T, xu, k = sahte3(); T2 = T.copy(); T2[100:, :, [0, 8, 9], 4] = 9e9; T2[250, :, 1, 4] *= 10      # müzayede ve 17:00 hacmi dönem dönem var/yok
    a, b = T_.ilk_saat(T, xu, k), T_.ilk_saat(T2, xu, k)
    assert np.array_equal(a["yv"], b["yv"], equal_nan=True) and np.allclose(b["x1"][250] - a["x1"][250], np.log(10)) and np.array_equal(a["x1"][:250], b["x1"][:250], equal_nan=True)


def test_d3_yarim_gun_ve_kopma_disarida():
    D, T, xu, k = sahte3(); T[200, :, 5:] = np.nan; k = T_.kopma_maske(D, [f"H{i}" for i in range(24)], [("H3", str(D[260].date()), 2.0)]); F = T_.ilk_saat(T, xu, k)
    assert np.isnan(F["y"][200:202]).all() and np.isfinite(F["y"][202]).all()      # ertesi gün de dışarıda: boşluk ölçülemez
    assert np.isnan(F["x1"][258:282, 3]).all() and np.isfinite(F["x1"][[257, 282], 3]).all() and np.isfinite(F["x1"][265, 4])


def test_d3_gomulu_etki_bulunur_bos_veride_yok():
    a, b = T_.kos3(*sahte3(etki=.6), perm=20), T_.kos3(*sahte3(etki=0.0), perm=20); f, h = a["fark"]["B0-B3"], b["fark"]["B0-B3"]
    assert f["fark"] > .003 and f["t"] > 2.4 and a["perm"]["p"] < .06 and a["kural"]["hacim_sinama"]["ust_sinif/orta"][0] > 1.15 and T_.hukum3(a)["ilk_saat"] == "ILERI_TEST"
    assert h["t"] < 2.4 and T_.hukum3(b)["ilk_saat"] != "ILERI_TEST" and a["kalan_hacim"]["V0-V1"]["log_hata_azalma_%"] < 2


# ---------------------------------------------------------------- D11
def test_abd_seansi_dogru_gune_baglanir():
    D = pd.DatetimeIndex(["2026-03-04", "2026-03-05", "2026-03-06", "2026-03-09", "2026-03-11"])                                       # 10.03 BIST kapalı
    us = pd.Series([100., 101., 103., 106., 110., 115.], index=pd.DatetimeIndex(["2026-03-03", "2026-03-04", "2026-03-05", "2026-03-06", "2026-03-09", "2026-03-10"]))
    r = T_.abd_getiri(D, us); b = lambda x, y: np.log(x / y) * 1e4
    assert np.isnan(r[0]) and np.allclose(r[1:], [b(101, 100), b(103, 101), b(106, 103), b(115, 106)])                                 # pazartesi = cuma seansı; tatil birikir
    u2 = us.copy(); u2[us.index >= "2026-03-06"] *= 3; assert np.allclose(T_.abd_getiri(D, u2)[1:3], r[1:3])                           # 06.03'ün ABD kapanışı 06.03 açılışında bilinmez
    assert not np.allclose(T_.abd_getiri(D, u2)[3], r[3])


def sahte11(etki=0.0, n=2400, tohum=1):
    r = np.random.default_rng(tohum); D = pd.bdate_range("2016-01-01", periods=n); s = r.normal(0, 100, n); bos = 20 + .2 * s + r.normal(0, 40, n)
    return pd.DataFrame({"bos": bos, "gun": r.normal(0, 120, n) - .1 * bos + etki * (s >= 100), "mfe": 50., "mae": 50., "spx": s, "tur": 2 * s, "once5": 0.}, index=D)


def test_d11_esli_kiyas_bosluk_etkisini_olaya_yazmaz():
    a, b = T_.kos11(sahte11(etki=-60), rep=200), T_.kos11(sahte11(), rep=200); f = a["SPX>=1|B_2022-26"]["fark_esli_t_p"]; h = b["SPX>=1|B_2022-26"]["fark_esli_t_p"]
    assert f[0] < -30 and f[1] < -2.4 and f[2] < .05 and T_.hukum11(a)["fren (ayni bosluktan kotu)"] == "ILERI_TEST"
    assert abs(h[1]) < 2.4 and T_.hukum11(b)["fren (ayni bosluktan kotu)"] != "ILERI_TEST"
    p = T_.pay11(sahte11(), rep=300); assert abs(p["bosluk"][0] - 20) < 4 and p["pay_%5_50_95"][0] < p["pay_%"] < p["pay_%5_50_95"][2]


# ---------------------------------------------------------------- D8
def test_d8_vade_gunu_istisna_ve_ortusmeyen_blok():
    D = pd.DatetimeIndex([g for g in pd.bdate_range("2021-07-01", "2021-12-31") if str(g.date()) != "2021-10-29"]); b = T_.bloklar(D)
    v = [str(D[j].date()) for j, no, c in b if c and no == 0]; assert v == ["2021-08-31", "2021-10-27"]                                 # 28.10 yarım gün; aralık (son ay) bitmemiş sayılır
    gun = [i for j, _, _ in b for i in range(j - 4, j + 1)]; assert len(gun) == len(set(gun)) and all(D[j].month == D[j - 4].month for j, _, _ in b)


def test_d8_payda_yalniz_gecmis():
    r = np.random.default_rng(2); D = pd.bdate_range("2015-01-01", "2016-12-30"); n = len(D); x = pd.DataFrame({"high": np.exp(r.uniform(.005, .02, n)), "low": 1.0, "close": np.exp(np.cumsum(r.normal(0, .01, n)))}, index=D)
    a = T_.tablo8(x, {"BofA": r.uniform(.1, .2, n)}); i = 10; e = D.get_loc(a.bitis[i]); y = x.copy(); y.iloc[e + 1:] *= 1.5; y.iloc[e + 1:, 0] *= 2; b = T_.tablo8(y, None)
    k = ["aralik", "getiri", "son_gun"]; onc = a.bitis <= a.bitis[i]; assert np.allclose(a.loc[onc, k], b.loc[onc, k]) and not np.allclose(a.loc[~onc, k], b.loc[~onc, k]) and a.BofA.notna().all()


# ---------------------------------------------------------------- D10
def test_d10_kur_gun_kaymasi_ve_esik_yalniz_gecmis():
    F = pd.bdate_range("2020-01-01", periods=400); c = np.full(400, 10.0); c[301:] = 11.0; D = F[F != F[350]]                           # sıçrama 300. gün içinde olur: Yahoo'da 301'in 'kapanışı' değişir
    m = T_.kur_hareketi(D, pd.Series(c, F)); assert np.isclose(m[300], np.log(1.1) * 1e4) and np.isclose(np.nansum(np.abs(m)), m[300]) and np.isnan(m[-1])
    r = np.random.default_rng(4); z = r.normal(0, 50, 900); a, ea = T_.sok_gunleri(z); z2 = z.copy(); z2[600:] = 900.0; b, eb = T_.sok_gunleri(z2)
    assert np.array_equal(a[:600], b[:600]) and np.array_equal(ea[:601], eb[:601], equal_nan=True) and np.diff(np.flatnonzero(a)).min() > 5 and not a[:250].any()


def test_d10_sonraki_bes_gun_ertesi_acilistan_baslar():
    D = pd.bdate_range("2020-01-01", periods=30); k = np.full(30, 100.0); mk = lambda c, o: pd.DataFrame({"adj": c, "close": c, "open": o}, index=D); kutu = {h: mk(k, k) for h in ("X", "Y", "Z")}
    c, o = k.copy(), k.copy(); c[10:] = 110.0; o[11:] = 110.0; c[14:] = 121.0; o[15:] = 121.0; kutu.update({h: mk(c, o) for h in ("A", "B", "C")}); ayni, son = T_.goreli(D, kutu, ["A", "B", "C"])
    assert np.isclose(ayni[10], np.log(1.1) / 2 * 1e4) and np.isclose(son[10], np.log(1.1) / 2 * 1e4) and np.isclose(son[9], np.log(1.21) / 2 * 1e4)      # şok günü (10) getirisi 'sonraki 5 gün'e girmez


def test_hukumler():
    s = lambda f, t: {"vade / diger": [f, t], "%95": [.95, 1.05], "vade / tek ay sonu": [f, 1.0]}; r = {f"aralik|{d}": s(1.02, .5) for d in ("A_2005-15", "B_2016-26", "hepsi")} | {f"getiri|{d}": s(20., 1.2) for d in ("A_2005-15", "B_2016-26", "hepsi")}
    assert T_.hukum8(r) == {"aralik": "RED", "getiri": "BELIRSIZ", "akis": "BELIRSIZ"}
    r["aralik|B_2016-26"] = s(1.2, 3.0); assert T_.hukum8(r)["aralik"] == "ILERI_TEST"
    q = {ad: {"A_2016-21": [30., 2., 40], "B_2022-26": [25., 1.5, 40], "hepsi": [28., 2.6, 80]} for ad in ("yurtdisi_ayni", "banka_ayni", "yurtdisi_5g", "banka_5g")}; assert set(T_.hukum10(q).values()) == {"ILERI_TEST"}
    q["banka_5g"]["A_2016-21"][0] = -5.; q["yurtdisi_5g"]["hepsi"] = [28., 2.6, 20]; assert T_.hukum10(q)["banka_5g"] == "RED" and T_.hukum10(q)["yurtdisi_5g"] == "BELIRSIZ"


def test_kosu_iskeleti_bos_veride_calisir_ve_hukum_vermez():
    """Tek koşudan önce bütün özet ve otopsi yolları yapay veride bir kez geçilir."""
    r = np.random.default_rng(9); D = pd.bdate_range("2004-12-01", "2026-12-22"); n = len(D); lc = np.cumsum(r.normal(0, .01, n)); u = np.abs(r.normal(.008, .003, (2, n))) + 1e-3
    x = pd.DataFrame({"open": np.exp(lc), "high": np.exp(lc + u[0]), "low": np.exp(lc - u[1]), "close": np.exp(lc)}, index=D); a = np.where(np.asarray(D >= "2024-10-07"), r.uniform(.1, .2, n), np.nan)
    s8 = T_.kos8(T_.tablo8(x, {"alti_kurum": a, "BofA": a}), rep=200); h8 = T_.hukum8(s8); assert h8["aralik"] != "ILERI_TEST" and s8["alti_kurum|hepsi"]["n"][0] == 12 and s8["aralik|A_2005-15"]["n"][0] == 66
    D10 = D[D >= "2014-06-01"]; m = r.normal(0, 60, len(D10)); seri = {ad: r.normal(0, 100, len(D10)) for ad in ("yurtdisi_ayni", "banka_ayni", "yurtdisi_5g", "banka_5g")}; s10, ol = T_.kos10(D10, m, seri)
    assert "ILERI_TEST" not in T_.hukum10(s10).values() and s10["banka_5g"]["hepsi"][2] == ol.sum() > 60
    t = sahte11(); sa = pd.DataFrame({"ilk": 1.0, "sonra": t.gun}, index=t.index); o = T_.otopsi11(t, sa); assert len(o["en_kotu"]) == 5 and o["11:00→kapanis"][2] == o["yil"]["2022"][2] + sum(v[2] for y, v in o["yil"].items() if y != "2022")
    P = pd.DataFrame(np.exp(np.cumsum(r.normal(0, .01, (len(t), 52)), 0)), index=t.index); h = T_.hisse11({"o": P * np.exp(r.normal(0, .002, P.shape)), "c": P}, t); assert h["olay"][2] > 100 and abs(h["fark_t"][1]) < 3
