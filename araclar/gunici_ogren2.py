"""GUN ICI OGREN v2 (11.11.2026 aksam, Bilal: "8 gun dakika verisi ciddi; eski usul 16 seans. Eskilerle kiyasla, RSI teknolojisini kullan").
- Birim: YARIM SEANS (sabah giris <14:00, ogleden sonra >=14:00) -> 8 gun = 16 kume. t-istatistigi hem gun hem yarim seans kumesiyle.
- Tum surumler AYNI benzetimde (5 dk adim, en cok 5 aday, acik pozisyonda yeni giris yok, yeniden giris kurali):
    giris v1 (skor) / v2 (5 kurum akisi + alis VWAP) x cikis eski (60 dk + kademe) / golge v2.1 / v4 (akis donusu) / RSI'li cikislar
- RSI TEKNOLOJISI (Cutler RSI, 14 x 5 dk): fiyat RSI (prsi), AKIS RSI'i (5 kurum kumulatif neti uzerinde; frsi), perakende akis RSI'i (rrsi),
  diverjans = frsi - prsi (akis fiyattan guclu = gizli birikim). Giris filtreleri + cikis kurallari.
- YURUYEN-ILERI: her test yarim seansi icin (6.'dan itibaren) varyant YALNIZ onceki yarim seanslardan secilir (n>=20); sabit v2+v4 ile ayni yarim seanslarda kiyas.
python gunici_ogren2.py [--yaz]  -> veri/gunici_ogren2.json + karne satiri veri/gunici_ogren_karne.jsonl icinde "v2" alani
"""
from __future__ import annotations

import json
import pickle
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import firsat_dakika as fd  # noqa: E402
import firsat_gunici as gi  # noqa: E402

AKD = Path(__file__).resolve().parents[1]
ONB = AKD / "_tmp/ogren_onbellek"
CIKTI = AKD / "veri/gunici_ogren2.json"
KARNE = AKD / "veri/gunici_ogren_karne.jsonl"
PERAKENDE = ("SKY", "KVY", "TKY", "GNI")
YARIM = 14 * 60
N_RSI, ADIM_RSI = 14, 5


def rsi_seri(x: np.ndarray, adim: int = ADIM_RSI, n: int = N_RSI) -> np.ndarray:
    """Her dakika i icin x[i], x[i-adim], ... uzerinden n periyot Cutler RSI (0-100). Veri yetmezse nan."""
    x = np.asarray(x, float); L = len(x); d = np.full(L, np.nan)
    d[adim:] = x[adim:] - x[:-adim]
    up = np.zeros(L); dn = np.zeros(L); ok = np.ones(L, bool)
    for j in range(n):
        s = j * adim
        dj = np.full(L, np.nan); dj[s:] = d[:L - s] if s else d
        ok &= ~np.isnan(dj); dj = np.nan_to_num(dj)
        up += dj.clip(0); dn += (-dj).clip(0)
    with np.errstate(divide="ignore", invalid="ignore"):
        r = np.where(up + dn > 0, 100 * up / (up + dn), 50.0)
    r[~ok] = np.nan
    return r


def hisse_seri(v: dict) -> dict:
    fa = v["fiyat"].copy()
    m = np.isnan(fa)
    if m.all():
        return {}
    idx = np.where(~m, np.arange(len(fa)), 0); np.maximum.accumulate(idx, out=idx); fa = fa[idx]
    ks = [k for k in gi.KURUMLAR if k in v["net"]]
    nb = sum(np.nan_to_num(v["net"][k]) for k in ks) if ks else np.zeros(len(fa))
    rk = [k for k in PERAKENDE if k in v["net"]]
    nr = sum(np.nan_to_num(v["net"][k]) for k in rk) if rk else np.zeros(len(fa))
    return {"prsi": rsi_seri(fa), "prsi1": rsi_seri(fa, 1), "frsi": rsi_seri(nb), "rrsi": rsi_seri(nr), "bf": gi.bf_seri(v)}


def gun_hazirla(g: str) -> dict | None:
    """Pahali kisim (yukleme + her 5 dk canli aday listesi v1/v2) onbellekte; gecmis gunler degismez."""
    ONB.mkdir(parents=True, exist_ok=True)
    p = ONB / f"{g}.pkl"
    if p.exists():
        return pickle.loads(p.read_bytes())
    T, D = fd.gun_yukle(g)
    if len(D) < 10:
        return None
    kural = json.loads(gi.KURAL.read_text(encoding="utf-8"))
    k1 = {kk: vv for kk, vv in kural.items() if kk not in ("surum",)} | {"surum": 1}
    ad = {"v1": [], "v2": []}
    for i in range(len(T)):
        t = int(T[i])
        if t % 5 or t < gi.ILK_GIRIS or t > gi.SON_GIRIS:
            continue
        for ad_, kr in (("v2", kural), ("v1", k1)):
            c = gi.canli(T, D, kr, i)
            ad[ad_] += [(i, r["h"]) for r in c.get("uzun", [])]
    o = {"g": g, "T": T, "D": D, "aday": ad}
    if g != fd.gunler()[-1] or T[-1] >= 17 * 60 + 55:
        p.write_bytes(pickle.dumps(o))
    return o


# ---- cikislar: hepsi (j_cikis, getiri, tur) dondurur; giris fiyati fa[i] ----
def cik_eski(v, S, T, i):
    d = gi.cikis_detay(v["fiyat"], T, i, 1, 2, 1, 60, 240, gi.HEDEF, True)
    return d


def cik_golge(v, S, T, i):
    return gi.cikis_detay(v["fiyat"], T, i, 1, 2, 1, 30, 240, gi.HEDEF, True, sl1=0.5)


def cik_akis(v, S, T, i, rsi_kar: float | None = None, frsi_cik: float | None = None, bf_kullan: bool = True):
    """v4 genellemesi: stop -%0,6, iz suren stop, seans sonu + (bf donusu) + (fiyat RSI >= rsi_kar ve karda -> kar al) + (akis RSI <= frsi_cik -> cik)."""
    fa = v["fiyat"]; bf = S["bf"]; pr = S["prsi"]; fr = S["frsi"]; C = gi.CIKIS
    p0 = float(fa[i]); peak, cnt, js, rs = 0.0, 0, i, 0.0

    def kap(j, r, tur):
        return {"durum": "kapandi", "tur": tur, "cikis_saat": f"{int(T[j]) // 60:02d}:{int(T[j]) % 60:02d}", "getiri_bp": round(r * 1e4, 1)}
    for j in range(i + 1, len(fa)):
        x = fa[j]
        if np.isnan(x):
            continue
        r = float(x) / p0 - 1; js, rs = j, r
        if r <= -C["stop"]:
            return kap(j, -C["stop"], "stop")
        peak = max(peak, r)
        if peak >= C["iz_ac"] and r <= peak - C["iz_geri"]:
            return kap(j, r, "iz")
        if rsi_kar is not None and r >= 0.003 and not np.isnan(pr[j]) and pr[j] >= rsi_kar:
            return kap(j, r, "rsi_kar")
        if frsi_cik is not None and not np.isnan(fr[j]) and fr[j] <= frsi_cik:
            return kap(j, r, "frsi")
        if bf_kullan:
            b = bf[j]; cnt = cnt + 1 if (not np.isnan(b) and b <= C["bf_esik"]) else 0
            if cnt >= C["bf_dk"]:
                return kap(j, r, "sinyal")
        if T[j] >= C["eod"]:
            return kap(j, r, "eod")
    return kap(js, rs, "eod")


CIKISLAR = {
    "eski": cik_eski, "golge21": cik_golge, "v4": lambda v, S, T, i: cik_akis(v, S, T, i),
    "v4+rsi70kar": lambda v, S, T, i: cik_akis(v, S, T, i, rsi_kar=70), "v4+rsi80kar": lambda v, S, T, i: cik_akis(v, S, T, i, rsi_kar=80),
    "v4+frsi40": lambda v, S, T, i: cik_akis(v, S, T, i, frsi_cik=40), "frsi40_bfsiz": lambda v, S, T, i: cik_akis(v, S, T, i, frsi_cik=40, bf_kullan=False),
}


def _g(S, k, i):
    x = S[k][i]
    return np.nan if x is None else float(x)


FILTRELER = {
    "yok": lambda S, i: True,
    "prsi<70": lambda S, i: not (_g(S, "prsi", i) >= 70),
    "prsi<50": lambda S, i: _g(S, "prsi", i) < 50,
    "prsi>=50": lambda S, i: _g(S, "prsi", i) >= 50,
    "prsi1<70": lambda S, i: not (_g(S, "prsi1", i) >= 70),
    "frsi>=60": lambda S, i: _g(S, "frsi", i) >= 60,
    "diverjans>=15": lambda S, i: _g(S, "frsi", i) - _g(S, "prsi", i) >= 15,
    "rrsi<50": lambda S, i: _g(S, "rrsi", i) < 50,
    "frsi>=60&rrsi<50": lambda S, i: _g(S, "frsi", i) >= 60 and _g(S, "rrsi", i) < 50,
}


def sim(gunv: list[dict], giris: str, filtre: str, cikis: str, SER: dict, memo: dict) -> list[dict]:
    out = []
    f, cf = FILTRELER[filtre], CIKISLAR[cikis]
    for o in gunv:
        g, T, D = o["g"], o["T"], o["D"]; poz: dict[str, list] = {}
        for i, h in o["aday"][giris]:
            S = SER[g].get(h)
            if not S or not f(S, i):
                continue
            onc = poz.get(h, [])
            if onc:
                hh, mm = onc[-1]["cikis_saat"].split(":"); bit = int(hh) * 60 + int(mm)
                if T[i] <= bit + gi.TEKRAR_BEKLEME or len(onc) >= gi.TEKRAR_EN_COK or (len(onc) >= 2 and all(x["tur"] == "stop" or x.get("getiri_bp", 0) <= -50 for x in onc[-2:])):
                    continue
            key = (g, h, i, cikis)
            if key not in memo:
                d = cf(D[h], S, T, i); memo[key] = {"tur": d.get("tur") or d.get("cikis_neden", "")[:6], "getiri_bp": d["getiri_bp"], "cikis_saat": d["cikis_saat"]}
            d = memo[key]
            poz.setdefault(h, []).append(d)
            out.append({"gun": g, "yarim": f"{g}{'s' if T[i] < YARIM else 'o'}", "t": int(T[i]), "h": h, "bp": d["getiri_bp"], "tur": d["tur"]})
    return out


def _t(vals: dict) -> float | None:
    a = np.array([np.mean(v) for v in vals.values()])
    return round(float(a.mean() / (a.std(ddof=1) / np.sqrt(len(a)))), 2) if len(a) > 2 and a.std() > 0 else None


def ozet(L: list[dict]) -> dict:
    if not L:
        return {"n": 0}
    r = np.array([x["bp"] for x in L]); gd, yd = {}, {}
    for x in L:
        gd.setdefault(x["gun"], []).append(x["bp"]); yd.setdefault(x["yarim"], []).append(x["bp"])
    ilk = sorted(gd)[:len(gd) // 2]
    a1 = [x["bp"] for x in L if x["gun"] in ilk]; a2 = [x["bp"] for x in L if x["gun"] not in ilk]
    return {"n": len(L), "ort_bp": round(float(r.mean()), 1), "medyan_bp": round(float(np.median(r)), 1), "isabet": round(float((r > 0).mean()), 2),
            "toplam_bp": round(float(r.sum())), "yarim_arti": f"{sum(np.mean(v) > 0 for v in yd.values())}/{len(yd)}",
            "t_gun": _t(gd), "t_yarim": _t(yd), "ilk4_bp": round(float(np.mean(a1)), 1) if a1 else None, "son4_bp": round(float(np.mean(a2)), 1) if a2 else None}


def yuruyen_ileri(V: dict, yarimlar: list[str], ilk: int = 5, n_min: int = 20, taban: str = "v2|yok|v4") -> dict:
    sec, wf, tb = [], [], []
    for k in range(ilk, len(yarimlar)):
        y = yarimlar[k]; once = set(yarimlar[:k])
        en, en_o = taban, None
        for ad, L in V.items():
            a = [x["bp"] for x in L if x["yarim"] in once]
            if len(a) >= n_min and (en_o is None or np.mean(a) > en_o):
                en, en_o = ad, float(np.mean(a))
        bug = [x for x in V[en] if x["yarim"] == y]; tbb = [x for x in V[taban] if x["yarim"] == y]
        sec.append({"yarim": y, "secilen": en, "n": len(bug), "bp": round(float(np.mean([x["bp"] for x in bug])), 1) if bug else None,
                    "taban_bp": round(float(np.mean([x["bp"] for x in tbb])), 1) if tbb else None})
        wf += bug; tb += tbb
    return {"secimler": sec, "wf": ozet(wf), "taban_ayni_yarimlar": ozet(tb)}


def main(argv=None) -> int:
    arg = list(argv if argv is not None else sys.argv[1:])
    gunv = [o for o in (gun_hazirla(g) for g in fd.gunler()) if o]
    SER = {o["g"]: {h: hisse_seri(v) for h, v in o["D"].items()} for o in gunv}
    memo: dict = {}; V = {}
    for c in CIKISLAR:
        V[f"v1|yok|{c}"] = sim(gunv, "v1", "yok", c, SER, memo)
        for fl in FILTRELER:
            V[f"v2|{fl}|{c}"] = sim(gunv, "v2", fl, c, SER, memo)
    yarimlar = sorted({f"{o['g']}{s}" for o in gunv for s in "so"}, key=lambda s: (s[:-1], s[-1] == "o"))
    tablo = {k: ozet(L) for k, L in V.items()}
    surum = {"v1 (10.11 skor, eski cikis)": "v1|yok|eski", "v2 (kurum akisi, eski kademeli)": "v2|yok|eski", "v2 + golge v2.1": "v2|yok|golge21",
             "v2 + v4 (CANLI)": "v2|yok|v4", "v1 + v4": "v1|yok|v4"}
    # Ikili kiyas (yarim seans bazinda aday - CANLI): kac yarimda ustun, farklarin t'si
    taban = "v2|yok|v4"
    def ym(L):
        d = {}
        for x in L:
            d.setdefault(x["yarim"], []).append(x["bp"])
        return {k: float(np.mean(v)) for k, v in d.items()}
    tb = ym(V[taban]); ikili = {}
    for k in ("v2|yok|eski", "v2|yok|golge21", "v2|yok|v4+rsi80kar", "v2|yok|v4+rsi70kar", "v2|rrsi<50|v4", "v2|rrsi<50|v4+rsi70kar", "v2|prsi<70|v4", "v2|yok|v4+frsi40"):
        a = ym(V[k]); ort = sorted(set(a) & set(tb)); df = np.array([a[y] - tb[y] for y in ort])
        ikili[k] = {"yarim": len(df), "ustun": int((df > 0).sum()), "esit": int((df == 0).sum()), "fark_bp": round(float(df.mean()), 1),
                    "t": round(float(df.mean() / (df.std(ddof=1) / np.sqrt(len(df)))), 2) if len(df) > 2 and df.std() > 0 else None}
    # Onceden kayitli dar aile + risk-duzeltmeli secim (ort/sd*sqrt(n)): asiri uyum azalir
    aile = [k for k in V if k.split("|")[1] in ("yok", "rrsi<50", "prsi<70") and k.split("|")[2] in ("eski", "golge21", "v4", "v4+rsi80kar", "v4+rsi70kar") and k.startswith("v2")]
    def yi_t(ilk=5, n_min=20):
        sec, wf, tbl = [], [], []
        for k in range(ilk, len(yarimlar)):
            y = yarimlar[k]; once = set(yarimlar[:k]); en, en_s = taban, None
            for ad in aile:
                a = np.array([x["bp"] for x in V[ad] if x["yarim"] in once])
                if len(a) >= n_min and a.std() > 0:
                    s = a.mean() / a.std() * np.sqrt(len(a))
                    if en_s is None or s > en_s:
                        en, en_s = ad, s
            sec.append((y, en)); wf += [x for x in V[en] if x["yarim"] == y]; tbl += [x for x in V[taban] if x["yarim"] == y]
        return {"secimler": sec, "wf": ozet(wf), "taban": ozet(tbl)}
    bugun = gunv[-1]["g"]
    r = {"bugun": bugun, "yarim_seans": len(yarimlar), "surumler": {a: tablo[k] for a, k in surum.items()},
         "rsi_en_iyi_10": sorted(((k, v) for k, v in tablo.items() if v["n"] >= 30), key=lambda kv: -(kv[1]["t_yarim"] or -9))[:10],
         "yuruyen_ileri": yuruyen_ileri(V, yarimlar), "ikili_canliya_karsi": ikili, "yuruyen_ileri_dar_aile_t": yi_t(), "tablo": tablo,
         "bugun_surum": {a: ozet([x for x in V[k] if x["gun"] == bugun]) for a, k in surum.items()}}
    print(json.dumps({k: r[k] for k in ("surumler", "bugun_surum", "rsi_en_iyi_10")}, ensure_ascii=False, indent=0))
    print(json.dumps(r["yuruyen_ileri"], ensure_ascii=False))
    print("IKILI:", json.dumps(ikili, ensure_ascii=False))
    print("WF_DAR:", json.dumps(r["yuruyen_ileri_dar_aile_t"], ensure_ascii=False))
    if "--yaz" in arg:
        CIKTI.write_text(json.dumps(r, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        if KARNE.exists():
            sat = [json.loads(s) for s in KARNE.read_text(encoding="utf-8").splitlines() if s]
            for s in sat:
                if s.get("gun") == bugun:
                    s["v2"] = {"bugun_surum": r["bugun_surum"], "wf": r["yuruyen_ileri"]["wf"], "wf_taban": r["yuruyen_ileri"]["taban_ayni_yarimlar"],
                               "wf_son_secim": r["yuruyen_ileri"]["secimler"][-1]}
            KARNE.write_text("\n".join(json.dumps(s, ensure_ascii=False) for s in sat) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
