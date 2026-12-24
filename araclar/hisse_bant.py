"""Hisse bandı: BIST30 hissesi bugün açılıştan ±%1/2/3'e değer mi? (22.12.2026, C-AKD30-BANT-2212). YÖN SÖYLEMEZ; hedef/stop gerçekçi mi diye bakılır.
Model donmuş (veri/hisse_bant_model.json, öğrenme ≤ 30.06.2026). Günlük mum: veri/b06_mum.json + sonrası fiyat_1dk.json `ohl`. Canlı zincire bağlı değil, ağ yok.
Kullanım: python hisse_bant.py [--gun G]   |   --karne [--bas G]   |   --dondur (yalnız model dosyası yokken)"""
import argparse
import datetime as dt
import json
from pathlib import Path

import numpy as np

import hak_orani as hak
import olcu_bant as B

MODEL = B.KOK / "veri/hisse_bant_model.json"
CIK = B.KOK / "veri/hisse_bant.json"
ANLIK = Path("C:/dev/takas-analiz/data/raw/anlik")
ESIK = (1, 2, 3)


def gun_mumu(g, hs):
    """fiyat_1dk ohl → [hisse+XU030, OHLC]; `ohl` yoksa None. Gün bitmediyse YDK şimdiye kadarkidir."""
    try:
        j = json.loads((ANLIK / g / "fiyat_1dk.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not j.get("ohl"):
        return None
    A = np.full((len(hs) + 1, 4), np.nan)
    for i, h in enumerate(hs + ["XU030"]):
        o, f = j["ohl"].get(h), j["f"].get(h)
        if o and f:
            k = sorted(o); v = np.array([o[x] for x in k], float); A[i] = v[0, 0], np.nanmax(v[:, 1]), np.nanmin(v[:, 2]), f[max(f)]
    return A


def veri(son=None):
    """Hepsi son günün ölçeğinde (24.12): dakika dosyaları ham olduğundan temettü günü sahte boşluk bandı şişiriyor, bölünmede hisse
    hak günü ve ertesi gün düşüyordu. Model aynı; yalnız girdi düzeltilir."""
    gl, hs, L = B.gunluk(); gl = list(gl); n0 = len(gl)
    for p in sorted(ANLIK.iterdir()):
        if len(p.name) == 10 and p.name > gl[-1] and (son is None or p.name <= son) and dt.date.fromisoformat(p.name).weekday() < 5:
            a = gun_mumu(p.name, hs)
            if a is not None:
                L = np.concatenate([L, np.log(a)[None]]); gl.append(p.name)
    for i, h in enumerate(hs if len(gl) > n0 else ()):
        k = [hak.kaynak_kat(h, gl[n0 - 1], gl[-1], float(np.exp(L[n0 - 1, i, 3])))] * n0 + [hak.fiyat_kat(h, g, gl[-1]) for g in gl[n0:]]
        if any(x != 1 for x in k):
            L[:, i] += np.log(k)[:, None]
    return np.array(gl), hs, L


def dondur():
    if MODEL.exists():
        raise SystemExit("model zaten donmuş; değiştirilmez")
    gl, hs, L = B.gunluk(); n = len(hs); R, X, s0, _, up, dn = B.ozellik(L); G = np.repeat(gl[:, None], n, 1)
    og = np.isfinite(X).all(2) & np.isfinite(R[:, :n]) & np.isfinite(s0[:, :n]) & (G < B.KES)
    b = np.linalg.lstsq(X[og], np.log(R[:, :n][og]), rcond=None)[0]; s = np.exp(X[og] @ b); q = np.linspace(0, 1, 1001)
    MODEL.write_text(json.dumps({"ogrenme": [min(G[og].tolist()), max(G[og].tolist()), int(og.sum())], "b": b.tolist(), "up": np.quantile(up[:, :n][og] / s, q).round(5).tolist(),
                                 "dn": np.quantile(dn[:, :n][og] / s, q).round(5).tolist()}), encoding="utf-8")


def ihtimal(X, M):
    """[..., yön(yukarı/aşağı), eşik] dokunma ihtimali ve ölçek."""
    s = np.exp(X @ np.array(M["b"])); q = np.linspace(0, 1, 1001)
    e = np.stack([np.log1p(np.array(ESIK) / 100), -np.log1p(-np.array(ESIK) / 100)])
    p = np.stack([1 - np.interp(e[i] / s[..., None], np.maximum.accumulate(M[k]), q) for i, k in enumerate(("up", "dn"))], -2)
    return np.where(np.isfinite(s)[..., None, None], p, np.nan), s


def bugun(g):
    M = json.loads(MODEL.read_text(encoding="utf-8")); gl, hs, L = veri(g)
    if gl[-1] != g:
        raise ValueError(f"{g} için açılış yok (son gün {gl[-1]})")
    _, X, *_ = B.ozellik(L); p, _ = ihtimal(X[-1], M); o = np.exp(L[-1, :-1])
    return {"gun": g, "yon": "söylemez", "hisse": {h: {"acilis": round(float(o[i, 0]), 2), "yukari": (p[i, 0] * 100).round().astype(int).tolist(), "asagi": (p[i, 1] * 100).round().astype(int).tolist(),
            "simdi": [round(float((o[i, 1] / o[i, 0] - 1) * 100), 2), round(float((o[i, 2] / o[i, 0] - 1) * 100), 2)]} for i, h in enumerate(hs) if np.isfinite(p[i]).all()}}


def site(g):
    """Site gövdesi `bant` (~1,5 KB): {gun, h:{KOD:[açılış, [+1,+2,+3 %], [-1,-2,-3 %]]}}. Açılış yoksa ValueError."""
    return {"gun": g, "h": {h: [v["acilis"], v["yukari"], v["asagi"]] for h, v in bugun(g)["hisse"].items()}}


def karne(bas, son=None):
    """Bitmiş günlerde söylenen ↔ olan. Taban = herkese aynı sabit (öğrenme dönemi sıklığı)."""
    M = json.loads(MODEL.read_text(encoding="utf-8")); gl, hs, L = veri(son); n = len(hs); R, X, _, _, up, dn = B.ozellik(L); G = np.repeat(gl[:, None], n, 1)
    m = np.isfinite(X).all(2) & np.isfinite(R[:, :n]); p, s = ihtimal(X, M)
    e = np.stack([np.log1p(np.array(ESIK) / 100), -np.log1p(-np.array(ESIK) / 100)]); y = np.stack([up[:, :n], dn[:, :n]], -1)[..., None] >= e - 1e-9
    og, k = m & (G < B.KES), m & (G >= bas); tb = y[og].mean(0); bm, bt = ((p - y) ** 2).mean((2, 3))[k], ((tb - y) ** 2).mean((2, 3))[k]
    gg = G[k]; gunler = np.unique(gg); pk, yk = p[k], y[k]; r = {"gun": len(gunler), "n": int(k.sum()), "soylenen": pk.mean(0).round(3).tolist(), "olan": yk.mean(0).round(3).tolist(),
         "brier": [round(float(bm.mean()), 4), round(float(bt.mean()), 4)], "onluk": B.sinif_puan(pk.ravel(), yk.ravel())}
    if len(gunler) > 2:
        r["fark_t"] = [round(v, 4) for v in B.tgun(bt - bm, gg)]
    # ayırma gücü: aynı gün içinde ölçeği en geniş ve en dar 6 hisse gerçekten ayrışıyor mu
    a = []
    for g in gunler:
        t = np.flatnonzero(gl == g)[0]; j = np.flatnonzero(m[t]); j = j[np.argsort(s[t, j])]
        if len(j) >= 20:
            a.append([y[t, j[-6:]].mean((0, 1)), y[t, j[:6]].mean((0, 1)), p[t, j[-6:]].mean((0, 1)), p[t, j[:6]].mean((0, 1))])
    a = np.array(a, float); r["genis6_dar6"] = {"olan": a[:, :2].mean(0).round(3).tolist(), "soylenen": a[:, 2:].mean(0).round(3).tolist(), "gun_orani_%2": round(float((a[:, 0, 1] > a[:, 1, 1]).mean()), 2)}
    gf = np.array([yk[gg == g, :, 0].mean() - pk[gg == g, :, 0].mean() for g in gunler]); r["gun_sapma_%1"] = {"sd": round(float(gf.std()), 3), "en_dusuk": round(float(gf.min()), 2), "en_yuksek": round(float(gf.max()), 2)}
    return r


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--gun", default=str(dt.date.today())); ap.add_argument("--karne", action="store_true")
    ap.add_argument("--bas", default="2026-12-23"); ap.add_argument("--son"); ap.add_argument("--dondur", action="store_true"); a = ap.parse_args()
    if a.dondur:
        dondur()
    elif a.karne:
        print(json.dumps(karne(a.bas, a.son), ensure_ascii=False))
    else:
        d = bugun(a.gun); CIK.write_text(json.dumps(d, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        print("Açılıştan sonra değme ihtimali %, YÖN SÖYLEMEZ\nHISSE  açılış   +1 +2 +3 | −1 −2 −3 | bugün gördüğü")
        for h, v in sorted(d["hisse"].items(), key=lambda x: -x[1]["yukari"][1]):
            print(f"{h:6}{v['acilis']:8}   " + " ".join(f"{x:2}" for x in v["yukari"]) + " | " + " ".join(f"{x:2}" for x in v["asagi"]) + f" | {v['simdi'][0]:+.1f} / {v['simdi'][1]:+.1f}")
