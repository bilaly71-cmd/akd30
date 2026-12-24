"""Net kartın görseli (24.12.2026): 1080×1350 PNG, Instagram dikey ölçüsü (4:5). Telegram'a gider; Instagram'a kendiliğinden konmaz.
Sayılar yazıyla da durur (resim küçülünce okunur); renk tek başına anlam taşımaz (AL/SAT yazılı).
Kullanım: python akd30_kart_gorsel.py [kart.json] [klasör]"""
from __future__ import annotations

import json
import sys
import textwrap
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402
from matplotlib.patches import Rectangle  # noqa: E402

import akd30_kart as K  # noqa: E402

ZEMIN, YAZI, SOLUK, CIZGI = "#F6F3EC", "#1B1D1F", "#5F6160", "#D9D4C8"
AL, SAT, MAVI = "#0E7A4B", "#B3261E", "#1F4E8C"
plt.rcParams["font.family"] = ["Segoe UI", "DejaVu Sans"]


def _grafik(ax, k: dict) -> None:
    m = k["mum"][-32:]
    n = len(m)
    for i, (_, o, h, l, c) in enumerate(m):
        r = AL if c >= o else SAT
        ax.plot([i, i], [l, h], color=r, lw=1.6, solid_capstyle="butt", zorder=3)
        ax.add_patch(Rectangle((i - .33, min(o, c)), .66, max(abs(c - o), (h - l) * .02 or .001), color=r, lw=0, zorder=3))
    x0, x1 = n - .4, n + 6.4
    ax.add_patch(Rectangle((x0, min(k["giris"], k["hedef"])), x1 - x0, abs(k["hedef"] - k["giris"]), color=AL, alpha=.20, lw=0))
    ax.add_patch(Rectangle((x0, min(k["giris"], k["stop"])), x1 - x0, abs(k["stop"] - k["giris"]), color=SAT, alpha=.18, lw=0))
    for f, ad, r in ((k["hedef"], "Hedef", AL), (k["giris"], "Giriş", MAVI), (k["stop"], "Stop", SAT)):
        ax.plot([x0, x1], [f, f], color=r, lw=2.6, zorder=4)
        ax.text(x1 + .3, f, f"{ad} {K.tr(f)}", color=r, fontsize=17, fontweight="bold", va="center")
    alt, ust = min([b[3] for b in m] + [k["stop"], k["hedef"]]), max([b[2] for b in m] + [k["stop"], k["hedef"]])
    ax.set_xlim(-1, n + 14.5); ax.set_ylim(alt - (ust - alt) * .08, ust + (ust - alt) * .05)
    for i in range(0, n, 8):
        ax.text(i, alt - (ust - alt) * .03, f"{m[i][0][8:]}.{m[i][0][5:7]}", color=SOLUK, fontsize=13, ha="center", va="top")
    ax.axis("off")


def ciz(k: dict, yol: Path) -> Path:
    yol.parent.mkdir(parents=True, exist_ok=True)
    y = k["yon"]; r = AL if y > 0 else SAT
    f = plt.figure(figsize=(10.8, 13.5), dpi=100, facecolor=ZEMIN)

    def t(x, yy, s, **a):
        f.text(x, yy, s, **{"color": YAZI, "va": "baseline", **a})

    f.patches.append(Rectangle((0, .985), 1, .015, transform=f.transFigure, color=r, lw=0))
    t(.06, .945, "AKD30 · kurum akışı kartı", fontsize=19, color=SOLUK)
    t(.94, .945, f"{k['islem_gun'][8:]}.{k['islem_gun'][5:7]}.{k['islem_gun'][:4]} açılışı", fontsize=19, color=SOLUK, ha="right")
    t(.06, .862, k["hs"], fontsize=74, fontweight="bold")
    t(.94, .862, "AL" if y > 0 else "SAT", fontsize=74, fontweight="bold", color=r, ha="right")
    for x, ad, d, c in ((.06, "GİRİŞ", k["giris_metin"], MAVI), (.45, "STOP", K.tr(k["stop"]), SAT), (.73, "HEDEF", K.tr(k["hedef"]), AL)):
        t(x, .815, ad, fontsize=17, color=SOLUK, fontweight="bold")
        t(x, .772, d, fontsize=33, fontweight="bold", color=c)
    ax = f.add_axes([.03, .335, .95, .405]); ax.set_facecolor(ZEMIN); _grafik(ax, k)
    yy = .285
    for s in k["neden"]:
        t(.06, yy, s, fontsize=22, fontweight="bold"); yy -= .033
    t(.06, yy, f"{k['iptal_sarti']} {k['cikis']}", fontsize=18); yy -= .03
    t(.06, yy, f"Risk 1, kazanç hedefi {K.tr(k['rr'], 1)}. Araç: {k['arac']}.", fontsize=18); yy -= .046
    f.lines.append(Line2D([.06, .94], [yy + .026, yy + .026], transform=f.transFigure, color=CIZGI, lw=2))
    for s in textwrap.wrap("Geçmişi: " + k["kanit"], 84):
        t(.06, yy, s, fontsize=16, color=SOLUK); yy -= .024
    t(.06, .022, K.UYARI, fontsize=15, color=SOLUK)
    f.savefig(yol, facecolor=ZEMIN); plt.close(f)
    return yol


if __name__ == "__main__":
    d = json.loads(Path(sys.argv[1] if len(sys.argv) > 1 else K.CIKTI).read_text(encoding="utf-8"))
    for q in d["kartlar"]:
        print(ciz(q, Path(sys.argv[2] if len(sys.argv) > 2 else K.GORSEL) / f"{q['id']}.png"))
