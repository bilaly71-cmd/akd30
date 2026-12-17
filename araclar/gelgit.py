"""B09 BIST30 akış gelgiti + banka sepeti (B08'in tek anlamlı parçası): gün sonu seri ve eşik. YALNIZ BAĞLAM.

17.12.2026 (uygulama_O32/b08_b09). Sinyal ya da süzgeç değildir: endeks yönü ailesi RED (C-AKD30-ENDEKS-YON, 19.11).
Ön yüz eşi: PORTAL/public/akd30-gelgit.js (aynı formül; 16.12'de iki kaynak −0,427 ile birebir).

  gelgit_D = Σ_h (ilk 5 alıcı TL − ilk 5 satıcı |TL|) / Σ_h hacim × 100        (BIST30, % işlem)
  banka_D  = aynı formül, AKBNK GARAN ISCTR VAKBN YKBNK
  esik     = |gelgit| dağılımının alt üçte biri (gürültü bandı; getiri okunmaz)

Kullanım (yazmaz, yalnız basar):
  python gelgit.py            → son gün + eşik + seri özeti (JSON)
  python gelgit.py --seri     → tüm gün serisi
Canlı zincire bağlı değil (akd30_canli import etmez); bağlama planı _notlar/akd30/uygulama_O32/b08_b09/NOT.md.
"""
from __future__ import annotations

import argparse
import json
import os
import re
from pathlib import Path

KOK = Path(os.environ.get("TAKAS_KOK", "C:/dev/takas-analiz")) / "data/raw/akd30_pano/gunluk"
BANKA = ("AKBNK", "GARAN", "ISCTR", "VAKBN", "YKBNK")
HARIC = frozenset({"2026-11-17"})
ESIK_VARSAYILAN = 0.44   # 31 gün (02.11-16.12, 17.11 hariç) alt üçte bir
MIN_HISSE = 20
MIN_BANKA = 4


def ilk5_net(alicilar, saticilar) -> float | None:
    """İlk 5 alıcı TL toplamı − ilk 5 satıcı |TL| toplamı (satıcı işaretinden bağımsız). Liste yoksa None."""
    a = [abs(float(x.get("tl") or 0)) for x in (alicilar or [])[:5]]
    s = [abs(float(x.get("tl") or 0)) for x in (saticilar or [])[:5]]
    return (sum(a) - sum(s)) if (a or s) else None


def gun_gelgit(gun: dict) -> dict:
    """gunluk/<D>.json gövdesinden {pct, banka, n, banka_n, xu}. Eksik hisse atlanır; az veride pct/banka None."""
    top = [0.0, 0.0, 0]; bnk = [0.0, 0.0, 0]
    for h in gun.get("hisseler") or []:
        net, hac = ilk5_net(h.get("alicilar"), h.get("saticilar")), float(h.get("hacim") or 0)
        if net is None or hac <= 0:
            continue
        top[0] += net; top[1] += hac; top[2] += 1
        if h.get("kod") in BANKA:
            bnk[0] += net; bnk[1] += hac; bnk[2] += 1
    yz = lambda x: x[0] / x[1] * 100 if x[1] > 0 else None  # noqa: E731
    xu = ((gun.get("piyasa") or {}).get("xu030") or {}).get("deg")
    return {"pct": yz(top) if top[2] >= MIN_HISSE else None, "n": top[2],
            "banka": yz(bnk) if bnk[2] >= MIN_BANKA else None, "banka_n": bnk[2], "xu": xu}


def durum(pct, xu, esik: float = ESIK_VARSAYILAN) -> str | None:
    if pct is None:
        return None
    if abs(pct) < esik:
        return "zayif"
    if not xu:
        return "xu-yok"
    return "uyum" if (pct > 0) == (xu > 0) else "ayrisma"


def esik(degerler, pay: float = 1 / 3) -> float | None:
    """|değer| dağılımının alt `pay` dilimi (sıralı listede int(n·pay). eleman). 10 günden azsa None."""
    a = sorted(abs(x) for x in degerler if x is not None)
    return round(a[int(len(a) * pay)], 3) if len(a) >= 10 else None


def seri(kok: Path = KOK, haric=HARIC) -> list[dict]:
    out = []
    for p in sorted(kok.glob("*.json")):
        d = p.stem
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", d) or d in haric:
            continue
        g = gun_gelgit(json.loads(p.read_text(encoding="utf-8")))
        if g["pct"] is not None:
            out.append({"gun": d, **{k: (round(v, 3) if isinstance(v, float) else v) for k, v in g.items()}})
    return out


def ozet(kok: Path = KOK) -> dict:
    s = seri(kok)
    e = esik([x["pct"] for x in s]) or ESIK_VARSAYILAN
    son = s[-1] if s else None
    return {"esik": e, "n_gun": len(s), "ilk": s[0]["gun"] if s else None,
            "son": ({**son, "durum": durum(son["pct"], son["xu"], e)} if son else None)}


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--seri", action="store_true")
    a = ap.parse_args()
    print(json.dumps(seri() if a.seri else ozet(), ensure_ascii=False, indent=1))
