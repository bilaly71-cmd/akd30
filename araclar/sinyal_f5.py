"""F5 endeks gün içi momentumu (03.12.2026; ön kayıt _notlar/akd30/sinyal_0312/ON_KAYIT.md 'F5 ek').
XU030 1H (TradingView, 02.01.2024->): öngörücü (gap / ilk saat / ->16:00 / ->17:00) -> son saat (17:00 açılış -> günün kapanışı).
Keşif <=2026-08-31, KASA 2026-09-01-> tek bakış. Maliyet 3 bp (VİOP F_XU030 vekili), stres 6. LLM yok.
Koş: "C:\dev\teknik analiz\.venv\Scripts\python.exe" sinyal_f5.py [--kasa]   (veri önbelleği veri/_onbellek/f5_xu030_60m.json)
"""
from __future__ import annotations
import datetime as dt, json, math, statistics as st, sys
from pathlib import Path
AKD = Path(__file__).resolve().parents[1]
ONB = AKD / "veri" / "_onbellek" / "f5_xu030_60m.json"
CIKTI = AKD / "veri" / "sinyal_f5.json"
KASA = "2026-09-01"
MAL, STRES = 3.0, 6.0
TSI = dt.timezone(dt.timedelta(hours=3))


def veri(yenile=False):
    if ONB.exists() and not yenile:
        return json.loads(ONB.read_text(encoding="utf-8"))
    sys.path.insert(0, r"C:\dev\teknik analiz")
    from tamotor import tv
    d = tv.cek("BIST:XU030", "60m", "max", n=20000)
    o = {k: [float(x) for x in d[k]] for k in ("t", "o", "h", "l", "c")}
    ONB.parent.mkdir(parents=True, exist_ok=True)
    ONB.write_text(json.dumps(o), encoding="utf-8")
    return o


def gunler(d):
    """{gun: {saat: (o,c)}} TSİ; saat = mum açılış saati."""
    g = {}
    for t, o, c in zip(d["t"], d["o"], d["c"]):
        z = dt.datetime.fromtimestamp(int(t), TSI)
        g.setdefault(z.strftime("%Y-%m-%d"), {})[z.hour] = (o, c)
    return g


def tablo(g):
    gs = sorted(g)
    R = []
    for i in range(1, len(gs)):
        a, b = g[gs[i - 1]], g[gs[i]]
        if not a or not b or 10 not in b or 17 not in b or 16 not in b:
            continue
        pk = a[max(a)][1]                        # önceki gün kapanışı (son mum kapanışı)
        acl = b[10][0]
        r = lambda x, y: 1e4 * (y / x - 1)       # noqa: E731
        son_h = max(b)
        R.append({"gun": gs[i], "gap": r(pk, acl), "ilk": r(acl, b[10][1]), "gap_ilk": r(pk, b[10][1]),
                  "ac16": r(acl, b[15][1] if 15 in b else b[16][0]), "pk16": r(pk, b[15][1] if 15 in b else b[16][0]),
                  "pk17": r(pk, b[16][1]), "son": r(b[17][0], b[son_h][1]), "son_saat": son_h,
                  "x17": b[17][0]})
    return R


def gun_t(x):
    if len(x) < 5: return float("nan")
    s = st.stdev(x)
    return st.mean(x) / (s / math.sqrt(len(x))) if s else float("nan")


def olc(R, f, ust=False):
    rr = [r for r in R if r[f] != 0]
    if ust:
        esik = sorted(abs(r[f]) for r in rr)[int(len(rr) * 2 / 3)]
        rr = [r for r in rr if abs(r[f]) >= esik]
    x = [math.copysign(1, r[f]) * r["son"] - MAL for r in rr]
    if len(x) < 10: return {"n": len(x)}
    yil = {}
    for r, v in zip(rr, x): yil.setdefault(r["gun"][:4], []).append(v)
    h = len(x) // 2
    kor = st.correlation([r[f] for r in rr], [r["son"] for r in rr]) if len(rr) > 3 else None
    return {"n": len(x), "net_bp": round(st.mean(x), 2), "t": round(gun_t(x), 2), "isabet": round(100 * sum(v > 0 for v in x) / len(x)),
            "y1": round(st.mean(x[:h]), 2), "y2": round(st.mean(x[h:]), 2), "stres": round(st.mean(x) - (STRES - MAL), 2),
            "yil": {k: round(st.mean(v), 1) for k, v in sorted(yil.items())}, "kor": round(kor, 3) if kor else None}


def main():
    kasa = "--kasa" in sys.argv
    R = tablo(gunler(veri("--yenile" in sys.argv)))
    K = [r for r in R if r["gun"] < KASA]
    print(f"gün {len(R)} ({R[0]['gun']}..{R[-1]['gun']}), keşif {len(K)}; son saat mumları {sorted({r['son_saat'] for r in R})}")
    print(f"son saat ort {st.mean(r['son'] for r in K):+.2f} bp, sd {st.stdev(r['son'] for r in K):.1f}")
    out, den = {}, 0
    for f in ("gap", "ilk", "gap_ilk", "ac16", "pk16", "pk17"):
        for ust in (False, True):
            den += 1
            o = olc(K, f, ust); out[f"{f}{'_ust' if ust else ''}"] = o
            print(f"{f:8}{' üst' if ust else '    '} n{o['n']:4} net {o.get('net_bp'):+6} t {o.get('t'):+5} %{o.get('isabet')} y {o.get('y1')}/{o.get('y2')} stres {o.get('stres')} kor {o.get('kor')} {o.get('yil')}")
    kt = max(3.0, 2.5 + 0.25 * math.log10(den))
    print(f"deneme {den}, kapı t {kt:.2f}")
    res = {"deneme": den, "kapi_t": kt, "kesif": out}
    if kasa:
        en = max(out, key=lambda k: out[k].get("t") or -9)
        f, ust = en.replace("_ust", ""), en.endswith("_ust")
        res["kasa"] = {"aday": en, **olc([r for r in R if r["gun"] >= KASA], f, ust)}
        print("KASA", res["kasa"])
    CIKTI.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")


def endeks_sinyal(pk: float, acilis: float, x16: float, x17: float) -> dict | None:
    """Canlı (17:00'de, ≤m veri): önceki kapanış→17:00 yönünde son saat. Kapıdan geçmediyse motor 'izleme' der."""
    if not (pk and x17):
        return None
    r = 1e4 * (x17 / pk - 1)
    return {"yon": 1 if r > 0 else -1, "guc": round(abs(r), 1), "giris_an": "17:00", "cikis_an": "kapanış"}


if __name__ == "__main__":
    main()
