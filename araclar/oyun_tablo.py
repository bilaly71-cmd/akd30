"""oyun_tablo.py: oyun_ozet.json → rapor için kısa Markdown tablolar (stdout). LLM'siz."""
import json
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
O = json.loads(Path(r"C:/dev/akd30/veri/oyun_ozet.json").read_text(encoding="utf-8"))
HIS = ["KCHOL", "YKBNK", "EKGYO"]; KUR = ["bofa", "ykr", "grm", "iym"]
KAD = {"bofa": "BofA", "ykr": "YKR", "grm": "GRM", "iym": "IYM", "dort": "4'ü"}


def f(x, d=2):
    return "–" if x is None else f"{x:+.{d}f}"


print("## beta", {h: round(O["beta"][h], 2) for h in HIS})
print("## ölçek (1 robust birim = TL/dk)", {h: {k: round(v / 1e3) for k, v in O["olcek_tl"][h].items()} for h in HIS}, "bin TL")

print("\n## 1. SERİ: üst üste L dk net alış/satış → eşzaman ve +15 dk (yön hizalı, %), z = dairesel kaydırma")
for h in HIS:
    print(f"\n### {h} (hareket eşiği |15dk| ≥ %{O['seri'][h]['_esik_hareket15']:.2f})")
    print("| kurum | yön | L | n | seri içi % (z) | +5 | +15 (z) | isabet15 | +30 (z) | hareket% / taban |")
    print("|---|---|---|---|---|---|---|---|---|---|")
    for k in KUR + ["dort"]:
        for L_ in ["2", "3", "4", "5", "6", "8", "10"]:
            r = O["seri"][h][k].get(L_, {})
            for yon in ("al", "sat"):
                x = r.get(yon)
                if not x:
                    continue
                print(f"| {KAD[k]} | {yon} | {L_} | {x['n']} | {f(x['es'])} ({f(x['z_es'],1)}) | {f(x['f5'])} | {f(x['f15'])} ({f(x['z15'],1)}) | {x['isabet15']:.0f} | {f(x['f30'])} ({f(x['z30'],1)}) | {x['hareket15']:.0f}/{x['taban']:.0f} |")

print("\n## 2. HAREKET OLAY ÇALIŞMASI (kutu = fz toplamı; olay − kontrol, z)")
for h in HIS:
    hv = O["hareket"][h]
    print(f"\n### {h}: eşik yukarı %{hv['up']:.2f} aşağı %{hv['dn']:.2f}")
    for y in ("yukari", "asagi"):
        d = O["olay"][h].get(y)
        if not d:
            continue
        t = d["tab"]
        print(f"\n{y} n={d['n']} | fiyat-30/0 {f(t['fiyat-30/0']['olay'])} vs {f(t['fiyat-30/0']['kontrol'])} (z {f(t['fiyat-30/0']['z'],1)}) | fiyat-10/0 {f(t['fiyat-10/0']['olay'])} (z {f(t['fiyat-10/0']['z'],1)}) | hacim-5/0 z {f(t['hacim-5/0']['z'],1)} oran {t['hacim-5/0']['olay']/max(t['hacim-5/0']['kontrol'],1):.2f} | hacim+1/+15 oran {t['hacim+1/+15']['olay']/max(t['hacim+1/+15']['kontrol'],1):.2f}")
        print("| kurum | -60/-31 | -30/-16 | -15/-6 | -5/0 | +1/+15 | +16/+30 | aktif-15/0 | zikzak | agr-15/0 (k) | agr+1/+15 (k) | önce ters % (k) |")
        print("|---|---|---|---|---|---|---|---|---|---|---|---|")
        for k in KUR + ["dort"]:
            cells = []
            for b in ["-60/-31", "-30/-16", "-15/-6", "-5/0", "+1/+15", "+16/+30"]:
                x = t[f"{k}|{b}"]; cells.append(f"{f(x['olay'] - x['kontrol'],1)} ({f(x['z'],1)})" if x["olay"] is not None and x["kontrol"] is not None else "–")
            a = t[f"{k}|aktif-15/0"]; z = t[f"{k}|zikzak-15/0"]
            g1, g2 = t[f"{k}|agr-15/0"], t[f"{k}|agr+1/+15"]
            ters = f"{d['ters_once'][k]:.0f} ({d['ters_once_kontrol'][k]:.0f})" if k in d["ters_once"] else "–"
            print(f"| {KAD[k]} | " + " | ".join(cells) + f" | {a['olay']/max(a['kontrol'],1e-9):.2f}x ({f(a['z'],1)}) | {f(z['olay'] - z['kontrol'],1)} ({f(z['z'],1)}) | {f(g1['olay'])} ({f(g1['kontrol'])}) | {f(g2['olay'])} ({f(g2['kontrol'])}) | {ters} |")

print("\n## 3. LEAD-LAG")
for h in HIS:
    L = O["leadlag"][h]
    print(f"\n### {h}  eşzaman (karşı taraf):", {k: round(v, 3) for k, v in L["eszaman"].items()})
    for nm in ("1dk", "5dk"):
        print(f"  öncülük {nm}:", {k: f"{v['endeks']:+.3f} z{v['z']:+.1f}" for k, v in L[nm]["oncu"].items()})
        kf = L[nm]["kurum_fiyat"]
        print(f"  kurum→fiyat {nm} corr(akış t, getiri t+lag):")
        for k in KUR + ["dort"]:
            print("   ", KAD[k], " ".join(f"{l}:{v:+.3f}" for l, v in sorted(kf[k].items(), key=lambda z: int(z[0]))))
    print("  fiyat etkisi (bps / 1 robust birim, t):", {KAD[k]: f"{v['bps_birim']:+.2f} t{v['t']:+.1f}" for k, v in L["etki"].items()}, "R2", round(L["etki_r2"], 3), "n", L["etki_n"])

print("\n## 4. SEPET")
for k, d in O["sepet"].items():
    print(KAD[k], {a: (f"r{b['r']:+.3f} z{b['z']:+.1f}" if "r" in b else f"r0{b['r0']:+.3f} r+1{b['r1']:+.3f} r-1{b['rm1']:+.3f}") for a, b in d.items()})

print("\n## 5. DİNAMİK")
for h in HIS:
    print(f"\n### {h}")
    print("| gün | baş | ham % | arınmış % | hacim mn | BofA | YKR | GRM | IYM | kapanış seansı BofA/YKR/GRM/IYM | açılış BofA |")
    print("|---|---|---|---|---|---|---|---|---|---|---|")
    for g in O["dinamik"][h]["gunler"]:
        n = g["net_mn"]; kp = g["kapanis_mn"]; ac = g["acilis_mn"]
        print(f"| {g['gun'][5:]} | {g['bas']} | {f(g['getiri'])} | {f(g['ar_getiri'])} | {g['hacim_mn'] or 0:.0f} | {n['bofa']:+.0f} | {n['ykr']:+.0f} | {n['grm']:+.0f} | {n['iym']:+.0f} | {kp['bofa']:+.0f}/{kp['ykr']:+.0f}/{kp['grm']:+.0f}/{kp['iym']:+.0f} | {f(ac['bofa'],0) if ac['bofa'] is not None else '–'} |")
    print("saat aktifliği (1=ortalama):", {KAD[k]: {hr: round(v, 2) for hr, v in d.items()} for k, d in O["dinamik"][h]["saat"].items()})

print("\n## 6. İMZA KURALI")
I = O["imza"]
print("rastgele f15", I["rastgele_f15"], "sd", I["rastgele_sd"])
print("tam örneklem en iyi 12:")
for r in I["tam"]:
    print("  ", r)
print("gün-dışı seçimler:", I["secimler"])
print("OOS long:", I["oos_long"]); print("OOS short:", I["oos_short"])
