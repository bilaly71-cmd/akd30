# -*- coding: utf-8 -*-
"""B17 ölçer (salt okur, canlıya bağlı değil): yabancı kurumların BIST30'da gün içi alış/satış fiyat dezavantajı.

Ölçü (hisse-gün, grup G):
  alış_bp  = (G ort. alış  − VWAP) / VWAP · 1e4   (+ = pahalı aldı = dezavantaj)
  satış_bp = (G ort. satış − VWAP) / VWAP · 1e4   (− = ucuz sattı = dezavantaj)

Kaynak: TAKAS/data/raw/anlik/<GUN>/hisse_<KOD>.json = Fintables AKD anlık görüntüsü (takas_radar/anlik.py hisse_sade):
  kurum, net_lot (net.size), net_tl (= net.size · net.cost), net_mal (net.cost), hacim (total.volume, İKİ YÖNLÜ TL),
  mal (total.cost). Alış/satış ayrı gelmez; türetilir:
    L = hacim/mal (iki yönlü lot) · A_tl=(hacim+net_tl)/2 · S_tl=(hacim−net_tl)/2 · A_lot=(L+net_lot)/2 · S_lot=(L−net_lot)/2
  Doğrulama: kurum_MLB.json (kurum_sade: alis_lot/alis_mal/satis_lot/satis_mal AYRI gelir) ile türetilen MLB alış/satış.
VWAP = Σhacim / ΣL (günün tüm kurum satırları) → AKD gün toplamıyla birebir aynı kapsam (açılış eşleşmesi + sürekli
  işlem + kapanış seansı; görüntü ≥18:10 ise). Kapsam testleri: Σhacim/2 = seri_hacim son dosyası; VWAP ∈ [min,max] fiyat_1dk.
Grup sözlüğü: takas-analiz/config/kurumlar.yaml 'grup' (yabanci_global; kurumsal_araci+yerli_kurumsal_fon;
  perakende_aday; banka_saklama). Duyarlılık: akd30_k1.YABANCI_ARACI (YAT, HSY, GLB) ayrı satır.
İstatistik: gün kümeli: gün içi hisse ortalaması (eşit ya da TL ağırlıklı), günler arası ortalama, tG = ort/(sd/√n_gün).
Kural: 17.11 tamamen dışarıda; 16.11 gün sonu görüntüsü dahil (12:40-14:43 canlı boşluğu gün sonu AKD toplamını
  etkilemez), duyarlılık satırı 16.11'siz. Görüntü saati <18:10 olan hisse-gün dışarıda (kapanış seansı eksik).
Kullanım: python olcu_b17_yabanci_vwap.py [--json CIKTI.json]
"""
import json
import math
import os
import sys
from collections import defaultdict
from pathlib import Path

TAKAS = Path(os.environ.get("TAKAS_KOK", "C:/dev/takas-analiz"))
ANLIK = TAKAS / "data/raw/anlik"
YAML = TAKAS / "config/kurumlar.yaml"
# akd30_anlik.py:24 kopyası (canlı modül içe aktarılmaz)
BIST30 = ("AEFES AKBNK ASELS ASTOR BIMAS EKGYO ENKAI EREGL FROTO GARAN GUBRF ISCTR KCHOL KRDMD MGROS "
          "PETKM PGSUS SAHOL SASA SISE TAVHL TCELL THYAO TOASO TRALT TRMET TTKOM TUPRS VAKBN YKBNK").split()
TERS_L = ("IYM", "GRM", "AYX")      # akd30_kitap.py:48 (L1 "ters" kurumları)
DISLA = {"2026-11-17"}
YARIM = "2026-11-16"
KAPANIS = "18:10"
MIN_TL = 1e6                         # grup tarafı bu TL'nin altındaysa o hisse-gün o taraf için ölçülmez
MIN_HISSE = 20


def oku(p):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None


def gruplar():
    import yaml
    y = yaml.safe_load(YAML.read_text(encoding="utf-8"))["kurumlar"]
    g = defaultdict(set)
    for k, v in y.items():
        if isinstance(v, dict):
            g[v.get("grup")].add(k)
    return {"yabanci": g["yabanci_global"], "MLB": {"MLB"}, "yab_araci": {"YAT", "HSY", "GLB"},
            "yerli_kurumsal": g["kurumsal_araci"] | g["yerli_kurumsal_fon"], "bireysel": g["perakende_aday"],
            "banka": g["banka_saklama"]}


def ayir(r):
    H, m, n, N = r.get("hacim") or 0, r.get("mal") or 0, r.get("net_lot") or 0, r.get("net_tl") or 0
    if H <= 0 or m <= 0:
        return None
    L = H / m
    return (H + N) / 2, (L + n) / 2, (H - N) / 2, (L - n) / 2, L


def bp(x, ref):
    return (x / ref - 1) * 1e4


def yuzde(a, q):
    a = sorted(a)
    if not a:
        return float("nan")
    i = (len(a) - 1) * q
    lo, hi = math.floor(i), math.ceil(i)
    return a[lo] + (a[hi] - a[lo]) * (i - lo)


def son_hacim(gd, h):
    fs = sorted((gd / "seri_hacim").glob("*.json")) if (gd / "seri_hacim").is_dir() else []
    if not fs:
        return None, None
    d = oku(fs[-1]) or {}
    return d.get(h), fs[-1].stem


def topla():
    G = gruplar()
    kayit, dogrula, kapsam, atla = [], [], [], defaultdict(int)
    for gd in sorted(p for p in ANLIK.iterdir() if p.is_dir()):
        gun = gd.name
        if gun in DISLA:
            atla["17.11 kural"] += 1
            continue
        dosyalar = [h for h in BIST30 if (gd / f"hisse_{h}.json").exists()]
        if len(dosyalar) < MIN_HISSE:
            atla[f"<{MIN_HISSE} hisse dosyası"] += 1
            continue
        f1 = (oku(gd / "fiyat_1dk.json") or {}).get("f") or {}
        mlb = oku(gd / "kurum_MLB.json") or {}
        mlb_ok = mlb.get("veri_gunu") == gun and str(mlb.get("okuma", ""))[11:16] >= KAPANIS
        mlb_r = {r["hisse"]: r for r in (mlb.get("satirlar") or [])} if mlb_ok else {}
        for h in dosyalar:
            j = oku(gd / f"hisse_{h}.json") or {}
            if j.get("veri_gunu") != gun:
                atla["veri_gunu farklı"] += 1
                continue
            if str(j.get("okuma", ""))[11:16] < KAPANIS:
                atla["görüntü <18:10"] += 1
                continue
            rows = {r["kurum"]: r for r in j.get("satirlar") or []}
            par = {k: ayir(r) for k, r in rows.items()}
            par = {k: v for k, v in par.items() if v}
            sH = sum(rows[k]["hacim"] for k in par)
            sL = sum(v[4] for v in par.values())
            if sL <= 0:
                continue
            vw = sH / sL
            hac1 = sH / 2
            sh, sh_t = son_hacim(gd, h)
            fs = [x for x in (f1.get(h) or {}).values() if x]
            kapsam.append({"gun": gun, "hisse": h, "pay": sum(r.get("hacim_pay") or 0 for r in rows.values()),
                           "net_rel": sum(rows[k].get("net_lot") or 0 for k in par) / (sL / 2),
                           "seri_fark": (hac1 / sh - 1) if sh else None, "seri_t": sh_t,
                           "aralikta": (min(fs) * 0.999 <= vw <= max(fs) * 1.001) if fs else None})
            # doğrulama: MLB alış/satış doğrudan vs türetilen
            m = mlb_r.get(h)
            if m and "MLB" in par and m.get("alis_lot") and m.get("satis_lot"):
                A_tl, A_lot, S_tl, S_lot, L = par["MLB"]
                r = rows["MLB"]
                dogrula.append({"gun": gun, "hisse": h,
                                "hacim_fark_bp": bp(m["alis_lot"] * m["alis_mal"] + m["satis_lot"] * m["satis_mal"], m["hacim"]),
                                "mal_fark_bp": bp(m["hacim"] / (m["alis_lot"] + m["satis_lot"]), r["mal"]),
                                "alis_fark_bp": bp(A_tl / A_lot, m["alis_mal"]) if A_lot > 0 else None,
                                "satis_fark_bp": bp(S_tl / S_lot, m["satis_mal"]) if S_lot > 0 else None,
                                "netmal_alis_bp": bp(r["net_mal"], m["alis_mal"]) if r.get("net_mal") else None,
                                "alis_mal": m["alis_mal"], "turet_alis": A_tl / A_lot if A_lot > 0 else None,
                                "satis_mal": m["satis_mal"], "turet_satis": S_tl / S_lot if S_lot > 0 else None,
                                "net_mal": r.get("net_mal"), "vwap": vw, "mal": r["mal"]})
            g_out = {}
            for g, uy in G.items():
                At = Al = St = Sl = Nt = 0.0
                for k in uy & par.keys():
                    a, al, s, sl, _ = par[k]
                    At, Al, St, Sl = At + a, Al + al, St + s, Sl + sl
                    Nt += rows[k].get("net_tl") or 0
                ab = bp(At / Al, vw) if At >= MIN_TL and Al > 0 else None
                sb = bp(St / Sl, vw) if St >= MIN_TL and Sl > 0 else None
                g_out[g] = (ab, sb, At, St, Nt)
            y, yk = g_out["yabanci"], g_out["yerli_kurumsal"]
            g_out["fark_yab_yk"] = (y[0] - yk[0] if None not in (y[0], yk[0]) else None,
                                    y[1] - yk[1] if None not in (y[1], yk[1]) else None,
                                    min(y[2], yk[2]), min(y[3], yk[3]), 0)
            mlb_pay = (rows.get("MLB", {}).get("net_tl") or 0) / hac1
            ters = max(((rows.get(k, {}).get("net_tl") or 0) / hac1 for k in TERS_L), default=0)
            kayit.append({"gun": gun, "hisse": h, "vwap": vw, "hacim": hac1, "g": g_out,
                          "l1": mlb_pay >= 0.02 and ters < 0.02, "mlb_pay": mlb_pay})
    return kayit, dogrula, kapsam, atla


def ozet(kayit, g, taraf, filtre=None, agirlik=False):
    gun = defaultdict(list)
    for k in kayit:
        if filtre and not filtre(k):
            continue
        v = k["g"].get(g)
        if not v or v[taraf] is None:
            continue
        gun[k["gun"]].append((v[taraf], v[taraf + 2] if agirlik else 1.0))
    dm = [sum(b * w for b, w in l) / sum(w for _, w in l) for l in gun.values() if sum(w for _, w in l) > 0]
    hg = [b for l in gun.values() for b, _ in l]
    n = len(dm)
    if n == 0:
        return {"n_gun": 0, "n_hg": 0}
    o = sum(dm) / n
    sd = math.sqrt(sum((x - o) ** 2 for x in dm) / (n - 1)) if n > 1 else float("nan")
    return {"n_gun": n, "n_hg": len(hg), "ort": o, "tG": o / (sd / math.sqrt(n)) if n > 1 and sd > 0 else float("nan"),
            "p10": yuzde(hg, .1), "p50": yuzde(hg, .5), "p90": yuzde(hg, .9)}


def satir(ad, s):
    if not s.get("n_gun"):
        return f"{ad:<34} n=0"
    return (f"{ad:<34} gün {s['n_gun']:>2} hg {s['n_hg']:>4} | ort {s['ort']:+6.2f} tG {s['tG']:+6.2f} | "
            f"p10 {s['p10']:+7.2f} p50 {s['p50']:+6.2f} p90 {s['p90']:+7.2f}")


def main():
    kayit, dog, kap, atla = topla()
    gunler = sorted({k["gun"] for k in kayit})
    out = {"gunler": gunler, "atla": dict(atla), "tablo": {}}
    print(f"gün {len(gunler)} ({gunler[0]}..{gunler[-1]}) · hisse-gün {len(kayit)} · atlanan {dict(atla)}")
    # 1) tanım doğrulama
    def med(a):
        a = [abs(x) for x in a if x is not None]
        return (yuzde(a, .5), yuzde(a, .9), max(a)) if a else (None,) * 3
    for alan in ("hacim_fark_bp", "mal_fark_bp", "alis_fark_bp", "satis_fark_bp", "netmal_alis_bp"):
        p50, p90, mx = med([d[alan] for d in dog])
        print(f"DOĞRULA MLB n={len(dog)} {alan:<15} |fark| p50 {p50:.3f} p90 {p90:.3f} max {mx:.2f} bp")
    for d in sorted(dog, key=lambda d: -abs(d["netmal_alis_bp"] or 0))[:1] + dog[-2:]:
        print(f"  örnek {d['gun']} {d['hisse']}: alis_mal {d['alis_mal']} türet {d['turet_alis']:.3f} · satis_mal "
              f"{d['satis_mal']} türet {d['turet_satis']:.3f} · net_mal {d['net_mal']} · mal {d['mal']} · VWAP {d['vwap']:.3f}")
    # 2) kapsam
    sf = [abs(c["seri_fark"]) * 1e4 for c in kap if c["seri_fark"] is not None]
    print(f"KAPSAM hisse-gün {len(kap)}: Σhacim_pay p50 {yuzde([c['pay'] for c in kap], .5):.4f} min "
          f"{min(c['pay'] for c in kap):.4f} · |Σnet_lot|/lot p90 {yuzde([abs(c['net_rel']) for c in kap], .9):.2e} · "
          f"AKD/seri_hacim |fark| p50 {yuzde(sf, .5):.2f} p90 {yuzde(sf, .9):.2f} bp (n {len(sf)}, son dosya saatleri "
          f"{sorted({c['seri_t'] for c in kap if c['seri_t']})[:3]}) · VWAP 1dk aralıkta "
          f"{sum(1 for c in kap if c['aralikta'])}/{sum(1 for c in kap if c['aralikta'] is not None)}")
    # 3) ana tablo
    alt = [("", None),
           ("·<10TL", lambda k: k["vwap"] < 10), ("·≥10TL", lambda k: k["vwap"] >= 10),
           ("·16.11'siz", lambda k: k["gun"] != YARIM),
           ("·yab net alıcı", lambda k: k["g"]["yabanci"][4] > 0), ("·yab net satıcı", lambda k: k["g"]["yabanci"][4] < 0),
           ("·L1 günü(MLB pay≥2%)", lambda k: k["l1"])]
    for g in ("yabanci", "MLB", "yab_araci", "yerli_kurumsal", "bireysel", "banka", "fark_yab_yk"):
        for taraf, tad in ((0, "alış"), (1, "satış")):
            for ag in (False, True):
                for ad, fl in alt:
                    if ad and (ag or g not in ("yabanci", "MLB", "fark_yab_yk")):
                        continue
                    s = ozet(kayit, g, taraf, fl, ag)
                    anahtar = f"{g}|{tad}|{'TL' if ag else 'EW'}{ad}"
                    out["tablo"][anahtar] = s
                    print(satir(anahtar, s))
    # 4) round-trip (alış_bp − satış_bp) yabancı ve yerli kurumsal, eşit ağırlık
    for g in ("yabanci", "yerli_kurumsal", "bireysel"):
        gun = defaultdict(list)
        for k in kayit:
            a, s = k["g"][g][0], k["g"][g][1]
            if a is not None and s is not None:
                gun[k["gun"]].append(a - s)
        dm = [sum(l) / len(l) for l in gun.values()]
        o = sum(dm) / len(dm)
        sd = math.sqrt(sum((x - o) ** 2 for x in dm) / (len(dm) - 1))
        print(f"GİDİŞ-DÖNÜŞ {g:<15} (alış−satış) ort {o:+.2f} bp tG {o / (sd / math.sqrt(len(dm))):+.2f} n_gün {len(dm)}")
    print("fiyat<10TL hisseler:", sorted({k['hisse'] for k in kayit if k['vwap'] < 10}))
    if "--json" in sys.argv:
        Path(sys.argv[sys.argv.index("--json") + 1]).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
