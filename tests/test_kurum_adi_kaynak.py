"""Kurum adı sözlükleri tek kaynakla çelişmez (24.12.2026). Neden: aynı kod dosyadan dosyaya başka kuruma yazılmıştı
(IYF bir yerde "İş Yat. (F)", doğrusu İnfo; 23.12'de bir dosyada 16 yanlış satır). Kaynak: takas_radar.kurum_adi (Fintables araci_kurumlar)."""
import ast
import os
import sys
from pathlib import Path

ARAC = Path(__file__).resolve().parents[1] / "araclar"
sys.path.insert(0, os.environ.get("TAKAS_KOK", "C:/dev/takas-analiz"))
from takas_radar.kurum_adi import bilinen, kisa_ad30, kurum_adi  # noqa: E402


def _duz(s: str) -> str:
    s = s.replace("İ", "i").replace("I", "i").replace("ı", "i").lower().replace("ş", "s").replace("yat.fin.", "yatirim")
    for x in (" yatirim", " yat.", " menkul", " fin.", ".", " "):
        s = s.replace(x, "")
    return s


def sozlukler():
    """araclar/*.py içindeki {'MLB': 'BofA', ...} biçimli sabit sözlükler: (dosya, satır, sözlük)."""
    for yol in sorted(ARAC.glob("*.py")):
        for d in ast.walk(ast.parse(yol.read_text(encoding="utf-8-sig"))):
            if not isinstance(d, ast.Dict) or len(d.keys) < 3:
                continue
            if not all(isinstance(k, ast.Constant) and isinstance(k.value, str) and isinstance(v, ast.Constant) and isinstance(v.value, str) for k, v in zip(d.keys, d.values)):
                continue
            s = {k.value: v.value for k, v in zip(d.keys, d.values)}
            if sum(len(k) == 3 and k.isupper() and bilinen(k) for k in s) >= max(3, len(s) * .6):
                yield yol.name, d.lineno, s


def _ayni(kod: str, ad: str) -> bool:
    a = _duz(ad)
    return any(a and b and (a.startswith(b) or b.startswith(a)) for b in (_duz(kisa_ad30(kod)), _duz(str(kurum_adi(kod)))))


def test_sozlukler_kaynakla_celismez():
    hepsi = list(sozlukler()); assert len(hepsi) >= 5
    ad_mi = lambda s: all(1 < len(v) <= 16 and v[0].isupper() for v in s.values())      # noqa: E731  (renk, küçük harfli sütun adı ve cümle sözlükleri ad değildir)
    adlar = [x for x in hepsi if ad_mi(x[2])]; assert len(adlar) >= 5, [x[:2] for x in hepsi]
    fark = [f"{f}:{n} {k}={v!r} (kaynak {kisa_ad30(k)!r})" for f, n, s in adlar for k, v in s.items() if bilinen(k) and not _ayni(k, v)]
    assert not fark, "\n".join(fark)
