"use client";

import { useEffect, useRef } from "react";

// The logo as a solid object, drawn with the log lines the agent reads. One arm per service.
// Points use the logo's 256 grid. `out` is the direction an arm breaks away in, y up.
const ARMS = {
  web: { points: [[24, 32], [96, 32], [174.3, 142.6], [157.1, 154.9]], out: [-0.578, 0.816], side: -1 },
  auth: { points: [[232, 32], [173, 115.3], [160.6, 97.9]], out: [0.808, 0.589], side: 1 },
  payments: { points: [[24, 224], [96, 224], [141, 160.4], [117, 138.2]], out: [-0.678, -0.735], side: -1 },
  db: { points: [[174.3, 142.6], [232, 224], [157.1, 154.9]], out: [0.578, -0.816], side: 1 },
};
const IDS = Object.keys(ARMS);
const HEALTHY = "Health check auth passed with HTTP 200; latency 112ms Health check database passed with HTTP 200; latency 35ms Health check external_api passed with HTTP 200; latency 210ms ".replaceAll(" ", ".");
const BROKEN = "FATAL heap out of memory Health check auth returned HTTP 503 timeout acquiring connection upstream timeout 5000ms ".replaceAll(" ", ".");
const DEPTH = 0.27, STEP = 0.021, LEVELS = 10, FIRST = 32, GLYPHS = 95;

function inside(points, x, y) {
  let hit = false;
  for (let i = 0, j = points.length - 1; i < points.length; j = i++) {
    const [xi, yi] = points[i], [xj, yj] = points[j];
    if (yi > y !== yj > y && x < ((xj - xi) * (y - yi)) / (yj - yi) + xi) hit = !hit;
  }
  return hit;
}

// Every surface point: x, y, z, normal x, y, z, arm index
function sampleSurface() {
  const out = [];
  IDS.forEach((id, arm) => {
    const shape = ARMS[id].points.map(([x, y]) => [(x - 128) / 96, (128 - y) / 96]);
    const xs = shape.map((p) => p[0]), ys = shape.map((p) => p[1]);
    for (let x = Math.min(...xs); x <= Math.max(...xs); x += STEP) {
      for (let y = Math.min(...ys); y <= Math.max(...ys); y += STEP) {
        if (inside(shape, x, y)) out.push(x, y, DEPTH, 0, 0, 1, arm, x, y, -DEPTH, 0, 0, -1, arm);
      }
    }
    const area = shape.reduce((sum, [x, y], i) => { const [u, v] = shape[(i + 1) % shape.length]; return sum + x * v - u * y; }, 0);
    shape.forEach(([x, y], i) => {
      const [u, v] = shape[(i + 1) % shape.length], length = Math.hypot(u - x, v - y), turn = Math.sign(area) / length;
      for (let s = 0; s <= length; s += STEP) {
        for (let z = -DEPTH; z <= DEPTH; z += STEP) out.push(x + ((u - x) * s) / length, y + ((v - y) * s) / length, z, (v - y) * turn, (x - u) * turn, 0, arm);
      }
    });
  });
  return new Float32Array(out);
}

// gaps: { service: 0 to 1 }, how far each arm is out. spread: ref with 0 to 1, pulls the halves apart sideways.
export default function AsciiX({ gaps, spread, tone = "red", className = "", size = 0.37 }) {
  const canvas = useRef(null), latest = useRef(null), redraw = useRef(null);
  latest.current = { gaps, spread, tone, size };

  useEffect(() => { redraw.current?.(); }, [gaps]);

  useEffect(() => {
    const el = canvas.current, c = el.getContext("2d");
    const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
    const surface = sampleSurface(), now = IDS.map(() => 0), pointer = { x: 0, y: 0, on: false }, light = { x: -0.6, y: 0.9 };
    let cols = 0, rows = 0, cw = 7, ch = 11, ratio = 1, atlas, depth, shade, owner, frame = 0, previous = 0, born = 0, visible = false;

    function drawAtlas() {
      atlas = document.createElement("canvas");
      atlas.width = GLYPHS * cw * ratio;
      atlas.height = 3 * LEVELS * ch * ratio;
      const a = atlas.getContext("2d");
      a.scale(ratio, ratio);
      a.font = `600 ${ch - 1}px ui-monospace, Consolas, Menlo, monospace`;
      a.textAlign = "center";
      a.textBaseline = "middle";
      ["255,45,58", "214,214,222", "255,255,255"].forEach((rgb, color) => {
        for (let level = 0; level < LEVELS; level++) {
          a.fillStyle = `rgba(${rgb},${0.16 + (0.84 * level) / (LEVELS - 1)})`;
          for (let g = 0; g < GLYPHS; g++) a.fillText(String.fromCharCode(FIRST + g), (g + 0.5) * cw, (color * LEVELS + level + 0.5) * ch);
        }
      });
    }

    function fit() {
      const { width, height } = el.getBoundingClientRect();
      if (!width || !height) return;
      ratio = Math.min(devicePixelRatio || 1, 2);
      [cw, ch] = width < 480 ? [5, 8] : [7, 11];
      el.width = Math.round(width * ratio);
      el.height = Math.round(height * ratio);
      cols = Math.ceil(width / cw);
      rows = Math.ceil(height / ch);
      depth = new Float32Array(cols * rows);
      shade = new Float32Array(cols * rows);
      owner = new Int8Array(cols * rows);
      drawAtlas();
      draw(performance.now() / 1000);
    }

    function draw(t) {
      if (!cols) return;
      const { gaps = {}, spread, tone, size } = latest.current;
      const dt = Math.min(Math.max(t - previous, 0), 0.1), apart = spread ? spread.current : 0;
      previous = t;
      born ||= t;
      const width = cols * cw, height = rows * ch, unit = Math.min(width, height) * size;
      const aim = pointer.on ? { x: (pointer.x - width / 2) / unit, y: (height / 2 - pointer.y) / unit } : { x: Math.sin(t * 0.5) * 1.3, y: 0.9 };
      light.x += (aim.x - light.x) * (still ? 1 : 0.08);
      light.y += (aim.y - light.y) * (still ? 1 : 0.08);
      IDS.forEach((id, i) => { const goal = gaps[id] || 0; now[i] = still ? goal : now[i] + (goal - now[i]) * (1 - Math.exp(-dt * 6)); });

      const turn = still ? -0.4 : -0.38 + Math.sin(t * 0.45) * 0.22, tilt = 0.16;
      const cy = Math.cos(turn), sy = Math.sin(turn), cx = Math.cos(tilt), sx = Math.sin(tilt);
      depth.fill(-9);
      for (let i = 0; i < surface.length; i += 7) {
        const arm = surface[i + 6], a = ARMS[IDS[arm]], gap = now[arm] * 0.34;
        const x = surface[i] + a.out[0] * gap, y = surface[i + 1] + a.out[1] * gap, z = surface[i + 2];
        const nx = surface[i + 3], ny = surface[i + 4], nz = surface[i + 5];
        const rx = x * cy + z * sy, rz = z * cy - x * sy, ry = y * cx - rz * sx, zz = y * sx + rz * cx;
        const mx = nx * cy + nz * sy, mz0 = nz * cy - nx * sy, my = ny * cx - mz0 * sx, mz = ny * sx + mz0 * cx;
        const view = 5 / (5 - zz);
        const px = width / 2 + (rx * view + a.side * apart) * unit, py = height / 2 - ry * view * unit;
        const col = Math.floor(px / cw), row = Math.floor(py / ch);
        if (col < 0 || row < 0 || col >= cols || row >= rows) continue;
        const cell = row * cols + col;
        if (zz <= depth[cell]) continue;
        const lx = light.x - rx, ly = light.y - ry, lz = 1.1 - zz, far = Math.hypot(lx, ly, lz);
        depth[cell] = zz;
        shade[cell] = 0.24 + Math.max(0, (mx * lx + my * ly + mz * lz) / far) * Math.min(1.25, 1.5 / far) + Math.max(0, mx) * 0.12;
        owner[cell] = arm;
      }

      c.clearRect(0, 0, el.width, el.height);
      const age = still ? 9 : t - born, tick = Math.floor(t * 9);
      for (let row = 0; row < rows; row++) {
        for (let col = 0; col < cols; col++) {
          const cell = row * cols + col;
          if (depth[cell] === -9) continue;
          const noise = ((Math.imul(cell + 1, 2654435761) >>> 0) % 1000) / 1000;
          if (noise * 1.1 > age) continue;
          const heat = now[owner[cell]], near = pointer.on ? Math.hypot(pointer.x - col * cw, pointer.y - row * ch) : 999;
          const text = heat > 0.15 ? BROKEN : HEALTHY;
          let code = text.charCodeAt((col + row * 23 + (still ? 0 : Math.floor(t * 2.2))) % text.length);
          const loose = age < 1.6 ? 0.5 : near < 46 ? 0.6 : Math.min(0.35, heat * (1 - heat) * 2);
          if (((Math.imul(cell + tick * 7919, 1597334677) >>> 0) % 1000) / 1000 < loose) code = 33 + ((cell * 31 + tick * 17) % 90);
          const level = Math.max(0, Math.min(LEVELS - 1, Math.round((shade[cell] + (noise - 0.5) * 0.16) * (LEVELS - 1))));
          const color = near < 46 ? 2 : tone === "red" || heat > 0.15 ? 0 : 1;
          c.drawImage(atlas, (code - FIRST) * cw * ratio, (color * LEVELS + level) * ch * ratio, cw * ratio, ch * ratio, col * cw * ratio, row * ch * ratio, cw * ratio, ch * ratio);
        }
      }
    }

    function loop(ms) {
      frame = visible ? requestAnimationFrame(loop) : 0;
      if (ms / 1000 - previous > 0.03) draw(ms / 1000);
    }
    const move = (e) => {
      if (e.pointerType === "touch") return;
      const box = el.getBoundingClientRect();
      pointer.x = e.clientX - box.left;
      pointer.y = e.clientY - box.top;
      pointer.on = pointer.x > 0 && pointer.y > 0 && pointer.x < box.width && pointer.y < box.height;
    };
    const resize = new ResizeObserver(fit);
    const watch = new IntersectionObserver(([entry]) => {
      visible = entry.isIntersecting;
      if (visible && !still && !frame) frame = requestAnimationFrame(loop);
    });
    resize.observe(el);
    if (still) redraw.current = () => draw(performance.now() / 1000);
    else {
      watch.observe(el);
      addEventListener("pointermove", move);
    }
    return () => {
      visible = false;
      cancelAnimationFrame(frame);
      resize.disconnect();
      watch.disconnect();
      removeEventListener("pointermove", move);
      redraw.current = null;
    };
  }, []);

  return <canvas ref={canvas} className={className} aria-hidden="true" />;
}
