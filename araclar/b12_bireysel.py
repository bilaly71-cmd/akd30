"""B12 bireysel takas payı serisi (17.12.2026, O31).

Neden: MKK bireysel/kurumsal takas oranı AKD30'da yoktu. takas_radar `ozet.csv` yalnız 02.10'dan beri, kesik (BIST30 tam kapsam
günlerin ~%60'ı) ve tarih etiketi takas tablosu başlığından geldiği için custody verisinin kendi tarihinden bazen 1 gün kayık
(16.12 etiketli THYAO 41,65 = Fintables custody 15.12). Fintables takas sayfasındaki "Bireysel yatırımcı takası grafiği" ise
2022-01-03'ten bu yana günlük seri veriyor (THYAO 1.246 nokta).

Yol (takas_api.js ile aynı ilke, jeton okunmaz/kullanılmaz): girişli Playwright profilinde (takas_radar._tarayici_profili)
bir hisse takas sayfası açılır, grafik düğmesine basılır, sitenin kendi react-query sorgu fonksiyonu (queryKey 'explorer' /
custody_stats / retail_percentage) önbellekten alınır; istek adresindeki source_id kuyruktan verilir. Her yanıtın GERÇEK
istek adresi kaydedilir, istenen kodla uyuşmayan yanıt yazılmaz (sessiz yanlış veri yok).

Çıktı (C:/dev/akd30/veri/b12_bireysel/, izlenmez):
  seri.csv     hisse,tarih,oran  (tarih = Fintables custody tarihi, takas = T+2 → o günün değeri T-2 işlemlerini içerir)
  durum.json   son koşu: zaman, hisse sayısı, son tarih, hatalar, ozet.csv çapraz kontrol sayıları
Kurallar:
  - bütünlük: istek adresindeki kod = istenen kod; ≥200 nokta; tarih artan; 0 ≤ oran ≤ 100; iki hissenin son 60 değeri aynı
    olamaz; ozet.csv ile örtüşen tarihlerde (aynı gün ya da 1 gün önce) en az bir birebir eşleşme (|Δ| ≤ 0,011) yoksa hisse yazılmaz.
  - hisse sayısı < %80 ise seri.csv yazılmaz (eski kalır), çıkış 3.
  - istekler arası ≥ 2,5 sn (kişisel kullanım, takas_toplu ile aynı hız sınıfı).
  - profil gün içi AKD döngüsüyle paylaşılır: takas_radar.profil_sira yer açar; 09:55-18:15 arası --zorla olmadan çalışmaz.
Kullanım (python: C:/dev/takas-analiz/.venv/Scripts/python.exe):
  b12_bireysel.py [--kodlar A,B] [--gorunur] [--kuru] [--zorla]
Çıkış: 0 tamam · 1 beklenmeyen · 2 seans saati · 3 eksik/bozuk · 4 giriş/grafik yok
Geri alma: bu dosya + tests/test_b12_bireysel.py + veri/b12_bireysel/.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import os
import sys
import time
from pathlib import Path

KOK = Path(__file__).resolve().parents[1] / "veri" / "b12_bireysel"
TAKAS = Path("C:/dev/takas-analiz")
OZET_CSV = TAKAS / "data" / "store" / "ozet.csv"
DUGME = 'button[aria-label*="Bireysel yatırımcı takası grafiği"]'
ARALIK_MS = 2500
ASGARI_NOKTA = 200
ASGARI_PAY = 0.8
SEANS = (dt.time(9, 50), dt.time(18, 20))

JS = r"""
async ({kodlar, aralik}) => {
  const fiber = el => el[Object.keys(el).find(k => k.startsWith('__reactFiber$'))];
  let qc = null;
  for (const el of document.querySelectorAll('main *, body > div *')) {
    for (let f = fiber(el); f && !qc; f = f.return) {
      const p = f.memoizedProps;
      if (p && p.client && typeof p.client.getQueryCache === 'function') qc = p.client;
    }
    if (qc) break;
  }
  if (!qc) return {hata: 'react-query istemcisi yok'};
  const q = qc.getQueryCache().getAll().find(q => {
    const k = JSON.stringify(q.queryKey);
    return k.includes('custody_stats') && k.includes('retail_percentage');
  });
  if (!q || !q.options || typeof q.options.queryFn !== 'function') return {hata: 'bireysel grafik sorgusu önbellekte yok'};
  window.__b12kuyruk = []; window.__b12son = null;
  if (!window.__b12sarili) {
    const asil = window.fetch;
    window.fetch = function (a, o) {
      const url = typeof a === 'string' ? a : (a && a.url);
      if (url && url.includes('/explore/') && url.includes('retail_percentage')) {
        const u = new URL(url);
        if (window.__b12kuyruk.length) {
          u.searchParams.set('source_id', window.__b12kuyruk.shift());
          a = typeof a === 'string' ? u.toString() : new Request(u.toString(), a);
        }
        window.__b12son = u.searchParams.get('source_id');
      }
      return asil.call(this, a, o);
    };
    window.__b12sarili = true;
  }
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const out = {};
  for (const kod of kodlar) {
    window.__b12kuyruk = [kod]; window.__b12son = null;
    try {
      const j = await q.options.queryFn();
      const d = (j && j.data) || j;
      out[kod] = {istek: window.__b12son, seri: Array.isArray(d) ? d.map(x => [x.date, x.value]) : null};
    } catch (e) {
      out[kod] = {hata: String(e).slice(0, 200)};
    }
    await sleep(aralik);
  }
  return {sonuc: out};
}
"""


def evren() -> list[str]:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import evren as ev  # noqa: E402
    return list(ev.BIST30)


def ozet_oku(yol: Path = OZET_CSV) -> dict[str, dict[str, float]]:
    """ozet.csv → {hisse: {tarih: bireysel_oran}} (çapraz kontrol için)."""
    out: dict[str, dict[str, float]] = {}
    if not yol.exists():
        return out
    with open(yol, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            try:
                out.setdefault(r["hisse"], {})[r["tarih"]] = float(r["bireysel_oran"])
            except (KeyError, ValueError):
                continue
    return out


def capraz(seri: list[list], ozet: dict[str, float], son_n: int = 10) -> dict:
    """ozet.csv'nin son N satırı: aynı gün / 1 önceki custody günü birebir eşleşme sayısı."""
    if not ozet:
        return {"n": 0, "ayni": 0, "onceki": 0}
    d = {t: v for t, v in seri}
    tarihler = [t for t, _ in seri]
    ayni = onceki = 0
    son = sorted(ozet)[-son_n:]
    for t in son:
        v = ozet[t]
        if t in d and abs(d[t] - v) <= 0.011:
            ayni += 1
            continue
        oncekiler = [x for x in tarihler if x < t]
        if oncekiler and abs(d[oncekiler[-1]] - v) <= 0.011:
            onceki += 1
    return {"n": len(son), "ayni": ayni, "onceki": onceki}


def dogrula(kod: str, kayit: dict, ozet: dict[str, float]) -> tuple[list[list] | None, str | None, dict]:
    if kayit.get("hata"):
        return None, kayit["hata"], {}
    if kayit.get("istek") != kod:
        return None, f"istek kodu uyuşmuyor: {kayit.get('istek')}", {}
    ham = kayit.get("seri") or []
    seri = [x for x in ham if x[1] is not None]   # MKK'nın yayımlamadığı gün (2022-12-02 vb., tüm hisselerde aynı) boş gelir
    if len(ham) - len(seri) > max(5, 0.02 * len(ham)):
        return None, f"çok boş gün: {len(ham) - len(seri)}/{len(ham)}", {}
    if len(seri) < ASGARI_NOKTA:
        return None, f"az nokta: {len(seri)}", {}
    tar = [t for t, _ in seri]
    if any(b <= a for a, b in zip(tar, tar[1:])):
        return None, "tarih artan değil", {}
    kotu = [(t, v) for t, v in seri if not isinstance(v, (int, float)) or not (0 <= v <= 100)]
    if kotu:
        return None, f"oran 0-100 dışı: {len(kotu)} nokta, ilk {kotu[0]}", {}
    cc = capraz(seri, ozet)
    if cc["n"] and cc["ayni"] + cc["onceki"] == 0:
        return None, f"ozet.csv ile eşleşme yok ({cc['n']} satır)", cc
    return [[t, float(v)] for t, v in seri], None, cc


def es_seri(seriler: dict[str, list[list]]) -> list[tuple[str, str]]:
    imza: dict[tuple, str] = {}
    cift = []
    for kod, s in seriler.items():
        k = tuple(v for _, v in s[-60:])
        if k in imza:
            cift.append((imza[k], kod))
        imza[k] = kod
    return cift


def yaz_atomik(yol: Path, metin: str) -> None:
    yol.parent.mkdir(parents=True, exist_ok=True)
    gec = yol.with_suffix(yol.suffix + ".gec")
    gec.write_text(metin, encoding="utf-8")
    os.replace(gec, yol)


def cek(kodlar: list[str], gorunur: bool) -> dict:
    sys.path.insert(0, str(TAKAS))
    from playwright.sync_api import sync_playwright
    from takas_radar.toplu import _baglam, KOD_URL, TABLO_SEC  # noqa: E402

    with sync_playwright() as pw:
        ctx = _baglam(pw, gorunur)
        try:
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            page.goto(KOD_URL.format(kod=kodlar[0]), wait_until="domcontentloaded")
            try:
                page.wait_for_selector(TABLO_SEC, timeout=25000)
                page.wait_for_selector(DUGME, timeout=15000)
            except Exception as e:  # noqa: BLE001
                return {"hata": f"giriş/takas tablosu ya da grafik düğmesi yok: {str(e)[:150]}", "cikis": 4}
            page.click(DUGME)
            hazir = False
            for _ in range(30):
                hazir = page.evaluate("""() => { const f=el=>el[Object.keys(el).find(k=>k.startsWith('__reactFiber$'))];
                  for (const el of document.querySelectorAll('main *, body > div *')) { for (let x=f(el); x; x=x.return) {
                    const p=x.memoizedProps; if (p && p.client && p.client.getQueryCache) { return p.client.getQueryCache().getAll()
                    .some(q => JSON.stringify(q.queryKey).includes('retail_percentage') && q.state.status === 'success'); } } }
                  return false; }""")
                if hazir:
                    break
                time.sleep(0.5)
            if not hazir:
                return {"hata": "grafik sorgusu 15 sn'de gelmedi", "cikis": 4}
            page.keyboard.press("Escape")
            return page.evaluate(JS, {"kodlar": kodlar, "aralik": ARALIK_MS})
        finally:
            ctx.close()


def calistir(kodlar: list[str] | None = None, *, gorunur: bool = False, kuru: bool = False, zorla: bool = False,
             simdi: dt.datetime | None = None, cekici=cek, ham_yol: str | None = None) -> int:
    simdi = simdi or dt.datetime.now()
    if not zorla and simdi.weekday() < 5 and SEANS[0] <= simdi.time() <= SEANS[1]:
        print("seans saati (09:50-18:20): profil gün içi AKD döngüsünde; --zorla olmadan çalışmaz")
        return 2
    kodlar = kodlar or evren()
    t0 = time.time()
    ham = cekici(kodlar, gorunur)
    if ham_yol:
        Path(ham_yol).write_text(json.dumps(ham, ensure_ascii=False), encoding="utf-8")
    if ham.get("hata"):
        print("HATA:", ham["hata"])
        return int(ham.get("cikis", 4))
    ozet = ozet_oku()
    seriler: dict[str, list[list]] = {}
    hatalar: dict[str, str] = {}
    kontrol: dict[str, dict] = {}
    for kod in kodlar:
        s, h, cc = dogrula(kod, ham["sonuc"].get(kod, {"hata": "yanıt yok"}), ozet.get(kod, {}))
        if cc:
            kontrol[kod] = cc
        if h:
            hatalar[kod] = h
        else:
            seriler[kod] = s
    for a, b in es_seri(seriler):
        hatalar[b] = f"son 60 değer {a} ile aynı"
        seriler.pop(b, None)
    son_tarih = max((s[-1][0] for s in seriler.values()), default=None)
    durum = {"zaman": simdi.isoformat(timespec="seconds"), "istenen": len(kodlar), "yazilan": len(seriler),
             "son_tarih": son_tarih, "ilk_tarih": min((s[0][0] for s in seriler.values()), default=None),
             "nokta": sum(len(s) for s in seriler.values()), "hatalar": hatalar,
             "ozet_capraz": {"ayni": sum(c["ayni"] for c in kontrol.values()),
                             "onceki": sum(c["onceki"] for c in kontrol.values()),
                             "satir": sum(c["n"] for c in kontrol.values())},
             "sure_sn": round(time.time() - t0, 1)}
    print(json.dumps(durum, ensure_ascii=False))
    if len(seriler) < ASGARI_PAY * len(kodlar):
        print(f"EKSİK: {len(seriler)}/{len(kodlar)} < %{int(ASGARI_PAY * 100)} → seri.csv yazılmadı")
        if not kuru:
            yaz_atomik(KOK / "durum.json", json.dumps(durum, ensure_ascii=False, indent=1))
        return 3
    if kuru:
        return 0
    satirlar = ["hisse,tarih,oran"] + [f"{k},{t},{v:g}" for k in sorted(seriler) for t, v in seriler[k]]
    yaz_atomik(KOK / "seri.csv", "\n".join(satirlar) + "\n")
    yaz_atomik(KOK / "durum.json", json.dumps(durum, ensure_ascii=False, indent=1))
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="B12 bireysel takas payı serisi (Fintables custody, 2022'den)")
    ap.add_argument("--kodlar", help="virgüllü; varsayılan BIST30 evreni")
    ap.add_argument("--gorunur", action="store_true")
    ap.add_argument("--kuru", action="store_true", help="çek + doğrula, yazma")
    ap.add_argument("--zorla", action="store_true", help="seans saatinde de çalış")
    ap.add_argument("--ham", help="ham yanıtı bu dosyaya yaz (teşhis)")
    a = ap.parse_args(argv)
    try:
        return calistir([k.strip().upper() for k in a.kodlar.split(",")] if a.kodlar else None,
                        gorunur=a.gorunur, kuru=a.kuru, zorla=a.zorla, ham_yol=a.ham)
    except Exception as e:  # noqa: BLE001
        print("BEKLENMEYEN:", repr(e)[:300])
        return 1


if __name__ == "__main__":
    sys.exit(main())
