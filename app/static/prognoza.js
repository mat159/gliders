/* Zakładka Prognoza: dni z /api/forecast, wykres dnia i porównanie z własnym lotem. */
const Prognoza = { create({ $, esc, nf, api, DIRS, wingName }) {
  const EPOM_KM = 40, MODEL = { icon_d2: 'ICON-D2', icon_eu: 'ICON-EU' };
  let D = null, sel = 0, flights = [], G = null, req = 0;
  const at = (d, h) => Date.parse(d.date + 'T00:00:00Z') + h * 3600e3;
  const clock = (d, h) => new Date(at(d, h)).toLocaleTimeString('pl-PL', { timeZone: 'Europe/Warsaw', hour: '2-digit', minute: '2-digit' });
  const name = (d, o) => new Date(d.date + 'T12:00:00Z').toLocaleDateString('pl-PL', o), cap = s => s[0].toUpperCase() + s.slice(1);
  const pct = v => nf(v * 100) + '%', mean = (a, f) => a.length ? a.reduce((s, x) => s + f(x), 0) / a.length : null;
  const side = deg => DIRS[Math.round(deg / 45) % 8];
  // wartości dla wybranego poziomu; serwer podaje wynik zawodnika i poprawki
  const P = () => D.pilots[$('#fpilot').value], climb = h => h.climb == null ? null : Math.max(0, h.climb + P().climb), top = h => h.top == null ? null : Math.max(0, h.top + P().top);
  const good = d => d.hours.filter(h => h.climb != null && climb(h) >= .3);
  const mid = d => d.hours.filter(h => h.h >= 11 && h.h < 14);
  const maxOf = (a, f) => a.length ? Math.max(...a.map(f)) : null;

  function days() {
    $('#fdays').hidden = D.past; if (D.past) return;
    $('#fdays').innerHTML = D.days.map((d, i) => { const g = good(d); return `<button data-i="${i}" aria-pressed="${i === sel}"><b>${esc(cap(name(d, { weekday: 'short', day: 'numeric', month: 'short' })))}</b><span>${d.flyable && g.length ? `do ${nf(Math.round(maxOf(g, top) / 50) * 50)} m, ${nf(mean(g, climb), 1)} m/s` : 'bez dobrej termiki'}</span><span>${MODEL[d.model]}</span></button>`; }).join('');
  }
  function head() {
    const d = D.days[sel], g = d.flyable ? good(d) : [], m = mid(d), noon = d.hours.find(h => h.h === 12), cu = maxOf(d.hours, h => h.cu), best = d.hours.find(h => h.cu === cu), rain = d.hours.reduce((s, h) => s + h.rain, 0);
    $('#fch').textContent = `${cap(name(d, { weekday: 'long', day: 'numeric', month: 'long', ...(D.past && { year: 'numeric' }) }))}: ${g.length ? `termika do ${nf(Math.round(maxOf(g, top) / 50) * 50)} m` : 'bez dobrej termiki'}`;
    $('#fcs').textContent = `${D.place.name}. ${D.past ? 'Prognoza z tamtego dnia, najświeższy przebieg ICON-D2.' : `Model ${MODEL[d.model]}${d.model === 'icon_eu' ? ', rzadsza siatka, wzory strojone były na ICON-D2, więc to tylko orientacja' : ''}. Pobrano ${new Date(D.updated * 1000).toLocaleString('pl-PL', { timeZone: 'Europe/Warsaw', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })}${D.stale ? ', źródło teraz nie odpowiada' : ''}.`}${+d.date.slice(5, 7) < 4 || +d.date.slice(5, 7) > 9 ? ' Wzory sprawdzono tylko od kwietnia do września.' : ''}`;
    const k = [['Pułap', g.length ? nf(Math.round(maxOf(g, top) / 50) * 50) + ' <small>m</small>' : '–', g.length ? 'nad lotniskiem, zwykle ±160 m' : 'za płytka lub za słaba termika'],
      ['Noszenia', g.length ? nf(mean(g, climb), 1) + ' <small>m/s</small>' : '–', g.length ? `średnio w kominach, najlepiej ${nf(maxOf(g, climb), 1)}` : ''],
      ['Dobra termika', g.length ? `${clock(d, g[0].h).slice(0, 2)}–${clock(d, g.at(-1).h).slice(0, 2)}` : '–', g.length ? 'godziny z modelu' : ''],
      ['Cumulusy', pct(cu), cu >= .3 ? `największa szansa ok. ${clock(d, best.h)}` : 'raczej bezchmurnie albo inne chmury'],
      ['Podstawa chmur', cu >= .3 ? nf(Math.round(mean(m, h => h.base) / 50) * 50) + ' <small>m</small>' : '–', cu >= .3 ? 'około południa' : 'bez cumulusów'],
      ['Wiatr w południe', nf(noon.wind[0]) + ' <small>km/h</small>', `z ${side(noon.wind[1])}, porywy ${nf(noon.wind[2])}, na ok. 1000 m ${nf(noon.aloft[0])}`]];
    if (rain >= .1) k.push(['Deszcz', nf(rain, 1) + ' <small>mm</small>', 'razem w ciągu dnia']);
    $('#fkpi').innerHTML = k.map(([a, b, c]) => `<div><dt>${a}</dt><dd>${b}</dd><small>${c}</small></div>`).join('');
  }
  function table() {
    const d = D.days[sel];
    $('#ftab').innerHTML = '<thead><tr><th>Godzina</th><th>Pułap</th><th>Noszenia</th><th>Cumulusy</th><th>Podstawa</th><th>Chmury nis./śr./wys.</th><th>Wiatr</th><th>Deszcz</th></tr></thead>' + d.hours.map(h => `<tr class="${h.climb == null ? 'weak' : ''}"><td>${clock(d, h.h)}</td><td>${h.top == null ? '–' : nf(Math.round(top(h) / 10) * 10) + ' m'}</td><td>${h.climb == null ? '–' : nf(climb(h), 1) + ' m/s'}</td><td>${pct(h.cu)}</td><td>${h.cu >= .15 ? nf(Math.round(h.base / 10) * 10) + ' m' : '–'}</td><td>${[h.low, h.mid, h.high].map(v => nf(v)).join('/')}%</td><td>${nf(h.wind[0])} km/h</td><td>${h.rain ? nf(h.rain, 1) + ' mm' : '–'}</td></tr>`).join('');
  }
  const flown = () => flights.filter(f => f.h.date === D.days[sel].date);
  function draw() {
    const el = $('#fc'), W = el.clientWidth; if (!D || !D.days.length || !W) return;
    const d = D.days[sel], H = 400, l = 46, r = 8, t = 24, bar = 74, b = 62, pb = H - b - bar, n = d.hours.length, h0 = d.hours[0].h, cw = (W - l - r) / n, F = flown();
    const hi = Math.max(1000, ...d.hours.map(h => h.top == null ? 0 : top(h) + 160), ...d.hours.filter(h => h.cu >= .25).map(h => h.base), ...F.map(f => f.maxH)), step = hi > 1600 ? 500 : 250, ym = Math.ceil(hi / step) * step;
    // wartości są na pełną godzinę, więc kolumna godziny jest wyśrodkowana na niej
    const x = h => l + (h - h0 + .5) * cw, xc = h => x(h.h), y = m => pb - Math.max(0, Math.min(ym, m)) / ym * (pb - t), few = cw < 34;
    G = { l, cw, n, t, H, b };
    let s = ''; for (let m = 0; m <= ym; m += step) s += `<path d="M${l} ${y(m)}H${W - r}" stroke="var(--line)"/><text x="${l - 6}" y="${y(m) + 4}" text-anchor="end">${nf(m)}</text>`;
    s += `<text x="${l}" y="12">Metry nad lotniskiem</text>`;
    // pułap rysowany w ciągłych odcinkach godzin z termiką
    const runs = []; d.hours.forEach((h, i) => { if (h.top == null) return; if (i && d.hours[i - 1].top != null) runs.at(-1).push(h); else runs.push([h]); });
    for (const q of runs) { const pts = [[x(q[0].h - .5), top(q[0])], ...q.map(h => [xc(h), top(h)]), [x(q.at(-1).h + .5), top(q.at(-1))]], ln = o => pts.map(([a, m], i) => (i ? 'L' : 'M') + a.toFixed(1) + ' ' + y(m + o).toFixed(1)).join(''), back = pts.slice().reverse().map(([a, m]) => `L${a.toFixed(1)} ${y(m - 160).toFixed(1)}`).join('');
      s += `<path d="${ln(0)}L${pts.at(-1)[0]} ${y(0)}L${pts[0][0]} ${y(0)}Z" fill="var(--fill)" opacity=".7"/><path d="${ln(160)}${back}Z" fill="var(--ink)" opacity=".1"/><path d="${ln(0)}" fill="none" stroke="var(--ink)" stroke-width="2"/>`; }
    s += d.hours.filter(h => h.cu >= .25).map(h => { const w = cw * .92 * h.cu; return `<rect x="${xc(h) - w / 2}" y="${y(h.base) - 9}" width="${w}" height="9" rx="4" fill="var(--soft)" stroke="var(--bg)"/>`; }).join('');
    for (const f of F) s += `<path d="${f.profile.map((p, i) => (i ? 'L' : 'M') + x(p[0] / 3600).toFixed(1) + ' ' + y(p[1]).toFixed(1)).join('')}" fill="none" stroke="var(--mag)" stroke-width="2"/>`;
    const y0 = H - b, mc = Math.max(2, ...d.hours.map(h => climb(h) || 0)); s += `<text x="${l}" y="${pb + 16}">Noszenia, m/s</text><path d="M${l} ${y0}H${W - r}" stroke="var(--line)"/>`;
    d.hours.forEach((h, i) => { const c = climb(h); if (c != null) { const k = c / mc * (bar - 36); s += `<rect x="${xc(h) - Math.min(24, cw * .7) / 2}" y="${y0 - k}" width="${Math.min(24, cw * .7)}" height="${Math.max(1, k)}" rx="2" fill="var(--fill)"/>`; if (!few || i % 2 === 0) s += `<text x="${xc(h)}" y="${y0 - k - 4}" text-anchor="middle" style="fill:var(--ink)">${nf(c, 1)}</text>`; }
      if (!few || i % 2 === 0) s += `<text x="${xc(h)}" y="${y0 + 18}" text-anchor="middle">${clock(d, h.h).slice(0, 2)}</text><g transform="translate(${xc(h)} ${y0 + 32}) rotate(${h.wind[1]})"><path d="M0 -6V6M-3 2L0 6L3 2" fill="none" stroke="var(--soft)" stroke-width="1.5"/></g><text x="${xc(h)}" y="${y0 + 54}" text-anchor="middle">${nf(h.wind[0])}</text>`; });
    s += `<text x="0" y="${y0 + 54}">km/h</text><rect id="fm" y="${t}" height="${y0 - t}" width="${cw}" fill="var(--mag)" opacity=".13" x="-999"/>`;
    el.innerHTML = s; const g = good(d);
    el.setAttribute('aria-label', g.length ? `Wykres dnia: pułap od ${nf(Math.min(...g.map(top)))} do ${nf(maxOf(g, top))} m, noszenia do ${nf(maxOf(g, climb), 1)} m/s. Wszystkie wartości są w tabeli poniżej.` : 'Wykres dnia bez dobrej termiki. Wartości są w tabeli poniżej.');
    $('#fkey').innerHTML = `<span><i style="background:var(--fill);border-top:2px solid var(--ink)"></i>Pułap i typowa pomyłka</span><span><i style="background:var(--soft);border-radius:5px"></i>Podstawa cumulusów, im szersza, tym większa szansa</span>${F.length ? `<span><i style="background:var(--mag);height:3px;vertical-align:middle"></i>Twój lot (${esc([...new Set(F.map(wingName))].join(', '))})</span>` : ''}`;
    const p = d.hours.findIndex(h => h.h === 12); read(p < 0 ? 0 : p);
  }
  function read(i) {
    const d = D.days[sel], h = d.hours[i]; if (!h || !G) return; $('#fm')?.setAttribute('x', G.l + i * G.cw);
    $('#fr').textContent = `${clock(d, h.h)}: ${h.climb == null ? 'bez termiki' : `pułap ok. ${nf(Math.round(top(h) / 50) * 50)} m, noszenia ok. ${nf(climb(h), 1)} m/s`}. Szansa na cumulusy ${pct(h.cu)}${h.cu >= .15 ? `, podstawa ok. ${nf(Math.round(h.base / 50) * 50)} m` : ''}${h.cu >= .5 && h.spread >= .29 ? `, możliwe rozlewanie (${pct(h.spread)})` : ''}. Temperatura ${nf(h.t)}°C, wiatr ${nf(h.wind[0])} km/h z ${side(h.wind[1])}, w porywach ${nf(h.wind[2])}.`;
  }
  function render() { const ok = D.days.length > 0; $('#fbody').hidden = !ok; if (!ok) { $('#fdays').hidden = true; $('#fch').textContent = 'Brak prognozy dla tego dnia'; $('#fcs').textContent = 'Model nie ma kompletnych danych. Wybierz inny dzień.'; return; } sel = Math.min(sel, D.days.length - 1); days(); head(); table(); draw(); }
  async function get() {
    const my = ++req, v = $('#fpast').value; $('#fcs').textContent = 'Pobieram prognozę…';
    try { const d = await api('/api/forecast' + (v ? '?day=' + v : '')); if (my !== req) return; D = { ...d, past: !!v }; sel = 0; render(); }
    catch (e) { if (my === req) { D = null; $('#fbody').hidden = $('#fdays').hidden = true; $('#fch').textContent = 'Nie udało się pobrać prognozy'; $('#fcs').textContent = e.message; } }
  }
  const pick = e => { if (!G || !D) return; const i = Math.floor((e.clientX - $('#fc').getBoundingClientRect().left - G.l) / G.cw); if (i >= 0 && i < G.n) read(i); };
  $('#fc').addEventListener('pointermove', pick); $('#fc').addEventListener('pointerdown', pick);
  $('#fdays').onclick = e => { const b = e.target.closest('button'); if (b) { sel = +b.dataset.i; render(); $(`#fdays [data-i="${sel}"]`)?.focus(); } };
  $('#fpilot').value = (() => { try { return localStorage.getItem('pilot') === 'zawodnik' ? 'zawodnik' : 'klub'; } catch { return 'klub'; } })();
  $('#fpilot').onchange = e => { try { localStorage.setItem('pilot', e.target.value); } catch {} if (D) render(); };
  $('#fpast').onchange = get;
  async function show(mine) {
    flights = mine.filter(f => Math.hypot((f.la - 51.7) * 111.2, (f.lo - 17.85) * 69) < EPOM_KM); const today = new Date().toISOString().slice(0, 10), v = $('#fpast').value, L = [...new Set(flights.map(f => f.h.date))].filter(x => x >= '2024-01-01' && x < today).sort().reverse();
    $('#fpast').innerHTML = '<option value="">Najbliższe dni</option>' + L.map(x => `<option value="${x}">Mój lot ${name({ date: x }, { day: 'numeric', month: 'short', year: 'numeric' })}</option>`).join(''); $('#fpast').value = L.includes(v) ? v : ''; $('#fpast').hidden = !L.length; await get();
  }
  return { show, draw };
} };
