"""AKD30 alarm karnesi (G4): her alarmdan sonra fiyat ne yaptı?

Girdi (yalnız okur):
  data/raw/akd30_pano/alarm_durum.json   günün tüm alarmları (akd30_alarm.tur yazar)
  logs/akd30_alarm.log                    yedek kaynak (id yok; an+tip+hisse+kurum ile birleşir)
  --replay                                 geçmiş gün: akd30_alarm.replay(gun) ile alarmlar yeniden üretilir
  data/raw/anlik/<GUN>/fiyat_1dk.json     1 dk kapanış {hisse: {"HH:MM": fiyat}} (anahtar = mumun bitiş dakikası)

Çıktı:
  data/raw/akd30_karne/<GUN>.json         kalıcı arşiv (alarm başına sonuç)
  data/raw/akd30_pano/alarm_karne.json    portal için: bugünün alarmları + gün özeti + çok günlük özet

Kurallar:
  - Alarm fiyatı = alarm anındaki 1 dk kapanış (yoksa en çok 3 dk önceki; akd30_alarm.FIYAT_TOL ile aynı).
  - +15/+30/+60 dk: o dakikanın kapanışı (yoksa en çok 3 dk önceki). Hedef dakika verinin sonunu aşıyorsa:
      gün kapandıysa günün son fiyatı kullanılır, durum "son_fiyat"; gün sürüyorsa "bekliyor" (puanlanmaz).
  - Beklenen yön: alis_satisa / ani_satis = aşağı; satis_alisa / ani_alis = yukarı;
      piyasa_donusu = kurum alıcıyken dönüş -> aşağı, satıcıyken -> yukarı (ölçü = kıyas endeksi);
      faz_degisimi = toplama -> yukarı, dağıtım -> aşağı; ta_akd / ta = alarmın `ta.yon` alanı
      (long -> yukarı, short -> aşağı; 17.11'e kadar tanınmıyordu -> bu tipler hiç puanlanmıyordu).
  - Kıyas: fiyat_1dk'da "XU030" varsa o; yoksa BIST30 eşit ağırlık ortalaması (aynı kaynak, aynı dakika anahtarı,
      ek istek yok). XU030'u udf/history listesine eklemek akd30_canli'nin işi (Chrome içi istek); eklenince
      bu dosya kendiliğinden XU030'a geçer, "kiyas" alanı hangisinin kullanıldığını yazar.
  - Fiyat yoksa null + durum "yok"; uydurma yok. n < 20 olan özet "yetersiz" (sonuç ipucu, kanıt değil).
  - C (03.11): `es` = eşzamanlı getiri (%, ham): olay başından alarm anına fiyat değişimi. Dönüş alarmı: bölüm başı
      (etki.bas / mesajdaki "başından (HH:MM)") → alarm; ani: son N dk (mesaj, yoksa 1) → alarm; faz/ayrisma/diğer
      hisse alarmı: önceki kapanış → alarm (gün); piyasa_donusu: XU030 önceki kapanış → alarm. `es_bas` başlangıç.
      Özet `es`: {n, ort (ham), ort_y (beklenen yöne göre), d/n_d (sonraki getiri es ile aynı işaretli = devam), r}.
      Akış fiyatı aynı anda açıklar, sonraki barda tersine dönebilir (kripto.md §3) → "devam mı tersine mi" ölçüsü.
  - Ters yön: `ters` = n_puan − isabet, `p_ters` = tek yönlü binom P(X ≥ ters | n_puan, 0,5); tip ve tip×kurum.
      `kontra`: "aday" (n_puan ≥ 20, BH q < 0,05, aynı ufuktaki gruplar arası) | "ipucu" (ters > %50 ve p < 0,10).
  - `kyn` (17.11) = alarmın kaynağı: "durum"/"log"/"replay" = ekranda görünen nüfus · "olay" = yalnız
      `akd30_pano/ta_olay_<GUN>.jsonl`'de duran (üretilmiş, duruma girmemiş) alarm. Özetlerin TAMAMI görünen
      nüfustan gelir; üretilen nüfus yalnız `genel_olay` / `tip_olay` / `n_olay` / `n_uretilen`'da.
      Log satırı aynı alarmı `ta` yükü olmadan kurabildiği için olay satırı düşürülmez, görünen satırın yanında
      ayrı kayıt olur; üretilen nüfus özeti çifti olan anahtarda olay satırını kullanır (çift sayım yok).
      İki nüfus hiçbir yerde toplanmaz.
  - `rp` = 1: alarm canlıda üretilmedi, yeniden başlatmada replay ile kuruldu (logda "(replay)", ya da --replay ile
      yalnız yeniden üretildi). Özet `genel` tümü, `genel_canli` / `tip_canli` yalnız canlı.
  - ayrisma (B): beklenen yön alarmın `beklenen` alanı ("yukari"/"asagi"); yoksa None.

Elle:  C:/dev/takas-analiz/.venv/Scripts/python.exe C:/dev/akd30/araclar/akd30_karne.py [GUN] [--replay]
Döngü: import akd30_karne; akd30_karne.guncelle()   -> kısa durum satırı döner, hata fırlatmaz.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import statistics
import sys
from pathlib import Path

AKD = Path(__file__).resolve().parents[1]   # bu depo (kod)
KOK = Path(__import__("os").environ.get("TAKAS_KOK", "C:/dev/takas-analiz"))   # veri + takas_radar paketi
sys.path.insert(0, str(AKD / "araclar"))
import akd30_anlik  # noqa: E402

try:   # 16.12 (W5 bağlama 6): gün portföyü + kayma ölçüsü tek kaynaktan; yoksa yeni alanlar yazılmaz, karne aynen sürer
    import karne_olcu as _KO  # noqa: E402
except Exception:  # noqa: BLE001
    _KO = None

ANLIK = KOK / "data/raw/anlik"
PANO = KOK / "data/raw/akd30_pano"
ARSIV = KOK / "data/raw/akd30_karne"
LOG = KOK / "logs/akd30_alarm.log"

# 17.11 (T3-3): alarm kaynağı etiketi. İKİ NÜFUS KARIŞMAZ:
#   "durum"/"log"/"replay" = Bilal'in ekranda gördüğü alarmlar (alarm_durum.json + log) -> `genel`, `genel_canli`
#   "olay"                 = yalnız ta_olay_<GUN>.jsonl'de duran, üretilmiş ama duruma girmemiş alarmlar
# Üretilen nüfus ("kural öngörüyor mu?") ayrı anahtarlarda: `genel_olay`, `tip_olay`, `n_olay`.
KYN_GORUNEN = ("durum", "log", "replay")
KYN_OLAY = "olay"
UFUK = (15, 30, 60)
FIYAT_TOL = 3
KAPANIS_DK = 18 * 60          # sürekli işlem 18:00'de biter; veri bunu geçtiyse ya da saat 18:15'i geçtiyse gün kapalı
MIN_N = 20
SURUM = 1
SOZLESME = AKD / "veri/islem_maliyet.json"   # D04 maliyet sözleşmesi (karne_olcu.SOZLESME ile aynı dosya)
_SZ: dict = {}


def _sozlesme() -> dict | None:
    """islem_maliyet.json (mtime önbellekli, 5 dk döngüde her grup için yeniden okunmaz). Okunamazsa None:
    `kayma_net_bp` yazılmaz, `bp`/`tG` ve eski % alanları aynen."""
    try:
        mt = SOZLESME.stat().st_mtime
        if _SZ.get("mt") != mt:
            S = json.loads(SOZLESME.read_text(encoding="utf-8"))
            float(S["komisyon_bp"]), S["kayma"]["gidis_donus_adim"], S["fiyat_adim_tablosu"][0]   # biçim sınaması
            _SZ.clear()
            _SZ.update(mt=mt, S=S)
        return _SZ["S"]
    except Exception:  # noqa: BLE001
        return None


def _maliyet_alanlari(fz: list[dict], u: str) -> dict:
    """16.12 (W5 bağlama 6, karne_olcu.olcu ile aynı tanım): XU030'a göre yönlü fazla getiri, bp, GÜN PORTFÖYÜ birimi.
    bp = günlerin (gün içi eşit ağırlıklı) ortalaması · kayma_net_bp = aynısı, olay başı (fz − komisyon − kayma)
    ile; kayma = gidiş-dönüş fiyat adımı, alarm fiyatından (yoksa grubun medyanı) · tG = gün serisi brüt t'si (<2 gün
    None → yazılmaz). Eski `ort_fazla_yonlu` (% , olay ortalaması) yanında durur, değişmez. Gün: satırın `gun`
    alanı (çok gün özetinde coklu_ozet yazar), yoksa tek gün. Hata → {} (karne yazımı durmaz)."""
    if _KO is None or not fz:
        return {}
    try:
        ol = [{"gun": r.get("gun") or "", "fz": (1 if r["yon"] == "yukari" else -1) * float(r["u"][u]["fazla"]) * 100,
               "fiyat": r.get("fiyat")} for r in fz]
        gm = list(_KO.gun_portfoyu(ol, "fz").values())
        o = {"bp": round(sum(gm) / len(gm), 1)}
        t = _KO.t_ort(gm)
        if t is not None:
            o["tG"] = round(t, 2)
        S = _sozlesme()
        if S is not None:
            ks = [_KO.kayma_bp(x["fiyat"], S) if isinstance(x["fiyat"], (int, float)) else None for x in ol]
            var = [k for k in ks if k is not None]
            yedek = statistics.median(var) if var else 0.0   # karne_olcu.olcu: eksik kayma = medyan
            kom = float(S["komisyon_bp"])
            for x, k in zip(ol, ks):
                x["kn"] = x["fz"] - kom - (k if k is not None else yedek)
            kn = list(_KO.gun_portfoyu(ol, "kn").values())
            o["kayma_net_bp"] = round(sum(kn) / len(kn), 1)
        return o
    except Exception:  # noqa: BLE001
        return {}

YON = {"alis_satisa": -1, "ani_satis": -1, "satis_alisa": 1, "ani_alis": 1}
# 17.11 (T3-3) eşleme düzeltmesi: ta_akd / ta alarmlarının beklenen yönü alarmın `ta.yon` alanında gelir
# ("long"/"short"); tip YON'da olmadığı için beklenen_yon None dönüyor, bütün ta_akd alarmları puanlanmıyordu
# (karne n=0 "karnesi yok" hükmü bir ölçüm hatasının ürünüydü).
TA_TIP = ("ta_akd", "ta")
TA_YON = {"long": 1, "short": -1}


# ---------------------------------------------------------------- yardımcılar
def dk(an: str) -> int:
    return int(an[:2]) * 60 + int(an[3:5])


def an_str(d: int) -> str:
    return f"{d // 60:02d}:{d % 60:02d}"


def _oku(yol: Path):
    try:
        return json.loads(yol.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def fiyat_at(seri: dict | None, d: int) -> tuple[float | None, str | None]:
    """d dakikasındaki kapanış; yoksa en çok FIYAT_TOL dk önceki. Döner (fiyat, kullanılan an)."""
    if not seri:
        return None, None
    for i in range(FIYAT_TOL + 1):
        a = an_str(d - i)
        v = seri.get(a)
        if v:
            return float(v), a
    return None, None


def beklenen_yon(a: dict) -> int | None:
    tip = a.get("tip")
    if tip in YON:
        return YON[tip]
    if tip in TA_TIP:   # 17.11: TA × akış alarmı; yön bölge olayından (akd30_ta_olay._alarm -> ta.yon)
        return TA_YON.get(str((a.get("ta") or {}).get("yon") or ""))
    if tip == "ayrisma":   # B: alan alarmda; log kaynağında yoksa None
        return {"yukari": 1, "asagi": -1}.get(a.get("beklenen"))
    if tip == "piyasa_donusu":
        t = a.get("tepe_tl")
        if t is None:
            m = re.search(r"piyasa-[^-]+-(al|sat)-", a.get("id", ""))
            return (-1 if m.group(1) == "al" else 1) if m else None
        return -1 if t > 0 else 1
    if tip == "faz_degisimi":
        m = re.search(r"faz-[^-]+-([td])-", a.get("id", ""))
        return (1 if m.group(1) == "t" else -1) if m else None
    return None


# ---------------------------------------------------------------- alarm kaynakları
_LOG_RE = re.compile(r"^(\d{4}-\d{2}-\d{2}) (\d{2}:\d{2}) \[(\w+)\] (\S+) (\S+) (\S*) \| (.*)$")


def _kural(a: dict) -> str:
    t = a.get("ta")
    return str(t.get("kural") or "") if isinstance(t, dict) else ""


def _anahtar(a: dict) -> tuple:
    # 19.11 (tur 7, A4): aynı dakikada aynı hisse/kurumda iki TA kuralı (ör. K1 + K4/K8) AYRI alarmdır → kural anahtarda
    # (eskiden biri ötekini eziyordu; 19.11'de 3 K1 düştü). Log satırı kural taşımaz: onun eşleşmesi ilk dört alanla
    # yapılır (`_kuralsiz_var`, log'daki yakin kontrolü, olay eşleşmesindeki kuralsız eş), yoksa ikiz sayılırdı.
    return (a.get("an"), a.get("tip"), a.get("hisse"), a.get("kurum") or "", _kural(a))


def _kuralsiz_var(kay: dict, k: tuple) -> bool:
    """Kural taşımayan satır (log/replay) aynı dakikadaki herhangi bir kuralın eşi sayılır."""
    return k in kay or (not k[4] and any(x[:4] == k[:4] for x in kay))


def _log_satirlari(gun: str) -> list[tuple]:
    """Günün log satırları: (an, onem, tip, hisse, kurum, mesaj, replay_mi)."""
    out = []
    try:
        for satir in LOG.read_text(encoding="utf-8").splitlines():
            m = _LOG_RE.match(satir)
            if not m or m.group(1) != gun:
                continue
            _, an, onem, tip, hisse, kurum, mesaj = m.groups()
            rp = mesaj.endswith(" (replay)")
            out.append((an, onem, tip, hisse, kurum, mesaj[:-9] if rp else mesaj, rp))
    except OSError:
        pass
    return out


def _rp(a: dict, loglar: list[tuple], varsayilan: int) -> int:
    """C: ±3 dk içinde aynı tip/hisse/kurum için canlı log satırı varsa 0; yalnız "(replay)" satırı varsa 1; hiç yoksa varsayılan."""
    k = (a.get("tip"), a.get("hisse"), a.get("kurum") or "")
    yakin = [x[6] for x in loglar if (x[2], x[3], x[4]) == k and abs(dk(x[0]) - dk(a["an"])) <= 3]
    if not yakin:
        return varsayilan
    return 1 if all(yakin) else 0


def _olay_alarmlari(gun: str) -> list[dict]:
    """`akd30_pano/ta_olay_<GUN>.jsonl` içindeki `kayit=="alarm"` satırları: akd30_ta_olay'ın canlıda ürettiği
    alarm sözlüğünün tamamı, `ta` alt sözlüğü (ve `ta.yon`) dahil. Dosya yoksa/bozuksa boş liste (hata fırlatmaz)."""
    out = []
    yol = PANO / f"ta_olay_{gun}.jsonl"
    try:
        for satir in yol.read_text(encoding="utf-8").splitlines():
            if '"alarm"' not in satir:
                continue
            try:
                a = json.loads(satir)
            except ValueError:
                continue
            if a.get("kayit") == "alarm" and a.get("an") and a.get("tip"):
                a.pop("kayit", None)
                out.append(a)
    except OSError:
        pass
    return out


def alarmlari_oku(gun: str, replay: bool = False) -> tuple[list[dict], list[str]]:
    """Durum + log (+ istenirse replay) + ta_olay jsonl birleşimi. Döner (alarmlar, kaynaklar).
    Her alarma `rp` (0/1) ve `kyn` ("durum"/"log"/"replay"/"olay") yazılır (kopya). Tekilleme `_anahtar()` ile,
    sıra önemli: görünen kaynaklar önce, `olay` en sonda -> aynı alarm iki nüfusta birden sayılmaz."""
    kay: dict[tuple, dict] = {}
    kaynak = []
    loglar = _log_satirlari(gun)
    d = _oku(PANO / "alarm_durum.json")
    if d and d.get("gun") == gun and d.get("alarmlar"):
        for a in d["alarmlar"]:
            kay[_anahtar(a)] = dict(a, rp=_rp(a, loglar, 0), kyn="durum")
        kaynak.append(f"alarm_durum ({len(d['alarmlar'])})")
    if replay or not kay:
        try:
            import akd30_alarm
            m = akd30_alarm.replay(gun)
            for a in m.alarmlar:
                if not _kuralsiz_var(kay, _anahtar(a)):
                    kay[_anahtar(a)] = dict(a, rp=_rp(a, loglar, 1), kyn="replay")
            kaynak.append(f"replay ({len(m.alarmlar)})")
        except Exception as e:  # noqa: BLE001
            kaynak.append(f"replay hata {type(e).__name__}")
    try:
        n = 0
        for an, onem, tip, hisse, kurum, mesaj, rp in loglar:
            a = {"id": f"{gun}-log-{tip}-{hisse}-{kurum}-{an}", "an": an, "tip": tip, "hisse": hisse,
                 "kurum": kurum, "onem": onem, "mesaj": mesaj, "tepe_tl": None, "rp": int(rp), "kyn": "log"}
            yakin = any(k[1:4] == _anahtar(a)[1:4] and abs(dk(k[0]) - dk(an)) <= 3 for k in kay)   # G5: yeniden başlatmada
            if tip == "faz_degisimi":   # replay aynı alarmı ±1-3 dk kaydırıp üretebiliyor (02.11 PGSUS 12:28/12:29) → tekrar sayma
                y = "t" if "toplama" in mesaj else "d" if "dağıtım" in mesaj else ""
                a["id"] = f"{gun}-faz-{hisse}-{y}-{an}" if y else a["id"]   # beklenen_yon id'den okur
            if not yakin:
                if tip == "piyasa_donusu":   # yön mesajdan: "kadar aldı" -> alıcıydı
                    a["tepe_tl"] = 1 if ("net alıcıydı" in mesaj or "kadar aldı" in mesaj) else -1 if ("net satıcıydı" in mesaj or "kadar sattı" in mesaj) else None   # 08.11 yeni cümle + eski
                kay[_anahtar(a)] = a
                n += 1
        if n:
            kaynak.append(f"log +{n}")
    except OSError:
        pass
    # 3. kaynak: TA olay günlüğü (ta_olay_<GUN>.jsonl) — `ta` yükünü (ta.yon) TAŞIYAN tek geçmiş kaynak.
    # Log satırı aynı alarmı `ta` olmadan yeniden kurduğu için tekilleme anahtarını KAPIYOR ve yön kayboluyordu.
    # Çözüm: olay satırı (i) hiç eşi yoksa yeni alarm, (ii) eşi var ama yükü yoksa görünen satırın YANINDA
    # ayrı `kyn="olay"` kaydı olarak durur. Görünen nüfusun satırları ve sayıları DEĞİŞMEZ; üretilen nüfus
    # özeti (`genel_olay`) çifti olan anahtarda olay satırını kullanır (çift sayım yok, bkz. ozet()).
    n = n_ek = 0
    ek_olay: list[dict] = []
    for a in _olay_alarmlari(gun):
        k = _anahtar(a)
        var = kay.get(k)
        if var is None and k[4]:   # 19.11: log satırı aynı alarmı kuralsız kurar → kuralsız eşiyle eşleş (eski davranış)
            var = kay.get(k[:4] + ("",))
        if var is None:
            kay[k] = dict(a, rp=_rp(a, loglar, 1), kyn=KYN_OLAY)
            n += 1
        elif a.get("ta") and not var.get("ta"):
            ek_olay.append(dict(a, rp=int(var.get("rp") or 1), kyn=KYN_OLAY))
            n_ek += 1
    if n or n_ek:
        kaynak.append(f"olay +{n}" + (f" (+{n_ek} yük tamamlama)" if n_ek else ""))
    nrp = sum(1 for a in kay.values() if a.get("rp"))
    if nrp:
        kaynak.append(f"replay etiketli {nrp}")
    return sorted(list(kay.values()) + ek_olay,
                  key=lambda a: (a["an"], a.get("tip", ""), a.get("hisse", ""), a.get("kyn", ""))), kaynak


# ---------------------------------------------------------------- kıyas
class Kiyas:
    def __init__(self, f: dict):
        self.xu = f.get("XU030")
        self.ad = "XU030" if self.xu else "BIST30 eşit ağırlık"
        self.f = f
        self.uye = [h for h in akd30_anlik.BIST30 if f.get(h)]

    def getiri(self, d0: int, d1: int) -> float | None:
        if self.xu:
            a, _ = fiyat_at(self.xu, d0)
            b, _ = fiyat_at(self.xu, d1)
            return (b / a - 1) * 100 if a and b else None
        g = []
        for h in self.uye:
            a, _ = fiyat_at(self.f[h], d0)
            b, _ = fiyat_at(self.f[h], d1)
            if a and b:
                g.append((b / a - 1) * 100)
        return sum(g) / len(g) if len(g) >= 20 else None   # yarıdan azı varsa kıyas yok


# ---------------------------------------------------------------- eşzamanlı getiri (C)
_BAS_RE = re.compile(r"başından \(≤?(\d{2}:\d{2})\)")
_SON_RE = re.compile(r"son (\d+) dk")


def es_hesapla(a: dict, f: dict, onceki: dict | None) -> tuple[float | None, str | None]:
    """Olay başından alarm anına fiyat değişimi (%, ham) ve başlangıç ("HH:MM" ya da "gun"). Fiyat yoksa (None, None)."""
    tip, h, d1 = a.get("tip"), a.get("hisse"), dk(a["an"])
    if tip == "piyasa_donusu":
        h = "XU030"
    seri = f.get(h)
    p1, _ = fiyat_at(seri, d1)
    if not p1:
        return None, None
    bas = None
    e = a.get("etki")
    if isinstance(e, dict) and e.get("bas"):
        bas = str(e["bas"]).lstrip("≤")
    elif tip in ("alis_satisa", "satis_alisa"):
        m = _BAS_RE.search(a.get("mesaj") or "")
        bas = m.group(1) if m else None
    elif tip in ("ani_alis", "ani_satis"):
        m = _SON_RE.search(a.get("mesaj") or "")
        bas = an_str(d1 - (int(m.group(1)) if m else 1))
    elif tip in TA_TIP:   # 17.11: olayın başı = bölge olayının anı (ta.olay_an); biçim bozuksa gün başı
        v = str((a.get("ta") or {}).get("olay_an") or "")
        bas = v if re.fullmatch(r"\d{2}:\d{2}", v) else None
    if bas:
        p0, _ = fiyat_at(seri, dk(bas))
        return (round((p1 / p0 - 1) * 100, 3), bas) if p0 else (None, None)
    p0 = (onceki or {}).get(h) or (float(seri[min(seri)]) if seri else None)   # önceki kapanış; yoksa ilk 1 dk mum
    return (round((p1 / float(p0) - 1) * 100, 3), "gun") if p0 else (None, None)


def binom_ust(k: int, n: int) -> float:
    """Tek yönlü P(X ≥ k), X ~ Binom(n, 0,5)."""
    from math import comb
    return sum(comb(n, i) for i in range(k, n + 1)) / 2 ** n if n else 1.0


def bh(p: list[float]) -> list[float]:
    """Benjamini-Hochberg q değerleri (aynı sırada)."""
    m = len(p)
    sira = sorted(range(m), key=lambda i: p[i])
    q = [1.0] * m
    en = 1.0
    for r in range(m, 0, -1):
        i = sira[r - 1]
        en = min(en, p[i] * m / r)
        q[i] = en
    return q


def _pearson(x: list[float], y: list[float]) -> float | None:
    n = len(x)
    if n < 3:
        return None
    mx, my = sum(x) / n, sum(y) / n
    sx = sum((a - mx) ** 2 for a in x) ** 0.5
    sy = sum((b - my) ** 2 for b in y) ** 0.5
    return round(sum((a - mx) * (b - my) for a, b in zip(x, y)) / (sx * sy), 2) if sx and sy else None


# ---------------------------------------------------------------- puanlama
def gun_kapali(gun: str, son_dk: int | None) -> bool:
    simdi = dt.datetime.now()
    if gun < simdi.date().isoformat():
        return True
    if son_dk is not None and son_dk >= KAPANIS_DK:
        return True
    return simdi.hour * 60 + simdi.minute >= KAPANIS_DK + 15


def trend(a: dict, yon: int | None, f: dict, onceki: dict | None) -> str | None:
    """G5: alarm yönü alarm anındaki XU030 gün değişimiyle (önceki kapanışa göre) aynıysa 'yonunde', tersse 'ters'.
    Alarmda baglam (Motor.baglam) varsa o; yoksa fiyat_1dk'dan aynı tanımla hesaplanır."""
    b = a.get("baglam")
    if isinstance(b, dict) and b.get("trend"):
        return b["trend"]
    xo = (onceki or {}).get("XU030")
    p, _ = fiyat_at(f.get("XU030"), dk(a["an"]))
    if not (yon and xo and p) or p == xo:
        return None
    return "yonunde" if (p > xo) == (yon > 0) else "ters"


def puanla(gun: str, alarmlar: list[dict], f: dict, onceki: dict | None = None) -> tuple[list[dict], str]:
    kiyas = Kiyas(f)
    tum_son = max((dk(max(s)) for s in f.values() if s), default=None)
    kapali = gun_kapali(gun, tum_son)
    goruldu: set[tuple] = set()
    out = []
    for a in alarmlar:
        yon = beklenen_yon(a)
        piyasa = a.get("tip") == "piyasa_donusu"
        seri = None if piyasa else f.get(a.get("hisse"))
        d0 = dk(a["an"])
        anahtar = (a.get("tip"), a.get("hisse"), a.get("kurum"), yon)
        r = {"id": a.get("id"), "an": a["an"], "tip": a.get("tip"), "hisse": a.get("hisse"),
             "kurum": a.get("kurum") or "", "kurum_adi": a.get("kurum_adi") or (akd30_anlik.ad(a["kurum"]) if a.get("kurum") else ""),
             "onem": a.get("onem"), "yon": {1: "yukari", -1: "asagi"}.get(yon), "ilk": anahtar not in goruldu,
             "olcu": kiyas.ad if piyasa else "hisse", "trend": trend(a, yon, f, onceki), "u": {}}
        r["es"], r["es_bas"] = es_hesapla(a, f, onceki)
        r["rp"] = int(a.get("rp") or 0)
        r["kyn"] = a.get("kyn") or "durum"   # 17.11: nüfus etiketi (özetler bunun üzerinden ayrılır)
        if a.get("cfar"):   # 13.11 S-ALARM: CFAR gölge eşiği etiketi (alarm kuralı değişmez)
            r["cfar"] = a["cfar"]
        goruldu.add(anahtar)
        if piyasa:
            r["fiyat"] = None
        else:
            p0, a0 = fiyat_at(seri, d0)
            r["fiyat"], r["fiyat_an"] = p0, a0
        son_seri_dk = (dk(max(seri)) if seri else None) if not piyasa else tum_son
        for u in UFUK:
            hedef = d0 + u
            s = {"durum": "yok", "getiri": None, "kiyas": None, "fazla": None, "isabet": None}
            if yon is None or son_seri_dk is None:
                r["u"][str(u)] = s
                continue
            if hedef > son_seri_dk:
                if not kapali:
                    s["durum"] = "bekliyor"
                    r["u"][str(u)] = s
                    continue
                hedef, s["durum"] = son_seri_dk, "son_fiyat"
            else:
                s["durum"] = "tamam"
            bg = kiyas.getiri(d0, hedef)
            s["kiyas"] = None if bg is None else round(bg, 3)
            if piyasa:
                g = bg
            else:
                p1, a1 = fiyat_at(seri, hedef)
                g = (p1 / r["fiyat"] - 1) * 100 if p1 and r["fiyat"] else None
                s["fiyat"], s["an"] = p1, a1
                if g is not None and bg is not None:
                    s["fazla"] = round(g - bg, 3)
            if g is None:
                s["durum"] = "yok"
                r["u"][str(u)] = s
                continue
            s["getiri"] = round(g, 3)
            s["isabet"] = g * yon > 0
            if s["fazla"] is not None:
                s["isabet_fazla"] = s["fazla"] * yon > 0
            r["u"][str(u)] = s
        out.append(r)
    return out, kiyas.ad


def _ozet_grup(sonuclar: list[dict], u: str) -> dict:
    p = [r for r in sonuclar if r["u"].get(u, {}).get("durum") in ("tamam", "son_fiyat") and r["yon"]]
    n = len(p)
    if not n:
        return {"n": 0, "yetersiz": True}
    yon = lambda r: 1 if r["yon"] == "yukari" else -1  # noqa: E731
    isabet = sum(1 for r in p if r["u"][u]["isabet"])
    notr = sum(1 for r in p if r["u"][u]["getiri"] == 0)
    fz = [r for r in p if r["u"][u].get("fazla") is not None]
    np_ = n - notr   # G5: nötr (getiri 0) ne isabet ne ıska; oran nötrler hariç
    o = {"n": n, "isabet": isabet, "n_puan": np_, "isabet_pct": round(100 * isabet / np_, 1) if np_ else None, "notr": notr,
         "ort_getiri": round(sum(r["u"][u]["getiri"] for r in p) / n, 3),
         "ort_yonlu": round(sum(r["u"][u]["getiri"] * yon(r) for r in p) / n, 3)}
    if fz:
        o["n_fazla"] = len(fz)
        o["isabet_fazla_pct"] = round(100 * sum(1 for r in fz if r["u"][u]["isabet_fazla"]) / len(fz), 1)
        o["ort_fazla_yonlu"] = round(sum(r["u"][u]["fazla"] * yon(r) for r in fz) / len(fz), 3)
        o.update(_maliyet_alanlari(fz, u))   # 16.12 W5: bp · kayma_net_bp · tG (gün portföyü), % alanları aynen
    o["son_fiyat"] = sum(1 for r in p if r["u"][u]["durum"] == "son_fiyat")
    # C: ters yön isabeti (nötr hariç) + tek yönlü binom
    o["ters"] = np_ - isabet
    if np_:
        o["ters_pct"] = round(100 * o["ters"] / np_, 1)
        o["p_ters"] = round(binom_ust(o["ters"], np_), 4)
    # C: eşzamanlı getiri ↔ sonraki getiri
    e = [(r["es"], r["u"][u]["getiri"], yon(r)) for r in p if r.get("es") is not None]
    if e:
        dv = [(x, g) for x, g, _ in e if x and g]
        o["es"] = {"n": len(e), "ort": round(sum(x for x, _, _ in e) / len(e), 3),
                   "ort_y": round(sum(x * y for x, _, y in e) / len(e), 3),
                   "d": sum(1 for x, g in dv if (x > 0) == (g > 0)), "n_d": len(dv),
                   "r": _pearson([x for x, _, _ in e], [g for _, g, _ in e])}
    if n < MIN_N:
        o["yetersiz"] = True
    return o


def _kontra(gruplar: dict) -> None:
    """Gruplar arası BH; ters isabet anlamlı > %50 → kontra 'aday', zayıf → 'ipucu'. Yerinde yazar."""
    ad = [k for k, o in gruplar.items() if o.get("p_ters") is not None]
    for k, q in zip(ad, bh([gruplar[k]["p_ters"] for k in ad])):
        o = gruplar[k]
        o["q_ters"] = round(q, 4)
        if o["ters_pct"] > 50:
            if o["n_puan"] >= MIN_N and q < 0.05:
                o["kontra"] = "aday"
            elif o["p_ters"] < 0.10:
                o["kontra"] = "ipucu"


def es_yorum(tip: str, o: dict, u: str) -> str | None:
    """Tek satır: açıklama mı öngörü mü. n < 20 → ipucu."""
    e = o.get("es")
    if not e or not e.get("n_d"):
        return None
    d, nd = e["d"], e["n_d"]
    yon = "tersine" if 2 * d < nd else "devam" if 2 * d > nd else "kararsız"
    ne = {"tersine": "hareket alarm anına kadar yaşanmış, sonra geri: açıklama, öngörü değil",
          "devam": "fiyat alarm öncesi yönünde sürdü", "kararsız": "eşzamanlı ile sonraki ilişkisiz"}[yon]
    r = f"; r {e['r']:+.2f}" if e.get("r") is not None else ""
    s = f"{tip} +{u}′: alarm anına kadar ort {e['ort']:+.2f}%, sonra {d}/{nd} aynı yönde → {yon} ({ne}){r}"
    return s.replace(".", ",") + (" · ipucu (n<20)" if o.get("n", 0) < MIN_N else "")


def ozet(sonuclar: list[dict]) -> dict:
    """17.11: GÖRÜNEN nüfus (alarm_durum + log + replay) ile ÜRETİLEN nüfus (+ ta_olay jsonl) ayrı hesaplanır.
    Mevcut bütün anahtarlar ("genel", "genel_canli", "tip", "trend", "cfar", ...) GÖRÜNEN nüfustan gelir ->
    eski karne sayıları birebir aynı kalır. Üretilen nüfus yalnız yeni anahtarlarda: `genel_olay`, `tip_olay`, `n_olay`."""
    out = {}
    gor = [r for r in sonuclar if r.get("kyn", "durum") != KYN_OLAY]
    _ak = lambda r: (r.get("an"), r.get("tip"), r.get("hisse"), r.get("kurum") or "")  # noqa: E731
    olay_ak = {_ak(r) for r in sonuclar if r.get("kyn") == KYN_OLAY}
    # çifti olan anahtarda yükü taşıyan (olay) satır temsil eder -> aynı alarm iki kez sayılmaz
    # 19.11: kural taşıyan görünen satırın olay eşi birleştirmede düşer → olay eşine yalnız KURALSIZ satır devredilir
    uretilen = [r for r in sonuclar if r.get("kyn") == KYN_OLAY or _kural(r) or _ak(r) not in olay_ak]
    for u in map(str, UFUK):
        tk: dict[str, list] = {}
        tipler: dict[str, list] = {}
        to: dict[str, list] = {}
        for r in uretilen:
            to.setdefault(r["tip"], []).append(r)
        for r in gor:
            tipler.setdefault(r["tip"], []).append(r)
            tk.setdefault(f"{r['tip']}|{r['kurum'] or '-'}", []).append(r)
        canli = [r for r in gor if not r.get("rp")]
        tip_o = {k: _ozet_grup(v, u) for k, v in sorted(tipler.items())}
        _kontra(tip_o)
        for k, o in tip_o.items():
            y = es_yorum(k, o, u)
            if y:
                o["yorum"] = y
        tk_o = {k: _ozet_grup(v, u) for k, v in sorted(tk.items())}
        _kontra(tk_o)
        tc: dict[str, list] = {}
        for r in canli:
            tc.setdefault(r["tip"], []).append(r)
        out[u] = {"genel": _ozet_grup(gor, u),
                  "genel_canli": _ozet_grup(canli, u),
                  "n_replay": len(gor) - len(canli),
                  "genel_ilk": _ozet_grup([r for r in gor if r["ilk"]], u),
                  "tip": tip_o,
                  "tip_canli": {k: _ozet_grup(v, u) for k, v in sorted(tc.items())},
                  "trend": {t: _ozet_grup([r for r in gor if r.get("trend") == t], u) for t in ("yonunde", "ters")},
                  "cfar": cfar_ozet(gor, u),
                  "tip_kurum": tk_o,
                  "bekliyor": sum(1 for r in gor if r["u"].get(u, {}).get("durum") == "bekliyor"),
                  "yok": sum(1 for r in gor if r["u"].get(u, {}).get("durum") == "yok"),
                  # ÜRETİLEN nüfus (ta_olay jsonl dahil): "kural öngörüyor mu?" sorusunun doğru nüfusu
                  "genel_olay": _ozet_grup(uretilen, u),
                  "tip_olay": {k: _ozet_grup(v, u) for k, v in sorted(to.items())},
                  "n_olay": len(sonuclar) - len(gor), "n_uretilen": len(uretilen)}
    return out


def cfar_ozet(sonuclar: list[dict], u: str) -> dict:
    """13.11: CFAR gölge eşiğini geçen (1) / geçmeyen (0) alarmlar ayrı; etiketsiz (eski alarm, piyasa, ta) sayılır.
    ort bp ve XU030 fazlası _ozet_grup alanlarıyla (% birimi; bp = ×100)."""
    o = {str(g): _ozet_grup([r for r in sonuclar if (r.get("cfar") or {}).get("gecti") == g], u) for g in (1, 0)}
    o["etiketsiz"] = sum(1 for r in sonuclar if not r.get("cfar"))
    return o


# ---------------------------------------------------------------- ana iş
_PANO_ALAN = ("n", "isabet", "n_puan", "isabet_pct", "notr", "ort_getiri", "ort_yonlu", "n_fazla", "isabet_fazla_pct",
             "ort_fazla_yonlu", "son_fiyat", "yetersiz", "kontra")
# 16.12 W5: XU030 fazlası bp, gün portföyü (_maliyet_alanlari). Panoda YALNIZ genel/genel_canli/genel_olay
# satırlarında (w5=True): hafif gövde 40 KB gzip bütçesinde ~370 B pay vardı, her gruba yazınca +656 B aşıyordu
# (ölçüm 16.12, 15.12 verisi). Tip/trend/cfar/tip_kurum düzeyi arşivde (data/raw/akd30_karne/<GUN>.json ozet) tam.
_W5_ALAN = ("bp", "kayma_net_bp", "tG")


def _kisa(o: dict, tip: bool = False, es: bool = False, w5: bool = False) -> dict:
    """Portal için grup özeti (yük ölçülü): eski alanlar + kontra; tip düzeyinde p_ters, es=True ise (yalnız 30′)
    es [ort, ort_y, d, n_d]. ters = n_puan − isabet ve yorum cümlesi arayüzde kurulur; tam ayrıntı + yorum arşivde.
    w5=True: bp / kayma_net_bp / tG eklenir (yalnız genel satırları)."""
    k = {a: o[a] for a in _PANO_ALAN + (_W5_ALAN if w5 else ()) if a in o}
    if tip:
        if "p_ters" in o:
            k["p_ters"] = o["p_ters"]
        if es and o.get("es"):
            e = o["es"]
            k["es"] = [e["ort"], e["ort_y"], e["d"], e["n_d"]]
    return k


def _cfar_kisa(c: dict | None) -> dict | None:
    """Pano: {"1": kısa özet, "0": kısa özet, "etiketsiz": n}; hiç etiket yoksa None."""
    if not c or not (c["1"].get("n") or c["0"].get("n")):
        return None
    return {"1": _kisa(c["1"]), "0": _kisa(c["0"]), "etiketsiz": c.get("etiketsiz", 0)}


def _yaz(yol: Path, veri, kompakt: bool = True) -> int:
    yol.parent.mkdir(parents=True, exist_ok=True)
    metin = json.dumps(veri, ensure_ascii=False, separators=(",", ":") if kompakt else None,
                       indent=None if kompakt else 1)
    yol.write_text(metin, encoding="utf-8")
    return len(metin.encode("utf-8"))


def coklu_ozet() -> dict:
    hepsi, gunler = [], []
    for p in sorted(ARSIV.glob("*.json")):
        d = _oku(p)
        if d and d.get("sonuclar"):
            hepsi += [dict(r, gun=d["gun"]) for r in d["sonuclar"]]   # 16.12 W5: gün portföyü için gün etiketi (kopya)
            gunler.append(d["gun"])
    return {"gunler": gunler, "n_alarm": len(hepsi), "ozet": ozet(hepsi)}


def guncelle(gun: str | None = None, replay: bool = False) -> str:
    """Karneyi yeniden hesaplar, arşiv + pano dosyasını yazar. Hata fırlatmaz. Döner: tek satır özet."""
    try:
        gun = gun or dt.date.today().isoformat()
        fd = _oku(ANLIK / gun / "fiyat_1dk.json") or {}
        f = fd.get("f", {})
        alarmlar, kaynak = alarmlari_oku(gun, replay)
        if not alarmlar:
            return f"karne {gun}: alarm yok"
        sonuclar, kiyas_ad = puanla(gun, alarmlar, f, fd.get("onceki"))
        gun_ozet = ozet(sonuclar)
        an = dt.datetime.now().strftime("%H:%M")
        kayit = {"surum": SURUM, "gun": gun, "an": an, "kiyas": kiyas_ad, "kaynak": kaynak,
                 "fiyat_var": bool(f), "sonuclar": sonuclar, "ozet": gun_ozet}
        _yaz(ARSIV / f"{gun}.json", kayit, kompakt=False)
        cok = coklu_ozet()
        pano = {"gun": gun, "an": an, "kiyas": kiyas_ad, "min_n": MIN_N,
                "alarmlar": [{k: r.get(k) for k in ("an", "tip", "hisse", "kurum", "yon", "ilk", "trend", "es")} |
                             ({"rp": 1} if r.get("rp") else {}) | ({"kyn": r["kyn"]} if r.get("kyn") not in (None, "durum") else {}) |
                             ({"cfar": r["cfar"]} if r.get("cfar") else {}) |
                             {"u": {u: {k: v for k, v in s.items() if k in ("durum", "getiri", "fazla", "isabet")}
                                    for u, s in r["u"].items()}} for r in sonuclar],
                "gun_ozet": {u: {"genel": _kisa(o["genel"], w5=True), "genel_canli": _kisa(o["genel_canli"], w5=True),
                                 "n_replay": o["n_replay"],
                                 "genel_olay": _kisa(o["genel_olay"], w5=True), "n_olay": o["n_olay"],
                                 "genel_ilk": _kisa(o["genel_ilk"]),
                                 "tip": {t: _kisa(x, True, u == "30") for t, x in o["tip"].items()},
                                 "trend": {t: _kisa(x) for t, x in o["trend"].items()}, "bekliyor": o["bekliyor"],
                                 "cfar": _cfar_kisa(o.get("cfar"))}
                             for u, o in gun_ozet.items()},
                "cok_gun": {"gunler": cok["gunler"], "n_alarm": cok["n_alarm"],
                            "ozet": {u: {"genel": _kisa(o["genel"], w5=True), "genel_canli": _kisa(o["genel_canli"], w5=True),
                                         "genel_olay": _kisa(o["genel_olay"], w5=True), "n_olay": o["n_olay"],
                                         "tip": {t: _kisa(x, True, u == "30") for t, x in o["tip"].items()},
                                         "tip_kurum": {t: _kisa(x) for t, x in o["tip_kurum"].items()},
                                         "cfar": _cfar_kisa(o.get("cfar"))}
                                     for u, o in cok["ozet"].items()}}}
        kb = _yaz(PANO / "alarm_karne.json", pano) / 1024
        g, gc = gun_ozet["30"]["genel"], gun_ozet["30"]["genel_canli"]
        return (f"karne {gun}: {len(sonuclar)} alarm, +30dk isabet {g.get('isabet', 0)}/{g.get('n_puan', g.get('n', 0))} (nötr {g.get('notr', 0)})"
                f" canlı {gc.get('isabet', 0)}/{gc.get('n_puan', 0)}"
                f" (bekliyor {gun_ozet['30']['bekliyor']}), pano {kb:.1f} KB")
    except Exception as e:  # noqa: BLE001
        return f"karne hata {type(e).__name__}: {str(e)[:150]}"


def _yazdir(gun: str) -> None:
    d = _oku(ARSIV / f"{gun}.json")
    if not d:
        return
    print(f"kıyas: {d['kiyas']} | kaynak: {', '.join(d['kaynak'])}")
    for r in d["sonuclar"]:
        p = "  ".join(f"+{u}:{(s['getiri'] if s['getiri'] is not None else '-')!s:>7}"
                      f"{'✓' if s['isabet'] else '✗' if s['isabet'] is False else ' '}"
                      f"{'*' if s['durum'] == 'son_fiyat' else '…' if s['durum'] == 'bekliyor' else ''}"
                      for u, s in r["u"].items())
        print(f"{r['an']} {r['tip']:<14} {r['hisse']:<6} {r['kurum']:<4} {r['yon'] or '?':<6} "
              f"p0={r['fiyat']!s:<7} {'ilk' if r['ilk'] else '   '}{' rp' if r.get('rp') else '   '} "
              f"es={r.get('es')!s:>7}({r.get('es_bas') or '-'})  {p}")
    for u, o in d["ozet"].items():
        g, gi = o["genel"], o["genel_ilk"]
        print(f"+{u} dk: n={g.get('n', 0)} isabet={g.get('isabet', 0)} (%{g.get('isabet_pct', '-')}) "
              f"ort_yonlu={g.get('ort_yonlu', '-')} fazla_isabet=%{g.get('isabet_fazla_pct', '-')} | "
              f"ilk kademe n={gi.get('n', 0)} %{gi.get('isabet_pct', '-')} | bekliyor {o['bekliyor']}")
        gc = o.get("genel_canli", {})
        for gv, ad in (("1", "geçti"), ("0", "geçmedi")):
            c = (o.get("cfar") or {}).get(gv) or {}
            if c.get("n"):
                f = c.get("ort_fazla_yonlu")
                print(f"   cfar {ad}: n={c['n']} isabet {c.get('isabet', 0)}/{c.get('n_puan', 0)} ort {c['ort_yonlu'] * 100:+.1f} bp"
                      + (f" · XU030 fazlası %{c.get('isabet_fazla_pct')} ort {f * 100:+.1f} bp" if f is not None else ""))
        print(f"   canlı-yalnız n={gc.get('n', 0)} isabet {gc.get('isabet', 0)}/{gc.get('n_puan', 0)} (replay {o.get('n_replay', 0)})")
        for t, to in o["tip"].items():
            print(f"   {t:<14} n={to.get('n', 0)} isabet {to.get('isabet', 0)}/{to.get('n_puan', 0)} ters {to.get('ters', 0)} "
                  f"(p {to.get('p_ters', '-')}, q {to.get('q_ters', '-')}) {to.get('kontra', '')}")
            if to.get("yorum"):
                print("      " + to["yorum"])


if __name__ == "__main__":
    arg = sys.argv[1:]
    gun = next((a for a in arg if re.fullmatch(r"\d{4}-\d{2}-\d{2}", a)), None) or dt.date.today().isoformat()
    print(guncelle(gun, replay="--replay" in arg))
    _yazdir(gun)
