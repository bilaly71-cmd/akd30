"""Kanıt defteri (23.12.2026, 4x15 A6 + B15): "hangi fikir denendi, ne çıktı" bilgisini /akd30-kitap için iki küçük dosyaya indirir.

Kullanım: python araclar/akd30_kanit_defteri.py [--cikti KLASOR]
  kanit_defteri.json  : backtest defterinin tamamı (bütün projeler), en yeni üstte; k = [tarih, hüküm, soru, neden, id]
  birlesim_kanit.json : BIRLESIK-2312'nin 15 birleşimi; hüküm RAPOR.md tablosundan, sayılar kesif/sinama1/sinama2.json'dan
Okuyan: PORTAL scripts/akd30-kopyala.mjs → public/arsiv/akd30/ → sayfa bölüm açılınca çeker.
İki ölçü KARIŞMAZ: net_bp = işlem başına ortalama (olay eşit) · tk_bp = açık gün başına ortalama (gün eşit). Belirsizlik payı yalnız
tk için türetilebilir (standart hata = |tk_bp / tk_t|); işlem başına ortalamanın standart hatası kaynakta yok, uydurulmaz.
Sayfaya yol, dosya adı, kişi adı, e-posta, mühür özeti inmez (temiz). Girdiler yalnız okunur. Test: tests/test_akd30_kanit_defteri.py
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import sys
from pathlib import Path

NOTLAR = Path("C:/dev/_notlar")
DEFTER = NOTLAR / "robot/backtest_dersleri/defter.jsonl"
BIRLESIK = NOTLAR / "akd30/uygulama_BIRLESIK2312"
PANO = Path(os.environ.get("TAKAS_KOK", "C:/dev/takas-analiz")) / "data/raw/akd30_pano"

SINIR_BAYT = 150_000                          # ham dosya tavanı; defter büyüdükçe önce neden cümlesi kısalır, kayıt atılmaz
SORU_UZ, NEDEN_UZ = 200, (220, 180, 140, 110, 80)
KOD = {"RED": "R", "BELIRSIZ": "B", "ILERI_TEST": "I", "KABUL": "K"}
Z95 = 1.96

# ------------------------------------------------------------------ metin temizliği
_UZANTI = r"(?:py|md|jsonl?|csv|m?js|txt|pine|ps1|pkl|html?|cmd|gz|ya?ml|parquet)"
_SIL = [re.compile(x, re.I) for x in (
    r"https?://\S+|www\.\S+",
    r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+",                                             # e-posta
    r"(?<!\w)@[a-z_]\w{2,}",                                                     # hesap adı (@50K gibi tutar kalır)
    r"(?<!\w)(?:[a-z]:[\\/]|\\\\|~[\\/]|/(?:[a-z]|home|users)/)[^\s,;)]*",       # disk yolu
    r"(?:,\s*)?\b(?:m[uü]h[uü]r|sha(?:256)?)\b\s*:?\s*[0-9a-f]{8,}\b",           # mühür özeti
    r"\b(?=[0-9a-f]*\d)(?=[0-9a-f]*[a-f])[0-9a-f]{10,}\b",
    r"[\w./\\-]*\w\." + _UZANTI + r"\b(?::\d[\d-]*(?:,\s*:\d[\d-]*)*)?",         # dosya adı, varsa :satır
)]
_AD_EK = {"in": "kullanıcının", "e": "kullanıcıya", "i": "kullanıcıyı", "den": "kullanıcıdan", "de": "kullanıcıda", "le": "kullanıcıyla"}
# K26: metindeki ham kurum kodu ada döner (kaynak: pencere.json "adlar"); C-GRM-TERS gibi kayıt adına dokunulmaz
_KURUM = {"MLB": "BofA", "AKM": "Ak", "IYM": "İş", "GRM": "Garanti", "AYX": "Ahlatcı", "MDS": "Midas"}
_KURUM_RE = re.compile(r"(?<![\w-])(?:" + "|".join(_KURUM) + r")(?![\w-])")
_KURUM_IKI = re.compile(r"\b(" + "|".join(_KURUM.values()) + r")(?: ?\(\1\)| \1)(?![\w-])")   # "BofA MLB" → "BofA BofA" olmasın
_TOPLA = [(re.compile(a), b) for a, b in (
    (r"\(\s*[,;:]\s*", "("), (r"\s*[,;:]\s*\)", ")"), (r"\(\s*\)", ""), (r"\s+([,.;:)!?])", r"\1"), (r"\(\s+", "("), (r"[,;:]\s*(?=[,;:.])", ""), (r"\s{2,}", " "))]


def temiz(s: str | None) -> str:
    """Sayfaya inecek metin: kişi adı "kullanıcı" olur; yol, dosya adı, adres ve mühür özeti düşer, geride kalan boş parantez toplanır."""
    ilk = s = re.sub(r"\s+", " ", str(s or "")).strip()
    s = re.sub(r"\bCLAUDE\.md\b", "kural dosyası", s)
    s = re.sub(r"\bbilal[-_ ]klon\w*", "karar klonu", s, flags=re.I)
    s = re.sub(r"\bbilal(?:['’]?(\w+))?", lambda m: _AD_EK.get((m.group(1) or "").lower(), "kullanıcı"), s, flags=re.I)
    s = _KURUM_IKI.sub(r"\1", _KURUM_RE.sub(lambda m: _KURUM[m.group()], s))
    for r in _SIL:
        s = r.sub("", s)
    if s == ilk:
        return s
    for a, b in _TOPLA:
        s = a.sub(b, s)
    return re.sub(r"(^|[.!?]\s+)(k)(?=ullanıcı)", lambda m: m.group(1) + "K", s.strip())


_KISA = {"ort", "bkz", "vs", "vb", "maks", "min", "std", "ör", "or", "no", "yak"}
_SON = re.compile(r"[.!?](?=\s+[\"'“(]?[A-ZÇĞİÖŞÜ0-9+−-])")


def kisalt(s: str, uz: int) -> str:
    """uz karakteri aşan metin sözcük (varsa cümlecik) sınırında kesilir ve "…" ile işaretlenir."""
    if len(s) <= uz:
        return s
    k = s[:uz - 1]
    y = max(k.rfind(x) for x in ("; ", ": ", ", ", " - ", " · "))
    k = k[:y] if y >= uz * .6 else k[:k.rfind(" ")] if " " in k else k
    if k.count("(") > k.count(")") and k.rfind("(") >= uz * .5:
        k = k[:k.rfind("(")]
    return k.rstrip(" ,;:·-(") + "…"


def tek_cumle(s: str, uz: int) -> str:
    """İlk tam cümle (40 karakterden kısaysa bir sonrakiyle birlikte); "ort. 0,3" gibi kısaltma cümle sonu sayılmaz."""
    for m in _SON.finditer(s):
        on = re.search(r"\w+$", s[:m.start()])
        if m.start() >= 40 and not (on and on.group().lower() in _KISA):
            s = s[:m.start() + 1]
            break
    return kisalt(s, uz)


# ------------------------------------------------------------------ B15: defter
def defter_oku(p: Path) -> tuple[list[dict], int]:
    """(kayıtlar, okunamayan satır sayısı)."""
    r, boz = [], 0
    for s in p.read_text(encoding="utf-8").splitlines():
        if not s.strip():
            continue
        try:
            x = json.loads(s)
            r.append(x) if isinstance(x, dict) and x.get("soru") else None
            boz += not (isinstance(x, dict) and x.get("soru"))
        except ValueError:
            boz += 1
    return r, boz


def _bayt(d: dict) -> int:
    return len(_metin(d).encode("utf-8"))


def _metin(d: dict) -> str:
    return json.dumps(d, ensure_ascii=False, separators=(",", ":"))


def defter(kayit: list[dict], boz: int = 0, sinir: int = SINIR_BAYT) -> dict:
    """Bütün kayıtlar, en yeni üstte. Tavan aşılırsa neden cümlesi kademeyle kısalır; en kısası da sığmazsa ValueError (eski dosya kalır)."""
    sira = [x for _, x in sorted(enumerate(kayit), key=lambda a: (str(a[1].get("tarih") or ""), a[0]), reverse=True)]
    for uz in NEDEN_UZ:
        d = {"v": 1, "n": len(sira), "okunamayan": boz, "alan": ["tarih", "hukum", "soru", "neden", "id"],
             "k": [[str(x.get("tarih") or "")[:10], KOD.get(str(x.get("hukum") or "").upper().replace("İ", "I").replace(" ", "_"), "?"),
                    kisalt(temiz(x["soru"]), SORU_UZ), tek_cumle(temiz(x.get("neden")), uz), temiz(x.get("id"))] for x in sira]}
        if _bayt(d) <= sinir - 60:            # 60: yaz() üretim saatini ekler
            return d
    raise ValueError(f"defter {sinir} bayta sığmıyor ({len(sira)} kayıt)")


# ------------------------------------------------------------------ A6: 15 birleşim
DONEM = [["keşif", "29.05.2026'ya kadar, 52 hisse"], ["Sınama-1", "01.06.2026 sonrası, 52 hisse"], ["dış hisse", "52'nin dışındaki 40 hisse"]]


def pay(tk: float | None, t: float | None) -> float | None:
    """%95 belirsizlik payının yarısı (bp/gün) = 1,96 × |tk / t|. tk ve t dosyada iki basamağa yuvarlı: yuvarlamanın izin verdiği EN GENİŞ
    pay alınır (t ≈ 0'da pay olduğundan dar görünmesin). t yok ya da 0 → None (pay çizilmez)."""
    if tk is None or t is None or abs(t) <= .005:
        return None
    return round(Z95 * (abs(tk) + .005) / (abs(t) - .005), 1)


def rapor_hukum(metin: str) -> dict[str, tuple[str, int, int]]:
    """RAPOR.md sonuç tablosu → {kod: (hüküm, keşif n, Sınama-1 n)}."""
    o = {}
    for s in metin.splitlines():
        h = [x.strip() for x in s.strip().strip("|").split("|")]
        if len(h) != 5 or not re.fullmatch(r"K\d\d", h[0]):
            continue
        hk = next((k for a, k in (("RED", "RED"), ("BEL", "BELIRSIZ"), ("İLERİ", "ILERI_TEST"), ("ILERI", "ILERI_TEST")) if h[4].upper().startswith(a)), None)
        if hk is None:
            raise ValueError(f"{h[0]}: hüküm okunamadı: {h[4]!r}")
        o[h[0]] = (hk, *(int(re.match(r"\d+", x).group()) for x in h[2:4]))
    return o


def gerekce(h: str, ke: dict, s1: dict) -> str:
    """Hükmün tek sözcüklük nedeni (ön kayıt kuralı: RED = keşifte ya da Sınama-1'de işlem başına net ≤ 0; n < 30 → belirsiz)."""
    if h == "RED":
        e = [a for a, z in (("keşifte", ke), ("Sınama-1'de", s1)) if z["net_bp"] <= 0]
        if not e:
            raise ValueError("RED ama iki dönem de artı")
        return "iki dönemde de eksi" if len(e) == 2 else e[0] + " eksi"
    if h == "BELIRSIZ":
        return f"keşifte az işlem ({ke['n']})" if ke["n"] < 30 else ""
    return ""


def birlesim(kok: Path) -> dict:
    """15 birleşim: b = Sınama-1 basamakları (teknik, + akış, + piyasa) [n, net_bp, tk_bp, pay_bp]; d = tam birleşimin üç dönemi [n, net_bp, tk_bp, tk_t]."""
    ham = [json.loads((kok / f"{f}.json").read_text(encoding="utf-8")) for f in ("kesif", "sinama1", "sinama2")]
    ke, s1, s2 = (x["K"] for x in ham)
    H = rapor_hukum((kok / "RAPOR.md").read_text(encoding="utf-8"))
    if not (set(ke) == set(s1) == set(H)):
        raise ValueError("birleşim listeleri tutmuyor: json ↔ RAPOR.md")
    k = []
    for kod in sorted(H):
        h, n0, n1 = H[kod]
        a, b, c = ke[kod]["TAR"], s1[kod]["TAR"], (s2.get(kod) or {}).get("TAR") or {}
        if (a["n"], b["n"]) != (n0, n1):
            raise ValueError(f"{kod}: RAPOR n {n0}/{n1}, json n {a['n']}/{b['n']}")
        k.append({"k": kod, "ad": s1[kod]["ad"], "yon": s1[kod]["yon"], "N": s1[kod]["N"], "h": h, "ned": gerekce(h, a, b),
                  "b": [[z["n"], z["net_bp"], z["tk_bp"], pay(z["tk_bp"], z["tk_t"])] for z in (s1[kod][x] for x in ("T", "TA", "TAR"))],
                  "d": [[z["n"], z["net_bp"], z.get("tk_bp"), z.get("tk_t")] if z.get("n") else None for z in (a, b, c)]})
    ap = [min((v["TAR"]["p_aile"] for v in x.values() if v["TAR"].get("p_aile") is not None), default=None) for x in (ke, s1)]
    return {"v": 1, "ad": "BIRLESIK-2312", "donem": DONEM, "aile_p": ap,
            "katki": {x: [[y["katki"][x]["ort_bp"], y["katki"][x]["p"]] for y in ham] for x in ("A", "R")}, "k": k}


# ------------------------------------------------------------------ yazım
def yaz(p: Path, d: dict) -> str:
    """İçerik değişmediyse dosyaya dokunmaz (üretim saati yüzünden her akşam site farkı oluşmasın)."""
    try:
        eski = json.loads(p.read_text(encoding="utf-8"))
        eski.pop("uretim", None)
        if eski == json.loads(_metin(d)):
            return "aynı"
    except (OSError, ValueError, AttributeError):
        pass
    g = p.with_suffix(".json.tmp")
    g.write_text(_metin({**d, "uretim": dt.datetime.now().isoformat(timespec="minutes")}), encoding="utf-8")
    os.replace(g, p)
    return "yazıldı"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Kitap sayfasının kanıt dosyalarını üretir")
    ap.add_argument("--cikti", type=Path, default=PANO)
    a = ap.parse_args(argv)
    hata = 0
    for ad, uret in (("kanit_defteri", lambda: defter(*defter_oku(DEFTER))), ("birlesim_kanit", lambda: birlesim(BIRLESIK))):
        try:
            d = uret()
            print(f"{ad}: {len(d['k'])} kayıt, {_bayt(d) / 1000:.0f} KB, {yaz(a.cikti / (ad + '.json'), d)}")
        except (OSError, ValueError, KeyError, TypeError) as e:   # biri düşerse öteki yine üretilir, eski dosya yerinde kalır
            hata = 1
            print(f"{ad}: HATA {type(e).__name__}: {e}")
    return hata


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    raise SystemExit(main())
