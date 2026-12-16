"""Hak takvimi tazeleme (O21, 16.12.2026): veri/d18_hak.json ← Fintables temettü + sermaye artırımı tabloları.

Neden: O13'teki tek seferlik çekim (d18_test.py hak_sql) üst sınırı 2026-11-30 sabitti → takvim 26.11'de bitiyordu;
B04/B15 puanlayıcıları Aralık-Şubat hak günlerini göremezdi. B15 kartı: "kaynak Fintables temettü / sermaye artırımı
tablosu, T−1 akşamı bilinen hali" → takvim her akşam tazelenebilir olmalı ve hangi satırın ne zaman bilindiği izlenmeli.

Kural:
  * Evren = mevcut dosyadaki kodlar ∪ evren.BIST30 ∪ olcu_b15.EVREN ∪ akd_geri_2511.csv hisseleri (D18 evreni).
  * Tarih ≥ 2025-01-01, ÜST SINIR YOK (ilan edilmiş gelecek tarihler de gelir).
  * Birleştirme ÜST KÜME: eski satır silinmez (D18 tek koşusu yeniden üretilebilir kalır). Fintables'tan düşen satır
    korunur ve 'kayboldu' diye raporlanır (iptal edilen dağıtım olabilir: elle bakılır).
  * Her satıra 'ilk' = ilk görüldüğü çekim zamanı (T−1 akşamı bilinen hali denetlenebilsin). Eski satırlar eski 'cekildi'.
  * Sunucu 300 satır tavanı: tablo başına sorgu ≥300 dönerse yıllara bölünür.
  * Yazım atomik (geçici dosya + replace). Okuyucu biçimi değişmez: {cekildi, satir: [{k, t, tur, ilk}]}.

Kullanım:  python araclar/hak_tazele.py [--kuru]     (--kuru: yazmaz, yalnız farkı gösterir)
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import os
import sys
import time
import urllib.error
from pathlib import Path

ARAC = Path(__file__).resolve().parent
VERI = ARAC.parent / "veri"
HEDEF = VERI / "d18_hak.json"
AKD_GERI = VERI / "akd_geri_2511.csv"
BAS = "2025-01-01"
TAVAN = 300
sys.path.insert(0, str(ARAC))
sys.path.insert(0, "C:/dev/PORTAL/bulten/v11")

TABLOLAR = (("temettu", "hisse_senedi_temettuler"), ("sermaye", "hisse_senedi_sermaye_artirimlari"))


def evren_kodlari(eski: list[dict]) -> list[str]:
    import evren
    import olcu_b15
    k = set(evren.BIST30) | set(olcu_b15.EVREN) | {r["k"] for r in eski}
    if AKD_GERI.exists():
        with AKD_GERI.open(encoding="utf-8") as f:
            k |= {r["hisse"] for r in csv.DictReader(f)}
    return sorted(k)


def _sorgu(sql: str) -> list[dict]:
    import fintables_dogrudan as fd
    for den in range(5):
        try:
            j = json.loads(fd.sorgu(sql, "AKD30 hak takvimi tazeleme (temettü + sermaye artırımı, B04/B15 hariç tutma)"))
            break
        except urllib.error.HTTPError as e:
            if e.code == 429 and den < 4:
                time.sleep(30 * (den + 1))
                continue
            raise
    else:
        raise RuntimeError("çekilemedi")
    sat = [s.strip().strip("|").split("|") for s in (j.get("table") or "").splitlines() if s.strip().startswith("|")]
    if len(sat) < 2:
        return []
    bas = [x.strip() for x in sat[0]]
    return [dict(zip(bas, (x.strip() for x in s))) for s in sat[2:]]


def _sql(tablo: str, tur: str, kodlar: list[str], a: str, b: str | None) -> str:
    k = ",".join(f"'{x}'" for x in kodlar)
    ust = f" AND tarih_europe_istanbul < DATE '{b}'" if b else ""
    return (f"SELECT hisse_senedi_kodu AS k, CAST(tarih_europe_istanbul AS text) AS t, '{tur}' AS tur "
            f"FROM {tablo} WHERE hisse_senedi_kodu IN ({k}) AND tarih_europe_istanbul >= DATE '{a}'{ust} "
            f"ORDER BY 1, 2 LIMIT {TAVAN}")


def cek(kodlar: list[str]) -> list[dict]:
    out: list[dict] = []
    for tur, tablo in TABLOLAR:
        r = _sorgu(_sql(tablo, tur, kodlar, BAS, None))
        if len(r) >= TAVAN:                         # tavan: yıllara böl (son dilim üst sınırsız)
            r, y = [], int(BAS[:4])
            while True:
                a, b = f"{y}-01-01", f"{y + 1}-01-01"
                son = y >= dt.date.today().year + 1
                p = _sorgu(_sql(tablo, tur, kodlar, a, None if son else b))
                if len(p) >= TAVAN:
                    raise RuntimeError(f"{tablo} {y}: tek yılda {TAVAN} satır tavanı")
                r += p
                if son:
                    break
                y += 1
                time.sleep(1.5)
        out += [{"k": x["k"], "t": str(x["t"])[:10], "tur": tur} for x in r]
        time.sleep(1.5)
    return out


def birlestir(eski: dict, yeni: list[dict], simdi: str) -> tuple[list[dict], list[dict], list[dict]]:
    """→ (satırlar, eklenen, kaybolan). Eski satırın 'ilk'i yoksa eski 'cekildi' yazılır."""
    anah = lambda r: (r["k"], r["t"], r["tur"])  # noqa: E731
    es = {anah(r): {**r, "ilk": r.get("ilk") or eski.get("cekildi") or simdi} for r in eski.get("satir", [])}
    ys = {anah(r): r for r in yeni}
    eklenen = [{**ys[a], "ilk": simdi} for a in ys if a not in es]
    kaybolan = [es[a] for a in es if a not in ys]
    hepsi = list(es.values()) + eklenen
    hepsi.sort(key=lambda r: (r["k"], r["t"], r["tur"]))
    return hepsi, eklenen, kaybolan


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--kuru", action="store_true", help="yazma, yalnız farkı göster")
    a = ap.parse_args(argv)
    eski = json.loads(HEDEF.read_text(encoding="utf-8")) if HEDEF.exists() else {"satir": []}
    kodlar = evren_kodlari(eski.get("satir", []))
    simdi = dt.datetime.now().isoformat(timespec="seconds")
    yeni = cek(kodlar)
    if not yeni:
        print("HATA: Fintables boş döndü, dosyaya dokunulmadı")
        return 2
    satir, eklenen, kaybolan = birlestir(eski, yeni, simdi)
    bugun = dt.date.today().isoformat()
    ileri = [r for r in satir if r["t"] >= bugun]
    print(f"evren {len(kodlar)} kod · Fintables {len(yeni)} satır · dosya {len(eski.get('satir', []))} → {len(satir)}")
    print(f"son tarih {max(r['t'] for r in satir)} · bugün ve sonrası {len(ileri)} satır")
    for r in eklenen:
        print(f"  + {r['k']:6} {r['t']} {r['tur']}")
    for r in kaybolan:
        print(f"  ! kayboldu (korundu) {r['k']:6} {r['t']} {r['tur']}")
    if a.kuru:
        print("KURU: yazılmadı")
        return 0
    gecici = HEDEF.with_suffix(".json.tmp")
    gecici.write_text(json.dumps({"cekildi": simdi, "satir": satir}, ensure_ascii=False), encoding="utf-8")
    os.replace(gecici, HEDEF)
    print(f"yazıldı → {HEDEF}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
