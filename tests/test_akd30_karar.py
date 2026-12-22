"""22.12: kitap.karar. En önemli sınav: 'tutmuyor' kuralı hiçbir satır, kapıyı geçmeyen kural FIRSAT üretmez."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import akd30_karar as KR  # noqa: E402
import akd30_kitap as AK  # noqa: E402
import seans_dogrula as SD  # noqa: E402


def _d(durum, fz=20.0, t=3.5, net=True):
    s = {"n": 90, "gun": 25, "isabet": .6, "fz_bp": fz, "t": t, "kayma_net_gp_bp": fz, "t_kn": t, "kn_gun": 25}
    return {**s, "oos": dict(s), "durum": durum, "hukum_alan": "kayma_net_gp_bp" if net else "fz_bp"}


L = [{"k": k, "hs": h, "mlb": 3, "ters": 2, "seri": 4} for k, h in (("L1", "AAA"), ("L2", "BBB"), ("L3", "CCC"))]
G = [{"k": k, "hs": h, "an": "11:00", "p15": 1, "vr": 3, "acilis_fark": -1} for k, h in (("G1", "DDD"), ("G2", "EEE"), ("G3", "FFF"))]


@pytest.mark.parametrize("durum", ["tutmuyor", "belirsiz", "izleme"])
def test_kapiyi_gecmeyen_firsat_uretmez(durum):
    r = KR.karar("2026-12-22", "11:05", L, G, {k: _d(durum) for k in KR.NEDEN})
    assert not [s for s in r["satir"] if s["tur"] == "FIRSAT"] and "FIRSAT yok" in r["ozet"]
    if durum == "tutmuyor":
        assert r["satir"] == []
    assert not {"AAA", "CCC", "FFF"} & {s["h"] for s in r["satir"]}


def test_gecen_uzun_kural_firsat_ve_net_sart():
    kr = {k: _d("tutmuyor") for k in KR.NEDEN}
    assert [s["tur"] for s in KR.karar("g", "11:05", L, G, {**kr, "L1": _d("tutuyor")})["satir"]] == ["FIRSAT"]
    assert KR.tur("L1", _d("tutuyor", net=False)) == "IZLE"      # maliyet ölçülemediyse fırsat değil
    assert KR.tur("L1", _d("tutuyor", fz=-1)) == "IZLE"


def test_fren_bastirir_ve_pencere_kapaninca_duser():
    kr = {**{k: _d("tutmuyor") for k in KR.NEDEN}, "L1": _d("tutuyor"), "G1": _d("belirsiz")}
    g = [{**G[0], "hs": "AAA"}]
    s = KR.karar("g", "11:59", L[:1], g, kr)["satir"]
    assert len(s) == 1 and s[0]["tur"] == "FREN" and s[0]["k"] == ["G1", "L1"]
    assert KR.karar("g", "12:00", [], g, kr)["satir"] == [] == KR.karar("g", "18:10", [], g, kr)["satir"]
    assert KR.tur("G1", _d("belirsiz", fz=-2)) == "IZLE"
    assert KR.tur("G2", _d("belirsiz")) == "IZLE"      # işaretsiz hisseden farkı yok (22.12)


def test_gercek_karne_karari():
    if not AK.ARSIV.exists():
        pytest.skip("arşiv yok")
    kr = AK.karne()
    r = AK.gorunum("2026-12-21", "15:00", {"xu030_gun_bp": 1, "gunici": [{**x, "an": "14:55"} for x in G], "liste": None})
    for s in r["karar"]["satir"]:
        assert all(kr[k]["durum"] != "tutmuyor" for k in s["k"])
        assert s["tur"] != "FIRSAT" or any(kr[k]["durum"] == "tutuyor" for k in s["k"])
    assert not {x["k"] for x in r["yarin"] + r["gunici"]} & {k for k in kr if kr[k]["durum"] == "tutmuyor"}


def test_a02_ag_kesintisi_faz_hatasi_sayilmaz():
    b = ["[10:46:27] profil boş, devam", "[10:46:50] hata: Error: Page.goto: net::ERR_CONNECTION_TIMED_OUT at x", "[10:50] 30/30 hisse, 27.0 sn"]
    assert SD.profil_atlama(b) == [] and SD.profil_atlama([b[0], b[2]])
