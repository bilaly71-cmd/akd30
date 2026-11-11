"""RSI MOTORU = Recursive Self-Improvement (11.11.2026, Bilal: "RSI = kendi kendini gelistiren yapay zeka stratejisi").
Teknik gosterge DEGIL. Gun ici UZUN kural kendini gelistirir:
  1) GENOM: kuralin tum ayarlari (kurum grubu, bf penceresi W, bf_ust, alis VWAP bandi, hz_min, en_cok, stop, iz, akis-donus cikisi).
  2) MUTASYON: sampiyondan rakipler uretilir (tek/iki ayar oynar, gruba kurum ekle/cikar).
  3) KAPI: rakip, YALNIZ gecmis yarim seanslarda sampiyona karsi ESLI kiyasla gecerse sampiyon olur
     (esli t >= KAPI_T, fark >= +3 bp, gecmisin iki yarisinda da arti, n >= 20).
  4) OZYINELEME: yeni sampiyon bir sonraki neslin atasi; basarili mutasyon turlerinin secilme olasiligi artar (motor nasil gelisecegini ogrenir).
  5) DURUST OLCUM (meta-test): motor zamanda yurur; yarim seans k'yi o ana kadarki sampiyonla isler, sonra k'yi de ogrenir.
     Motorun isledigi seri, SABIT canli kuralla ayni yarim seanslarda kiyaslanir. Motor kendini kanitlamadan canli kurala dokunmaz.
Canli kural degismez; cikti = golge aday + soy agaci + karne. Birim yarim seans (8 gun = 16 kume).
python rsi_motor.py [--yaz] [--nesil 3] [--rakip 16]
"""
from __future__ import annotations

import json
import random
import sys
from datetime import datetime
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import firsat_dakika as fd  # noqa: E402
import firsat_gunici as gi  # noqa: E402
import gunici_ogren2 as g2  # noqa: E402

AKD = Path(__file__).resolve().parents[1]
CIKTI = AKD / "veri/rsi_motor.json"
KARNE = AKD / "veri/gunici_ogren_karne.jsonl"
KAPI_T, KAPI_FARK, N_MIN, ILK = 2.5, 3.0, 20, 5


def canli_genom() -> dict:
    k = json.loads(gi.KURAL.read_text(encoding="utf-8")); c = gi.CIKIS
    return {"kurum": tuple(sorted(gi.KURUMLAR)), "W": gi.W, "bf_ust": round(k["bf_ust"], 3), "dbuy_alt": k["dbuy_alt"], "dbuy_ust": k["dbuy_ust"],
            "hz_min": k["hz_min"], "en_cok": 5, "stop": c["stop"], "iz_ac": c["iz_ac"], "iz_geri": c["iz_geri"], "bf_esik": c["bf_esik"], "bf_dk": c["bf_dk"]}


def anahtar(G: dict) -> str:
    return json.dumps(G, sort_keys=True)


# ---------------- veri: her gun bir kez, vektorel ----------------
class Veri:
    def __init__(self, gunler: list[str]):
        self.G = [o for o in (g2.gun_hazirla(g) for g in gunler) if o]
        self._hz, self._grp = {}, {}
        top: dict[str, float] = {}
        for o in self.G:
            for v in o["D"].values():
                for k, a in v["net"].items():
                    top[k] = top.get(k, 0.0) + float(np.nanmax(np.abs(np.nan_to_num(a))))
        self.havuz = tuple(k for k, _ in sorted(top.items(), key=lambda x: -x[1])[:15])

    def adimlar(self, T):
        return [i for i in range(60, len(T)) if int(T[i]) % 5 == 0 and gi.ILK_GIRIS <= int(T[i]) <= gi.SON_GIRIS]

    def hz(self, o, h, W):
        key = (o["g"], h, W)
        if key not in self._hz:
            v = o["D"][h]; hv = v["hacim"]; T = o["T"]; out = {}
            for i in self.adimlar(T):
                dh = np.diff(hv[:i + 1][::W]); p = dh[dh > 0]
                tip = float(np.nanmedian(p)) if len(p) else np.nan
                out[i] = (hv[i] - hv[i - W]) / tip if tip and not np.isnan(tip) else np.nan
            self._hz[key] = out
        return self._hz[key]

    def grup(self, o, h, kurum, W):
        """Grup akisi: bf (W dk net/hacim) ve gun basindan alis VWAP'i, dakika dakika."""
        key = (o["g"], h, kurum, W)
        if key not in self._grp:
            v = o["D"][h]; fa, hv, net = v["fiyat"], v["hacim"], v["net"]
            ks = [k for k in kurum if k in net]
            n = len(fa); bf = np.full(n, np.nan); vw = np.full(n, np.nan)
            if ks and n > W:
                nb = sum(np.nan_to_num(net[k]) for k in ks)
                d = hv[W:] - hv[:-W]
                with np.errstate(divide="ignore", invalid="ignore"):
                    bf[W:] = np.where(d > 0, (nb[W:] - nb[:-W]) / d, np.nan)
                    m = np.isnan(fa); idx = np.where(~m, np.arange(n), 0); np.maximum.accumulate(idx, out=idx); fp = fa[idx]
                    fp = np.where(np.isnan(fp), np.nanmean(fa) if (~m).any() else 0.0, fp)
                    vb = np.clip(np.diff(nb, prepend=nb[0]), 0, None); cb = np.cumsum(vb)
                    vw = np.where(cb > 0, np.cumsum(vb * fp) / cb, np.nan)
            self._grp[key] = (bf, vw)
        return self._grp[key]


def cikis(fa, bf, T, i, G):
    p0 = float(fa[i]); peak, cnt, js, rs = 0.0, 0, i, 0.0
    for j in range(i + 1, len(fa)):
        x = fa[j]
        if np.isnan(x):
            continue
        r = float(x) / p0 - 1; js, rs = j, r
        if r <= -G["stop"]:
            return j, -G["stop"], "stop"
        peak = max(peak, r)
        if peak >= G["iz_ac"] and r <= peak - G["iz_geri"]:
            return j, r, "iz"
        b = bf[j]; cnt = cnt + 1 if (not np.isnan(b) and b <= G["bf_esik"]) else 0
        if cnt >= G["bf_dk"]:
            return j, r, "sinyal"
        if T[j] >= gi.CIKIS["eod"]:
            return j, r, "eod"
    return js, rs, "eod"


def sim(V: Veri, G: dict) -> list[dict]:
    out = []
    for o in V.G:
        g, T, D = o["g"], o["T"], o["D"]; poz: dict[str, list] = {}
        S = {h: V.grup(o, h, G["kurum"], G["W"]) + (V.hz(o, h, G["W"]),) for h in D}
        for i in V.adimlar(T):
            ad = []
            for h, (bf, vw, hz) in S.items():
                fa = D[h]["fiyat"]
                if np.isnan(fa[i]) or np.isnan(fa[i - G["W"]]) or np.isnan(bf[i]) or np.isnan(vw[i]) or not (hz.get(i, np.nan) >= G["hz_min"]):
                    continue
                u = fa[i] / vw[i] - 1
                if bf[i] >= G["bf_ust"] and G["dbuy_alt"] <= u <= G["dbuy_ust"]:
                    ad.append((bf[i], h))
            for _, h in sorted(ad, reverse=True)[:G["en_cok"]]:
                onc = poz.get(h, [])
                if onc and (T[i] <= onc[-1]["bit"] + gi.TEKRAR_BEKLEME or len(onc) >= gi.TEKRAR_EN_COK
                            or (len(onc) >= 2 and all(x["tur"] == "stop" for x in onc[-2:]))):
                    continue
                j, r, tur = cikis(D[h]["fiyat"], S[h][0], T, i, G)
                poz.setdefault(h, []).append({"bit": int(T[j]), "tur": tur})
                out.append({"gun": g, "yarim": f"{g}{'s' if T[i] < g2.YARIM else 'o'}", "t": int(T[i]), "h": h, "bp": round(r * 1e4, 1), "tur": tur})
    return out


# ---------------- mutasyon (operatorler + ogrenen agirliklar) ----------------
OPS = ("bf_ust", "dbuy", "hz_min", "en_cok", "W", "stop", "iz", "bf_cik", "kurum_ekle", "kurum_cikar")


def mutasyon(G: dict, op: str, rng: random.Random, havuz: tuple) -> dict:
    H = dict(G)
    if op == "bf_ust":
        H["bf_ust"] = round(G["bf_ust"] * rng.choice((0.7, 0.85, 1.15, 1.3)), 3)
    elif op == "dbuy":
        if rng.random() < 0.5:
            H["dbuy_alt"] = round(G["dbuy_alt"] + rng.choice((-0.002, -0.001, 0.001)), 4)
        else:
            H["dbuy_ust"] = round(G["dbuy_ust"] + rng.choice((-0.002, -0.001, 0.001, 0.002)), 4)
        if H["dbuy_ust"] <= H["dbuy_alt"]:
            return G
    elif op == "hz_min":
        H["hz_min"] = round(max(0.0, G["hz_min"] + rng.choice((-0.4, -0.2, 0.2, 0.4))), 2)
    elif op == "en_cok":
        H["en_cok"] = int(min(8, max(2, G["en_cok"] + rng.choice((-2, -1, 1, 2)))))
    elif op == "W":
        H["W"] = rng.choice([w for w in (10, 15, 20, 30) if w != G["W"]])
    elif op == "stop":
        H["stop"] = round(min(0.012, max(0.003, G["stop"] + rng.choice((-0.002, -0.001, 0.001, 0.002)))), 4)
    elif op == "iz":
        H["iz_ac"] = round(max(0.004, G["iz_ac"] + rng.choice((-0.004, -0.002, 0.002, 0.004))), 4)
        H["iz_geri"] = round(max(0.003, G["iz_geri"] + rng.choice((-0.003, -0.002, 0.002))), 4)
    elif op == "bf_cik":
        H["bf_dk"] = int(max(1, G["bf_dk"] + rng.choice((-3, -2, 2, 4, 8))))
        H["bf_esik"] = round(G["bf_esik"] + rng.choice((-0.1, -0.05, 0.0, 0.05)), 2)
    elif op == "kurum_ekle":
        aday = [k for k in havuz if k not in G["kurum"]]
        if not aday:
            return G
        H["kurum"] = tuple(sorted(G["kurum"] + (rng.choice(aday),)))
    elif op == "kurum_cikar":
        if len(G["kurum"]) <= 2:
            return G
        k = rng.choice(G["kurum"]); H["kurum"] = tuple(x for x in G["kurum"] if x != k)
    return H


def yarim_ort(L: list[dict], yarimlar) -> dict:
    d: dict[str, list] = {}
    for x in L:
        if x["yarim"] in yarimlar:
            d.setdefault(x["yarim"], []).append(x["bp"])
    return {y: float(np.mean(v)) for y, v in d.items()}


def kapi(sampiyon: list[dict], rakip: list[dict], gecmis: list[str]) -> dict:
    """Esli kiyas (yarim seans ortalamalari, bos yarim = 0 bp): t, fark, iki yarida da arti, n."""
    a, b = yarim_ort(sampiyon, set(gecmis)), yarim_ort(rakip, set(gecmis))
    fark = np.array([b.get(y, 0.0) - a.get(y, 0.0) for y in gecmis])
    n = sum(1 for x in rakip if x["yarim"] in set(gecmis))
    h = len(fark) // 2
    sd = fark.std(ddof=1) if len(fark) > 2 else 0.0
    t = float(fark.mean() / (sd / np.sqrt(len(fark)))) if sd > 0 else 0.0
    gecti = bool(t >= KAPI_T and fark.mean() >= KAPI_FARK and n >= N_MIN and fark[:h].mean() > 0 and fark[h:].mean() > 0)
    return {"t": round(t, 2), "fark_bp": round(float(fark.mean()), 1), "n": n, "gecti": gecti}


def ogren(degerle, G0: dict, gecmis: list[str], havuz: tuple, nesil: int, rakip: int, rng: random.Random, agirlik: dict | None = None):
    """Ozyinelemeli gelistirme: her nesil sampiyondan `rakip` mutant; kapidan gecen EN IYI t yeni sampiyon. Agirliklar basariya gore guncellenir."""
    G, soy = G0, []
    w = dict(agirlik or {op: 1.0 for op in OPS})
    for ns in range(nesil):
        LG = degerle(G); en = None; yakin = None
        for _ in range(rakip):
            op = rng.choices(OPS, weights=[w[o] for o in OPS])[0]
            H = mutasyon(G, op, rng, havuz)
            if rng.random() < 0.3:                                   # bazen iki adim
                op2 = rng.choices(OPS, weights=[w[o] for o in OPS])[0]; H = mutasyon(H, op2, rng, havuz); op = f"{op}+{op2}"
            if H == G:
                continue
            k = kapi(LG, degerle(H), gecmis)
            if yakin is None or k["t"] > yakin["kapi"]["t"]:
                yakin = {"op": op, "kapi": k, "degisen": fark_ozet(G, H)}
            if k["gecti"] and (en is None or k["t"] > en[1]["t"]):
                en = (H, k, op)
        if en is None:
            soy.append({"nesil": ns + 1, "terfi": None, "en_yakin": yakin}); continue
        onceki, G = G, en[0]
        for o in en[2].split("+"):
            w[o] = w[o] * 1.5                                        # meta-ogrenme: ise yarayan mutasyon turu daha sik denenir
        soy.append({"nesil": ns + 1, "terfi": en[2], "kapi": en[1], "degisen": fark_ozet(onceki, G)})
    return G, soy, w


def fark_ozet(A: dict, B: dict) -> dict:
    return {k: [A[k], B[k]] for k in A if A[k] != B[k]}


def meta_test(degerle, G0: dict, yarimlar: list[str], havuz: tuple, nesil: int, rakip: int, tohum: int = 7) -> dict:
    """Motorun kendisi yuruyen-ileri: yarim seans k, YALNIZ k'dan onceki yarimlarla gelismis sampiyonla islenir."""
    rng = random.Random(tohum); G, w = G0, None; seri, sabit, adim = [], [], []
    L0 = degerle(G0)
    for k in range(ILK, len(yarimlar)):
        G, soy, w = ogren(degerle, G, yarimlar[:k], havuz, nesil, rakip, rng, w)
        y = yarimlar[k]
        bu = [x for x in degerle(G) if x["yarim"] == y]; sb = [x for x in L0 if x["yarim"] == y]
        seri += bu; sabit += sb
        adim.append({"yarim": y, "motor_bp": round(float(np.mean([x["bp"] for x in bu])), 1) if bu else None, "n": len(bu),
                     "sabit_bp": round(float(np.mean([x["bp"] for x in sb])), 1) if sb else None,
                     "terfi": [s["terfi"] for s in soy if s["terfi"]], "canlidan_fark": fark_ozet(G0, G)})
    ty = yarim_ort(seri, set(yarimlar[ILK:])); ts = yarim_ort(sabit, set(yarimlar[ILK:]))
    f = np.array([ty.get(y, 0.0) - ts.get(y, 0.0) for y in yarimlar[ILK:]])
    t = float(f.mean() / (f.std(ddof=1) / np.sqrt(len(f)))) if len(f) > 2 and f.std() > 0 else 0.0
    return {"adimlar": adim, "motor": g2.ozet(seri), "sabit_canli": g2.ozet(sabit), "esli_fark_bp": round(float(f.mean()), 1),
            "esli_t": round(t, 2), "yarim_arti": f"{int((f > 0).sum())}/{len(f)}", "agirlik": {k: round(v, 2) for k, v in (w or {}).items()}}


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    nesil = int(argv[argv.index("--nesil") + 1]) if "--nesil" in argv else 3
    rakip = int(argv[argv.index("--rakip") + 1]) if "--rakip" in argv else 16
    gunler = fd.gunler(); V = Veri(gunler)
    yarimlar = sorted({f"{o['g']}{s}" for o in V.G for s in "so"}, key=lambda s: (s[:-1], s[-1] == "o"))   # sabah once
    memo: dict[str, list] = {}

    def degerle(G):
        k = anahtar(G)
        if k not in memo:
            memo[k] = sim(V, G)
        return memo[k]
    G0 = canli_genom()
    taban = g2.ozet(degerle(G0))
    meta = meta_test(degerle, G0, yarimlar, V.havuz, nesil, rakip)
    son, soy, w = ogren(degerle, G0, yarimlar, V.havuz, nesil + 1, rakip, random.Random(11), None)
    out = {"tarih": datetime.now().strftime("%Y-%m-%d %H:%M"), "gunler": [o["g"] for o in V.G], "yarim_sayisi": len(yarimlar),
           "kapi": {"t": KAPI_T, "fark_bp": KAPI_FARK, "n_min": N_MIN}, "kurum_havuzu": V.havuz,
           "canli_genom": G0, "canli_tum": taban, "meta_test": meta,
           "golge_aday": {"genom": son, "canlidan_fark": fark_ozet(G0, son), "tum": g2.ozet(degerle(son)), "soy": soy},
           "denenen_genom": len(memo),
           "hukum": "TERFI ADAYI" if meta["esli_t"] >= 2 and meta["esli_fark_bp"] > 0 else "MOTOR KENDINI KANITLAYAMADI: canli kural kalir"}
    print(json.dumps({k: out[k] for k in ("canli_tum", "denenen_genom", "hukum")}, ensure_ascii=False))
    print(json.dumps({k: meta[k] for k in ("motor", "sabit_canli", "esli_fark_bp", "esli_t", "yarim_arti", "agirlik")}, ensure_ascii=False))
    for a in meta["adimlar"]:
        print(a["yarim"], a["motor_bp"], a["sabit_bp"], a["n"], a["terfi"], a["canlidan_fark"])
    print("golge:", json.dumps(out["golge_aday"]["canlidan_fark"], ensure_ascii=False), json.dumps(out["golge_aday"]["tum"], ensure_ascii=False))
    print("soy:", json.dumps(soy, ensure_ascii=False, default=str))
    if "--yaz" in argv:
        CIKTI.write_text(json.dumps(out, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
        with KARNE.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"tarih": out["tarih"], "rsi_motor": {"meta_fark_bp": meta["esli_fark_bp"], "meta_t": meta["esli_t"],
                                "golge_fark": out["golge_aday"]["canlidan_fark"], "hukum": out["hukum"]}}, ensure_ascii=False, default=str) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
