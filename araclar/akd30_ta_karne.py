"""TA × AKD alarm karnesi + dürüst geriye dönük test (LLM'siz). TASARIM: C:/dev/_notlar/akd30/ta/TASARIM.md (Karne),
ARASTIRMA.md öneri 1 (akış kovası), 4 (dokunuş), 5 (kaydırılmış sahte bölge tabanı, Osler 2000). Ön kayıt: KARNE_KAYIT.md.

Ölçüm (her alarm/olay): +15/+30/+60 dk ve 18:00 getirisi, yön işaretli, XU030 arındırılmış (beta 1: s·(r_hisse − r_XU030)),
  % cinsinden; MFE/MAE = olaydan sonraki 60 dk içinde en iyi/en kötü yön hareketi / ATR(15m) (bölge dosyasındaki);
  ilk = hedef[0] mı geçersiz mi önce (18:00'e dek 1 dk kapanış; yalnız olay yönü bölge yönüyle aynıysa);
  ice_donus = kırılımda 60 dk içinde 1 dk kapanış bölge içine/gerisine döndü mü. Sonraki fiyat YALNIZ sonuç için okunur.
  Ufuk 18:00'ı aşarsa o ufuk boş (gece taşınmaz).
Tabanlar: (a) aynı fiyat olayı akış şartsız (kuralın fiyat olayı + bölge türü + yön eşleşen ham olaylar),
  (b) aynı motor, bölgeler ±1 ve ±2 ATR(1H) kaydırılmış (Osler'in rastgele seviye seti yerine 4 kaydırma),
  (c) rastgele dakika: aynı hisse-gün-yön, 10:15-17:00 arası 50 rastgele dakikanın +30 dk getirisi.
  z = Welch (ortalama farkı / ortak SE). Gün içi olaylar bağımsız değil → z iyimserdir; hüküm için n ve gün sayısı da şart.
Hüküm kapısı: canlı gün < 20 → "izleme" (rozet yok). Ölçütler KAYIT sözlüğünde = KARNE_KAYIT.md (ön kayıt, 08.11.2026).

Kipler (venv: C:/dev/takas-analiz/.venv; klon da bu venv'de açılıyor):
  akd30_ta_karne.py GUN | --hepsi     canlı: ta_olay_<GUN>.jsonl → ta_karne_gun/<GUN>.json → ta_karne.json + .md
  akd30_ta_karne.py --geri GUN...     geçmiş: gün başı bölge (klon olguları, o güne dek TV mumu; look-ahead yok) + gerçek
                                      1 dk fiyat + AKD akışı (anlik/<GUN>) → ta_karne_geri/<GUN>.json
  akd30_ta_karne.py --genis [--gun-min 10] [--isci 6]   TV 5m (~50 gün) akışsız fiyat olayları, sentetik 1 dk → ta_karne_genis/
  akd30_ta_karne.py --ozet            yalnız birleştir (ta_karne.json + .md)
Eğitim amaçlıdır, yatırım tavsiyesi değildir.
"""
from __future__ import annotations

import bisect
import datetime as dt
import json
import math
import pickle
import random
import shutil
import sys
from pathlib import Path

AKD = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(AKD / "araclar"))
import akd30_ta_olay as TO  # noqa: E402

AL = TO.AL
CIKTI = TO.CIKTI
KARNE = CIKTI / "ta_karne.json"
KARNE_MD = CIKTI / "ta_karne.md"
GUN_DIZ = {"canli": CIKTI / "ta_karne_gun", "geri": CIKTI / "ta_karne_geri", "genis": CIKTI / "ta_karne_genis"}
BOLGE_GECMIS = CIKTI / "ta_karne_bolge"      # geçmiş (gün başı) bölge dosyaları, denetim için
BOLGE_ARSIV = CIKTI / "ta_bolge_arsiv"       # canlı gün bölge dosyasının akşam kopyası
TV = AKD / "veri" / "oyun3_tv"
TZ = 10800
UFUK = (15, 30, 60)
KAPANIS = 18 * 60
RND_BAS, RND_SON, RND_N = 10 * 60 + 15, 17 * 60, 50
KAYDIR = (-2, -1, 1, 2)
HUKUM_GUN = 20
SEED = 20261108

# Ön kayıt (KARNE_KAYIT.md ile birebir). olcut: alarm +30 dk net ort. kaydırılmış tabandan z ≥ z_min, n ≥ n_min,
# ayrıca ortalama > 0 ve olay tabanından (akışsız) farkı > 0 (akış katkısı). K3 ek: aynı-yön kovası nötrü yenmeli değil;
# veto kuralı → "ters" kovası diğerlerinden kötü olmalı. Değişiklik = yeni ön kayıt + yeni 20 gün.
KAYIT = {
    "K1": {"ufuk": "r30", "z_min": 2.0, "n_min": 30, "akis_farki": True},
    "K2": {"ufuk": "r30", "z_min": 2.0, "n_min": 30, "akis_farki": True},
    "K3": {"ufuk": "r60", "z_min": 2.0, "n_min": 30, "akis_farki": False, "veto_kova": True},
    "K4": {"ufuk": "r30", "z_min": 2.0, "n_min": 30, "akis_farki": True},
    "K5": {"ufuk": "r30", "z_min": 2.0, "n_min": 30, "akis_farki": True},
    "K6": {"ufuk": "r60", "z_min": 2.0, "n_min": 20, "akis_farki": False},
    "K7": {"ufuk": "r30", "z_min": 2.0, "n_min": 20, "akis_farki": True},
    "K8": {"ufuk": "r30", "z_min": 2.0, "n_min": 30, "akis_farki": True},
}


# ---------------------------------------------------------------- saf yardımcılar (testli)
def seri(fh: dict) -> tuple[list[int], list[float]]:
    """{"HH:MM": p} → (dakikalar, fiyatlar) sıralı."""
    xs = sorted((AL.dk(k), float(v)) for k, v in (fh or {}).items() if v is not None)
    return [x[0] for x in xs], [x[1] for x in xs]


def p_at(s: tuple, m: int):
    """m dakikasında (dahil) bilinen son fiyat; yoksa None."""
    i = bisect.bisect_right(s[0], m) - 1
    return s[1][i] if i >= 0 else None


def isaret(yon) -> int:
    return 1 if yon == "long" else -1 if yon == "short" else 0


def olcum(sh: tuple, sx: tuple | None, m: int, yon: str, atr: float | None = None, hedef=None, gecersiz=None,
          lo=None, hi=None, kirilim: bool = False) -> dict | None:
    """Tek ateşlemenin sonucu. sh/sx: (dakikalar, fiyatlar) hisse / XU030. Döner None: yön yok ya da fiyat yok."""
    s = isaret(yon)
    p0 = p_at(sh, m)
    if not s or not p0:
        return None
    x0 = p_at(sx, m) if sx else None
    out = {"xu": bool(x0)}

    def net(m2):
        if m2 > KAPANIS or m2 > sh[0][-1] + 10:
            return None
        p = p_at(sh, m2)
        r = p / p0 - 1
        if x0:
            px = p_at(sx, m2)
            r -= (px / x0 - 1) if px else 0.0
        return round(100 * s * r, 4)
    for k in UFUK:
        out[f"r{k}"] = net(m + k)
    out["rkap"] = net(KAPANIS) if m < KAPANIS else None
    i0 = bisect.bisect_right(sh[0], m)
    yol = [(d, p) for d, p in zip(sh[0][i0:], sh[1][i0:]) if d <= KAPANIS]
    y60 = [s * (p - p0) for d, p in yol if d <= m + 60]
    if atr and atr > 0 and y60:
        out["mfe"], out["mae"] = round(max(0.0, max(y60)) / atr, 3), round(min(0.0, min(y60)) / atr, 3)
    hd = hedef[0] if isinstance(hedef, list) and hedef else hedef if isinstance(hedef, (int, float)) else None
    if hd is not None and gecersiz is not None:
        out["ilk"] = "yok"
        for d, p in yol:
            if (s > 0 and p >= hd) or (s < 0 and p <= hd):
                out["ilk"] = "hedef"
                break
            if (s > 0 and p <= gecersiz) or (s < 0 and p >= gecersiz):
                out["ilk"] = "gecersiz"
                break
    if kirilim and lo is not None and hi is not None:
        out["ice_donus"] = any((s > 0 and p <= hi) or (s < 0 and p >= lo) for d, p in yol if d <= m + 60)
    return out


def rastgele_r30(sh: tuple, sx: tuple | None, yon: str, rng: random.Random, n: int = RND_N) -> tuple | None:
    """Aynı hisse-gün-yön rastgele dakikaların +30 dk net getirisi: (ort, sd)."""
    if not sh[0]:
        return None
    vs = []
    for _ in range(n):
        o = olcum(sh, sx, rng.randint(RND_BAS, RND_SON), yon)
        if o and o.get("r30") is not None:
            vs.append(o["r30"])
    if len(vs) < 5:
        return None
    mu = sum(vs) / len(vs)
    return round(mu, 4), round(math.sqrt(sum((v - mu) ** 2 for v in vs) / (len(vs) - 1)), 4)


def kaydir(bd: dict, k: float) -> dict:
    """Bölge dosyasını k × ATR(1H) kaydırır (lo, hi, geçersiz, hedef, setup fiyatları); id'ye ~k eki."""
    out = {**bd, "kaydir": k, "hisseler": {}}
    for h, v in (bd.get("hisseler") or {}).items():
        atr = (v.get("atr") or {}).get("1H") or 0.3 * ((v.get("atr") or {}).get("1D") or 0)
        d = k * float(atr or 0)
        bl = []
        for z in v.get("bolgeler") or []:
            z2 = {**z, "id": f"{z.get('id')}~{k:+g}"}
            for a in ("lo", "hi", "gecersiz"):
                if isinstance(z.get(a), (int, float)):
                    z2[a] = round(z[a] + d, 4)
            if isinstance(z.get("hedef"), list):
                z2["hedef"] = [round(x + d, 4) for x in z["hedef"] if isinstance(x, (int, float))]
            if isinstance(z.get("setup"), dict):
                z2["setup"] = {a: (round(x + d, 4) if isinstance(x, (int, float)) and a in ("giris", "stop", "hedef1", "hedef2")
                                   else x) for a, x in z["setup"].items()}
            bl.append(z2)
        out["hisseler"][h] = {**v, "bolgeler": bl}
    return out


def kural_eslesir(r: dict, o: dict) -> bool:
    """Ham fiyat olayı, kuralın akış şartsız fiyat tabanına girer mi."""
    if o.get("olay") != r.get("fiyat"):
        return False
    if r.get("bolge_tur") and o.get("tur") not in r["bolge_tur"]:
        return False
    if r.get("tf") and o.get("tf") not in r["tf"]:
        return False
    return not r.get("yon") or o.get("yon") == r["yon"]


def dokunus_kova(n) -> str:
    n = int(n or 0)
    return "1" if n <= 1 else "2" if n == 2 else "3+"


def ozet(vs: list, gunler: set | None = None) -> dict:
    vs = [v for v in vs if v is not None]
    n = len(vs)
    if not n:
        return {"n": 0}
    mu = sum(vs) / n
    sd = math.sqrt(sum((v - mu) ** 2 for v in vs) / (n - 1)) if n > 1 else None
    o = {"n": n, "ort": round(mu, 4), "sd": None if sd is None else round(sd, 4),
         "isabet": round(sum(v > 0 for v in vs) / n, 3)}
    if gunler is not None:
        o["gun"] = len(gunler)
    return o


def z_fark(a: dict, b: dict) -> float | None:
    """Welch z: a.ort − b.ort."""
    if a.get("n", 0) < 2 or b.get("n", 0) < 2 or a.get("sd") is None or b.get("sd") is None:
        return None
    se = math.sqrt(a["sd"] ** 2 / a["n"] + b["sd"] ** 2 / b["n"])
    return round((a["ort"] - b["ort"]) / se, 2) if se > 0 else None


def hukum(kural: str, canli_gun: int, m: dict) -> str:
    """Ön kayıtlı ölçüt. m: grup metrikleri (alarm, kaydir, olay, kova)."""
    if canli_gun < HUKUM_GUN:
        return f"izleme ({canli_gun}/{HUKUM_GUN} gün)"
    k = KAYIT.get(kural)
    if not k:
        return "ön kayıt yok"
    u = k["ufuk"]
    a = (m.get("alarm") or {}).get(u) or {}
    if a.get("n", 0) < k["n_min"]:
        return f"n={a.get('n', 0)} < {k['n_min']}: hüküm yok"
    z = (m.get("z_kaydir") or {}).get(u)
    ok = z is not None and z >= k["z_min"] and a.get("ort", 0) > 0
    if k.get("akis_farki"):
        ok = ok and a.get("ort", 0) > ((m.get("olay") or {}).get(u) or {}).get("ort", 0)
    if k.get("veto_kova"):
        kv = m.get("kova") or {}
        t = ((kv.get("ters") or {}).get(u) or {}).get("ort")
        d = [((kv.get(x) or {}).get(u) or {}).get("ort") for x in ("aynı", "nötr")]
        d = [x for x in d if x is not None]
        ok = ok and t is not None and d and t < min(d)
    return "geçti" if ok else "geçmedi"


# ---------------------------------------------------------------- TV mumları (geçmiş bölge + sentetik fiyat)
_PKL: dict = {}


def tv_oku(sem: str, tf: str) -> dict | None:
    k = (sem, tf)
    if k not in _PKL:
        p = TV / f"{sem}_{tf}.pkl"
        _PKL[k] = pickle.loads(p.read_bytes()) if p.exists() else None
    return _PKL[k]


def _yerel(t) -> dt.datetime:
    return dt.datetime(1970, 1, 1) + dt.timedelta(seconds=int(t) + TZ)


def kes(d: dict, gun: str) -> dict:
    """Gün başı kesimi: yerel tarihi gun'dan ÖNCE açılan mumlar (look-ahead yok)."""
    import numpy as np
    sinir = (dt.datetime.fromisoformat(gun) - dt.datetime(1970, 1, 1)).total_seconds() - TZ
    msk = np.asarray(d["t"]) < sinir
    return {a: (np.asarray(v)[msk] if isinstance(v, np.ndarray) else v) for a, v in d.items()}


def grupla(d: dict, anahtar) -> dict:
    """OHLCV yeniden örnekleme; anahtar(t) → kova."""
    import numpy as np
    t, o, h, l_, c, v = (np.asarray(d[a]) for a in ("t", "o", "h", "l", "c", "v"))
    if not len(t):
        return {**d}
    kov = np.array([anahtar(x) for x in t])
    sinir = np.flatnonzero(np.r_[True, kov[1:] != kov[:-1]])
    son = np.r_[sinir[1:], len(t)]
    return {**d, "t": t[sinir], "o": o[sinir], "h": np.array([h[a:b].max() for a, b in zip(sinir, son)]),
            "l": np.array([l_[a:b].min() for a, b in zip(sinir, son)]), "c": c[son - 1],
            "v": np.array([v[a:b].sum() for a, b in zip(sinir, son)])}


def sentetik_1dk(d5: dict, gun: str) -> dict:
    """TV 5m mumlarından o günün 1 dk kapanış yolu {"HH:MM": p} (bitiş dakikası anahtar).
    Mum (a, a+5]: a+1 açılış, a+2/a+3 uç noktalar (yükselen mumda önce dip, düşende önce tepe), a+4 ve a+5 kapanış.
    YAKLAŞIK: gerçek 1 dk yol değil; fitiller korunur, sıra varsayımdır."""
    out = {}
    for t, o, h, l_, c in zip(d5["t"], d5["o"], d5["h"], d5["l"], d5["c"]):
        z = _yerel(t)
        if z.date().isoformat() != gun:
            continue
        a = z.hour * 60 + z.minute
        u1, u2 = (l_, h) if c >= o else (h, l_)
        for j, p in enumerate((o, u1, u2, c, c), start=1):
            out[AL.an_str(a + j)] = float(p)
    return out


def tv_gunler() -> list[str]:
    d = tv_oku("XU030", "5m")
    return sorted({_yerel(t).date().isoformat() for t in d["t"]}) if d else []


# ---------------------------------------------------------------- geçmiş bölge (klon olguları, kesilmiş mum)
def gecmis_sembol(sem: str, gun: str) -> dict | None:
    import akd30_ta_bolge as TB
    K = TB.klon()
    d60, d5 = tv_oku(sem, "60m"), tv_oku(sem, "5m")
    if not d60 or not d5:
        return None
    c60, c5 = kes(d60, gun), kes(d5, gun)
    if len(c5["t"]) < 300 or len(c60["t"]) < 200:
        return None
    ser = {"1D": grupla(c60, lambda t: _yerel(t).date().toordinal()), "1H": c60,
           "15m": grupla(c5, lambda t: int(t) // 900), "5m": c5}
    D = {}
    for tf, s in ser.items():
        s = {**s, "tf": tf, "bist": True, "kapali": True, "sembol": sem, "fiyat": None, "fiyat_t": None}
        if tf != "1D":
            s = K._hatali_mum_temizle(s)
        D[tf] = K.olgular(s)
    fiyat = float(D["5m"]["fiyat"])
    atr = {tf: float(x["atr"]) for tf, x in D.items()}
    havuz = {tf: TB.hedef_havuzu(x) for tf, x in D.items()}
    aday = [b for x in D.values() for b in TB.adaylar(sem, x)]
    bol = TB.bitir(TB.secim(aday, fiyat, []), havuz, atr, "09:40")
    return {"fiyat": TB.yuvarla(fiyat), "atr": {tf: TB.yuvarla(v) for tf, v in atr.items()},
            "trend": {tf: x["yapi"]["trend"] for tf, x in D.items()}, "veri": "tv-onbellek",
            "son_mum": D["5m"].get("son_tarih"), "bolgeler": bol}


def gecmis_bolge(gun: str) -> dict:
    """gun için gün başı bölge dosyası (Şema 1). Önbellek: ta_karne_bolge/<gun>.json. Setup bölgesi yok (geçmiş kaydı yok)."""
    yol = BOLGE_GECMIS / f"{gun}.json"
    if yol.exists():
        return json.loads(yol.read_text(encoding="utf-8"))
    out, hata = {}, {}
    for sem in AL.akd30_anlik.BIST30:
        try:
            v = gecmis_sembol(sem, gun)
            if v:
                out[sem] = v
        except Exception as e:  # noqa: BLE001
            hata[sem] = f"{type(e).__name__}: {str(e)[:80]}"
    d = {"gun": gun, "uretim": "gecmis-kesim", "surum": 1, "gecmis": True, "hisseler": out, "hatalar": hata}
    BOLGE_GECMIS.mkdir(parents=True, exist_ok=True)
    yol.write_text(json.dumps(d, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return d


# ---------------------------------------------------------------- motor koşusu + ölçüm
def motor(gun: str, bd: dict, f: dict, akis: bool) -> TO.TaMotor:
    tm = TO.TaMotor(gun)
    tm.bolge_ayarla(bd)
    if akis:
        TO._seri_yukle(tm, gun)
    tm.ilerle(TO.SON + 10, f)
    return tm


def _zmap(bd: dict) -> dict:
    return {(h, z.get("id")): z for h, v in (bd.get("hisseler") or {}).items() for z in v.get("bolgeler") or []}


def kayit_olc(k: dict, f_ser: dict, sx, bd: dict | None, zm: dict, kume: str, rng: random.Random | None) -> dict | None:
    """Alarm ya da olay kaydı → kompakt sonuç satırı."""
    h = k.get("hisse")
    sh = f_ser.get(h)
    if not sh or not sh[0]:
        return None
    alarm = k.get("kayit", "alarm") == "alarm" or "ta" in k
    ta = k.get("ta") or {}
    m = AL.dk(k["an"])
    yon = ta.get("yon") if alarm else k.get("yon")
    bid = ta.get("bolge_id") if alarm else k.get("bolge_id")
    z = zm.get((h, bid)) or {}
    atr = (((bd or {}).get("hisseler") or {}).get(h) or {}).get("atr", {}).get("15m")
    ayni = yon == TO.bolge_yon(z) if z else False
    hedef = (ta.get("hedef") if alarm else z.get("hedef")) if (alarm or ayni) else None
    gec = (ta.get("gecersiz") if alarm else z.get("gecersiz")) if (alarm or ayni) else None
    olay = ta.get("olay") if alarm else k.get("olay")
    o = olcum(sh, sx, m, yon, atr, hedef, gec, z.get("lo", ta.get("lo")), z.get("hi", ta.get("hi")), olay == "kirilim")
    if o is None:
        return None
    akis = ta.get("akis") or {}
    r = {"kume": kume, "kayit": "alarm" if alarm else "olay", "gun": k.get("gun"), "an": k["an"], "hisse": h,
         "kural": ta.get("kural"), "olay": olay, "tur": ta.get("tur") if alarm else k.get("tur"),
         "tf": ta.get("tf") if alarm else k.get("tf"), "yon": yon, "dokunus": ta.get("dokunus") if alarm else k.get("dokunus"),
         "kova": akis.get("kova") if alarm else k.get("kova_mlb"), "kova_ilk5": None if alarm else k.get("kova_ilk5"), **o}
    if rng is not None:
        rr = rastgele_r30(sh, sx, yon, rng)
        if rr:
            r["rnd_ort"], r["rnd_sd"] = rr
    return r


def gun_kos(gun: str, bd: dict, f: dict, akis: bool, canli_kayit: list | None = None) -> list[dict]:
    """Gerçek bölge + 4 kaydırılmış bölgeyle motoru koşturur, tüm alarm/olayları ölçer.
    canli_kayit verilirse gerçek küme = jsonl (canlıda gerçekten ateşlenen), yoksa gerçek bölgeyle replay."""
    rng = random.Random(f"{SEED}-{gun}")
    f_ser = {h: seri(v) for h, v in f.items()}
    sx = f_ser.get("XU030")
    satir = []
    if canli_kayit is None:
        tm = motor(gun, bd, f, akis)
        canli_kayit = [{**a, "kayit": "alarm", "gun": gun} for a in tm.alarmlar] + list(tm.olaylar)
    zm = _zmap(bd)
    for k in canli_kayit:
        r = kayit_olc({**k, "gun": gun}, f_ser, sx, bd, zm, "gercek", rng)
        if r:
            satir.append(r)
    for kk in KAYDIR:
        b2 = kaydir(bd, kk)
        tm = motor(gun, b2, f, akis)
        zm2 = _zmap(b2)
        for k in [{**a, "kayit": "alarm"} for a in tm.alarmlar] + list(tm.olaylar):
            r = kayit_olc({**k, "gun": gun}, f_ser, sx, b2, zm2, f"k{kk:+d}", None)
            if r:
                satir.append(r)
    return satir


def _yaz_gun(kip: str, gun: str, satir: list, meta: dict) -> Path:
    GUN_DIZ[kip].mkdir(parents=True, exist_ok=True)
    yol = GUN_DIZ[kip] / f"{gun}.json"
    yol.write_text(json.dumps({"gun": gun, "kip": kip, **meta, "satir": satir}, ensure_ascii=False,
                              separators=(",", ":")), encoding="utf-8")
    return yol


def canli_gun(gun: str) -> str:
    """ta_olay_<gun>.jsonl → ölçüm. Bölge: ta_bolge.json (gün tutuyorsa arşive kopyalanır) ya da arşiv."""
    kayit, gor = [], set()
    try:
        for s in TO.olay_yolu(gun).read_text(encoding="utf-8").splitlines():
            if s.strip():
                k = json.loads(s)
                if k.get("id") not in gor:
                    gor.add(k.get("id"))
                    kayit.append(k)
    except (OSError, ValueError):
        return f"{gun}: ta_olay jsonl yok"
    ars = BOLGE_ARSIV / f"{gun}.json"
    bd = TO.bolge_oku()
    if bd and bd.get("gun") == gun:
        BOLGE_ARSIV.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(CIKTI / "ta_bolge.json", ars)
    bd = json.loads(ars.read_text(encoding="utf-8")) if ars.exists() else None
    f = AL.fiyat_oku(gun)
    if bd is None:   # kaydırılmış taban kurulamaz; yalnız alarm/olay ölçümü
        f_ser = {h: seri(v) for h, v in f.items()}
        rng = random.Random(f"{SEED}-{gun}")
        satir = [r for r in (kayit_olc(k, f_ser, f_ser.get("XU030"), None, {}, "gercek", rng) for k in kayit) if r]
        _yaz_gun("canli", gun, satir, {"bolge": "yok (kaydırılmış taban kurulamadı)"})
    else:
        satir = gun_kos(gun, bd, f, True, canli_kayit=kayit)
        _yaz_gun("canli", gun, satir, {"bolge": "akşam arşivi (gün içi --hizli güncellemelerinin son hâli)"})
    return f"{gun}: canlı {sum(r['kume'] == 'gercek' and r['kayit'] == 'alarm' for r in satir)} alarm ölçüldü"


def geri_gun(gun: str) -> str:
    bd = gecmis_bolge(gun)
    satir = gun_kos(gun, bd, AL.fiyat_oku(gun), True)
    _yaz_gun("geri", gun, satir, {"bolge": "gecmis-kesim klon (gün başı)", "hisse": len(bd["hisseler"])})
    return f"{gun}: geri {len(bd['hisseler'])} hisse, {sum(r['kume'] == 'gercek' for r in satir)} gerçek kayıt"


def genis_gun(gun: str) -> str:
    try:
        bd = gecmis_bolge(gun)
        f = {}
        for sem in list(bd["hisseler"]) + ["XU030"]:
            d5 = tv_oku(sem, "5m")
            if d5:
                f[sem] = sentetik_1dk(d5, gun)
        satir = gun_kos(gun, bd, f, False)
        _yaz_gun("genis", gun, satir, {"bolge": "gecmis-kesim klon", "fiyat": "TV 5m sentetik 1 dk", "akis": "yok"})
        return f"{gun}: genis {len(bd['hisseler'])} hisse, {len(satir)} satır"
    except Exception as e:  # noqa: BLE001
        return f"{gun}: HATA {type(e).__name__}: {str(e)[:120]}"


# ---------------------------------------------------------------- birleştirme
U = ("r15", "r30", "r60", "rkap")


def _grup(rs: list) -> dict:
    g = {u: ozet([r.get(u) for r in rs], {r["gun"] for r in rs}) for u in U}
    for a in ("mfe", "mae"):
        v = [r[a] for r in rs if r.get(a) is not None]
        g[a] = round(sum(v) / len(v), 3) if v else None
    il = [r.get("ilk") for r in rs if r.get("ilk")]
    g["ilk"] = {x: il.count(x) for x in ("hedef", "gecersiz", "yok")} if il else None
    ic = [r["ice_donus"] for r in rs if r.get("ice_donus") is not None]
    g["ice_donus"] = round(sum(ic) / len(ic), 3) if ic else None
    rn = [r for r in rs if r.get("rnd_ort") is not None and r.get("r30") is not None]
    if len(rn) >= 2:
        mu = sum(r["r30"] for r in rn) / len(rn)
        mr = sum(r["rnd_ort"] for r in rn) / len(rn)
        se = math.sqrt(sum(r["rnd_sd"] ** 2 for r in rn) / len(rn) / len(rn))
        g["z_rnd30"] = round((mu - mr) / se, 2) if se > 0 else None
        g["rnd30_ort"] = round(mr, 4)
    return g


def kip_ozet(satir: list, kurallar: list) -> dict:
    ger = [r for r in satir if r["kume"] == "gercek"]
    kay = [r for r in satir if r["kume"] != "gercek"]
    out = {"gun": len({r["gun"] for r in satir}), "kural": {}, "olay": {}, "kirilim_kova": {}, "dokunus": {}}
    for r in kurallar:
        a = _grup([x for x in ger if x["kayit"] == "alarm" and x["kural"] == r["ad"]])
        ak = _grup([x for x in kay if x["kayit"] == "alarm" and x["kural"] == r["ad"]])
        o = _grup([x for x in ger if x["kayit"] == "olay" and kural_eslesir(r, x)])
        ok = _grup([x for x in kay if x["kayit"] == "olay" and kural_eslesir(r, x)])
        m = {"alarm": a, "kaydir": ak, "olay": o, "olay_kaydir": ok,
             "z_kaydir": {u: z_fark(a[u], ak[u]) for u in U}, "z_olay": {u: z_fark(a[u], o[u]) for u in U},
             "z_olay_kaydir": {u: z_fark(o[u], ok[u]) for u in U}}
        if r["fiyat"] == "kirilim":
            m["kova"] = {kv: _grup([x for x in ger if x["kayit"] == "alarm" and x["kural"] == r["ad"] and x.get("kova") == kv])
                         for kv in ("aynı", "nötr", "ters", "yok")}
        out["kural"][r["ad"]] = m
    for ol in sorted({r["olay"] for r in ger if r["kayit"] == "olay"}):
        g = _grup([x for x in ger if x["kayit"] == "olay" and x["olay"] == ol])
        k = _grup([x for x in kay if x["kayit"] == "olay" and x["olay"] == ol])
        out["olay"][ol] = {"gercek": g, "kaydir": k, "z_kaydir": {u: z_fark(g[u], k[u]) for u in U}}
    kir = [x for x in ger if x["kayit"] == "olay" and x["olay"] == "kirilim"]
    for alan in ("kova_ilk5", "kova"):
        out["kirilim_kova"][alan] = {kv: _grup([x for x in kir if x.get(alan) == kv]) for kv in ("aynı", "nötr", "ters", "yok")}
    for ol in ("bolgeye_giris", "kirilim", "supurme_geri_alim"):
        out["dokunus"][ol] = {d: _grup([x for x in ger if x["kayit"] == "olay" and x["olay"] == ol
                                        and dokunus_kova(x.get("dokunus")) == d]) for d in ("1", "2", "3+")}
    return out


def _oku_kip(kip: str) -> tuple[list, list]:
    satir, gunler = [], []
    for p in sorted(GUN_DIZ[kip].glob("*.json")) if GUN_DIZ[kip].exists() else []:
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            satir += d["satir"]
            gunler.append(d["gun"])
        except (OSError, ValueError, KeyError):
            continue
    return satir, gunler


def _f(x, n=3):
    return "–" if x is None else f"{x:+.{n}f}" if isinstance(x, float) else str(x)


def md_yaz(K: dict) -> str:
    sat = [f"# TA × AKD karne ({K['uretim']})", "",
           f"Hüküm kapısı {HUKUM_GUN} canlı gün; canlı gün = {K['canli']['gun']}. Getiri % (yön işaretli, XU030 arındırılmış). "
           "Taban: kaydırılmış bölge (±1/±2 ATR 1H), akışsız aynı fiyat olayı, rastgele dakika. z gün içi kümelenme yüzünden iyimser.", ""]
    for kip, ad in (("canli", "Canlı"), ("geri", "Geriye dönük (gün başı klon bölge + gerçek akış)"),
                    ("genis", "Geniş (TV 5m, akışsız)")):
        S = K.get(kip) or {}
        if not S.get("gun"):
            continue
        sat += [f"## {ad}: {S['gun']} gün", "",
                "| kural | n | +30 ort | kaydır. ort | z kaydır | olay ort (akışsız) | z olay | z rnd | hüküm (ilk 20 gün) |",
                "|---|---|---|---|---|---|---|---|---|"]
        for kr, m in S["kural"].items():
            a, ak, o = m["alarm"]["r30"], m["kaydir"]["r30"], m["olay"]["r30"]
            sat.append(f"| {kr} | {a.get('n', 0)} | {_f(a.get('ort'))} | {_f(ak.get('ort'))} (n {ak.get('n', 0)}) | "
                       f"{_f(m['z_kaydir']['r30'], 2)} | {_f(o.get('ort'))} (n {o.get('n', 0)}) | {_f(m['z_olay']['r30'], 2)} | "
                       f"{_f(m['alarm'].get('z_rnd30'), 2)} | {m.get('hukum', '–')} |")
        sat += ["", "| fiyat olayı | n gerçek | +30 gerçek | n kaydır. | +30 kaydır. | z | z rnd |", "|---|---|---|---|---|---|---|"]
        for ol, m in S["olay"].items():
            g, k = m["gercek"]["r30"], m["kaydir"]["r30"]
            sat.append(f"| {ol} | {g.get('n', 0)} | {_f(g.get('ort'))} | {k.get('n', 0)} | {_f(k.get('ort'))} | "
                       f"{_f(m['z_kaydir']['r30'], 2)} | {_f(m['gercek'].get('z_rnd30'), 2)} |")
        kv = S["kirilim_kova"]["kova_ilk5"]
        sat += ["", "Kırılım × ilk 5 akış kovası (+60 ort / içine dönüş): " + " · ".join(
            f"{x} n {kv[x]['r60'].get('n', 0)} {_f(kv[x]['r60'].get('ort'))} / {_f(kv[x]['ice_donus'])}" for x in kv), ""]
        for ol, dd in S["dokunus"].items():
            sat.append(f"Dokunuş {ol} (+30): " + " · ".join(f"{d}: n {dd[d]['r30'].get('n', 0)} {_f(dd[d]['r30'].get('ort'))}" for d in dd))
        sat.append("")
    sat.append("Eğitim amaçlıdır, yatırım tavsiyesi değildir.")
    return "\n".join(sat)


def birlestir() -> dict:
    kurallar = TO.kural_yukle()
    K = {"uretim": dt.datetime.now().strftime("%Y-%m-%d %H:%M"), "hukum_kapisi_gun": HUKUM_GUN, "on_kayit": KAYIT,
         "on_kayit_dosya": "C:/dev/_notlar/akd30/ta/KARNE_KAYIT.md"}
    for kip in ("canli", "geri", "genis"):
        satir, gunler = _oku_kip(kip)
        S = kip_ozet(satir, kurallar) if satir else {"gun": 0}
        S["gunler"] = gunler
        if kip == "canli" and satir:
            # 23.12: hüküm ön kayıttaki gibi İLK 20 canlı günle kilitli ("süre uzatılmaz"). Eskiden her akşam bütün günlerle yeniden
            # hesaplanıyordu: beklendikçe şansla "geçti" çıkabilirdi (K5 n 20 iken "hüküm yok", 31. günde n 34 "geçmedi" olmuştu).
            ilk = sorted(gunler)[:HUKUM_GUN]
            H = kip_ozet([r for r in satir if r["gun"] in set(ilk)], kurallar)["kural"] if len(gunler) > HUKUM_GUN else S["kural"]
            for kr, m in S["kural"].items():
                m["hukum"] = hukum(kr, len(ilk), H.get(kr) or {})
            S["hukum_gunleri"] = ilk
        if kip == "canli":
            S["alarmlar"] = [r for r in satir if r["kume"] == "gercek" and r["kayit"] == "alarm"][-400:]
        K[kip] = S
    CIKTI.mkdir(parents=True, exist_ok=True)
    KARNE.write_text(json.dumps(K, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    KARNE_MD.write_text(md_yaz(K), encoding="utf-8")
    return K


# ---------------------------------------------------------------- komut satırı
def _canli_gunler() -> list[str]:
    return sorted(p.stem.replace("ta_olay_", "") for p in CIKTI.glob("ta_olay_*.jsonl"))


if __name__ == "__main__":
    arg = sys.argv[1:]
    if "--geri" in arg:
        for g in [a for a in arg if a[:2] == "20"]:
            print(geri_gun(g), flush=True)
        birlestir()
    elif "--genis" in arg:
        from concurrent.futures import ProcessPoolExecutor
        gmin = int(arg[arg.index("--gun-min") + 1]) if "--gun-min" in arg else 10
        isci = int(arg[arg.index("--isci") + 1]) if "--isci" in arg else 6
        gl = tv_gunler()[gmin:]
        gl = [g for g in gl if not (GUN_DIZ["genis"] / f"{g}.json").exists()]
        with ProcessPoolExecutor(isci) as ex:
            for s in ex.map(genis_gun, gl):
                print(s, flush=True)
        birlestir()
    elif "--ozet" in arg:
        birlestir()
    else:
        gl = _canli_gunler() if "--hepsi" in arg or not arg else [a for a in arg if a[:2] == "20"]
        for g in gl:
            print(canli_gun(g), flush=True)
        K = birlestir()
        print(f"ta_karne.json: canlı {K['canli']['gun']} gün (hüküm kapısı {HUKUM_GUN})")
