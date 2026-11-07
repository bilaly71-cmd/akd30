"""AKD30 günün hikayesi + detaylı gün raporu (07.11.2026, Bilal). LLM'siz, kredisiz; akşam aksam.cmd'den.

Soru: gün bittiğinde "kim ne zaman aldı/sattı, karşısında kim vardı, o sırada fiyat ne yaptı, hangi ortalamayla
toplayıp hangi ortalamayla verdi" — okumalık hikaye + ayrıca hisse hisse ayrıntı.

Veri (dakika dakika, canlı döngünün yazdığı):
  TAKAS_KOK/data/raw/anlik/<GUN>/seri/<HHMM>.json        {hisse: [[kurum, net_lot, net_tl], ...]} gün başından KÜMÜLATİF
  TAKAS_KOK/data/raw/anlik/<GUN>/seri_hacim/<HHMM>.json  {hisse: kümülatif işlem TL}
  TAKAS_KOK/data/raw/anlik/<GUN>/fiyat_1dk.json          {"f": {hisse: {"HH:MM": fiyat}}, "onceki": {hisse: önceki kapanış}}
Yöntem:
  - Kurum "evresi" = kümülatif net TL eğrisinde zikzak (eşik: eğri aralığının %25'i ve gün hacminin %1,5'i, büyük olan).
  - Evre ortalaması = Δnet TL / Δnet lot (NET birikimin ortalaması; brüt alış ortalaması değil).
  - Karşı taraf = aynı pencerede ters yönde en çok net değiştiren kurumlar.
  - Kâğıt üstü fark = toplama evresinden sonra gelen dağıtım evresinde (satılan lot ∧ alınan lot) × (ort. veriş − ort. alış).
Çıktı: TAKAS_KOK/data/raw/akd30_pano/gunluk/<GUN>.json + liste.json (akd30-kopyala → /arsiv/akd30/gunluk/, sayfa /akd30-gun).
Kullanım: python akd30_hikaye.py [GUN ...] [--hepsi]   (gün yoksa: seri klasörü olan en son gün)
"""
from __future__ import annotations

import datetime as dt
import json
import os
import sys
from pathlib import Path

KOK = Path(os.environ.get("TAKAS_KOK", "C:/dev/takas-analiz"))
sys.path.insert(0, str(KOK))
try:
    from takas_radar.kurum_adi import kisa_ad30 as _ad  # noqa: E402
except Exception:  # pragma: no cover
    _ad = None

ANLIK = KOK / "data/raw/anlik"
CIKTI = KOK / "data/raw/akd30_pano/gunluk"
BOFA = "MLB"
AYLAR = "Ocak Şubat Mart Nisan Mayıs Haziran Temmuz Ağustos Eylül Ekim Kasım Aralık".split()
GUNLER = "Pazartesi Salı Çarşamba Perşembe Cuma Cumartesi Pazar".split()


# ---------- biçim ----------
def ad(k: str) -> str:
    if k == BOFA:
        return "BofA"
    try:
        return _ad(k) if _ad else k
    except Exception:
        return k


def sayi(x: float, b: int = 2) -> str:
    s = f"{x:,.{b}f}"
    return s.replace(",", "X").replace(".", ",").replace("X", ".")


def tl(x: float, isaret: bool = True) -> str:
    a = abs(x)
    if a >= 1e9:
        s = sayi(a / 1e9, 2) + " mr TL"
    elif a >= 1e6:
        s = sayi(a / 1e6, 0 if a >= 1e8 else 1) + " mn TL"
    else:
        s = sayi(a / 1e3, 0) + " b TL"
    if not isaret:
        return s
    return ("+" if x > 0 else "−" if x < 0 else "") + s


def lot(x: float) -> str:
    a = abs(x)
    if a >= 1e6:
        return sayi(a / 1e6, 2) + " mn lot"
    if a >= 1e3:
        return sayi(a / 1e3, 0) + " b lot"
    return sayi(a, 0) + " lot"


def yuzde(x: float, b: int = 2) -> str:
    return ("+" if x > 0 else "−" if x < 0 else "") + "%" + sayi(abs(x), b)


def fiyat_s(x: float) -> str:
    return sayi(x, 2 if x < 1000 else 0)


def saat(t: int) -> str:
    return f"{t // 60:02d}:{t % 60:02d}"


def dk(s: str) -> int:
    s = s.replace(":", "")
    return int(s[:2]) * 60 + int(s[2:4])


def tarih_metni(gun: str) -> str:
    d = dt.date.fromisoformat(gun)
    return f"{d.day} {AYLAR[d.month - 1]} {d.year}, {GUNLER[d.weekday()]}"


# ---------- veri ----------
def gunler() -> list[str]:
    return sorted(p.name for p in ANLIK.iterdir() if p.is_dir() and (p / "seri").is_dir() and (p / "fiyat_1dk.json").exists())


def yukle(gun: str):
    g = ANLIK / gun
    fj = json.loads((g / "fiyat_1dk.json").read_text(encoding="utf-8"))
    fiyat = {h: {dk(k): v for k, v in d.items()} for h, d in fj.get("f", {}).items()}
    onceki = fj.get("onceki", {})
    seri: dict[int, dict] = {}
    for p in sorted((g / "seri").glob("*.json")):
        try:
            seri[dk(p.stem)] = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            continue
    hacim: dict[int, dict] = {}
    for p in sorted((g / "seri_hacim").glob("*.json")) if (g / "seri_hacim").is_dir() else []:
        try:
            hacim[dk(p.stem)] = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            continue
    return fiyat, onceki, seri, hacim


def fiyat_an(f: dict, t: int):
    """t anındaki (ya da öncesindeki son) fiyat; yoksa ilk fiyat."""
    best = None
    for k in f:
        if k <= t and (best is None or k > best):
            best = k
    if best is None:
        return f[min(f)] if f else None
    return f[best]


def hacim_an(hs: dict, anlar: list[int], hisse: str, t: int) -> float:
    v = 0.0
    for a in anlar:
        if a > t:
            break
        v = hs[a].get(hisse, v) or v
    return v


# ---------- zikzak ----------
def zikzak(t: list[int], y: list[float], esik: float) -> list[int]:
    """Dönüş noktalarının indisleri (ilk ve son dahil); klasik zikzak, eşik mutlak."""
    if len(y) < 2:
        return list(range(len(y)))
    piv, yon, ext = [0], 0, 0
    for i in range(1, len(y)):
        if yon == 0:
            if abs(y[i] - y[0]) >= esik:
                yon, ext = (1 if y[i] > y[0] else -1), i
        elif yon == 1:
            if y[i] > y[ext]:
                ext = i
            elif y[ext] - y[i] >= esik:
                piv.append(ext)
                yon, ext = -1, i
        else:
            if y[i] < y[ext]:
                ext = i
            elif y[i] - y[ext] >= esik:
                piv.append(ext)
                yon, ext = 1, i
    if ext != piv[-1]:
        piv.append(ext)
    if piv[-1] != len(y) - 1:
        piv.append(len(y) - 1)
    return piv


def bolumle(y: list[float], esik: float) -> list[tuple[int, int]]:
    """Zikzak parçalarından küçükleri at, aynı yöndeki komşuları birleştir -> [(i0, i1)]."""
    piv = zikzak([], y, esik)
    par = [(a, b) for a, b in zip(piv, piv[1:]) if abs(y[b] - y[a]) >= 0.6 * esik]
    out: list[tuple[int, int]] = []
    for a, b in par:
        if out and (y[b] - y[a]) * (y[out[-1][1]] - y[out[-1][0]]) > 0:
            out[-1] = (out[-1][0], b)
        else:
            out.append((a, b))
    return out


# ---------- hisse ----------
def hisse_analiz(h: str, fiyat, onceki, seri, hacim) -> dict | None:
    f = fiyat.get(h) or {}
    anlar = sorted(a for a in seri if h in seri[a])
    if not f or len(anlar) < 5:
        return None
    hanlar = sorted(a for a in hacim if h in hacim[a])
    p0 = onceki.get(h) or f[min(f)]
    son = anlar[-1]
    kap = fiyat_an(f, son + 30)
    pk = sorted(f)
    yuk_t = max(pk, key=lambda k: (f[k], -k))
    dus_t = min(pk, key=lambda k: (f[k], k))
    vol = hacim_an(hacim, hanlar, h, son) if hanlar else 0.0

    # kümülatif net (kurum -> {an: (lot, tl)})
    cum: dict[str, dict[int, tuple]] = {}
    for a in anlar:
        for k, nl, nt in seri[a][h]:
            cum.setdefault(k, {})[a] = (nl, nt)

    def deger(k, a):
        d = cum.get(k, {})
        if a in d:
            return d[a]
        once = [x for x in d if x <= a]
        return d[max(once)] if once else (0, 0.0)

    sonlar = {k: deger(k, son) for k in cum}
    if not vol:
        vol = sum(abs(v[1]) for v in sonlar.values()) / 2 or 1.0

    def satir(k):
        nl, nt = sonlar[k]
        return {"k": k, "ad": ad(k), "lot": int(nl), "tl": round(nt), "ort": round(nt / nl, 3) if nl else None,
                "pay": round(nt / vol, 4)}

    sirali = sorted(sonlar, key=lambda k: sonlar[k][1])
    alicilar = [satir(k) for k in reversed(sirali) if sonlar[k][1] > 0][:5]
    saticilar = [satir(k) for k in sirali if sonlar[k][1] < 0][:5]

    # aktörler: BofA + en büyük net + en büyük salınım
    def salinim(k):
        ys = [deger(k, a)[1] for a in anlar]
        return max(ys) - min(ys)

    adaylar = [BOFA] if BOFA in cum else []
    if alicilar:
        adaylar.append(alicilar[0]["k"])
    if saticilar:
        adaylar.append(saticilar[0]["k"])
    sal = sorted(cum, key=salinim, reverse=True)
    if sal:
        adaylar.append(sal[0])
    akt = []
    for k in adaylar:
        if k not in akt:
            akt.append(k)

    aktorler = []
    for k in akt:
        ys = [deger(k, a)[1] for a in anlar]
        ls = [deger(k, a)[0] for a in anlar]
        rng = max(ys) - min(ys)
        if rng < max(0.02 * vol, 25e6) and k != BOFA:
            continue
        if rng < max(0.01 * vol, 20e6):
            continue
        esik = max(0.15 * rng, 0.006 * vol, 5e6)
        evreler = []
        for i0, i1 in bolumle(ys, esik):
            t0, t1 = anlar[i0], anlar[i1]
            dtl, dl = ys[i1] - ys[i0], ls[i1] - ls[i0]
            if not dl or dtl / dl <= 0:
                continue
            wvol = (hacim_an(hacim, hanlar, h, t1) - hacim_an(hacim, hanlar, h, t0)) if hanlar else 0
            karsi = []
            for kk in cum:
                if kk == k:
                    continue
                d = deger(kk, t1)[1] - deger(kk, t0)[1]
                dlk = deger(kk, t1)[0] - deger(kk, t0)[0]
                if d * dtl < 0:
                    karsi.append((abs(d), kk, d, dlk))
            karsi.sort(reverse=True)
            pa, pb = fiyat_an(f, t0), fiyat_an(f, t1)
            p30 = fiyat_an(f, min(t1 + 30, son))
            evreler.append({
                "t0": saat(t0), "t1": saat(t1), "yon": "al" if dtl > 0 else "sat",
                "lot": int(dl), "tl": round(dtl), "ort": round(dtl / dl, 3),
                "f0": pa, "f1": pb, "d0": round((pa / p0 - 1) * 100, 2), "d1": round((pb / p0 - 1) * 100, 2),
                "sonra30": round((p30 / pb - 1) * 100, 2) if t1 < son - 5 else None,
                "pay": round(abs(dtl) / wvol, 3) if wvol > 0 else None,
                "karsi": [{"k": kk, "ad": ad(kk), "tl": round(d), "lot": int(dlk)} for _, kk, d, dlk in karsi[:3]],
            })
        # kâğıt üstü fark: al evresi -> ardından sat evresi (ya da tersi)
        fark = []
        for a, b in zip(evreler, evreler[1:]):
            if a["yon"] != b["yon"]:
                q = min(abs(a["lot"]), abs(b["lot"]))
                alis, satis = (a["ort"], b["ort"]) if a["yon"] == "al" else (b["ort"], a["ort"])
                if q and alis > 0 and satis > 0:
                    fark.append({"lot": q, "alis": alis, "satis": satis, "tl": round(q * (satis - alis)),
                                 "sira": "önce al, sonra sat" if a["yon"] == "al" else "önce sat, sonra geri al"})
        nl, nt = sonlar.get(k, (0, 0.0))
        aktorler.append({"k": k, "ad": ad(k), "lot": int(nl), "tl": round(nt), "ort": round(nt / nl, 3) if nl else None,
                         "pay": round(nt / vol, 4), "salinim": round(rng), "evreler": evreler, "fark": fark})

    # çizim serisi (5 dk): fiyat + aktörlerin kümülatif net TL'si
    adim = [a for i, a in enumerate(anlar) if i % 5 == 0 or a == son]
    cizgi = {"t": [saat(a) for a in adim], "p": [fiyat_an(f, a) for a in adim],
             "a": {x["k"]: [round(deger(x["k"], a)[1] / 1e6, 1) for a in adim] for x in aktorler}}

    # kapanışa doğru (son 45 dk) akış
    t_gec = son - 45
    gec = []
    for k in cum:
        d = sonlar[k][1] - deger(k, t_gec)[1]
        if abs(d) >= max(0.04 * vol, 20e6):
            gec.append({"k": k, "ad": ad(k), "tl": round(d)})
    gec.sort(key=lambda x: -abs(x["tl"]))
    f_gec = fiyat_an(f, t_gec)

    return {
        "kod": h, "onceki": p0, "kapanis": kap, "deg": round((kap / p0 - 1) * 100, 2),
        "yuksek": f[yuk_t], "yuksek_t": saat(yuk_t), "dusuk": f[dus_t], "dusuk_t": saat(dus_t),
        "acilis": f[pk[0]], "hacim": round(vol), "alicilar": alicilar, "saticilar": saticilar,
        "aktorler": aktorler, "cizgi": cizgi, "gec": gec[:3],
        "gec_deg": round((kap / f_gec - 1) * 100, 2) if f_gec else None, "son_an": saat(son),
    }


# ---------- cümleler ----------
def evre_cumlesi(a: dict, e: dict, hisse: str) -> str:
    fiil = "topladı" if e["yon"] == "al" else "elden çıkardı"
    s = (f"{e['t0']}–{e['t1']} arası {lot(e['lot'])} net {fiil} (ort. {fiyat_s(e['ort'])}, {tl(abs(e['tl']), False)}); "
         f"fiyat bu sırada {yuzde(e['d0'])} → {yuzde(e['d1'])}")
    if e.get("pay"):
        s += f" (o aralıktaki işlemin %{sayi(e['pay'] * 100, 0)} kadarı)"
    if e["karsi"]:
        rol = "satıcı" if e["yon"] == "al" else "alıcı"
        s += f". Karşısında en çok {e['karsi'][0]['ad']} ({tl(e['karsi'][0]['tl'])})"
        if len(e["karsi"]) > 1:
            s += f" ve {e['karsi'][1]['ad']} ({tl(e['karsi'][1]['tl'])})"
        s += f" {rol}ydı"
    if e.get("sonra30") is not None and abs(e["sonra30"]) >= 0.3:
        s += f"; bitişinden sonraki 30 dk fiyat {yuzde(e['sonra30'])}"
    return s + "."


def aktor_ozet(a: dict, x: dict) -> str:
    ev = a["evreler"]
    if not ev:
        return ""
    parcalar = [evre_cumlesi(a, e, x["kod"]) for e in ev[:4]]
    s = f"**{a['ad']} · {x['kod']}:** " + " Sonra ".join(parcalar)
    for fr in a["fark"][:1]:
        s += (f" Toplama ve veriş ortalamaları karşılaştırılınca {lot(fr['lot'])} için alış {fiyat_s(fr['alis'])}, "
              f"veriş {fiyat_s(fr['satis'])} → kâğıt üstü {tl(fr['tl'])} ({fr['sira']}).")
    s += f" Gün sonu: {lot(a['lot'])} net {'alıcı' if a['tl'] > 0 else 'satıcı'} ({tl(a['tl'])}, gün hacmine oranı %{sayi(abs(a['pay']) * 100, 1)})."
    return s


def piyasa_analiz(hisseler: list[dict], fiyat, onceki, seri) -> dict:
    xu = fiyat.get("XU030") or {}
    p0 = onceki.get("XU030") or (xu[min(xu)] if xu else None)
    anlar = sorted(seri)
    out: dict = {"yukselen": sum(1 for x in hisseler if x["deg"] > 0), "dusen": sum(1 for x in hisseler if x["deg"] < 0),
                 "hacim": sum(x["hacim"] for x in hisseler)}
    if xu and p0:
        ks = sorted(xu)
        kap = xu[ks[-1]]
        out["xu030"] = {"onceki": p0, "kapanis": kap, "deg": round((kap / p0 - 1) * 100, 2),
                        "yuksek_t": saat(max(ks, key=lambda k: xu[k])), "yuksek": round((max(xu.values()) / p0 - 1) * 100, 2),
                        "dusuk_t": saat(min(ks, key=lambda k: xu[k])), "dusuk": round((min(xu.values()) / p0 - 1) * 100, 2)}
        ys = [(xu[k] / p0 - 1) * 100 for k in ks]
        e = 0.5
        piv = zikzak(ks, ys, e)
        while len(piv) > 8 and e < 3:
            e += 0.15
            piv = zikzak(ks, ys, e)
        out["xu030"]["donus"] = [{"t": saat(ks[i]), "d": round(ys[i], 2)} for i in piv]
        out["xu030"]["acilis"] = round(ys[0], 2)
    # kurum toplamı (30 hisse)
    top: dict[str, float] = {}
    son = anlar[-1]
    for h, rows in seri[son].items():
        for k, nl, nt in rows:
            top[k] = top.get(k, 0) + nt
    s = sorted(top.items(), key=lambda kv: kv[1])
    out["alicilar"] = [{"k": k, "ad": ad(k), "tl": round(v)} for k, v in reversed(s[-5:]) if v > 0]
    out["saticilar"] = [{"k": k, "ad": ad(k), "tl": round(v)} for k, v in s[:5] if v < 0]
    # BofA 30 hisse kümülatif eğrisi + evreler (XU030 ile)
    # BofA toplamı: hisse başına son bilinen değer taşınır (bir dakikada eksik gelen hisse toplamı zıplatmasın)
    b, sonb = [], {}
    for a in anlar:
        for h, rows in seri[a].items():
            for k, nl, nt in rows:
                if k == BOFA:
                    sonb[h] = nt
        b.append(sum(sonb.values()))
    if b:
        out["bofa_net"] = round(b[-1])
        rng = max(b) - min(b)
        ev = []
        for i0, i1 in bolumle(b, max(0.15 * rng, 150e6)):
            d = b[i1] - b[i0]
            x0 = fiyat_an(xu, anlar[i0]) if xu else None
            x1 = fiyat_an(xu, anlar[i1]) if xu else None
            ev.append({"t0": saat(anlar[i0]), "t1": saat(anlar[i1]), "tl": round(d),
                       "xu": round((x1 / x0 - 1) * 100, 2) if x0 and x1 else None})
        out["bofa_evre"] = ev
        adim = [a for i, a in enumerate(anlar) if i % 5 == 0 or a == son]
        out["cizgi"] = {"t": [saat(a) for a in adim],
                        "xu": [round((fiyat_an(xu, a) / p0 - 1) * 100, 2) if xu and p0 else None for a in adim],
                        "bofa": [round(b[anlar.index(a)] / 1e6) for a in adim]}
    return out


def dikkat_listesi(hisseler: list[dict], pyasa: dict) -> list[dict]:
    d = []
    for x in hisseler:
        v = x["hacim"]
        for r in (x["alicilar"][:1] + x["saticilar"][:1]):
            if abs(r["pay"]) >= 0.18 and v >= 3e8:
                d.append({"puan": abs(r["pay"]) * 10, "hisse": x["kod"], "baslik": f"{x['kod']}: tek kurum ağırlığı",
                          "metin": f"{r['ad']} günü {tl(r['tl'])} net ile kapattı; gün hacmine oranı %{sayi(abs(r['pay']) * 100, 0)}. "
                                   f"Fiyat {yuzde(x['deg'])}."})
        if x["alicilar"] and x["alicilar"][0]["pay"] >= 0.08 and x["deg"] <= -1:
            r = x["alicilar"][0]
            d.append({"puan": 2 + abs(x["deg"]), "hisse": x["kod"], "baslik": f"{x['kod']}: alım vardı, fiyat düştü",
                      "metin": f"{r['ad']} {tl(r['tl'])} net aldı (gün hacmine oranı %{sayi(r['pay'] * 100, 0)}) ama fiyat {yuzde(x['deg'])} kapandı. "
                               f"Satış tarafı alımı emdi; alıcının ortalaması {fiyat_s(r['ort'] or 0)}, kapanış {fiyat_s(x['kapanis'])}."})
        if x["saticilar"] and x["saticilar"][0]["pay"] <= -0.08 and x["deg"] >= 1:
            r = x["saticilar"][0]
            d.append({"puan": 2 + abs(x["deg"]), "hisse": x["kod"], "baslik": f"{x['kod']}: satış vardı, fiyat yükseldi",
                      "metin": f"{r['ad']} {tl(r['tl'])} net sattı (gün hacmine oranı %{sayi(abs(r['pay']) * 100, 0)}) ama fiyat {yuzde(x['deg'])} kapandı. "
                               f"Alıcılar satışı karşıladı."})
        for a in x["aktorler"]:
            yonler = {e["yon"] for e in a["evreler"]}
            if len(yonler) == 2 and a["salinim"] >= max(0.06 * v, 80e6):
                fr = a["fark"][0] if a["fark"] else None
                m = f"{a['ad']} gün içinde yön değiştirdi: " + " → ".join(
                    f"{e['t0']}-{e['t1']} {'alış' if e['yon'] == 'al' else 'satış'} {lot(e['lot'])}" for e in a["evreler"][:4]) + "."
                if fr:
                    m += f" Alış ort. {fiyat_s(fr['alis'])}, veriş ort. {fiyat_s(fr['satis'])} (kâğıt üstü {tl(fr['tl'])})."
                d.append({"puan": 1.5 + a["salinim"] / max(v, 1) * 5, "hisse": x["kod"], "baslik": f"{x['kod']}: {a['ad']} dönüşü", "metin": m})
        if abs(x["deg"]) >= 3:
            d.append({"puan": abs(x["deg"]) / 3, "hisse": x["kod"], "baslik": f"{x['kod']}: günün sert hareketi",
                      "metin": f"{yuzde(x['deg'])}; en yüksek {fiyat_s(x['yuksek'])} ({x['yuksek_t']}), en düşük {fiyat_s(x['dusuk'])} ({x['dusuk_t']})."})
        if x["gec"] and x["gec_deg"] is not None:
            g = x["gec"][0]
            if abs(g["tl"]) >= max(0.06 * v, 60e6):
                d.append({"puan": 1.5 + abs(g["tl"]) / max(v, 1) * 8, "hisse": x["kod"], "baslik": f"{x['kod']}: kapanışa doğru akış",
                          "metin": f"Son 45 dakikada {g['ad']} {tl(g['tl'])} net; fiyat bu sürede {yuzde(x['gec_deg'])}."})
    ev = pyasa.get("xu030")
    if ev and pyasa.get("bofa_net") is not None and abs(pyasa["bofa_net"]) >= 3e8 and ev["deg"] * pyasa["bofa_net"] < 0 and abs(ev["deg"]) >= 0.3:
        d.append({"puan": 3.5, "hisse": "XU030", "baslik": "BofA ile endeks ters yönde",
                  "metin": f"BofA 30 hissede {tl(pyasa['bofa_net'])} net; XU030 ise {yuzde(ev['deg'])}. Gün sonu ayrışma kuralı "
                           f"(|pay| ≥ %0,5) /akd30 Endeks nabzında."})
    d.sort(key=lambda z: -z["puan"])
    secilen, gorulen = [], {}
    for z in d:
        if gorulen.get(z["hisse"], 0) >= 1:
            continue
        gorulen[z["hisse"]] = gorulen.get(z["hisse"], 0) + 1
        secilen.append({k: z[k] for k in ("hisse", "baslik", "metin")})
        if len(secilen) >= 6:
            break
    return secilen


def hikaye(gun: str, hisseler: list[dict], p: dict, dikkat: list[dict]) -> list[str]:
    par = []
    xu = p.get("xu030")
    by = {x["kod"]: x for x in hisseler}
    yuk = sorted(hisseler, key=lambda x: -x["deg"])
    if xu:
        renk = ("yükselişle" if xu["deg"] > 0.3 else "düşüşle" if xu["deg"] < -0.3 else "yatay")
        s = f"{tarih_metni(gun)}. XU030 günü {yuzde(xu['deg'])} ile {renk} kapattı ({fiyat_s(xu['kapanis'])})."
        don = xu.get("donus", [])
        if len(don) >= 3:
            s += " Gün içi yol: " + " → ".join(f"{d['t']} {yuzde(d['d'])}" for d in don) + "."
        s += f" En düşük an {xu['dusuk_t']} ({yuzde(xu['dusuk'])}), en yüksek an {xu['yuksek_t']} ({yuzde(xu['yuksek'])})."
        s += (f" Yükselen {p['yukselen']}, düşen {p['dusen']} hisse; 30 hissede toplam {tl(p['hacim'], False)} işlem oldu."
              f" Günün en iyisi {yuk[0]['kod']} ({yuzde(yuk[0]['deg'])}), en zayıfı {yuk[-1]['kod']} ({yuzde(yuk[-1]['deg'])}).")
        par.append(s)
    if p.get("alicilar") or p.get("saticilar"):
        s = "Kurum tarafında 30 hissenin toplamında "
        if p.get("alicilar"):
            s += "en çok net alan " + ", ".join(f"{r['ad']} ({tl(r['tl'])})" for r in p["alicilar"][:3])
        if p.get("saticilar"):
            s += "; en çok net satan " + ", ".join(f"{r['ad']} ({tl(r['tl'])})" for r in p["saticilar"][:3])
        s += "."
        if p.get("bofa_net") is not None:
            s += f" BofA günü 30 hissede {tl(p['bofa_net'])} net ile bitirdi"
            ev = p.get("bofa_evre") or []
            if ev:
                s += "; gün içinde " + ", ".join(
                    f"{e['t0']}-{e['t1']} {'alıcı' if e['tl'] > 0 else 'satıcı'} ({tl(e['tl'])}"
                    + (f", XU030 o arada {yuzde(e['xu'])}" if e.get("xu") is not None else "") + ")" for e in ev[:4])
            s += "."
        par.append(s)
    # BofA'nın günün en büyük hikayesi
    b_aday = []
    for x in hisseler:
        for a in x["aktorler"]:
            if a["k"] == BOFA and a["evreler"]:
                b_aday.append((a["salinim"] + abs(a["tl"]), x, a))
    b_aday.sort(key=lambda z: -z[0])
    for _, x, a in b_aday[:2]:
        par.append("BofA'nın günün en büyük işi " + x["kod"] + ": " + aktor_ozet(a, x).split(":** ", 1)[1]
                   + f" Hisse günü {yuzde(x['deg'])} kapattı.")
    # BofA dışı en büyük oyuncu
    diger = []
    for x in hisseler:
        for a in x["aktorler"]:
            if a["k"] != BOFA and a["evreler"]:
                diger.append((abs(a["pay"]) + a["salinim"] / max(x["hacim"], 1) / 2, x, a))
    diger.sort(key=lambda z: -z[0])
    for _, x, a in diger[:2]:
        par.append(f"BofA dışında göze çarpan: {a['ad']}, {x['kod']} hissesinde. " + aktor_ozet(a, x).split(":** ", 1)[1]
                   + f" Hisse {yuzde(x['deg'])}.")
    if dikkat:
        par.append("Dikkat çekenler: " + " ".join(f"{z['baslik']} — {z['metin']}" for z in dikkat[:3]))
    par.append("Not: ortalamalar net birikimin ortalamasıdır (brüt alış/satış ortalaması değil); kâğıt üstü fark yaklaşık hesaptır. "
               "Gün içi AKD kesin değildir. Eğitim amaçlıdır, yatırım tavsiyesi değildir.")
    return par


def gecmis_karne() -> dict:
    p = KOK / "data/raw/akd30_pano/kurum_karne.json"
    try:
        return json.loads(p.read_text(encoding="utf-8")).get("kurum_hisse", {})
    except Exception:
        return {}


def uret(gun: str) -> dict | None:
    fiyat, onceki, seri, hacim = yukle(gun)
    if not seri:
        return None
    kodlar = sorted({h for a in seri for h in seri[a]})
    hisseler = [x for h in kodlar if (x := hisse_analiz(h, fiyat, onceki, seri, hacim))]
    if not hisseler:
        return None
    p = piyasa_analiz(hisseler, fiyat, onceki, seri)
    dk_ = dikkat_listesi(hisseler, p)
    gecmis = gecmis_karne()
    for x in sorted(hisseler, key=lambda x: -x["hacim"]):
        x["anlati"] = [aktor_ozet(a, x) for a in x["aktorler"] if a["evreler"]]
        for a in x["aktorler"]:  # 2 yıllık kurum×hisse karnesi (akd30_kanit.py), yalnız n ≥ 30
            g = gecmis.get(f"{x['kod']}|{a['k']}")
            if g and (g.get("n") or 0) >= 30:
                a["gecmis"] = {k: g.get(k) for k in ("n", "isabet_1g", "ort_1g", "q_1g", "isabet_5g", "ort_5g", "q_fdr", "stil")}
    return {"gun": gun, "tarih": tarih_metni(gun), "uretim": dt.datetime.now().isoformat(timespec="minutes"),
            "son_an": max(x["son_an"] for x in hisseler), "piyasa": p, "dikkat": dk_,
            "hikaye": hikaye(gun, hisseler, p, dk_), "hisseler": sorted(hisseler, key=lambda x: -x["hacim"])}


def yaz(gun: str) -> bool:
    r = uret(gun)
    if not r:
        print(f"akd30_hikaye {gun}: veri yok")
        return False
    CIKTI.mkdir(parents=True, exist_ok=True)
    (CIKTI / f"{gun}.json").write_text(json.dumps(r, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    liste = []
    for f in sorted(CIKTI.glob("20*.json"), reverse=True):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            continue
        xu = d["piyasa"].get("xu030") or {}
        liste.append({"gun": d["gun"], "tarih": d["tarih"], "xu030": xu.get("deg"), "bofa": d["piyasa"].get("bofa_net"),
                      "baslik": d["dikkat"][0]["baslik"] if d["dikkat"] else ""})
    (CIKTI / "liste.json").write_text(json.dumps({"gunler": liste}, ensure_ascii=False), encoding="utf-8")
    print(f"akd30_hikaye {gun}: {len(r['hisseler'])} hisse, {len(r['dikkat'])} dikkat, {len(r['hikaye'])} paragraf")
    return True


def son_akisa_yaz(gun: str) -> None:
    """/son akışı (robot CLAUDE.md 24.10 kuralı). Özette kurum rakamı yok (sayfa yalnız yönetici; AKD tekrar yayınlanamaz)."""
    try:
        sys.path.insert(0, "C:/dev/robot")
        from robot.yayin_ekle import ekle
        d = json.loads((CIKTI / f"{gun}.json").read_text(encoding="utf-8"))
        xu = (d["piyasa"].get("xu030") or {}).get("deg")
        ozet = (f"XU030 {yuzde(xu)} · " if xu is not None else "") + "günün hikayesi, dikkat çekenler, 30 hisse kim ne zaman topladı/verdi"
        ekle(f"akd30-gun-{gun}", "akd", f"AKD30 gün raporu · {d['tarih'].split(',')[0]}", "BIST30", f"/akd30-gun?g={gun}", ozet)
        print("akd30_hikaye: /son akışına yazıldı")
    except Exception as e:  # yayın akışı raporu bozmaz
        print("akd30_hikaye: /son yazılamadı:", e)


if __name__ == "__main__":
    arg = [a for a in sys.argv[1:] if not a.startswith("--")]
    if "--hepsi" in sys.argv:
        arg = gunler()
    elif not arg:
        g = gunler()
        arg = g[-1:] if g else []
    for gun in arg:
        yaz(gun)
    try:  # karne (akd30_evre_karne.py): tüm günlerden yeniden; hata raporu bozmaz
        import akd30_evre_karne
        akd30_evre_karne.yaz()
    except Exception as e:
        print("akd30_hikaye: karne yazılamadı:", e)
    if arg and "--son-yok" not in sys.argv and (CIKTI / f"{arg[-1]}.json").exists():
        son_akisa_yaz(arg[-1])
