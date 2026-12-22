import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import olcu_fren as F  # noqa: E402


def _V(n=40, hisse=0.0):
    V = {f"K{i}": np.full(1100, 100.0) for i in range(n)}
    x = np.full(1100, 100.0); x[660:] = 100 * (1 + hisse); V["X"] = x
    return V


def test_isaretli_dusunce_arti():
    w = F._pencere(_V(hisse=-0.01), 600, 700, "X", [f"K{i}" for i in range(40)])
    assert w["r"] == pytest.approx(100) and w["mfe"] == pytest.approx(100) and w["mae"] == pytest.approx(0)


def test_kontrol_az_ya_da_fiyat_yok():
    assert F._pencere(_V(n=10), 600, 700, "X", [f"K{i}" for i in range(10)]) is None
    assert F._pencere(_V(), 600, 700, "YOK", [f"K{i}" for i in range(40)]) is None
    assert F._pencere(_V(), 1090, 1090, "X", [f"K{i}" for i in range(40)]) is None


def test_kendi_kontrolu_olmaz():
    assert F._pencere(_V(hisse=-0.01), 600, 700, "X", ["X"] + [f"K{i}" for i in range(40)])["nk"] == 40


def test_gun_degeri_kural_esit():
    ol = [{"k": "L2", "gun": "g", "r": 10.0}] * 9 + [{"k": "G1", "gun": "g", "r": 30.0}] + [{"k": "G1", "gun": "h", "r": 5.0}]
    assert F.gun_degeri(ol) == {"g": 20.0, "h": 5.0}


def test_bakistan_once_getiri_basilmaz(monkeypatch, capsys):
    cag = []
    monkeypatch.setattr(F, "olaylar", lambda **k: cag.append(k) or [{"gun": f"2026-12-{d}", "k": "G1"} for d in range(23, 30)])
    monkeypatch.setattr(F, "_bugun", lambda: "2027-01-10"); monkeypatch.setattr(sys, "argv", ["x"])
    F.main()
    assert all(k.get("getiri") is False for k in cag) and "bakış 20 (" not in capsys.readouterr().out


@pytest.mark.parametrize("ort,t,yari,b,bek", [(12, 5.0, [9, 15], 40, "KABUL"), (12, 4.0, [9, 15], 40, "BELİRSİZ"), (12, 5.0, [-1, 25], 40, "BELİRSİZ"),
                                             (-1, -0.2, [-1, -1], 20, "BELİRSİZ"), (-1, -0.2, [-1, -1], 40, "RED"), (2, 0.8, [1, 3], 80, "RED"),
                                             (9, 3.0365, [8, 10], 80, "BELİRSİZ"), (0.04, 1.2, [0.04, 0.04], 40, "BELİRSİZ")])
def test_hukum(ort, t, yari, b, bek):
    assert F.hukum({"olay": 500, "_ham": {"ort": ort, "tG": t, "yari": yari}}, b, 4.88 if b == 40 else 3.04) == bek


def test_fiyatsiz_gun_bakisa_sayilmaz(monkeypatch, capsys):
    gun = [f"2027-01-{d:02d}" for d in range(1, 21)]
    monkeypatch.setattr(F, "olaylar", lambda bas=None, getiri=True: [{"gun": g, "k": "G1", "r": 1.0} for g in (gun[3:] if getiri else gun)])
    monkeypatch.setattr(F, "_bugun", lambda: "2027-03-01"); monkeypatch.setattr(sys, "argv", ["x"])
    F.main()
    assert "→" not in capsys.readouterr().out
