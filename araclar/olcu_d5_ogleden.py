"""D5 (4x15): endeksin öğleden sonra sürüklenmesi BofA'nın alıcı olduğu BIST30 hissesi oranıyla güçleniyor mu (23.12.2026).
Salt okur; canlı zincire bağlı değil, yeni veri çekmez. Ön kayıt koşudan önce mühürlü: _notlar/akd30/uygulama_D2312/ON_KAYIT_D5.md.
Kullanım: python olcu_d5_ogleden.py hazirlik   olay sayısı, kapsam; sonuç hesaplamaz
          python olcu_d5_ogleden.py kos        tek koşu → sonuc_D5.json (mühür yoksa ya da sonuç zaten varsa koşmaz)
Olay: 14:30'da XU030 günün bandının üst %20'sinde (yön +1) ya da 12:30'da alt %20'sinde (yön -1): KORELASYON-SURUP-2312'nin iki kuralı.
Kazanç = yön × (karar anı → kapanış), bp. Uyum = yön × (oran - 0,5) / 0,15: BofA'nın oranı sürüklenmenin yönünü destekliyorsa artı."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent)); sys.path.insert(1, "C:/dev/robot/araclar/korelasyon")

NOT = Path("C:/dev/_notlar/akd30/uygulama_D2312")
MUHUR = Path("C:/dev/_notlar/akd30/ON_KAYIT_MUHUR.txt")
ANLIK = Path("C:/dev/takas-analiz/data/raw/anlik")
BAS, SON, KES = "2024-10-08", "2026-12-22", "2026-06-01"
OLAY = (("1430", 1), ("1230", -1))
SAP, TOHUM, KARMA = .15, 2312, 5000


def uyum(oran, yon):
    return yon * (oran - .5) / SAP


def egim(x, y, *kontrol):
    """y = a + b·x + kontroller → b (x'in 1 birimi başına bp), değişen varyansa dayanıklı t, n."""
    M = np.column_stack([np.ones(len(x)), x, *kontrol]).astype(float); y = np.asarray(y, float)
    ok = np.isfinite(M).all(1) & np.isfinite(y); M, y = M[ok], y[ok]; n, k = M.shape
    if n < k + 3:
        return None, None, n
    A = np.linalg.pinv(M.T @ M); b = A @ M.T @ y; U = M * (y - M @ b)[:, None]
    s = np.sqrt(np.diag(A @ (U.T @ U) @ A) * n / (n - k))
    return round(float(b[1]), 1), round(float(b[1] / s[1]), 2), n


def olaylar(P, H, L, k="XU030"):
    """Karar anında bilinenle olay tablosu; sonuç sütunu yok."""
    par = []
    for an, yon in OLAY:
        yer = (P[an][k] - L[an][k]) / (H[an][k] - L[an][k]); e = yer >= .8 if yon > 0 else yer <= .2
        g = yer.index[e & (yer.index >= BAS) & (yer.index <= SON)]
        par.append(pd.DataFrame({"gun": g, "an": an, "yon": yon, "yer": yer[g].values}))
    return pd.concat(par).sort_values(["gun", "an"]).reset_index(drop=True)


def gunluk_oran():
    import birlesik_sinama as B
    import ortak as K
    p = B.paket("ana"); n = p["net"]["MLB"][K.B30]; dolu = (n.abs() > 0).sum(axis=1)
    o = (n > 0).sum(axis=1) / dolu.where(dolu >= 15); o.index = pd.DatetimeIndex(p["D"]).strftime("%Y-%m-%d")
    return o.drop("2026-11-17", errors="ignore")


def dakika_oran():
    """gün × karar anı: karar anından en az 5 dk önceki son kayıtta BofA'nın net alıcı olduğu hisse payı."""
    out = {}
    for g in sorted(ANLIK.iterdir()):
        if not re.match(r"^20\d\d-\d\d-\d\d$", g.name) or g.name > SON or g.name == "2026-11-17":
            continue
        for an, bas in (("1230", "1205"), ("1430", "1405")):
            f = [x for x in sorted((g / "seri").glob("*.json")) if bas <= x.stem <= an[:2] + "25"]
            d = json.loads(f[-1].read_text(encoding="utf-8")) if f else {}
            if len(d) >= 25:
                out.setdefault(g.name, {})[an] = float(np.mean([next((z[1] for z in y if z[0] == "MLB"), 0) > 0 for y in d.values()]))
    return pd.DataFrame(out).T


def tablo():
    import ortak as K
    T = olaylar(K.P, K.H, K.L); o, dk = gunluk_oran(), dakika_oran(); G = K.GUN
    dun = o.reindex(G).shift(1)                                    # dün akşam bilinen
    T["dun"], T["bugun"] = dun.reindex(T.gun).values, o.reindex(T.gun).values
    T["dk"] = [dk[a].get(g, np.nan) if a in dk else np.nan for g, a in zip(T.gun, T.an)]
    for s in ("dun", "bugun", "dk"):
        T["u_" + s] = uyum(T[s], T.yon)
    T["hareket"] = [y * K.getiri("OK", a)["XU030"].get(g) for g, a, y in zip(T.gun, T.an, T.yon)]
    T["dun_xu"] = T.yon * K.getiri("OK", "K")["XU030"].shift(1).reindex(T.gun).values
    return T


def sonuc_ekle(T):
    import ortak as K
    s = K._yerel(K.HAM / "s_XU030.csv"); r = []
    for g, a, y in zip(T.gun, T.an, T.yon):
        p = K.P[a]["XU030"].get(g); b = s[(s.gun == g) & (s.s >= a)]
        h, l = (b.high.max() / p - 1) * 1e4, (b.low.min() / p - 1) * 1e4
        r.append((y * K.getiri(a, "K")["XU030"].get(g), h if y > 0 else -l, l if y > 0 else -h))
    T[["kazanc", "mfe", "mae"]] = r
    return T


def olc(T, s):
    """Bir oran sütunu için eğim, karıştırma p'si, ikiye bölünmüş ortalama, dönemler ve kontrollü eğim."""
    x = T[T["u_" + s].notna() & T.kazanc.notna()]; u, y = x["u_" + s].values, x.kazanc.values; b, t, n = egim(u, y)
    if b is None:
        return {"n": n}
    rng, yil = np.random.default_rng(TOHUM), x.gun.str[:4].values + x.an.values; c = 0
    for _ in range(KARMA):
        q = np.arange(n)
        for v in np.unique(yil):
            i = np.flatnonzero(yil == v); q[i] = rng.permutation(i)
        c += np.polyfit(u[q], y, 1)[0] >= b
    ust = u > 0; alt = u < 0; se = (y[ust].var(ddof=1) / ust.sum() + y[alt].var(ddof=1) / alt.sum()) ** .5; f = y[ust].mean() - y[alt].mean()
    ke, si = x.gun < KES, x.gun >= KES
    return {"n": n, "egim": b, "t": t, "p_karma": round((c + 1) / (KARMA + 1), 4), "kontrollu": egim(u, y, x.hareket.values, x.dun_xu.values)[:2],
            "uyumlu": [int(ust.sum()), round(float(y[ust].mean()), 1), round(float((y[ust] > 0).mean() * 100))],
            "uyumsuz": [int(alt.sum()), round(float(y[alt].mean()), 1), round(float((y[alt] > 0).mean() * 100))],
            "fark": round(float(f), 1), "fark_ga95": [round(float(f - 1.96 * se), 1), round(float(f + 1.96 * se), 1)],
            "kesif": egim(u[ke], y[ke]), "sinama": egim(u[si], y[si]),
            "ust_olay": egim(u[x.yon > 0], y[x.yon > 0]), "alt_olay": egim(u[x.yon < 0], y[x.yon < 0])}


def hukum(d, b):
    """d = dün akşamki oran (işlenebilir), b = gün sonu oranı (geleceği bilen üst sınır). Eşikler ön kayıtta."""
    if d["egim"] <= 0 or d["kesif"][0] is None or d["fark_ga95"][1] < 15:
        a = "RED"
    elif d["t"] >= 2 and d["p_karma"] <= .025 and d["kesif"][0] > 0 and (d["sinama"][0] or 0) > 0:
        a = "ILERI_TEST"
    else:
        a = "BELIRSIZ"
    return {"dun_aksam": a, "ayni_gun": "RED" if b["t"] < 2 else "BELIRSIZ"}


def otopsi(T):
    x = T[T.kazanc.notna()].copy(); x["kazandi"] = x.kazanc > 0
    x["ay"] = x.gun.str[:7]; kol = ["kazanc", "mfe", "mae", "yer", "hareket", "dun_xu", "u_dun", "u_bugun"]
    return {"ortalama": {("kazanan" if k else "kaybeden"): {**v[kol].mean().round(2).to_dict(), "n": len(v)} for k, v in x.groupby("kazandi")},
            "olay": {f"{a}": [len(v), round(v.kazanc.mean(), 1), round((v.kazanc > 0).mean() * 100)] for a, v in x.groupby("an")},
            "en_kotu": x.nsmallest(6, "kazanc")[["gun", "an", "kazanc", "mfe", "mae", "u_dun", "u_bugun"]].round(2).values.tolist(),
            "en_iyi": x.nlargest(6, "kazanc")[["gun", "an", "kazanc", "mfe", "mae", "u_dun", "u_bugun"]].round(2).values.tolist(),
            "yil": {a: [len(v), round(v.kazanc.mean(), 1), egim(v.u_dun.values, v.kazanc.values), egim(v.u_bugun.values, v.kazanc.values)] for a, v in x.groupby(x.gun.str[:4])}}


def main():
    is_ = sys.argv[1] if len(sys.argv) > 1 else ""
    if is_ == "hazirlik":
        T = tablo(); print(T.groupby("an")[["u_dun", "u_bugun", "u_dk"]].count(), "\n", T[["u_dun", "u_bugun", "u_dk"]].corr().round(2)); return
    if is_ != "kos":
        print(__doc__); return
    c = NOT / "sonuc_D5.json"
    if "ON_KAYIT_D5.md" not in MUHUR.read_text(encoding="utf-8"):
        sys.exit("mühür yok: önce onkayit.py muhurle")
    if c.exists():
        sys.exit("tek koşu hakkı kullanıldı: " + str(c))
    T = sonuc_ekle(tablo()); S = {s: olc(T, s) for s in ("dun", "bugun", "dk")}
    S["hukum"], S["otopsi"], S["taban"] = hukum(S["dun"], S["bugun"]), otopsi(T), round(float(T.kazanc.mean()), 1)
    c.write_text(json.dumps(S, ensure_ascii=False, indent=1, default=float), encoding="utf-8"); T.round(4).to_csv(NOT / "olaylar_D5.csv", index=False)
    print(json.dumps(S, ensure_ascii=False, indent=1, default=float))


if __name__ == "__main__":
    main()
