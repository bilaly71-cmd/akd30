"""17.12.2026: açığa satış günlük beslemesi (araclar/aciga_doldur.py): yalnız ekleme, tam gün, sağlama, kırpma kalkanı. Ağsız."""
import sys
from datetime import date
from pathlib import Path

import pytest

ARACLAR = Path(__file__).resolve().parents[1] / "araclar"
sys.path.insert(0, str(ARACLAR))

import aciga_doldur as AD  # noqa: E402

KOD = ("AAA", "BBB", "CCC")


def r(d, k, o):
    return {"d": d, "k": k, "o": o}


def test_csv_oku_ve_satir_bicimi():
    var, son = AD.csv_oku("tarih,kod,oran\n2026-12-15,AAA,0.11273\n2026-12-16,AAA,0.1\n2026-12-15,BBB,0.2\n")
    assert ("2026-12-16", "AAA") in var and son == {"AAA": "2026-12-16", "BBB": "2026-12-15"}
    assert AD.satir("2026-12-16", "AAA", 0.1) == "2026-12-16,AAA,0.10000"
    assert AD.satir("2026-12-16", "AAA", 0.112734) == "2026-12-16,AAA,0.11273"


def test_tam_gun_eklenir_eksik_taze_gunde_durur():
    s = [r("2026-12-16", k, 0.1) for k in KOD] + [r("2026-12-17", "AAA", 0.1), r("2026-12-17", "BBB", 0.1)] \
        + [r("2026-12-18", k, 0.1) for k in KOD]
    out, eklenen, bekle = AD.secilecek(s, KOD, set(), date(2026, 12, 18), set())
    assert eklenen == ["2026-12-16"] and len(out) == 3 and "2026-12-17 eksik 1 kod (CCC)" in bekle   # 18.12 de beklenir


def test_eksik_eski_gun_eldekiyle_ve_var_olan_satir_tekrarlanmaz():
    s = [r("2026-12-01", "AAA", 0.1), r("2026-12-01", "BBB", 0.2), r("2026-12-02", "AAA", 0.3),
         r("2026-12-02", "BBB", 0.3), r("2026-12-02", "CCC", None)]
    out, eklenen, bekle = AD.secilecek(s, KOD, {("2026-12-01", "AAA")}, date(2026, 12, 17), set())
    assert out == ["2026-12-01,BBB,0.20000", "2026-12-02,AAA,0.30000", "2026-12-02,BBB,0.30000"] and bekle is None


def test_yeni_kod_tamlik_sartina_girmez():
    s = [r("2026-12-16", "AAA", 0.1), r("2026-12-16", "BBB", 0.1)]
    out, eklenen, bekle = AD.secilecek(s, KOD, set(), date(2026, 12, 16), {"CCC"})
    assert eklenen == ["2026-12-16"] and bekle is None


def test_saglama():
    s = [r("2026-12-16", "AAA", 0.1), r("2026-12-16", "BBB", 0.2)]
    assert AD.sagla(s, [{"d": "2026-12-16", "n": 2, "s": 0.3}], KOD) == []
    assert AD.sagla(s, [{"d": "2026-12-16", "n": 3, "s": 0.3}], KOD)          # satır sayısı tutmuyor
    assert AD.sagla(s, [{"d": "2026-12-16", "n": 2, "s": 0.31}], KOD)         # toplam tutmuyor
    assert AD.sagla(s + [r("2026-12-17", "AAA", 0.1)], [{"d": "2026-12-16", "n": 2, "s": 0.3}], KOD)   # gün eksik


@pytest.mark.parametrize("eski", ["tarih,kod,oran\n2026-12-15,AAA,0.10000\n", "tarih,kod,oran\n2026-12-15,AAA,0.10000"])
def test_yaz_yalniz_ekler(tmp_path, eski):
    p = tmp_path / "aciga_gunluk.csv"
    p.write_bytes(eski.encode("utf-8"))
    AD.yaz(p, eski, ["2026-12-16,AAA,0.20000"])
    yeni = p.read_bytes().decode("utf-8")
    assert yeni.startswith(eski) and yeni.endswith("2026-12-16,AAA,0.20000\n") and "\r" not in yeni
    assert not (tmp_path / "aciga_gunluk.csv.yeni").exists()


class SahteFD:
    def __init__(self, n=10):
        self.n, self.cagri = n, []

    def tablo(self, sql, amac):
        self.cagri.append(sql)
        if "COUNT(*)" in sql:
            return []
        return [r("2026-12-16", "AAA", 0.1)] * self.n


def test_cek_dilim_ve_kirpma_kalkani():
    fd = SahteFD()
    AD.cek(fd, KOD, "2026-12-01", "2026-12-20")
    satir = [s for s in fd.cagri if "COUNT(*)" not in s]
    assert len(satir) == 3                                                       # 9 + 9 + 1 gün
    assert "> DATE '2026-12-01'" in satir[0] and "<= DATE '2026-12-10'" in satir[0] and "> DATE '2026-12-19'" in satir[2]
    with pytest.raises(RuntimeError, match="KIRPMA"):
        AD.cek(SahteFD(n=300), KOD, "2026-12-01", "2026-12-05")
