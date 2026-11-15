"""15.11 S2: iki ÖLÇÜM KAYDI (yalnız kayıt; sayfada gösterim yok, hüküm yok; hüküm ~04.12, >= 20 işlem günü).

(a) ilk 30 dk → son 30 dk (Gao-Han-Li-Zhou, JFE 2018 "market intraday momentum"un hisse + kurum akışı karşılığı):
    her gün, her BIST30 hissesi: önceki kapanış → 10:30 getirisi, 10:30'a kadar kurum akışı (BofA net, ilk 5 skor);
    17:30 → kapanış getirisi ve aynı penceredeki akış. XU030 aynı pencereler (fazla getiri hükümde hesaplanır).
    Çıktı: veri/olcum_ilk30_son30.jsonl (satır = gün × hisse).
(b) hisse bazlı VİOP sapması (akd30_viop hattı): gün sonu yakın / t+1 vade farkı, kesit medyanına göre göreli sapma
    (geçmiş günler: yalnız seri var); o günün viop.json'ı varsa tam sapma (beklenen taşıma + temettü düşülmüş).
    Çıktı: veri/olcum_viop_sapma.jsonl (satır = gün × pay). İleri getiri kayda YAZILMAZ (ileri bakış yok); hükümde
    spot kapanışlarla birleştirilir.

Sızıntı / bağımlılık kuralları: kayıt yalnız o günün kendi verisinden; yarım gün (seri geç başladı / erken bitti)
`yarim: true` ile işaretlenir ve satır yine yazılır (hükümde elenir). Aynı gün yeniden koşarsa o günün satırları değişir.
Girdi (yalnız okur): data/raw/anlik/<GUN>/{seri,seri_hacim}/*.json, fiyat_1dk.json; data/raw/akd30_pano/viop_seri_<GUN>.json,
viop.json. Akşam: takas-analiz/araclar/aksam.cmd satırı `akd30_olcum.py`.
Elle: C:/dev/takas-analiz/.venv/Scripts/python.exe C:/dev/akd30/araclar/akd30_olcum.py [--gun 2026-11-13 | --geri]
"""
from __future__ import annotations

import datetime as dt
import json
import statistics
import sys
from pathlib import Path

AKD = Path(__file__).resolve().parents[1]
KOK = Path(__import__("os").environ.get("TAKAS_KOK", "C:/dev/takas-analiz"))
sys.path.insert(0, str(AKD / "araclar"))
import akd30_anlik  # noqa: E402

ANLIK = KOK / "data/raw/anlik"
PANO = KOK / "data/raw/akd30_pano"
VERI = AKD / "veri"
ILK = VERI / "olcum_ilk30_son30.jsonl"
VIOP = VERI / "olcum_viop_sapma.jsonl"
SURUM = 1
ILK_BIT, SON_BAS, KAPANIS = "10:30", "17:30", "18:10"
TOL = 3   # dk


def _oku(yol: Path):
    try:
        return json.loads(yol.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def dk(an: str) -> int:
    return int(an[:2]) * 60 + int(an[-2:])


def _an(d: int) -> str:
    return f"{d // 60:02d}:{d % 60:02d}"


def fiyat_at(seri: dict | None, an: str, tol: int = TOL) -> float | None:
    if not seri:
        return None
    d = dk(an)
    for i in range(tol + 1):
        v = seri.get(_an(d - i))
        if v:
            return float(v)
    return None


def _anliklar(klasor: Path) -> dict[str, Path]:
    try:
        return {f"{p.stem[:2]}:{p.stem[2:]}": p for p in sorted(klasor.glob("*.json")) if p.stem.isdigit()}
    except OSError:
        return {}


def _anlik_at(anl: dict[str, Path], an: str, tol: int = TOL) -> tuple[str | None, dict | None]:
    """an ve en çok tol dk öncesindeki en geç anlık dosyası."""
    d = dk(an)
    ad = [a for a in anl if d - tol <= dk(a) <= d]
    if not ad:
        return None, None
    a = max(ad)
    return a, _oku(anl[a])


def _akis(s1: dict | None, s0: dict | None, h: str, hv: float) -> dict:
    """[s0, s1] arası kurum akışı (seri kümülatif): BofA net TL, ilk 5 alıcı − |ilk 5 satıcı| / hacim (%)."""
    if not s1 or h not in s1:
        return {"mlb_tl": None, "skor5": None}
    a = {k: tl for k, _l, tl in s1.get(h, [])}
    for k, _l, tl in (s0 or {}).get(h, []):
        a[k] = a.get(k, 0.0) - tl
    net = sorted(a.values())
    al = sum(x for x in net[::-1][:5] if x > 0)
    sat = sum(-x for x in net[:5] if x < 0)
    return {"mlb_tl": round(a.get("MLB", 0.0)), "skor5": round((al - sat) / hv * 100, 2) if hv else None}


def _g(p1: float | None, p0: float | None) -> float | None:
    return round((p1 / p0 - 1) * 100, 3) if p1 and p0 else None


def ilk30_son30(gun: str) -> list[dict]:
    g = ANLIK / gun
    fd = _oku(g / "fiyat_1dk.json") or {}
    f, onc = fd.get("f") or {}, fd.get("onceki") or {}
    seri, hac = _anliklar(g / "seri"), _anliklar(g / "seri_hacim")
    if not seri or not f:
        return []
    a_ilk, s_ilk = _anlik_at(seri, ILK_BIT)
    a_son0, s_son0 = _anlik_at(seri, SON_BAS)
    a_son = max(a for a in seri if dk(a) <= dk(KAPANIS) + 5)
    s_son = _oku(seri[a_son])
    _, h_ilk = _anlik_at(hac, ILK_BIT)
    _, h_son0 = _anlik_at(hac, SON_BAS)
    h_son = _oku(hac[max(hac)]) if hac else None
    bas = min(seri)
    neden = []
    if dk(bas) > dk("10:05"):
        neden.append(f"seri {bas}'de başladı")
    if not a_ilk:
        neden.append("10:30 anlığı yok")
    if not a_son0:
        neden.append("17:30 anlığı yok")
    if dk(a_son) < dk("18:00"):
        neden.append(f"seri {a_son}'de bitti")
    xu = f.get("XU030")
    xu_son_an = max(xu) if xu else None
    out = []
    for h in akd30_anlik.BIST30:
        s = f.get(h)
        if not s:
            continue
        son_an = max(s)
        hv_i = (h_ilk or {}).get(h) or 0
        hv_s = ((h_son or {}).get(h) or 0) - ((h_son0 or {}).get(h) or 0)
        r = {"surum": SURUM, "gun": gun, "hisse": h, "yarim": bool(neden), "neden": "; ".join(neden) or None,
             "an_ilk": a_ilk, "an_son0": a_son0, "an_son": a_son,
             "onceki": onc.get(h), "p_1030": fiyat_at(s, ILK_BIT), "p_1730": fiyat_at(s, SON_BAS), "p_kapanis": float(s[son_an]),
             "kapanis_an": son_an,
             "ilk30_getiri": _g(fiyat_at(s, ILK_BIT), onc.get(h)), "son30_getiri": _g(float(s[son_an]), fiyat_at(s, SON_BAS)),
             "xu_ilk30": _g(fiyat_at(xu, ILK_BIT), onc.get("XU030")) if xu else None,
             "xu_son30": _g(float(xu[xu_son_an]), fiyat_at(xu, SON_BAS)) if xu else None,
             "hacim_ilk30": round(hv_i) if hv_i else None, "hacim_son30": round(hv_s) if hv_s > 0 else None}
        i, sn = _akis(s_ilk, None, h, hv_i), _akis(s_son, s_son0, h, hv_s)
        r.update({"mlb_ilk30_tl": i["mlb_tl"], "skor5_ilk30": i["skor5"], "mlb_son30_tl": sn["mlb_tl"], "skor5_son30": sn["skor5"]})
        out.append(r)
    return out


def viop_sapma(gun: str) -> list[dict]:
    vs = _oku(PANO / f"viop_seri_{gun}.json")
    if not vs:
        return []
    vj = _oku(PANO / "viop.json") or {}
    tam = {r["k"]: r for r in (vj.get("satir") or [])} if vj.get("gun") == gun else {}
    son = {k: v[-1] for k, v in vs.items() if v}
    pay = [k for k in son if k != "XU030" and son[k][1] is not None]
    med = statistics.median(son[k][1] for k in pay) if pay else None
    f = (_oku(ANLIK / gun / "fiyat_1dk.json") or {}).get("f") or {}
    out = []
    for k, (an, fy, f2) in sorted(son.items()):
        t = tam.get(k) or {}
        v0 = (t.get("v") or [{}])[0]
        sp = f.get(k)
        out.append({"surum": SURUM, "gun": gun, "k": k, "an": an, "yarim": dk(an) < dk("18:00"),
                    "fark_yakin": fy, "fark_t1": f2, "fark_med": None if med is None or k == "XU030" else round(med, 3),
                    "sapma_rel": None if med is None or fy is None or k == "XU030" else round(fy - med, 3),
                    "sapma": v0.get("sapma"), "beklenen": v0.get("beklenen"), "vade": v0.get("kod"), "vade_gun": v0.get("gun"),
                    "tem": bool(t.get("tem")) if t else None,
                    "spot": t.get("spot") or (float(sp[max(sp)]) if sp else None)})
    return out


def yaz(yol: Path, gun: str, satirlar: list[dict]) -> int:
    """Gün satırlarını değiştir (idempotent), tarih sırasıyla yaz."""
    eski = []
    if yol.exists():
        for s in yol.read_text(encoding="utf-8").splitlines():
            try:
                r = json.loads(s)
            except ValueError:
                continue
            if r.get("gun") != gun:
                eski.append(r)
    hepsi = sorted(eski + satirlar, key=lambda r: (r["gun"], r.get("hisse") or r.get("k") or ""))
    yol.parent.mkdir(parents=True, exist_ok=True)
    yol.write_text("".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) + "\n" for r in hepsi), encoding="utf-8")
    return len(satirlar)


def calis(gun: str) -> str:
    a, b = ilk30_son30(gun), viop_sapma(gun)
    na = yaz(ILK, gun, a) if a else 0
    nb = yaz(VIOP, gun, b) if b else 0
    y = sum(1 for r in a if r["yarim"])
    return f"olcum {gun}: ilk30-son30 {na} satir" + (f" (yarim: {a[0]['neden']})" if y else "") + f" · viop {nb} satir"


def gunler() -> list[str]:
    g = {p.name for p in ANLIK.iterdir() if p.is_dir() and (p / "seri").is_dir()} if ANLIK.exists() else set()
    g |= {p.stem.replace("viop_seri_", "") for p in PANO.glob("viop_seri_*.json")}
    return sorted(g)


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--gun", default=None)
    ap.add_argument("--geri", action="store_true", help="eldeki tüm günleri yeniden yaz (geri doldurma)")
    x = ap.parse_args()
    for g_ in (gunler() if x.geri else [x.gun or dt.date.today().isoformat()]):
        try:
            print(calis(g_))
        except Exception as e:  # noqa: BLE001  (akşam hattı durmasın)
            print(f"olcum {g_} hata {type(e).__name__}: {str(e)[:150]}")
