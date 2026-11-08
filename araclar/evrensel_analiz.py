"""Evrensel test: holding bulguları (A kurum rolü, B pay eşiği) BIST100'de geçerli mi? Ön kayıt: C:\\dev\\_notlar\\akd30\\dakika\\EVRENSEL_KAYIT.md
Kullanım: python evrensel_analiz.py [--perm 1000] [--hisse A,B] [--cikti evrensel_sonuc.json]
LLM'siz. holding_analiz.py'den yükleme/özellik/rank/BH içe aktarılır (kopya yok).
Sıfır: gün içi dairesel kaydırma; AYNI kesir tüm hisselerde (hisse-gün bağımlılığı korunur). Toplulaştırma = hisse-ağırlıksız ortalama (kurum-özel B hariç: havuzlanmış toplam).
"""
from __future__ import annotations
import json, sys, time
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parent))
import holding_analiz as H

CIKTI = H.CIKTI
WIN = (5, 15, 30, 60)
EDGES = [0.0, 0.02, 0.05, 0.10, 0.15, 0.20, 0.30, 9.0]
EDGE_AD = ["0-2", "2-5", "5-10", "10-15", "15-20", "20-30", ">=30"]
KOV3 = {"kucuk(2-10)": (0.02, 0.10), "orta(10-20)": (0.10, 0.20), "buyuk(>=20)": (0.20, 9.0)}
TOPK = 12
SEED = 20261107

SEKTOR = {}
for _s, _l in {
    "banka": "AKBNK GARAN ISCTR VAKBN YKBNK HALKB ALBRK TSKB",
    "holding": "KCHOL SAHOL AGHOL ALARK DOHOL GLYHO PAHOL TKFEN BINHO BERA BRYAT",
    "sanayi": "ASTOR ENKAI FROTO GUBRF SASA SISE TOASO AKCNS AKSA ARCLK BTCIM CIMSA DOAS ECILC ECZYT EGEEN EGGUB EUREN GLRMK HEKTS KARSN KCAER KORDS LMKDC OBAMS OTKAR OYAKC TCKRC TTRAK VESTL",
    "enerji": "PETKM TUPRS AHGAZ AKFYE AKSEN AYGAZ CANTE CWENE ENERY ENJSA ENTRA GWIND ODAS TRENJ ZOREN",
    "perakende": "AEFES BIMAS MGROS CCOLA MAVI SOKM TABGD TUKAS ULKER",
    "ulasim": "PGSUS TAVHL THYAO GRSEL RYSAS",
    "metal": "EREGL KRDMD TRALT TRMET BRSAN CVKMD ISDMR",
    "gayrimenkul": "EKGYO RGYAS SNGYO TRGYO",
    "teknoloji_savunma": "ASELS TCELL TTKOM ALTNY KATMR",
    "diger": "ANHYT ANSGR FENER ISMEN MPARK TURSG",
}.items():
    for _k in _l.split(): SEKTOR[_k] = _s


def tick(p):
    for lim, t in ((20, .01), (50, .02), (100, .05), (250, .10), (500, .25), (1000, .50), (2500, 1.0)):
        if p < lim: return t
    return 2.5


def yukle_hepsi(secili=None):
    """Her JSON bir kez okunur. {hisse: [d,...]} — H.yukle ile aynı yapı."""
    snaps, fiy, step = {}, {}, {}
    for gun in H.gunler():
        g = H.KOK / gun
        fj = json.loads((g / "fiyat_1dk.json").read_text(encoding="utf-8"))["f"]
        fiy[gun] = fj
        hv = {}
        for p in sorted((g / "seri_hacim").glob("*.json")):
            try: hv[p.stem] = json.loads(p.read_text(encoding="utf-8"))
            except Exception: pass
        for p in sorted((g / "seri").glob("*.json")):
            try: j = json.loads(p.read_text(encoding="utf-8"))
            except Exception: continue
            h = hv.get(p.stem)
            if not h: continue
            for hs, rows in j.items():
                hac = h.get(hs)
                if rows and hac and (secili is None or hs in secili):
                    snaps.setdefault((hs, gun), []).append((H.dk(p.stem), {r[0]: r[1] for r in rows}, float(hac))); step[hs] = 1
        for p in sorted((g / "seri100").glob("*.json")):
            try: j = json.loads(p.read_text(encoding="utf-8"))
            except Exception: continue
            for hs, rows in (j.get("seri") or {}).items():
                hac = (j.get("hacim") or {}).get(hs)
                if not (rows and hac) or (secili is not None and hs not in secili) or step.get(hs) == 1: continue
                snaps.setdefault((hs, gun), []).append((H.dk(p.stem), {r[0]: r[1] for r in rows}, float(hac))); step[hs] = 5
    out = {}
    for (hs, gun), sn in sorted(snaps.items(), key=lambda x: (x[0][0], x[0][1])):
        fj = fiy[gun]
        if hs not in fj or len(sn) < 30: continue
        sn.sort(key=lambda s: s[0])
        sel, last = [], 0
        for i, s in enumerate(sn):
            if s[2] < last: continue
            last = s[2]; sel.append(i)
        sn = [sn[i] for i in sel]
        kur = sorted({k for s in sn for k in s[1]}); ki = {k: i for i, k in enumerate(kur)}
        L = np.zeros((len(kur), len(sn)))
        for i, (m, lots, h) in enumerate(sn):
            for k, v in lots.items(): L[ki[k], i] = v
        uz = step[hs] == 1
        out.setdefault(hs, []).append({"pmf": H.ffill_tam(fj[hs]), "xmf": H.ffill_tam(fj.get("XU030", {})), "gun": gun, "t": np.array([s[0] for s in sn]), "H": np.array([s[2] for s in sn]),
                                      "kur": kur, "L": L, "pm": H.dakika_vektor(fj[hs]), "xm": H.dakika_vektor(fj.get("XU030", {})), "step": 1 if uz else 5, "tol": 2 if uz else 6})
    return out


def ozellikler(D):
    ret = {}
    for d in D:
        P = d["pm"][d["t"]]; ret.setdefault("fiyat", []).append(float(np.nanmedian(P)))
        ret.setdefault("hac", []).append(float(np.nanmax(d["H"])))
    pm = np.concatenate([np.diff(np.log(d["pm"][570:1050:5][~np.isnan(d["pm"][570:1050:5])])) for d in D])
    return {"fiyat": float(np.median(ret["fiyat"])), "devir": float(np.mean(ret["hac"])), "vol": float(np.nanstd(pm) * 100), "tick": tick(np.median(ret["fiyat"])) / np.median(ret["fiyat"]) * 1e4}


def tercile_ata(feat, anahtar):
    v = np.array([f[anahtar] for f in feat.values()]); q = np.quantile(v, [1 / 3, 2 / 3])
    return {h: int(np.searchsorted(q, f[anahtar])) + 1 for h, f in feat.items()}


def rho_mat(Xr, Mx, Yr, My):
    """Xr (K×T, NaN→0), Mx maske; Yr (T×Q), My (T×Q). Dönüş K×Q rank-ρ (n<40 → NaN), n (K,Q)."""
    n = Mx @ My; sx = Xr @ My; sy = Mx @ Yr; sxy = Xr @ Yr; sxx = (Xr * Xr) @ My; syy = Mx @ (Yr * Yr)
    with np.errstate(all="ignore"):
        cov = sxy - sx * sy / n; vx = sxx - sx * sx / n; vy = syy - sy * sy / n
        r = cov / np.sqrt(vx * vy)
    r[n < 40] = np.nan
    return r, n


def kaydirma_idx(uz_gun, gun_sira, U):
    """uz_gun: günlük uzunluklar; gun_sira: gün adı sırası listesi; U[gun_ad] (P,) kesirler → idx (T×(1+P))."""
    P = next(iter(U.values())).shape[0]
    cols, off = [], 0
    for (gun, T) in uz_gun:
        s = np.floor(U[gun] * T).astype(int)
        base = np.arange(T)[:, None]
        idx = np.concatenate([np.arange(T)[:, None], (base - s[None, :]) % T], axis=1) + off
        cols.append(idx); off += T
    return np.concatenate(cols, axis=0)


class Acc:
    def __init__(self): self.d = {}
    def add(self, key, vec, w=1.0):
        a = self.d.get(key)
        if a is None: self.d[key] = [vec.astype(np.float64).copy(), 1.0]
        else: a[0] += vec; a[1] += 1.0


def kurum_adlari():
    sys.path.insert(0, "C:/dev/takas-analiz")
    try:
        from takas_radar import kurum_adi as ka
        return ka
    except Exception:
        return None


def main():
    P = 1000; secili = None; cikti = CIKTI / "evrensel_sonuc.json"
    if "--perm" in sys.argv: P = int(sys.argv[sys.argv.index("--perm") + 1])
    if "--hisse" in sys.argv: secili = set(sys.argv[sys.argv.index("--hisse") + 1].split(","))
    if "--cikti" in sys.argv: cikti = CIKTI / sys.argv[sys.argv.index("--cikti") + 1]
    t0 = time.time()
    DATA = yukle_hepsi(secili)
    hisseler = sorted(DATA)
    print(f"yüklendi {len(hisseler)} hisse, {time.time() - t0:.0f} sn; günler {sorted({d['gun'] for D in DATA.values() for d in D})}", flush=True)
    feat = {h: ozellikler(DATA[h]) for h in hisseler}
    gruplar = {}
    for ad, anahtar in (("likidite", "devir"), ("oynaklik", "vol"), ("tick", "tick")):
        for h, t in tercile_ata(feat, anahtar).items(): gruplar.setdefault(h, []).append(f"{ad}:{t}")
    for h in hisseler: gruplar[h] = ["ALL", "sek:" + SEKTOR.get(h, "diger")] + gruplar[h]
    gun_listesi = sorted({d["gun"] for D in DATA.values() for d in D})
    rng = np.random.default_rng(SEED)
    U = {g: rng.uniform(1 / 8, 7 / 8, P) for g in gun_listesi}
    accA, accB, accP = Acc(), Acc(), Acc()                # A (kurum×W×hedef), B (ortalamaların ortalaması), P (havuzlanmış: num/den)
    accP2 = {}
    obsA = {}                                            # (kurum,W,hedef) -> {hisse: rho}
    loo = {}                                             # (kurum,W) -> {hisse: [5 LOO + 3 tod]}
    obsB = {}                                            # hisse -> W -> cfg -> [n, ort]
    rel = {}                                             # relabel: (kurum,W,kova) -> {obs:[num,den], null: [num(R),den(R)]}
    R = 300
    rrng = np.random.default_rng(SEED + 1)
    for hx, hs in enumerate(hisseler):
        D = DATA[hs]
        br = {}
        for d in D:
            for i, k in enumerate(d["kur"]): br[k] = br.get(k, 0) + float(np.abs(np.diff(d["L"][i])).sum())
        top = [k for k, _ in sorted(br.items(), key=lambda x: -x[1])[:TOPK]]
        uz_gun = [(d["gun"], len(d["t"])) for d in D]
        IDX = kaydirma_idx(uz_gun, gun_listesi, U)
        gun_v = np.concatenate([np.full(len(d["t"]), gi) for gi, d in enumerate(D)])
        t_v = np.concatenate([d["t"] for d in D])
        grp = gruplar[hs]
        for W in WIN:
            pays, concs, oncs, fwds, dHs, doms = [], [], [], [], [], []
            for d in D:
                pay, conc, onc = H.ozellik(d, W)
                idx = {k: i for i, k in enumerate(d["kur"])}
                m = np.full((TOPK, pay.shape[1]), np.nan)
                for r, k in enumerate(top):
                    if k in idx: m[r] = pay[idx[k]]
                ap = np.where(np.isnan(pay), -1.0, np.abs(pay)); arg = ap.argmax(0)
                dom = pay[arg, np.arange(pay.shape[1])]; dom[np.isnan(pay).all(0)] = np.nan
                pays.append(m); concs.append(conc); oncs.append(onc); doms.append(dom)
                fwds.append(H.ileri(d, W))
                j = H.idx_onceki(d["t"], d["t"] - W, d["tol"]); dH = np.full(len(d["t"]), np.nan)
                ok = j >= 0; dH[ok] = d["H"][ok] - d["H"][j[ok]]; dHs.append(dH)
            PAY = np.concatenate(pays, axis=1); DOM = np.concatenate(doms)
            conc, onc, fwd, dH = np.concatenate(concs), np.concatenate(oncs), np.concatenate(fwds), np.concatenate(dHs)
            PAYX = np.vstack([PAY, DOM[None, :]]); rows = top + ["DOM"]
            # ---------- A: rank-ρ (eşzamanlı, önceki, sonraki)
            Xr = np.vstack([H.rank(r) for r in PAYX]); Mx = (~np.isnan(Xr)).astype(float); Xr0 = np.nan_to_num(Xr)
            hedef = {"esz": conc, "onc": onc, "ileri": fwd}
            for hn, y in hedef.items():
                yr = H.rank(y); my = (~np.isnan(yr)).astype(float); yr0 = np.nan_to_num(yr)
                Yr, My = yr0[IDX], my[IDX]
                r, n = rho_mat(Xr0, Mx, Yr, My)
                for ri, k in enumerate(rows):
                    if np.isnan(r[ri, 0]): continue
                    v = np.nan_to_num(r[ri])
                    obsA.setdefault((k, W, hn), {})[hs] = float(r[ri, 0])
                    for g in grp[:2]: accA.add((k, W, hn, g), v)
                if hn == "esz":      # gün-bırak-bir + saat dilimi (yalnız gözlem)
                    cms = [(gun_v != gi).astype(float) for gi in range(len(D))] + [((t_v >= a) & (t_v < b)).astype(float) for a, b in ((630, 720), (720, 900), (900, 1050))]
                    for ci, cm in enumerate(cms):
                        a_ = Mx * cm[None, :]; b_ = my * cm
                        n_ = a_ @ b_; sx = Xr0 @ b_; sy = a_ @ yr0; sxy = (Xr0 * cm[None, :]) @ yr0
                        sxx = (Xr0 * Xr0) @ b_; syy = a_ @ (yr0 * yr0)
                        with np.errstate(all="ignore"):
                            rr = (sxy - sx * sy / n_) / np.sqrt((sxx - sx * sx / n_) * (syy - sy * sy / n_))
                        rr[n_ < 30] = np.nan
                        for ri, k in enumerate(rows):
                            loo.setdefault((k, W), {}).setdefault(hs, [np.nan] * 8)[ci] = float(rr[ri])
            # ---------- B: doz-cevap
            y0 = np.nan_to_num(conc); vm = (~np.isnan(conc)).astype(float)
            Ys, Vs = y0[IDX], vm[IDX]
            cfgs, kind = [], []       # (anahtar, wabs, wsgn)
            terc = np.full(len(dH), 0)
            v = dH[~np.isnan(dH)]
            if len(v) > 10:
                q = np.quantile(v, [1 / 3, 2 / 3]); terc = np.where(np.isnan(dH), 0, np.searchsorted(q, np.nan_to_num(dH)) + 1)

            def add_cfg(ver, ad, lo, hi, mats, mode, hmask=None):
                wa = np.zeros(len(conc)); ws = np.zeros(len(conc))
                for s in (1, -1):
                    m = np.zeros(len(conc))
                    for pm in mats:
                        mm = (s * np.nan_to_num(pm, nan=-9) >= lo) & (s * np.nan_to_num(pm, nan=-9) < hi)
                        m += mm
                    if hmask is not None: m = m * hmask
                    cfgs.append(((ver, ad, "alici" if s == 1 else "satici"), m, s * m, mode))
                    wa += m; ws += s * m
                cfgs.append(((ver, ad, "her_iki"), wa, ws, mode))
            for lo, hi, ad in zip(EDGES[:-1], EDGES[1:], EDGE_AD):
                add_cfg("havuz", ad, lo, hi, list(PAY), "ort")
                add_cfg("baskin", ad, lo, hi, [DOM], "ort")
            for ad, (lo, hi) in KOV3.items():
                add_cfg("havuz", ad, lo, hi, list(PAY), "ort"); add_cfg("baskin", ad, lo, hi, [DOM], "ort")
                for tt in (1, 2, 3): add_cfg(f"hacim{tt}", ad, lo, hi, list(PAY), "ort_az", (terc == tt).astype(float))
                for kk in ("MLB", "GRM"):
                    if kk in top: add_cfg("k_" + kk, ad, lo, hi, [PAY[top.index(kk)]], "havuz")
            Wa = np.stack([c[1] for c in cfgs], axis=1); Ws = np.stack([c[2] for c in cfgs], axis=1)
            num = Ws.T @ Ys; den = Wa.T @ Vs           # G×Q
            with np.errstate(all="ignore"): mean = num / den
            nobs = den[:, 0]
            obsB.setdefault(hs, {})[W] = {}
            for gi, (key, _, _, mode) in enumerate(cfgs):
                kstr = "|".join(key)
                if mode in ("ort", "ort_az"):
                    if nobs[gi] >= (15 if mode == "ort" else 8):
                        vec = np.nan_to_num(mean[gi], nan=0.0)
                        for g in grp: accB.add((W, kstr, g), vec)
                        obsB[hs][W][kstr] = [float(nobs[gi]), float(mean[gi, 0])]
                else:
                    for g in grp[:2]:
                        a = accP2.setdefault((W, kstr, g), [np.zeros(num.shape[1]), np.zeros(num.shape[1])])
                        a[0] += np.nan_to_num(num[gi]); a[1] += np.nan_to_num(den[gi])
            # yarı-yarı (gün sırası 0,2,4 / 1,3) — havuz kovaları 3'lü + her iki taraf, yalnız gözlem
            for hf in (0, 1):
                dm = np.array([(gi % 2) == hf for gi in gun_v]).astype(float)
                for gi, (key, wa, ws, mode) in enumerate(cfgs):
                    if key[0] in ("havuz", "baskin") and key[1] in KOV3 and key[2] == "her_iki":
                        d_ = float((wa * dm * vm).sum())
                        obsB[hs][W][f"yarim{hf}|{key[0]}|{key[1]}"] = [d_, float((ws * dm * y0).sum() / d_) if d_ >= 8 else None]
            # relabel (mekanizma b): MLB/GRM kovası yerine her sütunda rastgele bir kurumun payı
            if W in (15, 30):
                for kk in ("MLB", "GRM"):
                    if kk not in top: continue
                    ri = rrng.integers(0, TOPK, (len(conc), R)); prel = PAY[ri, np.arange(len(conc))[:, None]]
                    for ad, (lo, hi) in KOV3.items():
                        ob_n = ob_d = 0.0; nl_n = np.zeros(R); nl_d = np.zeros(R)
                        for s in (1, -1):
                            row = PAY[top.index(kk)]
                            mo = (s * np.nan_to_num(row, nan=-9) >= lo) & (s * np.nan_to_num(row, nan=-9) < hi)
                            ob_n += s * (mo * y0).sum(); ob_d += (mo * vm).sum()
                            mr = (s * np.nan_to_num(prel, nan=-9) >= lo) & (s * np.nan_to_num(prel, nan=-9) < hi)
                            nl_n += s * (mr * y0[:, None]).sum(0); nl_d += (mr * vm[:, None]).sum(0)
                        a = rel.setdefault((kk, W, ad), [0.0, 0.0, np.zeros(R), np.zeros(R)])
                        a[0] += ob_n; a[1] += ob_d; a[2] += nl_n; a[3] += nl_d
        if (hx + 1) % 10 == 0: print(f"  {hx + 1}/{len(hisseler)} hisse, {time.time() - t0:.0f} sn", flush=True)
    # ---------- toparla
    def sum_stat(acc_item, P_):
        s, c = acc_item
        m = s / c
        o, nl = m[0], m[1:]
        return float(o), float(nl.mean()), float(nl.std() + 1e-12), float((1 + (np.abs(nl - nl.mean()) >= abs(o - nl.mean())).sum()) / (1 + len(nl))), int(c)
    sonuc = {"hisseler": hisseler, "gunler": gun_listesi, "perm": P, "sektor": {h: SEKTOR.get(h, "diger") for h in hisseler}, "ozellik": feat, "A": {}, "B": {}, "P": {}, "loo": {}, "obsA": {}, "obsB": obsB, "rel": {}}
    for (k, W, hn, g), a in accA.d.items():
        o, mu, sd, p, c = sum_stat(a, P)
        sonuc["A"].setdefault(f"{k}|{W}|{hn}", {})[g] = {"rho": round(o, 4), "z": round((o - mu) / sd, 2), "p": round(p, 4), "n": c}
    for (k, W, hn), dd in obsA.items(): sonuc["obsA"][f"{k}|{W}|{hn}"] = {h: round(v, 4) for h, v in dd.items()}
    for (W, ks, g), a in accB.d.items():
        o, mu, sd, p, c = sum_stat(a, P)
        sonuc["B"].setdefault(f"{W}|{ks}", {})[g] = {"ort": round(o, 4), "z": round((o - mu) / sd, 2), "p": round(p, 4), "n": c}
    for (W, ks, g), (nu, de) in accP2.items():
        with np.errstate(all="ignore"): m = nu / de
        o, nl = m[0], m[1:]; nl = nl[~np.isnan(nl)]
        if not np.isfinite(o) or len(nl) < 50: continue
        sonuc["P"].setdefault(f"{W}|{ks}", {})[g] = {"ort": round(float(o), 4), "n": int(de[0]), "z": round(float((o - nl.mean()) / (nl.std() + 1e-12)), 2), "p": round(float((1 + (np.abs(nl - nl.mean()) >= abs(o - nl.mean())).sum()) / (1 + len(nl))), 4)}
    for (k, W), dd in loo.items(): sonuc["loo"][f"{k}|{W}"] = {h: [None if np.isnan(x) else round(x, 3) for x in v] for h, v in dd.items()}
    for (kk, W, ad), (on, od, nn, nd) in rel.items():
        with np.errstate(all="ignore"): ns = nn / nd
        ns = ns[~np.isnan(ns)]
        sonuc["rel"][f"{kk}|{W}|{ad}"] = {"obs": round(float(on / od), 4) if od else None, "n": int(od), "null_ort": round(float(ns.mean()), 4), "null_sd": round(float(ns.std()), 4), "z": round(float((on / od - ns.mean()) / (ns.std() + 1e-12)), 2) if od else None}
    cikti.write_text(json.dumps(sonuc, ensure_ascii=False), encoding="utf-8")
    print(f"bitti {time.time() - t0:.0f} sn → {cikti}")


if __name__ == "__main__":
    main()
