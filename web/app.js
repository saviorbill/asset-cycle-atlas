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

  let narrowAt = window.innerWidth <= 900;
  window.addEventListener('resize', () => {
    // 跨过窄屏断点（900px）时重绘地图：WebGL 与移动列表切换
    const nowNarrow = window.innerWidth <= 900;
    if (nowNarrow !== narrowAt) {
      narrowAt = nowNarrow;
      const home = document.getElementById('view-home');
      if (dotsData && home && !home.hidden && W.home) renderWorldMap(W.home.world || []);
      if (chinaDots && home && !home.hidden) renderChinaMap();
      if (charts['corr-heat1'] && charts['corr-heat1'].getDom().offsetParent) renderCorr();
    }
    Object.keys(charts).forEach(k => {
      const c = charts[k];
      if (c && c.getDom() && c.getDom().offsetParent) c.resize();
    });
    // 地图尺寸变了，悬浮标签与指引线的像素位置要重算
    if (charts['world-map']) {
      const home = document.getElementById('view-home');
      if (home && !home.hidden) { renderPins(charts['world-map']); renderCnPins(charts['cn-map']); }
    }
  });

  /* ---------------- 路由 ---------------- */
  const ROUTES = { home: 'view-home', intro: 'view-home', 'a-share': 'view-a', goods: 'view-goods', us: 'view-us', jp: 'view-jp', gold: 'view-goods', oil: 'view-oil', btc: 'view-btc', cta: 'view-cta', option: 'view-option', sector: 'view-sector', monitor: 'view-monitor', weekly: 'view-weekly', invest: 'view-invest' };
  // 美股/日股/原油/比特币暂未上线：直接访问旧链接一律回到首页；旧 #gold 链接并入商品页
  const OFFLINE_ROUTES = { us: 1, jp: 1, oil: 1, btc: 1 };
  function route() {
    let key = (location.hash || '#home').slice(1).split('/')[0];
    if (OFFLINE_ROUTES[key]) { location.replace('#home'); return; }
    const sub = (location.hash || '').split('/')[1];
    if (key === 'weekly' && sub === 'sector') { location.replace('#a-share/sector'); return; }
    const view = ROUTES[key] || 'view-home';
    $$('main > section').forEach(s => { s.hidden = (s.id !== view); });
    const isAlloc = key === 'a-share' && (sub === 'alloc' || sub === 'strategy');
    $$('.nav-link').forEach(a => a.classList.toggle('on',
      (a.dataset.nav === 'home' && (key === 'home' || key === 'intro')) ||
      (a.dataset.nav === 'monitor' && key === 'monitor') ||
      (a.dataset.nav === 'invest' && (key === 'invest' || isAlloc || key === 'cta' || key === 'option' || key === 'sector'))));
    $$('.nav-drop').forEach(d => d.classList.remove('on'));
    if (key === 'goods' || (key === 'a-share' && !isAlloc)) $$('.nav-drop[data-drop="asset"]').forEach(d => d.classList.add('on'));

    if (view === 'view-a') renderA(key);
    if (view === 'view-goods') renderGoods(sub);
    if (view === 'view-us') renderMarket('us');
    if (view === 'view-jp') renderMarket('jp');
    if (view === 'view-btc') renderBtc();
    if (view === 'view-cta') renderCTA();
    if (view === 'view-option') renderOption();
    if (view === 'view-sector') renderSectorStrat();
    syncSectorLockUI();
    if (view === 'view-monitor') renderStrategyMonitor();
    if (view === 'view-weekly') renderWeekly(sub);
    // 从其他页面进入首页时补画地图（首次可能是在隐藏容器里加载完数据的）
    if (view === 'view-home') {
      const el = document.getElementById('world-map');
      const cm = charts['world-map'];
      if (dotsData && el && W.home && (window.innerWidth <= 900 || !cm || cm.getWidth() !== el.clientWidth)) {
        renderWorldMap(W.home.world || []);
      }
      const ce = document.getElementById('cn-map');
      const cc = charts['cn-map'];
      if (chinaDots && ce && (!cc || cc.getWidth() !== ce.clientWidth)) renderChinaMap();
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
  let dotsData = null, chinaDots = null;
  function renderHome() {
    const H = W.home;
    if (!H) return;
    $('#asof').textContent = H.asof;
    const fa = $('#foot-asof'); if (fa) fa.textContent = H.asof;
    if (dotsData) renderWorldMap(H.world || []);
    else {
      fetch('world-dots.json').then(r => r.json()).then(d => {
        dotsData = d;
        renderWorldMap(H.world || []);
      }).catch(() => {
        const el = $('#world-map');
        if (el) el.innerHTML = '<div class="placeholder">地图数据加载失败</div>';
      });
    }
    if (chinaDots) renderChinaMap();
    else {
      fetch('china-dots.json').then(r => r.json()).then(d => {
        chinaDots = d;
        renderChinaMap();
      }).catch(() => {});
    }
  }


  /* ---------------- 本周变动总览 ---------------- */
  let wkGrp = 'all';
  function stagePill(st) {
    if (!st) return '<span style="color:' + FAINT + '">—</span>';
    const main = st.split(' · ')[0];
    const sub = st.split(' · ').slice(1).join(' · ');
    const cls = (main === '牛市' || main === '扩张' || main === '修复') ? 'bull'
      : ((main === '熊市' || main === '回落' || main === '收缩') ? 'bear' : 'flat');
    return '<span class="stage-pill ' + cls + '">' + main + '</span>' +
      (sub ? '<div style="font-size:12px;color:' + MUTED + ';margin-top:3px;white-space:nowrap">' + sub + '</div>' : '');
  }

  function renderWeekly() {
    const D = W.weekly_changes;
    if (!D || !D.groups) return;
    const meta = $('#wk-meta');
    if (meta) meta.textContent = '统计区间 ' + (D.week_start || '') + ' ~ ' + (D.week_end || '') + '（周一至周五） · 每周六更新';

    const allRows = [];
    D.groups.forEach(g => g.rows.forEach(r => allRows.push(Object.assign({ grp: g.key, grpLabel: g.label }, r))));

    const c = chart('wk-asset-chart');
    if (c) {
      const sorted = allRows.slice().sort((a, b) => a.wk - b.wk);
      const rich = {};
      sorted.forEach((r, i) => {
        rich['ic' + i] = { backgroundColor: { image: r.flag }, width: 15, height: 15, align: 'right' };
        rich['tx' + i] = { color: INK, fontSize: 11.5, width: 74, align: 'left', padding: [0, 0, 0, 7] };
      });
      c.setOption({
        animation: false,
        grid: { left: 106, right: 56, top: 14, bottom: 26 },
        tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' },
          formatter: ps => { const r = sorted[ps[0].dataIndex];
            return '<b>' + r.name + '</b>（' + r.grpLabel + '）<br>本周：' + fmtSigned(r.wk, 2, '%') +
              ' ｜ 上周：' + fmtSigned(r.prev_wk, 2, '%') + '<br>年初至今：' + fmtSigned(r.ytd, 1, '%') +
              ' ｜ 52周分位：' + fmt(r.pct52, 0) + '%'; } },
        xAxis: { type: 'value', axisLabel: { color: FAINT, fontSize: 10, formatter: '{value}%' },
          splitLine: { lineStyle: { color: GRID } }, axisLine: { show: false } },
        yAxis: { type: 'category', data: sorted.map(r => r.name),
          axisLabel: { color: INK, fontSize: 11.5, formatter: (val, idx) => '{ic' + idx + '|}{tx' + idx + '|' + val + '}', rich: rich },
          axisTick: { show: false }, axisLine: { lineStyle: { color: GRID } } },
        series: [{ type: 'bar', barWidth: '62%',
          data: sorted.map(r => ({ value: r.wk, itemStyle: { color: r.wk >= 0 ? UP : DOWN, borderRadius: 1 },
            label: { position: r.wk >= 0 ? 'right' : 'left' } })),
          label: { show: true, position: 'right', fontSize: 10, color: MUTED,
            formatter: p => fmtSigned(p.value, 1, '%') },
          emphasis: { disabled: true } }],
      }, { notMerge: true });
    }

    const renderAssetTable = () => {
      const rows = wkGrp === 'all' ? allRows : allRows.filter(r => r.grp === wkGrp);
      rows.sort((a, b) => b.wk - a.wk);
      $('#wk-asset-table').innerHTML = '<table class="ind-table" style="width:100%;min-width:680px"><tr>' +
        '<th class="l">资产</th><th>最新收盘</th><th>本周涨跌</th><th>上周涨跌</th>' +
        '<th>年初至今</th><th>近52周分位</th></tr>' +
        rows.map(r => '<tr><td class="l" style="font-weight:600">' +
          (r.flag ? '<img src="' + r.flag + '" alt="" style="width:16px;height:16px;vertical-align:-3px;margin-right:7px;border-radius:2px">' : '') +
          r.name + '</td><td>' + fmt(r.last, 2) + '</td>' +
          '<td style="color:' + (r.wk >= 0 ? UP : DOWN) + ';font-weight:700">' + fmtSigned(r.wk, 2, '%') + '</td>' +
          '<td style="color:' + (r.prev_wk == null ? FAINT : (r.prev_wk >= 0 ? UP : DOWN)) + '">' + fmtSigned(r.prev_wk, 2, '%') + '</td>' +
          '<td style="color:' + (r.ytd == null ? FAINT : (r.ytd >= 0 ? UP : DOWN)) + '">' + fmtSigned(r.ytd, 1, '%') + '</td>' +
          '<td>' + fmt(r.pct52, 0) + '%</td></tr>').join('') + '</table>';
    };
    renderAssetTable();
    $$('#wk-asset-tabs .seg-btn').forEach(b => b.addEventListener('click', () => {
      $$('#wk-asset-tabs .seg-btn').forEach(x => x.classList.toggle('on', x === b));
      wkGrp = b.dataset.wkgrp;
      renderAssetTable();
    }));

    const wt = $('#wk-watch-table');
    if (wt) {
      wt.innerHTML = '<table class="ind-table" style="width:100%;min-width:820px"><tr>' +
        '<th class="l">资产</th><th class="l">本周阶段</th><th class="l">上周阶段</th>' +
        '<th>六维总分</th><th>上周</th><th>周变化</th><th class="l">变动最大维度</th><th class="l">同阶段后 13 周</th></tr>' +
        (D.watch || []).map(r => {
          const dCol = r.delta == null ? FAINT : (r.delta > 0 ? UP : (r.delta < 0 ? DOWN : MUTED));
          const mv = (r.moves || []).map(m => m.dim + ' ' + fmtSigned(m.delta, 2)).join('、') || '—';
          const hist = r.fwd13_med != null
            ? '<span style="color:' + (r.fwd13_med >= 0 ? UP : DOWN) + '">中位 ' + fmtSigned(r.fwd13_med, 1, '%') + '</span> <span style="color:' + MUTED + '">· 胜率 ' + fmt(r.fwd13_win, 0) + '%' + (r.fwd13_n ? '（' + r.fwd13_n + '周）' : '') + '</span>'
            : '<span style="color:' + FAINT + '">—</span>';
          return '<tr' + (r.stage_changed ? ' style="background:#FFFDF7"' : '') + '>' +
            '<td class="l" style="font-weight:600">' + r.name + (r.stage_changed ? ' <span class="chg-tag warn">阶段切换</span>' : '') + '</td>' +
            '<td class="l">' + stagePill(r.cur_stage) + '</td><td class="l">' + stagePill(r.prev_stage) + '</td>' +
            '<td style="font-weight:600">' + fmtSigned(r.score, 2) + '</td><td style="color:' + MUTED + '">' + fmtSigned(r.prev_score, 2) + '</td>' +
            '<td style="color:' + dCol + ';font-weight:600">' + fmtSigned(r.delta, 2) + '</td>' +
            '<td class="l" style="font-size:12.5px;color:' + INK + '">' + mv + '</td><td class="l">' + hist + '</td></tr>';
        }).join('') + '</table>';
    }

    const sw = $('#wk-strat-wrap');
    if (sw && D.strategies) {
      const A = D.strategies.alloc, C = D.strategies.cta, O = D.strategies.option;
      const chgTags = (arr, cls, prefix) => (arr && arr.length ? arr.map(x => '<span class="chg-tag ' + cls + '">' + prefix + ' ' + x + '</span>').join('') : '');
      const allocChg = A.changed
        ? (chgTags(A.last_switch && A.last_switch.out, 'out', '调出') + chgTags(A.last_switch && A.last_switch.inn, 'in', '调入'))
        : '<span class="chg-tag same">本周无调仓</span>';
      const ctaChg = C.changed
        ? (chgTags(C.entered, 'in', '新进') + chgTags(C.exited, 'out', '离场') + chgTags(C.flipped, 'warn', '转向'))
        : '<span class="chg-tag same">持仓池无变动</span>';
      const trdSum = (O.week_trades || []).length
        ? '本周成交 ' + O.week_trades.length + ' 笔（<span style="color:' + (O.week_trades.reduce((s, t) => s + t.pnl, 0) >= 0 ? UP : DOWN) + '">' +
          fmtSigned(O.week_trades.reduce((s, t) => s + t.pnl, 0), 0, '元') + '</span>）'
        : '';
      sw.innerHTML = '<table class="ind-table" style="width:100%;min-width:680px"><tr>' +
        '<th class="l">策略</th><th class="l">本周持仓 / 信号</th><th class="l">较上周变动</th><th class="l">入口</th></tr>' +
        '<tr><td class="l" style="font-weight:600">指数策略</td>' +
          '<td class="l"><b>持有 ' + A.picks.join(' + ') + '</b></td>' +
          '<td class="l">' + allocChg + '</td>' +
          '<td class="l"><a href="#a-share/alloc" style="color:' + GOLD + '">详情 →</a></td></tr>' +
        '<tr><td class="l" style="font-weight:600">CTA策略</td>' +
          '<td class="l"><b>' + C.cur.filter(x => x.dir === '空').length + ' 空 ' + C.cur.filter(x => x.dir === '多').length + ' 多</b>' +
          ' <span style="font-size:12px;color:' + MUTED + '">' + C.cur.map(x => x.name + x.dir).join('、') + '</span></td>' +
          '<td class="l">' + ctaChg + '</td>' +
          '<td class="l"><a href="#cta" style="color:' + GOLD + '">详情 →</a></td></tr>' +
        '<tr><td class="l" style="font-weight:600">期权策略</td>' +
          '<td class="l"><b>' + (O.fired ? '已触发买入' : (O.n_pos ? '持仓中' : '空仓等待')) + '</b></td>' +
          '<td class="l">' + (trdSum || '<span class="chg-tag same">无成交</span>') + '</td>' +
          '<td class="l"><a href="#option" style="color:' + GOLD + '">详情 →</a></td></tr></table>';
    }
  }

  /* ---------------- 本周变动总览 · A股板块子页 ---------------- */
  let wksKind = 'themes', wksSort = 'score', wksDir = -1, wksSel = null, wksLoading = false, wksDetView = 'nav';
  const WKS_COLORS = { '重点配置': UP, '积极关注': '#C77D2E', '中性观察': '#7A8799', '暂避偏弱': '#B0B8C4' };
  const WKS_STCLS = { '重点配置': 'st-1', '积极关注': 'st-2', '中性观察': 'st-3', '暂避偏弱': 'st-4' };

  function ensureSectorWeekly(cb) {
    if (W.weekly_sector) { cb(); return; }
    if (wksLoading) return;
    wksLoading = true;
    const s = document.createElement('script');
    s.src = 'sector_weekly.js?v=' + (window.WAW_BUILD_V || '20261228');
    s.onload = s.onerror = () => { wksLoading = false; cb(); };
    document.head.appendChild(s);
  }

  function wksStatus(grade, crowded) {
    return '<span class="wks-status ' + (WKS_STCLS[grade] || 'st-3') + '"><i></i>' + grade + '</span>' +
      (crowded ? '<span class="wks-hot-tag">拥挤</span>' : '');
  }

  function sparkSvg(arr, w, h, color, gid) {
    const vs = (arr || []).filter(v => v != null && isFinite(v));
    if (vs.length < 2) return '';
    const lo = Math.min.apply(null, vs), hi = Math.max.apply(null, vs);
    const span = (hi - lo) || 1;
    const pts = vs.map((v, i) => [
      +(1 + i * (w - 2) / (vs.length - 1)).toFixed(1),
      +(h - 2 - (v - lo) / span * (h - 4)).toFixed(1),
    ]);
    const d = pts.map((p, i) => (i ? 'L' : 'M') + p[0] + ',' + p[1]).join('');
    const area = d + 'L' + pts[pts.length - 1][0] + ',' + h + 'L' + pts[0][0] + ',' + h + 'Z';
    return '<svg width="' + w + '" height="' + h + '" viewBox="0 0 ' + w + ' ' + h + '" style="display:block">' +
      '<defs><linearGradient id="' + gid + '" x1="0" y1="0" x2="0" y2="1">' +
      '<stop offset="0%" stop-color="' + color + '" stop-opacity=".16"/>' +
      '<stop offset="100%" stop-color="' + color + '" stop-opacity="0"/></linearGradient></defs>' +
      '<path d="' + area + '" fill="url(#' + gid + ')"/>' +
      '<path d="' + d + '" fill="none" stroke="' + color + '" stroke-width="1.3" stroke-linejoin="round" stroke-linecap="round"/></svg>';
  }

  function wksMiniBars(arr, w, h) {
    const vs = (arr || []).slice(-12);
    if (!vs.length) return '';
    const mx = Math.max.apply(null, vs.map(v => Math.abs(v))) || 1;
    const bw = Math.max(3, Math.floor((w - (vs.length - 1) * 3) / vs.length));
    return '<div style="display:flex;align-items:center;gap:3px;height:' + h + 'px;width:100%">' +
      vs.map(v => '<span title="' + fmtSigned(v, 1, ' 亿') + '" style="flex:1;height:' + Math.max(2, Math.round(Math.abs(v) / mx * (h - 4))) +
        'px;background:' + (v >= 0 ? 'rgba(210,59,59,.72)' : 'rgba(14,159,110,.65)') + ';border-radius:1px"></span>').join('') + '</div>';
  }

  function renderSectorWeekly() {
    const S = W.weekly_sector;
    if (!S || !S.themes) return;
    const themes = S.themes;
    if (!wksSel || !S.histories[wksKind][wksSel]) wksSel = themes[0].sector;

    const meta = $('#sec-meta');
    if (meta) meta.innerHTML = '<span style="display:inline-block;width:6px;height:6px;border-radius:50%;background:#0E9F6E;margin-right:6px;vertical-align:1px"></span>' +
      '';

    bindSectorControls();
    renderSectorTable();
    renderSectorDetail(false);
    renderSectorCatalysts();
    if (window.__pendingSector) {
      const target = window.__pendingSector;
      window.__pendingSector = null;
      wksJumpTo(target);
    }
  }

  /* 四象限与资金流分布（点击展开时才初始化，避免隐藏容器 0 宽渲染） */
  function renderSectorExtraCharts() {
    const S = W.weekly_sector;
    if (!S || !S.themes) return;
    const themes = S.themes;
    // 四象限：相对强度 × 资金趋势（带象限角标）
    const qc = chart('wks-quad-chart');
    if (qc) {
      const qData = themes.map(r => ({
        name: r.sector, value: [r.rs20, r.flow_ratio, Math.max(13, Math.min(40, 9 + r.amt_share * 4.2))],
        itemStyle: { color: WKS_COLORS[r.grade] || '#8A97A8', opacity: r.crowded ? 0.5 : 0.82, borderColor: r.crowded ? '#C77D2E' : '#fff', borderWidth: r.crowded ? 1.4 : 1, borderType: r.crowded ? 'dashed' : 'solid' },
        label: { show: true, formatter: r.sector, position: 'top', fontSize: 10.5, color: r.sector === wksSel ? UP : INK, fontWeight: r.sector === wksSel ? 700 : 400 },
      }));
      const quadLbl = (txt, pos, align) => Object.assign({
        type: 'text', silent: true, style: { text: txt, fill: '#A3AEBF', fontSize: 10.5, fontWeight: 500, align: align || 'left' },
      }, pos);
      qc.setOption({
        animation: false,
        grid: { left: 54, right: 24, top: 30, bottom: 42 },
        graphic: [
          quadLbl('左侧潜伏 · 资金逆势流入', { left: 62, top: 36 }),
          quadLbl('量价齐升 · 强度与资金共振', { right: 28, top: 36 }, 'right'),
        ],
        tooltip: { trigger: 'item', backgroundColor: '#fff', borderColor: '#E5EBF3', borderWidth: 1,
          padding: [8, 11], textStyle: { color: INK, fontSize: 12 },
          extraCssText: 'box-shadow:0 6px 20px rgba(10,24,48,.08);border-radius:7px;',
          formatter: p => { const r = themes.find(x => x.sector === p.name);
            return '<b>' + r.sector + '</b> · ' + r.grade + '（' + fmt(r.score, 1) + ' 分）<br>' +
              '20 日超额：' + fmtSigned(r.rs20, 2, '%') + ' ｜ 60 日超额：' + fmtSigned(r.rs60, 2, '%') + '<br>' +
              '20 日主力净流入：' + fmtSigned(r.mf20, 1, ' 亿') + '（占成交 ' + fmtSigned(r.flow_ratio, 2, '%') + '）<br>' +
              '拥挤度分位：' + r.crowd_pct + '% ｜ 近 1 年最大回撤：' + fmt(r.mdd_1y, 1) + '%'; } },
        xAxis: { type: 'value', name: '20 日相对沪深300 超额收益（%）', nameLocation: 'middle', nameGap: 26,
          nameTextStyle: { color: MUTED, fontSize: 11 }, axisLabel: { color: FAINT, fontSize: 10, formatter: '{value}%' },
          splitLine: { lineStyle: { color: 'rgba(10,24,48,.05)' } }, axisLine: { lineStyle: { color: GRID } } },
        yAxis: { type: 'value', scale: true, name: '主力净流入 / 成交额（%）', nameTextStyle: { color: MUTED, fontSize: 11 },
          axisLabel: { color: FAINT, fontSize: 10, formatter: v => fmt(v, 2) + '%' },
          splitLine: { lineStyle: { color: 'rgba(10,24,48,.05)' } }, axisLine: { lineStyle: { color: GRID } } },
        series: [{ type: 'scatter', data: qData, labelLayout: { hideOverlap: true },
          markLine: { silent: true, symbol: 'none', label: { show: false },
            lineStyle: { color: 'rgba(10,24,48,.16)', type: 'dashed' }, data: [{ xAxis: 0 }, { yAxis: 0 }] } }],
      }, { notMerge: true });
      qc.off('click');
      qc.on('click', p => { wksSel = p.name; renderSectorTable(); renderSectorDetail(true); });
    }

    // 主力资金双向条形列表（Top 6 流入 / Bottom 6 流出）
    const flBox = $('#wks-flow-list');
    if (flBox) {
      const byMf = themes.slice().sort((a, b) => b.mf20 - a.mf20);
      const sel = byMf.slice(0, 6).concat(byMf.slice(-6));
      const mx = Math.max.apply(null, sel.map(r => Math.abs(r.mf20))) || 1;
      flBox.innerHTML = sel.map(r => {
        const w = Math.max(1.5, Math.abs(r.mf20) / mx * 50);
        const pos = r.mf20 >= 0;
        const st = pos ? 'left:50%;width:' + w + '%;background:rgba(210,59,59,.78)'
                       : 'right:50%;width:' + w + '%;background:rgba(14,159,110,.72)';
        return '<div class="wks-fl-row" data-wkssec="' + r.sector + '" title="近 4 周中 ' + r.pos_wks + ' 周净流入">' +
          '<span class="nm">' + r.sector + '</span>' +
          '<span class="wks-fl-track"><i class="wks-fl-bar" style="' + st + '"></i></span>' +
          '<span class="wks-fl-val" style="color:' + (pos ? UP : DOWN) + '">' + (pos ? '+' : '') + fmt(r.mf20, 1) + '</span></div>';
      }).join('');
      $$('#wks-flow-list .wks-fl-row').forEach(el => el.addEventListener('click', () => {
        wksSel = el.dataset.wkssec; renderSectorTable(); renderSectorDetail(true);
      }));
    }
  }

  function bindSectorControls() {
    if (window.__wksBound) return;
    window.__wksBound = true;
    $$('#wks-kind button').forEach(b => b.addEventListener('click', () => {
      $$('#wks-kind button').forEach(x => x.classList.toggle('on', x === b));
      wksKind = b.dataset.wkskind;
      wksSort = 'score'; wksDir = -1;
      const si = $('#wks-search');
      if (si) { si.style.display = wksKind === 'industries' ? '' : 'none'; si.value = ''; }
      const first = (W.weekly_sector[wksKind] || [])[0];
      wksSel = first ? first.sector : null;
      renderSectorTable();
      renderSectorDetail(false);
    }));
    $$('#wks-det-tabs button').forEach(b => b.addEventListener('click', () => {
      $$('#wks-det-tabs button').forEach(x => x.classList.toggle('on', x === b));
      wksDetView = b.dataset.detview;
      renderSectorDetailChart();
    }));
    const si = $('#wks-search');
    if (si) si.addEventListener('input', () => renderSectorTable());
    const xb = $('#wks-extra-btn');
    if (xb) xb.addEventListener('click', () => {
      const box = $('#wks-extra');
      box.hidden = !box.hidden;
      xb.textContent = box.hidden ? '相对强度 × 资金趋势分布图 ＋' : '相对强度 × 资金趋势分布图 －';
      if (!box.hidden) renderSectorExtraCharts();
    });
  }

  function renderSectorTable() {
    const S = W.weekly_sector;
    const box = $('#wks-table');
    if (!S || !box) return;
    const q = (($('#wks-search') || {}).value || '').trim();
    let rows = (S[wksKind] || []).slice();
    if (q) rows = rows.filter(r => r.sector.indexOf(q) >= 0);
    rows.sort((a, b) => {
      const va = a[wksSort], vb = b[wksSort];
      if (typeof va === 'string') return wksDir * va.localeCompare(vb, 'zh');
      return wksDir * ((va == null ? -1e9 : va) - (vb == null ? -1e9 : vb));
    });
    const cnt = $('#wks-count');
    if (cnt) cnt.textContent = rows.length;
    const cols = [
      { k: 'score', t: '综合分' }, { k: 'wk', t: '本周' }, { k: 'rs20', t: '20日超额' },
      { k: 'mdd_1y', t: '近1年回撤' }, { k: 'mf20', t: '20日主力' }, { k: 'crowd_pct', t: '拥挤度' },
    ];
    const ths = '<tr><th style="width:36px">#</th><th class="l">板块</th><th class="l">评级</th>' +
      cols.map(c => '<th class="sortable' + (wksSort === c.k ? ' sorted' : '') + '" data-wkssort="' + c.k + '">' + c.t +
        ' <span style="font-size:9px;opacity:' + (wksSort === c.k ? '1' : '.45') + '">' +
        (wksSort === c.k ? (wksDir < 0 ? '↓' : '↑') : '↕') + '</span></th>').join('') +
      '<th>近24周</th><th class="l" style="min-width:240px">配置逻辑与催化</th></tr>';
    const body = rows.map((r, i) => {
      const col = v => v == null ? FAINT : (v >= 0 ? UP : DOWN);
      const H = (S.histories[wksKind] || {})[r.sector] || {};
      const scCol = r.score >= 68 ? UP : (r.score < 44 ? '#A3AEBF' : '#2F6BFF');
      return '<tr class="wks-row' + (r.sector === wksSel ? ' on' : '') + '" data-wkssec="' + r.sector + '">' +
        '<td style="font-family:var(--mono);font-size:11px;color:' + FAINT + '">' + String(q ? r.rank : i + 1).padStart(2, '0') + '</td>' +
        '<td class="l" style="font-weight:600;color:var(--ink)">' + r.sector + '</td>' +
        '<td class="l">' + wksStatus(r.grade, r.crowded) + '</td>' +
        '<td><span class="wks-score-cell"><span class="wks-score-track"><i style="width:' + r.score + '%;background:' + scCol + '"></i></span>' +
          '<b style="color:' + (r.score >= 68 ? UP : 'var(--ink)') + ';font-weight:650">' + fmt(r.score, 1) + '</b></span></td>' +
        '<td style="color:' + col(r.wk) + '">' + fmtSigned(r.wk, 2, '%') + '</td>' +
        '<td style="color:' + col(r.rs20) + ';font-weight:600">' + fmtSigned(r.rs20, 2, '%') + '</td>' +
        '<td style="color:' + DOWN + '">' + fmt(r.mdd_1y, 1) + '%</td>' +
        '<td style="color:' + col(r.mf20) + '">' + fmtSigned(r.mf20, 1) + '</td>' +
        '<td>' + sparkSvg((H.nav || []).slice(-24), 66, 20, r.wk >= 0 ? UP : '#7A8799', 'wsg' + i) + '</td>' +
        '<td style="color:' + (r.crowd_pct >= 85 ? '#B54708;font-weight:600' : 'var(--muted)') + '">' + r.crowd_pct + '%</td>' +
        '<td class="l wks-reason-cell" title="' + r.reason.replace(/"/g, '&quot;') + '">' + r.reason + '</td></tr>';
    }).join('');
    box.innerHTML = '<table class="wks-tbl" style="min-width:1040px">' + ths + body + '</table>';
    $$('#wks-table .sortable').forEach(th => th.addEventListener('click', () => {
      const k = th.dataset.wkssort;
      if (wksSort === k) wksDir = -wksDir; else { wksSort = k; wksDir = -1; }
      renderSectorTable();
    }));
    $$('#wks-table .wks-row').forEach(tr => tr.addEventListener('click', () => {
      wksSel = tr.dataset.wkssec;
      renderSectorTable();
      renderSectorDetail(true);
    }));
  }

  function renderSectorDetail(scrollTo) {
    const S = W.weekly_sector;
    const panel = $('#wks-detail');
    if (!S || !panel || !wksSel) return;
    const r = (S[wksKind] || []).find(x => x.sector === wksSel) || S[wksKind][0];
    if (!r || !(S.histories[wksKind] || {})[r.sector]) return;
    panel.hidden = false;
    $('#wks-det-title').innerHTML = r.sector + ' ' + wksStatus(r.grade, r.crowded) +
      '<span style="font-family:var(--mono);font-size:13px;font-weight:500;color:' + (r.score >= 68 ? UP : 'var(--muted)') + '">' + fmt(r.score, 1) + ' / 100</span>' +
      '<button type="button" class="wks-insp-close" id="wks-det-close">收起 ✕</button>';
    $('#wks-det-reason').innerHTML = r.reason + '。';
    const dims = [['相对强度', r.rs_score], ['资金趋势', r.cap_score], ['估值位置', r.val_score], ['事件催化', r.cat_score], ['拥挤安全', r.pos_score]];
    $('#wks-det-bars').innerHTML = dims.map(d =>
      '<div class="wks-dim-row"><span>' + d[0] + '</span><span class="wks-dim-track"><i style="width:' + d[1] + '%"></i></span><b>' + d[1] + '</b></div>').join('');
    $('#wks-det-stats').innerHTML =
      '<div>近1年最大回撤<b style="color:' + DOWN + '">' + fmt(r.mdd_1y, 1) + '%</b></div>' +
      '<div>距52周高点<b>' + fmt(r.dd_now, 1) + '%</b></div>' +
      '<div>PE 中位 / 5年分位<b>' + (r.pe != null ? fmt(r.pe, 1) + '× / ' + r.pe_pct + '%' : '—') + '</b></div>' +
      '<div>拥挤度 / 成交占比<b>' + r.crowd_pct + '% / ' + fmt(r.amt_share, 2) + '%</b></div>' +
      '<div>20日主力净流入<b style="color:' + (r.mf20 >= 0 ? UP : DOWN) + '">' + fmtSigned(r.mf20, 1, ' 亿') + '</b></div>' +
      '<div>20日龙虎榜净买<b style="color:' + (r.lhb20 >= 0 ? UP : DOWN) + '">' + fmtSigned(r.lhb20, 1, ' 亿') + '</b></div>';
    const closeBtn = $('#wks-det-close');
    if (closeBtn) closeBtn.onclick = () => { panel.hidden = true; wksSel = null; renderSectorTable(); };

    renderSectorDetailChart();
    const evTxt = (r.ev_list || []).length ? '<b style="color:var(--ink-2)">政策催化：</b>' + r.ev_list.join('；') : '';
    const catBits = [];
    if (r.c_hits) catBits.push('涨停概念命中 ' + r.c_hits);
    if (r.hot_cnt) catBits.push('人气前200个股 ' + r.hot_cnt + ' 只');
    if (r.lhb20) catBits.push('龙虎榜净买 ' + fmtSigned(r.lhb20, 1, ' 亿'));
    $('#wks-det-cat').innerHTML = [evTxt, catBits.join(' · ')].filter(Boolean).join('<br>') || '近期无显著政策事件或龙虎榜催化。';
    if (scrollTo) panel.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  }

  function renderSectorDetailChart() {
    const S = W.weekly_sector;
    if (!S || !wksSel) return;
    const r = (S[wksKind] || []).find(x => x.sector === wksSel);
    const H = r && (S.histories[wksKind] || {})[r.sector];
    if (!H) return;
    const dc = chart('wks-det-chart');
    if (!dc) return;
    const axisX = { type: 'category', data: H.dates, axisLabel: { color: FAINT, fontSize: 10, interval: 16, hideOverlap: true },
      axisTick: { show: false }, axisLine: { lineStyle: { color: GRID } } };
    const axisY = { type: 'value', scale: true, axisLabel: { color: FAINT, fontSize: 10 },
      splitLine: { lineStyle: { color: 'rgba(10,24,48,.05)' } }, axisLine: { show: false } };
    const tip = { trigger: 'axis', backgroundColor: '#fff', borderColor: '#E5EBF3', borderWidth: 1,
      padding: [7, 10], textStyle: { color: INK, fontSize: 12 }, extraCssText: 'box-shadow:0 6px 20px rgba(10,24,48,.08);border-radius:7px;' };
    let opt;
    if (wksDetView === 'rs') {
      opt = {
        animation: false, grid: { left: 42, right: 20, top: 18, bottom: 26 }, tooltip: tip, xAxis: axisX, yAxis: axisY,
        series: [{ name: '相对强弱（起点=100）', type: 'line', data: H.rs, showSymbol: false, smooth: true,
          lineStyle: { width: 1.8, color: '#2F6BFF' }, itemStyle: { color: '#2F6BFF' },
          areaStyle: { color: 'rgba(47,107,255,.07)' },
          markLine: { silent: true, symbol: 'none', label: { show: false }, lineStyle: { color: 'rgba(10,24,48,.18)', type: 'dashed' }, data: [{ yAxis: 100 }] } }],
      };
    } else if (wksDetView === 'flow') {
      opt = {
        animation: false, grid: { left: 44, right: 20, top: 18, bottom: 26 }, tooltip: tip,
        xAxis: Object.assign({}, axisX, { data: H.flow_dates, axisLabel: { color: FAINT, fontSize: 10, interval: 1, hideOverlap: true } }),
        yAxis: axisY,
        series: [{ name: '周度主力净流入（亿）', type: 'bar', barWidth: '56%',
          data: H.flow_wk.map(v => ({ value: v, itemStyle: { color: v >= 0 ? UP : DOWN, borderRadius: 1.5 } })) }],
      };
    } else {
      opt = {
        animation: false, grid: { left: 42, right: 20, top: 30, bottom: 26 },
        legend: { top: 0, right: 0, itemWidth: 14, itemHeight: 2, textStyle: { color: MUTED, fontSize: 11 }, data: [r.sector, '沪深300'] },
        tooltip: tip, xAxis: axisX, yAxis: axisY,
        series: [
          { name: r.sector, type: 'line', data: H.nav, showSymbol: false, smooth: true,
            lineStyle: { width: 2, color: UP }, itemStyle: { color: UP }, areaStyle: { color: 'rgba(210,59,59,.04)' } },
          { name: '沪深300', type: 'line', data: H.bench, showSymbol: false, smooth: true,
            lineStyle: { width: 1.3, color: '#8A97A8' }, itemStyle: { color: '#8A97A8' } },
        ],
      };
    }
    dc.setOption(opt, { notMerge: true });
  }

  function wksJumpTo(sector) {
    const S = W.weekly_sector;
    if (!S) return;
    if (S.themes.some(x => x.sector === sector)) wksKind = 'themes';
    else if (S.industries.some(x => x.sector === sector)) wksKind = 'industries';
    else return;
    $$('#wks-kind button').forEach(x => x.classList.toggle('on', x.dataset.wkskind === wksKind));
    const si = $('#wks-search');
    if (si) { si.style.display = wksKind === 'industries' ? '' : 'none'; si.value = ''; }
    wksSel = sector;
    renderSectorTable();
    renderSectorDetail(true);
  }

  function renderSectorCatalysts() {
    const S = W.weekly_sector;
    if (!S) return;
    const cc = $('#wks-concepts');
    if (cc) {
      const list = (S.hot_concepts || []).slice(0, 8);
      const mx = Math.max.apply(null, list.map(c => c.up_nums).concat([1]));
      cc.innerHTML = list.map((c, i) =>
        '<div class="wks-cp-row"><span class="wks-cp-rank">' + String(i + 1).padStart(2, '0') + '</span>' +
          '<div><div class="wks-cp-name">' + c.name + '<span class="wks-cp-stat">' + (c.up_stat || '') + '</span></div>' +
          '<div class="wks-cp-secs">映射：' + ((c.sectors || []).join(' / ') || '综合主题') + '</div></div>' +
          '<div class="wks-cp-right"><div class="wks-cp-nums">' + c.up_nums + '<span style="font-weight:400;color:var(--faint)"> 家次</span></div>' +
          '<div class="wks-cp-bar"><i style="width:' + Math.max(4, Math.round(c.up_nums / mx * 100)) + '%"></i></div></div></div>').join('');
    }
    const ev = $('#wks-events');
    if (ev) {
      ev.innerHTML = (S.events || []).length ? (S.events || []).slice(0, 6).map(e =>
        '<div class="wks-ev"><span class="wks-ev-date">' + e.date.slice(5) + '</span><span class="wks-ev-dot"></span>' +
          '<div><div class="wks-ev-title"><span class="wks-ev-type">' + e.type + '</span>' + e.title + '</div>' +
          ((e.sectors || []).length ? '<div class="wks-ev-secs">' + e.sectors.map(s => '<button type="button" data-wksjump="' + s + '">→ ' + s + '</button>').join('') + '</div>' : '') +
          '</div></div>').join('') : '<div style="color:' + FAINT + ';font-size:12px">近 45 天暂无新增政策事件。</div>';
      $$('#wks-events [data-wksjump]').forEach(b => b.addEventListener('click', () => wksJumpTo(b.dataset.wksjump)));
    }
    const note = $('#wks-note');
    if (note) {
      note.textContent = '口径：主题市值加权 / 行业等权 · 主力 = 大单+超大单净流入 · 拥挤度 = 20 日成交占比近 3 年分位（≥85% 预警） · ' + S.method + ' · 五维评分仅作周度热度参考，非买卖信号；实际交易调仓以「板块轮动」策略页为准';
    }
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
    const baseT = [[], [], []], hotT = [[], [], []], reliefShadow = [];
    for (let k = 0; k < d.dots.length; k++) {
      const it = d.dots[k];
      if (it[0] % step || it[1] % step) continue;
      const lon = d.lon0 + it[0] * d.step;
      const lat = d.lat0 + it[1] * d.step;
      const w = 0.5 + 0.5 * Math.sin(lon * 0.065 + lat * 0.045) * Math.cos(lat * 0.095 - 0.4);
      const tier = w > 0.72 ? 2 : (w > 0.36 ? 1 : 0);
      (it[2] ? hotT : baseT)[tier].push([lon, lat]);
      if (tier === 2 && !narrow) reliefShadow.push([lon + 0.55, lat - 0.7]);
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

    // ---- 开市状态：按各市场当地时间的常规交易时段 ----
    const OPEN_SESS = {
      cn300: ['Asia/Shanghai', [[570, 690], [780, 900]]],
      hk: ['Asia/Hong_Kong', [[570, 720], [780, 960]]],
      jp: ['Asia/Tokyo', [[540, 690], [750, 930]]],
      kr: ['Asia/Seoul', [[540, 930]]],
      in: ['Asia/Kolkata', [[555, 930]]],
      de: ['Europe/Berlin', [[540, 1050]]],
      fr: ['Europe/Paris', [[540, 1050]]],
      uk: ['Europe/London', [[480, 990]]],
      tw: ['Asia/Taipei', [[540, 810]]],
      sg: ['Asia/Singapore', [[540, 1020]]],
      ca: ['America/Toronto', [[570, 960]]],
      br: ['America/Sao_Paulo', [[600, 1020]]],
      au: ['Australia/Sydney', [[600, 960]]],
      us: ['America/New_York', [[570, 960]]],
    };
    const _nowD = new Date();
    const _tzFmt = {};
    const _isOpen = {};
    list.forEach(x => {
      const cfg = OPEN_SESS[x.key];
      if (!cfg) return;
      try {
        if (!_tzFmt[cfg[0]]) _tzFmt[cfg[0]] = new Intl.DateTimeFormat('en-US', { timeZone: cfg[0], weekday: 'short', hour: '2-digit', minute: '2-digit', hour12: false });
        const o = {};
        _tzFmt[cfg[0]].formatToParts(_nowD).forEach(pt => { o[pt.type] = pt.value; });
        const wd = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'].indexOf(o.weekday);
        const mins = (parseInt(o.hour, 10) % 24) * 60 + parseInt(o.minute, 10);
        _isOpen[x.key] = wd >= 1 && wd <= 5 && cfg[1].some(r => mins >= r[0] && mins < r[1]);
      } catch (err) { _isOpen[x.key] = false; }
    });
    all.forEach(m => { m.open = !!_isOpen[m.key]; });
    list.forEach(x => { x.open = !!_isOpen[x.key]; });
    const openList = all.filter(m => m.open);

    // ---- 相关性（近 5 年均值）→ 悬停联动 ----
    const corrW = window.WAW && window.WAW.corr;
    const CORR_KEY = { us: '标普500', ca: '加拿大TSX', de: '德国DAX', fr: '法国CAC40', uk: '英国富时100', jp: '日经225', kr: '韩国综合', in: '印度SENSEX', hk: '恒生指数', cn300: '沪深300', au: '澳洲ASX200', br: '巴西IBOV' };
    function worldCorrTop(key, cn) {
      if (!corrW || !corrW.assets) return [];
      const i = corrW.assets.indexOf(CORR_KEY[key]);
      if (i < 0) return [];
      const yrs = (corrW.years || []).slice(-5);
      const rows = [];
      Object.keys(CORR_KEY).forEach(k => {
        if (k === key) return;
        const j = corrW.assets.indexOf(CORR_KEY[k]);
        if (j < 0) return;
        let sum = 0, cnt = 0;
        yrs.forEach(y => { const mm = corrW.mat[y]; const v = mm && mm[i] ? mm[i][j] : null; if (v != null) { sum += v; cnt++; } });
        if (cnt) rows.push({ key: k, c: sum / cnt });
      });
      rows.sort((a, b) => b.c - a.c);
      return rows.filter(r => r.c > 0).slice(0, cn || 3);
    }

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
          if (!m.key) return '';
          return '<b>' + m.name + '</b><br>' +
            '当前点位 <b>' + fmt(m.last, m.last >= 10000 ? 0 : 1) + '</b><br>' +
            '今年涨跌 <b style="color:' + (m.ytd >= 0 ? UP : DOWN) + '">' +
            fmtSigned(m.ytd, 1, '%') + '</b>' +
            (m.open ? '　<span style="color:#2F6BFF;font-weight:600">● 交易中</span>'
                    : '　<span style="color:#8A97A8">○ 休市</span>');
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
        { type: 'scatter', data: reliefShadow, symbolSize: 3.8, silent: true, z: 0,
          large: true, largeThreshold: 500, progressive: 0, animation: false,
          itemStyle: { color: 'rgba(10,24,48,.10)' } },
        { type: 'scatter', data: baseT[0], symbolSize: 2.0, silent: true, z: 1,
          large: true, largeThreshold: 500, progressive: 0, animation: false, itemStyle: { color: '#DCE1E9' } },
        { type: 'scatter', data: baseT[1], symbolSize: 2.4, silent: true, z: 1,
          large: true, largeThreshold: 500, progressive: 0, animation: false, itemStyle: { color: '#CBD2DD' } },
        { type: 'scatter', data: baseT[2], symbolSize: 2.9, silent: true, z: 2,
          large: true, largeThreshold: 500, progressive: 0, animation: false, itemStyle: { color: '#B5BFCE' } },
        { type: 'scatter', data: hotT[0], symbolSize: 2.5, silent: true, z: 2,
          large: true, largeThreshold: 500, progressive: 0, animation: false, itemStyle: { color: '#7E8DA1' } },
        { type: 'scatter', data: hotT[1], symbolSize: 3.1, silent: true, z: 3,
          large: true, largeThreshold: 500, progressive: 0, animation: false, itemStyle: { color: '#5C6D86' } },
        { type: 'scatter', data: hotT[2], symbolSize: 3.7, silent: true, z: 3,
          large: true, largeThreshold: 500, progressive: 0, animation: false, itemStyle: { color: '#3D506B' } },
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
          type: 'scatter', z: 6, name: 'commodities',
          data: (W.home && W.home.commodities || []).map((c, i) => ({
            name: c.name, value: [-152, startLat - i * latGap],
            price: c.last, ytd: c.ytd, unit: c.unit, key: 'cmd:' + c.key,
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
          type: 'effectScatter', data: openList, z: 5,
          symbolSize: 11, rippleEffect: { scale: 2.6, brushType: 'stroke', period: 3.2 },
          itemStyle: { color: '#2F6BFF' }, label: { show: false }, silent: true
        },
        {
          type: 'lines', id: 'world-links', coordinateSystem: 'cartesian2d', z: 9, silent: true,
          lineStyle: { color: '#2F6BFF', width: 1.2, opacity: .6, curveness: 0.16 },
          effect: { show: true, period: 2.8, trailLength: 0.3, symbol: 'circle', symbolSize: 3.2, color: '#2F6BFF' },
          data: []
        }
      ]
    });
    c.off('click');
    c.on('click', p => {
      const m = p.data;
      if (!m) return;
      if (m.key === 'cn300') { location.hash = '#a-share'; return; }   // 仅中国点可点击
      if (m.key === 'gold' || m.key === 'cmd:gold') location.hash = '#gold';
      else if (m.key === 'btc' || m.key === 'cmd:btc') location.hash = '#btc';
      else if (m.key === 'brent' || m.key === 'cmd:brent') location.hash = '#oil';
    });
    let linkKeys = [];
    function setWorldLinks(key) {
      linkKeys.forEach(k => { if (pinEls[k]) pinEls[k].classList.remove('hl'); });
      linkKeys = [];
      if (!key || !pinEls[key]) { c.setOption({ series: [{ id: 'world-links', data: [] }] }); return; }
      const top = worldCorrTop(key, 3);
      const byKey = {};
      list.forEach(x => { byKey[x.key] = x; });
      const a = byKey[key];
      if (!top.length || !a) { c.setOption({ series: [{ id: 'world-links', data: [] }] }); return; }
      c.setOption({ series: [{ id: 'world-links', data: top.map(t => ({ coords: [[a.lon, a.lat], [byKey[t.key].lon, byKey[t.key].lat]] })) }] });
      linkKeys = top.map(t => t.key);
      linkKeys.forEach(k => { if (pinEls[k]) pinEls[k].classList.add('hl'); });
    }
    worldLinkHandler = setWorldLinks;

    c.off('mouseover');
    c.on('mouseover', p => {
      if (!p.data || !p.data.key || !pinEls[p.data.key]) return;
      pinEls[p.data.key].classList.add('hl');
      if (pinPaths[p.data.key]) pinPaths[p.data.key].classList.add('hl');
      c.dispatchAction({ type: 'highlight', seriesName: p.seriesName, dataIndex: p.dataIndex });
      setWorldLinks(p.data.key);
    });
    c.off('mouseout');
    c.on('mouseout', p => {
      if (!p.data || !p.data.key || !pinEls[p.data.key]) return;
      pinEls[p.data.key].classList.remove('hl');
      if (pinPaths[p.data.key]) pinPaths[p.data.key].classList.remove('hl');
      c.dispatchAction({ type: 'downplay', seriesName: p.seriesName, dataIndex: p.dataIndex });
      setWorldLinks(null);
    });

    renderPins(c);

  }

  /* 统一地图引线规范：低饱和石板蓝灰 + 微圆角直角折线 + 同色系精致小箭头 */
  const LEAD_STROKE = '#8B9BB8';
  const LEAD_WIDTH = '1.15';
  const LEAD_ARROW = '#8B9BB8';

  function roundedOrthoPath(pts, r) {
    r = r == null ? 4 : r;
    if (pts.length === 2) return 'M' + pts[0][0] + ' ' + pts[0][1] + ' L' + pts[1][0] + ' ' + pts[1][1];
    let d = 'M' + pts[0][0] + ' ' + pts[0][1];
    for (let i = 1; i < pts.length - 1; i++) {
      const p0 = pts[i - 1], p1 = pts[i], p2 = pts[i + 1];
      const d1 = Math.hypot(p1[0] - p0[0], p1[1] - p0[1]);
      const d2 = Math.hypot(p2[0] - p1[0], p2[1] - p1[1]);
      const rr = Math.min(r, d1 / 2, d2 / 2);
      if (rr < 0.5) { d += ' L' + p1[0] + ' ' + p1[1]; continue; }
      const ax = p1[0] - (p1[0] - p0[0]) / d1 * rr, ay = p1[1] - (p1[1] - p0[1]) / d1 * rr;
      const bx = p1[0] + (p2[0] - p1[0]) / d2 * rr, by = p1[1] + (p2[1] - p1[1]) / d2 * rr;
      d += ' L' + ax.toFixed(2) + ' ' + ay.toFixed(2) + ' Q' + p1[0] + ' ' + p1[1] + ' ' + bx.toFixed(2) + ' ' + by.toFixed(2);
    }
    const last = pts[pts.length - 1];
    return d + ' L' + last[0] + ' ' + last[1];
  }

  function leadMarkerDef(id) {
    return '<marker id="' + id + '" markerWidth="6" markerHeight="5" refX="5.2" refY="2.5" orient="auto" markerUnits="userSpaceOnUse">' +
      '<path d="M0 0.4 L5.5 2.5 L0 4.6 z" fill="' + LEAD_ARROW + '"/></marker>';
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
      '<br>今年涨跌 ' + v(w.ytd) +
      (w.open === true ? '　<span style="color:#2F6BFF;font-weight:600">● 交易中</span>'
                       : (w.open === false ? '　<span style="color:#8A97A8">○ 休市</span>' : ''));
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
  let worldLinkHandler = null;   // 首页世界地图：悬停联动相关市场（renderWorldMap 里挂上）
  const pinEls = {}, pinPaths = {};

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
    if (cfg.key) pinEls[cfg.key] = pin;
    pin.addEventListener('mouseenter', () => {
      showTip(host, pin, w);
      if (cfg.key && pinPaths[cfg.key]) pinPaths[cfg.key].classList.add('hl');
      if (hl && cmap) cmap.dispatchAction({ type: 'highlight', seriesName: hl.s, dataIndex: hl.i });
      if (worldLinkHandler && cfg.key) worldLinkHandler(cfg.key);
    });
    pin.addEventListener('mouseleave', () => {
      hideTip(host);
      if (cfg.key && pinPaths[cfg.key]) pinPaths[cfg.key].classList.remove('hl');
      if (hl && cmap) cmap.dispatchAction({ type: 'downplay', seriesName: hl.s, dataIndex: hl.i });
      if (worldLinkHandler && cfg.key) worldLinkHandler(null);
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
      defs += leadMarkerDef(mid);
      // 微圆角直角引线：先横后竖；同纬度时一条水平线，箭头停在圆点前 9px
      let pts;
      if (Math.abs(ap[1] - cp[1]) < 0.2) {
        const off = Math.min(9, Math.max(Math.abs(cp[0] - ap[0]) - 2, 3));
        const ex = cp[0] + (ap[0] > cp[0] ? off : -off);
        pts = [ap, [ex, cp[1]]];
      } else {
        const off = Math.min(9, Math.max(Math.abs(cp[1] - ap[1]) - 2, 3));
        const ey = cp[1] + (ap[1] < cp[1] ? -off : off);
        pts = [ap, [cp[0], ap[1]], [cp[0], ey]];
      }
      const pathEl = document.createElementNS('http://www.w3.org/2000/svg', 'path');
      pathEl.setAttribute('d', roundedOrthoPath(pts, 4));
      pathEl.setAttribute('fill', 'none');
      pathEl.setAttribute('stroke', LEAD_STROKE);
      pathEl.setAttribute('stroke-width', LEAD_WIDTH);
      pathEl.setAttribute('stroke-linejoin', 'round');
      pathEl.setAttribute('marker-end', 'url(#' + mid + ')');
      pinPaths[cfg.key] = pathEl;
      svg.appendChild(pathEl);
      const pin = pinEl(w, { icon: cfg.icon || ('flags/' + cfg.flag + '.svg'), align: cfg.align,
        href: w.href || null, key: cfg.key }, ap, el);
      el.appendChild(pin);
    });
    const defsEl = document.createElementNS('http://www.w3.org/2000/svg', 'defs');
    defsEl.innerHTML = defs + '</defs>';
    svg.appendChild(defsEl);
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
      pinHL['cmd:' + it.key] = { s: 'commodities', i };
      const pin = pinEl({
        short: it.name, name: it.name, ytd: it.ytd, isCmd: true,
        price: it.last, unit: it.unit,
      }, { icon: 'icons/' + (CMD_ICON[it.key] || 'gold') + '.svg', href: cmdHref, key: 'cmd:' + it.key }, [pp[0] + 11, pp[1]], el);
      el.appendChild(pin);
    });
  }

  /* ---------------- 首页 · 中国产业点阵地图 ---------------- */
  function albersChina(lon, lat) {
    const d2r = Math.PI / 180;
    const n = 0.5 * (Math.sin(25 * d2r) + Math.sin(47 * d2r));
    const C = Math.cos(25 * d2r) * Math.cos(25 * d2r) + 2 * n * Math.sin(25 * d2r);
    const rho0 = Math.sqrt(C) / n;
    const rho = Math.sqrt(Math.max(0, C - 2 * n * Math.sin(lat * d2r))) / n;
    const th = n * (lon - 105) * d2r;
    return [rho * Math.sin(th) * 57.29578, (rho0 - rho * Math.cos(th)) * 57.29578];
  }

  function albersChinaProv(lon, lat, prov) {
    const p = albersChina(lon, lat);
    const off = (chinaDots && chinaDots.prov_offsets && chinaDots.prov_offsets[prov]) || [0, 0];
    return [p[0] + off[0], p[1] + off[1]];
  }

  const CN_PIN_CFG = [
    // 左侧 9 个（右对齐胶囊，自上而下不交叉）
    { sector: '石油石化', lon: 85.5, lat: 44.5, off: [-83, -43], icon: 'oil.svg', align: 'left' },
    { sector: '新能源设备', lon: 110.0, lat: 40.6, off: [-343, -51], icon: 'wind.svg', align: 'left' },
    { sector: '煤炭', lon: 112.5, lat: 37.9, off: [-333, -27], icon: 'material.svg', align: 'left' },
    { sector: '有色金属', lon: 103.8, lat: 36.1, off: [-300, 4], icon: 'metal.svg', align: 'left' },
    { sector: '公用环保', lon: 97.0, lat: 33.0, off: [-241, 24], icon: 'energy.svg', align: 'left' },
    { sector: '军工农业其他', lon: 108.9, lat: 34.3, off: [-291, 94], icon: 'shield.svg', align: 'left' },
    { sector: '建筑建材', lon: 105.0, lat: 30.0, off: [-297, 96], icon: 'crane.svg', align: 'left' },
    { sector: '食品饮料', lon: 106.9, lat: 27.7, off: [-267, 121], icon: 'liquor.svg', align: 'left' },
    { sector: '医药生物', lon: 102.7, lat: 25.0, off: [-281, 142], icon: 'med.svg', align: 'left' },
    // 右侧 11 个（左对齐胶囊）
    { sector: '机械装备', lon: 123.4, lat: 41.8, off: [163, -74], icon: 'gear.svg' },
    { sector: '钢铁', lon: 117.8, lat: 39.5, off: [229, -58], icon: 'steel.svg' },
    { sector: '计算机软件', lon: 116.3, lat: 40.2, off: [224, 1], icon: 'server.svg' },
    { sector: '银行', lon: 117.2, lat: 39.0, off: [239, 37], icon: 'bank.svg' },
    { sector: '房地产', lon: 115.5, lat: 38.5, off: [229, 79], icon: 'house.svg' },
    { sector: '基础化工', lon: 118.0, lat: 36.5, off: [227, 105], icon: 'flask.svg' },
    { sector: '半导体电子', lon: 120.8, lat: 31.4, off: [165, 94], icon: 'chip.svg' },
    { sector: '非银金融', lon: 121.5, lat: 30.8, off: [182, 136], icon: 'finance.svg' },
    { sector: '消费传媒', lon: 112.5, lat: 28.0, off: [247, 136], icon: 'media.svg' },
    { sector: '汽车', lon: 106.5, lat: 29.5, off: [337, 195], icon: 'car.svg' },
    { sector: '家用电器', lon: 113.3, lat: 22.6, off: [233, 158], icon: 'robot.svg' },
  ];
  const CN_GRADE_COLOR = { '重点配置': UP, '积极关注': '#C77D2E', '中性观察': '#7A8799', '暂避偏弱': '#A3AEBF' };

  function cnTipHtml(r) {
    return '<b>' + r.sector + '</b> · ' + fmt(r.score, 1) + ' 分<br>' +
      '今年涨幅 <b style="color:' + (r.ytd >= 0 ? '#FF9F9F' : '#7BE3BE') + '">' + fmtSigned(r.ytd, 1, '%') + '</b>';
  }

  let cnOutlineAnimated = false;
  function renderChinaMap() {
    const el = $('#cn-map');
    if (!el || !chinaDots) return;
    if (!W.weekly_sector) ensureSectorWeekly(() => { if (!$('#view-home').hidden) renderChinaMap(); });
    if (window.innerWidth <= 900) { renderCnPins(null); return; }
    if (!el.clientWidth) return;
    const rows = (W.weekly_sector && W.weekly_sector.themes) || [];
    const c = chart('cn-map');
    if (!c) return;
    const d = chinaDots;
    const tiers = [[], [], [], []], hiShadow = [];
    for (let k = 0; k < d.dots.length; k++) {
      const it = d.dots[k];
      const pt = [d.x0 + it[0] * d.step, d.y0 + it[1] * d.step];
      const lv = Math.max(0, Math.min(3, it[2] || 0));
      tiers[lv].push(pt);
      if (lv >= 2) hiShadow.push([pt[0] + 0.22, pt[1] - 0.28]);
    }
    const olLines = (d.outlines || []).map(ring => {
      const coords = ring.map(pt => [pt[0], pt[1]]);
      if (coords.length > 1) coords.push(coords[0]);
      return { coords: coords };
    });
    const anchors = [];
    CN_PIN_CFG.forEach(cfg => {
      const r = rows.find(x => x.sector === cfg.sector);
      if (!r) return;
      anchors.push({
        name: r.sector, value: albersChina(cfg.lon, cfg.lat), grade: r.grade,
        itemStyle: { color: CN_GRADE_COLOR[r.grade] || '#7A8799', borderColor: '#FFFFFF', borderWidth: 1.6 },
      });
    });
    const strongAnchors = anchors.filter(a => a.grade === '重点配置');

    c.setOption({
      animation: false,
      grid: { left: 0, right: 0, top: 0, bottom: 0 },
      xAxis: { type: 'value', min: -51, max: 45, show: false,
        splitLine: { show: true, interval: 10, lineStyle: { color: 'rgba(10,24,48,.035)', width: 1 } } },
      yAxis: { type: 'value', min: 2.0, max: 55.7, show: false,
        splitLine: { show: true, interval: 10, lineStyle: { color: 'rgba(10,24,48,.035)', width: 1 } } },
      series: [
        { type: 'scatter', data: hiShadow, symbolSize: 3.1, silent: true, z: 0,
          large: true, largeThreshold: 500, progressive: 0, itemStyle: { color: 'rgba(10,24,48,.09)' } },
        { type: 'scatter', data: tiers[0], symbolSize: 1.9, silent: true, z: 1,
          large: true, largeThreshold: 500, progressive: 0, itemStyle: { color: '#9AA7B8' } },
        { type: 'scatter', data: tiers[1], symbolSize: 2.1, silent: true, z: 1,
          large: true, largeThreshold: 500, progressive: 0, itemStyle: { color: '#C7D0DD' } },
        { type: 'scatter', data: tiers[2], symbolSize: 2.6, silent: true, z: 2,
          large: true, largeThreshold: 500, progressive: 0, itemStyle: { color: '#A9B7C9' } },
        { type: 'scatter', data: tiers[3], symbolSize: 3.2, silent: true, z: 2,
          large: true, largeThreshold: 500, progressive: 0, itemStyle: { color: '#7B8DA5' } },
        { type: 'lines', id: 'cn-outline', silent: true, z: 3, polyline: true,
          lineStyle: { color: 'rgba(92,109,134,.30)', width: 0.8 }, data: olLines },
        { type: 'lines', silent: true, z: 3, polyline: false,
          lineStyle: { color: '#9AA7B8', width: 1, type: 'dashed' }, data: d.jd.map(seg => ({ coords: seg })) },
        { type: 'scatter', name: 'cn-sectors', data: anchors, symbolSize: 9, z: 6,
          emphasis: { scale: 1.5 } },
        { type: 'effectScatter', name: 'cn-sectors-ripple', data: strongAnchors, z: 6,
          symbolSize: 10, rippleEffect: { scale: 2.4, brushType: 'stroke', period: 3.2 },
          silent: true, label: { show: false } },
      ],
    }, { notMerge: true });

    // 省界描线入场（只在第一次绘制时播放）
    if (!cnOutlineAnimated) {
      cnOutlineAnimated = true;
      if (!reduceMotion) {
        const rings = olLines.map(o => o.coords);
        const t0 = performance.now();
        const dur = 900;
        const stepOutline = (now) => {
          const pr = Math.min(1, (now - t0) / dur);
          const data = rings.map(rc => ({ coords: rc.slice(0, Math.max(2, Math.floor(rc.length * pr))) }));
          c.setOption({ series: [{ id: 'cn-outline', data: data }] });
          if (pr < 1) requestAnimationFrame(stepOutline);
        };
        requestAnimationFrame(stepOutline);
      }
    }
    c.off('click');
    c.on('click', p => { if (p.seriesName === 'cn-sectors' && p.name) wksGoSector(p.name); });
    c.off('mouseover');
    c.on('mouseover', p => {
      if (p.seriesName !== 'cn-sectors' || !p.name) return;
      if (cnPinEls[p.name]) cnPinEls[p.name].classList.add('hl');
      if (cnPaths[p.name]) cnPaths[p.name].classList.add('hl');
      c.dispatchAction({ type: 'highlight', seriesName: 'cn-sectors', dataIndex: p.dataIndex });
    });
    c.off('mouseout');
    c.on('mouseout', p => {
      if (p.seriesName !== 'cn-sectors' || !p.name) return;
      if (cnPinEls[p.name]) cnPinEls[p.name].classList.remove('hl');
      if (cnPaths[p.name]) cnPaths[p.name].classList.remove('hl');
      c.dispatchAction({ type: 'downplay', seriesName: 'cn-sectors', dataIndex: p.dataIndex });
    });
    renderCnPins(c);
  }

  const cnPinEls = {}, cnPaths = {};
  function anchorsIndexOf(sector) {
    const rows = (W.weekly_sector && W.weekly_sector.themes) || [];
    let idx = -1;
    CN_PIN_CFG.forEach(cfg => { if (rows.find(x => x.sector === cfg.sector)) idx++; if (cfg.sector === sector) return idx; });
    return -1;
  }

  function renderCnPins(c) {
    const host = $('#cn-map');
    if (!host) return;
    if (window.innerWidth > 900) host.querySelectorAll('.map-pin, .lead-layer, .map-tip').forEach(n => n.remove());
    if (window.innerWidth <= 900) {
      const list = $('#cn-map-list');
      if (list && W.weekly_sector) {
        list.innerHTML = '<div class="eds-foot" style="grid-column:1/-1;margin:0 0 4px">核心产业主题 · 今年涨幅 / 综合评分</div>' +
          CN_PIN_CFG.map(cfg => {
            const r = W.weekly_sector.themes.find(x => x.sector === cfg.sector);
            return r ? '<div class="wl-row" data-cnsec="' + r.sector + '" style="cursor:pointer"><span class="nm">' + r.sector + '</span>' +
              '<span style="font-size:12px;color:var(--muted)">' + fmt(r.score, 0) + '分</span>' +
              '<span class="val ' + (r.ytd >= 0 ? 'up' : 'dn') + '">' + fmtSigned(r.ytd, 1, '%') + '</span></div>' : '';
          }).join('');
        list.querySelectorAll('[data-cnsec]').forEach(el => el.addEventListener('click', () => wksGoSector(el.dataset.cnsec)));
      }
      return;
    }
    if (!c) return;
    const rows = (W.weekly_sector && W.weekly_sector.themes) || [];
    if (!rows.length) return;
    const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    svg.setAttribute('class', 'lead-layer');
    const defsEl = document.createElementNS('http://www.w3.org/2000/svg', 'defs');
    defsEl.innerHTML = leadMarkerDef('cn-lead-arrow');
    svg.appendChild(defsEl);
    const showTip = (r, x, y) => {
      let tip = host.querySelector('.map-tip');
      if (!tip) { tip = document.createElement('div'); tip.className = 'map-tip'; host.appendChild(tip); }
      tip.innerHTML = cnTipHtml(r);
      tip.style.left = x + 'px';
      tip.style.top = y + 'px';
      tip.classList.add('on');
    };
    const hideTip = () => { const t = host.querySelector('.map-tip'); if (t) t.classList.remove('on'); };

    CN_PIN_CFG.forEach(cfg => {
      const r = rows.find(x => x.sector === cfg.sector);
      if (!r) return;
      const ap = c.convertToPixel('grid', albersChina(cfg.lon, cfg.lat));
      if (!ap) return;
      const pp = [ap[0] + cfg.off[0] * 0.92, ap[1] + cfg.off[1] * 0.95];
      const leftSide = cfg.align === 'left';
      const startX = leftSide ? pp[0] - 4 : pp[0] + 4;
      const col = CN_GRADE_COLOR[r.grade] || '#7A8799';
      const ey = ap[1] + (pp[1] < ap[1] ? -9 : 9);
      const pts = Math.abs(pp[1] - ap[1]) < 4
        ? [[startX, pp[1]], [ap[0] + (leftSide ? -9 : 9), ap[1]]]
        : [[startX, pp[1]], [ap[0], pp[1]], [ap[0], ey]];
      const pathEl = document.createElementNS('http://www.w3.org/2000/svg', 'path');
      pathEl.setAttribute('d', roundedOrthoPath(pts, 4));
      pathEl.setAttribute('fill', 'none');
      pathEl.setAttribute('stroke', LEAD_STROKE);
      pathEl.setAttribute('stroke-width', LEAD_WIDTH);
      pathEl.setAttribute('marker-end', 'url(#cn-lead-arrow)');
      pathEl.setAttribute('stroke-linejoin', 'round');
      cnPaths[r.sector] = pathEl;
      svg.appendChild(pathEl);

      // 板块胶囊标签：今年涨幅 + 综合分数（可点击）
      const pin = document.createElement('div');
      pin.className = 'map-pin' + (r.crowded ? ' crowded' : '');
      pin.style.left = pp[0] + 'px';
      pin.style.top = pp[1] + 'px';
      if (leftSide) pin.style.transform = 'translate(-100%, -50%)';
      pin.innerHTML = '<img class="flag" src="icons/sectors/' + cfg.icon + '" alt="">' +
        '<span class="idx">' + r.sector + '</span>' +
        '<b class="val ' + (r.ytd > 0 ? 'up' : (r.ytd < 0 ? 'dn' : 'fl')) + '">' + fmtSigned(r.ytd, 1, '%') + '</b>' +
        '<span class="sc">' + fmt(r.score, 0) + '分</span>';
      pin.style.cursor = 'pointer';
      cnPinEls[r.sector] = pin;
      const anchorIdx = anchorsIndexOf(r.sector);
      pin.addEventListener('mouseenter', () => {
        pin.classList.add('hl');
        pathEl.classList.add('hl');
        showTip(r, pp[0] + (leftSide ? -40 : 40), pp[1] - 18);
        if (c && anchorIdx >= 0) c.dispatchAction({ type: 'highlight', seriesName: 'cn-sectors', dataIndex: anchorIdx });
      });
      pin.addEventListener('mouseleave', () => {
        pin.classList.remove('hl');
        pathEl.classList.remove('hl');
        hideTip();
        if (c && anchorIdx >= 0) c.dispatchAction({ type: 'downplay', seriesName: 'cn-sectors', dataIndex: anchorIdx });
      });
      pin.addEventListener('click', () => wksGoSector(r.sector));
      host.appendChild(pin);
    });
    host.appendChild(svg);
  }

  function wksGoSector(sector) {
    window.__pendingSector = sector;
    if ((location.hash || '').split('/')[1] === 'sector' && !$('#view-a').hidden) {
      const s = window.__pendingSector; window.__pendingSector = null;
      wksJumpTo(s);
    } else {
      location.hash = '#a-share/sector';
    }
  }

  /* ---------------- A股 ---------------- */
  const DIM_NAMES = { POL: '政策面', CAP: '资金面', BAS: '基本面', TEC: '技术面', SEN: '情绪面', GLB: '海外面', GP: 'GP 挖掘' };
  const reduceMotion = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  // 一行三个页签：当前定位 / 指数策略 / 历史牛熊（原来「当前观察 + 市场定位」两级已合并）
  let aTab = 'current';
  let lastItem = null;

  function renderA() {
    // 支持深链：#a-share | #a-share/sector | #a-share/stock | #a-share/alloc | #a-share/cycle
    const sub = (location.hash || '').split('/')[1];
    if (sub === 'alloc' || sub === 'strategy') aTab = 'alloc';
    else if (sub === 'cycle') aTab = 'cycle';
    else if (sub === 'sector') aTab = 'sector';
    else if (sub === 'stock') aTab = 'stock';
    else aTab = 'current';   // 裸 #a-share 一律回指数定位视图
    showATab();
    if (aTab === 'current') renderAState();
    else if (aTab === 'alloc') {
      if (!lastItem) renderAState();   // 深链直达时补一次基准渲染（v-fast / v-line 等共享元素在 renderAState 里赋值）
      if (lastItem) renderAlloc(lastItem);
    }
    else if (aTab === 'cycle') renderCycleChart();
    else if (aTab === 'sector') { ensureSectorWeekly(() => renderSectorWeekly()); renderCatalystPool(); }
  }

  function showATab() {
    const isCycle = aTab === 'cycle';
    $('#a-current').hidden = isCycle;
    $('#a-cycle').hidden = !isCycle;
    const si = $('#a-sub-index'), sec = $('#a-sub-sector'), stk = $('#a-sub-stock');
    if (si) si.hidden = (aTab === 'sector' || aTab === 'stock');
    if (sec) sec.hidden = (aTab !== 'sector');
    if (stk) stk.hidden = (aTab !== 'stock');
    const pos = $('#a-view-pos'), al = $('#a-view-alloc');
    if (pos) pos.hidden = aTab !== 'current';
    if (al) al.hidden = aTab !== 'alloc';
    // 页头随视图切换：指数/板块/个股共用 #ahead-pos，策略页用 #ahead-alloc
    const hp = $('#ahead-pos'), ha = $('#ahead-alloc');
    if (hp) hp.hidden = (aTab === 'alloc' || aTab === 'cycle');
    if (ha) ha.hidden = aTab !== 'alloc';
    const obsKey = aTab === 'sector' ? 'sector' : (aTab === 'stock' ? 'stock' : 'index');
    $$('#a-obs-nav a').forEach(a => a.classList.toggle('on', a.dataset.aobs === obsKey));
    const at = $('#ahead-title');
    if (at) at.textContent = aTab === 'sector' ? '板块观察' : (aTab === 'stock' ? '个股诊断' : '当前定位');
    const ak = $('#ahead-kicker');
    if (ak) ak.textContent = aTab === 'sector' ? 'Sector' : (aTab === 'stock' ? 'Equity' : 'Position');
    const sm = $('#sec-meta');
    if (sm && aTab !== 'sector') sm.textContent = '';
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
    hdb.textContent = '规则说明 ' + (doc.hidden ? '＋' : '－');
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

  $$('#ph-win .seg-btn, #ph-kline-win .seg-btn').forEach(b => b.addEventListener('click', () => {
    pWin = b.dataset.pwin;
    $$('#ph-win .seg-btn, #ph-kline-win .seg-btn').forEach(x => x.classList.toggle('on', x.dataset.pwin === pWin));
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
  let rrSort = { key: null, dir: 0 };   // dir: 0=默认, -1=从高到低, 1=从低到高
  const RR_COLS = [
    ['total', '区间收益'], ['cagr', '年化回报'], ['vol', '年化波动'],
    ['mdd', '最大回撤'], ['sharpe', '夏普比率'], ['sortino', '索提诺'],
  ];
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
      let rows = P.rows.slice();
      if (rrSort.key && rrSort.dir !== 0) {
        const k = rrSort.key, dir = rrSort.dir;
        rows.sort((a, b) => {
          const va = a[k], vb = b[k];
          if (va == null && vb == null) return 0;
          if (va == null) return 1;
          if (vb == null) return -1;
          return dir === -1 ? vb - va : va - vb;
        });
      }
      const ths = RR_COLS.map(c => {
        const active = rrSort.key === c[0] && rrSort.dir !== 0;
        const arrow = active ? (rrSort.dir === -1 ? ' ↓' : ' ↑') : ' ↕';
        return '<th data-rrsort="' + c[0] + '" title="点击切换：从高到低 / 从低到高 / 默认顺序" style="cursor:pointer;user-select:none' +
          (active ? ';color:#1647C7' : '') + '">' + c[1] +
          '<span style="font-size:10px;margin-left:2px;color:' + (active ? '#1647C7' : '#B7C2CF') + '">' + arrow + '</span></th>';
      }).join('');
      tbl.innerHTML = '<table class="ind-table" style="min-width:720px"><tr>' +
        '<th class="l">资产</th>' + ths + '</tr>' +
        rows.map(r => {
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
  }
  const rrTblEl = $('#rr-table');
  if (rrTblEl) rrTblEl.addEventListener('click', e => {
    const th = e.target.closest('th[data-rrsort]');
    if (!th) return;
    const k = th.dataset.rrsort;
    if (rrSort.key !== k) rrSort = { key: k, dir: -1 };
    else if (rrSort.dir === -1) rrSort.dir = 1;
    else rrSort = { key: null, dir: 0 };
    renderRiskRet();
  });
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
  }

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
  bindDocToggle('av-ppbtn', 'av-ppdoc', '实盘持仓记录');
  bindDocToggle('cta-ppbtn', 'cta-ppdoc', '实盘持仓记录');
  bindDocToggle('cta-doc-btn', 'cta-doc', '规则说明');
  bindDocToggle('cta-scrbtn', 'cta-scrdoc', '品种池趋势筛选');
  bindDocToggle('opt-ppbtn', 'opt-ppdoc', '实盘成交与持仓');
  bindDocToggle('opt-doc-btn', 'opt-doc', '规则说明');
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
  function renderMetalExtra(G, P) {
    if (!G || !G.chart || G._extraRendered) return;
    G._extraRendered = true;
    const pfBox = $('#' + P + '-perf');
    if (pfBox && G.chart.dates) {
      const D = G.chart, dts = D.dates.map(d => +new Date(d + 'T00:00:00'));
      const calc = (arr, i0) => {
        const sub = arr.slice(i0), yrs = (dts[dts.length - 1] - dts[i0]) / (365.25 * 864e5);
        const cagr = (Math.pow(sub[sub.length - 1] / sub[0], 1 / yrs) - 1) * 100;
        let pk = sub[0], mdd = 0;
        sub.forEach(v => { pk = Math.max(pk, v); mdd = Math.min(mdd, v / pk - 1); });
        return { cagr: cagr, mdd: mdd * 100 };
      };
      let cut = 0;
      while (cut < dts.length && dts[cut] < dts[dts.length - 1] - 3652 * 864e5) cut++;
      const s10 = calc(D.nav_s, cut), b10 = calc(D.nav_b, cut);
      const sAll = calc(D.nav_s, 0), bAll = calc(D.nav_b, 0);
      const row = (lbl, a, b) => '<tr><td class="l">' + lbl + '</td><td>' + fmtSigned(a.cagr, 1, '%') + '</td><td>' +
        fmt(a.mdd, 0) + '%</td><td style="color:' + MUTED + '">' + fmtSigned(b.cagr, 1, '%') + ' / ' + fmt(b.mdd, 0) + '%</td></tr>';
      pfBox.innerHTML = '<table class="ind-table"><tr><th class="l">区间</th><th>六维年化</th><th>六维回撤</th><th>持有年化/回撤</th></tr>' +
        row('近 10 年', s10, b10) + row('全历史（' + D.dates[0].slice(0, 4) + '起）', sAll, bAll) + '</table>' +
        '<div class="eds-foot" style="margin-top:8px">六维持仓占比 ' + fmt(G.exposure, 0) + '% · 调仓 ' + G.switches + ' 次 · 已扣成本</div>';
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
      const sgn = v => (v > 0 ? '+' : '') + fmt(v, 2);
      const L = G.radar.labels;
      dm.innerHTML = '<div class="ph-sub-t">六维指标明细</div><table class="ind-table" style="margin-top:8px"><tr><th class="l">指标</th><th class="l">维度</th><th>标准分</th><th>权重</th></tr>' +
        G.detail.map(r => '<tr><td class="l">' + r.name + '</td><td class="l">' + L[r.dim].split(' · ')[0] + '</td><td>' +
          (r.z == null ? '—' : sgn(r.z)) + '</td><td>' + (r.w > 0 ? fmt(r.w, 2) : '<span style="color:#B7C2CF">0</span>') + '</td></tr>').join('') + '</table>';
    }
    const q = $('#' + P + '-bands');
    if (q && G.bands && G.bands.length) {
      q.innerHTML = '<div class="ph-sub-t">评分分档（近 10 年）</div><table class="ind-table" style="margin-top:8px"><tr><th class="l">分档</th><th>周数</th><th>后 13 周均值</th><th>上涨概率</th></tr>' +
        G.bands.map(b => '<tr><td class="l">' + b.label + '</td><td>' + b.n + '</td><td>' + fmtSigned(b.mean, 1, '%') + '</td><td>' + fmt(b.win, 0) + '%</td></tr>').join('') + '</table>';
    }
    const fc = chart(P + '-full');
    if (fc && G.full) {
      const F = G.full;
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
      const evPts = evs.map((e, i) => ({ value: [xIdxOf(e.d), yTop], e: e, idx: i }));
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
              color: '#C25B5B', formatter: p => String(p.data.idx + 1) },
            labelLayout: { moveOverlap: 'shiftY', hideOverlap: false },
            tooltip: { trigger: 'item', formatter: p => '<b style="color:#C25B5B">' + (p.data.idx + 1) + ' · ' +
              p.data.e.d.slice(0, 7) + '</b><br>' + p.data.e.label },
            emphasis: { scale: 1.6 }, z: 6 },
        ].filter(Boolean),
      });
    }
    const note = $('#' + P + '-note');
    if (note) note.textContent = G.method;
  }

  function renderMetalDoc(G, P) {
    if (!G || !G.chart) return;
    const c = G.current || {};
    const pos = G.pos || {};
    const main = pos.main || pos.phase;
    const sub = pos.sub || pos.state;
    const POS_C = { '牛市上行': UP, '高位调整': '#C77D2E', '高位深调': DOWN, '底部修复': UP, '长期熊市': DOWN, '震荡整理': '#8A97A8' };
    const POS_NOTE = {
      '货币宽松 · 趋势共振': '货币信用与趋势同向向上 · 顺势持有',
      '避险信用托底 · 利率压制': '避险与信用托底，美国实际利率压制 · 以防御为主',
      '实际利率压制 · 避险退潮': '实际利率压制，避险退潮 · 偏防御',
      '趋势走弱 · 等待催化': '趋势走弱 · 等待货币或避险拐点',
      '多空均衡': '多空因素均衡 · 跟随六维评分',
      '金银比深度低估 · 工业需求改善': '深度低估且工业改善 · 具备补涨弹性',
      '金银比深度低估 · 工业需求偏弱': '相对黄金深度低估 · 等待货币或需求催化',
      '金银比中性 · 跟随贵金属周期': '金银比处中枢附近 · 跟随贵金属周期',
      '金银比趋于均衡 · 注意补涨兑现': '相对黄金已补涨 · 注意高位波动',
    };
    const color = POS_C[main] || NAVY;
    const pm = $('#' + P + '-main');
    if (pm) { pm.textContent = main; pm.style.background = color; }
    const ps = $('#' + P + '-sub');
    if (ps) { ps.textContent = sub; ps.style.color = color; }
    const pd = $('#' + P + '-dur');
    if (pd) pd.textContent = '已持续 ' + (pos.stage_weeks || pos.weeks) + ' 周 · 同阶段历史后 13 周中位 ' +
      (pos.stage_fwd_med == null ? '—' : fmtSigned(pos.stage_fwd_med, 1, '%') + '（胜率 ' + fmt(pos.stage_fwd_win, 0) + '%）');
    const pc = $('#' + P + '-concl');
    if (pc) pc.textContent = POS_NOTE[sub] || '';
    const pb = $('#' + P + '-bear');
    if (pb) pb.textContent = (P === 'silver' ? '金银比 ' + fmt(c.ratio, 1) + '（越高=白银越便宜） · ' : '价格处 10 年 ' + fmt(pos.val_pct, 0) + '% 分位 · ') +
      '六维信号：' + (c.hold ? '看多' : '空仓') + '（综合分 ' + (c.score > 0 ? '+' : '') + fmt(c.score, 2) + '）';

    const hs = $('#' + P + '-histstat');
    if (hs) {
      const mSt = pos.stage_fwd_med != null ? pos.stage_fwd_med : pos.hist_fwd_med;
      const wSt = pos.stage_fwd_win != null ? pos.stage_fwd_win : pos.hist_fwd_win;
      const nSt = pos.stage_n || pos.hist_n;
      hs.innerHTML = '<table class="ind-table"><tr><th>同阶段周数</th><th>之后 13 周中位</th><th>上涨概率</th></tr>' +
        '<tr><td>' + (nSt || '—') + '</td><td>' + fmtSigned(mSt, 1, '%') + '</td><td>' + (wSt == null ? '—' : wSt + '%') + '</td></tr></table>';
    }
    const gz = $('#' + P + '-gauges');
    if (gz && G.radar && G.dim_series) {
      const L = G.radar.labels, DS = G.dim_series;
      gz.innerHTML = Object.keys(L).map(k => {
        const arr = (DS[k] || []).filter(v => v != null);
        if (arr.length < 52) return '';
        const cur = arr[arr.length - 1];
        const pct = Math.round(arr.filter(v => v <= cur).length / arr.length * 100);
        const hot = pct <= 20 || pct >= 80;
        const pTxt = pct >= 70 ? '偏高' : pct <= 30 ? '偏低' : '';
        const nm = L[k].split(' · ')[0];
        return '<div class="gauge-row"><span class="gk"><i class="gk-l">' + L[k] + '</i><i class="gk-s">' + nm + '</i></span>' +
          '<span class="gbar"><i class="' + (hot ? 'hot' : '') + '" style="width:' + pct + '%"></i></span>' +
          '<span class="gv' + (hot ? ' hot' : '') + '"><b class="gvnum">' + pct + '%</b><em class="gpos">' + pTxt + '</em></span></div>';
      }).join('');
    }
    // 各指标历史走势（展开时渲染，与 A 股一致）
    const gdoc = $('#' + P + '-gdoc');
    if (gdoc && !gdoc.hidden) {
      const DIM_DOC = P === 'silver' ? [
        ['信用（CRD）', '美国财政赤字与利息支出同比。赤字扩张、付息压力上升会削弱美元信用，利多白银。'],
        ['利率（RAT）', '美国 10 年实际利率（TIPS）变化、美国 2 年期国债与联邦基金利率差、美国 10 年通胀预期。白银以美元计价，美国实际利率下行时利多白银。'],
        ['美元（FX）', '广义美元指数同比与日元/瑞郎走势。美元走弱时，以美元计价的白银通常受益。'],
        ['工业与避险（IND）', '铜价 13 周变化刻画全球工业需求，叠加金融压力与 VIX。白银工业占比过半，工业景气是重要弹性来源。'],
        ['相对价值（REL）', '金银比（黄金价格 ÷ 白银价格）及其变化。金银比越高，代表白银相对黄金越便宜，补涨空间越大。'],
        ['技术（TEC）', '13 周动量、价格与 52 周均线偏离、距 3 年高点距离及波动率，衡量价格趋势强弱。'],
      ] : [
        ['信用（CRD）', '美国财政赤字与利息支出同比。财政扩张与债务压力上升会侵蚀美元信用，中长期利多黄金。'],
        ['利率（RAT）', '美国 10 年实际利率（TIPS）变化、美国 2 年期国债与联邦基金利率差、美国 10 年通胀预期。黄金以美元计价且不生息，美国实际利率下行时利多黄金。'],
        ['美元（FX）', '广义美元指数同比与日元/瑞郎走势。美元走弱或避险货币走强时，黄金往往受益。'],
        ['避险（RSK）', '圣路易斯金融压力指数与 VIX 恐慌指数，衡量市场避险需求，地缘或金融风险升温时利多黄金。'],
        ['资金（FND）', '国内四大黄金 ETF 份额的 4 周与 13 周变化，反映场内资金的申购与赎回方向。'],
        ['技术（TEC）', '13 周动量、价格与 52 周均线偏离、距 3 年高点距离及波动率，衡量价格趋势强弱。'],
      ];
      const dd = $('#' + P + '-dimdoc');
      if (dd) dd.innerHTML = DIM_DOC.map(x => '<div class="dp"><b>' + x[0] + '</b>' + x[1] + '</div>').join('');
    }
    if (gdoc && !gdoc.hidden && G.dim_series) {
      const L = G.radar.labels, DS = G.dim_series, dts = DS.dates || [];
      const keys = Object.keys(L);
      $('#' + P + '-gcharts').innerHTML = keys.map((k, i) => {
        const arr = DS[k] || [];
        const lastV = arr.length ? arr[arr.length - 1] : null;
        return '<div class="gchart-box"><div class="gchart-t">' + L[k].split(' · ')[0] + ' · 本周 <b>' +
          (lastV == null ? '—' : (lastV > 0 ? '+' : '') + fmt(lastV, 2)) + '</b></div><div class="chart" id="' + P + '-gc-' + i + '" style="height:130px"></div></div>';
      }).join('');
      keys.forEach((k, i) => {
        const cc = chart(P + '-gc-' + i);
        if (!cc) return;
        const arr = DS[k] || [];
        const lastV = arr.length ? arr[arr.length - 1] : 0;
        cc.setOption({
          animation: false,
          grid: { left: 44, right: 14, top: 8, bottom: 18 },
          tooltip: { trigger: 'axis', textStyle: { fontSize: 11 } },
          xAxis: { type: 'category', data: dts, axisLabel: { color: FAINT, fontSize: 9.5, hideOverlap: true },
            axisTick: { show: false }, axisLine: { lineStyle: { color: GRID } } },
          yAxis: { type: 'value', scale: true, min: -1, max: 1, axisLabel: { color: FAINT, fontSize: 9.5 },
            splitLine: { lineStyle: { color: GRID } }, axisLine: { show: false } },
          series: [{ type: 'line', data: arr, showSymbol: false,
            lineStyle: { width: 1.4, color: NAVY }, itemStyle: { color: NAVY },
            areaStyle: { color: 'rgba(10,24,48,.05)' },
            markLine: { silent: true, symbol: 'none', lineStyle: { color: UP, type: 'dashed', width: 1 },
              label: { formatter: '当前', color: UP, fontSize: 9.5 }, data: [{ yAxis: lastV }] } }],
        });
      });
    }

    // 历史走势对比：左 = 历轮大回撤叠加，右 = 相似形态后续
    const hc = chart(P + '-hist');
    if (hc && G.hist) {
      const mk2 = (name, data, col, w, dash) => ({
        name: name, type: 'line', data: data, showSymbol: false,
        lineStyle: { width: w, color: col, type: dash || 'solid' }, itemStyle: { color: col },
        emphasis: { disabled: true }, connectNulls: true,
      });
      const series = (G.hist.segs || []).map(sg => mk2(sg.label, sg.path, 'rgba(10,24,48,.30)', 1.1));
      if (G.hist.cur) series.push(mk2(G.hist.cur.label, G.hist.cur.path, UP, 2.4));
      const xlen = Math.max.apply(null, series.map(sg => sg.data.length).concat([52]));
      hc.setOption({
        animation: false,
        grid: { left: 46, right: 16, top: 30, bottom: 24 },
        legend: { top: 0, left: 0, itemWidth: 10, itemHeight: 2, textStyle: { color: MUTED, fontSize: 10 }, type: 'scroll' },
        tooltip: { trigger: 'axis', valueFormatter: v => fmtSigned(v, 1, '%') },
        xAxis: { type: 'category', name: '距高点周数', nameTextStyle: { color: FAINT, fontSize: 10 },
          data: Array.from({ length: xlen }, (_, i) => i + 1),
          axisLabel: { color: FAINT, fontSize: 10, interval: 51 }, axisTick: { show: false }, axisLine: { lineStyle: { color: GRID } } },
        yAxis: { type: 'value', max: 2, axisLabel: { color: FAINT, fontSize: 10, formatter: '{value}%' },
          splitLine: { lineStyle: { color: GRID } }, axisLine: { show: false } },
        series: series,
      });
    }
    const sc2 = chart(P + '-sim');
    if (sc2 && G.sim) {
      const ln = (name, data, col, w, dash) => ({
        name: name, type: 'line', data: data, showSymbol: false, connectNulls: true,
        lineStyle: { width: w, color: col, type: dash || 'solid' }, itemStyle: { color: col }, emphasis: { disabled: true } });
      const series = [ln(G.sim.cur_label, G.sim.cur_path, NAVY, 2.2, 'dashed')]
        .concat((G.sim.sims || []).map(sg => ln(sg.label, sg.path, 'rgba(10,24,48,.30)', 1.1)));
      const xlen = Math.max.apply(null, series.map(x => x.data.length).concat([26]));
      sc2.setOption({
        animation: false,
        grid: { left: 44, right: 12, top: 30, bottom: 22 },
        legend: { top: 0, left: 0, itemWidth: 10, itemHeight: 2, textStyle: { color: MUTED, fontSize: 9.5 }, type: 'scroll' },
        tooltip: { trigger: 'axis', valueFormatter: v => fmtSigned(v, 1, '%') },
        xAxis: { type: 'category', name: '周数', nameTextStyle: { color: FAINT, fontSize: 10 },
          data: Array.from({ length: xlen }, (_, i) => i + 1),
          axisLabel: { color: FAINT, fontSize: 10, interval: 4 }, axisTick: { show: false }, axisLine: { lineStyle: { color: GRID } } },
        yAxis: { type: 'value', axisLabel: { color: FAINT, fontSize: 10, formatter: '{value}%' },
          splitLine: { lineStyle: { color: GRID } }, axisLine: { show: false } },
        series: series,
      });
    }

    const lim = $('#' + P + '-limit');
    if (lim && G.chart && G.chart.dates) {
      const D = G.chart, dts = D.dates.map(d => +new Date(d + 'T00:00:00'));
      const eraCalc = (arr, a, z) => {
        const sub = arr.slice(a, z);
        if (sub.length < 52) return null;
        const yrs = (dts[z - 1] - dts[a]) / (365.25 * 864e5);
        const cagr = (Math.pow(sub[sub.length - 1] / sub[0], 1 / yrs) - 1) * 100;
        let pk = sub[0], mdd = 0;
        sub.forEach(v => { pk = Math.max(pk, v); mdd = Math.min(mdd, v / pk - 1); });
        return { cagr: cagr, mdd: mdd * 100 };
      };
      const eras = [
        { lbl: '近 10 年（2017 起）', a: '2017-01-01', z: '2099-01-01', note: '六维指标齐备' },
        { lbl: '2004–2016', a: '2004-01-01', z: '2016-12-31', note: '有实际利率；2006 年前缺广义美元' },
        { lbl: '1991–2003', a: '1991-01-01', z: '2003-12-31', note: '有铜价；缺实际利率、广义美元' },
        { lbl: '1971–1990', a: '1971-01-01', z: '1990-12-31', note: '缺铜价、实际利率、广义美元' },
      ];
      const rows = eras.map(e => {
        let i0 = 0;
        while (i0 < dts.length && dts[i0] < +new Date(e.a + 'T00:00:00')) i0++;
        let i1 = i0;
        while (i1 < dts.length && dts[i1] <= +new Date(e.z + 'T00:00:00')) i1++;
        if (i1 - i0 < 52) return '';
        const sv = eraCalc(D.nav_s, i0, i1), bv = eraCalc(D.nav_b, i0, i1);
        const isRecent = e.a === '2017-01-01';
        return '<tr><td class="l">' + e.lbl + '</td><td class="l" style="color:' + MUTED + '">' + e.note + '</td>' +
          '<td style="color:' + (sv.cagr >= 0 ? UP : DOWN) + '">' + fmtSigned(sv.cagr, 1, '%') + '</td>' +
          '<td style="color:' + (bv.cagr >= 0 ? UP : DOWN) + '">' + fmtSigned(bv.cagr, 1, '%') + '</td>' +
          '<td>' + fmt(sv.mdd, 1) + '%</td>' +
          '<td>' + fmt(bv.mdd, 1) + '%</td></tr>';
      }).join('');
      lim.innerHTML = '<div class="eds-sub">分时代回测：六维择时 vs 买入持有</div>' +
        '<table class="ind-table" style="width:100%;margin-top:8px"><tr><th class="l">统计区间</th><th class="l">指标数据完整度</th>' +
        '<th>六维年化</th><th>持有年化</th><th>六维回撤</th><th>持有回撤</th></tr>' + rows + '</table>' +
        '<div class="eds-foot">' +
        (P === 'silver'
          ? '近 10 年六维指标齐备且白银金融化、工业需求增强，模型以约一半的回撤跑赢持有；早期维度不全，且 1980–2000 年长熊市中金银比「便宜」信号易过早抄底。'
          : '黄金六维在各阶段均以显著更低的回撤换取稳健收益，年化收益通常略低于满仓持有，适合组合防守配置。') + '</div>';
    }

    // 近 10 年阶段时间带
    const band = $('#' + P + '-band');
    if (band && pos.band && pos.band.length) {
      const BC = { '牛市上行': '#D23B3B', '底部修复': '#E88A8A', '高位调整': '#C77D2E', '高位深调': '#0E9F6E', '长期熊市': '#0E9F6E', '震荡整理': '#C9CFD8' };
      band.innerHTML = '<div class="hs-row" style="height:18px">' + pos.band.map(w =>
        '<i style="background:' + (BC[w.m] || '#C9CFD8') + '" title="' + w.d + ' ' + w.m + '"></i>').join('') + '</div>';
      const lg = $('#' + P + '-legend');
      if (lg) lg.innerHTML = [['牛市上行', '#D23B3B'], ['高位调整', '#C77D2E'], ['高位深调/长期熊市', '#0E9F6E'], ['震荡整理', '#C9CFD8']]
        .map(x => '<span><i style="background:' + x[1] + '"></i>' + x[0] + '</span>').join('') +
        '<span style="color:var(--faint)">红=上行 · 琥珀=高位调整 · 绿=深调/熊市 · 灰=震荡</span>';
      const yrs = $('#' + P + '-years');
      if (yrs) {
        const y0 = +pos.band[0].d.slice(0, 4), y1 = +pos.band[pos.band.length - 1].d.slice(0, 4);
        const list = [];
        for (let y = y0 + 1; y <= y1; y++) list.push(y);
        yrs.innerHTML = list.map(y => '<span>' + y + '</span>').join('');
      }
    }

    renderMetalKline(G, P);

    // 回测明细（展开时懒加载）
    const rdoc = $('#' + P + '-rdoc');
    if (rdoc && !rdoc.hidden) renderMetalExtra(G, P);
  }

  ['gold', 'silver'].forEach(P => {
    bindDocToggle(P + '-gbtn', P + '-gdoc', '指标说明', () => {
      renderMetalDoc(P === 'gold' ? W.gold : W.silver, P);
    });
    bindDocToggle(P + '-rbtn', P + '-rdoc', '六维回测与研究明细', () => {
      renderMetalDoc(P === 'gold' ? W.gold : W.silver, P);
    });
  });

  /* ---------------- 商品页（黄金/白银六维评分） ---------------- */
  let gMetal = 'gold';
  function renderGoods(sub) {
    if (sub === 'silver' || sub === 'gold') gMetal = sub;
    const chips = $('#goods-chips');
    if (chips) {
      chips.innerHTML = [['gold', '黄金'], ['silver', '白银']].map(x =>
        '<button class="chip-btn' + (x[0] === gMetal ? ' on' : '') + '" data-gmetal="' + x[0] + '">' + x[1] + '</button>').join('');
      chips.querySelectorAll('.chip-btn').forEach(b => b.addEventListener('click', () => { location.hash = '#goods/' + b.dataset.gmetal; }));
    }
    const gg = $('#goods-gold'), gs = $('#goods-silver');
    if (gg) gg.hidden = gMetal !== 'gold';
    if (gs) gs.hidden = gMetal !== 'silver';
    renderMetalDoc(gMetal === 'gold' ? W.gold : W.silver, gMetal);
  }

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
        bp.textContent = '本轮熊市已持续 ' + cur.weeks + ' 周 · 历轮熊市中位 ' + med + ' 周';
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
      const overPct = avg ? Math.round((ratio - 1) * 100) : 0;
      let txt = '', cls = '';
      if (it.main === '熊市') {
        if (ratio >= 1.05) { txt = '已超历史均值 ' + overPct + '% · 仍偏防御，等待企稳'; cls = 'warn'; }
        else if (ratio >= 0.8) { txt = '已接近历史均值 · 仍偏防御'; cls = 'warn'; }
        else { txt = '距均值还有空间 · 仍偏防御'; cls = ''; }
      } else if (it.main === '牛市') {
        if (ratio >= 1.05) { txt = '已超历史均值 ' + overPct + '% · 注意过热'; cls = 'warn'; }
        else if (ratio >= 0.85) { txt = '接近历史均值 · 持有但勿追高'; cls = 'warn'; }
        else { txt = '仍在均值内 · 可持股'; cls = ''; }
      } else {
        txt = '方向不明 · 先看信号';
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
        '';
    }
    const hist = $('#ph-hist');
    if (hist) {
      const r = (n, d) => !d ? '' : '<tr>' + (n ? '<td class="l">' + n + '</td>' : '') + '<td>' + d.n + '</td><td>' + d.avg_w +
        '</td><td>' + fmtSigned(d.mean_ret, 1, '%') + '</td><td>' + fmtSigned(d.med_dd, 1, '%') +
        '</td><td>' + (d.med_fwd == null ? '—' : fmtSigned(d.med_fwd, 1, '%')) + '</td></tr>';
      hist.innerHTML = '<table class="ind-table"><tr><th>历史段数</th><th>平均持续(周)</th>' +
        '<th>这段平均涨跌</th><th>最深回撤中位</th><th>之后半年中位</th></tr>' +
        r('', it.hist_sub) + r('', it.hist_main) + '</table>';
    }
    const lag = $('#ph-lag');
    if (lag) {
      const sn = it.sens || {};
      const same = sn['±2%'] === sn['±3%'] && sn['±3%'] === sn['±5%'];
      lag.hidden = true;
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
      if (cyt) cyt.textContent = '历轮' + it.main + '对比 · 本轮处于什么水平（2005 年以来，' + Math.max(0, cyc.length - 1) + ' 轮历史 + 本轮）';
    }

    // —— 历史走势对比（右图，日频，按所选区间，0 点连续）——
    const ant = $('#ph-an-t');
    if (ant) ant.textContent = '相似段后续推演 · 未来 ' + (WL[pWin] || '3 个月') + '中位收益（对齐到今天 = 0）';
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
      pf.textContent = it.name + ' · 周频阶段判定（连续 2 周确认）+ 日频相似匹配（≥80%）· 判定与统计口径见各展开说明 · 历史规律不构成投资建议';
    }
    renderPhaseKline(it);
  }

  /* ---------------- 市场定位下方：指数日 K 与阶段/相似区间高亮 ---------------- */
  let _klineLoading = false, _klineLoaded = false, _klineQueue = [];
  function ensureKline(cb) {
    if (_klineLoaded || (W.kline && W.kline['沪深300'] && W.kline['沪深300'].open)) {
      _klineLoaded = true; if (cb) cb(); return;
    }
    if (cb) _klineQueue.push(cb);
    if (_klineLoading) return;
    _klineLoading = true;
    const s = document.createElement('script');
    s.src = 'data-kline.js?v=2026121701';
    s.async = true;
    s.onload = () => {
      if (window.WAW_KLINE) W.kline = window.WAW_KLINE;
      _klineLoaded = true; _klineLoading = false;
      _klineQueue.splice(0).forEach(fn => { try { fn(); } catch (e) { console.error(e); } });
    };
    s.onerror = () => { _klineLoading = false; _klineQueue = []; };
    document.head.appendChild(s);
  }

  const KL_PHASE_COLOR = { '牛市': '#D23B3B', '熊市': '#0E9F6E', '震荡市': '#8A97A8',
    '牛市上行': '#D23B3B', '底部修复': '#E88A8A', '高位调整': '#C77D2E', '高位深调': '#0E9F6E', '长期熊市': '#0E9F6E', '震荡整理': '#8A97A8' };
  const KL_PHASE_BG = { '牛市': 'rgba(210,59,59,.10)', '熊市': 'rgba(14,159,110,.11)', '震荡市': 'rgba(138,151,168,.13)',
    '牛市上行': 'rgba(210,59,59,.10)', '底部修复': 'rgba(232,138,138,.13)', '高位调整': 'rgba(199,125,46,.12)',
    '高位深调': 'rgba(14,159,110,.11)', '长期熊市': 'rgba(14,159,110,.11)', '震荡整理': 'rgba(138,151,168,.13)' };
  const KL_STATE = {};   // id -> { range, simLock, hoverSim, n, rerender }

  function klineDateIdx(dates, d) {
    let lo = 0, hi = dates.length - 1, ans = 0;
    while (lo <= hi) {
      const mid = (lo + hi) >> 1;
      if (dates[mid] <= d) { ans = mid; lo = mid + 1; } else hi = mid - 1;
    }
    return ans;
  }
  function klineMA(closes, n) {
    const out = [];
    let s = 0;
    for (let i = 0; i < closes.length; i++) {
      s += closes[i] || 0;
      if (i >= n) s -= closes[i - n] || 0;
      out.push(i >= n - 1 ? +(s / n).toFixed(2) : null);
    }
    return out;
  }
  function pearson(a, b) {
    const n = a.length;
    let ma = 0, mb = 0;
    for (let i = 0; i < n; i++) { ma += a[i]; mb += b[i]; }
    ma /= n; mb /= n;
    let sab = 0, sa = 0, sb = 0;
    for (let i = 0; i < n; i++) {
      const da = a[i] - ma, db = b[i] - mb;
      sab += da * db; sa += da * da; sb += db * db;
    }
    return (sa > 1e-9 && sb > 1e-9) ? sab / Math.sqrt(sa * sb) : 0;
  }

  function bindKlineControls(id, rerender) {
    const st = KL_STATE[id] = KL_STATE[id] || { range: '10', simLock: false, hoverSim: false };
    st.rerender = rerender;
    $$('#' + id + '-range .seg-btn').forEach(b => {
      if (b.dataset.bound) return;
      b.dataset.bound = '1';
      b.addEventListener('click', () => {
        st.range = b.dataset.krange;
        $$('#' + id + '-range .seg-btn').forEach(x => x.classList.toggle('on', x === b));
        const c = charts[id];
        if (c && st.n) {
          const days = st.range === 'all' ? st.n : Math.min(st.n, +st.range * 250);
          c.dispatchAction({ type: 'dataZoom', startValue: Math.max(0, st.n - days), endValue: st.n - 1 });
        }
      });
    });
    const btn = $('#' + id + '-sim-btn');
    if (btn && !btn.dataset.bound) {
      btn.dataset.bound = '1';
      btn.addEventListener('click', () => {
        st.simLock = !st.simLock;
        btn.classList.toggle('open', st.simLock);
        btn.textContent = st.simLock ? '隐藏相似区间 －' : '高亮相似区间 ＋';
        if (st.rerender) st.rerender();
      });
    }
    return st;
  }

  /* 通用金融终端日 K：十字光标 + 左右避让行情卡 + 当前阶段高亮 + 悬停/锁定相似段 */
  function mountTerminalKline(opts) {
    const id = opts.id, K = opts.K;
    const st = bindKlineControls(id, opts.rerender);
    const dates = K.dates, n = dates.length;
    if (!n) return;
    st.n = n;
    const hasVol = !!opts.hasVol;
    const L = opts.L || 63;
    const sims = opts.sims || [];
    const pColor = opts.pColor || NAVY;
    const pBg = opts.pBg || 'rgba(138,151,168,.13)';
    const visStartIdx = Math.min(klineDateIdx(dates, opts.curStart), Math.max(0, n - 5));
    const visStartDate = dates[visStartIdx];
    const curEnd = dates[n - 1];

    const buildAreas = showSim => {
      const areas = [[
        { name: '当前阶段', xAxis: visStartDate,
          itemStyle: { color: pBg, borderColor: pColor, borderWidth: 1, borderType: 'dashed' },
          label: { show: true, position: 'insideTopRight', distance: 6,
            formatter: '当前 ' + opts.mainLabel + (opts.subLabel ? ' · ' + opts.subLabel : '') + '（' + opts.weeks + '周）',
            color: pColor, fontSize: 10.5, fontWeight: 700 } },
        { xAxis: curEnd },
      ]];
      if (showSim) sims.forEach(h => {
        areas.push([
          { name: h.d, xAxis: h.sDate,
            itemStyle: { color: 'rgba(47,107,255,.17)', borderColor: 'rgba(47,107,255,.50)', borderWidth: 1 },
            label: { show: true, position: 'insideBottom', distance: 4, formatter: Math.round(h.sim * 100) + '%', color: '#1647C7', fontSize: 9.5, fontWeight: 700 } },
          { xAxis: h.eDate },
        ]);
        if (h.fe > h.ti + 1) areas.push([
          { xAxis: h.fStart, itemStyle: { color: 'rgba(47,107,255,.05)', borderColor: 'rgba(47,107,255,.20)', borderWidth: 1, borderType: 'dotted' }, label: { show: false } },
          { xAxis: h.fEnd },
        ]);
      });
      return areas;
    };

    const kdata = dates.map((_, i) => [K.open[i], K.close[i], K.low[i], K.high[i]]);
    const ma5 = klineMA(K.close, 5), ma10 = klineMA(K.close, 10);
    const ma20 = klineMA(K.close, 20), ma60 = klineMA(K.close, 60);
    const days = st.range === 'all' ? n : Math.min(n, +st.range * 250);
    const showSim = st.simLock || st.hoverSim;
    const c = chart(id);
    if (!c) return;

    const grids = hasVol
      ? [{ left: 54, right: 18, top: gTopVal(), height: '63%' }, { left: 54, right: 18, top: '77%', height: '12%' }]
      : [{ left: 54, right: 18, top: gTopVal(), height: '76%' }];
    function gTopVal() { return 36; }
    const xAxes = [{ type: 'category', gridIndex: 0, data: dates, boundaryGap: true,
      axisLine: { lineStyle: { color: GRID } }, axisTick: { show: false },
      axisLabel: { color: FAINT, fontSize: 10, hideOverlap: true }, splitLine: { show: false } }];
    const yAxes = [{ type: 'value', gridIndex: 0, scale: true,
      axisLabel: { color: FAINT, fontSize: 10 }, axisLine: { show: false }, splitLine: { lineStyle: { color: GRID } } }];
    const dzAxes = [0];
    const series = [
      { name: opts.name, type: 'candlestick', xAxisIndex: 0, yAxisIndex: 0, data: kdata,
        itemStyle: { color: UP, color0: DOWN, borderColor: UP, borderColor0: DOWN },
        markArea: { silent: true, data: buildAreas(showSim) }, z: 3 },
      { name: 'MA5', type: 'line', xAxisIndex: 0, yAxisIndex: 0, data: ma5, showSymbol: false, smooth: true,
        lineStyle: { width: 1, color: '#C77D2E' }, itemStyle: { color: '#C77D2E' }, z: 2 },
      { name: 'MA10', type: 'line', xAxisIndex: 0, yAxisIndex: 0, data: ma10, showSymbol: false, smooth: true,
        lineStyle: { width: 1, color: '#8A97A8' }, itemStyle: { color: '#8A97A8' }, z: 2 },
      { name: 'MA20', type: 'line', xAxisIndex: 0, yAxisIndex: 0, data: ma20, showSymbol: false, smooth: true,
        lineStyle: { width: 1, color: '#2F6BFF', opacity: .75 }, itemStyle: { color: '#2F6BFF' }, z: 2 },
      { name: 'MA60', type: 'line', xAxisIndex: 0, yAxisIndex: 0, data: ma60, showSymbol: false, smooth: true,
        lineStyle: { width: 1, color: '#5C6D86', opacity: .65 }, itemStyle: { color: '#5C6D86' }, z: 2 },
    ];
    if (hasVol) {
      xAxes.push({ type: 'category', gridIndex: 1, data: dates, boundaryGap: true,
        axisLine: { lineStyle: { color: GRID } }, axisTick: { show: false }, axisLabel: { show: false } });
      yAxes.push({ type: 'value', gridIndex: 1, scale: true, splitNumber: 2,
        axisLabel: { show: false }, axisLine: { show: false }, splitLine: { show: false } });
      dzAxes.push(1);
      series.push({ name: '成交量', type: 'bar', xAxisIndex: 1, yAxisIndex: 1, barWidth: '65%',
        data: dates.map((_, i) => ({ value: (K.vol && K.vol[i]) || 0,
          itemStyle: { color: (K.close[i] >= K.open[i] ? 'rgba(210,59,59,.45)' : 'rgba(14,159,110,.45)') } })) });
    }

    c.setOption({
      animation: false,
      backgroundColor: '#FFFFFF',
      axisPointer: { link: [{ xAxisIndex: 'all' }] },
      grid: grids,
      tooltip: { show: false },
      graphic: [],
      xAxis: xAxes,
      yAxis: yAxes,
      dataZoom: [
        { type: 'inside', xAxisIndex: dzAxes, startValue: Math.max(0, n - days), endValue: n - 1 },
        { type: 'slider', xAxisIndex: dzAxes, bottom: 4, height: 16, borderColor: 'transparent',
          backgroundColor: '#F6F8FB', fillerColor: 'rgba(47,107,255,.10)',
          handleStyle: { color: '#8C9BB0' }, moveHandleStyle: { color: '#8C9BB0' },
          textStyle: { fontSize: 9.5, color: FAINT },
          startValue: Math.max(0, n - days), endValue: n - 1 },
      ],
      series: series,
    });

    const ohlcEl = $('#' + id + '-ohlc');
    const maEl = $('#' + id + '-ma');
    const renderMa = i => {
      if (!maEl) return;
      i = Math.max(0, Math.min(n - 1, i));
      const item = (lbl, arr, col) => arr[i] == null ? '' :
        '<span style="color:' + col + ';margin-right:10px">' + lbl + ':' + fmt(arr[i], 2) + '</span>';
      maEl.innerHTML = '<span style="margin-right:6px;color:var(--faint)">均线</span>' +
        item('MA5', ma5, '#C77D2E') + item('MA10', ma10, '#8A97A8') +
        item('MA20', ma20, '#2F6BFF') + item('MA60', ma60, '#5C6D86');
    };
    renderMa(n - 1);
    const clearCross = () => { const inst = charts[id]; if (inst) inst.setOption({ graphic: [] }); };
    const hideOhlc = () => { if (ohlcEl) ohlcEl.style.display = 'none'; renderMa(n - 1); clearCross(); };
    const drawCross = (i, py) => {
      const inst = charts[id];
      if (!inst) return;
      const gx = inst.convertToPixel({ xAxisIndex: 0 }, i);
      if (gx == null || isNaN(gx)) return;
      const gTop = 36, gH = inst.getHeight() * (hasVol ? 0.63 : 0.76), gBot = gTop + gH;
      const gLeft = 54, gRight = inst.getWidth() - 18;
      const cy = Math.max(gTop, Math.min(gBot, py));
      const yVal = inst.convertFromPixel({ gridIndex: 0 }, [gx, cy])[1];
      const dLbl = dates[i], pLbl = fmt(yVal, 2);
      const dW = dLbl.length * 6 + 12, pW = pLbl.length * 6.2 + 12;
      inst.setOption({
        graphic: [
          { type: 'line', silent: true, z: 20, shape: { x1: gx, y1: gTop, x2: gx, y2: gBot },
            style: { stroke: '#8C9BB0', lineWidth: 1, lineDash: [4, 4] } },
          { type: 'line', silent: true, z: 20, shape: { x1: gLeft, y1: cy, x2: gRight, y2: cy },
            style: { stroke: '#8C9BB0', lineWidth: 1, lineDash: [4, 4] } },
          { type: 'rect', silent: true, z: 21, shape: { x: Math.max(gLeft, Math.min(gRight - dW, gx - dW / 2)), y: gBot + 4, width: dW, height: 17, r: 2 },
            style: { fill: '#5C6D86' } },
          { type: 'text', silent: true, z: 22, x: Math.max(gLeft, Math.min(gRight - dW, gx - dW / 2)) + dW / 2, y: gBot + 12.5,
            style: { text: dLbl, fill: '#FFFFFF', fontSize: 10, align: 'center', verticalAlign: 'middle' } },
          { type: 'rect', silent: true, z: 21, shape: { x: 2, y: cy - 8.5, width: Math.max(48, pW), height: 17, r: 2 },
            style: { fill: '#5C6D86' } },
          { type: 'text', silent: true, z: 22, x: 2 + Math.max(48, pW) / 2, y: cy,
            style: { text: pLbl, fill: '#FFFFFF', fontSize: 10, align: 'center', verticalAlign: 'middle' } },
        ],
      });
    };
    const fmtVol = v => v == null ? '—' : (v >= 1e10 ? fmt(v / 1e10, 2) + ' 亿手' : fmt(v / 1e6, 2) + ' 万手');
    const fmtAmt = v => v == null ? '—' : (v >= 1e8 ? fmt(v / 1e8, 2) + ' 亿元' : fmt(v / 1e4, 0) + ' 万元');
    const showOhlc = (i, px, py) => {
      if (!ohlcEl) return;
      i = Math.max(0, Math.min(n - 1, i));
      const prev = i > 0 ? K.close[i - 1] : K.open[i];
      const diff = K.close[i] - prev;
      const chg = prev ? diff / prev * 100 : 0;
      const cc = diff >= 0 ? UP : DOWN;
      const row = (k, v, color, bold) =>
        '<div style="display:flex;justify-content:space-between;gap:14px"><span style="color:var(--muted)">' + k + '</span>' +
        '<span style="' + (color ? 'color:' + color + ';' : '') + (bold ? 'font-weight:700;' : '') + '">' + v + '</span></div>';
      const w = c.getWidth();
      if (px != null && px < w * 0.52) { ohlcEl.style.left = 'auto'; ohlcEl.style.right = '22px'; }
      else { ohlcEl.style.left = '58px'; ohlcEl.style.right = 'auto'; }
      ohlcEl.style.display = 'block';
      renderMa(i);
      if (py != null) drawCross(i, py);
      ohlcEl.innerHTML =
        row('时间', '<b>' + dates[i] + '</b>') +
        row('开盘价', fmt(K.open[i], 2), diff >= 0 ? UP : MUTED) +
        row('最高价', fmt(K.high[i], 2), UP) +
        row('最低价', fmt(K.low[i], 2), DOWN) +
        row('收盘价', fmt(K.close[i], 2), cc, true) +
        row('涨跌额', (diff >= 0 ? '+' : '') + fmt(diff, 2), cc) +
        row('涨跌幅', (chg >= 0 ? '+' : '') + fmt(chg, 2) + '%', cc, true) +
        (hasVol ? row('成交量', fmtVol(K.vol && K.vol[i])) + row('成交额', fmtAmt(K.amt && K.amt[i])) : '');
    };

    const setHover = on => {
      if (on === st.hoverSim) return;
      st.hoverSim = on;
      const inst = charts[id];
      if (inst && !st.simLock) inst.setOption({ series: [{ markArea: { silent: true, data: buildAreas(st.simLock || on) } }] });
      const lg = $('#' + id + '-legend');
      if (lg) lg.style.opacity = (st.simLock || on) ? '1' : '.75';
    };
    c.getZr().off('mousemove');
    c.getZr().on('mousemove', e => {
      const inst = charts[id];
      if (!inst || !inst.containPixel('grid', [e.offsetX, e.offsetY])) { setHover(false); hideOhlc(); return; }
      const pt = inst.convertFromPixel({ seriesIndex: 0 }, [e.offsetX, e.offsetY]);
      const i = Math.max(0, Math.min(n - 1, Math.round(pt[0])));
      showOhlc(i, e.offsetX, e.offsetY);
      setHover(i >= visStartIdx && i <= n - 1);
    });
    c.off('updateAxisPointer');
    c.on('updateAxisPointer', e => {
      const i = e.dataIndexInside != null ? e.dataIndexInside : e.dataIndex;
      const ox = e.event && (e.event.offsetX != null ? e.event.offsetX : (e.event.event && e.event.event.offsetX));
      if (i != null) { showOhlc(i, ox); setHover(i >= visStartIdx && i <= n - 1); }
    });
    c.getZr().off('globalout');
    c.getZr().on('globalout', () => { setHover(false); hideOhlc(); });

    const lg = $('#' + id + '-legend');
    if (lg) {
      const fwdRets = sims.filter(h => h.fe > h.ti + 1 && K.close[h.ti] > 0)
        .map(h => (K.close[h.fe] / K.close[h.ti] - 1) * 100).sort((a, b) => a - b);
      let fwdTxt = '';
      if (fwdRets.length) {
        const med = fwdRets[Math.floor(fwdRets.length / 2)];
        fwdTxt = '（' + fwdRets.length + ' 段中位 <b style="color:' + (med >= 0 ? UP : DOWN) + '">' +
          (med >= 0 ? '+' : '') + fmt(med, 1) + '%</b>）';
      }
      lg.innerHTML =
        '<span><i style="background:' + pBg + ';border:1px dashed ' + pColor + '"></i>当前阶段（' + opts.curStart + ' 起）</span>' +
        '<span><i style="background:rgba(47,107,255,.35)"></i>历史相似段（悬停/锁定后显示）</span>' +
        '<span><i style="background:rgba(47,107,255,.08);border:1px dotted rgba(47,107,255,.4)"></i>相似段后续 ' + (opts.lText || (L + ' 日')) + fwdTxt + '</span>' +
        (K.early_cut ? '<span style="color:var(--faint)">' + K.early_cut + ' 前为定盘价拼接（无日内高低）</span>' : '') +
        '<span id="' + id + '-reset" style="cursor:pointer;color:var(--blue)">回到最新 →</span>';
      const rst = $('#' + id + '-reset');
      if (rst) rst.addEventListener('click', () => {
        const inst = charts[id];
        if (inst) inst.dispatchAction({ type: 'dataZoom', startValue: Math.max(0, n - days), endValue: n - 1 });
      });
    }
  }

  function renderPhaseKline(it) {
    const P = W.phase;
    it = it || (P && P.indices.find(x => x.key === pIdx)) || (P && P.indices[0]);
    if (!it) return;
    const nameEl = $('#ph-kline-name');
    if (nameEl) nameEl.textContent = it.name;
    if (!W.kline || !W.kline[it.key] || !W.kline[it.key].open) {
      ensureKline(() => renderPhaseKline(it));
      return;
    }
    const K = W.kline[it.key];
    const dates = K.dates;
    let curStart = dates[Math.max(0, dates.length - 60)];
    if (it.band && it.band.length) {
      let bi = it.band.length - 1;
      while (bi > 0 && it.band[bi - 1].m === it.main && it.band[bi - 1].s === it.sub) bi--;
      curStart = it.band[bi].d;
    }
    const A = (it.analog || {})[pWin];
    const L = (A && A.L) || 63;
    const allSims = ((A && A.hist) || []).map(h => {
      const ti = klineDateIdx(dates, h.d);
      const si = Math.max(0, ti - L + 1);
      const fe = Math.min(dates.length - 1, ti + L);
      return { d: h.d, sim: h.sim, si: si, ti: ti, fe: fe, sDate: dates[si], eDate: dates[ti], fStart: dates[Math.min(dates.length - 1, ti + 1)], fEnd: dates[fe] };
    });
    const hi95 = allSims.filter(h => h.sim >= 0.95);
    const sims = hi95.length >= 2 ? hi95 : allSims.filter(h => h.sim >= 0.90);
    mountTerminalKline({
      id: 'ph-kline', name: it.name, K: K, curStart: curStart,
      mainLabel: it.main, subLabel: it.sub, weeks: it.weeks,
      pColor: KL_PHASE_COLOR[it.main] || NAVY, pBg: KL_PHASE_BG[it.main] || 'rgba(138,151,168,.13)',
      sims: sims, L: L, hasVol: true, rerender: () => renderPhaseKline(it),
    });
  }

  /* 黄金 / 白银日 K：1971 年起（2006-12 前定盘价拼接）+ 13 周路径相似匹配 */
  function renderMetalKline(G, P) {
    const K = W.metal_kline && W.metal_kline[P];
    const pos = (G && G.pos) || {};
    if (!K || !K.dates || !K.dates.length || !pos.band) return;
    const dates = K.dates, n = dates.length;
    let curStart = pos.band[pos.band.length - 1].d;
    let bi = pos.band.length - 1;
    while (bi > 0 && pos.band[bi - 1].m === pos.main) bi--;
    curStart = pos.band[bi].d;

    // 按周五归集周线（与 build_gold.py 的 W-FRI 口径一致；用本地年月日避免 UTC 偏移）
    const wDates = [], wCloses = [], wDayIdx = [];
    for (let i = 0; i < n; i++) {
      const dt = new Date(dates[i] + 'T12:00:00');
      const dow = (dt.getDay() + 6) % 7;   // 周一=0 … 周五=4
      const ft = new Date(dt.getFullYear(), dt.getMonth(), dt.getDate() + (4 - dow));
      const fri = ft.getFullYear() + '-' + String(ft.getMonth() + 1).padStart(2, '0') + '-' + String(ft.getDate()).padStart(2, '0');
      if (wDates.length && wDates[wDates.length - 1] === fri) {
        wCloses[wCloses.length - 1] = K.close[i];
        wDayIdx[wDayIdx.length - 1] = i;
      } else {
        wDates.push(fri); wCloses.push(K.close[i]); wDayIdx.push(i);
      }
    }
    const WL = 13;
    const sims = [];
    if (wCloses.length > 2 * WL + 10) {
      const base = wCloses[wCloses.length - WL - 1];
      const curW = wCloses.slice(-WL).map(c => (c / base - 1) * 100);
      const curN = curW.map(v => v - curW[curW.length - 1]);
      const cands = [];
      for (let t = WL; t < wCloses.length - WL - 1; t++) {
        const b0 = wCloses[t - WL];
        const p = wCloses.slice(t - WL + 1, t + 1).map(c => (c / b0 - 1) * 100);
        const pn = p.map(v => v - p[p.length - 1]);
        const corr = pearson(curN, pn);
        if (corr >= 0.90) cands.push({ corr: corr, t: t });
      }
      cands.sort((a, b) => b.corr - a.corr);
      const picked = [];
      for (const cd of cands) {
        if (picked.every(q => Math.abs(q.t - cd.t) >= WL)) picked.push(cd);
        if (picked.length >= 12) break;
      }
      picked.forEach(cd => {
        const ti = wDayIdx[cd.t];
        const si = wDayIdx[cd.t - WL + 1];
        const fe = Math.min(n - 1, ti + 65);
        sims.push({ d: dates[ti], sim: cd.corr, si: si, ti: ti, fe: fe,
          sDate: dates[si], eDate: dates[ti], fStart: dates[Math.min(n - 1, ti + 1)], fEnd: dates[fe] });
      });
    }
    const hi95 = sims.filter(h => h.sim >= 0.95);
    const filtered = hi95.length >= 2 ? hi95 : sims.filter(h => h.sim >= 0.90);
    const nm = P === 'gold' ? '黄金' : '白银';
    const mColor = KL_PHASE_COLOR[pos.main] || NAVY;
    mountTerminalKline({
      id: P + '-kline', name: nm, K: K, curStart: curStart,
      mainLabel: pos.main || pos.phase, subLabel: '', weeks: pos.weeks || 1,
      pColor: mColor, pBg: KL_PHASE_BG[pos.main] || 'rgba(138,151,168,.13)',
      sims: filtered, L: 65, lText: '13 周', hasVol: false, rerender: () => renderMetalKline(G, P),
    });
  }

  /* 通用回撤窗口计算：最长水下区间 + 最大回撤区间（前高→谷底→修复） */
  function calcDdWindows(cumRets) {
    const nav = (cumRets || []).map(v => 1 + (v || 0));
    const dd = [];
    let peak = -Infinity, peakIdx = 0, curUwPeak = null;
    let mdd = { peakIdx: 0, troughIdx: 0, recIdx: null, depth: 0 };
    let longest = { startIdx: 0, endIdx: 0, len: 0 };
    nav.forEach((v, i) => {
      if (v >= peak - 1e-12) {
        if (curUwPeak !== null && i - curUwPeak - 1 > longest.len) longest = { startIdx: curUwPeak, endIdx: i, len: i - curUwPeak - 1 };
        curUwPeak = null;
        peak = v; peakIdx = i;
        dd.push(0);
      } else {
        if (curUwPeak === null) curUwPeak = peakIdx;
        const d = (v / peak - 1) * 100;
        dd.push(+d.toFixed(2));
        if (d < mdd.depth) mdd = { peakIdx: peakIdx, troughIdx: i, recIdx: null, depth: d };
      }
    });
    if (curUwPeak !== null && nav.length - 1 - curUwPeak > longest.len) {
      longest = { startIdx: curUwPeak, endIdx: nav.length - 1, len: nav.length - 1 - curUwPeak };
    }
    for (let j = mdd.troughIdx + 1; j < nav.length; j++) {
      if (nav[j] >= nav[mdd.peakIdx] - 1e-12) { mdd.recIdx = j; break; }
    }
    return { dd: dd, mdd: mdd, longest: longest, nav: nav };
  }

  function ddBandMarkArea(win, dates, which) {
    if (!win || which === 'none') return { silent: true, label: { show: false }, data: [] };
    const isUw = which === 'uw';
    const sIdx = isUw ? win.longest.startIdx : win.mdd.peakIdx;
    const eIdx = isUw ? win.longest.endIdx : win.mdd.troughIdx;
    return { silent: true, label: { show: false },
      data: [[{ xAxis: dates[sIdx], itemStyle: { color: isUw ? 'rgba(199,125,46,.09)' : 'rgba(196,69,69,.06)' } }, { xAxis: dates[eIdx] }]] };
  }

  function applyDdWindow(navId, ddId, which) {
    const nc = charts[navId], dc = charts[ddId];
    if (!nc || !nc.__ddWin) return;
    const isQ = (which === 'mdd_qdii' || which === 'uw_qdii') && !!nc.__ddWinEx;
    const wShort = which === 'uw' || which === 'uw_qdii' ? 'uw' : 'mdd';
    const emptyMa = { silent: true, label: { show: false }, data: [] };
    if (isQ) {
      nc.setOption({ series: [{ markArea: emptyMa }, { markArea: ddBandMarkArea(nc.__ddWinEx, nc.__ddDates, wShort) }] });
      if (dc) dc.setOption({ series: [{ markArea: emptyMa }, { markArea: ddBandMarkArea(nc.__ddWinEx, nc.__ddDates, wShort) }] });
    } else {
      nc.setOption({ series: [{ markArea: ddBandMarkArea(nc.__ddWin, nc.__ddDates, which) }, { markArea: emptyMa }] });
      if (dc) dc.setOption({ series: [{ markArea: ddBandMarkArea(nc.__ddWin, nc.__ddDates, which) }, { markArea: emptyMa }] });
    }
    const bar = document.getElementById(ddId + '-bar');
    if (bar) Array.from(bar.querySelectorAll('.dd-chip')).forEach(b => b.classList.toggle('on', b.dataset.win === which));
  }

  function mountPerfPair(navId, ddId, navOpt, ddName, cumRets, dates, unit, extraCum) {
    const nc = chart(navId), dc = chart(ddId);
    if (!nc) return;
    const win = calcDdWindows(cumRets);
    let winEx = null;
    if (extraCum && extraCum.length === dates.length) {
      let i0 = -1;
      for (let i = 0; i < extraCum.length; i++) {
        if (extraCum[i] !== null && extraCum[i] !== undefined && !isNaN(extraCum[i])) { i0 = i; break; }
      }
      if (i0 >= 0 && i0 < dates.length - 2) {
        const w0 = calcDdWindows(extraCum.slice(i0));
        const ddFull = new Array(i0).fill(null).concat(w0.dd);
        while (ddFull.length < dates.length) ddFull.push(null);
        winEx = {
          dd: ddFull,
          mdd: { peakIdx: w0.mdd.peakIdx + i0, troughIdx: w0.mdd.troughIdx + i0, recIdx: w0.mdd.recIdx == null ? null : w0.mdd.recIdx + i0, depth: w0.mdd.depth },
          longest: { startIdx: w0.longest.startIdx + i0, endIdx: w0.longest.endIdx + i0, len: w0.longest.len },
        };
      }
    }
    nc.__ddWin = win; nc.__ddDates = dates; nc.__ddWinEx = winEx;
    navOpt.yAxis.scale = true;
    delete navOpt.yAxis.max;
    if (navOpt.series && navOpt.series[0]) navOpt.series[0].markArea = ddBandMarkArea(win, dates, 'mdd');
    nc.setOption(navOpt);
    if (dc) {
      dc.group = nc.group = 'perf-' + navId;
      const gl = (navOpt.grid && navOpt.grid.left) || 44;
      const gr = (navOpt.grid && navOpt.grid.right) || 12;
      const ddSeries = [{
        name: ddName, type: 'line', data: win.dd, showSymbol: false,
        lineStyle: { width: 1.2, color: '#C44545' }, itemStyle: { color: '#C44545' },
        areaStyle: { color: 'rgba(196,69,69,.09)' }, emphasis: { disabled: true },
        markArea: ddBandMarkArea(win, dates, 'mdd'),
        markPoint: { symbol: 'circle', symbolSize: 5, itemStyle: { color: '#C44545' }, label: { show: false },
          data: [{ coord: [dates[win.mdd.troughIdx], win.dd[win.mdd.troughIdx]] }] },
      }];
      if (winEx) {
        ddSeries.push({ name: '含QDII回撤', type: 'line', data: winEx.dd, showSymbol: false,
          lineStyle: { width: 1.3, color: '#7C3AED' }, itemStyle: { color: '#7C3AED' }, emphasis: { disabled: true } });
      }
      dc.setOption({
        animation: false,
        grid: { left: gl, right: gr, top: winEx ? 26 : 12, bottom: 22 },
        legend: winEx ? { top: 0, right: 0, itemWidth: 14, itemHeight: 3, itemGap: 14, textStyle: { color: MUTED, fontSize: 11 },
          data: [ddName, '含QDII回撤'] } : undefined,
        tooltip: { trigger: 'axis', valueFormatter: v => (v == null || isNaN(v)) ? '—' : fmtSigned(v, 1, '%') },
        xAxis: { type: 'category', data: dates, axisLabel: { color: FAINT, fontSize: 10 }, axisTick: { show: false }, axisLine: { lineStyle: { color: GRID } } },
        yAxis: { type: 'value', scale: true, max: 0, axisLabel: { color: FAINT, fontSize: 10, formatter: '{value}%' }, splitLine: { lineStyle: { color: GRID } }, axisLine: { show: false } },
        series: ddSeries,
      });
      echarts.connect('perf-' + navId);
    }
    const bar = document.getElementById(ddId + '-bar');
    if (bar) {
      const M = win.mdd, L = win.longest;
      let chips = '<button type="button" class="dd-chip on" data-win="mdd"><i style="background:#C44545"></i>最大回撤 ' + fmtSigned(M.depth, 1, '%') +
        ' <span>' + dates[M.peakIdx].slice(0, 7) + ' ~ ' + dates[M.troughIdx].slice(0, 7) + '</span></button>' +
        '<button type="button" class="dd-chip" data-win="uw"><i style="background:#C77D2E"></i>最长水下 ' + L.len + ' ' + unit +
          ' <span>' + dates[L.startIdx].slice(0, 7) + ' ~ ' + dates[L.endIdx].slice(0, 7) + '</span></button>';
      if (winEx) {
        const QM = winEx.mdd, QL = winEx.longest;
        chips += '<button type="button" class="dd-chip" data-win="mdd_qdii"><i style="background:#7C3AED"></i>含QDII最大回撤 ' + fmtSigned(QM.depth, 1, '%') +
          ' <span>' + dates[QM.peakIdx].slice(0, 7) + ' ~ ' + dates[QM.troughIdx].slice(0, 7) + '</span></button>' +
          '<button type="button" class="dd-chip" data-win="uw_qdii"><i style="background:#A78BFA"></i>含QDII最长水下 ' + QL.len + ' ' + unit +
            ' <span>' + dates[QL.startIdx].slice(0, 7) + ' ~ ' + dates[QL.endIdx].slice(0, 7) + '</span></button>';
      }
      bar.innerHTML = '<span class="dd-t">动态回撤 · 悬停查看区间</span><div class="dd-chips">' + chips + '</div>';
      Array.from(bar.querySelectorAll('.dd-chip')).forEach(b => {
        b.addEventListener('mouseenter', () => applyDdWindow(navId, ddId, b.dataset.win));
        b.addEventListener('click', () => applyDdWindow(navId, ddId, b.dataset.win));
      });
      bar.onmouseleave = () => applyDdWindow(navId, ddId, 'mdd');
    }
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
      const txt = (longs.length + shorts.length)
        ? '多空双向：' + longs.length + ' 多 · ' + shorts.length + ' 空' : '空仓观望';
      act.textContent = txt;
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
    if (sg) sg.innerHTML = '<span class="kvl">信号方向</span><span class="kvv"><b>多 ' + longs.length + ' · 空 ' + shorts.length + '</b>（25 品种）</span>';
    const cl = $('#cta-live-line');
    if (cl) {
      const CP = C.paper || {};
      const posMap = CP.positions || {};
      let nl = 0, ns = 0;
      Object.keys(posMap).forEach(k => { if (posMap[k] > 0.0001) nl++; else if (posMap[k] < -0.0001) ns++; });
      const simTxt = '实盘多 ' + nl + ' · 空 ' + ns + '（净值 ' + fmt(CP.nav || 1, 4) + '）';
      if (CP.pending && CP.pending.exec_date) {
        cl.innerHTML = '模型目标：多 ' + longs.length + ' · 空 ' + shorts.length + ' → <b>' + String(CP.pending.exec_date).slice(5) + '</b> 开盘调仓 ｜ ' + simTxt;
      } else {
        cl.innerHTML = '信号日 ' + (C.asof || '') + ' ｜ ' + simTxt;
      }
    }
    const rk = $('#cta-risk');
    if (rk) { rk.hidden = false; rk.innerHTML = '<span class="kvl">当前敞口</span><span class="kvv">多 ' +
      fmt(sumL, 1) + '% / 空 ' + fmt(sumS, 1) + '%</span>'; }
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
      const cell = (k, v, color) => '<div><div class="mk">' + k + '</div><div class="mv"' + (color ? ' style="color:' + color + '"' : '') + '>' + v + '</div></div>';
      mg.innerHTML = '<div class="mrow">' +
        cell('年化收益', fmtSigned(st.cagr, 1, '%'), st.cagr >= 0 ? UP : DOWN) + cell('夏普比率', fmt(st.sharpe, 2)) +
        cell('最大回撤', fmtSigned(st.mdd, 1, '%'), DOWN) + cell('卡玛', calmar) +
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
      '<span style="font-size:16px;font-weight:700;color:var(--ink)">实盘</span>' +
      '<span style="font-size:16px;font-weight:700;color:var(--ink)">净值 ' + fmt(P.nav || 1, 4) +
      '（<span style="color:' + (retP >= 0 ? UP : DOWN) + '">' + (retP >= 0 ? '+' : '') + retP.toFixed(2) + '%</span>）</span>' +
      '<span style="font-size:13px;color:var(--muted)">当前在持：' + (Object.keys(P.positions || {}).length ? '多 ' + Object.keys(P.positions || {}).filter(k => P.positions[k] > 0.0001).length + ' · 空 ' + Object.keys(P.positions || {}).filter(k => P.positions[k] < -0.0001).length : '空仓') + '</span>' +
      (P.pending ? '<span style="font-size:12.5px;background:#FFF7E8;color:#8A5A00;border-radius:6px;padding:3px 10px">待执行：' +
        P.pending.exec_date + ' 开盘 → ' + String(P.pending.note || '').replace(/^调仓\s*/, '') + '</span>' : '') + '</div>';

    const tr = $('#cta-pp-trades');
    const top8 = longs.concat(shorts).filter(r => r.in_pool).sort((a, b) => (a.rank || 99) - (b.rank || 99));
    if (tr) tr.innerHTML = '<table class="ind-table"><tr><th class="l">执行日</th><th class="l">品种</th><th>方向</th><th>目标权重</th><th>基差率</th></tr>' +
      top8.map(r =>
        '<tr><td class="l">' + (P.pending ? P.pending.exec_date : C.asof) + '</td><td class="l">#' + (r.rank || '—') + ' ' + (r.name_cn || r.sym) + ' <span style="color:var(--faint);font-size:11.5px">' + r.sym + '</span></td><td>' + r.dir +
        '</td><td>' + r.weight + '%</td><td>' + (r.carry == null ? '—' : fmtSigned(r.carry, 1, '%')) + '</td></tr>').join('') + '</table>';
    const pn = $('#cta-pp-note');
    if (pn) pn.textContent = '每周五收盘确定方向与单位、按综合分优选 前 8 名（单板块最多 2 个、排名缓冲带 +8），下一交易日开盘价成交；仓位风控每日调整；实盘按日结算连续复权收益，暂不计合约乘数取整。';

    const tv = $('#cta-tvol'); if (tv) tv.textContent = C.target_vol + '%';
    const gr = $('#cta-gross'); if (gr) gr.textContent = fmt(gross, 1) + '%';
    const np = $('#cta-npos'); if (np) np.textContent = (longs.length + shorts.length) + ' / 25';


    const ar = $('#cta-rank');
    if (ar) {
      ar.innerHTML = sig.map(r => {
        const on = r.in_pool;
        const w = Math.min(50, r.weight * 2.5);
        const isLong = r.dir === '多';
        const bar = on
          ? '<i class="' + (isLong ? 'pos' : 'neg') + '" style="' + (isLong ? 'left:50%;' : 'left:' + (50 - w) + '%;') + 'width:' + w + '%"></i>'
          : '';
        return '<div class="arow' + (on ? ' on' : '') + '"><span class="nm">' + (r.name_cn || r.sym.split('.')[0]) + ' · ' + r.sector + '</span>' +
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
    if (sw) sw.innerHTML = '<div class="eds-foot">方向周五确定、下一交易日开盘执行 · 具体换仓规则见「规则说明」。</div>';
    const yr = $('#cta-yearly');
    if (yr && C.backtest.yearly) {
      const yc = v => '<td style="color:' + (v >= 0 ? UP : DOWN) + '">' + fmtSigned(v, 1, '%') + '</td>';
      yr.innerHTML = '<table class="ind-table" style="max-width:560px"><tr><th class="l">年份</th><th>CTA 策略</th><th>50%轮动+50%CTA</th></tr>' +
        C.backtest.yearly.map(r => '<tr><td class="l">' + r.year + '</td>' + yc(r.ret) + yc(r.blend) + '</tr>').join('') + '</table>';
    }
    const cm = $('#cta-method');
    if (cm) cm.innerHTML =
      '<div style="margin:4px 0">· 交易与成本：周五定方向与基础单位、每日按目标敞口调仓，下一交易日开盘成交；含移仓与双边万四成本，回测按名义权重计未按合约乘数取整手数。</div>' +
      '<div style="margin:4px 0">· 收益口径：25 个商品期货主力连续复权序列，按目标波动缩放敞口；实盘按日结算连续复权收益，净值逐日跟踪。</div>' +
      '<div style="margin:4px 0">· 已知局限：黄金、原油等单手名义本金较大，小资金实盘难以直接按期货复制；未计入涨跌停无法平仓的尾部风险；历史业绩不代表未来。</div>';
    const cdl = $('#cta-doc-live');
    if (cdl) {
      cdl.innerHTML = '<b>当前参数状态</b>目标波动 ' + C.target_vol + '% · 当前总敞口 ' + fmt(gross, 1) + '%（多 ' + fmt(sumL, 1) + '% / 空 ' + fmt(sumS, 1) + '%）· 方向持仓 ' +
        (longs.length + shorts.length) + ' 个 · ER 阈值 0.08、组合总敞口上限 3.5 倍。';
    }

    const ec = chart('cta-exposure');
    if (ec) {
      const actRows = longs.concat(shorts).sort((a, b) => a.weight - b.weight).slice(-14);
      ec.setOption({
        animation: false,
        grid: { left: 64, right: 36, top: 16, bottom: 22 },
        tooltip: { trigger: 'axis', valueFormatter: v => fmt(v, 1) + '%' },
        xAxis: { type: 'value', axisLabel: { color: FAINT, fontSize: 10, formatter: '{value}%' },
          splitLine: { lineStyle: { color: GRID } }, axisLine: { show: false } },
        yAxis: { type: 'category', data: actRows.map(r => (r.name_cn || r.sym.split('.')[0]) + r.dir),
          axisLabel: { color: MUTED, fontSize: 10.5 }, axisTick: { show: false }, axisLine: { lineStyle: { color: GRID } } },
        series: [{ name: '组合权重', type: 'bar', barWidth: 10,
          data: actRows.map(r => ({ value: r.weight, itemStyle: { color: r.dir === '多' ? UP : DOWN, borderRadius: 2 } })),
          label: { show: true, position: 'right', fontSize: 10, color: MUTED, formatter: p => fmt(p.value, 1) + '%' },
          emphasis: { disabled: true } }],
      });
    }

    if (C.dates) {
      const mk = (name, data, color, w) => ({
        name: name, type: 'line', data: data, showSymbol: false, smooth: true,
        lineStyle: { width: w, color: color }, itemStyle: { color: color }, emphasis: { disabled: true } });
      const series = [mk('本策略', C.backtest.cta, NAVY, 2.2)];
      const sel = { '本策略': true };
      series.push(mk('经典海龟（55 日突破）', C.backtest.classic, '#2F6BFF', 1.2));
      sel['经典海龟（55 日突破）'] = true;
      let xdates = C.dates;
      if ((P.history || []).length > 1) {
        const base = 1 + C.backtest.cta[C.backtest.cta.length - 1];
        const pts = P.history.filter(r => r && r.d);
        const firstIdx = pts.length ? xdates.indexOf(pts[0].d) : -1;
        let paperData, startIdx;
        if (firstIdx >= 0) {
          // 日频图：实盘日期已在坐标轴上 → 按日期对齐
          paperData = new Array(xdates.length).fill(null);
          pts.forEach(r => {
            const i = xdates.indexOf(r.d);
            if (i >= 0) paperData[i] = +(base * r.nav - 1).toFixed(4);
          });
          startIdx = firstIdx;
        } else {
          paperData = new Array(xdates.length - 1).fill(null)
            .concat([C.backtest.cta[C.backtest.cta.length - 1]])
            .concat(pts.slice(1).map(r => +(base * r.nav - 1).toFixed(4)));
          xdates = xdates.concat(pts.slice(1).map(r => r.d));
          startIdx = xdates.length - pts.slice(1).length - 1;
        }
        series.push({ name: '实盘', type: 'line', data: paperData, showSymbol: true, symbolSize: 4,
          lineStyle: { width: 3.2, color: '#D23B3B' }, itemStyle: { color: '#D23B3B' }, emphasis: { disabled: true },
          markLine: { silent: true, symbol: 'none', label: { show: true, formatter: '实盘起点', position: 'insideEndTop', rotate: 0, align: 'right', distance: 6, color: '#D23B3B', fontSize: 10 },
            lineStyle: { color: '#D23B3B', type: 'dashed', width: 1 },
            data: [{ xAxis: startIdx }] } });
        sel['实盘'] = true;
      }
      mountPerfPair('cta-nav', 'cta-dd', {
        animation: false,
        grid: { left: 42, right: 12, top: 40, bottom: 24 },
        legend: { top: 0, left: 0, itemWidth: 14, itemHeight: 3, itemGap: 22, textStyle: { color: MUTED, fontSize: 12.5 }, selected: sel },
        tooltip: { trigger: 'axis', valueFormatter: v => fmtSigned(v * 100, 1, '%') },
        xAxis: { type: 'category', data: xdates, axisLabel: { show: false }, axisTick: { show: false },
          axisLine: { lineStyle: { color: GRID } } },
        yAxis: { type: 'value', scale: true, axisLabel: { color: FAINT, fontSize: 10, formatter: v => (v * 100).toFixed(0) + '%' },
          splitLine: { lineStyle: { color: GRID } }, axisLine: { show: false } },
        series: series,
      }, '本策略回撤', C.backtest.cta, C.dates, '交易日');
    }
    const cs = $('#cta-stats');
    if (cs) {
      const row = (n, m) => m && m.cagr != null ? '<tr><td class="l">' + n + '</td><td style="color:' + (m.cagr >= 0 ? UP : DOWN) + '">' + fmtSigned(m.cagr, 1, '%') +
        '</td><td>' + fmt(m.sharpe, 2) + '</td><td style="color:' + DOWN + '">' + fmtSigned(m.mdd, 1, '%') + '</td><td>' + (m.vol == null ? '—' : fmt(m.vol, 1) + '%') + '</td></tr>' : '';
      cs.innerHTML = '<table class="ind-table stats-tbl" style="min-width:680px"><tr><th class="l">策略</th><th>年化</th><th>夏普</th><th>最大回撤</th><th>年化波动</th></tr>' +
        row('本策略', st) +
        row('经典海龟（55 日突破）', C.backtest.classic_full_stats) + '</table>';
    }
    const nt = $('#cta-note');
    if (nt) nt.textContent = '';
  }

  /* ---------------- 板块进攻 Top1 策略（复用 CTA / 期权策略模板） ---------------- */
  /* ---------------- 策略体检看板（#monitor） ---------------- */
  function renderStrategyMonitor() {
    const M = W.strategy_monitor;
    if (!M || !M.strategies) return;

    const stCls = s => s === '正常' ? 'st-ok' : s === '关注' ? 'st-warn' : s === '预警' ? 'st-alert' : 'st-acc';
    const sgn = v => v == null ? '—' : '<span style="color:' + (v >= 0 ? UP : DOWN) + '">' + fmtSigned(v, 2, '%') + '</span>';
    const tb = $('#mon-table');
    if (tb) {
      tb.innerHTML = '<table class="ind-table"><tr><th class="l">策略</th><th class="l">状态</th><th class="l">实盘起始</th><th>实盘收益</th><th>同期回测</th><th>收益差</th><th>实盘回撤 / 回测极值</th><th>跟踪相关性</th><th>年化跟踪误差</th><th class="l" style="padding-left:18px">备注</th></tr>' +
        M.strategies.map(s => '<tr><td class="l"><a href="' + s.route + '" style="color:var(--ink);font-weight:600;text-decoration:none">' + s.name + ' →</a></td>' +
          '<td class="l"><span class="mon-badge ' + stCls(s.status) + '">' + s.status + '</span></td>' +
          '<td class="l">' + (s.inception || '—') + '</td>' +
          '<td>' + sgn(s.live_ret) + '</td><td>' + (s.bt_same_ret == null ? '—' : fmtSigned(s.bt_same_ret, 2, '%')) + '</td><td>' + sgn(s.diff_pp) + '</td>' +
          '<td>' + fmtSigned(s.live_mdd, 1, '%') + ' / ' + fmt(s.bt_mdd_full, 1) + '%</td>' +
          '<td>' + (s.corr == null ? '—' : fmt(s.corr, 2)) + '</td><td>' + (s.te == null ? '—' : fmt(s.te, 1) + '%') + '</td>' +
          '<td class="l" style="font-size:11.5px;color:var(--muted);padding-left:18px">' + s.note + (s.pf ? ' · PF ' + fmt(s.pf, 2) : '') + '</td></tr>').join('') + '</table>';
    }

    const grid = $('#mon-grid');
    if (grid) {
      grid.innerHTML = M.strategies.map((s, i) =>
        '<div class="mon-card"><div class="mon-card-h"><a class="mon-card-t" href="' + s.route + '">' + s.name + ' →</a>' +
          '<span class="mon-badge ' + stCls(s.status) + '">' + s.status + '</span></div>' +
          (s.pending ? '<div class="mon-pend">待执行：' + s.pending + '</div>' : '') +
          '<div id="mon-chart-' + i + '" class="chart" style="height:210px"></div>' +
          '<div class="eds-foot" style="margin-top:4px">' + s.status_note + '</div></div>').join('');
      M.strategies.forEach((s, i) => {
        const c = chart('mon-chart-' + i);
        if (!c) return;
        const C = s.chart;
        const series = [{
          name: '回测（近2年）', type: 'line', data: C.bt, showSymbol: false, smooth: true,
          lineStyle: { width: 1.4, color: '#8A97A8' }, itemStyle: { color: '#8A97A8' }, emphasis: { disabled: true },
        }];
        if (C.live && C.live.length) {
          const liveData = new Array(C.dates.length).fill(null);
          C.live_dates.forEach((d, k) => {
            let idx = C.dates.indexOf(d);
            if (idx < 0) {
              idx = C.dates.findIndex(x => x >= d);
              if (idx < 0) idx = C.dates.length - 1;
            }
            liveData[idx] = C.live[k];
          });
          series.push({
            name: '实盘', type: 'line', data: liveData, showSymbol: true, symbolSize: 4, connectNulls: true,
            lineStyle: { width: 2.6, color: '#D23B3B' }, itemStyle: { color: '#D23B3B' }, emphasis: { disabled: true },
            markLine: C.live_start ? { silent: true, symbol: 'none', label: { show: true, formatter: '实盘起点', position: 'insideEndTop', color: '#D23B3B', fontSize: 9.5 },
              lineStyle: { color: 'rgba(210,59,59,.45)', type: 'dashed', width: 1 }, data: [{ xAxis: C.live_start }] } : undefined,
          });
        }
        c.setOption({
          animation: false,
          grid: { left: 42, right: 12, top: 26, bottom: 22 },
          legend: { top: 0, left: 0, itemWidth: 12, itemHeight: 2, textStyle: { color: MUTED, fontSize: 10.5 } },
          tooltip: { trigger: 'axis' },
          xAxis: { type: 'category', data: C.dates, axisLabel: { color: FAINT, fontSize: 9.5, hideOverlap: true }, axisTick: { show: false }, axisLine: { lineStyle: { color: GRID } } },
          yAxis: { type: 'value', scale: true, axisLabel: { color: FAINT, fontSize: 9.5 }, splitLine: { lineStyle: { color: GRID } }, axisLine: { show: false } },
          series: series,
        });
      });
    }

    const rl = $('#mon-rules');
    if (rl && M.rules) {
      const R = M.rules;
      rl.innerHTML = '<div class="dp"><b>定期对账（周六更新）</b>' + R.daily + '</div>' +
        '<div class="dp"><b>月度体检</b>' + R.monthly + '</div>' +
        '<div class="dp"><b>季度 / 半年评估</b>' + R.quarterly + '</div>' +
        '<div class="dp"><b>期权与预警线</b>' + R.option + '；' + R.warn + '</div>';
    }
  }

  (function () {
    const b1 = $('#ss-ppbtn'), b2 = $('#ss-pcb-btn'), p1 = $('#ss-ppdoc'), p2 = $('#ss-ppcdoc');
    if (!b1 || !b2 || !p1 || !p2) return;
    const sync = () => {
      b1.textContent = '本策略' + (p1.hidden ? ' ＋' : ' －');
      b2.textContent = '本策略（含QDII）' + (p2.hidden ? ' ＋' : ' －');
    };
    b1.addEventListener('click', () => { const open = p1.hidden; p1.hidden = !open; p2.hidden = true; sync(); });
    b2.addEventListener('click', () => { const open = p2.hidden; p2.hidden = !open; p1.hidden = true; sync(); });
    sync();
  })();
  bindDocToggle('ss-doc-btn', 'ss-doc', '规则说明');
  $$('#ss-tabs .seg-btn').forEach(b => b.addEventListener('click', () => {
    $$('#ss-tabs .seg-btn').forEach(x => x.classList.toggle('on', x === b));
    ['switches', 'contrib', 'yearly'].forEach(k => {
      const el = $('#sst-' + k); if (el) el.hidden = (k !== b.dataset.sstab);
    });
  }));

  /* ---------------- 板块策略访问门禁（AES-GCM 口令加密数据，未授权只显示「策略抢救中」） ---------------- */
  const SECTOR_LS_KEY = 'waw_sector_gate_pw_v1';
  let sectorAuth = { unlocked: false, pw: null, data: null };

  function syncSectorLockUI() {
    const sec = document.getElementById('view-sector');
    const gate = document.getElementById('sector-gate');
    const bar = document.getElementById('sector-auth-bar');
    if (!sec) return;
    sec.classList.toggle('sector-locked', !sectorAuth.unlocked);
    if (gate) gate.hidden = sectorAuth.unlocked;
    if (bar) bar.hidden = !sectorAuth.unlocked;
  }

  function sectorB64Bytes(b64) {
    const bin = atob(b64);
    const out = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
    return out;
  }

  async function decryptSectorData(pw) {
    const enc = window.WAW && window.WAW.sector_strat_enc;
    if (!enc || !enc.b64) throw new Error('no_enc_data');
    if (!window.crypto || !crypto.subtle) throw new Error('no_webcrypto');
    const raw = sectorB64Bytes(enc.b64);
    const salt = raw.slice(0, 16), iv = raw.slice(16, 28), ct = raw.slice(28);
    const baseKey = await crypto.subtle.importKey('raw', new TextEncoder().encode(pw), 'PBKDF2', false, ['deriveKey']);
    const key = await crypto.subtle.deriveKey(
      { name: 'PBKDF2', salt: salt, iterations: enc.iter || 100000, hash: 'SHA-256' },
      baseKey, { name: 'AES-GCM', length: 256 }, false, ['decrypt']);
    const plain = await crypto.subtle.decrypt(
      { name: 'AES-GCM', iv: iv, additionalData: new TextEncoder().encode('waw-sector-v1') },
      key, ct);
    return JSON.parse(new TextDecoder().decode(plain));
  }

  async function unlockSectorWithPw(pw, remember) {
    if (!pw) return false;
    if (sectorAuth.unlocked && sectorAuth.pw === pw && sectorAuth.data) return true;
    try {
      const data = await decryptSectorData(pw);
      if (!data || !data.backtest) return false;
      sectorAuth = { unlocked: true, pw: pw, data: data };
      window.WAW.sector_strat = data;
      if (remember) {
        try { localStorage.setItem(SECTOR_LS_KEY, pw); } catch (e) {}
      }
      syncSectorLockUI();
      const sec = document.getElementById('view-sector');
      if (sec && !sec.hidden) renderSectorStrat();
      return true;
    } catch (e) {
      return false;
    }
  }

  function initSectorGate() {
    syncSectorLockUI();
    const form = document.getElementById('sector-gate-form');
    const input = document.getElementById('sector-pw-input');
    const errEl = document.getElementById('sector-pw-err');
    if (form && input) {
      form.addEventListener('submit', async e => {
        e.preventDefault();
        const pw = input.value.trim();
        if (!pw) return;
        const ok = await unlockSectorWithPw(pw, true);
        if (ok) {
          input.value = '';
          if (errEl) errEl.textContent = '';
        } else if (errEl) {
          errEl.textContent = (window.crypto && crypto.subtle) ? '口令不正确，请重试' : '当前环境不支持解密，请用 localhost 或 https 打开';
        }
      });
    }
    const lockBtn = document.getElementById('sector-auth-lock');
    if (lockBtn) {
      lockBtn.addEventListener('click', () => {
        try { localStorage.removeItem(SECTOR_LS_KEY); } catch (e) {}
        try { delete window.WAW.sector_strat; } catch (e) { window.WAW.sector_strat = undefined; }
        sectorAuth = { unlocked: false, pw: null, data: null };
        location.reload();
      });
    }
    const copyBtn = document.getElementById('sector-auth-copy');
    if (copyBtn) {
      copyBtn.addEventListener('click', () => {
        if (!sectorAuth.pw) return;
        const link = location.origin + location.pathname + '?sector_key=' + encodeURIComponent(sectorAuth.pw) + '#sector';
        const done = () => {
          copyBtn.textContent = '已复制专属链接';
          setTimeout(() => { copyBtn.textContent = '复制专属授权链接'; }, 1800);
        };
        if (navigator.clipboard && navigator.clipboard.writeText) {
          navigator.clipboard.writeText(link).then(done).catch(() => { window.prompt('复制专属授权链接：', link); });
        } else {
          const ta = document.createElement('textarea');
          ta.value = link; document.body.appendChild(ta); ta.select();
          try { document.execCommand('copy'); done(); } catch (e) {}
          document.body.removeChild(ta);
        }
      });
    }

    // URL 专属授权链接参数优先：验证通过后写入本机记忆并擦除地址栏参数
    let urlPw = null;
    try { urlPw = new URLSearchParams(location.search).get('sector_key'); } catch (e) {}
    if (urlPw) {
      try {
        const qs = new URLSearchParams(location.search);
        qs.delete('sector_key');
        const rest = qs.toString();
        history.replaceState({}, '', location.pathname + (rest ? '?' + rest : '') + location.hash);
      } catch (e) {}
      unlockSectorWithPw(urlPw, true).then(ok => {
        if (!ok && errEl) errEl.textContent = '授权链接口令无效，请手动输入口令';
      });
      return;
    }
    // 本机已记住的口令自动静默解锁
    let saved = '';
    try { saved = localStorage.getItem(SECTOR_LS_KEY) || ''; } catch (e) {}
    if (saved) {
      unlockSectorWithPw(saved, false).then(ok => {
        if (!ok) { try { localStorage.removeItem(SECTOR_LS_KEY); } catch (e) {} }
      });
    }
  }

  function renderSectorStrat() {
    const S = W.sector_strat;
    if (!S || !S.backtest) return;
    const st = S.metrics, cur = S.current || {};
    const B = S.backtest;

    const picks = cur.picks || [];
    const nmOf = p => p.label || p.group;
    const act = $('#ss-act');
    if (act) {
      const titleTxt = picks.length ? '模型目标：' + picks.map(nmOf).join(' + ') : '模型目标：空仓 · 转短融';
      act.textContent = titleTxt;
      act.className = 'eds-verdict flat';
    }
    const wb = $('#ss-wbar');
    if (wb) {
      const barPicks = cur.all_picks || picks;
      const eqCols = ['#D23B3B', '#C77D2E'];
      const colOf = (p, i) => p.is_bond ? '#2F6BFF' : eqCols[i % 2];
      let segs = barPicks.map((p, i) => '<div class="wbar-seg" style="width:' + p.weight + '%;background:' + colOf(p, i) + '">' +
        (p.weight >= 12 ? '<span>' + nmOf(p) + ' ' + p.weight + '%</span>' : '') + '</div>').join('');
      let leg = barPicks.map((p, i) => '<span style="white-space:nowrap"><span style="color:' + colOf(p, i) + '">■</span> ' + nmOf(p) + ' ' + p.weight + '%' + (p.code ? '（' + p.code + '）' : '') + '</span>').join(' · ');
      if (cur.cash_weight > 0) {
        segs += '<div class="wbar-seg" style="width:' + cur.cash_weight + '%;background:#9AA5B1"><span>短融现金 ' + cur.cash_weight + '%</span></div>';
        leg += (leg ? ' · ' : '') + '<span style="color:#9AA5B1">■</span> 短融现金 ' + cur.cash_weight + '%';
      }
      wb.innerHTML = '<div class="wbar-track">' + segs + '</div>' +
        '<div class="eds-foot wbar-legend" style="margin-top:8px">' + leg + '</div>';
    }
    const PP = S.paper || { nav: 1, history: [], positions: [] };
    const ll = $('#ss-live-line');
    if (ll) {
      const pTot0 = (PP.nav || 1) * (PP.init_cap || 1000000);
      const cashPct0 = pTot0 > 0 ? (PP.cash || 0) / pTot0 * 100 : 0;
      const posT0 = (PP.positions || []).map(x => x.name + ' ' + fmt(x.w, 1) + '%').join(' + ') +
        (cashPct0 > 0.5 ? ((PP.positions || []).length ? ' + ' : '') + '现金 ' + fmt(cashPct0, 1) + '%' : '');
      if (PP.pending && PP.pending.exec_date) {
        const ed = String(PP.pending.exec_date).slice(5);
        ll.innerHTML = (S.eval_date || '').slice(5) + ' 信号 → <b>' + ed + '</b> 开盘生效 ｜ 实盘：<b>' + (posT0 || '空仓') + '</b>';
      } else {
        ll.innerHTML = (S.eval_date || '').slice(5) + ' 信号 ｜ 实盘与目标一致：<b>' + (posT0 || '空仓') + '</b>';
      }
    }
    const sg = $('#ss-signal');
    if (sg) sg.innerHTML = '<span class="kvl">当前主线</span><span class="kvv"><b>' + cur.theme + '</b> · ' + fmt(cur.theme_score, 1) + ' 分（第 ' + (cur.theme_rank || 1) + ' 名）</span>';
    const gt = $('#ss-gate');
    if (gt) {
      const gc = cur.gate_mult >= 0.99 ? UP : cur.gate_mult >= 0.25 ? '#B7791F' : DOWN;
      gt.innerHTML = '<span class="kvl">仓位闸门</span><span class="kvv"><b style="color:' + gc + '">' + (cur.gate_label || '满仓') + '</b>（F = ' + (cur.gate_score > 0 ? '+' : '') + fmt(cur.gate_score, 2) + '）</span>';
    }
    const dd = $('#ss-hdd');
    if (dd && B.strat) {
      let peak = -Infinity;
      B.strat.forEach(v => { peak = Math.max(peak, 1 + v); });
      const curDd = ((1 + B.strat[B.strat.length - 1]) / peak - 1) * 100;
      dd.innerHTML = '<span class="kvl">回撤幅度</span><span class="kvv">净值距高点 ' + fmtSigned(curDd, 1, '%') + '</span>';
    }

    const mg = $('#ss-metrics');
    if (mg) {
      const cell = (k, v, color) => '<div><div class="mk">' + k + '</div><div class="mv"' + (color ? ' style="color:' + color + '"' : '') + '>' + v + '</div></div>';
      mg.innerHTML = '<div class="mrow">' +
        cell('年化收益', fmtSigned(st.cagr, 1, '%'), st.cagr >= 0 ? UP : DOWN) + cell('夏普比率', fmt(st.sharpe, 2)) +
        cell('最大回撤', fmtSigned(st.mdd, 1, '%'), DOWN) + cell('卡玛', fmt(st.calmar, 2)) +
        cell('Sortino', fmt(st.sortino, 2)) + cell('年化波动', fmt(st.vol, 1) + '%') +
        cell('最长水下', st.max_uw + ' 交易日') + cell('月度胜率', st.month_win + '%') + '</div>';
    }

    const P = S.paper || { nav: 1, history: [] };
    const pendHtml = PP => PP.pending
      ? '<span style="font-size:12.5px;background:#FFF7E8;color:#8A5A00;border-radius:6px;padding:3px 10px">待执行：' +
        PP.pending.exec_date + ' 开盘 → ' + String(PP.pending.note || '').replace(/^调仓至\s*/, '') + '</span>'
      : '<span style="font-size:12.5px;color:var(--muted)">本期无需调仓</span>';
    const rowGrid = (label, color, PP) => {
      const ret = ((PP.nav || 1) - 1) * 100;
      return '<div class="ss-paper-row">' +
        '<span class="ss-plabel" style="color:' + (color || 'var(--ink)') + '">' + label + '</span>' +
        '<span class="ss-pnav">净值 ' + fmt(PP.nav || 1, 4) +
          '（<span style="color:' + (ret >= 0 ? UP : DOWN) + '">' + (ret >= 0 ? '+' : '') + ret.toFixed(2) + '%</span>）</span>' +
        '<div class="ss-ppend">' + pendHtml(PP) + '</div></div>';
    };
    const strip = $('#ss-pp-strip');
    if (strip) strip.innerHTML = rowGrid('本策略', null, P);
    const ppDoc = $('#ss-pp-trades');
    if (ppDoc) {
      const totAsset = (P.nav || 1) * (P.init_cap || 1000000);
      const cashPct = totAsset > 0 ? (P.cash || 0) / totAsset * 100 : 0;
      const cashPctTxt = cashPct > 0 && cashPct < 0.1 ? '<0.1' : fmt(cashPct, 1);
      const cashRow = '<tr><td class="l" style="color:var(--muted)">闲置资金</td><td class="l" style="color:var(--muted)">现金 / 短融计息</td><td>' + cashPctTxt + '%</td><td>—</td><td>' + fmt(P.cash || 0, 0) + ' 元</td></tr>';
      const posRows = (P.positions || []).map(x => '<tr><td class="l">持仓</td><td class="l">' + x.name + ' ' + x.code + '</td><td>' + fmt(x.w, 1) + '%</td><td>' + fmt(x.val, 0) + ' 元</td><td>' + fmt(x.w * totAsset / 100, 0) + ' 元</td></tr>').join('');
      const trRows = (P.trades || []).slice().reverse().map(t => '<tr><td class="l">' + t.d + '</td><td class="l">' + t.side + ' ' + t.name + ' ' + t.code + '</td><td>' + t.px + '</td><td>' + t.shares + ' 份</td><td>' + fmt(t.px * t.shares, 0) + ' 元</td></tr>').join('');
      ppDoc.innerHTML = '<table class="ind-table pool-tbl"><colgroup><col style="width:18%"><col style="width:34%"><col style="width:14%"><col style="width:16%"><col style="width:18%"></colgroup>' +
        '<tr><th class="l">日期 / 状态</th><th class="l">标的</th><th>权重 / 价格</th><th>市值 / 数量</th><th>金额</th></tr>' +
        posRows + cashRow + trRows + '</table>';
    }
    const ppNote = $('#ss-pp-note');
    if (ppNote) ppNote.textContent = String(P.method || '').replace(/实盘/g, '实盘');

    const CB = S.c_branch || null;
    const cStrip = $('#ss-ppc-strip');
    if (cStrip) cStrip.innerHTML = (CB && CB.paper) ? rowGrid('本策略（含QDII）', '#7C3AED', CB.paper) : '';
    const cTr = $('#ss-ppc-trades');
    if (cTr) {
      if (CB && CB.paper) {
        const PC = CB.paper;
        const cTot = (PC.nav || 1) * (PC.init_cap || 1000000);
        const cCashP = cTot > 0 ? (PC.cash || 0) / cTot * 100 : 0;
        const cCashPtxt = cCashP > 0 && cCashP < 0.1 ? '<0.1' : fmt(cCashP, 1);
        const cCashRow = '<tr><td class="l" style="color:var(--muted)">闲置资金</td><td class="l" style="color:var(--muted)">现金 / 短融计息</td><td>' + cCashPtxt + '%</td><td>—</td><td>' + fmt(PC.cash || 0, 0) + ' 元</td></tr>';
        const cPosRows = (PC.positions || []).map(x => '<tr><td class="l">持仓</td><td class="l">' + x.name + ' ' + x.code + '</td><td>' + fmt(x.w, 1) + '%</td><td>' + fmt(x.val, 0) + ' 元</td><td>' + fmt(x.w * cTot / 100, 0) + ' 元</td></tr>').join('');
        const cTrRows = (PC.trades || []).slice().reverse().map(t => '<tr><td class="l">' + t.d + '</td><td class="l">' + t.side + ' ' + t.name + ' ' + t.code + '</td><td>' + t.px + '</td><td>' + t.shares + ' 份</td><td>' + fmt(t.px * t.shares, 0) + ' 元</td></tr>').join('');
        cTr.innerHTML = '<table class="ind-table pool-tbl"><colgroup><col style="width:18%"><col style="width:34%"><col style="width:14%"><col style="width:16%"><col style="width:18%"></colgroup>' +
          '<tr><th class="l">日期 / 状态</th><th class="l">标的</th><th>权重 / 价格</th><th>市值 / 数量</th><th>金额</th></tr>' +
          cPosRows + cCashRow + cTrRows + '</table>';
      } else {
        cTr.innerHTML = '';
      }
    }
    const cn = $('#ss-ppc-note');
    if (cn) cn.textContent = (CB && CB.paper) ? String(CB.paper.method || '').replace(/实盘/g, '实盘') : '';

    const tn = $('#ss-turn'); if (tn) tn.textContent = fmt(st.turnover, 1) + ' 倍';
    const gr = $('#ss-gate-row');
    if (gr) {
      gr.textContent = (cur.gate_label || '满仓') + '（×' + (cur.gate_mult == null ? 1 : cur.gate_mult) + '）';
      gr.title = '沪深300 六维分 F = ' + fmt(cur.gate_score, 2) + '；本策略闸门阈值：满仓 ≥−0.15、半仓 −0.65~−0.15、清仓 <−0.65';
    }
    const hg = S.hk_gate || {};
    const ha = $('#ss-hk-admit');
    const cbTxt = hg.cut_y1_bp == null ? '—' : ((hg.cut_y1_bp >= 0 ? '+' : '') + fmt(hg.cut_y1_bp, 1) + 'bp');
    if (ha) {
      ha.textContent = hg.s1_on ? '开启' : '关闭';
      ha.style.color = hg.s1_on ? UP : 'var(--ink)';
      ha.title = '美联储点阵隐含明年末降息变动 ' + cbTxt + '，开启需 ≥50bp 且声明非强鹰';
    }
    const dlive = $('#ss-doc-live');
    if (dlive) {
      dlive.innerHTML = '<b>当前参数状态</b>沪深300 六维 F = ' + fmt(cur.gate_score, 2) + '（本策略闸门：满仓 ≥−0.15、半仓 −0.65~−0.15、清仓 &lt;−0.65，半仓系数 0.5；与指数策略的 0 / −0.4 档位不同）；' +
        '美联储点阵宽松信号当前' + (hg.s1_on ? '<span style="font-weight:700;color:var(--up)">开启</span>' : '<span style="font-weight:700;color:var(--ink)">关闭</span>') + '（点阵隐含明年末降息变动 ' + cbTxt + '，开启需 ≥50bp 且声明非强鹰），' +
        (hg.s1_on ? '港股主线组参与竞争。' : '港股主线组不参与竞争，只做 A 股。');
    }
    const stTitle = $('#ss-sub-title');
    if (stTitle) stTitle.textContent = '当前主线「' + cur.theme + '」可交易 ETF 信号排行（已乘闸门比例，信号日 ' + (S.eval_date || '') + '）';

    const rk = $('#ss-rank');
    if (rk && cur.sub_rank) {
      rk.innerHTML = cur.sub_rank.map((r, i) => {
        const w = Math.max(1, Math.min(100, Math.round(r.score)));
        const bw = r.base_w > 0;
        const bdTxt = r.target_w > 0 ? r.target_w + '%' : (bw ? '0%' : '—');
        return '<div class="arow' + (bw ? ' on' : '') + '" style="grid-template-columns:215px minmax(0,1fr) 54px 44px">' +
          '<span class="nm">' + (i + 1) + '. ' + (r.label || r.group) + ' <span style="font-weight:400;color:var(--faint);font-size:11.5px">' + ((r.code || '').split('.')[0]) + '</span></span>' +
          '<span class="abar"><i class="' + (bw ? 'pos' : 'neg') + '" style="left:0;width:' + w + '%"></i></span>' +
          '<span class="sc">' + fmt(r.score, 1) + '</span>' +
          '<span class="bd">' + bdTxt + '</span></div>';
      }).join('');
    }

    const sw = $('#ss-switches');
    if (sw) {
      const rows = S.switches.slice().reverse();
      sw.innerHTML = '<table class="ind-table pool-tbl"><colgroup><col style="width:14%"><col style="width:20%"><col style="width:44%"><col style="width:22%"></colgroup>' +
        '<tr><th class="l">信号日（周五）</th><th class="l">主线（得分）</th><th class="l">目标 ETF 与仓位配置</th><th>信号后组合收益</th></tr>' +
        rows.map(r => {
          const cfg = r.picks.length ? r.picks.map(p => (p.label || p.group) + ' ' + p.weight + '% <span style="color:var(--faint);font-size:11.5px">' + ((p.code || '').split('.')[0]) + '</span>').join(' + ') : '';
          const cashPart = r.cash_weight > 0 ? (cfg ? ' + ' : '') + '短融现金 ' + r.cash_weight + '%' : '';
          return '<tr><td class="l">' + r.date + '</td><td class="l">' + r.theme + '（' + fmt(r.theme_score, 1) + '）' + (r.buffered ? ' <span style="font-size:11px;color:var(--muted)">缓冲</span>' : '') + '</td>' +
            '<td class="l">' + cfg + cashPart + '</td>' +
            '<td style="color:' + ((r.fwd_ret || 0) >= 0 ? UP : DOWN) + '">' + (r.fwd_ret == null ? '—' : fmtSigned(r.fwd_ret, 2, '%')) + '</td></tr>';
        }).join('') + '</table>' +
        '<div class="eds-foot">注：仅列出最近 16 个目标仓位发生变化的信号周；信号后组合收益为持有至下一周五（不足一周按已有交易日）的累计收益，含短融计息，未扣换手交易费用。</div>';
    }
    const cb = $('#ss-contrib');
    if (cb) {
      cb.innerHTML = '<table class="ind-table pool-tbl"><colgroup><col style="width:28%"><col style="width:18%"><col style="width:16%"><col style="width:19%"><col style="width:19%"></colgroup>' +
        '<tr><th class="l">可交易 ETF</th><th class="l">所属主线</th><th>持仓天数</th><th>持仓期自身涨幅</th><th>日度上涨概率</th></tr>' +
        S.contrib.map(r => '<tr><td class="l">' + (r.label || r.group) + '（' + r.code + '）</td><td class="l">' + r.theme + '</td><td>' + r.days + ' 天</td>' +
          '<td style="color:' + (r.ret >= 0 ? UP : DOWN) + '">' + fmtSigned(r.ret, 1, '%') + '</td><td>' + fmt(r.win, 1) + '%</td></tr>').join('') + '</table>' +
        '<div class="eds-foot">仅统计该 ETF 被策略实际持有的交易日区间自身累计涨幅（非连续持有，非加权收益贡献）。</div>';
    }
    const yr = $('#ss-yearly');
    if (yr && S.yearly) {
      const yc = v => v == null ? '<td>—</td>' : '<td style="color:' + (v >= 0 ? UP : DOWN) + '">' + fmtSigned(v, 1, '%') + '</td>';
      yr.innerHTML = '<table class="ind-table pool-tbl"><colgroup><col style="width:16%"><col style="width:28%"><col style="width:28%"><col style="width:28%"></colgroup>' +
        '<tr><th class="l">年份</th><th>本策略</th><th>沪深300</th><th>20主题等权</th></tr>' +
        S.yearly.map(r => '<tr><td class="l">' + r.year + '</td>' + yc(r.strat) + yc(r.hs300) + yc(r.equal20) + '</tr>').join('') + '</table>';
    }
    const cm = $('#ss-method');
    if (cm) {
      const wy = (S.yearly || []).slice().sort((a, b) => a.strat - b.strat)[0];
      const worstTxt = wy ? '历史表现最弱年份为 ' + wy.year + ' 年（' + fmtSigned(wy.strat, 1, '%') + '）' : '';
      cm.innerHTML =
        '<div style="margin:4px 0">· 交易与成本：周五收盘出信号，下一交易日按开盘价成交，单边万五按换手双边扣除；历史规则调整不回溯已成交仓位。</div>' +
        '<div style="margin:4px 0">· 收益口径：信号用全收益指数（不受分红除权干扰）；细分 ETF 上市前以指数收益近似（不可直接买入，业绩为近似参考），上市后用固定 ETF 复权收益；港股通 ETF 另受汇率与港股交易日影响。</div>' +
        '<div style="margin:4px 0">· 已知局限：主线集中持仓，主线判断或六维闸门误判仍会承受板块级回撤（' + worstTxt + '）；港股准入关闭时若仍持有港股主线，下一信号周直接切回 A 股第 1 名。</div>';
    }

    const ec = chart('ss-score-bar');
    if (ec && cur.theme_top5 && cur.theme_top5.length) {
      const rows = cur.theme_top5.slice(0, 5);
      ec.setOption({
        animation: false,
        grid: { left: 86, right: 46, top: 34, bottom: 22 },
        title: { text: '主线进攻得分 Top 5（信号日 ' + (S.eval_date || '') + '）', left: 0, top: 0, textStyle: { fontSize: 12.5, color: MUTED, fontWeight: 600 } },
        tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' }, valueFormatter: v => fmt(v, 1) + ' 分' },
        xAxis: { type: 'value', max: 100, axisLabel: { color: FAINT, fontSize: 10 }, splitLine: { lineStyle: { color: GRID } }, axisLine: { show: false } },
        yAxis: { type: 'category', inverse: true, data: rows.map(r => r.theme),
          axisLabel: { color: MUTED, fontSize: 12 }, axisTick: { show: false }, axisLine: { lineStyle: { color: GRID } } },
        series: [{ name: '进攻得分', type: 'bar', barWidth: 15,
          data: rows.map(r => ({ value: r.score, itemStyle: { color: r.theme === cur.theme ? '#D23B3B' : '#9FB2CC', borderRadius: 2 } })),
          label: { show: true, position: 'right', fontSize: 11, color: MUTED, formatter: p => fmt(p.value, 1) },
          emphasis: { disabled: true } }],
      });
    }

    if (S.dates) {
      const mk = (name, data, color, w) => ({
        name: name, type: 'line', data: data, showSymbol: false, smooth: true,
        lineStyle: { width: w, color: color }, itemStyle: { color: color }, emphasis: { disabled: true } });
      const CB3 = S.c_branch || {};
      const series = [mk('本策略', B.strat, NAVY, 2.3)];
      if (CB3.branch_bt && CB3.branch_bt.length === B.strat.length) {
        series.push(mk('本策略（含QDII）', CB3.branch_bt, '#7C3AED', 2.0));
      }
      series.push(mk('沪深300', B.hs300, '#2F6BFF', 1.2));
      let xdates = S.dates.slice();
      if ((P.history || []).length > 1) {
        const base = 1 + B.strat[B.strat.length - 1];
        const pts = P.history.filter(r => r && r.d);
        const paperData = new Array(xdates.length).fill(null);
        let liveIdx = -1;
        if (pts.length) {
          liveIdx = xdates.indexOf(pts[0].d);
          if (liveIdx < 0) {
            const appended = [];
            for (const r of pts) {
              let i = xdates.indexOf(r.d);
              if (i < 0) { xdates.push(r.d); i = xdates.length - 1; appended.push(i); }
              paperData[i] = +(base * r.nav - 1).toFixed(4);
            }
            liveIdx = appended[0];
          } else {
            pts.forEach(r => {
              const i = xdates.indexOf(r.d);
              if (i >= 0) paperData[i] = +(base * r.nav - 1).toFixed(4);
            });
          }
        }
        series.push({ name: '实盘', type: 'line', showSymbol: true, symbolSize: 4, data: paperData, connectNulls: true,
          lineStyle: { width: 3.2, color: '#D23B3B' }, itemStyle: { color: '#D23B3B' }, emphasis: { disabled: true },
          markLine: liveIdx >= 0 ? { silent: true, symbol: 'none', label: { show: true, formatter: '实盘起点', position: 'insideEndTop', rotate: 0, align: 'right', distance: 6, color: '#D23B3B', fontSize: 10 },
            lineStyle: { color: '#D23B3B', type: 'dashed', width: 1 }, data: [{ xAxis: liveIdx }] } : undefined });
      }
      mountPerfPair('ss-nav', 'ss-dd', {
        animation: false,
        grid: { left: 44, right: 12, top: 36, bottom: 24 },
        legend: { top: 0, left: 0, itemWidth: 14, itemHeight: 3, itemGap: 22, textStyle: { color: MUTED, fontSize: 12 } },
        tooltip: { trigger: 'axis', valueFormatter: v => (v == null || isNaN(v)) ? '—' : fmtSigned(v * 100, 1, '%') },
        xAxis: { type: 'category', data: xdates, axisLabel: { show: false }, axisTick: { show: false }, axisLine: { lineStyle: { color: GRID } } },
        yAxis: { type: 'value', scale: true, min: (v) => Math.min(-0.2, Math.floor(v.min * 10) / 10), axisLabel: { color: FAINT, fontSize: 10, formatter: v => (v * 100).toFixed(0) + '%' }, splitLine: { lineStyle: { color: GRID } }, axisLine: { show: false } },
        series: series,
      }, '本策略回撤', B.strat, S.dates, '交易日', CB3.branch_bt);

      const exC = chart('ss-ex');
      if (exC && B.hs300 && B.hs300.length === B.strat.length) {
        const exS = B.strat.map((v, i) => +(((1 + v) / (1 + B.hs300[i])) - 1).toFixed(4));
        const exSeries = [mk('超额收益(本策略)', exS, '#C77D2E', 1.6)];
        if (CB3.branch_ex && CB3.branch_ex.length === B.strat.length) {
          exSeries.push(mk('超额收益(本策略·含QDII)', CB3.branch_ex, '#7C3AED', 1.6));
        }
        exC.setOption({
          animation: false,
          grid: { left: 44, right: 12, top: 28, bottom: 22 },
          title: { text: '相对沪深300超额收益（累计）', left: 0, top: 0, textStyle: { fontSize: 12, color: MUTED, fontWeight: 500 } },
          legend: { top: 0, left: 190, itemWidth: 14, itemHeight: 3, itemGap: 20, textStyle: { color: MUTED, fontSize: 11.5 } },
          tooltip: { trigger: 'axis', valueFormatter: v => (v == null || isNaN(v)) ? '—' : fmtSigned(v * 100, 1, '%') },
          xAxis: { type: 'category', data: xdates, axisLabel: { show: false }, axisTick: { show: false }, axisLine: { lineStyle: { color: GRID } } },
          yAxis: { type: 'value', scale: true, splitNumber: 3, axisLabel: { color: FAINT, fontSize: 10, formatter: v => (v * 100).toFixed(0) + '%' }, splitLine: { lineStyle: { color: GRID } }, axisLine: { show: false } },
          series: exSeries,
        }, true);
      }
    }
    const cs = $('#ss-stats');
    if (cs) {
      const bf = (S.c_branch || {}).base_full || st;
      const hsFull = (S.c_branch || {}).hs_full || null;
      const m21 = (S.c_branch || {}).m2021 || {};
      const c21 = m21.c;
      const row = (name, range, m, highlight) => '<tr' + (highlight ? ' style="background:#F7F4FD"' : '') + '><td class="l"' + (highlight ? ' style="font-weight:700;color:#7C3AED"' : '') + '>' + name + '</td><td>' + range + '</td>' +
        '<td style="color:' + (m.cagr >= 0 ? UP : DOWN) + '">' + fmtSigned(m.cagr, 1, '%') + '</td>' +
        '<td style="color:' + ((m.ex_ann || 0) >= 0 ? UP : (m.ex_ann == null ? 'inherit' : DOWN)) + '">' + (m.ex_ann == null ? '—' : fmtSigned(m.ex_ann, 1, '%')) + '</td>' +
        '<td style="color:' + DOWN + '">' + fmtSigned(m.mdd, 1, '%') + '</td><td>' + m.max_uw + ' 交易日</td><td>' + fmt(m.calmar, 2) + '</td></tr>';
      cs.innerHTML = '<table class="ind-table stats-tbl"><tr><th class="l">策略</th><th>区间</th><th>年化收益</th><th>年化超额</th><th>最大回撤</th><th>最长水下</th><th>卡玛</th></tr>' +
        row('本策略', '2017起', bf, false) +
        (hsFull ? row('沪深300', '2017起', Object.assign({ ex_ann: null }, hsFull), false) : '') +
        (c21 ? row('本策略（含QDII）', '2021起', c21, true) : '') + '</table>';
    }
    const nt = $('#ss-note');
    if (nt) nt.textContent = '回测区间 ' + S.start + ' ~ ' + S.end;
  }

  function renderCatalystPool() {
    const C = W.catalyst_pool;
    const leftBox = $('#ss-pool-left'), rightBox = $('#ss-pool-right');
    if (!C || !leftBox || !rightBox) return;
    const meta = $('#ss-pool-meta');
    if (meta) meta.textContent = '近 7 日事件催化净热度 · 与上方五维评分口径独立，不构成买卖信号';

    const catFmt = v => '<span style="color:' + (v > 0 ? UP : v < 0 ? DOWN : MUTED) + ';font-weight:' + (Math.abs(v) >= 1 ? 600 : 400) + '">' +
      (v > 0 ? '+' : '') + fmt(v, 1) + '</span>';
    const posNeg = r => {
      const pos = (r.pos_7d != null) ? r.pos_7d : (r.top_events || []).filter(e => e.direction > 0).length;
      const neg = (r.neg_7d != null) ? r.neg_7d : (r.top_events || []).filter(e => e.direction < 0).length;
      return '<span style="color:' + (pos > 0 ? UP : MUTED) + '">' + pos + '</span> / <span style="color:' + (neg > 0 ? DOWN : MUTED) + '">' + neg + '</span>';
    };
    const usedTitles = new Set();
    const pickEv = r => {
      const evs = r.top_events || [];
      return evs.find(ev => !usedTitles.has(ev.title)) || evs[0] || null;
    };
    const evCell = r => {
      const ev = pickEv(r);
      if (!ev) return '<td class="l" style="color:var(--faint)">—</td>';
      usedTitles.add(ev.title);
      const dc = ev.direction > 0 ? UP : ev.direction < 0 ? DOWN : MUTED;
      const arrow = ev.direction > 0 ? '▲' : ev.direction < 0 ? '▼' : '·';
      const txt = '<span style="color:var(--faint);font-size:11px;margin-right:5px">' + ev.date + '</span><span style="color:' + dc + ';font-size:11px;margin-right:4px">' + arrow + '</span>' + ev.title;
      const inner = (ev.url && String(ev.url).indexOf('http') === 0)
        ? '<a href="' + ev.url + '" target="_blank" rel="noopener" style="color:inherit;text-decoration:none;border-bottom:1px dotted var(--faint)">' + txt + '</a>'
        : txt;
      return '<td class="l"><div style="display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden;white-space:normal;line-height:1.45;color:var(--ink-2);font-weight:400" title="' + ev.title.replace(/"/g, '&quot;') + '">' + inner + '</div></td>';
    };
    const colgroup = '<colgroup><col style="width:22%"><col style="width:16%"><col style="width:17%"><col style="width:45%"></colgroup>';
    const tblHead = '<tr><th class="l">主题（排名）</th><th>7日催化</th><th style="text-align:center">利好/利空</th><th class="l">代表催化事件</th></tr>';
    const buildRows = list => list.map(r =>
      '<tr><td class="l" style="font-weight:600;color:var(--ink);white-space:nowrap">' + r.theme + '<span style="font-weight:400;color:var(--faint);font-size:11px;margin-left:6px">#' + r.rank + '</span></td>' +
      '<td>' + catFmt(r.cat_heat_7d) + '</td>' +
      '<td style="text-align:center;font-variant-numeric:tabular-nums;white-space:nowrap">' + posNeg(r) + '</td>' +
      evCell(r) + '</tr>').join('');

    const leftList = (C.outside_watch || []).filter(x => x.cat_heat_7d > 0).slice().sort((x, y) => y.cat_heat_7d - x.cat_heat_7d).slice(0, 5);
    const rightList = (C.pool || []).slice(0, 5);
    leftBox.innerHTML = '<table class="ind-table pool-tbl cat-tbl">' + colgroup + tblHead +
      (leftList.length ? buildRows(leftList) : '<tr><td colspan="4" class="l" style="color:var(--faint)">近 7 日暂无池外正向催化热点</td></tr>') + '</table>' +
      '<div class="eds-foot" style="margin-top:6px">利好事件密集、但动量还未进入前 5 的方向，观察「消息先行于价格」。</div>';
    rightBox.innerHTML = '<table class="ind-table pool-tbl cat-tbl">' + colgroup + tblHead +
      buildRows(rightList) + '</table>' +
      '<div class="eds-foot" style="margin-top:6px">动量前 5 主线近 7 日获得的事件催化支撑强度（正数红 = 利好占优，负数绿 = 利空压制）。</div>';

    const nt = $('#ss-pool-note');
    if (nt) nt.textContent = '口径：7 日催化净热度 = 近 7 日事件方向（利好/利空）× 强度（1~3 星）按 7 日半衰期累计（周中事件权重更高）；利好/利空列为近 7 日两类事件条数。仅作事件热度参考，不驱动任何策略买卖。';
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
      if (pos.length) act.textContent = '持仓中：' + pos.map(p => p.code).join(' + ');
      else if (pend.length) act.textContent = '明日收盘买：' + pend.map(p => p.strat).join(' + ');
      else act.textContent = '空仓等待信号';
    }
    const wb = $('#opt-wbar');
    if (wb) {
      const posPct = pos.length ? Math.min(100, pos.reduce((a, p) => a + (p.cost || 0), 0) / (O.eq0 || 500000) * 100) : (pend.length ? 10 : 0);
      wb.innerHTML = '<div class="wbar-track">' +
        '<div class="wbar-seg" style="width:' + posPct.toFixed(1) + '%;background:#0A1830"></div>' +
        '<div class="wbar-seg" style="width:' + Math.max(0, 100 - posPct).toFixed(1) + '%;background:#D9E0EA"><span>平时资金（现金/国债等待）</span></div>' +
        '</div><div class="eds-foot" style="margin-top:6px">主腿预算 5 万/注 + 彩票腿预算 1 万/注 · 独立小注 · 固定预算不滚复利</div>';
    }
    const sg = $('#opt-signal');
    if (sg) {
      const fmtTag = ok => ok ? '<span style="color:' + UP + '">已触发</span>' : '<span style="color:' + MUTED + '">未触发</span>';
      sg.innerHTML = '<span class="kvl">当前信号</span><span class="kvv">主腿 ' + fmtTag(mo.w_fire || mo.crash_fire) + ' · 彩票 ' + fmtTag(mo.lot_fire) + '</span>';
      sg.title = '10日涨跌 ' + fmtSigned(mo.r10, 2, '%') + '，跌停 ' + (mo.ld_n == null ? '—' : mo.ld_n) + ' 家（数据 ' + (mo.ld_date || '—') + '）';
    }
    const ohp = $('#opt-hero-pos');
    if (ohp) ohp.innerHTML = '<b>' + pos.length + '</b> 笔' + (pend.length ? ' · 待买 ' + pend.length + ' 笔' : '');
    const ol = $('#opt-live-line');
    if (ol) ol.textContent = '扫描日 ' + (O.asof || '') + ' · 回测自 ' + (O.start || '') + '（MO 上市）起';
    const od = $('#opt-hdd');
    if (od) {
      const cur = (O.curves && O.curves.combo) || [];
      let peak = -Infinity;
      cur.forEach(v => { if (v == null) return; const nav = 1 + v; if (nav > peak) peak = nav; });
      const last = cur[cur.length - 1];
      const curDd = (last != null && peak > 0) ? ((1 + last) / peak - 1) * 100 : null;
      od.hidden = false;
      od.innerHTML = '<span class="kvl">当前回撤</span><span class="kvv">距高点 ' + (curDd == null ? '—' : fmtSigned(curDd, 1, '%')) + '</span>';
    }

    const mg = $('#opt-metrics');
    if (mg) {
      const cell = (k, v, color) => '<div><div class="mk">' + k + '</div><div class="mv"' + (color ? ' style="color:' + color + '"' : '') + '>' + v + '</div></div>';
      mg.innerHTML = '<div class="mrow">' +
        cell('累计收益', fmtSigned(st.total_ret, 1, '%'), st.total_ret >= 0 ? UP : DOWN) +
        cell('年化收益', fmtSigned(st.cagr, 1, '%'), st.cagr >= 0 ? UP : DOWN) +
        cell('年均出手', fmt(st.n_trades / Math.max(0.1, (new Date(O.asof) - new Date(O.start)) / 864e5 / 365.25), 1) + ' 次') +
        cell('最大回撤', fmtSigned(st.mdd, 1, '%'), DOWN) +
        cell('胜率', fmt(st.win_rate, 0) + '%') +
        cell('最大单笔倍数', fmt(st.max_mult, 2) + 'x') +
        cell('赔率 PF', fmt(st.pf, 2)) +
        cell('去最大1笔净赚', fmtSigned(st.ex1_pnl / 10000, 1, ' 万'), st.ex1_pnl >= 0 ? UP : DOWN) + '</div>';
    }

    const P = O.paper || {};
    const retP = ((P.nav || 1) - 1) * 100;
    const stateTxt = pos.length ? '当前持有：' + pos.map(p => p.code + ' ' + p.lots + '手').join(' + ')
      : (pend.length ? '' : '当前空仓');
    const strip = $('#opt-pp-strip');
    if (strip) strip.innerHTML = '<div style="display:flex;flex-wrap:wrap;gap:8px 24px;align-items:baseline">' +
      '<span style="font-size:16px;font-weight:700;color:var(--ink)">实盘</span>' +
      '<span style="font-size:16px;font-weight:700;color:var(--ink)">净值 ' + fmt(P.nav || 1, 4) +
      '（<span style="color:' + (retP >= 0 ? UP : DOWN) + '">' + (retP >= 0 ? '+' : '') + retP.toFixed(2) + '%</span>）</span>' +
      '<span class="eds-foot" style="margin:0">' + stateTxt + '</span>' +
      (pend.length ? pend.map(p => '<span style="font-size:12.5px;background:#FFF7E8;color:#8A5A00;border-radius:6px;padding:3px 10px">待执行：' + p.exec_note + ' → ' + p.code + ' 约 ' + p.lots + ' 手（预算 ' + fmt(p.budget, 0) + ' 元）</span>').join('') : '') + '</div>';

    const np = $('#opt-npos'); if (np) np.textContent = pos.length + ' 笔';
    const trEl = $('#opt-pp-trades');
    if (trEl) {
      const list = pos.length ? pos.map(p => ({ strat: p.strat, open: p.open_str, code: p.code, K: p.K, lots: p.lots,
        entry: p.entry_px, exit: p.last_px, cost: p.cost, pnl: p.float_pnl, mult: p.last_px / p.entry_px, reason: '持仓中' }))
        : (pend.length ? pend.map(p => ({ strat: p.strat, open: '待买入', code: p.code, K: p.K, lots: p.lots,
          entry: p.px, exit: null, cost: p.budget, pnl: null, mult: null, reason: '待执行' })) : (O.trades || []).slice(0, 7));
      trEl.innerHTML = '<table class="ind-table"><tr><th class="l">信号通道</th><th class="l">开仓日</th><th class="l">合约</th><th>手数</th><th>买入价</th><th>最新/卖出价</th><th>权利金</th><th>盈亏</th><th>倍数</th><th class="l">状态</th></tr>' +
        list.map(r => '<tr><td class="l">' + r.strat + '</td><td class="l">' + r.open + '</td><td class="l">' + r.code + '</td><td>' + r.lots +
          '</td><td>' + fmt(r.entry, 1) + '</td><td>' + (r.exit == null ? '—' : fmt(r.exit, 1)) + '</td><td>' + fmt(r.cost, 0) +
          '</td><td style="color:' + (r.pnl == null ? MUTED : (r.pnl >= 0 ? UP : DOWN)) + '">' + (r.pnl == null ? '—' : fmtSigned(r.pnl, 0, ' 元')) +
          '</td><td>' + (r.mult == null ? '—' : fmt(r.mult, 2) + 'x') + '</td><td class="l">' + r.reason + '</td></tr>').join('') + '</table>';
    }
    const pn = $('#opt-pp-note');
    if (pn) pn.textContent = pos.length || pend.length ? '信号次日收盘直接买入；实盘账本自 ' + (P.inception || P.start || O.asof) + ' 起独立记账。' : '当前无持仓与待执行信号，展示全部历史已平仓交易（共 ' + (O.trades || []).length + ' 笔）。';

    const cs = $('#opt-stats');
    if (cs && O.stats.main && O.stats.lottery) {
      const row = (name, x, bold, color) => {
        const exP = x.ex1_pnl || 0;
        return '<tr' + (bold ? ' style="font-weight:700;background:#F8FAFD"' : '') + '>' +
          '<td class="l">' + (color ? '<span style="color:' + color + '">■</span> ' : '') + name + '</td>' +
          '<td style="color:' + (x.total_ret >= 0 ? UP : DOWN) + '">' + fmtSigned(x.total_ret, 1, '%') + '</td>' +
          '<td style="color:' + (x.pnl >= 0 ? UP : DOWN) + '">' + fmtSigned(x.pnl / 10000, 2, ' 万') + '</td>' +
          '<td style="color:' + (exP >= 0 ? UP : DOWN) + '">' + fmtSigned(exP / 10000, 1, ' 万') + '</td>' +
          '<td>' + fmt(x.max_mult, 1) + 'x</td><td style="color:' + DOWN + '">' + fmtSigned(x.mdd, 1, '%') + '</td>' +
          '<td>' + x.n_trades + ' / ' + fmt(x.win_rate, 0) + '%</td></tr>';
      };
      cs.innerHTML = '<table class="ind-table stats-tbl"><tr><th class="l">策略 / 子腿</th><th>累计收益</th><th>净盈亏</th><th>去最大1笔净赚</th><th>最大倍数</th><th>最大回撤</th><th>笔数/胜率</th></tr>' +
        row('本策略（双腿合并）', O.stats.combo, true, null) +
        row('主腿 · 事件/连跌抄底（5万/注）', O.stats.main, false, '#0A1830') +
        row('副腿 · 地量彩票埋伏（1万/注）', O.stats.lottery, false, '#7C3AED') + '</table>';
    }
    const nt = $('#opt-note');
    if (nt) nt.textContent = '动态减仓回合口径：一笔交易分批减仓不重复计笔数，「最大倍数/收益」按该回合总卖出回款 ÷ 初始买入权利金计算；已扣单边 2.5% 滑点与手续费。';
    const cm = $('#opt-method');
    if (cm) {
      const minNav = Math.min.apply(null, (O.curves.combo || [1]).map(v => 1 + v));
      cm.innerHTML =
        '<div style="margin:4px 0">· ' + (O.method || '') + '</div>' +
        '<div style="margin:4px 0">· 回撤与本金说明：最大回撤为日频模型净值峰值回撤（' + fmtSigned(st.mdd, 1, '%') + '），包含持仓期权利金冲高后的回吐与部分弱势回合亏损；回测期内账户净值最低点为初始本金的 ' + fmt(minNav * 100, 1) + '%。</div>' +
        '<div style="margin:4px 0">· 样本局限：MO 2022-07 才上市，合并仅 ' + st.n_trades + ' 笔、彩票腿仅 ' + (O.stats.lottery ? O.stats.lottery.n_trades : '—') + ' 笔样本；彩票腿为低胜率博尾部赔率结构，未来可能连续多注小亏，不可将样本内 25 倍单笔外推。仅适用于中证1000 MO，不适用于 50ETF。</div>';
    }
    const odl = $('#opt-doc-live');
    if (odl) {
      odl.innerHTML = '<b>当前参数状态</b>扫描日 ' + (O.asof || '') +
        '<br>主腿：10日 ' + fmtSigned(mo.r10, 2, '%') + '（阈≤−12%），跌停 ' + (mo.ld_n == null ? '—' : mo.ld_n) + ' 家（阈≥500，数据 ' + (mo.ld_date || '—') + '） → ' + (mo.w_fire || mo.crash_fire ? '信号触发' : '未触发') +
        '<br>彩票腿：250日分位 ' + fmt(mo.pct250, 1) + '%（阈≤5%），20日 ' + fmtSigned(mo.r20, 2, '%') + '（阈≤−5%），量比 ' + (mo.vol_ratio != null ? mo.vol_ratio.toFixed(3) : '—') + '（阈≤0.78） → ' + (mo.lot_fire ? '已触发（次日收盘买）' : '未触发');
    }

    const pc = chart('opt-pnl-dist');
    if (pc) {
      const ts = (O.trades || []).slice().reverse();
      pc.setOption({
        animation: false,
        title: { text: '各笔交易盈亏分布', left: 6, top: 4, textStyle: { fontSize: 12.5, fontWeight: 500, color: MUTED } },
        grid: { left: 60, right: 20, top: 40, bottom: 34 },
        tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' },
          formatter: ps => { const r = ts[ps[0].dataIndex]; return r.open + ' ' + r.code + '<br>盈亏：' + fmtSigned(r.pnl, 0, ' 元') + '（' + fmt(r.mult, 2) + 'x）'; } },
        xAxis: { type: 'category', data: ts.map(r => r.open.slice(5)), axisLabel: { color: FAINT, fontSize: 10, interval: 0, rotate: ts.length > 8 ? 30 : 0 },
          axisTick: { show: false }, axisLine: { lineStyle: { color: GRID } } },
        yAxis: { type: 'value', name: '元', nameTextStyle: { color: FAINT, fontSize: 10 },
          axisLabel: { color: FAINT, fontSize: 10, formatter: v => (v / 10000).toFixed(0) + '万' },
          splitLine: { lineStyle: { color: GRID } }, axisLine: { show: false } },
        series: [{ name: '单笔盈亏', type: 'bar', barWidth: '50%',
          data: ts.map(r => ({ value: r.pnl, itemStyle: { color: r.pnl >= 0 ? UP : DOWN, borderRadius: 1 } })), emphasis: { disabled: true } }],
      });
    }

    const monEl = $('#opt-monitor');
    if (monEl) {
      const badge = ok => ok ? '<span style="color:' + UP + ';font-weight:700">已触发</span>' : '<span style="color:' + MUTED + '">未触发</span>';
      const mMainOk = mo.w_fire || mo.crash_fire;
      const mainSt = (mMainOk ? badge(true) : badge(false)) + (mMainOk ? '（信号触发）' : '（连跌再跌 ' + fmt(Math.max(0, (1 - 0.88 / (1 + mo.r10 / 100)) * 100), 2) + '%）');
      const lotSt = mo.amt_lag ? '<span style="color:' + MUTED + '">数据待更新</span>' : badge(mo.lot_fire);
      monEl.innerHTML = '<table class="ind-table" style="width:100%;min-width:520px"><tr><th class="l">策略腿</th><th class="l">当前读数（对比触发阈值）</th><th class="l" style="width:190px">信号状态</th></tr>' +
        '<tr><td class="l" style="font-weight:600">主腿 · 事件/连跌</td><td class="l">10日 <b>' + fmtSigned(mo.r10, 2, '%') + '</b>（≤−12%） · 跌停 <b>' + (mo.ld_n == null ? '—' : mo.ld_n) + '</b> 家（≥500） · 中证2000 ' + fmtSigned(mo.r2000_1, 2, '%') + '</td><td class="l">' + mainSt + '</td></tr>' +
        '<tr><td class="l" style="font-weight:600">副腿 · 地量彩票</td><td class="l">分位 <b>' + fmt(mo.pct250, 1) + '%</b>（≤5%） · 20日 <b>' + fmtSigned(mo.r20, 2, '%') + '</b>（≤−5%） · 量比 <b>' + (mo.vol_ratio != null ? mo.vol_ratio.toFixed(3) : '—') + '</b>（≤0.78）</td><td class="l">' + lotSt + '</td></tr></table>' +
        '<div class="eds-foot">收盘确认信号，次日收盘直接买入（不等确认）。当前待执行：' + (pend.length ? pend.map(p => p.exec_note + ' → ' + p.strat + ' 参考 ' + p.code + ' ' + p.lots + ' 手（预算 ' + fmt(p.budget, 0) + ' 元）').join('；') : '无') + '</div>';
    }

    const cmEl = $('#opt-contracts');
    if (cmEl && O.contract_matrix) {
      const cm = O.contract_matrix;
      const rows = cm.filter(r => r.target === '中证1000');
      const h = rows[0];
      cmEl.innerHTML = h ? ('<div class="eds-sub" style="margin-top:0">中证1000（MO）· 现价 ' + fmt(h.spot, 1) + ' · 参考隐波 ' + fmt(h.iv, 1) + '% · 数据 ' + h.asof + '</div>' +
          '<table class="ind-table" style="width:100%;font-size:12.5px"><tr>' +
          '<th class="l">期限</th><th class="l">合约代码</th><th>到期日(剩余)</th><th>行权价(虚值)</th><th>结算价</th><th>单手权利金</th>' +
          '<th>杠杆</th><th>Delta</th><th>5万可买</th><th class="l">与策略关系</th></tr>' +
          rows.map(r => {
            const hot = r.fit.indexOf('主选') >= 0;
            return '<tr' + (hot ? ' style="background:#F6F9FF"' : '') + '>' +
              '<td class="l">' + r.bucket + '</td><td class="l" style="font-weight:600">' + r.code + '</td>' +
              '<td>' + r.mat.slice(5) + ' (' + r.dte + '天)</td><td>' + fmt(r.K, 0) + ' (' + fmtSigned(r.otm, 1, '%') + ')</td>' +
              '<td>' + fmt(r.px, 1) + '</td><td>' + fmt(r.cost1, 0) + ' 元</td><td>' + fmt(r.lev, 1) + 'x</td>' +
              '<td>' + fmt(r.delta, 2) + '</td><td>' + (r.lots_50k > 0 ? r.lots_50k + ' 手' : '—') + '</td>' +
              '<td class="l" style="color:' + (hot ? '#1647C7' : MUTED) + ';font-weight:' + (hot ? '600' : '400') + '">' + r.fit + '</td></tr>';
          }).join('') + '</table>') : '';
    }

    const yr = $('#opt-yearly');
    if (yr) {
      yr.innerHTML = '<table class="ind-table" style="width:100%"><tr><th class="l">年份</th><th>策略收益</th><th>净盈亏（元）</th><th>交易笔数</th></tr>' +
        (O.yearly || []).map(r => '<tr><td class="l">' + r.year + '</td><td style="color:' + (r.ret >= 0 ? UP : DOWN) + '">' + fmtSigned(r.ret, 1, '%') +
          '</td><td>' + fmtSigned(r.pnl, 0) + '</td><td>' + (r.n_trades || 0) + '</td></tr>').join('') + '</table>';
    }
    const trd = $('#opt-trades');
    if (trd) {
      trd.innerHTML = '<table class="ind-table" style="width:100%;font-size:12.5px;min-width:760px"><tr><th class="l">信号通道</th><th class="l">信号日</th><th class="l">开仓日</th><th class="l">清仓日</th><th class="l">合约</th><th>开仓手数</th><th>初始权利金</th><th>净盈亏</th><th>综合倍数</th><th class="l">减仓/清仓过程</th></tr>' +
        (O.trades || []).map(r => '<tr><td class="l">' + r.strat + '</td><td class="l">' + (r.sig_date || '—') + '</td><td class="l">' + r.open + '</td><td class="l">' + r.close + '</td><td class="l">' + r.code +
          '</td><td>' + r.lots + '</td><td>' + fmt(r.cost, 0) +
          '</td><td style="color:' + (r.pnl >= 0 ? UP : DOWN) + '">' + fmtSigned(r.pnl, 0) + '</td><td>' + fmt(r.mult, 2) + 'x</td><td class="l">' + r.reason + '</td></tr>').join('') + '</table>';
    }

    const c = chart('opt-nav');
    if (c && O.dates) {
      const mk = (name, data, color, w) => ({
        name: name, type: 'line', data: data, showSymbol: false, smooth: false,
        lineStyle: { width: w, color: color }, itemStyle: { color: color }, emphasis: { disabled: true } });
      const comboLine = mk('本策略', O.curves.combo, NAVY, 2.5);
      comboLine.endLabel = { show: true, formatter: p => fmtSigned(p.value * 100, 0, '%'), color: NAVY, fontSize: 11, fontWeight: 700, distance: 6 };
      const series = [comboLine];
      if (O.curves.mo) series.push(mk('主腿（单独）', O.curves.mo, '#5B6979', 1.4));
      if (O.curves.lottery) series.push(mk('地量彩票腿（单独）', O.curves.lottery, '#7C3AED', 1.4));
      if (O.curves.bench) series.push(mk('中证1000指数', O.curves.bench, '#C3CAD4', 1.1));
      mountPerfPair('opt-nav', 'opt-dd', {
        animation: false,
        grid: { left: 48, right: 58, top: 40, bottom: 24 },
        legend: { type: 'scroll', top: 0, left: 0, itemWidth: 14, itemHeight: 3, itemGap: 14, textStyle: { color: MUTED, fontSize: 11.5 },
          selected: { '主腿（单独）': false, '地量彩票腿（单独）': false } },
        tooltip: { trigger: 'axis', valueFormatter: v => fmtSigned(v * 100, 1, '%') },
        xAxis: { type: 'category', data: O.dates, axisLabel: { show: false }, axisTick: { show: false }, axisLine: { lineStyle: { color: GRID } } },
        yAxis: { type: 'value', scale: true, axisLabel: { color: FAINT, fontSize: 10, formatter: v => (v * 100).toFixed(0) + '%' },
          splitLine: { lineStyle: { color: GRID } }, axisLine: { show: false } },
        series: series,
      }, '策略回撤', O.curves.combo, O.dates, '交易日');
    }

    function drawOptIdxChart(IS) {
      const ic = chart('opt-idx-chart');
      if (!ic || !IS) return;
      const zones = [];
      let zStart = null;
      (IS.low_zone || []).forEach((v, i) => {
        if (v && zStart === null) zStart = IS.dates[i];
        if ((!v || i === IS.low_zone.length - 1) && zStart !== null) {
          zones.push([{ xAxis: zStart }, { xAxis: IS.dates[i] }]);
          zStart = null;
        }
      });
      const mkPt = r => ({ value: [r.d, r.px], m: r });
      const buys = (IS.markers || []).filter(r => r.side === 'buy').map(mkPt);
      const sells = (IS.markers || []).filter(r => r.side === 'sell').map(mkPt);
      const scat = [
        { name: '买入开仓', type: 'scatter', symbol: 'triangle', symbolSize: 12, symbolOffset: [0, -12], z: 3, data: buys, itemStyle: { color: UP, borderColor: '#fff', borderWidth: 1 } },
        { name: '平仓卖出', type: 'scatter', symbol: 'circle', symbolSize: 8, symbolOffset: [0, 10], z: 2, data: sells, itemStyle: { color: p => { const rr = p.data && p.data.m; return (rr && rr.pnl < 0) ? DOWN : UP; }, borderColor: '#fff', borderWidth: 1.2 } },
      ];
      ic.setOption({
        animation: false,
        grid: { left: 56, right: 16, top: 36, bottom: 28 },
        legend: { top: 0, left: 0, itemWidth: 10, itemHeight: 8, textStyle: { color: MUTED, fontSize: 11 } },
        tooltip: {
          trigger: 'item', backgroundColor: '#fff', borderColor: '#E5EBF3', borderWidth: 1,
          padding: [10, 14], textStyle: { color: INK, fontSize: 12 }, extraCssText: 'max-width:340px;white-space:normal;',
          formatter: p => {
            const rec = p.data && p.data.m;
            if (!rec) return '<b>' + p.value[0] + '</b> 收盘 ' + fmt(p.value[1], 2);
            const sideTxt = rec.side === 'buy' ? '买入开仓' : '平仓卖出';
            const dt = rec.side === 'buy' ? ('平仓日 ' + rec.close_d) : ('开仓日 ' + rec.open_d);
            return '<b>' + rec.strat + ' · ' + sideTxt + '</b><br><span style="color:' + MUTED + '">' + rec.d + ' · ' + dt + '</span>' +
              '<br>合约：<b>' + rec.code + '</b> × ' + rec.lots + ' 手' +
              '<br>标的点位 ' + fmt(rec.px, 2) + ' · 权利金 ' + fmt(rec.cost, 0) + ' 元' +
              '<br>单笔盈亏：<b style="color:' + (rec.pnl >= 0 ? UP : DOWN) + '">' + fmtSigned(rec.pnl, 0, ' 元') + '</b>（' + fmt(rec.mult, 2) + 'x）';
          }        },
        xAxis: { type: 'time', axisLabel: { color: FAINT, fontSize: 10 }, axisLine: { lineStyle: { color: GRID } }, splitLine: { show: false } },
        yAxis: { type: 'value', scale: true, axisLabel: { color: FAINT, fontSize: 10 },
          splitLine: { lineStyle: { color: GRID } }, axisLine: { show: false } },
        dataZoom: [{ type: 'inside' }],
        series: [
          { name: IS.name, type: 'line', data: IS.dates.map((d, i) => [d, IS.close[i]]), showSymbol: false, z: 1,
            lineStyle: { width: 1.4, color: 'rgba(10,24,48,.6)' }, itemStyle: { color: 'rgba(10,24,48,.6)' },
            markArea: { silent: true, itemStyle: { color: 'rgba(47,107,255,0.08)' }, label: { show: false }, data: zones } },
        ].concat(scat),
      });
    }
    const inote = $('#opt-idx-note');
    if (inote) inote.textContent = '淡蓝底为当日触发抄底信号的交易日（次日收盘买入）；三角为买入开仓（悬停看合约与盈亏），圆点为平仓（红赚绿亏）。滚轮可缩放区间。';
    drawOptIdxChart(O.idx_series);
  }


  /* ---------------- 实盘（信息条 + 成交记录） ---------------- */
  function renderPaper() {
    const P = W.paper;
    const strip = $('#pp-strip');
    if (!strip) return;
    if (!P) { strip.innerHTML = ''; return; }
    const nv = P.nav || 1;
    const ret = (nv - 1) * 100;
    let h = '<div style="display:flex;flex-wrap:wrap;gap:8px 26px;align-items:baseline">' +
      '<span style="font-size:16px;font-weight:700;color:var(--ink)">实盘</span>' +
      '<span style="font-size:16px;font-weight:700;color:var(--ink)">净值 ' + fmt(nv, 4) +
      '（<span style="color:' + (ret >= 0 ? UP : DOWN) + '">' + (ret >= 0 ? '+' : '') + ret.toFixed(2) + '%</span>）</span>' +
      '';
    const pTot = nv * (P.init_cap || 1000000);
    const pCash = pTot > 0 ? (P.cash || 0) / pTot * 100 : 0;
    const pPos = (P.positions || []).map(x => x.name + ' ' + fmt(x.w, 1) + '%').join(' + ') +
      (pCash > 0.5 ? ((P.positions || []).length ? ' + ' : '') + '现金 ' + fmt(pCash, 1) + '%' : '');
    h += '<span style="font-size:13px;color:var(--muted)">当前持有：' + (pPos || '空仓') + '</span>';
    if (P.pending) {
      h += '<span style="font-size:12.5px;background:#FFF7E8;color:#8A5A00;border-radius:6px;padding:3px 10px">待执行：' +
        P.pending.exec_date + ' 开盘 → ' + String(P.pending.note || '').replace(/^调仓至\s*/, '') + '</span>';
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
    if (nt) nt.textContent = String(P.method || '').replace(/实盘/g, '实盘');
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
    const sigP = A.signal || null;
    const picks = sigP ? sigP.picks : A.ranking.filter(r => r.pick).map(r => r.name);
    const f300 = sigP ? sigP.f_score : (item && item.scores.fast != null ? item.scores.fast : 0);
    const gm = f300 >= 0 ? 1 : (f300 >= -0.4 ? 0.5 : 0);
    const ALTS = ['黄金ETF', '国债ETF', '纳指ETF', '白银'];
    const COLORS = { '红利低波': '#3D7A6A', '创成长': '#D23B3B', '创业板指': '#7A5AF8', '中证1000': '#E8A33D',
                     '黄金ETF': '#B08D57', '国债ETF': '#5B8C7A', '纳指ETF': '#0E7C86', '白银': '#8A97A8', '短融ETF': '#9AA5B1' };
    const altPicks = picks.filter(n => ALTS.indexOf(n) >= 0);
    const eqPicks = picks.filter(n => ALTS.indexOf(n) < 0);
    // 策略页 C 位 = 前 2 名各 50% 基准；A股风格按三级缓冲闸门 ×1 / ×0.5 / ×0，余仓转短融
    const CASH_C = '#9AA5B1';
    const wmap = {};
    picks.forEach(n => {
      const isEq = ALTS.indexOf(n) < 0;
      const w = 50 * (isEq ? gm : 1);
      wmap[n] = (wmap[n] || 0) + w;
    });
    const wsum = Object.keys(wmap).reduce((a, k) => a + wmap[k], 0);
    if (100 - wsum > 0.01) wmap['短融ETF'] = (wmap['短融ETF'] || 0) + (100 - wsum);
    const wcomp = Object.keys(wmap).filter(k => wmap[k] > 0).map(k => ({ n: k, w: Math.round(wmap[k] * 10) / 10 }));
    const ava = $('#av-act');
    if (ava) {
      let txt = '—', cls = 'flat';
      if (item && item.scores.fast != null) {
        if (picks.length) {
          const shortN = n => n.replace('ETF', '');
          txt = '持有：' + wcomp.map(c => shortN(c.n)).join('+');
          cls = 'flat';
        } else { txt = '空仓'; }
      }
      ava.textContent = txt;
      ava.className = 'eds-verdict ' + cls;
      const as = $('#av-assets');
      if (as) as.textContent = wcomp.length
        ? wcomp.map(c => c.n + ' ' + c.w + '%').join('   ·   ')
        : '全部短融';
    }
    if ($('#alloc-rank')) {
      const valid = A.ranking.filter(r => r.score != null);
      const max = Math.max.apply(null, valid.map(r => Math.abs(r.score))) || 1;
      $('#alloc-rank').innerHTML = A.ranking.map(r => {
        const w = r.score == null ? 0 : Math.round(Math.abs(r.score) / max * 50);
        const bar = r.score == null ? '' : (r.score >= 0
          ? '<i class="pos" style="left:50%;width:' + w + '%"></i>'
          : '<i class="neg" style="left:' + (50 - w) + '%;width:' + w + '%"></i>');
        return '<div class="arow' + (r.pick ? ' on' : '') + '"><span class="nm">' + r.name + '</span>' +
          '<span class="abar"><u></u>' + bar + '</span>' +
          '<span class="sc">' + (r.score != null && r.score > 0 ? '+' : '') + fmt(r.score, 2) + '</span>' +
          '<span class="bd">' + (r.pick ? '配置' : (r.note || '')) + '</span></div>';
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
        const isEq = ALTS.indexOf(n) < 0;
        if (w.g === 0 && isEq) return { c: COLORS['短融ETF'], t: n + '（A股信号清仓，已转短融）' };
        if (w.g === 0.5 && isEq) return { c: '#A9B8D0', t: n + '（A股信号半仓，一半转短融）' };
        return { c: COLORS[n] || '#999', t: n };
      };
      $('#hold-strip').innerHTML = [0, 1].map(slot =>
        '<div class="hs-row">' + H.recent.map(w => {
          const cl = cellOf(w, slot);
          return '<i style="background:' + cl.c + '"' + (cl.t ? ' title="' + cl.t + '"' : '') + '></i>';
        }).join('') + '</div>').join('');
      $('#hold-legend').innerHTML = Object.keys(COLORS).map(n =>
        '<span><i style="background:' + COLORS[n] + '"></i>' + n + ' ' + ((H.weeks || {})[n] || (n === '短融ETF' ? '' : 0)) + (n === '短融ETF' ? '（A股减仓时）' : ' 周') + '</span>').join('');
      $('#hold-note').textContent = '上排第 1 名、下排第 2 名 · 浅蓝格 = A股半仓（一半转短融）、灰格 = A股清仓转短融 · 数字为近 10 年持仓周数';
    }

    const st = A.backtest && A.backtest.stats;

    // —— 策略子页：信号行 + 权重条 + 风险敞口 + 指标条 ——
    const avs = $('#av-signal');
    if (avs && item) {
      avs.innerHTML =
        '<span class="kvl">A股信号</span><span class="kvv">信号日 ' + (sigP ? sigP.date : A.asof) + ' · F = <b>' + (f300 > 0 ? '+' : '') + fmt(f300, 2) + '</b> · A股权益闸门：<b>' +
          (gm === 1 ? '满仓' : gm === 0.5 ? '半仓' : '清仓') + '</b></span>';
    }
    // 当前组合权重条（与 C 位同口径）
    const wb = $('#av-wbar');
    if (wb && wcomp.length) {
      const ETF_CODES = Object.assign({ '红利低波': '512890.SH', '创成长': '159967.SZ', '创业板指': '159915.SZ', '中证1000': '512100.SH',
        '黄金ETF': '518660.SH', '国债ETF': '511260.SH', '纳指ETF': '513390.SH', '白银': '161226.SZ', '短融ETF': '511360.SH' }, A.etf_codes || {});
      wb.innerHTML = '<div class="wbar-track">' + wcomp.map(c =>
        '<div class="wbar-seg" style="width:' + c.w + '%;background:' + (COLORS[c.n] || CASH_C) + '"></div>').join('') + '</div>' +
        '<div class="eds-foot wbar-legend" style="margin-top:8px">' +
          wcomp.map(c => '<span style="white-space:nowrap"><span style="color:' + (COLORS[c.n] || CASH_C) + '">■</span> ' + c.n + ' ' + c.w + '%' +
            (ETF_CODES[c.n] ? '（' + ETF_CODES[c.n] + '）' : '') + '</span>').join(' · ') +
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
      const cell = (k, v, color) => '<div><div class="mk">' + k + '</div><div class="mv"' + (color ? ' style="color:' + color + '"' : '') + '>' + v + '</div></div>';
      mg.innerHTML = '<div class="mrow">' +
        cell('年化收益', fmtSigned(g.cagr, 1, '%'), g.cagr >= 0 ? UP : DOWN) + cell('夏普比率', fmt(g.sharpe, 2)) +
        cell('最大回撤', fmtSigned(g.mdd, 1, '%'), DOWN) + cell('卡玛', calmar) +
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
      yr.innerHTML = '<table class="ind-table" style="max-width:820px"><tr><th class="l">年份</th><th>本策略</th>' +
        '<th>超额 vs 等权</th><th>年内最大回撤</th><th>满仓轮动</th><th>4 风格等权</th></tr>' +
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
      am.innerHTML =
        '<div style="margin:4px 0">· 交易与成本：特征与方向先验设定，周五收盘信号、下周一开盘成交，双边万五已扣；短融ETF 仅作余仓工具不入打分池。</div>' +
        '<div style="margin:4px 0">· 收益口径：8 资产池（4 风格 + 黄金/国债/纳指/白银），风格 ETF 上市前以指数收益代理（未含完整股息与跟踪误差，红利类实际全收益略高）；白银可交易工具为 161226 LOF（161226.SZ），短融ETF 2020-09 上市前按零收益现金处理。</div>' +
        '<div style="margin:4px 0">· 已知局限：收益部分依赖 2016–2026 黄金与债券长牛，若金债长期走熊收益中枢会下移；历史业绩不代表未来。</div>';
    }
    const hdl = $('#hero-doc-live');
    if (hdl) {
      const sigD = sigP || {};
      hdl.innerHTML = '<b>当前参数状态</b>信号日 ' + (sigD.date || A.asof) + ' · 沪深300 F = ' + (f300 > 0 ? '+' : '') + fmt(f300, 2) +
        '（闸门 ' + (gm === 1 ? '满仓 ×1' : gm === 0.5 ? '半仓 ×0.5' : '清仓 ×0') + '）；截面 Top2：' + picks.join('、') +
        '；纳指ETF 20 日平均溢价 ' + (A.qdii ? fmtSigned(A.qdii.prem20, 2, '%') : '—') + '（' + (A.qdii && A.qdii.blocked ? '已触发 >12% 暂停买入' : '未触发 12% 过滤') + '）。';
    }
    const allv = $('#av-live-line');
    if (allv) {
      const LP = W.paper || {};
      const lTot = (LP.nav || 1) * (LP.init_cap || 1000000);
      const lCash = lTot > 0 ? (LP.cash || 0) / lTot * 100 : 0;
      const lPos = (LP.positions || []).map(x => x.name + ' ' + fmt(x.w, 1) + '%').join(' + ') +
        (lCash > 0.5 ? ((LP.positions || []).length ? ' + ' : '') + '现金 ' + fmt(lCash, 1) + '%' : '');
      if (LP.pending && LP.pending.exec_date) {
        allv.innerHTML = (sigP ? sigP.date : '').slice(5) + ' 信号 → <b>' + String(LP.pending.exec_date).slice(5) + '</b> 开盘生效 ｜ 实盘：<b>' + (lPos || '空仓') + '</b>';
      } else {
        allv.innerHTML = (sigP ? sigP.date : '').slice(5) + ' 信号 ｜ 实盘与目标一致：<b>' + (lPos || '空仓') + '</b>';
      }
    }
    renderPaper();

    if ($('#alloc-stats') && st) {
      const row = (n, d) => !d ? '' : '<tr><td class="l">' + n + '</td><td style="color:' + (d.cagr >= 0 ? UP : DOWN) + '">' + fmtSigned(d.cagr, 1, '%') +
        '</td><td>' + fmt(d.sharpe, 2) + '</td><td style="color:' + DOWN + '">' + fmtSigned(d.mdd, 1, '%') + '</td><td>' + (d.vol == null ? '—' : fmt(d.vol, 1) + '%') + '</td></tr>';
      $('#alloc-stats').innerHTML = '<table class="ind-table stats-tbl"><tr><th class="l">策略</th><th>年化</th><th>夏普</th><th>最大回撤</th><th>年化波动</th></tr>' +
        row('本策略', st.gated) + row('满仓轮动', st.strategy) +
        row('4 风格等权', st.equal_weight) + row('沪深300', st.hs300) + '</table>';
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
      if (A.backtest.indices && A.backtest.indices['沪深300']) {
        const hsCum = A.backtest.indices['沪深300'];
        series.push(mk('沪深300', hsCum, 'rgba(10,24,48,.35)', 1));
        if (A.backtest.gated && hsCum.length === A.backtest.gated.length) {
          const exCum = A.backtest.gated.map((v, i) => +(((1 + v) / (1 + hsCum[i])) - 1).toFixed(4));
          series.push({ name: '超额收益(对沪深300)', type: 'line', data: exCum, showSymbol: false, smooth: true,
            lineStyle: { width: 1.6, color: '#C77D2E', type: 'dashed' }, itemStyle: { color: '#C77D2E' }, emphasis: { disabled: true } });
        }
      }
      const sel = { '本策略': true, '满仓轮动': true, '沪深300': true };
      // 实盘叠加：按周取最后净值，衔接到回测末值，粗线 + 起点竖线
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
        series.push({ name: '实盘', type: 'line', data: paperData, showSymbol: true, symbolSize: 4,
          lineStyle: { width: 3.2, color: '#D23B3B' }, itemStyle: { color: '#D23B3B' },
          emphasis: { disabled: true },
          markLine: { silent: true, symbol: 'none', label: { show: true, formatter: '实盘起点', position: 'insideEndTop', rotate: 0, align: 'right', distance: 6, color: '#D23B3B', fontSize: 10 },
            lineStyle: { color: '#D23B3B', type: 'dashed', width: 1 },
            data: [{ xAxis: xdates.length - pts.length - 1 }] } });
        sel['实盘'] = true;
      }
      mountPerfPair('alloc-nav', 'av-dd', {
        animation: false,
        grid: { left: 42, right: 12, top: 40, bottom: 24 },
        legend: { top: 0, left: 0, itemWidth: 14, itemHeight: 3, itemGap: 22,
          textStyle: { color: MUTED, fontSize: 12.5 }, selected: sel },
        tooltip: { trigger: 'axis', valueFormatter: v => fmtSigned(v * 100, 1, '%') },
        xAxis: { type: 'category', data: xdates, axisLabel: { show: false }, axisTick: { show: false },
          axisLine: { lineStyle: { color: GRID } } },
        yAxis: { type: 'value', scale: true, axisLabel: { color: FAINT, fontSize: 10, formatter: v => (v * 100).toFixed(0) + '%' },
          splitLine: { lineStyle: { color: GRID } }, axisLine: { show: false } },
        series: series,
      }, '本策略回撤', A.backtest.gated, A.backtest.dates, '周');
    }
    if ($('#alloc-note')) {
      $('#alloc-note').textContent = (A.qdii && A.qdii.blocked)
        ? ('QDII 风控：纳指ETF 20 日平均溢价 ' + fmtSigned(A.qdii.prem20, 2, '%') + ' 超过 ' + A.qdii.threshold + '% 阈值，本期暂停买入，切换至下一名资产。')
        : (A.qdii ? ('纳指ETF 20 日平均溢价 ' + fmtSigned(A.qdii.prem20, 2, '%') + '（阈值 ' + A.qdii.threshold + '%，未触发过滤）。') : '');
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

  /* ---------------- 首页 · 研究框架：脉冲沿流程流动 ---------------- */
  function initFwFlow() {
    const svg = document.querySelector('#framework .flow');
    if (!svg) return;
    const steps = svg.querySelectorAll('g.step');
    const fb = svg.querySelector('#fw-feedback');
    if (steps.length !== 4 || !fb) return;

    const NS = 'http://www.w3.org/2000/svg';
    const g = document.createElementNS(NS, 'g');
    g.setAttribute('id', 'fw-pulse');
    g.setAttribute('opacity', '0');
    g.style.pointerEvents = 'none';
    const halo = document.createElementNS(NS, 'circle');
    halo.setAttribute('r', '6.5');
    halo.setAttribute('fill', '#2F6BFF');
    halo.setAttribute('opacity', '.18');
    const dot = document.createElementNS(NS, 'circle');
    dot.setAttribute('r', '2.6');
    dot.setAttribute('fill', '#2F6BFF');
    g.appendChild(halo); g.appendChild(dot);
    svg.appendChild(g);

    const fbLen = fb.getTotalLength();
    const T = 9.4;
    const segs = [
      { t0: 0.0, t1: 0.9, a: [140, 76], b: [140, 113] },
      { t0: 0.9, t1: 2.1, k: 0 },
      { t0: 2.1, t1: 2.5, a: [285, 279], b: [315, 279] },
      { t0: 2.5, t1: 3.7, k: 1 },
      { t0: 3.7, t1: 4.1, a: [605, 279], b: [635, 279] },
      { t0: 4.1, t1: 5.3, k: 2 },
      { t0: 5.3, t1: 5.7, a: [925, 279], b: [955, 279] },
      { t0: 5.7, t1: 6.9, k: 3 },
      { t0: 6.9, t1: 9.1, fb: true },
    ];
    let lastK = -1;
    if (reduceMotion) return;
    function frame(now) {
      requestAnimationFrame(frame);
      const home = document.getElementById('view-home');
      if (!home || home.hidden) return;
      const t = ((now - t0) / 1000) % T;
      let k = -1, pos = null;
      for (const sg of segs) {
        if (t >= sg.t0 && t < sg.t1) {
          if (sg.k != null) k = sg.k;
          else if (sg.fb) { const p = (t - sg.t0) / (sg.t1 - sg.t0); pos = fb.getPointAtLength(fbLen * p); }
          else { const p = (t - sg.t0) / (sg.t1 - sg.t0); pos = [sg.a[0] + (sg.b[0] - sg.a[0]) * p, sg.a[1] + (sg.b[1] - sg.a[1]) * p]; }
          break;
        }
      }
      if (k !== lastK) {
        steps.forEach((el, i) => el.classList.toggle('on', i === k));
        lastK = k;
      }
      if (pos) {
        const px = pos.x != null ? pos.x : pos[0];
        const py = pos.y != null ? pos.y : pos[1];
        g.setAttribute('opacity', '1');
        g.setAttribute('transform', 'translate(' + px.toFixed(1) + ',' + py.toFixed(1) + ')');
      } else {
        g.setAttribute('opacity', '0');
      }
    }
    let t0 = performance.now();
    window.__fwflow = { shift: s => { t0 += s; }, frame: frame };
    requestAnimationFrame(frame);
  }

  /* ---------------- 启动 ---------------- */
  function boot() {
    renderHome();
    initFwFlow();
    // A股默认标签
    $('#a-current').hidden = false;
    $('#a-cycle').hidden = true;
    }
  boot();
  function initTodayVisitCounter() {
    const numEl = document.getElementById('tv-num');
    const unitEl = document.getElementById('tv-unit');
    if (!numEl || !unitEl) return;
    const LS_KEY = 'waw_today_visit_v1';
    const NS = 'asset-cycle-atlas';
    let currentDay = null;

    function dayStr(d) {
      const y = d.getFullYear(), m = String(d.getMonth() + 1).padStart(2, '0'), dd = String(d.getDate()).padStart(2, '0');
      return y + '-' + m + '-' + dd;
    }
    function readStore() {
      try { return JSON.parse(localStorage.getItem(LS_KEY) || 'null'); } catch (e) { return null; }
    }
    function writeStore(v) {
      try { localStorage.setItem(LS_KEY, JSON.stringify(v)); } catch (e) {}
    }
    function showVal(v) {
      if (typeof v !== 'number' || !isFinite(v) || v < 0) return false;
      numEl.textContent = String(Math.floor(v));
      unitEl.hidden = false;
      return true;
    }
    function fetchVal(path, timeoutMs) {
      return new Promise((resolve) => {
        const ctrl = typeof AbortController !== 'undefined' ? new AbortController() : null;
        const t = setTimeout(() => { if (ctrl) ctrl.abort(); }, timeoutMs || 3500);
        fetch('https://abacus.jasoncameron.dev/' + path, { method: 'GET', cache: 'no-store', signal: ctrl ? ctrl.signal : undefined })
          .then(r => { if (!r.ok) throw new Error('http ' + r.status); return r.json(); })
          .then(j => { clearTimeout(t); resolve(typeof j.value === 'number' ? j.value : null); })
          .catch(() => { clearTimeout(t); resolve(null); });
      });
    }

    async function tick(forceNewDay) {
      const today = dayStr(new Date());
      if (!forceNewDay && currentDay === today) return;
      currentDay = today;
      const fKey = NS + '/visit-' + today;
      const st = readStore();
      const already = !!(st && st.d === today && st.counted);
      if (!already) {
        let v = await fetchVal('hit/' + fKey);
        if (v === null) {
          await new Promise(r => setTimeout(r, 1200));
          v = await fetchVal('hit/' + fKey);
        }
        if (v !== null) {
          writeStore({ d: today, counted: true, last: v });
          showVal(v);
        } else if (st && st.d === today && typeof st.last === 'number') {
          showVal(st.last);
        }
      } else {
        const v = await fetchVal('get/' + fKey);
        if (v !== null) {
          writeStore({ d: today, counted: true, last: v });
          showVal(v);
        } else if (typeof st.last === 'number') {
          showVal(st.last);
        }
      }
    }
    tick(false);
    setInterval(() => tick(false), 60000);
  }
  function bindWechatCopy() {
    const el = document.getElementById('wx-id-copy');
    if (!el) return;
    el.addEventListener('click', () => {
      const txt = 'saviorbill';
      const done = () => {
        const old = el.textContent;
        el.textContent = '已复制';
        setTimeout(() => { el.textContent = 'saviorbill'; }, 1200);
      };
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(txt).then(done).catch(() => {});
      } else {
        const ta = document.createElement('textarea');
        ta.value = txt; document.body.appendChild(ta); ta.select();
        try { document.execCommand('copy'); done(); } catch (e) {}
        document.body.removeChild(ta);
      }
    });
  }
  initTodayVisitCounter();
  bindWechatCopy();
  initSectorGate();
  route();

})();
