"""B12 (O31): b12_bireysel bütünlük kapıları + akd30_olgu.bireysel_pay eşik/ilk geçiş/T+2 eşlemesi."""
import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import akd30_olgu as o  # noqa: E402
import b12_bireysel as b  # noqa: E402


def _seri(n=260, sicrama_i=None, d=3.0):
    t0 = dt.date(2025, 1, 1)
    out, v = [], 40.0
    for i in range(n):
        v += 0.05 if i % 2 else -0.05
        if sicrama_i is not None and i >= sicrama_i:
            v2 = v + d
        else:
            v2 = v
        out.append(((t0 + dt.timedelta(days=i)).isoformat(), round(v2, 2)))
    return out


def test_dogrula_kod_uyusmazligi_yazmaz():
    s, h, _ = b.dogrula("ASELS", {"istek": "THYAO", "seri": [["2025-01-01", 1.0]] * 300}, {})
    assert s is None and "uyuşmuyor" in h


def test_dogrula_bos_gun_atilir_ve_capraz():
    ham = [[f"2025-{1 + i // 28:02d}-{1 + i % 28:02d}", 40.0 + i * 0.1] for i in range(250)]
    ham[10][1] = None
    s, h, cc = b.dogrula("X", {"istek": "X", "seri": ham}, {ham[-1][0]: ham[-2][1]})
    assert h is None and len(s) == 249 and cc["onceki"] == 1


def test_dogrula_ozetle_eslesmezse_yazmaz():
    ham = [[f"2025-{1 + i // 28:02d}-{1 + i % 28:02d}", 40.0] for i in range(250)]
    s, h, _ = b.dogrula("X", {"istek": "X", "seri": ham}, {ham[-1][0]: 55.0})
    assert s is None and "eşleşme yok" in h


def test_es_seri_yakalanir():
    a = [["d%03d" % i, float(i)] for i in range(80)]
    assert b.es_seri({"A": a, "B": list(a)}) == [("A", "B")]


def test_seans_saatinde_calismaz():
    assert b.calistir(["X"], simdi=dt.datetime(2026, 12, 17, 11, 0), cekici=lambda *a: {}) == 2


def test_bireysel_pay_ilk_gecis_ve_T2():
    s = _seri(sicrama_i=255)
    takvim = [t for t, _ in s]
    r = o.bireysel_pay(takvim, ["X"], takvim, {"X": s})
    assert len(r) == 1                      # sıçrama 5 gün eşik üstünde kalsa da tek satır (ilk geçiş)
    x = r[0]
    assert x["takas"] == takvim[255] and x["gun"] == takvim[253]   # T = D - 2 işlem günü
    assert x["delta"] > 0 and "Bireysel pay 5g +" in x["metin"] and "bireysele" in x["aciklama"]
    assert o.NOT_B12 in x["aciklama"]


def test_bireysel_pay_arifede_takas_yok():
    """19.03.2026 arife: 23.03 takası 17.03 işlemleridir (18.03 değil); 24.03 takası 18 ve 19.03 birlikte."""
    from akd30_viop import TATIL
    takvim = [d.isoformat() for d in (dt.date(2025, 3, 3) + dt.timedelta(days=i) for i in range(500)) if d.weekday() < 5 and d not in TATIL]
    for D, T, Tbas in (("2026-03-23", "2026-03-17", "12.03"), ("2026-03-24", "2026-03-19", "13.03"), ("2026-03-18", "2026-03-16", "10.03")):
        i = takvim.index(D)
        s = [(t, 40.0 + (0.05 if j % 2 else -0.05) + (3.0 if j >= i else 0.0)) for j, t in enumerate(takvim)]
        r = o.bireysel_pay(takvim, ["X"], takvim, {"X": s})
        assert [(x["takas"], x["gun"]) for x in r] == [(D, T)]
        assert Tbas in r[0]["aciklama"].split("işlemleri")[0], r[0]["aciklama"]


def test_bireysel_pay_esik_alti_ve_az_gecmis_satir_yok():
    s = _seri(sicrama_i=255, d=0.3)        # 0,3 puan < taban 0,5
    t = [a for a, _ in s]
    assert o.bireysel_pay(t, ["X"], t, {"X": s}) == []
    s2 = _seri(n=150, sicrama_i=145)       # < 200 gözlem: eşik yok
    t2 = [a for a, _ in s2]
    assert o.bireysel_pay(t2, ["X"], t2, {"X": s2}) == []
