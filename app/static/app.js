{
const $ = s => document.querySelector(s), esc = s => String(s ?? '').replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);
const nf = (v, d = 0) => v == null || !isFinite(v) ? '–' : v.toLocaleString('pl-PL', { minimumFractionDigits: d, maximumFractionDigits: d });
const hm = s => { const m = Math.round(s / 60); return m >= 60 ? `${Math.floor(m / 60)} h ${String(m % 60).padStart(2, '0')} min` : `${m} min`; };
const clock = (f, t, sec) => new Date(Date.parse(f.h.date + 'T00:00:00Z') + t * 1000).toLocaleTimeString('pl-PL', { timeZone: 'Europe/Warsaw', hour: '2-digit', minute: '2-digit', ...(sec && { second: '2-digit' }) });
const day = (f, o = { day: 'numeric', month: 'long', year: 'numeric' }) => new Date(f.h.date + 'T12:00:00Z').toLocaleDateString('pl-PL', o), dm = f => day(f, { day: 'numeric', month: 'short' });
const pl = (n, a, b, c) => n === 1 ? a : n % 10 > 1 && n % 10 < 5 && (n % 100 < 12 || n % 100 > 14) ? b : c;
const where = f => f.place || `${nf(f.la, 2)}° N, ${nf(f.lo, 2)}° E`;
const wingName = f => (f.h.glider || 'Szybowiec').replace('G 102 Astir CS', 'Astir CS').replace(/^SZD[- ]?\d+(-\d+)?[A-Z]? (?=[A-ZŁŚŻ]?[a-zó]{3})/, '');
const DIRS = ['północy', 'północnego wschodu', 'wschodu', 'południowego wschodu', 'południa', 'południowego zachodu', 'zachodu', 'północnego zachodu'];
const VIEWS = ['loty', 'lot', 'postepy', 'prognoza', 'wgraj'];
let ALL = [], cur = null, sc = null, playing = false, trashN = 0, watch = false, view = '';
const full = new Map(), geos = new Map();
async function api(url, method = 'GET', body) {
  const r = await fetch(url, { method, ...(body && !(body instanceof FormData) ? { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : { body }) });
  if (!r.ok) { let d; try { d = (await r.json()).detail; } catch {} throw Error(typeof d === 'string' ? d : 'Serwer odpowiedział błędem ' + r.status); } return r.json();
}
const say = (t, ms = 5000) => { $('#msg').textContent = t; clearTimeout(say.t); if (ms) say.t = setTimeout(() => { $('#msg').textContent = ''; }, ms); };
const ask = (q, p, ok, val) => new Promise(res => { const d = $('#ask'), i = $('#ai'); $('#aq').textContent = q; $('#ap').textContent = p; $('#ao').textContent = ok; i.hidden = val == null; i.value = val || ''; d.returnValue = ''; d.onclose = () => res(d.returnValue === 'ok' ? (val == null ? true : i.value.trim()) : null); d.showModal(); if (val != null) i.select(); });
$('#ai').addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); $('#ask').close('ok'); } });
const MINE = () => ALL.filter(f => f.mine);
const good = f => f.thermals.filter(k => k.gain > 50), key = f => f.h.date + '-' + String(f.t0).padStart(6, '0');

const line = (f, x, y) => f.profile.map((p, i) => (i ? 'L' : 'M') + x(p[0]).toFixed(1) + ' ' + y(p[1]).toFixed(1)).join('');
const path = (f, x, y) => f.track.filter((_, i, a) => i % 5 === 0 || i === a.length - 1).map((p, i) => (i ? 'L' : 'M') + x(p[0]).toFixed(1) + ' ' + y(p[3] - f.start).toFixed(1)).join('');
function showLoty() {
  const gl = $('#glider').value, yr = $('#year').value, F = ALL.filter(f => f.mine !== ($('#who').value === 'o')), L = F.filter(f => (!gl || f.h.reg === gl) && (!yr || f.h.date.startsWith(yr)));
  $('#none').hidden = ALL.length > 0; $('#tot').hidden = $('#rows').hidden = $('#lh').parentElement.parentElement.hidden = !ALL.length; if (!ALL.length) return;
  $('#lh').nextElementSibling.hidden = !L.length; if (!L.length) { $('#lh').textContent = 'Brak lotów dla tych filtrów'; $('#tot').hidden = true; $('#rows').innerHTML = ''; return; }
  const T = Math.max(...F.map(f => f.t1 - f.t0)), H = Math.max(...F.map(f => f.maxH)), sum = fn => L.reduce((a, f) => a + fn(f), 0);
  $('#lh').textContent = `${L.length} ${pl(L.length, 'lot', 'loty', 'lotów')}, ${hm(sum(f => f.t1 - f.t0))} w powietrzu`;
  L.sort({ d: (a, b) => key(b).localeCompare(key(a)), t: (a, b) => b.t1 - b.t0 - a.t1 + a.t0, x: (a, b) => b.xc.d - a.xc.d }[$('#sort').value]);
  const mx = (fn) => L.reduce((a, f) => fn(f) > fn(a) ? f : a, L[0]), far = mx(f => f.xc.d), hi = mx(f => f.maxH), G = L.flatMap(good), gt = G.reduce((a, k) => a + k.t1 - k.t0, 0);
  $('#tot').innerHTML = [['Najdłuższa trasa', nf(far.xc.d / 1000) + ' <small>km</small>', dm(far)], ['Najwyżej nad startem', nf(hi.maxH) + ' <small>m</small>', dm(hi)], ['Udane kominy', G.length, 'razem +' + nf(G.reduce((a, k) => a + k.gain, 0)) + ' m'], ['Średnie noszenie', nf(gt ? G.reduce((a, k) => a + k.gain, 0) / gt : null, 1) + ' <small>m/s</small>', 'w udanych kominach']].map(([a, b, c]) => `<div><dt>${a}</dt><dd>${b}</dd><small>${c}</small></div>`).join('');
  $('#rows').innerHTML = L.map(f => { const x = t => (t - f.t0) / T * 1000, y = h => 64 - h / H * 60, p = line(f, x, y);
    return `<a href="#lot-${f.id}"><div><b>${day(f, { day: 'numeric', month: 'long', ...(new Set(L.map(o => o.h.date.slice(0, 4))).size > 1 && { year: 'numeric' }) })}</b><span>${esc(wingName(f))}${f.h.reg ? ', ' + esc(f.h.reg) : ''}${f.mine || !f.h.pilot ? '' : '<br>' + esc(f.h.pilot)}</span></div><svg viewBox="0 0 1000 66" preserveAspectRatio="none" aria-hidden="true"><path d="${p}L${x(f.t1)} 64L0 64Z" fill="var(--fill)"/><path d="${p}" fill="none" stroke="var(--ink)" stroke-width="1.5" vector-effect="non-scaling-stroke"/></svg>${[[hm(f.t1 - f.t0).replace(' min', ''), 'czas'], [nf(f.maxH) + ' m', 'nad startem'], [nf(f.xc.d / 1000) + ' km', 'trasa'], [nf(f.sum.avg, 1) + ' m/s', 'noszenie']].map(([a, b]) => `<div><em>${a.includes('h') || b !== 'czas' ? a : a + ' min'}</em><span>${b}</span></div>`).join('')}</a>`; }).join('');
}

/* ---------- barogram ---------- */
let B = null;
function baro() {
  const f = cur, el = $('#baro'), W = el.clientWidth, H = 210; if (!f || !W) return;
  const l = 46, r = 6, t = 22, b = 26, step = f.maxH > 1200 ? 500 : f.maxH > 500 ? 250 : 100, top = Math.ceil(f.maxH / step) * step, x = s => l + (s - f.t0) / (f.t1 - f.t0) * (W - l - r), y = h => H - b - Math.max(0, h) / top * (H - t - b);
  B = { x, y, l, r, W }; const span = f.t1 - f.t0, tick = [300, 600, 900, 1800, 3600].find(s => span / s <= W / 95) || 3600; let g = '';
  for (let h = 0; h <= top; h += step) g += `<path d="M${l} ${y(h)}H${W - r}" stroke="var(--line)"/><text x="${l - 6}" y="${y(h) + 4}" text-anchor="end">${nf(h)}</text>`;
  g += `<text x="${l}" y="12">Metry nad startem. Różowe pasy to udane kominy.</text>`;
  for (let s = Math.ceil(f.t0 / tick) * tick; s < f.t1; s += tick) if (x(s) > l + 18 && x(s) < W - 26) g += `<text x="${x(s)}" y="${H - 6}" text-anchor="middle">${clock(f, s)}</text>`;
  const p = path(f, x, y), rx = x(f.rel);
  el.innerHTML = good(f).map(k => `<rect x="${x(k.t0)}" width="${Math.max(2, x(k.t1) - x(k.t0))}" y="${t}" height="${H - t - b}" fill="var(--band)"/>`).join('') + `<path d="${p}L${x(f.t1)} ${y(0)}L${l} ${y(0)}Z" fill="var(--fill)" opacity=".75"/>` + g + `<path d="${p}" fill="none" stroke="var(--ink)" stroke-width="2"/><path d="M${rx} ${t}V${H - b}" stroke="var(--ink)" stroke-dasharray="3 3"/><text x="${rx + 5}" y="${t + 13}" style="fill:var(--ink);paint-order:stroke;stroke:var(--bg);stroke-width:3px">wyczepienie</text><path id="cl" stroke="var(--mag)" stroke-width="2"/><circle id="cc" r="6" fill="var(--mag)" stroke="var(--bg)" stroke-width="2"/>`;
  mark(sc ? sc.time : f.t0);
}
function mark(t) {
  const f = cur; if (!f || !B) return; let a = 0, z = f.track.length - 1; while (a < z) { const m = (a + z) >> 1; if (f.track[m][0] < t) a = m + 1; else z = m; } const p = f.track[a];
  $('#cl')?.setAttribute('d', `M${B.x(t)} 22V184`); const c = $('#cc'); if (c) { c.setAttribute('cx', B.x(t)); c.setAttribute('cy', B.y(p[3] - f.start)); }
  $('#now').innerHTML = `<span>${clock(f, t, 1)}</span><span>${nf(Math.max(0, p[3] - f.start))} m</span><span>${p[4] > 0 ? '+' : ''}${nf(p[4], 1)} m/s</span><span>${nf(p[5])} km/h</span>`;
}
const seek = t => { t = Math.max(cur.t0, Math.min(cur.t1, t)); if (sc) sc.at(t); mark(t); };
const setPlay = b => { playing = b; $('#play').textContent = b ? 'Zatrzymaj' : 'Odtwórz'; };
let dragging = false; const bx = e => cur.t0 + (e.clientX - $('#baro').getBoundingClientRect().left - B.l) / (B.W - B.l - B.r) * (cur.t1 - cur.t0);
$('#baro').addEventListener('pointerdown', e => { dragging = true; setPlay(false); seek(bx(e)); });
$('#baro').addEventListener('pointermove', e => { if (dragging || (e.pointerType === 'mouse' && !playing)) seek(bx(e)); });
addEventListener('pointerup', () => { dragging = false; });

/* ---------- lot ---------- */
const press = (box, attr, v) => document.querySelectorAll(`${box} button`).forEach(b => b.setAttribute('aria-pressed', b.dataset[attr] === v));
function legend(c) { $('#lg').innerHTML = `${c.r.name}, ${c.r.unit}<i style="background:linear-gradient(90deg,${c.r.stops})"></i><div><span>${c.lo < 0 ? '−' + -c.lo : c.lo}</span>${c.lo < 0 ? '<span>0</span>' : ''}<span>${c.lo < 0 ? '+' : ''}${nf(c.hi)}</span></div>`; }
function initScene() {
  if (sc) return; try { sc = Scena.create($('#stage')); } catch (e) { $('#wait').textContent = 'Ta przeglądarka nie uruchomiła grafiki 3D (WebGL). Barogram i tabele działają normalnie.'; console.error(e); return; }
  sc.onFrame(dt => { if (!playing) return; const t = sc.time + dt * +$('#rate').value; if (t >= cur.t1) { seek(cur.t1); setPlay(false); } else seek(t); });
}
const box = f => { const la = f.track.map(p => p[1]), lo = f.track.map(p => p[2]); return { s: Math.min(...la), w: Math.min(...lo), n: Math.max(...la), e: Math.max(...lo) }; };
async function region(b) { const q = new URLSearchParams(b).toString(); if (!geos.has(q)) geos.set(q, api('/api/region?' + q).then(g => { if (!g.terrain || !g.sat || !g.named) geos.delete(q); return g; }, e => { geos.delete(q); throw e; })); return geos.get(q); }
let want = 0;
async function openLot(id) {
  const my = ++want; $('#wait').textContent = 'Wczytuję lot…';
  try { if (!full.has(id)) full.set(id, await api('/api/flights/' + id)); } catch (e) { if (my === want) { $('#wait').textContent = e.message; $('#fh').textContent = 'Nie można otworzyć lotu'; } return; }
  if (my !== want) return; cur = full.get(id); showLot(null); if (!sc) return;
  $('#wait').textContent = 'Pobieram teren i zdjęcia…';
  try { const g = await region(box(cur)); if (my !== want) return; paintScene(g, sc.time); $('#wait').textContent = g.terrain && g.sat ? '' : 'Bez terenu: źródło map nie odpowiada'; }
  catch (e) { if (my === want) $('#wait').textContent = 'Bez terenu: ' + e.message; }
}
function paintScene(g, keep) {
  if (g && g.terrain) { const near = g.airfields.map(a => [Math.hypot(a.la - cur.la, (a.lo - cur.lo) * .62), a]).sort((a, b) => a[0] - b[0])[0]; g = { ...g, field: near && near[0] < .03 ? { ...near[1], n: cur.place || near[1].n } : null }; } else g = null;
  sc.setFlight(cur, g, keep); if (!keep) press('#cams', 'v', '3d'); const c = $('#cols [aria-pressed=true]')?.dataset.c || 'w'; press('#cols', 'c', c); legend(sc.color(c));
}
function showLot() {
  initScene(); const f = cur, s = f.sum, w = f.wind; setPlay(false);
  $('#fh').textContent = `${day(f)}, ${where(f)}`; $('#fs').textContent = `${wingName(f)} ${f.h.reg}${f.mine ? '' : ', pilot: ' + (f.h.pilot || 'nieznany')}. Start ${clock(f, f.t0)}, lądowanie ${clock(f, f.t1)}, ${f.launch} do ${nf(f.relH)} m${f.manual ? ' (poprawione ręcznie)' : ''}.`;
  $('#pick').innerHTML = [...ALL].reverse().map(o => `<option value="${o.id}"${o.id === f.id ? ' selected' : ''}>${day(o, { day: 'numeric', month: 'short', year: 'numeric' })}, ${esc(wingName(o))}, ${hm(o.t1 - o.t0)}</option>`).join('');
  $('#autorel').hidden = !f.manual; $('#mine').textContent = f.mine ? 'To lot innego pilota' : 'To mój lot'; $('#dl').href = `/api/flights/${f.id}/igc`; $('#notes').value = f.notes;
  $('#kpi').innerHTML = [['Czas lotu', hm(f.t1 - f.t0), `${hm(s.free)} po wyczepieniu`], ['Najwyżej nad startem', nf(f.maxH) + ' <small>m</small>', `${nf(f.maxH - f.relH)} m nad wyczepieniem`], ['Średnie noszenie', nf(s.avg, 1) + ' <small>m/s</small>', `najlepszy komin ${nf(s.best, 1)} m/s`], ['Czas w krążeniu', nf(s.circ * 100) + '<small>%</small>', `${f.thermals.length} prób, ${s.good} udanych`], ['Najdalej od startu', nf(s.far / 1000, 1) + ' <small>km</small>', 'w linii prostej'], ['Wiatr', w ? nf(w.v) + ' <small>km/h</small>' : '–', w ? `z ${DIRS[Math.round(w.from / 45) % 8]}, z ${w.n} ${pl(w.n, 'komina', 'kominów', 'kominów')}` : 'za mało kominów']].map(([a, b, c]) => `<div><dt>${a}</dt><dd>${b}</dd><small>${c}</small></div>`).join('');
  $('#th').innerHTML = '<thead><tr><th>Początek</th><th>Czas</th><th>Zysk</th><th>Śr. noszenie</th><th>Okrążenia</th><th>Kierunek</th></tr></thead>' + (f.thermals.map((k, i) => `<tr class="${k.gain > 50 ? '' : 'weak'}"><td><button data-i="${i}">${clock(f, k.t0)}</button></td><td>${nf((k.t1 - k.t0) / 60, 1)} min</td><td>${k.gain > 0 ? '+' : ''}${nf(k.gain)} m</td><td>${nf(k.avg, 1)} m/s</td><td>${nf(k.turns)}</td><td>${k.dir}</td></tr>`).join('') || '<tr><td colspan="6">Brak krążenia</td></tr>');
  const X = [['Trasa', f.xc.d, 1], ['Trójkąt FAI', f.xc.fai?.d || 0, .3], ['Dolot-powrót', f.xc.oar?.d || 0, .2]], m = Math.max(1, f.xc.d);
  $('#xc').innerHTML = X.map(([n, d, p]) => `<div><span>${n}</span><i style="width:${Math.max(.5, d / m * 100)}%"></i><b>${nf(d / 1000, 1)} km, ${nf(d / 1000 * p, 1)} pkt</b></div>`).join('') + `<p class="soft">Razem ${nf(f.xc.raw, 1)} pkt: trasa i większa z dwóch premii.${f.xc.raw < 50 ? ' WeGlide wymaga co najmniej 50 punktów po uwzględnieniu indeksu.' : ''}</p>`;
  $('#gl').innerHTML = '<thead><tr><th>Początek</th><th>Dystans</th><th>Prędkość</th><th>Doskonałość</th></tr></thead>' + ([...f.glides].sort((a, b) => b.d - a.d).slice(0, 6).map(g => `<tr><td>${clock(f, g.t0)}</td><td>${nf(g.d / 1000, 1)} km</td><td>${nf(g.v * 3.6)} km/h</td><td>${g.ld ? nf(g.ld) : 'bez straty'}</td></tr>`).join('') || '<tr><td colspan="4">Brak przeskoków powyżej 1,5 km</td></tr>');
  if (sc) paintScene(null);
  baro(); const g0 = good(f)[0]; seek(g0 ? (g0.t0 + g0.t1) / 2 : f.rel);
}
$('#cams').onclick = e => { const v = e.target.dataset.v; if (v && sc) { press('#cams', 'v', v); sc.view(v); } };
$('#cols').onclick = e => { const c = e.target.dataset.c; if (c && sc) { press('#cols', 'c', c); legend(sc.color(c)); } };
$('#zi').onclick = () => sc?.zoom(.7); $('#zo').onclick = () => sc?.zoom(1.4);
$('#cur').onchange = e => sc?.curtain(e.target.checked); $('#rou').onchange = e => sc?.route(e.target.checked);
$('#exa').oninput = e => { $('#exo').textContent = nf(+e.target.value, e.target.value % 1 ? 1 : 0) + '×'; sc?.exag(+e.target.value); };
$('#play').onclick = () => { if (!sc) return; if (!playing && sc.time >= cur.t1 - 1) seek(cur.t0); setPlay(!playing); };
$('#th').onclick = e => { const k = cur.thermals[e.target.dataset?.i]; if (!k) return; setPlay(false); seek((k.t0 + k.t1) / 2); press('#cams', 'v', ''); sc?.focus(k); $('#stage').scrollIntoView({ block: 'start', behavior: matchMedia('(prefers-reduced-motion:reduce)').matches ? 'auto' : 'smooth' }); };
$('#pick').onchange = e => { location.hash = 'lot-' + e.target.value; };
$('#glider').onchange = $('#sort').onchange = $('#year').onchange = $('#who').onchange = showLoty;
async function change(body, ok) { const id = cur.id, t = sc ? sc.time : cur.t0; try { full.set(id, await api('/api/flights/' + id, 'PATCH', body)); await load(); if (cur.id === id) { await openLot(id); seek(t); } say(ok); } catch (e) { say(e.message, 0); } }
$('#setrel').onclick = () => change({ release: sc ? sc.time : cur.rel }, 'Wyczepienie zmienione, statystyki przeliczone.');
$('#autorel').onclick = () => change({ auto_release: true }, 'Przywrócono wykryte wyczepienie.');
$('#mine').onclick = () => change({ mine: !cur.mine }, cur.mine ? 'Lot nie wchodzi już do Twoich statystyk.' : 'Lot wchodzi do Twoich statystyk.');
$('#rename').onclick = async () => { const n = await ask('Nazwa miejsca startu', 'Zmieni się we wszystkich lotach zaczynających się do 3 km stąd.', 'Zapisz', cur.place || ''); if (n) { full.clear(); change({ place: n }, 'Nazwa zapisana.'); } };
$('#del').onclick = async () => { const f = cur; if (await ask('Przenieść lot do kosza?', `${day(f)}, ${wingName(f)}. Możesz go przywrócić na stronie Wgraj.`, 'Do kosza')) { try { await api('/api/flights/' + f.id, 'DELETE'); full.delete(f.id); await load(); location.hash = 'loty'; } catch (e) { say(e.message, 0); } } };
$('#notes').onchange = async e => { const f = cur; try { full.set(f.id, await api('/api/flights/' + f.id, 'PATCH', { notes: e.target.value })); if (cur.id === f.id) cur.notes = e.target.value; say('Notatka zapisana.'); } catch (x) { say('Notatka niezapisana: ' + x.message, 0); } };

/* ---------- postępy ---------- */
let tmapReq = 0;
function showPostepy() {
  const L = MINE().sort((a, b) => key(a).localeCompare(key(b))), bands = {}, dirs = { lewo: { n: 0, g: 0, s: 0 }, prawo: { n: 0, g: 0, s: 0 } };
  const any = L.some(f => good(f).length); [...$('#v-postepy').children].slice(1).forEach(e => { e.hidden = !any; });
  if (!any) { $('#ph').textContent = 'Jeszcze nie ma czego porównywać'; $('#ps').textContent = 'Statystyki pojawią się po wgraniu pierwszego lotu z udanym kominem.'; return; }
  L.forEach(f => { good(f).forEach(k => { const d = dirs[k.dir]; d.n++; d.g += k.gain; d.s += k.t1 - k.t0; }); for (const [b, [g, s]] of Object.entries(f.bands)) { const o = bands[b] ??= { g: 0, s: 0 }; o.g += g; o.s += s; } });
  const R = Object.entries(bands).map(([b, o]) => ({ b: +b, v: o.g / o.s, s: o.s })).filter(o => o.s >= 300).sort((a, b) => b.b - a.b), mv = Math.max(...R.map(o => o.v)), N = dirs.lewo.n + dirs.prawo.n, main = dirs.lewo.n >= dirs.prawo.n ? 'lewo' : 'prawo';
  $('#ph').textContent = `${dirs[main].n} z ${N} udanych kominów wykręcasz w ${main}`;
  $('#ps').textContent = `Podsumowanie ${L.length} ${pl(L.length, 'Twojego lotu', 'Twoich lotów', 'Twoich lotów')}.${L.length < 10 ? ' To za mało na wnioski o postępach, trend pokaże się z czasem.' : ''}`;
  $('#bands').innerHTML = R.map(o => `<div><span>${nf(o.b)}–${nf(o.b + 250)} m</span><i style="width:${o.v / mv * 100}%"></i><b>${nf(o.v, 1)} m/s, ${nf(o.s / 60)} min</b></div>`).join('');
  $('#dirs').innerHTML = Object.entries(dirs).map(([n, o]) => `<div><span>W ${n}</span><i style="width:${o.n / Math.max(1, N) * 100}%"></i><b>${o.n}, ${nf(o.s ? o.g / o.s : null, 1)} m/s</b></div>`).join('');
  const gl = [...new Set(L.map(f => f.h.reg))].map(r => { const q = L.filter(f => f.h.reg === r); return { n: r, w: wingName(q[0]), t: q.reduce((a, f) => a + f.t1 - f.t0, 0) }; }).sort((a, b) => b.t - a.t);
  $('#fleet').innerHTML = gl.map(o => `<div><span>${esc(o.w)}<br><small class="soft">${esc(o.n)}</small></span><i style="width:${o.t / gl[0].t * 100}%"></i><b>${hm(o.t)}</b></div>`).join('');
  $('#mini').innerHTML = [['Średnie noszenie, m/s', f => f.sum.avg, 1], ['Czas w krążeniu, %', f => f.sum.circ * 100, 0], ['Trasa, km', f => f.xc.d / 1000, 0], ['Czas po wyczepieniu, min', f => f.sum.free / 60, 0]].map(([n, fn, d]) => { const m = Math.max(1e-9, ...L.slice(-12).map(f => fn(f) || 0)); return `<div><h3>${n}</h3><div class="bars">${L.slice(-12).map(f => `<div><span>${dm(f)}</span><i style="width:${(fn(f) || 0) / m * 100}%"></i><b>${nf(fn(f), d)}</b></div>`).join('')}</div></div>`; }).join('');
  thermalMap(L);
}
async function thermalMap(L) {
  // mapa pokazuje okolicę miejsca, z którego jest najwięcej kominów
  const my = ++tmapReq, by = {}; L.forEach(f => { (by[where(f)] ??= []).push(...good(f).map(k => ({ f, k }))); });
  const [spot, K0] = Object.entries(by).sort((a, b) => b[1].length - a[1].length)[0], K = K0.sort((a, b) => b.k.gain - a.k.gain), la = K.map(o => o.k.la), lo = K.map(o => o.k.lo);
  $('#spot').textContent = Object.keys(by).length > 1 ? `Loty z miejsca: ${spot}. ` : ''; let geo;
  try { geo = await region({ s: Math.min(...la), w: Math.min(...lo), n: Math.max(...la), e: Math.max(...lo) }); } catch (e) { return; }
  if (my !== tmapReq || view !== 'postepy') return; const PLACES = geo.places;
  const W = 1000, H = 1000 * (geo.n - geo.s) / ((geo.e - geo.w) * Math.cos((geo.s + geo.n) / 2 * Math.PI / 180)), x = lo => (lo - geo.w) / (geo.e - geo.w) * W, y = la => (geo.n - la) / (geo.n - geo.s) * H;
  // kadr obejmuje kominy z marginesem
  const xs = K.map(o => x(o.k.lo)), ys = K.map(o => y(o.k.la)), v = [Math.max(0, Math.min(...xs) - 70), Math.max(0, Math.min(...ys) - 60)], vw = Math.min(W, Math.max(...xs) + 70) - v[0], vh = Math.min(H, Math.max(...ys) + 60) - v[1], u = vw / ($('#tmap').clientWidth || 700), rs = ['#ffd9e9', '#f57fb0', '#c2125f'], col = a => rs[a < .8 ? 0 : a < 1.4 ? 1 : 2];
  $('#tmap').setAttribute('viewBox', `${v[0]} ${v[1]} ${vw} ${vh}`);
  $('#tmap').innerHTML = (geo.sat ? `<image href="${geo.sat}" width="${W}" height="${H}" preserveAspectRatio="none" style="filter:brightness(1.4)"/>` : '') + K.map((o, i) => `<circle data-i="${i}" cx="${x(o.k.lo)}" cy="${y(o.k.la)}" r="${Math.sqrt(o.k.gain) * .62 * u}" style="stroke-width:${1.4 * u}" fill="${col(o.k.avg)}" fill-opacity=".85"><title>${dm(o.f)}, ${clock(o.f, o.k.t0)}: +${nf(o.k.gain)} m, ${nf(o.k.avg, 1)} m/s</title></circle>`).join('') + PLACES.filter(p => x(p.lo) > v[0] + 40 && x(p.lo) < v[0] + vw - 40 && y(p.la) > v[1] + 10 && y(p.la) < v[1] + vh - 10).map(p => `<text x="${x(p.lo)}" y="${y(p.la)}" text-anchor="middle" style="font-size:${14 * u}px;stroke-width:${3 * u}px;pointer-events:none">${esc(p.n)}</text>`).join('');
  $('#mleg').innerHTML = [['do 0,8 m/s', 0], ['0,8–1,4 m/s', 1], ['od 1,4 m/s', 2]].map(([t, i]) => `<span><i style="background:${rs[i]}"></i>${t}</span>`).join('');
  $('#tmap').onclick = e => { const o = K[e.target.dataset?.i]; if (o) { jump = o.k; location.hash = 'lot-' + o.f.id; } };
}
let jump = null;
const prognoza = Prognoza.create({ $, esc, nf, api, DIRS, wingName });

/* ---------- import ---------- */
const RES = { ok: 'Dodany', dup: 'Duplikat', skip: 'Pominięty', fail: 'Błąd' };
async function showImport() {
  $('#watch').hidden = !watch; const [I, B, S] = await Promise.all([api('/api/imports'), api('/api/trash'), api('/api/status')]);
  $('#isum').textContent = I.length ? '' : 'Nic jeszcze nie wgrano.';
  $('#imp').innerHTML = I.length ? '<thead><tr><th>Plik</th><th>Wynik</th><th>Szczegóły</th></tr></thead>' + I.map(o => `<tr class="${o.result === 'ok' ? '' : 'weak'}"><td>${o.result === 'ok' && ALL.some(f => f.id === o.flight_id) ? `<a href="#lot-${o.flight_id}" style="color:var(--mag);font-weight:600">${esc(o.name)}</a>` : esc(o.name)}</td><td>${RES[o.result] || ''}</td><td>${esc(o.detail)}</td></tr>`).join('') : '';
  $('#bin').hidden = !B.length; $('#trash').innerHTML = B.map(o => `<tr><td>${esc(o.date)}, ${esc(o.glider || o.filename)} ${esc(o.reg)}</td><td><button data-r="${o.id}">Przywróć</button></td><td><button data-p="${o.id}">Usuń na zawsze</button></td></tr>`).join('');
  const mb = b => nf(b / 1048576, 1) + ' MB'; $('#disk').textContent = `Baza z oryginałami plików zajmuje ${mb(S.db)}, a teren i zdjęcia ${mb(S.regions)}.`;
}
$('#trash').onclick = async e => { const { r, p } = e.target.dataset; if (r) await api(`/api/trash/${r}/restore`, 'POST'); else if (p && await ask('Usunąć lot na zawsze?', 'Z bazy zniknie też oryginalny plik .igc. Tego nie da się cofnąć.', 'Usuń na zawsze')) await api('/api/trash/' + p, 'DELETE'); else return; await load(); showImport(); };
let busy = false;
async function take(files) {
  if (!files.length || busy) return; busy = true; const n = { ok: 0, dup: 0, skip: 0, fail: 0 }; let done = 0, err = '';
  for (const file of files) { $('#busy').textContent = `Analizuję ${++done} z ${files.length}: ${file.name}`; const d = new FormData(); d.append('files', file); try { (await api('/api/upload', 'POST', d)).forEach(o => n[o.result]++); } catch (e) { n.fail++; err = ' ' + e.message; } }
  busy = false; $('#busy').textContent = `Dodane: ${n.ok}, duplikaty: ${n.dup}, pominięte: ${n.skip}, błędy: ${n.fail}.${err}`; await load(); if (view === 'wgraj') showImport();
}
$('#file').onchange = e => { const f = [...e.target.files]; e.target.value = ''; take(f); };
const dz = $('#drop'); ['dragover', 'dragenter'].forEach(n => dz.addEventListener(n, e => { e.preventDefault(); dz.classList.add('over'); })); ['dragleave', 'drop'].forEach(n => dz.addEventListener(n, e => { e.preventDefault(); dz.classList.remove('over'); }));
dz.addEventListener('drop', e => take([...e.dataTransfer.files]));

function options(sel, all, L) { const v = $(sel).value; $(sel).innerHTML = `<option value="">${all}</option>` + L.map(([a, b]) => `<option value="${esc(a)}">${esc(b)}</option>`).join(''); $(sel).value = L.some(o => o[0] === v) ? v : ''; }
async function load() {
  const d = await api('/api/flights'); ALL = d.flights; watch = d.watch; $('#ver').textContent = 'v' + d.version;
  options('#glider', 'Wszystkie szybowce', [...new Map(ALL.filter(f => f.h.reg).map(f => [f.h.reg, `${wingName(f)} ${f.h.reg}`]))]); options('#year', 'Wszystkie lata', [...new Set(ALL.map(f => f.h.date.slice(0, 4)))].sort().reverse().map(y => [y, y])); $('#who').hidden = !ALL.some(f => !f.mine);
}
async function go() {
  let [h, id] = location.hash.slice(1).split('-'); if (!VIEWS.includes(h) || (h === 'lot' && !ALL.length)) h = 'loty';
  setPlay(false); want++; view = h; VIEWS.forEach(k => { $('#v-' + k).hidden = k !== h; }); document.querySelectorAll('nav a').forEach(a => a.getAttribute('href') === '#' + h ? a.setAttribute('aria-current', 'page') : a.removeAttribute('aria-current')); scrollTo(0, 0);
  if (h === 'loty') { await load(); showLoty(); } if (h === 'postepy') { await load(); showPostepy(); } if (h === 'prognoza') await prognoza.show(MINE()); if (h === 'wgraj') await showImport();
  if (h === 'lot') { const k = jump; jump = null; await openLot(+id || (cur && ALL.some(f => f.id === cur.id) ? cur.id : (MINE().at(-1) || ALL.at(-1)).id)); if (k && view === 'lot') { seek((k.t0 + k.t1) / 2); press('#cams', 'v', ''); sc?.focus(k); } }
}
const safe = () => go().catch(e => { console.error(e); $('#v-loty').hidden = view !== 'loty' && view !== ''; if (view === 'loty' || !view) $('#lh').textContent = 'Nie udało się wczytać danych: ' + e.message; });
addEventListener('hashchange', safe); const baroRO = new ResizeObserver(() => { if (view === 'lot') baro(); if (view === 'prognoza') prognoza.draw(); }); baroRO.observe($('#baro')); baroRO.observe($('#fc'));
load().then(safe, e => { $('#v-loty').hidden = false; $('#lh').textContent = 'Nie udało się wczytać danych: ' + e.message; });
}
