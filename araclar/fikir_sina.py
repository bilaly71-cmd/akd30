"""fikir_sina: ortak ölçüm çerçevesi (4x15 A15, 23.12.2026). Yeni fikir = fikirler/<ID>.py içinde TEK koşul fonksiyonu; gerisi buradan gelir.

  python fikir_sina.py yeni <ID>          boş fikir dosyası açar
  python fikir_sina.py denetle <ID>       eski dersler, gelecek sızıntısı sınaması, örnek sayımı, görülebilen en küçük kenar. SONUÇ OKUMAZ
  python fikir_sina.py muhurle <ID>       denetim temizse ön kaydı yazar ve mühürler (kaynak kodu ve özeti içinde)
  python fikir_sina.py kos <ID>           tek koşu: üç dönem, etiket karıştırma, akışın katkısı, otopsi, hüküm, rapor, defter satırı
  python fikir_sina.py kart <ID> [--aday] ileri test kartı mühürler; geçmişin hiçbir günü sayılmaz
  python fikir_sina.py ileri              açık kartların sayımı; getiri yalnız plan bakışında hesaplanır
  python fikir_sina.py kalibre            çerçevenin kendi sınavı: boş fikirlerin kaçı geçiyor, ne boyda kenar görülüyor

Zaman: koşul D kapanışında (akşam AKD'si dahil) bilinenle kurulur → giriş D+1 açılış, çıkış D+N kapanış.
Ölçü: aynı pencerede eşit ağırlıklı evrene göre fark; işlemde (yon 1) 10 bp maliyet, kaçınmada (yon -1, "alma") maliyet yok.
İki fikir türü: evet/hayır tablosu (eşik; ekrana böyle iner) ya da PUAN tablosu (52 hissenin sırası; üst yarı artı, alt yarı eksi ağırlık).
Puan aynı veride eşikten ~3 kat fazla veri değerinde güç verir (23.12 kalibrasyonu, KALIBRE.md): "bilgi var mı" önce puanla, "nasıl kullanılır" sonra eşikle.
Hesap birlesik_sinama'dadır (23.12 sınamasıyla aynı); burada yalnız düzen vardır. Canlı zincir bunu import etmez.
Geri alma: bu dosyayı ve fikirler/ klasörünü sil; başka hiçbir şey buna bağlı değil."""
from __future__ import annotations

import ast
import datetime as dt
import hashlib
import importlib.util
import json
import math
import re
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import birlesik_sinama as B

KOK = Path(__file__).resolve().parents[1]
FIKIR = KOK / "fikirler"
NOT = Path("C:/dev/_notlar/akd30/fikirler")
BIN = Path("D:/dev/bin")
DONEM = {"kesif": ("ana", "2024-10-07", "2026-05-29"), "sinama1": ("ana", "2026-06-01", None),
         "sinama2": ("dis", "2026-09-15", None)}        # dış hisselerde AKD bu tarihe kadar yalnız 7 hisseydi: kıyas ortalaması anlamsız
DONEM_AD = {"kesif": "Keşif", "sinama1": "Sınama-1", "sinama2": "Dış hisseler"}
PLAN = (40, 80, 120, 160)
TOHUM = 2312
IZINLI = {"numpy", "pandas", "math", "__future__"}
YASAK = {"open", "exec", "eval", "__import__", "read_csv", "read_json", "read_pickle", "read_parquet", "read_excel", "load", "loadtxt", "fromfile", "genfromtxt"}
OZELLIK = ("rg1", "rg5", "rg20", "g1", "konum", "sik")
AKIS_OZ = ("m1", "b1", "b5", "k5")


class Hata(Exception):
    """Kullanım ya da kural hatası. SystemExit değil: akşam zinciri bir fikrin hatasında durmamalı."""


class Tablo(list):
    """Koşul tabloları + harfleri (T teknik, A akış, R piyasa, G yarınki giriş süzgeci)."""
    harf = "TAR"


# ------------------------------------------------------------------ veri
def _genis_net(ev: str, D, S, taze: bool) -> dict:
    """{kurum: gün×hisse net TL}; en çok işlem yapan 25 kurum (paketteki 5 kurumun üstüne)."""
    yol = B.ONB / f"net_{ev}.pkl"
    if yol.exists() and not taze:
        z = pd.read_pickle(yol)
        if len(z["D"]) == len(D) and list(z["S"]) == list(S):
            return z["net"]
    import sinyal_f4 as F
    if ev == "ana":
        akd, _ = F._akd()
    else:
        a, _ = F.KI.BG.yukle(); akd = B._akd_tl(a[a.hisse.isin(S)])
    akd = akd[akd.hisse.isin(S)]; ust = akd.groupby("kurum").islem_tl.sum().nlargest(25).index
    net = {k: akd[akd.kurum == k].groupby(["tarih", "hisse"]).net_tl.sum().unstack("hisse").reindex(index=D, columns=S).fillna(0.0) for k in ust}
    if not taze:
        pd.to_pickle({"D": D, "S": list(S), "net": net}, yol)
    return net


def paket(ev: str = "ana", son_gun: str | None = None) -> dict:
    p = dict(B.paket(ev, son_gun=son_gun)); p["net"] = {**_genis_net(ev, p["D"], p["S"], bool(son_gun)), **p["net"]}
    return p


class Veri:
    """Fikrin gördüğü her şey. Satır D = o günün kapanışında bilinen; bütün diziler gün×hisse (xu: gün)."""

    def __init__(self, p: dict):
        self.p, self.D, self.S = p, pd.DatetimeIndex(p["D"]), list(p["S"])
        self.t, self.a = B.teknik(p), B.akis(p)                      # hazır özellikler: birlesik_sinama.teknik / akis
        self.o, self.h, self.l, self.c = (p[k].values.astype(float) for k in "ohlc")
        self.ciro, self.xu, self.var, self._q = p["top"].values.astype(float), p["xu"].c.values.astype(float), self.a["var"] == 1, None

    def net(self, *kod) -> np.ndarray:
        """Kurumların o günkü net alımı (TL, toplam)."""
        eksik = [k for k in kod if k not in self.p["net"]]
        if eksik:
            raise Hata(f"kurum yok: {eksik}; olanlar: {' '.join(sorted(self.p['net']))}")
        return self._kar(sum(self.p["net"][k].values.astype(float) for k in kod))

    def pay(self, *kod, w: int = 1) -> np.ndarray:
        """Son w günün net alımı / son w günün işlem hacmi."""
        self.net(*kod); n = sum(self.p["net"][k].values.astype(float) for k in kod); ci = np.nan_to_num(self.ciro)
        ust, alt = (pd.DataFrame(x).rolling(w, min_periods=1).sum().values for x in (n, ci))
        return self._kar(np.where(self.var & (alt > 0), ust / np.where(alt > 0, alt, 1), np.nan))

    def _kar(self, X):
        return X if self._q is None else X[:, self._q]

    def karisik(self, q) -> "Veri":
        """Akış sütunları başka hisselere dağıtılır, fiyat yerinde kalır (akışın katkısının boş dağılımı)."""
        v = object.__new__(Veri); v.__dict__.update(self.__dict__); v._q = q
        v.a = {k: (x if k == "var" else x[:, q]) for k, x in self.a.items()}
        return v

    sira = staticmethod(B._sira)                                     # gün içi yüzdelik sıra (0-1)
    artik = staticmethod(B._artik)                                   # artik(y, [x1, x2]): y'nin o gün x'lerle açıklanmayan kısmı

    @staticmethod
    def gecik(X, n: int = 1) -> np.ndarray:
        return pd.DataFrame(X).shift(n).values

    @staticmethod
    def ort(X, w: int, en_az: int | None = None) -> np.ndarray:
        return pd.DataFrame(X).rolling(w, min_periods=en_az or w).mean().values

    @staticmethod
    def sap(X, w: int, en_az: int | None = None) -> np.ndarray:
        return pd.DataFrame(X).rolling(w, min_periods=en_az or w).std().values


# ------------------------------------------------------------------ fikir dosyası
SABLON = '''"""{id}: <tek cümle soru>"""
import numpy as np

FIKIR = {{
    "id": "{id}",
    "ad": "<kısa ad>",
    "konu": "<defterde aranacak kelimeler>",
    "yon": 1,                      # 1 al · -1 alma (kaçın)
    "N": 5,                        # kaç gün: giriş D+1 açılış, çıkış D+N kapanış (1-10)
    "mekanizma": "<neden çalışsın>",
    "itiraz": "<en güçlü karşı görüş>",
}}


# İsteğe bağlı giriş süzgeci: bosluk = yarınki açılış / bugünkü kapanış − 1. Ör. "dünkü kapanıştan pahalıysa alma":
# def giris(bosluk): return bosluk <= 0


def kosul(v):
    """v: araclar/fikir_sina.py Veri. Döner: T | (T, A) | (T, A, R) bool (T teknik, A akış, R piyasa koşulu)
    ya da tek ondalık tablo = PUAN (yüksek puan = yon 1'de iyi). "Bu bilgi hisseleri sıralıyor mu?" sorusunda puan kullan."""
    T = v.t["rg5"] <= -0.05
    A = v.pay("MLB", w=5) >= 0.02
    R = v.t["xu_ma50"]
    return T, A, R
'''


def fikir_yukle(ad: str, klasor: Path | None = None) -> dict:
    yol = (klasor or FIKIR) / f"{ad}.py"
    if not yol.exists():
        raise Hata(f"fikir dosyası yok: {yol}")
    ham = yol.read_bytes(); metin = ham.decode("utf-8"); hatalar = kaynak_denetle(metin)
    if hatalar:
        raise Hata("fikir dosyası reddedildi: " + "; ".join(hatalar))
    sp = importlib.util.spec_from_file_location(f"fikir_{re.sub(chr(92) + 'W', '_', ad)}", yol); m = importlib.util.module_from_spec(sp); sp.loader.exec_module(m)
    f = dict(m.FIKIR); f.update(kosul=m.kosul, giris=getattr(m, "giris", None), yol=yol, metin=metin, soru=(m.__doc__ or "").strip(), sha=hashlib.sha256(metin.replace("\r\n", "\n").encode()).hexdigest())
    eksik = [k for k in ("id", "ad", "konu", "yon", "N", "mekanizma", "itiraz") if not f.get(k) or "<" in str(f[k])]
    if eksik or not f["soru"] or "<" in f["soru"]:
        raise Hata(f"doldurulmamış alan: {eksik or ['soru (dosyanın ilk satırı)']}")
    if f["id"] != ad or f["yon"] not in (1, -1) or f["N"] not in range(1, 11):
        raise Hata("id dosya adıyla aynı, yon 1/-1, N 1-10 olmalı")
    f["mal"] = float(f.get("maliyet_bp", 10 if f["yon"] > 0 else 0)) / 1e4
    return f


def kaynak_denetle(metin: str) -> list[str]:
    """Fikir dışarıdan veri okuyamaz: okursa gelecek sızıntısı sınaması onu göremez."""
    out = []
    for n in ast.walk(ast.parse(metin)):
        if isinstance(n, (ast.Import, ast.ImportFrom)):
            ad = [a.name for a in n.names] if isinstance(n, ast.Import) else [n.module or ""]
            out += [f"satır {n.lineno}: import {a}" for a in ad if a.split(".")[0] not in IZINLI]
        elif isinstance(n, ast.Call):
            ad = n.func.id if isinstance(n.func, ast.Name) else n.func.attr if isinstance(n.func, ast.Attribute) else ""
            if ad in YASAK:
                out.append(f"satır {n.lineno}: {ad}()")
    return out


def maskeler(kosul, v: Veri) -> list[np.ndarray]:
    x = kosul(v); x = list(x) if isinstance(x, tuple) else [x]
    if not 1 <= len(x) <= 3:
        raise Hata("koşul 1-3 tablo dönmeli")
    out = []
    for i, m in enumerate(x):
        m = np.asarray(m)
        if m.dtype != bool:
            raise Hata(f"{'TAR'[i]} tablosu bool değil ({m.dtype}); boş değer 'doğru' sayılmasın diye karşılaştırma dönmeli")
        m = np.broadcast_to(m[:, None] if m.ndim == 1 else m, v.c.shape)
        out.append(m & v.var & np.isfinite(v.c) if i < 2 else m)
    return out


def oku(kosul, v: Veri) -> list[np.ndarray]:
    """Eşik fikrinde maskeler; puan fikrinde tek ondalık tablo (verisi olmayan hücre boş)."""
    x = kosul(v)
    if isinstance(x, np.ndarray) and x.dtype != bool and np.issubdtype(x.dtype, np.floating):
        if x.shape != v.c.shape: raise Hata("puan tablosu gün×hisse olmalı")
        return [np.where(v.var & np.isfinite(v.c) & np.isfinite(x), x, np.nan)]
    return maskeler(lambda _: x, v)


def tablo(f: dict, v: Veri) -> list[np.ndarray]:
    """Fikrin bütün tabloları. Giriş süzgeci yarının yalnız AÇILIŞINI görür (limit emir), kapanışını değil; son günde açılış bilinmediği için kapalıdır."""
    M = oku(f["kosul"], v)
    if not f.get("giris"):
        return M
    if puan_mi(M): raise Hata("puan fikrinde giriş süzgeci olmaz")
    b = np.vstack([v.o[1:] / v.c[:-1] - 1, np.full((1, v.c.shape[1]), np.nan)]); g = np.asarray(f["giris"](b)); L = Tablo(list(M) + [g & np.isfinite(b)]); L.harf = "TAR"[:len(M)] + "G"
    return L


def puan_mi(M: list[np.ndarray]) -> bool:
    return M[0].dtype != bool


def basamaklar(M: list[np.ndarray]) -> dict[str, np.ndarray]:
    out, b = {}, None
    for h, m in zip(getattr(M, "harf", "TAR"), M):
        b = m if b is None else b & m; out[h if not out else list(out)[-1] + h] = b
    return out


# ------------------------------------------------------------------ gelecek sızıntısı
def boz(p: dict, g: int, tarz: str, tohum: int = 7) -> dict:
    """g. günden sonrası: 'kes' hiç yok · 'gurultu' anlamsız sayılar. ≤ g satırları aynen."""
    r = np.random.default_rng(tohum + g); q = dict(p); D = pd.DatetimeIndex(p["D"])
    if tarz == "kes":
        for k in ("o", "h", "l", "c", "top", "xu"): q[k] = p[k].iloc[:g + 1]
        q["D"] = D[:g + 1]; q["net"] = {k: x.iloc[:g + 1] for k, x in p["net"].items()}
        if "xu_tam" in p: q["xu_tam"] = p["xu_tam"][p["xu_tam"].index <= D[g]]
        return q
    def oyna(x, alt, ust):
        y = x.astype(float).copy(); n = len(y) - g - 1; y.iloc[g + 1:] = y.iloc[g + 1:].values * r.uniform(alt, ust, (n, y.shape[1])); return y
    for k in ("o", "h", "l", "c", "top"): q[k] = oyna(p[k], .3, 3)
    q["net"] = {k: oyna(x, -5, 5) for k, x in p["net"].items()}; q["xu"] = oyna(p["xu"], .5, 2)
    if "xu_tam" in p:
        y = p["xu_tam"].astype(float).copy(); m = y.index > D[g]; y.loc[m] = y.loc[m].values * r.uniform(.5, 2, (int(m.sum()), y.shape[1])); q["xu_tam"] = y
    return q


def sizinti(kosul, p: dict, kesim=(.45, .7, .92)) -> list[str]:
    """Boş liste = koşul geleceği kullanmıyor. Her kesimde ≤ g satırlarının kararı birebir aynı kalmalı."""
    ref, out = oku(kosul, Veri(p)), []
    for oran in kesim:
        g = int(len(p["D"]) * oran)
        for tarz in ("kes", "gurultu"):
            m = oku(kosul, Veri(boz(p, g, tarz)))
            for h, x, y in zip("TAR" if not puan_mi(ref) else ("puan",), ref, m):
                n = int((~np.isclose(x[:g + 1], y[:g + 1], rtol=1e-7, atol=1e-10, equal_nan=True) if x.dtype != bool else x[:g + 1] != y[:g + 1]).sum())
                if n:
                    out.append(f"{h} tablosunda {n} karar {pd.Timestamp(p['D'][g]).date()} sonrası değişince değişti ({tarz})")
    return out


# ------------------------------------------------------------------ ölçüm
def donem_sinir(D, bas: str, son: str | None, N: int) -> tuple[int, int]:
    """[d0, d1) sinyal günleri; çıkışı dönem içinde kalan (keşif) ya da bilinen (sonrası)."""
    d0, d1 = B.donem_ix(D, pd.Timestamp(bas), pd.Timestamp(son) if son else D[-1])
    return d0, max(d0, d1 - N) if son else min(d1, len(D) - N)


def tasima(M: list, yon: int, N: int, b: str | None = None, ilk: int = 0) -> tuple[np.ndarray, np.ndarray, int]:
    """(gün brütü, gün×hisse ağırlık, olay sayısı). Eşik: açık pencere varken yeni sinyal yok. Puan: her gün bir dilim, ağırlıkların mutlak toplamı 1."""
    if puan_mi(M):
        r = B._sira(M[0]).copy(); r[:ilk] = np.nan; gec = np.isfinite(r).sum(1) >= 20; w = np.nan_to_num(r - np.nanmean(np.where(gec[:, None], r, 0.0), 1, keepdims=True)); w[~gec] = 0.0
        t = np.abs(w).sum(1, keepdims=True); return gec.astype(float), yon * w / np.where(t > 0, t, 1), int(gec.sum())
    bas = basamaklar(M); m = bas[b or list(bas)[-1]].copy(); m[:ilk] = False; E = B.olay_sec(m, N)
    return E.sum(1).astype(float), E.astype(float) * yon, int(E.sum())


def mde(br, W, G, N: int, d0: int, d1: int, siralar) -> float | None:
    """Bu örnek sayısıyla (%80 güç, tek yön %5 ≈ 2,5 standart hata) görülebilen en küçük kenar, bp. Yalnız KARIŞTIRILMIŞ etiketle: sonuç okunmaz."""
    hz = B.takvim_hazirla(br, W, N, d0, d1); ro, rc = np.nan_to_num(G["ro"])[hz[3]], np.nan_to_num(G["rc"])[hz[3]]; sh = []
    for q in siralar:
        g, t, n = B.takvim_t(hz, ro, rc, N, q, 0.0)
        if np.isfinite(t) and t: sh.append(abs(g / t))
    return round(2.5 * float(np.median(sh)) * N, 1) if sh else None


def olc_puan(G: dict, M: list, yon: int, N: int, d0: int, d1: int, mal: float, siralar=()) -> dict:
    """n = örtüşmeyen pencere sayısı. dilim: puanı en düşükten en yükseğe beş dilimin ortalama evren farkı (bp, maliyetsiz)."""
    br, W, _ = tasima(M, yon, N); fz = G[f"fz{N}"]; g, t, gun, pt = B.takvim(br, W, G, N, d0, d1, siralar, mal); gn = (br > 0) & (np.arange(len(br)) >= d0) & (np.arange(len(br)) < d1); x = (W * np.nan_to_num(fz)).sum(1)[gn] - mal
    r = B._sira(M[0])[gn]; dl = np.clip(np.ceil(np.nan_to_num(r, nan=0.0) * 5), 0, 5); f = fz[gn]
    z = {"n": int(gn.sum()) // N, "gun": int(gn.sum()), "net_bp": round(float(x.mean()) * 1e4, 1) if len(x) else 0.0, "isabet": round(float((x > 0).mean()) * 100, 1) if len(x) else None,
         "dilim": [round(float(np.nanmean(f[dl == i])) * 1e4, 1) if (dl == i).any() else None for i in range(1, 6)], "tk_bp": round(g, 2) if np.isfinite(g) else None, "tk_t": round(t, 2) if np.isfinite(t) else None, "tk_gun": gun}
    if len(pt): z["p"] = round(float((1 + (np.nan_to_num(pt, nan=-9) >= t).sum()) / (len(pt) + 1)), 4)
    return {"PUAN": z}


def olc(v: Veri, G: dict, M: list, yon: int, N: int, d0: int, d1: int, mal: float, siralar=()) -> dict:
    if puan_mi(M): return olc_puan(G, M, yon, N, d0, d1, mal, siralar)
    out = {}; bas = basamaklar(M)
    for b, m in bas.items():
        E = B.olay_sec(m, N); son = b == list(bas)[-1]
        z = B.olay_ozet(E, yon, G, N, d0, d1, None, v.S, mal); g, t, gun, pt = B.takvim(E.sum(1).astype(float), E.astype(float) * yon, G, N, d0, d1, siralar if son else (), mal)
        if abs(t) > 100: t = np.nan                                     # bütün hisseleri seçen basamak: fark hep 0, t anlamsız
        z.update(tk_bp=round(g, 2) if np.isfinite(g) else None, tk_t=round(t, 2) if np.isfinite(t) else None, tk_gun=gun)
        if son and len(pt):
            z["p"] = round(float((1 + (np.nan_to_num(pt, nan=-9) >= t).sum()) / (len(pt) + 1)), 4)
        out[b] = z
    return out


def _fark(M, G, yon, N, d0, d1) -> float:
    m = []
    for X in (M[0] & M[1], M[0] & ~M[1]):
        E = B.olay_sec(X, N); E[:d0] = False; E[d1:] = False; x = yon * G[f"fz{N}"][E]; x = x[np.isfinite(x)]; m.append(x.mean() if len(x) >= 10 else np.nan)
    return (m[0] - m[1]) * 1e4


def katki(f: dict, v: Veri, G: dict, d0: int, d1: int, kez: int, rng) -> dict | None:
    """Akış koşulu tekniğe ne katıyor: ort(T∧A) − ort(T∧¬A); boş dağılım = akış başka hisselere dağıtılır."""
    M = oku(f["kosul"], v)                    # giriş süzgeci katkı sorusunun dışında
    if puan_mi(M) or len(M) < 2:
        return None
    g = _fark(M, G, f["yon"], f["N"], d0, d1)
    if not np.isfinite(g):
        return None
    bos = np.array([_fark(maskeler(f["kosul"], v.karisik(rng.permutation(len(v.S)))), G, f["yon"], f["N"], d0, d1) for _ in range(kez)])
    return {"bp": round(g, 1), "p": round(float((1 + (bos >= g).sum()) / (kez + 1)), 4)}


def otopsi(v: Veri, G: dict, E: np.ndarray, yon: int, N: int, d0: int, d1: int, mal: float) -> dict:
    """Kazanan ile kaybedeni girişte ne ayırıyor, lehte/aleyhte ne kadar gitmişler, kazanç kime bağlı."""
    E = E.copy(); E[:d0] = False; E[d1:] = False; d, h = np.where(E); x = yon * G[f"fz{N}"][d, h] - mal; ok = np.isfinite(x); d, h, x = d[ok], h[ok], x[ok]
    if len(x) < 10:
        return {}
    kz = x > 0; up, dn = (G[f"up{N}"], G[f"dn{N}"]) if yon > 0 else (G[f"dn{N}"], G[f"up{N}"]); bp = lambda a: round(float(np.nanmean(a)) * 1e4) if len(a) else None
    s = pd.Series(x).groupby(np.array(v.S)[h]).sum().sort_values(ascending=False); ay = pd.Series(x).groupby(np.array(v.D[d].strftime("%Y-%m"))).mean()
    r = {"n": int(len(x)), "kazanan": int(kz.sum()), "mfe": [bp(up[d, h][kz]), bp(up[d, h][~kz])], "mae": [bp(dn[d, h][kz]), bp(dn[d, h][~kz])],
         "ilk3_hissesiz_bp": bp(x[~np.isin(np.array(v.S)[h], list(s.index[:3]))]), "arti_hisse": f"{int((s > 0).sum())}/{len(s)}", "arti_ay": f"{int((ay > 0).sum())}/{len(ay)}", "fark": {}}
    for k, X in {**{k: v.t[k] for k in OZELLIK}, **{k: v.a[k] for k in AKIS_OZ}}.items():
        q = X[d, h]; a, b, sd = q[kz], q[~kz], np.nanstd(q)
        if np.isfinite(sd) and sd > 0 and min(len(a), len(b)) >= 10:
            r["fark"][k] = [round(float((np.nanmean(a) - np.nanmean(b)) / sd), 2), round(float(np.nanmedian(a)), 3), round(float(np.nanmedian(b)), 3)]
    return r


def otopsi_puan(v: Veri, G: dict, M: list, yon: int, N: int, d0: int, d1: int, mal: float) -> dict:
    """Puan fikrinde kaybeden = günler: hangi piyasa halinde sıralama ters çalışıyor, kazanç kaç hisseye bağlı."""
    br, W, _ = tasima(M, yon, N); m = (br > 0) & (np.arange(len(br)) >= d0) & (np.arange(len(br)) < d1); K = W * np.nan_to_num(G[f"fz{N}"]); x = K.sum(1) - mal; bp = lambda q: round(float(x[m & q].mean()) * 1e4, 1) if (m & q).sum() >= 10 else None
    if m.sum() < 30: return {}
    hs = K[m].sum(0); s = np.argsort(-hs); ay = pd.Series(x[m]).groupby(np.array(v.D[m].strftime("%Y-%m"))).mean(); r = v.gecik(v.xu[:, None])[:, 0]; ust = np.delete(K[m], s[:3], 1).sum(1) - mal
    return {"n": int(m.sum()), "kazanan": int((x[m] > 0).sum()), "hal": {"endeks 50 günlük üstü": bp(v.t["xu_ma50"]), "altı": bp(v.t["xu_alt50"]), "oynak": bp(v.t["oynak"]), "sakin": bp(~v.t["oynak"]), "endeks o gün artı": bp(v.xu > r), "eksi": bp(v.xu < r)},
            "ilk3_hissesiz_bp": round(float(ust.mean()) * 1e4, 1), "arti_hisse": f"{int((hs > 0).sum())}/{len(hs)}", "arti_ay": f"{int((ay > 0).sum())}/{len(ay)}"}


def kosu(f: dict, V: dict, perm: int = 1000, katki_perm: int = 300) -> dict:
    """V: {'ana': Veri, 'dis': Veri|None}. Hiçbir dosyaya yazmaz."""
    r = {"donem": {}, "katki": {}, "otopsi": {}}; N, yon, mal = f["N"], f["yon"], f["mal"]
    for ad, (ev, bas, son) in DONEM.items():
        v = V.get(ev)
        if v is None:
            continue
        rng = np.random.default_rng(TOHUM); G = B.getiri(v.p, v.a["var"], (N,)); M = tablo(f, v); d0, d1 = donem_sinir(v.D, bas, son, N)
        siralar = [rng.permutation(len(v.S)) for _ in range(perm)]; r["donem"][ad] = olc(v, G, M, yon, N, d0, d1, mal, siralar); b = list(r["donem"][ad])[-1]
        br, W, _ = tasima(M, yon, N); r["donem"][ad][b]["mde_bp"] = mde(br, W, G, N, d0, d1, siralar[:20]) if siralar else None
        if ad != "sinama2":
            r["otopsi"][ad] = otopsi_puan(v, G, M, yon, N, d0, d1, mal) if puan_mi(M) else otopsi(v, G, W != 0, yon, N, d0, d1, mal); r["katki"][ad] = katki(f, v, G, d0, d1, katki_perm, rng) if katki_perm else None
    r["bas"] = b; s2 = r["donem"].get("sinama2", {b: {}})
    r["birlikte"] = B.birlestir(r["donem"]["sinama1"][b], s2[b]); r["hukum"] = B.hukum(r["donem"]["kesif"], r["donem"]["sinama1"], r["birlikte"], b)
    return r


# ------------------------------------------------------------------ yazı
def tr(x, n: int = 0) -> str:
    return "·" if x is None or not np.isfinite(x) else f"{x:+.{n}f}".replace(".", ",").replace("-", "−")


def yorum(f: dict, r: dict) -> dict:
    """Defterin istediği cümleler, yalnız ölçülen sayılardan. Elle yazılan ek --not ile gelir."""
    b = r["bas"]; k, s = r["donem"]["kesif"][b], r["donem"]["sinama1"][b]; ok, os_ = r["otopsi"].get("kesif") or {}, r["otopsi"].get("sinama1") or {}; kok, iyi, ned = [], [], []
    kn, sn = k.get("net_bp"), s.get("net_bp")
    if min(k.get("n", 0), s.get("n", 0) * 3) < 30: kok.append("K11"); ned.append(f"örnek az (keşif {k.get('n', 0)}, sınama {s.get('n', 0)})")
    if kn is not None and sn is not None and kn * sn < 0: kok.append("K4"); ned.append(f"dönem değişince işaret döndü ({tr(kn)} → {tr(sn)} bp)")
    if f["mal"] and kn is not None and kn <= 0 < kn + f["mal"] * 1e4: kok.append("K5"); ned.append("brüt kazancı maliyet yedi")
    if k.get("p") is not None and k["p"] > .05: kok.append("K6"); ned.append(f"hisse etiketleri karıştırılınca bu sonuç %{100 * k['p']:.0f} sıklıkta kendiliğinden çıkıyor")
    ka = r["katki"].get("kesif")
    if ka: ned.append(f"akış koşulunun katkısı keşifte {tr(ka['bp'])} bp (p {'< 0,01' if ka['p'] < .01 else f"{ka['p']:.2f}".replace('.', ',')})")
    if r["hukum"] == "ILERI_TEST": iyi.append("B7" if ka and ka["p"] <= .05 else "B3")
    if b == "PUAN":
        q = [h for h in (ok.get("hal") or {}) if ok["hal"][h] is not None and (os_.get("hal") or {}).get(h) is not None]; q.sort(key=lambda h: ok["hal"][h] + os_["hal"][h])
        dl = r["donem"]["kesif"][b]["dilim"]; ned.append("beş dilim (düşük puandan yükseğe) " + " / ".join(tr(x) for x in dl) + " bp")
        kay = f"sıralama en çok '{q[0]}' halinde kaybediyor ({tr(ok['hal'][q[0]])} / {tr(os_['hal'][q[0]])} bp), en iyi '{q[-1]}' ({tr(ok['hal'][q[-1]])} / {tr(os_['hal'][q[-1]])})" if q else "gün sayısı az, ölçülmedi"
        return {"kok": kok or (["K6"] if not iyi else []), "iyi": iyi, "neden": f"{f['mekanizma'].rstrip('.')}: " + "; ".join(ned) + ".", "kaybeden": kay}
    ort = [x for x in ok.get("fark", {}) if x in os_.get("fark", {}) and ok["fark"][x][0] * os_["fark"][x][0] > 0]; ort.sort(key=lambda x: -min(abs(ok["fark"][x][0]), abs(os_["fark"][x][0])))
    ay = f"iki dönemde de ayıran en güçlü özellik {ort[0]} (fark {tr(ok['fark'][ort[0]][0], 2)} / {tr(os_['fark'][ort[0]][0], 2)} standart sapma)" if ort else "girişteki 10 özellikten hiçbiri iki dönemde aynı yönde ayırmıyor"
    kay = f"kaybeden lehte {ok['mfe'][1]}, aleyhte {ok['mae'][1]} bp gitti (kazanan {ok['mfe'][0]} / {ok['mae'][0]}); {ay}" if ok else "örnek 10'un altında, ölçülmedi"
    return {"kok": kok or (["K6"] if not iyi else []), "iyi": iyi, "neden": f"{f['mekanizma'].rstrip('.')}: " + ("; ".join(ned) if ned else "ölçülen kenar iki dönemde de artı") + ".", "kaybeden": kay}


def rapor(f: dict, r: dict, ek: str = "") -> str:
    b = r["bas"]; y = yorum(f, r); L = [f"# {f['id']} · {f['ad']}", f"**{f['soru']}**", "", f"Hüküm: **{r['hukum'].replace('ILERI_TEST', 'İLERİ KARTA ADAY').replace('BELIRSIZ', 'BELİRSİZ')}** · "
        f"{'al' if f['yon'] > 0 else 'alma (kaçın)'}, {f['N']} gün, maliyet {f['mal'] * 1e4:.0f} bp · kaynak sha {f['sha'][:12]}", "", "| Dönem | Koşul | Olay | Net bp | Kazanan % | t | p | Görülebilen en küçük kenar |", "|---|---|---|---|---|---|---|---|"]
    for ad, z in r["donem"].items():
        for bb, x in z.items():
            tt = x.get("tk_t"); tt = None if tt is not None and abs(tt) > 100 else tt      # 24.12: eski kayıtlarda bütün hisseleri seçen basamağın t'si (fark hep 0) dev sayı
            L.append(f"| {DONEM_AD[ad]} | {bb} | {x.get('n', 0)} | {tr(x.get('net_bp'))} | {x.get('isabet', '·')} | {tr(tt, 2)} | {x.get('p', '·')} | {x.get('mde_bp') or '·'} |")
    for ad, z in r["donem"].items():
        if "PUAN" in z: L.append(f"\n{DONEM_AD[ad]}, puanı en düşük beşte birden en yükseğe: " + " · ".join(tr(x) for x in z["PUAN"]["dilim"]) + " bp (evrene göre, maliyetsiz)")
    L += ["", "PUAN: 52 hissenin sırası, olay = örtüşmeyen pencere." if b == "PUAN" else "Koşul: T teknik, TA teknik + akış, TAR üstüne piyasa, G yarınki açılış süzgeci. t: takvim portföyü (örtüşen günler bir kez).", "", "## Otopsi", f"- Neden: {y['neden']}", f"- Kaybedenler: {y['kaybeden']}."]
    for ad, o in r["otopsi"].items():
        if o: L.append(f"- {DONEM_AD[ad]}: en iyi 3 hisse çıkınca {tr(o['ilk3_hissesiz_bp'])} bp; artı hisse {o['arti_hisse']}, artı ay {o['arti_ay']}.")
    L += [f"- İtiraz (koşudan önce yazıldı): {f['itiraz']}"] + ([f"- Not: {ek}"] if ek else [])
    return "\n".join(L + ["", "Eğitim amaçlıdır, yatırım tavsiyesi değildir.", ""])


def defter_satiri(f: dict, r: dict, ek: str = "", gun: str | None = None) -> dict:
    b, y = r["bas"], yorum(f, r); z = {a: d[b] for a, d in r["donem"].items()}; s = z["sinama1"]; m = z["kesif"].get("mde_bp")
    son = {"ILERI_TEST": "Geçmişte yeniden sınanmaz; yalnız mühürlü ileri kart hüküm verir."}.get(r["hukum"], "Bu tanım geçmişte yeniden denenmez; değişecek olan eşik değil mekanizma olmalı.") if r["hukum"] != "BELIRSIZ" else \
        f"Bu örnekle ancak {m} bp üstü kenar görülebilir; aynı tanım yalnız ileri kartla ya da benzer fikirlerle havuzda denenir."
    return {"proje": "akd30", "tarih": gun or dt.date.today().isoformat(), "kanit": "🟢", "id": f["id"], "kaynak": str(f["yol"]).replace("\\", "/"), "soru": f["soru"],
            "kurulum": f"fikir_sina çerçevesi, mühürlü ön kayıt, tek koşu; {'al' if f['yon'] > 0 else 'kaçın'}, {f['N']} gün, giriş D+1 açılış, maliyet {f['mal'] * 1e4:.0f} bp, evren fazlası, takvim portföyü t, etiket karıştırma.",
            "orneklem": {"n": sum(x.get("n", 0) for x in z.values()), "donem": "10.2024-12.2026", "piyasa": "BIST50", "tf": "1D"},
            "sonuc": {"ort_R": None, "kazanma": z["kesif"].get("isabet"), "holdout": f"keşif {tr(z['kesif'].get('net_bp'))} bp (t {tr(z['kesif'].get('tk_t'), 2)}), sınama {tr(s.get('net_bp'))} bp (t {tr(s.get('tk_t'), 2)})", "not": ek or f"görülebilen en küçük kenar {m} bp"},
            "hukum": r["hukum"].split(" ")[0], "basari_koku": y["iyi"], "basarisizlik_koku": y["kok"], "neden": y["neden"], "kaybedenler_neden": y["kaybeden"],
            "tekrar_riski": f["itiraz"], "hoca_oncesi": "C-AKD30-BIRLESIK-2312", "hoca_sonrasi": son}


# ------------------------------------------------------------------ komutlar
def _dis(*arg) -> str:
    r = subprocess.run([sys.executable, *map(str, arg)], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
    return (r.stdout + r.stderr).strip()


def on_kayit_yolu(ad: str) -> Path:
    return NOT / f"ON_KAYIT_{ad}.md"


def denetle(ad: str, V: dict | None = None) -> dict:
    f = fikir_yukle(ad); V = V or {"ana": Veri(paket("ana")), "dis": Veri(paket("dis"))}; r = {"f": f, "V": V, "sizinti": sizinti(f["kosul"], V["ana"].p), "say": {}}
    for d, (ev, bas, son) in DONEM.items():
        v = V[ev]; M = tablo(f, v); pn = puan_mi(M); d0, d1 = donem_sinir(v.D, bas, son, f["N"]); br, W, _ = tasima(M, f["yon"], f["N"]); G = B.getiri(v.p, v.a["var"], (f["N"],)); gun = int((br[d0:d1] > 0).sum())
        m = np.zeros(1) if pn else list(basamaklar(M).values())[-1][d0:d1].sum(1) / np.maximum(v.var[d0:d1].sum(1), 1); rng = np.random.default_rng(TOHUM); olay = gun // f["N"] if pn else int(br[d0:d1].sum())
        r["say"][d] = {"kosul": "PUAN" if pn else list(basamaklar(M))[-1], "olay": olay, "gun": gun, "hepsi_birden": round(float((m > .8).mean()), 2),
                       "mde_bp": mde(br, W, G, f["N"], d0, d1, [rng.permutation(len(v.S)) for _ in range(20)]) if olay >= 10 else None}
    r["engel"] = list(r["sizinti"]) + (["koşul hisse ayırt etmiyor (günlerin çoğunda hisselerin %80'i seçiliyor): bu ölçü piyasa zamanlamasını göremez"] if r["say"]["kesif"]["hepsi_birden"] > .3 else []) \
        + ([f"keşifte {r['say']['kesif']['olay']} olay (en az 30)"] if r["say"]["kesif"]["olay"] < 30 else [])
    return r


def aile_sayisi() -> int:
    """Ailede kaçıncı deneme: defterdeki akd30 satırları + tek satırda sayılan 16 birleşim/havuz + mühürlü ama deftere girmemiş kartlar."""
    yol = Path("C:/dev/_notlar/robot/backtest_dersleri/defter.jsonl"); L = [json.loads(s) for s in yol.read_text(encoding="utf-8").splitlines() if s.strip()]
    akd = {x["id"] for x in L if x.get("proje") == "akd30"}; kart = {p.stem for p in (KOK / "onkayit").glob("*.json") if p.stem.startswith("AKD30-")}
    return len(akd) + 16 + len([k for k in kart if k not in akd]) + 1


def cmd_yeni(ad):
    FIKIR.mkdir(exist_ok=True); y = FIKIR / f"{ad}.py"
    if y.exists(): raise Hata(f"var: {y}")
    y.write_text(SABLON.format(id=ad), encoding="utf-8", newline="\n"); print(y)


def cmd_denetle(ad) -> dict:
    r = denetle(ad); f = r["f"]
    print(f"{f['id']}: {f['soru']}\n\n-- defterde benzerleri\n" + "\n".join(_dis(BIN / "backtest_defter.py", "ara", f["konu"]).splitlines()[:9]) + "\n\n-- sayım (sonuç okunmadı)")
    for d, z in r["say"].items(): print(f"  {DONEM_AD[d]:13} {z['kosul']}: {z['olay']} olay, {z['gun']} gün; görülebilen en küçük kenar ~{z['mde_bp']} bp")
    print("\n" + ("ENGEL:\n  " + "\n  ".join(r["engel"]) if r["engel"] else "Gelecek sızıntısı yok, sayım yeterli: mühürlenebilir."))
    return r


def cmd_muhurle(ad):
    r = cmd_denetle(ad); f = r["f"]
    if r["engel"]: raise Hata("mühürlenmedi")
    import onkayit as O
    y = on_kayit_yolu(ad); y.parent.mkdir(parents=True, exist_ok=True)
    if not y.exists():
        n = aile_sayisi(); say = "\n".join(f"- {DONEM_AD[d]}: {z['olay']} olay, {z['gun']} gün; görülebilen en küçük kenar ~{z['mde_bp']} bp" for d, z in r["say"].items())
        y.write_text(f"# {ad} · ÖN KAYIT (koşudan önce)\n\n**Soru:** {f['soru']}\n**Mekanizma:** {f['mekanizma']}\n**En güçlü itiraz:** {f['itiraz']}\n\n"
                     f"Yön {f['yon']}, {f['N']} gün, maliyet {f['mal'] * 1e4:.0f} bp. Giriş D+1 açılış, çıkış D+{f['N']} kapanış. Ailede {n}. deneme (beklenen en büyük boş t {O.beklenen_max_z(n):.2f}).\n\n"
                     f"## Sayım (sonuç okunmadan)\n{say}\n\n## Dönemler ve kapı\n{json.dumps(DONEM, ensure_ascii=False)}\n"
                     "İLERİ KARTA ADAY: keşif net > 0, t ≥ 1,64, karıştırma p ≤ 0,05; Sınama-1 net > 0, t ≥ 1,0; Sınama-1 + dış hisseler birlikte net > 0, t ≥ 1,64. RED: keşifte (n ≥ 30) ya da Sınama-1'de (n ≥ 10) net ≤ 0. "
                     "Arası BELİRSİZ. Sınama-1 dönemi bu projede defalarca kullanıldı: buradan KABUL çıkmaz, hükmü yalnız ileri kart verir. Tek koşu.\n\n"
                     f"## Tanım (kaynak sha256 {f['sha']})\n```python\n{f['metin'].strip()}\n```\n", encoding="utf-8", newline="\n")
    print(O.muhurle(y))


def muhurlu_mu(f: dict) -> bool:
    import onkayit as O
    y = on_kayit_yolu(f["id"])
    if not y.exists() or f["sha"] not in y.read_text(encoding="utf-8"): return False
    return any(O._norm(s["dosya"]) == O._norm(y) and s["sha256"] == O.sha256(y) for s in O.muhur_satirlari())


def cmd_kos(ad, ek: str = "", defter: bool = True):
    f = fikir_yukle(ad); cikti = NOT / f"sonuc_{ad}.json"
    if not muhurlu_mu(f): raise Hata("mühür yok ya da fikir dosyası mühürden sonra değişmiş: önce muhurle (değişiklik = yeni ID)")
    if cikti.exists(): raise Hata(f"tek koşu hakkı kullanılmış: {cikti}")
    t0 = time.time(); V = {"ana": Veri(paket("ana")), "dis": Veri(paket("dis"))}
    if sizinti(f["kosul"], V["ana"].p): raise Hata("gelecek sızıntısı")
    r = kosu(f, V); cikti.write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8"); R = rapor(f, r, ek); (NOT / f"RAPOR_{ad}.md").write_text(R, encoding="utf-8", newline="\n"); print(R)
    if defter:
        g = NOT / f"defter_{ad}.json"; g.write_text(json.dumps(defter_satiri(f, r, ek), ensure_ascii=False), encoding="utf-8")
        print(_dis(BIN / "backtest_defter.py", "ekle", f"@{g}")); print(_dis(BIN / "holdout_butce.py", "kullan", "akd30", ad, f["soru"][:120]).splitlines()[0])
    print(f"{time.time() - t0:.0f} sn")


# ------------------------------------------------------------------ ileri kart
def gun_serisi(v: Veri, br: np.ndarray, W: np.ndarray, N: int, mal: float) -> tuple[np.ndarray, np.ndarray]:
    """(olaylı günlerin sırası, F_T bp): o gün açık olayların eşit ağırlıklı evren fazlası, yönle çarpılı, günlük maliyet payı düşülmüş."""
    G = B.getiri(v.p, v.a["var"], (N,)); wo, wh, bol, ak = B.takvim_hazirla(br, W, N, 0, len(v.D))
    return np.where(ak)[0], ((np.einsum("ds,ds->d", wo, np.nan_to_num(G["ro"])[ak]) + np.einsum("ds,ds->d", wh, np.nan_to_num(G["rc"])[ak])) / bol - mal / N) * 1e4


def ileri_tasima(f: dict, v: Veri, ilk: str) -> tuple[np.ndarray, np.ndarray, int]:
    return tasima(tablo(f, v), f["yon"], f["N"], ilk=int(np.searchsorted(v.D.values, np.datetime64(ilk))))


def sonraki_is_gunu(g: dt.date) -> dt.date:
    from akd30_viop import sonraki_seans
    return sonraki_seans(g)


def kart_kur(f: dict, v: Veri, ilk: str, n_aile: int, aday: str = "") -> dict:
    import onkayit as O
    import olcu_fren_havuz as FH
    N = f["N"]; br, W, n = ileri_tasima(f, v, "2024-10-07"); _, x = gun_serisi(v, br, W, N, f["mal"]); z = FH.ozet(x, n); pl = tuple(f.get("plan", PLAN)); kart = O.sablon(f["id"], "akd30", n_aile, round(z["sdG"], 1), pl[0])
    kart.update(hipotez=f"{f['soru']} Mekanizma: {f['mekanizma']}", h0="F_T ortalaması ≤ 0", stop="yok",
                metrik=f"araclar/fikir_sina.py ileri · tanım fikirler/{f['id']}.py (sha256 {f['sha']}); aynı hissede pencere açıkken yeni sinyal sayılmaz; maliyet {f['mal'] * 1e4:.0f} bp.",
                birim="F_T = T gününde açık olayların eşit ağırlıklı ortalaması: yön × (hissenin günlük getirisi − 52 hisse ortalaması) − günlük maliyet payı, bp. Karar t'si = min(düz t, Newey-West 5), tek yönlü.",
                ufuk=f"D+1 açılış → D+{N} kapanış", kapi={"t_min": round(O.kapi_t(n_aile), 3), "asgari": f"olaylı gün ≥ {pl[0]} ve olay ≥ 30",
                "kural": f"Bakış yalnız {', '.join(map(str, pl))} olaylı günde; arada yalnız sayım. KABUL = ort > 0 VE karar t'si ≥ kapi_bakis eşiği VE iki yarı ayrı ayrı > 0. RED = olaylı gün ≥ 80 iken ort ≤ 0. Arası BELİRSİZ; {pl[-1]} günde kapanır."},
                kapi_bakis=O.cok_bakis_kapi(n_aile, [list(pl)]), ilk_sinyal=ilk, baslangic=sonraki_is_gunu(dt.date.fromisoformat(ilk)).isoformat(), fikir_sha=f["sha"],
                hacim_kontrol=O.HACIM_SATIRI + ": ikincil, hüküm vermez; bakış anında olay düzeyi regresyonla.", kaynak=f"fikirler/{f['id']}.py",
                post_hoc=aday or "Fikir geçmiş koşuyu geçtikten sonra karta alındı; geçmişin hiçbir günü hükme girmez.")
    kart["guc"].update(n=pl[-1], mde_bp=round(O.mde(z["sdG"], pl[-1]), 1), sdG_kaynak=f"F_T, geçmiş {z['gun']} olaylı gün", okuma=f"Geçmişte günde {z['ort']:+.1f} bp (t {z['t']:.2f}); görülmüş veri, kanıt değil.")
    return kart


def cmd_kart(ad, aday: str = "", ilk: str | None = None):
    import onkayit as O
    f = fikir_yukle(ad); s = NOT / f"sonuc_{ad}.json"
    if not aday and (not s.exists() or json.loads(s.read_text(encoding="utf-8"))["hukum"] != "ILERI_TEST"):
        raise Hata("geçmiş koşuyu geçmemiş fikir karta ancak --aday \"<nereden geldiği>\" ile girer")
    v = Veri(paket("ana")); k = sizinti(f["kosul"], v.p)
    if k: raise Hata("gelecek sızıntısı: " + k[0])
    bugun = dt.datetime.now(); ilk = ilk or sonraki_is_gunu(bugun.date() - dt.timedelta(days=1)).isoformat(); y = O.kart_yolu(ad)
    if y.exists(): raise Hata(f"kart var: {y}")
    if (ilk < bugun.date().isoformat()): raise Hata("ilk sinyal günü geçmişte olamaz")
    y.write_text(json.dumps(kart_kur(f, v, ilk, aile_sayisi(), aday), ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"); h = O.denetle(O.kart_oku(ad))
    if h: y.unlink(); raise Hata("kart eksik: " + "; ".join(h))
    print(O.muhurle(y)); print(json.dumps(O.kart_oku(ad)["guc"], ensure_ascii=False))


def ileri_durum(f: dict, kart: dict, v: Veri) -> dict:
    """Plan bakışına kadar yalnız sayım; bakışta ilk b olaylı günle hüküm."""
    import onkayit as O
    import olcu_fren_havuz as FH
    if f["sha"] != kart["fikir_sha"]: raise Hata(f"{f['id']}: fikir dosyası karttan sonra değişmiş, sayılmaz")
    br, W, n = ileri_tasima(f, v, kart["ilk_sinyal"]); ak = B.takvim_hazirla(br, W, f["N"], 0, len(v.D))[3]; gun = np.where(ak)[0]; pl = kart["kapi_bakis"]["plan"][0]; b = max([q for q in pl if q <= len(gun)], default=0)
    out = {"id": f["id"], "gun": int(len(gun)), "olay": n, "siradaki": next((q for q in pl if q > len(gun)), None), "bakis": b}
    if b:
        kes = gun[b - 1]; q = boz(v.p, int(kes), "kes"); w = Veri(q); _, x = gun_serisi(w, br[:kes + 1], W[:kes + 1], f["N"], f["mal"]); z = FH.ozet(x, int(br[:kes].sum()))
        out.update(ozet=z, hukum=FH.hukum(z, b, O.bakis_esigi(kart, b)["t"]))
    return out


def cmd_ileri():
    import onkayit as O
    import akd30_birlesik as AB
    L = [p.stem for p in sorted(FIKIR.glob("*.py")) if O.kart_yolu(p.stem).exists()]
    if not L: print("açık fikir kartı yok"); return
    v = Veri(paket("ana", max(x.name for x in AB.ANLIK.glob("20??-??-??"))))
    for ad in L:
        z = ileri_durum(fikir_yukle(ad), O.kart_oku(ad), v); print(f"{ad}: olaylı gün {z['gun']}, olay {z['olay']}, sıradaki bakış {z['siradaki'] or 'bitti'}" + (f" → bakış {z['bakis']}: {z['hukum']} {FH_yaz(z['ozet'])}" if z["bakis"] else ""))


def FH_yaz(z: dict) -> str:
    return f"(günde {tr(z['ort'], 1)} bp, karar t {tr(z['karar_t'], 2)})"


# ------------------------------------------------------------------ akşam ekranı
def ekran(p: dict) -> dict:
    """Kartı açık EŞİK fikirlerinin son güne ait eşleşmeleri; akd30_birlesik bunu akşam çıktısına ekler (şema oradaki 'aday' ile aynı). Getiri okumaz.
    Ekran cümlesi fikirler/ekran.json'dan: fikir dosyası mühürlü olduğu için metin orada değişmez."""
    import onkayit as O
    v, out = None, {}; metin = json.loads((FIKIR / "ekran.json").read_text(encoding="utf-8")) if (FIKIR / "ekran.json").exists() else {}
    for y in sorted(FIKIR.glob("*.py")):
        if not O.kart_yolu(y.stem).exists(): continue
        f, kart = fikir_yukle(y.stem), O.kart_oku(y.stem)
        if f["sha"] != kart["fikir_sha"]: raise Hata(f"{y.stem}: fikir dosyası karttan sonra değişmiş")
        v = v or Veri(p); M = oku(f["kosul"], v)
        if puan_mi(M): continue
        if f["giris"] and not (metin.get(y.stem) or {}).get("sart"): print(f"ekran: {y.stem} giriş koşullu ama ekran.json'da koşul cümlesi yok, gösterilmedi", file=sys.stderr); continue
        s = NOT / f"sonuc_{y.stem}.json"; r = json.loads(s.read_text(encoding="utf-8")) if s.exists() else {}; z = [(r.get("donem", {}).get(d) or {}).get(r.get("bas")) or {} for d in DONEM]
        g = [[x["n"], round(x["net_bp"])] if x.get("n") else None for x in z]; br, W, n = ileri_tasima(f, v, kart["ilk_sinyal"]); e = metin.get(y.stem) or {}
        out[e.get("kod") or y.stem] = {"ad": e.get("ad") or f["ad"], "yon": f["yon"], "N": f["N"], "gecmis": {"TA": g, "TAR": g}, "canli": {"gun": int(B.takvim_hazirla(br, W, f["N"], 0, len(v.D))[3].sum()), "n": n, "acik": 0},
                                        "kart": y.stem, "plan": kart["kapi_bakis"]["plan"][0], "sart": e.get("sart", ""), "hs": [v.S[j] for j in np.where(list(basamaklar(M).values())[-1][-1])[0]]}
    return out


# ------------------------------------------------------------------ çerçevenin kendi sınavı
def kalibre(kez: int = 300, kenarlar=(0, 20, 40, 60, 100, 150), yogunluk=(.5, 2), N: int = 5, perm: int = 200, tohum: int = 1) -> dict:
    """Rastgele seçilen hisseler (fiyata bakmaz) + bilinen boyda yapay kenar → kapıdan geçme oranı. 0 bp satırı yanlış alarm oranıdır."""
    V = {e: Veri(paket(e)) for e in ("ana", "dis")}; rng = np.random.default_rng(tohum); G0 = {e: B.getiri(v.p, v.a["var"], (N,)) for e, v in V.items()}; out = {}
    for yog in yogunluk:
        for ken in kenarlar:
            say = {}
            for _ in range(kez):
                Z = {}
                for ad, (ev, bas, son) in DONEM.items():
                    v, g = V[ev], G0[ev]; E = B.olay_sec((rng.random(v.c.shape) < yog / len(v.S)) & v.var, N); G = {k: x.copy() for k, x in g.items() if k in ("ro", "rc", f"fz{N}")}; d, h = np.where(E); n = len(v.D); k = ken / 1e4
                    G[f"fz{N}"][d, h] += k; i = d + 1 < n; G["ro"][d[i] + 1, h[i]] += k / N
                    for j in range(2, N + 1): i = d + j < n; G["rc"][d[i] + j, h[i]] += k / N
                    d0, d1 = donem_sinir(v.D, bas, son, N); f = G[f"fz{N}"][d0:d1][E[d0:d1]]; f = f[np.isfinite(f)]; br = E.sum(1).astype(float); g1, t, gun, _ = B.takvim(br, E.astype(float), G, N, d0, d1)
                    z = {"n": len(f), "net_bp": float(f.mean() - B.MAL) * 1e4 if len(f) else 0.0, "tk_t": t if np.isfinite(t) else None, "tk_gun": gun}
                    if ad == "kesif" and z["tk_t"] is not None and t >= 1.64:             # p yalnız kapıya değiyorsa hesaplanır; hüküm aynı
                        q = B.takvim(br, E.astype(float), G, N, d0, d1, [rng.permutation(len(v.S)) for _ in range(perm)])[3]; z["p"] = float((1 + (q >= t).sum()) / (perm + 1))
                    Z[ad] = {"T": z}
                hk = B.hukum(Z["kesif"], Z["sinama1"], B.birlestir(Z["sinama1"]["T"], Z["sinama2"]["T"]), "T").split(" ")[0]; say[hk] = say.get(hk, 0) + 1
            out[f"{yog}|{ken}"] = {k: round(100 * say.get(k, 0) / kez, 1) for k in ("ILERI_TEST", "BELIRSIZ", "RED")}
            print(f"günde {yog} sinyal, gerçek kenar {ken:>3} bp (maliyetten önce) → geçti %{out[f'{yog}|{ken}']['ILERI_TEST']}, belirsiz %{out[f'{yog}|{ken}']['BELIRSIZ']}, red %{out[f'{yog}|{ken}']['RED']}", flush=True)
    return out


def main(a: list[str]) -> None:
    ek = a[a.index("--not") + 1] if "--not" in a else ""; aday = a[a.index("--aday") + 1] if "--aday" in a and a.index("--aday") + 1 < len(a) else ""
    k = a[0] if a else ""
    if k == "yeni": cmd_yeni(a[1])
    elif k == "denetle": cmd_denetle(a[1])
    elif k == "muhurle": cmd_muhurle(a[1])
    elif k == "kos": cmd_kos(a[1], ek, "--deftersiz" not in a)
    elif k == "kart": cmd_kart(a[1], aday)
    elif k == "ileri": cmd_ileri()
    elif k == "kalibre":
        NOT.mkdir(parents=True, exist_ok=True); z = kalibre(int(a[1]) if len(a) > 1 else 300); (NOT / "KALIBRE.json").write_text(json.dumps(z, ensure_ascii=False, indent=1), encoding="utf-8")
    else: print(__doc__)


if __name__ == "__main__":
    try: sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception: pass
    try: main(sys.argv[1:])
    except Hata as e: print("DURDU:", e); sys.exit(1)
