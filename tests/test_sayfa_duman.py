"""18.11.2026 akd30 boş sayfa olayı — sayfa duman testi (yayından önce koş).

Olay: PORTAL 9138b5a ("17 öğe kalktı" elemesi) piyasaCiz içindeki `const o10 = ...` satırını sildi, kullanımı kaldı.
Seans içinde (gövdede pencere.on10 varken) ReferenceError → kur() yarıda kesildi, alarm/gün sonu/yorum hiç çizilmedi,
sayfa "Yükleniyor…"da kaldı. Önceki doğrulama 17.11 KAPANIŞ arşiviyle yapılmıştı; on10 seans dışında yok → hata görünmedi.

Bu test:
  * PORTAL/public dosyalarını YEREL olarak (page.route; parola yok, ağ yok) gerçek Chromium'da açar,
  * /api/akd30/anlik'e SEANS İÇİ gövde verir (tests/fixtures/sayfa_seans_*.json.gz, 18.11 11:48; on10 dahil),
  * üç düzende (telefon 390 px omurga, masaüstü klasik, /akd30 masa) şunları ister:
      - atılan JS hatası (pageerror) = 0,
      - yalıtılmış bölüm hatası (window.AKD30_BOLUM_HATA) = 0,
      - piyasa bölümü gerçekten satır çizmiş (klasik) / "AKD hh:mm" damgası görünür.
Koşum: C:\\dev\\takas-analiz\\.venv\\Scripts\\python.exe -m pytest -q tests/test_sayfa_duman.py
Başka JS dosyasıyla denemek (ör. kırık sürümü kanıtlamak): ortam değişkeni AKD30_DUMAN_JS=<yol>.
"""
from __future__ import annotations

import datetime as dt
import gzip
import json
import mimetypes
import os
from pathlib import Path
from urllib.parse import urlparse

import pytest

sync_api = pytest.importorskip("playwright.sync_api")

PUBLIC = Path(os.environ.get("PORTAL_PUBLIC", r"C:\dev\PORTAL\public"))
FIX = Path(__file__).parent / "fixtures"
TABAN = "https://portal.test"

if not PUBLIC.is_dir():
    pytest.skip("PORTAL/public yok", allow_module_level=True)


def _fikstur(ad: str) -> bytes:
    return gzip.decompress((FIX / ad).read_bytes())


HAFIF = _fikstur("sayfa_seans_hafif.json.gz")
AGIR = _fikstur("sayfa_seans_agir.json.gz")
SAAT = json.loads(HAFIF)["saat"]


def _arsi_ekle() -> None:
    """30.11: fikstür (18.11) `arsi` alanından önce kaydedildi → birim karnesi çipi (alarm RSI motoru) hiç çizilmezdi.
    Fikstürdeki her alarmın birimine yapay bir satır eklenir; biri 'ters' (uyarı rengi + ders satırı dalı)."""
    global HAFIF
    d = json.loads(HAFIF)
    if d.get("arsi"):
        return
    al = d.get("alarmlar") or []
    if al:   # varsayılan süzgeç (VARS_TIP) TA alarmlarını gizler → görünen tipte bir alarm (ani_alis) eklenir
        x = {k: v for k, v in al[0].items() if k != "ta"}
        x.update(tip="ani_alis", kurum="MLB", kurum_adi="BofA", id=str(x.get("id", "x")) + "-duman-ani")
        al.insert(0, x)
        d["alarmlar"] = al
        an = str(x.get("an") or "")[:5]
        if isinstance(d.get("olaylar"), list):   # sayfa olay satırıyla çizer; olayı olmayan alarm satır olmaz
            d["olaylar"].insert(0, {"id": "duman-ani", "hisse": x.get("hisse"), "kurum": "MLB", "tip": "ani_alis", "tipler": ["ani_alis"],
                                    "taraf": "alis", "ilk": an, "son": an, "say": 1, "kisa": f"BofA · {x.get('hisse')}: ani alım"})
    b = {}
    for i, a in enumerate(al):
        t = str(a.get("tip") or "")
        k = t + "|" + (str(a.get("id", "")).split("-")[4] if t in ("ta", "ta_akd") and len(str(a.get("id", "")).split("-")) > 4 else (a.get("kurum") or ""))
        b.setdefault(k, {"n": 40, "g": 12, "fz": -3.5 if i % 2 else 4.2, "is": 52, "t": -2.4 if i % 2 else 0.8,
                         "e": "ters" if i % 2 else "belirsiz", "d": "Fiyat çoğunlukla alarmın tersine gitti.", "u": "30"})
    d["arsi"] = {"_birim": b, "_rsi": {"sampiyon": False, "metin": "Kalite notu henüz kendini kanıtlamadı."}}
    HAFIF = json.dumps(d, ensure_ascii=False).encode("utf-8")


_arsi_ekle()


def _gun_kaydir() -> None:
    """24.11 (yayın 5 saat durdu): fikstür günü (18.11) PORTAL akşam arşivindeki son günden ESKİ kalınca sayfa doğru
    davranıp akşam verisini seçiyor ("AKD <gün> · kapanış") → test sayfa sağlamken 3/3 kırmızı. Sayfa kuralı:
    anlik gün >= akd.json son gün. Fikstürün seans gününü arşivin son gününe taşırız (yalnız o tarih dizesi; geçmiş
    günler aynen kalır) → test takvimden bağımsız, her zaman 'son günün seansı' senaryosunu sınar."""
    global HAFIF, AGIR
    eski = json.loads(HAFIF)["gun"]
    try:
        akd = json.loads((PUBLIC / "arsiv/akd30/akd.json").read_text(encoding="utf-8"))
        son = max((str(r.get("gun")) for r in akd if isinstance(r, dict) and r.get("gun")), default=eski)
    except (OSError, ValueError):
        return
    if son > eski:
        HAFIF = HAFIF.replace(eski.encode(), son.encode())
        AGIR = AGIR.replace(eski.encode(), son.encode())


_gun_kaydir()


def _saat_sabitle(ctx) -> None:
    """24.11 (K5): gün kaydırma tek başına yetmedi. Sayfa 'şimdi'yi tarayıcı saatinden alır; gerçek saat fikstür günü
    + seans saati değilse (bugün 24.11 ≠ kaydırılmış gün, ya da akşam/hafta sonu) sayfa 'seans dışı · N iş günü önce'
    dalına girer ve AKD <SAAT> damgası hiç yazılmaz → test sayfa sağlamken kırmızı. Çözüm: tarayıcı saatini fikstürün
    kendi anına (TSİ = UTC+3) sabitle; zamanlayıcılar gerçek akar (bekleme/yoklama bozulmaz). Test takvimden ve saatten
    bağımsızdır, her zaman 'o günün seansı' senaryosunu sınar."""
    veri = json.loads(HAFIF)
    gun, saat = veri["gun"], veri["saat"]
    anlik = dt.datetime.fromisoformat(f"{gun}T{saat}:00+03:00")
    ctx.clock.set_fixed_time(anlik)


def _yonlendir(route, request):
    u = urlparse(request.url)
    if u.netloc != "portal.test":
        return route.abort()   # yazı tipi / CDN / dış fiyat: ağ yok
    yol = u.path
    if yol == "/api/akd30/anlik":
        govde = AGIR if "p=agir" in (u.query or "") else HAFIF
        return route.fulfill(status=200, body=govde, headers={"content-type": "application/json; charset=utf-8", "etag": "duman"})
    if yol.startswith("/api/"):
        return route.fulfill(status=404, body='{"hata":"yerel"}', headers={"content-type": "application/json"})
    if yol in ("/arsiv/akd30/anlik.json", "/arsiv/akd30/anlik_ozet.json"):
        # 19.11 (tur 7, A6): test hermetik olmalı. Canlı PORTAL'daki gün sonu anlık arşivi fikstürden daha yeniyse sayfa onu
        # seçip "AKD <gün> · kapanış" damgası basıyordu → test fikstür saatini bulamayıp 3/3 kırmızı. Seans verisinin tek
        # kaynağı fikstür API'si; bu iki yol 404 (akşam dosyaları akd/izleme vb. eskisi gibi verilir).
        return route.fulfill(status=404, body="yok")
    if yol == "/akd30.js" and os.environ.get("AKD30_DUMAN_JS"):
        return route.fulfill(status=200, body=Path(os.environ["AKD30_DUMAN_JS"]).read_bytes(),
                             headers={"content-type": "text/javascript; charset=utf-8"})
    dosya = PUBLIC / yol.lstrip("/")
    if yol in ("/akd30", "/akd30-klasik"):
        dosya = PUBLIC / (yol.lstrip("/") + ".html")
    if dosya.is_file():
        tur = mimetypes.guess_type(dosya.name)[0] or "application/octet-stream"
        if tur.startswith("text/") or tur.endswith("javascript") or tur.endswith("json"):
            tur += "; charset=utf-8"
        return route.fulfill(status=200, body=dosya.read_bytes(), headers={"content-type": tur})
    return route.fulfill(status=404, body="yok")


DUZENLER = [
    # (ad, yol, genişlik, localStorage akd30-duzen)
    ("omurga_telefon", "/akd30-klasik", 390, None),
    ("klasik_masaustu", "/akd30-klasik", 1280, "klasik"),
    ("masa", "/akd30", 1280, "masa"),
]


@pytest.fixture(scope="module")
def tarayici():
    with sync_api.sync_playwright() as p:
        b = p.chromium.launch()
        yield b
        b.close()


@pytest.mark.parametrize("ad,yol,gen,duzen", DUZENLER, ids=[d[0] for d in DUZENLER])
def test_sayfa_seans_verisiyle_hatasiz_cizer(tarayici, ad, yol, gen, duzen):
    ctx = tarayici.new_context(viewport={"width": gen, "height": 900}, device_scale_factor=1)
    try:
        if duzen:
            ctx.add_init_script(f"try{{localStorage.setItem('akd30-duzen',{json.dumps(duzen)})}}catch(e){{}}")
        _saat_sabitle(ctx)
        ctx.route("**/*", _yonlendir)
        sayfa = ctx.new_page()
        sayfa.set_default_timeout(20_000)
        hatalar: list[str] = []
        sayfa.on("pageerror", lambda e: hatalar.append(str(e)))

        def _konsol(m):   # sayfa kendi try/catch'inde yakalayıp console.error yazar (kur() hatası böyle görünür); 404 kaynak satırı sayılmaz
            if m.type == "error" and "Failed to load resource" not in m.text and "net::ERR_FAILED" not in m.text:
                hatalar.append("console.error: " + m.text[:300])
        sayfa.on("console", _konsol)
        sayfa.goto(TABAN + yol, wait_until="domcontentloaded")
        # AKD damgası görünene kadar bekle (kur() en az bir kez çalıştı demek)
        try:
            sayfa.wait_for_function(f"document.body && document.body.innerText.includes('AKD {SAAT}')", timeout=15_000)
        except sync_api.TimeoutError:
            pass
        sayfa.wait_for_timeout(1_500)   # triyaj eki (async) yüklensin
        bolum = sayfa.evaluate("window.AKD30_BOLUM_HATA ? [...window.AKD30_BOLUM_HATA] : []")
        metin = sayfa.evaluate("document.body.innerText")
        assert not hatalar, f"{ad}: sayfa JS hatası atıyor (canlıda sayfa boş kalır): {hatalar[:3]}"
        assert not bolum, f"{ad}: yalıtılmış bölüm hatası: {bolum}"
        assert f"AKD {SAAT}" in metin, f"{ad}: AKD {SAAT} damgası yok, veri çizilmedi"
        if ad == "klasik_masaustu":
            n = sayfa.evaluate("document.querySelectorAll('#piyasa .a3-pk').length")
            assert n > 0, "klasik: piyasa bölümü satır çizmedi"
        bk = sayfa.evaluate("[...document.querySelectorAll('#alarmlar .a3-tk')].map((e) => e.textContent).join('|') + ' ## ' + (document.querySelector('#alarmlar')?.textContent || 'YOK').slice(0, 200)")
        assert "bu tür" in bk, f"{ad}: alarm satırında birim karnesi (RSI) çipi yok: {bk[:120]}"
    finally:
        ctx.close()


def test_gece_seans_kapali_hatasiz_ve_durust(tarayici):
    """26.11 (Bilal 23:46'da bakıyordu): kapı yalnız seans içini sınıyordu, gece dalı hiç koşmuyordu; kartta
    'anlık · 23:46' ve alt başlıkta 'Dakikada bir yenilenir' yazıyordu. Fikstür günü 23:50 TSİ (seans kapalı):
    JS hatası yok, alt başlık 'Seans kapalı' der, fiyat notunda 'anlık ·' damgası yok."""
    veri = json.loads(HAFIF)
    ctx = tarayici.new_context(viewport={"width": 390, "height": 900}, device_scale_factor=1)
    try:
        ctx.clock.set_fixed_time(dt.datetime.fromisoformat(f"{veri['gun']}T23:50:00+03:00"))
        ctx.route("**/*", _yonlendir)
        sayfa = ctx.new_page()
        sayfa.set_default_timeout(20_000)
        hatalar: list[str] = []
        sayfa.on("pageerror", lambda e: hatalar.append(str(e)))
        sayfa.goto(TABAN + "/akd30-klasik", wait_until="domcontentloaded")
        sayfa.wait_for_timeout(4_000)
        bolum = sayfa.evaluate("window.AKD30_BOLUM_HATA ? [...window.AKD30_BOLUM_HATA] : []")
        alt = sayfa.evaluate("document.querySelector('.giris .alt-baslik')?.textContent || ''")
        fyn = sayfa.evaluate("[...document.querySelectorAll('.a3-fyn')].map((e) => e.textContent).join('|')")
        assert not hatalar, f"gece: sayfa JS hatası atıyor: {hatalar[:3]}"
        assert not bolum, f"gece: yalıtılmış bölüm hatası: {bolum}"
        assert "Seans kapalı" in alt, f"gece: alt başlık seansı açık sanıyor: {alt!r}"
        assert "anlık ·" not in fyn, f"gece: fiyat notu 'anlık' diyor: {fyn[:200]!r}"
    finally:
        ctx.close()


@pytest.mark.parametrize("yol,gen", [("/akd30-klasik", 390), ("/akd30", 1280)], ids=["klasik_telefon", "masa"])
def test_resmi_tatil_yanlis_alarm_vermez(tarayici, yol, gen):
    """24.12.2026: sayfa yalnız hafta sonunu biliyordu. 1 Ocak 2027 Cuma 12:00 TSİ (veri önceki seanstan):
    'bugün hiç gelmedi' alarmı yok, alt başlık 'Seans kapalı' der, 'canlı' damgası yok."""
    ctx = tarayici.new_context(viewport={"width": gen, "height": 900}, device_scale_factor=1)
    try:
        ctx.add_init_script(f"try{{localStorage.setItem('akd30-duzen',{json.dumps('masa' if yol == '/akd30' else 'klasik')})}}catch(e){{}}")
        ctx.clock.set_fixed_time(dt.datetime.fromisoformat("2027-01-01T12:00:00+03:00"))
        ctx.route("**/*", _yonlendir)
        sayfa = ctx.new_page()
        sayfa.set_default_timeout(20_000)
        hatalar: list[str] = []
        sayfa.on("pageerror", lambda e: hatalar.append(str(e)))
        sayfa.goto(TABAN + yol, wait_until="domcontentloaded")
        sayfa.wait_for_function("document.querySelector('#dur-saat')?.textContent.includes('AKD')", timeout=15_000)
        sayfa.wait_for_timeout(1_000)
        durum = sayfa.evaluate("document.querySelector('#dur-saat').textContent")
        alt = sayfa.evaluate("document.querySelector('.giris .alt-baslik')?.textContent || ''")
        assert not hatalar, f"tatil: sayfa JS hatası atıyor: {hatalar[:3]}"
        assert "hiç gelmedi" not in durum and "canlı" not in durum, f"tatil: durum şeridi seansı açık sanıyor: {durum!r}"
        assert "Seans kapalı" in alt, f"tatil: alt başlık seansı açık sanıyor: {alt!r}"
    finally:
        ctx.close()
