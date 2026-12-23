"""B06 yeni oyuncu + B16 takas teyidi: YALNIZ OLGU satırları (17.12.2026, Bilal: "B16 ve B06 rozetini yalnız olgu yap").

İki ön kayıt G testinde BELİRSİZ çıktı: B16 (onkayit/AKD30-B16-TAKAS-1712) D +87 bp, NW t 1,80 < 2,879; B06
(onkayit/AKD30-B06-YENIOYUNCU-1712) D +52 bp, NW t 1,73 < 2,884. Kartların 'Kullanım' maddesi: BELİRSİZ/RED'de rozet/satır
YALNIZ OLGU olarak gösterilir, getiri iddiası taşımaz. Bu dosya olguyu kartların tanımıyla üretir; fiyat ve getiri okumaz.

- yeni_oyuncu (B06): T günü ilk 3 net alıcıdan (net lot sırası) biri, o hissede önceki 60 AKD gününün hiçbirinde ilk 5 net
  alıcıda değilse. olcu_b06.akd_yapisi + hisse_gun (G tanımı birebir; (gün, hisse) SON dosya kuralı, tüm veri).
- takas (B16): T günü en büyük net alıcı yüksek saklama kurumuysa (olcu_b16.YB, β ≥ ,75): Δtakas(T+2) / AKD net lot;
  ≥ 0,5 teyitli. Δtakas olcu_b16.takas_zinciri ile (a) T+2 takas geçmişi, (b) Fintables takas dosyası, (c) sonraki
  takas dosyası; T+2 takası henüz yoksa satır yazılmaz.

- hedef_dagitim (B18, 17.12 O30 hakem DÜŞÜR → yalnız olgu): bir kurum T günü (yayın günü; tatilde yayın → sonraki işlem
  günü) bir hisse için olumlu tavsiyeli hedef fiyat raporu yayınlamış ve aynı gün kendi AKD'sinde o hissede net SATICI,
  satıcılar arasında ilk 5'te (B18_SIRA).
  Rapor kaynağı veri/b18_anlik (son tam görüntü + fark.jsonl yeni/revizyon: sonradan ezilen rapor da kalır). Kurum
  eşleme Fintables kodu = AKD kodu, istisna SNK→BLS. Hat 20:30'da koşar; aksam.cmd'de akd30_pano'dan önce.

Çıktı satırı: {hisse, gun, tur: 'yeni_oyuncu'|'takas'|'hedef_dagitim', metin (çip), aciklama (ipucu), …ham alanlar}. akd30_pano.py
yazar → akd30_pano/olgu.json → akd30-kopyala → /arsiv/akd30/olgu.json → /akd30 10 gün paneli, kesik çerçeveli çip.
sinyal.json'a YAZILMAZ: orada kart noktası (kp-sg) ve takas-akd/piyasa sayfalarında 'ipucu' dili yanar.
Geri alma: bu dosya + akd30_pano.py 'olgu' bloğu + PORTAL akd30.js / akd30-kopyala.mjs / iki HTML'deki 'olgu' satırları.
"""
from __future__ import annotations

import bisect
import datetime as dt
import glob
import gzip
import json
import os
import sys
from pathlib import Path

import hak_orani as hak
import olcu_b06 as b06
import olcu_b16 as b16

DEGIL = "Olgu, sinyal değil."
NOT_B06 = ("Ön kayıtlı test (B06, 17.12): getiri farkı kanıt eşiğini geçmedi (BELİRSİZ); getiri iddiası yok, "
           "al-sat kuralı değil.")
NOT_B16 = ("Ön kayıtlı test (B16, 17.12): teyitli ile teyitsiz arasında getiri farkı kanıt eşiğini geçmedi (BELİRSİZ); "
           "getiri iddiası yok, al-sat kuralı değil.")
NOT_B18 = ("Ön kayıt açılmadı (B18, 17.12): yeterli ileri veri 2029'dan önce birikmiyor ve rapor sonrası olağan fiyat "
           "hareketinden ayrıştırılamıyor; getiri iddiası yok, al-sat kuralı değil.")
NOT_B12 = ("Ön kayıtlı test yok (B12, 17.12): bireysel pay değişimi yalnız bağlam; perakende alıcı/satıcı kuralı daha önce "
           "denendi ve tutmadı (kopya #85 RED); getiri iddiası yok, al-sat kuralı değil.")
B12_KOK = Path(os.environ.get("AKD30_B12_KOK", str(Path(__file__).resolve().parent.parent / "veri" / "b12_bireysel")))
B12_PENCERE = 5      # takas günü (5 işlem günü)
B12_GECMIS = 250     # eşik penceresi: hissenin önceki 250 takas günü (nedensel)
B12_ASGARI = 200     # eşik için en az gözlem
B12_DILIM = 0.98     # |Δ5| bu dilimi aşarsa satır (2026: ≈0,28 satır/gün BIST30; %99 → 0,19)
B12_TABAN = 0.5      # puan; düşük paylı hissede (VAKBN %1,8) mikro gürültü çip olmasın
B18_KOK = Path(os.environ.get("AKD30_B18_KOK", str(Path(__file__).resolve().parent.parent / "veri" / "b18_anlik")))
B18_OLUMLU = {"al": "AL", "guclu_al": "güçlü AL", "endeks_ustu": "endeks üstü getiri", "endeks_uzeri": "endeks üstü getiri",
              "ekle": "ekle", "outperform": "endeks üstü getiri"}
B18_ISTISNA = {"SNK": "BLS"}          # Fintables kodu → AKD kodu (b18_G_dondur.py ile aynı)
B18_BOS = (None, "", "NULL", "null", "None")
B18_SIRA = 5   # yalnız satıcılar arasında ilk 5 (B06 'ilk 5' ölçüsü): 10.-21. sıradaki %0,0'lık satış dağıtım değil (O30 kuru koşu)
KAYNAK = {"a": "T+2 takas geçmişi", "b": "Fintables T+2 takas tablosu", "c": "sonraki günün takas geçmişi (T+2 satırı)"}
GUN_AD = ("Pzt", "Sal", "Çar", "Per", "Cum", "Cmt", "Paz")


def _ad(kod: str) -> str:
    try:
        from takas_radar.kurum_adi import kisa_ad30
        return kisa_ad30(kod) or kod
    except Exception:  # takas_radar yolu yoksa (test) kod kalır
        return kod


def _lot(x: float) -> str:
    x = abs(x)
    if x >= 1e6:
        return f"{x / 1e6:.1f} mn".replace(".", ",")
    if x >= 1e3:
        return f"{x / 1e3:.0f} bin"
    return f"{x:.0f}"


def _yuzde(x: float) -> str:
    v = x * 100
    s = f"{v:.1f}" if abs(v) < 10 else f"{v:.0f}"
    return ("%" + s).replace(".", ",").replace("%-", "%−")


def _gun(d: str) -> str:
    g = dt.date.fromisoformat(d)
    return f"{GUN_AD[g.weekday()]} {g.day}.{g.month:02d}"


def akd_yukle(hisseler, raw: Path | None = None) -> dict:
    """{(gün, hisse): [(kod, net_lot, işlem_lot|None)]}: kartların yükleyicisi (olcu_b16.akd_yukle; JSON'da (gün, hisse) SON
    dosya, JSON'da olmayan gün CSV'den). Dondurma yok: olgu en güncel veriyle."""
    raw = b16.RAW if raw is None else raw
    js = []
    for h in sorted(hisseler):
        js += glob.glob(f"{raw}/akd/{h}_akd_*.json")
    akd, _ = b16.akd_yukle(js, b16.AKD_CSV)
    return akd


def gecmis_indeks(hisseler, raw: Path | None = None) -> dict:
    raw = b16.RAW if raw is None else raw
    out = {}
    for h in hisseler:
        out[h] = {}
        for f in sorted(glob.glob(f"{raw}/gecmis/{h}_gecmis_*.json")):
            t = b16._tarih(f)
            out[h][f"{t[:4]}-{t[4:6]}-{t[6:]}"] = f
    return out


def yeni_oyuncu(akd: dict, gunler, hisseler) -> list[dict]:
    """B06 olgusu: hisse_gun durumu 'B' olan (sıra ≤ 3 yeni oyuncusu olan) her hisse-gün için bir satır."""
    Y = b06.akd_yapisi(akd, hisseler)
    endeks = b06.ENDEKS_G | b06.ENDEKS_I
    out = []
    for h in hisseler:
        for T in gunler:
            if T in b06.HARIC_T or T not in Y["ci"]:
                continue
            x = b06.hisse_gun(Y, h, T)
            if x["durum"] != "B":
                continue
            yeni = [y for y in x["yeni"] if y["sira"] <= b06.BAYRAK_SIRA]
            adlar = [_ad(y["kurum"]) for y in yeni]
            parca = []
            for y, a in zip(yeni, adlar):
                p = f"{a} {y['sira']}. sırada, net {_lot(y['net_lot'] * hak.lot_kat(h, T, gunler[-1]))} lot"
                if y.get("hacim_payi_akd"):
                    p += f", işlem hacmine oranı {_yuzde(y['hacim_payi_akd'])}"
                parca.append(p)
            ac = (f"{DEGIL} {', '.join(adlar)} bu hissede önceki 60 AKD gününün hiçbirinde ilk 5 net alıcıda değildi; "
                  f"{_gun(T)}: {'; '.join(parca)}.")
            if T in endeks:
                ac += " Bu gün endeks dengeleme günü: yeni alıcı çoğu zaman pasif fon akışıdır."
            out.append({"hisse": h, "gun": T, "tur": "yeni_oyuncu", "metin": "Yeni oyuncu · " + ", ".join(adlar),
                        "aciklama": ac + " " + NOT_B06,
                        "kurum": [y["kurum"] for y in yeni], "sira": [y["sira"] for y in yeni]})
    return out


def takas_teyidi(akd: dict, gunler, hisseler, takvim: list[str], gidx: dict, bugun: str, raw: Path | None = None) -> list[dict]:
    """B16 olgusu: en büyük net alıcı YB kurumuysa ve T+2 takası okunabiliyorsa bir satır (teyitli ya da teyitsiz)."""
    raw = b16.RAW if raw is None else raw
    ix = {d: i for i, d in enumerate(takvim)}
    arife = b16.arife_T(takvim, tuple(h for h in b16.ARIFE_H_G + b16.ARIFE_H_I if h in ix))
    onb, out = {}, []
    for h in hisseler:
        for T in gunler:
            if T in b16.HARIC_T or T in arife or T not in ix or ix[T] + 4 >= len(takvim):
                continue
            kod, x, d0 = b16.ust_alici(akd.get((T, h)) or [])
            if d0 or kod not in b16.YB:
                continue
            i = ix[T]
            T1, T2, T4 = takvim[i + 1], takvim[i + 2], takvim[i + 4]
            if hak.lot_kat(h, T, T4) != 1:        # 24.12: arada bedelsiz var, bakiye yeni payla şişer; teyit ölçülemez
                continue
            lk = hak.lot_kat(h, T, gunler[-1])
            z = b16.takas_zinciri(h, kod, T1, T2, T4, gidx, raw, bugun, onb)
            if z["durum"] != "ok":
                continue
            oran = z["delta"] / x
            teyit = z["delta"] >= b16.TEYIT_ORAN * x
            a = _ad(kod)
            ac = (f"{DEGIL} {_gun(T)} en büyük net alıcı {a} (yüksek saklama kurumu): net {_lot(x * lk)} lot. {_gun(T2)} takasında "
                  f"(T+2) {a} bakiyesi {'+' if z['delta'] >= 0 else '−'}{_lot(z['delta'] * lk)} lot değişti; saklamada kalan pay "
                  f"{_yuzde(oran)} (%50 ve üstü = teyitli). Kaynak: {KAYNAK[z['kaynak']]}.")
            out.append({"hisse": h, "gun": T, "tur": "takas", "metin": f"Takas {'teyitli' if teyit else 'teyitsiz'} · {a} {_yuzde(oran)}",
                        "aciklama": ac + " " + NOT_B16, "kurum": kod, "oran": round(oran, 3), "teyit": bool(teyit),
                        "T2": T2, "kaynak": z["kaynak"]})
    return out


def b18_raporlar(kok: Path | None = None) -> list[dict]:
    """veri/b18_anlik: son tam görüntünün satırları + fark.jsonl'deki yeni/revizyon kayıtları (ezilen eski rapor da kalsın).
    Hat yoksa boş liste."""
    kok = B18_KOK if kok is None else kok
    out: list[dict] = []
    gz = sorted((kok / "anlik").glob("*.json.gz")) if (kok / "anlik").exists() else []
    if gz:
        with gzip.open(gz[-1], "rt", encoding="utf-8") as f:
            g = json.load(f)
        out += list(g.values()) if isinstance(g, dict) else list(g)
    fy = kok / "fark.jsonl"
    if fy.exists():
        for s in fy.read_text(encoding="utf-8").splitlines():
            if not s.strip():
                continue
            x = json.loads(s)
            if x.get("tur") in ("yeni", "revizyon") and isinstance(x.get("yeni"), dict):
                out.append(x["yeni"])
    return out


def _utc_tsi(s: str) -> dt.datetime:
    """Fintables yayın damgası UTC ('...Z') → TSİ (b18_sayim.utc_tsi ile aynı)."""
    u = dt.datetime.fromisoformat(str(s).strip().replace("Z", "+00:00"))
    if u.tzinfo is not None:
        u = u.astimezone(dt.timezone.utc).replace(tzinfo=None)
    return u + dt.timedelta(hours=3)


def _tl(x) -> str:
    v = float(x)
    return (f"{v:,.2f}".replace(",", " ").replace(".", ",").replace(" ", ".")) + " TL"


def hedef_dagitim(akd: dict, gunler, hisseler, takvim: list[str], raporlar: list[dict]) -> list[dict]:
    """B18 olgusu: olumlu tavsiyeli hedef raporu günü (T) raporu veren kurum kendi AKD'sinde o hissede net satıcı.
    T = yayın gününe eşit ya da sonraki ilk işlem günü. Aynı (hisse, kurum, T) için en erken rapor."""
    gs, hs, tk = set(gunler), set(hisseler), sorted(takvim)
    sec: dict = {}
    for r in raporlar:
        tav = str(r.get("tavsiye") or "").strip().lower()
        h, k, y = r.get("hisse_senedi_kodu"), r.get("araci_kurum_kodu"), r.get("yayin_tarihi_europe_istanbul")
        if tav not in B18_OLUMLU or h not in hs or k in B18_BOS or y in B18_BOS:
            continue
        try:
            tsi = _utc_tsi(y)
        except (TypeError, ValueError):
            continue
        i = bisect.bisect_left(tk, tsi.date().isoformat())
        if i >= len(tk) or tk[i] not in gs:
            continue
        T, kod = tk[i], B18_ISTISNA.get(k, k)
        a = (h, kod, T)
        if a not in sec or tsi < sec[a][0]:
            sec[a] = (tsi, tav, r)
    out = []
    for (h, kod, T), (tsi, tav, r) in sec.items():
        satir = akd.get((T, h)) or []
        net = {s[0]: s[1] for s in satir}
        if net.get(kod) is None or net[kod] >= 0:
            continue
        saticilar = sorted((s for s in satir if s[1] < 0), key=lambda s: s[1])
        sira = 1 + [s[0] for s in saticilar].index(kod)
        if sira > B18_SIRA:
            continue
        isl = [s[2] for s in satir]
        hac = sum(isl) / 2 if isl and all(x is not None for x in isl) else None
        ad = _ad(kod)
        saat = tsi.strftime("%H:%M")
        if tsi.date().isoformat() < T:
            zaman = f"Rapor işlem günü dışında ({_gun(tsi.date().isoformat())} {saat}) yayınlandı: satış rapordan sonraki ilk seansta."
        elif saat < "09:55":
            zaman = f"Rapor seans açılmadan ({saat}) yayınlandı: satışın tamamı rapordan sonra."
        elif saat > "18:10":
            zaman = f"Rapor seans kapandıktan sonra ({saat}) yayınlandı: satış rapordan önce yapıldı."
        else:
            zaman = f"Rapor seans içinde ({saat}) yayınlandı: günün AKD'si raporun öncesini ve sonrasını birlikte içerir."
        hedef = r.get("hedef_fiyat")
        try:
            hedef = float(hedef) * hak.olcek(h, T, gunler[-1]) if hedef not in B18_BOS else hedef
            hedef_s = f", hedef {_tl(hedef)}" if hedef not in B18_BOS else ""
        except (TypeError, ValueError):
            hedef_s = ""
        mp = str(r.get("model_portfoyde") or "").lower() == "true"
        pay = f", işlem hacmine oranı {_yuzde(abs(net[kod]) / hac)}" if hac else ""
        ac = (f"{DEGIL} {ad} {_gun(T)} {h} için '{B18_OLUMLU[tav]}' tavsiyeli rapor yayınladı{hedef_s}"
              f"{' (model portföyünde)' if mp else ''}. Aynı gün kendi AKD'sinde bu hissede net satıcıydı: "
              f"{_lot(net[kod] * hak.lot_kat(h, T, gunler[-1]))} lot, satıcılar arasında {sira}. sırada{pay}. {zaman}")
        out.append({"hisse": h, "gun": T, "tur": "hedef_dagitim", "metin": f"Hedef AL · {ad} net satıcı",
                    "aciklama": ac + " " + NOT_B18, "kurum": kod, "tavsiye": tav, "net_lot": net[kod], "sira": sira,
                    "yayin_tsi": tsi.isoformat(timespec="minutes"),
                    "hedef": float(hedef) if hedef_s else None, "model_portfoy": mp})
    return out


def b12_seri(kok: Path | None = None) -> dict:
    """veri/b12_bireysel/seri.csv → {hisse: [(takas tarihi, bireysel oran %)]} (tarih artan). Dosya yoksa {}."""
    yol = (B12_KOK if kok is None else Path(kok)) / "seri.csv"
    out: dict = {}
    if not yol.exists():
        return out
    with open(yol, encoding="utf-8") as f:
        next(f, None)
        for satir in f:
            p = satir.strip().split(",")
            if len(p) == 3:
                try:
                    out.setdefault(p[0], []).append((p[1], float(p[2])))
                except ValueError:
                    continue
    for h in out:
        out[h].sort()
    return out


def _dilim(xs: list[float], q: float) -> float:
    """Doğrusal aradeğerli yüzdelik (pandas/numpy 'linear' ile aynı)."""
    s = sorted(xs)
    k = (len(s) - 1) * q
    a = int(k)
    return s[a] if a + 1 >= len(s) else s[a] + (s[a + 1] - s[a]) * (k - a)


def _puan(x: float) -> str:
    return f"{x:+.1f}".replace(".", ",").replace("-", "−")


def _takas_takvimi(takvim: list[str]):
    """Takas günü ↔ işlem günü eşlemesinin tek kaynağı takas_radar.takvim (arifede borsa açık, takas yok; 24.12)."""
    try:
        from takas_radar.takvim import Takvim
    except ModuleNotFoundError:      # pano dışından (test, elle koşu) çağrılınca yol eklenmemiş olabilir
        sys.path.append(str(Path(os.environ.get("TAKAS_KOK", "C:/dev/takas-analiz"))))
        from takas_radar.takvim import Takvim
    return Takvim(takvim)


def bireysel_pay(gunler, hisseler, takvim: list[str], seri: dict) -> list[dict]:
    """B12 olgusu: bireysel takas payının 5 takas günlük değişimi (puan) hissenin önceki 250 günündeki |Δ5| dağılımının
    %98 dilimini (ve 0,5 puanı) aşarsa, son 5 günde aşmamışsa (ilk geçiş) bir satır. Takas tarihi D = T+2 (ölçüldü 17.12:
    Δpay ile Citi+Deutsche+fon saklama Δ'sı aynı takas etiketinde ort. korelasyon −0,49, 30/30 negatif) → satır AKD günü
    T = D takasının içerdiği son işlem günü (arife çevresinde 2 değil 3-4 işlem günü geri). Fiyat/getiri okumaz."""
    ix = {d: i for i, d in enumerate(takvim)}
    tk = _takas_takvimi(takvim)
    islem = lambda d: tk.son_islem(d).date().isoformat()  # noqa: E731
    gs = set(gunler)
    out = []
    for h in hisseler:
        s = seri.get(h) or []
        tar = [t for t, _ in s]
        val = [v for _, v in s]
        d5 = [None] * len(s)
        for i in range(B12_PENCERE, len(s)):
            d5[i] = val[i] - val[i - B12_PENCERE]
        ust = [False] * len(s)
        for i in range(len(s)):
            if d5[i] is None:
                continue
            gecmis = [abs(x) for x in d5[max(0, i - B12_GECMIS):i] if x is not None]
            if len(gecmis) < B12_ASGARI:
                continue
            esik = max(_dilim(gecmis, B12_DILIM), B12_TABAN)
            ust[i] = abs(d5[i]) > esik
            if not ust[i] or any(ust[max(0, i - B12_PENCERE):i]):
                continue
            D = tar[i]
            if D not in ix or ix[D] < 2:
                continue
            T = islem(D)
            if T not in gs:
                continue
            D0 = tar[i - B12_PENCERE]                      # değişim bu tablodan D'ye: ilk yeni işlem günü = onun son gününden sonraki
            Tbas = takvim[ix[islem(D0)] + 1] if D0 in ix and ix[D0] >= 2 and islem(D0) in ix else None
            yon = "bireysele" if d5[i] > 0 else "kurumsala (fon, yabancı, blok)"
            v1 = lambda x: f"{x:.1f}".replace(".", ",")  # noqa: E731
            ac = (f"{DEGIL} {_gun(Tbas) + '–' if Tbas and Tbas != T else ''}{_gun(T)} işlemleri ({_gun(D)} takası, T+2): "
                  f"bireysel yatırımcı takas payı %{v1(val[i - B12_PENCERE])} → %{v1(val[i])}, {_puan(d5[i])} puan; lot "
                  f"{yon} geçti. Bu hissenin önceki {len(gecmis)} takas gününde 5 günlük değişimlerin %{round((1 - B12_DILIM) * 100)}'lik "
                  f"ucunda (eşik {v1(esik)} puan). Kaynak: Fintables MKK bireysel/kurumsal takas oranı.")
            out.append({"hisse": h, "gun": T, "tur": "bireysel_pay", "metin": f"Bireysel pay 5g {_puan(d5[i])} puan",
                        "aciklama": ac + " " + NOT_B12, "takas": D, "once": round(val[i - B12_PENCERE], 2),
                        "sonra": round(val[i], 2), "delta": round(d5[i], 2), "esik": round(esik, 2)})
    return out


def uret(gunler, hisseler, gercek_takvim, bugun: str | None = None) -> list[dict]:
    """gunler: pano günleri (olgu bu günler için); gercek_takvim: gerçekleşen XU030 işlem günleri (sonrası öngörü)."""
    bugun = bugun or dt.date.today().isoformat()
    hisseler = [h for h in hisseler if h != "XU030"]
    akd = akd_yukle(hisseler)
    takvim = b16.takvim_birlesik([d for d in gercek_takvim if d <= bugun],
                                 (dt.date.fromisoformat(max(bugun, gunler[-1])) + dt.timedelta(days=30)).isoformat())
    out = yeni_oyuncu(akd, gunler, hisseler) + takas_teyidi(akd, gunler, hisseler, takvim, gecmis_indeks(hisseler), bugun)
    try:   # B18 hattı bozuksa öbür olgular yine yazılsın
        out += hedef_dagitim(akd, gunler, hisseler, takvim, b18_raporlar())
    except Exception as e:  # noqa: BLE001
        print("olgu b18 HATA", type(e).__name__, str(e)[:200])
    try:   # B12 serisi yoksa/bozuksa öbür olgular yine yazılsın
        out += bireysel_pay(gunler, hisseler, takvim, b12_seri())
    except Exception as e:  # noqa: BLE001
        print("olgu b12 HATA", type(e).__name__, str(e)[:200])
    out.sort(key=lambda r: (r["gun"], r["hisse"], r["tur"]))
    return out


if __name__ == "__main__":   # deneme: son 10 pano günü için sayım (yazmaz)
    import json
    import sys
    import evren
    P = Path(os.environ.get("TAKAS_KOK", "C:/dev/takas-analiz")) / "data/raw/akd30_pano"
    oz = json.load(open(P / "gun_ozet.json", encoding="utf-8"))
    gl = sorted({r["gun"] for r in oz})
    fy = json.load(open(Path(__file__).resolve().parent / "akd30_fiyat.json", encoding="utf-8"))
    r = uret(gl, list(evren.BIST30), sorted(fy["XU030"]), sys.argv[1] if len(sys.argv) > 1 else None)
    from collections import Counter
    print(len(r), Counter((x["tur"], x.get("teyit")) for x in r))
    for x in r[-6:]:
        print(x["gun"], x["hisse"], x["metin"], "|", x["aciklama"][:160])
