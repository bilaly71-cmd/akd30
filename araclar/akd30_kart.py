"""NET KART (24.12.2026, Bilal: "AKBNK AL, GİRİŞ …, STOP …, HEDEF … diye net ver"). Kurum akışından ertesi güne en çok 3 AL + 3 SAT kartı.

Kural (akşam, gün D kapanışındaki AKD ile; 52 hisse):
  AL   BofA cironun ≥ %8'ini net aldı (E01-BOFA8-LIMIT). Ertesi açılış dünkü kapanıştan PAHALIYSA giriş yok.
  SAT  BofA ≤ −%2 ve İş+Garanti+Ahlatcı ≥ +%2 (kitap L2). Ertesi açılış dünkü kapanıştan UCUZSA giriş yok.
Seviye: stop girişten 1 ATR(14 gün), hedef 1,5 ATR; ikisi de değmezse kapanışta çık. Ölçü olcu_kart_seviye.py, rapor _notlar/akd30/net_sinyal_2412.
Mühürlü E01 ileri kartı (stopsuz) ayrı ölçülür; bu dosya onun hükmüne girmez. Kartın kendi ileri testi: AKD30-KART-SAT-2412 ve AKD30-KART-AL-2412.
Eşik, seviye ve en çok 3 sınırı o kartlarda donmuştur: değişirse ölçü durur, yeni kart mühürlenir.

Durum her turda bugünün dakikalarından BAŞTAN hesaplanır (artımlı durum yok; süreç yeniden başlarsa aynı sonuç). Aynı dakikada ikisi de değmişse stop.
Çıktı: akd30_pano/kart.json → POST /api/kart (site, uygulama, widget, anlık bildirim). Sonuçlar veri/kart_kayit.jsonl (kaybedenler dahil).
Çağrı: akd30_birlesik.aksam → aksam(gun, p) · akd30_canli.tur → tur(an). Hata zinciri durdurmaz.
Elle: python akd30_kart.py aksam 2026-12-23 | tur | goster | instagram (yalnız dosya) | dene 2026-12-22 (o günü yazmadan oynatır)"""
from __future__ import annotations

import datetime as dt
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

AKD = Path(__file__).resolve().parents[1]
KOK = Path(os.environ.get("TAKAS_KOK", "C:/dev/takas-analiz"))
PANO = KOK / "data/raw/akd30_pano"
ANLIK = KOK / "data/raw/anlik"
DURUM, CIKTI = PANO / "kart_durum.json", PANO / "kart.json"
KAYIT = AKD / "veri" / "kart_kayit.jsonl"
AKSAM = AKD / "veri" / "kart_aksam.jsonl"   # ileri testin girdisi: her akşam, sonuç bilinmeden (olcu_kart_ileri.py)
GORSEL = AKD / "veri" / "kart_gorsel"
ADRES = "https://portal.bilaly71.workers.dev/api/kart"

INSTAGRAM_YON = (-1,)               # herkese açık sette yalnız SAT (AL son 7 ayda −%0,13); ikisi için (-1, 1)
INSTAGRAM = True                    # akşam seti Telegram'a taslak olarak gider; paylaşan Bilal
EN_COK, AL_PAY, SAT_PAY, TERS_PAY = 3, 0.08, -0.02, 0.02
STOP_ATR, HEDEF_ATR = 1.0, 1.5
TERS = ("IYM", "GRM", "AYX")
MALIYET = 0.10                      # yüzde, gidiş-dönüş
ILK_AN, KAPANIS_AN = "10:05", "18:12"   # açılış fiyatı en geç; kapanış fiyatı en erken (arifede kapanis_ani)
AYAR_FARK = 0.004                   # dünkü kapanış kaynağa göre bu kadar farklıysa fiyat ayarlanmıştır (hak günü): işlem yok
UYARI = "Eğitim amaçlıdır, yatırım tavsiyesi değildir."
# Geçmiş ölçü: kart seviyeleriyle, akşam ilk 3, maliyet sonrası düz işlem (24.12.2026, tavan_olcu.py). Keşif 10.2024-05.2026, ayrı dönem 06-12.2026
KANIT = {1: "Zayıf: Ekim 2024-Mayıs 2026'da işlem başı +%0,20 (441 işlem), son 7 ayda −%0,13 (182 işlem, %45 kazandı). Endeksten iyi gitti ama endeks düşünce bu da düştü.",
         -1: "Orta: Ekim 2024-Mayıs 2026'da işlem başı +%0,09 (859 işlem), son 7 ayda +%0,36 (289 işlem, %56 kazandı)."}
# BIST30 hissesinde SAT belirgin zayıf (24.12.2026, olcu_kart_ileri.py --gecmis; BIST30 dışı +17/+49 bp): kart kendi alt kümesinin geçmişini yazar
KANIT_SAT30 = "Zayıf: BIST30 hisselerinde SAT, Ekim 2024-Mayıs 2026'da işlem başı +%0,02 (456 işlem), son 7 ayda +%0,15 (120 işlem, %53 kazandı). Diğer hisselerde daha iyiydi."
BITTI = ("hedef", "stop", "kapandi", "iptal")
DURUM_AD = {"bekliyor": "Açılışı bekliyor", "acik": "İşlem açık", "hedef": "Hedefe vardı", "stop": "Stop oldu", "kapandi": "Kapanışta çıkıldı", "iptal": "Giriş yok"}


def tr(x: float | None, n: int = 2) -> str:
    return "—" if x is None else f"{x:,.{n}f}".replace(",", "·").replace(".", ",").replace("·", ".")


def yz(x: float, n: int = 2) -> str:
    return f"{'+' if x > 0 else '−' if x < 0 else ''}%{tr(abs(x), n)}"


def adim(f: float) -> float:
    """BIST pay fiyat adımı."""
    for ust, a in ((20, .01), (50, .02), (100, .05), (250, .1), (500, .25), (1000, .5), (2500, 1.0)):
        if f < ust:
            return a
    return 2.5


def yuvarla(f: float) -> float:
    a = adim(f)
    return round(round(f / a) * a, 2)


def _oku(yol: Path, bos=None):
    try:
        return json.loads(yol.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return bos


def _yaz(yol: Path, d) -> None:
    g = yol.with_suffix(".tmp")
    g.write_text(json.dumps(d, ensure_ascii=False, separators=(",", ":"), default=float), encoding="utf-8")
    os.replace(g, yol)


# ---------------------------------------------------------------- akşam: yeni kartlar
def seviyeler(giris: float, atr: float, yon: int) -> tuple[float, float]:
    return yuvarla(giris - yon * STOP_ATR * atr), yuvarla(giris + yon * HEDEF_ATR * atr)


def arac(h: str, yon: int) -> str:
    """SAT ancak vadelisi olan payda açılabilir; yoksa kart yalnız eldekini satma uyarısıdır."""
    if yon > 0:
        return "Pay"
    try:
        from akd30_viop import PAY
        return "VİOP pay vadelisi" if h in PAY else "Vadelisi yok, yalnız elindekini satmak için"
    except ImportError:
        return "VİOP pay vadelisi"


def carpan(h: str, yon: int) -> int | None:
    """Lot hesabının birimi: payda 1, pay vadelisinde 100 (standart sözleşme 100 pay; borsaistanbul.com Pay Vadeli İşlem Sözleşmeleri, 24.12.2026'da okundu).
    Vadelisi olmayan SAT kartında None: açığa pozisyon değil, lot yazılmaz."""
    a = arac(h, yon)
    return 1 if yon > 0 else 100 if a.startswith("VİOP") else None


def emir(h: str, yon: int, kapanis: float) -> tuple[str, str]:
    """(sabah hatırlatmasının cümlesi, geçerlilik). Spot açılışta emir 09:40-09:55 toplanır, fiyat 09:55'te belli olur (yarım gün de aynı);
    pay vadelisi 09:30'da sürekli işleme geçer, spot açılışı beklemeden girilirse kartın şartı bilinmeden girilmiş olur (VİOP Prosedürü Ek-3)."""
    f = tr(kapanis)
    if yon > 0:
        return f"Açılışa {f} limitli AL emri", "Emir 09:40-09:55 arasında girilir; yalnız açılış seansında geçerli."
    if carpan(h, yon):
        return f"Spot 09:55'te en az {f} açılırsa vadelide SAT", "Spot açılış 09:55'te belli olur; vadelide ondan sonra gir."
    return f"Elinde varsa açılışa {f} limitli SAT emri", "Emir 09:40-09:55 arasında girilir; yalnız açılış seansında geçerli."


def yakin_tatil(gun: str, n: int = 45) -> list[str]:
    """Önümüzdeki resmî tatiller: uygulamanın sabah hatırlatması bu günlerde susar."""
    from akd30_viop import TATIL
    son = (dt.date.fromisoformat(gun) + dt.timedelta(days=n)).isoformat()
    return sorted(str(t)[:10] for t in TATIL if gun <= str(t)[:10] <= son)


def sec(pay: dict[str, float], ters: dict[str, float]) -> list[tuple[str, int]]:
    """[(hisse, yön)]: AL BofA payına, SAT öteki üçünün payına göre en çok 3'er."""
    al = sorted((h for h, m in pay.items() if m >= AL_PAY), key=lambda h: -pay[h])[:EN_COK]
    sat = sorted((h for h, m in pay.items() if m <= SAT_PAY and ters.get(h, 0) >= TERS_PAY), key=lambda h: -ters[h])[:EN_COK]
    return [(h, -1) for h in sat] + [(h, 1) for h in al]


def bist30_mu(h: str, gun: str) -> bool:
    import evren
    return h in evren.liste(gun)


def kart(h: str, yon: int, gun: str, islem_gun: str, kapanis: float, atr: float, pay: float, ters: float, mum: list) -> dict:
    s, t = seviyeler(kapanis, atr, yon)
    zayif30 = yon < 0 and bist30_mu(h, islem_gun)
    em, gec = emir(h, yon, kapanis)
    ned = ([f"BofA net aldı: cironun %{tr(100 * pay, 1)} kadarı"] if yon > 0 else
           [f"BofA net sattı: cironun %{tr(-100 * pay, 1)} kadarı", f"İş, Garanti ve Ahlatcı net aldı: %{tr(100 * ters, 1)}"])
    return {"id": f"{islem_gun}-{'AL' if yon > 0 else 'SAT'}-{h}", "hs": h, "yon": yon, "durum": "bekliyor", "durum_metin": DURUM_AD["bekliyor"],
            "sinyal_gun": gun, "islem_gun": islem_gun, "kapanis": kapanis, "atr": round(atr, 4), "giris": kapanis,
            "giris_metin": f"en {'çok' if yon > 0 else 'az'} {tr(kapanis)}", "stop": s, "hedef": t, "rr": HEDEF_ATR / STOP_ATR, "son": None, "sonuc": None,
            "neden": ned, "iptal_sarti": f"Açılış {tr(kapanis)} {'üstündeyse' if yon > 0 else 'altındaysa'} girme.",
            "emir": em, "carpan": carpan(h, yon), "gecerli": gec, "cikis": "Stop ve hedef değmezse kapanışta çık.", "guc": "zayıf" if yon > 0 or zayif30 else "orta",
            "arac": arac(h, yon), "kanit": KANIT_SAT30 if zayif30 else KANIT[yon], "mum": mum, "m5": None}


def kartlar_kur(gun: str, p: dict | None = None, kesit: dict | None = None) -> list[dict]:
    """kesit verilirse 52 hissenin [BofA payı, öteki üçün payı, ATR, kapanış] satırı içine yazılır (ileri test girdisi)."""
    import numpy as np
    import birlesik_sinama as B
    import fikir_sina as F
    import olcu_kart_seviye as K
    from akd30_viop import sonraki_seans
    p = p or B.paket("ana", son_gun=gun)
    v = F.Veri(p)
    if str(v.D[-1])[:10] != gun:
        raise ValueError(f"{gun} fiyatı yok (son gün {str(v.D[-1])[:10]})")
    A, m, t = K.atr(v)[-1], v.pay("MLB")[-1], v.pay(*TERS)[-1]
    ok = [j for j in range(len(v.S)) if all(np.isfinite(x[j]) for x in (A, m, t, v.c[-1]))]
    if len(ok) < 40:
        raise ValueError(f"{gun} eksik: {len(ok)}/{len(v.S)} hisse")
    ix = {v.S[j]: j for j in ok}
    if kesit is not None:
        kesit.update({h: [float(x[j]) for x in (m, t, A, v.c[-1])] for h, j in ix.items()})
    ig = sonraki_seans(dt.date.fromisoformat(gun)).isoformat()
    out = []
    for h, y in sec({h: float(m[j]) for h, j in ix.items()}, {h: float(t[j]) for h, j in ix.items()}):
        j = ix[h]
        mum = [[str(v.D[i])[:10], *(round(float(x[i, j]), 2) for x in (v.o, v.h, v.l, v.c))] for i in range(max(0, len(v.D) - 40), len(v.D))
               if all(np.isfinite(x[i, j]) for x in (v.o, v.h, v.l, v.c))]
        out.append(kart(h, y, gun, ig, round(float(v.c[-1, j]), 2), float(A[j]), float(m[j]), float(t[j]), mum))
    return out


# ---------------------------------------------------------------- gün içi: durum
def dakikalar(gun: str, h: str, fj: dict | None = None) -> list[tuple]:
    """[(ss:dd, a, y, d, k)] bugünün 1 dk mumları (anahtar = mumun bitiş dakikası)."""
    fj = fj if fj is not None else _oku(ANLIK / gun / "fiyat_1dk.json", {})
    ohl, f = (fj.get("ohl") or {}).get(h) or {}, (fj.get("f") or {}).get(h) or {}
    return [(an, *(ohl[an] if len(ohl.get(an) or []) == 3 else (k, k, k)), k) for an, k in sorted(f.items()) if k]


def kapanis_ani(gun: str) -> str:
    from akd30_viop import YARIM
    return "12:52" if gun in YARIM else KAPANIS_AN


def seans_mi(gun: str, an: str, bugun: str | None = None) -> bool:
    """Kart gününün seansı açık mı (yarım gün dahil). Uygulama seans ortasında False görürse izlemeyi durdurur."""
    return gun == (bugun or dt.date.today().isoformat()) and "09:55" <= an < kapanis_ani(gun)


def ilerlet(k0: dict, dk: list[tuple], an: str, onceki: float | None = None, son_an: str = KAPANIS_AN) -> dict:
    """Akşam kartından (k0) bugünkü duruma; saf hesap. Giriş = günün ilk fiyatı."""
    k = dict(k0)
    if k["durum"] in BITTI or not dk:
        return k
    y, acilis = k["yon"], dk[0][1]
    k["son"], k["giris_an"] = dk[-1][4], dk[0][0]
    iptal = ("Fiyat ayarlandı (temettü ya da bölünme günü)." if onceki and abs(onceki / k["kapanis"] - 1) > AYAR_FARK else
             "Açılış fiyatı gelmedi." if dk[0][0] > ILK_AN else
             f"Giriş kaçtı: {tr(acilis)} ile {'pahalı' if y > 0 else 'ucuz'} açıldı." if y * (acilis - k["kapanis"]) > 0 else None)
    if iptal:
        k.update(durum="iptal", durum_metin=iptal, giris_an=None, cikis_an=dk[0][0])
        return k
    s, t = seviyeler(acilis, k["atr"], y)
    k.update(durum="acik", durum_metin=DURUM_AD["acik"], giris=acilis, giris_metin=tr(acilis), stop=s, hedef=t)
    cik = None
    for a, o, h, l, c in dk[1:]:
        if (l <= s) if y > 0 else (h >= s):
            cik = ("stop", a, s if y * (o - s) > 0 else o); break          # stopun ötesinde açılan dakikada gerçek fiyat
        if (h >= t) if y > 0 else (l <= t):
            cik = ("hedef", a, t); break
    if cik is None and an >= son_an:
        cik = ("kapandi", dk[-1][0], dk[-1][4])
    q = cik[2] if cik else k["son"]
    k["sonuc"] = round(y * 100 * (q / acilis - 1), 2)
    if cik:
        k.update(durum=cik[0], durum_metin=DURUM_AD[cik[0]], cikis_an=cik[1], cikis_fiyat=cik[2], sonuc_net=round(k["sonuc"] - MALIYET, 2))
    return k


def mum5(dk: list[tuple]) -> list[list]:
    out: list[list] = []
    for an, o, h, l, c in dk:
        n = int(an[:2]) * 60 + int(an[3:]) - 1                              # bitiş dakikası → mumun içinde olduğu 5 dk
        e = f"{n // 5 * 5 // 60:02d}:{n // 5 * 5 % 60:02d}"
        if out and out[-1][0] == e:
            b = out[-1]; b[2], b[3], b[4] = max(b[2], h), min(b[3], l), c
        else:
            out.append([e, o, h, l, c])
    return out


# ---------------------------------------------------------------- olay + karne + çıktı
OLAY = {"acik": "giris", "iptal": "iptal", "hedef": "hedef", "stop": "stop", "kapandi": "kapanis"}
OLAY_AD = {"giris": "giriş oldu", "iptal": "giriş yok", "hedef": "hedef geldi", "stop": "stop oldu", "kapanis": "kapanışta çıkıldı"}


def olaylar(eski: dict, yeni: dict, an: str) -> list[dict]:
    """Durum geçişi → bildirim. Aynı turda açılıp kapanan kartta ikisi de yazılır."""
    if eski["durum"] == yeni["durum"]:
        return []
    ad = f"{yeni['hs']} {'AL' if yeni['yon'] > 0 else 'SAT'}"
    tur = ([] if eski["durum"] != "bekliyor" or yeni["durum"] in ("acik", "iptal") else ["giris"]) + [OLAY[yeni["durum"]]]
    out = []
    for t in tur:
        m = (yeni["durum_metin"] if t == "iptal" else f"Giriş {tr(yeni['giris'])} · Stop {tr(yeni['stop'])} · Hedef {tr(yeni['hedef'])}" if t == "giris" else
             f"Giriş {tr(yeni['giris'])} → çıkış {tr(yeni['cikis_fiyat'])} · {yz(yeni['sonuc'])}")
        out.append({"id": f"{yeni['id']}-{t}", "gun": yeni["islem_gun"], "an": yeni.get("giris_an" if t == "giris" else "cikis_an") or an, "kart": yeni["id"],
                    "tur": t, "baslik": f"{ad} · {OLAY_AD[t]}", "metin": m, "sesli": t != "iptal"})
    return out


def karne(satir: list[dict]) -> list[dict]:
    out = []
    for y, ad in ((-1, "SAT"), (1, "AL")):
        x = [r["sonuc_net"] for r in satir if r["yon"] == y and r.get("sonuc_net") is not None]
        kac = sum(1 for r in satir if r["yon"] == y and r["durum"] == "iptal")
        m = f"{len(x)} işlem · {sum(v > 0 for v in x)} kazandı · işlem başı {yz(sum(x) / len(x))}" if x else "henüz sonuç yok"
        out.append({"ad": ad, "n": len(x), "metin": m + (f" · {kac} giriş olmadı" if kac else "") + (" · örnek az" if 0 < len(x) < 30 else "")})
    return out


def kayit_oku() -> list[dict]:
    try:
        return [json.loads(x) for x in KAYIT.read_text(encoding="utf-8").splitlines() if x.strip()]
    except OSError:
        return []


def kaydet(ks: list[dict]) -> None:
    var = {r["id"] for r in kayit_oku()}
    with KAYIT.open("a", encoding="utf-8") as f:
        for k in ks:
            if k["durum"] in BITTI and k["id"] not in var:
                f.write(json.dumps({a: b for a, b in k.items() if a not in ("mum", "m5", "kanit")}, ensure_ascii=False) + "\n")


def aksam_kaydet(gun: str, islem_gun: str, kesit: dict, ks: list[dict], simdi: dt.datetime | None = None) -> dict:
    """İleri test satırı (yalnız ekler). Ertesi açılışın emir toplaması başladıysa (09:40) 'gec': ölçüye girmez."""
    n = simdi or dt.datetime.now()
    r = {"gun": gun, "islem_gun": islem_gun, "an": n.strftime("%Y-%m-%d %H:%M:%S"), "gec": n.strftime("%Y-%m-%d %H:%M") >= f"{islem_gun} 09:40",
         "kart": [[k["hs"], k["yon"]] for k in ks], "h": kesit}
    with AKSAM.open("a", encoding="utf-8") as f:
        f.write(json.dumps(r, ensure_ascii=False, separators=(",", ":")) + "\n")
    return r


def aksam_oku(ilk: str = "") -> list[dict]:
    """Gün başına son geçerli satır; 'gec' olanlar düşer."""
    try:
        r = [json.loads(x) for x in AKSAM.read_text(encoding="utf-8").splitlines() if x.strip()]
    except OSError:
        return []
    return [v for _, v in sorted({k["gun"]: k for k in r if not k["gec"] and k["gun"] >= ilk}.items())]


def ozet(ks: list[dict]) -> str:
    if not ks:
        return "Bugün şartı tutan hisse yok, kart da yok."
    s = {d: sum(k["durum"] == d for k in ks) for d in DURUM_AD}
    if s["bekliyor"] == len(ks):
        return f"{ks[0]['islem_gun'][8:]}.{ks[0]['islem_gun'][5:7]} açılışı için {sum(k['yon'] < 0 for k in ks)} SAT, {sum(k['yon'] > 0 for k in ks)} AL"
    return " · ".join(f"{n} {ad}" for n, ad in ((s["acik"], "açık"), (s["hedef"], "hedef"), (s["stop"], "stop"), (s["kapandi"], "kapanışta çıktı"), (s["iptal"], "giriş yok")) if n)


def yaz(d: dict, an: str, seans: bool = False) -> dict:
    kayit = kayit_oku()
    o = {"gun": d["islem_gun"], "saat": an, "seans": seans, "ozet": ozet(d["kartlar"]), "kartlar": d["kartlar"], "olay": d.get("olay", [])[-20:],
         "gecmis": [r for r in reversed(kayit) if r["islem_gun"] < d["islem_gun"]][:12], "karne": karne(kayit), "uyari": UYARI, "tatil": yakin_tatil(d["islem_gun"])}
    _yaz(DURUM, d); _yaz(CIKTI, o)
    return o


def gonder(o: dict, sn: float = 12) -> str:
    if "pytest" in sys.modules:
        return "deneme"
    from akd30_portal import _env
    sir = _env("AKD30_YAZ_ANAHTAR")
    if not sir:
        return "anahtar yok"
    r = urllib.request.Request(ADRES, json.dumps(o, ensure_ascii=False, separators=(",", ":")).encode(), method="POST",
                               headers={"content-type": "application/json", "authorization": f"Bearer {sir}", "user-agent": "akd30-kart"})
    try:
        with urllib.request.urlopen(r, timeout=sn) as y:
            return "✓" if y.status == 200 else f"HTTP {y.status}"
    except urllib.error.HTTPError as e:
        return f"HTTP {e.code}"
    except Exception as e:  # noqa: BLE001
        return type(e).__name__


def telegram(ks: list[dict]) -> str:
    """Akşam kartlarının görseli (1080×1350, Instagram ölçüsü) → Masa 'AKD ve takas'. Instagram'a kendiliğinden konmaz."""
    if "pytest" in sys.modules:
        return "deneme"
    from takas_radar.telegram import resim_gonder
    import akd30_kart_gorsel as G
    n = 0
    for k in ks:
        ad = f"{k['hs']} {'AL' if k['yon'] > 0 else 'SAT'}"
        resim_gonder(G.ciz(k, GORSEL / f"{k['id']}.png"), f"{ad} · giriş {k['giris_metin']} · stop {tr(k['stop'])} · hedef {tr(k['hedef'])}\n{k['emir']}. {k['iptal_sarti']} {k['cikis']}\n{UYARI}")
        n += 1
    return f"{n} görsel"


def herkese_acik(k: dict) -> dict:
    """Kartın herkese açık sürümü: kurum adı ve oranı yok (kurum bazlı AKD yeniden yayınlanamaz), yalnız yön. Gerisi aynı."""
    return {**k, "neden": ["Büyük kurumların net akışı alış yönünde" if k["yon"] > 0 else "Büyük kurumların net akışı satış yönünde"]}


def instagram(ks: list[dict], klasor: Path | None = None) -> Path:
    """Instagram seti: 4:5 JPEG'ler + altyazi.txt. YALNIZ DOSYA yazar, hiçbir yere göndermez; paylaşım Bilal'in hesap onayıyla."""
    from PIL import Image
    import akd30_kart_gorsel as G
    if not ks:
        raise ValueError("kart yok")
    kl = klasor or GORSEL / "instagram" / ks[0]["islem_gun"]
    kl.mkdir(parents=True, exist_ok=True)
    for eski in kl.glob("*.jpg"):
        eski.unlink()
    satir = []
    for i, k in enumerate(ks, 1):
        g = G.ciz(herkese_acik(k), kl / f"{i}.png")
        with Image.open(g) as im:
            im.convert("RGB").save(kl / f"{i}.jpg", quality=95, subsampling=0)
        Path(g).unlink()
        satir.append(f"{k['hs']} {'AL' if k['yon'] > 0 else 'SAT'} · giriş {k['giris_metin']} · stop {tr(k['stop'])} · hedef {tr(k['hedef'])}")
    g = ks[0]["islem_gun"]
    (kl / "altyazi.txt").write_text(f"{g[8:]}.{g[5:7]} açılışı için model kartları\n\n" + "\n".join(satir) + "\n\nAçılış fiyatı şarta uymazsa kart geçersiz. Stop ve hedef değmezse kapanışta biter. "
                                    f"Kaybeden kart da silinmez, sonucu yazılır.\n\n{UYARI}\n\n#bist #borsaistanbul #bist100", encoding="utf-8")
    return kl


def album(kl: Path, sohbet, konu=None) -> tuple[bytes, str]:
    """sendMediaGroup gövdesi: klasördeki JPEG'ler tek albüm."""
    import uuid
    s, gs = uuid.uuid4().hex, sorted(kl.glob("*.jpg"))[:10]
    alan = {"chat_id": sohbet, "media": json.dumps([{"type": "photo", "media": f"attach://{g.stem}"} for g in gs])}
    if konu:
        alan["message_thread_id"] = konu
    pr = [f"--{s}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n".encode() for k, v in alan.items()]
    for g in gs:
        pr.append(f"--{s}\r\nContent-Disposition: form-data; name=\"{g.stem}\"; filename=\"{g.name}\"\r\nContent-Type: image/jpeg\r\n\r\n".encode() + g.read_bytes() + b"\r\n")
    return b"".join(pr) + f"--{s}--\r\n".encode(), f"multipart/form-data; boundary={s}"


def paylasilacak(ks: list[dict]) -> list[dict]:
    return [k for k in ks if k["yon"] in INSTAGRAM_YON]


def instagram_taslak(ks: list[dict]) -> str:
    """Paylaşıma hazır set → Bilal'in Telegram'ı (albüm + kopyalanacak altyazı). Instagram'a Bilal kendi eliyle koyar:
    hesap @kokpitbist (24.12 Bilal onayı); otomatik paylaşım hesabı kapattırabilir. Kapatmak: INSTAGRAM = False."""
    if not INSTAGRAM or "pytest" in sys.modules:
        return "instagram kapalı"
    ks = paylasilacak(ks)
    if not ks:
        return "instagram: SAT kartı yok"
    from takas_radar import telegram as T
    kl = instagram(ks)
    token, sohbet = T._ayar()
    masa = T._masa()
    n = len(ks)
    if n == 1:
        T.resim_gonder(kl / "1.jpg", "")
    else:
        T._istek(token, "sendMediaGroup", *album(kl, *(masa or (sohbet, None))))
    T.mesaj(f"⬆️ @kokpitbist için hazır: üstteki {n} görseli kaydet, Instagram'da tek gönderi yap. Altyazı bir sonraki mesajda, kopyala yapıştır.")
    T.mesaj((kl / "altyazi.txt").read_text(encoding="utf-8"))
    return f"instagram taslağı {n}"


def aksam(gun: str, p: dict | None = None, yolla: bool = True) -> str:
    """Dünkü kartları günlük kapanışla kesinleştirir, yarının kartlarını yazar. Aynı günün ikinci koşusu kartları yeniler, görseli yinelemez."""
    kesit: dict = {}
    ks = kartlar_kur(gun, p, kesit)
    d = _oku(DURUM, {}) or {}
    if d.get("islem_gun") and d["islem_gun"] <= gun:
        tur("18:30", d["islem_gun"], yolla=False)
        d = _oku(DURUM, {}) or {}
    ilk = d.get("sinyal_gun") != gun
    olay = d.get("olay", [])
    if ilk and ks:
        olay = olay + [{"id": f"{ks[0]['islem_gun']}-yeni", "gun": gun, "an": dt.datetime.now().strftime("%H:%M"), "kart": ks[0]["id"], "tur": "yeni", "sesli": True,
                        "baslik": f"Yarının kartları: {ozet(ks).split('için ')[-1]}", "metin": " · ".join(f"{k['hs']} {'AL' if k['yon'] > 0 else 'SAT'} {tr(k['kapanis'])}" for k in ks)}]
    from akd30_viop import sonraki_seans
    yeni = {"sinyal_gun": gun, "islem_gun": ks[0]["islem_gun"] if ks else sonraki_seans(dt.date.fromisoformat(gun)).isoformat(), "kartlar": ks, "olay": olay[-20:]}
    try:
        aksam_kaydet(gun, yeni["islem_gun"], kesit, ks)
    except OSError:
        pass
    if yolla:   # görsel yalnız bir kez; hata kartı durdurmaz
        gs = "görsel atlandı"
        if ilk and ks:
            try:
                gs = telegram(ks)
            except Exception as e:  # noqa: BLE001
                gs = f"görsel {type(e).__name__}"
            try:
                gs += " · " + instagram_taslak(ks)
            except Exception as e:  # noqa: BLE001
                gs += f" · instagram {type(e).__name__}"
        return f"kart {len(ks)} · {gs} · site {gonder(yaz(yeni, dt.datetime.now().strftime('%H:%M')))}"
    yaz(yeni, dt.datetime.now().strftime("%H:%M"))
    return f"kart {len(ks)} (gönderilmedi)"


def tur(an: str, gun: str | None = None, yolla: bool = True) -> str:
    """Canlı tur (akd30_canli). Kart yoksa ya da bugüne ait değilse sessiz."""
    gun = gun or dt.date.today().isoformat()
    d = _oku(DURUM, {}) or {}
    if d.get("islem_gun") != gun:
        return "kart -"
    acik = seans_mi(gun, an, gun)
    if not d.get("kartlar"):   # kartsız günde yalnız seans açılınca ve kapanınca yazılır
        if bool((_oku(CIKTI, {}) or {}).get("seans")) == acik:
            return "kart -"
        s = yaz(d, an, acik)
        return "kart yok" + (f" · site {gonder(s)}" if yolla else "")
    fj = _oku(ANLIK / gun / "fiyat_1dk.json", {}) or {}
    onc, son_an, yeni, olay = fj.get("onceki") or {}, kapanis_ani(gun), [], list(d.get("olay", []))
    for k in d["kartlar"]:
        dk = dakikalar(gun, k["hs"], fj)
        o = onc.get(k["hs"])
        y = ilerlet(k if k["durum"] in BITTI else {**k, "durum": "bekliyor", "giris": k["kapanis"]}, dk, an, o if isinstance(o, (int, float)) else None, son_an)
        if y["durum"] not in BITTI or k["durum"] not in BITTI:
            y["m5"] = mum5(dk) or None
        olay += [x for x in olaylar(k, y, an) if x["id"] not in {q["id"] for q in olay}]
        yeni.append(y)
    d.update(kartlar=yeni, olay=olay[-20:])
    kaydet(yeni)
    s = yaz(d, an, acik)
    return f"kart {s['ozet']}" + (f" · site {gonder(s)}" if yolla else "")


if __name__ == "__main__":
    a = sys.argv[1:] or ["goster"]
    if a[0] == "aksam":
        print(aksam(a[1], yolla="--yollama" not in a))
    elif a[0] == "tur":
        print(tur(dt.datetime.now().strftime("%H:%M"), yolla="--yollama" not in a))
    elif a[0] == "instagram":   # yalnız dosya hazırlar
        print(instagram(paylasilacak((_oku(DURUM, {}) or {}).get("kartlar") or [])))
    elif a[0] == "dene":
        for k in kartlar_kur(a[1]):
            y = ilerlet(k, dakikalar(k["islem_gun"], k["hs"]), "18:30")
            print(k["hs"], "AL" if k["yon"] > 0 else "SAT", k["giris_metin"], "stop", k["stop"], "hedef", k["hedef"], "→", y["durum_metin"], y.get("sonuc"), k["neden"])
    else:
        print(json.dumps({k: v for k, v in (_oku(CIKTI, {}) or {}).items() if k != "kartlar"}, ensure_ascii=False)[:1500])
