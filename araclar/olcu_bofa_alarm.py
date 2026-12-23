"""Ekranda görünen BofA hisse alarmlarının dakika yolu (22.12.2026): alarm çalmadan ÖNCE ne kadarı bitmiş, sonra ne kalmış?
Kaynak: raw/akd30_karne/<gün>.json (ekranda görünen nüfus) + dakika paneli. Göreli = hisse − BIST30 ortalaması, alarm yönünde, bp.
Komuta ekranındaki "BofA alarmı bağlamı" satırının ölçüsü. Kullanım: python olcu_bofa_alarm.py"""
import json

import numpy as np

import akd30_karne as K
import olcu_dakika15 as O
import panel_dakika as PD


def olaylar(d: dict) -> list[dict]:
    gi = {g: i for i, g in enumerate(d["gun"])}; hi = {h: i for i, h in enumerate(d["hs"])}; out = []; gor = set()
    for f in sorted(K.ARSIV.glob("20??-??-??.json")):
        j = json.loads(f.read_text(encoding="utf-8")); g = j.get("gun")
        for a in j.get("sonuclar") or []:
            y = {"yukari": 1, "asagi": -1}.get(a.get("yon")); m = K.dk(a["an"]); k = (g, a["hisse"], m, y)
            if g in gi and a.get("kurum") == "MLB" and a["hisse"] in hi and y and a.get("kyn", "durum") in K.KYN_GORUNEN and k not in gor and 625 <= m <= 1028:
                gor.add(k); out.append(dict(g=gi[g], h=hi[a["hisse"]], m=m - PD.M0, y=y, tip=a["tip"]))
    return out


def main() -> None:
    d = PD.oku(); b = np.where(d["b30"])[0]; P = d["P"].astype(float); ol = olaylar(d); W = []
    for o in ol:
        s = slice(o["m"] - 30, o["m"] + 62); A = P[o["g"]][:, s]; x = np.log(A / A[:, 30:31]); W.append(o["y"] * (x[o["h"]] - np.nanmean(x[b], 0)) * 1e4)
    W = np.array(W); g = np.array([o["g"] for o in ol]); tip = np.array([o["tip"] for o in ol]); gt = lambda v, k: O.t(np.array([np.nanmean(v[k & (g == q)]) for q in np.unique(g[k])]))
    print("tip | olay/gün | önceki 30 dk | önceki 15 | önceki 5 | 1 dk sonra girip +5 | +15 | +30 | +60 (gün t) | medyan +60 | artı %")
    for ad, k in [("HEPSİ", np.ones(len(ol), bool)), ("alım", np.array([o["y"] > 0 for o in ol])), ("satım", np.array([o["y"] < 0 for o in ol]))] + [(q, tip == q) for q in sorted(set(tip))]:
        w = W[k]; s = lambda h: w[:, 31 + h] - w[:, 31] if h < 60 else w[:, 91] - w[:, 31]
        print(f"{ad} | {k.sum()}/{len(set(g[k]))} | " + " | ".join(f"{-np.nanmean(w[:, 30 - q]):+.1f}" for q in (30, 15, 5)) + " | " + " | ".join(f"{np.nanmean(s(h)):+.1f}" for h in (5, 15, 30)) +
              f" | {np.nanmean(s(60)):+.1f} ({gt(W[:, 91] - W[:, 31], k):+.1f}) | {np.nanmedian(s(60)):+.1f} | %{100 * np.nanmean(s(60) > 0):.0f}")


if __name__ == "__main__":
    main()
