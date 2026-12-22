/* ============================================================
   AI 驱动的投资流程 · 动态拓扑流程图 + 策略选择
   （参照 ai-quant-signal-flow 模板，按本站策略内容改写）
   ============================================================ */
(function () {
  const NS = 'http://www.w3.org/2000/svg';
  const svg = document.getElementById('inv-flow-svg');
  if (!svg) return;
  const $id = id => document.getElementById(id);
  function el(tag, attrs, parent) {
    const e = document.createElementNS(NS, tag);
    if (attrs) for (const k in attrs) e.setAttribute(k, attrs[k]);
    if (parent) parent.appendChild(e);
    return e;
  }
  const FONT = '"Helvetica Neue",Arial,"PingFang SC","Microsoft YaHei",sans-serif';
  const VB_W = 1440, VB_H = 540;

  /* ---------- 四步：数据 → 信号 → 组合风控 → 信号提醒 ---------- */
  const COLS = [
    { x: 26, busX: 166, num: '01', title: '多源数据接入',
      sub: '全A · 主题 · 商品 · 期权 · 宏观' },
    { x: 314, busX: 454, num: '02', title: '信号打分',
      sub: '六维评分 · 两层动量 · 三通道 · 期权触发' },
    { x: 602, busX: 742, num: '03', title: '仓位与风控',
      sub: '目标波动 · 板块预算 · 60-40 · 固定下注' },
    { x: 890, busX: 1030, num: '04', title: '信号提醒',
      sub: '每日信号 · 调仓提示 · 持仓跟踪' },
    { x: 1178, busX: 1318, num: '05', title: '策略检验',
      sub: '回测 · 样本外 · 模拟盘' },
  ];

  /* ---------- 表头 ---------- */
  const hDecor = $id('inv-hdr');
  const colAnimEls = [];
  COLS.forEach((c) => {
    const num = el('text', { x: c.x, y: 62, class: 'if-num' }, hDecor);
    num.textContent = c.num;
    const title = el('text', { x: c.x, y: 96, class: 'if-title' }, hDecor);
    title.textContent = c.title;
    const sub = el('text', { x: c.x, y: 117, class: 'if-sub' }, hDecor);
    sub.textContent = c.sub;
    const ul = el('line', { x1: c.x, y1: 134, x2: c.x + 100, y2: 134, stroke: '#1d4ed8', 'stroke-width': '3', opacity: '0' }, hDecor);
    colAnimEls.push({ ul, c });
  });

  /* ---------- 图标（正交线条 + 蓝色方块） ---------- */
  const iconsG = $id('inv-icons');
  function drawIcon(i, ox, oy, sc) {
    const g = el('g', { transform: `translate(${ox},${oy}) scale(${sc == null ? 1 : sc})`, fill: 'none', stroke: '#0f172a', 'stroke-width': '1.6', 'stroke-linecap': 'square' }, iconsG);
    const rect = (x, y, w, h) => el('rect', { x, y, width: w, height: h }, g);
    const line = (x1, y1, x2, y2) => el('line', { x1, y1, x2, y2 }, g);
    const path = d => el('path', { d }, g);
    const dot = (cx, cy, r = 2.6, fill = false) => el('circle', { cx, cy, r, fill: fill ? '#0f172a' : '#ffffff' }, g);
    const bsq = (x, y, s = 7) => el('rect', { x, y, width: s, height: s, fill: '#1d4ed8', stroke: 'none' }, g);

    if (i === 0) {
      [6, 28, 50].forEach((y, k) => {
        rect(0, y, 12, 12);
        const midY = y + 6;
        const targetY = [22, 32, 42][k];
        path(`M 12 ${midY} H ${24 + k * 4} V ${targetY} H 42`);
      });
      rect(42, 16, 26, 32);
      bsq(51, 28, 8);
      line(68, 32, 84, 32); dot(86, 32);
    } else if (i === 1) {
      rect(22, 20, 32, 32);
      path('M 27 40 L 32 40 L 35 28 L 40 46 L 44 34 L 48 40');
      bsq(48, 16, 7);
      line(30, 20, 30, 8); dot(30, 5, 2.4, true);
      line(46, 20, 46, 8); dot(46, 5, 2.4, true);
      line(22, 28, 8, 28); dot(5, 28, 2.4, true);
      line(22, 44, 8, 44); dot(5, 44, 2.4, true);
      line(54, 28, 68, 28); line(68, 28, 76, 20); dot(78, 18, 2.4, true);
      line(54, 44, 68, 44); line(68, 44, 76, 52); dot(78, 54, 2.4, true);
    } else if (i === 2) {
      [14, 32, 50].forEach(y => {
        line(0, y, 18, y);
        line(34, y, 66, y);
        el('circle', { cx: 73, cy: y, r: 3.2 }, g);
      });
      rect(18, 4, 16, 56);
      bsq(22, 28, 8);
    } else if (i === 3) {
      // 信号提醒：铃铛
      path('M 32 7 C 24 7 20 14 20 22 V 35 C 20 40 17 43 12 45 H 52 C 47 43 44 40 44 35 V 22 C 44 14 40 7 32 7 Z');
      path('M 27 48 a 5 5 0 0 0 10 0');
      bsq(55, 20, 7);
      line(64, 24, 71, 24); dot(73, 24);
    } else {
      // 策略检验：清单打勾
      rect(12, 6, 34, 46);
      line(20, 17, 38, 17);
      line(20, 26, 38, 26);
      path('M 19 36 L 25 42 L 37 30');
      bsq(52, 22, 7);
      line(61, 26, 70, 26); dot(72, 26);
    }
  }
  COLS.forEach((c, i) => drawIcon(i, c.x + 165, 16, 0.82));

  /* ---------- 光纤束（32 条，沙漏形，互不交叉） ---------- */
  const N_LINES = 32;
  const Y_TOP = 168, Y_BOT = 470, Y_MID = (Y_TOP + Y_BOT) / 2;
  const WAIST_SPAN = 84;
  const bundleBaseG = $id('inv-bundleBase'), bundlePulseG = $id('inv-bundlePulse');
  const bundles = [];

  const NB = COLS.length - 1;
  for (let b = 0; b < NB; b++) {
    const xL = COLS[b].busX, xR = COLS[b + 1].busX, xM = (xL + xR) / 2;
    const kx = (xM - xL) * 0.44;
    const lines = [];
    for (let i = 0; i < N_LINES; i++) {
      const t = i / (N_LINES - 1);
      const yL = Y_TOP + (Y_BOT - Y_TOP) * t;
      const yR = yL;
      const yM = (Y_MID - WAIST_SPAN / 2) + WAIST_SPAN * t;
      const d = `M ${xL.toFixed(1)} ${yL.toFixed(2)} C ${(xL + kx).toFixed(1)} ${yL.toFixed(2)}, ${(xM - kx).toFixed(1)} ${yM.toFixed(2)}, ${xM.toFixed(1)} ${yM.toFixed(2)} C ${(xM + kx).toFixed(1)} ${yM.toFixed(2)}, ${(xR - kx).toFixed(1)} ${yR.toFixed(2)}, ${xR.toFixed(1)} ${yR.toFixed(2)}`;
      const bp = el('path', { d, fill: 'none', stroke: '#1e293b', 'stroke-width': '0.85', opacity: '.25' }, bundleBaseG);
      const hl = el('path', { d, fill: 'none', stroke: '#2563eb', 'stroke-width': '1.4', pathLength: '100', 'stroke-dasharray': '3.2 96.8', 'stroke-linecap': 'round', opacity: '.3' }, bundlePulseG);
      const parts = [];
      for (let k = 0; k < 2; k++) {
        const halo = el('circle', { r: '4.6', fill: '#3b82f6', opacity: '.18' }, bundlePulseG);
        const dot = el('circle', { r: '2.0', fill: '#1d4ed8', opacity: '.8' }, bundlePulseG);
        parts.push({ halo, dot, s: (i * 0.6180339 + k * 0.47) % 1, jitter: 0.85 + ((i * 7) % 5) * 0.06 });
      }
      lines.push({ len: hl.getTotalLength(), d, hl, parts, pathEl: hl, bp });
    }
    bundles.push({ lines, amp: 0.2 });
  }

  /* ---------- 每列总线上的方形插口 ---------- */
  const portRects = [];
  const portsG = $id('inv-ports');
  COLS.forEach((c) => {
    const arr = [];
    for (let i = 0; i < N_LINES; i++) {
      const t = i / (N_LINES - 1);
      const y = Y_TOP + (Y_BOT - Y_TOP) * t;
      const r = el('rect', { x: c.busX - 3, y: y - 3, width: 6, height: 6, fill: '#ffffff', stroke: '#94a3b8', 'stroke-width': '1' }, portsG);
      arr.push(r);
    }
    portRects.push(arr);
  });
  for (let k = 0; k < COLS.length; k++) {
    const ln = el('line', { x1: COLS[k].busX, y1: Y_TOP - 14, x2: COLS[k].busX, y2: Y_BOT + 14, stroke: '#cbd5e1', 'stroke-width': '1' }, portsG);
    portsG.insertBefore(ln, portsG.firstChild);
  }

  /* ---------- 动效：基础流动 + 逐段推进的主脉冲 ---------- */
  const CYCLE = 2.6 * NB + 1.6;
  function smoothBump(u) {
    if (u <= 0 || u >= 1) return 0;
    return Math.pow(Math.sin(Math.PI * u), 1.4);
  }
  let simT = 2.2;
  function tickMotion() {
    const tc = simT % CYCLE;
    const windows = Array.from({ length: NB }, (_, i) => [i * 2.6, i * 2.6 + 4.2]);
    bundles.forEach((b, bi) => {
      const [w0, w1] = windows[bi];
      const u = (tc - w0) / (w1 - w0);
      const bump = smoothBump(u);
      const amp = 0.12 + 0.88 * bump;
      b.amp = amp;
      b.vel = (b.vel === undefined ? 0.22 : 0.22 + amp * 0.55);

      for (let i = 0; i < N_LINES; i++) {
        const l = b.lines[i];
        const off = -((b.phase || 0) + i * 1.9);
        l.hl.setAttribute('stroke-dashoffset', off.toFixed(2));
        l.hl.setAttribute('opacity', (0.08 + 0.75 * amp).toFixed(3));
        l.bp.setAttribute('opacity', (0.18 + 0.32 * amp).toFixed(3));
        l.bp.setAttribute('stroke', amp > 0.6 ? '#1e3a8a' : '#1e293b');
        l.hl.setAttribute('stroke-width', (1.1 + 0.6 * amp).toFixed(2));
      }
    });
    bundles.forEach(b => {
      b.phase = ((b.phase || 0) + (b.vel || 0.3) * 16 * lastDt) % 100;
      const spd = (0.11 + b.amp * 0.34) * lastDt;
      for (const l of b.lines) {
        for (const p of l.parts) {
          p.s = (p.s + spd * p.jitter) % 1;
          const pt = l.pathEl.getPointAtLength(p.s * l.len);
          p.dot.setAttribute('cx', pt.x.toFixed(2)); p.dot.setAttribute('cy', pt.y.toFixed(2));
          p.halo.setAttribute('cx', pt.x.toFixed(2)); p.halo.setAttribute('cy', pt.y.toFixed(2));
          p.dot.setAttribute('opacity', (0.25 + 0.7 * b.amp).toFixed(3));
          p.halo.setAttribute('opacity', (0.08 + 0.22 * b.amp).toFixed(3));
        }
      }
    });

    COLS.forEach((c, ci) => {
      const inAmp = ci === 0 ? (1 - (simT % CYCLE / CYCLE) * 1.4) : bundles[ci - 1].amp;
      const outAmp = ci === NB ? bundles[NB - 1].amp : bundles[ci].amp;
      const act = Math.max(inAmp, outAmp, 0.2);
      colAnimEls[ci].ul.setAttribute('opacity', Math.max(0, Math.min(1, (act - 0.3) / 0.45)).toFixed(3));

      const pOn = Math.max(0, Math.min(1, (act - 0.28) / 0.35));
      for (let i = 0; i < N_LINES; i++) {
        const sweep = Math.max(0, Math.min(1, pOn * 1.6 - (i / N_LINES) * 0.6));
        portRects[ci][i].setAttribute('fill', sweep > 0.45 ? '#1d4ed8' : '#ffffff');
        portRects[ci][i].setAttribute('stroke', sweep > 0.3 ? '#1d4ed8' : '#94a3b8');
      }
    });
  }

  /* ---------- 鼠标在流程线上移动 → 只有鼠标附近的那几条线有蓝色信号流动 ---------- */
  let pointer = null;

  function setPointerFromEvent(e) {
    const r = svg.getBoundingClientRect();
    if (!r.width || !r.height) return;
    const px = (e.clientX - r.left) / r.width * VB_W;
    const py = (e.clientY - r.top) / r.height * VB_H;
    if (py < 156 || py > VB_H - 8) { pointer = null; return; }
    pointer = { x: px, y: py };
  }

  function pointerTick(p, dt) {
    // 先全部熄灭：只有靠近鼠标的线会亮
    for (const b of bundles) {
      for (const l of b.lines) {
        l.hl.setAttribute('opacity', '0.03');
        l.bp.setAttribute('opacity', '.2');
        l.parts.forEach(pp => { pp.dot.setAttribute('opacity', '0.05'); pp.halo.setAttribute('opacity', '0.01'); });
      }
    }
    for (let ci = 0; ci < 4; ci++) {
      for (let i = 0; i < N_LINES; i++) {
        portRects[ci][i].setAttribute('fill', '#ffffff');
        portRects[ci][i].setAttribute('stroke', '#cbd5e1');
      }
    }

    let bi = -1;
    for (let i = 0; i < NB; i++) if (p.x >= COLS[i].busX && p.x <= COLS[i + 1].busX) { bi = i; break; }
    if (bi < 0) return;

    const b = bundles[bi];
    const xL = COLS[bi].busX, xR = COLS[bi + 1].busX;
    const local = (p.x - xL) / (xR - xL);
    const ys = b.lines.map(l => l.pathEl.getPointAtLength(local * l.len).y);
    let dmin = 1e9;
    ys.forEach(y => { dmin = Math.min(dmin, Math.abs(y - p.y)); });
    const th = dmin + 7;   // 只有离鼠标足够近的线

    b.lines.forEach((l, i) => {
      if (Math.abs(ys[i] - p.y) > th) return;
      l.pPhase = ((l.pPhase || ((i * 13.7) % 100)) + dt * 24) % 100;
      l.hl.setAttribute('stroke-dashoffset', (-(local * 100 + l.pPhase)).toFixed(2));
      l.hl.setAttribute('opacity', '0.95');
      l.hl.setAttribute('stroke-width', '1.8');
      l.bp.setAttribute('opacity', '.33');
      l.parts.forEach((pp) => {
        pp.s = (pp.s + dt * 0.24 * pp.jitter) % 1;
        const pt = l.pathEl.getPointAtLength(pp.s * l.len);
        pp.dot.setAttribute('cx', pt.x.toFixed(2)); pp.dot.setAttribute('cy', pt.y.toFixed(2));
        pp.halo.setAttribute('cx', pt.x.toFixed(2)); pp.halo.setAttribute('cy', pt.y.toFixed(2));
        pp.dot.setAttribute('opacity', '0.9');
        pp.halo.setAttribute('opacity', '0.22');
      });
      portRects[bi][i].setAttribute('fill', '#1d4ed8');
      portRects[bi][i].setAttribute('stroke', '#1d4ed8');
      portRects[bi + 1][i].setAttribute('fill', '#1d4ed8');
      portRects[bi + 1][i].setAttribute('stroke', '#1d4ed8');
    });
  }

  svg.addEventListener('pointermove', setPointerFromEvent);
  svg.addEventListener('pointerleave', () => { pointer = null; });

  let last = performance.now(), lastDt = 0.016;
  const hostView = document.getElementById('view-invest');
  const reduceMotion = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  function loop(now) {
    const dt = Math.min(0.05, (now - last) / 1000); last = now; lastDt = dt;
    if (hostView && !hostView.hidden) {
      if (pointer) {
        pointerTick(pointer, dt);
      } else if (!reduceMotion) {
        simT += dt;
        tickMotion();
      }
    }
    requestAnimationFrame(loop);
  }
  tickMotion();
  requestAnimationFrame(loop);

  // 调试钩子（不影响画面）
  window.__invflow = {
    pointerTick: pointerTick,
    setPointer: (p) => { pointer = p; },
  };
})();
