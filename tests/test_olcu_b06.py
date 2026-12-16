"""17.12.2026: B06 puanlayıcı (araclar/olcu_b06.py) kart AKD30-B06-YENIOYUNCU-1712 tanımına birebir; YALNIZ sentetik veri."""
import csv
import hashlib
import json
import math
import sys
from datetime import date, timedelta
from pathlib import Path

import numpy as np

ARACLAR = Path(__file__).resolve().parents[1] / "araclar"
sys.path.insert(0, str(ARACLAR))

import karne_olcu as ko  # noqa: E402
import olcu_b06 as B  # noqa: E402
import olcu_b15  # noqa: E402

KART = json.load(open(B.KART, encoding="utf-8"))
EV = ("AEFES", "AKBNK", "ASELS", "ASTOR", "BIMAS", "EKGYO", "ENKAI", "EREGL")
BAZ = [("K1", 500.0, None), ("K2", 400.0, None), ("K3", 300.0, None), ("K4", 200.0, None), ("K5", 100.0, None),
       ("S", -1500.0, None)]


def takvim_yap(n=80, bas=date(2025, 1, 6)):
    out, d = [], bas
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


def akd_yap(tk, ev=EV, eks=()):
    return {(d, h): list(BAZ) for d in tk for h in ev if (d, h) not in set(eks)}


def ekle(akd, d, h, kod, net):
    akd[(d, h)] = akd[(d, h)] + [(kod, float(net), None)]


def mum_yap(tk, ev=EV):
    hs = {h: {d: (100.0, 101.0, 99.0, 100.0, 1e9) for d in tk} for h in ev}
    xu = {d: (1000.0, 1001.0, 999.0, 1000.0, 0.0) for d in tk}
    return hs, xu


def kos(akd, tk, hs, xu, i, j=None, hak=None, **kw):
    Y = B.akd_yapisi(akd, EV)
    a = dict(bas=tk[i], bit=tk[j if j is not None else i], arife=set(), endeks=set(), son=tk[-1], fiyat=True, getiri=True, evren=EV)
    a.update(kw)
    return B.kayitlar(Y, {}, hs, xu, tk, hak or {}, **a)


def kayit(kay, h):
    return [o for o in kay if o["h"] == h]


# ---------------------------------------------------------------- kart sabitleri
def test_kart_sabitleri_birebir():
    assert B.KAPI == KART["kapi_t"] == KART["kapi"]["t_min"] == 2.884
    assert B.AILE_N == KART["aile_deneme"] == 64
    assert B.EVREN == olcu_b15.EVREN and len(B.EVREN) == 30
    assert "gecikme 4" in KART["birim"] and B.NW_GECIKME == 4 and "nw_t(D, 4)" in KART["birim"]
    assert f"T {B.G_BAS} → {B.G_BIT}" in KART["olay_tanimi"]["pencere"] and B.FIYAT_SON in KART["olay_tanimi"]["pencere"]
    assert "önceki 60 günün HEPSİNDE" in KART["olay_tanimi"]["uygunluk"] and B.GERI == 60
    assert "sırası ≤ 3" in KART["olay_tanimi"]["bayrak"] and B.BAYRAK_SIRA == 3 and "İlk 5 = sıra ≤ 5" in KART["olay_tanimi"]["sira"]
    har = " ".join(KART["haric"])
    assert "%10,5" in har and B.HAK_ESIK == 0.105
    assert "en az 1 bayraklı ve en az 5 kontrol" in har and (B.GUN_MIN_B, B.GUN_MIN_K) == (1, 5)
    ar = [h for h in KART["haric"] if h.startswith("arife")][0]
    en = [h for h in KART["haric"] if h.startswith("endeks")][0]
    assert all(t in ar for t in B.ARIFE_G) and len(B.ARIFE_G) == 5
    assert all(t in en for t in B.ENDEKS_G) and len(B.ENDEKS_G) == 8
    assert B.HARIC_T == {KART["haric"][0]}
    ik = KART["kapi"]["ikincil"]
    assert "10.000 tekrar, tohum 1712" in ik and (B.PERM_N, B.PERM_TOHUM) == (10_000, 1712)
    assert "≥ %10" in ik and "≥ %50" in ik and (B.PAY_BUYUK, B.PAY_BLOK) == (0.10, 0.50)
    assert "K(T+10), NW 9" in ik and (B.UFUK_UZUN, B.NW_UZUN) == (10, 9)
    assert "olaylı gün ≥ 20 ve bayraklı hisse-gün ≥ 30" in KART["kapi"]["asgari"] and (B.ASGARI_GUN, B.ASGARI_BAYRAK) == (20, 30)
    assert str(B.REF).replace("\\", "/") == KART["olay_referansi"]["dosya"]
    assert set(KART["veri_muhru"]) >= {"akd_geri_2511.csv", "akd_json_manifest"}


# ---------------------------------------------------------------- uygunluk + yeni oyuncu
def test_uygunluk_60_gunun_hepsi_ve_cal():
    tk = takvim_yap(70)
    akd = akd_yap(tk)
    Y = B.akd_yapisi(akd, EV)
    assert B.hisse_gun(Y, "AEFES", tk[60])["durum"] == "K"            # 60 günün hepsi var → uygun
    assert B.hisse_gun(Y, "AEFES", tk[59])["durum"] == "isinma"       # 59 geçmiş gün
    akd2 = akd_yap(tk, eks=[(tk[30], "AEFES")])                       # tek eksik gün (CAL'da var: diğer hisseler)
    Y2 = B.akd_yapisi(akd2, EV)
    assert tk[30] in Y2["ci"]
    assert B.hisse_gun(Y2, "AEFES", tk[60])["durum"] == "bosluk"
    assert B.hisse_gun(Y2, "AEFES", tk[30])["durum"] == "akd_yok"
    assert B.hisse_gun(Y2, "AKBNK", tk[60])["durum"] == "K"
    akd3 = akd_yap(tk, eks=[(tk[0], "AEFES")])                        # veri 1. günden başlıyor
    Y3 = B.akd_yapisi(akd3, EV)
    assert B.hisse_gun(Y3, "AEFES", tk[60])["durum"] == "isinma"
    assert B.hisse_gun(Y3, "AEFES", tk[61])["durum"] == "K"           # pencere tk[1..60]


def test_yeni_oyuncu_60_gun_siniri():
    tk = takvim_yap(70)
    a = akd_yap(tk)
    ekle(a, tk[0], "AEFES", "ZZ", 450)
    ekle(a, tk[60], "AEFES", "ZZ", 450)
    x = B.hisse_gun(B.akd_yapisi(a, EV), "AEFES", tk[60])             # tk[0] = T−60: pencerede → yeni değil
    assert x["durum"] == "K" and x["yeni"] == []
    b = akd_yap(tk)
    ekle(b, tk[0], "AEFES", "ZZ", 450)
    ekle(b, tk[61], "AEFES", "ZZ", 450)
    x = B.hisse_gun(B.akd_yapisi(b, EV), "AEFES", tk[61])             # tk[0] = T−61: pencere dışı → yeni
    assert x["durum"] == "B" and [(y["kurum"], y["sira"]) for y in x["yeni"]] == [("ZZ", 2)]
    c = akd_yap(tk)
    ekle(c, tk[10], "AEFES", "ZZ", 50)                                 # geçmişte alıcı ama ilk 5 dışı (sıra 6) → yeni sayılır
    ekle(c, tk[60], "AEFES", "ZZ", 450)
    assert B.hisse_gun(B.akd_yapisi(c, EV), "AEFES", tk[60])["durum"] == "B"


def test_sira_esitligi_alfabetik_ve_bayrak_4_5():
    tk = takvim_yap(70)
    a = akd_yap(tk)
    ekle(a, tk[60], "AEFES", "AAA", 300)                               # K3 ile eşit: AAA < K3 → sıra 3 → bayraklı
    x = B.hisse_gun(B.akd_yapisi(a, EV), "AEFES", tk[60])
    assert x["durum"] == "B" and x["yeni"][0]["sira"] == 3
    b = akd_yap(tk)
    ekle(b, tk[60], "AEFES", "ZZZ", 300)                               # K3 < ZZZ → sıra 4 → ne bayraklı ne kontrol
    x = B.hisse_gun(B.akd_yapisi(b, EV), "AEFES", tk[60])
    assert x["durum"] == "A" and x["yeni"][0]["sira"] == 4
    c = akd_yap(tk)
    ekle(c, tk[60], "AEFES", "YY", 150)                                # sıra 5
    hs, xu = mum_yap(tk)
    kay, aday, el, once_B = kos(c, tk, hs, xu, 60)
    o = kayit(kay, "AEFES")[0]
    assert o["kol"] == "A" and aday == [] and not once_B
    s = B.gun_esli(kay, B.KOL_B, B.KOL_K)
    assert s == []                                                     # bayraklı yok → olaylı gün değil
    s2 = B.gun_esli(kay, lambda o: o["kol"] in ("B", "A"), B.KOL_K)    # ikincil 2: sıra 4-5 bayraklı
    assert s2[0]["na"] == 1 and s2[0]["nb"] == 7


def test_kontrol_tanimi_ve_hisse_esit():
    tk = takvim_yap(70)
    a = akd_yap(tk, eks=[(tk[20], "EREGL")])                           # EREGL boşluklu → ne bayraklı ne kontrol
    ekle(a, tk[60], "AEFES", "N1", 450)
    ekle(a, tk[60], "AEFES", "N2", 420)                                # aynı hisse iki yeni kurum (sıra 2, 3) → hisse bir kez
    ekle(a, tk[60], "AKBNK", "N3", 150)                                # sıra 5 → kontrol değil
    hs, xu = mum_yap(tk)
    hs["AEFES"][tk[65]] = (100.0, 101.0, 99.0, 103.0, 1e9)             # bayraklı r = +300
    kay, aday, el, once_B = kos(a, tk, hs, xu, 60)
    kol = {o["h"]: o["kol"] for o in kay}
    assert kol == {"AEFES": "B", "AKBNK": "A", "ASELS": "K", "ASTOR": "K", "BIMAS": "K", "EKGYO": "K", "ENKAI": "K"}
    assert el["uygunluk:bosluk"] == 1 and len(aday) == 2
    s = B.gun_esli(kay, B.KOL_B, B.KOL_K)
    assert s[0]["na"] == 1 and s[0]["nb"] == 5 and abs(s[0]["D"] - 300.0) < 1e-9


# ---------------------------------------------------------------- gün elemesi
def test_gun_elemesi_arife_endeks_1711():
    tk = takvim_yap(40, date(2026, 11, 2))
    assert B.gun_elemesi("2026-11-17", tk) == "haric_1117"
    T = tk[5]
    assert B.gun_elemesi(T, tk, arife={T}, endeks=set()) == "arife"
    assert B.gun_elemesi(T, tk, arife=set(), endeks={T}) == "endeks"
    assert B.gun_elemesi(T, tk, arife={tk[7]}, endeks={tk[8]}) is None   # T+1..T+5'te arife/endeks → atılmaz
    assert B.gun_elemesi(tk[-5], tk, arife=set(), endeks=set()) == "T5_sinir"
    assert B.gun_elemesi(tk[-6], tk, arife=set(), endeks=set(), son=tk[-1]) is None
    i17 = tk.index("2026-11-16")
    assert B.gun_elemesi(tk[i17 - 2], tk, arife=set(), endeks=set()) is None   # pencere 17.11'e değiyor → atılmaz
    tkg = takvim_yap(70)
    a = akd_yap(tkg)
    ekle(a, tkg[61], "AEFES", "N1", 450)
    hs, xu = mum_yap(tkg)
    kay, aday, el, once_B = kos(a, tkg, hs, xu, 61, arife={tkg[61]})
    assert kay == [] and el["gun:arife"] == 1 and el["gun_olayli:arife"] == 1 and aday[0]["durum"] == "arife"


# ---------------------------------------------------------------- hisse-gün elemeleri + r
def _dunya():
    tk = takvim_yap(80)
    a = akd_yap(tk)
    ekle(a, tk[61], "AEFES", "N1", 450)
    hs, xu = mum_yap(tk)
    return tk, a, hs, xu, tk[61]


def test_hak_araligi_T1_haric_T5_dahil():
    tk, a, hs, xu, T = _dunya()
    f = lambda hk: B.hisse_gun_fiyat("AKBNK", T, hs, xu, tk, {"AKBNK": [(hk, "temettu")]})[0]   # noqa: E731
    assert f(tk[62]) is None                                            # = T+1 → atılmaz
    assert f(tk[63]) == "hak" and f(tk[66]) == "hak"                    # T+2, T+5
    assert f(tk[67]) is None and f(tk[61]) is None                      # T+6, T
    kay, _, el, _ = kos(a, tk, hs, xu, 61, hak={"AKBNK": [(tk[64], "sermaye")], "AEFES": [(tk[65], "temettu")]})
    assert el["hg:hak:K"] == 1 and el["hg:hak:B"] == 1                  # kontrol de bayraklı da atılır


def test_hak_suphe_10_5():
    tk, a, hs, xu, T = _dunya()
    g = lambda: B.hisse_gun_fiyat("AEFES", T, hs, xu, tk, {})[0]        # noqa: E731
    hs["AEFES"][tk[62]] = (110.0, 111.0, 99.0, 100.0, 1e9)              # açılış boşluğu %10 → kalır
    assert g() is None
    hs["AEFES"][tk[62]] = (111.0, 111.0, 99.0, 100.0, 1e9)              # %11 → hak şüphesi
    assert g() == "hak_suphe"
    hs["AEFES"][tk[62]] = (100.0, 101.0, 99.0, 100.0, 1e9)
    for k in (64, 65, 66):
        hs["AEFES"][tk[k]] = (100.0, 112.0, 99.0, 111.0, 1e9)           # T+3 kapanış +%11
    assert g() == "hak_suphe"
    for k in (64, 65, 66):
        hs["AEFES"][tk[k]] = (100.0, 112.0, 99.0, 110.4, 1e9)           # +%10,4 → kalır
    assert g() is None
    hs["AEFES"][tk[67]] = (100.0, 112.0, 99.0, 150.0, 1e9)              # T+6 sıçrama: pencere dışı
    assert g() is None


def test_fiyat_yok():
    tk, a, hs, xu, T = _dunya()
    del hs["AEFES"][tk[63]]
    assert B.hisse_gun_fiyat("AEFES", T, hs, xu, tk, {})[0] == "fiyat_yok"       # T+2 mumu yok
    del hs["AKBNK"][T]
    assert B.hisse_gun_fiyat("AKBNK", T, hs, xu, tk, {})[0] == "fiyat_yok"       # T mumu yok
    del xu[tk[62]]
    assert B.hisse_gun_fiyat("ASELS", T, hs, xu, tk, {})[0] == "fiyat_yok"       # XU030 A(T+1) yok
    assert B.hisse_gun_fiyat("ASELS", tk[-3], hs, xu, tk, {})[0] == "fiyat_yok"  # T+5 takvim dışı


def test_r_formulu_ve_xu030_takvimi():
    tk, a, hs, xu, T = _dunya()
    hs["AEFES"][tk[62]] = (100.0, 101.0, 99.0, 100.0, 1e9)
    hs["AEFES"][tk[66]] = (100.0, 111.0, 99.0, 110.0, 1e9)
    xu[tk[62]] = (1000.0, 1001.0, 999.0, 1000.0, 0.0)
    xu[tk[66]] = (1000.0, 1051.0, 999.0, 1050.0, 0.0)
    n, r = B.hisse_gun_fiyat("AEFES", T, hs, xu, tk, {})
    assert n is None and abs(r - 500.0) < 1e-9                          # (0,10 − 0,05)·1e4
    assert B.hisse_gun_fiyat("AEFES", T, hs, xu, tk, {}, getiri=False) == (None, None)
    tx = [d for d in tk if d != tk[63]]                                 # XU030 takviminde olmayan gün atlanır
    assert B.ileri(tx, T, 2) == tk[64] and B.ileri(tx, T, 5) == tk[67] and B.geri(tx, tk[64], 1) == tk[62]


def test_gun_esik():
    tk = takvim_yap(70)
    a = akd_yap(tk)
    ekle(a, tk[60], "AEFES", "N1", 450)
    hs, xu = mum_yap(tk)
    for h in ("AKBNK", "ASELS", "ASTOR"):
        del hs[h][tk[62]]                                               # 3 kontrol fiyat_yok → 7 − 3 = 4 kontrol
    kay, _, el, once_B = kos(a, tk, hs, xu, 60)
    ok_ = [o for o in kay if o["neden"] is None]
    s = B.gun_esli(ok_, B.KOL_B, B.KOL_K)
    assert s == [] and once_B == {tk[60]} and el["hg:fiyat_yok:K"] == 3
    hs, xu = mum_yap(tk)
    for h in ("AKBNK", "ASELS"):
        del hs[h][tk[62]]                                               # 5 kontrol → gün kalır
    kay, _, _, _ = kos(a, tk, hs, xu, 60)
    s = B.gun_esli([o for o in kay if o["neden"] is None], B.KOL_B, B.KOL_K)
    assert len(s) == 1 and s[0]["nb"] == 5


# ---------------------------------------------------------------- istatistik + hüküm
def _s(D, na=2):
    return [{"T": f"2025-{1 + i // 28:02d}-{1 + i % 28:02d}", "D": float(d), "na": na, "nb": 10} for i, d in enumerate(D)]


def test_nw_t_kart_formulu():
    rng = np.random.default_rng(3)
    D = rng.normal(10, 50, 60)
    e = D - D.mean()
    n = len(D)
    g = [float(e[l:] @ e[:n - l]) / n for l in range(5)]
    S = g[0] + 2 * sum((1 - l / 5) * g[l] for l in range(1, 5))
    assert abs(ko.nw_t(D, 4) - D.mean() / math.sqrt(S / n)) < 1e-12
    assert B.seri_ozet(_s(D))["nw_t"] == ko.nw_t(D, 4)


def test_hukum_kurali():
    up = [100 + (10 if i % 2 else -10) for i in range(21)]
    z = B.seri_ozet(_s(up))
    assert B.hukum(z) == ("KABUL", "ort > 0, NW t ≥ kapı, iki yarı > 0")
    assert z["yari1_aralik"][2] == 11 and z["yari2_aralik"][2] == 10   # ⌈21/2⌉ = 11
    assert B.hukum(B.seri_ozet(_s(up[:19])))[0] == "BELİRSİZ"           # olaylı gün 19 < 20
    assert B.hukum(B.seri_ozet(_s(up, na=1)))[0] == "BELİRSİZ"          # bayraklı hisse-gün 21 < 30
    assert B.hukum(B.seri_ozet(_s([-x for x in up]))) == ("RED", "D ort ≤ 0")
    assert B.hukum(B.seri_ozet(_s([50.0] * 21))) == ("BELİRSİZ", "NW varyansı ≤ 0 / t tanımsız")
    D = [1.0] * 10 + [-100.0] + [20.0] * 10                            # 11. gün ilk yarıda: yarı1 < 0 (⌊n/2⌋ olsa > 0)
    z = B.seri_ozet(_s(D))
    assert z["ort"] > 0 and z["yari1"] < 0 < z["yari2"]
    hk, nd = B.hukum(z)
    assert hk == "BELİRSİZ" and "bir yarı ≤ 0" in nd
    assert B.hukum(B.seri_ozet([])) [0] == "BELİRSİZ"


def test_permutasyon_yonu():
    tk = takvim_yap(3)
    kay = []
    for T in tk:
        kay.append({"T": T, "h": "B0", "kol": "B", "r": 100.0})
        kay += [{"T": T, "h": f"K{j}", "kol": "K", "r": float(j)} for j in range(5)]
    s = B.gun_esli(kay, B.KOL_B, B.KOL_K)
    p = B.permutasyon(kay, s, B.seri_ozet(s)["ort"], n=2000)["p"]
    assert p < 0.02                                                     # (1/6)³ ≈ 0,005
    for o in kay:
        if o["kol"] == "B":
            o["r"] = -100.0
    s = B.gun_esli(kay, B.KOL_B, B.KOL_K)
    assert B.permutasyon(kay, s, B.seri_ozet(s)["ort"], n=500)["p"] > 0.99


def test_msci_gunleri():
    tk = takvim_yap(60, date(2025, 2, 3))
    m = B.msci_gunleri(tk)
    assert m == {"2025-02-26", "2025-02-27", "2025-02-28"}


# ---------------------------------------------------------------- referans + mühür
def test_referans_fark(tmp_path):
    tk = takvim_yap(70)
    a = akd_yap(tk)
    ekle(a, tk[60], "AEFES", "N1", 450)
    ekle(a, tk[60], "AKBNK", "N2", 450)
    hs, xu = mum_yap(tk)
    Y = B.akd_yapisi(a, EV)
    _, aday, _, _ = B.kayitlar(Y, {}, hs, xu, tk, {}, tk[60], tk[60], set(), set(), tk[-1], fiyat=False, evren=EV)
    for x in aday:
        x["kaynak"] = "csv"
    yol = tmp_path / "ref.csv"
    with open(yol, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["h", "T", "kurum", "sira", "net_lot", "pay", "hacim_payi_akd", "kaynak", "n_kurum_gun", "durum"])
        pay = 450 / ((1500 + 1500 + 450) / 2)
        w.writerow(["AEFES", tk[60], "N1", 2, 450, pay, "", "csv", 1, "dahil"])
        w.writerow(["AKBNK", tk[60], "N2", 3, 450, pay, "", "csv", 1, "dahil"])        # sıra farklı
        w.writerow(["ASELS", tk[60], "K1", 1, 500, 0.3, "", "csv", 1, "dahil"])        # yalnız referansta
    r = B.referans_fark(aday, Y, yol, tk[60], tk[60])
    assert r["sayac"] == {"alan_farkli:sira": 1, "eslesen": 1, "yalniz_ref:kurum yeni oyuncu değil": 1}


def test_veri_muhru_tanimi(tmp_path):
    raw = tmp_path / "raw"
    (raw / "akd").mkdir(parents=True)
    for ad, ic in (("AEFES_akd_20261215.json", "a"), ("AEFES_akd_20261216.json", "b"), ("AEFES_akd_20261217.json", "c"),
                   ("AKBNK_akd_20261201.json", "d")):
        (raw / "akd" / ad).write_text(ic, encoding="utf-8")
    cs = tmp_path / "a.csv"
    cs.write_text("x", encoding="utf-8")
    m = B.veri_muhru("20261216", raw, cs)
    sh = lambda s: hashlib.sha256(s.encode()).hexdigest()                # noqa: E731
    beklenen = "".join(f"{ad}:{sh(ic)}\n" for ad, ic in (("AEFES_akd_20261215.json", "a"), ("AEFES_akd_20261216.json", "b"),
                                                         ("AKBNK_akd_20261201.json", "d")))
    assert m == {"akd_geri_2511.csv": sh("x"), "akd_json_manifest": sh(beklenen), "akd_json_dosya": 3}


# ---------------------------------------------------------------- G yolu (sentetik)
def _V(tohum=5):
    tk = takvim_yap(130)
    a = akd_yap(tk)
    rng = np.random.default_rng(tohum)
    for i in range(61, 124):                                           # kurum adları döner → aynı kurum sonra yeni değil (YENİ = 0 satırı)
        for h in (EV[i % 8], EV[(i + 3) % 8]):
            ekle(a, tk[i], h, f"Y{i % 7}", 450 if i % 3 else 120)
    hs = {}
    for h in EV:
        k, H = 100.0, {}
        for d in tk:
            ac = k * (1 + rng.normal(0, 0.003))
            k = ac * (1 + rng.normal(0, 0.015))
            H[d] = (ac, max(ac, k) * 1.005, min(ac, k) * 0.995, k, 1e8 * (1 + rng.random()))
        hs[h] = H
    xu = {d: (1000.0 + i, 1002.0 + i, 999.0 + i, 1001.0 + i, 0.0) for i, d in enumerate(tk)}
    return {"Y": B.akd_yapisi(a, EV), "kaynak": {k: ("json" if k[0] >= tk[90] else "csv") for k in a}, "hs": hs, "xu": xu,
            "takvim": tk, "hak": {}, "bas": tk[60], "bit": tk[-6], "arife": {tk[70]}, "endeks": {tk[80]}, "son": tk[-1],
            "evren": EV, "ref": None, "akd_bilgi": {}}


def test_G_kos_uctan_uca_sentetik():
    V = _V()
    r = B.G_kos(V, KART)
    z = r["birincil"]
    assert r["hukum"] in ("KABUL", "RED", "BELİRSİZ") and (r["hukum"], r["neden"]) == B.hukum(z, KART["kapi_t"])
    assert z["n"] >= 20 and z["na"] >= 30 and r["eleme"]["gun:arife"] == 1 and r["eleme"]["gun:endeks"] == 1
    assert set(r["ikincil"]) >= {"1_kurum_agirlikli", "2_genis_bayrak_ilk5", "3_bayrakli_mutlak_net", "4_pay_ge_10",
                                 "5_kumelenme_haric", "6_msci_haric", "7_blok_haric", "8_uzun_T10", "9_hacim_kontrol",
                                 "10_kaynak_csv", "10_kaynak_json", "11_permutasyon", "12_kurum_sabit", "13_bilesim"}
    assert r["ikincil"]["9_hacim_kontrol"]["n"] > 0 and r["ikincil"]["12_kurum_sabit"]["yeni_satir"] > 0
    assert 0 < r["ikincil"]["11_permutasyon"]["p"] <= 1
    assert r["otopsi"]["kazanan"]["n"] + r["otopsi"]["kaybeden"]["n"] == z["na"]
    assert all(x["na"] >= 1 and x["nb"] >= 5 for x in r["seri"])
    json.dumps(r, ensure_ascii=False, default=str)


def _main_ayar(monkeypatch, tmp_path, muhur=None):
    monkeypatch.setattr(B, "SONUC", tmp_path / "b06_G.json")
    km = KART["veri_muhru"]
    m = muhur or {"akd_geri_2511.csv": km["akd_geri_2511.csv"], "akd_json_manifest": km["akd_json_manifest"], "akd_json_dosya": 892}
    monkeypatch.setattr(B, "veri_muhru", lambda *a, **k: m)
    monkeypatch.setattr(B, "yukle_hepsi", lambda: _V())


def test_G_tek_kosu_korumasi(monkeypatch, tmp_path):
    _main_ayar(monkeypatch, tmp_path)
    assert B.main(["G"]) == 0 and B.SONUC.exists()
    ilk = B.SONUC.read_text(encoding="utf-8")
    assert B.main(["G"]) == 3 and B.SONUC.read_text(encoding="utf-8") == ilk     # ikinci koşu reddedilir
    eski = json.loads(ilk)
    eski["kos"] = "2026-12-17T10:00:00"
    B.SONUC.write_text(json.dumps(eski), encoding="utf-8")
    assert B.main(["G", "--duzeltme", "sentetik kod hatası"]) == 0
    yeni = json.loads(B.SONUC.read_text(encoding="utf-8"))
    assert yeni["duzeltme"]["neden"] == "sentetik kod hatası" and (tmp_path / "b06_G_20261217T100000.json").exists()


def test_muhur_farkinda_G_kosmaz(monkeypatch, tmp_path):
    _main_ayar(monkeypatch, tmp_path, {"akd_geri_2511.csv": "0" * 64, "akd_json_manifest": KART["veri_muhru"]["akd_json_manifest"],
                                       "akd_json_dosya": 892})
    monkeypatch.setattr(B, "yukle_hepsi", lambda: (_ for _ in ()).throw(AssertionError("veri yüklenmemeli")))
    assert B.main(["G"]) == 2 and not B.SONUC.exists()
    assert B.main(["muhur"]) == 1


# ---------------------------------------------------------------- İ (ileri) sayımı: GETİRİSİZ (O27)
import os  # noqa: E402
from collections import Counter  # noqa: E402
from datetime import datetime  # noqa: E402

import olcu_b16 as b16  # noqa: E402
import pytest  # noqa: E402

GEC = datetime(2030, 1, 1).timestamp()          # dosya mtime: 'erken_dosya' uyarısı tetiklenmesin
TI = takvim_yap(100, bas=date(2026, 9, 1))      # i = 76 → 2026-12-17 (İ başı), 60 gün geriye bakış dolu
IT = TI.index("2026-12-17")


def _sur(akd):
    """Her (gün, hisse) yalnız kendi gününün dosyasında (akşam çekimi tam)."""
    return {k: [(k[0], list(v))] for k, v in akd.items()}


def _dosya(sur):
    out = {}
    for (d, h), v in sur.items():
        for fd, _ in v:
            out.setdefault(h, {})[fd] = ("x", GEC)
    return out


def _sinif(sur, csv_akd, T, bugun=None, ev=EV, dosya=None, cal=TI):
    ci = {d: i for i, d in enumerate(cal)}
    Y = B.yapi_T(sur, csv_akd, cal, ci, T, B.ilk_gun_haritasi(sur, csv_akd, set(ev)), ev)
    dosya = _dosya(sur) if dosya is None else dosya
    return {h: B.hisse_gun_I(Y, h, T, sur, dosya, bugun or cal[-1]) for h in ev}


def _say(sur, csv_akd=None, bugun=None, ev=EV, cal=TI, bas=None, **kw):
    sur = dict(sur)
    return B.ileri_sayim(sur, csv_akd or {}, kw.pop("dosya", None) or _dosya(sur), cal, bugun or cal[-1],
                         bas=bas or cal[IT], evren=ev, **kw)


def test_ileri_esdegerlik_G_dosyalar_tamken():
    """Her akşam dosyası tam ve revizyonsuzken İ nokta-zaman sınıflaması G hisse_gun ile birebir (durum + yeni oyuncular)."""
    akd = akd_yap(TI)
    for j, (h, kod) in enumerate((("AEFES", "Y1"), ("AKBNK", "Y2"), ("ASELS", "Y3"), ("ASTOR", "Y4"))):
        ekle(akd, TI[IT + j], h, kod, 2000 - 900 * (j % 2) - 150 * j)     # sıra 1 ya da 3-5 arası
    ekle(akd, TI[IT + 5], "BIMAS", "Y5", 150)                            # sıra 4 → A
    sur = _sur(akd)
    YG = B.akd_yapisi(akd, EV)
    for T in TI[IT:IT + 8]:
        I = _sinif(sur, {}, T)
        for h in EV:
            g = B.hisse_gun(YG, h, T)
            assert I[h]["durum"] == g["durum"] and I[h].get("yeni") == g.get("yeni"), (T, h)
    assert _sinif(sur, {}, TI[IT + 5])["BIMAS"]["durum"] == "A"


def test_ileri_T_gunu_yalniz_T_dosyasi_akd_gec_nedenleri():
    akd = akd_yap(TI)
    T = TI[IT]
    sur = _sur(akd)
    sur[(T, "AEFES")] = [(TI[IT + 1], list(BAZ))]           # T verisi yalnız T+1 dosyasında → sonra_geldi
    del sur[(T, "AKBNK")]                                  # hiçbir JSON'da yok; CSV'de var → json_yok (CSV nokta-zaman değil)
    dosya = _dosya(sur)
    del sur[(T, "ASELS")]                                  # T dosyası var ama T günü yok → dosya_var_gun_yok
    I = _sinif(sur, {(T, "AKBNK"): list(BAZ)}, T, dosya=dosya)
    assert I["AEFES"] == {"durum": "akd_gec", "akd_gec": "sonra_geldi"}
    assert I["AKBNK"] == {"durum": "akd_gec", "akd_gec": "json_yok"}
    assert I["ASELS"] == {"durum": "akd_gec", "akd_gec": "dosya_var_gun_yok"}
    assert I["ASTOR"]["durum"] == "K"
    R = _say(sur, {(T, "AKBNK"): list(BAZ)}, bugun=TI[IT + 1], dosya=dosya, bas=T)
    assert R["akd_gec"] == Counter({"sonra_geldi": 1, "json_yok": 1, "dosya_var_gun_yok": 1})
    assert R["eleme"]["uygunluk:akd_gec"] == 3 and R["seri"][0]["akd_gec"] == 3


def test_ileri_bekliyor_bugun_ve_elenmez():
    akd = akd_yap(TI)
    T = TI[IT + 2]
    ekle(akd, T, "AEFES", "YENI", 5000)
    sur = {k: v for k, v in _sur(akd).items() if not (k[0] == T and k[1] in ("EKGYO", "ENKAI", "EREGL"))}
    R = _say(sur, bugun=T, bas=T)
    x = R["seri"][0]
    assert (x["bekliyor"], x["akd_gec"], x["bayrakli"], x["kontrol"], x["olayli"]) == (3, 0, 1, 4, False)
    assert [a["durum"] for a in R["aday"]] == ["az_kontrol"] and len(R["bekliyor"]) == 3
    R2 = _say(sur, bugun=TI[IT + 3], bas=T)                # ertesi gün hâlâ yoksa: akd_gec (json_yok)
    assert R2["seri"][0]["akd_gec"] == 3 and R2["akd_gec"]["json_yok"] == 3 and not R2["bekliyor"]
    assert B.bakis_I([{"T": T}], R["bekliyor"], TI, (1,))["1"]["kesim_kesin"] is False


def test_ileri_geri_bakis_dosya_tarihi_T_ve_oncesi():
    akd = akd_yap(TI)
    T = TI[IT]
    d = TI[IT - 3]
    sur = _sur(akd)
    sur[(d, "AEFES")] = [(TI[IT - 2], list(BAZ))]          # d verisi d+1 dosyasında (≤ T) → geriye bakışta var
    assert _sinif(sur, {}, T)["AEFES"]["durum"] == "K"
    sur[(d, "AEFES")] = [(TI[IT + 1], list(BAZ))]          # yalnız T'den sonraki dosyada → T anında yok → bosluk
    assert _sinif(sur, {}, T)["AEFES"]["durum"] == "bosluk"
    sur[(d, "AEFES")] = []                                 # JSON yok, CSV var → geriye bakışta CSV
    assert _sinif(sur, {(d, "AEFES"): list(BAZ)}, T)["AEFES"]["durum"] == "K"


def test_ileri_revizyon_nokta_zaman():
    """Geçmiş günün T'den SONRAKİ revizyonu T sınıflamasını değiştirmez (G son-dosya kuralından farkı)."""
    akd = akd_yap(TI)
    T, d = TI[IT], TI[IT - 10]
    ekle(akd, T, "AEFES", "YENI", 5000)
    sur = _sur(akd)
    rev = list(BAZ) + [("YENI", 5000.0, None)]
    sur[(d, "AEFES")] = [(d, list(BAZ)), (TI[IT + 1], rev)]     # T+1 revizyonu YENI'yi d'nin ilk 5'ine sokar
    assert _sinif(sur, {}, T)["AEFES"]["durum"] == "B"
    akd_son = dict(akd)
    akd_son[(d, "AEFES")] = rev
    assert B.hisse_gun(B.akd_yapisi(akd_son, EV), "AEFES", T)["durum"] == "K"     # G son-dosya kuralı: yeni değil


def test_ileri_akd_siz_islem_gunu_ve_isinma():
    akd = akd_yap(TI)
    T, x = TI[IT], TI[IT - 10]
    sur = {k: v for k, v in _sur(akd).items() if k[0] != x}     # işlem günü x: hiçbir hissenin AKD'si yok (CAL'da)
    I = _sinif(sur, {}, T)
    assert {v["durum"] for v in I.values()} == {"bosluk"}
    assert not _say(sur, bas=T, bugun=T)["seri"][0]["olayli"]
    sur = {k: v for k, v in _sur(akd).items() if not (k[1] == "AEFES" and k[0] < TI[IT - 30])}   # AEFES verisi yeni başlıyor
    assert _sinif(sur, {}, T)["AEFES"]["durum"] == "isinma"


def test_ileri_2027_arife_ve_endeks_elemesi():
    tk = takvim_yap(170, bas=date(2026, 9, 1))
    assert "2026-12-31" in tk and "2027-03-08" in tk and "2027-03-31" in tk
    akd = akd_yap(tk)
    for j, T in enumerate(("2026-12-31", "2027-03-08", "2027-03-09", "2027-03-31")):
        ekle(akd, T, "AEFES", f"YENI{j}", 5000)                          # her gün farklı yeni kurum (60 gün kuralı)
    R = _say(_sur(akd), cal=tk, bas="2026-12-30", bugun="2027-04-01")
    assert (R["eleme"]["gun:endeks"], R["eleme"]["gun:arife"]) == (2, 1)
    d = {a["T"]: a["durum"] for a in R["aday"]}
    assert d == {"2026-12-31": "endeks", "2027-03-08": "arife", "2027-03-09": None, "2027-03-31": "endeks"}
    assert [x["T"] for x in R["seri"] if x["olayli"]] == ["2027-03-09"]
    assert B.endeks_takvim(tk, B.I_BAS, "2027-03-31") == ["2026-12-31", "2027-03-31"]
    assert B.endeks_takvim(takvim_yap(360, bas=date(2026, 9, 1)), B.I_BAS, B.I_TANIM_SON) == sorted(B.ENDEKS_I)


def test_ileri_olayli_gun_bes_kontrol_esigi():
    ev6 = EV[:6]
    akd = akd_yap(TI, ev6)
    T = TI[IT]
    ekle(akd, T, "AEFES", "YENI", 5000)
    sur = _sur(akd)
    R = _say(sur, ev=ev6, bas=T, bugun=TI[IT + 1])
    assert (R["seri"][0]["bayrakli"], R["seri"][0]["kontrol"], R["seri"][0]["olayli"]) == (1, 5, True)
    del sur[(T, "BIMAS")]
    R = _say(sur, ev=ev6, bas=T, bugun=TI[IT + 1])
    assert (R["seri"][0]["kontrol"], R["seri"][0]["olayli"], R["aday"][0]["durum"]) == (4, False, "az_kontrol")


def test_ileri_bakis_kesim_kosu_ve_tahmin():
    tk = takvim_yap(200, bas=date(2026, 9, 1))
    s = [{"T": d} for d in tk[IT:IT + 21]]
    b = B.bakis_I(s, [], tk)
    assert b["20"] == {"n": 21, "hedef": 20, "kesim": tk[IT + 19], "kesim_kesin": True, "kosu_tarihi": tk[IT + 24]}
    assert b["60"]["kesim"] is None and b["60"]["kosu_tarihi"] is None
    t = B.bakis_tahmin(0, 0.5, tk[IT - 1], tk, frozenset({tk[IT + 1]}), (20,))
    assert t["20"] == {"gun": 40, "kesim": tk[IT + 40], "kosu_tarihi": tk[IT + 45]}      # 1 elenen gün atlanır
    assert B.bakis_tahmin(25, 0.5, tk[IT], tk, frozenset(), (20,))["20"] is None


def test_ileri_main_getirisiz_fiyat_dosyasi_acilmaz(tmp_path, monkeypatch):
    tg = [d for d in takvim_yap(70, bas=date(2026, 9, 7)) if d <= "2026-12-16"]
    c = tmp_path / "a.csv"
    with open(c, "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["tarih", "hisse", "kurum", "net_lot", "maliyet", "islem_lot", "islem_tl"])
        for d in tg:
            for h in EV:
                for k, n, _ in BAZ:
                    w.writerow([d, h, k, n, "", "", ""])
    (tmp_path / "akd").mkdir()
    T = "2026-12-17"
    for h in EV:
        rows = [[k, n, 1, 1, 1] for k, n, _ in BAZ] + ([["YENI", 5000, 1, 1, 1]] if h == "AEFES" else [])
        f = tmp_path / "akd" / f"{h}_akd_20261217.json"
        f.write_text(json.dumps({"kod": h, "gunler": {T: rows}}), encoding="utf-8")
        t = datetime(2026, 12, 17, 9 if h == "ENKAI" else 20, 40).timestamp()       # ENKAI dosyası seans içinde yazılmış
        os.utime(f, (t, t))
    for k, v in (("RAW", tmp_path), ("AKD_CSV", c), ("ILERI", tmp_path / "b06_ileri.json"), ("EVREN", EV),
                 ("MUM", tmp_path / "yok_mum.json")):
        monkeypatch.setattr(B, k, v)
    monkeypatch.setattr(B, "xu030_tarihleri", lambda a=None, b=None: ["2026-12-17", "2026-12-18"])
    monkeypatch.setattr(B, "veri_muhru", lambda *a, **k: pytest.fail("İ, G veri mührüne bağlı değil"))
    monkeypatch.setattr(b16, "mum_yukle", lambda *a, **k: pytest.fail("İ-20 fiyat dosyası açmaz"))
    assert B.main(["ileri", "--bugun", "2026-12-18"]) == 0
    r = json.load(open(tmp_path / "b06_ileri.json", encoding="utf-8"))
    assert (r["olay"], r["olayli_gun"], r["bayrakli_hisse_gun"], r["kontrol_hisse_gun"], r["bekliyor"]) == (1, 1, 1, 7, 8)
    assert r["akd_gec"]["hisse_gun"] == 0 and r["akd_gec"]["erken_dosya"] == 1 and r["erken_dosya"][0]["h"] == "ENKAI"
    assert r["getirisiz"] is True and "r" not in r["olaylar"][0] and not (tmp_path / "b06_ileri.tmp").exists()
    assert r["olaylar"][0]["kurum"] == "YENI" and r["uygun_hisse"]["en_az_bir_gun"] == sorted(EV)
    assert r["bakis"]["20"]["n"] == 1 and r["takvim"]["I_gercek"] == ["2026-12-17", "2026-12-18", 2]
