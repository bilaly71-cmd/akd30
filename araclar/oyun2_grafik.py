"""oyun2_grafik.py: OYUN2 rapor grafikleri (veri/oyun2_*.json -> _notlar/.../grafik2). LLM'siz."""
import json
from pathlib import Path
import numpy as np
import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
V = Path("C:/dev/akd30/veri"); G = Path("C:/dev/_notlar/akd30/dakika/oyun_backtest/grafik2"); G.mkdir(parents=True, exist_ok=True)
d = json.loads((V / "oyun2_dongu.json").read_text(encoding="utf-8"))
AD = {"MLB": "BofA", "YKR": "YapıKredi", "GRM": "Garanti", "IYM": "İş", "AKM": "Ak", "TAC": "Tacirler", "YAT": "Yat.Fin.", "MDS": "Midas", "FNY": "QNB",
      "TBY": "TEB", "DZY": "Deniz", "VKY": "Vakıf", "COL": "Kuzey", "ZRY": "Ziraat"}
K = d["K14"]
# 1) döngü haritası: VR60 (x) vs envanter yarı ömrü / devir (y), boyut = pay
fig, ax = plt.subplots(1, 2, figsize=(12, 5))
for k in K:
    p = d["profil"][k]["30"]; vr = p["vr"]["60"]; dv = p["devir"]
    ax[0].scatter(vr, dv, s=d["pay"][k] * 3000, alpha=.5); ax[0].annotate(AD[k], (vr, dv), fontsize=9)
ax[0].axvline(1, ls=":"); ax[0].set_xlabel("varyans oranı VR(60)  (<1: alıp geri satıyor)"); ax[0].set_ylabel("devir = |gün sonu net| / brüt akış")
ax[0].set_title("Kim çeviriyor, kim biriktiriyor (30 hisse, 5 gün)")
for k in ["MLB", "YKR", "COL", "TAC", "MDS"]:
    ax[1].plot(range(1, 61), np.cumsum(d["profil"][k]["30"]["acf"]), label=AD[k])
ax[1].axhline(0, ls=":"); ax[1].set_xlabel("gecikme (dk)"); ax[1].set_ylabel("kümülatif özilişki (1 dk akış)"); ax[1].legend(); ax[1].set_title("Akış hafızası: yukarı = aynı yönde sürer, aşağı = geri çevirir")
fig.tight_layout(); fig.savefig(G / "dongu_haritasi.png", dpi=110); plt.close(fig)
# 2) YKR dönüş: hisse hisse + yol
y = d["ykr"]; hh = sorted(y["hisse_hisse_long"].items(), key=lambda x: -(x[1].get("ort") or 0))
fig, ax = plt.subplots(1, 2, figsize=(13, 5))
ax[0].barh([h for h, _ in hh][::-1], [v.get("ort") or 0 for _, v in hh][::-1], color=["tab:red" if h == "YKBNK" else "tab:gray" for h, _ in hh][::-1])
ax[0].axvline(0.20, ls="--", color="k"); ax[0].set_xlabel("+15 dk arındırılmış getiri % (maliyet çizgisi %0,20)"); ax[0].set_title("YKR 'satıştan alışa dönüş' hisse hisse (n 4-17)")
ax[1].plot(range(-30, 1), y["yol"]["fiyat_once"], color="k"); ax[1].plot(range(1, 61), y["yol"]["fiyat"], color="k", label="fiyat %")
a2 = ax[1].twinx(); a2.plot(range(-30, 1), y["yol"]["ykr_once"], color="tab:blue"); a2.plot(range(1, 61), y["yol"]["ykr_kum"], color="tab:blue", label="YKR kümülatif (patlama=1)")
a2.plot(range(1, 61), y["yol"]["mlb_kum"], color="tab:red", label="BofA kümülatif"); a2.legend(loc="lower right", fontsize=8)
ax[1].axvline(0, ls=":"); ax[1].set_title(f"YKR dönüş sonrası yol, 30 hisse (n={y['yol']['n']})"); ax[1].set_xlabel("dk")
fig.tight_layout(); fig.savefig(G / "ykr_donus.png", dpi=110); plt.close(fig)
print("ok")
