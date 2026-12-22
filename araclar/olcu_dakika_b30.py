"""Yalnız BIST30 (22.12.2026): "sonucu ucuz hisselerin adımı mı bozdu?" itirazı. 40 hücre aynen; SONRADAN bakış, hüküm değil.
Aynı karıştırma kapısı BIST30 içinde yeniden hesaplanır. Kullanım: python olcu_dakika_b30.py [tekrar]"""
import concurrent.futures as cf
import sys

import numpy as np

import olcu_dakika15 as O
import panel_dakika as PD


def hazir():
    d = PD.oku(); b = d["b30"]; d.update(P=d["P"][:, b], H=d["H"][:, b], F=d["F"][:, b], b30=np.ones(int(b.sum()), bool))
    return d, np.array(d["gun"]) <= O.KESIF_SON, *O.kur(d)


def perm(a: tuple[int, int]) -> list[float]:
    d, kes, X, R, _ = hazir(); rg = np.random.default_rng(a[0]); G = int(kes.sum()); n = len(d["b30"]); gi = np.arange(G)[:, None]; out = []
    for _ in range(a[1]):
        p = np.array([rg.permutation(n) for _ in range(G)])
        out.append(np.nanmax([abs(O.t(O.gun_ort(O.fark(I[kes][gi, p], R[c["ufuk"]][kes], d["b30"], En[kes][gi, p])))) for c, I, En in X]))
    return out


def main() -> None:
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 1000
    d, kes, X, R, A = hazir(); T = []
    for i, (c, I, En) in enumerate(X, 1):
        f = O.fark(I, R[c["ufuk"]], d["b30"], En); G = O.gun_ort(f); a = O.gun_ort(np.where(np.isfinite(f), A, np.nan)); y = 1 if np.nanmean(G[kes]) > 0 else -1; N = y * G - a
        T.append((i, O.ad(c), int(np.isfinite(f).sum()), O.t(G[kes]), np.nanmean(N[kes]), np.nanmean(N[~kes]), O.t(G), np.nanmean(y * G), np.nanmedian(y * G), np.nanstd(G, ddof=1), O.t(N)))
    with cf.ProcessPoolExecutor(5) as ex:
        mx = np.array([v for r in ex.map(perm, [(s, n // 5) for s in range(5)]) for v in r])
    eb = max(abs(t[3]) for t in T)
    print(f"BIST30 kapı |t| {np.quantile(mx, .95):.2f} · gerçekte en büyük {eb:.2f} · p {np.mean(mx >= eb):.3f} · {len(mx)} tekrar")
    print("# | hücre | olay | keşif t | keşif net | doğrulama net | 35 gün t brüt | brüt | medyan gün | gün sd | 35 gün net t")
    for t in sorted(T, key=lambda t: -t[4])[:8]:
        print(" | ".join(str(v) if isinstance(v, (int, str)) else f"{v:+.1f}" for v in t))
    i40, i21, i24 = X[39][1], X[20][1], X[23][1]; En = X[20][2] | X[23][2]; f = -O.fark(i21 | i24, R["kap"], d["b30"], En); G = O.gun_ort(f); a = O.gun_ort(np.where(np.isfinite(f), A, np.nan)); s = np.sort(G)
    print(f"Ak satım (sabah+öğle, #21+#24) → kapanış: olay {int(np.isfinite(f).sum())} brüt {G.mean():+.1f} t {O.t(G):+.2f} · keşif {G[kes].mean():+.1f} doğrulama {G[~kes].mean():+.1f} · en iyi 3 gün çıkınca {s[:-3].mean():+.1f} · net {np.mean(G - a):+.1f} t {O.t(G - a):+.2f}"
          f" · bu etki t 3 için gereken gün ≈ {int((3 * G.std(ddof=1) / G.mean()) ** 2)}")


if __name__ == "__main__":
    main()
