"""BIST30 gün içi AKD, hızlı ve döngülü: 30 hisse ~1 sn (eski yol `takas_radar anlik` hisse hisse ~4,5 dk).

Nasıl: Chrome bir kez açılır (data/_tarayici_profili, Fintables girişi), işlem ekranı bir kez yüklenir; sayfanın kendi
AKD isteğinin başlığı SAYFA İÇİNDE yakalanır (anahtar tarayıcıdan çıkmaz, diske yazılmaz) ve aynı uç
(markets.fintables.com/barbar/server/akd) 30 hisse için paralel çağrılır. 02.11.2026 teyit: sayfadan okunanla birebir.

Çıktı (her turda):
  data/raw/anlik/<GUN>/hisse_<KOD>.json   `takas_radar anlik` ile aynı biçim (akd30_anlik.py / anlik komutu aynen okur)
  data/raw/anlik/<GUN>/seri/<HHMM>.json    o anın tüm hisse×kurum net lot/TL'si (aralık farkı için)
  data/raw/akd30_pano/anlik.json, anlik_ozet.json   (akd30_anlik.py, gün başından)
  data/raw/akd30_pano/anlik_aralik.json    son turdan bu yana (5/15 dk) hisse başına ilk 5 net alıcı / satıcı
  data/raw/anlik/<GUN>/fiyat_1dk.json    gün içi 1 dk kapanış {hisse: {"HH:MM": fiyat}} (anahtar = mumun BİTİŞ dakikası; seri/<HHMM>
                                           anındaki fiyat = f[HHMM]). Kaynak Fintables markets/barbar/udf/history (aynı başlık,
                                           realtime_price=true). BIST30 her tur, diğer 70 kurum turunda (5 dk). Yahoo yok.
  portal /akd30: anlik + anlik_ozet -> POST /api/akd30/anlik (akd30_portal.py, KV; .env AKD30_YAZ_ANAHTAR)
Kullanım:
  C:/dev/takas-analiz/.venv/Scripts/python.exe C:/dev/akd30/araclar/akd30_canli.py                 # tek tur
  C:/dev/takas-analiz/.venv/Scripts/python.exe C:/dev/akd30/araclar/akd30_canli.py --aralik 5      # 5 dk'da bir, seans sonuna (18:15) kadar
  C:/dev/takas-analiz/.venv/Scripts/python.exe C:/dev/akd30/araclar/akd30_canli.py ASELS THYAO --aralik 15 --bitis 17:00
  C:/dev/takas-analiz/.venv/Scripts/python.exe C:/dev/akd30/araclar/akd30_canli.py --aralik 1      # görevdeki kurulum (Bilal 02.11.2026: 1 dk)
Chrome penceresi görünür açılır (headless Cloudflare'da takılıyor). Sıra (takas_radar/profil_sira.py): başka bir iş
(anlik, takas, akşam, giriş…) profili isterse döngü Chrome'u kapatır; o iş bitip profil 30 sn boş kalınca geri döner (A02).
Aradaki boşluk anlik_aralik.json'da tek aralık (bas-bit) olarak görünür.
"""
from __future__ import annotations

import datetime as dt
import json
import subprocess
import sys
import threading
import time
from pathlib import Path

AKD = Path(__file__).resolve().parents[1]   # bu depo (kod)
KOK = Path(__import__("os").environ.get("TAKAS_KOK", "C:/dev/takas-analiz"))   # veri + takas_radar paketi
sys.path.insert(0, str(KOK))
sys.path.insert(0, str(AKD / "araclar"))
from takas_radar import profil_sira  # noqa: E402
from takas_radar.anlik import HISSE_YOL, KURUM_YOL, PIYASA_YOL, GirisYok, Oturum, _git, _gun_dir, _yaz, hisse_sade  # noqa: E402
import akd30_alarm  # noqa: E402
import akd30_anlik  # noqa: E402
import akd30_portal  # noqa: E402

CIKTI = KOK / "data/raw/akd30_pano"
SEANS_BAS, SEANS_BIT = dt.time(9, 55), dt.time(18, 15)
# Başka iş bittikten sonra profil bu kadar boş kalınca döngü geri döner (art arda komutlarda gidip gelmesin).
# A02 (16.12.2026): 120 → 30. Devir başına tur-tur arası p50 3,0 dk iken işin kendisi ~50 sn'ydi (15.12, tarama_4x20/2_sistem.md);
# istekçinin ardışık alt süreçleri arası <1 sn, 30 sn yeter. Geri alma: 120.
BOS_SN = 30
# A02 faz hizalama: devirden sonraki ilk tur dakikanın sonunda başlayıp (ör. 10:27:54) dakika sınırını aşınca eski hedef
# (şimdi + 1 dk, :05) araya boş dakika koyuyordu (15.12: 131 kısa atlamanın 128'i). Kısa tur (≤ FAZ_TUR_SN) dakikayı aştıysa,
# yeni dakikada henüz tur yoksa ve dakikanın ilk FAZ_SN saniyesindeysek bekleme yok. Uzun tur (makine yükü) eski hizada kalır.
FAZ_SN, FAZ_TUR_SN = 30, 30
# Profili bu kadar bekleyince Telegram'a BİR kez uyarı. 17.11.2026: bayat istek yüzünden döngü 09:57-18:15 sessizce
# bekledi, sayfa bütün gün kör kaldı, kimse görmedi. Bir daha sessiz beklemesin.
BEKLE_UYARI_DK = 20

_YAKALA = r"""() => {
  if (window.__akdYakala) return; window.__akdYakala = true;
  // __akdH: hisse AKD ucu (markets); __kurH: kurum AKD ucu (api.fintables.com/mobile/brokerages/akd, ayrı anahtar)
  const hedef = u => String(u).includes('/barbar/server/akd') ? '__akdH' : (String(u).includes('/brokerages/akd') ? '__kurH' : null);
  const of = window.fetch;
  window.fetch = function (u, o) {
    try { const url = (u && u.url) || u, a = hedef(url); if (a) { const h = (o && o.headers) || (u && u.headers) || {};
      window[a] = h instanceof Headers ? Object.fromEntries(h.entries()) : {...h}; } } catch (e) {}
    return of.apply(this, arguments);
  };
  const oo = XMLHttpRequest.prototype.open, os = XMLHttpRequest.prototype.setRequestHeader;
  XMLHttpRequest.prototype.open = function (m, u) { this.__akd = hedef(u); if (this.__akd) window[this.__akd] = {}; return oo.apply(this, arguments); };
  XMLHttpRequest.prototype.setRequestHeader = function (k, v) { if (this.__akd) window[this.__akd][k] = v; return os.apply(this, arguments); };
}"""

# Kurum ucu: kurum başına tüm piyasada hisse hisse net (02.11.2026 keşif). Yalnız istenen kodlar döner (aktarım küçük).
_KUR_CEK = r"""async ([kurumlar, kodlar, gun]) => {
  const h = window.__kurH; if (!h) return {hata: 'baslik yok'};
  const ist = new Set(kodlar), out = {};
  for (let i = 0; i < kurumlar.length; i += 12) {
    await Promise.all(kurumlar.slice(i, i + 12).map(async k => {
      const url = `https://api.fintables.com/mobile/brokerages/akd/?brokerage=${k}&start=${gun}&end=${gun}`;
      try { const r = await fetch(url, {headers: h, signal: AbortSignal.timeout(15000)});
            if (!r.ok) { out[k] = r.status; return; }
            const d = await r.json();
            out[k] = (d.results || []).filter(x => ist.has(x.code)).map(x => [x.code, (x.net || {}).size || 0,
                       (x.net || {}).cost || 0, (x.total || {}).volume || 0]); }
      catch (e) { out[k] = String(e).slice(0, 60); }
    }));
  }
  return out;
}"""
_KUR_LISTE = r"""async () => { const h = window.__kurH; if (!h) return null;
  try { const r = await fetch('https://api.fintables.com/brokerages/', {headers: h}); return r.ok ? (await r.json()).map(x => x.code) : null; }
  catch (e) { return null; } }"""
KUR_ARALIK, KUR_KIS = 5, 10   # dk: diğer 70 hisse 5 dk'da bir; hata/429 olursa 10 dk kısılır (BIST30 etkilenmez)
_kur = {"son": None, "kisik": None, "kurumlar": None, "sira": 0}

_CEK = r"""async ([kodlar, gun]) => {
  const h = window.__akdH; if (!h) return {hata: 'baslik yok'};
  const sonuc = await Promise.all(kodlar.map(async k => {
    const url = `https://markets.fintables.com/barbar/server/akd?code=${k}&start=${gun}&end=${gun}`;
    try { const r = await fetch(url, {headers: h, signal: AbortSignal.timeout(15000)});
          return [k, r.ok ? await r.json() : {hata: r.status}]; }
    catch (e) { return [k, {hata: String(e)}]; }
  }));
  return Object.fromEntries(sonuc);
}"""


# Fiyat (G1, 02.11.2026): Fintables grafik ucu, 1 dk mum; AKD ucuyla aynı Authorization başlığı. Başlıksız istek 15 dk gecikmeli
# (realtime_price=false) döner: o durumda yazılmaz (gecikmeli fiyat dakikalık etkiyi bozar).
_FIYAT = r"""async ([kodlar, bas, bit, res]) => {
  const h = window.__akdH; if (!h) return {hata: 'baslik yok'};
  const out = {};
  for (let i = 0; i < kodlar.length; i += 25) {
    await Promise.all(kodlar.slice(i, i + 25).map(async k => {
      const url = `https://markets.fintables.com/barbar/udf/history?symbol=${k}&resolution=${res || 1}&from=${bas}&to=${bit}`;
      try { const r = await fetch(url, {headers: h, signal: AbortSignal.timeout(15000)});
            if (!r.ok) { out[k] = r.status; return; }
            const d = await r.json();
            out[k] = d.s === 'ok' ? {rt: !!d.realtime_price, t: d.t || [], c: d.c || [], o: d.o || [], h: d.h || [], l: d.l || []} : (d.s || 'bos'); }
      catch (e) { out[k] = String(e).slice(0, 60); }
    }));
  }
  return out;
}"""
_fiyat = {"tam": set()}   # bugün tam gün çekilmiş kodlar (sonra son 12 dk)
KIYAS = "XU030"           # G4: karne kıyası (endeks, aynı uç); BIST30 turunda fiyat listesine eklenir


def onceki_kapanis(o: Oturum, kodlar: list[str], kayit: dict, simdi: dt.datetime) -> str:
    """G4: önceki işlem gününün kapanışı (günlük mum, aynı udf ucu) -> kayit["onceki"]; gün başına kod başına bir kez.
    Gün değişimi = son fiyat / önceki kapanış (açılış mumu değil). Yoksa çağıranlar eski yola (ilk 1 dk mum) düşer."""
    gun = simdi.date().isoformat()
    if kayit.get("onceki_gun") != gun:
        kayit["onceki"], kayit["onceki_tarih"], kayit["onceki_gun"] = {}, {}, gun
    eksik = [k for k in kodlar if k not in kayit["onceki"]]
    if not eksik:
        return ""
    d = o.page.evaluate(_FIYAT, [eksik, int(simdi.timestamp()) - 15 * 86400, int(simdi.timestamp()) + 60, "1D"])
    if not isinstance(d, dict) or "hata" in d:
        return " | önceki kapanış yok"
    n = 0
    for k, v in d.items():
        if not isinstance(v, dict):
            continue
        onceki = [(t, c) for t, c in zip(v["t"], v["c"]) if c is not None
                  and dt.datetime.fromtimestamp(t).date().isoformat() < gun]
        if onceki:
            t, c = onceki[-1]
            kayit["onceki"][k] = c
            kayit["onceki_tarih"][k] = dt.datetime.fromtimestamp(t).date().isoformat()
            n += 1
    return f" | önceki kapanış {n}/{len(eksik)}"


def anlik_fiyat_yaz(kayit: dict, simdi: dt.datetime) -> None:
    """G4: kart yedek fiyatı (anlik_fiyat.json; TV ulaşılamazsa) fiyat_1dk'dan: son kapanış + önceki kapanışa göre %."""
    out = {}
    for k, f in kayit["f"].items():
        if not f or k == KIYAS:
            continue
        son, ok = float(f[max(f)]), kayit.get("onceki", {}).get(k)
        out[k] = {"son_fiyat": son, "degisim": round((son / ok - 1) * 100, 2) if ok else None}
    (CIKTI / "anlik_fiyat.json").write_text(json.dumps({"zaman": simdi.isoformat(timespec="seconds"), "kaynak": "fintables udf 1dk",
                                                        "fiyat": out}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def fiyat_tur(o: Oturum, kodlar: list[str]) -> str:
    """1 dk kapanışları fiyat_1dk.json'a ekler. Hata döngüyü durdurmaz. Döner: kısa durum."""
    try:
        yol = _gun_dir() / "fiyat_1dk.json"
        kayit = akd30_alarm.fiyat_dosya(yol.parent.name) if yol.exists() else {}   # G3: bellek önbelleği (mtime ile)
        if not kayit:
            kayit = json.loads(yol.read_text(encoding="utf-8")) if yol.exists() else {"kaynak": "fintables udf 1dk", "f": {}}
        simdi = dt.datetime.now()
        bas_gun = int(dt.datetime.combine(simdi.date(), dt.time(9, 50)).timestamp())
        tam = [k for k in kodlar if k not in _fiyat["tam"] or k not in kayit["f"]]
        sonuc = {}
        for liste, bas in ((tam, bas_gun), ([k for k in kodlar if k not in tam], int(simdi.timestamp()) - 12 * 60)):
            if liste:
                sonuc.update(o.page.evaluate(_FIYAT, [liste, bas, int(simdi.timestamp()) + 60]))
        if "hata" in sonuc:
            return "fiyat başlık yok"
        gecikmeli, yazilan = [], 0
        for k, d in sonuc.items():
            if not isinstance(d, dict):
                continue
            if not d["rt"]:
                gecikmeli.append(k); continue
            f = kayit["f"].setdefault(k, {})
            ohl = kayit.setdefault("ohl", {}).setdefault(k, {})   # 10.12: alarm paneli 5 dk mumu için açılış/tepe/dip (akd30_portal.m5_yuk)
            O, H, L = d.get("o") or [], d.get("h") or [], d.get("l") or []
            for i, (t, c) in enumerate(zip(d["t"], d["c"])):
                if c is not None:
                    an = dt.datetime.fromtimestamp(t + 60).strftime("%H:%M")   # mum bitişi: o dakikanın sonundaki fiyat
                    f[an] = c
                    if i < len(O) and i < len(H) and i < len(L) and None not in (O[i], H[i], L[i]):
                        ohl[an] = [O[i], H[i], L[i]]
                    yazilan += 1
            if k in tam:
                _fiyat["tam"].add(k)
        try:
            ek = onceki_kapanis(o, kodlar, kayit, simdi)
        except Exception as e:  # noqa: BLE001
            ek = f" | önceki kapanış {type(e).__name__}"
        kayit["z"] = simdi.isoformat(timespec="seconds")
        yol.write_text(json.dumps(kayit, separators=(",", ":")), encoding="utf-8")
        akd30_alarm.fiyat_onbellek_koy(yol, kayit)
        try:
            anlik_fiyat_yaz(kayit, simdi)
        except Exception:  # noqa: BLE001
            pass
        hatali = [k for k, d in sonuc.items() if not isinstance(d, dict)]
        return (f"fiyat {len(sonuc) - len(hatali) - len(gecikmeli)}/{len(kodlar)}"
                + (f" gecikmeli {len(gecikmeli)} (yazılmadı)" if gecikmeli else "") + (f" hata {len(hatali)}" if hatali else "") + ek)
    except Exception as e:  # noqa: BLE001
        return f"fiyat {type(e).__name__}: {str(e)[:80]}"


def baslik_yakala(o: Oturum, tam_yukle: bool = False) -> None:
    p = o.page
    if tam_yukle:
        p.goto("https://fintables.com" + PIYASA_YOL, wait_until="domcontentloaded")
        p.wait_for_function("() => window.next && window.next.router", timeout=30000)
    p.evaluate("() => { window.__akdH = null; }")
    p.evaluate(_YAKALA)
    if "islem-ekrani" in p.url:
        _git(p, PIYASA_YOL); p.wait_for_timeout(800)
    _git(p, HISSE_YOL.format(kod="AKBNK"))
    p.wait_for_function("() => window.__akdH && Object.keys(window.__akdH).length", timeout=30000)


def kurum_yakala(o: Oturum) -> bool:
    """Kurum sayfasını açıp kurum ucunun başlığını yakalar (hata döngüyü durdurmaz)."""
    p = o.page
    try:
        p.evaluate("() => { window.__kurH = null; }")
        p.evaluate(_YAKALA)
        _sira = _kur["sira"] = _kur["sira"] + 1
        _git(p, KURUM_YOL.format(kod=("MLB", "GRM")[_sira % 2]))   # farklı kurum: sayfa sorguyu yeniden atsın
        p.wait_for_function("() => window.__kurH && Object.keys(window.__kurH).length", timeout=20000)
        if not _kur["kurumlar"]:
            _kur["kurumlar"] = p.evaluate(_KUR_LISTE)
        return True
    except Exception as e:  # noqa: BLE001
        _log(f"kurum başlığı yakalanamadı: {type(e).__name__}")
        return False


def kurum_tur(o: Oturum, an: str, gun: str, seri30: dict) -> bool:
    """Vakti geldiyse BIST100'ün diğer 70 hissesini kurum ucundan çeker -> seri100/<HHMM>.json. Döner: yazıldı mı."""
    simdi = dt.datetime.now()
    if _kur["kisik"] and simdi < _kur["kisik"]:
        return False
    if _kur["son"] and (simdi - _kur["son"]).total_seconds() < KUR_ARALIK * 60 - 20:
        return False
    try:
        diger = akd30_alarm.diger70()
        if not o.page.evaluate("() => !!window.__kurH") and not kurum_yakala(o):
            raise RuntimeError("başlık yok")
        kurumlar = _kur["kurumlar"] or sorted({r[0] for sat in seri30.values() for r in sat})
        veri = o.page.evaluate(_KUR_CEK, [kurumlar, diger, gun])
        if isinstance(veri, dict) and (veri.get("hata") or any(v in (401, 403) for v in veri.values())):
            kurum_yakala(o)
            veri = o.page.evaluate(_KUR_CEK, [kurumlar, diger, gun])
        hatali = [k for k, v in veri.items() if not isinstance(v, list)]
        if 429 in veri.values() or len(hatali) > 0.25 * len(kurumlar):
            _kur["kisik"] = simdi + dt.timedelta(minutes=KUR_KIS)
            _log(f"kurum ucu: {len(hatali)}/{len(kurumlar)} hata ({', '.join(str(veri[k]) for k in hatali[:3])}); {KUR_KIS} dk kısıldı")
            return False
        seri, hacim = {}, {}
        for k, sat in veri.items():
            if not isinstance(sat, list):
                continue
            for kod, boyut, mal, vol in sat:
                seri.setdefault(kod, []).append([k, round(boyut), round(boyut * mal)])   # hisse_sade ile aynı: size × net.cost
                hacim[kod] = hacim.get(kod, 0) + vol / 2
        sd = _gun_dir() / "seri100"; sd.mkdir(exist_ok=True)
        (sd / f"{an.replace(':', '')}.json").write_text(json.dumps({"seri": seri, "hacim": {k: round(v) for k, v in hacim.items()},
                                                                   "kurum_sayisi": len(kurumlar), "hata": len(hatali)},
                                                                  separators=(",", ":")), encoding="utf-8")
        _kur["son"] = simdi
        return True
    except Exception as e:  # noqa: BLE001  (BIST100 kısmı BIST30'u durdurmaz)
        _kur["kisik"] = simdi + dt.timedelta(minutes=KUR_KIS)
        _log(f"kurum ucu hata: {type(e).__name__}: {str(e)[:120]}; {KUR_KIS} dk kısıldı")
        return False


def cek(o: Oturum, kodlar: list[str], gun: str) -> dict:
    veri = o.page.evaluate(_CEK, [kodlar, gun])
    if veri.get("hata") or any(isinstance(d, dict) and d.get("hata") in (401, 403) for d in veri.values()):
        baslik_yakala(o, tam_yukle=True)   # anahtar süresi dolmuş: sayfa yeni anahtarı alır, biz yeniden yakalarız
        veri = o.page.evaluate(_CEK, [kodlar, gun])
    return veri


def aralik_ozet(once: dict, simdi: dict, bas: str, bit: str) -> list[dict]:
    """İki seri anı arasındaki fark: hisse başına ilk 5 net alıcı / satıcı (net TL farkı, net lot farkı)."""
    rows = []
    for k, sat in simdi.items():
        o = {x[0]: x for x in once.get(k, [])}
        fark = []
        for kurum, nl, nt in sat:
            eski = o.get(kurum, (kurum, 0, 0))
            fark.append((kurum, nl - eski[1], nt - eski[2]))
        for kurum, onl, ont in o.values():   # artık listede olmayan kurum (pozisyonu sıfırladı)
            if not any(f[0] == kurum for f in fark):
                fark.append((kurum, -onl, -ont))
        alici = sorted([f for f in fark if f[2] > 0], key=lambda f: -f[2])[:5]
        satici = sorted([f for f in fark if f[2] < 0], key=lambda f: f[2])[:5]
        for taraf, liste in (("alici", alici), ("satici", satici)):
            for i, (kurum, nl, nt) in enumerate(liste, 1):
                rows.append({"hisse": k, "bas": bas, "bit": bit, "taraf": taraf, "sira": i, "kurum": kurum,
                             "kurum_adi": akd30_anlik.ad(kurum), "net_tl": round(nt), "net_lot": int(nl)})
    return rows


# 18.11.2026: "cikis kodu 0" saglik olcusu degil. 17.11'de 323 turun 21'i 5 dk'yi asti (en uzun 1.239,8 sn) ve
# hangi adimin yedigini log soylemiyordu: tur icinde adim sureleri olculur, ama log yalniz ESIKTEN yavas turda
# kirilimi yazar (hizli turda tek satir kalabalik olmasin). Ayni satir veri/saglik_tur.jsonl'e de duser ki
# "bugun kac tur yavasti, hangi adim yedi" sorusu sonradan sayiyla cevaplanabilsin. Olcum kesmez, yalniz gorunur kilar.
ADIM_ESIK_SN = 120
SAGLIK = AKD / "veri" / "saglik_tur.jsonl"
_adim: dict[str, float] = {}


def _dmg(ad: str, b: float) -> float:
    """Adim suresini kaydeder ve yeni baslangici dondurur (blok girintisi degismesin diye context manager degil)."""
    s = time.monotonic()
    _adim[ad] = _adim.get(ad, 0.0) + s - b
    return s


def _adim_ozet(toplam: float, an: str, gun: str) -> str:
    """Esikten yavas turda: log'a en pahali 4 adim, saglik dosyasina tam kirilim. Hizli turda bos doner."""
    if toplam < ADIM_ESIK_SN or not _adim:
        return ""
    sira = sorted(_adim.items(), key=lambda x: -x[1])
    try:
        SAGLIK.parent.mkdir(parents=True, exist_ok=True)
        with SAGLIK.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({"gun": gun, "an": an, "toplam_sn": round(toplam, 1),
                                 "adim": {k: round(v, 1) for k, v in sira}}, separators=(",", ":")) + "\n")
    except Exception:  # noqa: BLE001  (saglik kaydi turu durdurmaz)
        pass
    return " | YAVAS TUR: " + " · ".join(f"{k} {v:.0f} sn" for k, v in sira[:4] if v >= 1)


# B02 (16.12.2026): her tur veri/tur_defteri.jsonl'e TEK satır (eşiksiz) -> p50/p95 kuyruğu, boşluk/devir dakikası, portal
# başarısı tek komutla (araclar/tur_defteri.py). saglik_tur.jsonl (yalnız >=120 sn) ve log satırı AYNEN kalır. Yazım
# try/except içinde, tur başına tek append (~ms); hata turu düşürmez. "bas": o olaydan sonraki ilk tur (surec = süreç
# başı/yeniden başlama, devir = profil başka işe gitti, hata = döngü hatasından 60 sn sonra dönüş).
TUR_DEFTERI = AKD / "veri" / "tur_defteri.jsonl"
_defter: dict = {"bas": "surec"}


def tur_defteri_yaz(t0: float, sure: float, hisse: int, hata: int, ok: bool, pm: str) -> None:
    try:
        sat = {"t": dt.datetime.fromtimestamp(t0).isoformat(timespec="seconds"), "sn": round(sure, 2),
               "hisse": hisse, "hata": hata, "portal": bool(ok)}
        if not ok:
            sat["portal_not"] = str(pm)[:80]
        bas = _defter.pop("bas", None)
        if bas:
            sat["bas"] = bas
        sat["adim"] = {k: round(v, 1) for k, v in _adim.items() if v >= 0.05}
        with TUR_DEFTERI.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(sat, ensure_ascii=False, separators=(",", ":")) + "\n")
    except Exception:  # noqa: BLE001  (defter turu durdurmaz)
        pass


def ag_kopuk(seri: dict, hata: list[str]) -> bool:
    """AKD çekimi tamamen boş ve sebep ağ (zaman aşımı, bağlantı). Seans öncesi "boş" yanıtı ve HTTP hataları kopma değildir.
    21.12 10:40: AKD 0/30 iken 70 hisse, VİOP ve fiyat kendi zaman aşımlarını sırayla bekledi; tur 327 sn, 10 dk veri boşluğu."""
    return not seri and bool(hata) and sum(any(x in h for x in ("Timeout", "fetch", "Network")) for h in hata) >= .8 * len(hata)


def tur(o: Oturum, kodlar: list[str], onceki: tuple[str, dict] | None) -> tuple[str, dict]:
    t = time.time()
    b = time.monotonic()
    _adim.clear()
    gun = dt.date.today().isoformat()
    veri = cek(o, kodlar, gun)
    b = _dmg("akd", b)
    seri, hata, hacim = {}, [], {}
    for k in kodlar:
        d = veri.get(k)
        if not isinstance(d, dict) or d.get("hata") or not d.get("results"):
            hata.append(f"{k}:{(d or {}).get('hata', 'boş') if isinstance(d, dict) else 'boş'}")
            continue
        sat = hisse_sade({"veri": d})
        _yaz(f"hisse_{k}", sat, str(d.get("end") or gun)[:10])   # uç "2026-11-02 00:00:00" döndürüyor
        seri[k] = [[s["kurum"], s["net_lot"], round(s["net_tl"])] for s in sat]
        hacim[k] = round(sum(s["hacim"] for s in sat) / 2)   # akd30_anlik ile aynı tanım
    an = dt.datetime.now().strftime("%H:%M")
    # 26.11: çekim tamamen boşsa (ağ/DNS kopması, 26.11 17:30 "0/30") seri/<HHMM>.json "{}" YAZILMAZ: boş an, kümülatif
    # okuyan tüketicilerde (aralık özeti, film, hikâye) bir sonraki dakikaya günün tüm netini taşıyordu. Eksik dakika ise
    # zaten olağan (profil devri her 20 dk'da 2 dk boşluk bırakır), tüketiciler onu tanır.
    if seri:
        sd = _gun_dir() / "seri"; sd.mkdir(exist_ok=True)
        (sd / f"{an.replace(':', '')}.json").write_text(json.dumps(seri, separators=(",", ":")), encoding="utf-8")
        hd = _gun_dir() / "seri_hacim"; hd.mkdir(exist_ok=True)
        (hd / f"{an.replace(':', '')}.json").write_text(json.dumps(hacim, separators=(",", ":")), encoding="utf-8")
    akd30_anlik.main(kodlar, gun)
    b = _dmg("anlik", b)
    if onceki and onceki[0] < an:
        rows = aralik_ozet(onceki[1], seri, onceki[0], an)
        (CIKTI / "anlik_aralik.json").write_text(json.dumps(rows, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    kopuk = ag_kopuk(seri, hata)      # 23.12: aynı sunucuya giden fiyat, 70 hisse ve VİOP çekimi bu tur denenmez, sonraki turda kaldığı yerden
    am = " | ağ koptu, çekimler atlandı" if kopuk else " | " + fiyat_tur(o, kodlar + ([KIYAS] if KIYAS not in kodlar else []))
    b = _dmg("fiyat", b)
    try:   # BIST100 (kurum ucu, 5 dk) + piyasa özeti + alarmlar; hata BIST30 akışını durdurmaz
        yeni100 = kurum_tur(o, an, gun, seri) if not kopuk and yuz_vakti(kodlar) else False   # A12: oturumun ilk turu hafif
        if yeni100:
            am += " | 70 " + fiyat_tur(o, akd30_alarm.diger70())
        am += " | " + akd30_alarm.tur(an, gun, yeni100) + (" | 100✓" if yeni100 else "")
    except Exception as e:  # noqa: BLE001
        am = f" | alarm {type(e).__name__}: {str(e)[:100]}"
    b = _dmg("alarm100", b)
    try:   # strateji defteri (17:55 liste, sonuç doldurma); gün sonundan önce. Hata döngüyü durdurmaz.
        import akd30_strateji
        am += " | " + akd30_strateji.tur(an)
    except Exception as e:  # noqa: BLE001
        am += f" | strateji {type(e).__name__}"
    b = _dmg("strateji", b)
    try:   # strateji kitabı sinyalleri (18.11, akd30_kitap.py): L1-L4 gün sonu, G1-G3 gün içi → kitap.json; gölge, Telegram yok
        import akd30_kitap
        am += " | " + akd30_kitap.tur(an)
    except Exception as e:  # noqa: BLE001
        am += f" | kitap {type(e).__name__}"
    b = _dmg("kitap", b)
    try:   # yakın izleme (04.11): dakika dakika kurum akışı + pencere + ivme + alarm → portal "yakin"; hata döngüyü durdurmaz
        import akd30_yakin
        am += " | " + akd30_yakin.tur(an)
    except Exception as e:  # noqa: BLE001
        am += f" | yakın {type(e).__name__}"
    b = _dmg("yakin", b)
    try:   # VİOP farkları (05.11): spot ↔ yakın ↔ t+1, 5 dk'da bir, aynı oturum + aynı uç → portal /viop; hata döngüyü durdurmaz
        import akd30_viop
        vm = "" if kopuk else akd30_viop.tur(o, an, _FIYAT)
        am += (" | " + vm) if vm else ""
    except Exception as e:  # noqa: BLE001
        am += f" | viop {type(e).__name__}"
    b = _dmg("viop", b)
    try:   # F_XU030 endeks nabzı (05.11): BofA spot akışı ↔ XU030, gün sonu ayrışma; viop.json'dan sonra; hata döngüyü durdurmaz
        import akd30_endeks
        am += " | " + akd30_endeks.tur(an)
    except Exception as e:  # noqa: BLE001
        am += f" | endeks {type(e).__name__}"
    b = _dmg("endeks", b)
    try:   # 10.11 FIRSAT okuması (firsat_canli.py): 2 dk'da bir; hata döngüyü durdurmaz
        import firsat_canli
        fm = firsat_canli.tur()
        am += "" if fm.startswith("firsat ") and ("not=" in fm or fm == "firsat -") else f" | {fm}"
    except Exception as e:  # noqa: BLE001
        am += f" | firsat {type(e).__name__}"
    b = _dmg("firsat", b)
    try:   # 03.12 SİNYAL motoru (akd30_sinyal.py): alarm + teknik teyit → AL/SAT (kanıt kapısına göre SİNYAL/İZLEME); portaldan ÖNCE
        import akd30_sinyal
        am += " | " + akd30_sinyal.tur(an)
    except Exception as e:  # noqa: BLE001
        am += f" | sinyal {type(e).__name__}"
    b = _dmg("sinyal", b)
    try:   # 24.12 net kartlar (akd30_kart.py): giriş/stop/hedef durumu → kart.json + /api/kart (site, uygulama, bildirim)
        import akd30_kart
        km = akd30_kart.tur(an)
        am += "" if km == "kart -" else f" | {km}"
    except Exception as e:  # noqa: BLE001
        am += f" | kart {type(e).__name__}"
    b = _dmg("kart", b)
    try:   # 15.12 modül nabzı (akd30_nabiz.py): sessiz bozulma (ileri atlayan sinyal durumu, bayat profil, log hata imzası) → veri/nabiz.json + günde bir Telegram
        import akd30_nabiz
        nm = akd30_nabiz.tur(an, log_yol=KOK_LOG, uyar=_uyar)
        am += "" if nm.endswith("✓") else f" | {nm}"
    except Exception as e:  # noqa: BLE001
        am += f" | nabız {type(e).__name__}"
    b = _dmg("nabiz", b)   # 17.12: nabız ve doğrula kendi adımında (nabız önce "karne" adımına yazılıyordu)
    am += dogrula_tur(an)   # 17.12 seans doğrulama: sabah 10:20 sonrası ve kapanış kademesi bitince, günde iki kez
    b = _dmg("dogrula", b)
    am += karne_tur(an)
    b = _dmg("karne", b)   # A12 (16.12): karne / gün sonu / arsi ayrı ölçülür (önce karne_ta içindeydi)
    am += profil_tur() + ta_bolge_tur(an)
    b = _dmg("karne_ta", b)
    try:   # portal /akd30 (KV); hata döngüyü durdurmaz
        ok, pm = akd30_portal.gonder()
        am += akd30_portal.dusen_satiri()
    except Exception as e:  # noqa: BLE001
        ok, pm = False, f"portal {type(e).__name__}"
    b = _dmg("portal", b)
    try:   # 08.11 seans içi kurum dakika dakika → portal /api/akd30/kurum (/akd30-gun "Bugün · canlı"); değişmediyse yollamaz; hata döngüyü durdurmaz
        import kurum_dakika
        km = kurum_dakika.canli_tur(gun)
        am += "" if km.startswith("kurum ") and "HTTP" not in km and "Error" not in km else f" | {km}"
    except Exception as e:  # noqa: BLE001
        am += f" | kurum {type(e).__name__}"
    b = _dmg("kurum_dk", b)
    print(f"[{an}] {len(seri)}/{len(kodlar)} hisse, {time.time() - t:.1f} sn" + (f" | sorun: {' '.join(hata)}" if hata else "")
          + ("" if ok else f" | {pm}") + am + _adim_ozet(time.time() - t, an, gun), flush=True)
    tur_defteri_yaz(t, time.time() - t, len(seri), len(hata), ok, pm)   # B02: log satırından sonra, tek JSONL satırı
    return (an, seri) if seri or not onceki else onceki   # 26.11: boş çekim önceki dolu anı silmesin


KOK_LOG = Path(__file__).resolve().parent.parent / "logs" / "akd30_canli.log"
TA_PY = "C:/dev/teknik analiz/.venv/Scripts/python.exe"   # numpy + tamotor (TV) burada
_ta = {"is": None, "tam": False, "dilim": None}


def ta_bolge_tur(an: str) -> str:
    """08.11: teknik bölgeler (akd30_ta_bolge.py, klon olguları) arka planda: günün ilk turunda --tam (~4-5 dk, 1D/1H/15m/5m +
    günün setup'ları), sonra 18:10'a dek her 15m mum kapanışından 1 dk sonra --hizli (15m/5m, ~2 dk). Önceki koşu sürüyorsa
    atlanır; döngüyü asla bekletmez. Olay motoru (akd30_ta_olay) dosyayı mtime ile okur."""
    try:
        p = _ta["is"]
        if p is not None and p.poll() is None:
            return ""
        dur = "" if p is None else f" | ta_bolge {'✓' if p.returncode == 0 else 'hata ' + str(p.returncode)}"
        _ta["is"] = None
        kip = None
        if not _ta["tam"]:
            kip, _ta["tam"] = "--tam", True
        else:
            h, m = map(int, an.split(":"))
            dilim = h * 4 + m // 15
            if m % 15 >= 1 and dilim != _ta["dilim"] and an <= "18:10":
                kip = "--hizli"
        if kip:
            _ta["dilim"] = int(an[:2]) * 4 + int(an[3:]) // 15
            log = open(AKD / "logs" / "akd30_ta_bolge.log", "a", encoding="utf-8")
            _ta["is"] = subprocess.Popen([TA_PY, str(AKD / "araclar" / "akd30_ta_bolge.py"), kip], stdout=log, stderr=log,
                                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            dur += f" | ta_bolge {kip} başladı"
        return dur
    except Exception as e:  # noqa: BLE001
        return f" | ta_bolge {type(e).__name__}"


_karne = {"ilk": True, "kapanis": False, "bekleyen": []}
_profil = {"is": None, "sonuc": None}

# A12 (16.12.2026): ağır adımlar AYNI ana iş parçacığında, ardışık turlara kademelenir (yeni iş parçacığı yok: her çıktı
# dosyasının tek yazıcısı aynı kalır, yarış doğmaz; Playwright sayfası zaten yalnız bu iş parçacığında kullanılabilir).
# Ölçü (log, 09-15.12, 5 seans): >60 sn tur 7 (1,4/gün) = 18:10 kapanış bloğu 4 (97-130 sn; 14.12 kırılımı karne_ta 113 sn)
# + taze oturumun ilk turu 2 (14.12 09:55 88 sn; 15.12 13:30 236 sn = gün içi yeniden başlatma, tüm adımlar 5-13x yavaş)
# + onun ardından 13:35 97 sn. (1) Kapanış: karne -> sonraki tur gün sonu -> sonraki tur arsi (çıkışta bekleyen biter).
# (2) Taze oturumun (süreç başı / devir / hata dönüşü) ilk turunda BIST100 kurum ucu (100✓) bir tur sonra.
_kademe = {"taze": True}


def yuz_vakti(kodlar: list[str]) -> bool:
    """A12: bu turda BIST100 kurum ucu (kurum_tur, 100✓) denensin mi? Taze oturumun ilk turunda hayır: o tur zaten kurum
    başlığı yakalama (≤20 sn sayfa) + karne ilk + strateji ilk dolum + sinyal telafisi + ta_bolge --tam + profil iş
    parçacığını taşır. Bir sonraki turda olağan 5 dk kuralıyla çalışır. Yalnız BIST30 kapsayan koşuda."""
    taze, _kademe["taze"] = _kademe["taze"], False
    return not taze and set(kodlar) >= set(akd30_anlik.BIST30)


def _kapanis_adim(ad: str) -> str:
    """A12: kapanış bloğunun karneden sonraki adımları; içerik ve hata metni eski bloğun aynısı."""
    if ad == "gunsonu":   # G5: gün sonu özeti (karneden sonra, bir kez; Telegram günde 1, bayrak dosyası). Hata durdurmaz.
        try:
            import akd30_gunsonu
            return " | " + akd30_gunsonu.tur()
        except Exception as e:  # noqa: BLE001
            return f" | gün sonu {type(e).__name__}"
    try:   # 30.11 alarm RSI motoru: birim karnesi + not şampiyonu, günde bir kez (~6 sn). Alarm kuralına dokunmaz.
        import akd30_rsi_alarm
        return " | " + akd30_rsi_alarm.gunluk()
    except Exception as e:  # noqa: BLE001
        return f" | arsi {type(e).__name__}"


def kapanis_bitir() -> str:
    """A12: süreç biterken kademede bekleyen kapanış adımlarını sırayla bitirir (18:14'te kapanış -> 18:15 son tur)."""
    m = ""
    while _karne["bekleyen"]:
        m += _kapanis_adim(_karne["bekleyen"].pop(0))
    return m


def bilanco_tur(sn: int = 90) -> str:
    """23.12: gece açıklanan bilanço (20:30 sonrası) sabah tepki günü sayılsın. Sorgu yapan modül canlı zincire girmez: ayrı süreç."""
    try:
        r = subprocess.run([sys.executable, str(AKD / "araclar/bilanco_tazele.py")], capture_output=True, timeout=sn,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), env={**__import__("os").environ, "PYTHONIOENCODING": "utf-8"})
        ln = r.stdout.decode("utf-8", "replace").strip().splitlines()
        return ln[-1][:160] if ln else f"bilanco_tazele: HATA çıkış {r.returncode}"
    except Exception as e:  # noqa: BLE001
        return f"bilanco_tazele: HATA {type(e).__name__}"


def profil_tur() -> str:
    """Dünya 03.11: kurum profili (vurguncu, yüzdelik, sınıf; akd30_kurum) ilk turda arka planda tazelenir (akd.csv
    akşam 20:30'da değişir; yeniden üretim 5-25 sn, döngüyü bekletmesin). Sonuç bir sonraki turun logunda bir kez."""
    if _profil["is"] is None:
        def _calis():
            try:
                import akd30_kurum
                _profil["sonuc"] = akd30_kurum.guncelle()
            except Exception as e:  # noqa: BLE001
                _profil["sonuc"] = f"kurum_profil {type(e).__name__}"
            _profil["sonuc"] += " | " + bilanco_tur()
        _profil["is"] = threading.Thread(target=_calis, daemon=True)
        _profil["is"].start()
        return ""
    if _profil["sonuc"]:
        m, _profil["sonuc"] = " | " + _profil["sonuc"], ""
        return m
    return ""


def karne_tur(an: str) -> str:
    """G4: alarm karnesi 5 dk'da bir (+ ilk tur) ve seans sonunda (18:10 sonrası ilk tur) bir kez. Hata döngüyü durdurmaz.
    A12: kapanış turunda yalnız karne; gün sonu ve arsi sonraki iki turda birer birer (bekleyen varken tur başına tek ağır adım)."""
    if _karne["bekleyen"]:
        return _kapanis_adim(_karne["bekleyen"].pop(0))
    kapanis = an >= "18:10" and not _karne["kapanis"]
    if not (_karne["ilk"] or kapanis or int(an[3:5]) % 5 == 0):
        return ""
    _karne["ilk"] = False
    _karne["kapanis"] = _karne["kapanis"] or kapanis
    try:
        import akd30_karne
        m = " | " + akd30_karne.guncelle()
    except Exception as e:  # noqa: BLE001
        m = f" | karne {type(e).__name__}: {str(e)[:80]}"
    if kapanis:   # A12: gün sonu (G5) ve arsi sonraki turlarda, bu sırayla (_kapanis_adim)
        _karne["bekleyen"] = ["gunsonu", "arsi"]
    return m


def dogrula_tur(an: str) -> str:
    """17.12 (O22): seans doğrulama (araclar/seans_dogrula.py, salt okur, ~3-4 sn) bu turda koşsun mu kararı modülde:
    sabah 10:20 sonrası ilk tur bir kez, kapanış kademesi (karne -> gün sonu -> arsi) BİTTİKTEN sonraki tur bir kez. Karneden
    önce çağrılır: arsi turunda bekleyen dolu, koşu bir sonraki tura kalır (aynı turda iki ağır adım yok, A12). ✗ kontrol
    günde bir Telegram (_uyar). Hata döngüyü durdurmaz. Geri alma: tur() içindeki çağrıyı sil."""
    try:
        import seans_dogrula
        m = seans_dogrula.tur(an, kapanis_bitti=_karne["kapanis"] and not _karne["bekleyen"], uyar=_uyar)
        return f" | {m}" if m else ""
    except Exception as e:  # noqa: BLE001
        return f" | doğrula {type(e).__name__}"


class Birak(Exception):
    """Başka bir iş profili istedi: Chrome kapatılır, döngü bekler."""


class YarimGun(Exception):
    """Yarım gün 12:50: Chrome kapatılır, gün sonu işleri olağan saatinde (18:05 sonrası) yapılır."""


def _yarim_mola() -> bool:
    import akd30_viop
    return akd30_viop.yarim_mola(dt.datetime.now())


def _log(m: str) -> None:
    print(f"[{dt.datetime.now():%H:%M:%S}] {m}", flush=True)


def faz_kaymasi(simdi: dt.datetime, aralik: float, son_an: str | None, son_sure: float | None) -> bool:
    """A02: önceki tur (etiketi son_an 'HH:MM', süresi son_sure sn) dakika sınırını aştı ve bu dakika boş mu kalacak?
    Yalnız 1 dk aralıkta, kısa turda ve dakikanın ilk FAZ_SN saniyesinde True (o zaman hedef = şimdi)."""
    if aralik != 1 or not son_an or son_sure is None or son_sure > FAZ_TUR_SN:
        return False
    return simdi.second < FAZ_SN and f"{simdi:%H:%M}" > son_an


def _sonraki(aralik: float, son_an: str | None = None, son_sure: float | None = None) -> dt.datetime:
    simdi = dt.datetime.now()
    s = simdi + dt.timedelta(minutes=aralik)
    s = s.replace(second=5, microsecond=0) - dt.timedelta(minutes=s.minute % aralik if aralik == int(aralik) else 0)
    if faz_kaymasi(simdi, aralik, son_an, son_sure):
        s = simdi   # A02: bu dakika boş kalmasın
    return max(s, dt.datetime.combine(simdi.date(), SEANS_BAS))


def _uyar(m: str) -> bool:
    """Loga + Telegram'a bir satır; gönderim hatası döngüyü durdurmaz. Gittiyse True, gitmediyse False (16.12 O6 W6: nabız ve
    A06 bayrağı kodu yalnız gidince 'uyarıldı' sayar). takas_radar.telegram.mesaj başarıda None döner, hatada istisna atar
    (kurulum yok / Telegram ok=false: RuntimeError; ağ: URLError, TimeoutError): başarı = istisnasız dönüş."""
    _log(m)
    try:
        from takas_radar.telegram import mesaj
        return mesaj(f"AKD30 gün içi döngü: {m}") is not False
    except Exception as e:  # noqa: BLE001
        _log(f"uyarı gönderilemedi: {type(e).__name__}")
        return False


# A06 (16.12.2026): giriş düşünce (GirisYok) süreç sys.exit ile kapanıyor, görev 5 dk'da bir (PT5M, IgnoreNew) yeniden
# başlatıp yine düşüyordu: Telegram'a hiçbir şey gitmiyor, gün kör geçiyordu. Düz _uyar 18:15'e dek ~100 mesaj atardı;
# bu yüzden kalıcı, tarih anahtarlı bayrak: düşüş günde BİR kez, aynı gün ilk başarılı turda "düzeldi" BİR kez.
GIRIS_BAYRAK = AKD / "veri" / "giris_yok.json"
# O6 W6: Telegram gönderilemezse (_uyar False) 'uyarildi' geri alınır, sonraki yeniden başlatmada tekrar denenir; bayrakta
#   'deneme' günde en çok GIRIS_DENEME. Geri alma: GIRIS_DENEME = 1 (eski "günde bir deneme, gitmese de bitti").
GIRIS_DENEME = 3
_giris = {"kontrol": False}


def _bayrak_oku(yol: Path, gun: str) -> dict:
    try:
        d = json.loads(yol.read_text(encoding="utf-8"))
        if isinstance(d, dict) and d.get("gun") == gun:
            return d
    except (OSError, ValueError):
        pass
    return {"gun": gun, "ilk": None, "son": None, "say": 0, "uyarildi": None, "duzeldi": None}


def _bayrak_yaz(yol: Path, d: dict) -> None:
    try:
        yol.parent.mkdir(parents=True, exist_ok=True)
        tmp = yol.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
        tmp.replace(yol)
    except OSError as e:   # yazılamazsa uyarı yine gider (kör gün tekrar riskinden kötü); log'a not düşer
        _log(f"giriş bayrağı yazılamadı: {type(e).__name__}")


def giris_yok_uyar(e: BaseException, yol: Path = GIRIS_BAYRAK, simdi: dt.datetime | None = None) -> bool:
    """GirisYok'ta çağrılır (süreç kapanmadan hemen önce). Bugün ilk kezse Telegram (gittiyse True), değilse yalnız log (False).
    Bayrak dosyası her denemeyi sayar (say/son): otopside kaç yeniden başlatmanın düştüğü görünür. Gönderilemezse
    (_uyar False) 'uyarildi' boş kalır, sonraki yeniden başlatma tekrar dener; 'deneme' günde en çok GIRIS_DENEME."""
    simdi = simdi or dt.datetime.now()
    an = f"{simdi:%H:%M:%S}"
    d = _bayrak_oku(yol, simdi.date().isoformat())
    d["ilk"] = d.get("ilk") or an
    d["son"], d["say"], d["mesaj"] = an, int(d.get("say") or 0) + 1, str(e)[:200]
    gonder = not d.get("uyarildi") and int(d.get("deneme") or 0) < GIRIS_DENEME
    if gonder:   # damga gönderimden ÖNCE yazılır: süreç gönderim sırasında ölürse tekrar yağmuru olmasın
        d["uyarildi"], d["duzeldi"], d["deneme"] = an, None, int(d.get("deneme") or 0) + 1
    _bayrak_yaz(yol, d)
    if not gonder:
        _log(f"giriş yok (bugün {d['say']}. deneme; Telegram {d['uyarildi']}'de gitti, tekrar yok)" if d.get("uyarildi") else
             f"giriş yok (bugün {d['say']}. deneme; Telegram {d.get('deneme')} denemede gitmedi, tekrar yok)")
        return False
    if _uyar(f"giriş yok, sayfa güncellenmiyor: {str(e)[:160]} Görev 5 dk'da bir yeniden dener; bu uyarı bugün bir kez.") is False:
        d["uyarildi"] = None
        _bayrak_yaz(yol, d)
        _log(f"giriş uyarısı gitmedi ({d['deneme']}/{GIRIS_DENEME}); "
             + ("sonraki yeniden başlatmada tekrar denenir" if d["deneme"] < GIRIS_DENEME else "bugün tekrar yok"))
        return False
    return True


def giris_duzeldi(yol: Path = GIRIS_BAYRAK, simdi: dt.datetime | None = None) -> bool:
    """Süreçte ilk başarılı turdan sonra bir kez bakar: bugün düşüş uyarısı gitmiş ve 'düzeldi' gitmemişse Telegram (True)."""
    if _giris["kontrol"]:
        return False
    _giris["kontrol"] = True
    simdi = simdi or dt.datetime.now()
    d = _bayrak_oku(yol, simdi.date().isoformat())
    if not d.get("uyarildi") or d.get("duzeldi"):
        return False
    d["duzeldi"] = f"{simdi:%H:%M:%S}"
    _bayrak_yaz(yol, d)
    _uyar(f"giriş düzeldi, sayfa yeniden güncelleniyor (düşüş {d.get('ilk')}, {d.get('say')} deneme).")
    return True


# A11 (16.12.2026): satır biçimi ([HH:MM:SS] / [HH:MM]) DEĞİŞMEZ: akd30_nabiz.py:61-63 eski satır koruması ve
# tarama_4x20 ölçüm betikleri (bosluk/imza/logparse) ^\[HH:MM okur. Günü ayırmak için günün ilk sürecinde tek başlık
# satırı. Döndürme yok: görev `cmd /c ... >> akd30_canli.log 2>&1` dosyayı süreç boyunca açık tutar, Windows'ta açık
# dosya yeniden adlandırılamaz (deneme 15.12: WinError 32). Kanıt + seçenekler: _notlar/akd30/uygulama_O3/W3_canli.md.
def gun_basligi(yol: Path = KOK_LOG, simdi: dt.datetime | None = None) -> str | None:
    """Log'un son yazımı önceki bir güne aitse (ya da log yoksa/boşsa) '[=== YYYY-MM-DD ===]' satırını yazar ve döner.
    Aynı gün yeniden başlayan süreç (5 dk tekrar) yazmaz. cmd'nin >> açılışı mtime'ı değiştirmez (deneme 15.12)."""
    simdi = simdi or dt.datetime.now()
    try:
        st = yol.stat()
        if st.st_size and dt.date.fromtimestamp(st.st_mtime) >= simdi.date():
            return None
    except OSError:
        pass
    s = f"[=== {simdi.date().isoformat()} ===]"
    print(s, flush=True)
    return s


def _bos_bekle(bitis: dt.time, bos_sn: float = BOS_SN, uyari_dk: float = BEKLE_UYARI_DK) -> bool:
    """Profil başka işteyken bekle; iş bitip profil bos_sn boyunca boş kalınca True. Seans biterse False.
    uyari_dk'yı aşan beklemede bir kez Telegram uyarısı (sessiz kör gün olmasın)."""
    bos_bas = None
    bas = time.time()
    uyarildi = False
    while dt.datetime.now().time() < bitis:
        if profil_sira.istek_var() or profil_sira.profil_kilitli():
            bos_bas = None
        elif bos_bas is None:
            bos_bas = time.time()
        elif time.time() - bos_bas >= bos_sn:
            return True
        if not uyarildi and time.time() - bas >= uyari_dk * 60:
            uyarildi = True
            _uyar(f"profil {uyari_dk:.0f} dk'dan uzun süre başka işte, sayfa güncellenmiyor "
                  f"(istek dosyası {profil_sira.ISTEK.exists()}, profil kilidi {profil_sira.profil_kilitli()})")
        time.sleep(5)
    return False


def main(kodlar: list[str], aralik: float, bitis: dt.time) -> None:
    onceki = None
    while dt.datetime.now().time() < bitis:
        if aralik > 0 and _yarim_mola():      # 23.12: arifede 5 saat donmuş veri çekip "veri donmuş" uyarısı atıyordu
            time.sleep(30)
            continue
        if profil_sira.istek_var() or profil_sira.profil_kilitli():
            _log("profil başka işte; o iş bitince devam")
            _defter.setdefault("bas", "devir")   # B02
            if not _bos_bekle(bitis):
                break
            _log("profil boş, devam")
        try:
            with Oturum(True, sira=False) as o:
                profil_sira.tutuyorum(True)
                _kademe["taze"] = aralik > 0   # A12: döngüde yeni Chrome oturumunun ilk turu hafif; tek turluk koşuda BIST100 atlanmaz
                try:
                    baslik_yakala(o)
                    while True:
                        t_tur = time.time()
                        yeni = tur(o, kodlar, onceki)
                        t_tur = time.time() - t_tur   # A02: faz hizası için tur süresi
                        # A02: boş çekim önceki anı aynen döndürür (26.11) → o turda faz hizası yok (ağ kopukken dakika
                        # başında art arda tur dönmesin)
                        son_an = yeni[0] if yeni is not None and yeni is not onceki else None
                        onceki = yeni
                        try:
                            giris_duzeldi()   # A06: bugün düşüş uyarısı gittiyse bir kez "düzeldi"
                        except Exception:  # noqa: BLE001
                            pass
                        if aralik <= 0:
                            return
                        hedef = _sonraki(aralik, son_an, t_tur)
                        if hedef.time() > bitis or hedef.date() != dt.date.today():
                            _log("seans bitti, çıkılıyor"); return
                        if _yarim_mola():
                            raise YarimGun
                        while dt.datetime.now() < hedef:
                            if profil_sira.istek_var():
                                raise Birak
                            o.page.wait_for_timeout(1000)
                finally:
                    profil_sira.tutuyorum(False)
        except Birak:
            _log("başka iş profili istedi: Chrome kapatıldı, bekleniyor")
            _defter["bas"] = "devir"   # B02
        except YarimGun:
            _log("yarım gün: seans 12:30'da bitti, gün sonu işleri 18:05'te")
            _defter["bas"] = "yarim gun"
        except GirisYok:
            raise
        except Exception as e:  # noqa: BLE001  (ağ/sayfa hatası tüm günü durdurmasın)
            _log(f"hata: {type(e).__name__}: {str(e)[:200]} | 60 sn sonra yeniden")
            _defter.setdefault("bas", "hata")   # B02
            time.sleep(60)
    _log("seans bitti, çıkılıyor")


if __name__ == "__main__":
    arg = sys.argv[1:]
    aralik, bitis = 0.0, SEANS_BIT
    if "--aralik" in arg:
        i = arg.index("--aralik"); aralik = float(arg[i + 1]); del arg[i:i + 2]
    if "--bitis" in arg:
        i = arg.index("--bitis"); bitis = dt.time.fromisoformat(arg[i + 1]); del arg[i:i + 2]
    if any(a.startswith("-") for a in arg):   # 26.11: "--help" kod sanılıp anlik.json'u boşaltıyordu; bilinmeyen bayrak = dokunmadan çık
        sys.exit("kullanım: akd30_canli.py [--aralik DK] [--bitis SS:DD] [KOD ...]  (bilinmeyen: "
                 + " ".join(a for a in arg if a.startswith("-")) + ")")
    import akd30_viop as _vt
    if not _vt.seans_gunu(dt.date.today()):   # 23.12: tatilde uç boş/bayat döner, boş anlik.json siteye giderdi. İlk hafta içi tatil 01.01.2027
        if dt.datetime.now().time() < dt.time(10, 5):   # görev 5 dk'da bir dener; günlük şişmesin
            _log("seans yok (hafta sonu ya da resmî tatil): çıkılıyor")
        sys.exit(0)
    try:
        gun_basligi()   # A11: günün ilk sürecinde tek başlık satırı (satır biçimi aynı)
    except Exception:  # noqa: BLE001
        pass
    try:
        main([a.upper() for a in arg] or akd30_anlik.BIST30, aralik, bitis)
    except GirisYok as e:
        try:
            giris_yok_uyar(e)   # A06: günde bir kez Telegram (bayrak veri/giris_yok.json)
        except Exception:  # noqa: BLE001
            pass
        sys.exit(f"{e}")
    finally:
        try:   # A12: kapanış kademesinde bekleyen gün sonu / arsi süreç bitmeden biter (sıra aynı)
            _km = kapanis_bitir()
            if _km:
                _log("kapanış kademesi bitirildi" + _km)
        except Exception:  # noqa: BLE001
            pass
        try:   # 17.12: kapanış bu süreçte olduysa ve akşam doğrulaması koşmadıysa çıkışta bir kez (modül günde bir kez korur)
            if _karne["kapanis"]:
                _dm = dogrula_tur(dt.datetime.now().strftime("%H:%M"))
                if _dm:
                    _log("seans doğrula" + _dm)
        except Exception:  # noqa: BLE001
            pass
