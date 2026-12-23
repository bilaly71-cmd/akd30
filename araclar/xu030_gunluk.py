"""XU030 günlük açılış/kapanış (veri/xu030_gunluk.csv), okunduğu anda eksik günleriyle tamamlanır.

Neden (23.12.2026): CSV elle güncelleniyordu (21.12'de kalmış), XU030 saatlik serisi de 18.12'de bitiyordu; hisseler 22.12'deydi.
Ölçüm panelleri endeksin son gününde kesildiği için son günler sessizce düşüyordu.

  oku()      -> DataFrame (Date dizini; Open, Close); gerekiyorsa önce tazele()
  uzat(x)    -> saatlikten kurulan günlük tabloyu (g dizini; o, c, varsa h, l) CSV'nin sonraki günleriyle uzatır.
                acilis="kapanis": o = önceki kapanış. Saatlik XU030'un ilk mumu zaten önceki kapanıştan açılıyor (sinyal_f4 notu:
                günlerin %99'unda fark < 1 bp); aynı seri içinde iki ayrı açılış tanımı karışmasın.
Kaynak: Fintables endeks_mumlar_gunluk_gh (tam kapanış). Sorgu düşerse uyarı basar, eldeki veriyle sürer; uydurma satır yazılmaz.
Komut: <takas venv python> araclar/xu030_gunluk.py
Geri alma: CSV'den eklenen son satırları sil; okuyanlar dosyayı eskisi gibi doğrudan okur.
"""
from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path

import pandas as pd

CSV = Path(__file__).resolve().parents[1] / "veri/xu030_gunluk.csv"
FD_YOL = r"C:\dev\teknik analiz"
IST = dt.timezone(dt.timedelta(hours=3))
_denendi = False      # süreç başına bir deneme: ölçüm döngüsünde her okumada istek atılmasın


def beklenen(simdi: dt.datetime | None = None) -> dt.date:
    """Kapanışı yazılmış olması gereken son iş günü (18:30'dan önce bugün sayılmaz)."""
    s = simdi or dt.datetime.now(IST)
    g = s.date() if (s.hour, s.minute) >= (18, 30) else s.date() - dt.timedelta(days=1)
    from akd30_viop import onceki_seans      # 23.12: tatilde olmayan mum bekleniyordu, her okumada boşuna sorgu
    return onceki_seans(g)


def _sorgu(sql: str) -> list[dict]:
    if FD_YOL not in sys.path:
        sys.path.insert(0, FD_YOL)
    from tamotor import tvsiz  # Fintables; TradingView'e istek yok
    return tvsiz._fin_sorgu(sql)


def ayikla(satirlar: list[dict], son: dt.date, bitis: dt.date) -> list[tuple[str, float, float]]:
    """son < gün ≤ bitis; açılış ya da kapanışı bozuk satır atılır, gün tekrarı tekleşir."""
    out: dict[str, tuple[str, float, float]] = {}
    for r in satirlar:
        try:
            o, c = float(r["acilis"]), float(r["kapanis"])
        except (KeyError, TypeError, ValueError):
            continue
        g = dt.datetime.fromisoformat(str(r["zaman_utc"]).replace("Z", "+00:00")).astimezone(IST).date()
        if o > 0 and c > 0 and son < g <= bitis:
            out[g.isoformat()] = (g.isoformat(), round(o, 2), round(c, 2))
    return [out[k] for k in sorted(out)]


def tazele(yol: Path = CSV, simdi: dt.datetime | None = None, sorgu=_sorgu) -> int:
    """Eksik günleri dosyanın sonuna ekler; eklenen satır sayısı. Var olan satırlara dokunmaz."""
    metin = yol.read_text(encoding="utf-8")
    son = dt.date.fromisoformat(metin.rstrip().rsplit("\n", 1)[-1].split(",")[0].strip())
    bitis = beklenen(simdi)
    if son >= bitis:
        return 0
    try:
        s = sorgu("SELECT zaman_utc, acilis, kapanis FROM endeks_mumlar_gunluk_gh WHERE kod = 'XU030' "
                  f"AND zaman_utc >= '{son.isoformat()}' ORDER BY zaman_utc LIMIT 290")
    except Exception as e:  # noqa: BLE001 — kaynak düşerse ölçüm eldeki veriyle sürer
        print(f"UYARI xu030_gunluk: tazelenemedi ({type(e).__name__}); son gün {son}", file=sys.stderr)
        return 0
    yeni = ayikla(s, son, bitis)
    if yeni:
        with yol.open("w", encoding="utf-8", newline="") as f:
            f.write(metin.rstrip() + "\n" + "".join(f"{g},{o},{c}\n" for g, o, c in yeni))
    return len(yeni)


def oku(yol: Path = CSV) -> pd.DataFrame:
    global _denendi
    if not _denendi and yol == CSV:
        _denendi = True
        tazele(yol)
    return pd.read_csv(yol, parse_dates=["Date"]).set_index("Date").sort_index()


def uzat(x: pd.DataFrame, acilis: str = "gercek", ek: pd.DataFrame | None = None) -> pd.DataFrame:
    e = oku() if ek is None else ek
    x = x.sort_index().copy()
    for g, r in e[e.index > x.index.max()].iterrows():
        o = float(x.c.iloc[-1]) if acilis == "kapanis" else float(r.Open)
        s = {"o": o, "c": float(r.Close), "h": max(o, float(r.Close)), "l": min(o, float(r.Close))}
        x.loc[g] = [s[k] for k in x.columns]
    return x


if __name__ == "__main__":
    n = tazele()
    d = pd.read_csv(CSV)
    print(f"xu030_gunluk: {n} gün eklendi, son {d.Date.iloc[-1]} kapanış {d.Close.iloc[-1]}")
