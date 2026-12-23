"""D5 ölçüsü: işaretler doğru mu, dünkü oran gerçekten dünden mi geliyor, hüküm eşikleri ön kayıttaki gibi mi."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import olcu_d5_ogleden as O


def test_uyum_isareti():
    assert O.uyum(.65, 1) > 0 > O.uyum(.35, 1)            # yukarı sürüklenmede alıcı çoksa destek
    assert O.uyum(.35, -1) > 0 > O.uyum(.65, -1)          # aşağı sürüklenmede satıcı çoksa destek


def test_olay_secimi_yalniz_karar_anini_kullanir():
    g = ["2025-01-02", "2025-01-03", "2025-01-06"]; f = lambda *v: pd.DataFrame({"XU030": v}, index=g, dtype=float)
    P = {"1230": f(101, 105, 109), "1430": f(109, 105, 101)}; H = {a: f(110, 110, 110) for a in P}; L = {a: f(100, 100, 100) for a in P}
    T = O.olaylar(P, H, L)
    assert T[["gun", "an", "yon"]].values.tolist() == [["2025-01-02", "1230", -1], ["2025-01-02", "1430", 1]]
    assert "kazanc" not in T


def test_egim_bilinen_iliskiyi_bulur():
    rng = np.random.default_rng(1); x = rng.normal(size=400); z = rng.normal(size=400)
    b, t, n = O.egim(x, 12 * x + 5 * z + rng.normal(size=400), z)
    assert n == 400 and abs(b - 12) < .3 and t > 20


def test_hukum_esikleri():
    iyi = {"egim": 14., "t": 2.4, "p_karma": .01, "kesif": (10., 1.5, 150), "sinama": (18., 1.6, 70), "fark_ga95": [2., 50.]}
    assert O.hukum(iyi, {"t": 3.}) == {"dun_aksam": "ILERI_TEST", "ayni_gun": "BELIRSIZ"}
    assert O.hukum({**iyi, "egim": -1.}, {"t": 1.9}) == {"dun_aksam": "RED", "ayni_gun": "RED"}
    assert O.hukum({**iyi, "t": 1.2}, {"t": 2.})["dun_aksam"] == "BELIRSIZ"
    assert O.hukum({**iyi, "t": .3, "fark_ga95": [-20., 14.]}, {"t": 2.})["dun_aksam"] == "RED"
