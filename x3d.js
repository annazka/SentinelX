// The 3D X on the Overview. Each arm is one service; armGap(id) in app.js says how far it has broken away.
// While an incident is handled it falls apart into cubes that form the shape shapeNow() in app.js asks for.
// Classic script on purpose: it also works when index.html is opened straight from disk.
(async () => {
  const canvas = document.getElementById('x3d');
  let THREE, renderer;
  try {
    THREE = await import('https://cdn.jsdelivr.net/npm/three@0.170.0/build/three.module.min.js');
    renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true });
  } catch { return; } // offline or no WebGL: the flat X stays

  const still = matchMedia('(prefers-reduced-motion: reduce)').matches;
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
  renderer.toneMapping = THREE.NeutralToneMapping;
  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(30, 1, 0.1, 80);

  // A dark studio with strip lights: this is what the metal reflects.
  const studio = new THREE.Scene();
  studio.background = new THREE.Color('#0b0b0e');
  for (const [x, y, z, w, h, power] of [[-5, 3, 4, 1.2, 9, 9], [5, 5, 2, 7, 0.8, 12], [0, -6, 3, 9, 0.6, 3], [6, -1, -4, 1, 8, 7], [-2, 1, 8, 5, 0.35, 4], [1, 7, -3, 6, 2, 5], [-7, -3, 1, 1.4, 7, 7], [3, -4, 7, 8, 1.2, 2.6], [-4, 1, 9, 7, 9, 0.55]]) {
    const strip = new THREE.Mesh(new THREE.PlaneGeometry(w, h), new THREE.MeshBasicMaterial({ color: new THREE.Color(power, power, power), side: THREE.DoubleSide }));
    strip.position.set(x, y, z);
    strip.lookAt(0, 0, 0);
    studio.add(strip);
  }
  scene.environment = new THREE.PMREMGenerator(renderer).fromScene(studio, 0.015).texture;
  const key = new THREE.DirectionalLight('#fff', 1.6); key.position.set(-3, 5, 7);
  const rim = new THREE.DirectionalLight('#fff', 3); rim.position.set(5, -4, 2);
  scene.add(key, rim);

  const X = new THREE.Group();
  scene.add(X);
  const SCALE = 1 / 40, DEPTH = 1.25;
  const COLD = new THREE.Color('#85858e'), HOT = new THREE.Color('#f0081c'), UP = new THREE.Vector3(0, 1, 0);
  const metal = () => new THREE.MeshPhysicalMaterial({ color: COLD, metalness: 1, roughness: 0.26, clearcoat: 0.6, clearcoatRoughness: 0.08, emissive: '#c40010', emissiveIntensity: 0 });
  const solid = (points, material) => {
    const shape = new THREE.Shape(points.map(([x, y]) => new THREE.Vector2((x - 128) * SCALE, (128 - y) * SCALE)));
    const g = new THREE.ExtrudeGeometry(shape, { depth: DEPTH, bevelEnabled: true, bevelSize: 0.09, bevelThickness: 0.09, bevelOffset: -0.09, bevelSegments: 6 });
    g.translate(0, 0, -DEPTH / 2);
    return new THREE.Mesh(g, material);
  };

  // Web and Database share one beam. It is drawn whole until one of them breaks.
  const beam = solid(MARK.beam, metal());
  X.add(beam);
  const arms = Object.entries(MARK.arms).map(([id, a]) => {
    const material = metal();
    const mesh = solid(a.points, material);
    const out = new THREE.Vector3(...a.out, 0), along = new THREE.Vector3(a.out[1], -a.out[0], 0);
    const cut = new THREE.Vector3((a.cut[0] - 128) * SCALE, (128 - a.cut[1]) * SCALE, 0);
    const wire = new THREE.MeshBasicMaterial({ color: '#ff3a46', transparent: true });
    const wires = [[-0.12, 0.35], [-0.05, -0.3], [0.03, 0.08], [0.11, 0.42]].map(([offset, z]) => {
      const w = new THREE.Mesh(new THREE.CylinderGeometry(0.014, 0.014, 1, 8), wire);
      w.quaternion.setFromUnitVectors(UP, out);
      w.userData = { offset, z };
      return w;
    });
    const shards = Array.from({ length: 14 }, (_, i) => new THREE.Mesh(new THREE.TetrahedronGeometry(0.05 + (i % 4) * 0.022), material));
    const glow = new THREE.PointLight('#ff1c2c', 0, 7);
    X.add(mesh, glow, ...wires, ...shards);
    return { id, mesh, material, out, along, cut, wire, wires, shards, glow, gap: armGap(id) };
  });

  // ---- Shapes made of cubes, sampled from small drawings on the same 256 grid as the logo.
  const CELL = 6.5, LAYERS = 5;
  const WHITE = '#fff', RED = '#f00', LID = '#00f'; // LID: metal that drops into place (the padlock's shackle)
  function sample(paint) {
    const c = Object.assign(document.createElement('canvas'), { width: 256, height: 256 }).getContext('2d', { willReadFrequently: true });
    c.lineCap = 'round';
    paint(c);
    const px = c.getImageData(0, 0, 256, 256).data, cells = [];
    for (let x = 16; x < 244; x += CELL) for (let y = 16; y < 244; y += CELL) {
      const i = (Math.round(y) * 256 + Math.round(x)) * 4;
      if (px[i + 3] > 128) cells.push({ x: (x - 128) * SCALE, y: (128 - y) * SCALE, red: px[i] > 128 && px[i + 2] < 128, lid: px[i] < 128 });
    }
    return cells;
  }
  const disc = (c, x, y, r, color) => { c.fillStyle = color; c.beginPath(); c.arc(x, y, r, 0, 7); c.fill(); };
  const erase = (c, paint) => { c.globalCompositeOperation = 'destination-out'; paint(); c.globalCompositeOperation = 'source-over'; };
  const SHAPES = {
    search: sample((c) => {
      c.strokeStyle = WHITE;
      c.lineWidth = 36; c.beginPath(); c.moveTo(160, 156); c.lineTo(212, 208); c.stroke();
      c.lineWidth = 25; c.beginPath(); c.arc(106, 102, 62, 0, 7); c.stroke();
      disc(c, 106, 102, 21, RED);
    }),
    lock: sample((c) => {
      c.lineCap = 'butt'; c.strokeStyle = LID; c.lineWidth = 25;
      c.beginPath(); c.moveTo(82, 124); c.lineTo(82, 82); c.arc(128, 82, 46, Math.PI, 0); c.lineTo(174, 124); c.stroke();
      c.fillStyle = RED; c.beginPath(); c.roundRect(50, 112, 156, 116, 14); c.fill();
      erase(c, () => { disc(c, 128, 158, 15, WHITE); c.fillRect(120, 158, 16, 40); });
    }),
    gear: sample((c) => {
      c.translate(128, 128);
      disc(c, 0, 0, 70, WHITE);
      for (let k = 0; k < 8; k++) { c.rotate(Math.PI / 4); c.fillRect(-17, -102, 34, 50); }
      erase(c, () => disc(c, 0, 0, 40, WHITE));
      disc(c, 0, 0, 20, RED);
    }),
    ask: sample((c) => {
      c.strokeStyle = WHITE; c.lineWidth = 34;
      c.beginPath(); c.arc(128, 82, 46, Math.PI, Math.PI * 2.3); c.quadraticCurveTo(128, 134, 128, 160); c.stroke();
      disc(c, 128, 211, 20, RED);
    }),
  };
  SHAPES.x = Object.entries(MARK.arms).flatMap(([arm, a]) => sample((c) => {
    c.fillStyle = WHITE; c.beginPath(); a.points.forEach((p) => c.lineTo(...p)); c.fill();
  }).map((cell) => ({ ...cell, arm, order: Math.random() })));
  Object.values(SHAPES).forEach((cells) => cells.sort((a, b) => a.x - b.x || a.y - b.y));

  const COUNT = Math.max(...Object.values(SHAPES).map((s) => s.length)) * LAYERS;
  const size3 = CELL * SCALE * 0.93;
  const cubes = new THREE.InstancedMesh(new THREE.BoxGeometry(size3, size3, 0.23),
    new THREE.MeshPhysicalMaterial({ metalness: 0.6, roughness: 0.3, clearcoat: 0.6, clearcoatRoughness: 0.1 }), COUNT);
  cubes.frustumCulled = false;
  cubes.visible = false;
  X.add(cubes);
  const PALE = new THREE.Color('#a4a4ad');
  const bits = Array.from({ length: COUNT }, () => ({ from: [0, 0, 0, 0, 0], now: [0, 0, 0, 0, 0], delay: Math.random() * 0.3, side: Math.random() * 2 - 1, spin: Math.random() * 6 - 3 }));
  const dummy = new THREE.Object3D(), tint = new THREE.Color(), to = [0, 0, 0, 0, 0]; // x, y, z, scale, redness
  let shape = 'solid', phase = '', shapeAt = 0, phaseAt = 0;

  // Where cube i belongs in the current shape.
  function target(i, name, t) {
    const cells = SHAPES[name], n = Math.floor(i / LAYERS), cell = cells[n % cells.length];
    let { x, y } = cell, z = (i % LAYERS - (LAYERS - 1) / 2) * 0.25, red = cell.red ? 1 : 0;
    const age = t - shapeAt;
    if (name === 'x') {
      const inc = state.last, arm = MARK.arms[cell.arm];
      let out = armGap(cell.arm) * 0.92;
      if (inc && !stuck(inc) && inc.scenario.service === cell.arm) {
        const checking = inc.status === 'verifying';
        const proven = inc.status === 'resolved' ? 1 : inc.passed / inc.scenario.checks.length;
        out = !checking && inc.status !== 'resolved' ? out : cell.order < proven ? 0 : 0.75 + cell.order * 0.5;
        if (out && checking) { x += Math.sin(t * 1.3 + i) * 0.09; y += Math.cos(t * 1.1 + i * 2) * 0.09; z += Math.sin(t + i * 3) * 0.2; }
      }
      x += arm.out[0] * out; y += arm.out[1] * out; red = out ? 1 : 0;
    } else if (name === 'gear') {
      const a = -age * 1.1, c = Math.cos(a), s = Math.sin(a);
      [x, y] = [x * c - y * s, x * s + y * c];
    } else if (name === 'search') {
      x += Math.cos(age * 2.2) * 0.35; y += Math.sin(age * 2.2) * 0.35;
    } else if (name === 'lock' && cell.lid) {
      const fall = Math.min(1, Math.max(0, (age - 1.05) / 0.16)); // open, then snaps shut
      y += 0.75 * (1 - fall * fall);
    }
    to[0] = x; to[1] = y; to[2] = z; to[3] = n < cells.length ? 1 : 0; to[4] = red;
  }

  // Returns true once every cube has arrived.
  function moveCubes(name, t) {
    const age = t - phaseAt;
    for (let i = 0; i < COUNT; i++) {
      const b = bits[i], p = still ? 1 : Math.min(1, Math.max(0, (age - b.delay) / 0.65));
      const e = p < 0.5 ? 4 * p ** 3 : 1 - (2 - 2 * p) ** 3 / 2;
      target(i, name, t);
      const far = Math.min(1, Math.hypot(to[0] - b.from[0], to[1] - b.from[1])), arc = Math.sin(p * Math.PI) * far;
      for (let k = 0; k < 5; k++) b.now[k] = b.from[k] + (to[k] - b.from[k]) * e;
      dummy.position.set(b.now[0] * (1 + arc * 0.22), b.now[1] * (1 + arc * 0.22), b.now[2] + arc * b.side * 1.6);
      dummy.rotation.set(arc * b.spin, arc * b.spin, 0);
      dummy.scale.setScalar(Math.max(b.now[3], 0.0001));
      dummy.updateMatrix();
      cubes.setMatrixAt(i, dummy.matrix);
      cubes.setColorAt(i, tint.lerpColors(PALE, HOT, b.now[4]));
    }
    cubes.instanceMatrix.needsUpdate = true;
    cubes.instanceColor.needsUpdate = true;
    return still || age > 1;
  }

  let last = 0, pulse = 0, px = 0, py = 0, mx = 0, my = 0;
  addEventListener('pointermove', (e) => { px = e.clientX / innerWidth - 0.5; py = e.clientY / innerHeight - 0.5; });

  function draw(t) {
    const dt = Math.min(Math.max(t - last, 0), 0.05);
    last = t;
    mx += (px - mx) * 0.06; my += (py - my) * 0.06;
    pulse *= Math.exp(-dt * 2.2);
    scene.environmentIntensity = 1.35 + pulse * 2.5;
    X.rotation.set(0.14 + my * 0.3, -0.42 + Math.sin(t * 0.4) * 0.16 + mx * 0.6, 0);
    X.scale.setScalar(1 + pulse * 0.035);

    const wanted = shapeNow(), next = `${wanted}${state.last?.passed ?? ''}`;
    if (wanted !== 'solid' && !cubes.visible) { // the solid X falls apart where it stands
      shapeAt = t;
      bits.forEach((b, i) => { target(i, 'x', t); b.now = [...to]; });
      cubes.visible = true;
    }
    if (cubes.visible) {
      if (wanted !== shape) { shape = wanted; shapeAt = t; }
      if (next !== phase) { phase = next; phaseAt = t; bits.forEach((b) => { b.from = [...b.now]; }); }
      if (moveCubes(wanted === 'solid' ? 'x' : wanted, t) && wanted === 'solid') {
        cubes.visible = false;
        arms.forEach((a) => { a.gap = armGap(a.id); });
        if (!still) pulse = 1;
      }
    }
    if (cubes.visible) {
      beam.visible = false;
      for (const a of arms) [a.mesh, ...a.wires, ...a.shards].forEach((m) => { m.visible = false; });
      arms.forEach((a) => { a.glow.intensity = 0; });
      renderer.render(scene, camera);
      return;
    }
    shape = 'solid';
    phase = next;
    for (const a of arms) {
      const goal = armGap(a.id);
      a.mesh.visible = true;
      a.gap = still ? goal : a.gap + (goal - a.gap) * (1 - Math.exp(-dt * 5));
      if (a.gap < 0.002) a.gap = 0;
      const g = a.gap, heat = Math.min(1, g * 2.2), d = g * (0.92 + Math.sin(t * 1.1) * 0.06), open = g > 0;
      a.mesh.position.copy(a.out).multiplyScalar(d);
      a.mesh.position.z = g * Math.sin(t * 0.8) * 0.1;
      a.mesh.rotation.z = -g * 0.05;
      a.material.color.lerpColors(COLD, HOT, heat);
      a.material.metalness = 1 - 0.85 * heat;
      a.material.emissiveIntensity = 0.3 * heat;
      a.wire.opacity = heat;
      a.glow.intensity = 26 * heat;
      a.glow.position.copy(a.cut).addScaledVector(a.out, d * 0.5).setZ(1);
      for (const w of a.wires) {
        w.visible = open;
        w.scale.y = d + 0.45;
        w.position.copy(a.cut).addScaledVector(a.along, w.userData.offset).addScaledVector(a.out, d * 0.5).setZ(w.userData.z);
      }
      a.shards.forEach((s, i) => {
        const p = (t * 0.1 + i * 0.071) % 1;
        s.visible = open;
        s.position.copy(a.cut).addScaledVector(a.out, p * d).addScaledVector(a.along, Math.sin(i * 2.4) * 0.55).setZ(Math.cos(i * 1.7) * 0.7);
        s.rotation.set(t * 0.6 + i, t * 0.4 + i * 2, 0);
        s.scale.setScalar(heat * Math.sin(p * Math.PI) + 0.001);
      });
    }
    const split = arms.some((a) => MARK.arms[a.id].inBeam && a.gap > 0);
    beam.visible = !split;
    arms.forEach((a) => { if (MARK.arms[a.id].inBeam) a.mesh.visible = split; });
    renderer.render(scene, camera);
  }

  function fit() {
    const w = canvas.clientWidth, h = canvas.clientHeight;
    if (!w || !h) return; // hidden view
    renderer.setSize(w, h, false);
    camera.aspect = w / h;
    camera.position.z = Math.max(6.3, 6.6 / camera.aspect) / 2 / Math.tan(Math.PI / 12) + 1.9;
    camera.updateProjectionMatrix();
    if (still) draw(0);
  }
  new ResizeObserver(fit).observe(canvas);
  fit();
  draw(0);
  document.getElementById('stage').classList.add('live');
  if (still) window.drawX = () => draw(0);
  else renderer.setAnimationLoop((ms) => { if (canvas.clientWidth) draw(ms / 1000); });
})();
