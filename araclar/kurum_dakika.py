"""Kurum kurum, dakika dakika AKD kaydi (07.11.2026, Bilal: "kim ne aldi, dakika dakika").
Kaynak: TAKAS_KOK/data/raw/anlik/<GUN>/seri/<HHMM>.json (gun basindan KUMULATIF {hisse: [[kurum, net_lot, net_tl]]}) + fiyat_1dk.json.
Kurumlar: MLB=BofA, YKR=Yapi Kredi, GRM=Garanti, IYM=Is Yatirim.
Cikti: C:/dev/_notlar/akd30/dakika/kurum_dakika/<GUN>.json (+ <GUN>.md ozet). LLM yok, ~2 sn/gun.
Kullanim: python kurum_dakika.py [GUN|--hepsi]
Satir: [HH:MM, kum_lot, kum_tl, dk_lot, dk_tl, fiyat]; dk_* = bir onceki kayitla fark (kayit bosluklarinda bosluk boyunca toplam).
"""
import json
import os
import sys
from pathlib import Path

KOK = Path(os.environ.get("TAKAS_KOK", "C:/dev/takas-analiz"))
CIKTI = Path("C:/dev/_notlar/akd30/dakika/kurum_dakika")
KURUM = {"MLB": "BofA", "YKR": "Yapı Kredi", "GRM": "Garanti", "IYM": "İş Yatırım"}


def gun_isle(gun: str) -> dict:
    kok = KOK / "data/raw/anlik" / gun
    dosyalar = sorted((kok / "seri").glob("*.json"))
    fiyat = json.loads((kok / "fiyat_1dk.json").read_text(encoding="utf-8")).get("f", {})
    out = {k: {} for k in KURUM}
    onceki: dict = {}
    hisseler: set = set()
    saatler = []
    for f in dosyalar:
        hhmm = f.stem
        t = f"{hhmm[:2]}:{hhmm[2:]}"
        saatler.append(t)
        d = json.loads(f.read_text(encoding="utf-8"))
        for h, satirlar in d.items():
            hisseler.add(h)
            m = {r[0]: (r[1], r[2]) for r in satirlar}
            for k in KURUM:
                lot, tl = m.get(k, (0, 0))
                p0 = onceki.get((k, h), (0, 0))
                fh = fiyat.get(h, {})
                px = fh.get(t)
                out[k].setdefault(h, []).append([t, lot, tl, lot - p0[0], tl - p0[1], px])
                onceki[(k, h)] = (lot, tl)
    # bosluklar (kayit yok): 1 dk adimdan buyuk
    def dk(t): return int(t[:2]) * 60 + int(t[3:])
    bosluk = [[a, b] for a, b in zip(saatler, saatler[1:]) if dk(b) - dk(a) > 1]
    return {"gun": gun, "kurumlar": KURUM, "alanlar": ["an", "kum_lot", "kum_tl", "dk_lot", "dk_tl", "fiyat"],
            "kayit_sayisi": len(saatler), "ilk": saatler[0], "son": saatler[-1], "kayit_bosluklari": bosluk,
            "hisse_sayisi": len(hisseler), "onceki": json.loads((kok / "fiyat_1dk.json").read_text(encoding="utf-8")).get("onceki", {}), "veri": out}


def ozet_md(r: dict, alarmlar: list) -> str:
    L = [f"# Kurum kurum dakika dakika AKD — {r['gun']}", "",
         f"Kaynak: canlı AKD dakika kaydı ({r['kayit_sayisi']} kayıt, {r['ilk']}–{r['son']}); kayıt boşlukları: "
         + (", ".join(f"{a}→{b}" for a, b in r["kayit_bosluklari"]) or "yok")
         + ". Net = alış − satış, gün başından kümülatif; mn = milyon TL.", ""]
    for k, ad in KURUM.items():
        v = r["veri"][k]
        sonlar = sorted(((h, s[-1][2]) for h, s in v.items()), key=lambda x: x[1])
        L += [f"## {ad} ({k})", "",
              "En çok alan: " + ", ".join(f"{h} {x/1e6:+.0f}" for h, x in sonlar[::-1][:6]) + " mn",
              "", "En çok satan: " + ", ".join(f"{h} {x/1e6:+.0f}" for h, x in sonlar[:6]) + " mn", "",
              "| Hisse | Gün net mn | En hızlı dakika | Dk net mn | O an fiyat | Alım yoğun saat | Satış yoğun saat |", "|---|---|---|---|---|---|---|"]
        for h, x in sorted(sonlar, key=lambda a: -abs(a[1]))[:12]:
            s = v[h]
            en = max(s, key=lambda a: abs(a[4]))
            sa = {}
            for a in s:
                sa[a[0][:2]] = sa.get(a[0][:2], 0) + a[4]
            al = max(sa, key=lambda z: sa[z]); st = min(sa, key=lambda z: sa[z])
            L.append(f"| {h} | {x/1e6:+.0f} | {en[0]} | {en[4]/1e6:+.1f} | {en[5] if en[5] is not None else '—'} | {al}:00 ({sa[al]/1e6:+.0f}) | {st}:00 ({sa[st]/1e6:+.0f}) |")
        # 30 hisse toplam, yarım saatlik
        blok = {}
        for h, s in v.items():
            for a in s:
                dkk = int(a[0][:2]) * 60 + int(a[0][3:]); b = f"{dkk//30*30//60:02d}:{dkk//30*30%60:02d}"
                blok[b] = blok.get(b, 0) + a[4]
        L += ["", "30 hisse toplamı, yarım saatlik net (mn TL): " + " · ".join(f"{b} {x/1e6:+.0f}" for b, x in sorted(blok.items())), ""]
        al_k = [a for a in alarmlar if a.get("kurum") == k]
        if al_k:
            L.append(f"Sayfadaki alarmlar ({len(al_k)}): " + "; ".join(f"{a['an']} {a['hisse']} {a['mesaj'][:90]}" for a in al_k[:10]))
            L.append("")
    return "\n".join(L)


def main(argv=None) -> int:
    argv = argv or sys.argv[1:]
    gunler = sorted(p.name for p in (KOK / "data/raw/anlik").iterdir() if (p / "seri").is_dir() and p.name >= "2026-11-02")
    if argv and argv[0] != "--hepsi":
        gunler = [argv[0]]
    CIKTI.mkdir(parents=True, exist_ok=True)
    for g in gunler:
        r = gun_isle(g)
        (CIKTI / f"{g}.json").write_text(json.dumps(r, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        # site dosyasi (kolonsal, kucuk): akd30_pano/gunluk/kurum/<GUN>.json -> akd30-kopyala -> /arsiv/akd30/gunluk/kurum/ -> /akd30-gun
        SITE = KOK / "data/raw/akd30_pano/gunluk/kurum"
        SITE.mkdir(parents=True, exist_ok=True)
        ts = sorted({a[0] for s in r["veri"]["MLB"].values() for a in s})
        site = {"gun": g, "t": ts, "kurumlar": KURUM, "bosluk": r["kayit_bosluklari"], "h": {}}
        for h in sorted(r["veri"]["MLB"]):
            e = {"p": [a[5] for a in r["veri"]["MLB"][h]], "o": r["onceki"].get(h)}  # o = onceki kapanis (% hesabi icin)
            for k in KURUM:
                s = r["veri"][k][h]
                e[k] = {"l": [a[1] for a in s], "t": [round(a[2] / 1000) for a in s]}
            site["h"][h] = e
        (SITE / f"{g}.json").write_text(json.dumps(site, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        alarmlar = []
        ap = KOK / "data/raw/akd30_pano/alarmlar.json"
        if ap.exists():
            alarmlar = [a for a in json.loads(ap.read_text(encoding="utf-8")) if str(a.get("id", "")).startswith(g)]
        (CIKTI / f"{g}.md").write_text(ozet_md(r, alarmlar), encoding="utf-8")
        print(f"kurum_dakika {g}: {r['kayit_sayisi']} kayıt, boşluk {len(r['kayit_bosluklari'])}, 4 kurum x {r['hisse_sayisi']} hisse")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
