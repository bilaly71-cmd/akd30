"""v2+v4 gün içi girişleri: CANLI kayıt ile REPLAY'i aynı ölçüyle yan yana koyar (D15 göze takılan, 17.12.2026).

SALT OKUR. Hiçbir dosya yazmaz (DEFTER_GECMIS'e de: canlı satırlar bellekte kurulur).
  REPLAY = _tmp/d15_blok.json (olcu_d15_hukum.blok_ham: gunici_ogren.gun_sim, 5 dk adım, gün sonu verisi)
  CANLI  = veri/gunici_kayit.jsonl (canlı döngünün yazdığı giriş anı + fiyat) → çıkış iki yolla:
           (a) onbellek: veri/gunici_defter_gecmis.json'daki satır (Bilal'in defterde gördüğü)
           (b) yeniden: aynı girişe BUGÜNKÜ kodla firsat_gunici.defter_gun (replay ile aynı çıkış kodu → kod kayması ayrılır)
Ölçü D15 ile birebir: olcu_d15_hukum.blok_olaylari + kart (XU030 fazlası, 1 adım kayma, gün portföyü tG, HARIC gün/pencere).

Kullanım: python araclar/olcu_v2v4_canli.py [--json] [--yeniden-atla]
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import firsat_dakika as fd  # noqa: E402
import firsat_gunici as fg  # noqa: E402
import karne_olcu as KO  # noqa: E402
import olcu_d15_hukum as D15  # noqa: E402

OOS = D15.MUHUR["blok"]   # 12.11: replay'in OOS başlangıcı
ESLE_DK = 5               # replay 5 dk adımda bakar, canlı her dakika: aynı girişin canlıda en çok 4 dk erken yazılması beklenir


def _ham(rows: list[dict], kaynak: str) -> list[dict]:
    """Defter satırı → blok_ham biçimi (yalnız kapananlar)."""
    out = []
    for r in rows:
        if r.get("durum") != "kapandi":
            continue
        out.append({"gun": r["gun"], "t": fd.dk(r["saat"]), "h": r["h"], "f": r.get("giris"), "bp": float(r["getiri_bp"]),
                    "tur": r.get("tur"), "cikis_saat": r.get("cikis_saat"), "blok_oran": 0.0, "blok": False,
                    "yon": r.get("yon", 1), "no": r.get("no", 1), "kaynak": kaynak})
    return out


def canli_ham(yeniden: bool) -> tuple[list[dict], list[dict], dict]:
    kural = json.loads(fg.KURAL.read_text(encoding="utf-8"))
    kayit = [json.loads(s) for s in fg.KAYIT.read_text(encoding="utf-8").splitlines() if s.strip()]
    kayit = [r for r in kayit if r["gun"] > kural.get("dondurma", "") and r["gun"] >= OOS]
    gecmis = json.loads(fg.DEFTER_GECMIS.read_text(encoding="utf-8")) if fg.DEFTER_GECMIS.exists() else {}
    onb, yen, say = [], [], {"kayit": len(kayit), "gun": len({r["gun"] for r in kayit}), "yuklenemeyen": []}
    for g in sorted({r["gun"] for r in kayit}):
        TD = None
        if g in gecmis:
            onb += _ham(gecmis[g], "onbellek")
        if yeniden or g not in gecmis:
            try:
                TD = fd.gun_yukle(g)
            except OSError:
                say["yuklenemeyen"].append(g)
                continue
            rows = fg.defter_gun(g, TD[0], TD[1], kural, kayit, gun_bitti=True)
            if g not in gecmis:
                onb += _ham(rows, "hesap")
            yen += _ham(rows, "yeniden")
            print("canlı", g, len(rows), file=sys.stderr, flush=True)
    return onb, yen, say


def esle(rep: list[dict], can: list[dict]) -> dict:
    """(gün, hisse) içinde en yakın t; |Δt| ≤ ESLE_DK eşleşir. Döner: çiftler + iki tarafın eşleşmeyenleri (olay sözlükleri)."""
    by: dict = {}
    for o in can:
        by.setdefault((o["gun"], o["hs"]), []).append(o)
    kul, cift, yalniz_rep = set(), [], []
    for o in sorted(rep, key=lambda x: (x["gun"], x["m"])):
        aday = [c for c in by.get((o["gun"], o["hs"]), []) if id(c) not in kul and abs(c["m"] - o["m"]) <= ESLE_DK]
        if aday:
            c = min(aday, key=lambda c: abs(c["m"] - o["m"]))
            kul.add(id(c)); cift.append((o, c))
        else:
            yalniz_rep.append(o)
    return {"cift": cift, "yalniz_rep": yalniz_rep, "yalniz_can": [c for c in can if id(c) not in kul]}


def _gun_fark(a: list[dict], b: list[dict]) -> dict:
    """Gün portföyü (kayma-net) canlı − replay, ortak günlerde."""
    ga, gb = KO.gun_portfoyu(a, "kn"), KO.gun_portfoyu(b, "kn")
    ort = sorted(set(ga) & set(gb))
    x = [ga[g] - gb[g] for g in ort]
    return {"gun": len(ort), "fark_kn": float(np.mean(x)) if x else None, "t": KO.t_ort(x), "arti_gun": int(sum(v > 0 for v in x))}


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    S, sab = KO.sozlesme(), KO.kitap_sabitleri()
    rep = D15.blok_olaylari(S, sab, D15.blok_ham(False))
    rep = [o for o in rep if o["gun"] >= OOS]
    onb_h, yen_h, say = canli_ham("--yeniden-atla" not in argv)
    onb = D15.blok_olaylari(S, sab, onb_h)
    yen = D15.blok_olaylari(S, sab, yen_h) if yen_h else []
    for kume in (rep, onb, yen):   # kn alanı kart() içinde KO.olcu ile yazılır
        D15.kart(kume, S)
    rg = {o["gun"] for o in rep}
    ortak = lambda L: [o for o in L if o["gun"] in rg]  # noqa: E731
    R: dict = {"sayim": say, "replay_gun": [min(rg), max(rg), len(rg)] if rg else None}
    R["replay"] = D15.kart(rep, S)
    R["canli_onbellek_tumu"] = D15.kart(onb, S)
    R["canli_onbellek_ortak"] = D15.kart(ortak(onb), S)
    R["canli_onbellek_ortak"]["hukum"] = D15.hukum_islem(R["canli_onbellek_ortak"])
    R["canli_onbellek_tumu"]["hukum"] = D15.hukum_islem(R["canli_onbellek_tumu"])
    if yen:
        R["canli_yeniden_ortak"] = D15.kart(ortak(yen), S)
        R["gun_fark_onbellek_eksi_yeniden"] = _gun_fark(ortak(onb), ortak(yen))
    R["gun_fark_canli_eksi_replay"] = _gun_fark(ortak(onb), rep)
    E = esle(rep, ortak(yen) if yen else ortak(onb))
    cf = [c["kn"] - o["kn"] for o, c in E["cift"]]
    R["esleme"] = {"cift": len(E["cift"]), "ayni_dk": sum(o["m"] == c["m"] for o, c in E["cift"]),
                   "dt_ort": float(np.mean([c["m"] - o["m"] for o, c in E["cift"]])) if cf else None,
                   "cift_kn_fark_ort": float(np.mean(cf)) if cf else None,
                   "cift_kn_fark_medyan": float(np.median(cf)) if cf else None,
                   "cift_replay": D15.kart([o for o, _ in E["cift"]], S), "cift_canli": D15.kart([c for _, c in E["cift"]], S),
                   "yalniz_replay": D15.kart(E["yalniz_rep"], S), "yalniz_canli": D15.kart(E["yalniz_can"], S)}
    # günlük sayım: canlı kaç giriş, replay kaç giriş
    gs = {}
    for o in rep:
        gs.setdefault(o["gun"], [0, 0])[0] += 1
    for o in ortak(onb):
        gs.setdefault(o["gun"], [0, 0])[1] += 1
    R["gunluk_n_replay_canli"] = gs
    # çıkış türü dağılımı
    for ad, L in (("replay", rep), ("canli", ortak(yen) if yen else ortak(onb))):
        tur: dict = {}
        for o in L:
            tur.setdefault(o.get("tur") or "?", []).append(o["kn"])
        R[f"tur_{ad}"] = {k: [len(v), round(float(np.mean(v)), 1)] for k, v in sorted(tur.items())}
    print(json.dumps(D15._yuvar(R), ensure_ascii=False, indent=None if "--json" in argv else 1, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
