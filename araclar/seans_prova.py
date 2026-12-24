"""Seans provası: yarının canlı seansını bu gece baştan sona koşar (LLM yok, ağ yok, asıl dosyalara dokunmaz).

Neden (24.12.2026): canlı kod gece değişiyor, ilk kez 09:55'te gerçek seansta koşuyordu. bolunme_prova tek dakikayı BOŞ durumla dener;
durum biriktiren hatalar (20. alarm sonrası sıra, ilk saat kaydı, gün değişimi, kapanış kademesi) orada görünmez.

Nasıl: kod ve veri `_tmp/seans_prova/` altına kopyalanır, koddaki sabit yollar kopyaya çevrilir. akd30_canli.tur DEĞİŞMEDEN koşar; yalnız
tarayıcı sayfası sahtedir: --kaynak gününün kayıtlı dakikalarını --gun günüymüş gibi verir (fiyat dünkü kapanışa ölçeklenir, günün
yüzdeleri aynı kalır). Saat o dakikaya kurulur, durum dosyaları turdan tura taşınır. Telegram ve portal gönderimi yakalanıp dosyaya yazılır.

  python seans_prova.py                       son seans → sıradaki seans, 27 dakika noktası (~1,5 dk)
  python seans_prova.py --tam                 73 nokta (~4,5 dk)
  python seans_prova.py --kaynak 2026-12-22 --gun 2026-12-24 --anlar 0956,1000,1412
  python seans_prova.py --temizle             kopyayı siler (eski gün klasörleri bağlantıdır; elle `rm -rf` YAPMA)
Çıktı: _tmp/seans_prova/cikti/ (gunluk.txt, portal_HHMM.json, telegram.jsonl, ozet.json). Çıkış: 0 temiz · 1 hata adı ya da dışarı yazma var · 2 çöktü.
Provada görülmeyenler: Chrome/oturum, gerçek ağ, teknik bölge alt süreci (ta_bolge; dünkü 60
alarmın 29'u bundan) ve profil devri. Nokta seyrek olduğundan alarm SAYISI canlıyla kıyaslanmaz (73 noktada 16, canlıda 60).
"""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import io
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

BU = Path(__file__).resolve()
AKD = BU.parents[1]
TAKAS = Path("D:/dev/takas-analiz")
KUM = AKD / "_tmp" / "seans_prova"
PY = TAKAS / ".venv/Scripts/python.exe"
KLON = Path("D:/dev/bilal-klon/araclar")
AGIR = ("oyun*", "dakika2212", "bt1511", "evrensel_sonuc.json", "b06_G.json", "b07_*", "b16_G.json", "akd_geri_2511.csv", "_yedek*", "_1*gun_1811")
HIZLI = "0956 0958 1001 1005 1010 1015 1021 1030 1045 1101 1106 1130 1200 1300 1412 1500 1600 1700 1735 1756 1801 1806 1810 1811 1812 1813 1814".split()
TAM = ("0956 0957 0958 0959 1000 1001 1002 1003 1005 1007 1010 1012 1015 1018 1020 1021 1023 1025 1030 1035 1040 1045 1050 1055 1059 1100 1101 1102 "
       "1106 1110 1120 1130 1140 1150 1200 1215 1230 1245 1300 1315 1330 1345 1400 1412 1425 1430 1435 1445 1500 1515 1530 1545 1600 1615 1630 "
       "1645 1700 1715 1730 1740 1750 1755 1756 1800 1801 1805 1806 1809 1810 1811 1812 1813 1814").split()
HATA = re.compile(r"\b(?!URLError)[A-Z]\w*(?:Error|Exception)\b[^|\n]{0,110}|HATA[^|\n]{0,110}")


# ---------------------------------------------------------------- kopya
def _kopya(k: Path, h: Path, *ek: str) -> None:
    r = subprocess.run(["robocopy", str(k), str(h), "/MIR", "/MT:16", "/R:1", "/W:1", "/NFL", "/NDL", "/NJH", "/NJS", "/NP", *ek], capture_output=True)
    if r.returncode >= 8:
        sys.exit(f"kopya başarısız ({r.returncode}): {k}")


def baglari_coz() -> None:
    """Eski gün bağlantılarını kaldırır (hedefe dokunmaz)."""
    d = KUM / "takas-analiz/data/raw/anlik"
    for x in d.iterdir() if d.is_dir() else ():
        if os.path.isjunction(x):
            os.rmdir(x)


def temizle() -> None:
    baglari_coz()
    if any(os.path.isjunction(os.path.join(k, x)) for k, ds, _ in os.walk(KUM) for x in ds):
        sys.exit("kopyada beklenmeyen bağlantı var, silinmedi")
    shutil.rmtree(KUM, ignore_errors=True)


def hazirla(kaynak: str, gun: str) -> None:
    import _winapi
    baglari_coz()
    A, T = KUM / "akd30", KUM / "takas-analiz"
    for ad in ("araclar", "fikirler"):
        _kopya(AKD / ad, A / ad, "/XD", "__pycache__")
    _kopya(AKD / "veri", A / "veri", "/XD", *AGIR, "/XF", *AGIR, "*.bak*")
    _kopya(AKD / "logs", A / "logs", "/XF", "bt1511*")
    for ad in ("takas_radar", "config"):
        _kopya(TAKAS / ad, T / ad, "/XD", "__pycache__")
    _kopya(TAKAS / "araclar", T / "araclar", "/XD", "*", "/XF", "*.py", "*.ps1")
    _kopya(TAKAS / "logs", T / "logs")
    _kopya(TAKAS / "data", T / "data", "/XD", "_tarayici_profili", "_yedek*", "yedek*", str(TAKAS / "data/raw/anlik"), str(T / "data/raw/anlik"), "/XF", "*.bak*", "yedek_*")
    an = T / "data/raw/anlik"
    if an.is_dir():
        shutil.rmtree(an)                                  # bağlar yukarıda çözüldü: kalan yalnız önceki provanın günü
    an.mkdir(parents=True)
    for g in (TAKAS / "data/raw/anlik").iterdir():
        if g.is_dir() and g.name < gun:
            _winapi.CreateJunction(str(g), str(an / g.name))
    (T / ".env").write_text("".join(f"{a}=prova\n" for a in ("AKD30_YAZ_ANAHTAR", "TELEGRAM_TOKEN", "TELEGRAM_CHAT_ID")), encoding="utf-8")
    kalip = re.compile(r"[CD]:([/\\]|\\\\)dev\1(takas-analiz|akd30)(?![\w-])")      # tek geçiş: çevrilen yol yeniden çevrilmesin
    n = 0
    for p in [*A.glob("araclar/*.py"), *A.glob("fikirler/*.py"), *T.glob("takas_radar/**/*.py")]:
        if p.name == BU.name:
            continue
        s = p.read_text(encoding="utf-8")
        y = kalip.sub(lambda m: (KUM / m[2]).as_posix(), s)
        if y != s:
            p.write_text(y, encoding="utf-8")
            n += 1
    shutil.rmtree(KUM / "cikti", ignore_errors=True)
    (KUM / "cikti").mkdir()
    (KUM / "gecici").mkdir(exist_ok=True)
    print(f"kopya hazır: {n} dosyada yol çevrildi, kaynak {kaynak} → gün {gun}", flush=True)


# ---------------------------------------------------------------- kum havuzu (yalnız --ic sürecinde)
class Saat:
    """Ayarlanabilir sahte saat: date.today, datetime.now, time.time, localtime, strftime."""

    def __init__(self):
        self.asil, self.kay = time.time, 0.0

    def kur(self):
        import pandas  # noqa: F401  (gerçek datetime sınıfını ister, sahtesinden önce yüklenmeli)
        S, D, T = self, dt.date, dt.datetime
        simdi, yerel, gm, bic = (lambda: S.asil() + S.kay), time.localtime, time.gmtime, time.strftime

        class SahteT(T):
            @classmethod
            def now(cls, tz=None):
                return cls.fromtimestamp(simdi(), tz)

            @classmethod
            def today(cls):
                return cls.now()

            @classmethod
            def utcnow(cls):
                return cls.fromtimestamp(simdi(), dt.timezone.utc).replace(tzinfo=None)

        class _M(type):
            def __instancecheck__(cls, x):
                return isinstance(x, D)

        class SahteD(D, metaclass=_M):
            @classmethod
            def today(cls):
                return T.fromtimestamp(simdi()).date()
        time.time, time.localtime, time.gmtime = simdi, (lambda s=None: yerel(simdi() if s is None else s)), (lambda s=None: gm(simdi() if s is None else s))
        time.strftime, time.sleep = (lambda f, t=None: bic(f, t if t is not None else yerel(simdi()))), (lambda s=0: None)
        self.T, dt.datetime, dt.date = T, SahteT, SahteD

    def ayarla(self, gun: str, an: str, sn: int = 4):
        self.kay = self.T.fromisoformat(f"{gun} {an[:2]}:{an[2:4]}:{sn:02d}").timestamp() - self.asil()


class Kalkan:
    """Kopya dışına yazmayı durdurur ve sayar; kopyaya yazılanları tur sonunda sahte saate damgalar."""

    def __init__(self):
        self.ihlal: collections.Counter = collections.Counter()
        self.yazilan: set[str] = set()
        self.kok = os.path.normcase(os.path.realpath(KUM))

    def bak(self, yol) -> None:
        if isinstance(yol, int) or str(yol).upper() in ("NUL", "CON"):
            return
        g = os.path.normcase(os.path.realpath(os.fspath(yol)))
        if not g.startswith(self.kok + os.sep):
            self.ihlal[g] += 1
            raise PermissionError(13, "prova: kopya dışına yazma", str(yol))
        self.yazilan.add(g)

    def kur(self):
        import builtins
        ac = io.open

        def _ac(dosya, mode="r", *a, **k):
            if any(c in mode for c in "wax+"):
                self.bak(dosya)
            return ac(dosya, mode, *a, **k)
        builtins.open = io.open = _ac
        for ad, kac in (("replace", 2), ("rename", 2), ("remove", 1), ("unlink", 1), ("rmdir", 1), ("mkdir", 1)):
            def sar(f, kac=kac):
                def g(*a, **k):
                    for y in a[:kac]:
                        self.bak(y)
                    return f(*a, **k)
                return g
            setattr(os, ad, sar(getattr(os, ad)))

    def damgala(self, z: float):
        for y in self.yazilan:
            if os.path.isfile(y):
                os.utime(y, (z, z))
        self.yazilan.clear()


class Kayit:
    """Kaynak günün kayıtlı dakikaları (tarayıcının vereceği yanıtlar bunlardan kurulur)."""

    def __init__(self, kaynak: str, gun: str):
        self.k, self.gun, self.d = kaynak, gun, KUM / "takas-analiz/data/raw/anlik" / kaynak
        f = json.loads((self.d / "fiyat_1dk.json").read_text(encoding="utf-8"))
        self.f, self.ohl, self.onceki = f["f"], f.get("ohl") or {}, f.get("onceki") or {}
        self.son = {h: v[max(v)] for h, v in self.f.items() if v}
        self.r = {h: self.son[h] / self.onceki[h] for h in self.son if self.onceki.get(h)}      # bugünün yolu dünkü kapanıştan başlasın
        self.sat = {}
        for p in self.d.glob("hisse_*.json"):
            self.sat[p.stem[6:]] = {x["kurum"]: x["hacim"] for x in json.loads(p.read_text(encoding="utf-8"))["satirlar"]}
        self.anlar = {ad: sorted(p.stem for p in (self.d / ad).glob("*.json")) for ad in ("seri", "seri100")}
        self.bellek: dict = {}

    def al(self, ad: str, an: str):
        """`an`da ya da öncesindeki son kayıt."""
        q = [x for x in self.anlar["seri100" if ad == "seri100" else "seri"] if x <= an]
        if not q:
            return None
        if self.bellek.get(ad, ("",))[0] != q[-1]:
            self.bellek[ad] = (q[-1], json.loads((self.d / ad / f"{q[-1]}.json").read_text(encoding="utf-8")))
        return self.bellek[ad][1]

    def akd(self, kodlar, an):
        s, h, out = self.al("seri", an) or {}, self.al("seri_hacim", an) or {}, {}
        for k in kodlar:
            if k not in s:
                out[k] = {"results": []}
                continue
            r, son = self.r.get(k, 1), self.sat.get(k, {})
            top, art = sum(son.values()) or 1, sum(x[1] for x in s[k] if x[1] > 0) or 1
            oran = 2 * (h.get(k) or 0) / top
            out[k] = {"end": f"{self.gun} 00:00:00", "results": [
                {"brokerage": b, "net": {"size": lot, "cost": (tl / lot * r if lot else 0), "percentage": lot / art},
                 "total": {"volume": son.get(b, 0) * oran * r, "percentage": son.get(b, 0) / top, "cost": (tl / lot * r if lot else 0)}} for b, lot, tl in s[k]]}
        return out

    def kurum(self, kurumlar, kodlar):
        d, out = self.al("seri100", self.an), {b: [] for b in kurumlar}
        if not d:
            return {b: 503 for b in kurumlar}
        for k in kodlar:
            sat = (d["seri"] or {}).get(k) or []
            for b, lot, tl in sat:
                if b in out:
                    out[b].append([k, lot, (tl / lot * self.r.get(k, 1) if lot else 0), 2 * (d["hacim"].get(k) or 0) * self.r.get(k, 1) / len(sat)])
        return out

    def _ts(self, gun, hm):
        return int(dt.datetime.fromisoformat(f"{gun} {hm}").timestamp())

    def mum(self, k, bas):
        f, o, r, s = self.f.get(k), self.ohl.get(k, {}), self.r.get(k, 1), f"{self.an[:2]}:{self.an[2:4]}"
        if not f:
            return "no_data"
        z = [x for x in sorted(f) if x <= s and self._ts(self.gun, x) - 60 >= bas]
        y = lambda v: round(v * r, 2)
        return {"rt": True, "t": [self._ts(self.gun, x) - 60 for x in z], "c": [y(f[x]) for x in z],
                **{ad: [y(o[x][i]) if x in o else None for x in z] for i, ad in enumerate("ohl")}}

    def gunluk(self, k):
        if k not in self.son or k not in self.onceki:
            return "no_data"
        g0 = (dt.datetime.fromisoformat(self.k) - dt.timedelta(days=1)).date().isoformat()
        c = [self.onceki[k], self.son[k]]
        return {"rt": True, "t": [self._ts(g0, "10:00"), self._ts(self.k, "10:00")], "c": c, "o": c, "h": c, "l": c}

    def viop(self, kodlar):
        out, b = {}, dt.date.fromisoformat(self.gun)
        for k in kodlar:
            m = re.fullmatch(r"F_(\w+?)(\d\d)(\d\d)", k)
            q = self.mum(m[1] if m else k, 0)
            if m and isinstance(q, dict):
                kat = 1 + 0.42 * max((dt.date(2000 + int(m[3]), int(m[2]), 28) - b).days, 1) / 365
                q = {**q, "c": [round(c * kat, 2) for c in q["c"]]}
            out[k] = {a: q[a] for a in ("t", "c", "rt")} if isinstance(q, dict) else q
        return out


def ic(kaynak: str, gun: str, anlar: list[str]) -> int:
    """Kopyanın içinde koşan süreç."""
    sys.stdout.reconfigure(encoding="utf-8")
    cikti, saat, kalkan = KUM / "cikti", Saat(), Kalkan()
    saat.kur()
    saat.ayarla(gun, "0955")
    kalkan.kur()
    import socket
    import urllib.request

    def kapali(*a, **k):
        raise OSError("prova: ağ kapalı")
    socket.socket.connect = socket.socket.connect_ex = socket.create_connection = socket.getaddrinfo = kapali
    giden, posta, surec = [], collections.Counter(), collections.Counter()
    an = ["0955"]

    class Yanit(io.BytesIO):
        status = code = 200

    def sahte_ac(istek, *a, **k):
        url, veri = getattr(istek, "full_url", istek), getattr(istek, "data", None) or b""
        ad = "telegram" if "api.telegram.org" in url else url.split("?")[0].split("/", 3)[-1]
        posta[ad] += 1
        if ad == "telegram":
            from urllib.parse import unquote_plus
            giden.append({"an": an[0], "yontem": url.rsplit("/", 1)[-1], "metin": unquote_plus(veri[:4000].decode("utf-8", "replace"))})
        elif ad.endswith("akd30/anlik"):
            (cikti / f"portal_{an[0]}.json").write_bytes(veri)
        return Yanit(json.dumps({"ok": True, "agir": 1, "result": {"message_id": posta[ad], "message_thread_id": 1}}).encode())
    urllib.request.urlopen = sahte_ac

    class Surec:                                          # alt süreç açılmaz, "bitti" sayılır
        returncode, stdout, stderr, pid = 0, None, None, 0

        def __init__(self, arg, *a, **k):
            surec[" ".join(map(str, arg))[:90] if isinstance(arg, (list, tuple)) else str(arg)[:90]] += 1

        poll = wait = lambda s, *a, **k: 0
        communicate = lambda s, *a, **k: (b"", b"")
        __enter__ = lambda s: s
        __exit__ = lambda s, *a: None
        kill = terminate = lambda s: None
    subprocess.Popen = Surec
    subprocess.run = lambda arg, *a, **k: (Surec(arg), subprocess.CompletedProcess(arg, 0, "prova" if k.get("text") else b"prova", "" if k.get("text") else b""))[1]

    sys.path.insert(0, str(KUM / "akd30/araclar"))
    import akd30_canli as C
    import akd30_viop as V
    for m in (C, V):
        assert os.path.normcase(os.path.realpath(m.__file__)).startswith(kalkan.kok), m.__file__
    C.ta_bolge_tur, dmg = (lambda an: ""), C._dmg

    def adim_sonu(ad, b):                                 # sonraki adım dosya yaşını sahte saatle görsün (nabız "güncellenmiyor" demesin)
        kalkan.damgala(time.time())
        return dmg(ad, b)
    C._dmg = adim_sonu
    K = Kayit(kaynak, gun)

    class Sayfa:
        url = "https://fintables.com/prova"
        goto = wait_for_function = wait_for_timeout = lambda s, *a, **k: None

        def evaluate(self, js, arg=None):
            K.an = f"{dt.datetime.now():%H%M}"
            if js == C._CEK:
                return K.akd(arg[0], K.an)
            if js == C._FIYAT:
                return {k: K.gunluk(k) if len(arg) > 3 and arg[3] == "1D" else K.mum(k, arg[1]) for k in arg[0]}
            if js == V._FIYAT_BUTCE:
                return K.viop(arg[0])
            if js == C._KUR_CEK:
                return K.kurum(arg[0], arg[1])
            if js == C._KUR_LISTE:
                return sorted({x[0] for v in (K.al("seri", "1810") or {}).values() for x in v})
            return "!!window" in js or None

    class O:
        page = Sayfa()

    sayac = None
    if KLON.is_dir():
        sys.path.append(str(KLON))
        import yutulan
        yutulan.DISARI += ("seans_prova.py",)
        sayac = yutulan.Sayac()
        sayac.bagla()
    gunluk_yol, ham, onceki, satir, rc = Path(C.KOK_LOG), sys.stdout, None, [], 0

    class Tee(io.TextIOBase):
        def write(self, s):
            with open(gunluk_yol, "a", encoding="utf-8") as g:
                g.write(s)
            with open(cikti / "gunluk.txt", "a", encoding="utf-8") as g:
                g.write(s)
            satir.append(s)
            return len(s)
    sys.stdout = Tee()
    sure, hatalar, t0 = {}, [], time.monotonic()
    C._kademe["taze"] = True
    C.gun_basligi()
    for x in [*anlar, "son"]:
        satir.clear()
        an[0] = x if x != "son" else "1815"
        saat.ayarla(gun, an[0])
        t = time.monotonic()
        try:
            if x == "son":
                C._log("seans bitti, çıkılıyor" + C.kapanis_bitir() + C.dogrula_tur("18:15"))
            else:
                onceki = C.tur(O, C.akd30_anlik.BIST30, onceki)
        except Exception as e:  # noqa: BLE001
            import traceback
            rc = 2
            hatalar.append((x, "ÇÖKTÜ " + "".join(traceback.format_exception(e)[-3:])[-600:]))
        sure[x] = round(time.monotonic() - t, 1)
        hatalar += [(x, m) for m in dict.fromkeys(HATA.findall("".join(satir)))]
        kalkan.damgala(time.time())
        print(f"{x} {sure[x]:5.1f} sn", *[m for y, m in hatalar if y == x], file=ham, flush=True)
    sys.stdout = ham
    if sayac:
        sys.monitoring.set_events(4, 0)
    yut = [y for y in (sayac.satirlar() if sayac else []) if "prova: ağ" not in y[3]]
    (cikti / "telegram.jsonl").write_text("".join(json.dumps(g, ensure_ascii=False) + "\n" for g in giden), encoding="utf-8")
    oz = {"kaynak": kaynak, "gun": gun, "tur": len(anlar), "sn": round(time.monotonic() - t0), "sure": sure, "hata": hatalar, "disari_yazma": dict(kalkan.ihlal),
          "gonderim": dict(posta), "alt_surec": dict(surec), "yutulan": yut[:60]}
    (cikti / "ozet.json").write_text(json.dumps(oz, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n{len(anlar)} tur, {oz['sn']} sn | en uzun: " + ", ".join(f"{a} {b} sn" for a, b in sorted(sure.items(), key=lambda q: -q[1])[:4]))
    print("gönderim (yakalandı):", dict(posta), "| alt süreç (açılmadı):", sum(surec.values()))
    print("KOPYA DIŞINA YAZMA:" if kalkan.ihlal else "kopya dışına yazma yok", *kalkan.ihlal.most_common(12), sep="\n  " if kalkan.ihlal else "")
    print(f"yutulan hata: {sum(y[0] for y in yut)} ({len(yut)} yer)")
    for n, yer, tur, orn in yut[:15]:
        print(f"{n:>6}  {yer.split('/akd30/')[-1].split('/takas-analiz/')[-1]} · {tur}: {orn[:110]}")
    print(f"HATA ADI: {len(hatalar)}", *[f"  {a} {m[:200]}" for a, m in hatalar[:20]], sep="\n")
    return rc or int(bool(hatalar or kalkan.ihlal))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--kaynak")
    ap.add_argument("--gun")
    ap.add_argument("--anlar")
    ap.add_argument("--tam", action="store_true")
    ap.add_argument("--temizle", action="store_true")
    ap.add_argument("--ic", action="store_true", help=argparse.SUPPRESS)
    a = ap.parse_args()
    anlar = a.anlar.split(",") if a.anlar else TAM if a.tam else HIZLI
    if a.ic:
        return ic(a.kaynak, a.gun, anlar)
    if a.temizle:
        temizle()
        print("kopya silindi")
        return 0
    sys.path.insert(0, str(BU.parent))
    import akd30_viop as V
    kaynak = a.kaynak or max(p.name for p in (TAKAS / "data/raw/anlik").glob("20*") if (p / "seri").is_dir() and len(os.listdir(p / "seri")) > 300)
    gun = a.gun or V.sonraki_seans(dt.date.fromisoformat(kaynak)).isoformat()
    if gun <= kaynak:
        sys.exit("--gun, --kaynak'tan sonra olmalı (durum dosyaları o günü görmüş olmasın)")
    hazirla(kaynak, gun)
    ortam = {**os.environ, "TAKAS_KOK": (KUM / "takas-analiz").as_posix(), "TEMP": str(KUM / "gecici"), "TMP": str(KUM / "gecici"), "PYTHONUTF8": "1", "PYTHONDONTWRITEBYTECODE": "1"}
    return subprocess.run([str(PY), str(BU), "--ic", "--kaynak", kaynak, "--gun", gun, "--anlar", ",".join(anlar)], env=ortam, cwd=KUM / "takas-analiz").returncode


if __name__ == "__main__":
    sys.exit(main())
