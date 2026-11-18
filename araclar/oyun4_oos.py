"""oyun4_oos.py: OYUN-SIM-0711 ön kayıtlı kuralların AKD'li GÜN-DIŞI ara okuması (18.11.2026, LLM'siz).
oyun3_sim.py / oyun3_analiz.py DEĞİŞMEZ: import edilir, yalnız modül sabitleri yamalanır (S.TV, S.ONB, S.B30, O.ONB, B.yukle_yogun).
Sim günleri (simülatörün hiç görmediği AKD'li günler): 09, 10, 11, 12, 13, 16, 17.11. 18.11 (seans sürüyor) ASLA sime ve önbelleğe girmez.
AKD: bt1511 gün önbelleği (veri/_onbellek/bt1511/<GUN>.pkl; YALNIZ okunur, buraya yazılmaz). 16-17.11 dosyası yoksa gun_oku() ile bellekte.
     Akış z'leri (genişleyen std, <=t) için D = 02.11-17.11 (12 gün) kurulur → önceki günler yalnız geçmiş olarak kullanılır (nedensel);
     ön kayıttaki "yeni AKD günü geldikçe oyun2 önbelleği yeniden kurulur" ile aynı. Sim yalnız OOS günlerinde koşar.
TV: oyun3_tv.py mantığı (tamotor.tv._cek, TV_ADJ=splits) → veri/oyun4_tv/ (eski veri/oyun3_tv dokunulmaz).
Rastgele kontrol: oyun3_analiz.rastgele_ekle + ozet (aynı). Birleşik 12 gün = eski IS (oyun3_tv/oyun3_df.pkl + oyun3_rnd.npy) + bu OOS.
Kullanım: python oyun4_oos.py tv | akd | sim | ozet"""
from __future__ import annotations
import os, sys, pickle, time
from pathlib import Path

if __name__ == "__main__" and sys.argv[1:2] == ["tv"]:  # TV çekimi teknik analiz venv'inde (websocket orada; pandas yok)
    os.environ["TV_ADJ"] = "splits"
    sys.path.insert(0, "C:/dev/teknik analiz")
    from tamotor import tv
    tv.RES["1m"] = "1"
    _TV4 = Path("C:/dev/akd30/veri/oyun4_tv"); _TV4.mkdir(parents=True, exist_ok=True)
    for s in ["AEFES", "AKBNK", "ASELS", "ASTOR", "BIMAS", "EKGYO", "ENKAI", "EREGL", "FROTO", "GARAN", "GUBRF", "ISCTR", "KCHOL", "KRDMD",
              "MGROS", "PETKM", "PGSUS", "SAHOL", "SASA", "SISE", "TAVHL", "TCELL", "THYAO", "TOASO", "TRALT", "TRMET", "TTKOM", "TUPRS",
              "VAKBN", "YKBNK", "XU030"]:
        for tf, n in [("1m", 5000), ("5m", 5000), ("60m", 2500)]:
            p = _TV4 / f"{s}_{tf}.pkl"
            if p.exists(): continue
            for dene in range(3):
                try:
                    d = tv._cek(f"BIST:{s}", tf, "2y", 60, n); p.write_bytes(pickle.dumps(d)); break
                except Exception as e:
                    print(s, tf, "hata", e); time.sleep(2)
        print(s, "ok", flush=True)
    d = pickle.loads((_TV4 / "XU030_1m.pkl").read_bytes())
    g = sorted({time.strftime("%Y-%m-%d", time.gmtime(t + 10800)) for t in d["t"]})
    print("XU030 1m günler:", g[0], "->", g[-1], len(g), "gün; 09.11 var:", "2026-11-09" in g)
    sys.exit()

import numpy as np, pandas as pd
sys.path.insert(0, str(Path(__file__).resolve().parent))
import oyun3_sim as S
import oyun3_analiz as A
import oyun2_ortak as O
import bt1511_dakika_veri as BT

VERI = Path("C:/dev/akd30/veri")
TV4 = VERI / "oyun4_tv"
OOS = ["2026-11-09", "2026-11-10", "2026-11-11", "2026-11-12", "2026-11-13", "2026-11-16", "2026-11-17"]
IS = ["2026-11-02", "2026-11-03", "2026-11-04", "2026-11-05", "2026-11-06"]
YASAK = "2026-11-18"
F_DF, F_RND = TV4 / "oyun4_oos_df.pkl", TV4 / "oyun4_oos_rnd.npy"
SYM = ["AEFES", "AKBNK", "ASELS", "ASTOR", "BIMAS", "EKGYO", "ENKAI", "EREGL", "FROTO", "GARAN", "GUBRF", "ISCTR", "KCHOL", "KRDMD", "MGROS",
       "PETKM", "PGSUS", "SAHOL", "SASA", "SISE", "TAVHL", "TCELL", "THYAO", "TOASO", "TRALT", "TRMET", "TTKOM", "TUPRS", "VAKBN", "YKBNK", "XU030"]

# --- yamalar (oyun3_sim / oyun2_ortak kodu değişmez) ---
S.TV = TV4
S.ONB = TV4 / "oyun4_hazir.pkl"
S.B30 = sorted({p.name.split("_")[0] for p in TV4.glob("*_1m.pkl")} - {"XU030"})
O.ONB = VERI / "oyun4_onbellek.pkl"


def sds_kur():
    """bt1511 gün önbelleklerinden oyun2_ortak.kur()'un beklediği sds (BIST30, 1 dk adım). 18.11 asla."""
    import bofa_sinyal_backtest as B
    from bofa_davranis import BIST30
    sds, kaynak = [], {}
    for g in IS + OOS:
        assert g != YASAK
        p = BT.ONB / f"{g}.pkl"
        if p.exists(): rows = pickle.loads(p.read_bytes()); kaynak[g] = "önbellek"
        else: rows = BT.gun_oku(g); kaynak[g] = "bellekte gun_oku"
        for r in rows:
            if r["hs"] in BIST30 and r["step"] == 1:
                sds.append({k: r[k] for k in ("hs", "gun", "kur", "L", "H", "P", "X")})
    print("AKD kaynak:", kaynak, "| hisse-gün", len(sds), flush=True)
    B.yukle_yogun = lambda: {"sds": sds}
    O.B.yukle_yogun = B.yukle_yogun
    return sds


def akd():
    if O.ONB.exists(): D = O.kur()
    else: sds_kur(); D = O.kur()
    from collections import Counter
    print("D günler:", D["gunler"], "| K14:", D["K14"], "| gün başı hisse:", dict(Counter(D["gun"])))
    return D


def kos():
    D = akd()
    assert "FNY" in D["K14"], "FNY K14'te yok"
    _kur = O.kur
    S.O.kur = lambda: {**_kur(), "gunler": OOS}  # sim yalnız OOS günleri; z geçmişi tüm D
    S.hazirla()
    df = pd.DataFrame(S.simule())
    df = S.tek_pozisyon(df).reset_index(drop=True)
    rnd = A.rastgele_ekle(df, S.hazirla())
    df.to_pickle(F_DF); np.save(F_RND, rnd)
    return df, rnd


def satir(ad, d, rnd):
    o = A.ozet(d, rnd)
    if o["n"] == 0: return f"| {ad} | 0 | | | | |"
    gs = d.gun.nunique()
    return f"| {ad} | {o['n']} | %{o['isabet']} | {o['ortR']:+.2f} | {o['z']:+.2f} | {o['gun_pos']}/{gs} |"


def secimler(d):
    k = d[~d.kapi]
    Ly, Sy = (k.yon == 1), (k.yon == -1)
    a_y = k[(k.tetik == "a") & (k.hedef == "yapi")]
    uL = a_y[(a_y.yon == 1) & (a_y.gunR <= -0.5)]
    return [
        ("H-SIM1 Kart A: Z3 short e 1R kapı", k[(k.bolge == "Z3") & Sy & (k.tetik == "e") & (k.hedef == "1R")]),
        ("· Z3 short e yapı kapı", k[(k.bolge == "Z3") & Sy & (k.tetik == "e") & (k.hedef == "yapi")]),
        ("· Z3 short b 1R kapı", k[(k.bolge == "Z3") & Sy & (k.tetik == "b") & (k.hedef == "1R")]),
        ("· Z3 short d 1R kapı", k[(k.bolge == "Z3") & Sy & (k.tetik == "d") & (k.hedef == "1R")]),
        ("· Z3 short b yapı kapı", k[(k.bolge == "Z3") & Sy & (k.tetik == "b") & (k.hedef == "yapi")]),
        ("· Z3 short d yapı kapı", k[(k.bolge == "Z3") & Sy & (k.tetik == "d") & (k.hedef == "yapi")]),
        ("· Z3 short a 1R kapı (robotsuz)", k[(k.bolge == "Z3") & Sy & (k.tetik == "a") & (k.hedef == "1R")]),
        ("· Z3 short e 1R kapısız", d[(d.bolge == "Z3") & (d.yon == -1) & (d.tetik == "e") & (d.hedef == "1R")]),
        ("H-SIM2 Kart B: U long a yapı kapı", uL),
        ("· Kart B yalnız Z6", uL[uL.bolge == "Z6"]),
        ("· Kart B Z5 hariç", uL[uL.bolge != "Z5"]),
        ("H-SIM3 U+G short a yapı kapı", a_y[(a_y.yon == -1) & (a_y.gunR <= -0.5) & (a_y.zB <= -1)]),
        ("H-SIM4 long b yapı kapı (BofA)", k[Ly & (k.tetik == "b") & (k.hedef == "yapi")]),
        ("H-SIM4 long a yapı kapı (robotsuz)", a_y[a_y.yon == 1]),
        ("Taban: tüm long a yapı kapı", a_y[a_y.yon == 1]),
        ("Taban: tüm short a yapı kapı", a_y[a_y.yon == -1]),
        ("Taban: tüm long e yapı kapı", k[Ly & (k.tetik == "e") & (k.hedef == "yapi")]),
        ("Taban: tüm short e yapı kapı", k[Sy & (k.tetik == "e") & (k.hedef == "yapi")]),
    ]


def tablo(df, rnd, baslik):
    print(f"\n### {baslik} (n_tüm={len(df)}, günler {df.gun.nunique()})\n")
    print("| Satır | n | isabet | ortR | z (rastgele) | gün+ |\n|---|---|---|---|---|---|")
    for ad, d in secimler(df): print(satir(ad, d, rnd))
    sec = dict(secimler(df))
    b, a = sec["H-SIM4 long b yapı kapı (BofA)"], sec["H-SIM4 long a yapı kapı (robotsuz)"]
    if len(b) and len(a): print(f"\nH-SIM4 fark (b − a) ortR: {b.R.mean() - a.R.mean():+.3f}")
    print("\nH-SIM4 bölge kırılımı (long yapı kapı, b ortR / a ortR):")
    for z in S.BOLGE:
        bb, aa = b[b.bolge == z], a[a.bolge == z]
        print(f"  {z}: b n{len(bb)} {bb.R.mean() if len(bb) else float('nan'):+.2f} | a n{len(aa)} {aa.R.mean() if len(aa) else float('nan'):+.2f}")


def gunluk(df, rnd):
    X = S.hazirla()["XU030"]["m1"]
    ad = ["H-SIM1 Kart A: Z3 short e 1R kapı", "H-SIM2 Kart B: U long a yapı kapı", "H-SIM3 U+G short a yapı kapı",
          "Taban: tüm long a yapı kapı", "Taban: tüm short a yapı kapı"]
    print("\n### Gün gün (n / ortR / z)\n\n| Gün | XU030 aç→kap | Kart A | Kart B | U+G short | tüm long | tüm short |\n|---|---|---|---|---|---|---|")
    sec = dict(secimler(df))
    for g in OOS:
        xo, xh, xl, xc, _ = X[g]
        ac = xo[595] if np.isfinite(xo[595]) else xo[600]; kp = xc[np.isfinite(xc)][-1]
        par = []
        for a_ in ad:
            dd = sec[a_][sec[a_].gun == g]; o = A.ozet(dd, rnd)
            par.append(f"{o['n']} / {o['ortR']:+.2f} / {o['z']:+.1f}" if o["n"] else "0")
        print(f"| {g[8:]}.11 | {(kp/ac-1)*100:+.2f}% | " + " | ".join(par) + " |")


if __name__ == "__main__":
    k = sys.argv[1] if len(sys.argv) > 1 else "ozet"
    if k == "akd": akd(); sys.exit()
    if k == "sim": df, rnd = kos()
    else: df, rnd = pd.read_pickle(F_DF), np.load(F_RND)
    print("sim günleri:", sorted(df.gun.unique()))
    tablo(df, rnd, "OOS 09-17.11 (7 gün, AKD'li)")
    gunluk(df, rnd)
    dI = pd.read_pickle(VERI / "oyun3_tv" / "oyun3_df.pkl"); rI = np.load(VERI / "oyun3_tv" / "oyun3_rnd.npy")
    tablo(dI, rI, "IS 02-06.11 (kalibrasyon, eski koşu)")
    dB = pd.concat([dI, df], ignore_index=True); rB = np.vstack([rI, rnd])
    tablo(dB, rB, "Birleşik 02-17.11 (12 gün)")
