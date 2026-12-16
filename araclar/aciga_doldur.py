"""Açığa satış günlük beslemesi (17.12.2026; D18T ileri testi AKD30-D18T-SATICI-1612 + izleme 'aciga' bloğu).

veri/aciga_gunluk.csv (tarih,kod,oran) dosyasına YALNIZ eksik günleri ekler. Kaynak Fintables gunluk_aciga_satis_istatistikleri,
MCP'siz doğrudan uç (C:/dev/PORTAL/bulten/v11/fintables_dogrudan.py; OAuth jetonu ~/.fintables_mcp/token.json, YENİLEME YOK:
~7 günde bir 'fintables_dogrudan.py giris'). Tanım W4 (15.12, A19 geri doldurma) ile aynı: oran = ROUND(açığa TL / toplam TL, 5).
Evren: evren.BIST30 (tek kaynak). Evrene yeni giren kodun geçmişi (z penceresi için) son 30 takvim gününden doldurulur.
Bu geçmiş eski günlerin D18T listesine GİRMEZ: olcu_d18t T listesini T'nin dönem evreniyle süzer ve defterde dondurur.

Kalkanlar (look-ahead ve sessiz kırpma):
- Var olan satır ASLA değişmez: yeni metin eski metinle başlar (startswith denetimi), geçici dosya + os.replace.
- Gün yalnız TAM ise eklenir (evrendeki her kodun satırı var). Eksik kodlu gün ESKI_GUN takvim gününden eskiyse eldekiyle eklenir
  (kod işlem görmemiş). İlk eksik-ve-taze günde durulur: sonraki günler de beklenir (dosya kronolojik kalır).
- Sunucu 300 satır tavanı (LIMIT ne yazılırsa yazılsın, O13): DILIM günlük parçalar; parça 300 satır dönerse YAZMADAN durur.
- Sağlama: ayrı toplam sorgusu her gün COUNT(*) ve SUM(oran) verir; betiğin satırlarıyla tutmazsa YAZMADAN durur.
Çıkış kodu: 0 tamam (yeni gün olsun olmasın) · 2 jeton yok/bitti · 3 kırpma/sağlama hatası. Akşam hattında ayrı satır, hattı durdurmaz.
Kullanım: python araclar/aciga_doldur.py [--kuru] [--bit YYYY-MM-DD]
"""
from __future__ import annotations

import argparse
import datetime as dt
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import evren as EV  # noqa: E402

AKD = Path(__file__).resolve().parents[1]
CSV = AKD / "veri/aciga_gunluk.csv"
DOGRUDAN = Path("C:/dev/PORTAL/bulten/v11")
DILIM = 9            # takvim günü; 30 kod × ≤7 işlem günü = ≤210 satır < 300
TAVAN = 300
ESKI_GUN = 5         # eksik kodlu gün bu kadar takvim günü eskiyse kesinleşmiş sayılır
GECMIS_GUN = 30      # evrene yeni giren kod için geri doldurma derinliği (z penceresi 10 işlem günü)
AMAC = "akd30 açığa satış günlük beslemesi (D18T ileri test, aciga_doldur.py)"
SAGLAMA_TOL = 5e-6


# ---------------------------------------------------------------- saf parçalar (testle sınanır)
def csv_oku(metin: str) -> tuple[set, dict]:
    """(var olan (tarih, kod) kümesi, {kod: son tarih})."""
    var, son = set(), {}
    for s in metin.splitlines()[1:]:
        p = s.strip().split(",")
        if len(p) == 3 and not s.startswith("#"):
            var.add((p[0], p[1]))
            son[p[1]] = max(son.get(p[1], p[0]), p[0])
    return var, son


def satir(d: str, k: str, o: float) -> str:
    return f"{d},{k},{o:.5f}"


def secilecek(satirlar: list[dict], kodlar: tuple, var: set, bugun: dt.date, yeni_kod: set) -> tuple[list[str], list[str], str | None]:
    """Fintables satırlarından eklenecekler. Döner: (csv satırları, eklenen günler, bekleme nedeni ya da None).
    satirlar: [{'d': 'YYYY-MM-DD', 'k': KOD, 'o': oran}] (o None/boş olan atılır)."""
    gun: dict[str, dict[str, float]] = {}
    for r in satirlar:
        if r.get("o") in (None, "", "NULL") or r.get("k") not in kodlar:
            continue
        gun.setdefault(str(r["d"])[:10], {})[r["k"]] = float(r["o"])
    out, eklenen = [], []
    for d in sorted(gun):
        kod = gun[d]
        eski_kodlar = [k for k in kodlar if k not in yeni_kod]
        tam = all(k in kod for k in eski_kodlar) if eski_kodlar else True
        yas = (bugun - dt.date.fromisoformat(d)).days
        if not tam and yas < ESKI_GUN:
            eksik = sorted(k for k in eski_kodlar if k not in kod)
            return out, eklenen, f"{d} eksik {len(eksik)} kod ({','.join(eksik[:5])}{'…' if len(eksik) > 5 else ''}), {yas} gün; bekleniyor"
        yeni = [satir(d, k, kod[k]) for k in sorted(kod) if (d, k) not in var]
        if yeni:
            out += yeni
            eklenen.append(d)
    return out, eklenen, None


def sagla(satirlar: list[dict], toplam: list[dict], kodlar: tuple) -> list[str]:
    """Satırlardan gün başı (n, Σoran) ile ayrı toplam sorgusunu karşılaştırır; uyuşmazlık listesi (boş = tamam)."""
    a: dict[str, list] = {}
    for r in satirlar:
        if r.get("o") in (None, "", "NULL") or r.get("k") not in kodlar:
            continue
        x = a.setdefault(str(r["d"])[:10], [0, 0.0])
        x[0] += 1
        x[1] += float(r["o"])
    b = {str(r["d"])[:10]: (int(float(r["n"])), float(r["s"])) for r in toplam if r.get("s") not in (None, "", "NULL")}
    hata = []
    for d in sorted(set(a) | set(b)):
        if d not in a or d not in b or a[d][0] != b[d][0] or abs(a[d][1] - b[d][1]) > SAGLAMA_TOL:
            hata.append(f"{d}: satır {a.get(d)} / toplam {b.get(d)}")
    return hata


def yaz(yol: Path, eski: str, yeni_satirlar: list[str]) -> None:
    """Yalnız sona ekler; eski metin bayt bayt korunur (denetimli), atomik değiştirme."""
    govde = eski if eski.endswith("\n") or not eski else eski + "\n"
    yeni = govde + "".join(s + "\n" for s in yeni_satirlar)
    if not yeni.startswith(eski):
        raise RuntimeError("eski metin korunmadı")
    gecici = yol.with_suffix(".csv.yeni")
    with open(gecici, "w", encoding="utf-8", newline="\n") as f:
        f.write(yeni)
    os.replace(gecici, yol)


# ---------------------------------------------------------------- Fintables
def _sql_satir(kodlar, bas: str, bit: str) -> str:
    k = ",".join(f"'{x}'" for x in kodlar)
    return ("SELECT tarih_europe_istanbul AS d, hisse_senedi_kodu AS k, "
            "ROUND(aciga_satis_hacmi_tl / NULLIF(toplam_islem_hacmi_tl, 0), 5) AS o "
            f"FROM gunluk_aciga_satis_istatistikleri WHERE hisse_senedi_kodu IN ({k}) "
            f"AND tarih_europe_istanbul > DATE '{bas}' AND tarih_europe_istanbul <= DATE '{bit}' "
            "AND toplam_islem_hacmi_tl > 0 ORDER BY tarih_europe_istanbul, hisse_senedi_kodu LIMIT 300")


def _sql_toplam(kodlar, bas: str, bit: str) -> str:
    k = ",".join(f"'{x}'" for x in kodlar)
    return ("SELECT tarih_europe_istanbul AS d, COUNT(*) AS n, "
            "SUM(ROUND(aciga_satis_hacmi_tl / NULLIF(toplam_islem_hacmi_tl, 0), 5)) AS s "
            f"FROM gunluk_aciga_satis_istatistikleri WHERE hisse_senedi_kodu IN ({k}) "
            f"AND tarih_europe_istanbul > DATE '{bas}' AND tarih_europe_istanbul <= DATE '{bit}' "
            "AND toplam_islem_hacmi_tl > 0 GROUP BY tarih_europe_istanbul ORDER BY tarih_europe_istanbul LIMIT 300")


def cek(FD, kodlar, bas: str, bit: str) -> tuple[list[dict], list[dict]]:
    """(bas, bit] arası satırlar + gün toplamları, DILIM günlük parçalarla. Kırpılırsa RuntimeError."""
    satirlar, toplam = [], []
    a = dt.date.fromisoformat(bas)
    b = dt.date.fromisoformat(bit)
    while a < b:
        c = min(a + dt.timedelta(days=DILIM), b)
        r = FD.tablo(_sql_satir(kodlar, a.isoformat(), c.isoformat()), AMAC)
        if len(r) >= TAVAN:
            raise RuntimeError(f"KIRPMA: {a}..{c} {len(r)} satır (sunucu tavanı {TAVAN})")
        satirlar += r
        toplam += FD.tablo(_sql_toplam(kodlar, a.isoformat(), c.isoformat()), AMAC)
        a = c
    return satirlar, toplam


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--kuru", action="store_true", help="yazmadan ne ekleneceğini göster")
    ap.add_argument("--bit", default=None, help="son gün (varsayılan bugün)")
    a = ap.parse_args(argv)
    bugun = dt.date.today()
    bit = a.bit or bugun.isoformat()
    kodlar = tuple(EV.BIST30)
    eski = CSV.read_text(encoding="utf-8")
    var, son = csv_oku(eski)
    son_gun = max(son.values()) if son else "2025-01-01"
    yeni_kod = {k for k in kodlar if k not in son}
    sys.path.insert(0, str(DOGRUDAN))
    try:
        import fintables_dogrudan as FD
    except ImportError as e:
        print(f"aciga_doldur: HATA doğrudan uç yüklenemedi ({e})")
        return 2
    try:
        satirlar, toplam = cek(FD, tuple(k for k in kodlar if k not in yeni_kod), son_gun, bit)
        if yeni_kod:
            bas_y = (dt.date.fromisoformat(son_gun) - dt.timedelta(days=GECMIS_GUN)).isoformat()
            s2, t2 = cek(FD, tuple(sorted(yeni_kod)), bas_y, bit)
            satirlar += s2
    except RuntimeError as e:
        m = str(e)
        print(f"aciga_doldur: {m[:200]}" + (" → 'python C:/dev/PORTAL/bulten/v11/fintables_dogrudan.py giris'" if "TOKEN" in m else ""))
        return 2 if "TOKEN" in m else 3
    hata = sagla([r for r in satirlar if r.get("k") not in yeni_kod], toplam, kodlar)
    if hata:
        print("aciga_doldur: SAĞLAMA TUTMADI, yazılmadı: " + " | ".join(hata[:5]))
        return 3
    out, eklenen, bekle = secilecek(satirlar, kodlar, var, bugun, yeni_kod)
    if out and not a.kuru:
        yaz(CSV, eski, out)
    durum = "KURU (yazılmadı)" if a.kuru else "yazıldı"
    print(f"aciga_doldur {bugun}: önceki son gün {son_gun} · +{len(out)} satır, {len(eklenen)} gün "
          f"({', '.join(eklenen) or '-'}) {durum if out else ''}".rstrip()
          + (f" · yeni kod {sorted(yeni_kod)}" if yeni_kod else "") + (f" · {bekle}" if bekle else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
