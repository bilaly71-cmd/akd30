"""xu030_gunluk: eksik gün eklenir, eski satıra dokunulmaz, seansı bitmemiş gün ve bozuk satır yazılmaz, kaynak düşerse dosya aynı kalır."""
import datetime as dt
import json
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import xu030_gunluk as X  # noqa: E402

HAM = "Date,Open,Close\n2026-12-18,13740.18,13918.55\n2026-12-21,13992.77,14054.83\n"
SATIR = [{"zaman_utc": "2026-12-20T21:00:00.000Z", "acilis": "1", "kapanis": "1"},          # 21.12: zaten var
         {"zaman_utc": "2026-12-21T21:00:00.000Z", "acilis": "14043.22", "kapanis": "13855.29"},
         {"zaman_utc": "2026-12-22T21:00:00.000Z", "acilis": "13891.68", "kapanis": "13892.73"}]
AN = lambda *a: dt.datetime(*a, tzinfo=X.IST)


def test_beklenen_gun():
    assert X.beklenen(AN(2026, 12, 23, 18, 0)) == dt.date(2026, 12, 22)
    assert X.beklenen(AN(2026, 12, 23, 18, 30)) == dt.date(2026, 12, 23)
    assert X.beklenen(AN(2026, 12, 28, 9, 0)) == dt.date(2026, 12, 25)


def test_tazele(tmp_path):
    y = tmp_path / "xu.csv"; y.write_text(HAM, encoding="utf-8")
    assert X.tazele(y, AN(2026, 12, 23, 17, 0), lambda q: SATIR) == 1          # 23.12 seansı sürüyor
    assert y.read_text(encoding="utf-8") == HAM + "2026-12-22,14043.22,13855.29\n"
    assert X.tazele(y, AN(2026, 12, 23, 19, 0), lambda q: SATIR) == 1
    assert X.tazele(y, AN(2026, 12, 23, 19, 0), lambda q: 1 / 0) == 0           # güncelse istek atılmaz
    assert y.read_text(encoding="utf-8").count("\n") == 5


def test_kaynak_duserse_dosya_ayni(tmp_path, capsys):
    y = tmp_path / "xu.csv"; y.write_text(HAM, encoding="utf-8")
    def dus(q): raise OSError("504")
    assert X.tazele(y, AN(2026, 12, 23, 19, 0), dus) == 0
    assert X.tazele(y, AN(2026, 12, 23, 19, 0), lambda q: [{"zaman_utc": "2026-12-21T21:00:00Z", "acilis": None, "kapanis": "5"}]) == 0
    assert y.read_text(encoding="utf-8") == HAM and "tazelenemedi" in capsys.readouterr().err


def test_uzat_acilis_tanimi():
    x = pd.DataFrame({"o": [100.0], "h": [105.0], "l": [99.0], "c": [104.0]}, index=pd.to_datetime(["2026-12-18"]))
    ek = pd.DataFrame({"Open": [90.0, 110.0], "Close": [91.0, 103.0]}, index=pd.to_datetime(["2026-12-18", "2026-12-21"]))
    a, b = X.uzat(x, ek=ek), X.uzat(x, acilis="kapanis", ek=ek)
    assert list(a.loc["2026-12-21"]) == [110.0, 110.0, 103.0, 103.0] and list(b.loc["2026-12-21"]) == [104.0, 104.0, 103.0, 103.0]
    assert a.loc["2026-12-18", "c"] == 104.0 and len(x) == 1                     # var olan gün ve girdi değişmez


def test_csv_kapanislari_resmi_gunluk_mumla_ayni():
    """05.11.2026 satırı 14169,91'de kalmıştı; kapanış 14101,00 (Fintables günlük ve saatlik, Yahoo)."""
    c = pd.read_csv(X.CSV).set_index("Date").Close
    assert c["2026-11-05"] == 14101.0 and c.index.is_unique and c.index.is_monotonic_increasing
    m = {r[0]: r[4] for r in json.loads((X.CSV.parent / "b06_mum.json").read_text(encoding="utf-8"))["xu030"]}     # d, açılış, yüksek, düşük, kapanış
    ort = [g for g in c.index if g in m]
    assert len(ort) > 400 and not {g: (c[g], m[g]) for g in ort if abs(c[g] - m[g]) > 1}
    # 24.12: 25.12.2024 ve 25.12.2025 eksikti (ilk kaynak Yahoo o günleri yazmamış); ertesi günün getirisi iki günlük çıkıyordu
    assert not [g for g in m if c.index[0] <= g <= c.index[-1] and g not in c.index]
