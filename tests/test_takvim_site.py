"""Borsa takvimi iki dilde tutuluyor: akd30_viop.TATIL / YARIM (canlı döngü) ve sitedeki public/tazelik.js (24.12.2026).
Ayrışırsa site "canlı" derken döngü durur ya da tatilde "AKD hiç gelmedi" yazar. Yıl başında resmî takvim gelince ikisi birlikte güncellenir."""
import os
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import akd30_viop as V  # noqa: E402

SITE = Path(os.environ.get("PORTAL_PUBLIC", r"C:\dev\PORTAL\public")) / "tazelik.js"
if not SITE.is_file():
    pytest.skip("PORTAL/public yok", allow_module_level=True)


def _liste(ad: str) -> set[str]:
    govde = re.search(rf"const {ad} = \[(.*?)\];", SITE.read_text(encoding="utf-8"), re.S)
    assert govde, f"tazelik.js içinde {ad} listesi yok"
    return set(re.findall(r"'(\d{4}-\d{2}-\d{2})'", govde.group(1)))


def test_tatil_listesi_ayni():
    assert _liste("TATIL") == {str(g) for g in V.TATIL}


def test_yarim_gun_listesi_ayni():
    assert _liste("YARIM") == {g for g in V.YARIM if g >= "2026"}


def test_yarim_gun_bitisi_ayni():
    import datetime as dt
    m = re.search(r"seansBit = \(gun\) => \(YARIM\.includes\(gun\) \? '(\d\d):(\d\d)'", SITE.read_text(encoding="utf-8"))
    assert m and V.yarim_mola(dt.datetime(2027, 3, 8, int(m[1]), int(m[2]))) and not V.yarim_mola(dt.datetime(2027, 3, 8, int(m[1]), int(m[2]) - 1))
