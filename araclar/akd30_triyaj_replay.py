"""AKD30 Triyaj replay kapisi (S3, 15.11.2026).

Soru: "Öne çıkan / İzle / Sessiz" kovalarinin esikleri tek gunden (13.11) mi ayarlandi,
ekran seans icinde titrer mi? Arsivdeki tum gunleri dakika dakika oynatir, TASARIM.md'deki
skoru hesaplar, 3 kova kuralini (mutlak / dagilima gore / dagilim + histerezis) karsilastirir,
secilen parametreleri veri/triyaj_replay.json'a ve PORTAL/public/akd30-triyaj.js AYAR blogna yazar.

Skor (TASARIM.md satir 10; sayfa ayni formulu canli veriden hesaplar):
  skor = 100 * max(en buyuk alici net, |en buyuk satici net|) / hacim
       + 1,2 * min(son 90 dk agirlikli alarm, 4)      (yuksek 2, orta 1, diger 0,5)
       + |fiyat %|

Girdi (yalniz okunur):
  takas-analiz/data/raw/akd30_pano/gunluk/kurum/<gun>.json   dakika serileri (izlenen 4 kurum + gun sonu ilk-3 diger)
  takas-analiz/data/raw/akd30_pano/gunluk/<gun>.json         gun sonu hacim
  takas-analiz/data/raw/akd30_karne/<gun>.json               o gunun tum alarmlari (an, hisse, onem)
  HACIM_PROFIL (asagida)                                      Fintables mumlar_5dk_gh, BIST30 sepeti 30 dk TL hacim (mn)

Bilinen sinirlar (S3.md'de de yazili):
  - Gun ici hacim hisse bazinda yok: hacim(t) = gun sonu hacmi x sepetin o ana kadarki hacim payi (gercek 5 dk mumlar).
  - Dakika serisinde izlenmeyen kurumlarin yalniz gun sonu ilk-3'u var: gun icinde buyuyup sonra sonen bir kurum
    replay'de eksik kalir (canli sayfa anlik.json'daki gercek ilk-5'i gorur). Etkisi: replay skoru canlidan biraz dusuk.
  - 02.11 (11:13'ten) ve 04.11 (10:44'ten) yarim gun.

Calistirma:  C:/dev/takas-analiz/.venv/Scripts/python.exe araclar/akd30_triyaj_replay.py [--yaz-js]
"""
from __future__ import annotations

import argparse
import json
import math
import re
import statistics as st
from datetime import datetime
from pathlib import Path

KOK = Path(__file__).resolve().parents[1]
HAM = Path("C:/dev/takas-analiz/data/raw")
PANO = HAM / "akd30_pano"
KARNE = HAM / "akd30_karne"
ANLIK = HAM / "anlik"
CIKTI = KOK / "veri" / "triyaj_replay.json"
JS = Path("C:/dev/PORTAL/public/akd30-triyaj.js")

ONW = {"yuksek": 2.0, "orta": 1.0}
IZLENEN = ["MLB", "YKR", "GRM", "IYM"]  # arsivdeki izlenen kurumlar (BofA, Yapi Kredi, Garanti, Is)
DILIMLER = list(range(570, 1110, 30))  # 09:30 .. 18:00 dilim baslari (dk)
# Fintables mumlar_5dk_gh, 30 hisse toplam TL hacim (mn), 15.11.2026'da cekildi.
HACIM_PROFIL = {
    "2026-11-02": [337, 10344, 7884, 7233, 5936, 7351, 3993, 4585, 5737, 4398, 2721, 3955, 4063, 4224, 9684, 4604, 8443, 1973],
    "2026-11-03": [327, 13645, 6480, 6666, 5493, 4680, 3493, 5875, 2995, 2987, 4017, 3516, 4624, 5695, 17783, 7530, 6694, 2017],
    "2026-11-04": [654, 16698, 11121, 10888, 12708, 10758, 14810, 12331, 9061, 4413, 6094, 8429, 7173, 7041, 11668, 7185, 11041, 3209],
    "2026-11-05": [688, 24022, 12892, 9898, 6619, 5805, 5073, 4487, 3066, 3910, 3190, 6131, 5617, 6251, 5676, 8920, 12875, 2577],
    "2026-11-06": [417, 16391, 8803, 12950, 7241, 5486, 6361, 5160, 3832, 6647, 4975, 5091, 4717, 5138, 6777, 4371, 11630, 2643],
    "2026-11-09": [664, 16139, 9511, 9338, 7598, 4805, 3048, 4917, 5389, 10959, 7633, 9227, 7013, 5015, 5766, 6285, 10035, 2836],
    "2026-11-10": [780, 22624, 12375, 9817, 7486, 4811, 4896, 4982, 3883, 5472, 4877, 5062, 3937, 5180, 8583, 6838, 9342, 2698],
    "2026-11-11": [345, 14507, 5968, 8923, 9878, 8567, 6040, 4696, 4129, 3486, 4037, 4617, 3807, 3739, 3126, 4984, 8014, 2313],
    "2026-11-12": [397, 17259, 9478, 7719, 4630, 5772, 3760, 4225, 2761, 2893, 8427, 6390, 6429, 17022, 7246, 6611, 7314, 2866],
    "2026-11-13": [317, 13947, 6991, 8700, 6046, 7446, 4667, 3558, 2332, 2961, 4400, 6324, 5021, 5023, 6090, 4289, 7086, 2768],
    # 16.11: gun sonu arsivi yok; anlik/2026-11-16/seri_hacim kumulatif TL hacminden uretildi
    # (12:47-14:10 ve kisa toplayici bosluklarinda dogrusal ara deger; gun toplami 99.517 mn dogru).
    "2026-11-16": [712, 13250, 6895, 7492, 6484, 8633, 5554, 4513, 4513, 3870, 4012, 5598, 5013, 6033, 4073, 4448, 5963, 2461],
}
HACIM_TABAN = 0.08  # acilisin ilk dakikalarinda payda patlamasin (canli sayfa da ayni tabani kullanir)
SEANS_BAS, SEANS_SON = 10 * 60, 18 * 60  # degerlendirme penceresi
KONTROL = list(range(10 * 60 + 30, 18 * 60 + 1, 30))  # 10:30 .. 18:00, 30 dk


def dk(t: str) -> int:
    a, b = t.split(":")
    return int(a) * 60 + int(b)


def hhmm(m: int) -> str:
    return f"{m // 60:02d}:{m % 60:02d}"


def hacim_payi(gun: str, m: int) -> float:
    """Sepetin gun hacminin m dakikasina kadar gerceklesen payi (dilim icinde dogrusal)."""
    p = HACIM_PROFIL.get(gun)
    if not p:
        return max(HACIM_TABAN, min(1.0, (m - 600) / 480))
    top = sum(p)
    s = 0.0
    for bas, v in zip(DILIMLER, p):
        if m >= bas + 30:
            s += v
        elif m > bas:
            s += v * (m - bas) / 30
    return max(HACIM_TABAN, min(1.0, s / top))


# ───────────────────────── veri yukleme ─────────────────────────
def alarm_yukle(gun: str) -> list[tuple[int, str, float]]:
    alarm = []
    fa = KARNE / f"{gun}.json"
    if fa.exists():
        for a in json.loads(fa.read_text(encoding="utf-8")).get("sonuclar", []):
            if a.get("an") and a.get("hisse"):
                alarm.append((dk(a["an"]), a["hisse"], ONW.get(a.get("onem"), 0.5)))
    return alarm


def gun_yukle_anlik(gun: str) -> dict | None:
    """Gun sonu arsivi henuz yazilmadiysa dakika anlik goruntulerinden ayni yapiyi kurar.

    anlik/<gun>/seri/HHMM.json: {kod: [[kurum, lot, tl], ...]} kumulatif net
    anlik/<gun>/seri_hacim/HHMM.json: {kod: kumulatif TL hacim}
    Seri secimi arsivle ayni: izlenen 4 kurum + gun sonu |net| en buyuk 3 diger.
    """
    d = ANLIK / gun
    sd, hd, fyol = d / "seri", d / "seri_hacim", d / "fiyat_1dk.json"
    if not (sd.is_dir() and hd.is_dir() and fyol.exists()):
        return None
    kareler = []
    for p in sorted(sd.glob("[0-9][0-9][0-9][0-9].json")):
        try:
            X = json.loads(p.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            continue
        if not isinstance(X, dict) or len(X) < 30:  # bos/yarim goruntu atlanir
            continue
        kareler.append((int(p.stem[:2]) * 60 + int(p.stem[2:4]), X))
    if len(kareler) < 60:
        return None
    ts = [m for m, _ in kareler]
    hacim: dict[str, float] = {}
    for p in sorted(hd.glob("[0-9][0-9][0-9][0-9].json")):
        try:
            H = json.loads(p.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            continue
        if not isinstance(H, dict) or len(H) < 30:
            continue
        for k, v in H.items():
            hacim[k] = max(hacim.get(k, 0.0), float(v or 0))
    F = json.loads(fyol.read_text(encoding="utf-8"))
    fiy, onc = F.get("f", {}), F.get("onceki", {})
    hisseler = {}
    for kod in sorted(kareler[-1][1]):
        son = {r[0]: float(r[2] or 0) for r in kareler[-1][1].get(kod, []) if isinstance(r, list) and len(r) >= 3}
        digerler = sorted((k for k in son if k not in IZLENEN), key=lambda k: -abs(son[k]))[:3]
        sec = [k for k in IZLENEN if k in son] + digerler
        seri = {k: [] for k in sec}
        p_list, sonf = [], None
        for m, X in kareler:
            net = {r[0]: float(r[2] or 0) / 1000.0 for r in X.get(kod, []) if isinstance(r, list) and len(r) >= 3}
            for k in sec:
                seri[k].append(net.get(k, seri[k][-1] if seri[k] else 0.0))
            f = (fiy.get(kod) or {}).get(hhmm(m))
            sonf = float(f) if f else sonf
            p_list.append(sonf)
        hisseler[kod] = {"p": p_list, "o": onc.get(kod), "seri": seri, "hacim": hacim.get(kod, 0.0)}
    return {"gun": gun, "t": ts, "h": hisseler, "alarm": alarm_yukle(gun), "kaynak": "anlik"}


def gun_yukle(gun: str) -> dict | None:
    fk = PANO / "gunluk" / "kurum" / f"{gun}.json"
    fg = PANO / "gunluk" / f"{gun}.json"
    if not (fk.exists() and fg.exists()):
        return gun_yukle_anlik(gun)
    K = json.loads(fk.read_text(encoding="utf-8"))
    G = json.loads(fg.read_text(encoding="utf-8"))
    hac = {h["kod"]: float(h.get("hacim") or 0) for h in G.get("hisseler", [])}
    ts = [dk(t) for t in K["t"]]
    hisseler = {}
    for kod, e in K["h"].items():
        p, son = [], None
        for x in e.get("p", []):
            son = x if x is not None else son
            p.append(son)
        seri = {}
        for kk in K.get("kurumlar", {}):
            if isinstance(e.get(kk), dict) and e[kk].get("t"):
                seri[kk] = e[kk]["t"]
        for kk, v in (e.get("x") or {}).items():
            seri[kk] = v
        hisseler[kod] = {"p": p, "o": e.get("o"), "seri": seri, "hacim": hac.get(kod, 0.0)}
    return {"gun": gun, "t": ts, "h": hisseler, "alarm": alarm_yukle(gun), "kaynak": "arsiv"}


def skor_matrisi(D: dict) -> tuple[list[int], dict[str, list[float]], dict[str, list[float]]]:
    """Her dakika x hisse icin skor ve fiyat; dakika ekseni = arsivdeki t."""
    ts = D["t"]
    S, P = {}, {}
    for kod, h in D["h"].items():
        al = sorted([a for a in D["alarm"] if a[1] == kod])
        sk, fy = [], []
        for i, m in enumerate(ts):
            nets = [v[i] * 1000.0 for v in h["seri"].values() if i < len(v) and v[i] is not None]
            ta = max([x for x in nets if x > 0], default=0.0)
            tsat = -min([x for x in nets if x < 0], default=0.0)
            hac = h["hacim"] * hacim_payi(D["gun"], m)
            akis = 100.0 * max(ta, tsat) / hac if hac > 0 else 0.0
            aw = sum(w for (am, _, w) in al if m - 90 < am <= m)
            f = h["p"][i] if i < len(h["p"]) else None
            d = abs((f / h["o"] - 1) * 100) if f and h["o"] else 0.0
            sk.append(akis + 1.2 * min(aw, 4.0) + d)
            fy.append(f)
        S[kod], P[kod] = sk, fy
    return ts, S, P


# ───────────────────────── kova kurallari ─────────────────────────
def robust_z(vals: list[float]) -> tuple[float, float]:
    med = st.median(vals)
    mad = st.median([abs(v - med) for v in vals]) * 1.4826
    return med, max(mad, 0.5)


def yumusat(ts, S, tau: float) -> dict[str, list[float]]:
    """Ustel yumusatma (zaman sabiti tau dk); canli sayfa ayni formulu her guncellemede uygular."""
    if not tau:
        return S
    out = {}
    for k, v in S.items():
        e, son, r = None, None, []
        for m, x in zip(ts, v):
            if e is None:
                e = x
            else:
                a = 1 - math.exp(-max(0, m - son) / tau)
                e = e + a * (x - e)
            son = m
            r.append(e)
        out[k] = r
    return out


def kovala(ts, S, kural: dict) -> dict[str, list[int]]:
    """Her dakika icin kova: 2 = Öne çıkan, 1 = İzle, 0 = Sessiz. Histerezis/kalicilik durumlu."""
    S = yumusat(ts, S, kural.get("yumusat_dk", 0))
    kodlar = list(S)
    L = {k: [0] * len(ts) for k in kodlar}
    onceki = {k: 0 for k in kodlar}
    giris = {k: -10**6 for k in kodlar}
    for i, m in enumerate(ts):
        vals = [S[k][i] for k in kodlar]
        sira = sorted(kodlar, key=lambda k: -S[k][i])
        rk = {k: r for r, k in enumerate(sira)}
        if kural["tip"] == "mutlak":
            for k in kodlar:
                s, r = S[k][i], rk[k]
                L[k][i] = 2 if (r < kural["on_sira"] and s >= kural["on_esik"]) else 1 if (r < kural["iz_sira"] and s >= kural["iz_esik"]) else 0
            continue
        med, mad = robust_z(vals)
        z = {k: (S[k][i] - med) / mad for k in kodlar}
        # Öne çıkan: giris kosulu ya da (histerezis) kalma kosulu
        aday = []
        for k in kodlar:
            s = S[k][i]
            gir = z[k] >= kural["z_gir"] and s >= kural["s_taban"]
            kal = onceki[k] == 2 and (
                (z[k] >= kural.get("z_kal", kural["z_gir"]) and s >= kural["s_taban"] * kural.get("taban_kal", 1.0))
                or (m - giris[k] < kural.get("kalici_dk", 0))
            )
            if gir or kal:
                aday.append(k)
        # en cok on_sira tane; kalanlar once (yerinde dursun), sonra skor
        aday.sort(key=lambda k: (0 if onceki[k] == 2 else 1, -S[k][i]))
        on = set(aday[: kural["on_sira"]])
        for k in kodlar:
            if k in on:
                L[k][i] = 2
                if onceki[k] != 2:
                    giris[k] = m
            elif rk[k] < kural["iz_sira"] and (z[k] >= kural["z_izle"]) and S[k][i] >= kural["s_taban_izle"]:
                L[k][i] = 1
            else:
                L[k][i] = 0
            onceki[k] = L[k][i]
    return L


# ───────────────────────── olcumler ─────────────────────────
def olc(D, ts, S, P, L) -> dict:
    idx = [i for i, m in enumerate(ts) if SEANS_BAS <= m <= SEANS_SON]
    kodlar = list(S)
    # (a) kontrol noktalarinda Öne çıkan sayisi
    kn = []
    for km in KONTROL:
        j = max([i for i in idx if ts[i] <= km], default=None)
        if j is None or ts[j] < km - 10:
            continue
        kn.append((km, sum(1 for k in kodlar if L[k][j] == 2), sum(1 for k in kodlar if L[k][j] == 1)))
    on_say = [x[1] for x in kn]
    tekil = sorted({k for k in kodlar for i in idx if L[k][i] == 2})
    # (b) titreme: Öne çıkan'a her giris/cikis bir olay; hisse-saat basina
    olay = {k: 0 for k in kodlar}
    for k in kodlar:
        for a, b in zip(idx, idx[1:]):
            if (L[k][a] == 2) != (L[k][b] == 2):
                olay[k] += 1
    saat = max(1e-9, (ts[idx[-1]] - ts[idx[0]]) / 60) if idx else 1
    # en kotu saat: kayan 60 dk icinde tek hissenin en cok gecis sayisi
    en_kotu = 0
    for k in kodlar:
        gec = [ts[b] for a, b in zip(idx, idx[1:]) if (L[k][a] == 2) != (L[k][b] == 2)]
        for x in gec:
            en_kotu = max(en_kotu, sum(1 for y in gec if x <= y < x + 60))
    # kisa ziyaret: 10 dk'dan kisa Öne çıkan kalislari
    kisa = 0
    for k in kodlar:
        bas = None
        for i in idx:
            if L[k][i] == 2 and bas is None:
                bas = ts[i]
            elif L[k][i] != 2 and bas is not None:
                kisa += (ts[i] - bas) < 10
                bas = None
    # (d) sonraki 60 dk mutlak getiri: Öne çıkan vs Sessiz (yalniz betimleyici)
    r_on, r_ses = [], []
    for km in KONTROL:
        if km + 60 > SEANS_SON:
            continue
        j = max([i for i in idx if ts[i] <= km], default=None)
        j2 = max([i for i in idx if ts[i] <= km + 60], default=None)
        if j is None or j2 is None or ts[j2] < km + 50:
            continue
        for k in kodlar:
            a, b = P[k][j], P[k][j2]
            if not a or not b:
                continue
            r = abs(b / a - 1) * 100
            (r_on if L[k][j] == 2 else r_ses if L[k][j] == 0 else []).append(r)
    # tani: en yuksek ve 4. skorun gun ici medyani (mutlak taban "sessiz" diyebilir mi?)
    ust, dorduncu = [], []
    for km in KONTROL:
        j = max([i for i in idx if ts[i] <= km], default=None)
        if j is None:
            continue
        v = sorted((S[k][j] for k in kodlar), reverse=True)
        ust.append(v[0]); dorduncu.append(v[3])
    # tani: BofA'nin o anki en buyuk |net| hissesi kovada mi?
    bofa_on = bofa_n = 0
    for km in KONTROL:
        j = max([i for i in idx if ts[i] <= km], default=None)
        if j is None:
            continue
        en = max(kodlar, key=lambda k: abs((D["h"][k]["seri"].get("MLB") or [0] * (j + 1))[j] or 0))
        bofa_n += 1
        bofa_on += L[en][j] == 2
    return {
        "skor_ust_medyan": round(st.median(ust), 2) if ust else None,
        "skor_4_medyan": round(st.median(dorduncu), 2) if dorduncu else None,
        "bofa_en_buyuk_one_cikanda": f"{bofa_on}/{bofa_n}",
        "kontrol": [{"an": hhmm(a), "one_cikan": b, "izle": c} for a, b, c in kn],
        "one_cikan_medyan": st.median(on_say) if on_say else None,
        "one_cikan_min": min(on_say) if on_say else None,
        "one_cikan_max": max(on_say) if on_say else None,
        "sifir_kontrol": sum(1 for x in on_say if x == 0),
        "kontrol_n": len(on_say),
        "tekil_hisse": len(tekil),
        "tekil_liste": tekil,
        "gecis_hisse_saat": round(sum(olay.values()) / (len(kodlar) * saat), 3),
        "gecis_toplam": sum(olay.values()),
        "en_kotu_saat_gecis": en_kotu,
        "kisa_ziyaret_10dk": kisa,
        "r60_one": r_on,
        "r60_ses": r_ses,
    }


KURALLAR = {
    # maket (13.11 tek gun): ilk 3 ve skor >= 9 / ilk 12 ve skor >= 6
    "A_mutlak": {"tip": "mutlak", "on_sira": 3, "on_esik": 9.0, "iz_sira": 12, "iz_esik": 6.0},
    # gunun dagilimina gore (robust z, medyan + MAD), histerezis yok
    "B_dagilim": {"tip": "dagilim", "on_sira": 4, "z_gir": 2.5, "s_taban": 6.0, "iz_sira": 12, "z_izle": 0.8, "s_taban_izle": 4.0},
    # B + histerezis: girince z 1,5'e kadar kalir, en az 20 dk kalir
    "C_histerezis": {"tip": "dagilim", "on_sira": 4, "z_gir": 2.5, "z_kal": 1.5, "taban_kal": 0.8, "kalici_dk": 20,
                     "s_taban": 6.0, "iz_sira": 12, "z_izle": 0.8, "s_taban_izle": 4.0},
    # Ayar denemesi 1: daha genis kalma bandi + 30 dk kalicilik, giris esigi 2,0
    "D_gevsek_giris": {"tip": "dagilim", "on_sira": 4, "z_gir": 2.0, "z_kal": 1.0, "taban_kal": 0.7, "kalici_dk": 30,
                       "s_taban": 6.0, "iz_sira": 12, "z_izle": 0.8, "s_taban_izle": 4.0},
    # Ayar denemesi 2: D + skor 10 dk ustel yumusatma (alarm penceresinin basamak etkisini torpuler)
    "E_yumusak": {"tip": "dagilim", "on_sira": 4, "z_gir": 2.0, "z_kal": 1.0, "taban_kal": 0.7, "kalici_dk": 30,
                  "yumusat_dk": 10, "s_taban": 6.0, "iz_sira": 12, "z_izle": 0.8, "s_taban_izle": 4.0},
    # Ayar denemesi 3: E + 45 dk kalicilik, 20 dk yumusatma (gun ici donusu yavaslatir)
    "F_kalici": {"tip": "dagilim", "on_sira": 4, "z_gir": 2.0, "z_kal": 1.0, "taban_kal": 0.7, "kalici_dk": 45,
                 "yumusat_dk": 20, "s_taban": 6.0, "iz_sira": 12, "z_izle": 0.8, "s_taban_izle": 4.0},
}

# Kapi olcutleri (S3 brief): gun basina Öne çıkan 2-4, hicbir gun 0 ya da 10+; titreme dusuk.
KAPI = {"medyan_min": 2, "medyan_max": 4, "gun_tekil_max": 9, "gecis_hisse_saat_max": 0.15, "en_kotu_saat_max": 2}


def degerlendir(sonuc: dict) -> dict:
    g = sonuc["gunler"]
    tam = [x for x in g if x["kontrol_n"] >= 10]
    ihlal = []
    for x in tam:
        if not (KAPI["medyan_min"] <= (x["one_cikan_medyan"] or 0) <= KAPI["medyan_max"]):
            ihlal.append(f"{x['gun']}: medyan {x['one_cikan_medyan']}")
        if x["tekil_hisse"] == 0 or x["tekil_hisse"] > KAPI["gun_tekil_max"]:
            ihlal.append(f"{x['gun']}: gun icinde tekil {x['tekil_hisse']} hisse")
        if x["gecis_hisse_saat"] > KAPI["gecis_hisse_saat_max"]:
            ihlal.append(f"{x['gun']}: gecis {x['gecis_hisse_saat']}/hisse-saat")
        if x["en_kotu_saat_gecis"] > KAPI["en_kotu_saat_max"]:
            ihlal.append(f"{x['gun']}: bir hissede 60 dk icinde {x['en_kotu_saat_gecis']} gecis")
    return {"gecti": not ihlal, "ihlal": ihlal}


def ozet_r(xs):
    return {"n": len(xs), "ort": round(st.mean(xs), 3) if xs else None, "medyan": round(st.median(xs), 3) if xs else None}


def calistir(gunler: list[str] | None = None) -> dict:
    if not gunler:
        g = {p.stem for p in (PANO / "gunluk" / "kurum").glob("20??-??-??.json")}
        g |= {p.name for p in ANLIK.glob("20??-??-??") if (p / "seri").is_dir() and (p / "fiyat_1dk.json").exists()}
        gunler = sorted(g)
    veri = {g: gun_yukle(g) for g in gunler}
    veri = {g: v for g, v in veri.items() if v}
    mats = {g: skor_matrisi(v) for g, v in veri.items()}
    kurallar = {}
    for ad, kural in KURALLAR.items():
        gl, ron, rses = [], [], []
        for g, (ts, S, P) in mats.items():
            L = kovala(ts, S, kural)
            o = olc(veri[g], ts, S, P, L)
            ron += o.pop("r60_one")
            rses += o.pop("r60_ses")
            o["gun"] = g
            gl.append(o)
        s = {"kural": kural, "gunler": gl, "r60": {"one_cikan": ozet_r(ron), "sessiz": ozet_r(rses)}}
        s["kapi"] = degerlendir(s)
        kurallar[ad] = s
    # secim: kapidan gecenlerin icinde en az titreyen; hicbiri gecmezse en az ihlalli
    sirali = sorted(kurallar, key=lambda a: (not kurallar[a]["kapi"]["gecti"], len(kurallar[a]["kapi"]["ihlal"]),
                                             st.mean(x["gecis_hisse_saat"] for x in kurallar[a]["gunler"])))
    sec = sirali[0]
    # canli sayfanin acilis payi icin ortalama 30 dk hacim profili (gun ici paylarin ortalamasi, binde)
    paylar = [[v / sum(p) for v in p] for p in HACIM_PROFIL.values()]
    profil = [round(1000 * st.mean(c), 1) for c in zip(*paylar)]
    gl = kurallar[sec]["gunler"]
    tam = [x for x in gl if x["kontrol_n"] >= 10]
    gecti = kurallar[sec]["kapi"]["gecti"]
    not_ = "" if gecti else (
        f"Deneme ayarı: {len(gl)} günlük testte ekranda aynı anda medyan {min(x['one_cikan_medyan'] for x in tam):g}-"
        f"{max(x['one_cikan_medyan'] for x in tam):g} hisse öne çıktı, ama gün boyu toplam {min(x['tekil_hisse'] for x in tam)}-"
        f"{max(x['tekil_hisse'] for x in tam)} farklı hisse (hedef en çok {KAPI['gun_tekil_max']}).")
    return {
        "uretim": datetime.now().strftime("%Y-%m-%dT%H:%M"),
        "gunler": list(mats),
        "skor": "100*max(alici,|satici|)/hacim + 1.2*min(alarm_90dk,4) + |fiyat%|",
        "hacim_taban": HACIM_TABAN,
        "kapi_olcut": KAPI,
        "kurallar": kurallar,
        "secilen": sec,
        "karar": "GECTI" if kurallar[sec]["kapi"]["gecti"] else "GECMEDI",
        "ayar": {**KURALLAR[sec], "ad": sec, "hacim_taban": HACIM_TABAN, "alarm_pencere_dk": 90, "alarm_tavan": 4,
                 "alarm_kat": 1.2, "acik": gecti, "profil": profil, "not": not_,
                 "kaynak": "triyaj_replay.json " + datetime.now().strftime("%Y-%m-%d")},
    }


def js_yaz(ayar: dict, yol: Path = JS) -> bool:
    """akd30-triyaj.js icindeki /*AYAR*/{...}/*AYAR-SON*/ blogunu secilen parametrelerle esitler."""
    if not yol.exists():
        return False
    s = yol.read_text(encoding="utf-8")
    yeni = re.sub(r"/\*AYAR\*/.*?/\*AYAR-SON\*/", "/*AYAR*/" + json.dumps(ayar, ensure_ascii=False, sort_keys=True) + "/*AYAR-SON*/", s, flags=re.S)
    if yeni != s:
        yol.write_text(yeni, encoding="utf-8")
    return True


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--yaz-js", action="store_true", help="secilen ayari akd30-triyaj.js AYAR bloguna yaz")
    a = ap.parse_args()
    r = calistir()
    CIKTI.parent.mkdir(parents=True, exist_ok=True)
    CIKTI.write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
    for ad, s in r["kurallar"].items():
        print(f"== {ad}  kapi={'GECTI' if s['kapi']['gecti'] else 'GECMEDI'}  r60 one={s['r60']['one_cikan']} ses={s['r60']['sessiz']}")
        for x in s["gunler"]:
            print(f"  {x['gun']} n={x['kontrol_n']:2d} med={x['one_cikan_medyan']} min={x['one_cikan_min']} max={x['one_cikan_max']}"
                  f" sifir={x['sifir_kontrol']} tekil={x['tekil_hisse']:2d} gecis/hs={x['gecis_hisse_saat']:.3f}"
                  f" enkotu60={x['en_kotu_saat_gecis']} kisa10={x['kisa_ziyaret_10dk']} ust={x['skor_ust_medyan']} 4.={x['skor_4_medyan']} bofa={x['bofa_en_buyuk_one_cikanda']}")
        for i in s["kapi"]["ihlal"][:8]:
            print("   ihlal:", i)
    print("SECILEN:", r["secilen"], r["karar"])
    if a.yaz_js:
        print("js:", js_yaz(r["ayar"]))


if __name__ == "__main__":
    main()
