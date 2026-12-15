"""S5 PS = "patlama sonumu" GOLGE karnesi (16.11.2026).

Backtest (C:/dev/_notlar/akd30/backtest_1511/RAPOR.md, D1) maliyeti asan tek adayi buldu:
  15 dk hacim hizi >= 3x gun ici ortalama hiz  VE  son 15 dk XU030'a gore getiri >= +%0,5
  -> sonraki 60 dk negatif fazla getiri (BIST30 -39 bp t 2,95; bagimsiz 70 hisse -24 bp t 2,14, 9/10 gun).
Bu betik o kurali gun icinde dakika verisinden uretir ve GOLGE olarak karneler. CANLI KURALI DEGISTIRMEZ,
siteye/portala bagli degildir; hukum >= 20 islem gunu (yaklasik 04.12), o zamana kadar etiket "ipucu".

Sizinti (look-ahead) yok, yapisal olarak: karar() dizileri m anina kadar DILIMLER (P[:m+1]) ve ancak sonra karar
verir; sonuc() girisi m+1 dakikasinda alir, cikisi m+1+60. tests/test_akd30_ps.py bunu test eder.

Hacim soku (vr) tanimi bt1511_dakika.py:105-109 (G bolumu) ve bt1511_sinyal.py:40-42 ile aynidir; yeniden turetilmedi.
Fazla getiri / gun kumeli t deseni gunici_ogren.ozet() ile ayni.

Kullanim:
  python akd30_ps.py [--gun GUN ...] [--maliyet 20] [--yaz]
  --yaz olmadan yalniz yazdirir. Cikti: veri/ps_golge.json (+ veri/ps_kayit.jsonl, gun basina bir satir).
LLM yok.
"""
from __future__ import annotations

import argparse
import json
import pickle
import sys
from datetime import datetime
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import holding_analiz as H  # noqa: E402
from bt1511_dakika_veri import ONB, gun_oku  # noqa: E402

AKD = Path(__file__).resolve().parents[1]
CIKTI = AKD / "veri/ps_golge.json"
KAYIT = AKD / "veri/ps_kayit.jsonl"

GRID = np.arange(615, 1051, 5)   # 10:15-17:30, her 5 dk (karar anlari)
W = 15                           # pencere (dk)
T0 = 600                         # 10:00, gun ici ortalama hiz baslangici
UFUK = 60                        # sonuc ufku (dk)
SON_M = 1090                     # 18:10, izgara sonu
HIZ = 3.0                        # hacim hizi esigi (x gun ortalamasi)
ESIK = 0.005                     # son 15 dk fazla getiri esigi (+%0,5)
TEKRAR = 60                      # ayni hissede tekrar sinyal bekleme (dk)
def _sozlesme_bp(yedek: float = 20.0) -> float:
    """16.12 O7 (W5 madde 5): gidis-donus maliyet = veri/islem_maliyet.json `stres_bp` en buyugu (bugun 20 bp);
    akd30_kanit/kurum/olay ile ayni kalip. Dosya yok/bozuk/bos/<=0 -> eski elle sabit 20 bp."""
    try:
        v = float(max(json.loads((AKD / "veri/islem_maliyet.json").read_text(encoding="utf-8"))["stres_bp"]))
        return v if 0 < v < 1e4 else yedek
    except Exception:  # noqa: BLE001
        return yedek


MALIYET_BP = _sozlesme_bp()      # tek yon degil, gidis-donus toplam (RAPOR §3); sozlesmeden, okunamazsa 20
HUKUM_GUN = 20                   # bu kadar islem gunu altinda etiket "ipucu"
BAGIR_ISABET = 0.70              # altinda "bagirmaz"


def _e(P, X) -> np.ndarray:
    """XU030'a gore log fazla seri (TL suruklenmesi ayiklanir)."""
    with np.errstate(all="ignore"):
        return np.log(np.asarray(P, dtype=float)) - np.log(np.asarray(X, dtype=float))


# ----------------------------------------------------------------- karar (yalniz <= m verisi)
def karar(P, X, Hh, m: int, hiz: float = HIZ, esik: float = ESIK) -> dict | None:
    """PS kosulu m aninda. SIZINTI KALKANI: diziler [:m+1] dilimlenir, m sonrasi veri hic okunmaz."""
    m = int(m)
    if m < T0 + W or m > SON_M:
        return None
    P = np.asarray(P, dtype=float)[:m + 1]
    X = np.asarray(X, dtype=float)[:m + 1]
    Hh = np.asarray(Hh, dtype=float)[:m + 1]
    e = _e(P, X)
    if not (np.isfinite(e[m]) and np.isfinite(e[m - W]) and np.isfinite(Hh[m]) and np.isfinite(Hh[m - W])):
        return None
    dH = Hh[m] - Hh[m - W]
    ort = Hh[m] / max(m - T0, 1)          # gun ici ortalama hacim hizi (TL/dk)
    if not (dH > 0 and ort > 0):
        return None
    vr = (dH / W) / ort
    p15 = e[m] - e[m - W]
    if not (vr >= hiz and p15 >= esik):
        return None
    return {"kural": "PS", "yon": -1, "an": m, "saat": f"{m // 60:02d}:{m % 60:02d}",
            "hacim_hizi": round(float(vr), 2), "son15_bp": round(float(p15) * 1e4, 1),
            "fiyat": round(float(P[m]), 4)}


def sonuc(P, X, m: int, yon: int, ufuk: int = UFUK) -> float | None:
    """Giris m+1 (karar aninda DEGIL), cikis m+1+ufuk; XU030'a gore fazla getiri, yon uyumlu, bp."""
    e = _e(P, X)
    a, b = int(m) + 1, int(m) + 1 + int(ufuk)
    if b > SON_M or b >= len(e) or not (np.isfinite(e[a]) and np.isfinite(e[b])):
        return None
    return round(float(yon * (e[b] - e[a])) * 1e4, 1)


def gun_sinyal(sd: list[dict], hiz: float = HIZ, esik: float = ESIK, ufuk: int = UFUK) -> list[dict]:
    """Bir gunun hisse-gun kayitlari -> PS sinyalleri (ayni hissede TEKRAR dk icinde tekrar yok)."""
    out = []
    for s in sd:
        P, X, Hh = s["P"], s["X"], s["H"]
        son = -10 ** 9
        for m in GRID:
            if int(m) - son < TEKRAR:
                continue
            r = karar(P, X, Hh, int(m), hiz, esik)
            if r is None:
                continue
            son = int(m)
            r |= {"gun": s["gun"], "hs": s["hs"], "evren": "BIST30" if s.get("step") == 1 else "BIST100"}
            r["fazla_bp"] = sonuc(P, X, int(m), r["yon"], ufuk)
            out.append(r)
    return sorted(out, key=lambda r: (r["saat"], r["hs"]))


# ----------------------------------------------------------------- karne (golge)
def karne(S: list[dict], maliyet_bp: float = MALIYET_BP) -> dict:
    """gunici_ogren.ozet deseni: gun kumeli t, XU030'a gore fazla bp, maliyet AYRI satir."""
    v = np.array([r["fazla_bp"] for r in S if r.get("fazla_bp") is not None], dtype=float)
    if len(v) == 0:
        return {"n": 0, "n_gun": 0, "hukum": "veri yok"}
    go: dict[str, list[float]] = {}
    for r in S:
        if r.get("fazla_bp") is not None:
            go.setdefault(r["gun"], []).append(r["fazla_bp"])
    gm = np.array([float(np.mean(x)) for x in go.values()])
    t = (float(gm.mean() / (gm.std(ddof=1) / np.sqrt(len(gm))))
         if len(gm) > 2 and gm.std(ddof=1) > 0 else None)
    isabet = float((v > 0).mean())
    n_gun = len(gm)
    return {"n": int(len(v)), "n_gun": n_gun, "gun_arti": f"{int((gm > 0).sum())}/{n_gun}",
            "ort_bp": round(float(v.mean()), 1), "medyan_bp": round(float(np.median(v)), 1),
            "isabet": round(isabet, 2), "t_gun": None if t is None else round(t, 2),
            "maliyet_bp": maliyet_bp, "net_bp": round(float(v.mean()) - maliyet_bp, 1),
            "sinyal_gun_basina": round(len(v) / n_gun, 1),
            "hukum": "ipucu" if n_gun < HUKUM_GUN else ("kanit" if (t is not None and abs(t) >= 2) else "yazi-tura"),
            "bagirir": bool(isabet >= BAGIR_ISABET and n_gun >= HUKUM_GUN)}


# ----------------------------------------------------------------- veri
def gun_veri(gun: str) -> list[dict]:
    """Onbellek varsa oradan (bt1511), yoksa ham okur. Onbellege YAZMAZ (bugunun dosyasi buyuyor)."""
    p = ONB / f"{gun}.pkl"
    if p.exists():
        return pickle.loads(p.read_bytes())
    return gun_oku(gun)


def gunleri_bul() -> list[str]:
    onb = sorted(p.stem for p in ONB.glob("*.pkl"))
    try:
        ham = [g for g in H.gunler() if g not in onb]
    except Exception:  # noqa: BLE001
        ham = []
    return sorted(onb + ham)


# ----------------------------------------------------------------- main
def calistir(gunler: list[str], maliyet_bp: float = MALIYET_BP) -> dict:
    S: list[dict] = []
    gun_tablo = []
    kullanilan = []
    for g in gunler:
        try:
            sd = gun_veri(g)
        except Exception as e:  # noqa: BLE001
            print(f"  {g}: veri yok ({str(e)[:60]})")
            continue
        if not sd:
            print(f"  {g}: veri yok")
            continue
        s = gun_sinyal(sd)
        S += s
        kullanilan.append(g)
        k = karne(s, maliyet_bp)
        gun_tablo.append({"gun": g, "hisse_gun": len(sd), "n": k.get("n", 0), "ort_bp": k.get("ort_bp"),
                          "isabet": k.get("isabet")})
        print(f"  {g}: {len(sd)} hisse-gun, {k.get('n', 0)} sinyal, ort {k.get('ort_bp')} bp, isabet {k.get('isabet')}")
    bugun = kullanilan[-1] if kullanilan else None
    return {"uretim": datetime.now().strftime("%Y-%m-%d %H:%M"), "surum": "ps-golge-1",
            "ayar": {"hacim_hizi": HIZ, "son15_esik": ESIK, "ufuk_dk": UFUK, "izgara_dk": 5, "tekrar_dk": TEKRAR,
                     "maliyet_bp": maliyet_bp, "giris": "karar+1 dk", "getiri": "XU030'a gore fazla (log), bp"},
            "gunler": kullanilan, "bugun": bugun,
            "golge": karne(S, maliyet_bp),
            "evren": {e: karne([r for r in S if r["evren"] == e], maliyet_bp) for e in ("BIST30", "BIST100")},
            "gun_tablo": gun_tablo,
            "bugun_sinyaller": [r for r in S if bugun and r["gun"] == bugun],
            "not": "GOLGE: canli kurala bagli degil. Hukum >= 20 islem gunu."}


def kayit_yaz(r: dict) -> None:
    eski = {}
    if KAYIT.exists():
        for s in KAYIT.read_text(encoding="utf-8").splitlines():
            if not s.strip():
                continue
            try:
                j = json.loads(s)
            except ValueError:
                continue
            if j.get("gun"):
                eski[j["gun"]] = s
    for sat in r["gun_tablo"]:
        g = sat["gun"]
        if g != r["bugun"] and g in eski:   # 22.11: on kayit yalniz ekleme; gecmis gunun dondurulmus satiri (bugun_karne/kumulatif) ezilmez
            continue
        k = karne([x for x in r["bugun_sinyaller"] if x["gun"] == g], r["ayar"]["maliyet_bp"]) if g == r["bugun"] else None
        eski[g] = json.dumps({"gun": g, "surum": r["surum"], "uretim": r["uretim"], "gun_satir": sat,
                              "bugun_karne": k, "kumulatif_golge": r["golge"] if g == r["bugun"] else None},
                             ensure_ascii=False)
    KAYIT.write_text("\n".join(eski[g] for g in sorted(eski)) + "\n", encoding="utf-8")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="PS (patlama sonumu) golge karnesi")
    ap.add_argument("--gun", nargs="*", help="gun(ler) YYYY-MM-DD; yoksa onbellek + ham tum gunler")
    ap.add_argument("--maliyet", type=float, default=MALIYET_BP, help="maliyet bp (ayri satir)")
    ap.add_argument("--yaz", action="store_true", help="veri/ps_golge.json + veri/ps_kayit.jsonl yaz")
    a = ap.parse_args(argv)
    gunler = a.gun or gunleri_bul()
    if not gunler:
        print("veri yok")
        return 1
    r = calistir(gunler, a.maliyet)
    print(json.dumps({k: r[k] for k in ("gunler", "golge", "evren")}, ensure_ascii=False, indent=1))
    print(f"bugun ({r['bugun']}) sinyal: {len(r['bugun_sinyaller'])}")
    if a.yaz:
        CIKTI.write_text(json.dumps(r, ensure_ascii=False, separators=(",", ":"), default=str), encoding="utf-8")
        kayit_yaz(r)
        print(f"yazildi -> {CIKTI} , {KAYIT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
