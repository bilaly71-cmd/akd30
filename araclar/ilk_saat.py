"""İlk saat göstergesi (23.12.2026; D3 ölçümünün devamı, ileri test kartı AKD30-ILKSAAT-2412). YÖN SÖYLEMEZ.

10:00-11:00 aralığı hissenin kendi son 20 gününün 2 katı ya da fazlasıysa, 11:00 fiyatından gün sonuna ±%2'ye değme ihtimali yükselir
(RAPOR_D3.md). Hissenin iki ihtimali yazılır: ilk saat normal geçseydi, ve bugünkü ilk saatle. Hacim kullanılmaz: aralık bilinince bir şey eklemiyor.
Model donmuş: veri/ilk_saat_model.json (öğrenme ≤ 29.05.2026; 24.12 sabahı, ilk kayıttan önce doğru saatlik mumla yeniden donduruldu). Özellik kodu ölçümün kendisi: olcu_d2312_takvim.ilk_saat.

  akşam    --aksam      yarının sabitleri (kapanış, taban ölçek, 20 günlük aralıklar) → veri/ilk_saat_sabit.json; ~10 sn
  seansta  akd30_portal ilk saat dakikaları tamamlanınca (veri 15 dk gecikir, ~11:17) bir kez: site alanı `ilks` + veri/ilk_saat_kayit.jsonl
  puan     olcu_ilk_saat.py, yalnız kartın bakış günlerinde

Kullanım: python ilk_saat.py --aksam [GUN] | python ilk_saat.py [GUN]  (ekrana; kayda yazmaz) | --dondur (yalnız model dosyası yokken)
Geri alma: akd30_portal.ILKS = False."""
from __future__ import annotations

import datetime as dt
import json
import os
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))

KOK = Path(__file__).resolve().parents[1]
MODEL, SABIT, KAYIT = (KOK / "veri" / f"ilk_saat_{ad}" for ad in ("model.json", "sabit.json", "kayit.jsonl"))
ANLIK = Path(os.environ.get("TAKAS_KOK", "C:/dev/takas-analiz")) / "data/raw/anlik"
ESIK_KAT = 2.0                       # bu katın altında ekrana bir şey yazılmaz
KIRIK = float(np.log(1.25))          # etki 1,25 kattan sonra dikleşiyor (öğrenme döneminde seçildi)
E2 = (float(np.log1p(.02)), float(-np.log1p(-.02)))
GEC = "11:45"                        # kayıt bu saatten sonra yazıldıysa 'gec' damgası taşır, puana girmez
EN_AZ_DK, EN_AZ_HISSE, GERI_GUN = 30, 40, 75


# ------------------------------------------------------------------ veri
def _oku(p: Path):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def saat_dok(j: dict, h: str) -> np.ndarray:
    """fiyat_1dk içeriği → [saat 9..18, o h l c v]. Dakika anahtarı mumun BİTİŞİDİR: 11:00 mumu 10. saate aittir. Hacim boş."""
    A = np.full((10, 5), np.nan); o, f = ((j.get(k) or {}).get(h) or {} for k in ("ohl", "f"))
    for k in sorted(o):
        s, x = (int(k[:2]) * 60 + int(k[3:]) - 1) // 60 - 9, o[k]
        if not 0 <= s < 10 or not x or not all(q and q > 0 for q in x) or not f.get(k):
            continue
        A[s] = [x[0], x[1], x[2], f[k], np.nan] if np.isnan(A[s, 0]) else [A[s, 0], max(A[s, 1], x[1]), min(A[s, 2], x[2]), f[k], np.nan]
    return A


def kutu(S: list[str], son: str) -> tuple[list[str], np.ndarray]:
    """Son ~50 işlem günü [gün, hisse, saat, ohlcv]: saatlik arşiv; arşivde eksik günler dakika dosyasından (iki kaynak birebir aynı, 23.12 ölçümü).
    Fiyatlar `son` gününün ölçeğinde (24.12: bölünme günü aralık boş sayılıyor, hisse hak günü ve ertesi gün göstergeden düşüyordu). Hacim ham."""
    import pandas as pd
    import hak_orani as hak
    import kurum_ikili as KI
    bas = str(dt.date.fromisoformat(son) - dt.timedelta(days=GERI_GUN)); par: dict[str, np.ndarray] = {}
    bos = lambda: np.full((len(S), 10, 5), np.nan); dakikadan = set()
    for i, h in enumerate(S):
        d = KI.V.yukle(h, "1H")
        if d is None or not len(d["t"]):
            continue
        t = pd.to_datetime(np.asarray(d["t"][-1200:]) + 10800, unit="s"); g = t.strftime("%Y-%m-%d"); V = np.stack([np.asarray(d[q][-1200:], float) for q in "ohlcv"], 1)
        for k in np.flatnonzero((g >= bas) & (g <= son) & (t.hour >= 9) & (t.hour <= 18) & (t.minute == 0)):
            par.setdefault(g[k], bos())[i, t.hour[k] - 9] = V[k]
    for p in sorted(ANLIK.glob("20??-??-??")):
        if not bas <= p.name <= son or dt.date.fromisoformat(p.name).weekday() > 4:
            continue
        A = par.get(p.name); eksik = range(len(S)) if A is None else np.flatnonzero(~np.isfinite(A[:, 1:9, 3]).all(1))
        j = _oku(p / "fiyat_1dk.json") if len(eksik) else None
        if not (j or {}).get("ohl"):
            continue
        A = par.setdefault(p.name, bos())
        for i in eksik:
            A[i] = saat_dok(j, S[i]); dakikadan.add((p.name, i))
    for i, h in enumerate(S):
        k = 1.0
        for g in sorted(par, reverse=True) if hak.fiyat_kat(h, bas, "9999") != 1 else ():
            c = par[g][i, 9, 3] if np.isfinite(par[g][i, 9, 3]) else par[g][i, 8, 3]
            f = hak.fiyat_kat(h, g, son) if (g, i) in dakikadan else (k := hak.kaynak_kat(h, g, son, float(c), k))
            if f != 1:
                par[g][i, :, :4] *= f
    D = sorted(g for g, A in par.items() if np.isfinite(A[:, 1:9, 3]).all(1).sum() >= min(EN_AZ_HISSE, len(S)))      # yarım gün ve boş gün dışarıda
    return D, np.stack([par[g] for g in D])


def endeks(D: list[str]) -> np.ndarray:
    """XU030 log günlük mum, D günlerine hizalı (bandın kullandığı kaynak)."""
    import hisse_bant as HB
    gl, _, L = HB.veri(D[-1]); ix = {g: i for i, g in enumerate(gl)}
    return np.stack([L[ix[g], -1] if g in ix else np.full(4, np.nan) for g in D])


# ------------------------------------------------------------------ model
def tasarim(X0: np.ndarray, x2: np.ndarray) -> np.ndarray:
    """D3'ün taban özellikleri + log ilk saat oranı + 1,25 katın üstü."""
    return np.concatenate([X0, np.stack([x2, np.maximum(x2 - KIRIK, 0)], -1)], -1)


def ihtimal(log_olcek, M: dict):
    """11:00 fiyatından gün sonuna ±%2'den herhangi birine değme ihtimali."""
    return 1 - np.interp(np.exp(-np.asarray(log_olcek, float)), np.maximum.accumulate(M["z"]), np.linspace(0, 1, len(M["z"])))


def ogren() -> tuple[dict, dict]:
    """D3 verisinden model; ikinci değer testlerin ve olcu_ilk_saat.py --gecmis'in kullandığı ham diziler."""
    import pandas as pd
    import olcu_d2312_takvim as T3
    D, S, T, xu, _ = T3.veri3(); F = T3.ilk_saat(T, xu, T3.kopma_maske(D, S, pd.read_csv(T3.NOT / "kopma_D3.csv").values.tolist()))
    G = np.repeat(np.array(D.strftime("%Y-%m-%d"))[:, None], len(S), 1); X = tasarim(F["X"]["B0"], F["x2"])
    m = np.isfinite(X).all(2) & np.isfinite(F["y"]) & (G >= T3.OG_BAS); og = m & (G < T3.KES3)
    b = np.linalg.lstsq(X[og], F["y"][og], rcond=None)[0]; z = np.maximum(F["up"] / E2[0], F["dn"] / E2[1])
    M = {"ogrenme": [str(G[og].min()), str(G[og].max()), int(og.sum())], "S": S, "b": b.round(6).tolist(),
         "z": np.quantile(z[og] / np.exp(X[og] @ b), np.linspace(0, 1, 1001)).round(5).tolist()}
    return M, {"X": X, "x2": F["x2"], "G": G, "S": S, "m": m, "og": og, "olay": (F["up"] >= E2[0]) | (F["dn"] >= E2[1]), "P": T[:, :, 1, 3]}


# ------------------------------------------------------------------ akşam: yarının sabitleri
def evren_(M: dict, gun: str) -> list[str]:
    """Ölçülen 52 hisse + o günün BIST30'u (Ocak'ta giren hisse ekranda eksik kalmasın)."""
    import evren
    return sorted(set(M["S"]) | set(evren.liste(gun)))


def sabitler(son: str, M: dict | None = None, S: list[str] | None = None) -> dict:
    """{son_gun, h: {KOD: [kapanış, boşluksuz taban log ölçek, 20 günlük günlük aralık, 20 günlük ilk saat aralığı]}}. `son` dahil; sonrası okunmaz. O gün seans yoksa son_gun bir önceki işlem günüdür."""
    import olcu_bant as B
    import olcu_d2312_takvim as T3
    M = M or _oku(MODEL); S = S or evren_(M, son); D, T = kutu(S, son)
    kap = np.exp(T3.gun_ohlc(T)[-1, :, 3])
    yarin = kap[None, :, None, None] * np.ones((1, 1, 10, 1)) * np.array([1, 1.001, 1, 1, np.nan])        # açılış = kapanış: satırdan yalnız geçmiş ortalamalar alınır
    T2 = np.concatenate([T, yarin]); F = T3.ilk_saat(T2, np.concatenate([endeks(D), np.full((1, 4), np.nan)]), np.zeros(T2.shape[:2], bool))
    X0 = F["X"]["B0"][-1].copy(); X0[:, 6] = 0.0; c0 = X0 @ np.array(M["b"][:8]); s20 = np.exp(X0[:, 3])
    tam = np.isfinite(T3.gun_ohlc(T2)[:, :, 0]); r20 = B.ort_onceki(np.where(tam, np.maximum(np.log(T2[:, :, 1, 1] / T2[:, :, 1, 2]), 1e-4), np.nan), 20, 15)[-1]
    return {"son_gun": D[-1], "h": {h: [round(float(kap[i]), 4), round(float(c0[i]), 5), round(float(s20[i]), 6), round(float(r20[i]), 6)]
                                  for i, h in enumerate(S) if np.isfinite([kap[i], c0[i], s20[i], r20[i]]).all()}}


# ------------------------------------------------------------------ seansta
def onceki_islem(j: dict, gun: str) -> str | None:
    """Hisselerin çoğunun önceki kapanış günü."""
    ot = [str(v) for v in (j.get("onceki_tarih") or {}).values() if v and str(v) < gun]
    return max(set(ot), key=ot.count) if ot else None


def bugun(gun: str, sabit: dict | None = None, M: dict | None = None, j: dict | None = None) -> dict | None:
    """{gun, h: {KOD: [oran, 11:00 fiyatı, normal %, bugün %]}}. İlk saat henüz tamamlanmadıysa None; sabit bayatsa ValueError."""
    M, sabit, j = M or _oku(MODEL), sabit or _oku(SABIT), j or _oku(ANLIK / gun / "fiyat_1dk.json")
    if not M or not j or not j.get("ohl") or sum(max(v) > "11:00" for v in j["f"].values() if v) < EN_AZ_HISSE:
        return None
    if not sabit or sabit["son_gun"] != onceki_islem(j, gun):
        raise ValueError(f"sabit {(sabit or {}).get('son_gun')}, önceki işlem günü {onceki_islem(j, gun)}")
    b, out, onc, ot = M["b"], {}, j.get("onceki") or {}, j.get("onceki_tarih") or {}
    for h, (kap, c0, s20, r20) in sabit["h"].items():
        if onc.get(h) and ot.get(h) == sabit["son_gun"]:
            kap = onc[h]                   # 24.12: hak günü sabahı kaynak dünkü kapanışı bugünün ölçeğinde verir; öbür günler ikisi aynı
        o, f = ({k: v for k, v in ((j.get(q) or {}).get(h) or {}).items() if k <= "11:00" and v} for q in ("ohl", "f"))
        ilk = [k for k in o if k > "10:00"]
        if len(ilk) < EN_AZ_DK or not f:
            continue
        bosluk = abs(float(np.log(o[min(o)][0] / kap)))
        if bosluk >= .12:                  # bozuk baskı ya da kaynağın düzeltmediği sermaye işlemi
            continue
        x2 = float(np.log(max(np.log(max(o[k][1] for k in ilk) / min(o[k][2] for k in ilk)), 1e-4) / r20)); taban = c0 + b[6] * bosluk / s20
        p0, p1 = ihtimal([taban, taban + b[8] * x2 + b[9] * max(x2 - KIRIK, 0)], M)
        out[h] = [round(float(np.exp(x2)), 2), f[max(f)], round(100 * float(p0)), round(100 * float(p1))]
    return {"gun": gun, "h": out} if out else None


def site(d: dict, kodlar=None) -> dict:
    """Site alanı `ilks`: yalnız eşiği geçen hisseler (günde ~1-3)."""
    return {"gun": d["gun"], "h": {h: v for h, v in d["h"].items() if v[0] >= ESIK_KAT and (kodlar is None or h in kodlar)}}


def kaydet(d: dict, yol: Path | None = None, simdi: dt.datetime | None = None) -> bool:
    """Bütün hisseler, gün başına tek satır, sonuç bilinmeden; yazılan satır değişmez."""
    yol, s = yol or KAYIT, simdi or dt.datetime.now()
    if yol == KAYIT and "pytest" in sys.modules:
        return False
    try:
        if any(json.loads(x)["gun"] == d["gun"] for x in yol.read_text(encoding="utf-8").splitlines() if x.strip()):
            return False
    except OSError:
        pass
    k = {"gun": d["gun"], "uretim": s.isoformat(timespec="seconds"), "h": d["h"]}
    if s.isoformat()[:16] > f"{d['gun']}T{GEC}":
        k["gec"] = 1
    with yol.open("a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(k, ensure_ascii=False, separators=(",", ":")) + "\n")
    return True


def canli(gun: str) -> dict | None:
    """Portal turu çağırır: ilk saat tamamsa kaydı yazar, site alanını döndürür. Akşam sabiti eksik ya da bayatsa burada kurar (~2 sn)."""
    import evren
    j = _oku(ANLIK / gun / "fiyat_1dk.json")
    try:
        d = bugun(gun, j=j)
    except ValueError:
        d = bugun(gun, sabitler(onceki_islem(j, gun)), j=j)
    if not d:
        return None
    kaydet(d); return site(d, set(evren.liste(gun)))


def aksam(gun: str) -> str:
    d = sabitler(gun); g = SABIT.with_suffix(".tmp"); g.write_text(json.dumps(d, separators=(",", ":")), encoding="utf-8"); os.replace(g, SABIT)
    return f"{d['son_gun']} sonrası için {len(d['h'])} hisse"


if __name__ == "__main__":
    try: sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception: pass
    arg = [a for a in sys.argv[1:] if not a.startswith("--")]; g = arg[0] if arg else max(p.name for p in ANLIK.glob("20??-??-??"))
    if "--dondur" in sys.argv:
        if MODEL.exists():
            raise SystemExit("model zaten donmuş; değiştirilmez")
        MODEL.write_text(json.dumps(ogren()[0], ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    elif "--aksam" in sys.argv:
        print("ilk_saat", aksam(g))
    else:
        d = bugun(g)
        for h, v in sorted((d or {"h": {}})["h"].items(), key=lambda x: -x[1][0]): print(f"{h:6} {v[0]:5.2f}×  11:00 {v[1]:9}  ±%2: normalde %{v[2]}, bugün %{v[3]}")
