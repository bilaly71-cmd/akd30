/* İş bildirimi ("Yeni İş İlişkisi" / "İhale") sonrası dakika yolu, bütün BIST (22.12.2026, HUCRELER6 B3). Salt okur.
   Nerede: Chrome, fintables.com sekmesi (1 dk uç başlıksız çalışır; geçmişi yalnız ~2 ay geri gider).
   Önce window.OL = "KOD,YYAAGG,dakika,Y|I;..." (süzgeç: olcu_d19_kap.kap_yukle, tek kodlu, iki konu, 10:05-17:05, aynı hissede 60 dk'da ilk),
   sonra await cek('2026-12-21','2027-02-20'); ozet().  Mum t = BAŞLANGIÇ dakikası.
   Giriş = yayından ≥60 sn sonra kapanan ilk mum (başlangıç ≥ m+1); tavanda (≥ önceki kapanış × 1,095) giriş alınamaz sayılır.
   22.12 koşusunun şans kapısı (aynı hisse-dakika, rastgele başka gün, 2.000) sayfada ayrıca koşuldu; buradaki özet habersiz gün kıyasını verir. */
window.T = s => Math.floor(Date.parse(s) / 1000);
window.g = async (k, r, a, b) => {
  try {
    const x = await fetch(`https://markets.fintables.com/barbar/udf/history?symbol=${k}&resolution=${r}&from=${a}&to=${b}`, { signal: AbortSignal.timeout(20000) });
    if (!x.ok) return x.status; const d = await x.json(); return d.s === 'ok' ? d : d.s;
  } catch (e) { return String(e); }
};
window.cek = async (bas, bit) => {
  window.O = OL.split(';').map(x => { const a = x.split(','); return { k: a[0], g: a[1], m: +a[2], tur: a[3] }; }); window.D = {};
  const ks = ['XU100', ...new Set(O.map(o => o.k))];
  for (let i = 0; i < ks.length; i += 6) await Promise.all(ks.slice(i, i + 6).map(async k => {
    const x = await g(k, 1, T(bas + 'T05:00Z'), T(bit + 'T05:00Z')); if (typeof x !== 'object') { D[k] = x; return; } const G = {};
    x.t.forEach((t, j) => { const d = new Date((t + 10800) * 1000).toISOString(), gn = d.slice(2, 4) + d.slice(5, 7) + d.slice(8, 10), m = +d.slice(11, 13) * 60 + +d.slice(14, 16); (G[gn] ??= new Map()).set(m, [x.c[j], x.h[j], x.l[j], x.v[j]]); });
    D[k] = G;
  }));
};
window.adim = p => { for (const [u, a] of [[20, .01], [50, .02], [100, .05], [250, .1], [500, .25], [1000, .5], [2500, 1]]) if (p < u) return a; return 2.5; };
window.son = (M, m) => { for (let q = m; q >= 590; q--) if (M.has(q)) return M.get(q)[0]; return null; };
window.olc = (k, gn, m) => {
  const gunler = Object.keys(D.XU100).sort(), M = D[k]?.[gn], X = D.XU100[gn]; if (!M || !X) return null; const i = gunler.indexOf(gn); let pc = null;
  for (let j = i - 1; j >= 0 && j > i - 6 && pc === null; j--) if (D[k][gunler[j]]) pc = son(D[k][gunler[j]], 1095);
  const p0 = son(M, m - 1); let e = null; for (let q = m + 1; q <= m + 6; q++) if (M.has(q)) { e = q; break; }
  if (p0 === null || e === null) return null;
  const pe = M.get(e)[0], r = (a, b) => ((son(M, b) / son(M, a) - 1) - (son(X, b) / son(X, a) - 1)) * 1e4;
  return { ilk: r(m - 1, e), r15: r(e, Math.min(e + 15, 1089)), r60: r(e, Math.min(e + 60, 1089)), rk: r(e, 1089), adim: adim(pe) / pe * 1e4, tavan: pc ? pe >= pc * 1.095 : false };
};
window.ozet = () => {
  const ort = a => a.reduce((x, y) => x + y, 0) / a.length, S = O.map(o => ({ ...o, ...(olc(o.k, o.g, o.m) || { yok: 1 }) })), c = [], gunler = Object.keys(D.XU100);
  const gt = (L, u) => { const G = {}; for (const o of L) (G[o.g] ??= []).push(o[u]); const v = Object.values(G).map(ort), mu = ort(v), s = Math.sqrt(v.reduce((x, y) => x + (y - mu) ** 2, 0) / (v.length - 1)); return mu / s * Math.sqrt(v.length); };
  for (const tu of ['Y', 'I']) {
    const L = S.filter(o => o.tur === tu && !o.yok && !o.tavan), P = [];
    for (const o of L) for (const gn of gunler) { if (S.some(q => q.k === o.k && q.g === gn)) continue; const z = olc(o.k, gn, o.m); if (z && !z.tavan) P.push(z); }
    for (const u of ['ilk', 'r15', 'r60', 'rk']) c.push(`${tu} ${u} olay n${L.length} artı %${(100 * L.filter(o => o[u] > 0).length / L.length).toFixed(0)} ort ${ort(L.map(o => o[u])).toFixed(0)} t ${gt(L, u).toFixed(2)} · habersiz gün n${P.length} artı %${(100 * P.filter(o => o[u] > 0).length / P.length).toFixed(0)} ort ${ort(P.map(o => o[u])).toFixed(0)}`);
  }
  return c;
};
