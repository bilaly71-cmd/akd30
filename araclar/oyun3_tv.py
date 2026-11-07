"""oyun3_tv.py: OYUN-SIM-0711 TradingView mum çekimi (LLM'siz). BIST30 + XU030: 1m (son ~5000 bar ≈ 10 gün), 5m (≈ 50 gün), 60m (≈ 1 yıl).
Düzeltme 'splits' (gün içi fiyat AKD fiyatı ile aynı ölçekte kalsın). Çıktı veri/oyun3_tv/<SEMBOL>_<TF>.pkl."""
import os, sys, pickle, time
os.environ["TV_ADJ"] = "splits"
sys.path.insert(0, "C:/dev/teknik analiz")
from tamotor import tv
from pathlib import Path
OUT = Path("C:/dev/akd30/veri/oyun3_tv")
B30 = ["AEFES","AKBNK","ASELS","ASTOR","BIMAS","EKGYO","ENKAI","EREGL","FROTO","GARAN","GUBRF","ISCTR","KCHOL","KRDMD","MGROS","PETKM","PGSUS",
       "SAHOL","SASA","SISE","TAVHL","TCELL","THYAO","TOASO","TRALT","TRMET","TTKOM","TUPRS","VAKBN","YKBNK","XU030"]
tv.RES["1m"] = "1"
for s in B30:
    for tf, n in [("1m", 5000), ("5m", 5000), ("60m", 2500)]:
        p = OUT / f"{s}_{tf}.pkl"
        if p.exists(): continue
        for dene in range(3):
            try:
                d = tv._cek(f"BIST:{s}", tf, "2y", 60, n); p.write_bytes(pickle.dumps(d)); break
            except Exception as e:
                print(s, tf, "hata", e); time.sleep(2)
    print(s, "ok", flush=True)
