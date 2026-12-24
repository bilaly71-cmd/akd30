"""Gün içi AKD: piyasa özeti (en büyük 5 net alıcı / satıcı kurum + her birinin 5 hissesi) ve akış alarmları.

Claude/token yok, saf Python. akd30_canli.py her turdan sonra `tur()` çağırır; çıktılar mevcut tek POST'a girer
(akd30_portal.py: piyasa, piyasa100, alarmlar).

Girdi (data/raw/anlik/<GUN>/):
  seri/<HHMM>.json         BIST30, dakikalık {hisse: [[kurum, net_lot, net_tl], ...]}  (net_tl = hisse_sade: size × net.cost)
  seri_hacim/<HHMM>.json   BIST30 hisse işlem hacmi TL {hisse: tl} (kurum hacimleri toplamı / 2)
  seri100/<HHMM>.json      BIST100'ün diğer 70 hissesi, ~5 dk'da bir {"seri": {...aynı biçim}, "hacim": {...}}
                           (kaynak: Fintables kurum ucu api.fintables.com/mobile/brokerages/akd, kurum × hisse)
Çıktı (data/raw/akd30_pano/): piyasa.json, piyasa100.json, alarmlar.json (en çok 60, yeniden eskiye),
  alarm_durum.json (gün; tüm alarmlar + bildirilen id'ler). logs/akd30_alarm.log. "yuksek" alarmlar Windows bildirimi.

Yeniden başlatma: motor bugünün seri dosyalarını sessizce yeniden oynatır (geçmiş/tepe kurulur); alarm_durum.json'daki
ve yeniden oynatmada çıkan alarmlar tekrar BİLDİRİLMEZ.

Elle:  C:/dev/takas-analiz/.venv/Scripts/python.exe C:/dev/akd30/araclar/akd30_alarm.py --replay 2026-11-02 [--yaz]
"""
from __future__ import annotations

import base64
import datetime as dt
import json
import subprocess
import sys
from collections import deque
from pathlib import Path

AKD = Path(__file__).resolve().parents[1]   # bu depo (kod)
KOK = Path(__import__("os").environ.get("TAKAS_KOK", "C:/dev/takas-analiz"))   # veri + takas_radar paketi
sys.path.insert(0, str(AKD / "araclar"))
import akd30_anlik  # noqa: E402

ANLIK = KOK / "data/raw/anlik"
CIKTI = KOK / "data/raw/akd30_pano"
LOG = KOK / "logs/akd30_alarm.log"
MN = 1e6

# ---------------------------------------------------------------- eşikler (replay ile ayarlandı, bkz. DEVAM.md)
SESSIZ = 10 * 60 + 15            # 10:15'ten önce alarm yok (tepe/dip yine izlenir)
DONUS_MIN_TL, DONUS_HACIM = 150 * MN, 0.03   # alis_satisa / satis_alisa: tepe ≥ max(150 mn, hacmin %3'ü)
#   (02.11 replay 11:13-13:42: 100 mn → 11 alarm/~2 sa ≈ günde 30+; 150 mn → 4 ≈ günde ~15)
DONUS_ILK = 0.20                 # tepenin %20'si geri verilince ilk ateşleme
KADEMELER = (0.20, 0.40, 0.60)   # sonra %40, %60, sonra işaret değişimi (net karşı tarafa döndü)
YENI_TEPE = 1.25                 # tepe son ateşlemedeki tepenin 1,25 katını aşarsa kademeler sıfırlanır (yeni döngü)
ANI = {"30": (1, 75 * MN, 0.015), "100": (5, 200 * MN, 0.03)}   # grup: (pencere dk, min TL, hacim payı)
ANI_BEKLE = 30                   # aynı (hisse, kurum, yön) için 30 dk'da bir
PIYASA_MIN_TL = 500 * MN         # piyasa_donusu: kurum toplam tepe ≥ 500 mn, %20 geri verme
ONEMLI = {"MLB", "GRM", "YKR", "IYM", "ZRY", "AKM"}
YUKSEK_TL = 500 * MN
NOT = {"GRM": "Backtest: Garanti kısa vadede zayıf ters gösterge (Tur 1-2, 🟡, kanıt zayıf)",
       "MLB": "Backtest: BofA alımının ertesi gün avantajı çıkmadı (Tur 2-3)",
       "YKR": "Backtest: YKR 20 günlük birikim aday (Tur 3, +1,48)"}
EN_COK = 60
# Fiyat etkisi (G1): kurum-hisse çiftinde "alım başı" = net, ters taraftan/sıfırdan sonra ilk kez max(20 mn, hacmin %0,5'i)
# eşiğini geçtiği an; "tepe" = o bölümdeki en büyük net. Fiyat data/raw/anlik/<GUN>/fiyat_1dk.json (Fintables 1 dk), yoksa "fiyat yok".
BAS_MIN_TL, BAS_HACIM = 20 * MN, 0.005
FIYAT_TOL = 3   # dk: o dakikada fiyat yoksa en çok 3 dk önceki kapanış
# G2 (02.11.2026): Top-N toplama skoru (Endonezya bandarmology / Tayvan 籌碼集中度; BIST'te test edilmedi, ipucu).
#   skor % = (ilk 5 alıcı net TL − |ilk 5 satıcı net TL|) / hissenin işlem TL'si. Kademe: ≥15 güçlü toplama, 5..15 toplama,
#   ±5 nötr, simetriği dağıtım. 02.11 dağılımı: gün sonu BIST30 %77 nötr, 5/20/60 dk pencerelerde %59-71 nötr, |≥15| %1-5.
#   Faz = skor yönü + aynı aralıkta fiyat değişimi (FAZ_FIYAT eşiği): yükselişte / sessiz / düşüşte toplama ya da dağıtım
#   ("tepede dağıtım" = fiyat yükselirken dağıtım). Kurum sayısı: net alıcı kurum − net satıcı kurum (Tayvan 買賣家數差).
SKOR_N, SKOR_ESIK = 5, (5.0, 15.0)
FAZ_FIYAT = {"g": 2.0, "60": 1.0, "30": 0.8, "20": 0.6, "15": 0.5, "5": 0.3, "1": 0.15}
FAZ_AD = {"ty": "yükselişte toplama", "ts": "sessiz toplama", "td": "düşüşte toplama",
          "dy": "tepede dağıtım", "ds": "sessiz dağıtım", "dd": "düşüşte dağıtım"}
FAZ_MIN_HACIM = 100 * MN   # faz_degisimi alarmı: hissenin gün hacmi bundan küçükse (sabah, sığ hisse) alarm yok
FAZ_BEKLE = 60             # aynı (hisse, yön) için 60 dk'da bir
# B (03.11.2026): Top-5 akış–fiyat ayrışması (kriptodaki CVD divergence karşılığı; BIST'te test edilmedi, ipucu).
#   Top-5 neti = ilk 5 alıcı + ilk 5 satıcı net TL (skor()'un payı; gün içi kümülatif). Fiyat yeni gün içi tepe yapınca bir önceki
#   fiyat tepesindeki Top-5 netiyle kıyas: şimdi ≥ max(30 mn, hacmin %1'i) daha düşükse (düşük tepe) → beklenen "asagi";
#   simetriği dip → "yukari". Önceki tepe ayrı salınım olmalı: ≥15 dk önce ve arada fiyat ≥%0,3 geri çekilmiş.
#   02.11 replay (11:13-18:14, BIST30): eşik 30 mn/%1 → 5 alarm (5 hisse); 20 mn/%0,5 → 8; 50 mn → 3; 100 mn → 0. Seçim 30 mn/%1.
AYR_MIN_TL, AYR_HACIM = 30 * MN, 0.01
AYR_GERI, AYR_ARA = 0.003, 15       # salınım: arada %0,3 geri çekilme, iki tepe arası ≥15 dk
AYR_BEKLE, AYR_GUN = 90, 2          # aynı (hisse, yön) 90 dk'da bir; hisse başına günde en çok 2


def top5_tl(sat: list) -> float:
    """İlk 5 alıcı + ilk 5 satıcı net TL toplamı (skor()'un payı, hacme bölünmemiş)."""
    al = sorted((r[2] for r in sat if r[2] > 0), reverse=True)[:SKOR_N]
    sa = sorted(r[2] for r in sat if r[2] < 0)[:SKOR_N]
    return sum(al) + sum(sa)


def kademe(sk: float) -> int:
    a, b = SKOR_ESIK
    return 2 if sk >= b else 1 if sk >= a else -2 if sk <= -b else -1 if sk <= -a else 0


def skor(sat: list, hv: float, fd: float | None = None, faz_esik: float = 2.0, fiyat: float | None = None,
         maliyet: bool = False) -> list | None:
    """sat: [[kurum, net_lot, net_tl], ...] (tüm kurumlar). hv: aynı aralıktaki hisse işlem TL'si. fd: aralıkta fiyat %.
    Döner: [skor%, kademe, faz, fd, skor1%, skor3%, n_alici, n_satici, alıcı_maliyet, satıcı_maliyet, alıcı_%, satıcı_%]
    maliyet = ilk 5'in TL-ağırlıklı net maliyeti (Σnet_tl/Σnet_lot); alıcı_% = fiyat/maliyet−1 (+ kârda),
    satıcı_% = maliyet/fiyat−1 (+ kârda: sattıkları fiyatın altına indi; − zararda: sattıktan sonra yükseldi)."""
    if not hv or hv <= 0:
        return None
    al = sorted([r for r in sat if r[2] > 0], key=lambda r: -r[2])
    sa = sorted([r for r in sat if r[2] < 0], key=lambda r: r[2])
    s_n = lambda n: round((sum(r[2] for r in al[:n]) + sum(r[2] for r in sa[:n])) / hv * 100, 1)  # noqa: E731
    sk = s_n(SKOR_N)
    kd = kademe(sk)
    faz = ""
    if kd and fd is not None:
        faz = ("t" if kd > 0 else "d") + ("y" if fd >= faz_esik else "d" if fd <= -faz_esik else "s")
    out = [sk, kd, faz, fd, s_n(1), s_n(3), sum(1 for r in sat if r[2] > 0), sum(1 for r in sat if r[2] < 0),
           None, None, None, None]
    if maliyet:
        for i, grup in ((8, al[:SKOR_N]), (9, sa[:SKOR_N])):
            lot = sum(r[1] for r in grup)
            if lot and (lot > 0) == (i == 8):
                m_ = sum(r[2] for r in grup) / lot
                if m_ > 0:
                    out[i] = round(m_, 3)
                    if fiyat:
                        out[i + 2] = round((fiyat / m_ - 1) * 100 if i == 8 else (m_ / fiyat - 1) * 100, 2)
    return out


def bist100(gun: str | None = None) -> list[str]:
    """gun'ün (yoksa bugünün) BIST100'ü: dosyadaki "sonraki" dönem başladıysa o liste."""
    d = json.loads((KOK / "araclar/bist100.json").read_text(encoding="utf-8-sig")); s = d.get("sonraki") or {}
    return s["kodlar"] if s.get("kodlar") and (gun or dt.date.today().isoformat()) >= s["bas"] else d["kodlar"]


def diger70() -> list[str]:
    b30 = set(akd30_anlik.BIST30)
    return [k for k in bist100() if k not in b30]


# ---------------------------------------------------------------- biçim
def _sayi(x: float, ondalik: int) -> str:
    return f"{x:,.{ondalik}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def tl(x: float) -> str:
    a = abs(x)
    return f"{_sayi(a / 1e9, 2)} mr" if a >= 1e9 else f"{_sayi(a / MN, 0)} mn"


def tls(x: float) -> str:   # işaretli
    return ("+" if x >= 0 else "−") + tl(x)


def donus_mesaj(ad: str, kapsam: str, yon: str, uc: float, net: float, geri: float, s15: float, kad: int, toplam: bool = False) -> str:
    """Dönüş alarmı cümlesi (08.11: Bilal "−225 mn'den 0 üstüne mi çıktı, satmayı mı bıraktı? net ve düzgün cümle").
    yon: 'al' = gün içinde net alıcıydı, şimdi geri satıyor; 'sat' = net satıcıydı, şimdi geri alıyor. uc = o yöndeki en uç net (pozitif),
    net = şimdiki işaretli net, geri = geri verilen pay (0-1), kad = 3 ise net işaret değiştirdi, s15 = son 15 dk net değişim.
    Karne yönü "net alıcıydı"/"net satıcıydı" ifadesinden okur (akd30_karne.py); "başından (HH:MM)" etki_metin'de kalır."""
    ne = "toplamda " if toplam else ""
    if yon == "al":
        bas = f"{ad} · {kapsam}: {ne}gün içinde en çok {tl(uc)} TL net alıcıydı"
        if kad == 3:
            orta = f"şimdi net satıcıya geçti ({tls(net)} TL): aldığının hepsini satıp üstüne satış yaptı"
        else:
            orta = f"şimdi net alımı {tl(net)} TL'ye indi: aldığının %{geri * 100:.0f}'ini ({tl(uc - net)} TL) geri sattı, hâlâ net alıcı"
        son = f"Son 15 dk'da {tl(s15)} TL net sattı."
    else:
        bas = f"{ad} · {kapsam}: {ne}gün içinde en çok {tl(uc)} TL net satıcıydı"
        if kad == 3:
            orta = f"şimdi net alıcıya geçti ({tls(net)} TL): sattığının hepsini geri alıp üstüne alım yaptı"
        else:
            orta = f"şimdi net satışı {tl(net)} TL'ye indi: sattığının %{geri * 100:.0f}'ini ({tl(uc + net)} TL) geri aldı, hâlâ net satıcı"
        son = f"Son 15 dk'da {tl(s15)} TL net aldı."
    return f"{bas}; {orta}. {son}"


def dk(an: str) -> int:
    return int(an[:2]) * 60 + int(an[3:5])


def an_str(d: int) -> str:
    return f"{d // 60:02d}:{d % 60:02d}"


def yzd(x: float | None) -> str:
    """+%2,4 / −%0,35 (1'in altında 2 ondalık)."""
    if x is None:
        return "fiyat yok"
    return ("+" if x >= 0 else "−") + "%" + _sayi(abs(x), 1 if abs(x) >= 1 else 2)


# G3: fiyat_1dk.json (~450 KB) bellek önbelleği. Dosya yalnız (mtime, boyut) değişince yeniden ayrıştırılır; akd30_canli
# yazdığı sözlüğü fiyat_onbellek_koy ile bırakır (aynı süreçte tur başına sıfır ayrıştırma). Dosya biçimi değişmez; gün
# içi tüm dakikalar bellekte kalır (Motor bölüm başı / gün tabanı sabaha kadar geri bakar, 60-90 dk dilim yetmez).
_FON: dict = {"yol": None, "imza": None, "d": None}


def _imza(yol: Path):
    st = yol.stat()
    return st.st_mtime_ns, st.st_size


def fiyat_dosya(gun: str) -> dict:
    yol = ANLIK / gun / "fiyat_1dk.json"
    try:
        im = _imza(yol)
        if _FON["yol"] != yol or _FON["imza"] != im:
            _FON.update(yol=yol, imza=im, d=json.loads(yol.read_text(encoding="utf-8")))
        return _FON["d"]
    except (OSError, ValueError):
        return {}


def fiyat_onbellek_koy(yol: Path, d: dict) -> None:
    """akd30_canli: dosyayı yazdıktan hemen sonra (imza yeni yazımın imzası)."""
    try:
        _FON.update(yol=yol, imza=_imza(yol), d=d)
    except OSError:
        _FON.update(yol=None, imza=None, d=None)


def fiyat_oku(gun: str) -> dict:
    return fiyat_dosya(gun).get("f", {})


def onceki_oku(gun: str) -> dict:
    """G4: önceki işlem günü kapanışı {hisse: fiyat} (akd30_canli günlük mumdan yazar). Yoksa {}."""
    d = fiyat_dosya(gun)
    return d.get("onceki", {}) if d.get("onceki_gun") == gun else {}


# ---------------------------------------------------------------- motor
class Motor:
    def __init__(self, gun: str):
        self.gun = gun
        self.cift: dict[tuple, dict] = {}        # (grup, hisse, kurum) -> {tepe, dip, k_al, t_al, k_sat, t_sat}
        self.pk: dict[str, dict] = {}            # kurum -> aynı yapı (piyasa_donusu)
        self.ani_son: dict[tuple, int] = {}      # (hisse, kurum, yön) -> dk
        self.gecmis = {"30": deque(maxlen=40), "100": deque(maxlen=10)}   # (dk, {hisse: {kurum: net}})
        self.pgecmis: deque = deque(maxlen=40)   # (dk, {kurum: toplam})
        self.son = {"30": None, "100": None}     # son anlık (an, seri, hacim)
        self.alarmlar: list[dict] = []
        self.fiyat: dict[str, dict[str, float]] = {}   # hisse -> {"HH:MM": 1 dk kapanış}
        self.onceki: dict[str, float] = {}             # G4: hisse -> önceki gün kapanışı (gün değişimi tabanı)
        self.ilk = {"30": None, "100": None}          # günün ilk seri anı (bölüm o anda başlıyorsa gerçek başı daha önce: "≤")
        self.kad: dict[str, int] = {}                 # G2: hisse -> son gün skoru kademesi (faz_degisimi)
        self.faz_son: dict[tuple, int] = {}           # (hisse, yön) -> dk
        self.ayr: dict[tuple, list] = {}              # B: (grup, hisse, "asagi"|"yukari") -> [uç fiyat, top5 TL, an, geri uç]
        self.ayr_son: dict[tuple, int] = {}           # (hisse, yön) -> dk
        self.ayr_say: dict[str, int] = {}             # hisse -> bugünkü ayrisma sayısı
        self.hv: dict[str, float] = {}                # 13.11 CFAR: hisse -> son anlık gün hacmi (TL)

    def fiyat_at(self, h: str, an: str) -> float | None:
        f = self.fiyat.get(h)
        if not f:
            return None
        d = dk(an)
        for i in range(FIYAT_TOL + 1):
            v = f.get(an_str(d - i))
            if v:
                return float(v)
        return None

    def gun_taban(self, h: str) -> float | None:
        """Gün değişimi tabanı: önceki gün kapanışı (G4); yoksa günün ilk 1 dk kapanışı (eski yol)."""
        if self.onceki.get(h):
            return float(self.onceki[h])
        f = self.fiyat.get(h)
        return float(f[min(f)]) if f else None

    def gun_degisim(self, h: str, an: str) -> float | None:
        """Önceki gün kapanışından (yoksa açılış mumundan) bu yana %."""
        a, b = self.gun_taban(h), self.fiyat_at(h, an)
        return round((b / a - 1) * 100, 2) if a and b else None

    def degisim(self, h: str, bas: str, bit: str) -> float | None:
        a, b = self.fiyat_at(h, bas), self.fiyat_at(h, bit)
        return round((b / a - 1) * 100, 2) if a and b else None

    @staticmethod
    def _bolum(d: dict, an: str, net: float, esik: float) -> None:
        """Alım/satım bölümü: [başlangıç anı, tepe net, tepe anı]. Net sıfıra/ters tarafa geçince bölüm biter."""
        for yon, x in (("al", net), ("sat", -net)):
            e = d.get("e_" + yon)
            if x <= 0:
                d.pop("e_" + yon, None)
            elif e is None:
                if x >= esik:
                    d["e_" + yon] = [an, x, an]
            elif x > e[1]:
                e[1], e[2] = x, an

    def etki(self, grup: str, h: str, k: str, an: str, yon: str | None = None) -> dict | None:
        """Çiftin açık bölümü için fiyat etkisi: pb = başlangıçtan bu yana %, pt = tepeden bu yana %."""
        d = self.cift.get((grup, h, k)) or {}
        yonler = [yon] if yon else ["al", "sat"]
        for y in yonler:
            e = d.get("e_" + y)
            if e:
                return {"yon": y, "bas": ("≤" if e[0] == self.ilk.get(grup) else "") + e[0], "tepe_an": e[2], "tepe": e[1], "pb": self.degisim(h, e[0], an),
                        "pt": self.degisim(h, e[2], an)}
        return None

    @staticmethod
    def etki_metin(e: dict | None) -> str:
        if not e:
            return ""
        al = e["yon"] == "al"
        m = f"{'alım' if al else 'satış'} başından ({e['bas']}) bu yana hisse {yzd(e['pb'])}"   # "başından (HH:MM)" karne regex'i, değişmesin
        if e["tepe_an"] != e["bas"].lstrip("≤"):
            m += f", en büyük {'alım' if al else 'satış'} noktasından ({e['tepe_an']}) bu yana {yzd(e['pt'])}"
        return m

    # -- yardımcılar
    @staticmethod
    def _harita(seri: dict) -> dict:
        return {h: {r[0]: r[2] for r in sat} for h, sat in seri.items()}

    @staticmethod
    def _once(gecmis: deque, simdi: int, dakika: int):
        """simdi-dakika anındaki ya da ondan önceki en son anlık; yoksa en eski."""
        aday = None
        for d, m in gecmis:
            if d <= simdi - dakika:
                aday = (d, m)
        return aday or (gecmis[0] if gecmis else None)

    def baglam(self, a: dict) -> dict | None:
        """G5: alarmın beklenen yönü (akd30_karne.beklenen_yon) alarm anındaki XU030 gün değişimiyle aynı mı?
        {trend: 'yonunde'|'ters', xu: %}. XU030 yoksa ya da düzse None. Alarm bastırılmaz; yalnız etiket."""
        try:
            import akd30_karne
            y = akd30_karne.beklenen_yon(a)
        except Exception:  # noqa: BLE001
            return None
        xu = self.gun_degisim("XU030", a["an"])
        if not y or not xu:
            return None
        return {"trend": "yonunde" if (xu > 0) == (y > 0) else "ters", "xu": xu}

    def _alarm(self, an, tip, hisse, kurum, onem_tl, tepe, simdi, geri, son15, hacim_pay, mesaj, kimlik, ek: dict | None = None) -> dict:
        yuksek = tip == "piyasa_donusu" or kurum in ONEMLI or abs(onem_tl) >= YUKSEK_TL
        a = {"id": f"{self.gun}-{kimlik}", "an": an, "hisse": hisse, "kurum": kurum, "kurum_adi": akd30_anlik.ad(kurum),
             "tip": tip, "onem": "yuksek" if yuksek else "orta", "tepe_tl": None if tepe is None else round(tepe),
             "simdi_tl": round(simdi), "geri_pay": None if geri is None else round(min(geri, 1.0), 3),
             "son15_tl": round(son15), "hacim_pay": None if hacim_pay is None else round(min(hacim_pay, 1.0), 4),
             "mesaj": mesaj, "not": NOT.get(kurum, "")}
        a.update(ek or {})   # B: ayrisma "beklenen" baglam'dan önce (karne beklenen_yon okuyabilsin)
        try:   # oyunun arka planı: kurum bu hissede kısa tutuş etiketli ise mesaja tek kısa ek (şema aynı, yalnız metin)
            import akd30_kurum
            if akd30_kurum.vurguncu_mu(hisse, kurum) and "kısa tutuş" not in a["mesaj"]:
                a["mesaj"] = f'{a["mesaj"]} · kısa tutuş'
        except Exception:  # noqa: BLE001
            pass
        if tip == "satis_alisa" and kurum == "MLB":
            try:   # kurum düzeyi geri alım huyu (profil geri_alim_kurum, p<0,05; hisse düzeyi n küçük olduğundan eklenmez)
                import akd30_kurum
                pr = akd30_kurum.profil() or {}
                g = (pr.get("geri_alim_kurum") or {}).get(kurum)
                tb = (pr.get("parametre") or {}).get("taban_geri_alim")
                if g and tb and g.get("p", 1) < 0.05 and g.get("n", 0) >= 100:
                    a["mesaj"] = f'{a["mesaj"]} · yüklü satış sonrası 2 günde geri alım oranı %{g["oran"] * 100:.0f} (taban %{tb * 100:.0f})'
            except Exception:  # noqa: BLE001
                pass
        try:   # teknik seviye eki (günlük pivot; önbellekli, hata sessiz; şema aynı, yalnız metin)
            import akd30_seviye
            s = akd30_seviye.ek(hisse, self.fiyat_at(hisse, an), self.gun)
            if s:
                a["mesaj"] = f'{a["mesaj"]}{s}'
        except Exception:  # noqa: BLE001
            pass
        b = self.baglam(a)
        if b:
            a["baglam"] = b
        try:   # 13.11 S-ALARM: CFAR gölge eşiği (akd30_cfar; veri/cfar_esik.json yalnız okunur). Alarm kuralı değişmez.
            import akd30_cfar
            c = akd30_cfar.etiket(a, self.hv.get(hisse))
            if c:
                a["cfar"] = c
        except Exception:  # noqa: BLE001
            pass
        self.alarmlar.append(a)
        return a

    def _donus(self, d: dict, net: float, esik: float):
        """Tepe/dip takibi + kademe. Döner: (tip, kademe, tepe, geri) ya da None. Kademe: 0..2 = %20/%40/%60, 3 = işaret döndü."""
        d["tepe"] = max(d.get("tepe", 0.0), net)
        d["dip"] = min(d.get("dip", 0.0), net)
        sonuc = []
        for yon, uc in (("al", d["tepe"]), ("sat", -d["dip"])):
            if uc < esik:
                continue
            if d.get("t_" + yon) and uc > d["t_" + yon] * YENI_TEPE:
                d["k_" + yon], d["t_" + yon] = -1, None     # yeni birikim döngüsü
            x = net if yon == "al" else -net
            geri = (uc - x) / uc
            if geri < DONUS_ILK:
                continue
            kad = 3 if x < 0 else max(i for i, e in enumerate(KADEMELER) if geri >= e)
            sonuc.append((yon, kad, uc, geri))
        return sonuc

    # -- bir anlık
    def adim(self, an: str, grup: str, seri: dict, hacim: dict) -> list[dict]:
        if not seri:   # boş anlık (çekim hatası) önceki sayılmasın: yoksa günün tüm neti "son 1 dk" ani alarmı olur (03.11 17:42, 36 sahte alarm)
            return []
        self.ilk[grup] = self.ilk[grup] or an
        self.hv.update({h: v for h, v in hacim.items() if v})
        simdi = dk(an)
        harita = self._harita(seri)
        gec = self.gecmis[grup]
        onceki = gec[-1] if gec else None
        o15 = self._once(gec, simdi, 15)
        acik = simdi >= SESSIZ
        yeni = []
        pencere, ani_min, ani_pay = ANI[grup]
        for h, kur in harita.items():
            hv = hacim.get(h) or 0
            esik = max(DONUS_MIN_TL, DONUS_HACIM * hv)
            eski = onceki[1].get(h, {}) if onceki else {}
            e15 = o15[1].get(h, {}) if o15 else {}
            for k in sorted(set(kur) | set(eski)):      # 24.12: küme sırası süreçten sürece değişiyor, aynı dakikanın alarmları yer değiştiriyordu
                net = kur.get(k, 0.0)
                d = self.cift.setdefault((grup, h, k), {})
                s15 = net - e15.get(k, 0.0)
                for yon, kad, uc, geri in self._donus(d, net, esik):
                    if not acik or kad <= d.get("k_" + yon, -1) or (yon == "al" and s15 >= 0) or (yon == "sat" and s15 <= 0):
                        continue
                    d["k_" + yon], d["t_" + yon] = kad, uc
                    ad = akd30_anlik.ad(k)
                    tip = "alis_satisa" if yon == "al" else "satis_alisa"
                    mesaj = donus_mesaj(ad, h, yon, uc, net, geri, s15, kad)
                    et = self.etki(grup, h, k, an, yon)
                    mesaj += " Fiyat: " + (self.etki_metin(et) or "veri yok") + "."
                    yeni.append(self._alarm(an, tip, h, k, uc, uc if yon == "al" else -uc, net, geri, s15,
                                            uc / hv if hv else None, mesaj, f"{tip}-{h}-{k}-{kad}-{round(uc / MN)}"))
                    yeni[-1]["etki"] = et
                # ani akış: önceki anlık pencere içinde olmalı (boşluk = birikmiş akış, alarm yok)
                if acik and onceki and 0 < simdi - onceki[0] <= pencere + (1 if grup == "100" else 0):
                    akis = net - eski.get(k, 0.0)
                    if abs(akis) >= max(ani_min, ani_pay * hv):
                        yon = "alis" if akis > 0 else "satis"
                        anahtar = (h, k, yon)
                        if simdi - self.ani_son.get(anahtar, -999) >= ANI_BEKLE:
                            self.ani_son[anahtar] = simdi
                            pdk = simdi - onceki[0]
                            mesaj = (f"{akd30_anlik.ad(k)} · {h}: son {pdk} dk {tls(akis)} TL net {'alım' if akis > 0 else 'satış'}"
                                     + (f" (hacim payı %{_sayi(abs(akis) / hv * 100, 1)})" if hv else "") + f", gün neti {tls(net)}"
                                     + f"; bu sürede hisse {yzd(self.degisim(h, an_str(onceki[0]), an))}")
                            yeni.append(self._alarm(an, "ani_" + yon, h, k, max(abs(akis), abs(net)), None, net, None, s15,
                                                    abs(akis) / hv if hv else None, mesaj, f"ani_{yon}-{h}-{k}-{an}"))
                self._bolum(d, an, net, max(BAS_MIN_TL, BAS_HACIM * hv))
        # G2: gün skoru güçlü toplama/dağıtıma geçti -> faz_degisimi (orta)
        for h, sat in seri.items():
            hv = hacim.get(h) or 0
            sk = skor(sat, hv, self.gun_degisim(h, an), FAZ_FIYAT["g"])
            if not sk:
                continue
            onceki_k, self.kad[h] = self.kad.get(h, 0), sk[1]
            if abs(sk[1]) != 2 or onceki_k == sk[1] or not acik or hv < FAZ_MIN_HACIM:
                continue
            yon_ = "t" if sk[1] > 0 else "d"
            if simdi - self.faz_son.get((h, yon_), -999) < FAZ_BEKLE:
                continue
            self.faz_son[(h, yon_)] = simdi
            ad_ = "güçlü toplama" if yon_ == "t" else "güçlü dağıtım"
            mesaj = (f"{ad_} (skor {'+' if sk[0] >= 0 else '−'}%{_sayi(abs(sk[0]), 1)}: ilk 5 alıcı − ilk 5 satıcı, hacme oran)"
                     + (f", faz {FAZ_AD[sk[2]]}" if sk[2] else "") + f"; {'önceki kapanıştan' if self.onceki.get(h) else 'açılıştan'} hisse {yzd(sk[3])}"
                     + f"; kurum {sk[6]} alıcı / {sk[7]} satıcı")
            a = self._alarm(an, "faz_degisimi", h, "", sk[0] / 100 * hv, None, sk[0] / 100 * hv, None, 0, abs(sk[0]) / 100,
                            mesaj, f"faz-{h}-{yon_}-{an}")
            a["onem"], a["kurum_adi"], a["skor"] = "orta", "İlk 5 kurum", sk[:4]
            yeni.append(a)
        yeni += self._ayrisma(an, grup, seri, hacim, acik)
        gec.append((simdi, harita))
        self.son[grup] = (an, seri, hacim)
        return yeni

    def _gun_ucu(self, h: str, an: str, p: float, sgn: int) -> bool:
        """p, fiyat_1dk'daki an'a kadarki tüm 1 dk kapanışların tepesi (sgn=1) / dibi (sgn=−1) mi (seri geç başladıysa da doğru)."""
        f = [v for k, v in (self.fiyat.get(h) or {}).items() if k <= an]
        return not f or (p >= max(f) if sgn > 0 else p <= min(f))

    def _ayrisma(self, an: str, grup: str, seri: dict, hacim: dict, acik: bool) -> list[dict]:
        """B: fiyat yeni gün içi tepe (dip) yaparken Top-5 neti önceki fiyat tepesindekinin belirgin altında (üstünde)."""
        simdi, yeni = dk(an), []
        for h, sat in seri.items():
            p = self.fiyat_at(h, an)
            if p is None:
                continue
            n, hv = top5_tl(sat), hacim.get(h) or 0
            for yon, sgn in (("asagi", 1), ("yukari", -1)):
                t = self.ayr.get((grup, h, yon))
                if t is None:
                    self.ayr[(grup, h, yon)] = [p, n, an, p]
                    continue
                if sgn * (p - t[0]) <= 0:   # uç aşılmadı: aradaki geri çekilmenin ucunu izle
                    t[3] = min(t[3], p) if sgn > 0 else max(t[3], p)
                    continue
                fark = sgn * (t[1] - n)
                if (acik and hv >= FAZ_MIN_HACIM and self._gun_ucu(h, an, p, sgn) and sgn * (t[0] - t[3]) / t[0] >= AYR_GERI and simdi - dk(t[2]) >= AYR_ARA
                        and fark >= max(AYR_MIN_TL, AYR_HACIM * hv) and simdi - self.ayr_son.get((h, yon), -999) >= AYR_BEKLE
                        and self.ayr_say.get(h, 0) < AYR_GUN):
                    self.ayr_son[(h, yon)] = simdi
                    self.ayr_say[h] = self.ayr_say.get(h, 0) + 1
                    uc = "tepe" if yon == "asagi" else "dip"
                    yorum = ("alım fiyatı taşımıyor olabilir" if yon == "asagi" else "satış fiyatı bastırmıyor olabilir")
                    mesaj = (f"akış–fiyat ayrışması: hisse yeni gün içi {uc} {_sayi(p, 2)} (önceki {uc} {t[2]} {_sayi(t[0], 2)}), "
                             f"ilk 5 kurum neti {tls(t[1])} → {tls(n)} (hacmin %{_sayi(fark / hv * 100, 1)}'i); {yorum} (ipucu)")
                    a = self._alarm(an, "ayrisma", h, "", fark, None, n, None, 0, fark / hv, mesaj, f"ayrisma-{h}-{yon}-{an}",
                                    {"beklenen": yon, "ref": [t[2], t[0], round(t[1] / MN, 1), p, round(n / MN, 1)]})
                    a["onem"], a["kurum_adi"] = "orta", "İlk 5 kurum"
                    yeni.append(a)
                self.ayr[(grup, h, yon)] = [p, n, an, p]
        return yeni

    def piyasa_adim(self, an: str) -> list[dict]:
        """Kurum toplam neti (BIST30 + varsa diğer 70'in son anlığı) için piyasa_donusu."""
        toplam: dict[str, float] = {}
        hv_top = 0.0
        for g in ("30", "100"):
            if self.son[g]:
                _, seri, hacim = self.son[g]
                hv_top += sum(v or 0 for v in hacim.values())
                for sat in seri.values():
                    for r in sat:
                        toplam[r[0]] = toplam.get(r[0], 0.0) + r[2]
        simdi = dk(an)
        o15 = self._once(self.pgecmis, simdi, 15)
        evren = "BIST100" if self.son["100"] else "BIST30"
        yeni = []
        for k, net in toplam.items():
            d = self.pk.setdefault(k, {})
            s15 = net - (o15[1].get(k, 0.0) if o15 else 0.0)
            for yon, kad, uc, geri in self._donus(d, net, PIYASA_MIN_TL):
                if simdi < SESSIZ or kad <= d.get("k_" + yon, -1) or (yon == "al" and s15 >= 0) or (yon == "sat" and s15 <= 0):
                    continue
                d["k_" + yon], d["t_" + yon] = kad, uc
                mesaj = donus_mesaj(akd30_anlik.ad(k), f"PİYASA ({evren})", yon, uc, net, geri, s15, kad, toplam=True)
                yeni.append(self._alarm(an, "piyasa_donusu", "PİYASA", k, uc, uc if yon == "al" else -uc, net, geri, s15,
                                        uc / hv_top if hv_top else None, mesaj, f"piyasa-{k}-{yon}-{kad}-{round(uc / MN)}"))
        self.pgecmis.append((simdi, toplam))
        return yeni


# ---------------------------------------------------------------- piyasa özeti
def piyasa_ozet(seriler: list[dict], evren: str, an: str, n: int = 5) -> dict | None:
    kurum: dict[str, float] = {}
    hisse: dict[str, list] = {}
    hs = 0
    for seri in seriler:
        for h, sat in seri.items():
            hs += 1
            for k, _, nt in sat:
                kurum[k] = kurum.get(k, 0.0) + nt
                hisse.setdefault(k, []).append((h, nt))
    if not kurum:
        return None

    def satir(k, v, isaret):
        hl = sorted([x for x in hisse[k] if x[1] * isaret > 0], key=lambda x: -x[1] * isaret)[:n]
        return {"kurum": k, "kurum_adi": akd30_anlik.ad(k), "net_tl": round(v),
                "hisseler": [{"hisse": h, "net_tl": round(t)} for h, t in hl]}
    alici = sorted([x for x in kurum.items() if x[1] > 0], key=lambda x: -x[1])[:n]
    satici = sorted([x for x in kurum.items() if x[1] < 0], key=lambda x: x[1])[:n]
    return {"evren": evren, "an": an, "hisse_sayisi": hs,
            "alici": [satir(k, v, 1) for k, v in alici], "satici": [satir(k, v, -1) for k, v in satici],
            "tum": {k: round(v) for k, v in kurum.items() if abs(v) >= 5e4}}   # 23.12: ilk 5'te olmayan kurumun tam toplamı (site yuvarlanmışları topluyordu: BofA 305 / doğrusu 307)


# ---------------------------------------------------------------- dosyalar
def _piyasa_yaz(ad: str, o: dict | None, gun: str) -> None:
    """Gün damgalı özet. Boş çekimde (ağ koptu) bugünün son özeti durur; dosya dünden kalmaysa boşaltılır (eskiden ikisinde de boşalıyordu)."""
    yol = CIKTI / ad
    if o is None and yol.exists() and (_oku(yol) or {}).get("gun") == gun:
        return
    yol.write_text(json.dumps({**o, "gun": gun} if o else None, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def _oku(yol: Path):
    try:
        return json.loads(yol.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def zaman_cizelgesi(gun: str) -> list[tuple[str, dict, dict, dict | None]]:
    """Günün anları: (an, seri30, hacim30, seri100 kaydı ya da None). Hacim dosyası yoksa (02.11 öncesi kayıt)
    son bilinen hacmin zamana oranı (10:00'dan) ile yaklaşık hacim kullanılır."""
    g = ANLIK / gun
    dosyalar = sorted((g / "seri").glob("*.json"))
    if not dosyalar:
        return []
    son_h = {}
    for k in akd30_anlik.BIST30:
        kay = _oku(g / f"hisse_{k}.json")
        if kay and kay.get("satirlar"):
            son_h[k] = (sum(s.get("hacim") or 0 for s in kay["satirlar"]) / 2,
                        dk(dt.datetime.fromisoformat(kay["okuma"]).strftime("%H:%M")))
    s100 = {p.stem: p for p in (g / "seri100").glob("*.json")} if (g / "seri100").exists() else {}
    out = []
    for p in dosyalar:
        an = f"{p.stem[:2]}:{p.stem[2:]}"
        seri = _oku(p) or {}
        hacim = _oku(g / "seri_hacim" / p.name)
        if hacim is None:
            hacim = {k: v * max(0.0, min(1.0, (dk(an) - 600) / max(1, t - 600))) for k, (v, t) in son_h.items()}
        out.append((an, seri, hacim, _oku(s100[p.stem]) if p.stem in s100 else None))
    return out


def replay(gun: str, motor: Motor | None = None, son: str | None = None) -> Motor:
    """Günü baştan oynatır (son: bu an dahil değil)."""
    m = motor or Motor(gun)
    m.fiyat, m.onceki = fiyat_oku(gun), onceki_oku(gun)
    for an, seri, hacim, s100 in zaman_cizelgesi(gun):
        if son and an >= son:
            break
        m.adim(an, "30", seri, hacim)
        if s100:
            m.adim(an, "100", s100.get("seri", {}), s100.get("hacim", {}))
        m.piyasa_adim(an)
    return m


def _logla(satirlar: list[str]) -> None:
    try:
        LOG.parent.mkdir(exist_ok=True)
        with LOG.open("a", encoding="utf-8") as f:
            f.writelines(s + "\n" for s in satirlar)
    except OSError:
        pass


def _log_satir(gun: str, a: dict) -> str:
    return f"{gun} {a['an']} [{a['onem']}] {a['tip']} {a['hisse']} {a['kurum']} | {a['mesaj']}"


def _log_tamamla(gun: str, alarmlar: list[dict]) -> None:
    """G4: yeniden başlatmada replay ile kurulan alarmlardan logda olmayanları ekler (bildirim yok; sona "(replay)").
    Eşleşme: gün + an + [önem] + tip + hisse + kurum (mesaj fiyatla değişebilir)."""
    try:
        var = {s.split(" | ", 1)[0] for s in LOG.read_text(encoding="utf-8").splitlines()} if LOG.exists() else set()
    except OSError:
        var = set()
    eksik = [a for a in sorted(alarmlar, key=lambda a: a["an"]) if _log_satir(gun, a).split(" | ", 1)[0] not in var]
    if eksik:
        _logla([_log_satir(gun, a) + " (replay)" for a in eksik])


def bildir(alarmlar: list[dict]) -> None:
    """Yüksek önemli alarmları tek Windows bildiriminde birleştirir (ek kurulum yok). Hata sessiz."""
    if not alarmlar:
        return
    baslik = f"AKD alarm ({len(alarmlar)})" if len(alarmlar) > 1 else f"AKD alarm {alarmlar[0]['an']}"
    metin = "\n".join(a["mesaj"] for a in alarmlar[:4]) + (f"\n+{len(alarmlar) - 4} daha" if len(alarmlar) > 4 else "")
    q = lambda s: s.replace("'", "''")  # noqa: E731
    ps = ("[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] > $null;"
          "$t = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent([Windows.UI.Notifications.ToastTemplateType]::ToastText02);"
          "$x = $t.GetElementsByTagName('text');"
          f"$x.Item(0).AppendChild($t.CreateTextNode('{q(baslik)}')) > $null;"
          f"$x.Item(1).AppendChild($t.CreateTextNode('{q(metin)}')) > $null;"
          "[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier("
          "'{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\\WindowsPowerShell\\v1.0\\powershell.exe').Show("
          "[Windows.UI.Notifications.ToastNotification]::new($t))")
    try:
        subprocess.Popen(["powershell", "-NoProfile", "-NonInteractive", "-EncodedCommand",
                          base64.b64encode(ps.encode("utf-16-le")).decode()],
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception:  # noqa: BLE001
        pass


# ---------------------------------------------------------------- G5: Telegram (yüksek önemli alarmlar, 5 dk'da en çok 1 mesaj)
# ---------------------------------------------------------------- G5: Telegram — 17.11 (ŞEF KARARI 2) iki kademeli kapı
# Kademe 1 (kanıt): tip_karne etiketi "kanit" olan tip → bugünküyle aynı, tek tek alarm mesajı (+ Windows bildirimi).
# Kademe 2 (kanıtı yok): kapıyı geçen ama kanıtı olmayan koşullar → gün içinde EN ÇOK 2 TOPLU mesaj,
#   başlığı açıkça "kanıtı yok" olan tek liste. Tek tek bağırma yok, görmezden gelme de yok.
# Gün sonu özetleri (18:10 akd30_gunsonu, 17:55 akd30_strateji) bu kapının DIŞINDADIR (alarm değil, rapor).
TG_ARALIK = 5
TG_EN_COK = 8
TG_TOPLU_EN_COK_MESAJ = 0     # 22.12 V10 (Bilal tam yetki): kanıtsız toplu mesaj kapalı; koşullar sayfada ve durumda. Geri alma: 2
TG_TOPLU_ARALIK_DK = 120      # iki toplu mesaj arasında en az bu kadar dakika
TG_TOPLU_MIN = 3              # ilk toplu mesaj için en az bu kadar koşul birikmeli
TG_TOPLU_SATIR = 12           # toplu listede en çok satır (gerisi "+N daha")
TG_TOPLU_SON_AN = "17:30"     # bu andan sonra kalan koşullar TG_TOPLU_MIN beklemeden (kota varsa) yollanır
TG_KANITSIZ_ENV = "AKD30_TG_KANITSIZ"   # =1 → eski davranış (her yüksek alarm tek tek); yalnız teşhis
TG_ANLAM = {"satis_alisa": "satan geri alıyor", "alis_satisa": "alan geri satıyor", "ani_alis": "ani alım", "ani_satis": "ani satış",
            "piyasa_donusu": "piyasa dönüşü", "faz_degisimi": "faz", "ayrisma": "akış-fiyat ayrışması",
            "ta_akd": "teknik × akış", "ta": "teknik"}


def _env(ad: str, varsayilan: str) -> str:
    try:
        import akd30_portal
        return akd30_portal._env(ad, varsayilan)
    except Exception:  # noqa: BLE001
        return varsayilan


def kanit_tipleri() -> set:
    """tip_karne (akd30_olay, +30 dk arşivi) içinde etiketi "kanit" olan tipler. Hata → boş küme (kapı kapalı taraf)."""
    try:
        import akd30_olay
        return {t for t, k in akd30_olay.tip_karne_onbellekli().items() if (k or {}).get("etiket") == "kanit"}
    except Exception:  # noqa: BLE001
        return set()


def telegram_gecer(a: dict, kanit: set | None = None) -> str:
    """Telegram/masaüstü kapısı — TEK NOKTA (17.11). Döner:
    "kanit" → tek tek alarm mesajı (+ Windows bildirimi) · "toplu" → "kanıtı yok" listesinde tek satır · "" → çıkmaz.
    Birinci süzgeç bugünkü kapı: onem=="yuksek" (ONEMLI kurum / >= YUKSEK_TL / piyasa_donusu). İkincisi karne."""
    if a.get("onem") != "yuksek":
        return ""
    if _env(TG_KANITSIZ_ENV, "0") == "1":   # kaçış kapısı (yalnız teşhis): eski davranış
        return "kanit"
    tipler = kanit_tipleri() if kanit is None else kanit
    return "kanit" if a.get("tip") in tipler else "toplu"


def tg_toplu_metin(satir: list[dict]) -> str:
    """Kademe 2 mesajı: başlığı açıkça "kanıtı yok" olan tek liste (kaç koşul, hangi hisse/tip)."""
    g = [f"{x['an']} {x['h'] or '-'} [{TG_ANLAM.get(x['t'], x['t'])}]" for x in satir[:TG_TOPLU_SATIR]]
    kalan = len(satir) - len(g)
    return (f"AKD30 · kanıtı yok ({len(satir)} koşul) — karne beklemede, işlem sinyali değil\n"
            + "\n".join(g) + (f"\n+{kalan} daha (portal /akd30)" if kalan > 0 else ""))


def _tg_yolla(metin: str, gun: str, an: str) -> None:
    """Mesajı arka plan iş parçacığında yollar (döngüyü bekletmez). Testler bu işlevi yamalar."""
    def _is(m=metin):
        try:
            sys.path.insert(0, str(KOK))
            from takas_radar.telegram import mesaj
            mesaj(m)
        except RuntimeError as e:   # ayar yok → sessiz
            if "kurulu değil" not in str(e):
                _logla([f"{gun} {an} telegram hata: {str(e)[:120]}"])
        except Exception as e:  # noqa: BLE001
            _logla([f"{gun} {an} telegram hata {type(e).__name__}: {str(e)[:120]}"])
    import threading
    threading.Thread(target=_is, daemon=True).start()


def telegram_kuyruk(gun: str, an: str, yeni: list[dict]) -> str:
    """Yeni alarmları `telegram_gecer()` ile iki kuyruğa ayırır (17.11):
    kademe 1 "kanit" -> tek tek alarm mesajı (son gönderimden >=TG_ARALIK dk geçtiyse tek mesajda) ·
    kademe 2 "toplu" -> "kanıtı yok" listesi, gün içinde en çok TG_TOPLU_EN_COK_MESAJ mesaj (kota dolunca
    kalanlar durumda birikir, kaybolmaz). Gönderim arka plan iş parçacığında (döngüyü bekletmez).
    .env AKD30_TELEGRAM=0 kapatır; ayar (token/chat) yoksa sessizce atlar. Döner: kısa durum."""
    yol = CIKTI / "tg_kuyruk.json"
    k = _oku(yol) or {}
    if k.get("gun") != gun:
        k = {"gun": gun, "son": None, "bekleyen": []}
    k.setdefault("bekleyen", [])
    k.setdefault("toplu", [])           # kademe 2: kanıtı olmayan koşullar (gün içi durum)
    k.setdefault("toplu_son", None)     # son toplu mesajın anı
    k.setdefault("toplu_sayi", 0)       # bugün gönderilen toplu mesaj sayısı (<= TG_TOPLU_EN_COK_MESAJ)
    kanit = kanit_tipleri()
    for a in yeni:
        gec = telegram_gecer(a, kanit)
        if gec == "kanit":
            ek = " · piyasaya ters" if (a.get("baglam") or {}).get("trend") == "ters" else ""
            k["bekleyen"].append(f"{a['an']} [{TG_ANLAM.get(a['tip'], a['tip'])}] {a['mesaj']}{ek}")
        elif gec == "toplu":
            k["toplu"].append({"an": a["an"], "h": a.get("hisse") or "", "t": a.get("tip") or ""})
    k["bekleyen"] = k["bekleyen"][-30:]
    k["toplu"] = k["toplu"][-60:]
    kapali = _env("AKD30_TELEGRAM", "1") == "0"
    durum = []
    # kademe 1 — kanıtı olan tipler: bugünküyle aynı, 5 dk'da en çok 1 mesaj
    if k["bekleyen"] and (not k["son"] or dk(an) - dk(k["son"]) >= TG_ARALIK):
        if kapali:
            k["bekleyen"] = []
            durum.append("tg kapalı")
        else:
            l = k["bekleyen"]
            metin = f"AKD30 alarm ({len(l)})\n" + "\n".join(l[-TG_EN_COK:]) + (f"\n+{len(l) - TG_EN_COK} daha (portal /akd30)" if len(l) > TG_EN_COK else "")
            k["bekleyen"], k["son"] = [], an
            _tg_yolla(metin, gun, an)
            durum.append(f"tg {len(l)}")
    # kademe 2 — kanıtı yok: gün içinde en çok TG_TOPLU_EN_COK_MESAJ toplu mesaj
    if k["toplu"] and k["toplu_sayi"] < TG_TOPLU_EN_COK_MESAJ:
        yeter = len(k["toplu"]) >= TG_TOPLU_MIN or an >= TG_TOPLU_SON_AN
        aralik = k["toplu_son"] is None or dk(an) - dk(k["toplu_son"]) >= TG_TOPLU_ARALIK_DK
        if yeter and aralik:
            n = len(k["toplu"])
            if kapali:
                k["toplu"] = []
                durum.append("tg toplu kapalı")
            else:
                _tg_yolla(tg_toplu_metin(k["toplu"]), gun, an)
                k["toplu"], k["toplu_son"] = [], an
                k["toplu_sayi"] += 1
                durum.append(f"tg toplu {n} ({k['toplu_sayi']}/{TG_TOPLU_EN_COK_MESAJ})")
    yol.write_text(json.dumps(k, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return " · ".join(durum)


# ---------------------------------------------------------------- canlı tur (akd30_canli.py çağırır)
_M: Motor | None = None
_BILDIRILEN: set[str] = set()


def _durum_yukle(gun: str) -> set[str]:
    d = _oku(CIKTI / "alarm_durum.json")
    return set(d.get("bildirilen", [])) if d and d.get("gun") == gun else set()


def tur(an: str, gun: str | None = None, kurum_yeni: bool = False) -> str:
    """Seri dosyaları yazıldıktan sonra çağrılır. kurum_yeni: bu anda seri100 yazıldı. Döner: tek satır özet."""
    global _M, _BILDIRILEN
    gun = gun or dt.date.today().isoformat()
    if _M is None or _M.gun != gun:          # ilk tur / gün değişti: geçmişi sessizce kur
        _BILDIRILEN = _durum_yukle(gun)
        _M = replay(gun, son=an)
        p100 = sorted((ANLIK / gun / "seri100").glob("*.json")) if (ANLIK / gun / "seri100").exists() else []
        if p100 and not kurum_yeni:   # son BIST100 anlığından özet (yeniden başlatmada boş kalmasın)
            s = _oku(p100[-1]) or {}
            s30 = _oku(ANLIK / gun / "seri" / p100[-1].name) or {}
            _piyasa_yaz("piyasa100.json", piyasa_ozet([s30, s.get("seri", {})], "BIST100", f"{p100[-1].stem[:2]}:{p100[-1].stem[2:]}"), gun)
        elif not p100:
            (CIKTI / "piyasa100.json").unlink(missing_ok=True)   # dünün özeti bugüne taşınmasın
        kayip = [a for a in _M.alarmlar if a["id"] not in _BILDIRILEN]   # döngü kapalıyken oluşan / logda olmayan
        _log_tamamla(gun, _M.alarmlar)
        _BILDIRILEN |= {a["id"] for a in kayip}   # yeniden bildirilmez
    _M.fiyat, _M.onceki = fiyat_oku(gun), onceki_oku(gun)
    g = ANLIK / gun
    seri = _oku(g / "seri" / f"{an.replace(':', '')}.json") or {}
    hacim = _oku(g / "seri_hacim" / f"{an.replace(':', '')}.json") or {}
    yeni = _M.adim(an, "30", seri, hacim)
    s100 = _oku(g / "seri100" / f"{an.replace(':', '')}.json") if kurum_yeni else None
    if s100:
        yeni += _M.adim(an, "100", s100.get("seri", {}), s100.get("hacim", {}))
    yeni += _M.piyasa_adim(an)
    try:   # 08.11 TA × akış (akd30_ta_olay; bölge ta_bolge.json); hata döngüyü durdurmaz
        import akd30_ta_olay
        ta_yeni, _ta_d = akd30_ta_olay.tur(an, gun)
        _M.alarmlar = [a for a in _M.alarmlar if a.get("tip") not in ("ta", "ta_akd")] + akd30_ta_olay.gun_alarmlari()
        yeni += ta_yeni
    except Exception as e:  # noqa: BLE001
        _logla([f"{gun} {an} ta hata {type(e).__name__}: {str(e)[:150]}"])
    # piyasa özetleri
    CIKTI.mkdir(parents=True, exist_ok=True)
    _piyasa_yaz("piyasa.json", piyasa_ozet([seri], "BIST30", an), gun)
    if s100:
        _piyasa_yaz("piyasa100.json", piyasa_ozet([seri, s100.get("seri", {})], "BIST100", an), gun)
    # alarmlar
    hepsi = sorted(_M.alarmlar, key=lambda a: a["an"], reverse=True)
    (CIKTI / "alarmlar.json").write_text(json.dumps(hepsi[:EN_COK], ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    try:   # G1: pencere (5/20/60 dk), 10 dk önce, fiyat etkisi -> pencere.json (aynı tek POST)
        import akd30_pencere
        akd30_pencere.yaz(_M, an, gun)
    except Exception as e:  # noqa: BLE001
        _logla([f"{gun} {an} pencere hata {type(e).__name__}: {str(e)[:150]}"])
    taze = [a for a in yeni if a["id"] not in _BILDIRILEN]
    _BILDIRILEN |= {a["id"] for a in taze}
    (CIKTI / "alarm_durum.json").write_text(json.dumps({"gun": gun, "an": an, "bildirilen": sorted(_BILDIRILEN),
                                                        "alarmlar": hepsi}, ensure_ascii=False, separators=(",", ":")),
                                            encoding="utf-8")
    if taze:
        _logla([_log_satir(gun, a) for a in taze])
        _kt = kanit_tipleri()   # masaüstü bildirimi de Telegram'la AYNI kapıdan (T2_C §3)
        bildir([a for a in taze if telegram_gecer(a, _kt) == "kanit"])
    try:   # G5: Telegram (her tur: kuyruk 5 dk dolunca gider); hata döngüyü durdurmaz
        tg = telegram_kuyruk(gun, an, taze)
    except Exception as e:  # noqa: BLE001
        tg = f"tg {type(e).__name__}"
    return f"alarm {len(taze)} yeni / gün {len(_M.alarmlar)}" + (f" | {tg}" if tg else "")


if __name__ == "__main__":
    arg = sys.argv[1:]
    if "--replay" in arg:
        gun = arg[arg.index("--replay") + 1]
        m = replay(gun)
        al = m.alarmlar
        say = {}
        for a in al:
            say[a["tip"]] = say.get(a["tip"], 0) + 1
        print(f"{gun}: {len(al)} alarm | " + " ".join(f"{k}={v}" for k, v in sorted(say.items()))
              + f" | yüksek {sum(a['onem'] == 'yuksek' for a in al)}")
        for a in al:
            print(f"{a['an']} [{a['onem'][0]}] {a['tip']:<14} {a['mesaj']}")
        if "--yaz" in arg:
            (CIKTI / "alarmlar.json").write_text(json.dumps(sorted(al, key=lambda a: a["an"], reverse=True)[:EN_COK],
                                                            ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    elif "--bildirim-dene" in arg:
        bildir([{"an": "00:00", "mesaj": "Deneme: AKD alarm bildirimi çalışıyor"}])
