"""Bilanço takvimini Fintables'tan tazeler (23.12.2026) -> veri/bilanco_tarih.txt. LLM yok, 1-2 sorgu, ~3 sn.

Neden: takvim 10.11.2026'da elle çekilmişti; 4Ç26 yayınları (Ocak-Mart 2027) hiç görünmeyecek, "bilanço tepki günü" uyarısı ve
ileri karnesi (firsat_karne) susacaktı. HALKB (04.01'de BIST30'a girer) satırı da yoktu.
Kurallar: kod listesi = dosyadakiler + evren.DONEMLER'deki bütün kodlar · yeni çeyrek ilk yayınla sütun olur · dolu hücre DEĞİŞMEZ
(düzeltilmiş tablo yayın anını ileri atabilir) · hata olursa dosyaya dokunulmaz.
Çağıran: aksam.cmd (pano'dan önce) ve akd30_canli ilk tur; ikisi de AYRI SÜREÇ (sorgu yapan modül canlı zincire girmez).
Kullanım: bilanco_tazele.py [--kuru]     Çıkış: 0 tamam · 3 bozuk/kesik yanıt · 5 ağ/429/jeton
"""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bilanco_takvim as bt  # noqa: E402
import evren  # noqa: E402

TAVAN = 300
AMAC = "AKD30 bilanço yayın takvimi"
AN = re.compile(r"^(20\d\d-\d\d-\d\dT\d\d:\d\d)")


def ceyrek_ad(yil: int, ay: int) -> str | None:
    return f"{yil}Q{ay // 3}" if ay in (3, 6, 9, 12) else None


def sorgular(ceyrek: list[str], tablo: dict, kodlar: list[str]) -> list[str]:
    """1) herkes için son bilinen çeyrekten SONRASI  2) satırı ya da hücresi eksik kodlar için bilinen çeyrekler."""
    def sql(kod, kosul):
        return ("SELECT hisse_senedi_kodu, yil, ay, yayinlanma_tarihi_utc FROM hisse_finansal_tablolari WHERE hisse_senedi_kodu IN ("
                + ", ".join(f"'{k}'" for k in kod) + f") AND ({kosul}) ORDER BY hisse_senedi_kodu, yil, ay LIMIT {TAVAN}")
    y1, q1 = int(ceyrek[-1][:4]), int(ceyrek[-1][-1])
    y0, q0 = int(ceyrek[0][:4]), int(ceyrek[0][-1])
    out = [sql(kodlar, f"yil > {y1} OR (yil = {y1} AND ay > {q1 * 3})")]
    eksik = [k for k in kodlar if k not in tablo or None in tablo[k][:-1]]
    if eksik:
        out.append(sql(eksik, f"yil > {y0} OR (yil = {y0} AND ay >= {q0 * 3})"))
    son_bos = [k for k in kodlar if k in tablo and tablo[k][-1] is None and k not in eksik]
    if son_bos:                                  # yayın sezonu: son çeyreği bekleyenler
        out.append(sql(son_bos, f"yil = {y1} AND ay = {q1 * 3}"))
    return out


def birlestir(ceyrek: list[str], tablo: dict, satirlar: list[dict], kodlar: list[str]) -> tuple[list[str], dict, list[str]]:
    """Yanıtı takvime işler -> (çeyrekler, tablo, eklenenler). Dolu hücre değişmez; girdiler bozulmaz."""
    gelen: dict[tuple[str, str], str] = {}
    for r in satirlar:
        q, m = ceyrek_ad(int(r["yil"]), int(r["ay"])), AN.match(str(r.get("yayinlanma_tarihi_utc") or ""))
        if q and m and q >= ceyrek[0]:
            gelen[(r["hisse_senedi_kodu"], q)] = m[1]
    yeni_c = sorted(set(ceyrek) | {q for _, q in gelen})
    yeni_t = {k: [dict(zip(ceyrek, tablo.get(k, []))).get(q) for q in yeni_c] for k in sorted(set(tablo) | set(kodlar))}
    ek = []
    for (k, q), an in sorted(gelen.items()):
        i = yeni_c.index(q)
        if k in yeni_t and yeni_t[k][i] is None:
            yeni_t[k][i] = an
            ek.append(f"{k} {q}")
    return yeni_c, yeni_t, ek


def main(argv=None, sorgu=None, yol: Path | None = None) -> int:
    import b18_anlik as b18                      # hız sınırlı istemci (aralık, 429 bekle-dene, kesik yanıt denetimi)
    kuru = "--kuru" in (sys.argv[1:] if argv is None else argv)
    if sorgu is None:
        os.environ.setdefault("FINTABLES_FREN", "1")
        if b18.FD_YOL not in sys.path:
            sys.path.insert(0, b18.FD_YOL)
        import fintables_dogrudan as fd
        sorgu = lambda s: fd.sorgu(s, AMAC)  # noqa: E731
    ist = b18.Istemci(sorgu)
    c, t = bt.oku(yol)
    kodlar = sorted(set(t) | {k for d in evren.DONEMLER for k in d[3]})
    try:
        sat = []
        for s in sorgular(c, t, kodlar):
            r = ist(s)
            if len(r) >= TAVAN:
                raise b18.HatHata(3, f"yanıt {len(r)} satır: tavana dayandı, kesik olabilir")
            sat += r
    except b18.HatHata as e:
        print(f"bilanco_tazele: HATA {e} (takvim değişmedi)")
        return e.kod
    c2, t2, ek = birlestir(c, t, sat, kodlar)
    if ek and not kuru:
        bt.yaz(c2, t2, yol)
    ozet = ", ".join(ek[:6]) + (f" +{len(ek) - 6}" if len(ek) > 6 else "")
    print(f"bilanco_tazele: {len(t2)} hisse, son çeyrek {c2[-1]}, " + (f"eklenen {len(ek)}: {ozet}" if ek else "yeni yayın yok") + (" (kuru)" if kuru else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
