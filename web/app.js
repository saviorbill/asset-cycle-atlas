/* ============================================================
   Where are we? — 2026 重做版前端
   ============================================================ */
(function () {
  const W = window.WAW || {};
  const $ = s => document.querySelector(s);
  const $$ = s => Array.from(document.querySelectorAll(s));
  const charts = {};

  const UP = '#D23B3B', DOWN = '#0E9F6E', GOLD = '#2F6BFF', NAVY = '#0A1830';
  const INK = '#0A1220', MUTED = '#5B6979', FAINT = '#8A97A8', GRID = '#EEF2F8';

  const nf = (d) => new Intl.NumberFormat('zh-CN', { minimumFractionDigits: d, maximumFractionDigits: d });
  const fmt = (v, d) => (v == null || isNaN(v)) ? '—' : nf(d == null ? 1 : d).format(v);
  const fmtSigned = (v, d, u) => (v == null || isNaN(v)) ? '—' : ((v > 0 ? '+' : '') + nf(d == null ? 1 : d).format(v) + (u || ''));
  const ts = s => +new Date(s + 'T00:00:00');

  const isPhone = () => window.innerWidth <= 720;

  function chart(id) {
    const el = document.getElementById(id);
    if (!el) return null;
    if (charts[id]) { charts[id].dispose(); }
    const c = echarts.init(el);
    if (isPhone()) {
      // 手机端图例普遍放不下、会与标题/轴说明重叠：统一关闭，关键信息改为图上标注
      const orig = c.setOption.bind(c);
      c.setOption = function (opt, ...rest) {
        if (opt && typeof opt === 'object') {
          const lg = opt.legend;
          if (Array.isArray(lg)) opt.legend = lg.map(x => Object.assign({}, x, { show: false }));
          else opt.legend = Object.assign({}, lg || {}, { show: false });
        }
        return orig(opt, ...rest);
      };
    }
    charts[id] = c;
    return c;
  }

  let narrowAt = window.innerWidth <= 720;
  window.addEventListener('resize', () => {
    // 跨过窄屏断点时重绘地图：标签显隐与点阵抽稀都要跟着变
    const nowNarrow = window.innerWidth <= 720;
    if (nowNarrow !== narrowAt) {
      narrowAt = nowNarrow;
      const home = document.getElementById('view-home');
      if (dotsData && home && !home.hidden && W.home) renderWorldMap(W.home.world || []);
    }
    Object.keys(charts).forEach(k => {
      const c = charts[k];
      if (c && c.getDom() && c.getDom().offsetParent) c.resize();
    });
    // 地图尺寸变了，悬浮标签与指引线的像素位置要重算
    if (charts['world-map']) {
      const home = document.getElementById('view-home');
      if (home && !home.hidden) renderPins(charts['world-map']);
    }
  });

  /* ---------------- 路由 ---------------- */
  const ROUTES = { home: 'view-home', intro: 'view-home', 'a-share': 'view-a', goods: 'view-goods', us: 'view-us', jp: 'view-jp', gold: 'view-goods', oil: 'view-oil', btc: 'view-btc', cta: 'view-cta', option: 'view-option' };
  // 美股/日股/原油/比特币暂未上线：直接访问旧链接一律回到首页；旧 #gold 链接并入商品页
  const OFFLINE_ROUTES = { us: 1, jp: 1, oil: 1, btc: 1 };
  function route() {
    let key = (location.hash || '#home').slice(1).split('/')[0];
    if (OFFLINE_ROUTES[key]) { location.replace('#home'); return; }
    const sub = (location.hash || '').split('/')[1];
    const view = ROUTES[key] || 'view-home';
    $$('main > section').forEach(s => { s.hidden = (s.id !== view); });
    const isAlloc = key === 'a-share' && (sub === 'alloc' || sub === 'strategy');
    $$('.nav-link').forEach(a => a.classList.toggle('on',
      a.dataset.nav === 'home' && (key === 'home' || key === 'intro')));
    $$('.nav-drop').forEach(d => d.classList.remove('on'));
    if (key === 'goods' || (key === 'a-share' && !isAlloc)) $$('.nav-drop[data-drop="asset"]').forEach(d => d.classList.add('on'));
    if (isAlloc || key === 'cta' || key === 'option') $$('.nav-drop[data-drop="inv"]').forEach(d => d.classList.add('on'));

    if (view === 'view-a') renderA(key);
    if (view === 'view-goods') renderGoods(sub);
    if (view === 'view-us') renderMarket('us');
    if (view === 'view-jp') renderMarket('jp');
    if (view === 'view-btc') renderBtc();
    if (view === 'view-cta') renderCTA();
    if (view === 'view-option') renderOption();
    // 从其他页面进入首页时补画地图（首次可能是在隐藏容器里加载完数据的）
    if (view === 'view-home') {
      const el = document.getElementById('world-map');
      const cm = charts['world-map'];
      if (dotsData && el && W.home && (!cm || cm.getWidth() !== el.clientWidth)) {
        renderWorldMap(W.home.world || []);
      }
    }
    if (key === 'intro') setTimeout(() => { const el = document.getElementById('intro'); if (el) el.scrollIntoView({ behavior: 'smooth' }); }, 60);
  }
  window.addEventListener('hashchange', route);

  /* ---------------- 手机导航抽屉 ---------------- */
  const burger = $('#nav-burger');
  if (burger) {
    burger.addEventListener('click', e => {
      e.stopPropagation();
      burger.classList.toggle('on');
      $('#nav-links').classList.toggle('open');
    });
    $('#nav-links').addEventListener('click', e => {
      if (e.target.closest('a')) { burger.classList.remove('on'); $('#nav-links').classList.remove('open'); }
    });
    document.addEventListener('click', e => {
      if (!e.target.closest('.nav')) { burger.classList.remove('on'); $('#nav-links').classList.remove('open'); }
    });
  }

  /* ---------------- 导航下拉 ---------------- */
  $$('.nav-drop').forEach(d => {
    d.querySelector('button').addEventListener('click', e => {
      e.stopPropagation();
      const open = d.classList.contains('open');
      $$('.nav-drop').forEach(x => x.classList.remove('open'));
      if (!open) d.classList.add('open');
    });
    d.querySelectorAll('.menu a').forEach(a => a.addEventListener('click', () => d.classList.remove('open')));
  });
  document.addEventListener('click', () => $$('.nav-drop').forEach(d => d.classList.remove('open')));

  /* ---------------- 首页 ---------------- */
  let dotsData = null;
  function renderHome() {
    const H = W.home;
    if (!H) return;
    $('#asof').textContent = H.asof;
    const fa = $('#foot-asof'); if (fa) fa.textContent = H.asof;
    if (dotsData) { renderWorldMap(H.world || []); return; }
    fetch('world-dots.json').then(r => r.json()).then(d => {
      dotsData = d;
      renderWorldMap(H.world || []);
    }).catch(() => {
      const el = $('#world-map');
      if (el) el.innerHTML = '<div class="placeholder">地图数据加载失败</div>';
    });
  }

  function renderWorldList(list) {
    const box = $('#world-list');
    if (!box) return;
    if (!isPhone()) { box.innerHTML = ''; return; }
    const rows = (list || []).filter(x => x.ytd != null)
      .sort((a, b) => b.ytd - a.ytd)
      .map(x => '<div class="wl-row"><span class="nm">' + (x.short || x.name) + '</span>' +
        '<span class="val ' + (x.ytd >= 0 ? 'up' : 'dn') + '">' + fmtSigned(x.ytd, 1, '%') + '</span></div>')
      .join('');
    box.innerHTML = rows ? '<div class="eds-foot" style="margin:0 0 4px">全球市场 · 今年以来</div>' + rows : '';
  }

  function renderWorldMap(list) {
    renderWorldList(list);
    const el = $('#world-map');
    if (!el || !dotsData) return;
    if (!el.clientWidth) return;   // 页面隐藏时先不画，进入首页时再渲染
    if (charts['world-map']) charts['world-map'].dispose();
    const c = echarts.init(el);
    charts['world-map'] = c;

    const d = dotsData;
    const narrow = window.innerWidth <= 720;
    const step = narrow ? 2 : 1;   // 窄屏抽稀，避免点连成横线
    const base = [], hot = [];
    for (let k = 0; k < d.dots.length; k++) {
      const it = d.dots[k];
      if (it[0] % step || it[1] % step) continue;
      const lon = d.lon0 + it[0] * d.step;
      const lat = d.lat0 + it[1] * d.step;
      (it[2] ? hot : base).push([lon, lat]);
    }
    const mk = (x) => ({
      name: x.name, key: x.key, value: [x.lon, x.lat], ytd: x.ytd, last: x.last, href: x.href,
      group: x.group || null, pos: x.pos || 'right',
      itemStyle: { color: x.primary ? '#2F6BFF' : '#0A1830', borderColor: '#FFFFFF', borderWidth: 2 },
      symbolSize: x.primary ? 12 : 9,
    });
    const all = list.map(mk);
    const primary = all.filter((m, i) => list[i].primary);
    const others = all.filter((m, i) => !list[i].primary);
    pinHL = {};
    others.forEach((m, i) => { if (m.key) pinHL[m.key] = { s: 'others', i }; });
    primary.forEach((m, i) => { if (m.key) pinHL[m.key] = { s: 'primary', i }; });


    // 商品标签按地图实际高度定间距：紧凑但不重叠；窄屏整体上移，避开底部经度标注
    const mapH = el.clientHeight || 516;
    const latGap = Math.max(7.5, 34 / (mapH / 166));
    const startLat = -8;   // 与商品标签一致：四项整体上移，避开底部经纬度标注

    c.setOption({
      animationDuration: 600,
      grid: { left: 0, right: 0, top: 0, bottom: 0 },
      tooltip: {
        trigger: 'item', backgroundColor: '#FFFFFF', borderColor: '#E7E2D6', borderWidth: 1,
        padding: [10, 14], textStyle: { color: INK, fontSize: 13 },
        extraCssText: 'box-shadow:0 8px 24px rgba(23,21,15,.10);border-radius:8px;',
        formatter: p => {
          const m = p.data;
          if (!m || m.ytd == null) return '';
          if (m.unit != null) {   // 商品点（有价格与单位）
            if (m.price == null) return '';
            return '<b>' + m.name + '</b><br>价格 <b>' + fmt(m.price, m.price >= 1000 ? 0 : 1) +
              '</b> ' + (m.unit || '') + '<br>今年涨跌 <b style="color:' +
              (m.ytd >= 0 ? UP : DOWN) + '">' + fmtSigned(m.ytd, 1, '%') + '</b>';
          }
          if (m.key !== 'cn300') return '';   // 股指点不标注（中国点除外）
          return '<b>' + m.name + '</b><br>' +
            '当前点位 <b>' + fmt(m.last, m.last >= 10000 ? 0 : 1) + '</b><br>' +
            '今年涨跌 <b style="color:' + (m.ytd >= 0 ? UP : DOWN) + '">' +
            fmtSigned(m.ytd, 1, '%') + '</b>';
        }
      },
      // 经纬范围留出两侧空白（±230 / -72..94），点阵图整体缩小，标签可放到海面空白处
      xAxis: {
        type: 'value', min: -230, max: 230, show: false,
        splitLine: { show: true, interval: 30, lineStyle: { color: 'rgba(10,24,48,.045)', width: 1 } },
      },
      yAxis: {
        type: 'value', min: -72, max: 94, show: false,
        splitLine: { show: true, interval: 20, lineStyle: { color: 'rgba(10,24,48,.045)', width: 1 } },
      },
      series: [
        {
          type: 'scatter', silent: true, z: 0,
          data: [
            { name: 'AMERICA', value: [-141, 18] },
            { name: 'EUROPE', value: [8, 78] },
            { name: 'AFRICA', value: [-13, 2] },
            { name: 'ASIA', value: [96, 64] },
            { name: 'OCEANIA', value: [172, -50] },
          ],
          symbolSize: 0,
          markLine: {
            silent: true, symbol: 'none',
            lineStyle: { color: 'rgba(47,107,255,.13)', width: 1 },
            label: { show: false }, data: [{ yAxis: 0 }],
          },
          label: {
            show: true, formatter: '{b}', position: 'inside',
            fontSize: 12, fontWeight: 700, color: '#A3ADBD', letterSpacing: 3.5,
            textBorderColor: '#FFFFFF', textBorderWidth: 4,
          },
        },
        {
          type: 'scatter', data: base, symbolSize: 2.4, silent: true, z: 1,
          large: true, largeThreshold: 500, progressive: 0, animation: false,
          itemStyle: { color: '#D2D7DF' }
        },
        {
          type: 'scatter', data: hot, symbolSize: 3.1, silent: true, z: 2,
          large: true, largeThreshold: 500, progressive: 0, animation: false,
          itemStyle: { color: '#5C6D86' }
        },
        {
          type: 'scatter', silent: true, z: 8, symbolSize: 0,
          data: [
            { name: '120°W', value: [-120, -55] },
            { name: '60°W', value: [-60, -55] },
            { name: '0°', value: [0, -55] },
            { name: '60°E', value: [60, -55] },
            { name: '120°E', value: [120, -55] },
            { name: '60°N', value: [-175, 60] },
            { name: '30°N', value: [-175, 30] },
            { name: '0°', value: [-175, 0] },
            { name: '30°S', value: [-175, -30] },
          ],
          label: {
            show: true, position: 'inside', formatter: '{b}',
            fontSize: 10, color: '#AEB7C6', fontWeight: 500,
            backgroundColor: 'rgba(255,255,255,.75)', padding: [1, 3],
          },
        },
        {
          type: 'scatter', z: 6,
          data: (W.home && W.home.commodities || []).map((c, i) => ({
            name: c.name, value: [-152, startLat - i * latGap],
            price: c.last, ytd: c.ytd, unit: c.unit, key: c.key,
          })),
          symbolSize: 9,
          itemStyle: { color: '#0A1830', borderColor: '#FFFFFF', borderWidth: 2 },
          label: { show: false },
          emphasis: { scale: 1.4 },
        },
        {
          type: 'scatter', data: others, z: 6, name: 'others',
          label: { show: false },
          emphasis: { scale: 1.5 },
        },
        {
          type: 'scatter', data: primary, z: 7, name: 'primary',
          label: { show: false },
          emphasis: { scale: 1.5 },
        },
        {
          type: 'effectScatter', data: primary, z: 5,
          symbolSize: 11, rippleEffect: { scale: 2.6, brushType: 'stroke', period: 3.2 },
          itemStyle: { color: '#2F6BFF' }, label: { show: false }, silent: true
        }
      ]
    });
    c.on('click', p => {
      const m = p.data;
      if (!m) return;
      if (m.key === 'cn300') { location.hash = '#a-share'; return; }   // 仅中国点可点击
      if (m.key === 'gold') location.hash = '#gold';
      else if (m.key === 'btc') location.hash = '#btc';
      else if (m.key === 'brent') location.hash = '#oil';
    });

    renderPins(c);

  }

  /* 地图标签：白色胶囊 + 圆形国旗/商品图标 + 折线指引（悬停标签看点位） */
  const PIN_CFG = [
    { key: 'ca', flag: 'ca', anchor: [-60, 52] },
    { key: 'us', flag: 'us', anchor: [-60, 40.7] },
    { key: 'br', flag: 'br', anchor: [-38, -23.5] },
    { key: 'uk', flag: 'gb', anchor: [30, 63] },
    { key: 'de', flag: 'de', anchor: [30, 50.1] },
    { key: 'fr', flag: 'fr', anchor: [30, 37] },
    { key: 'kr', flag: 'kr', anchor: [145, 56] },
    { key: 'jp', flag: 'jp', anchor: [148, 44] },
    { key: 'cn300', flag: 'cn', anchor: [148, 31.2] },
    { key: 'tw', flag: 'tw', icon: 'icons/tw.svg', anchor: [134, 12] },
    { key: 'hk', flag: 'hk', anchor: [125, 0] },
    { key: 'sg', flag: 'sg', anchor: [85, 1.35], align: 'left' },
    { key: 'in', flag: 'in', anchor: [58, 19.1], align: 'left' },
    { key: 'au', flag: 'au', anchor: [140, -33.9], align: 'left' },
  ];
  const CMD_ICON = { gold: 'gold', silver: 'silver', brent: 'oil', btc: 'btc' };

  function tipHtml(w) {
    const v = x => '<b style="color:' + (x >= 0 ? '#FF9F9F' : '#7BE3BE') + '">' + fmtSigned(x, 1, '%') + '</b>';
    if (w.isCmd) {
      return '<b>' + w.name + '</b><br>价格 ' + fmt(w.price, w.price >= 100 ? 1 : 2) + ' ' + (w.unit || '') +
        '<br>今年涨跌 ' + v(w.ytd);
    }
    if (w.group) {
      return '<b>' + w.name + '</b>' + w.group.map(g =>
        '<br>' + g.name + ' ' + fmt(g.last, g.last >= 10000 ? 0 : 1) + ' · ' + v(g.ytd)).join('');
    }
    return '<b>' + w.name + '</b><br>当前点位 ' + fmt(w.last, w.last >= 10000 ? 0 : 1) +
      '<br>今年涨跌 ' + v(w.ytd);
  }

  function showTip(host, pin, w) {
    let tip = host.querySelector('.map-tip');
    if (!tip) {
      tip = document.createElement('div');
      tip.className = 'map-tip';
      host.appendChild(tip);
    }
    tip.innerHTML = tipHtml(w);
    const hb = host.getBoundingClientRect(), pb = pin.getBoundingClientRect();
    tip.style.left = (pb.left - hb.left + pb.width / 2) + 'px';
    tip.style.top = (pb.top - hb.top - 9) + 'px';
    tip.classList.add('on');
  }

  function hideTip(host) {
    const tip = host.querySelector('.map-tip');
    if (tip) tip.classList.remove('on');
  }

  let pinHL = {};   // 首页地图：标签 ↔ 数据点联动（key → series/dataIndex）

  function pinEl(w, cfg, ap, host) {
    const pin = document.createElement('div');
    pin.className = 'map-pin';
    pin.style.left = ap[0] + 'px';
    pin.style.top = ap[1] + 'px';
    if (cfg.align === 'left') pin.style.transform = 'translate(-100%, -50%)';
    const cls = w.ytd > 0 ? 'up' : w.ytd < 0 ? 'dn' : 'fl';
    pin.innerHTML = '<img class="flag" src="' + cfg.icon + '" alt="">' +
      '<span class="idx">' + (w.short || w.name) + '</span>' +
      '<b class="val ' + cls + '">' + fmtSigned(w.ytd, 1, '%') + '</b>';
    const hl = cfg.key && pinHL[cfg.key];
    const cmap = charts['world-map'];
    pin.addEventListener('mouseenter', () => {
      showTip(host, pin, w);
      if (hl && cmap) cmap.dispatchAction({ type: 'highlight', seriesName: hl.s, dataIndex: hl.i });
    });
    pin.addEventListener('mouseleave', () => {
      hideTip(host);
      if (hl && cmap) cmap.dispatchAction({ type: 'downplay', seriesName: hl.s, dataIndex: hl.i });
    });
    if (cfg.href && !OFFLINE_ROUTES[cfg.href]) {
      pin.style.cursor = 'pointer';
      pin.addEventListener('click', () => { location.hash = '#' + cfg.href; });
    } else {
      pin.style.cursor = 'default';
    }
    return pin;
  }

  function renderPins(c) {
    const el = $('#world-map');
    if (!el || !c) return;
    el.querySelectorAll('.map-pin, .lead-layer, .map-tip').forEach(n => n.remove());
    if (window.innerWidth <= 900) return;          // 窄屏空间不够，暂不显示
    const items = (W.home && W.home.world) || [];
    const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    svg.setAttribute('class', 'lead-layer');
    let defs = '<defs>', paths = '';

    PIN_CFG.forEach((cfg, i) => {
      const w = items.find(x => x.key === cfg.key);
      if (!w || w.ytd == null) return;
      const ap = c.convertToPixel('grid', cfg.anchor);
      const cp = c.convertToPixel('grid', [w.lon, w.lat]);
      if (!ap || !cp) return;
      const mid = 'lead-' + i;
      defs += '<marker id="' + mid + '" markerWidth="7" markerHeight="6" refX="6" refY="3" orient="auto">' +
        '<path d="M0 0 L7 3 L0 6 z" fill="#2F6BFF"/></marker>';
      // 只用直角折线：先横后竖；同纬度时就是一条水平直线。箭头停在圆点前 13px
      let d;
      if (Math.abs(ap[1] - cp[1]) < 0.2) {
        const off = Math.min(13, Math.max(Math.abs(cp[0] - ap[0]) - 2, 4));
        const ex = cp[0] + (ap[0] > cp[0] ? off : -off);
        d = 'M' + ap[0] + ' ' + ap[1] + ' L' + ex + ' ' + cp[1];
      } else {
        // 停在来向一侧；纵向距离不够 13px 时按实际间距收缩，避免越过起点导致箭头反向
        const off = Math.min(13, Math.max(Math.abs(cp[1] - ap[1]) - 2, 4));
        const ey = cp[1] + (ap[1] < cp[1] ? -off : off);
        d = 'M' + ap[0] + ' ' + ap[1] + ' L' + cp[0] + ' ' + ap[1] + ' L' + cp[0] + ' ' + ey;
      }
      paths += '<path d="' + d + '" fill="none" stroke="#6F8FBE" stroke-width="1.25"' +
        ' stroke-linejoin="round" marker-end="url(#' + mid + ')"/>';
      const pin = pinEl(w, { icon: cfg.icon || ('flags/' + cfg.flag + '.svg'), align: cfg.align,
        href: w.href || null, key: cfg.key }, ap, el);
      el.appendChild(pin);
    });
    svg.innerHTML = defs + '</defs>' + paths;
    el.appendChild(svg);

    // 商品：图标 + 名称 + 涨跌幅，贴着各自的圆点，不需要指引线
    const mapH = el.clientHeight || 516;
    const latGap = Math.max(7.5, 34 / (mapH / 166));
    const startLat = -8;   // 四项整体上移，避开底部经纬度标注
    (W.home && W.home.commodities || []).forEach((it, i) => {
      if (it.ytd == null) return;
      const pp = c.convertToPixel('grid', [-152, startLat - i * latGap]);
      if (!pp) return;
      const cmdHref = it.key === 'gold' ? 'gold' : it.key === 'btc' ? 'btc' : it.key === 'brent' ? 'oil' : null;
      const pin = pinEl({
        short: it.name, name: it.name, ytd: it.ytd, isCmd: true,
        price: it.last, unit: it.unit,
      }, { icon: 'icons/' + (CMD_ICON[it.key] || 'gold') + '.svg', href: cmdHref }, [pp[0] + 11, pp[1]], el);
      el.appendChild(pin);
    });
  }

  /* ---------------- A股 ---------------- */
  const DIM_NAMES = { POL: '政策面', CAP: '资金面', BAS: '基本面', TEC: '技术面', SEN: '情绪面', GLB: '海外面', GP: 'GP 挖掘' };
  const reduceMotion = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  // 一行三个页签：当前定位 / 指数策略 / 历史牛熊（原来「当前观察 + 市场定位」两级已合并）
  let aTab = 'current';
  let lastItem = null;

  function renderA() {
    // 支持深链：#a-share/current | #a-share/alloc | #a-share/cycle
    const sub = (location.hash || '').split('/')[1];
    if (sub === 'alloc' || sub === 'strategy') aTab = 'alloc';
    else if (sub === 'cycle') aTab = 'cycle';
    else aTab = 'current';   // 裸 #a-share 一律回定位视图
    showATab();
    if (aTab === 'current') renderAState();
    else if (aTab === 'alloc') {
      if (!lastItem) renderAState();   // 深链直达时补一次基准渲染（v-fast / v-line 等共享元素在 renderAState 里赋值）
      if (lastItem) renderAlloc(lastItem);
    }
    else if (aTab === 'cycle') renderCycleChart();
  }

  function showATab() {
    const isCycle = aTab === 'cycle';
    $('#a-current').hidden = isCycle;
    $('#a-cycle').hidden = !isCycle;
    const pos = $('#a-view-pos'), al = $('#a-view-alloc');
    if (pos) pos.hidden = aTab !== 'current';
    if (al) al.hidden = aTab !== 'alloc';
    // 页头随视图切换：定位视图（市场功能栏）vs 策略视图（策略类型功能栏）
    const hp = $('#ahead-pos'), ha = $('#ahead-alloc');
    if (hp) hp.hidden = aTab !== 'current';
    if (ha) ha.hidden = aTab !== 'alloc';
  }
  $$('#a-tabs .seg-btn').forEach(b => b.addEventListener('click', () => {
    if (b.disabled || !b.dataset.atab) return;
    aTab = b.dataset.atab;
    renderA();
  }));

  function signed(el, v, digits, dur) {
    if (!el) return;
    if (v == null || isNaN(v)) { el.textContent = '—'; return; }
    if (reduceMotion) { el.textContent = (v > 0 ? '+' : '') + fmt(v, digits); return; }
    const t0 = performance.now(), D = dur || 800;
    const step = t => {
      const p = Math.min(1, (t - t0) / D);
      const x = v * (1 - Math.pow(1 - p, 3));
      el.textContent = (x > 0 ? '+' : '') + fmt(x, digits);
      if (p < 1) requestAnimationFrame(step);
      else el.textContent = (v > 0 ? '+' : '') + fmt(v, digits);
    };
    requestAnimationFrame(step);
  }

  function setMark(id, v) {
    const el = document.getElementById(id);
    if (!el) return;
    if (v == null || isNaN(v)) { el.style.display = 'none'; return; }
    el.style.display = '';
    el.style.left = Math.max(0, Math.min(100, (v + 1) / 2 * 100)) + '%';
  }

  // 评分说明：整页展开/收起
  const hdb = $('#hero-doc-btn');
  if (hdb) hdb.addEventListener('click', () => {
    const doc = $('#hero-doc');
    if (!doc) return;
    doc.hidden = !doc.hidden;
    hdb.textContent = '评分说明 · 参数含义与六维构建 ' + (doc.hidden ? '＋' : '－');
  });

  function renderAState() {
    const S = W.sixdim;
    if (!S) return;

    // 页面统一出结论：以沪深300 为市场基准
    const item = S.indices.find(x => x.key === '沪深300') || S.indices[0];
    if (!item) return;

    const sc = item.scores;
    lastItem = item;
    signed($('#v-fast'), sc.fast, 2, 800);
    setMark('vm-fast', sc.fast);
    if ($('#ans-conf')) $('#ans-conf').textContent = item.confidence || '—';
    const warn = $('#v-warn');
    if (warn) {
      warn.hidden = item.confidence !== '低';
      if (!warn.hidden) warn.textContent = '该评分的历史检验不稳定（IC 偏低），仅供参考。';
    }
    // 周度评分与六维的关系直接写在评分下方，不再展示周期状态/IC 等过程量
    if ($('#v-formula')) {
      const dm = (item.dims && item.dims.fast) || {};
      const used = Object.keys(dm).filter(k => dm[k] != null);
      $('#v-formula').innerHTML = '＝ 六维等权平均（' + used.length + ' / 6 个维度参与' +
        (used.length < 6 ? '，权重为 0 的维度不计' : '') + '）';
    }
    const hm = $('#hist-meta');
    if (hm) {
      const b = item.score_band || {};
      hm.textContent = '沪深300 · 「' + (b.label || '—') + '」档 · 近 10 年 ' + (b.n || 0) + ' 周';
    }

    renderPhase();
    renderAlloc(item);
  }

  let pIdx = '沪深300';
  let pWin = 'm3';

  $$('#ph-win .seg-btn').forEach(b => b.addEventListener('click', () => {
    pWin = b.dataset.pwin;
    $$('#ph-win .seg-btn').forEach(x => x.classList.toggle('on', x === b));
    renderPhase();
  }));
  const pgb = $('#ph-gbtn');
  if (pgb) pgb.addEventListener('click', () => {
    const doc = $('#ph-gdoc');
    doc.hidden = !doc.hidden;
    pgb.textContent = '各指标历史走势 ' + (doc.hidden ? '＋' : '－');
    if (!doc.hidden) renderPhase();
  });
  const pfb = $('#ph-fbtn');
  if (pfb) pfb.addEventListener('click', () => {
    const doc = $('#ph-fdoc');
    doc.hidden = !doc.hidden;
    pfb.textContent = '历史统计表（全部同阶段周）' + (doc.hidden ? '＋' : '－');
  });
  // 全站统一展开键：.doc-btn「标题 ＋/－」+ hidden 内容区；onOpen 懒初始化图表
  function bindDocToggle(btnId, docId, title, onOpen) {
    const btn = $('#' + btnId);
    if (!btn) return;
    btn.addEventListener('click', () => {
      const doc = $('#' + docId);
      if (!doc) return;
      doc.hidden = !doc.hidden;
      btn.textContent = title + (doc.hidden ? ' ＋' : ' －');
      if (!doc.hidden && onOpen) onOpen();
    });
  }
  bindDocToggle('av-fanbtn', 'av-fandoc', '择时信号的历史分布',
    () => { if (lastItem) { renderFan(lastItem); renderDistStats(lastItem); } });
  bindDocToggle('av-ptlbtn', 'av-ptldoc', '政策时间轴', () => renderPTL());
  bindDocToggle('av-glbtn', 'av-gldoc', '跨市场长期验证', () => renderGlobal());
  bindDocToggle('av-rgbtn', 'av-rgdoc', '指标什么时候有效');
  bindDocToggle('av-fcbtn', 'av-fcdoc', '在测的新因子');
  bindDocToggle('av-mbtn', 'av-mdoc', '规则、成本与已知局限');
  bindDocToggle('av-ppbtn', 'av-ppdoc', '实盘成交记录');
  bindDocToggle('cta-ppbtn', 'cta-ppdoc', '实盘持仓记录');
  bindDocToggle('cta-doc-btn', 'cta-doc', '规则说明');
  bindDocToggle('cta-scrbtn', 'cta-scrdoc', '品种池趋势筛选');
  bindDocToggle('cta-mbtn', 'cta-mdoc', '规则、成本与已知局限');
  bindDocToggle('opt-ppbtn', 'opt-ppdoc', '持仓与待执行指令');
  bindDocToggle('opt-doc-btn', 'opt-doc', '规则说明');
  bindDocToggle('opt-mbtn', 'opt-mdoc', '规则、成本与已知局限');
  // 相关性与收益风险互斥展开（手风琴：开一个收另一个）
  (function () {
    const pairs = [['corr-btn', 'corr-doc', '资产相关性', () => renderCorr()],
                   ['ret-btn', 'ret-doc', '收益与风险', () => renderRiskRet()]];
    pairs.forEach(function (cfg, idx) {
      const btn = $('#' + cfg[0]);
      if (!btn) return;
      btn.addEventListener('click', function () {
        const doc = $('#' + cfg[1]);
        if (!doc) return;
        const opening = doc.hidden;
        pairs.forEach(function (o) {
          const d = $('#' + o[1]), b = $('#' + o[0]);
          if (d) d.hidden = true;
          if (b) b.textContent = o[2] + ' ＋';
        });
        if (opening) {
          doc.hidden = false;
          btn.textContent = cfg[2] + ' －';
          cfg[3]();
        }
      });
    });
  })();
  bindDocToggle('gold-gbtn', 'gold-gdoc', '各指标历史走势', () => renderDimTrend('gold'));
  bindDocToggle('silver-gbtn', 'silver-gdoc', '各指标历史走势', () => renderDimTrend('silver'));
  $$('#cta-tabs .seg-btn').forEach(b => b.addEventListener('click', () => {
    $$('#cta-tabs .seg-btn').forEach(x => x.classList.toggle('on', x === b));
    ['contrib', 'switches', 'yearly'].forEach(k => {
      const el = $('#ctat-' + k); if (el) el.hidden = (k !== b.dataset.ctatab);
    });
  }));
  $$('#opt-tabs .seg-btn').forEach(b => b.addEventListener('click', () => {
    $$('#opt-tabs .seg-btn').forEach(x => x.classList.toggle('on', x === b));
    ['monitor', 'contracts', 'yearly', 'trades'].forEach(k => {
      const el = $('#optt-' + k); if (el) el.hidden = (k !== b.dataset.optab);
    });
  }));
  $$('#av-tabs .seg-btn').forEach(b => b.addEventListener('click', () => {
    $$('#av-tabs .seg-btn').forEach(x => x.classList.toggle('on', x === b));
    ['contrib', 'switches', 'yearly'].forEach(k => {
      const el = $('#avt-' + k);
      if (el) el.hidden = k !== b.dataset.avtab;
    });
  }));
  function renderMetalDoc(G, P, extraRow) {
    if (!G || !G.chart) return;
    const c = G.current || {};
    const sgn = v => (v > 0 ? '+' : '') + fmt(v, 2);
    const POS_C = { '扩张': UP, '回落': DOWN, '修复': UP, '收缩': DOWN, '震荡': '#8A97A8' };
    const POS_NOTE = {
      '回落': '高位区动量转弱，历史上此阶段以防御为主。',
      '收缩': '深度回撤区，等待评分转正再参与。',
      '修复': '低位动量改善，可逐步参与。',
      '扩张': '高位动量延续，顺势持有。',
      '震荡': '区间中段，跟随评分信号。',
    };
    // kicker（与 A 股同款 .kicker）
    const kick = $('#' + P + '-kick');
    if (kick) kick.textContent = (P === 'gold' ? '黄金' : '白银') + ' · 当前定位 · 周度';
    // 阶段 badge
    const bd = $('#' + P + '-badge');
    if (bd) bd.innerHTML = '<span style="display:inline-block;background:' + (POS_C[G.pos.phase] || '#8A97A8') +
      ';color:#fff;font-size:14px;font-weight:700;border-radius:999px;padding:5px 16px">' + (G.pos.phase || '—') + '</span>';
    // 决策大字（56px，全站统一）
    const vd = $('#' + P + '-verdict');
    if (vd) {
      vd.textContent = c.hold ? '看多' : '空仓';
      vd.style.color = c.hold ? UP : DOWN;
    }
    // 已持续行（eds-hold，与 A 股同款 19px）
    const hd = $('#' + P + '-hold');
    if (hd) hd.textContent = '已持续 ' + G.pos.weeks + ' 周「' + c.state + '」 · 历史同状态后 13 周中位 ' +
      (G.pos.hist_fwd_med == null ? '—' : fmtSigned(G.pos.hist_fwd_med, 1, '%'));
    // 结论文案（ph-concl）
    const cn = $('#' + P + '-concl');
    if (cn) cn.innerHTML = (POS_NOTE[G.pos.phase] || '') +
      '<div class="eds-foot" style="margin-top:8px">综合分 ' + sgn(c.score) + ' · 状态「' + c.state +
      '」 · IC ' + fmt(G.ic13, 2) + '（10 年）</div>';
    // 回撤进度条（ph-prog 风格）
    const pg = $('#' + P + '-prog');
    if (pg && G.hist && (G.hist.segs || []).length) {
      const dds = G.hist.segs.map(sg => sg.path[sg.path.length - 1]).filter(v => v <= -10);
      if (dds.length) {
        const lo = Math.min.apply(null, dds), hi = Math.max.apply(null, dds);
        const med = dds.sort((a, b) => a - b)[Math.floor(dds.length / 2)];
        const cur = G.hist.cur ? G.hist.cur.path[G.hist.cur.path.length - 1] : 0;
        const X = v => Math.max(0, Math.min(100, (80 + v) / 80 * 100));
        pg.innerHTML = '<div style="margin-top:14px;max-width:460px">' +
          '<div style="font-size:12.5px;color:#5B6979">当前回撤 ' + fmtSigned(cur, 1, '%') +
          ' vs 历轮熊市谷底 ' + fmtSigned(hi, 0, '%') + ' ~ ' + fmtSigned(lo, 0, '%') + '</div>' +
          '<div style="position:relative;height:8px;background:#EEF2F8;border-radius:4px;margin-top:8px">' +
          '<div style="position:absolute;left:' + X(lo) + '%;width:' + (X(hi) - X(lo)) + '%;height:8px;background:#D2DBE7;border-radius:4px"></div>' +
          '<div style="position:absolute;left:' + X(med) + '%;top:-3px;width:2px;height:14px;background:#8A97A8"></div>' +
          '<div style="position:absolute;left:' + X(cur) + '%;top:-2px;width:12px;height:12px;border-radius:50%;background:' +
          (cur <= med ? DOWN : '#B08D57') + ';border:2px solid #fff"></div></div>' +
          '<div style="font-size:11.5px;color:#8A97A8;margin-top:4px">灰带 = 历轮谷底区间 · 竖线 = 中位 ' +
          fmtSigned(med, 0, '%') + ' · 圆点 = 当前</div></div>';
      }
    }
    // 右栏上：历史同期对比 · 同一阶段（三数字大表）
    const hs = $('#' + P + '-histstat');
    if (hs) {
      hs.innerHTML = '<table class="ind-table"><tr><th class="l">历史同状态样本</th><th>之后 13 周中位</th><th>上涨概率</th></tr>' +
        '<tr><td class="l" style="font-size:20px;font-weight:700;color:' + INK + '">' + G.pos.hist_n + ' 周</td>' +
        '<td style="font-size:20px;font-weight:700;color:' + ((G.pos.hist_fwd_med || 0) >= 0 ? UP : DOWN) + '">' +
        fmtSigned(G.pos.hist_fwd_med, 1, '%') + '</td>' +
        '<td style="font-size:20px;font-weight:700">' + (G.pos.hist_fwd_win == null ? '—' : G.pos.hist_fwd_win + '%') + '</td></tr></table>';
    }
    // 右栏下：各指标历史分位（近 10 年）分位条
    const gg = $('#' + P + '-gauges');
    if (gg && G.radar && G.dim_series) {
      const L = G.radar.labels, DS = G.dim_series;
      gg.innerHTML = Object.keys(L).map(k => {
        const arr = (DS[k] || []).filter(v => v != null);
        if (arr.length < 52) return '';
        const cur = arr[arr.length - 1];
        const pct = Math.round(arr.filter(v => v <= cur).length / arr.length * 100);
        const hot = pct <= 20 || pct >= 80;
        const pos = pct >= 70 ? '偏高' : pct <= 30 ? '偏低' : '';
        const nm = L[k].split(' · ')[0];
        return '<div class="gauge-row"><span class="gk"><i class="gk-l">' + nm + '</i><i class="gk-s">' + nm + '</i></span>' +
          '<span class="gbar"><i class="' + (hot ? 'hot' : '') + '" style="width:' + pct + '%"></i></span>' +
          '<span class="gv' + (hot ? ' hot' : '') + '"><b class="gvnum">' + pct + '%</b>' +
          '<em class="gpos">' + pos + '</em></span></div>';
      }).join('');
    }
    // 完整历史 · 金银叠加（1971-08 = 100 归一，对数轴）+ 事件编号标注（防重叠：图上只标序号，名称见图下对照表）
    const fc = chart(P + '-full');
    if (fc && G.full) {
      const F = G.full;
      const base = F.dates.findIndex(d => d >= '1971-08-15');
      const b0 = base > 0 ? base : 0;
      const gOld = W.gold && W.gold.full ? W.gold.full : F;
      const sIlver = W.silver && W.silver.full ? W.silver.full : null;
      const norm = (f) => {
        const i0 = Math.max(0, f.dates.findIndex(d => d >= '1971-08-15'));
        const v0 = f.price[i0];
        return { dates: f.dates.slice(i0), data: f.price.slice(i0).map(v => v == null ? null : +(v / v0 * 100).toFixed(1)) };
      };
      const Gn = norm(gOld), Sn = sIlver ? norm(sIlver) : null;
      const evs = (F.events || []);
      const yTop = Math.max.apply(null, Gn.data.filter(v => v != null)) * 1.12;
      const xIdxOf = d => {
        let lo = 0, hi = Gn.dates.length - 1;
        while (lo < hi) { const m = (lo + hi) >> 1; if (Gn.dates[m] < d) lo = m + 1; else hi = m; }
        return lo;
      };
      const evPts = evs.map((e, i) => ({ value: [xIdxOf(e.d), yTop], e: e, idx: i, label: { offset: [0, (i % 2) ? 15 : 0] } }));
      fc.setOption({
        animation: false,
        grid: { left: 50, right: 14, top: 44, bottom: 26 },
        legend: { top: 0, left: 0, itemWidth: 10, itemHeight: 2, textStyle: { color: MUTED, fontSize: 10.5 } },
        tooltip: { trigger: 'axis',
          formatter: ps => {
            const ax = ps[0] ? ps[0].axisValue : '';
            let h = '<b>' + ax + '</b>';
            ps.forEach(x => { if (x.seriesName.indexOf('事件') < 0 && x.value != null) h += '<br>' + x.marker + x.seriesName + ' <b>' + fmt(x.value, 0) + '</b>'; });
            const ev = evs.filter(e => Math.abs(xIdxOf(e.d) - xIdxOf(ax)) <= 3);
            ev.forEach(e => { h += '<br><span style="color:#C25B5B;font-weight:700">' + e.d.slice(0, 7) + ' ' + e.label + '</span>'; });
            return h;
          } },
        xAxis: { type: 'category', data: Gn.dates, axisLabel: { color: FAINT, fontSize: 10, hideOverlap: true },
          axisTick: { show: false }, axisLine: { lineStyle: { color: GRID } } },
        yAxis: { type: 'log', logBase: 10, min: 'dataMin', max: yTop * 1.45, axisLabel: { color: FAINT, fontSize: 10,
            formatter: v => fmt(v, 0) },
          splitLine: { lineStyle: { color: GRID } }, axisLine: { show: false } },
        series: [
          { name: '黄金（1971.8=100）', type: 'line', data: Gn.data, showSymbol: false,
            lineStyle: { width: 1.8, color: NAVY }, itemStyle: { color: NAVY }, emphasis: { disabled: true },
            markLine: { silent: true, symbol: 'none', animation: false, label: { show: false },
              lineStyle: { color: 'rgba(210,59,59,.30)', width: 1, type: 'dashed' },
              data: evs.map(e => ({ xAxis: e.d })) } },
          Sn ? { name: '白银（1971.8=100）', type: 'line', data: Sn.data, showSymbol: false,
            lineStyle: { width: 1.4, color: '#8A97A8' }, itemStyle: { color: '#8A97A8' },
            emphasis: { disabled: true } } : null,
          { name: '关键事件（悬停查看）', type: 'scatter', data: evPts, symbol: 'circle', symbolSize: 5,
            itemStyle: { color: '#C25B5B' },
            label: { show: true, position: 'top', rotate: 0, distance: 3, fontSize: 10, fontWeight: 700,
              color: '#C25B5B', formatter: p => String(p.data.idx + 1), offset: [0, 0] },
            labelLayout: { moveOverlap: 'shiftY', hideOverlap: false },
            tooltip: { trigger: 'item', formatter: p => '<b style="color:#C25B5B">' + (p.data.idx + 1) + ' · ' +
              p.data.e.d.slice(0, 7) + '</b><br>' + p.data.e.label },
            emphasis: { scale: 1.6, label: { fontWeight: 800 } },
            z: 6 },
        ].filter(Boolean),
      });
      const evlist = $('#' + P + '-evlist');
      if (evlist) evlist.innerHTML = '';
    }
    // 相似形态（右）：当前 13 周 + top3 相似段的后续 26 周
    const sc2 = chart(P + '-sim');
    if (sc2 && G.sim) {
      const ln = (name, data, color, w, dash) => ({
        name: name, type: 'line', data: data, showSymbol: false, connectNulls: true,
        lineStyle: { width: w, color: color, type: dash || 'solid' }, itemStyle: { color: color },
        emphasis: { disabled: true } });
      const series = [ln(G.sim.cur_label, G.sim.cur_path, NAVY, 2.2, 'dashed')]
        .concat((G.sim.sims || []).map(sg => ln(sg.label, sg.path, 'rgba(10,24,48,.30)', 1.1)));
      const xlen = Math.max.apply(null, series.map(x => x.data.length).concat([26]));
      sc2.setOption({
        animation: false,
        grid: { left: 44, right: 12, top: 30, bottom: 22 },
        legend: { top: 0, left: 0, itemWidth: 10, itemHeight: 2, textStyle: { color: MUTED, fontSize: 9.5 },
          type: 'scroll' },
        tooltip: { trigger: 'axis', valueFormatter: v => fmtSigned(v, 1, '%') },
        xAxis: { type: 'category', name: '周数', nameTextStyle: { color: FAINT, fontSize: 10 },
          data: Array.from({ length: xlen }, (_, i) => i + 1),
          axisLabel: { color: FAINT, fontSize: 10, interval: 4 }, axisTick: { show: false },
          axisLine: { lineStyle: { color: GRID } } },
        yAxis: { type: 'value', axisLabel: { color: FAINT, fontSize: 10, formatter: '{value}%' },
          splitLine: { lineStyle: { color: GRID } }, axisLine: { show: false } },
        series: series,
      });
    }
    // 当前位置（对齐 A 股定位页）
    const po = $('#' + P + '-pos');
    if (po && G.pos) {
      const p = G.pos;
      const cell = (k, v) => '<tr><td class="l">' + k + '</td><td>' + v + '</td></tr>';
      po.innerHTML = '<table class="ind-table" style="max-width:680px"><tr><th class="l">当前位置</th><th>读数</th></tr>' +
        cell('周期阶段（长期分位 × 动量）', (p.phase || '—') + ' · 价格处 ' + (p.val_pct == null ? '—' : fmt(p.val_pct, 0) + '%') + ' 历史分位') +
        cell('统计状态 / 已持续', p.state + ' · ' + p.weeks + ' 周') +
        cell('距 10 年高点', fmtSigned(p.dd_now, 1, '%')) +
        cell('历史上「' + p.state + '」状态', p.hist_n + ' 周（全样本）') +
        cell('该状态后 13 周收益中位 / 上涨概率',
          (p.hist_fwd_med == null ? '样本不足' : fmtSigned(p.hist_fwd_med, 1, '%') + ' / ' + p.hist_fwd_win + '%')) +
        '</table>';
    }
    // 历史走势对比 · 历轮大回撤段叠加
    const hc = chart(P + '-hist');
    if (hc && G.hist) {
      const mk2 = (name, data, color, w, dash) => ({
        name: name, type: 'line', data: data, showSymbol: false,
        lineStyle: { width: w, color: color, type: dash || 'solid' }, itemStyle: { color: color },
        emphasis: { disabled: true }, connectNulls: true,
      });
      const series = (G.hist.segs || []).map(sg => mk2(sg.label, sg.path, 'rgba(10,24,48,.30)', 1.1));
      if (G.hist.cur) series.push(mk2(G.hist.cur.label, G.hist.cur.path, '#D23B3B', 2.4));
      const xlen = Math.max.apply(null, series.map(sg => sg.data.length).concat([52]));
      hc.setOption({
        animation: false,
        grid: { left: 46, right: 16, top: 30, bottom: 24 },
        legend: { top: 0, left: 0, itemWidth: 10, itemHeight: 2, textStyle: { color: MUTED, fontSize: 10 },
          type: 'scroll' },
        tooltip: { trigger: 'axis', valueFormatter: v => fmtSigned(v, 1, '%') },
        xAxis: { type: 'category', name: '距高点周数', nameTextStyle: { color: FAINT, fontSize: 10 },
          data: Array.from({ length: xlen }, (_, i) => i + 1),
          axisLabel: { color: FAINT, fontSize: 10, interval: 51 }, axisTick: { show: false },
          axisLine: { lineStyle: { color: GRID } } },
        yAxis: { type: 'value', max: 2, axisLabel: { color: FAINT, fontSize: 10, formatter: '{value}%' },
          splitLine: { lineStyle: { color: GRID } }, axisLine: { show: false } },
        series: series,
      });
    }
    const st = $('#' + P + '-stats');
    if (st) {
      const row = (k, v, cls) => '<tr><td class="l">' + k + '</td><td' + (cls ? ' class="' + cls + '"' : '') + '>' + v + '</td></tr>';
      st.innerHTML = '<table class="ind-table" style="max-width:680px"><tr><th class="l">' + (P === 'gold' ? '黄金' : '白银') + '六维评分</th><th>当前</th></tr>' +
        row('综合分（−1 ~ +1）', sgn(c.score), c.score >= 0 ? 'up' : 'dn') +
        row('市场状态 / 信号', c.state + ' · ' + (c.hold ? '看多' : '空仓')) +
        (extraRow ? extraRow(c) : '') +
        row('评分对未来 13 周收益 IC（10 年）', fmt(G.ic13, 3)) +
        row('六维策略（' + G.chart.dates[0].slice(0,4) + ' 起）：年化 / 夏普 / 回撤', fmtSigned(G.stats.strategy.cagr, 1, '%') + ' / ' +
          fmt(G.stats.strategy.sharpe, 2) + ' / ' + fmtSigned(G.stats.strategy.mdd, 1, '%')) +
        row('买入持有（同期）：年化 / 夏普 / 回撤', fmtSigned(G.stats.hold.cagr, 1, '%') + ' / ' +
          fmt(G.stats.hold.sharpe, 2) + ' / ' + fmtSigned(G.stats.hold.mdd, 1, '%')) +
        row('持仓时间占比 / 调仓次数', fmt(G.exposure, 0) + '% / ' + G.switches + ' 次') + '</table>';
    }
    const rc = chart(P + '-radar');
    if (rc && G.radar) {
      const L = G.radar.labels, order = Object.keys(L);
      const vals = src => order.map(k => G.radar[src][k] == null ? 0 : G.radar[src][k]);
      rc.setOption({
        animation: false,
        legend: { top: 0, right: 8, itemWidth: 12, itemHeight: 2, textStyle: { color: MUTED, fontSize: 10.5 } },
        radar: {
          indicator: order.map(k => ({ name: L[k].split(' · ')[0], max: 1, min: -1 })),
          radius: '64%', center: ['50%', '54%'], splitNumber: 4,
          axisName: { color: INK, fontSize: 11.5 },
          splitArea: { areaStyle: { color: ['#fff', '#FAFBFD'] } },
          splitLine: { lineStyle: { color: '#E8EDF4' } }, axisLine: { lineStyle: { color: '#E8EDF4' } },
        },
        series: [{ type: 'radar', symbolSize: 4, data: [
          { value: vals('cur'), name: '本周', lineStyle: { width: 2.2, color: NAVY },
            itemStyle: { color: NAVY }, areaStyle: { opacity: .10 } },
          { value: vals('prev'), name: '上周', lineStyle: { width: 1.2, color: GOLD, type: 'dashed' },
            itemStyle: { color: GOLD } }] }],
      });
    }
    const ch = chart(P + '-chart');
    if (ch) {
      const D = G.chart;
      const ln = (name, data, color, w, y2, dash) => ({
        name: name, type: 'line', data: data, showSymbol: false, smooth: true, yAxisIndex: y2 ? 1 : 0,
        lineStyle: { width: w, color: color, type: dash || 'solid' }, itemStyle: { color: color },
        emphasis: { disabled: true }, connectNulls: true,
      });
      ch.setOption({
        animation: false,
        grid: { left: 52, right: 44, top: 34, bottom: 26 },
        legend: { top: 0, left: 0, itemWidth: 10, itemHeight: 2, textStyle: { color: MUTED, fontSize: 10.5 } },
        tooltip: { trigger: 'axis' },
        xAxis: { type: 'category', data: D.dates, axisLabel: { color: FAINT, fontSize: 10, hideOverlap: true },
          axisTick: { show: false }, axisLine: { lineStyle: { color: GRID } } },
        yAxis: [
          { type: 'log', logBase: 10, min: 'dataMin', axisLabel: { color: FAINT, fontSize: 10, formatter: '{value}×' },
            splitLine: { lineStyle: { color: GRID } }, axisLine: { show: false } },
          { type: 'value', min: -1, max: 1, axisLabel: { color: FAINT, fontSize: 10 },
            splitLine: { show: false }, axisLine: { show: false } },
        ],
        series: [
          ln('六维评分策略', D.nav_s, NAVY, 2.2, false),
          ln('买入持有', D.nav_b, 'rgba(10,24,48,.35)', 1.1, false),
          ln('综合分（右轴）', D.score, GOLD, 1.0, true, 'dashed'),
        ],
      });
    }
    const dm = $('#' + P + '-dims');
    if (dm && G.detail) {
      const L = G.radar.labels;
      dm.innerHTML = '<table class="ind-table" style="max-width:680px;margin-top:12px"><tr><th class="l">指标</th><th class="l">维度</th><th>标准分（方向已调整）</th><th>当前权重</th></tr>' +
        G.detail.map(r => '<tr><td class="l">' + r.name + '</td><td class="l">' + L[r.dim].split(' · ')[0] + '</td><td>' +
          (r.z == null ? '—' : sgn(r.z)) + '</td><td>' + (r.w > 0 ? fmt(r.w, 2) : '<span style="color:#B7C2CF">0（本状态失效）</span>') + '</td></tr>').join('') + '</table>';
    }
    const q = $('#' + P + '-quad');
    if (q && G.bands && G.bands.length) {
      q.innerHTML = '<table class="ind-table" style="max-width:680px;margin-top:10px"><tr><th class="l">评分分档（10 年）</th><th>周数</th><th>未来 13 周均值</th><th>上涨概率</th></tr>' +
        G.bands.map(b => '<tr><td class="l">' + b.label + '</td><td>' + b.n + '</td><td>' + fmtSigned(b.mean, 1, '%') + '</td><td>' + fmt(b.win, 0) + '%</td></tr>').join('') + '</table>';
    }
    const note = $('#' + P + '-note');
    if (note) note.textContent = G.method;
  }
  /* 首页：资产相关性双矩阵（左：近一年；右：近十年；圆形国旗轴标） */
  const CORR_FLAG = { '标普500': 'flags/us.svg', '德国DAX': 'flags/de.svg', '法国CAC40': 'flags/fr.svg',
    '英国富时100': 'flags/gb.svg', '日经225': 'flags/jp.svg', '加拿大TSX': 'flags/ca.svg',
    '澳洲ASX200': 'flags/au.svg', '韩国综合': 'flags/kr.svg', '印度SENSEX': 'flags/in.svg',
    '巴西IBOV': 'flags/br.svg', '恒生指数': 'flags/hk.svg', '沪深300': 'flags/cn.svg',
    '黄金': 'icons/gold.svg', '白银': 'icons/silver.svg', '布伦特原油': 'icons/oil.svg', '比特币': 'icons/btc.svg' };
  function corrMatrix(heat, overlayId, title, m, assets) {
    const N = assets.length;
    const base = [];
    for (let i = 0; i < N; i++)
      for (let j = 0; j < N; j++)
        if (m[i] && m[i][j] != null) {
          base.push({ value: [j, i, m[i][j]], itemStyle: { color: heatColor(m[i][j], 1) }, label: { show: false } });
        }
    const phone = isPhone();
    const GRID = phone ? { left: 30, right: 6, top: 34, bottom: 40 }
                       : { left: 50, right: 12, top: 40, bottom: 50 };
    heat.setOption({
      animation: false,
      backgroundColor: '#FFFFFF',
      grid: GRID,
      tooltip: { formatter: p => '<b>' + assets[p.value[1]] + ' × ' + assets[p.value[0]] + '</b><br>相关系数 ' + p.value[2].toFixed(2) },
      xAxis: { type: 'category', data: assets, axisLabel: { show: false },
        axisTick: { show: false }, axisLine: { show: false } },
      yAxis: { type: 'category', data: assets, inverse: true, axisLabel: { show: false },
        axisTick: { show: false }, axisLine: { show: false } },
      graphic: [{ type: 'text', left: 6, top: 8, style: {
        text: title, fontSize: 13, fill: INK, fontWeight: 700,
        fontFamily: '-apple-system, PingFang SC' } },
        phone ? { type: 'text', right: 8, top: 12, style: {
          text: '灰=负 · 白=无关 · 蓝=正', fontSize: 10, fill: FAINT } }
              : { type: 'text', right: 12, top: 12, style: {
          text: '灰=负相关 · 白=无关 · 蓝=正相关，越深越强（悬停任一格高亮整行整列）', fontSize: 9.5, fill: FAINT } }],
      series: [{ type: 'heatmap', data: base,
        itemStyle: { borderColor: '#FFFFFF', borderWidth: 1.2, borderRadius: 2 },
        emphasis: { disabled: true } }],
    });
    bindCrossHover(heat, base, v => v.toFixed(2));
    const overlay = document.getElementById(overlayId);
    if (!overlay) return;
    const draw = () => {
      overlay.innerHTML = '';
      const SZ = phone ? 13 : 15;
      const H = heat.getHeight();
      assets.forEach((a, i) => {
        const px = heat.convertToPixel({ seriesIndex: 0 }, [i, 0]);
        const py = heat.convertToPixel({ seriesIndex: 0 }, [0, i]);
        if (!px || !py) return;
        [['x', px[0] - SZ / 2, H - GRID.bottom + 8], ['y', GRID.left - SZ - 6, py[1] - SZ / 2]].forEach(t => {
          const im = document.createElement('img');
          im.src = CORR_FLAG[a] || '';
          im.title = a;
          im.style.cssText = 'position:absolute;width:' + SZ + 'px;height:' + SZ +
            'px;border-radius:50%;object-fit:cover;box-shadow:0 0 0 1px #E5EBF3;' +
            'left:' + t[1] + 'px;top:' + t[2] + 'px;';
          overlay.appendChild(im);
        });
      });
    };
    heat.off('finished');
    heat.on('finished', draw);
    setTimeout(draw, 60);
    window.addEventListener('resize', draw);
  }
  /* 连续色阶：负=冷灰渐变、正=蓝渐变，0 附近近白；maxAbs 为满色阶对应的数值 */
  const HEAT_STOPS = [[-1, '#6E7B8C'], [-0.62, '#8A97A8'], [-0.35, '#C9D3E2'], [-0.1, '#EFF3F8'],
                      [0, '#F7F9FC'], [0.12, '#DCE7FA'], [0.35, '#8FB3F5'], [0.62, '#5B8DEF'],
                      [0.85, '#2F6BFF'], [1, '#1647C7']];
  function heatColor(v, maxAbs) {
    const t = Math.max(-1, Math.min(1, v / maxAbs));
    const chan = (h, i) => parseInt(h.slice(1 + i * 2, 3 + i * 2), 16);
    for (let k = 1; k < HEAT_STOPS.length; k++) {
      if (t <= HEAT_STOPS[k][0]) {
        const f = (t - HEAT_STOPS[k - 1][0]) / (HEAT_STOPS[k][0] - HEAT_STOPS[k - 1][0] || 1);
        const c0 = HEAT_STOPS[k - 1][1], c1 = HEAT_STOPS[k][1];
        return 'rgb(' + [0, 1, 2].map(i => Math.round(chan(c0, i) * (1 - f) + chan(c1, i) * f)).join(',') + ')';
      }
    }
    return '#1647C7';
  }
  /* 悬停高亮整行整列并显示数值：底色偏浅用蓝字，偏深用白字 */
  function bindCrossHover(heat, base, fmtV) {
    const inkOf = hex => {
      const m = hex.match(/\d+/g);
      if (!m) return 'rgba(255,255,255,.95)';
      const L = (0.2126 * m[0] + 0.7152 * m[1] + 0.0722 * m[2]) / 255;
      return L > 0.6 ? '#1647C7' : 'rgba(255,255,255,.95)';
    };
    const paint = (cx, cy) => base.map(d => {
      const on = cx != null && (d.value[0] === cx || d.value[1] === cy);
      if (!on) return Object.assign({}, d, { label: { show: false } });
      return Object.assign({}, d, { label: {
        show: true, fontSize: 8.5, fontWeight: 700,
        color: inkOf(d.itemStyle.color), formatter: fmtV(d.value[2]) } });
    });
    heat.off('mouseover');
    heat.off('globalout');
    heat.on('mouseover', p => {
      if (!p.value) return;
      heat.setOption({ series: [{ data: paint(p.value[0], p.value[1]) }] });
    });
    heat.on('globalout', () => heat.setOption({ series: [{ data: paint(null, null) }] }));
  }
  /* 首页收益与风险统计表（YTD / 1Y / 3Y / 5Y / 10Y 统一口径） */
  let rrPeriod = 'ytd';
  function renderRiskRet() {
    const R = W.riskret;
    if (!R || !R.periods) return;
    const P = R.periods[rrPeriod] || R.periods.ytd;
    const keys = ['total', 'cagr', 'vol', 'mdd', 'sharpe', 'sortino'];
    const ext = {};
    keys.forEach(k => {
      const vs = P.rows.map(r => r[k]).filter(v => v != null);
      ext[k] = { max: Math.max.apply(null, vs), min: Math.min.apply(null, vs) };
    });
    const badge = (k, v) => {
      if (v == null) return '';
      if (v === ext[k].max) return 'background:#E4EDFF;color:#1647C7;font-weight:700';
      if (v === ext[k].min) return 'background:#F0F2F6;color:#5A6878;font-weight:600';
      return '';
    };
    const cell = (k, v, txt, baseColor, bold) => {
      if (v == null) return '<td>—</td>';
      const st = badge(k, v);
      if (st) return '<td><span style="' + st + ';padding:1px 5px;border-radius:4px">' + txt + '</span></td>';
      return '<td style="color:' + baseColor + (bold ? ';font-weight:700' : '') + '">' + txt + '</td>';
    };
    const col = v => v == null ? MUTED : (v >= 0 ? UP : DOWN);
    const title = $('#rr-title');
    if (title) title.textContent = P.label + ' · ' + P.start + ' 至 ' + P.end + ' · 期初 1 年国债利率 ' + P.rf + '%';
    const tbl = $('#rr-table');
    if (tbl) {
      tbl.innerHTML = '<table class="ind-table" style="min-width:720px"><tr>' +
        '<th class="l">资产</th><th>区间收益</th><th>年化回报</th><th>年化波动</th><th>最大回撤</th><th>夏普比率</th><th>索提诺</th></tr>' +
        P.rows.map(r => {
          const flag = CORR_FLAG[r.name] || '';
          return '<tr><td class="l"><img src="' + flag + '" style="width:15px;height:15px;border-radius:50%;' +
            'vertical-align:-3px;margin-right:8px;object-fit:cover;box-shadow:0 0 0 1px #E5EBF3">' + r.name + '</td>' +
            cell('total', r.total, r.total == null ? '—' : fmtSigned(r.total, 1, '%'), col(r.total), true) +
            cell('cagr', r.cagr, r.cagr == null ? '—' : fmtSigned(r.cagr, 1, '%'), col(r.cagr), true) +
            cell('vol', r.vol, r.vol == null ? '—' : fmt(r.vol, 1) + '%', INK) +
            cell('mdd', r.mdd, r.mdd == null ? '—' : fmtSigned(r.mdd, 1, '%'), col(r.mdd), true) +
            cell('sharpe', r.sharpe, r.sharpe == null ? '—' : fmt(r.sharpe, 2), INK, true) +
            cell('sortino', r.sortino, r.sortino == null ? '—' : fmt(r.sortino, 2), INK, true) + '</tr>';
        }).join('') + '</table>';
    }
    const nt = $('#rr-note');
    if (nt) nt.textContent = R.method + ' YTD 不足一年，年化回报按实际天数折算，请结合区间收益看。每列浅蓝 = 最高值、浅灰 = 最低值（波动与回撤的最低值为最优）。';
  }
  $$('#rr-tabs .seg-btn').forEach(b => b.addEventListener('click', () => {
    rrPeriod = b.dataset.rr;
    $$('#rr-tabs .seg-btn').forEach(x => x.classList.toggle('on', x === b));
    renderRiskRet();
  }));

  function renderCorr() {
    const C = W.corr;
    if (!C || !C.mat) return;
    const assets = C.assets;
    const yLast = C.years[C.years.length - 1];
    const h1 = chart('corr-heat1');
    if (h1) corrMatrix(h1, 'corr-flags1', '近一年 · ' + yLast + ' 年周收益相关', C.mat[String(yLast)] || [], assets);
    const h10 = chart('corr-heat10');
    if (h10) corrMatrix(h10, 'corr-flags10', '近十年 · ' + (yLast - 9) + ' — ' + yLast + ' 周收益相关',
                        C.mat10 || [], assets);
    const nt = $('#corr-note');
    if (nt) nt.textContent = C.note + ' 悬停色块查看资产名与精确相关系数；纵轴与横轴同序（板块聚类：发达股指 → 新兴股指 → 商品 → 加密）。';
  }

  /* 商品页：各维度独立历史走势（每指标一图，标注当前值与历史分位） */
  function renderDimTrend(P) {
    const G = P === 'gold' ? W.gold : W.silver;
    const doc = $('#' + P + '-gdoc');
    if (!doc || !G || !G.dim_series) return;
    const L = G.radar.labels, DS = G.dim_series;
    const keys = Object.keys(L);
    doc.innerHTML = '<div style="display:grid;grid-template-columns:1fr 1fr 1fr;gap:14px 22px">' +
      keys.map(k => '<div><div style="display:flex;justify-content:space-between;align-items:baseline;margin-bottom:2px">' +
        '<span style="font-size:12.5px;font-weight:600;color:#26344A">' + L[k].split(' · ')[0] + '</span>' +
        '<span id="' + P + '-dv-' + k + '" style="font-size:12px;color:#8A97A8"></span></div>' +
        '<div id="' + P + '-dim-' + k + '" class="chart" style="height:132px"></div></div>').join('') + '</div>';
    const COLS = ['#0A1830', '#2F6BFF', '#C77D2E', '#5B8C7A', '#8A97A8', '#B08D57'];
    keys.forEach((k, i) => {
      const arr = (DS[k] || []).slice(-520);
      const vals = arr.filter(v => v != null);
      if (vals.length < 52) return;
      const cur = vals[vals.length - 1];
      const pct = Math.round(vals.filter(v => v <= cur).length / vals.length * 100);
      const tag = $('#' + P + '-dv-' + k);
      if (tag) tag.innerHTML = '当前 ' + (cur > 0 ? '+' : '') + fmt(cur, 2) +
        ' · 分位 <b style="color:' + (pct >= 70 ? '#2F6BFF' : pct <= 30 ? '#C77D2E' : '#5B6979') + '">' + pct + '%</b>';
      const c = chart(P + '-dim-' + k);
      if (!c) return;
      c.setOption({
        animation: false,
        grid: { left: 30, right: 10, top: 8, bottom: 14 },
        tooltip: { trigger: 'axis' },
        xAxis: { type: 'category', data: (DS.dates || []).slice(-520),
          axisLabel: { show: false }, axisTick: { show: false },
          axisLine: { lineStyle: { color: GRID } } },
        yAxis: { type: 'value', min: -1, max: 1, axisLabel: { color: FAINT, fontSize: 9 },
          splitLine: { lineStyle: { color: GRID } }, axisLine: { show: false } },
        series: [{ name: L[k].split(' · ')[0], type: 'line', data: arr,
          showSymbol: false, connectNulls: true,
          lineStyle: { width: 1.4, color: COLS[i % COLS.length] },
          itemStyle: { color: COLS[i % COLS.length] }, emphasis: { disabled: true },
          markLine: { silent: true, symbol: 'none', animation: false,
            label: { show: false },
            lineStyle: { color: 'rgba(210,59,59,.5)', width: 1, type: 'dashed' },
            data: [{ yAxis: cur }] },
          markPoint: { symbol: 'circle', symbolSize: 5, animation: false,
            label: { show: true, position: 'left', fontSize: 9.5, color: '#26344A', fontWeight: 700,
              formatter: p => (p.value > 0 ? '+' : '') + fmt(p.value, 2) },
            itemStyle: { color: COLS[i % COLS.length], borderColor: '#fff', borderWidth: 1 },
            data: [{ coord: [arr.length - 1, cur], value: cur }] } }],
      });
    });
  }


  /* ---------------- CTA 策略页（复用指数策略模板） ---------------- */
  function renderCTA() {
    const C = W.cta;
    if (!C || !C.backtest) return;
    const st = C.backtest.stats;
    const sig = C.signals || [];
    const longs = sig.filter(r => r.dir === '多' && r.weight > 0);
    const shorts = sig.filter(r => r.dir === '空' && r.weight > 0);
    const sumL = longs.reduce((a, r) => a + r.weight, 0);
    const sumS = shorts.reduce((a, r) => a + r.weight, 0);
    const gross = sumL + sumS;

    const act = $('#cta-act');
    if (act) {
      act.textContent = (longs.length + shorts.length)
        ? '多空双向：' + longs.length + ' 多 · ' + shorts.length + ' 空' : '空仓观望';
      act.className = 'eds-verdict flat';
    }
    const wb = $('#cta-wbar');
    if (wb && gross > 0) {
      const cashW = Math.max(0, 100 - gross);
      wb.innerHTML = '<div class="wbar-track">' +
        (sumL > 0 ? '<div class="wbar-seg" style="width:' + sumL + '%;background:#D23B3B">' + (sumL >= 8 ? '<span>多头 ' + fmt(sumL, 0) + '%</span>' : '') + '</div>' : '') +
        (sumS > 0 ? '<div class="wbar-seg" style="width:' + sumS + '%;background:#0E9F6E"><span>空头 ' + fmt(sumS, 0) + '%</span></div>' : '') +
        (cashW > 3 ? '<div class="wbar-seg" style="width:' + cashW + '%;background:#9AA5B1"><span>闲置 ' + fmt(cashW, 0) + '%</span></div>' : '') +
        '</div>' +
        '<div class="eds-foot wbar-legend" style="margin-top:8px">' +
          '<span style="color:#D23B3B">■</span> 多头 ' + fmt(sumL, 1) + '% · ' +
          '<span style="color:#0E9F6E">■</span> 空头 ' + fmt(sumS, 1) + '% · ' +
          '<span style="color:#9AA5B1">■</span> 闲置 ' + fmt(cashW, 1) + '%</div>';
    }
    const sg = $('#cta-signal');
    if (sg) sg.innerHTML = '<span class="kvl">信号</span><span class="kvv">25 品种扫描 · 多 ' + longs.length + ' / 空 ' + shorts.length + ' · 每周五收盘更新</span>';
    const rk = $('#cta-risk');
    if (rk) { rk.hidden = false; rk.innerHTML = '<span class="kvl">当前敞口</span><span class="kvv">多头 ' +
      fmt(sumL, 1) + '% + 空头 ' + fmt(sumS, 1) + '% · 组合目标波动 ' + C.target_vol + '%</span>'; }
    const dd = $('#cta-hdd');
    if (dd) {
      const cur = (C.backtest && C.backtest.cta) || [];
      let peak = -Infinity, curDd = null;
      cur.forEach(v => { if (v == null) return; const nav = 1 + v; if (nav > peak) peak = nav; });
      const last = cur[cur.length - 1];
      if (last != null && peak > 0) curDd = ((1 + last) / peak - 1) * 100;
      dd.hidden = false;
      dd.innerHTML = '<span class="kvl">回撤幅度</span><span class="kvv">净值距高点 ' + (curDd == null ? '—' : fmtSigned(curDd, 1, '%')) + '</span>';
    }

    const mg = $('#cta-metrics');
    if (mg) {
      const calmar = st.calmar != null ? st.calmar : (st.mdd ? (st.cagr / Math.abs(st.mdd)).toFixed(2) : '—');
      const cell = (k, v) => '<div><div class="mk">' + k + '</div><div class="mv">' + v + '</div></div>';
      mg.innerHTML = '<div class="mrow">' +
        cell('年化收益', fmtSigned(st.cagr, 1, '%')) + cell('夏普比率', fmt(st.sharpe, 2)) +
        cell('最大回撤', fmtSigned(st.mdd, 1, '%')) + cell('卡玛', calmar) +
        cell('Sortino', fmt(st.sortino, 2)) + cell('年化波动', fmt(st.vol, 1) + '%') +
        cell('最长水下', st.max_uw + ' 交易日') + cell('月度胜率', st.month_win + '%') + '</div>';
    }

    const P = C.paper || { nav: 1, history: [] };
    const retP = ((P.nav || 1) - 1) * 100;
    const heldTxt = (longs.length + shorts.length)
      ? longs.concat(shorts).sort((a, b) => b.weight - a.weight).slice(0, 4)
          .map(r => r.sym.split('.')[0] + r.dir + ' ' + r.weight + '%').join(' + ') + ' 等'
      : '当前空仓';
    const strip = $('#cta-pp-strip');
    if (strip) strip.innerHTML = '<div style="display:flex;flex-wrap:wrap;gap:8px 26px;align-items:baseline">' +
      '<span style="font-size:16px;font-weight:700;color:var(--ink)">实盘模拟</span>' +
      '<span style="font-size:16px;font-weight:700;color:var(--ink)">净值 ' + fmt(P.nav || 1, 4) +
      '（<span style="color:' + (retP >= 0 ? UP : DOWN) + '">' + (retP >= 0 ? '+' : '') + retP.toFixed(2) + '%</span>）</span>' +
      '' +
      (P.pending ? '<span style="font-size:12.5px;background:#FFF7E8;color:#8A5A00;border-radius:6px;padding:3px 10px">待执行：' +
        P.pending.exec_date + ' 开盘调仓：' + P.pending.note + '</span>' : '') + '</div>';

    const tr = $('#cta-pp-trades');
    const top8 = longs.concat(shorts).filter(r => r.in_pool).sort((a, b) => (a.rank || 99) - (b.rank || 99));
    if (tr) tr.innerHTML = '<table class="ind-table"><tr><th class="l">执行日</th><th class="l">品种</th><th>方向</th><th>目标权重</th><th>基差率</th></tr>' +
      top8.map(r =>
        '<tr><td class="l">' + (P.pending ? P.pending.exec_date : C.asof) + '</td><td class="l">#' + (r.rank || '—') + ' ' + r.sym + '</td><td>' + r.dir +
        '</td><td>' + r.weight + '%</td><td>' + (r.carry == null ? '—' : fmtSigned(r.carry, 1, '%')) + '</td></tr>').join('') + '</table>';
    const pn = $('#cta-pp-note');
    if (pn) pn.textContent = '周五收盘按综合分优选 前 8 名（单板块最多 2 个、排名缓冲带 +8），下周一开盘价成交；模拟盘逐周结算连续复权收益，暂不计合约乘数取整。';

    const tv = $('#cta-tvol'); if (tv) tv.textContent = C.target_vol + '%';
    const gr = $('#cta-gross'); if (gr) gr.textContent = fmt(gross, 1) + '%';
    const np = $('#cta-npos'); if (np) np.textContent = (longs.length + shorts.length) + ' / 25';
    const hl = $('#cta-hline'); if (hl) hl.textContent = '基差过滤：贴水与趋势同向满仓，升水反向半仓；120 日趋势效率比 < 0.08 震荡市不开新仓。';

    const ar = $('#cta-rank');
    if (ar) {
      ar.innerHTML = sig.map(r => {
        const on = r.in_pool;
        const w = Math.min(50, r.weight * 2.5);
        const isLong = r.dir === '多';
        const bar = on
          ? '<i class="' + (isLong ? 'pos' : 'neg') + '" style="' + (isLong ? 'left:50%;' : 'left:' + (50 - w) + '%;') + 'width:' + w + '%"></i>'
          : '';
        return '<div class="arow' + (on ? ' on' : '') + '"><span class="nm">' + r.sym.split('.')[0] + ' · ' + r.sector + '</span>' +
          '<span class="abar"><u></u>' + bar + '</span>' +
          '<span class="sc">' + (on ? fmt(r.weight, 1) + '%' : '—') + '</span>' +
          '<span class="bd">' + (on ? r.dir : '空仓') + '</span></div>';
      }).join('');
    }

    const cb = $('#cta-contrib');
    if (cb) {
      const secs = {};
      sig.forEach(r => {
        if (!secs[r.sector]) secs[r.sector] = { l: 0, s: 0 };
        if (r.dir === '多') secs[r.sector].l += r.weight;
        if (r.dir === '空') secs[r.sector].s += r.weight;
      });
      cb.innerHTML = '<table class="ind-table" style="max-width:560px"><tr><th class="l">板块</th><th>多头权重</th><th>空头权重</th><th>合计敞口</th></tr>' +
        Object.keys(secs).map(sc => '<tr><td class="l">' + sc + '</td><td style="color:' + UP + '">' + fmt(secs[sc].l, 1) + '%</td>' +
          '<td style="color:' + DOWN + '">' + fmt(secs[sc].s, 1) + '%</td><td>' + fmt(secs[sc].l + secs[sc].s, 1) + '%</td></tr>').join('') + '</table>' +
        '<div class="eds-foot">单板块合计敞口不超过组合总单位的 1/3（组合风控上限）</div>';
    }
    const sw = $('#cta-switches');
    if (sw) sw.innerHTML = '<div class="eds-foot">每周五按综合分优选 前 8 名（单板块≤2），已持有品种跌出前 16 名或趋势转弱才换出；下周一开盘执行。</div>';
    const yr = $('#cta-yearly');
    if (yr && C.backtest.yearly) {
      const yc = v => '<td style="color:' + (v >= 0 ? UP : DOWN) + '">' + fmtSigned(v, 1, '%') + '</td>';
      yr.innerHTML = '<table class="ind-table" style="max-width:560px"><tr><th class="l">年份</th><th>CTA 策略</th><th>50%轮动+50%CTA</th></tr>' +
        C.backtest.yearly.map(r => '<tr><td class="l">' + r.year + '</td>' + yc(r.ret) + yc(r.blend) + '</tr>').join('') + '</table>';
    }
    const cm = $('#cta-method');
    if (cm) cm.innerHTML = C.method + '<br>已知局限：回测按名义权重计算，未按合约乘数取整手数（黄金、原油等单手名义本金较大，小资金需替代工具）；'
      '未模拟涨跌停无法平仓的尾部风险；模拟盘按下周一开盘价成交，历史业绩不代表未来表现。';

    const ec = chart('cta-exposure');
    if (ec) {
      const actRows = longs.concat(shorts).sort((a, b) => a.weight - b.weight).slice(-14);
      ec.setOption({
        animation: false,
        grid: { left: 64, right: 36, top: 16, bottom: 22 },
        tooltip: { trigger: 'axis', valueFormatter: v => fmt(v, 1) + '%' },
        xAxis: { type: 'value', axisLabel: { color: FAINT, fontSize: 10, formatter: '{value}%' },
          splitLine: { lineStyle: { color: GRID } }, axisLine: { show: false } },
        yAxis: { type: 'category', data: actRows.map(r => r.sym.split('.')[0] + r.dir),
          axisLabel: { color: MUTED, fontSize: 10.5 }, axisTick: { show: false }, axisLine: { lineStyle: { color: GRID } } },
        series: [{ name: '组合权重', type: 'bar', barWidth: 10,
          data: actRows.map(r => ({ value: r.weight, itemStyle: { color: r.dir === '多' ? UP : DOWN, borderRadius: 2 } })),
          label: { show: true, position: 'right', fontSize: 10, color: MUTED, formatter: p => fmt(p.value, 1) + '%' },
          emphasis: { disabled: true } }],
      });
    }

    const c = chart('cta-nav');
    if (c && C.dates) {
      const mk = (name, data, color, w) => ({
        name: name, type: 'line', data: data, showSymbol: false, smooth: true,
        lineStyle: { width: w, color: color }, itemStyle: { color: color }, emphasis: { disabled: true } });
      const series = [mk('本策略（多周期+基差风控）', C.backtest.cta, NAVY, 2.2)];
      const sel = { '本策略（多周期+基差风控）': true };
      if (C.backtest.blend50) {
        series.push(mk('50%轮动+50%CTA', C.backtest.blend50, '#C77D2E', 1.7));
        sel['50%轮动+50%CTA'] = true;
      }
      series.push(mk('经典海龟（55 日突破）', C.backtest.classic, '#2F6BFF', 1.1));
      sel['经典海龟（55 日突破）'] = false;
      let xdates = C.dates;
      if ((P.history || []).length > 1) {
        const base = 1 + C.backtest.cta[C.backtest.cta.length - 1];
        const paperData = new Array(xdates.length - 1).fill(null)
          .concat([C.backtest.cta[C.backtest.cta.length - 1]])
          .concat(P.history.slice(1).map(r => +(base * r.nav - 1).toFixed(4)));
        xdates = xdates.concat(P.history.slice(1).map(r => r.d));
        series.push({ name: '实盘模拟', type: 'line', data: paperData, showSymbol: true, symbolSize: 4,
          lineStyle: { width: 3.2, color: '#D23B3B' }, itemStyle: { color: '#D23B3B' }, emphasis: { disabled: true },
          markLine: { silent: true, symbol: 'none', label: { show: true, formatter: '实盘起点', position: 'insideEndTop', rotate: 0, align: 'right', distance: 6, color: '#D23B3B', fontSize: 10 },
            lineStyle: { color: '#D23B3B', type: 'dashed', width: 1 },
            data: [{ xAxis: xdates.length - P.history.slice(1).length - 1 }] } });
        sel['实盘模拟'] = true;
      }
      c.setOption({
        animation: false,
        grid: { left: 42, right: 12, top: 40, bottom: 24 },
        legend: { top: 0, left: 0, itemWidth: 14, itemHeight: 3, itemGap: 22, textStyle: { color: MUTED, fontSize: 12.5 }, selected: sel },
        tooltip: { trigger: 'axis', valueFormatter: v => fmtSigned(v * 100, 1, '%') },
        xAxis: { type: 'category', data: xdates, axisLabel: { show: false }, axisTick: { show: false },
          axisLine: { lineStyle: { color: GRID } } },
        yAxis: { type: 'value', axisLabel: { color: FAINT, fontSize: 10, formatter: v => (v * 100).toFixed(0) + '%' },
          splitLine: { lineStyle: { color: GRID } }, axisLine: { show: false } },
        series: series,
      });
    }
    const ddc = chart('cta-dd');
    if (ddc && C.backtest.cta) {
      let peak = -Infinity;
      const dd = C.backtest.cta.map(v => {
        const nav = 1 + v; peak = Math.max(peak, nav);
        return +((nav / peak - 1) * 100).toFixed(2);
      });
      ddc.setOption({
        animation: false,
        grid: { left: 42, right: 12, top: 8, bottom: 20 },
        tooltip: { trigger: 'axis', valueFormatter: v => fmtSigned(v, 1, '%') },
        xAxis: { type: 'category', data: C.dates, axisLabel: { color: FAINT, fontSize: 10 },
          axisTick: { show: false }, axisLine: { lineStyle: { color: GRID } } },
        yAxis: { type: 'value', max: 0, axisLabel: { color: FAINT, fontSize: 10, formatter: '{value}%' },
          splitLine: { lineStyle: { color: GRID } }, axisLine: { show: false } },
        series: [{ name: '本策略回撤', type: 'line', data: dd, showSymbol: false,
          lineStyle: { width: 1, color: UP }, itemStyle: { color: UP },
          areaStyle: { color: 'rgba(210,59,59,.12)' }, emphasis: { disabled: true } }],
      });
    }
    const cs = $('#cta-stats');
    if (cs) {
      const row = (n, cagr, sh, mdd, vol) => '<tr><td class="l">' + n + '</td><td>' + fmtSigned(cagr, 1, '%') +
        '</td><td>' + fmt(sh, 2) + '</td><td>' + fmtSigned(mdd, 1, '%') + '</td><td>' + (vol == null ? '—' : fmt(vol, 1) + '%') + '</td></tr>';
      const bs = C.blend_stats || {};
      cs.innerHTML = '<table class="ind-table stats-tbl"><tr><th class="l"></th><th>年化</th><th>夏普</th><th>最大回撤</th><th>年化波动</th></tr>' +
        row('本策略（多周期+基差风控）', st.cagr, st.sharpe, st.mdd, st.vol) +
        (bs.cagr != null ? row('50%轮动+50%CTA', bs.cagr, bs.sharpe, bs.mdd, bs.vol) : '') +
        row('经典海龟（55 日突破）', 17.5, 0.80, -46.8, 23.4) + '</table>' +
        '';
    }
    const nt = $('#cta-note');
    if (nt) nt.textContent = '';
  }

  /* ---------------- 股指期权双引擎策略 ---------------- */
  function renderOption() {
    const O = W.option;
    if (!O || !O.stats) return;
    const st = O.stats.combo;
    const pos = O.positions || [];
    const pend = O.pending || [];
    const mon = O.monitors || [];
    const mo = mon.find(m => m.name === '中证1000') || mon[0] || {};

    const act = $('#opt-act');
    if (act) {
      if (pos.length) {
        act.textContent = '持仓中：' + pos.map(p => p.code).join(' + ');
        act.style.fontSize = '34px';
      } else if (pend.length) {
        act.textContent = '明日买入：' + pend.map(p => p.code).join(' + ');
        act.style.fontSize = '36px';
      } else {
        act.textContent = '空仓等待信号';
        act.style.fontSize = '44px';
      }
      act.className = 'eds-verdict flat';
    }
    const wb = $('#opt-wbar');
    if (wb) {
      wb.innerHTML = '<div class="wbar-track">' +
        '<div class="wbar-seg" style="width:5%;background:#0A1830"></div>' +
        '<div class="wbar-seg" style="width:5%;background:#0E9F6E"></div>' +
        '<div class="wbar-seg" style="width:1%;background:#2F6BFF"></div>' +
        '<div class="wbar-seg" style="width:89%;background:#9AA5B1"><span>现金 89%</span></div>' +
        '</div><div class="eds-foot" style="margin-top:6px"><span style="color:#0A1830">■</span> 触发一 5% · <span style="color:#0E9F6E">■</span> 触发二 5% · <span style="color:#2F6BFF">■</span> 触发三 1% · 现金 89% · 单次最大占用 11%</div>';
    }
    const sg = $('#opt-signal');
    if (sg) {
      const fired = mo.reb_fire || mo.fix_fire || mo.lot_fire;
      sg.innerHTML = '<span class="kvl">信号</span><span class="kvv">中证1000：5日 ' + fmtSigned(mo.r5, 1, '%') + ' · 20日 ' +
        fmtSigned(mo.r20, 1, '%') + ' · 分位 ' + fmt(mo.pct250, 1) + '%' +
        (mo.overheat ? ' · <span style="color:' + DOWN + '">高位红线回避</span>' : (fired ? ' · <span style="color:' + UP + '">已触发</span>' : ' · 未触发')) + '</span>';
    }
    const rk = $('#opt-risk');
    if (rk) { rk.textContent = ''; rk.style.display = 'none'; }
    const od = $('#opt-hdd');
    if (od) {
      const cur = (O.curves && O.curves.combo) || [];
      let peak = -Infinity;
      cur.forEach(v => { if (v == null) return; const nav = 1 + v; if (nav > peak) peak = nav; });
      const last = cur[cur.length - 1];
      const curDd = (last != null && peak > 0) ? ((1 + last) / peak - 1) * 100 : null;
      od.hidden = false;
      od.innerHTML = '<span class="kvl">回撤幅度</span><span class="kvv">净值距高点 ' + (curDd == null ? '—' : fmtSigned(curDd, 1, '%')) + '</span>';
    }

    const mg = $('#opt-metrics');
    if (mg) {
      const cell = (k, v, color) => '<div><div class="mk">' + k + '</div><div class="mv"' + (color ? ' style="color:' + color + '"' : '') + '>' + v + '</div></div>';
      mg.innerHTML = '<div class="mrow">' +
        cell('累计收益', fmtSigned(st.total_ret, 1, '%'), st.total_ret >= 0 ? UP : DOWN) +
        cell('赔率 PF', fmt(st.pf, 2)) +
        cell('最大单笔倍数', fmt(st.max_mult, 1) + 'x') +
        cell('最大回撤', fmtSigned(st.mdd, 1, '%'), DOWN) +
        cell('夏普比率', fmt(st.sharpe, 2)) +
        cell('单笔最大亏损', fmtSigned(st.worst_trade, 0, ' 元')) +
        cell('交易笔数', st.n_trades + ' 笔') +
        cell('胜率', fmt(st.win_rate, 0) + '%') + '</div>';
    }

    const P = O.paper || {};
    const retP = ((P.nav || 1) - 1) * 100;
    const stateTxt = pos.length ? '持仓：' + pos.map(p => p.code + ' ' + p.lots + '手').join(' + ')
      : (pend.length ? '待执行：' + pend.map(p => p.code + ' ' + p.lots + '手').join(' + ') : '');
    const strip = $('#opt-pp-strip');
    if (strip) strip.innerHTML = '<div style="display:flex;flex-wrap:wrap;gap:8px 26px;align-items:baseline">' +
      '<span style="font-size:16px;font-weight:700;color:var(--ink)">实盘模拟</span>' +
      '<span style="font-size:16px;font-weight:700;color:var(--ink)">净值 ' + fmt(P.nav || 1, 4) +
      '（<span style="color:' + (retP >= 0 ? UP : DOWN) + '">' + (retP >= 0 ? '+' : '') + retP.toFixed(2) + '%</span>）</span>' +
      '<span class="eds-foot" style="margin:0">' + stateTxt + '</span>' +
      (pend.length ? '<span style="font-size:12.5px;background:#FFF7E8;color:#8A5A00;border-radius:6px;padding:3px 10px">待执行：' +
        pend.map(p => p.exec_note + ' ' + p.code + ' ' + p.lots + ' 手（预算 ' + fmt(p.budget, 0) + ' 元）').join('；') + '</span>' : '') + '</div>';

    const np = $('#opt-npos'); if (np) np.textContent = pos.length + ' 笔';
    const trEl = $('#opt-pp-trades');
    if (trEl) {
      const list = pos.length ? pos.map(p => ({ strat: p.strat, open: p.open_str, code: p.code, K: p.K, lots: p.lots,
        entry: p.entry_px, exit: p.last_px, cost: p.cost, pnl: p.float_pnl, mult: p.last_px / p.entry_px, reason: '持仓中' }))
        : (pend.length ? pend.map(p => ({ strat: p.strat, open: '待买入', code: p.code, K: p.K, lots: p.lots,
          entry: p.px, exit: null, cost: p.budget, pnl: null, mult: null, reason: '待执行' })) : (O.trades || []).slice(0, 5));
      trEl.innerHTML = '<table class="ind-table"><tr><th class="l">策略</th><th class="l">开仓日</th><th class="l">合约</th><th>手数</th><th>买入价</th><th>最新/卖出价</th><th>权利金</th><th>盈亏</th><th>倍数</th><th class="l">状态</th></tr>' +
        list.map(r => '<tr><td class="l">' + r.strat + '</td><td class="l">' + r.open + '</td><td class="l">' + r.code + '</td><td>' + r.lots +
          '</td><td>' + fmt(r.entry, 1) + '</td><td>' + (r.exit == null ? '—' : fmt(r.exit, 1)) + '</td><td>' + fmt(r.cost, 0) +
          '</td><td style="color:' + (r.pnl == null ? MUTED : (r.pnl >= 0 ? UP : DOWN)) + '">' + (r.pnl == null ? '—' : fmtSigned(r.pnl, 0, ' 元')) +
          '</td><td>' + (r.mult == null ? '—' : fmt(r.mult, 2) + 'x') + '</td><td class="l">' + r.reason + '</td></tr>').join('') + '</table>';
    }
    const pn = $('#opt-pp-note');
    if (pn) pn.textContent = pos.length || pend.length ? '信号次日按结算价成交，同一策略同一时刻最多 1 笔持仓。' : '当前无持仓与待执行信号，展示最近 5 笔已平仓交易。';

    const cs = $('#opt-stats');
    if (cs) {
      const ex = O.ex924 || {};
      const row = (n, s, exS, color, bold) => '<tr' + (bold ? ' style="font-weight:700;background:#F8FAFD"' : '') + '>' +
        '<td class="l">' + (color ? '<span style="color:' + color + '">■</span> ' : '') + n + '</td>' +
        '<td>' + fmtSigned(s.total_ret, 1, '%') + '</td>' +
        '<td>' + (exS ? fmtSigned(exS.total_ret, 1, '%') + '（' + fmtSigned(exS.pnl / 10000, 1, '万') + '）' : '—') + '</td>' +
        '<td>' + fmt(s.pf, 2) + '</td><td>' + fmt(s.max_mult, 1) + 'x</td><td>' + fmtSigned(s.mdd, 1, '%') + '</td>' +
        '<td>' + s.n_trades + ' / ' + fmt(s.win_rate, 0) + '%</td></tr>';
      cs.innerHTML = '<table class="ind-table stats-tbl"><tr><th class="l">策略 / 触发方式</th><th>累计收益</th><th>去 9·24 收益(净赚)</th><th>赔率 PF</th><th>最大倍数</th><th>最大回撤</th><th>笔数/胜率</th></tr>' +
        row('边缘策略（组合）', O.stats.combo, ex.combo, null, true) +
        row('触发一 · 短线反弹', O.stats.rebound, ex.rebound, '#0A1830') +
        row('触发二 · 错杀修复', O.stats.panic_fix, ex.panic_fix, '#0E9F6E') +
        row('触发三 · 底部埋伏', O.stats.lottery, ex.lottery, '#2F6BFF') + '</table>' +
        '';
    }
    const nt = $('#opt-note');
    if (nt) nt.textContent = '';
    const cm = $('#opt-method');
    if (cm) cm.innerHTML = O.method;

    const pc = chart('opt-pnl-dist');
    if (pc) {
      const ts = (O.trades || []).slice().reverse();
      pc.setOption({
        animation: false,
        grid: { left: 64, right: 20, top: 24, bottom: 24 },
        tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' },
          formatter: ps => { const r = ts[ps[0].dataIndex]; return r.open + ' ' + r.code + '<br>盈亏：' + fmtSigned(r.pnl, 0, ' 元') + '（' + fmt(r.mult, 2) + 'x）'; } },
        xAxis: { type: 'category', data: ts.map(r => r.open.slice(2, 7)), axisLabel: { color: FAINT, fontSize: 9, interval: 3 },
          axisTick: { show: false }, axisLine: { lineStyle: { color: GRID } } },
        yAxis: { type: 'value', name: '单笔盈亏（元）', nameTextStyle: { color: FAINT, fontSize: 10 },
          axisLabel: { color: FAINT, fontSize: 10, formatter: v => (v / 10000).toFixed(0) + '万' },
          splitLine: { lineStyle: { color: GRID } }, axisLine: { show: false } },
        series: [{ name: '单笔盈亏', type: 'bar', barWidth: '62%',
          data: ts.map(r => ({ value: r.pnl, itemStyle: { color: r.pnl >= 0 ? UP : DOWN, borderRadius: 1 } })), emphasis: { disabled: true } }],
      });
    }

    const monEl = $('#opt-monitor');
    if (monEl) {
      const badge = ok => ok ? '<span style="color:' + UP + ';font-weight:700">已触发</span>' : '<span style="color:' + MUTED + '">未触发</span>';
      monEl.innerHTML = '<table class="ind-table" style="width:100%"><tr><th class="l">标的指数</th><th>最新收盘</th><th>5 日跌幅</th><th>触发一 ≤−6%</th><th>20 日跌幅</th><th>250 日分位</th><th>触发二 20日≤−12% 且 分位≤50%</th><th>触发三 分位≤5% 且 20日≤−5%</th></tr>' +
        mon.map(m => '<tr><td class="l">' + m.name + '</td><td>' + fmt(m.close, 1) + '</td>' +
          '<td style="color:' + (m.r5 <= -6 ? UP : INK) + ';font-weight:' + (m.r5 <= -6 ? '700' : '400') + '">' + fmtSigned(m.r5, 2, '%') + '</td>' +
          '<td>' + badge(m.reb_fire) + '</td><td>' + fmtSigned(m.r20, 2, '%') + '</td>' +
          '<td style="color:' + (m.pct250 <= 5 ? UP : INK) + '">' + fmt(m.pct250, 1) + '%</td>' +
          '<td>' + badge(m.fix_fire) + '</td><td>' + badge(m.lot_fire) + '</td></tr>').join('') + '</table>' +
        '<div class="eds-foot">触发后于次一交易日按结算价买入。高位回避红线（250 日分位 ≥85% 且 60 日涨 ≥30%）：' +
        (mo.overheat ? '<b style="color:' + DOWN + '">当前处于高位区，暂停开仓</b>' : '当前未触发，正常监控。') + '</div>';
    }
    const cmEl = $('#opt-contracts');
    if (cmEl && O.contract_matrix) {
      const cm = O.contract_matrix;
      cmEl.innerHTML = ['中证1000', '沪深300'].map(tgt => {
        const rows = cm.filter(r => r.target === tgt);
        if (!rows.length) return '';
        const h = rows[0];
        return '<div class="eds-sub" style="margin-top:14px">' + tgt + '（' + (tgt === '中证1000' ? 'MO' : 'IO') + '）· 现价 ' + fmt(h.spot, 1) +
          ' · 平值隐波 ' + fmt(h.iv, 1) + '% · 数据 ' + h.asof + '</div>' +
          '<table class="ind-table" style="width:100%;font-size:12.5px"><tr>' +
          '<th class="l">期限</th><th class="l">合约代码</th><th>到期日(剩余)</th><th>行权价(虚值)</th><th>结算价</th><th>单手权利金</th>' +
          '<th>杠杆</th><th>Delta</th><th>盈亏平衡涨幅</th><th>2.5万可买</th><th>5千可买</th><th class="l">策略适配</th></tr>' +
          rows.map(r => {
            const hot = r.fit.indexOf('主力') >= 0 || r.fit.indexOf('彩票') >= 0;
            return '<tr' + (hot ? ' style="background:#F6F9FF"' : '') + '>' +
              '<td class="l">' + r.bucket + '</td><td class="l" style="font-weight:600">' + r.code + '</td>' +
              '<td>' + r.mat.slice(5) + ' (' + r.dte + '天)</td><td>' + fmt(r.K, 0) + ' (' + fmtSigned(r.otm, 1, '%') + ')</td>' +
              '<td>' + fmt(r.px, 1) + '</td><td>' + fmt(r.cost1, 0) + ' 元</td><td>' + fmt(r.lev, 1) + 'x</td>' +
              '<td>' + fmt(r.delta, 2) + '</td><td style="color:' + (r.be <= 8 ? UP : INK) + '">' + fmtSigned(r.be, 2, '%') + '</td>' +
              '<td>' + (r.lots_25k > 0 ? r.lots_25k + ' 手' : '—') + '</td><td>' + (r.lots_5k > 0 ? r.lots_5k + ' 手' : '—') + '</td>' +
              '<td class="l" style="color:' + (hot ? '#1647C7' : MUTED) + ';font-weight:' + (hot ? '600' : '400') + '">' + r.fit + '</td></tr>';
          }).join('') + '</table>';
      }).join('') +
        '<div class="eds-foot">说明：名义杠杆 = 指数现价 ÷ 期权结算价（实际价格弹性 ≈ 名义杠杆 × Delta）；盈亏平衡涨幅 = (行权价 + 权利金) ÷ 现价 − 1（持有到期的保本线，短线交易无需等到该涨幅）；Delta 为 BS 模型估算值。浅蓝底为边缘策略主力价位区（3%~6% 低虚值）。</div>';
    }
    const yr = $('#opt-yearly');
    if (yr) {
      yr.innerHTML = '<table class="ind-table" style="width:100%"><tr><th class="l">年份</th><th>边缘策略收益</th><th>组合盈亏（元）</th><th>触发一 · 短线</th><th>触发二 · 错杀</th><th>触发三 · 埋伏</th></tr>' +
        (O.yearly || []).map(r => '<tr><td class="l">' + r.year + '</td><td style="color:' + (r.ret >= 0 ? UP : DOWN) + '">' + fmtSigned(r.ret, 1, '%') +
          '</td><td>' + fmtSigned(r.pnl, 0) + '</td><td>' + fmtSigned(r.reb, 0) + '</td><td>' + fmtSigned(r.fix, 0) + '</td><td>' + fmtSigned(r.lot, 0) + '</td></tr>').join('') + '</table>';
    }
    const trd = $('#opt-trades');
    if (trd) {
      trd.innerHTML = '<table class="ind-table" style="width:100%"><tr><th class="l">触发方式</th><th class="l">开仓日</th><th class="l">平仓日</th><th class="l">合约</th><th>手数</th><th>买入价</th><th>卖出价</th><th>权利金</th><th>盈亏</th><th>倍数</th><th class="l">退出原因</th></tr>' +
        (O.trades || []).map(r => '<tr><td class="l">' + r.strat + '</td><td class="l">' + r.open + '</td><td class="l">' + r.close + '</td><td class="l">' + r.code +
          '</td><td>' + r.lots + '</td><td>' + fmt(r.entry, 1) + '</td><td>' + fmt(r.exit, 1) + '</td><td>' + fmt(r.cost, 0) +
          '</td><td style="color:' + (r.pnl >= 0 ? UP : DOWN) + '">' + fmtSigned(r.pnl, 0) + '</td><td>' + fmt(r.mult, 2) + 'x</td><td class="l">' + r.reason + '</td></tr>').join('') + '</table>';
    }

    const c = chart('opt-nav');
    if (c && O.dates) {
      const mk = (name, data, color, w) => ({
        name: name, type: 'line', data: data, showSymbol: false, smooth: false,
        lineStyle: { width: w, color: color }, itemStyle: { color: color }, emphasis: { disabled: true } });
      const comboLine = mk('边缘策略（组合）', O.curves.combo, NAVY, 2.4);
      comboLine.endLabel = { show: true, formatter: p => fmtSigned(p.value * 100, 0, '%'), color: NAVY, fontSize: 11, fontWeight: 700, distance: 6 };
      const series = [comboLine,
        mk('触发一 · 短线急跌反弹', O.curves.rebound, '#5B6979', 1.5),
        mk('触发二 · 急跌错杀修复', O.curves.panic_fix, '#0E9F6E', 1.6),
        mk('触发三 · 底部低虚值埋伏', O.curves.lottery, '#2F6BFF', 1.6)];
      c.setOption({
        animation: false,
        grid: { left: 48, right: 52, top: 40, bottom: 24 },
        legend: { top: 0, left: 0, itemWidth: 14, itemHeight: 3, itemGap: 22, textStyle: { color: MUTED, fontSize: 12.5 } },
        tooltip: { trigger: 'axis', valueFormatter: v => fmtSigned(v * 100, 1, '%') },
        xAxis: { type: 'category', data: O.dates, axisLabel: { show: false }, axisTick: { show: false }, axisLine: { lineStyle: { color: GRID } } },
        yAxis: { type: 'value', axisLabel: { color: FAINT, fontSize: 10, formatter: v => (v * 100).toFixed(0) + '%' },
          splitLine: { lineStyle: { color: GRID } }, axisLine: { show: false } },
        series: series,
      });
    }
    const ddc = chart('opt-dd');
    if (ddc && O.curves.combo) {
      let peak = -Infinity;
      const dd = O.curves.combo.map(v => {
        const nav = 1 + v; peak = Math.max(peak, nav);
        return +((nav / peak - 1) * 100).toFixed(2);
      });
      ddc.setOption({
        animation: false,
        grid: { left: 48, right: 14, top: 8, bottom: 20 },
        tooltip: { trigger: 'axis', valueFormatter: v => fmtSigned(v, 1, '%') },
        xAxis: { type: 'category', data: O.dates, axisLabel: { color: FAINT, fontSize: 10 }, axisTick: { show: false }, axisLine: { lineStyle: { color: GRID } } },
        yAxis: { type: 'value', max: 0, axisLabel: { color: FAINT, fontSize: 10, formatter: '{value}%' },
          splitLine: { lineStyle: { color: GRID } }, axisLine: { show: false } },
        series: [{ name: '组合回撤', type: 'line', data: dd, showSymbol: false,
          lineStyle: { width: 1, color: UP }, itemStyle: { color: UP },
          areaStyle: { color: 'rgba(210,59,59,.12)' }, emphasis: { disabled: true } }],
      });
    }

    const ic = chart('opt-idx-chart');
    if (ic && O.idx_series) {
      const IS = O.idx_series;
      const zones = [];
      let zStart = null;
      IS.low_zone.forEach((v, i) => {
        if (v && zStart === null) zStart = IS.dates[i];
        if ((!v || i === IS.low_zone.length - 1) && zStart !== null) {
          zones.push([{ xAxis: zStart }, { xAxis: IS.dates[i] }]);
          zStart = null;
        }
      });
      const mkPt = r => ({ value: [r.d, r.px], m: r });
      const buysReb = IS.markers.filter(r => r.side === 'buy' && r.strat === '触发一·短线').map(mkPt);
      const buysFix = IS.markers.filter(r => r.side === 'buy' && r.strat === '触发二·错杀').map(mkPt);
      const buysLot = IS.markers.filter(r => r.side === 'buy' && r.strat === '触发三·埋伏').map(mkPt);
      const sells = IS.markers.filter(r => r.side === 'sell').map(mkPt);
      ic.setOption({
        animation: false,
        grid: { left: 48, right: 16, top: 36, bottom: 28 },
        legend: { top: 0, left: 0, itemWidth: 10, itemHeight: 8, textStyle: { color: MUTED, fontSize: 10.5 } },
        tooltip: {
          trigger: 'item', backgroundColor: '#fff', borderColor: '#E5EBF3', borderWidth: 1,
          padding: [10, 14], textStyle: { color: INK, fontSize: 12 }, extraCssText: 'max-width:340px;white-space:normal;',
          formatter: p => {
            const m = p.data && p.data.m;
            if (!m) {
              const idx = IS.dates.indexOf(p.value[0]);
              const low = idx >= 0 && IS.low_zone[idx];
              return '<b>' + p.value[0] + '</b> 收盘 ' + fmt(p.value[1], 1) + (low ? '<br><span style="color:#2F6BFF">处于一年分位 ≤5% 底部埋伏区</span>' : '');
            }
            const sideTxt = m.side === 'buy' ? '买入开仓' : '平仓卖出';
            const dt = m.side === 'buy' ? ('平仓日 ' + m.close_d) : ('开仓日 ' + m.open_d);
            return '<b>' + m.strat + ' · ' + sideTxt + '</b><br><span style="color:' + MUTED + '">' + m.d + ' · ' + dt + '</span>' +
              '<br>合约：<b>' + m.code + '</b> × ' + m.lots + ' 手' +
              '<br>指数点位 ' + fmt(m.px, 1) + ' · 权利金 ' + fmt(m.cost, 0) + ' 元' +
              '<br>单笔盈亏：<b style="color:' + (m.pnl >= 0 ? UP : DOWN) + '">' + fmtSigned(m.pnl, 0, ' 元') + '</b>（' + fmt(m.mult, 2) + 'x）';
          },
        },
        xAxis: { type: 'time', axisLabel: { color: FAINT, fontSize: 10 }, axisLine: { lineStyle: { color: GRID } }, splitLine: { show: false } },
        yAxis: { type: 'value', scale: true, axisLabel: { color: FAINT, fontSize: 10 },
          splitLine: { lineStyle: { color: GRID } }, axisLine: { show: false } },
        dataZoom: [{ type: 'inside' }],
        series: [
          { name: '中证1000', type: 'line', data: IS.dates.map((d, i) => [d, IS.close[i]]), showSymbol: false, z: 1,
            lineStyle: { width: 1.4, color: 'rgba(10,24,48,.55)' }, itemStyle: { color: 'rgba(10,24,48,.55)' },
            markArea: { silent: true, itemStyle: { color: 'rgba(47,107,255,0.08)' }, label: { show: false }, data: zones } },
          { name: '触发一 · 短线买入', type: 'scatter', symbol: 'triangle', symbolSize: 10, symbolOffset: [-7, -9], z: 3,
            data: buysReb, itemStyle: { color: UP, borderColor: '#fff', borderWidth: 1 } },
          { name: '触发二 · 错杀买入', type: 'scatter', symbol: 'rect', symbolSize: 9, symbolOffset: [0, -12], z: 3,
            data: buysFix, itemStyle: { color: '#0E9F6E', borderColor: '#fff', borderWidth: 1 } },
          { name: '触发三 · 埋伏买入', type: 'scatter', symbol: 'diamond', symbolSize: 11, symbolOffset: [7, -9], z: 3,
            data: buysLot, itemStyle: { color: GOLD, borderColor: '#fff', borderWidth: 1 } },
          { name: '平仓卖出', type: 'scatter', symbol: 'circle', symbolSize: 7, symbolOffset: [0, 9], z: 2,
            data: sells, itemStyle: { color: p => (p.data.m.pnl >= 0 ? UP : DOWN), borderColor: '#fff', borderWidth: 1.2 } },
        ],
      });
    }
    const inote = $('#opt-idx-note');
    if (inote && O.idx_series) {
      const nb = O.idx_series.markers.filter(r => r.side === 'buy' && r.strat === '触发一·短线').length;
      const nf = O.idx_series.markers.filter(r => r.side === 'buy' && r.strat === '触发二·错杀').length;
      const nl = O.idx_series.markers.filter(r => r.side === 'buy' && r.strat === '触发三·埋伏').length;
      inote.textContent = '';
    }
    const sgEl = $('#opt-surge924');
    if (sgEl && O.surge_924) {
      sgEl.innerHTML = '<table class="ind-table" style="width:100%;margin-bottom:10px"><tr><th class="l" style="white-space:nowrap">指数</th><th style="white-space:nowrap">样本起点</th><th style="white-space:nowrap">低位20日涨≥25%</th><th style="white-space:nowrap">10日涨≥30%</th><th style="white-space:nowrap">10日涨≥35%(9·24级)</th><th class="l">低位大涨发生时间</th></tr>' +
        O.surge_924.map(r => '<tr><td class="l">' + r.name + '</td><td>' + r.start + '</td><td><b>' + r.n_low_20_25 + ' 次</b></td>' +
          '<td>' + r.n_10_30 + ' 次</td><td style="color:' + (r.n_10_35 > 0 ? UP : MUTED) + ';font-weight:700">' + r.n_10_35 + ' 次</td>' +
          '<td class="l" style="font-size:12px;color:' + MUTED + '">' + r.low_events.join('、') + '</td></tr>').join('') + '</table>';
    }
  }

  /* ---------------- 实盘模拟（信息条 + 成交记录） ---------------- */
  function renderPaper() {
    const P = W.paper;
    const strip = $('#pp-strip');
    if (!strip) return;
    if (!P) { strip.innerHTML = ''; return; }
    const nv = P.nav || 1;
    const ret = (nv - 1) * 100;
    let h = '<div style="display:flex;flex-wrap:wrap;gap:8px 26px;align-items:baseline">' +
      '<span style="font-size:16px;font-weight:700;color:var(--ink)">实盘模拟</span>' +
      '<span style="font-size:16px;font-weight:700;color:var(--ink)">净值 ' + fmt(nv, 4) +
      '（<span style="color:' + (ret >= 0 ? UP : DOWN) + '">' + (ret >= 0 ? '+' : '') + ret.toFixed(2) + '%</span>）</span>' +
      '';
    if (P.pending) {
      h += '<span style="font-size:12.5px;background:#FFF7E8;color:#8A5A00;border-radius:6px;padding:3px 10px">待执行：' +
        P.pending.exec_date + ' 开盘调仓：' + P.pending.note + '</span>';
    }
    h += '</div>';
    strip.innerHTML = h;
    const tr = $('#pp-trades');
    if (tr) {
      tr.innerHTML = (P.trades || []).length
        ? '<table class="ind-table"><tr><th class="l">日期</th><th class="l">方向</th><th class="l">标的</th><th>成交价</th><th>份额</th></tr>' +
          P.trades.slice().reverse().map(x => '<tr><td class="l">' + x.d + '</td><td class="l">' + x.side +
            '</td><td class="l">' + x.name + '</td><td>' + x.px + '</td><td>' + fmt(x.shares, 0) + '</td></tr>').join('') + '</table>'
        : '<div class="eds-foot">尚无成交记录</div>';
    }
    const nt = $('#pp-note');
    if (nt) nt.textContent = P.method;
  }

  function renderGoldDoc() {
    renderMetalDoc(W.gold, 'gold', c =>
      '<tr><td class="l">双因子对照</td><td>配置 ' + ((c.alloc > 0 ? '+' : '') + fmt(c.alloc, 2)) +
      ' · 交易 ' + ((c.trade > 0 ? '+' : '') + fmt(c.trade, 2)) + ' · 边际' + (c.mom_up ? '上行' : '下行') +
      (c.overheat ? ' · <b>过热</b>' : '') + '</td></tr>');
  }
  function renderSilverDoc() {
    renderMetalDoc(W.silver, 'silver', c =>
      '<tr><td class="l">金银比（高=白银相对便宜）</td><td>' + fmt(c.ratio, 1) + '</td></tr>');
  }

  /* ---------------- 商品页（黄金/白银六维评分） ---------------- */
  let gMetal = 'gold';
  function renderGoods(sub) {
    if (sub === 'silver' || sub === 'gold') gMetal = sub;
    $$('#goods-tabs .seg-btn').forEach(b => b.classList.toggle('on', b.dataset.gmetal === gMetal));
    const gg = $('#goods-gold'), gs = $('#goods-silver');
    if (gg) gg.hidden = gMetal !== 'gold';
    if (gs) gs.hidden = gMetal !== 'silver';
    const ttl = $('#goods-title');
    if (ttl) ttl.textContent = '当前定位';
    if (gMetal === 'gold') renderGoldDoc(); else renderSilverDoc();
  }
  $$('#goods-tabs .seg-btn').forEach(b => b.addEventListener('click', () => {
    if (b.disabled || !b.dataset.gmetal) return;
    location.hash = '#goods/' + b.dataset.gmetal;
  }));

  function renderPhase() {
    const P = W.phase;
    if (!P || !P.indices) return;
    const chips = $('#ph-chips');
    if (chips) {
      chips.innerHTML = P.indices.map(it =>
        '<button class="chip-btn' + (it.key === pIdx ? ' on' : '') + '" data-pidx="' + it.key + '">' + it.name + '</button>').join('');
      chips.querySelectorAll('button').forEach(b => b.addEventListener('click', () => {
        pIdx = b.dataset.pidx;
        renderPhase();
      }));
    }
    const it = P.indices.find(x => x.key === pIdx) || P.indices[0];
    if (!it) return;
    if ($('#ph-kicker')) $('#ph-kicker').textContent = '市场定位 · ' + it.name + ' · 周度';
    const MC = { '牛市': UP, '熊市': DOWN, '震荡市': '#8A97A8' };
    const color = MC[it.main] || NAVY;
    const pm = $('#ph-main');
    if (pm) { pm.textContent = it.main; pm.style.background = color; }
    const ps = $('#ph-sub');
    if (ps) { ps.textContent = it.sub; ps.style.color = color; }
    const hs = it.hist_sub || {};
    if ($('#ph-dur')) {
      // 明确口径：「已持续 X 周」= 当前子状态的持续周数，不是整段熊市
      $('#ph-dur').textContent = '「' + (it.sub || '当前状态') + '」已持续 ' + it.weeks + ' 周 · 该状态历史均 ' +
        (hs.avg_w || '—') + ' 周（' + (hs.n || 0) + ' 段）';
    }
    // 补一行整段口径，避免与下方「历轮熊市走势」图（整段熊市）打架
    const bp = $('#ph-bear');
    if (bp) {
      const cy = it.cycles || [];
      const cur = cy.find(c => c.current);
      const past = cy.filter(c => !c.current && c.weeks);
      if (cur && past.length) {
        const ws = past.map(c => c.weeks).sort((a, b) => a - b);
        const lo = ws[0], hi = ws[ws.length - 1], med = ws[Math.floor(ws.length / 2)];
        const cmp = cur.weeks >= med ? '已超过历轮中位 ' : '距历轮中位还有 ';
        bp.textContent = '本轮熊市（自 ' + cur.start + ' 高点）已 ' + cur.weeks + ' 周 · 历轮 ' + lo + '–' + hi +
          ' 周（中位 ' + med + '）· ' + cmp + Math.abs(cur.weeks - med) + ' 周';
        bp.hidden = false;
      } else {
        bp.hidden = true;
      }
    }
    // 用一句人话把结论说清楚（回答「那我该怎么办」）
    const pc0 = $('#ph-concl');
    if (pc0) {
      const w = it.weeks || 0, avg = hs.avg_w || 0;
      const ratio = avg ? w / avg : 1;
      let txt = '', cls = '';
      if (it.main === '熊市') {
        if (ratio >= 0.8) { txt = '已接近历史平均持续期，但熊市见底要靠价格确认，现在仍偏防御，别提前抢跑。'; cls = 'warn'; }
        else { txt = '距离历史平均持续期还有空间，倾向防御，等价格与成交量给出转向信号。'; cls = ''; }
      } else if (it.main === '牛市') {
        if (ratio >= 1) { txt = '已超过历史平均持续期，注意过热与回撤风险，可逐步兑现。'; cls = 'warn'; }
        else { txt = '仍在历史平均持续期内，可持股，但要盯住动量与成交热度是否转弱。'; cls = ''; }
      } else {
        txt = '方向不明，先看信号（趋势与成交）再做仓位决定。';
      }
      pc0.textContent = txt;
      pc0.className = 'ph-concl ' + cls;
    }
    const pg = $('#ph-prog');
    if (pg && hs.avg_w) {
      const maxW = Math.max((hs.p75_w || hs.avg_w) * 1.25, it.weeks * 1.15);
      const pc = v => Math.min(100, v / maxW * 100);
      pg.innerHTML =
        '<div class="pp-track"><div class="pp-band" style="left:' + pc(hs.p25_w || 0) + '%;width:' +
        Math.max(0, pc(hs.p75_w || 0) - pc(hs.p25_w || 0)) + '%"></div>' +
        '<div class="pp-avg" style="left:' + pc(hs.avg_w) + '%"></div>' +
        '<div class="pp-dot" style="left:' + pc(it.weeks) + '%;background:' + color + '"></div></div>' +
        '<div class="pp-lbl"><span>0</span><span class="pp-lbl-r">灰带=历史中间 50%（' + (hs.p25_w || '—') + '–' + (hs.p75_w || '—') + ' 周）· 竖线=均值 ' + hs.avg_w + ' 周</span></div>';
    }
    const hist = $('#ph-hist');
    if (hist) {
      const r = (n, d) => !d ? '' : '<tr><td class="l">' + n + '</td><td>' + d.n + '</td><td>' + d.avg_w +
        '</td><td>' + fmtSigned(d.mean_ret, 1, '%') + '</td><td>' + fmtSigned(d.med_dd, 1, '%') +
        '</td><td>' + (d.med_fwd == null ? '—' : fmtSigned(d.med_fwd, 1, '%')) + '</td></tr>';
      hist.innerHTML = '<table class="ind-table"><tr><th class="l">阶段</th><th>历史段数</th><th>平均持续(周)</th>' +
        '<th>这段平均涨跌</th><th>最深回撤中位</th><th>之后半年中位</th></tr>' +
        r('同一子状态「' + it.sub + '」', it.hist_sub) + r('同一大类「' + it.main + '」', it.hist_main) + '</table>';
    }
    const lag = $('#ph-lag');
    if (lag) {
      const sn = it.sens || {};
      const same = sn['±2%'] === sn['±3%'] && sn['±3%'] === sn['±5%'];
      lag.textContent = '判定滞后顶/底 4–8 周 · 切换需连续 2 周确认 · ±2%/3%/5% 阈值下均为「' + (sn['±3%'] || '—') + '」' +
        (same ? '' : '（注意：对阈值敏感）');
    }
    const gz = $('#ph-gauges');
    if (gz && it.gauges) {
      gz.innerHTML = it.gauges.map(g => {
        const hot = g.pct != null && (g.pct <= 20 || g.pct >= 80);
        const pos = g.pct == null ? '' : (g.pct >= 70 ? '偏高' : g.pct <= 30 ? '偏低' : '');
        const short = String(g.name || '').replace(/（[^）]*）/g, '');
        return '<div class="gauge-row"><span class="gk"><i class="gk-l">' + g.name + '</i><i class="gk-s">' + short + '</i></span>' +
          '<span class="gbar"><i class="' + (hot ? 'hot' : '') + '" style="width:' + (g.pct || 0) + '%"></i></span>' +
          '<span class="gv' + (hot ? ' hot' : '') + '"><b class="gvnum">' + (g.pct == null ? '—' : g.pct + '%') +
          '</b><em class="gpos">' + pos + '</em></span></div>';
      }).join('');
    }
    // 指标历史走势（展开时渲染）
    const gdoc = $('#ph-gdoc');
    if (gdoc && !gdoc.hidden) {
      const gb = $('#ph-gcharts');
      gb.innerHTML = it.gauges.map((g, i) =>
        '<div class="gchart-box"><div class="gchart-t">' + g.name + ' · 当前分位 <b>' + (g.pct == null ? '—' : g.pct + '%') + '</b></div>' +
        '<div class="chart" id="ph-gc-' + i + '" style="height:130px"></div></div>').join('');
      it.gauges.forEach((g, i) => {
        const cc = chart('ph-gc-' + i);
        if (!cc) return;
        const dts = g.gdates || it.gdates || [];
        cc.setOption({
          animation: false,
          grid: { left: 44, right: 14, top: 8, bottom: 18 },
          tooltip: { trigger: 'axis', textStyle: { fontSize: 11 } },
          xAxis: { type: 'category', data: dts, axisLabel: { color: FAINT, fontSize: 9.5, hideOverlap: true },
            axisTick: { show: false }, axisLine: { lineStyle: { color: GRID } } },
          yAxis: { type: 'value', scale: true, axisLabel: { color: FAINT, fontSize: 9.5 },
            splitLine: { lineStyle: { color: GRID } }, axisLine: { show: false } },
          series: [{ type: 'line', data: g.hist, showSymbol: false,
            lineStyle: { width: 1.4, color: NAVY }, itemStyle: { color: NAVY },
            areaStyle: { color: 'rgba(10,24,48,.05)' },
            markLine: { silent: true, symbol: 'none',
              lineStyle: { color: UP, type: 'dashed', width: 1 },
              label: { formatter: '当前', color: UP, fontSize: 9.5 },
              data: [{ yAxis: g.cur }] } }],
        });
      });
      if ($('#ph-grule')) $('#ph-grule').textContent = P.rule;
    }

    // —— 历轮同类区间走势（左图）——
    const WL = { w1: '1 周', m1: '1 个月', m3: '3 个月' };
    const cyEl = $('#ph-cycles');
    if (cyEl && it.cycles) {
      const cyc = it.cycles;
      const cc = chart('ph-cycles');
      if (cc) {
        const MC2 = { '牛市': UP, '熊市': DOWN, '震荡市': '#8A97A8' };
        const series = cyc.map((cy, i) => ({
          name: cy.current
            ? '本轮（' + cy.start + ' 起 · ' + cy.weeks + ' 周 · ' + fmtSigned(cy.ret, 0, '%') + '）'
            : cy.start + ' · ' + cy.weeks + ' 周 · ' + fmtSigned(cy.ret, 0, '%'),
          type: 'line', showSymbol: false, smooth: true, z: cy.current ? 8 : 2,
          data: cy.path.map((v, k) => [k, v]),
          lineStyle: cy.current
            ? { width: 3.4, color: MC2[it.main] || NAVY }
            : { width: 1, color: 'rgba(10,24,48,' + (0.14 + i * 0.03) + ')' },
          itemStyle: { color: cy.current ? (MC2[it.main] || NAVY) : 'rgba(10,24,48,.35)' },
          endLabel: cy.current ? {
            show: true, formatter: p => '本轮 ' + fmtSigned(p.value[1], 1, '%'),
            color: MC2[it.main] || NAVY, fontWeight: 700, fontSize: 11.5, distance: 6 } : undefined,
          emphasis: { focus: 'series' },
        }));
        cc.setOption({
          animation: false,
          title: { text: '区间累计收益（%，从区间起点归零）', right: 8, top: 4,
            textStyle: { color: FAINT, fontSize: 10.5, fontWeight: 400 } },
          grid: { left: 44, right: 16, top: 56, bottom: 26 },
          legend: { top: 0, left: 0, width: '58%', itemWidth: 12, itemHeight: 2, type: 'scroll',
            textStyle: { color: MUTED, fontSize: 10 }, pageTextStyle: { color: MUTED } },
          tooltip: { trigger: 'axis', backgroundColor: '#fff', borderColor: '#E5EBF3', borderWidth: 1,
            textStyle: { color: INK, fontSize: 12 },
            formatter: ps => {
              let h = '<b>区间第 ' + ps[0].value[0] + ' 周</b>';
              ps.forEach(p => { if (p.value[1] != null) h += '<br>' + p.marker + p.seriesName + ' ' + fmtSigned(p.value[1], 1, '%'); });
              return h;
            } },
          xAxis: { type: 'value', min: 0, axisLabel: { color: FAINT, fontSize: 10.5, formatter: '第{value}周' },
            splitLine: { show: false }, axisLine: { lineStyle: { color: GRID } } },
          yAxis: { type: 'value', axisLabel: { color: FAINT, fontSize: 10, formatter: '{value}%' },
            splitLine: { lineStyle: { color: GRID } }, axisLine: { show: false } },
          series: series,
        });
      }
      const cyt = $('#ph-cy-t');
      if (cyt) cyt.textContent = '历轮熊市走势 · 2005 年以来（5 轮历史熊市 + 本轮）';
    }

    // —— 历史走势对比（右图，日频，按所选区间，0 点连续）——
    const A = (it.analog || {})[pWin];
    const c = chart('ph-analog');
    if (c && A) {
      const N = A.L;
      const unit = '日';
      const empty = !(A.hist || []).length;
      const series = [];
      (A.hist || []).slice(0, 3).forEach(h => {
        series.push({ name: 'h', type: 'line', showSymbol: false, silent: true, z: 1,
          data: h.past.map((v, i) => [i - N + 1, v]),
          lineStyle: { width: 1, color: 'rgba(10,24,48,.18)' }, itemStyle: { color: 'rgba(10,24,48,.18)' } });
        series.push({ name: 'hf', type: 'line', showSymbol: false, silent: true, z: 1,
          data: [[0, 0]].concat(h.fwd.map((v, i) => [i + 1, v])),
          lineStyle: { width: 1, color: 'rgba(210,59,59,.16)' }, itemStyle: { color: 'rgba(210,59,59,.16)' } });
      });
      const med = [];
      for (let k = 0; k < N; k++) {
        const vs = (A.hist || []).map(h => h.fwd[k]).sort((a, b) => a - b);
        med.push(vs.length ? vs[Math.floor(vs.length / 2)] : null);
      }
      series.push({ name: '后续中位', type: 'line', showSymbol: false, z: 5,
        data: [[0, 0]].concat(med.map((v, i) => [i + 1, v])),
        lineStyle: { width: 2.4, color: UP }, itemStyle: { color: UP },
        endLabel: { show: !empty, formatter: p => (p.value[1] > 0 ? '+' : '') + Number(p.value[1]).toFixed(1) + '%',
          color: UP, fontWeight: 700, fontSize: 11, distance: 6 } });
      series.push({ name: it.name, type: 'line', showSymbol: false, z: 6,
        data: A.cur.map((v, i) => [i - N + 1, v]),
        lineStyle: { width: 2.6, color: NAVY }, itemStyle: { color: NAVY },
        markLine: { silent: true, symbol: 'none', label: { show: false },
          lineStyle: { color: 'rgba(10,24,48,.25)', type: 'dashed' }, data: [{ xAxis: 0 }] } });
      c.setOption({
        animation: false,
        title: empty
          ? { text: '该区间无相似度 ≥80% 的历史段', left: 'center', top: 'middle',
              textStyle: { color: FAINT, fontSize: 13, fontWeight: 400 } }
          : { text: '过去' + ({ w1: '1 周', m1: '1 个月', m3: '3 个月' })[pWin] + ' ' +
                (A.cur[0] < 0 ? '+' : '') + (-A.cur[0]).toFixed(1) + '%  ·  相对现在的累计涨跌（%）',
              right: 56, top: 6,
              textStyle: { color: FAINT, fontSize: 10.5, fontWeight: 400 } },
        grid: { left: 46, right: 56, top: 30, bottom: 28 },
        legend: { top: 0, left: 0, itemWidth: 14, itemHeight: 2, textStyle: { color: MUTED, fontSize: 10.5 },
          data: [it.name, '后续中位'] },
        tooltip: { trigger: 'axis', backgroundColor: '#fff', borderColor: '#E5EBF3', borderWidth: 1,
          textStyle: { color: INK, fontSize: 12 },
          formatter: ps => {
            const x = ps[0].value[0];
            let h = '<b>' + (x === 0 ? '现在' : x < 0 ? '过去第 ' + (-x) + ' ' + unit : '后续第 ' + x + ' ' + unit) + '</b>';
            ps.forEach(p => {
              if (p.seriesName !== 'h' && p.seriesName !== 'hf' && p.value[1] != null)
                h += '<br>' + p.marker + p.seriesName + ' ' + fmtSigned(p.value[1], 1, '%');
            });
            return h;
          } },
        xAxis: { type: 'value', min: -N, max: N, axisLabel: { color: FAINT, fontSize: 10.5,
          formatter: v => v === 0 ? '现在' : (v < 0 ? v + unit : '+' + v + unit) },
          splitLine: { show: false }, axisLine: { lineStyle: { color: GRID } } },
        yAxis: { type: 'value', axisLabel: { color: FAINT, fontSize: 10, formatter: '{value}%' },
          splitLine: { lineStyle: { color: GRID } }, axisLine: { show: false } },
        series: series,
      });
    }
    // 增量检验小表：形态匹配 vs 只知道大类
    const eg = $('#ph-edge');
    if (eg) {
      const e = it.edge;
      if (e) {
        const diff = e.sim_med - e.base_med;
        eg.innerHTML = '<table class="ind-table" style="max-width:640px;margin-top:16px"><tr><th class="l">形态匹配有没有用？· 后续 3 个月（63 个交易日）</th>' +
          '<th>段数</th><th>收益中位</th><th>上涨概率</th></tr>' +
          '<tr><td class="l">形态相似段（上图灰线）</td><td>' + e.sim_n + '</td><td>' + fmtSigned(e.sim_med, 1, '%') + '</td><td>' + e.sim_win + '%</td></tr>' +
          '<tr><td class="l">全部同「' + it.main + '」区间段首（不看形态）</td><td>' + e.base_n + '</td><td>' + fmtSigned(e.base_med, 1, '%') + '</td><td>' + e.base_win + '%</td></tr></table>' +
          '<div class="eds-foot">增量 ' + fmtSigned(diff, 1, ' pp') + '：' +
          (diff > 1 ? '形态比"只知道处于' + it.main + '"多提供了信息'
            : diff < -1 ? '形态反而更差，勿过度解读'
            : '形态无显著增量') + ' · 口径：同一大类 · 63 个交易日</div>';
      } else {
        eg.innerHTML = '';
      }
    }
    if ($('#ph-an-note')) {
      const hh = ((A || {}).hist || []);
      const sims = hh.map(h => h.sim).filter(v => v != null);
      const avg = sims.length ? (sims.reduce((a, b) => a + b, 0) / sims.length * 100).toFixed(0) : '—';
      const lo = sims.length ? (Math.min.apply(null, sims) * 100).toFixed(0) : '—';
      $('#ph-an-note').textContent = '相似段 ' + hh.length + ' 个 · 平均相似度 ' + avg + '% · 均以"现在"为 0 点 · 历史相似不代表未来重复';
    }
    const fw = $('#ph-fwd');
    if (fw && it.fwd) {
      const row = (label, d) => !d ? '' : '<tr><td class="l">' + label + '</td><td>' + fmtSigned(d.med, 1, '%') +
        '</td><td>' + fmtSigned(d.mean, 1, '%') + '</td><td>' + d.win + '%</td>' +
        '<td>' + fmtSigned(d.p25, 1, '%') + ' ~ ' + fmtSigned(d.p75, 1, '%') + '</td>' +
        '<td>' + fmtSigned(d.p10, 1, '%') + ' ~ ' + fmtSigned(d.p90, 1, '%') + '</td><td>' + d.n + '</td></tr>';
      fw.innerHTML = '<table class="ind-table"><tr><th class="l">后续（同「' + it.sub + '」每段取段首一个观测）</th>' +
        '<th>中位</th><th>均值</th><th>上涨概率</th><th>中间 50% 区间</th><th>中间 80% 区间</th><th>独立段数</th></tr>' +
        row('1 周', it.fwd.w1) + row('1 个月（4 周）', it.fwd.m1) + row('3 个月（13 周）', it.fwd.m3) + '</table>' +
        '<div class="eds-foot">每段只取段首一个观测，避免重叠样本虚增。</div>';
    }

    // 阶段时间带
    const band = $('#ph-band');
    if (band && it.band) {
      const BC = { '牛市': '#D23B3B', '熊市': '#0E9F6E', '震荡市': '#C9CFD8' };
      const DEEP = { '趋势上行': 1, '底部修复': 1, '趋势修复': 1 };
      band.innerHTML = '<div class="hs-row" style="height:18px">' + it.band.map(w => {
        const cc = BC[w.m] || '#C9CFD8';
        return '<i style="background:' + cc + ';opacity:' + (DEEP[w.s] ? 1 : 0.45) + '" title="' + w.d + ' ' + w.m + '·' + w.s + '"></i>';
      }).join('') + '</div>';
      const lg = $('#ph-legend');
      if (lg) lg.innerHTML = Object.keys(BC).map(k =>
        '<span><i style="background:' + BC[k] + '"></i>' + k + '</span>').join('') +
        '<span style="color:var(--faint)">深色=强势子状态，浅色=弱势子状态 · ' + it.name + '</span>';
      const yrs = $('#ph-years');
      if (yrs && it.band.length) {
        const y0 = +it.band[0].d.slice(0, 4), y1 = +it.band[it.band.length - 1].d.slice(0, 4);
        const list = [];
        for (let y = y0 + 1; y <= y1; y++) list.push(y);
        yrs.innerHTML = list.map(y => '<span>' + y + '</span>').join('');
      }
    }
    const pf = $('#ph-foot');
    if (pf) {
      pf.textContent = it.name + ' · 周频阶段判定（连续 2 周确认）+ 日频相似匹配（≥80%）· 每周五收盘后更新 · 判定与统计口径见各展开说明 · 历史规律不构成投资建议';
    }
  }

  function renderGlobal() {
    const G = W.global;
    const box = $('#gl-stats');
    if (!box || !G || !G.markets) return;
    const r = (m, k, d) => '<tr><td class="l">' + m.name + ' · ' + k + '</td><td>' + fmtSigned(d.cagr, 1, '%') +
      '</td><td>' + fmt(d.sharpe, 2) + '</td><td>' + fmtSigned(d.mdd, 1, '%') + '</td><td class="l">' +
      (k === '轮动策略' ? m.since.slice(0, 4) + ' 年起 · ' + m.assets.join('/') : '') + '</td></tr>';
    box.innerHTML = '<table class="ind-table" style="max-width:820px"><tr><th class="l">市场 · 组合</th>' +
      '<th>年化</th><th>夏普</th><th>最大回撤</th><th class="l">区间 / 资产</th></tr>' +
      G.markets.map(m => r(m, '轮动策略', m.stats.strategy) + r(m, '股指持有', m.stats.stock)).join('') + '</table>';
    const c = chart('gl-chart');
    if (c) {
      const mk = (name, data, color, w, dash) => ({
        name: name, type: 'line', data: data, showSymbol: false, smooth: true,
        lineStyle: { width: w, color: color, type: dash || 'solid' }, itemStyle: { color: color },
        emphasis: { disabled: true },
      });
      const us = G.markets.find(m => m.name === '美国');
      const jp = G.markets.find(m => m.name === '日本');
      const years = (us || jp).years;
      const series = [];
      if (us) {
        series.push(mk('美国策略', us.nav, NAVY, 2.2));
        series.push(mk('标普500', us.bench, 'rgba(10,24,48,.35)', 1.1));
      }
      if (jp) {
        series.push(mk('日本策略', jp.nav, '#B08D57', 1.6));
        series.push(mk('日经225', jp.bench, 'rgba(176,141,87,.4)', 1.1, 'dashed'));
      }
      c.setOption({
        animation: false,
        grid: { left: 52, right: 16, top: 34, bottom: 26 },
        legend: { top: 0, left: 0, itemWidth: 10, itemHeight: 2, textStyle: { color: MUTED, fontSize: 10.5 } },
        tooltip: { trigger: 'axis', valueFormatter: v => fmt(v, 1) + ' 倍' },
        xAxis: { type: 'category', data: years, axisLabel: { color: FAINT, fontSize: 10.5 },
          axisTick: { show: false }, axisLine: { lineStyle: { color: GRID } } },
        yAxis: { type: 'log', logBase: 10, axisLabel: { color: FAINT, fontSize: 10, formatter: '{value}×' },
          splitLine: { lineStyle: { color: GRID } }, axisLine: { show: false } },
        series: series,
      });
    }
    if ($('#gl-note')) $('#gl-note').textContent = G.method;
  }

  /* 六维刻度对比：每个维度一条 −1 ~ +1 刻度，标出本期（实心）、上期（空心）、12 个月均（竖线） */
  function renderDimsScale(id, radar, detail) {
    const box = document.getElementById(id);
    if (!box || !radar) return;
    const DETAIL = detail || [];
    const dimRef = k => {
      const rows = DETAIL.filter(r => r && r.dim === k && r.z != null);
      return rows.length ? rows.reduce((a, r) => a + r.z, 0) / rows.length : null;
    };
    const LB = { POL: '政策面', CAP: '资金面', BAS: '基本面', TEC: '技术面', SEN: '情绪面', GLB: '海外面' };
    const ORD = ['POL', 'CAP', 'BAS', 'TEC', 'SEN', 'GLB'];
    const cur = radar.cur || {}, prev = radar.prev || {}, avg = radar.avg || {};
    const pos = v => Math.max(0, Math.min(100, (v + 1) / 2 * 100));
    box.innerHTML = '<div class="ds-h">本期 / 上期 / 12 个月均</div>' + ORD.map(k => {
      const c = cur[k], p = prev[k], a = avg[k];
      const has = c != null;
      return '<div class="ds-row">' +
        '<span class="ds-nm">' + LB[k] + '</span>' +
        '<span class="ds-track">' +
          '<i class="ds-zero"></i>' +
          (a != null ? '<i class="ds-avg" style="left:' + pos(a) + '%"></i>' : '') +
          (p != null ? '<i class="ds-prev" style="left:' + pos(p) + '%"></i>' : '') +
          (has ? '<i class="ds-cur" style="left:' + pos(c) + '%"></i>' : '') +
        '</span>' +
        '<span class="ds-v' + (has ? '' : ' off') + '">' + (has ? (c > 0 ? '+' : '') + c.toFixed(2) : '—') +
          '</span>' +
      '</div>' + (has ? '' : '<span class="ds-note">该维度本期权重为 0，不参与打分' +
          (dimRef(k) != null ? '（指标值 ' + (dimRef(k) > 0 ? '+' : '') + dimRef(k).toFixed(2) + '）' : '') + '</span>');
    }).join('') +
    '<div class="ds-lg"><i class="lg-cur"></i>本期 <i class="lg-prev"></i>上期 <i class="lg-avg"></i>12 个月均</div>';
  }

  function renderRadar(id, set, dims) {
    const c = chart(id);
    if (!c || !set) return;
    const val = o => dims.map(k => (o && o[k] != null ? Math.round((Math.max(-1, Math.min(1, o[k])) + 1) * 50) : 50));
    const mk = (name, data, color, width, area) => ({
      type: 'radar', name: name, symbol: 'circle', symbolSize: 3,
      lineStyle: { width: width, color: color }, itemStyle: { color: color },
      areaStyle: area ? { opacity: .10 } : { opacity: 0 },
      data: [{ value: val(data), name: name }],
    });
    c.setOption({
      animation: true, animationDuration: 800, animationEasing: 'cubicOut',
      legend: { bottom: 0, itemWidth: 10, itemHeight: 2, itemGap: 12, textStyle: { color: MUTED, fontSize: 11 } },
      tooltip: { trigger: 'item' },
      radar: {
        indicator: dims.map(k => ({ name: DIM_NAMES[k], max: 100, min: 0 })),
        radius: '60%', center: ['50%', '46%'],
        axisName: { color: MUTED, fontSize: 11 },
        splitLine: { lineStyle: { color: 'rgba(10,24,48,.08)' } },
        splitArea: { areaStyle: { color: ['#FFFFFF', '#FAFBFD'] } },
        axisLine: { lineStyle: { color: 'rgba(10,24,48,.08)' } },
      },
      series: [
        mk('当前', set.cur, '#0A1830', 2, true),
        mk('上期', set.prev, '#2F6BFF', 1.2, false),
        mk('12个月均', set.avg, 'rgba(10,24,48,.38)', 1.2, false),
      ],
    });
  }

  function renderAlloc(item) {
    const A = W.alloc;
    if (!A || !A.ranking) return;
    const picks = A.ranking.filter(r => r.pick).map(r => r.name);
    const hold = item && item.scores.fast != null && item.scores.fast >= 0;
    const ALTS = ['黄金ETF', '国债ETF', '纳指ETF'];
    const COLORS = { '沪深300': '#0A1830', '上证50': '#2F6BFF', '中证500': '#D23B3B', '中证1000': '#E8A33D',
                     '中证2000': '#0E9F6E', '创业板指': '#7A5AF8', '科创50': '#C64F8C',
                     '黄金ETF': '#B08D57', '国债ETF': '#5B8C7A', '纳指ETF': '#0E7C86', '短融ETF': '#9AA5B1' };
    const altPicks = picks.filter(n => ALTS.indexOf(n) >= 0);
    const eqPicks = picks.filter(n => ALTS.indexOf(n) < 0);
    // 策略页 C 位 = 整体组合结论。先算实际权重（前 2 名 各半仓；A股评分<0 时 A股部分转短融），
    // 持有 / 减配（A股转短融、组合保留其他资产）/ 空仓（全部转短融）
    const CASH_C = '#9AA5B1';
    const wcomp = picks.map(n => {
      const isEq = ALTS.indexOf(n) < 0;
      return { n: (!hold && isEq) ? '短融ETF' : n, w: 50 };
    });
    const ava = $('#av-act');
    if (ava) {
      let txt = '—', cls = 'flat';
      if (item && item.scores.fast != null) {
        if (picks.length) { txt = '持有'; cls = hold ? 'hold' : 'flat'; }
        else { txt = '空仓'; }
      }
      ava.textContent = txt;
      ava.className = 'eds-verdict hv-verb ' + cls;
      const as = $('#av-assets');
      if (as) as.textContent = wcomp.length
        ? wcomp.map(c => c.n + ' ' + c.w + '%').join('   ·   ')
        : '全部短融';
    }
    if ($('#alloc-rank')) {
      const max = Math.max.apply(null, A.ranking.map(r => Math.abs(r.score))) || 1;
      $('#alloc-rank').innerHTML = A.ranking.map(r => {
        const w = Math.round(Math.abs(r.score) / max * 50);
        const bar = r.score >= 0
          ? '<i class="pos" style="left:50%;width:' + w + '%"></i>'
          : '<i class="neg" style="left:' + (50 - w) + '%;width:' + w + '%"></i>';
        return '<div class="arow' + (r.pick ? ' on' : '') + '"><span class="nm">' + r.name + '</span>' +
          '<span class="abar"><u></u>' + bar + '</span>' +
          '<span class="sc">' + (r.score > 0 ? '+' : '') + fmt(r.score, 2) + '</span>' +
          '<span class="bd">' + (r.pick ? '配置' : '') + '</span></div>';
      }).join('');
    }

    // 持仓历史：近 2 年每周两只 + 近 10 年持仓周数
    const H = A.holdings;
    if ($('#hold-strip') && H && H.recent) {
      const rows = [[], []];
      H.recent.forEach(w => { rows[0].push(w); rows[1].push(w); });
      const cellOf = (w, slot) => {
        const n = w.h[slot];
        if (!n) return { c: '#EEF2F8', t: '' };
        const isEq = ['黄金ETF', '国债ETF'].indexOf(n) < 0;
        if (w.g === 0 && isEq) return { c: COLORS['短融ETF'], t: n + '（A股信号空仓，已转短融）' };
        return { c: COLORS[n] || '#999', t: n };
      };
      $('#hold-strip').innerHTML = [0, 1].map(slot =>
        '<div class="hs-row">' + H.recent.map(w => {
          const cl = cellOf(w, slot);
          return '<i style="background:' + cl.c + '"' + (cl.t ? ' title="' + cl.t + '"' : '') + '></i>';
        }).join('') + '</div>').join('');
      $('#hold-legend').innerHTML = Object.keys(COLORS).map(n =>
        '<span><i style="background:' + COLORS[n] + '"></i>' + n + ' ' + ((H.weeks || {})[n] || (n === '短融ETF' ? '' : 0)) + (n === '短融ETF' ? '（信号空仓时）' : ' 周') + '</span>').join('');
      $('#hold-note').textContent = '上排第 1 名、下排第 2 名 · 灰格 = A股空仓转短融 · 数字为近 10 年持仓周数';
    }

    const st = A.backtest && A.backtest.stats;

    // —— 策略子页：信号行 + 权重条 + 风险敞口 + 指标条 ——
    const avs = $('#av-signal');
    if (avs && item) {
      avs.innerHTML =
        '<span class="kvl">A股信号</span><span class="kvv">周度评分 <b>' + (item.scores.fast > 0 ? '+' : '') + fmt(item.scores.fast, 2) + '</b> · ' +
          (hold ? '本期入选' : (eqPicks.length ? '本期未入选（该部分转短融）' : '本期未入选')) + '</span>';
    }
    // 当前组合权重条（与 C 位同口径）
    const wb = $('#av-wbar');
    if (wb && wcomp.length) {
      wb.innerHTML = '<div class="wbar-track">' + wcomp.map(c =>
        '<div class="wbar-seg" style="width:' + c.w + '%;background:' + (COLORS[c.n] || CASH_C) + '"></div>').join('') + '</div>' +
        '<div class="eds-foot wbar-legend" style="margin-top:8px">' +
          wcomp.map(c => '<span style="color:' + (COLORS[c.n] || CASH_C) + '">■</span> ' + c.n + ' ' + c.w + '%').join(' · ') +
        '</div>';
    }
    const rk = $('#av-risk');
    if (rk && wcomp.length) {
      const parts = wcomp.map(c => {
        if (c.n === '国债ETF') return '利率久期≈8年 ' + c.w + '%';
        if (c.n === '黄金ETF') return '商品敞口 ' + c.w + '%';
        if (c.n === '纳指ETF') return '海外权益 ' + c.w + '%';
        if (c.n === '短融ETF') return '类现金 ' + c.w + '%';
        return '权益敞口 ' + c.w + '%（' + c.n + '）';
      });
      const g = st && st.gated;
      const lineR = $('#sig-risk'), lineD = $('#sig-dd');
      if (lineR) { lineR.hidden = false;
        lineR.innerHTML = '<span class="kvl">当前敞口</span><span class="kvv">' + parts.join(' + ') + '</span>'; }
      if (lineD) { lineD.hidden = false;
        lineD.innerHTML = '<span class="kvl">回撤幅度</span><span class="kvv">净值距高点 ' +
          (g && g.cur_dd != null ? fmtSigned(g.cur_dd, 1, '%') : '—') + '</span>'; }
      rk.style.display = 'none';
    }
    const mg = $('#av-metrics');
    if (mg && st && st.gated) {
      const g = st.gated;
      const calmar = g.mdd ? (g.cagr / Math.abs(g.mdd)).toFixed(2) : '—';
      const cell = (k, v) => '<div><div class="mk">' + k + '</div><div class="mv">' + v + '</div></div>';
      mg.innerHTML = '<div class="mrow">' +
        cell('年化收益', fmtSigned(g.cagr, 1, '%')) + cell('夏普比率', fmt(g.sharpe, 2)) +
        cell('最大回撤', fmtSigned(g.mdd, 1, '%')) + cell('卡玛', calmar) +
        cell('Sortino', g.sortino == null ? '—' : fmt(g.sortino, 2)) +
        cell('年化波动', g.vol == null ? '—' : fmt(g.vol, 1) + '%') +
        cell('最长水下', g.max_uw == null ? '—' : g.max_uw + ' 周') +
        cell('月度胜率', (A.month_win == null ? '—' : A.month_win + '%')) + '</div>';
    }

    // —— 配置子页：调仓记录 + 分年度 ——
    const sw = $('#av-switches');
    if (sw && A.switches) {
      sw.innerHTML = A.switches.length
        ? '<table class="ind-table" style="max-width:640px"><tr><th class="l">日期</th><th class="l">换出</th><th class="l">换入</th></tr>' +
          A.switches.map(s => '<tr><td class="l">' + s.d + '</td><td class="l">' + (s.out.join('、') || '—') +
            '</td><td class="l">' + (s.inn.join('、') || '—') + '</td></tr>').join('') + '</table>'
        : '<div class="eds-foot">近 12 次调仓暂无记录。</div>';
    }
    const yr = $('#av-yearly');
    if (yr && A.backtest.yearly) {
      const yc = v => v == null ? '<td>—</td>' : '<td style="color:' + (v >= 0 ? UP : DOWN) + '">' + fmtSigned(v, 1, '%') + '</td>';
      yr.innerHTML = '<table class="ind-table" style="max-width:820px"><tr><th class="l">年份</th><th>本建议</th>' +
        '<th>超额 vs 等权</th><th>年内最大回撤</th><th>满仓轮动</th><th>7 股指等权</th></tr>' +
        A.backtest.yearly.map(r => '<tr><td class="l">' + r.year + '</td>' + yc(r.gated) + yc(r.ex) +
          (r.mdd == null ? '<td>—</td>' : '<td>' + fmtSigned(r.mdd, 1, '%') + '</td>') +
          yc(r.ret) + yc(r.bench) + '</tr>').join('') + '</table>';
    }
    const cb = $('#av-contrib');
    if (cb && A.contrib) {
      const weeksMap = (A.holdings || {}).weeks || {};
      const rows = Object.keys(A.contrib).map(k => ({ n: k, c: A.contrib[k], w: weeksMap[k] || 0 }))
        .sort((a, b) => b.c - a.c);
      cb.innerHTML = '<table class="ind-table" style="max-width:560px"><tr><th class="l">资产</th><th>持仓周数</th><th>累计贡献</th></tr>' +
        rows.map(r => '<tr><td class="l">' + r.n + '</td><td>' + r.w + '</td><td style="color:' +
          (r.c >= 0 ? UP : DOWN) + '">' + fmtSigned(r.c, 1, ' pp') + '</td></tr>').join('') + '</table>' +
        '<div class="eds-foot">算术累计近似（周收益 × 当周权重，信号版口径）</div>';
    }
    const am = $('#av-method');
    if (am) {
      am.innerHTML = A.method + '<br>特征与方向全部来自先验、无拟合参数。已知局限：债+金历史持仓占比约七成半，组合性质偏稳健，' +
        '收益部分依赖 2016–2026 黄金与债券牛市，黄金转熊时回报会回落；短融ETF 2020-09 上市前按零收益现金处理；' +
        '原油（南方原油 501018）经评估入池变差（展期损耗+高波动），未纳入；信号切换不计成本。历史业绩不代表未来。';
    }
    renderPaper();

    if ($('#alloc-stats') && st) {
      const row = (n, d) => !d ? '' : '<tr><td class="l">' + n + '</td><td>' + fmtSigned(d.cagr, 1, '%') +
        '</td><td>' + fmt(d.sharpe, 2) + '</td><td>' + fmtSigned(d.mdd, 1, '%') + '</td><td>' + (d.vol == null ? '—' : fmt(d.vol, 1) + '%') + '</td></tr>';
      $('#alloc-stats').innerHTML = '<table class="ind-table stats-tbl"><tr><th class="l"></th><th>年化</th><th>夏普</th><th>最大回撤</th><th>年化波动</th></tr>' +
        row('本建议（A股空仓转短融）', st.gated) + row('满仓轮动', st.strategy) +
        row('7 指数等权', st.equal_weight) + row('沪深300', st.hs300) + '</table>';
    }
    const allocVisible = $('#a-view-alloc') && !$('#a-view-alloc').hidden;
    // 策略构建区的图表与表格只在策略页可见时渲染（隐藏容器 echarts 宽度为 0）
    if (allocVisible && item) {
      // 周度评分 / 置信度与下面的六维刻度必须来自同一个 item，避免两处数字打架
      const vf = $('#v-fast'), vc = $('#ans-conf');
      if (vf) vf.textContent = (item.scores.fast > 0 ? '+' : '') + fmt(item.scores.fast, 2);
      if (vc) vc.textContent = item.confidence || '—';
      setMark('vm-fast', item.scores.fast);
      renderRadar('radar-fast', item.radar.fast, ['POL', 'CAP', 'BAS', 'TEC', 'SEN', 'GLB']);
      renderDimsScale('dims-fast', item.radar.fast, item.detail && item.detail.fast);
      // 研究支撑区折叠内容：仅在展开时渲染
      const fd = $('#av-fandoc');
      if (fd && !fd.hidden) { renderFan(item); renderDistStats(item); }
      const pd = $('#av-ptldoc');
      if (pd && !pd.hidden) renderPTL();
      const gd = $('#av-gldoc');
      if (gd && !gd.hidden) renderGlobal();
    }
    renderScoreDoc(item);
    renderFactorLab();
    renderRegimeIC(item);
    const c = allocVisible ? chart('alloc-nav') : null;
    if (c && A.backtest.dates) {
      const mk = (name, data, color, w) => ({
        name: name, type: 'line', data: data, showSymbol: false, smooth: true,
        lineStyle: { width: w, color: color }, itemStyle: { color: color }, emphasis: { disabled: true },
      });
      const series = [];
      if (A.backtest.gated) series.push(mk('本策略', A.backtest.gated, NAVY, 2.2));
      series.push(mk('满仓轮动', A.backtest.strategy, '#2F6BFF', 1.2));
      if (A.backtest.indices && A.backtest.indices['沪深300'])
        series.push(mk('沪深300', A.backtest.indices['沪深300'], 'rgba(10,24,48,.35)', 1));
      const sel = { '本策略': true, '满仓轮动': true, '沪深300': true };
      // 实盘模拟叠加：按周取最后净值，衔接到回测末值，粗线 + 起点竖线
      let xdates = A.backtest.dates;
      const P = W.paper;
      if (P && (P.nav_history || []).length && A.backtest.gated) {
        const wk = {};
        P.nav_history.forEach(r => {
          const d = new Date(r.d);
          const k = d.getFullYear() + 'w' + Math.ceil(((d - new Date(d.getFullYear(), 0, 1)) / 864e5 + 1) / 7);
          wk[k] = r;
        });
        const pts = Object.keys(wk).sort().map(k => wk[k]);
        const base = 1 + A.backtest.gated[A.backtest.gated.length - 1];
        const paperData = new Array(xdates.length - 1).fill(null)
          .concat([A.backtest.gated[A.backtest.gated.length - 1]])
          .concat(pts.map(r => +(base * r.nav - 1).toFixed(4)));
        xdates = xdates.concat(pts.map(r => r.d));
        series.push({ name: '实盘模拟', type: 'line', data: paperData, showSymbol: true, symbolSize: 4,
          lineStyle: { width: 3.2, color: '#D23B3B' }, itemStyle: { color: '#D23B3B' },
          emphasis: { disabled: true },
          markLine: { silent: true, symbol: 'none', label: { show: true, formatter: '实盘起点', position: 'insideEndTop', rotate: 0, align: 'right', distance: 6, color: '#D23B3B', fontSize: 10 },
            lineStyle: { color: '#D23B3B', type: 'dashed', width: 1 },
            data: [{ xAxis: xdates.length - pts.length - 1 }] } });
        sel['实盘模拟'] = true;
      }
      c.setOption({
        animation: false,
        grid: { left: 42, right: 12, top: 40, bottom: 24 },
        legend: { top: 0, left: 0, itemWidth: 14, itemHeight: 3, itemGap: 22,
          textStyle: { color: MUTED, fontSize: 12.5 }, selected: sel },
        tooltip: { trigger: 'axis', valueFormatter: v => fmtSigned(v * 100, 1, '%') },
        xAxis: { type: 'category', data: xdates, axisLabel: { show: false }, axisTick: { show: false },
          axisLine: { lineStyle: { color: GRID } } },
        yAxis: { type: 'value', axisLabel: { color: FAINT, fontSize: 10, formatter: v => (v * 100).toFixed(0) + '%' },
          splitLine: { lineStyle: { color: GRID } }, axisLine: { show: false } },
        series: series,
      });
    }

    // 回撤副图（本建议）
    const ddc = allocVisible ? chart('av-dd') : null;
    if (ddc && A.backtest.gated) {
      let peak = -Infinity;
      const dd = A.backtest.gated.map(v => {
        const nav = 1 + v;
        peak = Math.max(peak, nav);
        return +((nav / peak - 1) * 100).toFixed(2);
      });
      ddc.setOption({
        animation: false,
        grid: { left: 42, right: 12, top: 8, bottom: 20 },
        tooltip: { trigger: 'axis', valueFormatter: v => fmtSigned(v, 1, '%') },
        xAxis: { type: 'category', data: A.backtest.dates, axisLabel: { color: FAINT, fontSize: 10 },
          axisTick: { show: false }, axisLine: { lineStyle: { color: GRID } } },
        yAxis: { type: 'value', max: 0, axisLabel: { color: FAINT, fontSize: 10, formatter: '{value}%' },
          splitLine: { lineStyle: { color: GRID } }, axisLine: { show: false } },
        series: [{ name: '本建议回撤', type: 'line', data: dd, showSymbol: false,
          lineStyle: { width: 1, color: UP }, itemStyle: { color: UP },
          areaStyle: { color: 'rgba(210,59,59,.12)' }, emphasis: { disabled: true } }],
      });
    }
    if ($('#alloc-note')) {
      $('#alloc-note').textContent = '';
    }
  }

  const DIM_DESC = {
    POL: '政策事件按方向与影响力打分（8 周半衰），乘以该指数对政策的历史敏感度',
    CAP: 'ETF 份额变化（国家队/申购赎回）、融资余额与融资买入、期指基差',
    BAS: '指数 PE 的 3 年滚动分位，越贵分越低',
    TEC: '13 周动量、价格 / 52 周均线、13 周波动（低波加分）、距 3 年高点',
    SEN: '上涨天数占比、5 日反转、低价股占比、成交拥挤度、净涨停、期权持仓 PCR',
    GLB: '美债利率 / 美元 / VIX / 信用利差合成全球风险因子，乘以该指数敏感度',
  };

  function renderScoreDoc(item) {
    const box = $('#doc-dims');
    if (!box) return;
    const det = (item.detail && item.detail.fast) || [];
    const dims = item.dims && item.dims.fast || {};
    box.innerHTML = ['POL', 'CAP', 'BAS', 'TEC', 'SEN', 'GLB'].map(d => {
      const rows = det.filter(r => r.dim === d);
      const dv = dims[d];
      const body = rows.length
        ? '<table class="ind-table">' + rows.map(r =>
            '<tr><td class="l">' + r.name + '</td><td>' + (r.z == null ? '—' : (r.z > 0 ? '+' : '') + fmt(r.z, 2)) +
            '</td><td>' + fmt(r.w, 2) + '</td>' +
            '<td class="' + (r.status === '失效' ? 'dn' : 'up') + '">' + (r.status || '—') + '</td></tr>').join('') + '</table>'
        : '<div class="ddim-na">本维度暂无可用指标</div>';
      return '<div class="ddim"><div class="ddim-h"><b>' + (DIM_NAMES[d] || d) + '</b><span>' +
        (dv == null ? '—' : (dv > 0 ? '+' : '') + fmt(dv, 2)) + '</span></div>' +
        '<div class="ddim-d">' + (DIM_DESC[d] || '') + '</div>' + body + '</div>';
    }).join('');
  }

  function renderFactorLab() {
    const F = W.factorlab;
    const box = $('#factor-table');
    if (!box || !F) return;
    const f = v => v == null ? '—' : (v > 0 ? '+' : '') + fmt(v, 3);
    const row = c => {
      const cls = c.verdict === '挑战者' ? 'chal' : c.verdict === '淘汰' ? 'out' : '';
      return '<tr><td class="l">' + c.id + '</td><td>' + (DIM_NAMES[c.dim] || c.dim) + '</td>' +
        '<td>' + f(c.ic4) + '</td><td>' + f(c.ic13) + '</td>' +
        '<td>' + (c.icir4 == null ? '—' : fmt(c.icir4, 2)) + '</td>' +
        '<td>' + f(c.oos4) + '</td><td>' + f(c.inc4) + '</td>' +
        '<td class="' + cls + '">' + c.verdict + '</td></tr>';
    };
    const head = '<table class="ind-table"><tr><th class="l">因子</th><th>维度</th><th>IC 4周</th><th>IC 13周</th><th>ICIR</th><th>近2年IC</th><th>增量IC</th><th>结论</th></tr>';
    box.innerHTML = head + (F.candidates || []).map(row).join('') + '</table>';
    const note = $('#factor-note');
    if (note) note.textContent = F.method + ' 挑战者门槛：IC ≥ 0.03、近 2 年 IC > 0、增量 IC ≥ 0.03、至少 2 个指数通过。挑战者暂不进入六维分数，先观察。';
  }

  function renderRegimeIC(item) {
    const R = W.regimeIC;
    const box = $('#regime-table');
    if (!box || !R) return;
    const rows = (R.indices && R.indices[item.key]) || [];
    const cell = c => {
      if (!c || c.ic == null) return '<td class="ic na">—</td>';
      const cls = c.ic > 0 ? 'pos' : 'neg';
      const alpha = Math.min(0.28, Math.abs(c.ic) * 0.6);
      const bg = c.ic > 0 ? 'rgba(210,59,59,' + alpha + ')' : 'rgba(14,159,110,' + alpha + ')';
      return '<td class="ic ' + cls + '" style="background:' + bg + '">' + (c.ic > 0 ? '+' : '') + fmt(c.ic, 2) + '</td>';
    };
    box.innerHTML = '<table class="ind-table"><tr><th class="l">指标</th>' +
      R.states.map(s => '<th>' + s + '</th>').join('') + '<th>有效状态</th></tr>' +
      rows.map(r => '<tr><td class="l">' + r.name + '</td>' +
        R.states.map(s => cell(r.st[s])).join('') +
        '<td>' + (r.valid && r.valid.length ? r.valid.join('、') : '—') + '</td></tr>').join('') + '</table>';
    const note = $('#regime-note');
    if (note) note.textContent = R.method + ' 有效状态 = |IC| ≥ 0.05 且样本 ≥ 30。';
  }

  function renderPTL() {
    const P = W.ptl;
    const c = chart('ptl-chart');
    if (!c || !P || !P.curve) return;
    const dates = P.curve.dates, closes = P.curve.close;
    const yAt = d => {
      let lo = 0, hi = dates.length - 1, ans = 0;
      while (lo <= hi) { const m = (lo + hi) >> 1; if (dates[m] <= d) { ans = m; lo = m + 1; } else hi = m - 1; }
      return closes[ans];
    };
    const mk = (grp, color, sym) => ({
      name: grp, type: 'scatter', symbol: sym, symbolSize: 9, z: 5,
      itemStyle: { color: color, borderColor: '#fff', borderWidth: 1 },
      emphasis: { scale: 1.5 },
      data: P.events.filter(e => e.grp === grp).map(e => ({ value: [e.d, yAt(e.d)], e: e })),
    });
    c.setOption({
      animation: false,
      grid: { left: 48, right: 16, top: 34, bottom: 30 },
      legend: { top: 0, left: 0, itemWidth: 10, itemHeight: 6, textStyle: { color: MUTED, fontSize: 10.5 } },
      tooltip: {
        trigger: 'item', backgroundColor: '#fff', borderColor: '#E5EBF3', borderWidth: 1,
        padding: [10, 14], textStyle: { color: INK, fontSize: 12 }, extraCssText: 'max-width:340px;white-space:normal;',
        formatter: p => {
          const e = p.data && p.data.e;
          if (!e) return p.seriesName + '<br>' + p.value[0] + ' 收盘 ' + fmt(p.value[1], 0);
          const v = x => x == null ? '—' : '<b style="color:' + (x >= 0 ? UP : DOWN) + '">' + fmtSigned(x, 1, '%') + '</b>';
          let h = '<b>' + e.title + '</b><br><span style="color:' + MUTED + '">' + e.d + ' · ' + e.body + '</span>';
          if (e.chg) h += '<br>变化：' + e.chg;
          h += '<br>会后 20 日 ' + v(e.r20) + ' · 60 日 ' + v(e.r60);
          return h;
        },
      },
      xAxis: { type: 'time', axisLabel: { color: FAINT, fontSize: 10.5 }, axisLine: { lineStyle: { color: GRID } }, splitLine: { show: false } },
      yAxis: { type: 'value', scale: true, axisLabel: { color: FAINT, fontSize: 10 },
        splitLine: { lineStyle: { color: GRID } }, axisLine: { show: false } },
      dataZoom: [{ type: 'inside', startValue: '2015-06-01' }],
      series: [
        { name: '沪深300', type: 'line', data: dates.map((d, i) => [d, closes[i]]), showSymbol: false, z: 1,
          lineStyle: { width: 1.4, color: 'rgba(10,24,48,.55)' }, itemStyle: { color: 'rgba(10,24,48,.55)' } },
        mk('顶层会议', '#D23B3B', 'circle'),
        mk('政策行动', '#2F6BFF', 'diamond'),
      ],
    });
    const ts = $('#ptl-stats');
    if (ts && P.type_stats) {
      const sgn = v => '<span style="color:' + (v >= 0 ? UP : DOWN) + '">' + fmtSigned(v, 1, '%') + '</span>';
      ts.innerHTML = '<div class="eds-sub">哪类事件真的影响股市 · 2016 年以来分类型事件研究</div>' +
        '<table class="ind-table" style="max-width:720px"><tr><th class="l">事件类型</th><th>次数</th>' +
        '<th>会后 20 日均值</th><th>20 日胜率</th><th>会后 60 日均值</th><th>60 日胜率</th></tr>' +
        P.type_stats.map(r => '<tr><td class="l">' + r.t + '</td><td>' + r.n + '</td><td>' + sgn(r.r20) +
          '</td><td>' + r.w20 + '%</td><td>' + sgn(r.r60) + '</td><td>' + r.w60 + '%</td></tr>').join('') +
        '<tr><td class="l">基准（任意一天）</td><td>—</td><td>' + sgn(P.base20) + '</td><td>—</td><td>' +
        sgn(P.base60) + '</td><td>—</td></tr></table>';
    }
    if ($('#ptl-note')) $('#ptl-note').textContent = P.method;
  }

  function renderFan(item) {
    const c = chart('fan-chart');
    if (!c) return;
    const FS = item.fan_score || {};
    const Q = k => (FS[k] || []).map(v => (v == null ? null : v));
    const clean = a => { let last = 0; return a.map(v => { if (v == null) return last; last = v; return v; }); };
    const q10 = clean(Q('10')), q25 = clean(Q('25')), q50 = clean(Q('50')), q75 = clean(Q('75')), q90 = clean(Q('90'));
    const pts = a => a.map((v, i) => [i + 1, v]);
    const band = (lo, hi, color, z) => ({
      type: 'custom', silent: true, z: z,
      data: lo.map((v, i) => [i + 1, v, hi[i]]),
      renderItem: (params, api) => {
        if (params.dataIndex !== 0) return null;
        const poly = [];
        for (let i = 0; i < lo.length; i++) poly.push(api.coord([i + 1, lo[i]]));
        for (let i = lo.length - 1; i >= 0; i--) poly.push(api.coord([i + 1, hi[i]]));
        return { type: 'polygon', shape: { points: poly }, style: { fill: color } };
      },
    });
    const line = (data, color, w, z) => ({
      type: 'line', data: data, showSymbol: false, smooth: true, connectNulls: true, z: z,
      lineStyle: { width: w, color: color }, itemStyle: { color: color }, emphasis: { disabled: true },
    });
    const mono = 'ui-monospace, SFMono-Regular, Menlo, monospace';
    c.setOption({
      animation: true, animationDuration: 900, animationEasing: 'cubicOut',
      grid: { left: 58, right: 30, top: 30, bottom: 30 },
      tooltip: {
        trigger: 'axis', backgroundColor: '#fff', borderColor: '#E5EBF3', borderWidth: 1,
        padding: [8, 12], textStyle: { color: INK, fontSize: 12 },
        formatter: ps => {
          const i = ps[0].dataIndex;
          const row = (n, v) => v == null ? '' : '<br>' + n + ' <b>' + fmtSigned(v, 1, '%') + '</b>';
          return '<b>第 ' + (i + 1) + ' 个交易日</b>' +
            row('中位', q50[i]) + row('乐观（P90）', q90[i]) + row('悲观（P10）', q10[i]);
        },
      },
      xAxis: {
        type: 'value', min: 1, max: 120,
        axisLabel: { show: false }, axisTick: { show: false }, axisLine: { show: false }, splitLine: { show: false },
      },
      yAxis: {
        type: 'value',
        axisLabel: { color: FAINT, fontSize: 10.5, fontFamily: mono, formatter: '{value}%' },
        splitLine: { lineStyle: { color: 'rgba(10,24,48,.06)' } }, axisLine: { show: false }, axisTick: { show: false },
      },
      series: [
        band(q10, q90, 'rgba(10,24,48,0.05)', 1),
        band(q25, q75, 'rgba(10,24,48,0.10)', 2),
        line(pts(q10), 'rgba(10,24,48,.22)', 1, 3),
        line(pts(q25), 'rgba(10,24,48,.28)', 1, 3),
        line(pts(q75), 'rgba(10,24,48,.28)', 1, 3),
        line(pts(q90), 'rgba(10,24,48,.22)', 1, 3),
        Object.assign(line(pts(q50), '#0A1830', 2.2, 6), {
          markLine: {
            silent: true, symbol: 'none', label: { show: false },
            lineStyle: { color: 'rgba(10,24,48,.16)', width: 1, type: 'dashed' },
            data: [{ xAxis: 20 }, { xAxis: 60 }, { xAxis: 120 }],
          },
        }),
      ],
    });
  }

  function renderDistStats(item) {
    const box = $('#dist-stats');
    if (!box) return;
    const DS = item.dist_score || {};
    const rows = [['20', '20 个交易日'], ['60', '60 个交易日'], ['120', '120 个交易日']];
    box.innerHTML = rows.map(([h, label]) => {
      const d = DS[h];
      if (!d) return '';
      const cls = d.med > 0 ? 'up' : d.med < 0 ? 'dn' : 'fl';
      return '<div class="stat-col"><div class="sl">' + label + '</div>' +
        '<div class="sv ' + cls + '" data-v="' + (d.med > 0 ? '+' : '') + d.med + '">—</div>' +
        '<div class="ss">胜率 ' + fmt(d.win, 0) + '%<br>区间 ' + fmtSigned(d.p10, 1, '%') + ' ~ ' +
        fmtSigned(d.p90, 1, '%') + '<br>样本 ' + d.n + ' 周</div></div>';
    }).join('');
    box.querySelectorAll('.sv').forEach(el => {
      const v = parseFloat(el.dataset.v);
      if (!isFinite(v)) { el.textContent = '—'; return; }
      el.textContent = fmtSigned(v, 1, '%');
    });
    const note = $('#dist-note');
    if (note) {
      const b = item.score_band || {};
      note.innerHTML = '档位区间 ' + (b.lo == null ? '—' : fmt(b.lo, 2)) + ' ~ ' + (b.hi == null ? '—' : fmt(b.hi, 2)) +
        ' · 柱图为该档之后 4 周收益 · 扇形深色 P25–P75、浅色 P10–P90，黑线为中位。';
    }
  }

  function renderCycleChart() {
    const D = (W.cycle_overlay || {}).a;
    if (!D || !D.items || !D.items.length) return;
    const c = chart('cycle-chart');
    if (!c) return;
    const series = D.items[0].cycles.map((cy, i) => ({
      name: cy.label, type: 'line', showSymbol: false, smooth: true,
      data: cy.vals.map((v, j) => [j, v]),
      lineStyle: { width: cy.current ? 2.6 : 1.3, color: cy.current ? UP : 'rgba(47,107,255,' + (0.25 + i * 0.05) + ')' },
      itemStyle: { color: cy.current ? UP : GOLD }, z: cy.current ? 6 : 2 + i,
    }));
    c.setOption({
      animation: false,
      grid: { left: 44, right: 18, top: 34, bottom: 30 },
      legend: { top: 0, left: 0, itemWidth: 14, itemHeight: 2, itemGap: 14, textStyle: { color: MUTED, fontSize: 11.5 } },
      tooltip: { trigger: 'axis', backgroundColor: '#fff', borderColor: '#E6E8EB', borderWidth: 1,
        padding: [8, 12], textStyle: { color: INK, fontSize: 12 },
        formatter: ps => {
          let h = '<b>第 ' + ps[0].value[0] + ' 个交易日</b>';
          ps.forEach(p => { if (p.value != null) h += '<br>' + p.marker + p.seriesName + ' ' + fmtSigned(p.value[1], 1, '%'); });
          return h;
        } },
      xAxis: { type: 'value', min: 0, axisLabel: { color: FAINT, fontSize: 11 },
        splitLine: { lineStyle: { color: GRID } }, axisLine: { show: false }, axisTick: { show: false } },
      yAxis: { type: 'value', axisLabel: { color: FAINT, fontSize: 11, formatter: '{value}%' },
        splitLine: { lineStyle: { color: GRID } }, axisLine: { show: false } },
      series: series
    }, { notMerge: true });
  }

  /* ---------------- 其他市场 ---------------- */
  let mkKey = { us: 'SPX', jp: 'N225', cmdty: 'gold' };
  function renderMarket(cat, forceKey) {
    const D = (W.cycle_overlay || {})[cat];
    if (!D || !D.items || !D.items.length) return;
    if (forceKey && D.items.some(x => x.key === forceKey)) mkKey[cat] = forceKey;
    const item = D.items.find(x => x.key === mkKey[cat]) || D.items[0];
    mkKey[cat] = item.key;

    const id = cat === 'us' ? 'us' : cat === 'jp' ? 'jp' : 'gold';
    const chips = cat === 'us' ? $('#us-chips') : null;
    if (chips) {
      chips.innerHTML = D.items.map(x => '<button data-mk="' + x.key + '"' + (x.key === item.key ? ' class="on"' : '') + '>' + x.name + '</button>').join('');
      chips.querySelectorAll('button').forEach(b => b.addEventListener('click', () => { mkKey[cat] = b.dataset.mk; renderMarket(cat); }));
    }
    const meta = $('#' + id + '-meta');
    if (meta) meta.textContent = item.name + ' · ' + item.cycles.length + ' 轮';

    const c = chart(id + '-chart');
    if (c) {
      const series = item.cycles.map((cy, i) => ({
        name: cy.label, type: 'line', showSymbol: false, smooth: true,
        data: cy.vals.map((v, j) => [j, v]),
        lineStyle: { width: cy.current ? 2.6 : 1.3, color: cy.current ? UP : 'rgba(47,107,255,' + (0.25 + i * 0.05) + ')' },
        itemStyle: { color: cy.current ? UP : GOLD }, z: cy.current ? 6 : 2 + i,
      }));
      c.setOption({
        animation: false,
        grid: { left: 48, right: 18, top: 34, bottom: 30 },
        legend: { top: 0, left: 0, itemWidth: 14, itemHeight: 2, itemGap: 14, textStyle: { color: MUTED, fontSize: 11.5 } },
        tooltip: { trigger: 'axis', backgroundColor: '#fff', borderColor: '#E6E8EB', borderWidth: 1,
          padding: [8, 12], textStyle: { color: INK, fontSize: 12 },
          formatter: ps => {
            let h = '<b>第 ' + ps[0].value[0] + ' 个交易日</b>';
            ps.forEach(p => { if (p.value != null) h += '<br>' + p.marker + p.seriesName + ' ' + fmtSigned(p.value[1], 1, '%'); });
            return h;
          } },
        xAxis: { type: 'value', min: 0, axisLabel: { color: FAINT, fontSize: 11 },
          splitLine: { lineStyle: { color: GRID } }, axisLine: { show: false }, axisTick: { show: false } },
        yAxis: { type: 'value', axisLabel: { color: FAINT, fontSize: 11, formatter: '{value}%' },
          splitLine: { lineStyle: { color: GRID } }, axisLine: { show: false } },
        series: series
      }, { notMerge: true });
    }
    const note = $('#' + id + '-note');
    if (note) note.innerHTML = item.name + ' · ' + item.cycles.length + ' 轮牛熊。每条线从该轮起点归零，' +
      '横轴是第几个交易日，纵轴是相对起点的累计收益。红色为本轮。';
  }

  /* ---------------- 比特币 ---------------- */
  function renderBtc() {
    const B = W.btc;
    const meta = $('#btc-meta');
    const box = $('#btc-chart');
    if (!box) return;
    if (!B || !B.dates || !B.dates.length) {
      if (meta) meta.textContent = '数据暂缺';
      return;
    }
    const dates = B.dates, close = B.close, n = dates.length;
    const last = close[n - 1], lastDate = dates[n - 1];
    const yr = lastDate.slice(0, 4) + '-01-01';
    let base = close[0];
    for (let i = 0; i < n; i++) { if (dates[i] >= yr) { base = close[i]; break; } }
    let ath = close[0], athDate = dates[0], lo = close[0];
    for (let i = 0; i < n; i++) {
      if (close[i] > ath) { ath = close[i]; athDate = dates[i]; }
      if (close[i] < lo) lo = close[i];
    }
    const ytd = base ? last / base - 1 : null;
    const dd = ath ? last / ath - 1 : null;
    const money = v => '$' + fmt(v, v >= 100 ? 0 : 2);
    const set = (id, txt, tone) => {
      const el = $('#' + id);
      if (!el) return;
      el.textContent = txt;
      if (tone) el.style.color = tone > 0 ? 'var(--up)' : tone < 0 ? 'var(--down)' : '';
    };

    if (meta) meta.textContent = '最新 ' + money(last);
    set('btc-last', money(last), 0);
    set('btc-ytd', fmtSigned(ytd * 100, 1, '%'), ytd);
    set('btc-ath', money(ath), 0);
    set('btc-dd', fmtSigned(dd * 100, 1, '%'), dd);
    const athS = $('#btc-ath-s');
    if (athS) athS.textContent = athDate;

    const c = chart('btc-chart');
    if (!c) return;
    c.setOption({
      animation: false,
      grid: { left: 60, right: 22, top: 24, bottom: 34 },
      tooltip: {
        trigger: 'axis', backgroundColor: '#FFFFFF', borderColor: '#E5EBF3', borderWidth: 1,
        padding: [8, 12], textStyle: { color: INK, fontSize: 12 },
        formatter: ps => '<b>' + ps[0].axisValue + '</b><br>收盘 ' + money(ps[0].value),
      },
      xAxis: {
        type: 'category', data: dates, boundaryGap: false,
        axisLabel: { color: FAINT, fontSize: 11, hideOverlap: true, formatter: v => v.slice(0, 7) },
        axisLine: { lineStyle: { color: GRID } }, axisTick: { show: false },
      },
      yAxis: {
        type: 'log', logBase: 10, min: Math.floor(lo * 0.85), max: Math.ceil(ath * 1.08),
        axisLabel: {
          color: FAINT, fontSize: 11,
          formatter: v => v >= 1e6 ? (v / 1e6).toFixed(1).replace(/\.0$/, '') + 'M'
            : v >= 1000 ? (v / 1000).toFixed(v >= 10000 ? 0 : 1).replace(/\.0$/, '') + 'k'
            : fmt(v, 0),
        },
        splitLine: { lineStyle: { color: GRID } }, axisLine: { show: false },
      },
      dataZoom: [{ type: 'inside' }],
      series: [{
        type: 'line', name: 'BTC', data: close, showSymbol: false,
        lineStyle: { width: 2, color: '#2F6BFF' }, itemStyle: { color: '#2F6BFF' },
        areaStyle: {
          color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [
            { offset: 0, color: 'rgba(47,107,255,.16)' }, { offset: 1, color: 'rgba(47,107,255,0)' }])
        },
        emphasis: { disabled: true },
      }],
    }, { notMerge: true });
  }

  /* ---------------- 启动 ---------------- */
  function boot() {
    renderHome();
    // A股默认标签
    $('#a-current').hidden = false;
    $('#a-cycle').hidden = true;
    route();
  }
  boot();
})();
