"""GUN ICI OGREN (11.11.2026, Bilal: "bugunku veriyle kendini gelistir, dakika dakika AKD, 30 hisse, teknik analizle birlestir, backtest, karne").
Her gun sonunda bir kez calisir; canli kurali DEGISTIRMEZ (karar >=20 islem gunu). Uc parca:
 A) CANLI KURAL SIM: donmus v2 UZUN giris (5 dk adim, en cok 5 aday, yeniden giris kurallari) + cikis v4, gun gun; bugun = OOS.
 B) TA x AKD: her girise teknik ozellik (gun VWAP'i, EMA trend, gun ici konum, RSI 5m, gun getirisi, FVG). Sabit 10 filtre;
    YURUYEN-ILERI: test gunu icin filtre yalniz ONCEKI gunlerden secilir (secim yanliligi yok). Tum ornek tablosu ayrica (in-sample).
 C) ALGO COZ: kurum bazinda 15 dk net/hacim ile (i) ayni an fiyat (kim fiyati yapiyor), (ii) sonraki 15 dk fiyat (kim onden gidiyor),
    (iii) onceki 15 dk fiyat (kim fiyati kovaliyor). Gun gun isaret tutarliligi. 30 hissenin bugunku dakika profili.
python gunici_ogren.py [--yaz]  -> veri/gunici_ogren.json + veri/gunici_ogren_karne.jsonl (gun basina bir satir)
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import firsat_dakika as fd  # noqa: E402
import firsat_gunici as gi  # noqa: E402

AKD = Path(__file__).resolve().parents[1]
CIKTI = AKD / "veri/gunici_ogren.json"
KARNE = AKD / "veri/gunici_ogren_karne.jsonl"
W = 15


def _ema(x: np.ndarray, n: int) -> np.ndarray:
    a, out, m = 2 / (n + 1), np.full(len(x), np.nan), np.nan
    for i, v in enumerate(x):
        if np.isnan(v):
            out[i] = m; continue
        m = v if np.isnan(m) else a * v + (1 - a) * m
        out[i] = m
    return out


def ta_seri(v: dict) -> dict:
    fa, hv = v["fiyat"], v["hacim"]
    dv = np.nan_to_num(np.diff(hv, prepend=hv[0])).clip(0)
    with np.errstate(divide="ignore", invalid="ignore"):
        adet = np.where(fa > 0, dv / fa, 0)
        vwap = np.cumsum(dv) / np.cumsum(adet)
    return {"vwap": vwap, "e20": _ema(fa, 100), "e60": _ema(fa, 300)}   # 1 dk EMA100/300 ~ 5m EMA20/60


def rsi5(fa: np.ndarray, i: int, n: int = 14) -> float:
    c = fa[:i + 1][::-1][::5][::-1]; c = c[~np.isnan(c)]
    if len(c) < n + 1:
        return np.nan
    d = np.diff(c[-(n + 1):]); u, dn = d.clip(0).mean(), (-d).clip(0).mean()
    return 100.0 if dn == 0 else float(100 - 100 / (1 + u / dn))


def ta_ozellik(v: dict, ts: dict, i: int) -> dict:
    fa = v["fiyat"]; p = fa[i]; seg = fa[:i + 1]; seg = seg[~np.isnan(seg)]
    hi, lo, ac = seg.max(), seg.min(), seg[0]
    hv = v["hacim"]; dh = hv[i] - hv[i - W] if i >= W else np.nan
    pk = sum((a[i] - (a[i - W] if not np.isnan(a[i - W]) else 0.0)) for k, a in v["net"].items() if k in PERAKENDE and not np.isnan(a[i]))
    return {"perakende15": float(pk / dh) if dh and dh > 0 else 0.0, "vwap_ust": bool(p > ts["vwap"][i]), "ema_yukari": bool(ts["e20"][i] > ts["e60"][i]), "konum": float((p - lo) / (hi - lo)) if hi > lo else 0.5,
            "rsi": rsi5(fa, i), "gun_ret": float(p / ac - 1), "fvg": gi.fvg_geri(fa, i)}


FILTRE = {
    "yok": lambda o: True,
    "vwap_ust": lambda o: o["vwap_ust"], "vwap_alt": lambda o: not o["vwap_ust"],
    "ema_yukari": lambda o: o["ema_yukari"], "ema_asagi": lambda o: not o["ema_yukari"],
    "konum_alt": lambda o: o["konum"] < 0.5, "konum_ust": lambda o: o["konum"] >= 0.5,
    "rsi_alt50": lambda o: o["rsi"] < 50, "rsi_ust50": lambda o: o["rsi"] >= 50,
    "gun_arti": lambda o: o["gun_ret"] > 0, "gun_eksi": lambda o: o["gun_ret"] <= 0,
    "fvg": lambda o: o["fvg"],
    "perakende_satici": lambda o: o["perakende15"] <= 0, "perakende_alici": lambda o: o["perakende15"] > 0,
}
PERAKENDE = ("SKY", "KVY", "TKY", "GNI")   # 8 gunde 15 dk netleri sonraki 15 dk fiyatla 8/8 gun ters isaretli (algo_coz); ters gosterge ADAYI, kural degil


def gun_sim(g: str, T: np.ndarray, D: dict, kural: dict) -> list[dict]:
    """Canli dongunun yaptigini taklit: 5 dk adim, canli() (en cok 5 uzun), ayni hisse acik pozisyonda yeni giris yok, yeniden giris kurali."""
    TS = {h: ta_seri(v) for h, v in D.items()}
    pozlar: dict[str, list[dict]] = {}
    out = []
    for i in range(len(T)):
        t = int(T[i])
        if t % 5 or t < gi.ILK_GIRIS or t > gi.SON_GIRIS:
            continue
        c = gi.canli(T, D, kural, i)
        for r in c.get("uzun", []):
            h = r["h"]; onc = pozlar.get(h, [])
            if onc:
                d_son = onc[-1]["cikis"]
                if d_son["durum"] != "kapandi" or len(onc) >= gi.TEKRAR_EN_COK:
                    continue
                hh, mm = d_son["cikis_saat"].split(":")
                if t < int(hh) * 60 + int(mm) + gi.TEKRAR_BEKLEME:
                    continue
                if len(onc) >= 2 and all(x["cikis"].get("tur") == "stop" for x in onc[-2:]):
                    continue
            d = gi.cikis_v4(D[h], T, i, gun_bitti=True)
            # cikis saati, giristen sonraki ilk tetik; ileriye bakis yalniz sonuc icin
            s = {"gun": g, "t": t, "h": h, "f": r["f"], "bf": r["kurumlar"]["bf"] if r.get("kurumlar") else None, "cikis": d, "j": i,
                 "bp": d["getiri_bp"], "tur": d.get("tur")}
            s.update(ta_ozellik(D[h], TS[h], i))
            pozlar.setdefault(h, []).append(s); out.append(s)
    return out


def ozet(L: list[dict]) -> dict:
    if not L:
        return {"n": 0}
    r = np.array([x["bp"] for x in L]); go = {}
    for x in L:
        go.setdefault(x["gun"], []).append(x["bp"])
    gm = np.array([np.mean(v) for v in go.values()])
    t = float(gm.mean() / (gm.std(ddof=1) / np.sqrt(len(gm)))) if len(gm) > 2 and gm.std() > 0 else None
    return {"n": len(L), "ort_bp": round(float(r.mean()), 1), "medyan_bp": round(float(np.median(r)), 1), "isabet": round(float((r > 0).mean()), 2),
            "toplam_bp": round(float(r.sum()), 0), "gun_arti": f"{int((gm > 0).sum())}/{len(gm)}", "t_gun": None if t is None else round(t, 2)}


def yuruyen_ileri(S: list[dict], gunler: list[str], ilk: int = 3, n_min: int = 15) -> dict:
    """Her test gunu icin: onceki gunlerde (n>=n_min) ortalamasi en iyi filtreyi sec, test gununde uygula."""
    secim, wf, ham = [], [], []
    for k in range(ilk, len(gunler)):
        g = gunler[k]; once = [x for x in S if x["gun"] in gunler[:k]]
        en, en_ort = "yok", np.mean([x["bp"] for x in once]) if once else 0
        for ad, f in FILTRE.items():
            L = [x["bp"] for x in once if f(x)]
            if len(L) >= n_min and np.mean(L) > en_ort:
                en, en_ort = ad, float(np.mean(L))
        bug = [x for x in S if x["gun"] == g]
        sec = [x for x in bug if FILTRE[en](x)]
        secim.append({"gun": g, "filtre": en, "n": len(sec), "ort_bp": round(float(np.mean([x["bp"] for x in sec])), 1) if sec else None,
                      "filtresiz_bp": round(float(np.mean([x["bp"] for x in bug])), 1) if bug else None})
        wf += sec; ham += bug
    return {"gunler": secim, "wf": ozet(wf), "filtresiz_ayni_gunler": ozet(ham)}


def algo_coz(gunler_veri: list[tuple[str, np.ndarray, dict]], min_gun: int = 6) -> dict:
    """Kurum x gun: 15 dk net/hacim ile fiyat getirisi korelasyonu (havuz: tum hisseler, 15 dk adim, ortusmesiz)."""
    acc: dict[str, dict[str, list]] = {}
    for g, T, D in gunler_veri:
        for h, v in D.items():
            fa, hv = v["fiyat"], v["hacim"]
            idx = [i for i in range(W, len(T) - W, W) if gi.ILK_GIRIS - 30 <= T[i] <= 17 * 60 + 30]
            for k, a in v["net"].items():
                for i in idx:
                    dh = hv[i] - hv[i - W]
                    if not (dh > 0) or np.isnan(a[i]) or np.isnan(fa[i - W]) or np.isnan(fa[i + W]) or np.isnan(fa[i]):
                        continue
                    b = a[i] - (a[i - W] if not np.isnan(a[i - W]) else 0.0)
                    x = acc.setdefault(k, {}).setdefault(g, [])
                    x.append((b / dh, fa[i] / fa[i - W] - 1, fa[i + W] / fa[i] - 1, fa[i - W] / fa[max(i - 2 * W, 0)] - 1 if i >= 2 * W else np.nan))
    out = {}
    for k, gd in acc.items():
        if len(gd) < min_gun:
            continue
        rows = {"anlik": [], "onculuk": [], "kovalama": []}; n = 0
        for g, L in gd.items():
            A = np.array(L, float); A = A[~np.isnan(A).any(1)]
            if len(A) < 40 or A[:, 0].std() == 0:
                continue
            n += len(A)
            rows["anlik"].append(np.corrcoef(A[:, 0], A[:, 1])[0, 1])
            rows["onculuk"].append(np.corrcoef(A[:, 0], A[:, 2])[0, 1])
            rows["kovalama"].append(np.corrcoef(A[:, 0], A[:, 3])[0, 1])
        if len(rows["anlik"]) < min_gun:
            continue
        o = {"gun": len(rows["anlik"]), "n": n}
        for ad, r in rows.items():
            r = np.array(r); o[ad] = round(float(r.mean()), 3); o[ad + "_isaret"] = f"{int((np.sign(r) == np.sign(r.mean())).sum())}/{len(r)}"
        out[k] = o
    return out


def hisse_profil_bugun(T: np.ndarray, D: dict) -> list[dict]:
    """30 hisse, bugun: gun getirisi, 5 kurum grup neti, gunun en buyuk alici/satici kurumu, grup akisinin fiyattan once mi sonra mi geldigi."""
    out = []
    for h, v in D.items():
        fa, hv = v["fiyat"], v["hacim"]; ok = ~np.isnan(fa)
        if ok.sum() < 100:
            continue
        p = fa[ok]; son = int(np.where(ok)[0][-1])
        net_son = {k: float(a[son]) for k, a in v["net"].items() if not np.isnan(a[son])}
        al = max(net_son.items(), key=lambda x: x[1]); sa = min(net_son.items(), key=lambda x: x[1])
        grup = sum(net_son.get(k, 0.0) for k in gi.KURUMLAR)
        bf = gi.bf_seri(v); ileri = np.full(len(fa), np.nan); geri = np.full(len(fa), np.nan)
        ileri[:-W] = fa[W:] / fa[:-W] - 1; geri[W:] = fa[W:] / fa[:-W] - 1
        m1 = ~np.isnan(bf) & ~np.isnan(ileri); m2 = ~np.isnan(bf) & ~np.isnan(geri)
        c_ileri = float(np.corrcoef(bf[m1][::W], ileri[m1][::W])[0, 1]) if m1.sum() > 60 else None
        c_geri = float(np.corrcoef(bf[m2][::W], geri[m2][::W])[0, 1]) if m2.sum() > 60 else None
        hac = float(np.nanmax(hv)) if (~np.isnan(hv)).any() else 0
        out.append({"h": h, "gun_ret": round(float(p[-1] / p[0] - 1) * 100, 2), "aralik": round(float((p.max() - p.min()) / p[0]) * 100, 2),
                    "hacim_mn": round(hac / 1e6), "grup5_net_mn": round(grup / 1e6, 1), "grup5_pay": round(grup / hac * 100, 1) if hac else None,
                    "en_alici": [al[0], round(al[1] / 1e6, 1)], "en_satici": [sa[0], round(sa[1] / 1e6, 1)],
                    "akis_onden": None if c_ileri is None else round(c_ileri, 2), "akis_kovalar": None if c_geri is None else round(c_geri, 2)})
    return sorted(out, key=lambda x: -x["gun_ret"])


def sim_canli(g: str, T: np.ndarray, D: dict, kural: dict, sim: dict | None) -> dict | None:
    """13.11 (E_karne oneri 2): ayni gun sim ort (sim_bugun) ile canli defter ort (kapananlar) farki. fark_bp = canli - sim.
    Canli defter yoksa (o gun kayit yok) ya da sim bossa None. Hata karneyi durdurmaz."""
    try:
        if not sim or not sim.get("n"):
            return None
        c = gi.canli_gun_ozet(gi.canli_satirlar(g, T, D, kural))
        if not c["n"]:
            return None
        return {"sim_bp": sim["ort_bp"], "sim_n": sim["n"], "canli_bp": c["ort_bp"], "canli_n": c["n"], "canli_fazla_bp": c["fazla_bp"],
                "fark_bp": round(c["ort_bp"] - sim["ort_bp"], 1)}
    except Exception as e:  # noqa: BLE001
        print("sim_canli hata", g, str(e)[:80])
        return None


def karne_tamamla(s: str, sc: dict) -> str:
    try:
        j = json.loads(s)
    except ValueError:
        return s
    if j.get("gun") and "sim_canli" not in j and sc.get(j["gun"]):
        j["sim_canli"] = sc[j["gun"]]
        return json.dumps(j, ensure_ascii=False)
    return s


def main(argv=None) -> int:
    arg = list(argv if argv is not None else sys.argv[1:])
    kural = json.loads(gi.KURAL.read_text(encoding="utf-8"))
    gunler = fd.gunler(); bugun = gunler[-1]
    veri, S = [], []
    for g in gunler:
        T, D = fd.gun_yukle(g)
        if len(D) < 10:
            continue
        veri.append((g, T, D)); S += gun_sim(g, T, D, kural)
    gl = [g for g, _, _ in veri]
    gun_tablo = {g: ozet([x for x in S if x["gun"] == g]) for g in gl}
    oos = [x for x in S if x["gun"] > kural.get("dondurma", "2026-11-10")]
    tur = {}
    for x in S:
        tur.setdefault(x["tur"], []).append(x["bp"])
    filt = {ad: ozet([x for x in S if f(x)]) for ad, f in FILTRE.items()}
    r = {"bugun": bugun, "gunler": gl, "kural_surum": kural.get("surum"), "cikis": gi.CIKIS,
         "sim": {"tum": ozet(S), "oos": ozet(oos), "gun": gun_tablo, "cikis_tur": {k: {"n": len(v), "ort_bp": round(float(np.mean(v)), 1)} for k, v in tur.items()}},
         "bugun_islem": [{k: x[k] for k in ("t", "h", "f", "bp", "tur", "vwap_ust", "ema_yukari", "fvg")} | {"konum": round(x["konum"], 2), "rsi": None if np.isnan(x["rsi"]) else round(x["rsi"]), "cikis": x["cikis"].get("cikis_saat")}
                         for x in S if x["gun"] == bugun],
         "ta_filtre_insample": filt, "yuruyen_ileri": yuruyen_ileri(S, gl),
         "algo": algo_coz(veri), "hisse_bugun": hisse_profil_bugun(veri[-1][1], veri[-1][2])}
    print(json.dumps({k: r[k] for k in ("bugun", "sim", "yuruyen_ileri")}, ensure_ascii=False, indent=1, default=str))
    print("TA in-sample:", json.dumps(filt, ensure_ascii=False))
    al = sorted(r["algo"].items(), key=lambda x: -abs(x[1]["onculuk"]))[:12]
    print("ALGO (onculuk sirali):"); [print(k, v) for k, v in al]
    print("HISSE BUGUN:"); [print(x) for x in r["hisse_bugun"]]
    if "--yaz" in arg:
        CIKTI.write_text(json.dumps(r, ensure_ascii=False, separators=(",", ":"), default=str), encoding="utf-8")
        satir = {"gun": bugun, "sim_bugun": gun_tablo.get(bugun), "oos": r["sim"]["oos"], "tum": r["sim"]["tum"], "wf": r["yuruyen_ileri"]["wf"],
                 "wf_filtre_bugun": r["yuruyen_ileri"]["gunler"][-1] if r["yuruyen_ileri"]["gunler"] else None,
                 # GOLGE (11.11'de donduruldu; 12.11+ OOS): perakende (SKY/KVY/TKY/GNI) 15 dk net satici iken girisler vs alici iken
                 "golge_perakende": {ad: ozet([x for x in S if x["gun"] == bugun and FILTRE[ad](x)]) for ad in ("perakende_satici", "perakende_alici")}}
        ks = {}   # gecmis gun: karnede yazili sim_bugun esas (karne ne dediyse o); bugun: yeni sim
        for s in (KARNE.read_text(encoding="utf-8").splitlines() if KARNE.exists() else []):
            try:
                j = json.loads(s) if s.strip() else {}
            except ValueError:
                continue
            if j.get("gun") and j.get("sim_bugun") and "sim_canli" not in j:
                ks[j["gun"]] = j["sim_bugun"]
        sc = {g: sim_canli(g, T, D, kural, gun_tablo.get(g) if g == bugun else ks.get(g)) for g, T, D in veri if g == bugun or g in ks}
        satir["sim_canli"] = sc.get(bugun)
        eski = [s for s in KARNE.read_text(encoding="utf-8").splitlines() if s and json.loads(s).get("gun") != bugun] if KARNE.exists() else []
        eski = [karne_tamamla(s, sc) for s in eski]   # eski gun satirina eksik sim_canli bir kez eklenir; diger alanlar degismez
        KARNE.write_text("\n".join(eski + [json.dumps(satir, ensure_ascii=False)]) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
