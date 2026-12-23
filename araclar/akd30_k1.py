"""K1 AKD kümesi veri üreticisi (24.11.2026): kurum x hisse x gün TAM net tablosu + gün içi 30 dk profili.

Neden: akd.json yalnız her hisse-gün için İLK 5 alıcı/satıcıyı taşır; film yalnız 4 sabit kurum + en büyük oyuncuyu.
Kurum çapraz sepeti, yabancı barometresi, tekrar deseni ve gün sonu net projeksiyonu TÜM kurum satırlarını ister:
ham dakikalık seri (takas-analiz/data/raw/anlik/<GUN>/seri/<HHMM>.json, gün başından KÜMÜLATİF) bunu verir.

Girdi (yalnız okunur): TAKAS_KOK/data/raw/anlik/<GUN>/seri/*.json  {hisse: [[kurum, net_lot, net_tl], ...]}
                       TAKAS_KOK/data/raw/anlik/<GUN>/seri_hacim/<HHMM>.json {hisse: kümülatif işlem TL}
Çıktı: PORTAL/public/arsiv/akd30/k1.json (yalnız yöneticiye açık yol; yayinla.mjs döngüsü commit eder).
Biçim v1 (sayfa public/akd30-k1.js çözer; SOZLESME: _notlar/PORTAL/adaylar_2411/K1_SOZLESME.md):
  gunler [YYYY-MM-DD] artan (yalnız TAMAMLANMIŞ seans: son kayıt >= 18:00), son
  h hisse kodları, k kurum kodları, ka kısa adlar, kt tür (0 yerli, 1 yabancı banka, 2 yabancı adına aracı)
  hacim [h][gün] mn TL (kapanış kümülatif işlem)
  net [[hi, ki, [gün başına kapanış net, mn TL, 0,1]]] yalnız |net| >= 1 mn olan en az bir gün
  prof {saatler [HH:MM x17: 10:00..18:00 / 30 dk], c [[hi, ki, [gün][17 değer: o saatteki kümülatif net mn TL | null]]]}
       yalnız en az bir günde |kapanış net| >= PROF_MN olan çiftler; SIZINTI YOK: saat t değeri yalnız dakikası <= t olan kayıttan.
Kullanım: python akd30_k1.py [--cikti yol] [--kok yol]       Geri alma: bu dosya + k1.json + aksam.cmd'deki tek satır.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import sys
from pathlib import Path

KOK = Path(os.environ.get("TAKAS_KOK", "C:/dev/takas-analiz"))
CIKTI = Path(os.environ.get("AKD30_K1_CIKTI", "C:/dev/PORTAL/public/arsiv/akd30/k1.json"))
SURUM = 1
PROF_MN = 50.0            # profil: en az bir günde |kapanış net| >= 50 mn TL (projeksiyon büyük akışlar içindir)
NET_ESIK_MN = 1.0         # net tablosu: en az bir günde |net| >= 1 mn TL
SAATLER = [f"{m // 60:02d}:{m % 60:02d}" for m in range(10 * 60, 18 * 60 + 1, 30)]
TAM_SON = 18 * 60         # tamamlanmış seans: son seri kaydı >= 18:00
SERI_ALT = 9 * 60 + 50    # bundan önceki kayıtlar seans dışı/bayat
YABANCI_BANKA = {"MLB", "CIY", "DBY", "DBI", "GSI", "HSB"}   # takas_radar rol(): yabancı + MLB
YABANCI_ARACI = {"YAT", "HSY", "GLB"}                        # takas_radar rol(): "yabancı adına işlem yapan aracı" (MLB banka sayılır)

try:
    sys.path.insert(0, str(KOK))
    from takas_radar.kurum_adi import kisa_ad30 as _ad   # noqa: E402
except Exception:   # paket yoksa kod aynen görünür
    def _ad(k: str) -> str:
        return k


def dk(s: str) -> int:
    s = s.replace(":", "")
    return int(s[:2]) * 60 + int(s[2:4])


def tur(k: str) -> int:
    return 1 if k in YABANCI_BANKA else (2 if k in YABANCI_ARACI else 0)


def _oku(p: Path):
    with open(p, "r", encoding="utf-8") as f:
        return json.load(f)


def gun_oku(kok: Path, gun: str):
    """Tamamlanmış gün: ({saat_dk: {hisse: {kurum: net_tl}}}, son_hacim {hisse: tl}) ya da None."""
    kls = kok / "data" / "raw" / "anlik" / gun / "seri"
    if not kls.is_dir():
        return None
    ts = sorted(int(p.stem[:2]) * 60 + int(p.stem[2:4]) for p in kls.glob("*.json") if len(p.stem) == 4 and p.stem.isdigit())
    ts = [t for t in ts if t >= SERI_ALT]
    if not ts or ts[-1] < TAM_SON:
        return None
    return ts, kls


def seri_dosya(kls: Path, t: int) -> dict:
    d = _oku(kls / f"{t // 60:02d}{t % 60:02d}.json")
    return {h: {k: net for k, _lot, net in v} for h, v in d.items()}


def fiyat_gun(anlik_gun: Path, hisseler: list) -> list:
    """K6 (24.11.2026): hisse başına [hacim-ağırlıklı gün ort., düşük, yüksek, kapanış] (TL) ya da None.
    Kaynak fiyat_1dk.json (dakikalık fiyat) + seri_hacim (kümülatif işlem TL): VWAP = Σ(Δhacim x o anın fiyatı)/Σ Δhacim.
    Hacim adımı yoksa/sıfırsa VWAP yerine kapanış."""
    fp = anlik_gun / "fiyat_1dk.json"
    if not fp.exists():
        return [None] * len(hisseler)
    f = _oku(fp).get("f", {})
    hd = anlik_gun / "seri_hacim"
    hs = sorted((int(p.stem[:2]) * 60 + int(p.stem[2:4]), p) for p in hd.glob("*.json") if len(p.stem) == 4 and p.stem.isdigit()) if hd.is_dir() else []
    hv = [(t, _oku(p)) for t, p in hs if t >= SERI_ALT]
    out = []
    for h in hisseler:
        ser = sorted((dk(t), v) for t, v in (f.get(h) or {}).items() if v)
        if not ser:
            out.append(None)
            continue
        fy = [v for _t, v in ser]

        def px_at(m, ser=ser):
            return next((v for t, v in reversed(ser) if t <= m), ser[0][1])
        num = den = onc = 0.0
        for t, d in hv:
            c = d.get(h)
            if c is None:
                continue
            dh = c - onc
            if dh > 0:
                num += dh * px_at(t)
                den += dh
            onc = max(onc, c)
        out.append([round(num / den if den > 0 else fy[-1], 3), min(fy), max(fy), fy[-1]])
    return out


def kur(kok: Path = KOK) -> dict:
    kok = Path(kok)
    anlik = kok / "data" / "raw" / "anlik"
    gunler, veri = [], {}
    for g in sorted(p.name for p in anlik.iterdir() if p.is_dir() and len(p.name) == 10 and (p / "seri").is_dir()):
        r = gun_oku(kok, g)
        if r is None:
            continue
        ts, kls = r
        # profil saati başına en son kayıt (<= saat)
        sec = {}
        for s in SAATLER:
            m = dk(s)
            c = [t for t in ts if t <= m]
            sec[s] = c[-1] if c else None
        kapat = seri_dosya(kls, ts[-1])
        prof = {s: (seri_dosya(kls, t) if t is not None else None) for s, t in sec.items()}
        hac_p = kls.parent / "seri_hacim" / f"{ts[-1] // 60:02d}{ts[-1] % 60:02d}.json"
        hac = _oku(hac_p) if hac_p.exists() else {}
        gunler.append(g)
        veri[g] = (kapat, prof, hac)
    if not gunler:
        raise SystemExit("tamamlanmış seans günü yok")
    hisseler = sorted({h for g in gunler for h in veri[g][0]})
    kurumlar = sorted({k for g in gunler for h in veri[g][0].values() for k in h})
    hi = {h: i for i, h in enumerate(hisseler)}
    ki = {k: i for i, k in enumerate(kurumlar)}
    n = len(gunler)
    mn = lambda v: round(v / 1e6, 1)   # noqa: E731
    net, cift = [], []
    for h in hisseler:
        for k in kurumlar:
            nv = [mn(veri[g][0].get(h, {}).get(k, 0)) for g in gunler]
            if max(abs(x) for x in nv) >= NET_ESIK_MN:
                net.append([hi[h], ki[k], nv])
            if max(abs(x) for x in nv) >= PROF_MN:
                pr = []
                for g in gunler:
                    pr.append([(mn(veri[g][1][s].get(h, {}).get(k, 0)) if veri[g][1][s] is not None else None) for s in SAATLER])
                cift.append([hi[h], ki[k], pr])
    hacim = [[round(veri[g][2].get(h, 0) / 1e6) for g in gunler] for h in hisseler]
    px = [fiyat_gun(anlik / g, hisseler) for g in gunler]              # [gün][hisse]
    if Path(kok) == KOK:                                               # 24.12: bölünmeden önceki günler bugünkü pay ölçeğinde
        import hak_orani as hak
        for g, sat in zip(gunler, px):
            for i, h in enumerate(hisseler):
                if sat[i] and (c := hak.olcek(h, g, gunler[-1])) != 1:
                    sat[i] = [None if v is None else round(v * c, 3) for v in sat[i]]
    px = [[px[g][i] for g in range(n)] for i in range(len(hisseler))]  # [hisse][gün] (hacimle aynı eksen); K6 eki, eski okuyucular yoksayar
    return {"v": SURUM, "px": px, "uretim": dt.datetime.now().strftime("%Y-%m-%dT%H:%M"), "gunler": gunler, "son": gunler[-1],
            "h": hisseler, "k": kurumlar, "ka": [_ad(k) for k in kurumlar], "kt": [tur(k) for k in kurumlar],
            "hacim": hacim, "net": net, "prof": {"saatler": SAATLER, "c": cift}, "n": n}


def yaz(cikti: Path = CIKTI, kok: Path = KOK) -> dict:
    d = kur(kok)
    cikti = Path(cikti)
    cikti.parent.mkdir(parents=True, exist_ok=True)
    tmp = cikti.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    os.replace(tmp, cikti)
    return d


def main(argv=None) -> int:
    a = list(sys.argv[1:] if argv is None else argv)
    c, k = CIKTI, KOK
    if "--cikti" in a:
        c = Path(a[a.index("--cikti") + 1])
    if "--kok" in a:
        k = Path(a[a.index("--kok") + 1])
    d = yaz(c, k)
    print(f"k1.json: {d['n']} gün ({d['gunler'][0]}..{d['son']}), {len(d['h'])} hisse, {len(d['k'])} kurum, "
          f"net {len(d['net'])} satır, profil {len(d['prof']['c'])} çift, {Path(c).stat().st_size / 1024:.0f} KB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
