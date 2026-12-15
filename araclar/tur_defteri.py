"""B02 tur defteri özeti (16.12.2026): akd30_canli.py her turda veri/tur_defteri.jsonl'e TEK satır yazar; bu betik günlük
p50/p95 tur süresi, boşluk / devir / yeniden başlama dakikası ve portal başarı oranını tek komutla verir.

Kullanım (yalnız standart kütüphane; herhangi bir python, canlı sürece dokunmaz, yalnız okur):
  python araclar/tur_defteri.py                     son 5 gün
  python araclar/tur_defteri.py --gun 2026-12-16    tek gün
  python araclar/tur_defteri.py --son 10 --json     makine okur
  python araclar/tur_defteri.py --ta                + ta_bolge log'undan gün başına veri kaynağı sayımı (A07: yahoo düşüşü)
Satır (akd30_canli.tur_defteri_yaz): {"t": tur başı ISO (tarihli), "sn": tur süresi, "hisse": dolu hisse, "hata": boş/hatalı
  hisse, "portal": gonder() ok, "portal_not": hata metni (yalnız ok değilken), "bas": surec|devir|hata (yalnız o olaydan
  sonraki ilk turda), "adim": {adım: sn} (>=0,05 sn olanlar; saglik_tur.jsonl ile aynı adım adları)}
Tanımlar: boşluk dk = ardışık iki tur başı arasındaki sürenin --aralik'ı aşan kısmı (aralığın yarısını aşan taşmalar; saniye
  kayması sayılmaz) toplamı = kaçan tur dakikası; devir dk / yeniden dk = bu boşluğun "bas" devir / surec+hata turuyla biten
  payı (günün ilk turu sayılmaz); portal % = portal true / tur. Yüzdelik doğrusal aradeğerleme.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
from collections import Counter
from pathlib import Path

AKD = Path(__file__).resolve().parents[1]
DEFTER = AKD / "veri" / "tur_defteri.jsonl"
TA_LOG = AKD / "logs" / "akd30_ta_bolge.log"
_TA_BAS = re.compile(r"^gün (\d{4}-\d{2}-\d{2}) üretim ")
_TA_SEM = re.compile(r"^([A-Z0-9]+) \S+ \[([^\]]*)\] bölge ")


def oku(yol: Path = DEFTER) -> list[dict]:
    """Bozuk / yarım satırı atlar (süreç yazarken kesilmiş olabilir)."""
    out = []
    try:
        with open(yol, encoding="utf-8") as fh:
            for s in fh:
                try:
                    d = json.loads(s)
                    dt.datetime.fromisoformat(d["t"])
                    float(d["sn"])
                except (ValueError, KeyError, TypeError):
                    continue
                out.append(d)
    except OSError:
        return []
    return out


def yuzdelik(xs: list[float], q: float) -> float | None:
    if not xs:
        return None
    s = sorted(xs)
    i = (len(s) - 1) * q
    a = int(i)
    b = min(a + 1, len(s) - 1)
    return s[a] + (s[b] - s[a]) * (i - a)


def _r(x, n=1):
    return None if x is None else round(x, n)


def gun_ozet(satir: list[dict], aralik_dk: float = 1.0) -> dict:
    satir = sorted(satir, key=lambda d: d["t"])
    n = len(satir)
    sn = [float(d["sn"]) for d in satir]
    adim_sn = aralik_dk * 60
    bosluk = devir = yeniden = 0.0
    onceki = None
    for d in satir:
        t = dt.datetime.fromisoformat(d["t"])
        if onceki is not None:
            fazla = (t - onceki).total_seconds() - adim_sn
            if fazla > adim_sn / 2:
                bosluk += fazla
                if d.get("bas") == "devir":
                    devir += fazla
                elif d.get("bas") in ("surec", "hata"):
                    yeniden += fazla
        onceki = t
    adim: dict[str, list[float]] = {}
    for d in satir:
        for k, v in (d.get("adim") or {}).items():
            adim.setdefault(k, []).append(float(v))
    adim_p95 = {k: yuzdelik(v + [0.0] * (n - len(v)), 0.95) for k, v in adim.items()}   # yazılmayan adım = 0 sn
    return {"gun": satir[0]["t"][:10] if satir else None, "tur": n,
            "ilk": satir[0]["t"][11:16] if satir else None, "son": satir[-1]["t"][11:16] if satir else None,
            "p50_sn": _r(yuzdelik(sn, 0.5)), "p95_sn": _r(yuzdelik(sn, 0.95)), "max_sn": _r(max(sn) if sn else None),
            "yavas_120": sum(1 for x in sn if x >= 120),
            "bosluk_dk": _r(bosluk / 60), "devir_dk": _r(devir / 60), "yeniden_dk": _r(yeniden / 60),
            "devir_say": sum(1 for d in satir if d.get("bas") == "devir"),
            "yeniden_say": sum(1 for i, d in enumerate(satir) if d.get("bas") in ("surec", "hata") and i > 0),
            "portal_ok_yuzde": _r(100 * sum(1 for d in satir if d.get("portal")) / n) if n else None,
            "hatali_tur": sum(1 for d in satir if d.get("hata")),
            "agir_adim_p95": {k: _r(v) for k, v in sorted(adim_p95.items(), key=lambda x: -x[1])[:3]}}


def ta_say(yol: Path = TA_LOG) -> dict[str, dict]:
    """ta_bolge log'u -> {gün: koşu, etiket sayımı, yahoo'lu satır, Yahoo uyarıları}. Uyarılar (stderr) özet başlığından önce
    basılır: bir sonraki 'gün … üretim' başlığının gününe yazılır."""
    gunler: dict[str, dict] = {}
    cur = None
    bek_tvsiz = bek_seri = 0
    with open(yol, encoding="utf-8", errors="replace") as fh:
        for s in fh:
            if "Yahoo'ya düşüldü" in s:
                bek_tvsiz += 1
                continue
            if "Yahoo kullanıldı" in s:
                bek_seri += 1
                continue
            m = _TA_BAS.match(s)
            if m:
                cur = gunler.setdefault(m.group(1), {"kosu": 0, "etiket": Counter(), "uyari_tvsiz": 0, "uyari_seri": 0})
                cur["kosu"] += 1
                cur["uyari_tvsiz"] += bek_tvsiz
                cur["uyari_seri"] += bek_seri
                bek_tvsiz = bek_seri = 0
                continue
            m = _TA_SEM.match(s)
            if m and cur is not None:
                cur["etiket"][m.group(2)] += 1
    for g in gunler.values():
        g["yahoo_satir"] = sum(v for k, v in g["etiket"].items() if "yahoo" in k)
        g["etiket"] = dict(g["etiket"])
    return gunler


def satir_yaz(o: dict) -> str:
    agir = " · ".join(f"{k} {v}" for k, v in o["agir_adim_p95"].items())
    return (f"{o['gun']} {o['ilk']}-{o['son']}  tur {o['tur']}  p50 {o['p50_sn']} sn  p95 {o['p95_sn']} sn  max {o['max_sn']}"
            f"  >=120sn {o['yavas_120']} | boşluk {o['bosluk_dk']} dk (devir {o['devir_dk']} dk/{o['devir_say']} kez,"
            f" yeniden {o['yeniden_dk']} dk/{o['yeniden_say']} kez) | portal %{o['portal_ok_yuzde']}"
            f" | hatalı tur {o['hatali_tur']} | ağır adım p95: {agir or '-'}")


def main(argv: list[str] | None = None) -> int:
    try:
        sys.stdout.reconfigure(errors="replace")
    except Exception:  # noqa: BLE001
        pass
    ap = argparse.ArgumentParser(description="AKD30 tur defteri özeti (B02)")
    ap.add_argument("--gun", help="YYYY-AA-GG (varsayılan: son --son gün)")
    ap.add_argument("--son", type=int, default=5)
    ap.add_argument("--aralik", type=float, default=1.0, help="döngü aralığı dk (görev: 1)")
    ap.add_argument("--yol", type=Path, default=DEFTER)
    ap.add_argument("--ta", action="store_true", help="ta_bolge log'undan gün başına veri kaynağı sayımı")
    ap.add_argument("--ta-log", type=Path, default=TA_LOG)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    gunler: dict[str, list[dict]] = {}
    for d in oku(a.yol):
        gunler.setdefault(d["t"][:10], []).append(d)
    secili = [a.gun] if a.gun else sorted(gunler)[-a.son:]
    ozet = [gun_ozet(gunler[g], a.aralik) for g in secili if g in gunler]
    ta: dict[str, dict] = {}
    if a.ta:
        try:
            tum = ta_say(a.ta_log)
            ta = {g: tum[g] for g in ([a.gun] if a.gun else sorted(tum)[-a.son:]) if g in tum}
        except OSError as e:
            print(f"ta_bolge log okunamadı: {e}")
    if a.json:
        print(json.dumps({"tur": ozet, "ta": ta}, ensure_ascii=False))
        return 0
    if not ozet:
        print(f"tur defterinde bu gün(ler) yok: {a.yol}")
    for o in ozet:
        print(satir_yaz(o))
    for g, t in ta.items():
        et = ", ".join(f"{k} {v}" for k, v in sorted(t["etiket"].items(), key=lambda x: -x[1]))
        print(f"{g} ta_bolge koşu {t['kosu']} | etiket: {et or '-'} | yahoo'lu satır {t['yahoo_satir']}"
              f" | uyarı: tvsiz Yahoo'ya düşüldü {t['uyari_tvsiz']}, seri Yahoo kullanıldı {t['uyari_seri']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
