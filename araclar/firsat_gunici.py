"""FIRSAT GUN ICI: %0.6+ yakalama calismasi (10.11.2026; Bilal: anlik alis-satis/AKD ile long+short day trade).
Her hisse x dakika (5 dk adim, 10:20-17:00) icin etiket: 60 dk icinde +HEDEF'e STOP'tan once ulasti mi (uzun) / -HEDEF'e (kisa); aksi halde 60. dk cikis.
Ozellikler (dakika AKD verisinden): kons15 (ilk5 alici net - ilk5 satici net)/hacim, gp15 (fiyat 15 dk), hz (15 dk hacim / hissenin gun ort. 15 dk hacmi), kons30.
Skor = z(kons15) - z(gp15) (firsat_yon bulgusu: akis fiyattan guclu = yukari). Esikler leave-one-day-out. Cikti: isabet orani vs ayni hisselerin temel orani,
ortalama sonuc (brut/net), gun-kumeli t, gun bazinda tutarlilik. python firsat_gunici.py [--yaz] -> veri/firsat_gunici.json
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import firsat_dakika as fd  # noqa: E402

AKD = Path(__file__).resolve().parents[1]
CIKTI = AKD / "veri/firsat_gunici.json"
HEDEF, STOP, H, ADIM, W = 0.006, 0.004, 60, 5, 15
def _sozlesme_bp(yedek: float = 20.0) -> float:
    """16.12 O7 (W5 madde 5): gidis-donus maliyet = veri/islem_maliyet.json `stres_bp` en buyugu (bugun 20 bp);
    akd30_kanit/kurum/olay ile ayni kalip. Dosya yok/bozuk/bos/<=0 -> eski elle sabit 20 bp."""
    try:
        v = float(max(json.loads((AKD / "veri/islem_maliyet.json").read_text(encoding="utf-8"))["stres_bp"]))
        return v if 0 < v < 1e4 else yedek
    except Exception:  # noqa: BLE001
        return yedek


MALIYET = _sozlesme_bp() / 1e4   # gidis-donus %0,2 (20 bp, sozlesmeden; okunamazsa 20)
KANIT_MIN_GUN = 5


def sonuc(fa: np.ndarray, i: int, yon: int, stop: float = STOP) -> tuple[float, str] | None:
    """yon +1 uzun / -1 kisa: (getiri, 'hedef'|'stop'|'sure')."""
    if i + H >= len(fa) or np.isnan(fa[i]):
        return None
    seg = fa[i + 1:i + H + 1] / fa[i] - 1
    if np.isnan(seg).all():
        return None
    seg = yon * seg
    for x in seg:
        if np.isnan(x):
            continue
        if x >= HEDEF:
            return HEDEF, "hedef"
        if x <= -stop:
            return -stop, "stop"
    last = seg[~np.isnan(seg)][-1]
    return float(last), "sure"


def satirlar() -> list[dict]:
    out = []
    for g in fd.gunler():
        T, D = fd.gun_yukle(g)
        if len(D) < 10:
            continue
        for hs, v in D.items():
            fa, hv = v["fiyat"], v["hacim"]
            dh = np.diff(hv[::W])
            tip = float(np.nanmedian(dh[dh > 0])) if (dh > 0).any() else np.nan
            for i in range(60, len(T) - H - 1, ADIM):
                if T[i] < 10 * 60 + 20 or T[i] > 17 * 60:
                    continue
                o = fd.ozellik(v["net"], hv, i, W)
                if o is None or np.isnan(fa[i - W]) or np.isnan(fa[i]) or not tip or np.isnan(tip):
                    continue
                o30 = fd.ozellik(v["net"], hv, i, 30)
                u, k = sonuc(fa, i, 1), sonuc(fa, i, -1)
                if u is None or k is None:
                    continue
                seg60 = fa[i - 60:i + 1]
                vol60 = float((np.nanmax(seg60) - np.nanmin(seg60)) / fa[i])
                u6, k6 = sonuc(fa, i, 1, HEDEF), sonuc(fa, i, -1, HEDEF)
                out.append({"gun": g, "h": hs, "t": int(T[i]), "vol60": vol60, "u6": u6, "k6": k6, "kons": o[0], "kons30": o30[0] if o30 else np.nan,
                            "gp": fa[i] / fa[i - W] - 1, "hz": (hv[i] - hv[i - W]) / tip, "u": u, "k": k})
    return out


def z(x: np.ndarray) -> np.ndarray:
    s = np.nanstd(x)
    return (x - np.nanmean(x)) / (s if s > 0 else 1)


def degerlendir(S: list[dict], q: float = 0.9) -> dict:
    gunler = sorted({s["gun"] for s in S})
    sk = np.array([s["kons"] for s in S]); gp = np.array([s["gp"] for s in S])
    skor = z(sk) - z(gp)
    for s, a in zip(S, skor):
        s["skor"] = float(a)
    res = {"uzun": [], "kisa": [], "temel_uzun": [], "temel_kisa": []}
    for g in gunler:                                   # leave-one-day-out esik
        dig = np.array([s["skor"] for s in S if s["gun"] != g])
        hi, lo = np.quantile(dig, q), np.quantile(dig, 1 - q)
        for s in S:
            if s["gun"] != g:
                continue
            res["temel_uzun"].append((g, s["u"])); res["temel_kisa"].append((g, s["k"]))
            if s["skor"] >= hi and s["hz"] >= 0.8:
                res["uzun"].append((g, s["u"]))
            if s["skor"] <= lo and s["hz"] >= 0.8:
                res["kisa"].append((g, s["k"]))
    out = {}
    for ad, L in res.items():
        if not L:
            continue
        r = np.array([x[1][0] for x in L]); tip = [x[1][1] for x in L]
        gun_ort = {}
        for (g, (v, _)) in L:
            gun_ort.setdefault(g, []).append(v)
        go = np.array([np.mean(v) for v in gun_ort.values()])
        t = float(go.mean() / (go.std(ddof=1) / np.sqrt(len(go)))) if len(go) > 2 and go.std() > 0 else None
        out[ad] = {"n": len(L), "hedef_orani": round(tip.count("hedef") / len(L), 3), "stop_orani": round(tip.count("stop") / len(L), 3),
                   "ort_brut_bp": round(float(r.mean()) * 1e4, 1), "ort_net_bp": round((float(r.mean()) - MALIYET) * 1e4, 1),
                   "gun_pozitif": f"{int((go > 0).sum())}/{len(go)}", "t_gun_kume": None if t is None else round(t, 2)}
    return out


def main(argv=None) -> int:
    arg = list(argv if argv is not None else sys.argv[1:])
    S = satirlar()
    r = {"hedef": HEDEF, "stop": STOP, "ufuk_dk": H, "maliyet": MALIYET, "n": len(S), "gun": len({s['gun'] for s in S}), "sonuc": degerlendir(S)}
    print(json.dumps(r, ensure_ascii=False, indent=1))
    if "--yaz" in arg:
        CIKTI.write_text(json.dumps(r, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


# ---------------- DONDURULMUS KURAL + CANLI ONERI + KARNE (10.11.2026) ----------------
KURAL = AKD / "veri/firsat_gunici_kural.json"
KAYIT = AKD / "veri/gunici_kayit.jsonl"
KARNE = AKD / "veri/gunici_karne.json"
SON_GIRIS = 17 * 60
ILK_GIRIS = 10 * 60 + 20


def hisse_profil(S: list[dict]) -> dict:
    """Hisse basina: 60 dk icinde +/-%0,6'ya (stop %0,6 olmadan once) ulasma orani (sinyalsiz temel)."""
    out = {}
    for h in sorted({s["h"] for s in S}):
        R = [s for s in S if s["h"] == h]
        out[h] = {"n": len(R), "yukari": round(sum(1 for s in R if s["u6"][1] == "hedef") / len(R), 3), "asagi": round(sum(1 for s in R if s["k6"][1] == "hedef") / len(R), 3),
                  "vol60_ort": round(float(np.mean([s["vol60"] for s in R])) * 100, 2)}
    return out


def kural_hesapla(S: list[dict]) -> dict:
    k = np.array([s["kons"] for s in S], float); g = np.array([s["gp"] for s in S], float)
    mk, sk, mg, sg = float(np.nanmean(k)), float(np.nanstd(k)), float(np.nanmean(g)), float(np.nanstd(g))
    skor = (k - mk) / sk - (g - mg) / sg
    return {"dondurma": "2026-11-10", "gunler": sorted({s["gun"] for s in S}), "n": len(S), "W": W, "ufuk_dk": H, "hedef": HEDEF, "stop": STOP, "hz_min": 0.8,
            "kons_ort": mk, "kons_std": sk, "gp_ort": mg, "gp_std": sg, "skor_ust": float(np.nanquantile(skor, 0.9)), "skor_alt": float(np.nanquantile(skor, 0.1)),
            "vol60_medyan": float(np.nanmedian([s["vol60"] for s in S])),
            "hisse_hareket": hisse_profil(S),
            "not": "Uzun: skor>=ust; Kisa: skor<=alt; skor=z(kons15)-z(gp15); hz>=0.8. Hedef %0,6, stop %0,4, 60 dk zaman cikisi. Dondurmadan SONRAKI gunler OOS."}


def fvg_geri(fa: np.ndarray, i: int) -> bool:
    """GOZLEM ETIKETI (11.11.2026, TA x AKD calismasi; kural DEGIL): son ~8 adet 5 dk kapanis barinda yukari FVG (bar k-2 tepesi < bar k dibi)
    var ve fiyat boslugun icine geri donmus mu. 7 gunde uzun +0,65 vs +0,29 (p0,002, duzeltilmis ~0,02), n=35: OOS'ta sinanir."""
    b, j = [], i
    while j - 4 >= 0 and len(b) < 40:
        w = fa[j - 4:j + 1]; w = w[~np.isnan(w)]
        if not len(w):
            break
        b.append((float(w.max()), float(w.min()))); j -= 5
    b = b[::-1]; p = fa[i]
    for q in range(len(b) - 1, max(len(b) - 8, 2), -1):
        lo0, hi2 = b[q - 2][0], b[q][1]
        if hi2 > lo0 and lo0 * 0.999 <= p <= hi2 * 1.001:
            return True
    return False


def canli(T: np.ndarray, D: dict, kural: dict, i: int | None = None, en_cok: int = 5) -> dict:
    i = len(T) - 1 if i is None else i
    t = int(T[i])
    if i < 60 or t < ILK_GIRIS or t > SON_GIRIS:
        return {"t": t, "uzun": [], "kisa": [], "not": "Giris penceresi disi (10:20-17:00)."}
    adaylar = []
    for h, v in D.items():
        fa, hv = v["fiyat"], v["hacim"]
        if np.isnan(fa[i]) or np.isnan(fa[i - W]):
            continue
        dh = np.diff(hv[:i + 1][::W])
        tip = float(np.nanmedian(dh[dh > 0])) if (dh > 0).any() else np.nan
        o = fd.ozellik(v["net"], hv, i, W)
        if o is None or not tip or np.isnan(tip):
            continue
        hz = (hv[i] - hv[i - W]) / tip
        gp = fa[i] / fa[i - W] - 1
        skor = (o[0] - kural["kons_ort"]) / kural["kons_std"] - (gp - kural["gp_ort"]) / kural["gp_std"]
        seg = fa[i - 60:i + 1]
        vol = float((np.nanmax(seg) - np.nanmin(seg)) / fa[i])
        d = {k: a[i] - (a[i - W] if not np.isnan(a[i - W]) else 0.0) for k, a in v["net"].items() if not np.isnan(a[i])}
        al = max(d.items(), key=lambda x: x[1], default=(None, 0)); sa = min(d.items(), key=lambda x: x[1], default=(None, 0))
        r = {"h": h, "f": float(fa[i]), "skor": round(float(skor), 2), "kons": round(float(o[0]), 3), "gp": round(float(gp) * 100, 2), "hz": round(float(hz), 1),
             "vol": round(vol * 100, 2), "oynak": bool(vol >= kural["vol60_medyan"]),
             "alici": None if al[0] is None else [al[0], round(al[1] / 1e6, 1)], "satici": None if sa[0] is None else [sa[0], round(sa[1] / 1e6, 1)]}
        if kural.get("surum", 1) >= 2:
            kd = kurum_durum(v, i)
            r["kurumlar"] = None if kd is None else {"bf": round(kd["bf"], 3), "alis_vwap": None if kd["alis_vwap"] is None else round(kd["alis_vwap"], 2),
                                                     "satis_vwap": None if kd["satis_vwap"] is None else round(kd["satis_vwap"], 2), "kurum": kd["kurum"]}
            r["uzun_ok"] = bool(kd and kd["bf"] >= kural["bf_ust"] and kd["alis_vwap"] and kural["dbuy_alt"] <= fa[i] / kd["alis_vwap"] - 1 <= kural["dbuy_ust"])
            r["kisa_ok"] = bool(skor <= kural["skor_alt"]) and not kural.get("kisa_kapali")
            if kd and kd["alis_vwap"]:
                r["alis_uzaklik"] = round(float(fa[i] / kd["alis_vwap"] - 1) * 100, 2)
        else:
            r["uzun_ok"] = bool(skor >= kural["skor_ust"]); r["kisa_ok"] = bool(skor <= kural["skor_alt"])
        if hz >= kural["hz_min"]:
            adaylar.append(r)
    uz = sorted([r for r in adaylar if r["uzun_ok"]], key=lambda r: -(r["kurumlar"]["bf"] if r.get("kurumlar") else r["skor"]))[:en_cok]
    ki = sorted([r for r in adaylar if r["kisa_ok"]], key=lambda r: r["skor"])[:en_cok]
    ad = kural["stop"]
    for r in uz:
        r.update(yon=1, hedef=round(r["f"] * (1 + HEDEF), 2), stop=round(r["f"] * (1 - ad), 2), fvg=fvg_geri(D[r["h"]]["fiyat"], i))
    for r in ki:
        r.update(yon=-1, hedef=round(r["f"] * (1 - HEDEF), 2), stop=round(r["f"] * (1 + ad), 2))
    for r in uz + ki:
        r.pop("uzun_ok", None); r.pop("kisa_ok", None)
    out = {"t": t, "saat": f"{t // 60:02d}:{t % 60:02d}", "uzun": uz, "kisa": ki}
    if kural.get("kisa_kapali"):
        out["kisa_not"] = "KISA kapali: 7 gunde temel orani asan kisa kural bulunamadi (pozisyonsuz)."
    if kural.get("hedef_esnek"):
        out["hedef_esnek"] = kural["hedef_esnek"]
    if kural.get("surum", 1) >= 2:
        rd = sorted([r for r in adaylar if r.get("kurumlar")], key=lambda r: -abs(r["kurumlar"]["bf"]))[:6]
        out["radar"] = [{"h": r["h"], "f": r["f"], "bf": r["kurumlar"]["bf"], "alis_vwap": r["kurumlar"]["alis_vwap"], "satis_vwap": r["kurumlar"]["satis_vwap"],
                         "uzaklik": r.get("alis_uzaklik"), "kurum": {k: x for k, x in r["kurumlar"]["kurum"].items() if abs(x["net_mn"]) >= 5 or k in ("MLB", "HSY") and abs(x["net_mn"]) >= 1}} for r in rd]
    return out


TEKRAR_BEKLEME = 10    # dk: kapanistan sonra ayni hisse+yon icin yeni oneri onceki cikistan en az bu kadar sonra
TEKRAR_EN_COK = 3      # gunde bir hisse+yon icin en cok giris
TEKRAR_ART_STOP = 2    # ust uste bu kadar STOP -> o gun o hissede dur (intikam islemi yok)


def tekrar_izni(onceki: list[dict], t: int, T: np.ndarray | None, D: dict | None, kural: dict | None, h: str) -> bool:
    """Ayni gun+hisse+yon: onceki pozisyon KAPANDIYSA (hedef/stop/sure) yeniden giris serbest. Acik pozisyon varken yeni kayit yok.
    Bekleme TEKRAR_BEKLEME dk, en cok TEKRAR_EN_COK giris, ust uste TEKRAR_ART_STOP stop -> dur. Giris kurali (esikler) DEGISMEZ; yalniz pozisyon yonetimi."""
    if not onceki:
        return True
    if T is None or D is None or h not in D or len(onceki) >= TEKRAR_EN_COK:
        return False
    mv = (kural or {}).get("merdiven", [2, 1]); H = (kural or {}).get("ufuk_dk", 60); sirali = sorted(onceki, key=lambda r: r["t"]); durlar = []
    for r in sirali:
        idx = np.where(T == r["t"])[0]
        if not len(idx):
            return False
        d = cikis_sec(D[h], T, int(idx[0]), r["yon"], kural, False)
        if d["durum"] != "kapandi":
            return False
        durlar.append(d)
    son = durlar[-1]; hh, mm = son["cikis_saat"].split(":")
    if t < int(hh) * 60 + int(mm) + TEKRAR_BEKLEME:
        return False
    art = 0
    for d in reversed(durlar):
        if (d["tur"] == "stop") if "tur" in d else (d["adim"] == 0 and d["getiri_bp"] < -50):
            art += 1
        else:
            break
    return art < TEKRAR_ART_STOP


def kaydet(gun: str, c: dict, T: np.ndarray | None = None, D: dict | None = None, kural: dict | None = None) -> int:
    mevcut: dict[tuple, list[dict]] = {}
    if KAYIT.exists():
        for s in KAYIT.read_text(encoding="utf-8").splitlines():
            try:
                r = json.loads(s)
                mevcut.setdefault((r["gun"], r["h"], r["yon"]), []).append(r)
            except ValueError:
                pass
    yeni = []
    for r in c.get("uzun", []) + c.get("kisa", []):
        onc = mevcut.get((gun, r["h"], r["yon"]), [])
        if tekrar_izni(onc, c["t"], T, D, kural, r["h"]):
            yeni.append({"gun": gun, "t": c["t"], "h": r["h"], "yon": r["yon"], "f": r["f"], "skor": r["skor"], "no": len(onc) + 1})
    if yeni:
        with KAYIT.open("a", encoding="utf-8") as f:
            for r in yeni:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
    return len(yeni)


def karne(kural: dict | None = None) -> dict:
    kural = kural or json.loads(KURAL.read_text(encoding="utf-8"))
    sat = [json.loads(s) for s in KAYIT.read_text(encoding="utf-8").splitlines() if s.strip()] if KAYIT.exists() else []
    oos = [r for r in sat if r["gun"] > kural["dondurma"]]
    out = {"dondurma": kural["dondurma"], "kayit": len(sat), "oos_kayit": len(oos), "puanlanan": 0}
    cache, L, K, G, FV = {}, [], [], [], []
    for r in oos:
        if r["gun"] not in cache:
            try:
                cache[r["gun"]] = fd.gun_yukle(r["gun"])
            except OSError:
                cache[r["gun"]] = None
        c = cache[r["gun"]]
        if not c or r["h"] not in c[1]:
            continue
        T, D = c[0], c[1]
        idx = np.where(T == r["t"])[0]
        if not len(idx):
            continue
        if kural.get("surum", 1) >= 2:
            m = merdiven(D[r["h"]]["fiyat"], int(idx[0]), r["yon"], *kural["merdiven"], uzat=240)
            s = None if m is None else (m[0], "hedef" if m[1] >= 1 else ("stop" if m[0] < 0 else "sure"))
            g = merdiven(D[r["h"]]["fiyat"], int(idx[0]), r["yon"], *GOLGE["merdiven"], H=GOLGE["H"], uzat=GOLGE["uzat"], sl1=GOLGE["sl1"])
            if g is not None:
                G.append((g[0], "hedef" if g[1] >= 1 else ("stop" if g[0] < 0 else "sure")))
        else:
            s = sonuc(D[r["h"]]["fiyat"], int(idx[0]), r["yon"], kural["stop"])
        if s:
            (L if r["yon"] > 0 else K).append(s)
            if r["yon"] > 0:
                FV.append((fvg_geri(D[r["h"]]["fiyat"], int(idx[0])), s[0]))
    for ad, X in (("uzun", L), ("kisa", K)):
        if X:
            v = np.array([x[0] for x in X]); tp = [x[1] for x in X]
            out[ad] = {"n": len(X), "hedef": round(tp.count("hedef") / len(X), 3), "stop": round(tp.count("stop") / len(X), 3), "brut_bp": round(float(v.mean()) * 1e4, 1)}
    if G:
        v = np.array([x[0] for x in G])
        out["golge"] = {"ad": GOLGE["ad"], "n": len(G), "basabas": round(float((np.abs(v) < 0.001).mean()), 3), "brut_bp": round(float(v.mean()) * 1e4, 1),
                        "kural": "TP1 sonrasi stop +%0,3; 30 dk TP yok -> cik", "not": "golge: canli kural degil, 11-10 verisinden turetildi; OOS gunlerle sinanir"}
    if FV:
        e = {}
        for ad, on in (("fvg_var", True), ("fvg_yok", False)):
            v = np.array([x[1] for x in FV if x[0] == on])
            if len(v):
                e[ad] = {"n": len(v), "brut_bp": round(float(v.mean()) * 1e4, 1)}
        e["not"] = "gozlem etiketi (uzun): 7 gunde FVG'ye donus +65bp vs +29bp, n=35; kural degil, >=20 islem gunu sonra karar"
        out["fvg_etiket"] = e
    if L + K:
        v = np.array([x[0] for x in L + K]); out["basabas"] = round(float((np.abs(v) < 0.001).mean()), 3)
    out["puanlanan"] = len(L) + len(K)
    out["durum"] = "bekliyor (OOS oneri yok)" if not out["puanlanan"] else "puanlaniyor"
    return out


# ---------------- v2 (10.11.2026 gece): maliyet yok, %0,6 stop/TP, basamakli cikis, secili kurumlar ----------------
KURUMLAR = {"MLB": "BofA", "YKR": "Yapi Kredi Yat.", "DZY": "Deniz Yat.", "AKM": "Ak Yat.", "IYM": "Is Yat."}
RADAR_EK = ("HSY",)   # HSBC: grup disi, yalniz gosterge (v3 olcumu: kural olarak kanit yok)


GOLGE = {"ad": "v2.1", "merdiven": [2, 1], "H": 30, "sl1": 0.5, "uzat": 240}   # 11.11.2026 golge: TP1 sonrasi stop +0,3% (0,5 adim), TP gormezse 30 dk. Canli kural DEGISMEZ; yalniz karnede paralel sayilir.


def merdiven(fa: np.ndarray, i: int, yon: int, ta: int = 2, sa: int = 1, H: int = 60, uzat: int | None = None, adim: float = HEDEF, sl1: float | None = None):
    """Basamakli cikis. Baslangic: TP +1 adim, stop -1 adim (adim=%0,6). TP'ye varinca TP +ta, stop +sa adim ilerler
    (varsayilan 2/1: TP 1->3, stop -1->0 ->...). H dk icinde hic TP gormediyse piyasadan cikar; TP gorduyse ve uzat verildiyse
    stop korumasinda uzat dakikaya kadar surer. Donus: (getiri, ulasilan_adim) ya da None (veri yok). Stop seviyesi dolum varsayilir."""
    n_son = len(fa) - 1
    if i + H > n_son or np.isnan(fa[i]):
        return None
    tp, sl, hit, last = 1, -1, 0, 0.0
    j = i + 1
    while j <= min(n_son, i + (uzat or H)):
        x = fa[j]
        if not np.isnan(x):
            r = yon * (x / fa[i] - 1) / adim
            last = r
            if r <= sl:
                return sl * adim, hit
            while r >= tp:
                hit += 1
                tp += ta
                sl = sl1 if (hit == 1 and sl1 is not None) else sl + sa
            if j >= i + H and hit == 0:
                return last * adim, hit
        j += 1
    return last * adim, hit


def kurum_durum(v: dict, i: int) -> dict | None:
    """Secili 5 kurum: grup 15 dk net/hacim (bf), grup alis/satis VWAP'i (gun basindan), kurum bazinda net ve alis/satis ortalama fiyati."""
    fa, hv, net = v["fiyat"], v["hacim"], v["net"]
    ks = [k for k in KURUMLAR if k in net]
    ek = [k for k in RADAR_EK if k in net]
    if not ks or i < W or np.isnan(fa[i]) or hv[i] - hv[i - W] <= 0:
        return None
    fp = np.nan_to_num(fa[:i + 1], nan=float(np.nanmean(fa[:i + 1])))
    nbk = {k: np.nan_to_num(net[k][:i + 1]) for k in ks}
    nb = sum(nbk.values())
    dn = np.diff(nb, prepend=nb[0])
    vb, vs = np.clip(dn, 0, None), np.clip(-dn, 0, None)
    out = {"bf": float((nb[i] - nb[i - W]) / (hv[i] - hv[i - W])),
           "alis_vwap": float((vb * fp).sum() / vb.sum()) if vb.sum() > 0 else None,
           "satis_vwap": float((vs * fp).sum() / vs.sum()) if vs.sum() > 0 else None, "kurum": {}}
    for k in ks + ek:
        if k not in nbk:
            nbk[k] = np.nan_to_num(net[k][:i + 1])
        d = np.diff(nbk[k], prepend=nbk[k][0]); b, s = np.clip(d, 0, None), np.clip(-d, 0, None)
        out["kurum"][k] = {"net_mn": round(float(nbk[k][i]) / 1e6, 1), "net15_mn": round(float(nbk[k][i] - nbk[k][i - W]) / 1e6, 1),
                           "alis": None if b.sum() <= 0 else round(float((b * fp).sum() / b.sum()), 2),
                           "satis": None if s.sum() <= 0 else round(float((s * fp).sum() / s.sum()), 2),
                           "pay": round(float(nbk[k][i]) / float(hv[i]) * 100, 2) if hv[i] > 0 else None}
        seg = np.diff(nbk[k][i - W:i + 1]); nz = seg[seg != 0]
        out["kurum"][k]["tutarlilik"] = round(float(np.sign(nz).mean()), 2) if len(nz) >= 3 else 0.0   # -1..+1: son 15 dk ayni yonde birikme (algo imzasi)
    return out


def kural_v2(S_rows: list[dict], kural: dict) -> dict:
    """Mevcut kurala v2 alanlarini ekler (donmus esikler). S_rows: {'bf'} iceren calisma satirlari."""
    bf = np.array([r["bf"] for r in S_rows], float)
    kural = dict(kural)
    kural.update({"surum": 2, "stop": HEDEF, "merdiven": [2, 1], "kurumlar": KURUMLAR, "bf_ust": float(np.nanquantile(bf, 0.9)), "dbuy_alt": -0.002, "dbuy_ust": 0.004,
                  "not2": "UZUN: secili kurum grup akisi >= bf_ust ve fiyat grubun alis VWAP'ina yakin (-%0,2..+%0,4), hz>=0.8. KISA: skor<=skor_alt, hz>=0.8. Cikis: stop/TP %0,6; TP'de TP+2/stop+1 adim."})
    return kural


def kural_v3(kural: dict) -> dict:
    """v3 (11.11.2026): v2 uzun kurali AYNEN (esikler donmus), kisa kural kapali (7 gunde temelin ustune cikmadi), esnek hedef %0,5, HSBC/MLB radar alani."""
    k = dict(kural)
    k.update({"surum": 3, "kisa_kapali": True, "hedef_esnek": 0.005, "radar_ek": list(RADAR_EK),
              "not3": "v3: UZUN = v2 kurali. KISA kapali: 82 varyant, 7 gun, temelin ustune cikan kisa yok (ipucu degil). %0,5/%0,5 ortalamada ayni (+23,5 vs +24,0 bp), isabet daha yuksek (%56 vs %47): esnek hedef. "
                      "Kurum agirligi: tek kurum (MLB) tek basina anlamli degil; MLB'siz grup da ayni (+22,6 bp); HSBC kural degil gosterge. Endeks: kanit yok. Ipucu: fiyat MLB alis ort. altinda >=%0,4 ve MLB net alici = UZUN sicrama (+6 bp, t2,0, post-hoc).",
              "ipucu_zararda_destek": {"da_mlb_alt": -0.004, "not": "post-hoc, kural degil; OOS'ta izle"}})
    return k


# ---------------- POZISYON DEFTERI (11.11.2026, Bilal: "onerdigin pozisyonlari kaydet: giris, stop, TP, neden, ne sartta kapandi") ----------------
DEFTER_GECMIS = AKD / "veri/gunici_defter_gecmis.json"   # biten gunlerin satirlari (degismez; bir kez hesaplanir)
SEANS_SON = 18 * 60


def cikis_detay(fa: np.ndarray, T: np.ndarray, i: int, yon: int, ta: int = 2, sa: int = 1, H: int = 60, uzat: int = 240, adim: float = HEDEF, gun_bitti: bool = False, sl1: float | None = None) -> dict:
    """merdiven() ile ayni kural; ek olarak ne zaman/hangi fiyattan/hangi sartla kapandigini soyler. durum: kapandi | acik."""
    n_son = len(fa) - 1
    tp, sl, hit, last, j_son = 1, -1, 0, 0.0, i

    def kap(j, r, neden):
        return {"durum": "kapandi", "cikis_saat": f"{int(T[j]) // 60:02d}:{int(T[j]) % 60:02d}", "cikis_fiyat": round(float(fa[i] * (1 + yon * r * adim)), 2), "getiri_bp": round(float(r * adim) * 1e4, 1), "adim": hit, "cikis_neden": neden}
    for j in range(i + 1, min(n_son, i + uzat) + 1):
        x = fa[j]
        if np.isnan(x):
            continue
        r = yon * (x / fa[i] - 1) / adim
        last, j_son = r, j
        if r <= sl:
            neden = "Stop: fiyat başlangıç stopuna değdi (zarar)" if hit == 0 else (f"Kâr kilidi: TP{hit} alındıktan sonra fiyat geri döndü, çıkış stopu tetiklendi" + (" (başabaş)" if abs(sl) < 1e-9 else ""))
            return kap(j, sl, neden)
        while r >= tp:
            hit += 1; tp += ta; sl = sl1 if (hit == 1 and sl1 is not None) else sl + sa
        if j >= i + H and hit == 0:
            return kap(j, r, f"Süre: {H} dk içinde ne hedefe ne stopa değdi, piyasadan çıkış")
    if i + uzat <= n_son:
        return kap(j_son, last, f"Süre: TP{hit} sonrası {uzat} dk doldu, piyasadan çıkış")
    if gun_bitti:
        return kap(j_son, last, "Seans kapandı: pozisyon kapanışta çıkarıldı")
    return {"durum": "acik", "guncel": round(float(fa[j_son]), 2), "getiri_bp": round(float(last * adim) * 1e4, 1), "adim": hit,
            "sonraki_hedef": round(float(fa[i] * (1 + yon * tp * adim)), 2), "stop_simdi": round(float(fa[i] * (1 + yon * sl * adim)), 2)}


# ---- CIKIS v4 (11.11.2026 ogleden sonra, Bilal: "tp'ye geldikce tp'yi yukari cikar demistim; kastim cikis sinyali gelene kadar beklemekti") ----
# UZUN icin: sabit hedef/60 dk zaman cikisi YOK. Pozisyon su ucundan biri olana dek tutulur:
#  1) STOP: giristen -%0,6 (sabit, degismez)
#  2) CIKIS SINYALI: secili 5 kurum grubunun son 15 dk neti (hacme orani) bf15 <= 0 olarak 5 dk UST USTE (alici -> satici dondu)
#  3) IZ SUREN STOP: kar +%1'i gecince devreye girer, tepeden %0,8 geri cekilmede cikar (sinyal gec kalirsa koruma)
#  4) SEANS SONU 17:55
# Olcum (7 gun, 166 ham sinyal, ayni sirali yeniden-giris simulasyonu; in-sample, 36 ayar tarandi, secilen komsu-tutarli plato):
#  eski kademeli: ort +28,8 bp, isabet %39, medyan 0, sd 102, 92 dk, 5/7 gun | v4: ort +21,7 bp, isabet %54, medyan +9, sd 70, 46 dk, 6/7 gun.
#  Ortalama farki gurultu icinde (SE~10 bp); fark: sifir-bp "mecbur stop" cikislari azalir, dalgalanma kucuk. OOS ile sinanir.
CIKIS = {"surum": 4, "stop": 0.006, "iz_ac": 0.010, "iz_geri": 0.008, "bf_esik": 0.0, "bf_dk": 5, "eod": 17 * 60 + 55}


def bf_seri(v: dict) -> np.ndarray:
    """Secili 5 kurum grubunun 15 dk net alimi / ayni sure islem hacmi (TL), dakika dakika."""
    fa, hv, net = v["fiyat"], v["hacim"], v["net"]
    ks = [k for k in KURUMLAR if k in net]
    bf = np.full(len(fa), np.nan)
    if not ks or len(fa) <= W:
        return bf
    nb = sum(np.nan_to_num(net[k]) for k in ks)
    d = hv[W:] - hv[:-W]
    with np.errstate(divide="ignore", invalid="ignore"):
        bf[W:] = np.where(d > 0, (nb[W:] - nb[:-W]) / d, np.nan)
    return bf


def cikis_v4(v: dict, T: np.ndarray, i: int, gun_bitti: bool = False) -> dict:
    fa = v["fiyat"]; bf = bf_seri(v); p0 = float(fa[i]); n = len(fa)
    peak, cnt, j_son, r_son = 0.0, 0, i, 0.0

    def kap(j, r, tur, neden):
        return {"durum": "kapandi", "tur": tur, "cikis_saat": f"{int(T[j]) // 60:02d}:{int(T[j]) % 60:02d}", "cikis_fiyat": round(p0 * (1 + r), 2),
                "getiri_bp": round(r * 1e4, 1), "adim": int(max(peak, 0) / HEDEF), "cikis_neden": neden}
    for j in range(i + 1, n):
        x = fa[j]
        if np.isnan(x):
            continue
        r = float(x) / p0 - 1; j_son, r_son = j, r
        if r <= -CIKIS["stop"]:
            return kap(j, -CIKIS["stop"], "stop", "Stop: fiyat girişten %0,6 aşağı indi (sabit stop)")
        peak = max(peak, r)
        if peak >= CIKIS["iz_ac"] and r <= peak - CIKIS["iz_geri"]:
            return kap(j, r, "iz", f"İz süren stop: kâr %{peak * 100:.1f}'e çıkmıştı, tepeden %0,8 geri çekilince çıkıldı".replace(".", ","))
        b = bf[j]
        cnt = cnt + 1 if (not np.isnan(b) and b <= CIKIS["bf_esik"]) else 0
        if cnt >= CIKIS["bf_dk"]:
            return kap(j, r, "sinyal", f"Çıkış sinyali: seçili kurum grubu {CIKIS['bf_dk']} dk üst üste net SATICIYA döndü (15 dk akış oranı %{b * 100:.1f})".replace(".", ","))
        if T[j] >= CIKIS["eod"]:
            return kap(j, r, "eod", "Seans sonu: 17:55'te kapatıldı")
    if gun_bitti:
        return kap(j_son, r_son, "eod", "Seans sonu: pozisyon kapanışta çıkarıldı")
    b = bf[j_son]
    return {"durum": "acik", "guncel": round(float(fa[j_son]), 2), "getiri_bp": round(r_son * 1e4, 1), "adim": int(max(peak, 0) / HEDEF), "tepe_bp": round(peak * 1e4, 1),
            "stop_simdi": round(p0 * (1 + max(-CIKIS["stop"], peak - CIKIS["iz_geri"] if peak >= CIKIS["iz_ac"] else -CIKIS["stop"])), 2),
            "akis_bf": None if np.isnan(b) else round(float(b) * 100, 1), "sinyal_dk": cnt}


def cikis_sec(v: dict, T: np.ndarray, i: int, yon: int, kural: dict | None, gun_bitti: bool = False) -> dict:
    """UZUN: cikis v4 (akis donusu). KISA (kapali ama eski kayit olabilir): eski kademeli."""
    if yon > 0:
        return cikis_v4(v, T, i, gun_bitti)
    mv = (kural or {}).get("merdiven", [2, 1])
    return cikis_detay(v["fiyat"], T, i, yon, mv[0], mv[1], (kural or {}).get("ufuk_dk", 60), 240, HEDEF, gun_bitti)


def neden_metni(kd: dict | None, kural: dict, yon: int, fvg: bool, f_giris: float = 0.0) -> str:
    if yon > 0 and kd:
        ks = sorted(kd["kurum"].items(), key=lambda x: -x[1]["net15_mn"])
        ad = {"MLB": "BofA", "YKR": "Yapı Kredi", "DZY": "Deniz", "AKM": "Ak", "IYM": "İş", "HSY": "HSBC"}
        tr = lambda v, n=1: f"{v:.{n}f}".replace(".", ",")  # noqa: E731
        al = ", ".join(f"{ad.get(k, k)} +{tr(x['net15_mn'])} mn" for k, x in ks[:2] if x["net15_mn"] > 0)
        s = (f"Seçili 5 kurum (BofA, Yapı Kredi, Deniz, Ak, İş) son 15 dk'da net ALICI: aldıkları, o sürede işlem gören hacmin %{tr(kd['bf'] * 100)}'i "
             f"(eşik %{tr(kural.get('bf_ust', 0) * 100)}; güçlü %10'luk dilim). Fiyat ({tr(f_giris, 2)}) bu grubun ortalama alış fiyatına ({tr(kd['alis_vwap'], 2)}) yakın: "
             f"alıcılar kendi maliyetinde, alım henüz pahalılaşmamış.")
        if al:
            s += f" Öne çıkan alıcı: {al}."
        if fvg:
            s += " Ek gözlem: 5 dk grafikte FVG boşluğuna geri dönüş var (kural değil, etiket)."
        return s
    return "Kural koşulu karşılandı (kayıtta ayrıntı yok)."


def defter_gun(gun: str, T: np.ndarray, D: dict, kural: dict, kayit: list[dict], gun_bitti: bool) -> list[dict]:
    out = []
    mv = kural.get("merdiven", [2, 1])
    for r in kayit:
        if r["gun"] != gun or r["h"] not in D:
            continue
        idx = np.where(T == r["t"])[0]
        if not len(idx):
            continue
        i = int(idx[0]); fa = D[r["h"]]["fiyat"]; yon = r["yon"]; f = float(fa[i])
        try:
            kd = kurum_durum(D[r["h"]], i)
        except Exception:  # noqa: BLE001
            kd = None
        fv = bool(r["fvg"]) if "fvg" in r else (fvg_geri(fa, i) if yon > 0 else False)
        row = {"gun": gun, "saat": f"{r['t'] // 60:02d}:{r['t'] % 60:02d}", "h": r["h"], "yon": yon, "giris": round(f, 2),
               "hedef": round(f * (1 + yon * HEDEF), 2), "stop": round(f * (1 - yon * kural.get("stop", HEDEF)), 2), "fvg": fv, "neden": neden_metni(kd, kural, yon, fv, f)}
        row.update(cikis_sec(D[r["h"]], T, i, yon, kural, gun_bitti))
        row["no"] = int(r.get("no", 1))
        e = cikis_detay(fa, T, i, yon, mv[0], mv[1], kural.get("ufuk_dk", 60), 240, HEDEF, gun_bitti)
        row["eski"] = {"durum": e["durum"], "bp": e["getiri_bp"], "cikis_saat": e.get("cikis_saat"), "neden": e.get("cikis_neden")}
        g = cikis_detay(fa, T, i, yon, GOLGE["merdiven"][0], GOLGE["merdiven"][1], GOLGE["H"], GOLGE["uzat"], HEDEF, gun_bitti, GOLGE["sl1"])
        row["golge"] = {"durum": g["durum"], "bp": g["getiri_bp"], "cikis_saat": g.get("cikis_saat"), "neden": g.get("cikis_neden")}
        out.append(row)
    return out


# ---- DURUSTLUK SATIRLARI (13.11.2026, E_karne oneri 2): endekse gore fazla + sim-canli farki ----
OGREN_KARNE = AKD / "veri/gunici_ogren_karne.jsonl"   # gunici_ogren.py --yaz; satirda "sim_canli" alani
_XU_ON: dict = {}   # {gun: ((mtime, boyut), {dk: XU030})}


def xu_seri(gun: str) -> dict:
    """O gunun XU030 1 dk kapanislari {dakika: fiyat} (anahtar = mumun bitis dakikasi). Yoksa {}. (mtime, boyut) degisince yeniden okur."""
    p = fd.KOK / gun / "fiyat_1dk.json"
    try:
        st = p.stat(); imza = (st.st_mtime_ns, st.st_size)
    except OSError:
        return {}
    o = _XU_ON.get(gun)
    if o and o[0] == imza:
        return o[1]
    try:
        x = json.loads(p.read_text(encoding="utf-8")).get("f", {}).get("XU030") or {}
        s = {fd.dk(k): float(v) for k, v in x.items() if v}
    except (OSError, ValueError, AttributeError):
        s = {}
    _XU_ON[gun] = (imza, s)
    return s


def xu_fiyat(s: dict, m: int) -> float | None:
    """m dakikasina kadarki son XU030 degeri (ileri doldurma; m'den once deger yoksa None)."""
    k = [t for t in s if t <= m]
    return s[max(k)] if k else None


def endeks_ekle(rows: list[dict], xs: dict) -> bool:
    """Kapanan satira ayni giris->cikis penceresinde XU030 getirisi (yon isaretli, bp) ve fazla = getiri_bp - xu_bp. Var olan alana dokunmaz.
    Doner: en az bir satir degisti mi."""
    deg = False
    for r in rows:
        if r.get("durum") != "kapandi" or "xu_bp" in r or not r.get("cikis_saat") or not xs:
            continue
        a, b = xu_fiyat(xs, fd.dk(r["saat"])), xu_fiyat(xs, fd.dk(r["cikis_saat"]))
        if not a or not b:
            continue
        r["xu_bp"] = round(r.get("yon", 1) * (b / a - 1) * 1e4, 1)
        r["fazla_bp"] = round(float(r["getiri_bp"]) - r["xu_bp"], 1)
        deg = True
    return deg


def endeks_ozet(kap: list[dict]) -> dict:
    v = [x for x in kap if x.get("fazla_bp") is not None]
    if not v:
        return {"n": 0, "fazla_bp": None, "xu_bp": None, "ort_bp": None, "gun": 0}
    m = lambda a: round(float(np.mean(a)), 1)  # noqa: E731
    return {"n": len(v), "fazla_bp": m([x["fazla_bp"] for x in v]), "xu_bp": m([x["xu_bp"] for x in v]), "ort_bp": m([x["getiri_bp"] for x in v]),
            "gun": len({x["gun"] for x in v}), "arti": sum(1 for x in v if x["fazla_bp"] > 0)}


def canli_gun_ozet(rows: list[dict]) -> dict:
    """Bir gunun canli defter satirlarindan (kapananlar) n, ort getiri, ort fazla."""
    kap = [x for x in rows if x.get("durum") == "kapandi"]
    e = endeks_ozet(kap)
    return {"n": len(kap), "ort_bp": round(float(np.mean([x["getiri_bp"] for x in kap])), 1) if kap else None, "fazla_bp": e["fazla_bp"]}


def canli_satirlar(g: str, T: np.ndarray, D: dict, kural: dict) -> list[dict]:
    """Bir gunun canli defter satirlari (aksam icin): onbellekte varsa o, yoksa kayittan gun_bitti=True ile hesaplanir. Dosyaya YAZMAZ."""
    gecmis = json.loads(DEFTER_GECMIS.read_text(encoding="utf-8")) if DEFTER_GECMIS.exists() else {}
    if g in gecmis:
        S = gecmis[g]
    else:
        kayit = [json.loads(s) for s in KAYIT.read_text(encoding="utf-8").splitlines() if s.strip()] if KAYIT.exists() else []
        kayit = [r for r in kayit if r["gun"] > kural.get("dondurma", "")]
        S = defter_gun(g, T, D, kural, kayit, gun_bitti=True) if any(r["gun"] == g for r in kayit) else []
    endeks_ekle(S, xu_seri(g))
    return S


def sim_canli_ozet(son: int = 5) -> dict | None:
    """gunici_ogren karnesindeki 'sim_canli' alanlari: son k gun listesi, son fark, ort fark. fark_bp = canli ort - sim ort (eksi = canli simden kotu)."""
    if not OGREN_KARNE.exists():
        return None
    L = []
    for s in OGREN_KARNE.read_text(encoding="utf-8").splitlines():
        try:
            j = json.loads(s) if s.strip() else {}
        except ValueError:
            continue
        sc = j.get("sim_canli")
        if j.get("gun") and isinstance(sc, dict) and sc.get("fark_bp") is not None:
            L.append({"gun": j["gun"], **sc})
    L = sorted(L, key=lambda x: x["gun"])[-son:]
    if not L:
        return None
    return {"liste": L, "son": L[-1], "k": len(L), "ort_bp": round(float(np.mean([x["fark_bp"] for x in L])), 1)}


def defter(T: np.ndarray, D: dict, gun: str, kural: dict, son_gun: int = 5) -> dict:
    """Bugun (canli veri) + onceki gunler (onbellek). Her satir: giris/hedef/stop/neden/durum/cikis. En yeni ustte."""
    kayit = [json.loads(s) for s in KAYIT.read_text(encoding="utf-8").splitlines() if s.strip()] if KAYIT.exists() else []
    kayit = [r for r in kayit if r["gun"] > kural.get("dondurma", "")]
    gecmis = json.loads(DEFTER_GECMIS.read_text(encoding="utf-8")) if DEFTER_GECMIS.exists() else {}
    gunler = sorted({r["gun"] for r in kayit}, reverse=True)[:son_gun]
    rows, kirli = [], False
    for g in gunler:
        if g == gun:
            S = defter_gun(g, T, D, kural, kayit, gun_bitti=int(T[-1]) >= SEANS_SON - 5)
        elif g in gecmis:
            S = gecmis[g]
        else:
            try:
                c = fd.gun_yukle(g)
            except OSError:
                continue
            S = defter_gun(g, c[0], c[1], kural, kayit, gun_bitti=True)
            gecmis[g] = S; kirli = True
        try:   # endekse gore fazla; gecmis satira eksik alan bir kez eklenir (var olan alan degismez)
            if endeks_ekle(S, xu_seri(g)) and g != gun:
                kirli = True
        except Exception:  # noqa: BLE001
            pass
        rows += sorted(S, key=lambda x: x["saat"], reverse=True)
    if kirli:
        DEFTER_GECMIS.write_text(json.dumps(gecmis, ensure_ascii=False), encoding="utf-8")
    kap = [x for x in rows if x["durum"] == "kapandi"]
    ozet = {"toplam": len(rows), "acik": len(rows) - len(kap), "kapanan": len(kap), "hedef_alinan": sum(1 for x in kap if x["adim"] >= 1),
            "stop": sum(1 for x in kap if (x["tur"] == "stop" if "tur" in x else x["adim"] == 0 and x["getiri_bp"] < -50)), "ort_bp": round(float(np.mean([x["getiri_bp"] for x in kap])), 1) if kap else None,
            "kazanan": sum(1 for x in kap if x["getiri_bp"] > 0)}
    ek = [x["eski"]["bp"] for x in kap if x.get("eski") and x["eski"]["durum"] == "kapandi"]
    ozet["eski"] = {"n": len(ek), "ort_bp": round(float(np.mean(ek)), 1) if ek else None, "basabas": sum(1 for v in ek if abs(v) < 10)}
    gk = [x["golge"]["bp"] for x in kap if x.get("golge") and x["golge"]["durum"] == "kapandi"]
    ozet["golge"] = {"n": len(gk), "ort_bp": round(float(np.mean(gk)), 1) if gk else None, "basabas": sum(1 for v in gk if abs(v) < 10)}
    for ad, on in (("fvg_var", True), ("fvg_yok", False)):
        v = [x["getiri_bp"] for x in kap if x["yon"] > 0 and bool(x.get("fvg")) == on]
        ozet[ad] = {"n": len(v), "ort_bp": round(float(np.mean(v)), 1) if v else None}
    ozet["tekrar_giris"] = sum(1 for x in rows if x.get("no", 1) > 1)
    ozet["acik_hisse"] = sorted({x["h"] for x in rows if x["durum"] == "acik"})
    try:
        ozet["endeks"] = endeks_ozet(kap)      # ayni pencerede XU030'a gore fazla (n<20: ipucu)
        ozet["sim_canli"] = sim_canli_ozet()   # aksam karnesi: canli defter ort - sim ort
    except Exception as e:  # noqa: BLE001
        ozet["endeks_hata"] = str(e)[:60]
    return {"gun": gun, "ozet": ozet, "satir": rows}
