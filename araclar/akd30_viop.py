"""VİOP farkları (05.11.2026): spot ↔ yakın vade ↔ t+1 vade, VİOP'ta vadelisi olan 47 pay + XU030. Portal /viop.

Nasıl: akd30_canli.py turu içinde, aynı tarayıcı oturumu ve aynı Fintables grafik ucu (markets/barbar/udf/history, gerçek
zamanlı başlık) ile 5 dk'da bir çağrılır. Ek tarayıcı, ek giriş, ek MCP kredisi yok. Hata döngüyü durdurmaz.

Hesap (her satır):
  fark   = vadeli / spot − 1                      (yakın ve t+1 ayrı)
  yıllık = fark × 365 / vadeye kalan gün           (taşıma maliyeti; faizle kıyaslanabilir)
  roll   = t+1 / yakın − 1                         (vade geçişi maliyeti)
  piyasa faizi r = temettüsüz ve taze fiyatlı payların yakın vade yıllık farkının MEDYANI (dışarıdan faiz girmeden)
  beklenen = r × gün / 365 − (vade içinde temettü net ÷ spot);  sapma = fark − beklenen (yüzde puan)
  sapma ≤ −0,5 puan → "ima edilen temettü/indirim" = −sapma × spot (TL/pay)
Temettü: kesin/öneri = PORTAL public/arsiv/takvim/temettu.json (KAP, her sabah tazelenir); potansiyel = veri/viop_temettu_desen.json.
VİOP pay vadelilerinde nakit temettüde sözleşme düzeltmesi yapılmaz (bedelsiz/bedellide yapılır) → temettü farkı DÜŞÜRÜR.

Çıktı: data/raw/akd30_pano/viop.json (+ viop_seri_<GUN>.json gün içi fark çizgisi) → POST /api/viop (KV viop:anlik).
Elle tek tur yok (tarayıcı oturumu döngüde). Test: python -m pytest -q tests/test_viop.py
"""
from __future__ import annotations

import datetime as dt
import json
import os
import statistics
import time
import urllib.error
import urllib.request
from pathlib import Path

AKD = Path(__file__).resolve().parents[1]
KOK = Path(os.environ.get("TAKAS_KOK", "C:/dev/takas-analiz"))
CIKTI = KOK / "data/raw/akd30_pano"
TEMETTU = Path(os.environ.get("VIOP_TEMETTU", "C:/dev/PORTAL/public/arsiv/takvim/temettu.json"))
DESEN = AKD / "veri/viop_temettu_desen.json"

# VİOP'ta vadelisi olan paylar (Fintables mumlar_gunluk_gh, 05.11.2026: F_<KOD>1126/1226/0127 işlem görüyor)
PAY = ["AEFES", "AKBNK", "AKSEN", "ALARK", "ARCLK", "ASELS", "ASTOR", "BIMAS", "BRSAN", "CIMSA", "DOAS", "DOHOL", "EKGYO",
       "ENJSA", "ENKAI", "EREGL", "FROTO", "GARAN", "GUBRF", "HALKB", "HEKTS", "ISCTR", "KCHOL", "KRDMD", "MGROS", "ODAS",
       "OYAKC", "PETKM", "PGSUS", "SAHOL", "SASA", "SISE", "SOKM", "TAVHL", "TCELL", "THYAO", "TKFEN", "TOASO", "TRALT",
       "TRMET", "TSKB", "TTKOM", "TUPRS", "ULKER", "VAKBN", "VESTL", "YKBNK"]
ENDEKS = "XU030"   # endeks vadelisi çift aylarda (12, 02, 04…)
ARALIK_DK = 5
# 16.11.2026: VIOP cekimi canli donguyu ac biraktiriyordu. 16.11'de 53 kosunun 10'u 5 dk'yi asti (en uzun 1.177 sn,
# medyan 73 sn); sebep 144 sembolun 25'erli fetch'i ve asili kalan istekler (page.evaluate'in zaman asimi yok).
# Iki katman: (1) JS tarafinda son tarih -> butce dolunca kalan toplu islem hic baslatilmaz, kodlar "butce" isaretlenir;
# (2) buna ragmen adim BUTCE_SN'yi asarsa VIOP SOGUMA_DK boyunca atlanir (ikincil veri ana donguyu ac birakmasin).
BUTCE_SN = 90      # VIOP adiminin duvar-saati butcesi
SOGUMA_DK = 15     # butce asilirsa VIOP bu kadar dakika atlanir
ISTEK_SN = 15      # tek fetch ust siniri (mevcut AbortSignal ile ayni)
SEANS = (dt.time(9, 40), dt.time(18, 15))
BAYAT_DK = 30      # vadelide son işlem spot zamanından bu kadar eskiyse "eski fiyat"
SAPMA_ESIK = 0.5   # yüzde puan

# Resmî tatiller (vade sonu kayarsa): sabit + dini bayramlar 2026-2027. Arife (yarım gün işlem) tatil DEĞİL.
# 17.12.2026: 2027-08-30 (Pazartesi, Zafer Bayramı) eklendi; 2027 bayramları Diyanet takvimiyle teyitli (Ramazan 9-11 Mart,
# Kurban 16-19 Mayıs). 23.12.2026: 2026-05-26 çıkarıldı (arife: resmî tabloda yarım gün). Sabit tatil denetimi: tests/test_olcu_d18t.py::test_tatil_takvimi (D18T T+1 takvimi bu kümeyi okur).
TATIL = {dt.date(*x) for x in [
    (2026, 1, 1), (2026, 3, 20), (2026, 4, 23), (2026, 5, 1), (2026, 5, 19), (2026, 5, 27), (2026, 5, 28),
    (2026, 5, 29), (2026, 7, 15), (2026, 10, 29), (2027, 1, 1), (2027, 3, 9), (2027, 3, 10), (2027, 3, 11), (2027, 4, 23),
    (2027, 5, 17), (2027, 5, 18), (2027, 5, 19), (2027, 7, 15), (2027, 8, 30), (2027, 10, 29)]}
# Yarım gün (arife) seansları, tek küme (23.12.2026). Geçmiş: XU030 saatlik serisinde 4 mumlu günlerin tamamı (2024-09 … 2026-12).
# 2027: resmî takvim (Ramazan arifesi Pazartesi, 28 Ekim Perşembe; Kurban arifesi 2027-05-15 Cumartesi, seans yok).
YARIM = {"2024-10-28", "2025-06-05", "2025-10-28", "2026-03-19", "2026-05-26", "2026-10-28", "2027-03-08", "2027-10-28"}


def seans_gunu(g: dt.date) -> bool:
    """Hafta içi ve resmî tatil değil (yarım gün seans sayılır)."""
    return g.weekday() < 5 and g not in TATIL


def sonraki_seans(g: dt.date) -> dt.date:
    """g'den sonraki ilk seans günü (hafta sonu ve resmî tatil atlanır)."""
    g += dt.timedelta(days=1)
    while not seans_gunu(g):
        g += dt.timedelta(days=1)
    return g


def onceki_seans(g: dt.date) -> dt.date:
    """g seans günüyse kendisi, değilse ondan önceki son seans günü."""
    while not seans_gunu(g):
        g -= dt.timedelta(days=1)
    return g


def yarim_mola(simdi: dt.datetime) -> bool:
    """Yarım günde kapanış müzayedesi bitti (12:50), gün sonu işlerinin saati (18:05) gelmedi: canlı döngü çekim yapmaz."""
    return str(simdi)[:10] in YARIM and dt.time(12, 50) <= simdi.time() < dt.time(18, 5)


def kapanis_dk(g) -> int:
    """Sürekli işlemin bittiği dakika: tam gün 18:00, yarım gün 12:30. g: tarih, Timestamp ya da 'YYYY-AA-GG' ile başlayan metin."""
    return 12 * 60 + 30 if str(g)[:10] in YARIM else 18 * 60


_durum = {"son": None, "soguma": None, "atlanan": 0}


def vade_sonu(yil: int, ay: int) -> dt.date:
    """Vade sonu = ayın son iş günü."""
    g = (dt.date(yil + (ay == 12), ay % 12 + 1, 1) - dt.timedelta(days=1))
    while g.weekday() >= 5 or g in TATIL:
        g -= dt.timedelta(days=1)
    return g


def vadeler(bugun: dt.date, cift: bool = False, n: int = 2) -> list[tuple[str, dt.date]]:
    """Bugün hâlâ işlem gören ilk n vade: [(AAYY, vade sonu)]. cift=True endeks (çift aylar)."""
    out, y, a = [], bugun.year, bugun.month
    while len(out) < n:
        if not cift or a % 2 == 0:
            vs = vade_sonu(y, a)
            if vs >= bugun:
                out.append((f"{a:02d}{y % 100:02d}", vs))
        a += 1
        if a > 12:
            a, y = 1, y + 1
    return out


def kademe(fiyat: float | None) -> float | None:
    """BIST pay fiyat adımı (TL). Düşük fiyatlı payda 1 kademe farkın büyük kısmı olabilir (SASA 1,65: 0,01 = %0,6)."""
    if not fiyat:
        return None
    for ust, adim in ((20, 0.01), (50, 0.02), (100, 0.05), (250, 0.1), (500, 0.25), (1000, 0.5), (2500, 1)):
        if fiyat < ust:
            return adim
    return 2.5


def _temettu(bugun: dt.date) -> tuple[dict, dict]:
    kap, desen = {}, {}
    try:
        for x in json.loads(TEMETTU.read_text(encoding="utf-8")).get("temettu", []):
            if x.get("k") and x.get("t", "") >= bugun.isoformat():
                kap.setdefault(x["k"], []).append(x)
    except (OSError, ValueError):
        pass
    try:
        j = json.loads(DESEN.read_text(encoding="utf-8"))
        desen = {**j.get("desen", {}), "_sermaye": j.get("sermaye", {})}
    except (OSError, ValueError):
        pass
    return kap, desen


def _son(d) -> tuple[float | None, int | None, bool]:
    if not isinstance(d, dict) or not d.get("c"):
        return None, None, False
    for t, c in zip(reversed(d["t"]), reversed(d["c"])):
        if c is not None:
            return float(c), int(t), bool(d.get("rt"))
    return None, None, False


def hesapla(fiyat: dict, simdi: dt.datetime, kap: dict, desen: dict) -> dict:
    """fiyat: {kod: {"t": [...], "c": [...], "rt": bool}} (udf). Saf fonksiyon (test edilir)."""
    bugun = simdi.date()
    vp, ve = vadeler(bugun), vadeler(bugun, cift=True)
    satir = []
    for k in [ENDEKS] + PAY:
        vv = ve if k == ENDEKS else vp
        s, st, srt = _son(fiyat.get(k))
        r = {"k": k, "endeks": k == ENDEKS, "spot": s, "spot_z": st, "rt": srt, "v": []}
        for kod, vs in vv:
            f, ft, frt = _son(fiyat.get(f"F_{k}{kod}"))
            gun = max((vs - bugun).days, 1)
            v = {"kod": kod, "son": vs.isoformat(), "gun": gun, "f": f, "z": ft,
                 "bayat": bool(ft and st and st - ft > BAYAT_DK * 60), "rt": frt}
            if f and s:
                v["fark"] = round((f / s - 1) * 100, 3)
                v["yillik"] = round(v["fark"] * 365 / gun, 2)
            r["v"].append(v)
        if len(r["v"]) == 2 and r["v"][0].get("f") and r["v"][1].get("f"):
            r["roll"] = round((r["v"][1]["f"] / r["v"][0]["f"] - 1) * 100, 3)
            r["roll_gun"] = (dt.date.fromisoformat(r["v"][1]["son"]) - dt.date.fromisoformat(r["v"][0]["son"])).days
            r["roll_yillik"] = round(r["roll"] * 365 / max(r["roll_gun"], 1), 2)
        # temettü: vadeler içinde (t+1 sonuna kadar) KAP kaydı; yoksa geçmiş düzen
        son2 = dt.date.fromisoformat(r["v"][-1]["son"])
        r["tem"] = [{"t": x["t"], "net": x.get("net"), "verim": x.get("verim"), "kesin": bool(x.get("kesin")),
                     "oneri": bool(x.get("oneri")), "taksit": x.get("taksit"),
                     "vade": "yakın" if x["t"] <= r["v"][0]["son"] else ("t+1" if x["t"] <= son2.isoformat() else "sonra")}
                    for x in kap.get(k, [])]
        r["tem"] = [x for x in r["tem"] if x["vade"] != "sonra"] or None
        if not r["tem"] and k in desen:
            d = desen[k]
            r["pot"] = {"aylar": d.get("aylar"), "gecmis": d.get("gecmis"), "verim": d.get("verim"), "not": d.get("not"),
                        "vade_ici": any(dt.date(bugun.year + (a < bugun.month), a, 1) <= son2 for a in d.get("aylar", []))}
        if k in desen.get("_sermaye", {}):
            r["sermaye"] = desen["_sermaye"][k]
        if not r["endeks"] and s:
            r["kademe"] = round(kademe(s) / s * 100, 3)   # 1 fiyat adımı = spotun %'si
        satir.append(r)

    # piyasa faizi: temettüsüz, taze, rt yakın vadelerin yıllık farkının medyanı (endeks hariç)
    i = 0 if vp[0][1] - bugun >= dt.timedelta(days=7) else 1   # vadeye <7 gün kaldıysa yıllıklaştırma gürültülü → t+1
    taban = [r["v"][i]["yillik"] for r in satir if not r["endeks"] and not r.get("tem") and not r.get("pot")
             and r["v"][i].get("yillik") is not None and not r["v"][i]["bayat"]]
    faiz = round(statistics.median(taban), 2) if len(taban) >= 8 else None
    for r in satir:
        for v in r["v"]:
            if faiz is None or v.get("fark") is None:
                continue
            tem = sum((x["net"] or 0) for x in (r.get("tem") or [])
                      if x["t"] <= v["son"]) if not r["endeks"] else 0
            bek = faiz * v["gun"] / 365 - (tem / r["spot"] * 100 if r["spot"] else 0)
            v["beklenen"] = round(bek, 3)
            v["sapma"] = round(v["fark"] - bek, 3)
            if v["sapma"] <= -SAPMA_ESIK and r["spot"]:
                v["ima_tl"] = round(-v["sapma"] / 100 * r["spot"], 2)
        r["etiket"] = etiket(r)
    return {"z": simdi.isoformat(timespec="seconds"), "gun": bugun.isoformat(), "saat": simdi.strftime("%H:%M"),
            "faiz": faiz, "faiz_n": len(taban), "vade_pay": [{"kod": a, "son": b.isoformat()} for a, b in vp],
            "vade_endeks": [{"kod": a, "son": b.isoformat()} for a, b in ve], "satir": satir}


def etiket(r: dict) -> dict | None:
    """Tek cümlelik okuma: neden normalden farklı. Sırayla ilk eşleşen."""
    y = r["v"][0]
    if y.get("fark") is None:
        return {"tur": "yok", "metin": "Vadeli fiyatı yok"}
    if y["bayat"]:
        return {"tur": "bayat", "metin": "Vadelide işlem seyrek; fark eski fiyattan"}
    s = y.get("sapma")
    if s is None:
        return None
    if r.get("tem") and abs(s) < SAPMA_ESIK:
        return {"tur": "temettu", "metin": "Fark, açıklanan temettüyü fiyatlıyor"}
    kd = r.get("kademe") or 0
    if kd >= 0.3 and abs(s) <= 2 * kd + 0.1:
        return {"tur": "kademe", "metin": f"Düşük fiyat: 1 kademe = %{kd:.2f}; sapma birkaç kademelik gürültü".replace(".", ",")}
    if s <= -SAPMA_ESIK:
        m = "Faizin altında: " + ("açıklanandan fazla temettü ya da vadelide satış baskısı" if r.get("tem")
                                  else "temettü beklentisi ya da vadelide satış/hedge baskısı")
        return {"tur": "ucuz", "metin": m}
    if s >= SAPMA_ESIK:
        return {"tur": "pahali", "metin": "Faizin üstünde: vadelide alıcı iştahı (kaldıraçlı long talebi)"}
    return {"tur": "normal", "metin": "Faiz kadar; olağan taşıma maliyeti"}


# Butceli fiyat cekimi: akd30_canli._FIYAT ile ayni uc, iki farkla -> (a) her toplu islemden once son tarih bakilir,
# gecmisse kalan kodlar istege bile cikmaz ("butce"); (b) her fetch Promise.race ile kalan sureye sikistirilir, yani
# AbortSignal calismasa da tek istek butceyi asamaz. Donen sozluk _FIYAT ile ayni sekilde (kod -> {rt,t,c} | metin).
_FIYAT_BUTCE = r"""async ([kodlar, bas, bit, res, bitis]) => {
  const h = window.__akdH; if (!h) return {hata: 'baslik yok'};
  const out = {};
  for (let i = 0; i < kodlar.length; i += 25) {
    const dilim = kodlar.slice(i, i + 25);
    const kalan = bitis - Date.now();
    if (kalan <= 0) { for (const k of dilim) out[k] = 'butce'; continue; }
    const sure = Math.min(15000, kalan);
    await Promise.all(dilim.map(async k => {
      const url = `https://markets.fintables.com/barbar/udf/history?symbol=${k}&resolution=${res || 5}&from=${bas}&to=${bit}`;
      const zaman = new Promise(r => setTimeout(() => r('zaman asimi'), sure));
      const cek = (async () => {
        try { const r = await fetch(url, {headers: h, signal: AbortSignal.timeout(sure)});
              if (!r.ok) return r.status;
              const d = await r.json();
              return d.s === 'ok' ? {rt: !!d.realtime_price, t: d.t || [], c: d.c || []} : (d.s || 'bos'); }
        catch (e) { return String(e).slice(0, 60); }
      })();
      out[k] = await Promise.race([cek, zaman]);
    }));
  }
  return out;
}"""


def kodlar(bugun: dt.date) -> list[str]:
    vp, ve = vadeler(bugun), vadeler(bugun, cift=True)
    return ([ENDEKS] + [f"F_{ENDEKS}{a}" for a, _ in ve] + PAY + [f"F_{k}{a}" for k in PAY for a, _ in vp])


def _seri_ekle(sonuc: dict) -> dict:
    """Gün içi fark çizgisi: {kod: [[HH:MM, yakın fark, t+1 fark], ...]} (diskte kalır; döngü yeniden başlasa da sürer)."""
    yol = CIKTI / f"viop_seri_{sonuc['gun']}.json"
    try:
        seri = json.loads(yol.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        seri = {}
    for r in sonuc["satir"]:
        a, b = (r["v"][0].get("fark"), r["v"][1].get("fark") if len(r["v"]) > 1 else None)
        if a is None and b is None:
            continue
        l = seri.setdefault(r["k"], [])
        if l and l[-1][0] == sonuc["saat"]:
            l[-1] = [sonuc["saat"], a, b]
        else:
            l.append([sonuc["saat"], a, b])
    yol.write_text(json.dumps(seri, separators=(",", ":")), encoding="utf-8")
    return seri


def gonder(govde: dict, zaman_asimi: float = 15) -> tuple[bool, str]:
    import akd30_portal
    sir = akd30_portal._env("AKD30_YAZ_ANAHTAR")
    if not sir:
        return False, "anahtar yok"
    url = akd30_portal._env("AKD30_PORTAL_URL", "https://portal.bilaly71.workers.dev").rstrip("/") + "/api/viop"
    ist = urllib.request.Request(url, data=json.dumps(govde, ensure_ascii=False, separators=(",", ":")).encode("utf-8"),
                                 method="POST", headers={"authorization": "Bearer " + sir, "content-type": "application/json",
                                                         "user-agent": "takas-analiz-viop/1"})
    try:
        with urllib.request.urlopen(ist, timeout=zaman_asimi) as y:
            return y.status == 200, f"portal {y.status}"
    except urllib.error.HTTPError as e:
        return False, f"portal {e.code}"
    except Exception as e:  # noqa: BLE001
        return False, f"portal {type(e).__name__}"


def _soguma_kur(gecen: float) -> str:
    """Adim butceyi astiysa VIOP'u SOGUMA_DK boyunca kapat; log'a tek ek yazi doner."""
    if gecen < BUTCE_SN:
        _durum["soguma"] = None
        return ""
    _durum["soguma"] = dt.datetime.now() + dt.timedelta(minutes=SOGUMA_DK)
    return f" · BUTCE ASILDI ({gecen:.0f} sn) viop {SOGUMA_DK} dk atlanacak"


def tur(o, an: str, fiyat_js: str, zorla: bool = False) -> str:
    """akd30_canli.tur içinden her dakika çağrılır; 5 dk dolmadıysa / seans dışıysa hiçbir şey yapmaz ('').

    16.11.2026: fiyat_js artık kullanılmıyor (geriye uyum için duruyor); çekim _FIYAT_BUTCE ile yapılır, çünkü
    page.evaluate'in zaman aşımı yok ve asılı bir fetch tüm canlı döngüyü bekletiyordu. Bütçe aşılırsa SOGUMA_DK.
    """
    simdi = dt.datetime.now()
    if not zorla:
        if not (SEANS[0] <= simdi.time() <= SEANS[1]):
            return ""
        if _durum["son"] and (simdi - _durum["son"]).total_seconds() < ARALIK_DK * 60 - 5:
            return ""
        if _durum["soguma"] and simdi < _durum["soguma"]:
            _durum["atlanan"] += 1
            return ""   # butce asildi: VIOP soguma bitene kadar atlanir (ana dongu beklemesin)
    _durum["son"] = simdi
    atlanan, _durum["atlanan"] = _durum["atlanan"], 0
    basla = time.monotonic()
    try:
        liste = kodlar(simdi.date())
        bas = int((simdi - dt.timedelta(days=5)).timestamp())
        bitis_ms = int((time.time() + BUTCE_SN) * 1000)   # JS tarafi Date.now() ile kiyaslar
        fiyat = o.page.evaluate(_FIYAT_BUTCE, [liste, bas, int(simdi.timestamp()) + 60, 5, bitis_ms])
        if not isinstance(fiyat, dict) or "hata" in fiyat:
            # Erken donus de butce muhasebesinden gecer: yavas ama basliksiz bir tur de sogumayi hak eder.
            return "viop başlık yok" + _soguma_kur(time.monotonic() - basla)
        kap, desen = _temettu(simdi.date())
        sonuc = hesapla(fiyat, simdi, kap, desen)
        sonuc["seri"] = _seri_ekle(sonuc)
        (CIKTI / "viop.json").write_text(json.dumps(sonuc, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        ok, pm = gonder(sonuc)
        dolu = sum(1 for r in sonuc["satir"] if r["v"][0].get("fark") is not None)
        hata = sum(1 for k in liste if not isinstance(fiyat.get(k), dict))
        butce = sum(1 for k in liste if fiyat.get(k) == "butce")
        gecen = time.monotonic() - basla
        ek = _soguma_kur(gecen)
        return (f"viop {dolu}/{len(sonuc['satir'])} faiz %{sonuc['faiz']}"
                + (f" hata {hata}" if hata else "") + (f" (butce {butce})" if butce else "")
                + (f" {gecen:.0f} sn" if gecen >= BUTCE_SN / 3 else "")
                + (f" · onceki {atlanan} tur atlandi" if atlanan else "") + ek + ("" if ok else f" {pm}"))
    except Exception as e:  # noqa: BLE001
        ek = _soguma_kur(time.monotonic() - basla)
        return f"viop {type(e).__name__}: {str(e)[:80]}{ek}"
