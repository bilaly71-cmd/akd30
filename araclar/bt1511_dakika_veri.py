"""bt1511 dakika veri onbellegi (15.11.2026, Bilal: "akd30 ekraninda profesyonel backtest").
Ham: TAKAS_KOK/data/raw/anlik/<GUN>/{seri,seri100,seri_hacim,fiyat_1dk.json}; mantik evrensel_analiz.yukle_hepsi ile ayni
(hacim monoton suzgeci, BIST30 1 dk oncelikli, seri100 5 dk), ama gun-gun paralel + gun basina kalici onbellek (PC yuklu iken
dosya basina ~0,4 sn okuma olculdu 15.11).
Cikti: veri/_onbellek/bt1511/<GUN>.pkl ; kur() -> {"gunler", "N", "sd": [ {hs, gun, step, kur, L(K,N) f32 kumulatif net lot,
H(N) kumulatif hacim TL, P(N), X(N) XU030} ]}. Izgara dakika-of-day (10:00=600, 18:10=1090). LLM yok.
Kullanim: python bt1511_dakika_veri.py [--yeniden] [--is 4]
"""
from __future__ import annotations
import json, pickle, sys, time
from multiprocessing import Pool
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parent))
import holding_analiz as H

N = 1100
ONB = Path(__file__).resolve().parents[1] / "veri" / "_onbellek" / "bt1511"


def _oku(p):
    try: return json.loads(p.read_text(encoding="utf-8"))
    except Exception: return None


def yogun(t, L, Hh, step):
    tol = 3 if step == 1 else 7
    m = np.arange(N); j = np.searchsorted(t, m, side="right") - 1
    ok = (j >= 0) & (m - t[np.clip(j, 0, None)] <= tol)
    Ld = np.full((L.shape[0], N), np.nan, dtype=np.float32); Ld[:, ok] = L[:, j[ok]]
    Hd = np.full(N, np.nan); Hd[ok] = Hh[j[ok]]
    return Ld, Hd


def gun_yukle(gun):
    hedef = ONB / f"{gun}.pkl"
    if hedef.exists(): return gun, 0.0
    t0 = time.time()
    out = gun_oku(gun)
    ONB.mkdir(parents=True, exist_ok=True)
    tmp = hedef.with_suffix(".tmp"); tmp.write_bytes(pickle.dumps(out, protocol=4)); tmp.replace(hedef)
    return gun, time.time() - t0


def gun_oku(gun):
    """Tek gunu onbelleksiz okur (canli sinyal icin: seans icinde dosya buyurken onbellek donmasin)."""
    g = H.KOK / gun
    fj = json.loads((g / "fiyat_1dk.json").read_text(encoding="utf-8"))["f"]
    hv = {}
    for p in sorted((g / "seri_hacim").glob("*.json")):
        j = _oku(p)
        if j: hv[p.stem] = j
    snaps, step = {}, {}
    for p in sorted((g / "seri").glob("*.json")):
        j = _oku(p); h = hv.get(p.stem)
        if not j or not h: continue
        for hs, rows in j.items():
            hac = h.get(hs)
            if rows and hac:
                snaps.setdefault(hs, []).append((H.dk(p.stem), {r[0]: r[1] for r in rows}, float(hac))); step[hs] = 1
    for p in sorted((g / "seri100").glob("*.json")):
        j = _oku(p)
        if not j: continue
        for hs, rows in (j.get("seri") or {}).items():
            hac = (j.get("hacim") or {}).get(hs)
            if not (rows and hac) or step.get(hs) == 1: continue
            snaps.setdefault(hs, []).append((H.dk(p.stem), {r[0]: r[1] for r in rows}, float(hac))); step[hs] = 5
    xmf = H.ffill_tam(fj.get("XU030", {}))
    out = []
    for hs, sn in snaps.items():
        if hs not in fj or len(sn) < 30: continue
        sn.sort(key=lambda s: s[0])
        sel, last = [], 0
        for s in sn:
            if s[2] < last: continue
            last = s[2]; sel.append(s)
        kur = sorted({k for s in sel for k in s[1]}); ki = {k: i for i, k in enumerate(kur)}
        L = np.zeros((len(kur), len(sel)))
        for i, (m, lots, h) in enumerate(sel):
            for k, v in lots.items(): L[ki[k], i] = v
        t = np.array([s[0] for s in sel]); Hh = np.array([s[2] for s in sel])
        Ld, Hd = yogun(t, L, Hh, step[hs])
        out.append({"hs": hs, "gun": gun, "step": step[hs], "kur": kur, "L": Ld, "H": Hd, "P": H.ffill_tam(fj[hs]), "X": xmf})
    return out


def kur(yeniden=False, is_=4):
    gunler = H.gunler()
    if yeniden:
        for p in ONB.glob("*.pkl"): p.unlink()
    eksik = [g for g in gunler if not (ONB / f"{g}.pkl").exists()]
    if eksik:
        t0 = time.time()
        with Pool(min(is_, len(eksik))) as pool:
            for g, s in pool.imap_unordered(gun_yukle, eksik):
                print(f"  {g} {s:.0f} sn (toplam {time.time()-t0:.0f})", flush=True)
    sd = []
    for g in gunler:
        sd += pickle.loads((ONB / f"{g}.pkl").read_bytes())
    return {"gunler": gunler, "N": N, "sd": sd}


if __name__ == "__main__":
    is_ = int(sys.argv[sys.argv.index("--is") + 1]) if "--is" in sys.argv else 4
    V = kur("--yeniden" in sys.argv, is_)
    sd = V["sd"]
    print(f"onbellek: {len(sd)} hisse-gun, {len(V['gunler'])} gun, {len({s['hs'] for s in sd})} hisse, "
          f"1dk={sum(s['step']==1 for s in sd)} 5dk={sum(s['step']==5 for s in sd)}")
