"""D14 boy karnesi (17.12.2026, O21; GELISIM_4x20 D14). SALT OKUR: arşive, kitaba, canlıya hiçbir şey yazmaz.

Soru (önce liste hükmü, sonra boy): kitap L1 listesi ("Yarın uzun açacaksan: bunlar") kendi başına net kazandırıyor mu;
kazandırmıyorsa boy kuralı yalnız zararın oynaklığını değiştirir. Sonra 3 boy şeması aynı L1 gün portföyünde kıyaslanır:
  E  eşit boy (her liste günü ağırlık 1)                                   = referans (1/n, video v1@8:50)
  K  mevcut kitap kuralı: liste günü XU030 gün getirisi < 0 → tam (1), değilse yarım (0,5)   (akd30_kitap.py:478, :917)
  O  oynaklık hedefli: w = 1 / max(σ̂, taban); σ̂ = SON 10 BİLİNEN liste gününün gün portföyü sd'si (kayma-net),
     taban = o ana kadar bilinen σ̂'ların medyanının yarısı (video v9@5:21: ters oynaklıkta taban şart), w ≤ 2·ort;
     ilk 10 gün (σ̂ yok) ağırlık = o ana kadarki ortalama (1'e normalize). İleriye bakmaz: D günü ağırlığı yalnız
     sonuç günü ≤ D olan liste günlerinden kurulur.
Birim karne_olcu ile aynı: olay = L1 satırı, getiri = ertesi gün açılış→kapanış XU030 fazlası (kitap fz_bp) ve
kayma-net (fz − komisyon − gidiş-dönüş kayma, veri/islem_maliyet.json); gün portföyü (gün başı eşit), tG.
Ağırlıklar her şemada ort(w) = 1'e ölçeklenir (yalnız bp karşılaştırılabilsin diye; Sharpe/t ölçekten bağımsız).
Kıyas: gün eşli blok bootstrap (blok 3 gün, 5.000 tekrar, tohum 1712) ile Sharpe farkı (K−E, O−E) %95 aralığı.
Öncül testi: K'nin dayanağı "XU030 eksi gün sonrası liste daha iyi" → eksi/artı günlerin gp farkı, Welch t.

Komut: python araclar/olcu_d14_boy.py [--json]   (çıktı: rapor stdout; --json → veri/d14_boy.json)
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import karne_olcu as KO  # noqa: E402

AKD = Path(__file__).resolve().parents[1]
CIKTI = AKD / "veri/d14_boy.json"
PENCERE, TOHUM, TEKRAR, BLOK = 10, 1712, 5000, 3


def xu_gunleri(arsiv: Path = KO.ARSIV) -> dict[str, float]:
    """{liste günü: o günün XU030 gün getirisi bp (kitap 'xu030_gun_bp', liste anında bilinen)}."""
    out = {}
    for p in sorted(arsiv.glob("*.json")) if arsiv.exists() else []:
        try:
            a = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if a.get("gun") and a.get("xu030_gun_bp") is not None and a.get("liste"):
            out[a["gun"]] = float(a["xu030_gun_bp"])
    return out


def kayma_net(olay: list[dict], S: dict) -> None:
    """karne_olcu.olcu ile aynı: kn = fz − komisyon − kayma (kayma yoksa kartın medyan kayması)."""
    kom = float(S["komisyon_bp"])
    ks = [o["kayma"] for o in olay if o.get("kayma") is not None]
    yedek = float(np.median(ks)) if ks else 0.0
    for o in olay:
        o["kn"] = o["fz"] - kom - (o["kayma"] if o.get("kayma") is not None else yedek)


def agirlik_K(gunler: list[str], xu: dict[str, float]) -> np.ndarray:
    return np.array([1.0 if xu.get(g, 0.0) < 0 else 0.5 for g in gunler])


def agirlik_O(gunler: list[str], gp: dict[str, float], sonuc: dict[str, str], pencere: int = PENCERE) -> np.ndarray:
    """Ters oynaklık; D günü için yalnız sonuç günü ≤ D olan liste günleri bilinir (ileriye bakmaz). σ̂ kurulamayan
    erken gün NaN (O yalnız σ̂'lı günlerde, E ile aynı alt kümede kıyaslanır). Taban = o ana dek σ̂ medyanının yarısı;
    tavan = o ana dek ağırlık ortalamasının 2 katı (ikisi de genişleyen pencere, gelecek yok)."""
    w, sig_gecmis, ham = [], [], []
    for g in gunler:
        bilinen = [gp[h] for h in gunler if h < g and sonuc.get(h, "9999") <= g][-pencere:]
        if len(bilinen) < pencere:
            w.append(np.nan)
            continue
        s = float(np.std(bilinen, ddof=1))
        sig_gecmis.append(s)
        x = 1.0 / max(s, 0.5 * float(np.median(sig_gecmis)), 1e-9)
        ham.append(x)
        w.append(min(x, 2.0 * float(np.mean(ham))))
    arr = np.array(w, dtype=float)
    m = np.isfinite(arr)
    if m.any():
        arr[m] = arr[m] / arr[m].mean()               # yalnız ölçek: Sharpe/t değişmez, bp E ile kıyaslanabilir
    return arr


def ozet(r: np.ndarray) -> dict:
    r = np.asarray(r, dtype=float)
    n = len(r)
    if n < 2:
        return {"n": n}
    sd = float(r.std(ddof=1))
    return {"n": n, "ort": float(r.mean()), "sd": sd, "sharpe": float(r.mean() / sd) if sd > 0 else None,
            "t": float(r.mean() / (sd / math.sqrt(n))) if sd > 0 else None,
            "isabet": float(np.mean(r > 0)), "en_kotu": float(r.min()), "en_iyi": float(r.max())}


def _sharpe(x: np.ndarray) -> float:
    sd = x.std(ddof=1)
    return float(x.mean() / sd) if sd > 0 else 0.0


def bootstrap_fark(a: np.ndarray, b: np.ndarray, tekrar: int = TEKRAR, blok: int = BLOK, tohum: int = TOHUM) -> dict:
    """Gün eşli hareketli blok bootstrap: Sharpe(a) − Sharpe(b) dağılımı → nokta, %95 aralık, P(fark ≤ 0)."""
    a, b = np.asarray(a, float), np.asarray(b, float)
    n = len(a)
    rng = np.random.default_rng(tohum)
    k = math.ceil(n / blok)
    fark = np.empty(tekrar)
    for i in range(tekrar):
        bas = rng.integers(0, n - blok + 1, size=k)
        idx = np.concatenate([np.arange(s, s + blok) for s in bas])[:n]
        fark[i] = _sharpe(a[idx]) - _sharpe(b[idx])
    return {"nokta": _sharpe(a) - _sharpe(b), "alt": float(np.percentile(fark, 2.5)), "ust": float(np.percentile(fark, 97.5)),
            "p_le0": float(np.mean(fark <= 0))}


def welch(x: list[float], y: list[float]) -> dict:
    x, y = np.asarray(x, float), np.asarray(y, float)
    if len(x) < 2 or len(y) < 2:
        return {"n_eksi": len(x), "n_arti": len(y)}
    vx, vy = x.var(ddof=1) / len(x), y.var(ddof=1) / len(y)
    return {"n_eksi": len(x), "n_arti": len(y), "ort_eksi": float(x.mean()), "ort_arti": float(y.mean()),
            "fark": float(x.mean() - y.mean()), "t": float((x.mean() - y.mean()) / math.sqrt(vx + vy)) if vx + vy > 0 else None}


def hesapla() -> dict:
    sab, S = KO.kitap_sabitleri(), KO.sozlesme()
    L1 = KO.kitap_olaylari(sab, S)["L1"]
    kayma_net(L1, S)
    xu = xu_gunleri()
    gp_kn = KO.gun_portfoyu(L1, "kn")
    gp_fz = KO.gun_portfoyu(L1, "fz")
    sonuc: dict[str, str] = {}
    for p in sorted(KO.ARSIV.glob("*.json")):
        try:
            a = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        s = [x.get("sonuc_gun") for x in ((a.get("liste") or {}).get("L1") or []) if x.get("sonuc_gun")]
        if s:
            sonuc[a["gun"]] = min(s)
    gunler = [g for g in sorted(gp_kn) if g in xu]
    r = np.array([gp_kn[g] for g in gunler])
    rf = np.array([gp_fz[g] for g in gunler])
    wE = np.ones(len(gunler))
    wK = agirlik_K(gunler, xu); wK = wK / wK.mean()
    wO = agirlik_O(gunler, gp_kn, sonuc)
    mO = np.isfinite(wO)
    gset = set(gunler)
    sema = {"E": (wE, np.ones(len(gunler), bool)), "K": (wK, np.ones(len(gunler), bool)), "O": (wO, mO), "E_O": (wE, mO)}
    out = {"uretildi": "olcu_d14_boy.py", "gun": len(gunler), "olay": sum(1 for o in L1 if o["gun"] in gset),
           "ilk": gunler[0] if gunler else None, "son": gunler[-1] if gunler else None, "o_gun": int(mO.sum()),
           "o_ilk": gunler[int(np.argmax(mO))] if mO.any() else None, "komisyon_bp": float(S["komisyon_bp"]),
           "liste_hukmu": {"brut": ozet(rf), "kayma_net": ozet(r)},
           "sema": {k: {"kayma_net": ozet(w[m] * r[m]), "brut": ozet(w[m] * rf[m]), "w_min": float(w[m].min()) if m.any() else None,
                        "w_max": float(w[m].max()) if m.any() else None} for k, (w, m) in sema.items()},
           "fark": {"K-E": bootstrap_fark(wK * r, r), "O-E": bootstrap_fark(wO[mO] * r[mO], r[mO]) if mO.sum() > BLOK else None},
           "oncul": welch([gp_kn[g] for g in gunler if xu[g] < 0], [gp_kn[g] for g in gunler if xu[g] >= 0]),
           "oncul_brut": welch([gp_fz[g] for g in gunler if xu[g] < 0], [gp_fz[g] for g in gunler if xu[g] >= 0]),
           "gunluk": [{"g": g, "xu": xu[g], "kn": round(gp_kn[g], 1), "fz": round(gp_fz[g], 1), "wK": round(float(wK[i]), 3),
                       "wO": round(float(wO[i]), 3) if mO[i] else None} for i, g in enumerate(gunler)]}
    # otopsi: K'nin E'ye göre farkını en çok taşıyan günler (fark = (wK − 1)·r)
    katki = sorted(((float((wK[i] - 1) * r[i]), g) for i, g in enumerate(gunler)))
    out["otopsi_K"] = {"en_cok_zarar": [{"g": g, "katki": round(c, 1), "xu": xu[g], "kn": round(gp_kn[g], 1)} for c, g in katki[:4]],
                       "en_cok_yarar": [{"g": g, "katki": round(c, 1), "xu": xu[g], "kn": round(gp_kn[g], 1)} for c, g in katki[-4:][::-1]]}
    return out


def _f(v, n=1) -> str:
    return "—" if v is None else f"{v:+.{n}f}".replace(".", ",")


def rapor(d: dict) -> str:
    L = d["liste_hukmu"]
    sat = [f"# D14 boy karnesi — L1 listesi, {d['ilk']} → {d['son']}, {d['gun']} liste günü / {d['olay']} olay",
           "", "## 1) Önce liste hükmü (ağırlık 1)",
           f"- brüt XU030 fazlası: ort {_f(L['brut'].get('ort'))} bp, tG {_f(L['brut'].get('t'), 2)}, sdG {_f(L['brut'].get('sd'))}",
           f"- kayma-net: ort {_f(L['kayma_net'].get('ort'))} bp, tG {_f(L['kayma_net'].get('t'), 2)}, isabet %{100 * (L['kayma_net'].get('isabet') or 0):.0f}",
           "", "## 2) Boy şemaları (kayma-net gün portföyü, ort(w)=1)", "| şema | ort bp | sdG | Sharpe/gün | tG | w aralığı |", "|---|---|---|---|---|---|"]
    for k, ad in (("E", "eşit"), ("K", "kural XU030<0 tam / değilse yarım"),
                  ("O", f"oynaklık hedefli ({d['o_gun']} gün, {d['o_ilk']}+)"), ("E_O", "eşit, O ile aynı günler")):
        s, w = d["sema"][k]["kayma_net"], d["sema"][k]
        if s.get("n", 0) < 2:
            continue
        sat.append(f"| {k} {ad} | {_f(s.get('ort'))} | {_f(s.get('sd'))} | {_f(s.get('sharpe'), 3)} | {_f(s.get('t'), 2)} | "
                   f"{w['w_min']:.2f}-{w['w_max']:.2f} |")
    for k in ("K-E", "O-E"):
        f = d["fark"].get(k)
        if f:
            sat.append(f"- Sharpe farkı {k}: {_f(f['nokta'], 3)} (%95 blok bootstrap {_f(f['alt'], 3)} … {_f(f['ust'], 3)}; P(≤0) {f['p_le0']:.2f})")
    o, ob = d["oncul"], d["oncul_brut"]
    sat += ["", "## 3) Öncül: XU030 eksi gün sonrası liste daha mı iyi?",
            f"- kayma-net: eksi gün {_f(o.get('ort_eksi'))} (n {o.get('n_eksi')}) · artı gün {_f(o.get('ort_arti'))} (n {o.get('n_arti')}) · fark {_f(o.get('fark'))} Welch t {_f(o.get('t'), 2)}",
            f"- brüt: fark {_f(ob.get('fark'))} Welch t {_f(ob.get('t'), 2)}",
            "", "## 4) Otopsi (K'nin E'ye katkısı)"]
    for x in d["otopsi_K"]["en_cok_zarar"]:
        sat.append(f"- zarar {x['g']}: {_f(x['katki'])} bp (XU030 {_f(x['xu'], 0)}, liste kn {_f(x['kn'])})")
    for x in d["otopsi_K"]["en_cok_yarar"]:
        sat.append(f"- yarar {x['g']}: {_f(x['katki'])} bp (XU030 {_f(x['xu'], 0)}, liste kn {_f(x['kn'])})")
    return "\n".join(sat)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true", help="sonucu veri/d14_boy.json'a da yaz")
    a = ap.parse_args(argv)
    d = hesapla()
    print(rapor(d))
    if a.json:
        CIKTI.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"\nyazıldı: {CIKTI}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
