"""Gün içi "teknik bölge × AKD akışı" olay ve kural motoru (TASARIM: C:/dev/_notlar/akd30/ta/TASARIM.md, Şema 1-3).

Claude/token yok, saf Python. Bölgeler (Şema 1) TAKAS_KOK/data/raw/akd30_pano/ta_bolge.json; kurallar (Şema 2)
C:/dev/akd30/veri/ta_kurallar.json; alarm (Şema 3) akd30_alarm `_alarm` alanları + "ta" sözlüğü.

Fiyat: data/raw/anlik/<GUN>/fiyat_1dk.json {"f": {hisse: {"HH:MM": kapanış}}} (anahtar = 1 dk mumun BİTİŞ dakikası).
  5m mum = (m-5, m] dakikaları, kapanış = son dakika; 15m aynı. High/low yok: fitil = 1 dk kapanışlarının max/min'i
  (yaklaşık; gerçek iğne 1 dk içinde kalırsa görülmez).
Akış: seri/<HHMM>.json kümülatif kurum net TL, seri_hacim/<HHMM>.json kümülatif hisse TL hacmi. Pencere = son `pencere_dk`.

Fiyat olayları (bölge başına durum makinesi):
  bolgeye_giris      5m kapanış bölge içinde, önceki 5m kapanış dışarıda
  kirilim            15m kapanış bölge ötesinde + tampon (0,1 × ATR15m); direnç/arz/range_ust/likidite_ust/imb_ust yukarı,
                     destek/talep/range_alt/likidite_alt/imb_alt aşağı; yönsüz türler iki yön
  geri_test          kırılımdan sonra 1 dk kapanış bölgeye döndü, ardından yön tarafında 5m kapanış
  supurme_geri_alim  likidite/range ucu 1 dk kapanışla aşıldı, ≤15 dk içinde 5m kapanışla geri alındı
  hedefe_vardi       bölge bugün ziyaret edildikten sonra fiyat bölgenin ilk hedefine 1 dk kapanışla vardı
Akış koşulları: yok | kurum_alim | kurum_satis | toplama | dagitim | ayni_yon | ters_yon | veto | emilim (bkz. akis_tamam()).
  Araştırma (ARASTIRMA.md, 08.11): akış öncü değil eşzamanlı → teyit değil VETO (kırılım: akış ters değilse geçer) ve
  KONTRA (süpürme + akış dönüşü; emilim: bölgede kurum karşı yönde alıyor/satıyor ama fiyat ≤0,1 ATR5m ilerlemiyor).
  Her alarm ve ham olayda akış kovası (aynı/nötr/ters) ve bölgenin o güne kadarki dokunuş sayısı yazılır (karne kıyaslar);
  "ilk dokunuş daha iyi" gibi bir süzgeç YOK.

Arayüz:  tur(an, gun) -> (yeni_alarmlar, durum_str)   (canlı döngü her turda; hata sessiz, döngüyü durdurmaz)
Elle:    python akd30_ta_olay.py --replay 2026-11-05 [--bolge dosya] [--yaz] [--olay]
         python akd30_ta_olay.py --sahte-bolge 2026-11-05 --cikti yol   (günlük pivotlardan test bölgesi; gerçek bölge değil)
"""
from __future__ import annotations

import bisect
import datetime as dt
import json
import sys
import time
from pathlib import Path

AKD = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(AKD / "araclar"))
import akd30_alarm as AL  # noqa: E402

KOK, ANLIK, CIKTI = AL.KOK, AL.ANLIK, AL.CIKTI
KURAL_YOL = AKD / "veri" / "ta_kurallar.json"
MN = 1e6

# ---------------------------------------------------------------- eşikler
AKIS_MIN_TL, AKIS_HACIM = 20 * MN, 0.05   # pencere net ≥ max(20 mn, pencere hacminin %5'i)
DONUS_SIFIR = 0.10        # önceki pencere net ≤ eşiğin %10'u (ters ya da ~sıfır) → "döndü"
PENCERE = 15
TAMPON_ATR = 0.10         # kırılım tamponu × ATR(15m)
SUPURME_DK = 15
EMILIM_MIN_TL = 15 * MN   # emilim penceresi (5 dk) alt eşik (10 mn → 06.11 replay K8=8/gün; 15 mn)
EMILIM_ATR = 0.10         # emilim: kurum yönünde fiyat ilerlemesi ≤ 0,1 × ATR(5m)
ESLEME_DK = 15            # fiyat olayı bu kadar dk içinde akış koşuluyla eşleşebilir
BEKLEME = 60              # vars. aynı hisse + kural + bölge
HISSE_KURAL_BEKLE = 30    # aynı hisse + kural (örtüşen bölgeler) arası en az
GUN_HISSE_MAX = 2         # ta_akd: hisse başına günde en çok; Telegram'a giden (yüksek) ve gitmeyen ayrı sayılır
#   (03-06.11 replay: tek sayaçta K3 kırılımları kotayı yiyip K4'ü engelliyordu). Kural başına günlük tavan: "gun_max".
ACILIS = 9 * 60 + 55      # ilk işlenen dakika (açılış seansı fiyatı 5m mumuna referans olur)
SESSIZ = AL.SESSIZ        # 10:15 öncesi alarm yok (olaylar izlenir)
SON = 18 * 60             # 18:00 sonrası (kapanış seansı) olay yok
AKIS_BAS = 9 * 60 + 50    # bundan önceki seri anlıkları (seans öncesi, dünkü) yok sayılır
BAGLAM = {"XU030", "XU100"}

YUKARI_KIR = {"direnc", "arz", "range_ust", "likidite_ust", "imb_ust"}
ASAGI_KIR = {"destek", "talep", "range_alt", "likidite_alt", "imb_alt"}
SUP_ALT, SUP_UST = {"likidite_alt", "range_alt"}, {"likidite_ust", "range_ust"}
TUR_AD = {"talep": "talep", "arz": "arz", "destek": "destek", "direnc": "direnç", "likidite_alt": "alt likidite",
          "likidite_ust": "üst likidite", "imb_alt": "alt boşluk", "imb_ust": "üst boşluk", "range_alt": "range altı",
          "range_ust": "range üstü", "range_eq": "range ortası", "hedef": "hedef bölgesi", "setup_giris": "setup girişi"}
TF_SIRA = {"1D": 5, "4H": 4, "1H": 3, "15m": 2, "5m": 1}
VARSAYILAN = {"kurumlar": ["MLB"], "pencere_dk": PENCERE, "bekleme_dk": BEKLEME, "aktif": True, "tf": [],
              "esleme_dk": ESLEME_DK, "donus": False, "yon": None, "akis": "yok", "tutma_dk": 0, "gun_max": 0}


# ---------------------------------------------------------------- biçim
def fy(x) -> str:
    """Türkçe fiyat: 292,0 · 306,75 · 1.234,5 · 16,18"""
    if x is None:
        return "?"
    s = AL._sayi(float(x), 2)
    return s[:-1] if s.endswith("0") else s


def bolge_ad(z: dict) -> str:
    return f"{z.get('tf', '')} {TUR_AD.get(z.get('tur'), z.get('tur'))}".strip()


def aralik(z: dict) -> str:
    return fy(z["lo"]) if abs(z["hi"] - z["lo"]) < 1e-9 else f"{fy(z['lo'])}-{fy(z['hi'])}"


def bolge_yon(z: dict) -> str:
    y = z.get("yon")
    if y in ("long", "short"):
        return y
    t = z.get("tur")
    return "long" if t in ASAGI_KIR else "short" if t in YUKARI_KIR else "notr"


def tls(x: float) -> str:
    """İşaretli TL; 0,5 mn altı "0 mn" (−0 mn yazmasın)."""
    return "0 mn" if abs(x) < 0.5 * MN else AL.tls(x)


# ---------------------------------------------------------------- kurallar / bölge dosyası
def kural_yukle(yol: Path | None = None) -> list[dict]:
    try:
        ham = json.loads((yol or KURAL_YOL).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    out = []
    for k in ham if isinstance(ham, list) else ham.get("kurallar", []):
        r = {**VARSAYILAN, **k}
        r["tip"] = "ta" if r["akis"] == "yok" else "ta_akd"
        r.setdefault("telegram", r["tip"] == "ta_akd")
        if r["aktif"]:
            out.append(r)
    return out


_BF: dict = {"yol": None, "imza": None, "d": None}


def bolge_oku(yol: Path | None = None) -> dict | None:
    """ta_bolge.json (mtime önbellekli). Hata → None."""
    yol = yol or (CIKTI / "ta_bolge.json")
    try:
        im = AL._imza(yol)
        if _BF["yol"] != yol or _BF["imza"] != im:
            _BF.update(yol=yol, imza=im, d=json.loads(yol.read_text(encoding="utf-8")))
        return _BF["d"]
    except (OSError, ValueError):
        return None


# ---------------------------------------------------------------- motor
class TaMotor:
    def __init__(self, gun: str, kurallar: list[dict] | None = None):
        self.gun = gun
        self.kurallar = kural_yukle() if kurallar is None else kurallar
        self.hisseler: dict = {}          # Şema 1 "hisseler"
        self.uretim = None
        self.p1: dict = {}                # hisse -> [(dk, kapanış)]
        self.b5: dict = {}                # hisse -> [(dk, kapanış, max, min)]
        self.b15: dict = {}
        self.z: dict = {}                 # (hisse, bölge id) -> durum
        self.son_olay: dict = {}          # (hisse, bölge id, olay) -> olay
        self.olaylar: list[dict] = []
        self.alarmlar: list[dict] = []
        self.son_ates: dict = {}          # (hisse, kural, bölge) / (hisse, kural) -> dk
        self.ates_olay: set = set()
        self.gun_say: dict = {}           # (hisse, telegram) -> ta_akd sayısı; kural ad -> sayı
        self.snap_dk: list[int] = []
        self.snap: list[tuple[dict, dict]] = []   # ({hisse: {kurum: net_tl}}, {hisse: hacim_tl})
        self.son_dk = ACILIS - 1
        self._akis_onb: dict = {}

    # ---- girdi
    def bolge_ayarla(self, d: dict | None) -> None:
        d = d or {}
        self.hisseler = d.get("hisseler") or {}
        self.uretim = d.get("uretim")

    def akis_ekle(self, m: int, seri: dict, hacim: dict) -> None:
        if m < AKIS_BAS:
            return
        s = {h: {r[0]: float(r[2]) for r in rows} for h, rows in (seri or {}).items()}
        if self.snap_dk and m <= self.snap_dk[-1]:
            if m == self.snap_dk[-1]:
                self.snap[-1] = (s, hacim or {})
            return
        self.snap_dk.append(m)
        self.snap.append((s, hacim or {}))

    # ---- akış
    def _i(self, m: int) -> int:
        return bisect.bisect_right(self.snap_dk, m) - 1

    def akis(self, h: str, kurumlar: list[str], w: int, m: int, min_tl: float = AKIS_MIN_TL) -> dict | None:
        """Pencere (m-w, m] akışı. Döner: kurum, net, onceki, hacim, esik, pay, skor, kademe, yon(+1/-1/0), dondu."""
        anahtar = (h, tuple(kurumlar), w, m, min_tl)
        if anahtar in self._akis_onb:
            return self._akis_onb[anahtar]
        i = self._i(m)
        if i < 0 or h not in self.snap[i][0]:
            return None
        j, k = self._i(m - w), self._i(m - 2 * w)
        bos = ({}, {})
        cur, pre, pre2 = self.snap[i], self.snap[j] if j >= 0 else bos, self.snap[k] if k >= 0 else bos
        c, p, p2 = cur[0].get(h, {}), pre[0].get(h, {}), pre2[0].get(h, {})
        hv = float(cur[1].get(h) or 0) - float(pre[1].get(h) or 0)
        d1 = {x: c.get(x, 0.0) - p.get(x, 0.0) for x in c.keys() | p.keys()}
        d0 = {x: p.get(x, 0.0) - p2.get(x, 0.0) for x in p.keys() | p2.keys()}
        if kurumlar == ["ilk5"]:
            kur = "ilk5"
            net = AL.top5_tl([[x, 0, v] for x, v in d1.items()])
            onc = AL.top5_tl([[x, 0, v] for x, v in d0.items()])
        else:
            kur = max(kurumlar, key=lambda x: abs(d1.get(x, 0.0)))
            net, onc = d1.get(kur, 0.0), d0.get(kur, 0.0)
        esik = max(min_tl, AKIS_HACIM * max(hv, 0.0))
        sk = AL.skor([[x, 0, v] for x, v in d1.items()], hv) if hv > 0 else None
        yon = 1 if net >= esik else -1 if net <= -esik else 0
        a = {"kurum": kur, "net": net, "onceki": onc, "hacim": hv, "esik": esik,
             "pay": (net / hv) if hv > 0 else None, "skor": sk[0] if sk else None, "kademe": sk[1] if sk else 0,
             "yon": yon, "dondu": yon != 0 and onc * yon <= DONUS_SIFIR * esik, "pencere": w}
        if len(self._akis_onb) > 5000:
            self._akis_onb.clear()
        self._akis_onb[anahtar] = a
        return a

    @staticmethod
    def akis_tamam(r: dict, a: dict | None, s: int) -> bool:
        tur = r["akis"]
        if tur == "yok":
            return True
        if not a:
            return False
        if tur == "kurum_alim":
            return a["yon"] == 1 and (not r["donus"] or a["dondu"])
        if tur == "kurum_satis":
            return a["yon"] == -1 and (not r["donus"] or a["dondu"])
        if tur == "toplama":
            return a["kademe"] >= 1
        if tur == "dagitim":
            return a["kademe"] <= -1
        if tur == "ayni_yon":
            return s != 0 and a["yon"] == s and (not r["donus"] or a["dondu"])
        if tur == "ters_yon":
            return s != 0 and a["yon"] == -s and (not r["donus"] or a["dondu"])
        if tur == "veto":   # akış yalnız veto: kurum neti olay yönüne TERS değilse geçer
            return s != 0 and a["yon"] != -s
        return False

    @staticmethod
    def kova(a: dict | None, s: int) -> str:
        if not a:
            return "yok"
        return "nötr" if a["yon"] == 0 or s == 0 else "aynı" if a["yon"] == s else "ters"

    def _p_at(self, h: str, m: int):
        for t, p in reversed(self.p1.get(h) or []):
            if t <= m:
                return p
        return None

    def _atr5(self, h: str, ref: float) -> float:
        atr = (self.hisseler.get(h) or {}).get("atr") or {}
        return float(atr["5m"]) if atr.get("5m") else self._atr15(h, ref) * 0.6

    def emilim(self, r: dict, h: str, z: dict, m: int, p: float, s: int) -> dict | None:
        """Bölgede kurum son pencere_dk'da bölge yönünün TERSİNE net (arzda alıcı) ama fiyat kurum yönünde ≤0,1 ATR5m
        ilerledi ve bölge kenarını geçmedi → bölge yönünde izleme. Döner: akış sözlüğü (+ilerleme) ya da None."""
        if s == 0:
            return None
        a = self.akis(h, r["kurumlar"], r["pencere_dk"], m, EMILIM_MIN_TL)
        p0 = self._p_at(h, m - r["pencere_dk"])
        if not a or a["yon"] != -s or p0 is None:
            return None
        ilerleme = (p - p0) * (-s)
        if ilerleme > EMILIM_ATR * self._atr5(h, p) or (s == -1 and p > z["hi"]) or (s == 1 and p < z["lo"]):
            return None
        return {**a, "ilerleme": round(ilerleme, 4)}

    # ---- fiyat
    def _atr15(self, h: str, ref: float) -> float:
        atr = (self.hisseler.get(h) or {}).get("atr") or {}
        if atr.get("15m"):
            return float(atr["15m"])
        if atr.get("5m"):
            return float(atr["5m"]) * 1.7
        if atr.get("1H"):
            return float(atr["1H"]) * 0.5
        return ref * 0.002

    def _bolgeler(self, h: str) -> list[dict]:
        out = []
        for z in (self.hisseler.get(h) or {}).get("bolgeler") or []:
            try:
                z["lo"], z["hi"] = float(min(z["lo"], z["hi"])), float(max(z["lo"], z["hi"]))
                if z.get("id"):
                    out.append(z)
            except (KeyError, TypeError, ValueError):
                continue
        return out

    def _olay(self, h, z, olay, m, yon, fiyat, **ek) -> dict:
        sg = 1 if yon == "long" else -1 if yon == "short" else 0
        ab, a5 = self.akis(h, ["MLB"], PENCERE, m), self.akis(h, ["ilk5"], PENCERE, m)
        ek.update(dokunus=self._st(h, z)["dokunus"], kova_mlb=self.kova(ab, sg), kova_ilk5=self.kova(a5, sg),
                  mlb15_tl=None if not ab else round(ab["net"]), ilk5_15_tl=None if not a5 else round(a5["net"]))
        o = {"id": f"{self.gun}-o-{h}-{z['id']}-{olay}-{AL.an_str(m).replace(':', '')}", "kayit": "olay",
             "gun": self.gun, "an": AL.an_str(m), "dk": m, "hisse": h, "olay": olay, "bolge_id": z["id"],
             "tur": z.get("tur"), "tf": z.get("tf"), "yon": yon, "fiyat": fiyat, "lo": z["lo"], "hi": z["hi"], **ek}
        self.son_olay[(h, z["id"], olay)] = o
        self.olaylar.append(o)
        return o

    @staticmethod
    def _bar(p1: list, m: int, n: int):
        xs = [p for t, p in reversed(p1[-n - 2:]) if m - n < t <= m]
        if not xs:
            return None
        return (m, xs[0], max(xs), min(xs))

    def dakika(self, m: int, f: dict) -> list[dict]:
        """Bir dakikayı işler (fiyat olayları + kurallar). Döner: yeni alarmlar."""
        if m > SON + 10:
            return []
        an = AL.an_str(m)
        yeni = []
        for h in self.hisseler:
            p = (f.get(h) or {}).get(an)
            p1 = self.p1.setdefault(h, [])
            pp = p1[-1][1] if p1 else None
            if p is not None:
                p = float(p)
                p1.append((m, p))
            if m > SON:
                continue
            zl = self._bolgeler(h)
            if p is not None and pp is not None:
                self._bir_dk(h, zl, m, p, pp)
            elif p is not None:   # günün ilk fiyatı bölgedeyse 1 dokunuş
                for z in zl:
                    if z["lo"] <= p <= z["hi"]:
                        self._st(h, z)["dokunus"] += 1
                        self._st(h, z)["ziyaret"] = True
            if m % 5 == 0:
                b = self._bar(p1, m, 5)
                if b:
                    l5 = self.b5.setdefault(h, [])
                    pc = l5[-1][1] if l5 else None
                    l5.append(b)
                    self._bes_dk(h, zl, m, b[1], pc)
            if m % 15 == 0:
                b = self._bar(p1, m, 15)
                if b:
                    l15 = self.b15.setdefault(h, [])
                    pc = l15[-1][1] if l15 else None
                    l15.append(b)
                    self._onbes_dk(h, zl, m, b[1], pc)
            if m >= SESSIZ and h not in BAGLAM and p1:
                yeni += self._kurallar(h, zl, m, p1[-1][1])
        return yeni

    def _st(self, h, z) -> dict:
        return self.z.setdefault((h, z["id"]), {"gecersiz": False, "kir": None, "sup": None, "ziyaret": False,
                                                "hedef_ok": False, "dokunus": 0})

    def _bir_dk(self, h, zl, m, p, pp):
        for z in zl:
            s, lo, hi, t = self._st(h, z), z["lo"], z["hi"], z.get("tur")
            if lo <= p <= hi:
                s["ziyaret"] = True
                if not (lo <= pp <= hi):
                    s["dokunus"] += 1   # 1 dk kapanışla bölgeye giriş (günün ilk fiyatı bölgedeyse dakika() sayar)
            if s["kir"] and not s["kir"]["dokundu"]:
                if (s["kir"]["yon"] == "long" and p <= hi) or (s["kir"]["yon"] == "short" and p >= lo):
                    s["kir"]["dokundu"] = True
                    s["kir"]["ev"].setdefault("ice_donus", m)
            if s["sup"] and m - s["sup"]["dk"] > SUPURME_DK:
                s["sup"] = None
            if not s["sup"] and not s["gecersiz"]:
                if t in SUP_ALT and pp >= lo > p:
                    s["sup"] = {"dk": m, "seviye": lo, "yon": "long", "uc": p}
                elif t in SUP_UST and pp <= hi < p:
                    s["sup"] = {"dk": m, "seviye": hi, "yon": "short", "uc": p}
            elif s["sup"]:
                s["sup"]["uc"] = min(s["sup"]["uc"], p) if s["sup"]["yon"] == "long" else max(s["sup"]["uc"], p)
            hd = z.get("hedef") or ((z.get("setup") or {}).get("hedef1") and [z["setup"]["hedef1"]]) or []
            y = bolge_yon(z)
            if hd and s["ziyaret"] and not s["hedef_ok"] and not s["gecersiz"] and y != "notr":
                h0 = float(hd[0])
                if (y == "long" and pp < h0 <= p) or (y == "short" and pp > h0 >= p):
                    s["hedef_ok"] = True
                    self._olay(h, z, "hedefe_vardi", m, y, p, hedef=h0)

    def _bes_dk(self, h, zl, m, c, pc):
        for z in zl:
            s, lo, hi = self._st(h, z), z["lo"], z["hi"]
            y = bolge_yon(z)
            g = z.get("gecersiz")
            if g is not None and not s["gecersiz"]:
                if (y == "long" and c < float(g)) or (y == "short" and c > float(g)):
                    s["gecersiz"] = True
            if pc is not None and lo <= c <= hi and not (lo <= pc <= hi) and not s["gecersiz"]:
                yy = y if y != "notr" else ("long" if pc > hi else "short")
                self._olay(h, z, "bolgeye_giris", m, yy, c)
            k = s["kir"]
            if k and k["dokundu"] and ((k["yon"] == "long" and c > hi) or (k["yon"] == "short" and c < lo)):
                self._olay(h, z, "geri_test", m, k["yon"], c, kirilim_an=AL.an_str(k["dk"]))
                s["kir"] = None
            sp = s["sup"]
            if sp and m - sp["dk"] <= SUPURME_DK and m > sp["dk"]:
                if (sp["yon"] == "long" and c > sp["seviye"]) or (sp["yon"] == "short" and c < sp["seviye"]):
                    self._olay(h, z, "supurme_geri_alim", m, sp["yon"], c, seviye=sp["seviye"], uc=sp["uc"],
                               supurme_an=AL.an_str(sp["dk"]))
                    s["sup"] = None

    def _onbes_dk(self, h, zl, m, c, pc):
        for z in zl:
            s, lo, hi, t = self._st(h, z), z["lo"], z["hi"], z.get("tur")
            tp = TAMPON_ATR * self._atr15(h, c)
            k = s["kir"]
            if k and ((k["yon"] == "long" and c < lo) or (k["yon"] == "short" and c > hi)):
                s["kir"] = None   # başarısız kırılım: bölgenin öbür ucuna döndü
            if pc is None:
                continue
            yuk, asa = t not in ASAGI_KIR, t not in YUKARI_KIR
            if yuk and c > hi + tp and pc <= hi + tp:
                s["kir"] = {"yon": "long", "dk": m, "dokundu": False,
                            "ev": self._olay(h, z, "kirilim", m, "long", c, tampon=round(tp, 4))}
            elif asa and c < lo - tp and pc >= lo - tp:
                s["kir"] = {"yon": "short", "dk": m, "dokundu": False,
                            "ev": self._olay(h, z, "kirilim", m, "short", c, tampon=round(tp, 4))}

    # ---- kurallar
    def _kurallar(self, h, zl, m, p) -> list[dict]:
        out = []
        for r in self.kurallar:
            if r["tip"] == "ta_akd" and self.gun_say.get((h, bool(r["telegram"])), 0) >= GUN_HISSE_MAX:
                continue
            if r["gun_max"] and self.gun_say.get(r["ad"], 0) >= r["gun_max"]:
                continue
            if m - self.son_ates.get((h, r["ad"]), -999) < min(HISSE_KURAL_BEKLE, r["bekleme_dk"]):
                continue
            aday = []
            for z in zl:
                if r.get("bolge_tur") and z.get("tur") not in r["bolge_tur"]:
                    continue
                if r["tf"] and z.get("tf") not in r["tf"]:
                    continue
                ev = self.son_olay.get((h, z["id"], r["fiyat"]))
                tut = r["tutma_dk"] or 0
                gec = ev is not None and tut <= m - ev["dk"] <= tut + r["esleme_dk"]
                if gec and tut and ev.get("ice_donus") is not None and ev["ice_donus"] <= ev["dk"] + tut:
                    gec = False   # kırılım tutmadı: tutma süresinde 1 dk kapanış bölge içine döndü
                s = self._st(h, z)
                if r["fiyat"] == "bolgeye_giris":
                    if not (z["lo"] <= p <= z["hi"]) or s["gecersiz"]:
                        continue
                    if not gec:   # birleşik kural: fiyat bölgede kalırken akış sonradan dönebilir (durum eşleşmesi)
                        l5 = self.b5.get(h) or []
                        if r["tip"] != "ta_akd" or not l5 or not (z["lo"] <= l5[-1][1] <= z["hi"]):
                            continue
                        y = bolge_yon(z)
                        if y == "notr":
                            continue
                        ev = {"dk": None, "an": None, "yon": y, "olay": "bolgede", "fiyat": p}
                elif not gec:
                    continue
                elif r["fiyat"] == "kirilim" and ((ev["yon"] == "long" and p <= z["hi"]) or (ev["yon"] == "short" and p >= z["lo"])):
                    continue   # kırılım artık tutmuyor
                if r.get("yon") and ev["yon"] != r["yon"]:
                    continue
                if (r["ad"], h, z["id"], ev["dk"]) in self.ates_olay and ev["dk"] is not None:
                    continue
                if m - self.son_ates.get((h, r["ad"], z["id"]), -999) < r["bekleme_dk"]:
                    continue
                sg = 1 if ev["yon"] == "long" else -1 if ev["yon"] == "short" else 0
                if r["akis"] == "emilim":
                    a = self.emilim(r, h, z, m, p, sg)
                    if not a:
                        continue
                else:   # veto: kırılımdan önceki pencere + tutma süresi boyunca akış (geç dönen akış da veto eder)
                    w = r["pencere_dk"] + (m - ev["dk"] if r["akis"] == "veto" and ev.get("dk") is not None else 0)
                    a = self.akis(h, r["kurumlar"], w, m)
                    if not self.akis_tamam(r, a, sg):
                        continue
                aday.append((z.get("guc") or 0, TF_SIRA.get(z.get("tf"), 0), z, ev, a))
            if aday:
                aday.sort(key=lambda x: (x[0], x[1]), reverse=True)
                _, _, z, ev, a = aday[0]
                out.append(self._alarm(r, h, z, ev, a, m, p))
        return out

    def _akis_metin(self, r: dict, a: dict | None, h: str, m: int) -> str:
        if r["akis"] == "yok":   # yalnız fiyat kuralı: akış durumu etiket olarak
            b = self.akis(h, ["MLB"], r["pencere_dk"], m)
            i5 = self.akis(h, ["ilk5"], r["pencere_dk"], m)
            if not b:
                return "akış verisi yok"
            sk = f" · ilk 5 skor {AL.yzd(i5['skor'])}" if i5 and i5.get("skor") is not None else ""
            return f"akış: BofA {r['pencere_dk']} dk {tls(b['net'])}{sk}"
        if not a:
            return "akış verisi yok"
        w = a["pencere"]
        if r["akis"] == "emilim":
            kim = "ilk 5 kurum" if a["kurum"] == "ilk5" else AL.akd30_anlik.ad(a["kurum"])
            ne = "alıyor" if a["yon"] > 0 else "satıyor"
            return f"{kim} {w} dk {tls(a['net'])} {ne} ama fiyat ilerlemiyor (emilim)"
        if r["akis"] in ("toplama", "dagitim"):
            ad = "toplama" if a["kademe"] > 0 else "dağıtım"
            return f"{w} dk {ad} (ilk 5 skor {AL.yzd(a['skor'])})"
        kim = "ilk 5 kurum" if a["kurum"] == "ilk5" else AL.akd30_anlik.ad(a["kurum"])
        if a["yon"] > 0:
            ne = "alıma döndü" if a["dondu"] else "alımda"
        elif a["yon"] < 0:
            ne = "satışa döndü" if a["dondu"] else "satışta"
        else:
            ne = "nötr"
        pay = f" (hacmin %{AL._sayi(abs(a['pay']) * 100, 0)})" if a.get("pay") is not None and abs(a["pay"]) >= 0.1 else ""
        return f"{kim} {w} dk {tls(a['net'])} {ne}{pay}"

    def _fiyat_metin(self, h: str, z: dict, ev: dict, p: float) -> str:
        ba, ar = bolge_ad(z), aralik(z)
        o = ev["olay"]
        if o in ("bolgeye_giris", "bolgede"):
            return f"{h} {ba} {ar} içinde (fiyat {fy(p)})"
        yon = "yukarı" if ev["yon"] == "long" else "aşağı"
        if o == "kirilim":
            sev = z["hi"] if ev["yon"] == "long" else z["lo"]
            return f"{h} {ba} {fy(sev)} 15m kapanışla {yon} kırıldı ({fy(ev['fiyat'])})"
        if o == "geri_test":
            return f"{h} {ba} {ar} kırılım sonrası geri test tuttu ({fy(ev['fiyat'])})"
        if o == "supurme_geri_alim":
            return (f"{h} {ba} {fy(ev['seviye'])} süpürüldü (uç {fy(ev['uc'])}), 5m kapanışla geri alındı "
                    f"({fy(ev['fiyat'])}, {ev['an']})")
        if o == "hedefe_vardi":
            return f"{h} hedefe vardı: {fy(ev['hedef'])} ({ba} {ar} kurgusu)"
        return f"{h} {ba} {ar} {o}"

    def _alarm(self, r, h, z, ev, a, m, p) -> dict:
        an = AL.an_str(m)
        tip = r["tip"]
        parca = [self._fiyat_metin(h, z, ev, p), self._akis_metin(r, a, h, m)]
        if ev["olay"] != "hedefe_vardi" and ev["yon"] == bolge_yon(z):   # karşı yöne kırılımda bölgenin hedefi anlamsız
            if z.get("gecersiz") is not None:
                parca.append(f"geçersiz {fy(z['gecersiz'])}")
            hd = z.get("hedef") or []
            if hd:
                parca.append("hedef " + " / ".join(fy(x) for x in hd[:2]))
        mesaj = " · ".join(parca) + " (izleme)"
        if not a and r["akis"] == "yok":   # yalnız fiyat kuralı: kova/etiket BofA akışından
            a = self.akis(h, ["MLB"], r["pencere_dk"], m)
        a = a or {}
        kur = a.get("kurum") or ("MLB" if r["akis"] == "yok" else "")
        net = float(a.get("net") or 0)
        al = {"id": f"{self.gun}-ta-{r['ad']}-{h}-{z['id']}-{an.replace(':', '')}", "an": an, "hisse": h,
              "kurum": kur, "kurum_adi": "ilk 5" if kur == "ilk5" else (AL.akd30_anlik.ad(kur) if kur else ""),
              "tip": tip, "onem": "yuksek" if r["telegram"] else "orta", "tepe_tl": None,
              "simdi_tl": round(net), "geri_pay": None, "son15_tl": round(net),
              "hacim_pay": None if a.get("pay") is None else round(min(abs(a["pay"]), 1.0), 4),
              "mesaj": mesaj, "not": "Birleşik TA × akış alarmı izleme aşamasında; karne ≥20 gün sonra hüküm verir.",
              "telegram": bool(r["telegram"]),
              "ta": {"kural": r["ad"], "olay": ev["olay"], "olay_an": ev.get("an"), "bolge_id": z["id"], "tf": z.get("tf"),
                     "tur": z.get("tur"), "yon": ev["yon"], "lo": z["lo"], "hi": z["hi"], "gecersiz": z.get("gecersiz"),
                     "hedef": z.get("hedef"), "fiyat": p, "aciklama": r.get("aciklama", ""),
                     "akis": {"kurum": kur, "net15_tl": round(net), "pay": None if a.get("pay") is None else round(a["pay"], 4),
                              "pencere_dk": r["pencere_dk"], "dondu": a.get("dondu"), "skor": a.get("skor"),
                              "kova": self.kova(a or None, 1 if ev["yon"] == "long" else -1 if ev["yon"] == "short" else 0),
                              "ilerleme": a.get("ilerleme")},
                     "dokunus": self._st(h, z)["dokunus"],
                     "mesaj_kisa": f"{r['ad']} {TUR_AD.get(z.get('tur'), z.get('tur'))} {ev['olay']} × {r['akis']}"}}
        if z.get("setup"):
            al["ta"]["setup"] = z["setup"]
        self.son_ates[(h, r["ad"], z["id"])] = m
        self.son_ates[(h, r["ad"])] = m
        if ev.get("dk") is not None:
            self.ates_olay.add((r["ad"], h, z["id"], ev["dk"]))
        if tip == "ta_akd":
            self.gun_say[(h, bool(r["telegram"]))] = self.gun_say.get((h, bool(r["telegram"])), 0) + 1
        self.gun_say[r["ad"]] = self.gun_say.get(r["ad"], 0) + 1
        self.alarmlar.append(al)
        return al

    def ilerle(self, hedef_dk: int, f: dict) -> list[dict]:
        """son işlenen dakikadan hedef_dk'ya (dahil) kadar oynatır."""
        yeni = []
        for m in range(self.son_dk + 1, hedef_dk + 1):
            yeni += self.dakika(m, f)
            self.son_dk = m
        return yeni


# ---------------------------------------------------------------- dosya yardımcıları
def _seri_yukle(tm: TaMotor, gun: str, son_an: str | None = None, gorulen: set | None = None) -> None:
    """seri + seri_hacim anlıklarını (son_an dahil) motora ekler. gorulen: daha önce yüklenen dosya adları."""
    g = ANLIK / gun
    for p in sorted((g / "seri").glob("*.json")):
        if gorulen is not None and p.name in gorulen:
            continue
        an = f"{p.stem[:2]}:{p.stem[2:]}"
        if son_an and an > son_an:
            break
        seri = AL._oku(p)
        if seri is None:
            continue
        hacim = AL._oku(g / "seri_hacim" / p.name)
        if hacim is None and tm.snap:     # hacim dosyası yok: son bilinen hacim (eşik min TL'ye düşer)
            hacim = tm.snap[-1][1]
        tm.akis_ekle(AL.dk(an), seri, hacim or {})
        if gorulen is not None:
            gorulen.add(p.name)


def olay_yolu(gun: str) -> Path:
    return CIKTI / f"ta_olay_{gun}.jsonl"


def _jsonl_ekle(gun: str, kayitlar: list[dict], replay: bool = False) -> None:
    if not kayitlar:
        return
    try:
        with olay_yolu(gun).open("a", encoding="utf-8") as fh:
            for k in kayitlar:
                k = {**k, "kayit": k.get("kayit", "alarm"), "gun": gun}
                if replay:
                    k["replay"] = True
                fh.write(json.dumps(k, ensure_ascii=False, separators=(",", ":")) + "\n")
    except OSError:
        pass


def _jsonl_idler(gun: str) -> set[str]:
    try:
        return {json.loads(s).get("id") for s in olay_yolu(gun).read_text(encoding="utf-8").splitlines() if s.strip()}
    except (OSError, ValueError):
        return set()


def replay(gun: str, bolge: dict | None = None, kurallar: list[dict] | None = None, son: str | None = None) -> TaMotor:
    """Günü dakika dakika oynatır (son: bu an dahil değil). bolge None → ta_bolge.json (gün tutmazsa boş)."""
    tm = TaMotor(gun, kurallar)
    if bolge is None:
        bolge = bolge_oku()
        if bolge and bolge.get("gun") != gun:
            bolge = None
    tm.bolge_ayarla(bolge)
    _seri_yukle(tm, gun, son_an=AL.an_str(AL.dk(son) - 1) if son else None)
    f = AL.fiyat_oku(gun)
    tm.ilerle((AL.dk(son) - 1) if son else SON + 10, f)
    return tm


# ---------------------------------------------------------------- canlı tur
_TM: TaMotor | None = None
_BILD: set[str] = set()
_GOR: set[str] = set()
_OLAY_YAZILDI = 0


def _durum_yukle(gun: str) -> set[str]:
    d = AL._oku(CIKTI / "ta_durum.json")
    return set(d.get("bildirilen", [])) if d and d.get("gun") == gun else set()


def gun_alarmlari() -> list[dict]:
    """Bugünün tüm TA alarmları (akd30_alarm alarmlar.json'a katmak için)."""
    return list(_TM.alarmlar) if _TM else []


def tur(an: str, gun: str | None = None) -> tuple[list[dict], str]:
    """Canlı döngü her turda çağırır. Döner: (yeni alarmlar [daha önce bildirilmemiş], tek satır durum). Hata sessiz."""
    global _TM, _BILD, _GOR, _OLAY_YAZILDI
    t0 = time.perf_counter()
    try:
        gun = gun or dt.date.today().isoformat()
        bd = bolge_oku()
        if bd and bd.get("gun") != gun:
            bd = None
        if _TM is None or _TM.gun != gun:   # ilk tur / gün değişti: geçmişi sessizce kur, tekrar bildirme
            _BILD, _GOR = _durum_yukle(gun), set()
            _TM = TaMotor(gun)
            _TM.bolge_ayarla(bd)
            _seri_yukle(_TM, gun, son_an=AL.an_str(AL.dk(an) - 1), gorulen=_GOR)
            _TM.ilerle(AL.dk(an) - 1, AL.fiyat_oku(gun))
            var = _jsonl_idler(gun)
            _jsonl_ekle(gun, [o for o in _TM.olaylar if o["id"] not in var], replay=True)
            _jsonl_ekle(gun, [a for a in _TM.alarmlar if a["id"] not in var], replay=True)
            _OLAY_YAZILDI = len(_TM.olaylar)
            _BILD |= {a["id"] for a in _TM.alarmlar}
        elif bd is not _TM_bolge():
            _TM.bolge_ayarla(bd)
        _seri_yukle(_TM, gun, son_an=an, gorulen=_GOR)
        yeni = _TM.ilerle(AL.dk(an), AL.fiyat_oku(gun))
        taze = [a for a in yeni if a["id"] not in _BILD]
        _BILD |= {a["id"] for a in taze}
        _jsonl_ekle(gun, _TM.olaylar[_OLAY_YAZILDI:])
        _OLAY_YAZILDI = len(_TM.olaylar)
        _jsonl_ekle(gun, taze)
        CIKTI.mkdir(parents=True, exist_ok=True)
        (CIKTI / "ta_durum.json").write_text(json.dumps(
            {"gun": gun, "an": an, "bolge_uretim": _TM.uretim, "bildirilen": sorted(_BILD), "alarm": len(_TM.alarmlar),
             "olay": len(_TM.olaylar)}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        nb = sum(len((v or {}).get("bolgeler") or []) for v in _TM.hisseler.values())
        sure = time.perf_counter() - t0
        return taze, (f"ta {len(taze)} yeni / gün {len(_TM.alarmlar)} | bölge {nb}" if nb else "ta bölge yok") + (
            f" | {sure:.1f} sn" if sure >= 1 else "")
    except Exception as e:  # noqa: BLE001
        try:
            AL._logla([f"{gun} {an} ta hata {type(e).__name__}: {str(e)[:150]}"])
        except Exception:  # noqa: BLE001
            pass
        return [], f"ta hata {type(e).__name__}"


def _TM_bolge():
    """Motorun şu an kullandığı bölge sözlüğünün kaynağı (aynı nesne ise yeniden ayarlanmaz)."""
    return _BF["d"] if _TM is not None and _TM.hisseler is (_BF["d"] or {}).get("hisseler") else object()


# ---------------------------------------------------------------- test bölgesi (günlük pivotlardan; GERÇEK BÖLGE DEĞİL)
def sahte_bolge(gun: str) -> dict:
    """akd30_seviye günlük pivotlarından (gun ÖNCESİ veriyle, ileri bakış yok) Şema 1'e uygun test dosyası."""
    import pandas as pd
    import akd30_seviye as SV
    df = pd.read_csv(SV.CSV, usecols=["tarih", "hisse", "yuksek", "dusuk", "kapanis"])
    df = df[(df["tarih"] < gun) & df["hisse"].isin(AL.akd30_anlik.BIST30)].sort_values(["hisse", "tarih"])
    out = {}
    for i, (h, g) in enumerate(df.groupby("hisse")):
        g = g.tail(SV.PENCERE + 1)
        if len(g) < 20:
            continue
        hi, lo, cl = g["yuksek"].astype(float), g["dusuk"].astype(float), g["kapanis"].astype(float)
        tr = pd.concat([hi - lo, (hi - cl.shift()).abs(), (lo - cl.shift()).abs()], axis=1).max(axis=1)
        atr = float(tr.tail(14).mean())
        c0 = float(cl.iloc[-1])
        sev = SV.seviyeler(g)
        ust = sorted(v for v in sev["d"] if c0 < v <= c0 * 1.06)[:2]
        alt = sorted((v for v in sev["s"] if c0 * 0.94 <= v < c0), reverse=True)[:2]
        r = lambda x: round(x, 2)  # noqa: E731
        bl = []
        for j, v in enumerate(alt):
            z = {"id": f"{h}-1D-{'talep' if j == 0 else 'destek'}-{v:.2f}", "tur": "talep" if j == 0 else "destek",
                 "yon": "long", "tf": "1D", "lo": r(v - 0.10 * atr), "hi": r(v + 0.15 * atr), "guc": 3 - j,
                 "kaynak": "sahte-pivot", "gecersiz": r(v - 0.30 * atr), "hedef": [r(x) for x in ust[:1]] or [r(c0 + atr)],
                 "tazelendi": "09:40"}
            bl.append(z)
            if j == 0 and i % 3 == 0:
                bl.append({**z, "id": f"{h}-15m-setup-{v:.2f}", "tur": "setup_giris", "tf": "15m", "guc": 3,
                           "setup": {"saat": "09:40", "kurgu": "pivot desteğinden long (sahte)", "giris": r(v),
                                     "stop": z["gecersiz"], "hedef1": z["hedef"][0], "hedef2": None, "kosul": "5m kapanış"}})
        for j, v in enumerate(ust):
            bl.append({"id": f"{h}-1D-{'arz' if j == 0 else 'direnc'}-{v:.2f}", "tur": "arz" if j == 0 else "direnc",
                       "yon": "short", "tf": "1D", "lo": r(v - 0.15 * atr), "hi": r(v + 0.10 * atr), "guc": 3 - j,
                       "kaynak": "sahte-pivot", "gecersiz": r(v + 0.30 * atr),
                       "hedef": [r(x) for x in alt[:1]] or [r(c0 - atr)], "tazelendi": "09:40"})
        h1, l1 = float(hi.iloc[-1]), float(lo.iloc[-1])
        bl.append({"id": f"{h}-1H-pdl-{l1:.2f}", "tur": "likidite_alt", "yon": "long", "tf": "1H", "lo": r(l1), "hi": r(l1),
                   "guc": 2, "kaynak": "sahte-pivot", "not": "dünkü dip", "hedef": [r(c0)], "tazelendi": "09:40"})
        bl.append({"id": f"{h}-1H-pdh-{h1:.2f}", "tur": "likidite_ust", "yon": "short", "tf": "1H", "lo": r(h1), "hi": r(h1),
                   "guc": 2, "kaynak": "sahte-pivot", "not": "dünkü tepe", "hedef": [r(c0)], "tazelendi": "09:40"})
        h5, l5 = float(hi.tail(5).max()), float(lo.tail(5).min())
        bl.append({"id": f"{h}-1H-rust-{h5:.2f}", "tur": "range_ust", "yon": "short", "tf": "1H", "lo": r(h5 - 0.05 * atr),
                   "hi": r(h5), "guc": 2, "kaynak": "sahte-pivot", "hedef": [r((h5 + l5) / 2)], "tazelendi": "09:40"})
        bl.append({"id": f"{h}-1H-ralt-{l5:.2f}", "tur": "range_alt", "yon": "long", "tf": "1H", "lo": r(l5),
                   "hi": r(l5 + 0.05 * atr), "guc": 2, "kaynak": "sahte-pivot", "hedef": [r((h5 + l5) / 2)], "tazelendi": "09:40"})
        out[h] = {"fiyat": c0, "atr": {"1D": r(atr), "1H": r(atr * 0.30), "15m": r(atr * 0.15), "5m": r(atr * 0.09)},
                  "trend": {}, "bolgeler": bl}
    return {"gun": gun, "uretim": "09:40:00", "surum": 1, "sahte": True, "hisseler": out}


# ---------------------------------------------------------------- komut satırı
def _ozet(tm: TaMotor) -> str:
    say: dict = {}
    for a in tm.alarmlar:
        say[a["ta"]["kural"]] = say.get(a["ta"]["kural"], 0) + 1
    ol: dict = {}
    for o in tm.olaylar:
        ol[o["olay"]] = ol.get(o["olay"], 0) + 1
    hs: dict = {}
    for a in tm.alarmlar:
        if a["tip"] == "ta_akd":
            hs[a["hisse"]] = hs.get(a["hisse"], 0) + 1
    return (f"{tm.gun}: alarm {len(tm.alarmlar)} (ta_akd {sum(a['tip'] == 'ta_akd' for a in tm.alarmlar)}, "
            f"ta {sum(a['tip'] == 'ta' for a in tm.alarmlar)}) | " + " ".join(f"{k}={v}" for k, v in sorted(say.items()))
            + " | olay " + " ".join(f"{k}={v}" for k, v in sorted(ol.items()))
            + f" | hisse başı ta_akd en çok {max(hs.values(), default=0)}")


if __name__ == "__main__":
    arg = sys.argv[1:]
    if "--sahte-bolge" in arg:
        gun = arg[arg.index("--sahte-bolge") + 1]
        d = sahte_bolge(gun)
        yol = Path(arg[arg.index("--cikti") + 1]) if "--cikti" in arg else Path(f"ta_bolge_sahte_{gun}.json")
        yol.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"{yol}: {len(d['hisseler'])} hisse, {sum(len(v['bolgeler']) for v in d['hisseler'].values())} bölge")
    elif "--replay" in arg:
        gun = arg[arg.index("--replay") + 1]
        bd = json.loads(Path(arg[arg.index("--bolge") + 1]).read_text(encoding="utf-8")) if "--bolge" in arg else None
        t0 = time.perf_counter()
        tm = replay(gun, bolge=bd)
        print(_ozet(tm) + f" | {time.perf_counter() - t0:.1f} sn")
        for a in tm.alarmlar:
            print(f"{a['an']} [{a['onem'][0]}] {a['ta']['kural']:<3} {a['mesaj']}")
        if "--olay" in arg:
            for o in tm.olaylar:
                print(f"  {o['an']} {o['hisse']:<6} {o['olay']:<18} {o['bolge_id']} {o['yon']} {fy(o['fiyat'])}")
        if "--yaz" in arg:
            _jsonl_ekle(gun, tm.olaylar + tm.alarmlar, replay=True)
