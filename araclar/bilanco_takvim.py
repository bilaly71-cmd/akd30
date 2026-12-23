"""Bilanço yayın takvimi dosyası (veri/bilanco_tarih.txt): okuma ve yazma. Ağ yok, stdlib (canlı döngü zincirinde).

Biçim: '#' başlık satırı çeyrek adlarını taşır (2024Q3,2024Q4,...); her satır KOD + çeyrek başına UTC yayın anı, bilinmeyen hücre '-'.
23.12.2026: çeyrek listesi eskiden firsat_gunluk içinde 2026Q3'te sabitti; 4Ç26 sütunu eklense bile sessizce kesilirdi.
Tazeleyen: bilanco_tazele.py (Fintables; akşam zinciri + canlı döngünün ilk turu, ayrı süreç)."""
from __future__ import annotations

import os
import re
from pathlib import Path

YOL = Path(__file__).resolve().parents[1] / "veri/bilanco_tarih.txt"
BASLIK = ("# Fintables hisse_finansal_tablolari.yayinlanma_tarihi_utc (UTC); bilanco_tazele.py doldurur, dolu hucre degismez, "
          "'-' = yayin yok. Satir: KOD ceyrekler ")
CEYREK = re.compile(r"\b20\d\dQ[1-4]\b")


def oku(yol: Path | None = None) -> tuple[list[str], dict[str, list[str | None]]]:
    """-> (çeyrekler, {kod: [UTC an ya da None, ...]}). Satır kısaysa sonu None; başlıktan uzunsa hata (sessiz kesme yok)."""
    ceyrek: list[str] = []
    tablo: dict[str, list[str | None]] = {}
    for ln in Path(yol or YOL).read_text(encoding="utf-8").splitlines():
        if ln.startswith("#"):
            ceyrek = CEYREK.findall(ln) or ceyrek
            continue
        p = ln.split()
        if not p:
            continue
        if len(p) - 1 > len(ceyrek):
            raise ValueError(f"{p[0]}: {len(p) - 1} tarih, başlıkta {len(ceyrek)} çeyrek")
        h = [None if x == "-" else x for x in p[1:]]
        tablo[p[0]] = h + [None] * (len(ceyrek) - len(h))
    return ceyrek, tablo


def yaz(ceyrek: list[str], tablo: dict[str, list[str | None]], yol: Path | None = None) -> None:
    yol = Path(yol or YOL)
    m = BASLIK + ",".join(ceyrek) + "\n" + "".join(f"{k} {' '.join(x or '-' for x in tablo[k])}\n" for k in sorted(tablo))
    g = yol.with_suffix(".tmp")
    g.write_text(m, encoding="utf-8")
    os.replace(g, yol)
