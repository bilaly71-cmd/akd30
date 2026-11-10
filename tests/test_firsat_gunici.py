import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import firsat_gunici as gi  # noqa: E402


def test_sonuc_hedef_stop_sure():
    fa = np.array([100.0] + [100.0 + 0.1 * k for k in range(1, 70)])
    assert gi.sonuc(fa, 0, 1)[1] == "hedef"             # +0,6% gelir
    assert gi.sonuc(fa, 0, -1, 0.004) == (-0.004, "stop")  # kisa: yukari gidince stop, getiri -stop
    d = np.full(70, 100.0)
    assert gi.sonuc(d, 0, 1)[1] == "sure"
    assert gi.sonuc(d[:30], 0, 1) is None                 # ufuk yetmiyor


def test_canli_pencere_disi():
    T = np.arange(8 * 60, 8 * 60 + 100)
    k = {"kons_ort": 0, "kons_std": 1, "gp_ort": 0, "gp_std": 1, "skor_ust": 1, "skor_alt": -1, "hz_min": 0.8, "vol60_medyan": 0.01, "hedef": 0.006, "stop": 0.004}
    c = gi.canli(T, {}, k)
    assert c["uzun"] == [] and c["kisa"] == [] and "disi" in c["not"]


def test_karne_bos(tmp_path, monkeypatch):
    monkeypatch.setattr(gi, "KAYIT", tmp_path / "yok.jsonl")
    r = gi.karne({"dondurma": "2026-11-10", "stop": 0.004})
    assert r["puanlanan"] == 0 and "bekliyor" in r["durum"]
