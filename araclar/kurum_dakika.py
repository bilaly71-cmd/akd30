"""Kurum kurum, dakika dakika AKD kaydi (07.11.2026, Bilal: "kim ne aldi, dakika dakika").
Kaynak: TAKAS_KOK/data/raw/anlik/<GUN>/seri/<HHMM>.json (gun basindan KUMULATIF {hisse: [[kurum, net_lot, net_tl]]}) + fiyat_1dk.json.
Kurumlar: MLB=BofA, YKR=Yapi Kredi, GRM=Garanti, IYM=Is Yatirim.
Cikti: C:/dev/_notlar/akd30/dakika/kurum_dakika/<GUN>.json (+ <GUN>.md ozet). LLM yok, ~2 sn/gun.
Kullanim: python kurum_dakika.py [GUN|--hepsi]   |   seans ici: --canli [GUN] [--yollama]  (akd30_canli her turda canli_tur cagirir)
Satir: [HH:MM, kum_lot, kum_tl, dk_lot, dk_tl, fiyat]; dk_* = bir onceki kayitla fark (kayit bosluklarinda bosluk boyunca toplam).
08.11 canli: ayni site dosyasi (lot'suz) seansta 5 dk'da bir POST /api/akd30/kurum -> /akd30-gun "Bugun · canli". Geri alma:
akd30_canli.py'deki "kurum_dakika.canli_tur" blogunu sil (sayfa veri gelmeyince canli sekmesini gostermez).
"""
import hashlib
import json
import os
import sys
import urllib.error
import urllib.request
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
    tum: dict = {}   # 08.11: {hisse: {kurum: [kum_tl ...]}} tüm kurumlar, kayıt sırasıyla (kayıtta yoksa son bilinen); "diğer oyuncular"
    for f in dosyalar:
        hhmm = f.stem
        t = f"{hhmm[:2]}:{hhmm[2:]}"
        saatler.append(t)
        d = json.loads(f.read_text(encoding="utf-8"))
        for h, satirlar in d.items():
            hisseler.add(h)
            m = {r[0]: (r[1], r[2]) for r in satirlar}
            j = len(out["MLB"].get(h, ())) + 1   # bu kayıttan sonra hissenin dizi boyu (4 kurum dizisiyle hizalı)
            th = tum.setdefault(h, {})
            for kk, (_, ktl) in m.items():
                th.setdefault(kk, [])
            for kk, s in th.items():
                s.extend([s[-1] if s else 0] * (j - 1 - len(s)))
                s.append(m[kk][1] if kk in m else (s[-1] if s else 0))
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
            "hisse_sayisi": len(hisseler), "onceki": json.loads((kok / "fiyat_1dk.json").read_text(encoding="utf-8")).get("onceki", {}), "veri": out,
            "_tum": tum}


def _ad(kod: str) -> str:
    try:
        sys.path.insert(0, str(KOK))
        from takas_radar.kurum_adi import kisa_ad30
        return kisa_ad30(kod)
    except Exception:  # noqa: BLE001
        return kod


def site_dosyasi(r: dict, lot: bool = True, ek: int = 3, alarmlar: list | None = None) -> dict:
    """Sayfa dosyası (kolonsal, bin TL). 08.11: h[HISSE].x = 4 sabit kurum dışında o hissenin günün EN BÜYÜK 3 oyuncusu
    (gün içi en büyük |kümülatif net| ≥ 1 mn; dakikalık), adlar = kod → kısa ad, alarm = o günün AKD30 alarmları
    [an, hisse, kurum adı, tip, önem, mesaj]. lot=False: canlı yayın (sayfa lot dizisini kullanmıyor; boyut ~yarı)."""
    ts = sorted({a[0] for s in r["veri"]["MLB"].values() for a in s})
    site = {"gun": r["gun"], "t": ts, "kurumlar": KURUM, "bosluk": r["kayit_bosluklari"], "h": {}}
    adlar: dict = {}
    for h in sorted(r["veri"]["MLB"]):
        kendi = [a[0] for a in r["veri"]["MLB"][h]]
        # 08.11: hisse bir kayıtta yoksa dizileri genel saat ekseni ts'ye hizala (kümülatif: son bilinen; fiyat: yok)
        if kendi == ts:
            hz = lambda a, bos=None: a  # noqa: E731
        else:
            yer = {t: i for i, t in enumerate(kendi)}
            def hz(a, bos=0):
                out, son = [], bos
                for t in ts:
                    if t in yer:
                        son = a[yer[t]]
                        out.append(son)
                    else:
                        out.append(None if bos is None else son)
                return out
        e = {"p": hz([a[5] for a in r["veri"]["MLB"][h]], None), "o": r["onceki"].get(h)}  # o = onceki kapanis (% hesabi icin)
        for k in KURUM:
            s = r["veri"][k][h]
            e[k] = {"t": hz([round(a[2] / 1000) for a in s])}
            if lot:
                e[k]["l"] = hz([a[1] for a in s])
        th = (r.get("_tum") or {}).get(h) or {}
        if ek and th and all(len(s) == len(kendi) for s in th.values()):
            aday = sorted(((max(abs(v) for v in s), kk) for kk, s in th.items() if kk not in KURUM), reverse=True)[:ek]
            x = {kk: hz([round(v / 1000) for v in th[kk]]) for m, kk in aday if m >= 1e6}   # 1 mn altı oyuncu değil
            if x:
                e["x"] = x
                for kk in x:
                    adlar.setdefault(kk, _ad(kk))
        site["h"][h] = e
    site["adlar"] = adlar
    if alarmlar is not None:
        site["alarm"] = [[a.get("an"), a.get("hisse"), a.get("kurum_adi") or a.get("kurum") or "", a.get("tip"), a.get("onem"),
                          (a.get("mesaj") or "")[:220]] for a in alarmlar if a.get("hisse")][-400:]
    return site


def _alarmlar(gun: str) -> list:
    ap = KOK / "data/raw/akd30_pano/alarmlar.json"
    try:
        return [a for a in json.loads(ap.read_text(encoding="utf-8")) if str(a.get("id", "")).startswith(gun)]
    except (OSError, ValueError):
        return []


def canli_tur(gun: str, gonder: bool = True, zaman_asimi: float = 20) -> str:
    """08.11 (Bilal: "seans içinde de dakika dakika görmek istiyorum"): bugünün kurum dakika dosyası → POST /api/akd30/kurum
    (worker tek KV anahtarı akd30:kurum; /akd30-gun "Bugün · canlı"). İçerik değişmediyse yollamaz (KV yazma tasarrufu).
    akd30_canli.tur() her turda çağırır; hata döngüyü durdurmaz (çağıran yakalar)."""
    if not (KOK / "data/raw/anlik" / gun / "seri").is_dir():
        return "kurum: seri yok"
    r = gun_isle(gun)
    site = site_dosyasi(r, lot=False, alarmlar=_alarmlar(gun))
    site["saat"] = r["son"]
    # fark kodlama: kümülatif diziler yerine dakikalık fark (çoğu 0/küçük) → ham boyut ~yarı; sayfa "fark":1 görünce toplar
    fk = lambda a: [a[0]] + [y - x for x, y in zip(a, a[1:])] if a else a  # noqa: E731
    for e in site["h"].values():
        for k in KURUM:
            e[k]["t"] = fk(e[k]["t"])
        for kk in e.get("x", {}):
            e["x"][kk] = fk(e["x"][kk])
    site["fark"] = 1
    govde = json.dumps(site, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    pano = KOK / "data/raw/akd30_pano"
    pano.mkdir(parents=True, exist_ok=True)
    iz =hashlib.sha1(govde).hexdigest()
    izf = pano / "kurum_canli.iz"
    if izf.exists() and izf.read_text(encoding="utf-8").strip() == iz:
        return f"kurum {r['son']} aynı"
    (pano / "kurum_canli.json").write_bytes(govde)
    if not gonder:
        return f"kurum {r['son']} ({len(govde) // 1024} KB, yollanmadı)"
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import akd30_portal
    sir = akd30_portal._env("AKD30_YAZ_ANAHTAR")
    if not sir:
        return "kurum: AKD30_YAZ_ANAHTAR yok"
    url = akd30_portal._env("AKD30_PORTAL_URL", "https://portal.bilaly71.workers.dev").rstrip("/") + "/api/akd30/kurum"
    istek = urllib.request.Request(url, data=govde, method="POST", headers={
        "authorization": "Bearer " + sir, "content-type": "application/json", "user-agent": "takas-analiz-akd30/1"})
    try:
        with urllib.request.urlopen(istek, timeout=zaman_asimi):
            izf.write_text(iz, encoding="utf-8")
            return f"kurum {r['son']} ({len(govde) // 1024} KB)"
    except urllib.error.HTTPError as e:
        return f"kurum HTTP {e.code}"
    except Exception as e:  # noqa: BLE001  (ağ hatası döngüyü durdurmaz)
        return f"kurum {type(e).__name__}: {str(e)[:100]}"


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
    if argv and argv[0] == "--canli":
        g = argv[1] if len(argv) > 1 and not argv[1].startswith("--") else __import__("datetime").date.today().isoformat()
        print(canli_tur(g, gonder="--yollama" not in argv))
        return 0
    gunler = sorted(p.name for p in (KOK / "data/raw/anlik").iterdir() if (p / "seri").is_dir() and p.name >= "2026-11-02")
    if argv and argv[0] != "--hepsi":
        gunler = [argv[0]]
    CIKTI.mkdir(parents=True, exist_ok=True)
    for g in gunler:
        r = gun_isle(g)
        (CIKTI / f"{g}.json").write_text(json.dumps({k: v for k, v in r.items() if k != "_tum"}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        # site dosyasi (kolonsal, kucuk): akd30_pano/gunluk/kurum/<GUN>.json -> akd30-kopyala -> /arsiv/akd30/gunluk/kurum/ -> /akd30-gun
        SITE = KOK / "data/raw/akd30_pano/gunluk/kurum"
        SITE.mkdir(parents=True, exist_ok=True)
        alarmlar = _alarmlar(g)
        site = site_dosyasi(r, alarmlar=alarmlar or None)
        (SITE / f"{g}.json").write_text(json.dumps(site, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        (CIKTI / f"{g}.md").write_text(ozet_md(r, alarmlar), encoding="utf-8")
        print(f"kurum_dakika {g}: {r['kayit_sayisi']} kayıt, boşluk {len(r['kayit_bosluklari'])}, 4 kurum x {r['hisse_sayisi']} hisse")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
