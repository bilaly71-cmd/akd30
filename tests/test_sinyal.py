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
def test_takip_esit_islem(ornek, m, yon, stop, hR, ufuk, tmp_path, monkeypatch):
    ref = L.islem(ornek, m, yon, stop, hR, ufuk)
    s = {"durum": "acik", "m": m, "yon": yon, "stop_bp": stop, "hedef_R": hR, "ufuk": ufuk, "giris": None}
    monkeypatch.setattr(S, "KAYIT", tmp_path / "sinyal.jsonl")   # canlı data/raw'a yazmaz (22.12)
    for t in range(m + 1, L.KAPANIS + 1):
        S.takip(s, ornek, t)
        if s["durum"] != "acik":
            break
    assert s["durum"] == "kapandi"
    assert s["giris"] == pytest.approx(ref["giris"])
    assert s["neden_cikis"] == ref["neden"]
    assert s["brut_bp"] == pytest.approx(ref["brut_bp"], abs=0.06)


def test_kural_yoksa_kapali(monkeypatch, tmp_path):
    monkeypatch.setattr(S, "KURAL", tmp_path / "yok.json")
    assert S.tur() == "sinyal kapalı | sinyal_kural FileNotFoundError"   # 23.12: kapalı kalma nedeni artık görünür


def test_son_dakika_ileri_doldurmaya_kanmaz():
    """15.12.2026 hatası: P gün sonuna kadar ileri dolduruluyor → son dakika hep 18:00 okunuyor, motor ilk turda
    günü bitirip sonra hiçbir dakikayı işlemiyordu (03-15.12 arası 0 sinyal). Son dakika = gerçek veri, saatle sınırlı."""
    P = np.full(L.KAPANIS + 11, 1.0)   # ileri doldurulmuş: her dakika dolu
    panel = {"AAA": {"P": P, "son": 700}, "BBB": {"P": P, "son": 702}}
    assert S.son_dakika(panel, "13:25") == 702          # gerçek veri 11:42'de bitiyor
    assert S.son_dakika(panel, "11:00") == 659          # saat veriden gerideyse saat kazanır
    assert S.son_dakika({"A": {"P": P, "son": 2000}}, "23:00") == L.KAPANIS


def test_ileri_atlamis_durum_sifirlanir(monkeypatch, tmp_path):
    """Hatanın bıraktığı son_m=1080 durumu gün içinde görülürse gün baştan kurulur (motor kör kalmaz)."""
    import datetime as dt, json
    gun = dt.date.today().isoformat()
    monkeypatch.setattr(S, "DURUM", tmp_path / "durum.json")
    monkeypatch.setattr(S, "CIKTI", tmp_path / "smot.json")
    monkeypatch.setattr(S, "KAYIT", tmp_path / "kayit.jsonl")
    (tmp_path / "durum.json").write_text(json.dumps({"gun": gun, "acik": [], "kapanan": [], "bekleyen": {},
                                                     "gorulen": [], "son_m": 1080}), encoding="utf-8")
    P = np.full(L.KAPANIS + 11, 1.0)
    monkeypatch.setattr(S, "canli_panel", lambda g: {"AAA": {"P": P, "X": P, "son": 700}})
    goruldu = []
    monkeypatch.setattr(S, "adim", lambda d, panel, m, kr, als: goruldu.append(m) or [])
    monkeypatch.setattr(S, "alarm_listesi", lambda g: [])
    S.tur("13:25")
    assert goruldu and goruldu[0] == L.ACILIS + 15 and goruldu[-1] == 700
    assert json.loads((tmp_path / "durum.json").read_text(encoding="utf-8"))["son_m"] == 700
