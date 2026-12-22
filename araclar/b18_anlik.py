"""B18 hedef fiyat anlık görüntü hattı (17.12.2026; taslak: _notlar/akd30/uygulama_O29/b18/isci2/b18_anlik_taslak.py).

Neden: Fintables `hisse_senedi_araci_kurum_hedef_fiyatlari` yalnız SON raporu tutar; aynı hedef_fiyat_id yerinde güncellenir,
eski rapor kaybolur. Bu betik tam görüntüyü çeker, önceki görüntüyle karşılaştırır, farkları yalnız-ekleme kipinde biriktirir.
AKD30 B18 ön kayıt kartının İ örneklemi olaylarını fark.jsonl'den alır (rapor T0 + 5 iş günü içinde ilk kez görülmeli).

Çıktı (C:/dev/akd30/veri/b18_anlik/):
  durum.json      son tam görüntü {id: satır}; atomik yazım (geçici dosya + os.replace). sha256(dosya) = son ozet sha256
  fark.jsonl      fark başına satır {"anlik","tur","id","h","k","alanlar","eski","yeni"}
                  tur: yeni | revizyon (yayın tarihi/hedef/tavsiye/kurum/hisse değişti) | duzeltme (yalnız diğer alanlar) | silindi
  ozet.jsonl      koşu başına satır {"anlik","tur": taban|fark,"satir","count","yeni","revizyon","duzeltme","silindi","sorgu","sha256","kaynak"}
  anlik/<YYYYMMDD_HHMMSS>.json.gz   görüntü değiştiğinde tam kopya (fark zinciri bozulursa --taban-dosya ile geri kurulum)
  hata.jsonl      başarısız koşu {"anlik","kod","hata"} (görüntü boşluğu izlenebilsin)
Kurallar:
  - durum.json yoksa ilk koşu yalnız TABAN yazar, fark satırı üretmez (yoksa tüm tablo sahte "yeni" olur).
    durum.json yok ama ozet.jsonl doluysa durum kaybolmuş demektir → sessiz yeniden taban yok, çıkış 2.
  - sunucu tavanı 300 satır/sorgu → WHERE hedef_fiyat_id > son sayfalama; COUNT(*) + MAX(id) teyidi; eksikse hiçbir şey yazılmaz.
  - sorgular arası ≥ 1,2 sn; 429'da bir kez bekle-dene, ikincide dur.
  - toplu silinme kalkanı: silindi > max(50, eski × %20) → yazılmaz (geçici kısmi tablo ertesi gün sahte "yeni" doğurmasın);
    gerçekse --zorla.
  - yazım sırası: kopya → fark → ozet → durum. Çökme olursa en kötü durum yinelenen fark satırıdır (anlik ile ayıklanır), kayıp değil.
Kullanım (python: C:/dev/takas-analiz/.venv/Scripts/python.exe; yalnız stdlib + fintables_dogrudan):
  b18_anlik.py                   koşu (durum yoksa taban)
  b18_anlik.py --kuru            çek + fark say, hiçbir dosya yazma
  b18_anlik.py --taban-dosya X   ilk durumu ham görüntüden kur (ağ yok; durum varsa reddeder). X: b18_sayim ham json,
                                 satır listesi, {id: satır} ya da anlik/*.json.gz
  b18_anlik.py --zorla           toplu silinme kalkanını geç
Çıkış kodu: 0 tamam · 1 beklenmeyen · 2 kullanım/ret · 3 eksik/bozuk görüntü · 4 toplu silinme kalkanı · 5 ağ/429/jeton · 6 kilit
Geri alma: bu dosya + tests/test_b18_anlik.py + veri/b18_anlik/ (veri arşivdir, silmeden önce yedekle).
"""
from __future__ import annotations

import argparse
import datetime as dt
import gzip
import hashlib
import json
import os
import sys
import time
import urllib.error
from pathlib import Path

KOK = Path(__file__).resolve().parents[1] / "veri" / "b18_anlik"
FD_YOL = "C:/dev/PORTAL/bulten/v11"
TABLO = "hisse_senedi_araci_kurum_hedef_fiyatlari"
ALAN = ("hisse_senedi_kodu", "araci_kurum_kodu", "yayin_tarihi_europe_istanbul", "tavsiye", "hedef_fiyat",
        "hedef_fiyat_tarihi_europe_istanbul", "model_portfoyde", "araci_kurum_rapor_dokuman_id")
REV_ALAN = ("yayin_tarihi_europe_istanbul", "hedef_fiyat", "tavsiye", "araci_kurum_kodu", "hisse_senedi_kodu")
TURLER = ("yeni", "revizyon", "duzeltme", "silindi")
TAVAN = 300            # Fintables sunucu tavanı (satır/sorgu)
ARALIK = 1.2           # sorgular arası en az (sn)
BEKLE_429 = 30.0       # 429 sonrası tek bekleme (sn; Retry-After daha uzunsa o, en çok 120)
AZAMI_SAYFA = 60
KILIT_ESKI = 3600      # sn; daha eski kilit bayat sayılır
AMAC = "AKD30 B18 hedef fiyat günlük anlık görüntü (revizyon arşivi)"
SQL_SAY = f"SELECT COUNT(*) AS n, MAX(hedef_fiyat_id) AS m FROM {TABLO}"
SQL_SAYFA = ("SELECT hedef_fiyat_id, " + ", ".join(ALAN) + f" FROM {TABLO} WHERE hedef_fiyat_id > {{son}} "
             f"ORDER BY hedef_fiyat_id LIMIT {TAVAN}")


class HatHata(Exception):
    def __init__(self, kod: int, mesaj: str):
        super().__init__(mesaj)
        self.kod = kod


def _id(x) -> str:
    return str(int(float(str(x).strip())))


def _tablo(metin: str) -> list[dict]:
    sat = [s.strip().strip("|").split("|") for s in metin.splitlines() if s.strip().startswith("|")]
    if len(sat) < 2:
        return []
    bas = [x.strip() for x in sat[0]]
    out = []
    for s in sat[2:]:
        if len(s) != len(bas):
            raise HatHata(3, f"tablo satırı bozuk: {len(s)} sütun, beklenen {len(bas)}")
        out.append(dict(zip(bas, (x.strip() for x in s))))
    return out


def _varsayilan_sorgu():
    if FD_YOL not in sys.path:
        sys.path.insert(0, FD_YOL)
    os.environ.setdefault("FINTABLES_FREN", "1")   # 23.12 ortak fren pilotu (PORTAL/bulten/v11/fintables_fren.py); kapatma: FINTABLES_FREN=0
    import fintables_dogrudan as fd
    return lambda sql: fd.sorgu(sql, AMAC)


class Istemci:
    """Hız sınırlı sorgu: ≥ ARALIK sn aralık; 429 → bir bekle-dene, ikincide HatHata(5). self.n = gönderilen istek."""

    def __init__(self, sorgu_fn, uyku=time.sleep):
        self.f, self.uyku, self.n, self._son = sorgu_fn, uyku, 0, None

    def __call__(self, sql: str) -> list[dict]:
        for den in (1, 2):
            if self._son is not None:
                gec = time.monotonic() - self._son
                if gec < ARALIK:
                    self.uyku(ARALIK - gec)
            self.n += 1
            try:
                t = self.f(sql)
                self._son = time.monotonic()
                break
            except urllib.error.HTTPError as e:
                self._son = time.monotonic()
                if e.code != 429:
                    raise HatHata(5, f"HTTP {e.code}") from None
                if den == 2:
                    raise HatHata(5, "429 ikinci kez: durdu (Fintables hız sınırı)") from None
                ra = None
                try:
                    ra = float((e.headers or {}).get("Retry-After"))
                except (TypeError, ValueError):
                    pass
                self.uyku(min(max(BEKLE_429, ra or 0), 120.0))
            except HatHata:
                raise
            except Exception as e:  # TOKEN_YOK / TOKEN_BITTI / MCP hata / bağlantı
                raise HatHata(5, f"{type(e).__name__}: {str(e)[:300]}") from None
        try:
            j = json.loads(t)
        except (TypeError, ValueError):
            raise HatHata(3, f"yanıt JSON değil: {str(t)[:120]}") from None
        sat = _tablo(j.get("table") or "")
        rc = j.get("row_count")
        if rc is not None and int(rc) != len(sat):
            raise HatHata(3, f"row_count {rc} ≠ ayrıştırılan {len(sat)} (yanıt kesik)")
        return sat


def _say(ist: Istemci) -> tuple[int, int | None]:
    r = ist(SQL_SAY)
    if len(r) != 1:
        raise HatHata(3, "COUNT yanıtı okunamadı")
    m = r[0].get("m")
    return int(float(r[0]["n"])), (int(float(m)) if m not in (None, "", "null") else None)


def cek(ist: Istemci) -> tuple[dict, int]:
    """Tam görüntü {id: {ALAN}} + COUNT. Eksik/sırasız/yinelenen → HatHata(3)."""
    n, m = _say(ist)
    if n <= 0:
        raise HatHata(3, "COUNT 0: boş görüntü yazılmaz (ertesi gün tüm tablo sahte 'yeni' olurdu)")
    satir: dict[str, dict] = {}
    son = 0
    for _ in range(AZAMI_SAYFA):
        parca = ist(SQL_SAYFA.format(son=son))
        if not parca:
            break
        eksik = (set(ALAN) | {"hedef_fiyat_id"}) - set(parca[0])
        if eksik:
            raise HatHata(3, f"sütun eksik: {sorted(eksik)}")
        for r in parca:
            i = _id(r["hedef_fiyat_id"])
            if i in satir or int(i) <= son:
                raise HatHata(3, f"yinelenen/sırasız id {i}")
            satir[i] = {a: r[a] for a in ALAN}
        son = int(_id(parca[-1]["hedef_fiyat_id"]))
        if len(parca) < TAVAN and len(satir) >= n:   # tavan düşse de (ör. 250) eksik varsa sürer
            break
    else:
        raise HatHata(3, f"{AZAMI_SAYFA} sayfa sınırı aşıldı")
    if len(satir) != n:                                # çekim sırasında satır eklenmiş olabilir: bir kez yeniden say
        n2, m2 = _say(ist)
        if len(satir) != n2:
            raise HatHata(3, f"eksik görüntü: çekilen {len(satir)}, COUNT {n}→{n2}")
        n, m = n2, m2
    if satir and m is not None and max(map(int, satir)) != m:
        raise HatHata(3, f"MAX(id) {m} ≠ çekilen en büyük {max(map(int, satir))}")
    return satir, n


def fark_hesapla(eski: dict, yeni: dict) -> list[dict]:
    out = []
    for i in sorted(yeni, key=int):
        r = yeni[i]
        if i not in eski:
            out.append({"tur": "yeni", "id": i, "alanlar": None, "eski": None, "yeni": r})
            continue
        e = eski[i]
        alan = [a for a in ALAN if e.get(a) != r.get(a)]
        if alan:
            tur = "revizyon" if any(a in REV_ALAN for a in alan) else "duzeltme"
            out.append({"tur": tur, "id": i, "alanlar": alan, "eski": e, "yeni": r})   # eski rapor burada korunur
    for i in sorted(set(eski) - set(yeni), key=int):
        out.append({"tur": "silindi", "id": i, "alanlar": None, "eski": eski[i], "yeni": None})
    return out


def _govde(g: dict) -> str:
    return json.dumps(g, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _atomik_yaz(yol: Path, veri: bytes) -> None:
    tmp = yol.with_name(yol.name + ".tmp")
    try:
        with open(tmp, "wb") as f:
            f.write(veri)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, yol)
    except BaseException:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise


def _ekle(yol: Path, satirlar: list[dict]) -> None:
    if not satirlar:
        return
    with open(yol, "a", encoding="utf-8") as f:
        for s in satirlar:
            f.write(json.dumps(s, ensure_ascii=False) + "\n")
        f.flush()
        os.fsync(f.fileno())


class _Kilit:
    def __init__(self, kok: Path):
        self.yol = kok / "kilit.tmp"

    def __enter__(self):
        for _ in (1, 2):
            try:
                os.close(os.open(self.yol, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
                return self
            except FileExistsError:
                if time.time() - self.yol.stat().st_mtime > KILIT_ESKI:
                    self.yol.unlink(missing_ok=True)
                    continue
                raise HatHata(6, f"başka koşu sürüyor ({self.yol})") from None
        raise HatHata(6, "kilit alınamadı")

    def __exit__(self, *a):
        self.yol.unlink(missing_ok=True)


def _yaz(kok: Path, anlik: str, goruntu: dict, govde: str, fark: list[dict], ozet: dict, eski_govde: str | None) -> None:
    """Sıra: tam kopya → fark → ozet → durum (durum en son; çökme kayıp değil yineleme üretir)."""
    (kok / "anlik").mkdir(parents=True, exist_ok=True)
    if govde != eski_govde:
        ad = anlik.replace("-", "").replace(":", "").replace("T", "_")[:15]
        yol, j = kok / "anlik" / f"{ad}.json.gz", 1
        while yol.exists():                                   # aynı saniyede ikinci kopya eskisini ezmesin
            j += 1
            yol = kok / "anlik" / f"{ad}_{j}.json.gz"
        _atomik_yaz(yol, gzip.compress(govde.encode("utf-8"), mtime=0))
    _ekle(kok / "fark.jsonl", [{"anlik": anlik, "tur": x["tur"], "id": x["id"],
                                 "h": (x["yeni"] or x["eski"])["hisse_senedi_kodu"],
                                 "k": (x["yeni"] or x["eski"])["araci_kurum_kodu"],
                                 "alanlar": x["alanlar"], "eski": x["eski"], "yeni": x["yeni"]} for x in fark])
    _ekle(kok / "ozet.jsonl", [ozet])
    if govde != eski_govde:
        _atomik_yaz(kok / "durum.json", govde.encode("utf-8"))


def _ozet(anlik, tur, goruntu, count, fark, sorgu, govde, kaynak) -> dict:
    return {"anlik": anlik, "tur": tur, "satir": len(goruntu), "count": count,
            **{t: sum(x["tur"] == t for x in fark) for t in TURLER},
            "sorgu": sorgu, "sha256": hashlib.sha256(govde.encode("utf-8")).hexdigest(), "kaynak": kaynak}


def _oku(yol: Path):
    ac = gzip.open if yol.suffix == ".gz" else open
    with ac(yol, "rt", encoding="utf-8") as f:
        return json.load(f)


def taban_kur(kok: Path, dosya: Path, kuru: bool, simdi: str) -> dict:
    if (kok / "durum.json").exists():
        raise HatHata(2, "durum.json zaten var: --taban-dosya yalnız ilk kurulumda (önce mevcut durumu yedekle/kaldır)")
    ham = _oku(dosya)
    anlik, beklenen = simdi, None
    if isinstance(ham, dict) and isinstance(ham.get("hedef"), dict):          # b18_sayim.py ham biçimi
        anlik = ham.get("cekildi") or simdi
        beklenen = ham["hedef"].get("row_count")
        ham = ham["hedef"]["satir"]
    if isinstance(ham, dict):                                                  # {id: satır} (durum / anlik kopyası)
        ham = [dict(v, hedef_fiyat_id=k) for k, v in ham.items()]
    goruntu: dict[str, dict] = {}
    for r in ham:
        eksik = (set(ALAN) | {"hedef_fiyat_id"}) - set(r)
        if eksik:
            raise HatHata(3, f"taban satırında sütun eksik: {sorted(eksik)}")
        i = _id(r["hedef_fiyat_id"])
        if i in goruntu:
            raise HatHata(3, f"taban dosyasında yinelenen id {i}")
        goruntu[i] = {a: r[a] for a in ALAN}
    if not goruntu or (beklenen is not None and int(beklenen) != len(goruntu)):
        raise HatHata(3, f"taban dosyası eksik: {len(goruntu)} satır, beklenen {beklenen}")
    govde = _govde(goruntu)
    ozet = _ozet(anlik, "taban", goruntu, beklenen, [], 0, govde, f"taban-dosya:{dosya.name}")
    if not kuru:
        kok.mkdir(parents=True, exist_ok=True)
        with _Kilit(kok):
            _yaz(kok, anlik, goruntu, govde, [], ozet, None)
    return ozet


def kos(kok: Path, ist: Istemci, kuru: bool, zorla: bool, simdi: str) -> dict:
    dyol = kok / "durum.json"
    eski_govde = None
    if dyol.exists():
        eski_govde = dyol.read_text(encoding="utf-8")
        try:
            eski = json.loads(eski_govde)
        except ValueError:
            raise HatHata(3, "durum.json okunamadı (bozuk): anlik/*.json.gz son kopyadan --taban-dosya ile geri kur") from None
        if not isinstance(eski, dict) or not eski:
            raise HatHata(3, "durum.json boş/biçimsiz: anlik/*.json.gz son kopyadan --taban-dosya ile geri kur")
    else:
        oyol = kok / "ozet.jsonl"
        if oyol.exists() and oyol.stat().st_size > 0:
            raise HatHata(2, "durum.json yok ama ozet.jsonl dolu (durum kaybolmuş): sessiz yeniden taban yok; "
                             "anlik/*.json.gz son kopyadan --taban-dosya ile geri kur")
        eski = None
    goruntu, count = cek(ist)
    govde = _govde(goruntu)
    fark = [] if eski is None else fark_hesapla(eski, goruntu)
    ozet = _ozet(simdi, "taban" if eski is None else "fark", goruntu, count, fark, ist.n, govde, "fintables_dogrudan")
    if eski and not zorla and ozet["silindi"] > max(50, 0.2 * len(eski)):
        raise HatHata(4, f"toplu silinme kalkanı: {ozet['silindi']}/{len(eski)} satır kayboldu (gerçekse --zorla)")
    if not kuru:
        kok.mkdir(parents=True, exist_ok=True)
        with _Kilit(kok):
            _yaz(kok, simdi, goruntu, govde, fark, ozet, eski_govde)
    return ozet


def main(argv=None, *, kok: Path | None = None, sorgu_fn=None, uyku=time.sleep, simdi: str | None = None) -> int:
    ap = argparse.ArgumentParser(description="B18 hedef fiyat anlık görüntü + fark arşivi")
    ap.add_argument("--kuru", action="store_true", help="çek ve say, hiçbir dosya yazma")
    ap.add_argument("--taban-dosya", type=Path, help="ilk durumu bu ham görüntüden kur (ağ yok)")
    ap.add_argument("--zorla", action="store_true", help="toplu silinme kalkanını geç")
    a = ap.parse_args(argv)
    kok = kok or KOK
    simdi = simdi or dt.datetime.now().isoformat(timespec="seconds")
    try:
        if a.taban_dosya:
            ozet = taban_kur(kok, a.taban_dosya, a.kuru, simdi)
        else:
            ozet = kos(kok, Istemci(sorgu_fn or _varsayilan_sorgu(), uyku), a.kuru, a.zorla, simdi)
    except Exception as e:
        kod = e.kod if isinstance(e, HatHata) else 1
        print(f"B18 anlik HATA kod={kod}: {e}", file=sys.stderr)
        if not a.kuru and kod != 6:
            try:
                kok.mkdir(parents=True, exist_ok=True)
                _ekle(kok / "hata.jsonl", [{"anlik": simdi, "kod": kod, "hata": f"{type(e).__name__}: {e}"[:500]}])
            except OSError:
                pass
        return kod
    print(("KURU " if a.kuru else "") + "B18 anlik: " + json.dumps(ozet, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
