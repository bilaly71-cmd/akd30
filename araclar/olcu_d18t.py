"""D18T puanlayıcı (17.12.2026; hakem REVISE düzeltmeleri 17.12 v2): ön kayıt AKD30-D18T-SATICI-1612 (mühür 16.12.2026
04:17:43) tanımına BİREBİR. Kart geçerli: betik ile kart çelişirse kart kazanır. Canlı modüllere dokunmaz. Varsayılan SALT OKUR;
yalnız --kaydet (aksam.cmd) veri/d18t_liste.jsonl defterine T listesini BİR KEZ ekler (var olan T asla değişmez).

Olay (T günü, kart olay_tanimi): akd30_izleme.aciga_liste ile aynı: veri/aciga_gunluk.csv oranı (yalnız ≤T), z>1 (önceki 10
  veri günü, en az 5), ilk 5 alıcı + ilk 5 satıcı net TL toplamı 'satici'. Yön kaynağı akd.json'un KALICI kaynağı: akd30_pano.yukle()
  gün sonu satırları (akşam Fintables AKD > AKD_TUM > canlı 18:10 kaydı), net TL = pano.net_tl, ilk 5 + ilk 5, yuvarlanmış toplam;
  o gün pano satırı yoksa günlük arşiv (ilk5_yon_arsiv). Parametreler (z 1, 10/5, ilk 5) sabit, taranmaz. T ≥ kart 'baslangic'
  (17.12; ilk sonuç günü 18.12, onkayit.sayilan_gunler ile aynı okuma).
NOKTA-ZAMAN EVREN (hakem Bulgu 1; kart "o gün AKD'si olan AKD30 hisseleri", "liste bir kez kurulur"): T'nin listesi BİRİNCİL
  olarak defterden (--kaydet T akşamı yazar). Defterde olmayan T yeniden kurulursa evren = T'nin DÖNEM listesi: EVREN_DONEM
  (donmuş demetler; 2026Q4 = mühür anındaki 30 kod = olcu_b15.EVREN), yoksa evren.py'nin şimdiki dönemi; ikisi de değilse
  'evren_yok' (liste dondurulmamış dönem → EVREN_DONEM'e ekle; test_evren_donem_bosluksuz zorlar). Yön yükleyicisi bu kod
  listesiyle çağrılır (pano.yukle mantığı, BIST30'a bağlı değil); CSV o kodlara süzülür (aciga_doldur'un yeni koda yazdığı
  geçmiş yalnız z penceresine girer, eski günün listesine giremez). Defter ↔ yeniden kurulum ↔ izleme karnesi farkı sayılır.
Ölçü (T+1, olay başına bp): r = −1 × [(K_kap/K_ac − 1) − (X_kap/X_ac − 1)] × 1e4, brüt (fren, işlem açılmıyor).
  K_ac = akd30_kitap._acilis (09:55-10:30 ilk dolu dakika), K_kap = _kapanis (≤18:10 son dolu dakika), kaynak
  anlik/<T+1>/fiyat_1dk.json; X = XU030 aynı yolla.
TAKVİM (hakem Bulgu 3): T+1 = BAĞIMSIZ iş günü takviminde T'den sonraki ilk gün (hafta içi − akd30_viop.TATIL; veri varlığından
  türemez). T+1'in seansı yoksa: geçmişteyse 't1_fiyat_yok' (atılır, KAYDIRILMAZ), değilse bekliyor. Seans = fiyat_1dk'da XU030
  ≥ SEANS_MIN_DK dolu ve ≥ SEANS_MIN_FARK farklı değer (tatil klasöründeki bayat veri seans sayılmaz). T ile T+1 arasında veri
  olan gün varsa (takvim bir işlem gününü tatil sanmış) olay 'takvim_bosluk' ile atılır.
Hariç (kart 'haric'): 17.11 · 16.11 12:40-14:43 (T+1 penceresi örtüşürse) · hak şüphesi: |K_kap(T+1)/K_kap(T) − 1| > %10,5 ya da
  akd30_kitap.hak_suphe bayrağı (T+1) · T+1 nakit temettü / sermaye artırımı ((T, T+1], veri/d18_hak.json) · K_ac yok (sayılır).
  Ek veri kalitesi elemeleri (kartta yok, sayılır): K_kap / XU030 / K_T yok. Gün düzeyi: T'de açığa verisi yok ('aciga_yok';
  yalnız o gün düşer) · ilk-5 yönü yok · evren dondurulmamış.
SPK YASAĞI (hakem Bulgu 4; kart veri_riski): yasak günü = CSV kapsamı içinde ≥ YASAK_ARDISIK ardışık iş günü açığa verisiz, ya da
  o günün dönem evreninin ≥ %90'ında oran 0 (aciga_doldur 0,0 satırı yazar). Yasak günleri ve yasak BİTİŞİNDEN sonraki
  YASAK_SONRA (10) iş günü elenir. Sıradan boşlukta z penceresi elemesi YOK ('pencere_bosluk' yalnız bilgi sayımı).
Kapı (kapi.kural birebir): KABUL ort > 0 VE tG ≥ 2,818 VE olaylı gün ≥ 20 VE olay ≥ 30. RED: olaylı gün ≥ 20 iken ort ≤ 0, ya da
  olaylı gün ≥ 100 iken tG < 1. Arası BELİRSİZ. HÜKÜM KİLİDİ (hakem Bulgu 2; kart "arası BELİRSİZ, ara bakış 20, 60, 100"):
  ulaşılan bakışlar SIRAYLA (20 → 60 → 100) puanlanır; BELİRSİZ olmayan İLK hüküm NİHAİ, sonraki bakışlar yalnız bilgi
  (durumsuz, dosya yazmaz). Kartta 100 sonrası bakış tanımlı değil. RED olay < 30 iken çıkarsa bayrak yazılır (kart kural metni
  RED'e olay şartı koymuyor; 'asgari' alanı muğlak: kural değişmez).
İkincil (hüküm vermez): T kapanış → T+1 kapanış aynı işaretli fazla · alıcı bacağı (z>1 × ilk 5 ALICI) T+1 açılış→kapanış
  işaretsiz XU030 fazlası (artı = hisse XU030'u geçti) · hacim kontrol (r ~ ln(T toplam işlem TL, seri_hacim ≤18:10) + |r_T|,
  gün kümeli) · NW5 · pozitif gün · dsr (N = aile_deneme 53) · otopsi (kazanan/kaybeden: z, oran, ln hacim, |r_T|, MFE/MAE).

BAKIŞ KURALI: olaylı gün 20/60/100'e ulaşmadan getiri HESAPLANMAZ; yalnız sayım + eleme. Elemede okunan fiyat bilgisi yalnız
  ikili: K_ac/K_kap var mı, hak eşiği aşıldı mı. Bakışta yalnız ilk b olaylı gün (sonraki günler bakışa sızmaz).
T+1 bugünse 18:15'ten önce gün kapanmamış sayılır (bekliyor).
Komut: python araclar/olcu_d18t.py [--kaydet] [--sayim] [--json]
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import os
import sys
from collections import Counter
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import akd30_izleme as IZ  # noqa: E402
import akd30_kitap as K  # noqa: E402
import evren as EV  # noqa: E402
import karne_olcu as KO  # noqa: E402
import olcu_ortak as OO  # noqa: E402
import onkayit as OK  # noqa: E402
from akd30_viop import TATIL  # noqa: E402

KART = "AKD30-D18T-SATICI-1612"
AKD = Path(__file__).resolve().parents[1]
DEFTER = AKD / "veri/d18t_liste.jsonl"
RAW = Path(os.environ.get("TAKAS_KOK", "C:/dev/takas-analiz")) / "data/raw"
ANLIK = RAW / "anlik"
KIYAS = "XU030"
HAK_T = 0.105                       # kart: |K_kap(T+1)/K_kap(T) − 1| > %10,5
ASG_GUN, ASG_OLAY, SON_BAKIS = 20, 30, 100
BAKISLAR = (20, 60, 100)            # kart kapi.kural: "ara bakış ≥20, 60, 100 olaylı günde"
AC_SON_DK, KAP_DK = 630, 1090       # _acilis 09:55-10:30, _kapanis ≤ 18:10
SEANS_SONU = 18 * 60 + 15
SEANS_MIN_DK = 100                  # XU030'da 10:00-18:10 arası dolu dakika (yarım gün 150 dk geçer)
SEANS_MIN_FARK = 10                 # o dakikalarda farklı XU030 değeri (tatil klasöründeki bayat/sabit veri geçmez)
TAKVIM_GERI = 45                    # başlangıçtan önce takvim derinliği (takvim günü; z penceresi + yasak bitişi)
TAKVIM_ILERI = 20                   # bugünden sonra takvim (T+1 adayı için)
YASAK_ARDISIK, YASAK_SIFIR, YASAK_SONRA = 3, 0.9, 10
HARIC_GUN = ("2026-11-17",)
HARIC_ARALIK_GUN = "2026-11-16"     # 12:40-14:43; T+1 açılış→kapanış penceresi bu aralığı her zaman örter
KOLLAR = ("ana", "alici")
GUN_ELEME = ("aciga_yok", "evren_yok", "akd_yok", "yasak", "yasak_sonrasi")
ELEME_SIRA = ("takvim_bosluk", "t1_fiyat_yok", "haric", "ac_yok", "kap_yok", "xu_yok", "kt_yok", "hak", "temettu_sa")

# Dönem evrenleri (bas, bit, etiket, kodlar): DONMUŞ. Endeks dönemi değişip evren.py yeni listeye geçince biten dönemin listesi
# buraya eklenir (test_evren_donem_bosluksuz evren.py ile tablo arasında boşluk kalırsa kırmızı verir).
EVREN_2026Q4 = ("AEFES", "AKBNK", "ASELS", "ASTOR", "BIMAS", "EKGYO", "ENKAI", "EREGL", "FROTO", "GARAN", "GUBRF", "ISCTR",
                "KCHOL", "KRDMD", "MGROS", "PETKM", "PGSUS", "SAHOL", "SASA", "SISE", "TAVHL", "TCELL", "THYAO", "TOASO",
                "TRALT", "TRMET", "TTKOM", "TUPRS", "VAKBN", "YKBNK")   # mühür anı (16.12) evren.BIST30 = olcu_b15.EVREN
EVREN_2027Q1 = tuple(sorted(set(EVREN_2026Q4) - {"ASTOR"} | {"HALKB"}))   # Borsa İstanbul duyurusu 15665 (19.12.2026)
EVREN_DONEM = (("2026-10-01", "2026-12-31", "2026Q4", EVREN_2026Q4), ("2027-01-01", "2027-03-31", "2027Q1", EVREN_2027Q1))


# ---------------------------------------------------------------- saf parçalar (sentetik testle sınanır)
def ilk5_yon_pano(gunluk: dict, T: str, net_tl) -> dict:
    """akd30_pano.yukle() satırları → {hisse: 'satici'|'alici'}; akd30_pano akd.json üretimi + izleme.ilk5_yon birebir
    (ilk 5 alıcı + ilk 5 satıcı, round(net TL) toplamı, sıfır toplam yönsüz)."""
    out = {}
    for h, gunler in gunluk.items():
        satir = gunler.get(T)
        if not satir:
            continue
        tl = [net_tl(s) for s in satir]
        al = sorted((v for v in tl if v > 0), reverse=True)[:5]
        sa = sorted(v for v in tl if v < 0)[:5]
        v = sum(round(x) for x in al + sa)
        if v:
            out[h] = "satici" if v < 0 else "alici"
    return out


def isaretli(k_ac: float, k_kap: float, x_ac: float, x_kap: float) -> float:
    """−1 × XU030 fazlası, bp. Artı = hisse XU030'un GERİSİNDE kaldı (fren hipotezi tuttu)."""
    return -((k_kap / k_ac - 1) - (x_kap / x_ac - 1)) * 1e4


def hukum(z: dict, kapi: float) -> str:
    """Kart 'kapi.kural' birebir."""
    n_gun, n_olay, ort, tG = z["gun"], z["olay"], z["ort"], z["tG"]
    if n_gun >= ASG_GUN and ort is not None and ort <= 0:
        return "RED"
    if n_gun >= SON_BAKIS and tG is not None and tG < 1:
        return "RED"
    if n_gun >= ASG_GUN and n_olay >= ASG_OLAY and ort is not None and ort > 0 and tG is not None and tG >= kapi:
        return "KABUL"
    return "BELİRSİZ" + (" (kartta 100 sonrası bakış tanımlı değil)" if n_gun >= SON_BAKIS else "")


def is_gunleri(bas: str, bit: str) -> list[str]:
    """Bağımsız iş günü takvimi: hafta içi − resmî tatil (akd30_viop.TATIL). Veri varlığına bakmaz."""
    d, son, out = dt.date.fromisoformat(bas), dt.date.fromisoformat(bit), []
    while d <= son:
        if d.weekday() < 5 and d not in TATIL:
            out.append(d.isoformat())
        d += dt.timedelta(days=1)
    return out


def ceyrek_basi(g: str) -> str:
    d = dt.date.fromisoformat(g[:10])
    return dt.date(d.year, 3 * ((d.month - 1) // 3) + 1, 1).isoformat()


def donem_evreni(T: str) -> tuple[tuple[str, ...] | None, str]:
    """(T'nin dönem evreni, etiket). Önce donmuş EVREN_DONEM; sonra evren.py'nin şimdiki dönemi (T ≥ çeyrek başı(DONEM_SON);
    T > DONEM_SON ise liste o gün sistemin izlediği listedir ama yeni dönemde doğrulanmamıştır); ikisi de değilse None."""
    for bas, bit, etiket, kod in EVREN_DONEM:
        if bas <= T <= bit:
            return tuple(kod), etiket
    if T >= ceyrek_basi(EV.DONEM_SON):
        d = dt.date.fromisoformat(T)
        return tuple(EV.BIST30), f"{d.year}Q{(d.month - 1) // 3 + 1} evren.py" + (" (doğrulanmamış)" if T > EV.DONEM_SON else "")
    return None, "dondurulmamış dönem"


def pencere_bosluk(T: str, takvim: list[str], csv_gun: set, n: int = IZ.AC_PENCERE) -> bool:
    """BİLGİ: T'den önceki son n iş gününden biri açığa verisizse True (z penceresi boşluğun ötesine uzanıyor). Eleme değil."""
    return any(g not in csv_gun for g in [g for g in takvim if g < T][-n:])


def sonraki_gun(T: str, takvim: list[str]) -> str | None:
    s = [g for g in takvim if g > T]
    return s[0] if s else None


def yasak_gunleri(gunler: list[str], csv_gun: set, ac: dict) -> set[str]:
    """SPK açığa yasağı günleri: (a) CSV kapsamı içinde (ilk < g < son) ≥ YASAK_ARDISIK ardışık iş günü açığa verisiz,
    (b) o günün dönem evreninin ≥ YASAK_SIFIR'ında oran 0."""
    if not csv_gun:
        return set()
    ilk, son = min(csv_gun), max(csv_gun)
    out, kosu = set(), []
    for g in [g for g in gunler if ilk < g < son] + [None]:
        if g is not None and g not in csv_gun:
            kosu.append(g)
            continue
        if len(kosu) >= YASAK_ARDISIK:
            out.update(kosu)
        kosu = []
    for g in csv_gun:
        ev = donem_evreni(g)[0]
        if ev and sum(1 for h in ev if (ac.get(h) or {}).get(g) == 0) >= YASAK_SIFIR * len(ev):
            out.add(g)
    return out


def yasak_sonrasi(yasak: set, gunler: list[str], n: int = YASAK_SONRA) -> set[str]:
    """Her yasak dönemi BİTİŞİNDEN sonraki n iş günü."""
    out = set()
    for i, g in enumerate(gunler):
        if g in yasak and (i + 1 == len(gunler) or gunler[i + 1] not in yasak):
            out.update(x for x in gunler[i + 1:i + 1 + n] if x not in yasak)
    return out


def haric(T: str, T1: str) -> bool:
    return T in HARIC_GUN or T1 in HARIC_GUN or T1 == HARIC_ARALIK_GUN


def yol_uc(d_h: dict, d_x: dict, k_ac: float, x_ac: float) -> tuple[float | None, float | None]:
    """T+1 içi işaretli fazla yolunun (MFE, MAE) bp; X son dolu değerle taşınır, hisse yalnız dolu dakikalarda."""
    hs = OO.ham(d_h)
    xs = OO.ham(d_x)
    if not hs or not xs:
        return None, None
    j, x, yol = 0, None, []
    for m, p in hs:
        if m < 595:
            continue
        while j < len(xs) and xs[j][0] <= m:
            x = xs[j][1]
            j += 1
        if x:
            yol.append(isaretli(k_ac, p, x_ac, x))
    return (max(yol), min(yol)) if yol else (None, None)


def _kume(liste: list[dict]) -> set:
    return {(r["h"], r["ilk5"]) for r in liste or []}


# ---------------------------------------------------------------- liste defteri (T listesi bir kez yazılır)
def defter_oku(yol: Path | None) -> dict[str, dict]:
    """{T: satır}; aynı T iki kez varsa İLKİ geçerli (yazım bir kez)."""
    out: dict[str, dict] = {}
    if yol is None or not Path(yol).exists():
        return out
    for s in Path(yol).read_text(encoding="utf-8").splitlines():
        if s.strip():
            r = json.loads(s)
            out.setdefault(r["T"], r)
    return out


def defter_ekle(yol: Path, satirlar: list[dict]) -> None:
    """Yalnız sona ekler; eski metin bayt bayt korunur (denetimli), geçici dosya + os.replace."""
    yol = Path(yol)
    eski = yol.read_text(encoding="utf-8") if yol.exists() else ""
    govde = eski if not eski or eski.endswith("\n") else eski + "\n"
    yeni = govde + "".join(json.dumps(s, ensure_ascii=False) + "\n" for s in satirlar)
    if not yeni.startswith(eski):
        raise RuntimeError("defter: eski metin korunmadı")
    gecici = yol.with_suffix(".jsonl.yeni")
    with open(gecici, "w", encoding="utf-8", newline="\n") as f:
        f.write(yeni)
    os.replace(gecici, yol)


# ---------------------------------------------------------------- veri erişimi (testte alt sınıfla sentetik verilir)
class Veri:
    def __init__(self, bugun: str | None = None, simdi_dk: int | None = None, defter_yol: Path | None = DEFTER):
        n = dt.datetime.now()
        self.bugun = bugun or n.date().isoformat()
        self.simdi_dk = n.hour * 60 + n.minute if simdi_dk is None else simdi_dk
        self.defter_yol = defter_yol
        self.ac = IZ.aciga_oku()
        self.cekildi, self.tak = OO.hak_takvim()
        self._gunluk: dict[tuple, dict] = {}
        self._net_tl = None

    def fiyat(self, g: str) -> dict:
        return KO.fiyat_gun(g)

    def fiyat_gunleri(self, bas: str) -> list[str]:
        return sorted(p.name for p in ANLIK.glob("20*") if p.name >= bas and (p / "fiyat_1dk.json").exists()) \
            if ANLIK.exists() else []

    def _pano(self, kodlar: tuple) -> dict:
        """akd30_pano.yukle() AYNI mantıkla ama verilen kod listesiyle (modül BIST30'u bu süreçte geçici değişir, geri konur)."""
        if kodlar not in self._gunluk:
            import akd30_pano as P
            eski = P.BIST30
            try:
                P.BIST30 = list(kodlar)
                self._gunluk[kodlar] = P.yukle()
            finally:
                P.BIST30 = eski
            self._net_tl = P.net_tl
        return self._gunluk[kodlar]

    def yon(self, T: str, kodlar: tuple) -> tuple[dict, str]:
        y = ilk5_yon_pano(self._pano(kodlar), T, self._net_tl)
        return (y, "pano") if y else (IZ.ilk5_yon_arsiv(ANLIK / T), "arsiv")

    def izleme(self) -> dict[str, list]:
        """İzleme karnesinde bir kez kurulmuş açığa listeleri {gün: liste} (kıyas için; kaynak değil)."""
        return {s["gun"]: s["aciga"]["liste"] for s in IZ.karne_oku() if (s.get("aciga") or {}).get("liste") is not None}

    def hacim(self, T: str, hs: str) -> float | None:
        """T günü ≤18:10 kümülatif işlem TL (anlik/<T>/seri_hacim, olcu_b15 ile aynı kaynak)."""
        kl = ANLIK / T / "seri_hacim"
        fs = sorted(p for p in kl.glob("*.json") if K._dk(p.stem) <= KAP_DK) if kl.exists() else []
        for p in fs[::-1]:
            try:
                v = json.loads(p.read_text(encoding="utf-8")).get(hs)
            except (OSError, ValueError, AttributeError):
                continue
            if v:
                return float(v)
        return None


def seans_gunleri(V: Veri, bas: str) -> list[str]:
    out = []
    for g in V.fiyat_gunleri(bas):
        x = V.fiyat(g).get(KIYAS) or {}
        v = [float(p) for k, p in x.items() if p and 600 <= KO._dk(k) <= KAP_DK]
        if len(v) >= SEANS_MIN_DK and len(set(v)) >= SEANS_MIN_FARK:
            out.append(g)
    return out


def liste_kur(V: Veri, T: str) -> tuple[list[dict] | None, dict]:
    """T listesini T'nin dönem evreniyle kurar (yalnız ≤T veri). (liste | None, meta: neden ya da evren/kaynak)."""
    ev, etiket = donem_evreni(T)
    if ev is None:
        return None, {"neden": "evren_yok", "evren": etiket}
    yon, kaynak = V.yon(T, ev)
    yon = {h: y for h, y in yon.items() if h in ev}
    if not yon:
        return None, {"neden": "akd_yok"}
    li = IZ.aciga_liste({h: V.ac[h] for h in ev if h in V.ac}, T, yon)
    if li is None:
        return None, {"neden": "aciga_yok"}
    return li, {"evren": etiket, "evren_kod": list(ev), "yon_kaynak": kaynak}


def kaydet(V: Veri, kart: dict) -> list[str]:
    """--kaydet: CSV'si gelmiş, kapanmış ve defterde olmayan her T (≥ başlangıç) için listeyi BİR KEZ deftere ekler."""
    bas = str(kart["baslangic"])[:10]
    defter = defter_oku(V.defter_yol)
    yeni = []
    for T in sorted({g for s in V.ac.values() for g in s if g >= bas}):
        if T in defter or T > V.bugun or (T == V.bugun and V.simdi_dk < SEANS_SONU):
            continue
        li, meta = liste_kur(V, T)
        if li is None:
            continue
        yeni.append({"T": T, "liste": li, **meta, "kuruldu": dt.datetime.now().isoformat(timespec="seconds")})
    if yeni:
        defter_ekle(V.defter_yol, yeni)
    return [r["T"] for r in yeni]


# ---------------------------------------------------------------- sayım (getiri yok)
def sayim(V: Veri, bas: str) -> dict:
    csv_gun = {g for s in V.ac.values() for g in s}
    cs = max(csv_gun) if csv_gun else ""
    geri = (dt.date.fromisoformat(bas) - dt.timedelta(days=TAKVIM_GERI)).isoformat()
    ileri = (dt.date.fromisoformat(max(V.bugun, cs or V.bugun)) + dt.timedelta(days=TAKVIM_ILERI)).isoformat()
    takvim = is_gunleri(geri, ileri)
    seans = set(seans_gunleri(V, geri))
    veri_gun = {g for g in csv_gun | seans if g >= geri}
    gunler = sorted(set(takvim) | veri_gun)
    yasak = yasak_gunleri(gunler, csv_gun, V.ac)
    y_sonra = yasak_sonrasi(yasak, gunler)
    defter = defter_oku(V.defter_yol)
    izl = V.izleme()
    out = {k: {"liste_gun": 0, "olay": [], "eleme": Counter(), "bekliyor": 0} for k in KOLLAR}
    gun_el, bilgi, bosluk = Counter(), Counter(), []
    kiyas = {"defter": 0, "yeniden": 0, "izleme_ayni": 0, "izleme_fark": [], "yeniden_fark": []}
    for T in [g for g in gunler if bas <= g <= cs]:
        if T not in csv_gun:
            gun_el["yasak" if T in yasak else "aciga_yok"] += 1
            if T not in yasak:
                bosluk.append(T)
            continue
        if T in yasak or T in y_sonra:
            gun_el["yasak" if T in yasak else "yasak_sonrasi"] += 1
            continue
        if T in defter:
            li = defter[T]["liste"]
            kiyas["defter"] += 1
            li2, _ = liste_kur(V, T)
            if li2 is not None and _kume(li2) != _kume(li):
                kiyas["yeniden_fark"].append(T)
        else:
            li, meta = liste_kur(V, T)
            if li is None:
                gun_el[meta["neden"]] += 1
                continue
            kiyas["yeniden"] += 1
        if T in izl:
            if _kume(izl[T]) == _kume(li):
                kiyas["izleme_ayni"] += 1
            else:
                kiyas["izleme_fark"].append(T)
        if pencere_bosluk(T, takvim, csv_gun):
            bilgi["pencere_bosluk"] += 1
        T1 = sonraki_gun(T, takvim)
        arada = T1 is not None and any(T < g < T1 for g in veri_gun)
        for kol, yon_ad in (("ana", "satici"), ("alici", "alici")):
            sec = [r for r in li if r["ilk5"] == yon_ad]
            out[kol]["liste_gun"] += 1
            for i, r in enumerate(sec):
                o, neden = olay_kur(T, T1, r, i, V, seans, arada)
                if neden == "bekliyor":
                    out[kol]["bekliyor"] += 1
                elif neden:
                    out[kol]["eleme"][neden] += 1
                else:
                    out[kol]["olay"].append(o)
    tak = set(takvim)
    return {"kollar": out, "gun_eleme": gun_el, "bilgi": bilgi, "csv_son": cs or None,
            "seans_son": max(seans) if seans else None, "seans": sorted(seans), "takvim": takvim,
            "bosluk": bosluk, "yasak": sorted(g for g in yasak if g >= geri), "kiyas": kiyas,
            "celiski": sorted(g for g in veri_gun if g not in tak)}


def olay_kur(T: str, T1: str | None, r: dict, sira: int, V: Veri, seans: set, arada: bool = False
             ) -> tuple[dict | None, str | None]:
    """Olay ya da eleme nedeni. Okunan fiyat bilgisi yalnız ikili (var/yok, hak eşiği)."""
    if arada:
        return None, "takvim_bosluk"
    if T1 is None or T1 > V.bugun or (T1 == V.bugun and V.simdi_dk < SEANS_SONU):
        return None, "bekliyor"
    if T1 not in seans:
        return None, ("t1_fiyat_yok" if T1 < V.bugun else "bekliyor")
    if haric(T, T1):
        return None, "haric"
    h = r["h"]
    d1 = V.fiyat(T1)
    if K._acilis(d1.get(h) or {}, AC_SON_DK) is None:
        return None, "ac_yok"
    k_kap = K._kapanis(d1.get(h) or {})
    if k_kap is None:
        return None, "kap_yok"      # hakem N4: _kapanis alt sınırsız, K_ac varsa K_kap da var (zararsız ölü dal)
    if K._acilis(d1.get(KIYAS) or {}, AC_SON_DK) is None or K._kapanis(d1.get(KIYAS) or {}) is None:
        return None, "xu_yok"
    k_t = K._kapanis(V.fiyat(T).get(h) or {})
    if k_t is None:
        return None, "kt_yok"
    if abs(k_kap / k_t - 1) > HAK_T or K.hak_suphe([(T1, d1.get(h) or {})], k_t) is not None:
        return None, "hak"
    if OO.takvim_aralik(V.tak, h, T, T1):
        return None, "temettu_sa"
    return {"gun": T, "t1": T1, "hs": h, "z": r["z"], "oran": r["oran"], "ilk5": r["ilk5"], "sira": sira}, None


# ---------------------------------------------------------------- puanlama (yalnız bakışta)
def puanla(o: dict, V: Veri, takvim: list[str]) -> dict:
    T, T1, h = o["gun"], o["t1"], o["hs"]
    d1, d0 = V.fiyat(T1), V.fiyat(T)
    k_ac, k_kap = K._acilis(d1[h], AC_SON_DK), K._kapanis(d1[h])
    x_ac, x_kap = K._acilis(d1[KIYAS], AC_SON_DK), K._kapanis(d1[KIYAS])
    k_t, x_t = K._kapanis(d0.get(h) or {}), K._kapanis(d0.get(KIYAS) or {})
    r = dict(o)
    r["r"] = isaretli(k_ac, k_kap, x_ac, x_kap)
    r["fazla"] = -r["r"]
    r["cc"] = isaretli(k_t, k_kap, x_t, x_kap) if k_t and x_t else None
    r["mfe"], r["mae"] = yol_uc(d1[h], d1[KIYAS], k_ac, x_ac)
    hc = V.hacim(T, h)
    r["ln_hacim"] = math.log(hc) if hc and hc > 0 else None
    onceki = [g for g in takvim if g < T]
    k_o = K._kapanis(V.fiyat(onceki[-1]).get(h) or {}) if onceki else None
    r["abs_rT"] = abs(k_t / k_o - 1) if k_t and k_o else None
    return r


def otopsi(ana: list[dict]) -> dict:
    out = {}
    for ad, g in (("kazanan", [o for o in ana if o["r"] > 0]), ("kaybeden", [o for o in ana if o["r"] <= 0])):
        def ort(k):
            v = [float(o[k]) for o in g if o.get(k) is not None]
            return float(np.mean(v)) if v else None
        out[ad] = {"n": len(g), "r": ort("r"), "cc": ort("cc"), "z": ort("z"), "oran": ort("oran"),
                   "ln_hacim": ort("ln_hacim"), "abs_rT": ort("abs_rT"), "mfe": ort("mfe"), "mae": ort("mae")}
    return out


def bakis_raporu(ana: list[dict], alici: list[dict], kart: dict, b: int) -> dict:
    kapi = OK.etkin_kapi(kart)
    z = OO.ozet(ana, "r", int(kart.get("aile_deneme") or 1))
    rg = [o for o in ana if o.get("ln_hacim") is not None and o.get("abs_rT") is not None]
    ik = {"cc_kapanis": OO.ozet(ana, "cc"), "alici_fazla": OO.ozet(alici, "fazla"),
          "hacim_kontrol": OO.ols_kume([[o["ln_hacim"], o["abs_rT"]] for o in rg], [o["r"] for o in rg],
                                       [o["gun"] for o in rg]) if rg else None}
    h = hukum(z, kapi)
    bayrak = (f"RED olay {z['olay']} < {ASG_OLAY} iken (kart kural metni RED'e olay şartı koymuyor; 'asgari' alanı muğlak: "
              "kural değişmedi)") if h == "RED" and z["olay"] < ASG_OLAY else None
    return {"bakis": b, "kapi_t": kapi, "birincil": z, "hukum": h, "bayrak": bayrak, "ikincil": ik, "otopsi": otopsi(ana)}


def kos(V: Veri, kart: dict, sayim_zorla: bool = False) -> dict:
    bas = str(kart["baslangic"])[:10]
    sy = sayim(V, bas)
    gunl = {k: OO.olayli_gunler(sy["kollar"][k]["olay"]) for k in KOLLAR}
    kz = sy["kiyas"]
    out = {"kart": KART, "baslangic": bas, "bugun": V.bugun, "csv_son": sy["csv_son"], "seans_son": sy["seans_son"],
           "gun_eleme": {e: sy["gun_eleme"][e] for e in GUN_ELEME if sy["gun_eleme"][e]},
           "bilgi": dict(sy["bilgi"]), "yasak": sy["yasak"],
           "liste_kaynak": {"defter": kz["defter"], "yeniden": kz["yeniden"], "yeniden_fark": kz["yeniden_fark"],
                            "izleme_ayni": kz["izleme_ayni"], "izleme_fark": kz["izleme_fark"]},
           "kollar": {k: {"liste_gun": v["liste_gun"], "olay": len(v["olay"]), "olayli_gun": len(gunl[k]),
                          "bekliyor": v["bekliyor"], "eleme": {e: v["eleme"][e] for e in ELEME_SIRA if v["eleme"][e]}}
                      for k, v in sy["kollar"].items()},
           "gunluk": dict(Counter(o["gun"] for o in sy["kollar"]["ana"]["olay"])), "bakislar": list(BAKISLAR),
           "uyari": uyarilar(sy, V)}
    n = len(gunl["ana"])
    ulasilan = [b for b in BAKISLAR if b <= n]
    if sayim_zorla or not ulasilan:
        sonraki = min((x for x in BAKISLAR if x > n), default=None)
        out["bakis"] = None
        out["durum"] = f"SAYIM (getiri yok): olaylı gün {n}" + (f", sıradaki bakış {sonraki}" if sonraki else "")
        return out
    # HÜKÜM KİLİDİ: ulaşılan bakışlar sırayla; BELİRSİZ olmayan ilk hüküm nihai, sonrakiler yalnız bilgi
    son_kesim = gunl["ana"][ulasilan[-1] - 1]
    takvim = sy["takvim"]
    ana_t = [puanla(o, V, takvim) for o in sy["kollar"]["ana"]["olay"] if o["gun"] <= son_kesim]
    alici_t = [puanla(o, V, takvim) for o in sy["kollar"]["alici"]["olay"] if o["gun"] <= son_kesim]
    raporlar, nihai = [], None
    for b in ulasilan:
        kesim = gunl["ana"][b - 1]
        r = bakis_raporu([o for o in ana_t if o["gun"] <= kesim], [o for o in alici_t if o["gun"] <= kesim], kart, b)
        r["kesim"] = kesim
        if nihai is not None:
            r["rol"] = f"bilgi (hüküm bakış {nihai['bakis']}'de kilitlendi)"
        elif r["hukum"].startswith("BELİRSİZ"):
            r["rol"] = "ara"
        else:
            r["rol"] = "NİHAİ"
            nihai = r
        raporlar.append(r)
    out["raporlar"] = raporlar
    out["rapor"] = nihai or raporlar[-1]
    out["bakis"] = out["rapor"]["bakis"]
    out["nihai"] = {"bakis": nihai["bakis"], "hukum": nihai["hukum"], "kesim": nihai["kesim"]} if nihai else None
    if nihai:
        out["durum"] = f"HÜKÜM KİLİTLİ: {nihai['hukum']} (bakış {nihai['bakis']}, ≤ {nihai['kesim']})"
    else:
        sonraki = min((x for x in BAKISLAR if x > n), default=None)
        out["durum"] = (f"BAKIŞ {raporlar[-1]['bakis']} (≤ {raporlar[-1]['kesim']}): {raporlar[-1]['hukum']}"
                        + (f", sıradaki bakış {sonraki}" if sonraki else ""))
    return out


def uyarilar(sy: dict, V: Veri) -> list[str]:
    """Sessiz bayatlık / takvim / evren kalkanı."""
    u = []
    cs = sy["csv_son"] or ""
    eksik = [g for g in sy["seans"] if cs < g < V.bugun]
    if eksik:
        u.append(f"açığa verisi geride: CSV son gün {cs}, verisiz seans {len(eksik)} ({eksik[0]}..{eksik[-1]}) "
                 "→ python araclar/aciga_doldur.py (jeton bittiyse fintables_dogrudan.py giris)")
    if sy["bosluk"]:
        b = sy["bosluk"]
        u.append(f"açığa CSV ortası boşluk: {len(b)} iş günü ({', '.join(b[:5])}{'…' if len(b) > 5 else ''}); yalnız o gün düşer")
    if sy["yasak"]:
        y = sy["yasak"]
        sessiz = [g for g in y if g not in set(sy["seans"])]
        u.append(f"SPK yasağı algılandı: {len(y)} gün ({y[0]}..{y[-1]}), bitişten sonra {YASAK_SONRA} iş günü elendi"
                 + (f"; {len(sessiz)} günde seans da yok (TATIL eksik olabilir)" if sessiz else ""))
    if sy["celiski"]:
        u.append(f"takvim çelişkisi: veri olan tatil/hafta sonu günü {sy['celiski'][:5]} → akd30_viop.TATIL'i denetle")
    if sy["gun_eleme"].get("evren_yok"):
        u.append(f"evren dondurulmamış dönem: {sy['gun_eleme']['evren_yok']} gün → olcu_d18t.EVREN_DONEM'e listeyi ekle")
    if V.bugun > EV.DONEM_SON:
        u.append(f"evren.py dönemi {EV.DONEM_SON}'de bitti: yeni liste doğrulanmadı (defter T akşamı sistem listesiyle dondu)")
    if int(V.bugun[:4]) > max(t.year for t in TATIL):
        u.append(f"akd30_viop.TATIL {V.bugun[:4]} yılını kapsamıyor: takvim tatili iş günü sanar (olay atılır, kaymaz)")
    kz = sy["kiyas"]
    if kz["izleme_fark"] or kz["yeniden_fark"]:
        u.append(f"liste kıyası: izleme karnesiyle farklı {len(kz['izleme_fark'])} gün {kz['izleme_fark'][:3]}, "
                 f"defter ↔ yeniden kurulum farklı {len(kz['yeniden_fark'])} gün {kz['yeniden_fark'][:3]}")
    ck = str(V.cekildi or "")[:10]
    if ck and (dt.date.fromisoformat(V.bugun) - dt.date.fromisoformat(ck)).days > 20:
        u.append(f"hak takvimi {ck} çekilmiş (>20 gün): bakıştan önce python araclar/hak_tazele.py")
    return u


def metin(o: dict) -> str:
    lk = o["liste_kaynak"]
    sat = [f"== {o['kart']} · olay günü ≥ {o['baslangic']} · {o['durum']}",
           f"açığa CSV son gün {o['csv_son']} · son seans {o['seans_son']}"
           + (" · gün eleme: " + " · ".join(f"{e} {n}" for e, n in o["gun_eleme"].items()) if o["gun_eleme"] else "")
           + (" · bilgi: " + " · ".join(f"{e} {n}" for e, n in o["bilgi"].items()) if o["bilgi"] else ""),
           f"liste kaynağı: defter {lk['defter']} · yeniden kurulum {lk['yeniden']} · izleme aynı {lk['izleme_ayni']} / "
           f"farklı {len(lk['izleme_fark'])} · defter↔yeniden farklı {len(lk['yeniden_fark'])}"]
    for k, v in o["kollar"].items():
        sat.append(f"{k:<6} liste günü {v['liste_gun']:3d} · olay {v['olay']:3d} · olaylı gün {v['olayli_gun']:3d} · "
                   f"bekliyor {v['bekliyor']}" + (" | eleme: " + " · ".join(f"{e} {n}" for e, n in v["eleme"].items())
                                                  if v["eleme"] else ""))
    sat.append("ana gün: " + (" · ".join(f"{g[5:]} {n}" for g, n in sorted(o["gunluk"].items())) or "-"))
    sat += [f"UYARI: {x}" for x in o["uyari"]]
    for r in o.get("raporlar") or []:
        sat += [f"-- BAKIŞ {r['bakis']} (≤ {r['kesim']}) · {r['rol']} · kapı t {r['kapi_t']:.3f} · HÜKÜM {r['hukum']}",
                OO.ozet_satir("birincil r (T+1 aç→kap)", r["birincil"]) + f" · dsr {OO.f(r['birincil']['dsr'], 3, False)}"]
        if r.get("bayrak"):
            sat.append(f"   BAYRAK: {r['bayrak']}")
        for k, z in r["ikincil"].items():
            sat.append("   " + (OO.ozet_satir(k, z) if isinstance(z, dict) and "tG" in z else f"{k}: {z}"))
        sat.append(f"   otopsi: {json.dumps(r['otopsi'], ensure_ascii=False)}")
    return "\n".join(sat)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--kaydet", action="store_true", help="T listelerini veri/d18t_liste.jsonl'e BİR KEZ ekle (aksam.cmd)")
    ap.add_argument("--sayim", action="store_true", help="bakışa ulaşılsa bile yalnız sayım")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    kart = OK.kart_oku(KART)
    V = Veri()
    yazilan = kaydet(V, kart) if a.kaydet else None
    o = kos(V, kart, sayim_zorla=a.sayim)
    o["takvim_cekildi"] = V.cekildi
    if yazilan is not None:
        o["defter_yeni"] = yazilan
    print(json.dumps(o, ensure_ascii=False, default=str) if a.json else
          (f"defter +{len(yazilan)} gün {yazilan}\n" if yazilan is not None else "") + metin(o)
          + f"\nhak takvimi çekildi: {V.cekildi}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
