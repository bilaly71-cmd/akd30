"""Gün içi AKD'yi portala (Kokpit /akd30) taşır: anlik.json + anlik_ozet.json -> POST /api/akd30/anlik (worker KV'ye yazar).

Site her dakika yeniden yayınlanmaz; worker (C:/dev/PORTAL/src/akd30.js) tek KV anahtarına yazar, sayfa 60 sn'de bir okur.
Sır: .env AKD30_YAZ_ANAHTAR (worker'daki secret AKD30_YAZ ile aynı; koda/log'a yazılmaz). Adres: .env AKD30_PORTAL_URL
(varsayılan https://portal.bilaly71.workers.dev). Hata döngüyü DURDURMAZ: False döner, çağıran tek satır loglar.
Elle: C:/dev/takas-analiz/.venv/Scripts/python.exe C:/dev/akd30/araclar/akd30_portal.py
"""
from __future__ import annotations

import datetime as dt
import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path

AKD = Path(__file__).resolve().parents[1]   # bu depo (kod)
KOK = Path(__import__("os").environ.get("TAKAS_KOK", "C:/dev/takas-analiz"))   # veri + takas_radar paketi
CIKTI = KOK / "data/raw/akd30_pano"
ENV = KOK / ".env"
KARNE_N = 30
MN = 1e6


def _env(ad: str, vars_: str = "") -> str:
    if os.environ.get(ad):
        return os.environ[ad].strip()
    if ENV.exists():
        for s in ENV.read_text(encoding="utf-8").splitlines():
            if s.startswith(ad + "="):
                return s.split("=", 1)[1].strip().strip('"')
    return vars_


# 23.12.2026: bölüm hatası yutuluyor, sayfa eksik gidip tur "başarılı" sayılıyordu. Düşen bölüm tur satırına
# " | portal_<bölüm> <Hata>" diye yazılır (akd30_canli -> dusen_satiri), akd30_nabiz log deseni 3 kez görünce uyarır.
_DUSEN: dict[str, str] = {}


def _dusen(bolum: str, e: BaseException) -> None:
    if not isinstance(e, OSError):            # dosya henüz üretilmemiş olabilir (sabah ilk tur, gün sonu özeti): arıza değil
        _DUSEN[bolum] = type(e).__name__


def dusen_satiri() -> str:
    return "".join(f" | portal_{k} {v}" for k, v in sorted(_DUSEN.items()))


def ta_bolge_yuk(gun: str | None, n: int = 4) -> dict | None:
    """08.11: ta_bolge.json → {hisse: [{tur,yon,tf,lo,hi,guc,durum}]} fiyata en yakın n bölge. Fiyat: bugünün son 1 dk kapanışı,
    yoksa bölge dosyasındaki fiyat. durum: fiyat bölgeyi yönünün tersine geçtiyse "kırıldı". Hata/yok → None (sayfa çizmez)."""
    try:
        b = json.loads((CIKTI / "ta_bolge.json").read_text(encoding="utf-8"))
        if gun and b.get("gun") != gun:
            return None
        try:
            f1 = json.loads((KOK / "data/raw/anlik" / b["gun"] / "fiyat_1dk.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            f1 = {}
        out = {}
        for h, v in (b.get("hisseler") or {}).items():
            seri = (f1.get("f") or {}).get(h) or {}   # 10.12: dosya {"f": {hisse: {dk: fiyat}}}; eskiden f1.get(h) hep boştu
            p = seri[max(seri)] if seri else v.get("fiyat")
            if not p:
                continue
            bl = sorted(v.get("bolgeler") or [], key=lambda z: 0 if z["lo"] <= p <= z["hi"] else min(abs(p - z["lo"]), abs(p - z["hi"])))
            out[h] = [{"tur": z.get("tur"), "yon": z.get("yon"), "tf": z.get("tf"), "lo": z["lo"], "hi": z["hi"], "guc": z.get("guc"),
                       "durum": "kırıldı" if (z.get("yon") == "long" and p < z["lo"]) or (z.get("yon") == "short" and p > z["hi"]) else "taze"}
                      for z in bl[:n]]
        return out or None
    except Exception as e:  # noqa: BLE001
        _dusen("ta_bolge", e)
        return None


def _dk(s: str) -> int:
    return int(s[:2]) * 60 + int(s[3:5])


def m5_yuk(gun: str | None, kodlar: list[str] | None = None) -> dict | None:
    """10.12: alarm detay paneli mini grafiği. fiyat_1dk.json (Fintables udf 1 dk, gerçek zamanlı) → 5 dk mum.
    Anahtar = 1 dk mumun BİTİŞ dakikası ("10:01" = 10:00-10:01) → 5 dk mumun başlangıcı floor((bitiş−1)/5)·5.
    ohl (akd30_canli 10.12 sonrası) varsa gerçek açılış/tepe/dip; yoksa kapanışlardan (açılış = önceki kapanış, tepe/dip
    kapanışların uçları; fitil eksik olabilir → "y": 0). Biçim {"adim": 5, "h": {KOD: {"t0": "10:00", "y": 1|0, "b": [[o,h,l,c]|null]}}}.
    Hata/yok → None (sayfa "grafik verisi yok" der)."""
    if not gun:
        return None
    try:
        f1 = json.loads((KOK / "data/raw/anlik" / gun / "fiyat_1dk.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    F, OHL = f1.get("f") or {}, f1.get("ohl") or {}
    out = {}
    for k in (kodlar if kodlar is not None else list(F)):
        seri = F.get(k)
        if not seri:
            continue
        ohl = OHL.get(k) or {}
        bars: dict[int, list] = {}
        onceki = None
        for an in sorted(seri):
            c = seri[an]
            if c is None:
                continue
            b = (_dk(an) - 1) // 5 * 5
            x = ohl.get(an)
            o, h, l = (x if isinstance(x, list) and len(x) == 3 and None not in x else (onceki if onceki is not None else c, c, c))
            h, l = max(h, o, c), min(l, o, c)
            m = bars.get(b)
            if m is None:
                bars[b] = [o, h, l, c]
            else:
                m[1], m[2], m[3] = max(m[1], h), min(m[2], l), c
            onceki = c
        if not bars:
            continue
        t0, t1 = min(bars), max(bars)
        out[k] = {"t0": f"{t0 // 60:02d}:{t0 % 60:02d}", "y": 1 if ohl else 0,
                  "b": [[round(v, 4) for v in bars[t]] if t in bars else None for t in range(t0, t1 + 5, 5)]}
    return {"adim": 5, "h": out} if out else None


# 13.11 (U6): canlı gövde hafif + ağır. Ağır = yakin (yakın izleme) + pencere.p (1/5/15/20/30/60 dk kart/ısı/piyasa)
# + pencere.skor'un dilim anahtarları (g hariç). Sayfa ağırı yalnız onu kullanan bölüm açıkken çeker (dilim seçili, kurum odası,
# yakın izleme, yüzen pencere). Hafif pencere.p yalnız {w: {bas, bit}} (dilim düğmeleri) + p['5'].kart ("Şimdi" şeridi her zaman).
AGIR_P_KALAN = {"5": ("kart",)}
# 16.11 (S6 bütçe): hafif gövde 40 KB gzip bütçesi. Hafifte son HAFIF_ALARM alarm kalır (sayfa son olayları ve ham "?"
# metnini buradan okur), eskiler agir["alarmlar_eski"]'ne taşınır — veri kaybı yok. Fırsat defterinin işlem satırları
# (firsat.gunici.defter.satir) ağıra gider; özet (defter.ozet) hafifte kalır, sayfa satırları defter bölümü açılınca çeker.
HAFIF_ALARM = 20
HAFIF_BUTCE = 40960   # 40 KB gzip; aşarsa bol() sırayla alarm kırpar, sonra devir/mg'yi ağıra atar (hepsi agir'de kalır)
HAFIF_DEFTER_SATIR = 3   # 18.11 (şef): T3-4 bunu 0'a çekip 757 B gzip kazanmıştı, geri alındı. Sebep: akd30.js'teki
#   AG.lazim() (153 ve 2178) defter sekmesini saymıyor → yalnız Defter'i açan kullanıcıda ağır gövde hiç inmiyor ve
#   defterCiz (akd30-firsat.js:152) satır boş olunca "Henüz kayıtlı öneri yok" yazıyor. Bütçede 4.487 B pay varken
#   757 B için kullanıcıya yanlış cümle gösterilmez. AG.lazim() defter sekmesini sayar hale gelirse 0'a dönülebilir.

# ---------------------------------------------------------------- 17.11 (T3-4, Omurga): ön yüz hesap yapmaz, sunucu hesaplar
# Tazelik eşikleri: canlı döngü 5 dk'da bir yazar → ≤3 dk normal gecikme ("taze"); bir tur kaçmışsa ≤10 dk ("gecikmeli");
# ötesi "bayat". Varlık sebebi: 16.11'de sayfa 85 dk eski veriyle NORMAL göründü (yaş sayısı bunu imkânsız kılar).
TAZE_DK, GECIKMELI_DK = 3, 10
SEANS_BAS_DK, SEANS_BIT_DK = 9 * 60 + 55, 18 * 60 + 15   # akd30_canli.py:46 (SEANS_BAS/SEANS_BIT) ile aynı; seans dışı → "aksam"
# Kanıt sınıfı tek harfle: [#] kural (ölçülmüş: n_gun ≥ 20 + isabet ≥ %70 + fazla > maliyet) · [~] ipucu (n < 20 gün) ·
# [-] karne yok ya da güven aralığı %50'yi içeriyor (yazı-tura). Eşikler akd30_olay'dan gelir, burada sabit yazılmaz.
SNF_KURAL, SNF_IPUCU, SNF_YOK = "#", "~", "-"


_OLAY = {"m": False}


def _olay():
    """akd30_olay'ı (eşikler) tembel içe al, bir kez (canlı döngüde her çağrıda sys.path şişmesin); yoksa None."""
    if _OLAY["m"] is False:
        try:
            import sys
            yol = str(AKD / "araclar")
            if yol not in sys.path:
                sys.path.insert(0, yol)
            import akd30_olay
            _OLAY["m"] = akd30_olay
        except Exception as e:  # noqa: BLE001
            _OLAY.update(m=None, hata=type(e).__name__)
    if _OLAY["m"] is None:                    # import bir kez denenir; arıza her turda görünür kalsın
        _DUSEN["olay"] = _OLAY.get("hata", "ImportError")
    return _OLAY["m"]


def _tr(x: float, n: int = 1) -> str:
    return f"{x:,.{n}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def tazelik(gun: str | None, saat: str | None, simdi=None) -> dict | None:
    """`taz`: {s: en yeni AKD kaydının saati, yas: dakika, d: taze|gecikmeli|bayat|aksam, ss: seans içi mi}.
    Yaşı sunucu hesaplar (sayfa saat hesabı yapmaz). Seans dışında durum "aksam": veri eskiliği orada normaldir."""
    if not gun or not saat or len(saat) < 5:
        return None
    try:
        kayit = dt.datetime.strptime(f"{gun} {saat[:5]}", "%Y-%m-%d %H:%M")
    except ValueError:
        return None
    simdi = simdi or dt.datetime.now()
    yas = max(0, int((simdi - kayit).total_seconds() // 60))
    dk = simdi.hour * 60 + simdi.minute
    ss = simdi.date().isoformat() == gun and simdi.weekday() < 5 and SEANS_BAS_DK <= dk <= SEANS_BIT_DK
    durum = "taze" if yas <= TAZE_DK else "gecikmeli" if yas <= GECIKMELI_DK else "bayat"
    return {"s": saat[:5], "yas": yas, "d": durum if ss else "aksam", "ss": ss}


def _sinif(n_gun, isabet, fazla_bp, ga=None, n=None) -> str:
    """Tek kanıt kapısı (akd30_olay.etiket ile aynı eşikler, aynı sırayla); ölçüm yoksa [-]."""
    o = _olay()
    if o is None or not n_gun or not n or isabet is None:
        return SNF_YOK
    if n_gun >= o.KANIT_GUN and isabet >= o.KANIT_ISABET and fazla_bp is not None and fazla_bp > o.MALIYET_BP:
        return SNF_KURAL
    if ga and len(ga) == 2 and ga[0] is not None and ga[0] <= 50.0 <= ga[1]:
        return SNF_YOK   # aralık %50'yi içeriyor: yazı-turadan ayırt edilemiyor
    return SNF_IPUCU


def sinif_haritasi(tip_karne_: dict | None, strateji: dict | None) -> dict | None:
    """`snf`: {tip/sinyal: "#"|"~"|"-"} — sayfa yüzde karşılaştırması yapmasın. Kaynak: tip karnesi (alarm tipleri) +
    strateji.json karnesi (S1..S7: kume = gün, pct = isabet, fz = XU030'a göre fazla, puan → bp)."""
    out: dict[str, str] = {}
    for t, k in (tip_karne_ or {}).items():
        if isinstance(k, dict):
            out[t] = _sinif(k.get("n_gun"), k.get("isabet_pct"), k.get("fazla_bp"), k.get("isabet_ga"), k.get("n_alarm"))
    kr = strateji.get("karne") if isinstance(strateji, dict) else None
    for t, k in (kr or {}).items():
        if not (isinstance(k, dict) and len(t) > 1 and t[0] == "S" and t[1:].isdigit()):
            continue
        fz = k.get("fz")
        out[t] = _sinif(k.get("kume"), k.get("pct"), None if fz is None else round(fz * 100, 1), None, k.get("b"))
    return out or None


def dun_satiri(gun: str | None) -> dict | None:
    """`dun`: {g: "16.11", m: tek cümlelik olgu} — önceki iş gününde kurum neti en büyük hisse + yön.
    Kaynak: gunluk/<GUN>.json (gün sonu arşivi). Arşiv yoksa alan hiç yazılmaz (uydurma satır yok)."""
    if not gun:
        return None
    try:
        eski = sorted(p for p in (CIKTI / "gunluk").glob("*.json") if len(p.stem) == 10 and p.stem < gun)
        if not eski:
            return None
        d = json.loads(eski[-1].read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    enb = None
    for h in d.get("hisseler") or []:
        for r in (h.get("alicilar") or []) + (h.get("saticilar") or []):
            tl = r.get("tl")
            if tl is None or (enb and abs(tl) <= abs(enb[2])):
                continue
            enb = (h.get("kod"), r.get("ad") or r.get("k"), tl, h.get("deg"))
    if not enb or not enb[0] or not enb[1]:
        return None
    kod, kurum, tl, deg = enb
    m = f"{kod}: {kurum} {_tr(abs(tl) / MN, 0)} mn TL net {'aldı' if tl > 0 else 'sattı'}"
    if deg is not None:
        m += f", hisse %{_tr(abs(deg), 1)} {'arttı' if deg > 0 else 'düştü' if deg < 0 else 'yatay kapandı'}"
    g = eski[-1].stem
    return {"g": f"{g[8:10]}.{g[5:7]}", "m": m + "."}


def bol(d: dict) -> tuple[dict, dict]:
    """Eski biçim gövdeyi (yakin + tam pencere) hafif + ağır olarak böler; girdiyi değiştirmez."""
    hafif = dict(d)
    agir = {"yakin": hafif.pop("yakin", None), "p": None, "skor": None, "etki": None, "m5": hafif.pop("m5", None)}
    pen = hafif.get("pencere")
    if isinstance(pen, dict):
        pen = dict(pen)
        p = pen.get("p")
        if isinstance(p, dict):
            agir["p"] = p
            pen["p"] = {w: {k: v[k] for k in ("bas", "bit", *AGIR_P_KALAN.get(w, ())) if k in v}
                        for w, v in p.items() if isinstance(v, dict)}
        if pen.get("etki") is not None:
            agir["etki"] = pen.pop("etki")   # kart içi "alım başından beri" satırı; sayfada her okuması korumalı (yoksa satır çizilmez)
        sk = pen.get("skor")
        if isinstance(sk, dict):
            agir["skor"] = {w: v for w, v in sk.items() if w != "g"}
            pen["skor"] = {w: v for w, v in sk.items() if w == "g"}
        hafif["pencere"] = pen
    al = hafif.get("alarmlar")
    agir["alarmlar_eski"] = None
    if isinstance(al, list):
        al = hafif["alarmlar"] = _eskiden_yeniye(al)
    if isinstance(al, list) and len(al) > HAFIF_ALARM:
        agir["alarmlar_eski"] = al[:-HAFIF_ALARM]
        hafif["alarmlar"] = al[-HAFIF_ALARM:]
    # 17.11 (T3-4, ölçülen gürültü kalemleri): alarm içi `ta` alt sözlüğü hafiften çıkar (ta_akd karnesiz; sayfa
    # ayrıntıyı `a.ta` korumalı okur) → agir["alarm_ta"] = {alarm id: ta}; birlestir() geri takar, veri kaybı yok.
    agir["alarm_ta"] = None
    al = hafif.get("alarmlar")
    if isinstance(al, list) and al:
        hane, yeni_al = {}, []
        for a in al:
            if isinstance(a, dict) and a.get("ta") is not None and a.get("id"):
                hane[a["id"]] = a["ta"]
                a = {k: v for k, v in a.items() if k != "ta"}
            yeni_al.append(a)
        if hane:
            agir["alarm_ta"] = hane
            hafif["alarmlar"] = yeni_al
    # tip karnesi: ölçümü olmayan tipler (n_gun/n_alarm 0 → bütün sayıları null) hafiften çıkar; sınıfı `snf` taşıyor.
    agir["tip_karne_eski"] = None
    tk = hafif.get("tip_karne")
    if isinstance(tk, dict) and tk:
        bos = {t: k for t, k in tk.items() if not (isinstance(k, dict) and k.get("n_gun") and k.get("n_alarm"))}
        if bos:
            agir["tip_karne_eski"] = bos
            hafif["tip_karne"] = {t: k for t, k in tk.items() if t not in bos}
    agir["defter_satir"] = None
    fr = hafif.get("firsat")
    gi = fr.get("gunici") if isinstance(fr, dict) else None
    df = gi.get("defter") if isinstance(gi, dict) else None
    sat = df.get("satir") if isinstance(df, dict) else None
    if isinstance(sat, list) and len(sat) > HAFIF_DEFTER_SATIR:
        agir["defter_satir"] = sat
        fr = dict(fr); gi = dict(gi); df = dict(df)
        df["satir"] = sat[len(sat) - HAFIF_DEFTER_SATIR:] if HAFIF_DEFTER_SATIR else []
        gi["defter"] = df; fr["gunici"] = gi; hafif["firsat"] = fr
    return _butceye_indir(hafif, agir)


def _eskiden_yeniye(al: list) -> list:
    """alarmlar.json YENİDEN ESKİYE yazılır (akd30_alarm); aşağıdaki kesmeler ise sondan sayar. 16.11-23.12 arası sıra çevrilmediği için hafif
    gövdede günün en ESKİ alarmları kalıyor, yenileri telefona ve web bildirimine hiç gitmiyordu. Aynı dakikanın kendi sırası korunur."""
    def an(a) -> str:
        return str(a.get("an") or "") if isinstance(a, dict) else ""
    return sorted(al[::-1] if len(al) > 1 and an(al[0]) > an(al[-1]) else al, key=an)


def _gz(d: dict) -> int:
    import gzip
    return len(gzip.compress(_js(d), 6))


def _butceye_indir(hafif: dict, agir: dict) -> tuple[dict, dict]:
    """Hafif gövde HAFIF_BUTCE'yi aşıyorsa en az zararlı sırayla kırpar; kesilen her şey agir'e taşınır (veri kaybı yok)."""
    if _gz(hafif) <= HAFIF_BUTCE:
        return hafif, agir
    al = hafif.get("alarmlar")
    while isinstance(al, list) and len(al) > 8 and _gz(hafif) > HAFIF_BUTCE:
        kes = max(1, len(al) - 8 if len(al) - 8 < 4 else 4)
        agir["alarmlar_eski"] = al[:kes] + (agir.get("alarmlar_eski") or [])
        al = al[kes:]
        hafif["alarmlar"] = al
    for anah in ("devir", "mg"):   # kart içi ek katmanlar (dün devreden, mini grafik); sayfada okuması korumalı
        pen = hafif.get("pencere")
        if _gz(hafif) <= HAFIF_BUTCE or not (isinstance(pen, dict) and pen.get(anah) is not None):
            continue
        pen = dict(pen)
        agir[anah] = pen.pop(anah)
        hafif["pencere"] = pen
    return hafif, agir


_ESKI_WORKER = {"t": 0.0}   # yeni gövdeyi tanımayan worker görülünce eski biçime geç (5 dk sonra yeniden dene)


def _post(url: str, sir: str, govde: bytes, zaman_asimi: float) -> dict:
    istek = urllib.request.Request(url, data=govde, method="POST", headers={
        "authorization": "Bearer " + sir, "content-type": "application/json", "user-agent": "takas-analiz-akd30/1"})
    with urllib.request.urlopen(istek, timeout=zaman_asimi) as r:
        try:
            return json.loads(r.read().decode("utf-8") or "{}")
        except ValueError:
            return {}


# 16.12 A09: portal POST'una tek kısa yeniden deneme. Neden: 29 seanslık logda 24 ağ hatası (getaddrinfo 19, zaman aşımı 4, SSL EOF 1), her biri
# sitede bir dakika kaybı. Yalnız ağ hatasında (OSError/URLError; HTTPError = sunucu yanıtı, yeniden denenmez). Hata yolunda portal adımı
# en çok YENIDEN_TAVAN_SN sürer: ilk deneme 15 sn zaman aşımına düştüyse ikinci deneme yalnız kalan süre kadar, < YENIDEN_EN_AZ_SN kalırsa
# denenmez (tur bir sonraki dakikayı kaçırmasın). _ESKI_WORKER yeniden denemede değişmez. Sunucu yazıp yanıt düşmüşse bir fazla D1 yazımı
# olur (~1/gün, önemsiz). Her yeniden deneme canlı loga tek satır + günlük sayaç. Geri alma: gonder'de _post_dene → _post.
YENIDEN_BEKLE_SN = 2.0
YENIDEN_ZAMAN_SN = 8.0
YENIDEN_TAVAN_SN = 20.0
YENIDEN_EN_AZ_SN = 3.0
_YENIDEN = {"gun": "", "deneme": 0, "kurtardi": 0}
_uyu = time.sleep   # testte değiştirilir


def _ag_hatasi(e: BaseException) -> bool:
    return isinstance(e, OSError) and not isinstance(e, urllib.error.HTTPError)


def _iz(m: str) -> None:
    print(f"  portal yeniden {time.strftime('%H:%M')}: {m}", flush=True)   # akd30_canli stdout'u = canlı log


def _post_dene(url: str, sir: str, govde: bytes, zaman_asimi: float, t0: float) -> dict:
    try:
        return _post(url, sir, govde, zaman_asimi)
    except Exception as e:
        if not _ag_hatasi(e):
            raise
        gun = time.strftime("%Y-%m-%d")
        if _YENIDEN["gun"] != gun:
            _YENIDEN.update(gun=gun, deneme=0, kurtardi=0)
        gecen = time.monotonic() - t0
        sure = min(YENIDEN_ZAMAN_SN, YENIDEN_TAVAN_SN - gecen - YENIDEN_BEKLE_SN)
        if sure < YENIDEN_EN_AZ_SN:
            _iz(f"denenmedi, ilk deneme {gecen:.0f} sn sürdü ({type(e).__name__})")
            raise
        _YENIDEN["deneme"] += 1
        _uyu(YENIDEN_BEKLE_SN)
        try:
            y = _post(url, sir, govde, sure)
        except Exception as e2:
            _iz(f"{type(e).__name__} → yine {type(e2).__name__} (bugün {_YENIDEN['kurtardi']}/{_YENIDEN['deneme']} kurtarıldı)")
            raise
        _YENIDEN["kurtardi"] += 1
        _iz(f"{type(e).__name__} → tamam, {time.monotonic() - t0:.1f} sn (bugün {_YENIDEN['kurtardi']}/{_YENIDEN['deneme']} kurtarıldı)")
        return y


def karar_alanlari(gun: str | None) -> dict:
    """15.11 S2 (akd30_olay): hafif gövdeye üç anahtar. Alarm kaynağı alarm_durum.json (günün TÜM alarmları; alarmlar.json
    son 60 ile sınırlı, birleştirme eksik kalırdı). Hiçbir hata gövdeyi düşürmez."""
    bos = {"gunun_olayi": None, "olaylar": None, "tip_karne": None}
    if not gun:
        return bos
    try:
        import sys
        sys.path.insert(0, str(AKD / "araclar"))
        import akd30_olay
        try:
            d = json.loads((CIKTI / "alarm_durum.json").read_text(encoding="utf-8"))
            al = d.get("alarmlar") if d.get("gun") == gun else []
        except (OSError, ValueError):
            al = []
        return akd30_olay.alanlar(gun, al or [])
    except Exception as e:  # noqa: BLE001
        _dusen("karar", e)
        return bos


# 22.12 (Bilal: "bandı deneme etiketiyle siteye ekle"): hisse bandı (hisse_bant.py, C-AKD30-BANT-2212). Günde bir kez, 10:05'ten sonra
# hesaplanır (~1 sn), sonra bellekten; hata -> alan yok, 5 dk sonra yeniden. Yön söylemez. Geri alma: BANT = False.
BANT = True
BANT_SAAT = "10:05"
_BANT: dict = {"gun": None, "d": None, "t": 0.0}


def bant_yuk(gun: str | None, saat: str) -> dict | None:
    if not BANT or not gun or (saat or "") < BANT_SAAT:
        return None
    if _BANT["gun"] == gun and (_BANT["d"] or time.time() - _BANT["t"] < 300):
        return _BANT["d"]
    _BANT.update(gun=gun, d=None, t=time.time())
    try:
        import sys
        if str(AKD / "araclar") not in sys.path:
            sys.path.insert(0, str(AKD / "araclar"))
        import hisse_bant
        b = hisse_bant.site(gun)
        _BANT["d"] = b if b["h"] else None
    except Exception as e:  # noqa: BLE001
        _iz(f"bant yok: {type(e).__name__}")
    return _BANT["d"]


# 23.12 (4x15 D3): ilk saat göstergesi (ilk_saat.py, kart AKD30-ILKSAAT-2312). İlk saatin dakikaları tamamlanınca bir kez hesaplanır, gün boyu
# aynı kalır; aynı anda ileri kayda yazılır. Hata -> alan yok, 5 dk sonra yeniden. Yön söylemez. Geri alma: ILKS = False.
ILKS = True
ILKS_SAAT = "11:05"
_ILKS: dict = {"gun": None, "d": None, "t": 0.0}


def ilks_yuk(gun: str | None, saat: str) -> dict | None:
    if not ILKS or not gun or (saat or "") < ILKS_SAAT:
        return None
    if _ILKS["gun"] == gun and (_ILKS["d"] or time.time() < _ILKS["t"]):
        return _ILKS["d"]
    _ILKS.update(gun=gun, d=None, t=0.0)
    try:
        import sys
        if str(AKD / "araclar") not in sys.path:
            sys.path.insert(0, str(AKD / "araclar"))
        import ilk_saat
        _ILKS["d"] = ilk_saat.canli(gun)
    except Exception as e:  # noqa: BLE001
        _ILKS["t"] = time.time() + 300
        _iz(f"ilk saat yok: {type(e).__name__}: {str(e)[:80]}")
    return _ILKS["d"]


GUNLU = {"piyasa", "piyasa100", "yakin"}      # "gun" alanı taşıyan canlı bölümler


def govde_kur() -> dict:
    """POST gövdesi (eski/tam biçim: yakin + tam pencere üst düzeyde). Dosya okunamazsa OSError/ValueError."""
    _DUSEN.clear()
    anlik = json.loads((CIKTI / "anlik.json").read_text(encoding="utf-8"))
    ozet = json.loads((CIKTI / "anlik_ozet.json").read_text(encoding="utf-8"))
    fz = None
    try:
        fz = json.loads((CIKTI / "anlik_fiyat.json").read_text(encoding="utf-8")).get("zaman")
    except (OSError, ValueError):
        pass
    gun = next((r["gun"] for r in ozet if r.get("gun")), None)
    saat = max((r["saat"] for r in ozet if r.get("saat")), default="")
    ek = {}   # akd30_alarm.py: piyasa özeti + alarmlar (aynı tek POST; yoksa null)
    for ad, dosya in (("piyasa", "piyasa.json"), ("piyasa100", "piyasa100.json"), ("alarmlar", "alarmlar.json"),
                      ("pencere", "pencere.json"), ("yakin", "yakin.json"), ("endeks", "endeks.json"), ("firsat", "firsat.json")):   # firsat: akis payi/ayrisma/algo okuması (firsat_canli.py, ~8 KB)
        #    # endeks: F_XU030 nabzı (05.11); G1: 5/20/60 dk, 10 dk önce, fiyat etkisi; yakin: dakika dakika izleme
        try:
            ek[ad] = json.loads((CIKTI / dosya).read_text(encoding="utf-8"))
            if ad in GUNLU and isinstance(ek[ad], dict) and ek[ad].get("gun") != gun:
                ek[ad] = None      # 23.12: dünkü akış bugünün başlığıyla gitmesin (günün ilk turu ya da duran modül; duranı nabız uyarır)
        except (OSError, ValueError) as e:
            _dusen(ad, e)
            ek[ad] = [] if ad == "alarmlar" else None
    if isinstance(ek.get("firsat"), dict):
        ek["firsat"].pop("sozluk", None)   # 13.11: sayfa okumuyor
    ek["ta_bolge"] = ta_bolge_yuk(gun)   # 08.11: hisse başına fiyata en yakın ≤4 teknik bölge (sayfa şeridi)
    try:   # 10.12: alarm detay paneli 5 dk mumları (bol() ağıra taşır; sayfa yalnız panel açıkken çeker)
        ek["m5"] = m5_yuk(gun)
    except Exception as e:  # noqa: BLE001
        _dusen("m5", e)
        ek["m5"] = None
    try:   # G4: alarm karnesi (akd30_karne.py, 5 dk'da bir); son 30 alarm (yük sınırı), özetler tam
        k = json.loads((CIKTI / "alarm_karne.json").read_text(encoding="utf-8"))
        if k.get("gun") != gun:
            k["alarmlar"] = []   # dünün alarmları bugüne taşınmasın (çok gün özeti kalır)
        k["alarmlar"] = sorted(k.get("alarmlar", []), key=lambda r: r["an"])[-KARNE_N:]
        for o in (k.get("cok_gun") or {}).get("ozet", {}).values():   # 13.11: sayfa okumuyor (~37 KB/dk ölü yük)
            o.pop("tip_kurum", None)
        ek["karne"] = k
    except (OSError, ValueError, KeyError, TypeError) as e:
        _dusen("karne", e)
        ek["karne"] = None
    try:   # G5: gün sonu özeti (18:10 sonrası yazılır; sayfa ertesi gün 10:30'a kadar "Dün" diye gösterir)
        ek["gunsonu"] = json.loads((CIKTI / "gun_sonu.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        _dusen("gunsonu", e)
        ek["gunsonu"] = None
    try:   # strateji defteri (akd30_strateji.py; ≤ 6 KB): 17:55 liste, S1-S5 bugün + birikimli karne
        ek["strateji"] = json.loads((CIKTI / "strateji.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        _dusen("strateji", e)
        ek["strateji"] = None
    try:   # strateji kitabı sinyalleri (akd30_kitap.py; ≤ 8 KB, hafif gövdede kalır): yarın listesi, gün içi olaylar, karne
        ek["kitap"] = json.loads((CIKTI / "kitap.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        _dusen("kitap", e)
        ek["kitap"] = None
    try:   # 19.11 (tur7 A8): satır eylem notu (akd30_eylem.py; ≤ 1,5 KB ham, hafif gövdede). Hata → None, gövde düşmez
        import sys
        if str(AKD / "araclar") not in sys.path:
            sys.path.insert(0, str(AKD / "araclar"))
        import akd30_eylem
        ek["eylem"] = akd30_eylem.hesapla(anlik, ek.get("kitap"), akd30_eylem.tablo_yukle(), saat)
    except Exception as e:  # noqa: BLE001
        _dusen("eylem", e)
        ek["eylem"] = None
    try:   # 03.12 SİNYAL motoru (akd30_sinyal.py → smot.json): yalnız bugünün dosyası; hata → yok
        sm = json.loads((CIKTI / "smot.json").read_text(encoding="utf-8"))
        if sm.get("gun") == gun:
            ek["smot"] = sm
    except (OSError, ValueError) as e:
        _dusen("smot", e)
    try:   # 15.12 modül nabzı (akd30_nabiz.py -> veri/nabiz.json): sayfada durum çubuğunda tek çip; hata -> yok
        nb = json.loads((AKD / "veri" / "nabiz.json").read_text(encoding="utf-8"))
        if nb.get("gun") == gun:
            ek["nabiz"] = {"an": nb.get("an"), "sorun": [{"ne": x.get("ne"), "ayrinti": x.get("ayrinti")} for x in nb.get("sorun", [])][:5]}
    except (OSError, ValueError):
        pass
    ek.update(karar_alanlari(gun))   # 15.11 S2: gunun_olayi, olaylar, tip_karne (SOZLESME §5; hata → None)
    # 17.11 (T3-4): sayfanın kendi hesabını yapmaması gereken üç alan. Hiçbiri gövdeyi düşürmez; veri yoksa yazılmaz.
    for ad, deger in (("taz", tazelik(gun, saat)), ("snf", sinif_haritasi(ek.get("tip_karne"), ek.get("strateji"))),
                      ("dun", dun_satiri(gun)), ("bant", bant_yuk(gun, saat)), ("ilks", ilks_yuk(gun, saat))):
        if deger:
            ek[ad] = deger
    return {"gun": gun, "saat": saat, "fiyat_zaman": fz, "anlik": anlik, "anlik_ozet": ozet, **ek}


def _js(d: dict) -> bytes:
    return json.dumps(d, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


# 16.12 B01: son BAŞARILI portal POST'unun damgası (veri/portal_son.json; .gitignore). Neden: başarı satırı loga yazılmıyor ve site GET'i
# yönetici oturumu istiyor (PORTAL src/akd30.js:76-77), PC sırla siteyi okuyamaz; akd30_nabiz "site_geride" bu damgayı okur.
# pytest altında None: tests/test_portal_yeniden.py gerçek damgayı yazıp gerçek bir kesintiyi örtmesin. Geri alma: iki _damga satırını sil.
PORTAL_SON = None if "pytest" in __import__("sys").modules else AKD / "veri" / "portal_son.json"


def _damga(d: dict, saat: str) -> None:
    if PORTAL_SON is None:
        return
    try:
        PORTAL_SON.write_text(json.dumps({"t": round(time.time(), 1), "gun": d.get("gun"), "saat": saat}), encoding="utf-8")
    except OSError:
        pass   # damga yazılamazsa POST başarısı değişmez


def gonder(zaman_asimi: float = 15) -> tuple[bool, str]:
    sir = _env("AKD30_YAZ_ANAHTAR")
    if not sir:
        return False, "AKD30_YAZ_ANAHTAR yok (.env)"
    try:
        d = govde_kur()
    except (OSError, ValueError) as e:
        return False, f"dosya: {type(e).__name__}"
    saat = d.get("saat", "")
    url = _env("AKD30_PORTAL_URL", "https://portal.bilaly71.workers.dev").rstrip("/") + "/api/akd30/anlik"
    t0 = time.monotonic()   # A09 yeniden deneme bütçesi (iki POST yolu ortak)
    try:
        if time.time() - _ESKI_WORKER["t"] > 300:   # tek POST: worker hafifi ve ağırı ayrı satırlara yazar (13.11: 30→5 dk; yayından önce açılan döngü 30 dk eski biçimde kalıyordu)
            hafif, agir = bol(d)
            govde = _js({**hafif, "agir": agir})
            yanit = _post_dene(url, sir, govde, zaman_asimi, t0)
            if "agir" in yanit:
                _damga(d, saat)
                return True, f"portal {saat} ({len(govde) // 1024} KB)"   # canlı satırda yalnız hata yazılır
            _ESKI_WORKER["t"] = time.time()   # eski worker 'agir'ı tanımaz (yakin/pencere.p kaybolur) → aynı dakika eski biçimle yeniden
        govde = _js(d)
        _post_dene(url, sir, govde, zaman_asimi, t0)
        _damga(d, saat)
        return True, f"portal {saat} ({len(govde) // 1024} KB, eski bicim)"
    except urllib.error.HTTPError as e:
        return False, f"portal HTTP {e.code}"
    except Exception as e:  # noqa: BLE001  (ağ hatası döngüyü durdurmaz)
        return False, f"portal {type(e).__name__}: {str(e)[:120]}"


if __name__ == "__main__":
    print(gonder())
