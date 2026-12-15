r"""C12 F5 tek tanım: kasa (01.09-02.12.2026) TEK bakış + İ20 (16.12.2026-13.01.2027) birleşik hakem.
Ön kayıt: C:\dev\_notlar\akd30\sinyal_0312\ON_KAYIT.md bölüm "C12" (15.12.2026, kasa açılmadan; mühür = git commit).

Tanım = canlı kural (akd30_sinyal.f5_aday + takip, sinyal_kural.json F5 SURUM 2):
  17:00'de XU030 açılış (10:00) -> 16:00 getirisi |r| >= 102,1 bp ise aynı yönde gir,
  giriş 17:00 (1H mum açılışı; canlıda 17:01 dakikası), stop 60 bp (17:00 mumunun ters ucu; canlı dakika
  kapanışıyla stoplar, mum ucu biraz daha sık stoplar), çıkış 18:00 (17:00 mumunun kapanışı = canlı X[1080];
  18:00-18:10 kapanış seansı DAHİL DEĞİL; sinyal_f5.py 'son' onu dahil ediyordu).
Birincil ölçü: kayma-net 3 bp (komisyon 0, Bilal kararı; VİOP F_XU030 kayma vekili). Brüt ve eski net 10 bp yan yana.
Dışlanan: 17.11.2026 (proje kararı). 03-14.12 replay günleri hiçbir pencerede yok (görüldü).
LLM yok. Koş: "C:\dev\teknik analiz\.venv\Scripts\python.exe" f5_kasa_c12.py --sayim | --kesif | --kasa | --i20
--kasa yalnız BİR kez hesaplar; çıktı dosyası varsa yeniden hesaplamaz, kayıtlı sonucu basar.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import math
import statistics as st
import sys
from pathlib import Path

AKD = Path(__file__).resolve().parents[1]
ONB = AKD / "veri" / "_onbellek" / "f5_xu030_60m.json"
CIKTI = AKD / "veri" / "f5_kasa_c12.json"
KAYIT = AKD / "veri" / "sinyal_kayit.jsonl"
ON_KAYIT = Path(r"C:\dev\_notlar\akd30\sinyal_0312\ON_KAYIT.md")

ESIK, STOP, KAYMA, ESKI = 102.1, 60.0, 3.0, 10.0
KASA = ("2026-09-01", "2026-12-02")
I20 = ("2026-12-16", "2027-01-13")
DISLA = {"2026-11-17"}
KASA_T, BIRLESIK_T = 1.5, 2.5
TSI = dt.timezone(dt.timedelta(hours=3))


def gunler(d: dict) -> dict:
    """{gun: {saat: (o, h, l, c)}} TSİ; saat = mum açılış saati."""
    g: dict = {}
    for t, o, h, l, c in zip(d["t"], d["o"], d["h"], d["l"], d["c"]):
        z = dt.datetime.fromtimestamp(int(t), TSI)
        g.setdefault(z.strftime("%Y-%m-%d"), {})[z.hour] = (o, h, l, c)
    return g


def sinyal(b: dict) -> float | None:
    """Açılış (10:00 mum açılışı) -> 16:00 getirisi, bp. sinyal_f5.tablo 'ac16' ile aynı tanım."""
    if 10 not in b or 17 not in b or not (15 in b or 16 in b):
        return None
    x0 = b[10][0]
    x1 = b[15][3] if 15 in b else b[16][0]
    return 1e4 * (x1 / x0 - 1) if x0 else None


def islem(gun: str, b: dict) -> dict | None:
    r = sinyal(b)
    if r is None or abs(r) < ESIK:
        return None
    yon = 1 if r > 0 else -1
    e, h, l, c = b[17]
    brut = yon * 1e4 * (c / e - 1)
    ters = 1e4 * (l / e - 1) if yon > 0 else -1e4 * (h / e - 1)
    neden = "zaman"
    if ters <= -STOP:
        brut, neden = -STOP, "stop"
    return {"gun": gun, "ac16": round(r, 1), "yon": yon, "brut_bp": round(brut, 2), "neden": neden,
            "mae_bp": round(min(0.0, ters), 1)}


def ozet(x: list[float]) -> dict:
    if not x:
        return {"n": 0}
    o = {"n": len(x), "ort_bp": round(st.mean(x), 2), "isabet": round(100 * sum(v > 0 for v in x) / len(x))}
    if len(x) >= 3:
        s = st.stdev(x)
        o["sd_bp"] = round(s, 1)
        o["t"] = round(st.mean(x) / (s / math.sqrt(len(x))), 2) if s else None
    return o


def olc(T: list[dict]) -> dict:
    b = [t["brut_bp"] for t in T]
    return {"brut": ozet(b), "kayma_net": ozet([v - KAYMA for v in b]), "eski_net": ozet([v - ESKI for v in b]),
            "stop": sum(t["neden"] == "stop" for t in T)}


def tablo(a: str, z: str) -> tuple[list[dict], int]:
    g = gunler(json.loads(ONB.read_text(encoding="utf-8")))
    gs = [k for k in sorted(g) if a <= k <= z and k not in DISLA]
    T = [t for k in gs if (t := islem(k, g[k]))]
    return T, len(gs)


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()[:16]


def asama1(k: dict) -> str:
    o = k["kayma_net"]
    if o["n"] == 0:
        return "VERİ YOK"
    if o["ort_bp"] > 0 and (o.get("t") or 0) >= KASA_T:
        return "KASA GEÇTİ (İ20 birleşik t>=2,5 beklenir)"
    if o["ort_bp"] > 0:
        return "KASA ZAYIF (net>0, t<1,5): BELİRSİZ sürer, terfi yok"
    return "KASA DÜŞTÜ (net<=0): RED önerisi (kapatma Bilal'in kararı)"


def main() -> None:
    a = sys.argv[1:]
    if "--sayim" in a:
        T, n = tablo(*KASA)
        print(f"kasa {KASA[0]}..{KASA[1]}: {n} gün, sinyal {len(T)} (getiri gösterilmez)")
    elif "--kesif" in a:
        T, n = tablo("2024-01-01", "2026-08-31")
        print(f"keşif {n} gün, sinyal {len(T)}:", json.dumps(olc(T), ensure_ascii=False))
    elif "--kasa" in a:
        if CIKTI.exists():
            d = json.loads(CIKTI.read_text(encoding="utf-8"))
            print("TEK BAKIŞ: kasa zaten koşuldu", d["zaman"], "->", d["asama1"])
            print(json.dumps(d["kasa"], ensure_ascii=False))
            return
        T, n = tablo(*KASA)
        k = olc(T)
        d = {"zaman": dt.datetime.now(TSI).isoformat(timespec="seconds"), "tanim": {"esik": ESIK, "stop": STOP,
             "kayma": KAYMA, "giris": "17:00", "cikis": "18:00", "disla": sorted(DISLA)}, "pencere": KASA, "gun": n,
             "betik_sha": sha(Path(__file__)), "on_kayit_sha": sha(ON_KAYIT), "kasa": k, "asama1": asama1(k), "islemler": T}
        CIKTI.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
        print(d["asama1"])
        print(json.dumps(k, ensure_ascii=False))
    elif "--i20" in a:
        if not CIKTI.exists():
            sys.exit("önce --kasa (ön kayıt sırası)")
        d = json.loads(CIKTI.read_text(encoding="utf-8"))
        canli = []
        for s in KAYIT.read_text(encoding="utf-8").splitlines():
            try:
                r = json.loads(s)
            except ValueError:
                continue
            if (r.get("aile") == "F5" and r.get("durum") == "kapandi" and r.get("kaynak") != "replay"
                    and I20[0] <= r.get("gun", "") <= I20[1] and r.get("brut_bp") is not None):
                canli.append({"gun": r["gun"], "brut_bp": float(r["brut_bp"]), "neden": r.get("neden_cikis")})
        b = olc(canli)
        bir = ozet([t["brut_bp"] - KAYMA for t in d["islemler"] + canli])
        bugun = dt.datetime.now(TSI).strftime("%Y-%m-%d")
        if bugun <= I20[1]:
            hk = f"İ20 SÜRÜYOR ({bugun} <= {I20[1]}); hüküm yok"
        elif b["kayma_net"].get("n") and b["kayma_net"]["ort_bp"] > 0 and (bir.get("t") or 0) >= BIRLESIK_T:
            hk = "AŞAMA 2 GEÇTİ: İLERİ TEST terfi önerisi (Bilal); nihai TERFI 40 sinyal günü kartıyla"
        else:
            hk = "AŞAMA 2 GEÇMEDİ: BELİRSİZ/RED (kasa sonucuna göre)"
        print("İ20 canlı:", json.dumps(b, ensure_ascii=False))
        print("kasa+İ20 kayma-net:", json.dumps(bir, ensure_ascii=False))
        print(hk)
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
