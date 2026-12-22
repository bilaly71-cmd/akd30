/* Bütün özel durum haberlerinde büyük ilk tepki kovalanır mı (22.12.2026, HUCRELER6 B4). Salt okur; Chrome, fintables.com sekmesi.
   Olay listesi [[KOD,"YYAAGG",dakika,konu],...]: olcu_d19_kap TANIM["icerik"], iş/ihale hariç, 10:05-17:05, hissede 60 dk'da ilk (veri/dakika2212/kap_olay.json).
   Sayfaya <input type=file id=olayDosya> eklenip dosya seçilir (sunucuya gitmez), sonra await cek4('261021','261222'); ozet4('261130').
   Olay başına 6 takvim günü geri çekilir: önceki kapanış (tavan denetimi) + habersiz gün kıyası. 1 dk uç ~2 ay geri gider. */
window.cek4 = async (bas, bit) => {
  window.E = JSON.parse(await document.getElementById('olayDosya').files[0].text()).map(x => ({ k: x[0], g: x[1], m: x[2], konu: x[3] }));
  const gs = g => Date.parse(`20${g.slice(0, 2)}-${g.slice(2, 4)}-${g.slice(4, 6)}T00:00:00Z`) / 1000;
  const ist = async (k, a, b) => { for (let d = 0; d < 2; d++) try { const x = await fetch(`https://markets.fintables.com/barbar/udf/history?symbol=${k}&resolution=1&from=${a}&to=${b}`, { signal: AbortSignal.timeout(20000) }); if (!x.ok) { if (d) return x.status; continue; } const j = await x.json(); return j.s === 'ok' ? j : j.s; } catch (e) { if (d) return String(e); } };
  const esle = x => { const G = {}; x.t.forEach((t, j) => { const d = new Date((t + 10800) * 1000).toISOString(), gn = d.slice(2, 4) + d.slice(5, 7) + d.slice(8, 10), m = +d.slice(11, 13) * 60 + +d.slice(14, 16); (G[gn] ??= new Map()).set(m, [x.c[j], x.h[j], x.l[j], x.v[j]]); }); return G; };
  window.X = esle(await ist('XU100', gs(bas), gs(bit))); let n = 0;
  await Promise.all([1, 2, 3, 4, 5, 6].map(async () => { while (n < E.length) { const o = E[n++], x = await ist(o.k, gs(o.g) - 6 * 86400, gs(o.g) + 79200); if (x && typeof x === 'object') o.D = esle(x); } }));
};
window.ozet4 = kesif => {
  const ort = a => a.length ? a.reduce((x, y) => x + y, 0) / a.length : NaN, med = a => [...a].sort((x, y) => x - y)[Math.floor(a.length / 2)];
  const adim = p => { for (const [u, a] of [[20, .01], [50, .02], [100, .05], [250, .1], [500, .25], [1000, .5], [2500, 1]]) if (p < u) return a; return 2.5; };
  const son = (M, m) => { for (let q = m; q >= 590; q--) if (M.has(q)) return M.get(q)[0]; return null; };
  const olc = (DD, gn, m) => {   // mum anahtarı = BAŞLANGIÇ dakikası; giriş yayından ≥60 sn sonra kapanan ilk mum
    const M = DD[gn], Y = X[gn]; if (!M || !Y) return null; const onc = Object.keys(DD).sort().filter(g => g < gn).at(-1), pc = onc ? son(DD[onc], 1095) : null, p0 = son(M, m - 1);
    let e = null; for (let q = m + 1; q <= m + 6; q++) if (M.has(q)) { e = q; break; } if (p0 === null || e === null) return null;
    const pe = M.get(e)[0], r = (a, b) => ((son(M, b) / son(M, a) - 1) - (son(Y, b) / son(Y, a) - 1)) * 1e4;
    return { ilk: r(m - 1, e), r15: r(e, Math.min(e + 15, 1089)), r60: r(e, Math.min(e + 60, 1089)), rk: r(e, 1089), adim: adim(pe) / pe * 1e4, lim: pc ? Math.abs(pe / pc - 1) >= .095 : false };
  };
  const A = E.filter(o => o.D).map(o => ({ k: o.k, g: o.g, ...(olc(o.D, o.g, o.m) || { lim: 1 }) })).filter(o => !o.lim), P = [];
  for (const o of E) if (o.D) for (const g of Object.keys(o.D)) if (g !== o.g && !E.some(q => q.k === o.k && q.g === g)) { const z = olc(o.D, g, o.m); if (z && !z.lim) P.push({ g, ...z }); }
  const gt = (L, u) => { const G = {}; for (const o of L) (G[o.g] ??= []).push(o[u]); const v = Object.values(G).map(ort), mu = ort(v), s = Math.sqrt(v.reduce((x, y) => x + (y - mu) ** 2, 0) / (v.length - 1)); return (mu / s * Math.sqrt(v.length)).toFixed(2) + '/' + v.length + 'g'; };
  const c = [`ölçülen ${A.length} · ≥100: ${A.filter(o => o.ilk >= 100).length} · ≤−100: ${A.filter(o => o.ilk <= -100).length} · habersiz n${P.length}`];
  for (const [ad, f] of [['ARTI', o => o.ilk >= 100], ['EKSİ', o => o.ilk <= -100]]) for (const u of ['r15', 'r60', 'rk'])
    c.push(`${ad} ${u} ` + [A.filter(o => f(o) && o.g <= kesif), A.filter(o => f(o) && o.g > kesif), P.filter(f)].map((L, i) => `${['keşif', 'doğrulama', 'habersiz'][i]} n${L.length} ort ${ort(L.map(o => o[u])).toFixed(0)} med ${L.length ? med(L.map(o => o[u])).toFixed(0) : '-'} t ${gt(L, u)} net ${(Math.abs(ort(L.map(o => o[u]))) - 2 * ort(L.map(o => o.adim))).toFixed(0)}`).join(' | '));
  return c;
};
