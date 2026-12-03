"""SİNYAL motoru koruyucuları (03.12.2026).
1) gelecek görme yok: teknik()/akis() m'den sonrası NaN'lanınca aynı değeri verir.
2) canlı takip (akd30_sinyal.takip) = backtest simülatörü (sinyal_lab.islem): aynı giriş, aynı çıkış nedeni, aynı brüt bp.
3) motor kural dosyası yokken kapalıdır (canlıya kanıtsız sinyal sızmaz).
"""
import math
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
L = pytest.importorskip("sinyal_lab")
import akd30_sinyal as S  # noqa: E402


@pytest.fixture(scope="module")
def ornek():
    P = L.panel()
    if not P:
        pytest.skip("panel önbelleği yok")
    k = sorted(P)[len(P) // 2]
    return P[k]


def _kes(sd, m):
    c = dict(sd)
    for a in ("P", "X", "H"):
        v = sd[a].copy(); v[m + 1:] = np.nan; c[a] = v
    Lm = sd["L"].copy(); Lm[:, m + 1:] = np.nan; c["L"] = Lm
    return c


def _esit(a, b):
    assert a.keys() == b.keys()
    for k in a:
        x, y = a[k], b[k]
        if isinstance(x, float) and math.isnan(x):
            assert isinstance(y, float) and math.isnan(y), k
        else:
            assert x == y, k


@pytest.mark.parametrize("m", [640, 700, 815, 1000])
def test_gelecek_gormez(ornek, m):
    _esit(L.teknik(ornek, m), L.teknik(_kes(ornek, m), m))
    _esit(L.akis(ornek, m), L.akis(_kes(ornek, m), m))


@pytest.mark.parametrize("m,yon,stop,hR,ufuk", [(650, 1, 30, 2, 60), (700, -1, 25, 1.5, 45), (900, 1, 40, 2, "kapanis")])
def test_takip_esit_islem(ornek, m, yon, stop, hR, ufuk):
    ref = L.islem(ornek, m, yon, stop, hR, ufuk)
    s = {"durum": "acik", "m": m, "yon": yon, "stop_bp": stop, "hedef_R": hR, "ufuk": ufuk, "giris": None}
    S.KAYIT, eski = Path(L.KOK / "_test_sinyal.jsonl"), S.KAYIT
    try:
        for t in range(m + 1, L.KAPANIS + 1):
            S.takip(s, ornek, t)
            if s["durum"] != "acik":
                break
    finally:
        Path(L.KOK / "_test_sinyal.jsonl").unlink(missing_ok=True)
        S.KAYIT = eski
    assert s["durum"] == "kapandi"
    assert s["giris"] == pytest.approx(ref["giris"])
    assert s["neden_cikis"] == ref["neden"]
    assert s["brut_bp"] == pytest.approx(ref["brut_bp"], abs=0.06)


def test_kural_yoksa_kapali(monkeypatch, tmp_path):
    monkeypatch.setattr(S, "KURAL", tmp_path / "yok.json")
    assert S.tur() == "sinyal kapalı"
