"""Bölünme provası: bir bedelsiz (1'e N) günü yaşanmadan, akd30 betiklerinin o gün hangi sayıyı bozacağını bulur (LLM yok, ağ yok).

Yöntem: aynı betik iki kez KURU koşar (yutulan.Kuru: diske yazma sanal, ağ ve alt süreç kapalı, saat ayarlı).
  temel    asıl veri
  bolunme  GUN'den önceki günlerde hissenin fiyatı ×KAT, lotu ÷KAT (TL aynı); yani GUN hak günüymüş gibi. Sermaye takvimine de satır girer.
GUN'ün TL'si, yüzdesi, maliyeti ve seviyesi iki koşuda aynı çıkmalıdır: farklı çıkan her sayı bölünme günü bozulacak yerdir.
Kaynak davranışı ölçüldü (24.12.2026, 38 seans): Fintables hak günü SABAHI dünkü kapanışı düzeltilmiş verir (TCELL 09.12: 81,55 → 77,55;
FROTO, AYGAZ aynı), bu yüzden GUN'ün `onceki` alanına dokunulmaz; eski günlerin dosyaları eski ölçekte kalır.

  python bolunme_prova.py [--hisse GUBRF] [--kat 4] [--gun 2026-12-23] [--saat 20:45] [--ham-mum] betik[:arg,arg] ...
  python bolunme_prova.py                       akşam zincirinin varsayılan betikleri (~1 dk)
  python bolunme_prova.py --gun 2026-12-18 --kosu 2026-12-23 ilk_saat:--aksam    hak gününden 3 seans sonra kalan iz
  python bolunme_prova.py canli:1412 canli:1005  GUN'ün o dakikasındaki canlı tur (günün durum dosyaları yokmuş gibi, sonraki dakikalar gizli)
--temel-tut: asıl veri koşusu yeniden yapılmaz (kodda yalnız hak günü davranışı değiştiyse).
--ham-mum: mum arşivleri (range_*.npz, olcek) kaynakta düzeltilmemiş sayılır. Çıkış: 0 fark yok · 1 fark var · 2 betik çöktü.
Ayrıntı: _tmp/bolunme_prova/[<hak günü>_<koşu günü>_ham/]fark_<betik>.txt
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import gzip
import io
import json
import os
import re
import runpy
import shutil
import subprocess
import sys
import tempfile
import time
import traceback
from pathlib import Path

ARAC = Path(__file__).resolve().parent
KOK = Path(os.environ.get("TAKAS_KOK", "C:/dev/takas-analiz"))
KLON = Path(os.environ.get("KLON_ARAC", "D:/dev/bilal-klon/araclar"))
CIKTI = ARAC.parent / "_tmp" / "bolunme_prova"
AKSAM = ("akd30_hikaye", "akd30_pano", "akd30_birlesik:{gun}", "akd30_k1", "akd30_iliski", "bofa_seri", "ilk_saat:--aksam",
         "firsat_dakika:--yaz", "akd30_kurum", "akd30_film", "kurum_dakika:{gun}", "akd30_gunsonu")
FIYAT = {"onceki", "kapanis", "yuksek", "dusuk", "acilis", "ort", "maliyet", "son_kapanis", "net_mal", "mal", "alis_mal", "satis_mal",
         "alis", "satis", "fiyat", "giris", "hedef", "stop", "cikis_fiyat", "f0", "f1", "son_fiyat", "lo", "hi", "gecersiz", "c0"}
LOT = {"lot", "net_lot", "alis_lot", "satis_lot", "islem_lot"}
TARIH = re.compile(r"(20\d\d)-?(\d\d)-?(\d\d)")
VERI = re.compile(r"\.(json|jsonl|csv|gz|npz|pkl|parquet)$")


# ---------- eski ölçeğe çevirme (saf işlevler; hepsi k = 1'e k) ----------
def _c(x, k):
    return x * k if isinstance(x, (int, float)) and not isinstance(x, bool) else x


def sozluk(x, k: float):
    """Adı bilinen fiyat alanları ×k, lot alanları ÷k; TL ve yüzde aynı kalır. Fiyat alanı liste olabilir (hedef: [..])."""
    if isinstance(x, dict):
        return {a: ([_c(y, k) for y in v] if isinstance(v, list) and all(isinstance(y, (int, float)) for y in v) and a in FIYAT
                    else _c(v, k) if a in FIYAT and not isinstance(v, (dict, list)) else _c(v, 1 / k) if a in LOT and not isinstance(v, (dict, list))
                    else sozluk(v, k)) for a, v in x.items()}
    return [sozluk(y, k) for y in x] if isinstance(x, list) else x


def seri_metin(t: str, h: str, k: float) -> str:
    """seri/HHMM.json: yalnız hissenin dalı çözülür (30 hisselik dosyanın tamamını çözmek 6 kat yavaş)."""
    i = t.find(f'"{h}":')
    if i < 0:
        return t
    bas = i + len(h) + 3
    while t[bas] == " ":
        bas += 1
    v, son = json.JSONDecoder().raw_decode(t, bas)
    return t[:bas] + json.dumps([[s[0], _c(s[1], 1 / k), *s[2:]] for s in v], separators=(",", ":")) + t[son:]


def akd_satir(s: list, k: float) -> list:
    """[kurum, net_lot, maliyet, islem_lot, islem_tl]"""
    return [s[0], _c(s[1], 1 / k), _c(s[2], k), _c(s[3], 1 / k), *s[4:]]


def b36(n: int) -> str:
    r, a = "", abs(n)
    while a:
        a, m = divmod(a, 36)
        r = "0123456789abcdefghijklmnopqrstuvwxyz"[m] + r
    return ("-" if n < 0 else "") + (r or "0")


def gecmis(x: dict, gun: str, k: float) -> dict:
    """Takas geçmişi: yeniden eskiye, ilk değer + farklar (base36). Takas günü < gun olan bakiye ÷k (yeni pay hak günü hesaba girer)."""
    t, sinir, kur = x["tarihler"].split(","), gun.replace("-", ""), {}
    for kod, s in x["kurumlar"].items():
        v, cur = [], 0
        for i, p in enumerate(s.split(",")):
            cur = int(p, 36) if i == 0 else cur + int(p, 36)
            v.append(cur)
        v = [round(a / k) if g < sinir else a for g, a in zip(t, v)]
        kur[kod] = ",".join([b36(v[0])] + [b36(b - a) for a, b in zip(v, v[1:])])
    return {**x, "kurumlar": kur}


def cevir_json(yol: str, x, h: str, k: float, gun: str):
    """Tarihli günlük dosya (dosya günü < gun) ya da çok günlük kayıt. Döner: yeni içerik ya da None (dokunulmadı)."""
    ad, m = os.path.basename(yol), TARIH.search(yol)
    dg = "-".join(m.groups()) if m else None
    if ad.startswith(f"{h}_akd_"):
        return {**x, "gunler": {g: [akd_satir(s, k) for s in v] if g < gun else v for g, v in x["gunler"].items()}}
    if ad.startswith(f"{h}_gecmis_"):
        return gecmis(x, gun, k)
    if ad == "b06_mum.json":                  # [tarih, o, h, l, c, TL]
        return {**x, "hisse": {**x["hisse"], h: [[r[0], *(_c(v, k) for v in r[1:5]), *r[5:]] if r[0] < gun else r for r in x["hisse"].get(h, [])]}}
    if ad == "akd30_fiyat.json":
        return {**x, h: {g: _c(v, k) if g < gun else v for g, v in x.get(h, {}).items()}}
    if dg and dg >= gun:
        return None
    if ad == "fiyat_1dk.json":
        for a in ("f", "ohl", "onceki"):
            if h in (x.get(a) or {}):
                v = x[a][h]
                x[a][h] = _c(v, k) if not isinstance(v, dict) else {t: [_c(y, k) for y in z] if isinstance(z, list) else _c(z, k) for t, z in v.items()}
        return x
    if ad == f"hisse_{h}.json":
        return sozluk(x, k)
    if ad == "acilis_hacim.json" and h in x.get("h", {}):
        x["h"][h] = {a: _c(v, 1 / k) if a.endswith("_lot") else _c(v, k) if a.endswith("_fiyat") else v for a, v in x["h"][h].items()}
        return x
    if dg:                                   # günün hikâyesi, kitap arşivi, karne: hissenin kayıtları
        return kayitlar(x, h, k)
    return kayitlar(x, h, k, gun)            # tarihsiz pano dosyası: yalnız kendi `gun` alanı eski olan kayıt


def kayitlar(x, h: str, k: float, gun: str | None = None):
    """hisse/kod/hs/h == h olan sözlükleri (gun verilirse yalnız kaydın günü < gun ise) eski ölçeğe çevirir."""
    if isinstance(x, dict):
        if h in (x.get("hisse"), x.get("kod"), x.get("hs"), x.get("h")):
            g = x.get("gun") or x.get("tarih") or x.get("D")
            return sozluk(x, k) if gun is None or (isinstance(g, str) and g[:10] < gun) else x
        return {a: kayitlar(v, h, k, gun) for a, v in x.items()}
    return [kayitlar(v, h, k, gun) for v in x] if isinstance(x, list) else x


def cevir_tablo(d, h: str, k: float, gun: str):
    """pandas tablo: tarih, hisse + fiyat (maliyet/ohlc) ve lot kolonları."""
    if not {"tarih", "hisse"} <= set(d.columns):
        return None
    m = (d["hisse"] == h) & (d["tarih"].astype(str).str[:10] < gun)
    if not m.any():
        return None
    d = d.copy()
    for a in d.columns:
        if a in FIYAT or a in LOT:
            d[a] = d[a].astype(float)
            d.loc[m, a] = d.loc[m, a] * (k if a in FIYAT else 1 / k)
    return d


def cevir_csv(t: str, ad: str, h: str, k: float, gun: str) -> str | None:
    """Tarihli CSV; hissenin satırı yoksa None. Sermaye takvimine GUN'ün bedelsizi eklenir."""
    nl = "\r\n" if "\r\n" in t[:2000] else "\n"
    s = t.splitlines()
    kol = s[0].lstrip("\ufeff").split(",")
    if ad == "sermaye_artirim.csv":
        s = [r for r in s if not r.startswith(f"{gun},{h},")]
        return nl.join(s + [",".join({"tarih": gun, "hisse": h, "bedelsiz": f"{(k - 1) * 100}", "bedelli": "0.0", "bitis": "",
                                      "sermaye": "1", "dagitildi": "1"}.get(c, "") for c in kol)]) + nl
    if "tarih" not in kol or "hisse" not in kol:
        return None
    it, ih, n = kol.index("tarih"), kol.index("hisse"), 0
    for i, r in enumerate(s[1:], 1):
        if f",{h}," not in r and not r.startswith(h + ","):
            continue
        p = next(csv.reader([r]))
        if p[ih] != h or p[it][:10] >= gun:
            continue
        for j, a in enumerate(kol):
            if p[j] and (a in FIYAT or a in LOT):
                p[j] = repr(float(p[j]) * (k if a in FIYAT else 1 / k))
        s[i], n = ",".join(p), n + 1
    return nl.join(s) + nl if n else None


def cevir_npz(z: dict, k: float, gun: str) -> dict:
    """range_*.npz (t sn, o h l c v) ve olcek (g gün no, c)."""
    s = dt.datetime.fromisoformat(gun)
    if "t" in z:
        m = z["t"] < s.timestamp()
        return {**z, **{a: z[a] * (1 + (k - 1) * m) for a in "ohlc"}, "v": z["v"] / (1 + (k - 1) * m)}
    if "g" in z and "c" in z:
        return {**z, "c": z["c"] * (1 + (k - 1) * (z["g"] < (s.date() - dt.date(1970, 1, 1)).days))}
    return z


# ---------- canlı tur ----------
def gelecegi_gizle(kuru, anahtar, gun: str, an: str) -> None:
    """GUN'ün `an`dan sonraki seri dosyaları listelenmez; o güne ait durum ve çıktı dosyaları (sinyal_durum, alarm_durum, <GUN>.json) yok sayılır."""
    sinir, kok = an.replace(":", ""), KOK / "data/raw"
    for k in [*(kok / "akd30_pano").glob("*.json*"), *(ARAC.parent / "veri").glob("*.json*"), *kok.glob(f"akd30_*/{gun}*"), *(kok / "akd30_pano").glob(f"*{gun}*"),
              *(kok / "akd30_pano/gunluk").glob(f"{gun}*")]:
        if k.is_file() and (gun in k.name or (k.suffix == ".json" and re.search(rf'"(gun|tarih|son_gun)":\\s*"{gun}"', k.read_text(encoding="utf-8", errors="replace")[:400]))):
            kuru.silinen.add(anahtar(k))
    kesik = re.compile(rf"anlik[/\\\\]{gun}[/\\\\]seri(100|_hacim)?$")
    tara, liste = os.scandir, os.listdir

    class Tarama:                                  # os.scandir sonucu gibi: hem yineleyici hem `with` nesnesi
        def __init__(self, g):
            self.g = iter(g)

        __iter__, __enter__, __exit__, close = (lambda s: s), (lambda s: s), (lambda s, *a: None), (lambda s: None)

        def __next__(self):
            return next(self.g)

    def gorunur(kl, ad: str) -> bool:
        kl = os.fspath(kl)
        return not (kesik.search(kl) and ad[:4] > sinir) and anahtar(os.path.join(kl, ad)) not in kuru.silinen
    os.scandir = lambda kl=".": Tarama(e for e in tara(kl) if isinstance(kl, int) or gorunur(kl, e.name))
    os.listdir = lambda kl=".": [x for x in liste(kl) if gorunur(kl, x)]


def canli_tur(gun: str, an: str) -> None:
    """akd30_canli.tur'un ağ istemeyen adımları, aynı sırayla. Telegram ve portal yalnız sayılır; portal gövdesi portal_govde.json'a yazılır."""
    sys.path.insert(0, str(KOK))
    import takas_radar.telegram as TG
    giden: list = []
    for ad in ("mesaj", "gorsel", "belge"):
        if hasattr(TG, ad):
            setattr(TG, ad, lambda *a, **k: giden.append(str(a[0])[:400] if a else ""))
    import akd30_alarm, akd30_anlik, akd30_endeks, akd30_karne, akd30_kitap, akd30_portal, akd30_sinyal, akd30_strateji, akd30_yakin, firsat_canli  # noqa: E401
    PANO = KOK / "data/raw/akd30_pano"
    for ad, f in (("anlik", lambda: akd30_anlik.main(akd30_anlik.BIST30, gun)), ("alarm", lambda: akd30_alarm.tur(an, gun, True)), ("strateji", lambda: akd30_strateji.tur(an)),
                  ("kitap", lambda: akd30_kitap.tur(an)), ("yakin", lambda: akd30_yakin.tur(an)), ("endeks", lambda: akd30_endeks.tur(an)), ("firsat", lambda: firsat_canli.tur(True)),
                  ("sinyal", lambda: akd30_sinyal.tur(an)), ("karne", lambda: akd30_karne.main([gun]) if hasattr(akd30_karne, "main") else None),
                  ("portal", lambda: (PANO / "portal_govde.json").write_text(json.dumps(akd30_portal.govde_kur(), ensure_ascii=False), encoding="utf-8"))):
        try:
            print(f"[{an}] {ad}:", str(f())[:300])
        except Exception as e:  # noqa: BLE001
            print(f"[{an}] {ad}: HATA", "".join(traceback.format_exception(e)[-2:])[-400:])
    (PANO / "telegram_giden.json").write_text(json.dumps(giden, ensure_ascii=False), encoding="utf-8")


# ---------- kuru koşu ----------
def kosucu(a) -> int:
    """Tek betik, tek senaryo (ayrı süreç). Yazılanları CIKTI/<senaryo>/<betik>/ altına koyar."""
    sys.path.insert(0, str(KLON))
    import yutulan
    h, k, gun, atla = a.hisse, a.kat, a.gun, set()
    ad, _, arg = a.betik[0].partition(":")
    canli = f"{arg[:2]}:{arg[2:4]}" if ad == "canli" else None
    ac0, tmp = io.open, tempfile.mkdtemp(prefix="bolprova_")

    class Prova(yutulan.Kuru):
        bellek: dict = {}

        def cevir(self, yol: str):
            """Okunan dosyanın eski ölçekteki hâli: metin (str), geçici dosya (Path) ya da None (dokunulmadı)."""
            p = yol.replace("\\", "/")
            if not VERI.search(p) or "site-packages" in p or "/Lib/" in p:
                return None
            m, ad = TARIH.search(p), os.path.basename(p)
            eski = not m or "-".join(m.groups()) < gun
            if re.search(r"/seri(100)?/\d{4}\.json$", p):
                return seri_metin(ac0(yol, encoding="utf-8").read(), h, k) if eski else None
            if "/seri_hacim/" in p or (not eski and not ad.startswith(h + "_")):
                return None
            if p.endswith(".npz"):
                if h not in p or not a.ham_mum:
                    return None
                import numpy as np
                with ac0(yol, "rb") as f:
                    z = dict(np.load(f, allow_pickle=True))
                np.savez(b := io.BytesIO(), **cevir_npz(z, k, gun))      # savez'e yol verilirse sanal diske yazar, gerçek dosya hiç oluşmaz
                with ac0(ac := Path(tmp) / f"{abs(hash(p))}.npz", "wb") as f:
                    f.write(b.getvalue())
                return ac
            if p.endswith(".pkl"):
                import pandas as pd
                with ac0(yol, "rb") as f:
                    d = pd.read_pickle(f)
                d = cevir_tablo(d, h, k, gun) if hasattr(d, "columns") else None
                if d is None:
                    atla.add(p)
                    return None
                with ac0(ac := Path(tmp) / f"{abs(hash(p))}.pkl", "wb") as f:
                    d.to_pickle(f)
                return ac
            if p.endswith(".gz"):
                with ac0(yol, "rb") as f:
                    if h.encode() in gzip.decompress(f.read()):
                        atla.add(p)
                return None
            t = ac0(yol, encoding="utf-8", errors="replace").read()
            if h not in t and h not in ad and ad != "sermaye_artirim.csv":
                return None
            if p.endswith(".csv"):
                y = cevir_csv(t, ad, h, k, gun)
            elif p.endswith(".jsonl"):
                y = "\n".join(json.dumps(kayitlar(json.loads(r), h, k, gun), ensure_ascii=False) if h in r else r for r in t.splitlines()) + "\n"
            else:
                try:
                    x = json.loads(t)
                    ilk = json.dumps(x, ensure_ascii=False)
                    x = cevir_json(p, x, h, k, gun)
                    y = None if x is None else json.dumps(x, ensure_ascii=False)
                    y = None if y == ilk else y
                except ValueError:
                    y = None
            if y is None:
                atla.add(p)
            return y

        def ac(self, dosya, mode="r", *x, **kw):
            if canli and isinstance(dosya, (str, os.PathLike)) and str(dosya).replace("\\", "/").endswith(f"anlik/{a.kosu or gun}/fiyat_1dk.json") and not any(c in mode for c in "wax+"):
                if "kesik" not in self.bellek:
                    j = json.loads(ac0(dosya, encoding="utf-8").read())
                    for q in ("f", "ohl"):
                        j[q] = {s: {z: v for z, v in y.items() if z <= canli} for s, y in (j.get(q) or {}).items()}
                    self.bellek["kesik"] = json.dumps(j)
                return io.BytesIO(self.bellek["kesik"].encode()) if "b" in mode else io.StringIO(self.bellek["kesik"])
            if a.senaryo == "bolunme" and isinstance(dosya, (str, os.PathLike)) and not any(c in mode for c in "wax+"):
                n = yutulan._anahtar(dosya)
                if n not in self.harita and n not in self.silinen and os.path.isfile(n):
                    if n not in self.bellek:
                        self.bellek[n] = self.cevir(os.path.abspath(os.fspath(dosya)))
                    v = self.bellek[n]
                    if isinstance(v, str):
                        if re.search(r"[/\\]seri(100)?[/\\]\d{4}\.json$", n):
                            del self.bellek[n]                 # 16 bin dosya: bellekte tutma
                        return io.BytesIO(v.encode("utf-8")) if "b" in mode else io.StringIO(v)
                    if isinstance(v, Path):
                        return ac0(v, mode, *x, **kw)
            return super().ac(dosya, mode, *x, **kw)

    if canli:
        ad, a.saat = f"canli_{arg}", canli
    kosu = a.kosu or gun
    arg = [y.format(gun=kosu) for y in arg.split(",") if y]
    yol, hedef = str(ARAC / f"{ad}.py"), CIKTI / a.senaryo / ad
    hedef.mkdir(parents=True, exist_ok=True)          # kur() sonrası klasör açma kapalı
    kuru, rc = Prova(), 0
    kuru.silinen.add(yutulan._anahtar(ARAC.parent / "veri/_onbellek/hak_orani.json"))      # önbellek asıl veriden: iki koşu da kendisi ölçsün
    if canli:
        gelecegi_gizle(kuru, yutulan._anahtar, kosu, canli)
    kuru.kur()
    yutulan.saat_kur(dt.datetime.fromisoformat(f"{kosu} {a.saat}"))
    time.sleep = lambda s=0: None                     # ağ kapalı: yeniden deneme beklemeleri (tvsiz 20/45/90 sn) boşa geçer
    sys.argv, sys.path[0] = [yol, *arg], str(ARAC)
    try:
        canli_tur(kosu, canli) if canli else runpy.run_path(yol, run_name="__main__")
    except SystemExit as e:
        rc = e.code if isinstance(e.code, int) else int(bool(e.code))
    except BaseException as e:  # noqa: BLE001
        rc = 99
        print("ÇÖKTÜ:", "".join(traceback.format_exception(e)[-3:])[-900:])
    for y in kuru.yazilan:
        g = kuru.harita.get(yutulan._anahtar(y))
        if g and os.path.isfile(g):
            with ac0(g, "rb") as f, ac0(hedef / os.path.basename(y), "wb") as c:
                c.write(f.read())
    with ac0(hedef / "_atlanan.txt", "w", encoding="utf-8") as f:
        f.write("\n".join(sorted(atla)))
    kuru.kapat(tmp)
    return 0 if rc != 99 else 99


# ---------- kıyas ----------
def kimlik(x: list) -> dict | None:
    """Kayıt listesi -> {kimlik: kayıt}; kimlik tekil değilse None (sırayla kıyaslanır)."""
    if not all(isinstance(r, dict) for r in x):
        return None
    k = {":".join(str(r[q]) for q in ("id", "hisse", "hs", "kod", "h", "gun", "tur", "kural", "tip", "an", "taraf", "kurum", "k") if isinstance(r.get(q), str)): r for r in x}
    return k if len(k) == len(x) and "" not in k else None


def fark(a, b, yol: str = "", pay: float = 0.004):
    """İki JSON ağacının farklı yaprakları: (yol, temel, bölünme). Sayıda göreli pay (lot yuvarlaması), sözlük kaydında kod yola yazılır."""
    if isinstance(a, dict) and isinstance(b, dict):
        for k in [*a, *(k for k in b if k not in a)]:
            yield from fark(a.get(k, "<yok>"), b.get(k, "<yok>"), f"{yol}.{k}", pay)
    elif isinstance(a, list) and isinstance(b, list) and a and b and (ka := kimlik(a)) and (kb := kimlik(b)):
        for q in [*ka, *(q for q in kb if q not in ka)]:
            if q in ka and q in kb:
                yield from fark(ka[q], kb[q], f"{yol}[{q}]", pay)
            else:
                yield f"{yol}[{q}]", *(("var", "<yok>") if q in ka else ("<yok>", "var"))
    elif isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            yield f"{yol}[adet]", len(a), len(b)
        for i, (x, y) in enumerate(zip(a, b)):
            ek = ""
            if isinstance(x, dict):
                ek = ":".join(str(x[q]) for q in ("hisse", "hs", "kod", "h", "gun", "kurum", "k") if isinstance(x.get(q), str))
            yield from fark(x, y, f"{yol}[{ek or i}]", pay)
    elif isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool):
        if abs(a - b) > max(pay * max(abs(a), abs(b)), 1.01 if isinstance(a, int) and isinstance(b, int) else 1e-9):
            yield yol, a, b
    elif a != b:
        yield yol, a, b


def oku(p: Path):
    t = p.read_text(encoding="utf-8", errors="replace")
    if p.suffix == ".jsonl":
        return [json.loads(r) for r in t.splitlines() if r.strip()]
    try:
        return json.loads(t)
    except ValueError:
        return t.splitlines()


def kalip(y: str) -> str:
    """Fark yolu -> alan kalıbı (hisse, gün ve sıra düşer)."""
    return re.sub(r"\[[^\]]*\]", "[]", re.sub(r"\.(?:[A-Z]{2,6}\d?|\d[\d:\-]*)(?=[.\[]|$)", ".*", y))


def karsilastir(ad: str) -> tuple[int, list[str]]:
    t, b, say, sat, ham = CIKTI / "temel" / ad, CIKTI / "bolunme" / ad, 0, [], []
    for p in sorted({x.name for d in (t, b) if d.is_dir() for x in d.iterdir()} - {"_atlanan.txt"}):
        if not (t / p).exists() or not (b / p).exists():
            sat.append(f"  {p}: yalnız {'temel' if (t / p).exists() else 'bölünme'} koşusunda yazıldı")
            say += 1
            continue
        if Path(p).suffix not in (".json", ".jsonl", ".txt", ".csv", ".md"):
            if (t / p).read_bytes() != (b / p).read_bytes():
                sat.append(f"  {p}: içerik farklı (ikili dosya)")
                say += 1
            continue
        g: dict = {}
        for y, x, z in fark(oku(t / p), oku(b / p)):
            if re.search(r"uretim|okuma|\.z$|zaman|sure", y):
                continue
            ham.append(f"{p}{y}\t{str(x)[:160]}\t{str(z)[:160]}")
            g.setdefault(kalip(y), []).append((y, x, z))
        for kl, v in sorted(g.items(), key=lambda q: -len(q[1])):
            y, x, z = v[0]
            sat.append(f"  {p}{kl} ×{len(v)}: {y[-60:]}  {str(x)[:70]} → {str(z)[:70]}")
        say += sum(len(v) for v in g.values())
    (CIKTI / f"fark_{ad}.txt").write_text("\n".join(ham), encoding="utf-8")
    return say, sat


def klasor(b: str) -> str:
    ad, _, arg = b.partition(":")
    return f"canli_{arg}" if ad == "canli" else ad


def main() -> int:
    ap = argparse.ArgumentParser(description="akd30 bölünme provası")
    ap.add_argument("--hisse", default="GUBRF")
    ap.add_argument("--kat", type=float, default=4)
    ap.add_argument("--gun", default="2026-12-23", help="hak günü")
    ap.add_argument("--kosu", help="betiklerin koştuğu gün (varsayılan: hak günü); sonraki günlerde kalan izi ölçer")
    ap.add_argument("--saat", default="20:45")
    ap.add_argument("--ham-mum", action="store_true")
    ap.add_argument("--temel-tut", action="store_true")
    ap.add_argument("--senaryo", help=argparse.SUPPRESS)
    ap.add_argument("--ilk", type=int, default=14, help="betik başına basılan alan kalıbı")
    ap.add_argument("--en-cok", type=int, default=6, help="aynı anda koşan süreç")
    ap.add_argument("betik", nargs="*")
    a = ap.parse_args()
    global CIKTI                                      # her senaryo kendi klasöründe: aynı anda koşan provalar birbirini ezmez
    ek = "_".join(x for x in (a.gun if a.kosu or a.gun != "2026-12-23" else "", a.kosu or "", "ham" if a.ham_mum else "") if x)
    CIKTI = CIKTI / ek if ek else CIKTI
    if a.senaryo:
        return kosucu(a)
    betikler = a.betik or list(AKSAM)
    for s in ("temel", "bolunme"):
        for b in betikler:
            if s == "bolunme" or not a.temel_tut:
                shutil.rmtree(CIKTI / s / klasor(b), ignore_errors=True)
    CIKTI.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    is_, kosan, rc = [(b, s) for b in betikler for s in (("bolunme",) if a.temel_tut and (CIKTI / "temel" / klasor(b)).is_dir() else ("temel", "bolunme"))], {}, {}
    while is_ or kosan:
        while is_ and len(kosan) < a.en_cok:
            b, s = is_.pop(0)
            f = open(CIKTI / f"cikti_{klasor(b)}_{s}.txt", "w", encoding="utf-8")
            kosan[(b, s)] = (subprocess.Popen([sys.executable, "-X", "utf8", __file__, "--senaryo", s, "--hisse", a.hisse, "--kat", str(a.kat), "--gun", a.gun, *(["--kosu", a.kosu] if a.kosu else []),
                                               "--saat", a.saat, *(["--ham-mum"] if a.ham_mum else []), b], stdout=f, stderr=f, env=env,
                                              cwd=str(ARAC.parent), creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)), f)
        for q, (p, f) in list(kosan.items()):
            try:
                rc[q] = p.wait(0.2)
                f.close()
                del kosan[q]
            except subprocess.TimeoutExpired:
                pass
    top = 0
    for b in betikler:
        ad = klasor(b)
        n, sat = karsilastir(ad)
        cok = [s for s in ("temel", "bolunme") if rc.get((b, s))]
        atl = (CIKTI / "bolunme" / ad / "_atlanan.txt")
        atl = [x for x in atl.read_text(encoding="utf-8").splitlines() if x] if atl.exists() else []
        kume = sorted({re.sub(TARIH, "<GUN>", x) for x in atl})
        print(f"## {ad}: {n} fark" + (f" · ÇÖKTÜ: {cok}" if cok else "") + (f" · çevrilmeyen girdi {len(atl)}: {' '.join(Path(x).name for x in kume[:9])}" if atl else ""))
        print("\n".join(sat[:a.ilk]) + (f"\n  … {len(sat) - a.ilk} kalıp daha" if len(sat) > a.ilk else "") if sat else "  temiz")
        top += n
        if cok:
            top += 1
    print(f"TOPLAM {top} fark · {a.hisse} 1'e {a.kat:g} · hak günü {a.gun}" + (f" · koşu günü {a.kosu}" if a.kosu else ""))
    return 2 if any(rc.values()) else int(top > 0)


if __name__ == "__main__":
    sys.exit(main())
