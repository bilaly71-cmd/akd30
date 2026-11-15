"""S3 triyaj replay: kova kurali, hacim payi ve sayfa AYAR blogu esitligi."""
import json
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import akd30_triyaj_replay as R  # noqa: E402


def test_hacim_payi_tabanli_ve_artan():
    g = "2026-11-13"
    xs = [R.hacim_payi(g, m) for m in range(560, 1100, 5)]
    assert all(b >= a for a, b in zip(xs, xs[1:]))
    assert xs[0] == R.HACIM_TABAN and abs(R.hacim_payi(g, 1110) - 1.0) < 1e-9


def _yapay(n_dk=120, sicrayan="ZZZ"):
    ts = list(range(600, 600 + n_dk))
    S = {f"H{i:02d}": [5.0 + (i % 5) * 0.2] * n_dk for i in range(29)}
    # sicrayan hisse 10 dk yuksek, sonra tek dakikalik inis-cikislarla titrer
    S[sicrayan] = [5.0] * 10 + [20.0] * 10 + [20.0 if j % 2 else 5.0 for j in range(n_dk - 20)]
    return ts, S


def test_histerezis_titremeyi_bastirir():
    ts, S = _yapay()
    L_yok = R.kovala(ts, S, R.KURALLAR["B_dagilim"])
    L_var = R.kovala(ts, S, R.KURALLAR["F_kalici"])
    gec = lambda L: sum(1 for a, b in zip(L["ZZZ"], L["ZZZ"][1:]) if (a == 2) != (b == 2))
    assert gec(L_yok) > 20
    assert gec(L_var) <= 2


def test_mutlak_kural_esigi_baglamazsa_hep_ilk3():
    ts, S = _yapay(30)
    S = {k: [v + 10 for v in vs] for k, vs in S.items()}   # hepsi >= 9: maketteki gibi esik baglamiyor
    L = R.kovala(ts, S, R.KURALLAR["A_mutlak"])
    for i in range(len(ts)):
        assert sum(1 for k in L if L[k][i] == 2) == 3


def test_sessiz_gun_one_cikan_bos():
    ts = list(range(600, 660))
    S = {f"H{i:02d}": [3.0 + 0.01 * i] * 60 for i in range(30)}   # herkes ayni, taban alti
    L = R.kovala(ts, S, R.KURALLAR["F_kalici"])
    assert all(L[k][i] == 0 for k in L for i in range(60))


def test_sayfa_ayar_blogu_replay_ile_ayni():
    js = R.JS
    cikti = R.CIKTI
    if not (js.exists() and cikti.exists()):
        pytest.skip("akd30-triyaj.js ya da triyaj_replay.json yok")
    m = re.search(r"/\*AYAR\*/(.*?)/\*AYAR-SON\*/", js.read_text(encoding="utf-8"), re.S)
    assert m, "AYAR blogu yok"
    sayfa = json.loads(m.group(1))
    replay = json.loads(cikti.read_text(encoding="utf-8"))["ayar"]
    assert sayfa == replay, "akd30_triyaj_replay.py --yaz-js calistirilmali"
    assert set(R.KURALLAR[replay["ad"]]).issubset(sayfa)
