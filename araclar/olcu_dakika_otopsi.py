"""Otopsi (22.12.2026): 40 hücrenin keşifte en güçlü 3'ü ve işlem olarak en kötü 3'ü. Kazanan/kaybeden, MAE/MFE, tepe 3 gün süzgeci, rejim.
Yön = keşifteki etkinin yönü (takip ya da tersine); net = brüt fark − 1 adım. Betimleme: yeni kural türetilmez."""
import json

import numpy as np

import olcu_dakika15 as O
import panel_dakika as PD


def main() -> None:
    d = PD.oku(); g = np.array(d["gun"]); kes = g <= O.KESIF_SON; X, R, A = O.kur(d); P = d["P"]; xu = d["XU"]
    sn = json.loads((O.NOT / "sina.json").read_text(encoding="utf-8"))["hucre"]
    guc = sorted(range(40), key=lambda i: -abs(sn[i]["tk"])); kotu = sorted(range(40), key=lambda i: sn[i]["nk"])
    with np.errstate(all="ignore"):
        once = (P[:, :, O.E] / P[:, :, O.S] - 1) * 1e4; once = once - np.nanmean(once, 1, keepdims=True); xg = (xu[:, -1] / xu[:, 6] - 1) * 1e4
    for etiket, sec in (("EN GÜÇLÜ", guc[:3]), ("EN KÖTÜ", kotu[:3])):
        for i in sec:
            c, I, En = X[i]; f = O.fark(I, R[c["ufuk"]], d["b30"], En); yon = 1 if sn[i]["k"] > 0 else -1
            net = yon * f - A; G = O.gun_ort(net); B = yon * O.gun_ort(f)
            print(f"\n[{etiket}] {i + 1} {O.ad(c)} · yön {'al' if yon > 0 else 'sat'} · brüt gün ort {np.nanmean(B):+.1f} medyan gün {np.nanmedian(B):+.1f}"
                  f" · en iyi 3 gün çıkınca {np.sort(B[np.isfinite(B)])[:-3].mean():+.1f} · net {np.nanmean(G):+.1f} artı gün {int((G > 0).sum())}/{int(np.isfinite(G).sum())}"
                  f"\n   rejim brüt: endeks yukarı gün {np.nanmean(B[xg > 0]):+.1f} (n{int((xg > 0).sum())}) aşağı {np.nanmean(B[xg <= 0]):+.1f} (n{int((xg <= 0).sum())})"
                  f" · keşif {np.nanmean(B[kes]):+.1f} doğrulama {np.nanmean(B[~kes]):+.1f}")
            u = O.UFUK[c["ufuk"]]; S = []
            for a, h, k in np.argwhere(np.isfinite(net)):
                b = O.E[k] + 1; s = slice(b, min(b + u, PD.NM - 1) + 1); y = P[a, h, s] / P[a, h, b]; m = np.nanmean(P[a][:, s] / P[a][:, b:b + 1], 0)
                e = yon * (y - m) * 1e4
                S.append((net[a, h, k], np.nanmax(e), np.nanmin(e), A[a, h, k], once[a, h, k] * c["yon"], d["b30"][h], (O.E[k] + PD.M0) / 60))
            S = np.array(S, float)
            for ad, m in (("kazanan", S[:, 0] > 0), ("kaybeden", S[:, 0] <= 0)):
                q = S[m]
                print(f"   {ad} {m.sum()} (%{100 * m.mean():.0f}): net medyan {np.median(q[:, 0]):+.0f} · MFE {np.median(q[:, 1]):+.0f} · MAE {np.median(q[:, 2]):+.0f}"
                      f" · adım {np.median(q[:, 3]):.0f} · işaret grubunda lehte hareket {np.median(q[:, 4]):+.0f} · BIST30 %{100 * q[:, 5].mean():.0f}"
                      f" · saat {q[:, 6].mean():.1f} · hiç adımı aşmadı %{100 * np.mean(q[:, 1] < q[:, 3]):.0f}")


if __name__ == "__main__":
    main()
