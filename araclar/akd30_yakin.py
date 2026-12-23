"""AKD30 "Yakın izleme" (04.11.2026, Bilal: "KCHOL'u yakın izleyeyim, her dakika kim aldı sattı, artan azalan, anlık alarm").

Saf Python; gün içi dakikalık seri dosyalarının (data/raw/anlik/<GUN>/seri/<HHMM>.json, kümülatif net lot/TL) ardışık
FARKINDAN hisse başına: son N dakikanın dakika dakika alıcı/satıcıları, 1/3/5/10/20/40 dk pencere toplamları, ivme
(son 5 dk ↔ önceki 5 dk) ve yakın izleme alarmları üretir. akd30_canli.tur() her turda çağırır; akd30_portal.py aynı tek POST'a
"yakin" olarak ekler (hisse kodu başına; ~100 KB). Hata döngüyü durdurmaz.

Ölçü: dakika akışı (TL) = Δnet_lot × o dakikanın 1 dk fiyatı (fiyat_1dk.json; yoksa ya da kapanışa denk gelmezse Δnet_TL).
Çıktı birimi: BİN TL (tamsayı). Sayfa kurum adını kendi sözlüğünden çözer (burada yalnız kod).

Alarm tipleri (yalnız son 60 dk içindekiler, en yeni önde, hisse başına ≤ 8):
  blok    buyuk ile aynı, ama aynı dakikada karşı yönde ≥ %85 büyüklükte kurum var (iki kurum arası devir; yön sinyali değil)
  buyuk   bir kurumun tek dakikalık akışı ≥ max(3 mn, 6 × hissenin o güne kadarki medyan "dakikanın en büyük kurumu")
  seri    aynı kurum aynı yönde 3 dakika üst üste ≥ 1 mn (3., 6., 9. dakikada bir kez)
  donus   kurumun son 5 dk neti ile önceki 5 dk neti zıt işaretli ve ikisi de ≥ 4 mn (alıcıdan satıcıya / tersi)
Çıktı: data/raw/akd30_pano/yakin.json
"""
from __future__ import annotations

import datetime as dt
import json
import statistics
import sys
from pathlib import Path

AKD = Path(__file__).resolve().parents[1]   # bu depo (kod)
KOK = Path(__import__("os").environ.get("TAKAS_KOK", "C:/dev/takas-analiz"))   # veri + takas_radar paketi
sys.path.insert(0, str(KOK))
CIKTI = KOK / "data/raw/akd30_pano"

DK_N = 30                      # dakika dakika tablo: son N dakika
PENCERELER = (1, 3, 5, 10, 20, 40)
PEN_TOP = 6                    # pencere başına ilk N alıcı / satıcı
DK_TOP = 3                     # dakika başına ilk N alıcı / satıcı
IVME_N = 8
BUYUK_TABAN = 3e6
BUYUK_KAT = 6.0
SERI_TABAN = 1e6
DONUS_TABAN = 4e6
ALARM_PENCERE_DK = 60
ALARM_MAX = 8
_ONBELLEK: dict[tuple, dict] = {}


def _dk(an: str) -> int:
    return int(an[:2]) * 60 + int(an[3:5]) if ":" in an else int(an[:2]) * 60 + int(an[2:4])


def _an(d: int) -> str:
    return f"{d // 60:02d}:{d % 60:02d}"


def _oku(yol: Path):
    try:
        return json.loads(yol.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _seri_oku(yol: Path) -> dict | None:
    try:
        s = yol.stat()
    except OSError:
        return None
    ks = (str(yol), s.st_mtime_ns, s.st_size)
    if ks not in _ONBELLEK:
        if len(_ONBELLEK) > 400:
            _ONBELLEK.clear()
        _ONBELLEK[ks] = _oku(yol)
    return _ONBELLEK[ks]


def _fiyat(f: dict, h: str, d: int) -> float | None:
    for i in range(4):   # 1 dk mum yoksa 3 dk geriye kadar
        v = (f.get(h) or {}).get(_an(d - i))
        if v:
            return float(v)
    return None


_FARK: dict[tuple, dict] = {}   # (gün klasörü, önceki stem, stem) → {hisse: {kurum: akış}}; geçmiş dakikanın farkı değişmez


def _fark(seri: dict, onceki: dict, fiyat_h: dict) -> dict[str, dict[str, float]]:
    out: dict[str, dict[str, float]] = {}
    for h, sat in seri.items():
        eski = {x[0]: x for x in onceki.get(h, [])}
        fiyat = fiyat_h.get(h)
        d: dict[str, float] = {}
        simdi = set()
        for kurum, lot, tl in sat:
            simdi.add(kurum)
            e = eski.get(kurum)
            v = (lot - (e[1] if e else 0)) * fiyat if fiyat else tl - (e[2] if e else 0)
            if v:
                d[kurum] = v
        for kurum, e in eski.items():   # listeden düşen (pozisyonu sıfırladı)
            if kurum not in simdi:
                v = -e[1] * fiyat if fiyat else -e[2]
                if v:
                    d[kurum] = v
        out[h] = d
    return out


def dakika_akislari(gun_dir: Path, hisseler: list[str] | None = None) -> tuple[list[str], dict[str, list[dict[str, float]]]]:
    """(anlar, {hisse: [ {kurum: TL akışı} her ardışık seri çifti için ]}); anlar[i] = i. farkın BİTİŞ dakikası (HH:MM)."""
    sd = gun_dir / "seri"
    stems = sorted(p.stem for p in sd.glob("*.json")) if sd.exists() else []
    fy = None   # fiyat dosyası yalnız yeni bir fark gerekiyorsa okunur
    anlar: list[str] = []
    akis: dict[str, list[dict[str, float]]] = {}
    onceki, onceki_st = None, None
    for st in stems:
        seri = _seri_oku(sd / f"{st}.json")
        if not isinstance(seri, dict):
            continue
        if onceki is not None:
            an = f"{st[:2]}:{st[2:]}"
            kf = (str(gun_dir), onceki_st, st)
            if kf not in _FARK:
                if fy is None:
                    fy = (_oku(gun_dir / "fiyat_1dk.json") or {}).get("f", {})
                if len(_FARK) > 600:
                    _FARK.clear()
                d = _dk(an)
                _FARK[kf] = _fark(seri, onceki, {h: _fiyat(fy, h, d) for h in seri})
            anlar.append(an)
            fark = _FARK[kf]
            for h, d in fark.items():
                if not hisseler or h in hisseler:
                    akis.setdefault(h, []).append(d)
            for h in akis:   # bu seri anında olmayan hisse: boş dakika (hizayı korur)
                if h not in fark:
                    akis[h].append({})
        onceki, onceki_st = seri, st
    return anlar, akis


def _toplam(dilim: list[dict[str, float]]) -> dict[str, float]:
    t: dict[str, float] = {}
    for d in dilim:
        for k, v in d.items():
            t[k] = t.get(k, 0.0) + v
    return t


def _bin(v: float) -> int:
    return int(round(v / 1000))


def _ilk(t: dict[str, float], n: int) -> tuple[list, list]:
    a = sorted(((k, v) for k, v in t.items() if v > 0), key=lambda x: -x[1])[:n]
    s = sorted(((k, v) for k, v in t.items() if v < 0), key=lambda x: x[1])[:n]
    return [[k, _bin(v)] for k, v in a], [[k, _bin(v)] for k, v in s]


def alarmlar(anlar: list[str], seri: list[dict[str, float]]) -> list[list]:
    """[[HH:MM, tip, kurum, bin_TL (işaretli)]] son 60 dk, en yeni önde."""
    out: list[list] = []
    tepeler: list[float] = []
    seri_say: dict[str, int] = {}
    seri_yon: dict[str, int] = {}
    son_donus: dict[str, int] = {}
    bas = max(0, len(seri) - 80)   # son 60 dk alarm + 20 dk ısınma (seri/dönüş durumu); öncesi yalnız medyan için tepe
    for i, d in enumerate(seri):
        an = anlar[i]
        tepe = max((abs(v) for v in d.values()), default=0.0)
        if i < bas:
            tepeler.append(tepe)
            continue
        poz = [t for t in tepeler if t > 0]
        med = statistics.median(poz) if len(poz) >= 10 else None
        if med is not None and d:
            k, v = max(d.items(), key=lambda x: abs(x[1]))
            if abs(v) >= max(BUYUK_TABAN, BUYUK_KAT * med):
                kars = min(0.0, *d.values()) if v > 0 else max(0.0, *d.values())   # karşı yönün en büyüğü
                blok = abs(kars) >= 0.85 * abs(v)   # aynı dakikada eşit büyüklükte karşı taraf: blok devir (iki kurum arası)
                out.append([an, "blok" if blok else "buyuk", k, _bin(v)])
        tepeler.append(tepe)
        for k in [k for k in seri_say if seri_say[k] and k not in d] + list(d):   # aynı yönde üst üste dakikalar
            v = d.get(k, 0.0)
            yon = 1 if v >= SERI_TABAN else -1 if v <= -SERI_TABAN else 0
            if yon and seri_yon.get(k) == yon:
                seri_say[k] = seri_say.get(k, 0) + 1
            else:
                seri_say[k] = 1 if yon else 0
            seri_yon[k] = yon
            if not yon:
                seri_say.pop(k, None)
            if yon and seri_say[k] in (3, 6, 9):
                out.append([an, "seri", k, _bin(_toplam(seri[i - seri_say[k] + 1:i + 1]).get(k, 0.0))])
        if i >= 9:   # dönüş: son 5 ↔ önceki 5 dk
            son, onc = _toplam(seri[i - 4:i + 1]), _toplam(seri[i - 9:i - 4])
            adaylar = [(abs(son[k]) + abs(onc[k]), k) for k in set(son) & set(onc)
                       if son[k] * onc[k] < 0 and abs(son[k]) >= DONUS_TABAN and abs(onc[k]) >= DONUS_TABAN]
            for _, k in sorted(adaylar, reverse=True)[:2]:   # dakikada en çok 2 dönüş (gürültü sınırı)
                if _dk(an) - son_donus.get(k, -99) >= 5:   # aynı kurumda 5 dk'da en çok bir
                    son_donus[k] = _dk(an)
                    out.append([an, "donus", k, _bin(son[k])])
    if not anlar:
        return []
    esik = _dk(anlar[-1]) - ALARM_PENCERE_DK
    out = [a for a in out if _dk(a[0]) >= esik]
    out.sort(key=lambda a: (-_dk(a[0]), a[1]))
    return out[:ALARM_MAX]


def hesapla(gun_dir: Path, hisseler: list[str] | None = None) -> dict | None:
    anlar, akis = dakika_akislari(gun_dir, hisseler)
    if not anlar:
        return None
    h_out: dict[str, dict] = {}
    for h, seri in akis.items():
        n = len(seri)
        dk_ = []
        for i in range(max(0, n - DK_N), n):
            a, s = _ilk(seri[i], DK_TOP)
            brut = sum(abs(v) for v in seri[i].values()) / 2
            dk_.append([anlar[i], _bin(brut), a, s])
        pen = {}
        for w in PENCERELER:
            if n >= 1:
                a, s = _ilk(_toplam(seri[max(0, n - w):]), PEN_TOP)
                pen[str(w)] = {"a": a, "s": s}
        son5, onc5 = _toplam(seri[max(0, n - 5):]), _toplam(seri[max(0, n - 10):max(0, n - 5)])
        ivme = sorted(((k, son5.get(k, 0.0), onc5.get(k, 0.0)) for k in set(son5) | set(onc5)), key=lambda x: -abs(x[1]))
        ivme = [[k, _bin(a), _bin(b)] for k, a, b in ivme[:IVME_N] if _bin(a) or _bin(b)]
        h_out[h] = {"dk": dk_, "pen": pen, "ivme": ivme, "al": alarmlar(anlar, seri)}
    return {"an": anlar[-1], "n": len(anlar), "h": h_out}


def tur(an: str) -> str:
    """akd30_canli.tur() çağırır; tek satır özet döner, hata fırlatmaz."""
    try:
        from takas_radar.anlik import _gun_dir
        v = hesapla(_gun_dir())
        if v is None:
            return "yakın: seri yok"
        CIKTI.mkdir(parents=True, exist_ok=True)
        s = json.dumps({"gun": _gun_dir().name, **v}, ensure_ascii=False, separators=(",", ":"))
        (CIKTI / "yakin.json").write_text(s, encoding="utf-8")
        return f"yakın {len(s) // 1024} KB"
    except Exception as e:  # noqa: BLE001
        return f"yakın {type(e).__name__}"


if __name__ == "__main__":
    from takas_radar.anlik import _gun_dir
    g = Path(sys.argv[1]) if len(sys.argv) > 1 else _gun_dir()
    v = hesapla(g)
    print(json.dumps(v["h"].get("KCHOL"), ensure_ascii=False)[:1500] if v else "yok")
    print(len(json.dumps(v, ensure_ascii=False, separators=(",", ":"))) // 1024, "KB", dt.datetime.now().strftime("%H:%M"))
