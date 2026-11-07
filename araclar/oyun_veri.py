"""Oyun backtest veri seti (07.11.2026, Bilal): KCHOL, YKBNK, EKGYO icin dakikalik fiyat + yuzde + 4 kurum (BofA, Yapi Kredi, Garanti, Is Yatirim).
Kaynak: TAKAS_KOK/data/raw/anlik/<GUN>/{seri,seri_hacim}/<HHMM>.json + fiyat_1dk.json. Cikti: _notlar/akd30/dakika/oyun_backtest/veri/<HISSE>.csv + KAPSAM.md
Kullanim: python oyun_veri.py [--kurum MLB,YKR,GRM,IYM,AKM,...] [HISSE ...]   (tek gecis, ~1-2 dk; --kurum verilmezse 4 kurum, sutun adi = takma ad ya da kucuk harf kod)
Not: seri = kurumun gun basindan KUMULATIF NET (alis - satis) lot ve TL; dakikalik ayri alis/satis yok (yalniz gun sonu toplami tam.json'da).
Gunun ilk kaydinda dk_* bos (onceki kayit yok; kayit gun ortasinda basladiysa kum_* o ana kadarki birikimdir)."""
import csv
import json
import os
import sys
from pathlib import Path

KOK = Path(os.environ.get("TAKAS_KOK", "C:/dev/takas-analiz")) / "data/raw/anlik"
CIKTI = Path("C:/dev/_notlar/akd30/dakika/oyun_backtest/veri")
KURUM = {"MLB": "bofa", "YKR": "ykr", "GRM": "grm", "IYM": "iym"}
HISSELER = ["KCHOL", "YKBNK", "EKGYO"]


def dk(t):
    return int(t[:2]) * 60 + int(t[2:4])


def main(argv=None):
    global KURUM
    arg = list(argv or sys.argv[1:])
    if "--kurum" in arg:
        i = arg.index("--kurum"); kod = arg[i + 1].split(","); del arg[i:i + 2]
        KURUM = {k: KURUM.get(k, k.lower()) for k in kod}
    hisseler = arg or HISSELER
    CIKTI.mkdir(parents=True, exist_ok=True)
    gunler = sorted(p.name for p in KOK.iterdir() if (p / "seri").is_dir() and p.name >= "2026-11-02")
    kol = ["gun", "an", "bosluk_dk", "fiyat", "pct_onceki_kapanis", "hacim_kum_tl", "hacim_dk_tl"]
    for a in KURUM.values():
        kol += [f"{a}_kum_lot", f"{a}_kum_tl", f"{a}_dk_lot", f"{a}_dk_tl"]
    dosya = {h: (CIKTI / f"{h}.csv").open("w", newline="", encoding="utf-8") for h in hisseler}
    yaz = {h: csv.writer(dosya[h]) for h in hisseler}
    for h in hisseler:
        yaz[h].writerow(kol)
    kapsam = []
    for g in gunler:
        kok = KOK / g
        fj = json.loads((kok / "fiyat_1dk.json").read_text(encoding="utf-8"))
        durum = {h: {"on": {k: (0, 0) for k in KURUM}, "hon": 0, "ton": None, "px": None, "n": 0, "ilk": None, "son": None} for h in hisseler}
        for f in sorted((kok / "seri").glob("*.json")):
            hh = f.stem; t = f"{hh[:2]}:{hh[2:]}"
            d = json.loads(f.read_text(encoding="utf-8"))
            hf = kok / "seri_hacim" / f.name
            hv_all = json.loads(hf.read_text(encoding="utf-8")) if hf.exists() else {}
            for h in hisseler:
                if h not in d:
                    continue
                s = durum[h]; m = {r[0]: (r[1], r[2]) for r in d[h]}
                onceki = fj.get("onceki", {}).get(h)
                px = fj.get("f", {}).get(h, {}).get(t, s["px"])
                if px is not None:
                    s["px"] = px
                pct = round((px / onceki - 1) * 100, 3) if px and onceki else ""
                hv = hv_all.get(h, 0) or 0
                ilk = s["ton"] is None
                sat = [g, t, "" if ilk else dk(hh) - s["ton"], px if px is not None else "", pct, hv, "" if ilk else hv - s["hon"]]
                for k in KURUM:
                    lot, tl = m.get(k, (0, 0))
                    sat += [lot, tl, "" if ilk else lot - s["on"][k][0], "" if ilk else tl - s["on"][k][1]]
                    s["on"][k] = (lot, tl)
                yaz[h].writerow(sat); s["n"] += 1; s["hon"] = hv; s["ton"] = dk(hh)
                s["ilk"] = s["ilk"] or t; s["son"] = t
        kapsam.append((g, {h: (durum[h]["n"], durum[h]["ilk"], durum[h]["son"]) for h in hisseler}))
        print("gun", g, {h: durum[h]["n"] for h in hisseler}, flush=True)
    for fh in dosya.values():
        fh.close()
    L = ["# Oyun backtest verisi: kapsam", "", "| Gün | " + " | ".join(hisseler) + " |", "|---|" + "---|" * len(hisseler)]
    for g, v in kapsam:
        L.append(f"| {g} | " + " | ".join(f"{v[h][0]} kayıt ({v[h][1]}–{v[h][2]})" for h in hisseler) + " |")
    (CIKTI.parent / "KAPSAM.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
