"""Günün filmi (S4, 15.11.2026): tamamlanmış bir seansı 5 dk'lık karelere böler; sayfa /akd30-film oynatır.

Girdi (yalnız okunur, canlı dosyalara yazılmaz):
  TAKAS_KOK/data/raw/anlik/<GUN>/seri/<HHMM>.json   {hisse: [[kurum, net_lot, net_tl], ...]} gün başından KÜMÜLATİF
  TAKAS_KOK/data/raw/anlik/<GUN>/seri_hacim/<HHMM>.json {hisse: kümülatif işlem TL}   (yalnız günün olayı kuralı için)
  TAKAS_KOK/data/raw/anlik/<GUN>/fiyat_1dk.json     {"f": {hisse: {"HH:MM": fiyat}}, "onceki": {hisse: önceki kapanış}}
  TAKAS_KOK/data/raw/akd30_karne/<GUN>.json        {"sonuclar": [{an, tip, hisse, kurum, kurum_adi, onem}, ...]}  (alarm dakikaları)
Çıktı: PORTAL/public/arsiv/akd30/film/<GUN>.json + index.json  (/arsiv/akd30/* yalnız yöneticiye açık: kurum bazlı AKD
  tekrar yayınlanamaz, src/worker.js:190. yayinla.mjs döngüsü public/arsiv'i commit edip canlıya taşır.)

SIZINTI KURALI: kare k (saat t_k) YALNIZ dakikası <= t_k olan kayıtlardan kurulur (seri, fiyat, alarm). Test:
  tests/test_akd30_film.py veriyi T'de kesip T'ye kadarki karelerin birebir aynı kaldığını sınar.
Biçim (v1, dizi-dizi, delta kodlu; sayfa akd30-film.js çözer):
  t0 "09:55", adim 5, n kare sayısı; h hisse kodları; k kurum kodları, ka kısa adları;
  p[hisse]  fiyat % x100 (bp), delta;  p0[hisse] ilk geçerli kare (öncesi fiyat yok)
  bk/sk[hisse] en büyük net alıcı/satıcı kurum indeksi (-1 yok), ham;  bn/sn[hisse] net, 0,1 mn TL, delta
  m[hisse]  BofA (MLB) net, 0,1 mn TL, delta;  x XU030 % bp delta;  sa kare başına seri kaydının dakikası (delta; -1 kayıt yok)
  o olaylar [dk (t0'dan dakika), hisse_i (-1 piyasa), kurum_i (-1), tip_i, onem 0/1/2];  ot tip etiketleri
  go günün olayı (kapanış bilgisi; yalnız çubukta işaret) {dk, hisse_i, kurum_i, tur, metin} ya da null
Kullanım: python akd30_film.py [GUN ...] [--hepsi]   (gün yoksa: seri klasörü olan, tamamlanmış en son gün)
Geri alma: bu dosya + tests/test_akd30_film.py + aksam.cmd'deki tek satır; çıktı klasörü public/arsiv/akd30/film.
"""
from __future__ import annotations

import bisect
import datetime as dt
import gzip
import json
import os
import sys
from pathlib import Path

KOK = Path(os.environ.get("TAKAS_KOK", "C:/dev/takas-analiz"))
CIKTI = Path(os.environ.get("AKD30_FILM_CIKTI", "C:/dev/PORTAL/public/arsiv/akd30/film"))
SURUM = 1
T0, T1, ADIM = 9 * 60 + 55, 18 * 60 + 15, 5
SERI_ALT = 9 * 60 + 50          # bundan önceki seri kayıtları seans dışı/bayat (05.11'de 07:53 kaydı var): kullanılmaz
OLAY_ESIK = 5.0                 # SOZLESME §5 gunun_olayi: |fiyat| >= %5 ya da |kurum net / hacim| >= %5
TIP_AD = {"satis_alisa": "satan geri alıyor", "alis_satisa": "alan geri satıyor", "ani_alis": "ani alım",
          "ani_satis": "ani satış", "piyasa_donusu": "piyasa dönüşü", "faz_degisimi": "faz değişimi",
          "ayrisma": "akış-fiyat ayrışması", "ta_akd": "teknik × akış", "ta": "teknik"}
ONEM = {"dusuk": 0, "orta": 1, "yuksek": 2}

try:
    sys.path.insert(0, str(KOK))
    from takas_radar.kurum_adi import kisa_ad30 as _ad   # noqa: E402
except Exception:   # paket yoksa kod aynen görünür
    def _ad(k: str) -> str:
        return k


def dk(s: str) -> int:
    s = s.replace(":", "")
    return int(s[:2]) * 60 + int(s[2:4])


def saat(m: int) -> str:
    return f"{m // 60:02d}:{m % 60:02d}"


def kareler() -> list[int]:
    return list(range(T0, T1 + 1, ADIM))


def _json(p: Path):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def gunler(kok: Path = KOK) -> list[str]:
    a = kok / "data/raw/anlik"
    if not a.is_dir():
        return []
    return sorted(p.name for p in a.iterdir()
                  if p.is_dir() and (p / "seri").is_dir() and (p / "fiyat_1dk.json").exists())


def _seri_index(klasor: Path, kesik: int | None) -> tuple[list[int], dict[int, Path]]:
    yol = {}
    if klasor.is_dir():
        for p in klasor.glob("*.json"):
            try:
                m = dk(p.stem)
            except ValueError:
                continue
            if m >= SERI_ALT and (kesik is None or m <= kesik):
                yol[m] = p
    return sorted(yol), yol


def _onceki_kayit(anlar: list[int], t: int) -> int | None:
    i = bisect.bisect_right(anlar, t) - 1
    return anlar[i] if i >= 0 else None


def _delta(a: list[int]) -> list[int]:
    return [a[0]] + [a[i] - a[i - 1] for i in range(1, len(a))] if a else []


def _mn10(tl: float) -> int:
    return int(round(tl / 1e5))


def uret(gun: str, kok: Path = KOK, kesik: int | None = None) -> dict | None:
    """Günün filmi. kesik (dakika) verilirse o dakikadan SONRAKİ her kayıt yok sayılır (sızıntı testi)."""
    g = kok / "data/raw/anlik" / gun
    fj = _json(g / "fiyat_1dk.json") or {}
    fseri, onceki = fj.get("f") or {}, fj.get("onceki") or {}
    s_anlar, s_yol = _seri_index(g / "seri", kesik)
    if not s_anlar:
        return None
    h_anlar, h_yol = _seri_index(g / "seri_hacim", kesik)
    K = kareler()
    # kare başına: o ana kadarki son seri kaydı (bilinmeyen gelecek yok)
    s_kare = [_onceki_kayit(s_anlar, t) for t in K]
    onbellek: dict[int, dict] = {}

    def seri(m):
        if m not in onbellek:
            onbellek[m] = _json(s_yol[m]) or {}
        return onbellek[m]

    hisseler = sorted({h for m in set(x for x in s_kare if x is not None) for h in seri(m)} & set(onceki) - {"XU030"})
    kurumlar: list[str] = []
    ki: dict[str, int] = {}

    def kidx(k):
        if k not in ki:
            ki[k] = len(kurumlar)
            kurumlar.append(k)
        return ki[k]

    def fiyat_dizi(h):
        d = fseri.get(h) or {}
        an = sorted((dk(a), v) for a, v in d.items() if v and (kesik is None or dk(a) <= kesik))
        mins = [a for a, _ in an]
        o = onceki.get(h)
        out = []
        for t in K:
            j = bisect.bisect_right(mins, t) - 1
            out.append(None if (j < 0 or not o) else int(round((an[j][1] / o - 1) * 1e4)))
        return out

    P, P0, BK, BN, SK, SN, M = [], [], [], [], [], [], []
    for h in hisseler:
        pd = fiyat_dizi(h)
        p0 = next((i for i, v in enumerate(pd) if v is not None), len(K))
        pd = [v if v is not None else 0 for v in pd]
        bk, bn, sk, sn, mm = [], [], [], [], []
        for m in s_kare:
            rows = seri(m).get(h) if m is not None else None
            if not rows:
                bk.append(-1); bn.append(0); sk.append(-1); sn.append(0); mm.append(0)
                continue
            al = max(rows, key=lambda r: r[2])
            sa = min(rows, key=lambda r: r[2])
            ml = next((r[2] for r in rows if r[0] == "MLB"), 0)
            bk.append(kidx(al[0]) if al[2] > 0 else -1); bn.append(_mn10(al[2]) if al[2] > 0 else 0)
            sk.append(kidx(sa[0]) if sa[2] < 0 else -1); sn.append(_mn10(sa[2]) if sa[2] < 0 else 0)
            mm.append(_mn10(ml))
        P.append(_delta(pd)); P0.append(p0); BK.append(bk); BN.append(_delta(bn))
        SK.append(sk); SN.append(_delta(sn)); M.append(_delta(mm))
    xu = fiyat_dizi("XU030") if "XU030" in onceki else [None] * len(K)
    x0 = next((i for i, v in enumerate(xu) if v is not None), len(K))
    xu = [v if v is not None else 0 for v in xu]

    # olaylar: alarm arşivi (dakikası belli; sayfa yalnız dk <= kare olanı karede gösterir)
    ot: list[str] = []
    oti: dict[str, int] = {}
    olay, gor = [], set()
    ka = _json(kok / "data/raw/akd30_karne" / f"{gun}.json") or {}
    for a in ka.get("sonuclar") or []:
        try:
            m = dk(a["an"])
        except (KeyError, ValueError, TypeError):
            continue
        if kesik is not None and m > kesik:
            continue
        tip = a.get("tip") or "?"
        hi = hisseler.index(a["hisse"]) if a.get("hisse") in hisseler else -1
        kr = a.get("kurum") or ""
        kri = kidx(kr) if kr and len(kr) <= 4 else -1
        anahtar = (m, hi, kri, tip)
        if anahtar in gor:
            continue
        gor.add(anahtar)
        if tip not in oti:
            oti[tip] = len(ot)
            ot.append(tip)
        olay.append([m - T0, hi, kri, oti[tip], ONEM.get(a.get("onem"), 1)])
    olay.sort()

    go = gunun_olayi(hisseler, K, s_kare, seri, h_anlar, h_yol, P, P0, kidx)
    son_seri = s_anlar[-1]
    return {"v": SURUM, "gun": gun, "t0": saat(T0), "adim": ADIM, "n": len(K),
            "h": hisseler, "k": kurumlar, "ka": [_ad(k) for k in kurumlar],
            "p": P, "p0": P0, "bk": BK, "bn": BN, "sk": SK, "sn": SN, "m": M,
            "x": _delta(xu), "x0": x0,
            "sa": _delta([(m - T0) if m is not None else -1 for m in s_kare]),
            "o": olay, "ot": ot, "ota": [TIP_AD.get(t, t) for t in ot], "go": go,
            "son": saat(son_seri), "uretim": dt.datetime.now().strftime("%Y-%m-%dT%H:%M")}


def _geri(d: list[int]) -> list[int]:
    out, s = [], 0
    for v in d:
        s += v
        out.append(s)
    return out


def gunun_olayi(hisseler, K, s_kare, seri, h_anlar, h_yol, P, P0, kidx) -> dict | None:
    """SOZLESME §5 kuralı, kapanış verisiyle seçilir; dakika = koşulun ilk sağlandığı kare (o kareye kadarki veriyle)."""
    if not hisseler:
        return None
    son = len(K) - 1
    hacim_son = _json(h_yol[h_anlar[-1]]) if h_anlar else {}
    aday = None
    for i, h in enumerate(hisseler):
        p = _geri(P[i])
        pct = p[son] / 100 if P0[i] <= son else 0.0
        rows = seri(s_kare[son]).get(h) if s_kare[son] is not None else None
        kur, kn, oran = None, 0.0, 0.0
        hv = (hacim_son or {}).get(h) or 0
        if rows and hv:
            r = max(rows, key=lambda r: abs(r[2]))
            kur, kn, oran = r[0], r[2], abs(r[2]) / hv * 100
        fiyat_ok, kurum_ok = abs(pct) >= OLAY_ESIK, oran >= OLAY_ESIK
        if not (fiyat_ok or kurum_ok):
            continue
        guc = max(abs(pct), oran)
        if aday is None or guc > aday[0]:
            aday = (guc, i, h, pct, kur, kn, oran, fiyat_ok, kurum_ok)
    if aday is None:
        return None
    _, i, h, pct, kur, kn, oran, fiyat_ok, kurum_ok = aday
    tur = "ikisi" if fiyat_ok and kurum_ok else ("fiyat" if fiyat_ok else "kurum")
    p = _geri(P[i])
    ilk = None
    for j in range(len(K)):
        f_ok = j >= P0[i] and abs(p[j]) / 100 >= OLAY_ESIK
        k_ok = False
        if kurum_ok and s_kare[j] is not None and h_anlar:
            hm = _onceki_kayit(h_anlar, K[j])
            hv = (_json(h_yol[hm]) or {}).get(h) if hm is not None else None
            r = next((r for r in seri(s_kare[j]).get(h) or [] if r[0] == kur), None)
            k_ok = bool(hv and r and abs(r[2]) / hv * 100 >= OLAY_ESIK)
        if (fiyat_ok and f_ok) or k_ok:
            ilk = j
            break
    if ilk is None:
        ilk = son
    isaret = lambda v: "+" if v >= 0 else "−"   # noqa: E731
    parca = []
    if fiyat_ok:
        parca.append(f"fiyat {isaret(pct)}%{abs(pct):.2f}".replace(".", ","))
    if kur:
        mn = f"{abs(kn) / 1e6:,.0f}".replace(",", ".")
        parca.append(f"{_ad(kur)} {isaret(kn)}{mn} mn TL net, gün hacmine oranı %{oran:.0f}")
    return {"dk": K[ilk] - T0, "hisse": i, "kurum": kidx(kur) if kur else -1, "tur": tur,
            "metin": f"{h}: " + " · ".join(parca)}


def yaz(gun: str, film: dict, cikti: Path = CIKTI) -> tuple[bool, int, int]:
    cikti.mkdir(parents=True, exist_ok=True)
    film = dict(film)
    uretim = film.pop("uretim", None)
    yol = cikti / f"{gun}.json"
    eski = _json(yol)
    if eski:
        eski.pop("uretim", None)
    govde_ayni = eski == film
    film["uretim"] = (eski or {}).get("uretim") if govde_ayni else uretim
    metin = json.dumps(film, ensure_ascii=False, separators=(",", ":"))
    if not govde_ayni:
        yol.write_text(metin, encoding="utf-8")
    b = metin.encode("utf-8")
    return not govde_ayni, len(b), len(gzip.compress(b, 9))


def index_yaz(cikti: Path = CIKTI) -> list[dict]:
    satir = []
    for p in sorted(cikti.glob("20??-??-??.json"), reverse=True):
        d = _json(p)
        if not d:
            continue
        b = p.read_bytes()
        bos = sum(1 for v in _geri(d["sa"]) if v < 0)
        satir.append({"gun": d["gun"], "n": d["n"], "son": d.get("son"), "olay": len(d.get("o") or []),
                      "go": (d.get("go") or {}).get("metin"), "bos_kare": bos,
                      "kb_gz": round(len(gzip.compress(b, 9)) / 1024, 1)})
    metin = json.dumps({"v": SURUM, "gunler": satir}, ensure_ascii=False, separators=(",", ":"))
    yol = cikti / "index.json"
    if not yol.exists() or yol.read_text(encoding="utf-8") != metin:
        yol.write_text(metin, encoding="utf-8")
    return satir


def tamam_mi(gun: str, simdi: dt.datetime | None = None) -> bool:
    """Yalnız tamamlanmış günler: bugün 18:20'den önce üretilmez (seans içi canlı kare kapsam dışı)."""
    simdi = simdi or dt.datetime.now()
    return gun < simdi.strftime("%Y-%m-%d") or simdi.hour * 60 + simdi.minute >= 18 * 60 + 20


def main(argv: list[str]) -> int:
    hepsi = gunler()
    if "--hepsi" in argv:
        hedef = hepsi
    else:   # argümansız (aksam.cmd): son gün + çıktısı hiç olmayan günler (kaçan akşam kendiliğinden telafi edilir)
        hedef = [a for a in argv if a[:2] == "20"] or sorted({*hepsi[-1:], *(g for g in hepsi if not (CIKTI / f"{g}.json").exists())})
    hedef = [g for g in hedef if tamam_mi(g)]
    for g in hedef:
        f = uret(g)
        if not f:
            print(f"akd30_film {g}: seri yok, atlandı")
            continue
        yeni, b, gz = yaz(g, f)
        print(f"akd30_film {g}: {len(f['h'])} hisse, {f['n']} kare, {len(f['o'])} olay, {b // 1024} KB ({gz // 1024} KB gzip)"
              + ("" if yeni else " (aynı)"))
    satir = index_yaz()
    print(f"akd30_film index: {len(satir)} gün")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
