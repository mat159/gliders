// Scena 3D lotu. Jednostka sceny = 1 km; oś X na wschód, Z na południe, Y w górę (z przewyższeniem).
(function () {
  const KM = 111.195, rad = Math.PI / 180;
  const lerp = (a, b, k) => a + (b - a) * k;
  const hex = h => [1, 3, 5].map(i => parseInt(h.slice(i, i + 2), 16) / 255);
  const RAMPS = {
    w: { stops: ['#3d9bff', '#f5f5f0', '#ff5a2e'], lo: -3, hi: 3, unit: 'm/s', name: 'Wznoszenie' },
    a: { stops: ['#8a3f6d', '#e58bb8', '#fff0f7'], unit: 'm nad startem', name: 'Wysokość' },
    v: { stops: ['#8a3f6d', '#e58bb8', '#fff0f7'], lo: 60, hi: 160, unit: 'km/h', name: 'Prędkość' }
  };
  Object.values(RAMPS).forEach(r => { r.rgb = r.stops.map(hex); });
  const ramp = (r, x) => { x = Math.max(0, Math.min(1, x)) * 2; const i = x >= 1 ? 1 : 0; return r.rgb[i].map((c, k) => lerp(c, r.rgb[i + 1][k], x - i)); };

  function create(el) {
    const T = window.THREE, renderer = new T.WebGLRenderer({ antialias: true });
    renderer.setPixelRatio(Math.min(2, devicePixelRatio || 1));
    el.prepend(renderer.domElement);
    const SKY = 0xbfdcee, scene = new T.Scene(); scene.background = new T.Color(SKY); scene.fog = new T.Fog(SKY, 35, 120);
    const cam = new T.PerspectiveCamera(42, 2, .02, 700), ctl = new T.OrbitControls(cam, renderer.domElement);
    ctl.enableDamping = true; ctl.dampingFactor = .12; ctl.maxPolarAngle = 1.54; ctl.minDistance = .4; ctl.maxDistance = 160; ctl.enableZoom = false;
    renderer.domElement.style.touchAction = 'pan-y';
    // kółko myszy przybliża dopiero po kliknięciu w scenę, żeby nie blokować przewijania strony
    el.addEventListener('pointerdown', () => { ctl.enableZoom = true; }); el.addEventListener('pointerleave', () => { ctl.enableZoom = false; });
    scene.add(new T.HemisphereLight(0xffffff, 0x8899aa, .95)); const sun = new T.DirectionalLight(0xffffff, .5); sun.position.set(-3, 5, 2); scene.add(sun);
    const world = new T.Group(); scene.add(world);
    let ex = 2, dirty = true, mode = 'w', S = null, O = null, follow = false, playing = false, fly = null, onFrame = null, geo = null;
    const poke = () => { dirty = true; };
    ctl.addEventListener('change', poke);

    const kx = la => KM * Math.cos(la * rad);
    const ground = (la, lo) => {
      if (!geo) return 0;
      const x = Math.max(0, Math.min(geo.nx - 1.001, (lo - geo.w) / (geo.e - geo.w) * (geo.nx - 1))), y = Math.max(0, Math.min(geo.ny - 1.001, (geo.n - la) / (geo.n - geo.s) * (geo.ny - 1)));
      const i = x | 0, j = y | 0, u = x - i, v = y - j, h = geo.h, n = geo.nx;
      return lerp(lerp(h[j * n + i], h[j * n + i + 1], u), lerp(h[(j + 1) * n + i], h[(j + 1) * n + i + 1], u), v) / 1000;
    };
    const X = lo => (lo - O.lo) * kx(O.la), Z = la => -(la - O.la) * KM;

    // teren ze zdjęciem satelitarnym; bez danych obszaru zostaje siatka
    const regionG = new T.Group(); world.add(regionG);
    function setGeo(g) {
      regionG.traverse(o => { if (o.geometry && !o.isSprite) o.geometry.dispose(); if (o.material) { o.material.map && o.material.map.dispose(); o.material.dispose(); } }); regionG.clear();
      geo = g; regionG.visible = !!g; grid.visible = !g; base.position.y = -.004; if (!g) return;
      O = { la: (g.s + g.n) / 2, lo: (g.w + g.e) / 2 };
      const low = Math.min(...g.h) / 1000, tex = (url, m) => url && new T.TextureLoader().load(url, tx => { tx.anisotropy = renderer.capabilities.getMaxAnisotropy(); m.map = tx; m.color.setRGB(1.6, 1.55, 1.5); m.needsUpdate = true; poke(); });
      const pg = new T.PlaneBufferGeometry((g.e - g.w) * kx(O.la), (g.n - g.s) * KM, g.nx - 1, g.ny - 1), mt = new T.MeshBasicMaterial({ color: 0x55705a });
      pg.rotateX(-Math.PI / 2); g.h.forEach((h, i) => pg.attributes.position.setY(i, h / 1000)); regionG.add(new T.Mesh(pg, mt)); tex(g.sat, mt);
      const F2 = g.wide, mf = new T.MeshBasicMaterial({ color: 0x55705a }), far = new T.Mesh(new T.PlaneBufferGeometry((F2.e - F2.w) * kx(O.la), (F2.n - F2.s) * KM), mf);
      far.rotation.x = -Math.PI / 2; far.position.set(X((F2.w + F2.e) / 2), low - .012, Z((F2.s + F2.n) / 2)); regionG.add(far); tex(g.far, mf); base.position.y = low - .03;
      g.places.concat(g.field ? [{ ...g.field, big: true }] : []).forEach(p => { const s = label(p.n, p.big); s.position.set(X(p.lo), ground(p.la, p.lo) + .02, Z(p.la)); regionG.add(s); });
    }
    const base = new T.Mesh(new T.PlaneBufferGeometry(900, 900), new T.MeshBasicMaterial({ color: 0x4d6a55 })); base.rotation.x = -Math.PI / 2; base.position.y = .06; world.add(base);
    const grid = new T.GridHelper(240, 48, 0x86a08c, 0x6c8973); grid.position.y = .001; world.add(grid);

    const label = (text, big, bg) => {
      const c = document.createElement('canvas'), g = c.getContext('2d'), f = `600 ${big ? 34 : 28}px "Barlow Semi Condensed","Arial Narrow",sans-serif`; g.font = f;
      const w = Math.ceil(g.measureText(text).width) + 28; c.width = w; c.height = 52; g.font = f; g.textBaseline = 'middle'; g.textAlign = 'center';
      if (bg) { g.fillStyle = bg; g.beginPath(); g.moveTo(8, 2); g.lineTo(w - 8, 2); g.quadraticCurveTo(w, 2, w, 10); g.lineTo(w, 42); g.quadraticCurveTo(w, 50, w - 8, 50); g.lineTo(8, 50); g.quadraticCurveTo(0, 50, 0, 42); g.lineTo(0, 10); g.quadraticCurveTo(0, 2, 8, 2); g.fill(); g.fillStyle = '#fff'; }
      else { g.lineWidth = 7; g.strokeStyle = 'rgba(16,28,38,.85)'; g.lineJoin = 'round'; g.strokeText(text, w / 2, 27); g.fillStyle = '#fff'; }
      g.fillText(text, w / 2, 27);
      const s = new T.Sprite(new T.SpriteMaterial({ map: new T.CanvasTexture(c), sizeAttenuation: false, depthTest: false, transparent: true, fog: false }));
      s.userData = { w: w / 52 }; s.center.set(.5, -.15); s.renderOrder = 9; return s;
    };
    const sizeLabels = () => { const k = 27 / el.clientHeight * 2 * Math.tan(cam.fov * rad / 2); scene.traverse(o => { if (o.isSprite) o.scale.set(o.userData.w * k, k / world.scale.y * (o.parent === scene ? world.scale.y : 1), 1); }); };

    // znacznik szybowca, stała wielkość na ekranie
    const glider = new T.Group(), skin = new T.MeshLambertMaterial({ color: 0xffffff, fog: false, emissive: 0x555555, side: T.DoubleSide });
    const poly = p => { const g = new T.BufferGeometry(); g.setAttribute('position', new T.Float32BufferAttribute(p, 3)); g.computeVertexNormals(); return new T.Mesh(g, skin); };
    [1, -1].forEach(s => { glider.add(poly([0, .02, -.17, s * 1.0, .1, -.06, s * 1.0, .1, .03, 0, .02, -.17, s * 1.0, .1, .03, 0, .02, .13])); glider.add(poly([0, .16, .72, s * .2, .16, .76, 0, .16, .84])); });
    const fus = new T.Mesh(new T.CylinderBufferGeometry(.025, .075, 1.15, 10), skin); fus.rotation.x = Math.PI / 2; fus.position.z = .27; glider.add(fus);
    const nose = new T.Mesh(new T.SphereBufferGeometry(.062, 12, 10), skin); nose.scale.set(1, 1, 3); nose.position.z = -.3; glider.add(nose);
    glider.add(poly([0, 0, .7, 0, .17, .8, 0, 0, .84])); glider.rotation.order = 'YXZ'; scene.add(glider);
    const drop = new T.Line(new T.BufferGeometry().setAttribute('position', new T.Float32BufferAttribute([0, 0, 0, 0, 1, 0], 3)), new T.LineBasicMaterial({ color: 0xffffff, transparent: true, opacity: .75 })); scene.add(drop);

    const G = new T.Group(); world.add(G); const res = new T.Vector2(1, 1); let fat = [], curtain, route, trackLine;
    const line = (pos, opt, col) => { const g = new T.LineGeometry(); g.setPositions(pos); if (col) g.setColors(col); const m = new T.LineMaterial({ linewidth: 3, ...opt, vertexColors: !!col }); m.resolution.copy(res); fat.push(m); const l = new T.Line2(g, m); l.computeLineDistances(); return l; };

    function colors() {
      const r = RAMPS[mode], lo = mode === 'a' ? 0 : r.lo, hi = mode === 'a' ? S.f.maxH : r.hi, ix = { a: 3, w: 4, v: 5 }[mode], out = [];
      S.t.forEach(p => out.push(...ramp(r, ((mode === 'a' ? p[3] - S.f.start : p[ix]) - lo) / (hi - lo)))); return { out, lo, hi, r };
    }
    function setFlight(f, g, keep) {
      size();
      const st = f.track[0], was = O; O = { la: st[1], lo: st[2] }; setGeo(g);
      G.traverse(o => { o.geometry && o.geometry.dispose(); o.material && o.material.dispose(); }); G.clear(); fat = [];
      const g0 = ground(st[1], st[2]); S = { f, t: f.track };
      S.p = f.track.map(p => { const gr = ground(p[1], p[2]); return [X(p[2]), Math.max(gr + .003, g0 + (p[3] - f.start) / 1000), Z(p[1]), gr + .004]; });
      const top = [], sh = [], cur = []; S.p.forEach((q, i) => { top.push(q[0], q[1], q[2]); sh.push(q[0], q[3] + .006, q[2]); if (i) { const a = S.p[i - 1]; cur.push(a[0], a[1], a[2], a[0], a[3], a[2], q[0], q[1], q[2], q[0], q[1], q[2], a[0], a[3], a[2], q[0], q[3], q[2]); } });
      G.add(line(sh, { color: 0x0d1a22, linewidth: 1.6, transparent: true, opacity: .55 }));
      const cg = new T.BufferGeometry(); cg.setAttribute('position', new T.Float32BufferAttribute(cur, 3));
      const seen = curtain ? curtain.visible : true, rs = route ? route.visible : false;
      curtain = new T.Mesh(cg, new T.MeshBasicMaterial({ color: 0xffffff, transparent: true, opacity: .05, side: T.DoubleSide, depthWrite: false })); curtain.visible = seen; G.add(curtain);
      trackLine = line(top, { linewidth: 3.2 }, colors().out); G.add(trackLine);
      route = new T.Group(); route.visible = rs; const rp = f.xc.p.map(p => { const q = S.p[near(p[2])]; return q; }), flat = []; rp.forEach(q => flat.push(q[0], q[1], q[2]));
      if (flat.length > 3) route.add(line(flat, { color: 0xff2f92, linewidth: 4 }));
      rp.forEach((q, i) => { const s = label(i === 0 ? 'Start trasy' : i === rp.length - 1 ? 'Meta' : 'PZ ' + i, false, '#c2125f'); s.position.set(q[0], q[1], q[2]); route.add(s); });
      G.add(route); const r = S.p[near(f.rel)], ls = label('Wyczepienie', false, '#17252f'); ls.position.set(r[0], r[1], r[2]); G.add(ls);
      const xs = S.p.map(q => q[0]), zs = S.p.map(q => q[2]); S.c = [(Math.min(...xs) + Math.max(...xs)) / 2, (Math.min(...zs) + Math.max(...zs)) / 2]; S.r = Math.max(3, Math.hypot(Math.max(...xs) - Math.min(...xs), Math.max(...zs) - Math.min(...zs)) / 2);
      if (keep && was) { const dx = X(was.lo), dz = Z(was.la), dy = g0 * ex; [cam.position, ctl.target].forEach(v => v.set(v.x + dx, v.y + dy, v.z + dz)); S.now = null; at(keep); } else { follow = false; S.now = null; at(f.t0); view('3d', true); }
      sizeLabels(); poke();
    }
    function near(t) { const a = S.t; let l = 0, h = a.length - 1; while (l < h) { const m = (l + h) >> 1; if (a[m][0] < t) l = m + 1; else h = m; } return l; }
    function move(pos, tgt, now) { if (now || matchMedia('(prefers-reduced-motion:reduce)').matches) { cam.position.set(...pos); ctl.target.set(...tgt); fly = null; } else fly = { k: 0, p0: cam.position.clone(), t0: ctl.target.clone(), p1: new T.Vector3(...pos), t1: new T.Vector3(...tgt) }; poke(); }
    // najmniejsza odległość, z której cały ślad mieści się w kadrze także na wąskim ekranie
    function fit(cx, y, cz) {
      const c = cam.clone(), v = new T.Vector3(); let d = S.r * .8;
      for (let i = 0; i < 60; i++, d *= 1.05) { c.position.set(cx - d * .5, y + d * .5, cz + d * .95); c.lookAt(cx, y, cz); c.updateMatrixWorld(); if (S.p.every(q => { v.set(q[0], q[1] * ex, q[2]).project(c); return v.z < 1 && Math.abs(v.x) < .92 && v.y < .72 && v.y > -.8; })) break; }
      return d;
    }
    function view(v, now) {
      follow = v === 'follow'; const y = (S.p[0][3] + .4) * ex, [cx, cz] = S.c, wide = Math.max(1, 1.5 / cam.aspect);
      if (v === 'top') move([cx, S.r * 2.75 * wide + (S.f.maxH / 1000 + S.p[0][3]) * ex, cz + .01], [cx, 0, cz], now);
      if (v === '3d') { const d = fit(cx, y, cz); move([cx - d * .5, y + d * .5, cz + d * .95], [cx, y, cz], now); }
      if (follow) { const q = pos3(); move([q[0] - 1.2, q[1] + .7, q[2] + 1.7], q, now); }
    }
    let ct = 0; const pos3 = () => { const q = S.now; return [q[0], q[1] * ex, q[2]]; };
    function at(t) {
      ct = t; const i = Math.max(1, near(t)), a = S.t[i - 1], b = S.t[i], k = Math.max(0, Math.min(1, (t - a[0]) / (b[0] - a[0] || 1))), A = S.p[i - 1], B = S.p[i];
      const old = S.now; S.now = [0, 1, 2, 3].map(j => lerp(A[j], B[j], k));
      const f = S.p[Math.min(S.p.length - 1, i + 1)], h = Math.atan2(-(f[0] - A[0]), -(f[2] - A[2])), g = S.p[Math.max(0, i - 3)], h0 = Math.atan2(-(A[0] - g[0]), -(A[2] - g[2]));
      let turn = h - h0; turn = Math.atan2(Math.sin(turn), Math.cos(turn)); glider.rotation.set(0, h, Math.max(-.7, Math.min(.7, turn * .75)));
      if (follow && old) { const dx = S.now[0] - old[0], dy = (S.now[1] - old[1]) * ex, dz = S.now[2] - old[2]; if (fly) { fly.p1.add({ x: dx, y: dy, z: dz }); fly.t1.add({ x: dx, y: dy, z: dz }); } else { cam.position.add({ x: dx, y: dy, z: dz }); ctl.target.add({ x: dx, y: dy, z: dz }); } }
      poke();
    }
    function size() { const w = el.clientWidth, h = el.clientHeight; if (!w || !h) return; renderer.setSize(w, h); res.set(w, h); fat.forEach(m => m.resolution.copy(res)); cam.aspect = w / h; cam.updateProjectionMatrix(); sizeLabels(); poke(); }
    const stageRO = new ResizeObserver(size); stageRO.observe(el);
    const stat = { ms: 0, n: 0, tri: 0 };
    let prev = 0; (function loop(now) {
      requestAnimationFrame(loop); const dt = Math.min(.1, (now - prev) / 1000 || 0); prev = now; if (!S || !el.clientWidth) return;
      if (onFrame) onFrame(dt);
      if (fly) { fly.k = Math.min(1, fly.k + dt / .9); const e = 1 - (1 - fly.k) ** 3; cam.position.lerpVectors(fly.p0, fly.p1, e); ctl.target.lerpVectors(fly.t0, fly.t1, e); if (fly.k >= 1) fly = null; dirty = true; }
      ctl.update(); if (!dirty) return; dirty = false;
      const q = pos3(), s = cam.position.distanceTo(new T.Vector3(...q)) * .06; glider.position.set(...q); glider.scale.setScalar(s);
      drop.position.set(q[0], S.now[3] * ex, q[2]); drop.scale.set(1, Math.max(.001, q[1] - S.now[3] * ex), 1);
      const t0 = performance.now(); renderer.render(scene, cam); stat.ms += performance.now() - t0; stat.n++; stat.tri = renderer.info.render.triangles;
    })(0);
    world.scale.y = ex;
    return { setFlight, view, at, stat, RAMPS, get time() { return ct; }, onFrame(f) { onFrame = f; },
      color(m) { mode = m; const c = colors(); trackLine.geometry.setColors(c.out); poke(); return c; }, legend: () => colors(),
      curtain(b) { curtain.visible = b; poke(); }, route(b) { route.visible = b; poke(); },
      zoom(k) { const d = cam.position.clone().sub(ctl.target).multiplyScalar(k); move(ctl.target.clone().add(d).toArray(), ctl.target.toArray()); },
      exag(v) { const r = v / ex; ex = v; world.scale.y = v; ctl.target.y *= r; cam.position.y = Math.max(cam.position.y, .2); sizeLabels(); poke(); },
      focus(k) { const i = near((k.t0 + k.t1) / 2), q = S.p[i], y = q[1] * ex; follow = false; const h = Math.max(1.6, (k.a1 - k.a0) / 1000 * ex * 1.7); move([q[0] - h * .5, y + h * .55, q[2] + h * 1.15], [q[0], y, q[2]]); } };
  }
  window.Scena = { create };
})();
