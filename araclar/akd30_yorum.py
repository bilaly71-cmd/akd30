"""/akd30 "Kısaca" + dönem yorumunu pano verisinden üretir (tur6, 05.11.2026).

Sorun: yorum.json elle (Claude) 16–30 Ekim için yazılmıştı; 10 gün penceresi kayınca sayfa yanlış dönemi anlatıyordu.
Bu betik her akşam akd30_pano.py'den sonra pencereye ait bölümleri yeniden yazar:
  ozet (Kısaca), yorum "Tablo", "BofA (MLB)", "Rol deseni", veri "Veri notu".
Dönemden bağımsız bölümler KORUNUR: bolum == "bulgu" (backtest bulguları) ve başlığı "Nasıl kullanmalı" olan.
Yorum dili hipotez/olgu; al-sat önerisi yok.

Kullanım: <python> C:/dev/akd30/araclar/akd30_yorum.py   (aksam.cmd, akd30_pano.py'den sonra)
"""
from __future__ import annotations

import json
import os
import sys
from collections import defaultdict
from pathlib import Path

KOK = Path(os.environ.get("TAKAS_KOK", "C:/dev/takas-analiz"))
PANO = KOK / "data/raw/akd30_pano"
AY = ["Oca", "Şub", "Mar", "Nis", "May", "Haz", "Tem", "Ağu", "Eyl", "Eki", "Kas", "Ara"]
BANKA = {"AKBNK", "GARAN", "HALKB", "ISCTR", "VAKBN", "YKBNK"}   # HALKB 2027Q1'de BIST30'a giriyor; veride yoksa sayılmaz
ROL = "BofA ilk 3 alıcıda + Garanti ilk 3 satıcıda"


def gun_ad(g: str) -> str:
    return f"{int(g[8:10])} {AY[int(g[5:7]) - 1]}"


def donem_ad(ilk: str, son: str) -> str:
    return f"{int(ilk[8:10])}–{gun_ad(son)}" if ilk[5:7] == son[5:7] else f"{gun_ad(ilk)}–{gun_ad(son)}"


AY_TAM = [("Ocak", "ta"), ("Şubat", "ta"), ("Mart", "ta"), ("Nisan", "da"), ("Mayıs", "ta"), ("Haziran", "da"),
          ("Temmuz", "da"), ("Ağustos", "ta"), ("Eylül", "de"), ("Ekim", "de"), ("Kasım", "da"), ("Aralık", "ta")]


def donem_ad_de(ilk: str, son: str) -> str:
    """'21 Ekim–4 Kasım'da' / '3–4 Kasım'da' (bulunma ekiyle)."""
    a1, a2 = AY_TAM[int(ilk[5:7]) - 1], AY_TAM[int(son[5:7]) - 1]
    bas = f"{int(ilk[8:10])}" if ilk[5:7] == son[5:7] else f"{int(ilk[8:10])} {a1[0]}"
    return f"{bas}–{int(son[8:10])} {a2[0]}'{a2[1]}"


def tl(x: float) -> str:
    s = "+" if x > 0 else "−" if x < 0 else ""
    a = abs(x)
    m = f"{a / 1e9:.2f} mr" if a >= 1e9 else f"{a / 1e6:.0f} mn"
    return s + m.replace(".", ",") + " TL"


def yuzde(x: float) -> str:
    return ("+" if x > 0 else "−" if x < 0 else "") + "%" + f"{abs(x):.1f}".replace(".", ",")


def nasil_veriden(r: dict, al: list, sat: list, ad) -> dict:
    """İŞ 1 (15.11): 'Nasıl kullanmalı' metnindeki elle yazılmış "Fikrimi ne değiştirir: <kurum> ..." cümlesi sabitti
    (13.11'de QNB günün en büyük alıcısıyken 'QNB satışı' diyordu). O kısım atılır, yerine 10 günlük kurum verisinden cümle yazılır."""
    m = str(r.get("metin") or "")
    i = m.find("Fikrimi ne değiştirir")
    if i >= 0:
        m = m[:i].rstrip()
    if al and sat:
        m += (f" Yön değişimini izle: 10 günün en büyük net alıcısı {ad(al[0])} ({tl(al[0]['net_tl'])}) satıcıya, "
              f"en büyük net satıcısı {ad(sat[0])} ({tl(sat[0]['net_tl'])}) alıcıya dönerse dönemin akışı değişiyor demektir.")
    return {**r, "metin": m}


def uret(go: list, donem: list, kb: list, sinyal: list, xu: list, eski: list) -> list:
    go = [r for r in go if r.get("veri") != "endeks"]   # XU030 satırları (sayfa gün başlığı için) hisse sayılmaz
    gunler = sorted({r["gun"] for r in go})
    ilk, son = gunler[0], gunler[-1]
    da = donem_ad(ilk, son)
    xu_top = 1.0
    for r in xu:
        xu_top *= 1 + (r.get("degisim") or 0) / 100
    xu_top = (xu_top - 1) * 100
    hisse = defaultdict(lambda: 1.0)
    for r in go:
        if r.get("degisim") is not None:
            hisse[r["hisse"]] *= 1 + r["degisim"] / 100
    hd = {h: (v - 1) * 100 for h, v in hisse.items()}
    n_arti = sum(1 for v in hd.values() if v > 0)
    n_eksi = sum(1 for v in hd.values() if v < 0)
    kbs = sorted(kb, key=lambda r: r["net_tl"])
    al = [r for r in reversed(kbs) if r["net_tl"] > 0][:2]
    sat = [r for r in kbs if r["net_tl"] < 0][:2]
    ad = lambda r: r.get("kurum_adi") or r["kurum"]  # noqa: E731
    yon = "yükseldi" if xu_top > 0 else "düştü" if xu_top < 0 else "yatay kaldı"
    ozet = (f"{donem_ad_de(ilk, son)} XU030 {yuzde(xu_top)} {yon}; 30 hissede {n_arti} artı, {n_eksi} eksi kapanış."
            + (f" En büyük net alıcı {' ve '.join(f'{ad(r)} ({tl(r['net_tl'])})' for r in al)}" if al else "")
            + (f"; en büyük net satıcı {' ve '.join(f'{ad(r)} ({tl(r['net_tl'])})' for r in sat)}." if sat else "."))
    sira = sorted(hd.items(), key=lambda x: x[1])
    tablo = (f"On günde en güçlü: {', '.join(f'{h} ({yuzde(v)})' for h, v in reversed(sira[-3:]))}; "
             f"en zayıf: {', '.join(f'{h} ({yuzde(v)})' for h, v in sira[:3])}. "
             "Kurum tutarları her hissenin günlük ilk 5 alıcı/satıcı listesinden toplanır (tam piyasa neti değil).")
    mlb = defaultdict(float)
    for r in donem:
        if r["kurum"] == "MLB":
            mlb[r["hisse"]] += r["net_tl"]
    mlb_net = next((r["net_tl"] for r in kb if r["kurum"] == "MLB"), sum(mlb.values()))
    m_al = sorted(((h, v) for h, v in mlb.items() if v > 0), key=lambda x: -x[1])[:4]
    m_sat = sorted(((h, v) for h, v in mlb.items() if v < 0), key=lambda x: x[1])[:3]
    banka = sum(v for h, v in mlb.items() if h in BANKA)
    bofa = (f"10 günde BIST30'da net {tl(mlb_net)}; bankalarda {tl(banka)}. "
            + (f"En çok aldığı: {', '.join(f'{h} {tl(v)}' for h, v in m_al)}. " if m_al else "")
            + (f"En çok sattığı: {', '.join(f'{h} {tl(v)}' for h, v in m_sat)}." if m_sat else "Dönemde net satıcı olduğu hisse yok."))
    rol = defaultdict(list)
    for r in sinyal:
        if r.get("sinyal") == ROL and ilk <= r["gun"] <= son:
            rol[r["gun"]].append(r["hisse"])
    if rol:
        son3 = sorted(rol)[-3:][::-1]
        rol_m = ("; ".join(f"{gun_ad(g)}: {', '.join(sorted(rol[g]))}" for g in son3)
                 + f". Dönemde {sum(len(v) for v in rol.values())} hisse-gün. Tur 2'nin tek EVET'i olan rol skorunun yönü "
                 "(5 günde önce +%1: %59,6 / baz %46,8, B düzeyi): kanıt değil, bağlam.")
    else:
        rol_m = "Bu 10 günde BofA alıcı + Garanti satıcı deseni çıkmadı."
    eksik = sorted({(r["gun"], r["hisse"]) for r in go if r.get("veri") != "var"})
    eg = defaultdict(int)
    for g, _ in eksik:
        eg[g] += 1
    veri = (f"Eksik {len(eksik)} hisse-gün: " + ", ".join(f"{gun_ad(g)} {n} hisse" for g, n in sorted(eg.items()))
            + " (panoda 'çekilemedi' yazar)." if eksik else "Pencerede eksik hisse-gün yok.")
    veri += " Akşam çekimi eksik kalan günler canlı döngünün 18:14 gün sonu kaydından tamamlanır (04.11'de birebir aynı)."
    yeni = [{"bolum": "ozet", "sira": 0, "baslik": "Kısaca", "metin": ozet},
            {"bolum": "yorum", "sira": 1, "baslik": "Tablo", "metin": tablo},
            {"bolum": "yorum", "sira": 2, "baslik": "BofA (MLB)", "metin": bofa},
            {"bolum": "yorum", "sira": 3, "baslik": "Rol deseni: BofA alıcı + Garanti satıcı", "metin": rol_m}]
    kalan = [r for r in eski if r.get("bolum") == "bulgu" or r.get("baslik") == "Nasıl kullanmalı"]
    kalan = [nasil_veriden(r, al, sat, ad) if r.get("baslik") == "Nasıl kullanmalı" else r for r in kalan]
    return yeni + kalan + [{"bolum": "veri", "sira": 7, "baslik": "Veri notu", "metin": veri}]


def main() -> int:
    oku = lambda a: json.loads((PANO / f"{a}.json").read_text(encoding="utf-8"))  # noqa: E731
    try:
        go, donem, kb, sinyal, xu = (oku(a) for a in ("gun_ozet", "donem", "kurum_bist30", "sinyal", "xu030"))
    except (OSError, ValueError) as e:
        print("akd30_yorum: girdi yok/bozuk:", e)
        return 1
    try:
        eski = oku("yorum")
    except (OSError, ValueError):
        eski = []
    yeni = uret(go, donem, kb, sinyal, xu, eski)
    yeni[0]["gun"] = max(r["gun"] for r in xu)      # 23.12: hangi güne kadar yazıldığı belli olsun (nabız eskiyeni yakalar)
    (PANO / "yorum.json").write_text(json.dumps(yeni, ensure_ascii=False), encoding="utf-8")
    print("akd30_yorum:", yeni[0]["metin"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
