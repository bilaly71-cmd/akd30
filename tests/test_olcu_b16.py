"""17.12.2026: B16 puanlayıcı (araclar/olcu_b16.py) kart AKD30-B16-TAKAS-1712 tanımına birebir; YALNIZ sentetik veri."""
import json
import math
import sys
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pytest

ARACLAR = Path(__file__).resolve().parents[1] / "araclar"
sys.path.insert(0, str(ARACLAR))

import olcu_b15  # noqa: E402
import olcu_b16 as B  # noqa: E402

KART = json.load(open(B.KART, encoding="utf-8"))


def takvim_yap(n=40, bas=date(2026, 1, 5)):
    out, d = [], bas
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


def dunya(n=40):
    tk = takvim_yap(n)
    hs = {"THYAO": {d: (100.0, 101.0, 99.0, 100.0, 1e9) for d in tk}}
    xu = {d: (1000.0, 1001.0, 999.0, 1000.0, 0.0) for d in tk}
    takas = {"THYAO": {"tar": set(tk), "bal": {"MLB": {d: 0 for d in tk}, "IYM": {d: 0 for d in tk}}}}
    return tk, hs, xu, takas


def kos(tk, hs, xu, takas, akd, hak=None, i=0, **kw):
    return B.olaylar(akd, takas, hs, xu, tk, hak or {}, bas=tk[i], bit=tk[i], arife=kw.pop("arife", set()), **kw)


# ---------------------------------------------------------------- kart sabitleri
def test_kart_sabitleri_birebir():
    assert B.KAPI == KART["kapi_t"] == KART["kapi"]["t_min"] == 2.879
    assert B.AILE_N == KART["aile_deneme"] == 63
    assert B.EVREN == olcu_b15.EVREN and len(B.EVREN) == 30
    for k in B.YB:
        assert k in KART["olay_tanimi"]["yb"]
    assert "{MLB, GRM, VKY, MDS, KVY, OMD, ICT, EFG, SKY}" in KART["olay_tanimi"]["yb"]
    assert f"{B.G_BAS} → {B.G_BIT}" in KART["olay_tanimi"]["pencere"]
    assert "0,5 × x" in KART["olay_tanimi"]["teyit"] and B.TEYIT_ORAN == 0.5
    assert "gecikme 7" in KART["birim"] and B.NW_GECIKME == 7
    assert "%10,5" in " ".join(KART["haric"]) and B.HAK_ESIK == 0.105
    assert "10.000 tekrar, tohum 1712" in KART["kapi"]["ikincil"] and (B.PERM_N, B.PERM_TOHUM) == (10_000, 1712)
    ar = [h for h in KART["haric"] if h.startswith("arife")][0]
    for t in B.ARIFE_T_KART:
        assert t[5:] in ar
    assert KART["olay_referansi"]["sha256"] and str(B.REF).replace("\\", "/") == KART["olay_referansi"]["dosya"]


# ---------------------------------------------------------------- yükleyiciler
def test_gecmis_coz_kumulatif():
    g = {"tarihler": "20260107,20260106,20260105",
         "kurumlar": {"MLB": f"{np.base_repr(1000, 36)},-{np.base_repr(100, 36)},{np.base_repr(50, 36)}", "X": "1,2"}}
    tar, bal = B.gecmis_coz(g)
    assert tar == ["2026-01-07", "2026-01-06", "2026-01-05"]
    assert bal["MLB"] == {"2026-01-07": 1000, "2026-01-06": 900, "2026-01-05": 950}
    assert "X" not in bal                                   # uzunluk tutmayan kurum atılır


def test_akd_birlesim_gun_hisse_duzeyi(tmp_path):
    (tmp_path / "akd").mkdir()
    j1 = {"kod": "THYAO", "gunler": {"2026-01-05": [["MLB", 10, 1, 20, 1], ["IYM", -10, 1, 20, 1]],
                                     "2026-01-06": [["GRM", 5, 1, 9, 1]]}}
    j2 = {"kod": "THYAO", "gunler": {"2026-01-05": [["VKY", 7, 1, 8, 1]]}}
    (tmp_path / "akd" / "THYAO_akd_20260105.json").write_text(json.dumps(j1), encoding="utf-8")
    (tmp_path / "akd" / "THYAO_akd_20260106.json").write_text(json.dumps(j2), encoding="utf-8")
    c = tmp_path / "a.csv"
    c.write_text("tarih,hisse,kurum,net_lot,maliyet,islem_lot,islem_tl\n2026-01-02,THYAO,MLB,3,1,,1\n"
                 "2026-01-05,THYAO,ZRY,99,1,,1\n2026-01-02,XXXXX,MLB,3,1,,1\n", encoding="utf-8")
    akd, bil = B.akd_yukle(B.akd_json_dosyalari("20261216", tmp_path), c)
    assert akd[("2026-01-05", "THYAO")] == [("VKY", 7.0, 8.0)]          # SON dosyanın TÜM satırları, karışım yok
    assert akd[("2026-01-06", "THYAO")] == [("GRM", 5.0, 9.0)]
    assert akd[("2026-01-02", "THYAO")] == [("MLB", 3.0, None)]          # JSON'da yok → CSV
    assert ("2026-01-02", "XXXXX") not in akd                            # evren dışı
    assert bil["ortak_gun_hisse"] == 1


def test_akd_json_dondurma(tmp_path):
    (tmp_path / "akd").mkdir()
    for d in ("20261216", "20261217"):
        (tmp_path / "akd" / f"THYAO_akd_{d}.json").write_text('{"kod":"THYAO","gunler":{}}', encoding="utf-8")
    assert [Path(f).name for f in B.akd_json_dosyalari("20261216", tmp_path)] == ["THYAO_akd_20261216.json"]


# ---------------------------------------------------------------- olay tanımı
def test_ust_alici():
    assert B.ust_alici([("MLB", 5, None), ("GRM", 5, None)])[2] == "esitlik"
    assert B.ust_alici([("MLB", -5, None), ("GRM", 0, None)])[2] == "alici_yok"
    assert B.ust_alici([("MLB", 5, None), ("GRM", 4, None)]) == ("MLB", 5, None)


def _akd(tk, i=0, rows=(("MLB", 1000.0, None), ("IYM", -1000.0, None))):
    return {(tk[i], "THYAO"): list(rows)}


def test_teyit_esigi_ve_getiri():
    tk, hs, xu, takas = dunya()
    takas["THYAO"]["bal"]["MLB"] = {d: (0 if k <= 1 else 500) for k, d in enumerate(tk)}   # Δ(T+2) = 500 = 0,5·x
    hs["THYAO"][tk[10]] = (100.0, 111.0, 99.0, 110.0, 1e9)       # K(T+10) 110, A(T+3) 100
    xu[tk[10]] = (1000.0, 1060.0, 999.0, 1050.0, 0.0)
    ol, el, _ = kos(tk, hs, xu, takas, _akd(tk))
    assert len(ol) == 1 and ol[0]["teyit"] is True and ol[0]["delta"] == 500
    assert ol[0]["r"] == pytest.approx(500.0)                    # (110/100 − 1) − (1050/1000 − 1) = %5
    takas["THYAO"]["bal"]["MLB"] = {d: (0 if k <= 1 else 499) for k, d in enumerate(tk)}
    ol, _, _ = kos(tk, hs, xu, takas, _akd(tk))
    assert ol[0]["teyit"] is False


def test_yb_disi_ikinci_aliciya_gecilmez():
    tk, hs, xu, takas = dunya()
    ol, el, d = kos(tk, hs, xu, takas, _akd(tk, rows=(("IYM", 2000.0, None), ("MLB", 1000.0, None))))
    assert ol == [] and el["yb_disi"] == 1
    ol, el, _ = kos(tk, hs, xu, takas, _akd(tk, rows=(("IYM", 2000.0, None), ("MLB", 1000.0, None))), yalniz_yb=False)
    assert len(ol) == 1 and ol[0]["kurum"] == "IYM"


def test_esitlik_atilir():
    tk, hs, xu, takas = dunya()
    ol, el, _ = kos(tk, hs, xu, takas, _akd(tk, rows=(("MLB", 1000.0, None), ("GRM", 1000.0, None))))
    assert ol == [] and el["esitlik"] == 1


def test_takas_yok_ve_takvim_bosluk():
    tk, hs, xu, takas = dunya()
    ol, el, _ = kos(tk, hs, xu, takas, _akd(tk, rows=(("GRM", 1000.0, None),)))
    assert ol == [] and el["takas_yok"] == 1
    takas["THYAO"]["tar"].discard(tk[2])
    ol, el, _ = kos(tk, hs, xu, takas, _akd(tk))
    assert ol == [] and el["takvim_bosluk"] == 1


def test_arife_T_araligi():
    tk = takvim_yap(30)
    H = tk[10]
    assert B.arife_T(tk, (H,)) == {tk[8], tk[9], tk[10], tk[11]}      # [H−2, H+1]
    tk2, hs, xu, takas = dunya()
    ol, el, _ = kos(tk2, hs, xu, takas, _akd(tk2), arife={tk2[0]})
    assert ol == [] and el["arife"] == 1


@pytest.mark.parametrize("gun,tur,neden", [(3, "temettu", None), (4, "temettu", "hak"), (10, "temettu", "hak"),
                                           (11, "temettu", None), (0, "sermaye", "bedelsiz"), (3, "sermaye", "bedelsiz"),
                                           (5, "sermaye", "hak")])
def test_hak_sinirlari(gun, tur, neden):
    tk, hs, xu, takas = dunya()
    ol, el, _ = kos(tk, hs, xu, takas, _akd(tk), hak={"THYAO": [(tk[gun], tur)]})
    if neden is None:
        assert len(ol) == 1
    else:
        assert ol == [] and el[neden] == 1


@pytest.mark.parametrize("sicrama,atilir", [(1.10, False), (1.11, True)])
def test_hak_suphesi(sicrama, atilir):
    tk, hs, xu, takas = dunya()
    for k in range(6, 12):
        hs["THYAO"][tk[k]] = (100 * sicrama, 101 * sicrama, 99 * sicrama, 100 * sicrama, 1e9)
    ol, el, _ = kos(tk, hs, xu, takas, _akd(tk))
    assert (ol == [] and el["hak_suphe"] == 1) if atilir else len(ol) == 1


def test_acilis_boslugu_hak_suphesi():
    tk, hs, xu, takas = dunya()
    hs["THYAO"][tk[3]] = (111.0, 112.0, 110.0, 111.0, 1e9)       # A(T+3)/K(T+2) − 1 = %11
    ol, el, _ = kos(tk, hs, xu, takas, _akd(tk))
    assert ol == [] and el["hak_suphe"] == 1


def test_fiyat_yok():
    tk, hs, xu, takas = dunya()
    del hs["THYAO"][tk[10]]
    ol, el, _ = kos(tk, hs, xu, takas, _akd(tk))
    assert ol == [] and el["fiyat_yok"] == 1


def test_haric_1117():
    assert "2026-11-17" in B.HARIC_T


# ---------------------------------------------------------------- istatistik ve hüküm
def _ol(gunler, d_ort, sd=300.0, na=5, nb=2, tohum=1):
    rng = np.random.default_rng(tohum)
    out = []
    for T in gunler:
        for _ in range(na):
            out.append({"T": T, "teyit": True, "r": rng.normal(d_ort, sd), "kurum": "MLB", "delta": 1, "h": "A"})
        for _ in range(nb):
            out.append({"T": T, "teyit": False, "r": rng.normal(0, sd), "kurum": "MLB", "delta": -1, "h": "A"})
    return out


def test_gun_esli_tek_kollu_gun_disarida():
    ol = [{"T": "a", "teyit": True, "r": 10.0}, {"T": "a", "teyit": False, "r": 4.0}, {"T": "b", "teyit": True, "r": 9.0}]
    s = B.gun_esli(ol, lambda o: o["teyit"], lambda o: not o["teyit"])
    assert s == [{"T": "a", "D": 6.0, "na": 1, "nb": 1}]


def test_seri_ozet_yarilar_tavan():
    s = [{"T": str(i), "D": float(v), "na": 1, "nb": 1} for i, v in enumerate([1, 2, 3, -10, -20])]
    z = B.seri_ozet(s)
    assert z["yari1"] == pytest.approx(2.0) and z["yari2"] == pytest.approx(-15.0)      # ⌈5/2⌉ = 3 / 2


def test_hukum_kurali():
    tam = {"n": 155, "na": 773, "nb": 255}
    assert B.hukum({**tam, "ort": 50, "nw_t": 3.0, "yari1": 10, "yari2": 5})[0] == "KABUL"
    assert B.hukum({**tam, "ort": 50, "nw_t": 2.878, "yari1": 10, "yari2": 5})[0] == "BELİRSİZ"
    assert B.hukum({**tam, "ort": 50, "nw_t": 3.0, "yari1": 10, "yari2": -5})[0] == "BELİRSİZ"
    assert B.hukum({**tam, "ort": 0.0, "nw_t": 0.0, "yari1": 1, "yari2": -1})[0] == "RED"
    assert B.hukum({**tam, "ort": -5, "nw_t": None, "yari1": 1, "yari2": -1})[0] == "BELİRSİZ"
    assert B.hukum({"n": 19, "na": 773, "nb": 255, "ort": 99, "nw_t": 9, "yari1": 1, "yari2": 1})[0] == "BELİRSİZ"
    assert B.hukum({"n": 155, "na": 773, "nb": 29, "ort": -99, "nw_t": -9, "yari1": -1, "yari2": -1})[0] == "BELİRSİZ"


def test_sentetik_kural_buyuk_etki_kabul_negatif_red():
    G = takvim_yap(160)
    s = B.gun_esli(_ol(G, 400.0), lambda o: o["teyit"], lambda o: not o["teyit"])
    assert B.hukum(B.seri_ozet(s))[0] == "KABUL"
    s = B.gun_esli(_ol(G, -400.0), lambda o: o["teyit"], lambda o: not o["teyit"])
    assert B.hukum(B.seri_ozet(s))[0] == "RED"


def test_permutasyon_p():
    G = takvim_yap(60)
    ol = _ol(G, 400.0)
    for i, o in enumerate(ol):
        o["kurum"] = "MLB" if i % 2 else "GRM"
    s = B.gun_esli(ol, lambda o: o["teyit"], lambda o: not o["teyit"])
    p = B.permutasyon(ol, B.seri_ozet(s)["ort"], n=500)
    assert p["p"] < 0.01
    ol0 = _ol(G, 0.0, tohum=7)
    for i, o in enumerate(ol0):
        o["kurum"] = "MLB" if i % 2 else "GRM"
    s0 = B.gun_esli(ol0, lambda o: o["teyit"], lambda o: not o["teyit"])
    p0 = B.permutasyon(ol0, B.seri_ozet(s0)["ort"], n=500)
    assert 0.02 < p0["p"] < 0.98


def test_permutasyon_tek_kurumlu_grup_degismez():
    """Aynı gün aynı kurumun tek olayı varsa etiket değişemez → gözlenen = her permütasyon → p = 1."""
    ol = []
    for T in takvim_yap(30):
        ol += [{"T": T, "teyit": True, "r": 100.0, "kurum": "MLB"}, {"T": T, "teyit": False, "r": 0.0, "kurum": "GRM"}]
    assert B.permutasyon(ol, 100.0, n=200)["p"] == 1.0


def test_cakismasiz_aralik():
    tk = takvim_yap(60)
    s = [{"T": tk[i], "D": 1.0 + i, "na": 1, "nb": 1} for i in (0, 3, 8, 9, 16, 30)]
    c = B.cakismasiz(s, tk)
    assert c["gunler"] == [tk[0], tk[8], tk[16], tk[30]]


def test_goreli_genisleyen_medyan():
    tk = takvim_yap(80)
    ol = []
    for i in range(30):
        ol.append({"kurum": "MLB", "oran": float(i), "T": tk[i], "T2": tk[i + 2], "T3": tk[i + 3]})
    B.goreli_etiket(ol)
    assert all(o["goreli"] is None for o in ol[:20])     # geçmiş (T+2 < bu T+3) < 20
    # i = 20: geçmiş = 0..20'nin T+2'si < T+3 → 0..20 ama kendisi hariç → 0..19 → 20 olay, medyan 9,5 → 20 ≥ 9,5 üst
    assert ol[20]["goreli"] == "ust"
    ol.append({"kurum": "MLB", "oran": -1.0, "T": tk[40], "T2": tk[42], "T3": tk[43]})
    B.goreli_etiket(ol)
    assert ol[-1]["goreli"] == "alt"


def test_buyuk_yalniz_onceki_T():
    ol = [{"h": "A", "x": 10, "T": "2026-01-05"}, {"h": "A", "x": 5, "T": "2026-01-05"}, {"h": "A", "x": 8, "T": "2026-01-06"}]
    B.buyuk_etiket(ol)
    assert ol[0]["buyuk"] is None and ol[1]["buyuk"] is None     # aynı T geçmiş sayılmaz
    assert ol[2]["buyuk"] is True                                 # medyan(10, 5) = 7,5


def test_G_tek_kosu_korumasi(tmp_path, monkeypatch):
    monkeypatch.setattr(B, "SONUC", tmp_path / "b16_G.json")
    (tmp_path / "b16_G.json").write_text("{}", encoding="utf-8")
    km = KART["veri_muhru"]
    monkeypatch.setattr(B, "veri_muhru", lambda *a, **k: {"akd_geri_2511.csv": km["akd_geri_2511.csv"], "gecmis_manifest": km["gecmis_manifest"],
                                                          "akd_json_manifest": km["akd_json_manifest"], "gecmis_hisse": 30, "akd_json_dosya": 892})
    monkeypatch.setattr(B, "yukle_hepsi", lambda: pytest.fail("koruma veriyi yüklemeden durmalı"))
    assert B.main(["G"]) == 3


def test_muhur_farkli_ise_G_kosmaz(monkeypatch):
    monkeypatch.setattr(B, "veri_muhru", lambda *a, **k: {"akd_geri_2511.csv": "x", "gecmis_manifest": "y", "akd_json_manifest": "z",
                                                          "gecmis_hisse": 30, "akd_json_dosya": 892})
    monkeypatch.setattr(B, "yukle_hepsi", lambda: pytest.fail("mühür farklıyken veri yüklenmemeli"))
    assert B.main(["G"]) == 2


# ---------------------------------------------------------------- İ (ileri) sayımı: getirisiz, takas zinciri (a)/(b)/(c)
def _gecmis_yaz(kok, h, dosya, tarihler, bal):
    """tarihler yeniden eskiye ISO; bal {kod: {gün: bakiye}} → gecmis JSON (ilk değer bakiye, sonrakiler geriye fark, base36)."""
    (kok / "gecmis").mkdir(exist_ok=True)
    kur = {}
    for k, m in bal.items():
        seq = [m[d] for d in tarihler]
        kur[k] = ",".join(np.base_repr(v, 36) for v in [seq[0]] + [seq[j] - seq[j - 1] for j in range(1, len(seq))])
    js = {"kod": h, "tarihler": ",".join(d.replace("-", "") for d in tarihler), "kurumlar": kur}
    (kok / "gecmis" / f"{h}_gecmis_{dosya.replace('-', '')}.json").write_text(json.dumps(js), encoding="utf-8")


def _txt_yaz(kok, h, dosya, b2, b3, satir):
    (kok / "takas").mkdir(exist_ok=True)
    L = [f"H|{b2}|{b3}|9 Ara|16 Kas"] + [f"{k}|{b}|{d}|0|0" for k, (b, d) in satir.items()]
    (kok / "takas" / f"{h}_fintables_{dosya}.txt").write_text("\n".join(L) + "\n", encoding="utf-8")


def _ileri(tmp_path, tk, i=0, bugun=None, rows=(("MLB", 1000.0, None), ("IYM", -1000.0, None)), **kw):
    akd = {(tk[i], "THYAO"): list(rows)}
    return B.ileri_olaylar(akd, tk, bugun or tk[-1], raw=tmp_path, H=kw.pop("H", ()), **kw)


TKI = takvim_yap(30, bas=date(2026, 12, 17))          # İ takvimi (sentetik: hafta içi)


def test_ileri_a_secimi_b_ve_c_varken(tmp_path):
    T1, T2, T3 = TKI[1], TKI[2], TKI[3]
    _gecmis_yaz(tmp_path, "THYAO", T2, [T2, T1], {"MLB": {T2: 700, T1: 100}})              # (a) Δ 600
    _txt_yaz(tmp_path, "THYAO", T2, B.etiket(T2), B.etiket(T1), {"MLB": (999, 1)})         # (b) olsa Δ 1
    _gecmis_yaz(tmp_path, "THYAO", T3, [T3, T2, T1], {"MLB": {T3: 0, T2: 101, T1: 100}})   # (c) olsa Δ 1
    R = _ileri(tmp_path, TKI)
    o = R["olay"][0]
    assert (o["kaynak"], o["delta"], o["teyit"]) == ("a", 600, True) and R["kaynak"] == {"a": 1}
    assert "r" not in o and not any(k.startswith(("A", "K")) for k in o)       # getirisiz: fiyat alanı yok


def test_ileri_b_secimi_baslik_T2_ve_T1_uyarisi(tmp_path):
    T1, T2 = TKI[1], TKI[2]
    _txt_yaz(tmp_path, "THYAO", T2, B.etiket(T2), B.etiket(T1), {"MLB": (5000, 400)})
    R = _ileri(tmp_path, TKI)
    o = R["olay"][0]
    assert (o["kaynak"], o["delta"], o["teyit"]) == ("b", 400, False) and not R["uyari"]
    _txt_yaz(tmp_path, "THYAO", T2, B.etiket(T2), B.etiket(TKI[0]), {"MLB": (5000, 400)})   # 3. alan ≠ T+1: yalnız uyarı
    R = _ileri(tmp_path, TKI)
    assert R["olay"][0]["kaynak"] == "b" and R["uyari"]["b_baslik_T1_degil"] == 1 and not R["eleme"]
    assert B.etiket("2027-02-03") == "3 Şub" and B.etiket_esit("16 Ara", "2026-12-16") and not B.etiket_esit("16 Ara", "2026-11-16")


def test_ileri_b_baslik_uyusmazligi_c_ye_gecer(tmp_path):
    T1, T2, T3 = TKI[1], TKI[2], TKI[3]
    _txt_yaz(tmp_path, "THYAO", T2, B.etiket(T1), B.etiket(TKI[0]), {"MLB": (5000, 400)})  # başlık 2. alan T+1 (eski)
    _gecmis_yaz(tmp_path, "THYAO", T3, [T3, T2, T1], {"MLB": {T3: 0, T2: 800, T1: 100}})
    R = _ileri(tmp_path, TKI)
    assert (R["olay"][0]["kaynak"], R["olay"][0]["delta"]) == ("c", 700) and R["kaynak"] == {"c": 1}


def test_ileri_c_ilk_dosya_ve_T4_siniri(tmp_path):
    T1, T2, T3, T4, T5 = TKI[1:6]
    _gecmis_yaz(tmp_path, "THYAO", T5, [T5, T4, T3, T2, T1], {"MLB": {T5: 0, T4: 0, T3: 0, T2: 900, T1: 100}})
    R = _ileri(tmp_path, TKI, bugun=T5)                                   # T+5 dosyası kullanılmaz; T+4 < bugün → takas_gec
    assert R["olay"] == [] and R["eleme"]["takas_gec"] == 1 and R["bekliyor"] == []
    _gecmis_yaz(tmp_path, "THYAO", T4, [T4, T3, T2, T1], {"MLB": {T4: 0, T3: 0, T2: 300, T1: 100}})
    R = _ileri(tmp_path, TKI, bugun=T5)
    assert (R["olay"][0]["kaynak"], R["olay"][0]["delta"]) == ("c", 200)    # T+4 dahil
    _gecmis_yaz(tmp_path, "THYAO", T3, [T3, T2, T1], {"MLB": {T3: 0, T2: 600, T1: 100}})
    R = _ileri(tmp_path, TKI, bugun=T5)
    assert R["olay"][0]["delta"] == 500 and R["olay"][0]["dosya"].endswith(T3.replace("-", "") + ".json")   # İLK dosya


def test_ileri_hicbiri_takas_gec_atilir(tmp_path):
    R = _ileri(tmp_path, TKI, bugun=TKI[5])
    assert R["olay"] == [] and R["bekliyor"] == [] and R["eleme"] == {"takas_gec": 1}


def test_ileri_gelecek_T2_bekliyor_elenmez(tmp_path):
    for bugun in (TKI[1], TKI[2], TKI[4]):                                # T+2 gelecekte / bugün / T+4'e kadar (c) gelebilir
        R = _ileri(tmp_path, TKI, bugun=bugun)
        assert R["olay"] == [] and len(R["bekliyor"]) == 1 and not R["eleme"], bugun
    R = _ileri(tmp_path, TKI, i=3, bugun=TKI[3], rows=())                 # T akşam AKD henüz yok: olay dışı, eleme değil
    assert R["olay_disi"] == {"akd_bekliyor": 30, "akd_yok": 90} and not R["eleme"]   # 30 hisse × T=bugün; önceki 3 gün akd_yok


def test_ileri_2027_arife_elemesi(tmp_path):
    tk = B.ongoru_takvim("2027-01-04", "2027-12-31")
    beklenen = {"2027-03-04", "2027-03-05", "2027-03-08", "2027-03-12", "2027-10-26", "2027-10-27", "2027-10-28", "2027-11-01"}
    assert B.arife_T(tk, B.ARIFE_H_I) == beklenen                          # H+1 = bayram sonrası ilk işlem günü (TATIL atlanır)
    assert "2027-05-15" not in B.ARIFE_H_I                                # Kurban arifesi Cumartesi: seans yok
    for T, n in (("2027-03-12", 1), ("2027-03-03", 0), ("2027-11-01", 1), ("2027-11-02", 0)):
        R = B.ileri_olaylar({(T, "THYAO"): [("MLB", 1000.0, None)]}, tk, "2027-12-31", raw=tmp_path)
        assert R["eleme"].get("arife", 0) == n, T


def test_ileri_T_2026_12_17_oncesi_disarida(tmp_path):
    tk = takvim_yap(30, bas=date(2026, 12, 14))
    assert tk[2] == "2026-12-16" and tk[3] == "2026-12-17"
    akd = {(tk[2], "THYAO"): [("MLB", 1000.0, None)], (tk[3], "THYAO"): [("MLB", 1000.0, None)]}
    R = B.ileri_olaylar(akd, tk, tk[-1], raw=tmp_path)
    n_I = sum(d >= "2026-12-17" for d in tk)                             # yalnız T ≥ 17.12 (hisse, T) çiftleri taranır
    assert R["eleme"] == {"takas_gec": 1} and R["olay"] == [] and R["bekliyor"] == []     # 16.12 olayı hiçbir sayaçta yok
    assert sum(R["olay_disi"].values()) == 30 * n_I - 1


def test_ileri_bakis_ilerlemesi():
    gun = takvim_yap(25, bas=date(2027, 1, 4))
    ol = [dict(T=d, teyit=t, r=0.0) for d in gun[:21] for t in (True, False)] + [dict(T=gun[21], teyit=True, r=0.0)]
    s = B.gun_esli(ol, lambda o: o["teyit"], lambda o: not o["teyit"])
    b = B.bakis_ilerleme(s, [])
    assert len(s) == 21 and b["20"] == {"n": 21, "hedef": 20, "kesim": gun[19], "kesim_kesin": True}
    assert b["60"]["kesim"] is None and b["60"]["kesim_kesin"] is None
    assert B.bakis_ilerleme(s, [{"T": gun[5]}])["20"]["kesim_kesin"] is False   # kesimden önce bekleyen olay
    assert B.bakis_ilerleme(s, [{"T": gun[22]}])["20"]["kesim_kesin"] is True


def test_ileri_main_atomik_yazar_getirisiz(tmp_path, monkeypatch):
    T1, T2 = TKI[1], TKI[2]
    _gecmis_yaz(tmp_path, "THYAO", T2, [T2, T1], {"MLB": {T2: 700, T1: 100}})
    (tmp_path / "akd").mkdir()
    (tmp_path / "akd" / f"THYAO_akd_{TKI[0].replace('-', '')}.json").write_text(
        json.dumps({"kod": "THYAO", "gunler": {TKI[0]: [["MLB", 1000, 1, 1, 1], ["IYM", -1000, 1, 1, 1]]}}), encoding="utf-8")
    c = tmp_path / "a.csv"
    c.write_text("tarih,hisse,kurum,net_lot,maliyet,islem_lot,islem_tl\n", encoding="utf-8")
    for k, v in (("RAW", tmp_path), ("AKD_CSV", c), ("ILERI", tmp_path / "b16_ileri.json")):
        monkeypatch.setattr(B, k, v)
    monkeypatch.setattr(B, "akd_json_dosyalari", lambda d, raw=None: sorted(str(p) for p in (tmp_path / "akd").glob("*.json")))
    monkeypatch.setattr(B, "xu030_tarihleri", lambda a=None, b=None: TKI[:6])
    monkeypatch.setattr(B, "veri_muhru", lambda *a, **k: pytest.fail("İ, G veri mührüne bağlı değil"))
    assert B.main(["ileri", "--bugun", TKI[5]]) == 0
    r = json.load(open(tmp_path / "b16_ileri.json", encoding="utf-8"))
    assert (r["olay"], r["teyitli"], r["kaynak"]["a"], r["iki_kollu_gun"]) == (1, 1, 1, 0)
    assert not (tmp_path / "b16_ileri.tmp").exists() and "r" not in r["olaylar"][0] and r["getirisiz"] is True
