"""D11 (GELISIM_4x20.md:97): karnede güç/MDE satırı + D16 varyans azaltma. Hüküm alanı değişmez (ön kayıt)."""
from __future__ import annotations

import copy
import math
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import akd30_kitap as ak  # noqa: E402
import karne_olcu as K  # noqa: E402
import sinyal_lab as SL  # noqa: E402

S = K.sozlesme()


# ---------------------------------------------------------------- formül
def test_mde_formul_kesin_sayilar():
    # 4_basari.md:56-60: G1 sdG 38,4 → MDE@20 ≈ 24 bp; +5 bp için 462 gün (α 0,05), 1.111 gün (t≥3,5; 24.12'ye dek t≥3: 869); tablo sdG'yi yuvarlıyor (±1 gün)
    g = K.guc(38.4, 20)
    assert g["mde"] == pytest.approx(2.80 * 38.4 / math.sqrt(20)) and round(g["mde"]) == 24
    assert abs(g["gerek_gun"] - 462) <= 1 and g["gerek_gun"] == math.ceil((2.80 * 38.4 / 5) ** 2)
    assert abs(K.guc(38.4, 20, z=K.KAPI_T + K.Z_80)["gerek_gun"] - 1111) <= 1
    assert K.Z_GUC == pytest.approx(1.96 + 0.84, abs=1e-9)
    # evren 35,8 → ~400 gün (gereken gün ~%13 az, GELISIM_4x20_ayrinti.md:893)
    assert abs(K.guc(35.8, 20)["gerek_gun"] - 402) <= 1


@pytest.mark.parametrize("sd,n", [(None, 20), (0.0, 20), (-3.0, 20), (float("nan"), 20), (10.0, 1), (10.0, 0), (10.0, None)])
def test_mde_sinir_durumlari(sd, n):
    assert K.guc(sd, n) == {"mde": None, "gerek_gun": None}


def test_mde_hedef_sifir_ve_olcek():
    assert K.guc(10.0, 25, hedef=0)["gerek_gun"] is None
    assert K.guc(10.0, 25)["mde"] == pytest.approx(2.80 * 10 / 5)              # √25 = 5
    assert K.guc(10.0, 100)["mde"] == pytest.approx(K.guc(10.0, 25)["mde"] / 2)  # 4 kat gün → yarı MDE


def test_sinyal_lab_guc_alan_ayni_formul():
    gp = [12.0, -30.0, 45.0, 3.0, -8.0, 20.0]
    o = SL.guc_alan(gp, "kn_")
    sd = float(np.std(gp, ddof=1))
    assert o["kn_sdG"] == round(sd, 1) and o["kn_mde"] == round(K.guc(sd, len(gp))["mde"], 1)
    assert o["kn_gerek_gun"] == K.guc(sd, len(gp))["gerek_gun"]
    assert SL.guc_alan([5.0]) == {} and SL.guc_alan([5.0, 5.0]) == {"sdG": 0.0}


# ---------------------------------------------------------------- karne_olcu.olcu: birim gün portföyü (olay sd'si değil)
def _olay(gun, fz, sira=0, fiyat=40.0, **ek):
    o = {"gun": gun, "fz": float(fz), "sira": sira, "fiyat": fiyat, "ham": None, "h06": None, "r06": None} | ek
    o["kayma"], o["adim_bp"] = K.kayma_bp(fiyat, S), K.adim_bp(fiyat, S)
    return o


def test_olcu_mde_gun_sd_ile():
    ol = [_olay("2026-12-01", 10, 1), _olay("2026-12-01", 30, 2), _olay("2026-12-02", 0, 1), _olay("2026-12-02", 20, 2),
          _olay("2026-12-03", 30, 1), _olay("2026-12-03", 50, 2)]
    d = K.olcu(ol, S)
    sdG = float(np.std([20, 10, 40], ddof=1))
    assert d["sdG"] == pytest.approx(sdG) and d["mde_n"] == pytest.approx(2.80 * sdG / math.sqrt(3))
    assert d["mde_n"] != pytest.approx(2.80 * d["sd_olay"] / math.sqrt(3))   # olay sd'si kullanılmıyor
    assert d["gerek_gun"] == math.ceil((2.80 * sdG / 5) ** 2) and d["hedef_bp"] == 5.0
    assert d["mde20"] == pytest.approx(2.80 * sdG / math.sqrt(20))           # eski alan aynen


def test_varyans_azalt_evren_ve_cuped():
    rng = np.random.default_rng(7)
    ol = []
    for i in range(40):
        g = f"2026-11-{i % 28 + 1:02d}" if i < 28 else f"2026-12-{i - 27:02d}"
        piyasa, x = rng.normal(0, 30), rng.normal(0, 20)
        ol.append(_olay(g, 5 + piyasa + 0.8 * x + rng.normal(0, 5), 1, fz_ev=5 + 0.3 * piyasa + rng.normal(0, 5), on=x))
    v = K.varyans_azalt(ol)
    assert v["ev"]["n"] == 40 and v["ev"]["sdG_ev"] < v["ev"]["sdG_xu"] and v["ev"]["gerek_gun_ev"] < v["ev"]["gerek_gun_xu"]
    assert v["cv"]["theta"] == pytest.approx(0.8, abs=0.35) and v["cv"]["sdG_cv"] < v["cv"]["sdG_ham"]
    assert K.varyans_azalt([_olay("2026-12-01", 1)]) == {}


def test_kontrol_degiskeni_karar_ani_sonrasini_okumaz(monkeypatch):
    """Sızıntı yok: 'on' yalnız m−61 → m−1; karar anı m ve sonrası değişse de on aynı kalır."""
    def fiyat(sicrama: float) -> dict:
        f = {}
        for h in ("AAA", "BBB", "XU030"):
            f[h] = {f"{m // 60:02d}:{m % 60:02d}": 100.0 + (0.01 * m if h == "AAA" else 0.0) for m in range(600, 1091)}
        for m in range(700, 1091):     # karar anı m = 700 ve sonrası
            f["AAA"][f"{m // 60:02d}:{m % 60:02d}"] += sicrama
        return f
    out = []
    for s in (0.0, 50.0):
        monkeypatch.setattr(K, "_FC", {"2026-12-01": fiyat(s)})
        monkeypatch.setattr(K, "_DKC", {})
        monkeypatch.setattr(K, "_EVC", {})
        o = {"hs": "AAA", "m": 700, "yon": 1}
        K._ek_gunici(o, "2026-12-01", 701, 761)
        out.append(o["on"])
    assert out[0] == pytest.approx(out[1]) and out[0] == pytest.approx(1e4 * ((100 + 6.99) / (100 + 6.39) - 1))


# ---------------------------------------------------------------- kitap: hüküm alanı DEĞİŞMEZ (eşitlik)
def _r(gunler, fz, bos=None):
    return [(g, f, None, 40.0) + (() if bos is None else (b,)) for g, f, b in zip(gunler, fz, bos or [None] * len(fz))]


@pytest.mark.skipif(ak.KO is None, reason="karne_olcu yok")
@pytest.mark.parametrize("k", ["G1", "G3", "L1"])
def test_kitap_guc_hukmu_degistirmez(k):
    gun = [f"2026-11-{i:02d}" for i in range(1, 26)] + [f"2026-12-{i:02d}" for i in range(1, 6)]
    fz = [float(15 + (i * 7) % 23 - 9) for i in range(30)]
    S_ = ak._sozlesme()
    r = _r(gun, fz)
    d = ak._seri(r, k == "L1", S_)
    kb = ak.KESIF_BITIS.get(k)
    oos = ak._seri([x for x in r if x[0] > kb], k == "L1", S_) if kb else d
    d["hukum_alan"] = ak.hukum_alani(k, d) or "fz_bp"
    d["durum"] = ak.hukum(d, oos, k)
    once = copy.deepcopy(d)
    ek = ak._guc_d13(k, r, d, kb, S_)
    assert d == once                                           # yan alan hesabı karneyi değiştirmez
    assert ak.hukum(d | ek, oos, k) == once["durum"]           # yan alanlar eklense de hüküm aynı
    g = ek["guc_ayr"]
    assert g["alan"] == d["hukum_alan"] and g["gun"] == 30 and g["mde"] is not None and g["gerek_gun"] >= 1
    kompakt = ak._gk(d | ek)
    assert kompakt["guc"] == [g["sdG"], g["gun"], g["mde"], g["gerek_gun"]] and "bos" not in kompakt


@pytest.mark.skipif(ak.KO is None, reason="karne_olcu yok")
def test_kitap_l1_evren_yan_yana():
    gun = [f"2026-12-{i:02d}" for i in range(1, 11)]
    r = [(g, float(f), float(f) * 0.4 + 1, 40.0) for g, f in zip(gun, [30, -50, 80, -20, 10, 60, -70, 40, -10, 20])]
    ev = ak._guc_d13("L1", r, {"hukum_alan": "kayma_net_gp_bp"}, None, ak._sozlesme())["guc_ayr"]["ev"]
    assert ev["gun"] == 10 and ev["sdG_ev"] < ev["sdG_xu"]
