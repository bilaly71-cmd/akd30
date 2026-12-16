"""AKD30 ön kayıt mühür hattı (D12 · GELISIM_4x20.md:98; ayrıntı GELISIM_4x20_ayrinti.md:894-916).

Keşif ile hüküm ayrılır: her kural kartı `C:/dev/akd30/onkayit/<kart>.json` olarak yazılır, SHA-256 ile
`C:/dev/_notlar/akd30/ON_KAYIT_MUHUR.txt`'ye mühürlenir; karne yalnız `baslangic` gününden (mühürden sonra) sayar.

Alt komutlar:
  python onkayit.py yeni <kart> [--aile akd30 --deneme N --sdG bp --min-gun 20]   şablon yaz (DOLDUR alanlarıyla)
  python onkayit.py muhurle <dosya>          sha256 + ON_KAYIT_MUHUR.txt satırı (kart ise önce denetler)
  python onkayit.py dogrula                  tüm mühür satırları + kartların kaynak hash'i; bozuk varsa çıkış 1
  python onkayit.py liste                    kartlar: aile, N, kapı t, min gün, başlangıç, mühür durumu

Kurallar (istatistik):
  kapı t = max(2,5 ; √(2·ln N)), N = AİLE deneme sayısı (kural başına değil; defter `akd30` sınıfı).
  Orijinal ön kayıttaki kapı daha sıkıysa o geçerli (etkin = max); hiçbir kapı gevşetilmez.
  MDE = 2,8·sdG/√n (z 0,975 + z 0,80; karne_olcu.Z_GUC); gereken gün = (2,8·sdG/etki)².
  Deflated Sharpe: Bailey & López de Prado (2014), beklenen en büyük SR (False Strategy Theorem).
Salt standart kütüphane. Canlı modüllere dokunmaz.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import math
import os
import subprocess
import sys
from pathlib import Path
from statistics import NormalDist

AKD = Path(__file__).resolve().parents[1]
KART_DIR = Path(os.environ.get("ONKAYIT_DIR", AKD / "onkayit"))
MUHUR = Path(os.environ.get("ONKAYIT_MUHUR", "C:/dev/_notlar/akd30/ON_KAYIT_MUHUR.txt"))
Z_GUC = 2.80
KAPI_TABAN = 2.5
EULER = 0.5772156649015329
HARIC = ["2026-11-17", "2026-11-16 12:40-14:43"]   # proje kararı (karne_olcu/akd30_kitap HARIC_*)
HACIM_SATIRI = "hacim ve |r_{t−1}| kontrollü regresyonda katsayı"
DOLDUR = "DOLDUR"
_N = NormalDist()

ZORUNLU = {
    "hipotez": ["kart", "tur", "hipotez", "h0", "metrik", "birim", "ufuk", "stop", "kapi", "min_gun", "guc", "aile",
                "aile_deneme", "kapi_t", "deflated_sharpe", "hacim_kontrol", "baslangic", "muhur_tarihi", "haric", "kaynak"],
    "izleme_esigi": ["kart", "tur", "amac", "seri", "olcu", "degerlendirme", "bayrak", "yanlis_alarm", "gerekce",
                     "eylem", "baslangic", "muhur_tarihi"],
}


# ---------------------------------------------------------------- istatistik
def kapi_t(n_deneme: int) -> float:
    """max(2,5 ; √(2 ln N)): N bağımsız boş denemede beklenen en büyük |t|'nin üst yaklaşımı."""
    n = max(int(n_deneme), 1)
    return max(KAPI_TABAN, math.sqrt(2 * math.log(n))) if n > 1 else KAPI_TABAN


def beklenen_max_z(n_deneme: int) -> float:
    """E[max Z_1..N] ≈ (1−γ)Φ⁻¹(1−1/N) + γΦ⁻¹(1−1/(N·e)) (Bailey & López de Prado 2014, FST)."""
    n = max(int(n_deneme), 2)
    return (1 - EULER) * _N.inv_cdf(1 - 1 / n) + EULER * _N.inv_cdf(1 - 1 / (n * math.e))


def dsr(sr: float, T: int, n_deneme: int, carpiklik: float = 0.0, basiklik: float = 3.0,
        var_sr: float | None = None) -> dict:
    """Deflated Sharpe (periyot başına SR, T gözlem). var_sr verilmezse boş hipotez varyansı 1/(T−1).
    SR0 = √V·E[max Z]; DSR = Φ((SR−SR0)·√(T−1) / √(1 − γ3·SR + (γ4−1)/4·SR²))."""
    if T < 3:
        return {"sr0": None, "dsr": None}
    V = var_sr if var_sr is not None else 1.0 / (T - 1)
    sr0 = math.sqrt(V) * beklenen_max_z(n_deneme)
    pay = 1 - carpiklik * sr + (basiklik - 1) / 4 * sr * sr
    if pay <= 0:
        return {"sr0": sr0, "dsr": None}
    return {"sr0": sr0, "dsr": _N.cdf((sr - sr0) * math.sqrt(T - 1) / math.sqrt(pay))}


def mde(sdG: float, n: int) -> float:
    return Z_GUC * sdG / math.sqrt(n)


def gereken_gun(sdG: float, etki: float) -> int:
    return math.ceil((Z_GUC * sdG / etki) ** 2)


def etkin_kapi(kart: dict) -> float:
    """Orijinal kapı ile aile kapısının sıkı olanı (gevşetme yok)."""
    k = kart.get("kapi") or {}
    t0 = k.get("t_min") if isinstance(k, dict) else None
    tf = kapi_t(int(kart.get("aile_deneme") or 1))
    return max(tf, float(t0)) if t0 is not None else tf


# ---------------------------------------------------------------- kart
def sablon(kart: str, aile: str = "akd30", deneme: int | None = None, sdG: float | None = None, min_gun: int = 20) -> dict:
    n = deneme
    return {
        "kart": kart, "tur": "hipotez", "surum": 1,
        "hipotez": DOLDUR + ": tek yönlü H1 (mekanizma cümlesiyle)", "h0": DOLDUR + ": ort ≤ 0",
        "metrik": DOLDUR + ": TEK birincil metrik (ör. kayma-net XU030 fazlası, bp)",
        "birim": "gün portföyü tG (gün başı eşit ağırlık; karne_olcu.gun_portfoyu)",
        "ufuk": DOLDUR + ": tek birincil ufuk", "stop": DOLDUR + ": stop tanımı (yoksa 'yok')",
        "kapi": {"t_min": None, "kural": DOLDUR + ": KABUL/RED/BELİRSİZ cümlesi", "asgari": "olaylı gün ≥ 15 ve olay ≥ 30"},
        "min_gun": min_gun,
        "guc": {"sdG_bp": sdG, "n": min_gun, "mde_bp": round(mde(sdG, min_gun), 1) if sdG else None,
                "formul": "MDE = 2,8·sdG/√n"},
        "aile": aile, "aile_deneme": n if n is not None else DOLDUR,
        "kapi_t": round(kapi_t(n), 3) if n else DOLDUR,
        "deflated_sharpe": {"N": n, "beklenen_max_t": round(beklenen_max_z(n), 3) if n else None, "sr_gozlenen": None,
                            "T": None, "dsr": None, "not": "hüküm anında dsr() ile doldurulur"},
        "hacim_kontrol": HACIM_SATIRI + ": " + DOLDUR,
        "baslangic": DOLDUR + ": YYYY-AA-GG (mühürden SONRAKİ ilk işlem günü)",
        "muhur_tarihi": "", "haric": HARIC, "kaynak": DOLDUR,
    }


def _doldur_var(x) -> bool:
    if isinstance(x, dict):
        return any(_doldur_var(v) for v in x.values())
    if isinstance(x, list):
        return any(_doldur_var(v) for v in x)
    return isinstance(x, str) and DOLDUR in x


def denetle(kart: dict) -> list[str]:
    """Boş liste = mühürlenebilir."""
    tur = kart.get("tur", "hipotez")
    if tur not in ZORUNLU:
        return [f"tur bilinmiyor: {tur}"]
    hata = [f"eksik: {a}" for a in ZORUNLU[tur] if a not in kart or kart[a] in (None, "", [], {}) and a != "muhur_tarihi"]
    if _doldur_var(kart):
        hata.append("DOLDUR kalmış")
    if tur == "hipotez":
        if HACIM_SATIRI not in str(kart.get("hacim_kontrol", "")):
            hata.append("hacim kontrol satırı yok")
        try:
            if float(kart.get("min_gun", 0)) < 20:
                hata.append("min_gun < 20 (hüküm ≥ 20 işlem günü)")
        except (TypeError, ValueError):
            hata.append("min_gun sayı değil")
    b = str(kart.get("baslangic", ""))
    try:
        dt.date.fromisoformat(b[:10])
    except ValueError:
        hata.append("baslangic tarih değil")
    return hata


def kart_yolu(ad: str, kok: Path | None = None) -> Path:
    return (kok or KART_DIR) / f"{ad}.json"


def kart_oku(ad: str, kok: Path | None = None) -> dict:
    return json.loads(kart_yolu(ad, kok).read_text(encoding="utf-8"))


def sayilan_gunler(kart: dict, gunler) -> list[str]:
    """Karne yalnız baslangic ve sonrasını sayar; HARIC tam günleri çıkar (aralık dışlaması olay düzeyinde karne_olcu'da)."""
    b = str(kart["baslangic"])[:10]
    tam = {h for h in kart.get("haric", HARIC) if len(h) == 10}
    return [g for g in sorted(gunler) if g >= b and g not in tam]


# ---------------------------------------------------------------- mühür
def sha256(yol: Path) -> str:
    return hashlib.sha256(Path(yol).read_bytes()).hexdigest()


def _norm(yol) -> str:
    return str(Path(yol).resolve()).replace("\\", "/")


def muhur_satirlari(muhur: Path | None = None) -> list[dict]:
    muhur = muhur or MUHUR
    out = []
    if not muhur.exists():
        return out
    for ln in muhur.read_text(encoding="utf-8").splitlines():
        if not ln.strip() or ln.lstrip().startswith("#"):
            continue
        p = [x.strip() for x in ln.split("|")]
        if len(p) >= 3:
            out.append({"tarih": p[0], "dosya": p[1], "sha256": p[2]})
    return out


def _simdi() -> str:
    return dt.datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S %z")


def muhurle(dosya, muhur: Path | None = None, simdi: str | None = None) -> dict:
    muhur = muhur or MUHUR
    yol = Path(dosya)
    if not yol.exists():
        raise FileNotFoundError(yol)
    if yol.suffix == ".json":
        kart = json.loads(yol.read_text(encoding="utf-8"))
        hata = denetle(kart)
        if hata:
            raise ValueError("mühürlenemez: " + "; ".join(hata))
        if not kart.get("muhur_tarihi"):
            kart["muhur_tarihi"] = simdi or _simdi()
            yol.write_text(json.dumps(kart, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    h = sha256(yol)
    for s in muhur_satirlari(muhur):
        if _norm(s["dosya"]) == _norm(yol):
            if s["sha256"] == h:
                return {"durum": "zaten", "dosya": _norm(yol), "sha256": h, "tarih": s["tarih"]}
            raise ValueError(f"{yol.name} {s['tarih']} tarihinde başka hash'le mühürlü: düzeltme = YENİ dosya + yeni mühür")
    t = simdi or _simdi()
    yeni = not muhur.exists()
    muhur.parent.mkdir(parents=True, exist_ok=True)
    with muhur.open("a", encoding="utf-8") as f:
        if yeni:
            f.write("# AKD30 on kayit muhurleri: tarih-saat | dosya | sha256\n")
        f.write(f"{t} | {_norm(yol)} | {h}\n")
    return {"durum": "muhurlendi", "dosya": _norm(yol), "sha256": h, "tarih": t}


def _git_var(repo: str, commit: str) -> bool | None:
    try:
        r = subprocess.run(["git", "-C", repo, "cat-file", "-e", f"{commit}^{{commit}}"], capture_output=True, timeout=20)
        return r.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return None


def dogrula(muhur: Path | None = None, kok: Path | None = None) -> dict:
    kok = kok or KART_DIR
    sat = []
    for s in muhur_satirlari(muhur):
        p = Path(s["dosya"])
        d = "YOK" if not p.exists() else ("TAMAM" if sha256(p) == s["sha256"] else "BOZUK")
        sat.append({**s, "durum": d})
    muhurlu = {_norm(s["dosya"]) for s in sat}
    kart = []
    for p in sorted(kok.glob("*.json")) if kok.exists() else []:
        try:
            k = json.loads(p.read_text(encoding="utf-8"))
        except ValueError:
            kart.append({"kart": p.stem, "durum": "JSON BOZUK"})
            continue
        r = {"kart": k.get("kart", p.stem), "muhur": "VAR" if _norm(p) in muhurlu else "MÜHÜRSÜZ"}
        ks = k.get("kaynak_sha256")
        kyol = k.get("kaynak")
        if ks and kyol and Path(kyol).exists():
            r["kaynak"] = "TAMAM" if sha256(Path(kyol)) == ks else "BOZUK"
        km = k.get("kaynak_muhur") or {}
        if km.get("tur") == "git" and km.get("repo") and km.get("commit"):
            v = _git_var(km["repo"], km["commit"])
            r["git"] = {True: "TAMAM", False: "YOK", None: "denetlenemedi"}[v]
        kart.append(r)
    sorun = [s for s in sat if s["durum"] != "TAMAM"] + [k for k in kart if "BOZUK" in json.dumps(k, ensure_ascii=False)]
    return {"satir": sat, "kart": kart, "sorun": len(sorun)}


def liste(kok: Path | None = None, muhur: Path | None = None) -> list[dict]:
    kok = kok or KART_DIR
    muhurlu = {_norm(s["dosya"]): s for s in muhur_satirlari(muhur)}
    out = []
    for p in sorted(kok.glob("*.json")) if kok.exists() else []:
        k = json.loads(p.read_text(encoding="utf-8"))
        s = muhurlu.get(_norm(p))
        out.append({"kart": k.get("kart", p.stem), "tur": k.get("tur"), "aile": k.get("aile"), "N": k.get("aile_deneme"),
                    "kapi_t": round(etkin_kapi(k), 2) if k.get("tur") == "hipotez" and isinstance(k.get("aile_deneme"), int) else None,
                    "min_gun": k.get("min_gun"), "baslangic": k.get("baslangic"),
                    "muhur": ("TAMAM" if sha256(p) == s["sha256"] else "BOZUK") if s else "MÜHÜRSÜZ"})
    return out


# ---------------------------------------------------------------- CLI
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="AKD30 ön kayıt mühür hattı (D12)")
    alt = ap.add_subparsers(dest="komut", required=True)
    y = alt.add_parser("yeni")
    y.add_argument("kart")
    y.add_argument("--aile", default="akd30")
    y.add_argument("--deneme", type=int)
    y.add_argument("--sdG", type=float)
    y.add_argument("--min-gun", type=int, default=20)
    m = alt.add_parser("muhurle")
    m.add_argument("dosya")
    alt.add_parser("dogrula")
    alt.add_parser("liste")
    a = ap.parse_args(argv)
    if a.komut == "yeni":
        p = kart_yolu(a.kart)
        if p.exists():
            print(f"VAR: {p} (üzerine yazılmaz)")
            return 1
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(sablon(a.kart, a.aile, a.deneme, a.sdG, a.min_gun), ensure_ascii=False, indent=2) + "\n",
                     encoding="utf-8")
        print(f"YAZILDI: {p} (DOLDUR alanlarını doldur, sonra: onkayit.py muhurle {p})")
        return 0
    if a.komut == "muhurle":
        try:
            r = muhurle(a.dosya)
        except (ValueError, FileNotFoundError) as e:
            print(f"RED: {e}")
            return 1
        print(f"{r['durum'].upper()}: {r['tarih']} | {r['dosya']} | {r['sha256']}")
        return 0
    if a.komut == "dogrula":
        r = dogrula()
        for s in r["satir"]:
            print(f"{s['durum']:6} {s['tarih']} {s['dosya']}")
        for k in r["kart"]:
            print("kart  ", json.dumps(k, ensure_ascii=False))
        print(f"sorun: {r['sorun']}")
        return 1 if r["sorun"] else 0
    for k in liste():
        print(" | ".join(f"{v}" for v in k.values()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
