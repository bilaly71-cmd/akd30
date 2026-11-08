"""evrensel_sonuc.json özeti (≤40 satır/bölüm). Kullanım: python evrensel_ozet.py <dosya> A|B|M|F"""
import json, math, sys
from pathlib import Path
import numpy as np
V = Path("C:/dev/akd30/veri")
f = sys.argv[1] if len(sys.argv) > 1 else "evrensel_sonuc.json"
bol = sys.argv[2] if len(sys.argv) > 2 else "A"
R = json.loads((V / f).read_text(encoding="utf-8"))
SEK = R["sektor"]
BANK = ["GRM", "IYM", "AKM", "VKY", "DZY", "TBY", "TAC"]


def bh(p, q=0.10):
    idx = sorted(range(len(p)), key=lambda i: p[i]); m = len(p); cut = 0
    for r, i in enumerate(idx, 1):
        if p[i] <= q * r / m: cut = r
    return {i for r, i in enumerate(idx, 1) if r <= cut}


def sek_isaret(vals, beklenen):
    """vals {hisse: x}; ≥3 hisselik sektörlerin ortalama işareti beklenenle aynı mı → (uyan, toplam)"""
    s = {}
    for h, v in vals.items(): s.setdefault(SEK[h], []).append(v)
    ok = tot = 0
    for k, l in s.items():
        if len(l) >= 3:
            tot += 1; ok += (np.mean(l) * beklenen > 0)
    return ok, tot


def Aozet():
    # BH ailesi: tüm kurum×W×hedef toplu (ALL, n≥10 hisse)
    keys = [k for k, v in R["A"].items() if v["ALL"]["n"] >= 10]
    pl = [R["A"][k]["ALL"]["p"] for k in keys]; keep = {keys[i] for i in bh(pl)}
    print(f"A ailesi: {len(keys)} test (kurum×W×hedef, ≥10 hisse); BH q=0,10 geçen {len(keep)}")
    kurumlar = sorted({k.split("|")[0] for k in keys})
    rows = []
    for k in kurumlar:
        for W in (15, 30):
            a = R["A"].get(f"{k}|{W}|esz", {}).get("ALL")
            if not a or a["n"] < 10: continue
            ob = R["obsA"][f"{k}|{W}|esz"]; vals = list(ob.values()); sgn = 1 if a["rho"] > 0 else -1
            pay = float(np.mean([(v * sgn) > 0 for v in vals]))
            so, st = sek_isaret(ob, sgn)
            L = R["loo"].get(f"{k}|{W}", {})
            lo = [np.mean([x[c] for h, x in L.items() if x[c] is not None]) for c in range(8)] if L else [np.nan] * 8
            loo_ok = sum(1 for x in lo[:5] if x * sgn > 0); tod = [round(x, 2) for x in lo[5:]]
            rows.append((k, W, a["rho"], a["z"], a["p"], a["n"], pay, f"{so}/{st}", loo_ok, tod, f"{k}|{W}|esz" in keep))
    onc = ["MLB", "GRM", "YKR", "DOM", "IYM", "AKM", "DZY", "MDS", "TBY"]
    sel = [r for r in rows if r[0] in onc or abs(r[2]) >= 0.12]
    print("kurum W | ρ̄ z p | hisse n | aynı-işaret% | sektör uyan | LOO(5) | saat(açılış/öğle/kapanış) | FDR")
    for r in sorted(sel, key=lambda r: (-r[2] if r[1] == 15 else 0, r[0]))[:38]:
        print(f"{r[0]:5s}{r[1]:3d} | {r[2]:+.3f} z{r[3]:+.1f} p{r[4]:.3f} | n{r[5]:3d} | %{r[6] * 100:3.0f} | {r[7]} | {r[8]}/5 | {r[9]} | {'✓' if r[10] else '·'}")
    # rol haritası: W15 ve W30 aynı işaret + FDR
    rol = {"yonlendirici": [], "pasif": [], "karisik": []}
    d = {(r[0], r[1]): r for r in rows}
    for k in kurumlar:
        a, b = d.get((k, 15)), d.get((k, 30))
        if not a or not b: continue
        if a[2] > 0.05 and b[2] > 0.05 and a[10] and b[10]: rol["yonlendirici"].append(k)
        elif a[2] < -0.05 and b[2] < -0.05 and a[10] and b[10]: rol["pasif"].append(k)
        else: rol["karisik"].append(k)
    print("ROL:", {k: (len(v), v[:25]) for k, v in rol.items()})


def Mozet():
    print("Mekanizma A(a): ρ(pay, ÖNCEKİ W getirisi / EŞZAMANLI / SONRAKİ W) — toplu")
    for k in ("MLB", "YKR", "GRM", "IYM", "DZY", "DOM"):
        for W in (15, 30):
            o = [R["A"].get(f"{k}|{W}|{h}", {}).get("ALL") for h in ("onc", "esz", "ileri")]
            if all(o): print(f"{k:4s}W{W:2d}: önceki {o[0]['rho']:+.3f}(z{o[0]['z']:+.1f}) esz {o[1]['rho']:+.3f}(z{o[1]['z']:+.1f}) sonraki {o[2]['rho']:+.3f}(z{o[2]['z']:+.1f}) n{o[1]['n']}")
    print("Relabel (MLB/GRM pay → rastgele kurum payı; işaretli getiri %, havuzlanmış)")
    for k, v in sorted(R["rel"].items()): print(f"{k:24s} gözlem {v['obs']:+.4f} (n{v['n']}) sıfır {v['null_ort']:+.4f}±{v['null_sd']:.4f} z{v['z']:+.1f}")
    print("Havuz vs kurum-özel (W15/30, kova3, iki taraf):")
    for W in (15, 30):
        for ad in ("kucuk(2-10)", "orta(10-20)", "buyuk(>=20)"):
            g = lambda ver: R["P"].get(f"{W}|{ver}|{ad}|her_iki", {}).get("ALL") or R["B"].get(f"{W}|{ver}|{ad}|her_iki", {}).get("ALL")
            o = {ver: g(ver) for ver in ("havuz", "k_MLB", "k_GRM")}
            print(f"W{W} {ad:12s} " + "  ".join(f"{ver}:{x['ort']:+.3f}(z{x['z']:+.1f})" if x else f"{ver}:—" for ver, x in o.items()))
    print("Hacim tercile'ı (düşük→yüksek pencere hacmi), kova ort % (z):")
    for W in (15, 30):
        for ad in ("kucuk(2-10)", "buyuk(>=20)"):
            xs = [R["B"].get(f"{W}|hacim{t}|{ad}|her_iki", {}).get("ALL") for t in (1, 2, 3)]
            print(f"W{W} {ad:12s} " + "  ".join(f"T{t}:{x['ort']:+.3f}(z{x['z']:+.1f},n{x['n']})" if x else f"T{t}:—" for t, x in zip((1, 2, 3), xs)))
    print("Rölatif tick tercile'ı (1=ince adım … 3=kaba adım):")
    for W in (15, 30):
        for ad in ("kucuk(2-10)", "buyuk(>=20)"):
            xs = [R["B"].get(f"{W}|havuz|{ad}|her_iki", {}).get(f"tick:{t}") for t in (1, 2, 3)]
            print(f"W{W} {ad:12s} " + "  ".join(f"T{t}:{x['ort']:+.3f}(z{x['z']:+.1f},n{x['n']})" if x else f"T{t}:—" for t, x in zip((1, 2, 3), xs)))


def Bozet():
    ob = R["obsB"]
    pl = [v["ALL"]["p"] for v in R["B"].values()]; print(f"B ailesi: {len(pl)} test (W×sürüm×kova×taraf+tabaka), BH geçen {len(bh(pl))}")
    for ver in ("havuz", "baskin"):
        for W in (15, 30):
            print(f"-- {ver} W{W}: kova | her iki ort%(z) n hisse %pozitif | alıcı | satıcı")
            for ad in ["0-2", "2-5", "5-10", "10-15", "15-20", "20-30", ">=30"]:
                cell = []
                for t in ("her_iki", "alici", "satici"):
                    x = R["B"].get(f"{W}|{ver}|{ad}|{t}", {}).get("ALL"); cell.append(x)
                kk = f"{ver}|{ad}|her_iki"
                vs = [v[str(W)][kk][1] for h, v in ob.items() if str(W) in v and kk in v[str(W)]]
                pz = f"%{np.mean([x > 0 for x in vs]) * 100:.0f}" if vs else "—"
                f_ = lambda x: f"{x['ort']:+.3f}(z{x['z']:+.1f},n{x['n']})" if x else "—"
                print(f"  {ad:6s} | {f_(cell[0])} {pz} | {f_(cell[1])} | {f_(cell[2])}")
    print("Sektör (havuz, her iki taraf): kucuk(2-10) / buyuk(>=20) ort % (hisse n)")
    for W in (15, 30):
        sec = sorted({g for v in R["B"].values() for g in v if g.startswith("sek:")})
        for s in sec:
            a = R["B"].get(f"{W}|havuz|kucuk(2-10)|her_iki", {}).get(s); b = R["B"].get(f"{W}|havuz|buyuk(>=20)|her_iki", {}).get(s)
            if a and b: print(f"  W{W} {s[4:]:18s} {a['ort']:+.3f}({a['n']}) / {b['ort']:+.3f}({b['n']})")


def Fozet():
    feat = R["ozellik"]; ob = R["obsB"]
    def rk(x): return np.argsort(np.argsort(x)).astype(float)
    def sp(a, b):
        a, b = np.array(a), np.array(b); r = np.corrcoef(rk(a), rk(b))[0, 1]
        z = r * math.sqrt(len(a) - 1); p = math.erfc(abs(z) / math.sqrt(2)); return r, p
    for W in (15, 30):
        hs, dl, hf = [], [], []
        for h, v in ob.items():
            if str(W) not in v: continue
            a = v[str(W)].get("havuz|kucuk(2-10)|her_iki"); b = v[str(W)].get("havuz|buyuk(>=20)|her_iki")
            if a and b: hs.append(h); dl.append(b[1] - a[1])
        e0 = [(ob[h][str(W)].get("yarim0|havuz|buyuk(>=20)"), ob[h][str(W)].get("yarim0|havuz|kucuk(2-10)"), ob[h][str(W)].get("yarim1|havuz|buyuk(>=20)"), ob[h][str(W)].get("yarim1|havuz|kucuk(2-10)")) for h in hs]
        d0, d1 = [], []
        for x in e0:
            if all(y and y[1] is not None for y in x): d0.append(x[0][1] - x[1][1]); d1.append(x[2][1] - x[3][1])
        if len(hs) < 5: continue
        print(f"W{W}: Δ=(≥20)−(2-10) hisse n={len(hs)}, ort {np.mean(dl):+.3f}, hisse>0 %{np.mean(np.array(dl) > 0) * 100:.0f}; yarı-yarı güvenirlik n={len(d0)} ρ={sp(d0, d1)[0]:+.2f} p={sp(d0, d1)[1]:.3f}" if len(d0) > 10 else f"W{W}: yarı-yarı n={len(d0)} yetersiz")
        for an, ak in (("likidite(log devir)", "devir"), ("oynaklık", "vol"), ("rölatif tick", "tick"), ("fiyat", "fiyat")):
            x = [math.log(feat[h][ak]) if ak in ("devir", "fiyat") else feat[h][ak] for h in hs]; r, p = sp(x, dl)
            print(f"   Δ ~ {an:20s} ρ={r:+.2f} p={p:.3f}")
        s = {}
        for h, d in zip(hs, dl): s.setdefault(SEK[h], []).append(d)
        tot = np.var(dl) * len(dl); within = sum(np.var(v) * len(v) for v in s.values())
        print(f"   sektör η² ≈ {1 - within / tot:.2f} (sektör sayısı {len(s)}, düzeltmesiz)")
    print("Eşik eğrisi (havuz, W15): hisse başına ilk kova (işaretli ort >0 ve sonraki kova >0)")
    for W in (15, 30):
        th = []
        for h, v in ob.items():
            if str(W) not in v: continue
            seq = [(ad, v[str(W)].get(f"havuz|{ad}|her_iki")) for ad in ["0-2", "2-5", "5-10", "10-15", "15-20", "20-30", ">=30"]]
            seq = [(a, x[1]) for a, x in seq if x]
            for i in range(len(seq) - 1):
                if seq[i][1] > 0 and seq[i + 1][1] > 0: th.append(seq[i][0]); break
            else: th.append("yok")
        from collections import Counter
        print(f"  W{W}: {dict(Counter(th))}")
    for g in ("likidite", "oynaklik", "tick"):
        for W in (15, 30):
            xs = []
            for t in (1, 2, 3):
                a = R["B"].get(f"{W}|havuz|kucuk(2-10)|her_iki", {}).get(f"{g}:{t}"); b = R["B"].get(f"{W}|havuz|buyuk(>=20)|her_iki", {}).get(f"{g}:{t}")
                xs.append(f"T{t}:{a['ort']:+.3f}/{b['ort']:+.3f}" if a and b else f"T{t}:—")
            print(f"  {g} W{W} (küçük/büyük): " + "  ".join(xs))


{"A": Aozet, "B": Bozet, "M": Mozet, "F": Fozet}[bol]()
