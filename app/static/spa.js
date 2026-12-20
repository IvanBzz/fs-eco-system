/* FS Lab v2.0 — Nordic Instrument SPA (Treemap Canvas, Live Benchmark Lab, Cleanup, Snapshots) */

const state = {
  view: 'explorer',
  overview: null,
  sourceId: null,
  treemapPrefix: '',
  treemapRects: [],
  treemapData: null,
  objPage: 1,
  objSort: 'size',
  objOrder: 'desc',
  benchMetric: 'throughput',
  labChart: null,
  healthTab: 'recs',
  analyticsData: null,
  retentionRules: [],
  browseCurrent: '',
  browseParent: '',
};

const isAdmin = () => window.APP_USER && window.APP_USER.role === 'admin';

function fmtBytes(b) {
  if (!b || b <= 0) return '0 Б';
  const units = ['Б', 'КБ', 'МБ', 'ГБ', 'ТБ'];
  let i = 0, v = b;
  while (v >= 1024 && i < units.length - 1) { v /= 1024; i++; }
  return `${v.toFixed(i === 0 ? 0 : 1)} ${units[i]}`;
}

function fmtNum(n) {
  return (n ?? 0).toLocaleString('ru-RU');
}

function escapeHtml(s) {
  return String(s ?? '').replace(/[&<>"']/g, m => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[m]));
}

function toast(msg) {
  const stack = document.getElementById('toastStack');
  const el = document.createElement('div');
  el.className = 'toast';
  el.textContent = msg;
  stack.appendChild(el);
  setTimeout(() => el.remove(), 3400);
}

window.copyText = function(val) {
  navigator.clipboard?.writeText(val).then(() => toast(`Скопировано: ${val}`)).catch(() => {});
};

async function api(url, opts = {}) {
  const res = await fetch(url, {
    headers: { 'Content-Type': 'application/json', ...(opts.headers || {}) },
    ...opts,
  });
  if (!res.ok) {
    let err = `HTTP ${res.status}`;
    try { const d = await res.json(); err = d.detail || err; } catch {}
    throw new Error(err);
  }
  return res.json();
}

function openModal(id) { document.getElementById(id).classList.add('open'); }
function closeModal(id) { document.getElementById(id).classList.remove('open'); }

// --- Theme ---
(function initTheme() {
  const saved = localStorage.getItem('fslab_theme') || 'light';
  document.documentElement.setAttribute('data-theme', saved);
})();

document.getElementById('btnTheme').addEventListener('click', () => {
  const cur = document.documentElement.getAttribute('data-theme') || 'light';
  const next = cur === 'light' ? 'dark' : 'light';
  document.documentElement.setAttribute('data-theme', next);
  localStorage.setItem('fslab_theme', next);
  if (state.treemapData) drawTreemap();
  if (state.overview) renderLabChart();
});

document.getElementById('btnAbout').addEventListener('click', () => openModal('aboutModal'));

// --- View Switcher ---
document.querySelectorAll('#mainNav .seg-btn').forEach(btn => {
  btn.addEventListener('click', () => {
    document.querySelectorAll('#mainNav .seg-btn').forEach(b => b.classList.remove('active'));
    btn.classList.add('active');
    state.view = btn.dataset.view;
    document.querySelectorAll('.view-panel').forEach(p => p.classList.remove('active'));
    document.getElementById(`view-${state.view}`).classList.add('active');
    if (state.view === 'explorer') loadTreemap();
    if (state.view === 'benchmark') renderBenchmarks();
    if (state.view === 'health') loadHealth();
    if (state.view === 'snapshots') loadSnapshots();
  });
});

document.getElementById('globalSourceSelect').addEventListener('change', e => {
  state.sourceId = e.target.value ? Number(e.target.value) : null;
  state.treemapPrefix = '';
  state.objPage = 1;
  refreshActiveView();
});

async function refreshActiveView() {
  if (state.view === 'explorer') {
    await Promise.all([loadTreemap(), loadObjects()]);
  } else if (state.view === 'benchmark') {
    renderBenchmarks();
  } else if (state.view === 'health') {
    await loadHealth();
  } else if (state.view === 'snapshots') {
    await loadSnapshots();
  }
}

function updateHealthRing(score, tox) {
  const circle = document.getElementById('healthRingCircle');
  const valEl = document.getElementById('inspIndex');
  const subEl = document.getElementById('inspToxSub');
  const circ = 150.8;
  if (score === null || score === undefined) {
    valEl.textContent = '—';
    subEl.textContent = 'Токсичность: нет замеров';
    circle.style.strokeDashoffset = circ;
    return;
  }
  const pct = Math.max(0, Math.min(100, Number(score)));
  valEl.textContent = Math.round(pct);
  subEl.textContent = `Токсичность T = ${tox}`;
  circle.style.strokeDashoffset = circ * (1 - pct / 100);
  circle.style.stroke = pct >= 75 ? 'var(--ok)' : pct >= 45 ? 'var(--warn)' : 'var(--err)';
}

// --- Overview Bootstrap ---
async function loadOverview() {
  const data = await api('/api/overview');
  state.overview = data;

  const sel = document.getElementById('globalSourceSelect');
  sel.innerHTML = '';
  if (data.sources.length === 0) {
    sel.innerHTML = '<option value="">Нет источников</option>';
    state.sourceId = null;
  } else {
    data.sources.forEach(s => {
      const opt = document.createElement('option');
      opt.value = s.id;
      opt.textContent = `${s.label} (${fmtBytes(s.total_size)})`;
      sel.appendChild(opt);
    });
    if (!state.sourceId || !data.sources.some(s => s.id === state.sourceId)) {
      state.sourceId = data.sources[0].id;
    }
    sel.value = String(state.sourceId);
  }

  const k = data.kpis;
  const activeSrc = data.sources.find(s => s.id === state.sourceId);
  updateHealthRing(activeSrc?.index_value ?? k.index_value, activeSrc?.toxicity_value ?? k.toxicity_value);
  document.getElementById('inspObjects').textContent = fmtNum(k.objects_count);
  document.getElementById('inspSize').textContent = fmtBytes(k.total_size_bytes);
  document.getElementById('inspRuns').textContent = fmtNum(k.runs_count);
  document.getElementById('inspBackups').textContent = fmtNum(k.backups_count);
  document.getElementById('queueModeBadge').textContent = `queue: ${data.queue_mode}`;

  const mini = document.getElementById('sourcesMiniList');
  mini.innerHTML = data.sources.length
    ? data.sources.map(s => `
      <div class="source-card ${s.id === state.sourceId ? 'selected' : ''}" onclick="selectSource(${s.id})">
        <div style="min-width:0;flex:1;">
          <div style="display:flex;align-items:center;gap:6px;">
            <strong style="font-size:12.5px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">${escapeHtml(s.label)}</strong>
            <span class="pill" style="font-size:10px;padding:1px 5px;">${escapeHtml(s.device_type)}</span>
          </div>
          <div class="mono muted" style="font-size:10.5px;margin-top:2px;">${fmtNum(s.objects_count)} об. · ${fmtBytes(s.total_size)}</div>
        </div>
        ${isAdmin() ? `<button class="btn btn-danger btn-sm btn-del" onclick="event.stopPropagation();deleteSource(${s.id})" title="Удалить">✕</button>` : ''}
      </div>`).join('')
    : '<div class="muted">Подключите каталог, чтобы построить карту пространства.</div>';

  await refreshActiveView();
}

window.selectSource = function(id) {
  state.sourceId = id;
  state.treemapPrefix = '';
  state.objPage = 1;
  document.getElementById('globalSourceSelect').value = String(id);
  loadOverview();
};

window.deleteSource = async function(id) {
  if (!confirm('Удалить источник и его метаданные?')) return;
  try {
    await api(`/api/sources/${id}`, { method: 'DELETE' });
    toast('Источник удалён');
    await loadOverview();
  } catch (e) { toast(e.message); }
};

// --- Semantic Squarified Treemap (Canvas) ---
async function loadTreemap() {
  const bc = document.getElementById('treemapBreadcrumbs');
  const meta = document.getElementById('treemapMeta');
  if (!state.sourceId) {
    state.treemapData = null;
    bc.innerHTML = '<span class="muted">Источник не выбран</span>';
    meta.textContent = '—';
    drawTreemap();
    return;
  }
  const url = `/api/sources/${state.sourceId}/treemap?prefix=${encodeURIComponent(state.treemapPrefix)}`;
  const data = await api(url);
  state.treemapData = data;
  meta.textContent = `${fmtNum(data.total_files)} файлов · ${fmtBytes(data.total_size)}`;

  const parts = data.prefix ? data.prefix.split('/') : [];
  let html = `<button class="crumb-btn" onclick="drillTo('')">${escapeHtml(data.source.label)}</button>`;
  let acc = '';
  parts.forEach(pt => {
    acc = acc ? `${acc}/${pt}` : pt;
    html += ` <span class="muted">/</span> <button class="crumb-btn" onclick="drillTo('${escapeHtml(acc)}')">${escapeHtml(pt)}</button>`;
  });
  bc.innerHTML = html;
  drawTreemap();
}

window.drillTo = function(prefix) {
  state.treemapPrefix = prefix;
  loadTreemap();
};

function computeTreemapLayout(items, x, y, w, h) {
  const rects = [];
  const total = items.reduce((s, i) => s + Math.max(1, i.size), 0);
  if (!total || w <= 0 || h <= 0) return rects;

  let curX = x, curY = y, curW = w, curH = h;
  let remaining = total;
  let idx = 0;

  while (idx < items.length) {
    const horiz = curW >= curH;
    const strip = [];
    let stripSum = 0;
    while (idx < items.length) {
      const val = Math.max(1, items[idx].size);
      strip.push(items[idx]);
      stripSum += val;
      idx++;
      if (stripSum / remaining >= 0.28 || strip.length >= 6) break;
    }

    const ratio = stripSum / remaining;
    if (horiz) {
      const sw = curW * ratio;
      let ry = curY;
      strip.forEach(it => {
        const ih = curH * (Math.max(1, it.size) / stripSum);
        rects.push({ x: curX, y: ry, w: sw, h: ih, item: it });
        ry += ih;
      });
      curX += sw;
      curW -= sw;
    } else {
      const sh = curH * ratio;
      let rx = curX;
      strip.forEach(it => {
        const iw = curW * (Math.max(1, it.size) / stripSum);
        rects.push({ x: rx, y: curY, w: iw, h: sh, item: it });
        rx += iw;
      });
      curY += sh;
      curH -= sh;
    }
    remaining -= stripSum;
  }
  return rects;
}

function pickTileColors(item, idx, isDark) {
  if (item.ext === 'other') {
    return isDark ? ['#232730', '#1c1f26'] : ['#e2e8f0', '#cbd5e1'];
  }
  if (item.is_dir) {
    const dirs = isDark
      ? [['#1d3557', '#162844'], ['#1e3a4c', '#162b39'], ['#24304a', '#1b2439']]
      : [['#dbeafe', '#bfdbfe'], ['#e0f2fe', '#bae6fd'], ['#e0e7ff', '#c7d2fe']];
    return dirs[idx % dirs.length];
  }
  const files = isDark
    ? [['#3b321c', '#2e2615'], ['#23392e', '#1a2c23'], ['#2c2e38', '#22242c']]
    : [['#fef3c7', '#fde68a'], ['#dcfce7', '#bbf7d0'], ['#f1f5f9', '#e2e8f0']];
  return files[idx % files.length];
}

function drawTreemap(hoverIndex = -1) {
  const canvas = document.getElementById('treemapCanvas');
  const dpr = window.devicePixelRatio || 1;
  const rect = canvas.getBoundingClientRect();
  if (!rect.width || !rect.height) return;
  canvas.width = Math.round(rect.width * dpr);
  canvas.height = Math.round(rect.height * dpr);
  const ctx = canvas.getContext('2d');
  ctx.scale(dpr, dpr);

  const isDark = document.documentElement.getAttribute('data-theme') === 'dark';
  ctx.fillStyle = isDark ? '#15181e' : '#ebedf0';
  ctx.fillRect(0, 0, rect.width, rect.height);

  if (!state.treemapData || !state.treemapData.items.length) {
    ctx.fillStyle = isDark ? '#64748b' : '#64748b';
    ctx.font = '13px Inter, sans-serif';
    ctx.textAlign = 'center';
    ctx.fillText('Нет данных для отображения карты. Подключите и просканируйте каталог.', rect.width / 2, rect.height / 2);
    state.treemapRects = [];
    return;
  }

  const pad = 5;
  const rects = computeTreemapLayout(state.treemapData.items, pad, pad, rect.width - pad * 2, rect.height - pad * 2);
  state.treemapRects = rects;

  rects.forEach((r, i) => {
    const gap = 2.5;
    const rx = r.x + gap, ry = r.y + gap, rw = Math.max(0, r.w - gap * 2), rh = Math.max(0, r.h - gap * 2);
    if (rw < 2 || rh < 2) return;

    const [cTop, cBot] = pickTileColors(r.item, i, isDark);
    const grad = ctx.createLinearGradient(rx, ry, rx, ry + rh);
    grad.addColorStop(0, cTop);
    grad.addColorStop(1, cBot);
    ctx.fillStyle = grad;
    ctx.beginPath();
    ctx.roundRect(rx, ry, rw, rh, 5);
    ctx.fill();

    if (i === hoverIndex) {
      ctx.strokeStyle = isDark ? '#3b82f6' : '#2563eb';
      ctx.lineWidth = 2;
    } else {
      ctx.strokeStyle = isDark ? 'rgba(255,255,255,0.09)' : 'rgba(15,23,42,0.09)';
      ctx.lineWidth = 1;
    }
    ctx.stroke();

    if (rw > 68 && rh > 34) {
      ctx.save();
      ctx.beginPath();
      ctx.rect(rx + 6, ry + 4, rw - 12, rh - 8);
      ctx.clip();
      ctx.fillStyle = isDark ? '#f1f5f9' : '#0f172a';
      ctx.font = '600 12px Inter, sans-serif';
      ctx.textAlign = 'left';
      ctx.fillText((r.item.is_dir ? '▸ ' : '') + r.item.name, rx + 8, ry + 18);
      if (rh > 48) {
        ctx.fillStyle = isDark ? '#94a3b8' : '#475569';
        ctx.font = '11px JetBrains Mono, monospace';
        ctx.fillText(`${fmtBytes(r.item.size)} · ${r.item.files_count} ф.`, rx + 8, ry + 34);
      }
      ctx.restore();
    }
  });
}

(function bindTreemapEvents() {
  const canvas = document.getElementById('treemapCanvas');
  const tip = document.getElementById('treemapTooltip');
  let lastHover = -1;

  function findHit(e) {
    const rect = canvas.getBoundingClientRect();
    const x = e.clientX - rect.left, y = e.clientY - rect.top;
    return state.treemapRects.findIndex(r => x >= r.x && x <= r.x + r.w && y >= r.y && y <= r.y + r.h);
  }

  canvas.addEventListener('mousemove', e => {
    const idx = findHit(e);
    if (idx !== lastHover) { lastHover = idx; drawTreemap(idx); }
    if (idx >= 0) {
      const it = state.treemapRects[idx].item;
      const pct = state.treemapData.total_size ? ((it.size / state.treemapData.total_size) * 100).toFixed(1) : '0.0';
      tip.innerHTML = `<strong>${escapeHtml(it.name)}</strong><br/>Объём: <span class="mono">${fmtBytes(it.size)}</span> (${pct}%)<br/>Файлов: <span class="mono">${fmtNum(it.files_count)}</span>${it.is_dir ? '<br/><span style="color:#93c5fd;">Кликните для перехода внутрь</span>' : ''}`;
      tip.style.display = 'block';
      const rect = canvas.getBoundingClientRect();
      tip.style.left = Math.min(rect.width - 250, Math.max(8, e.clientX - rect.left + 12)) + 'px';
      tip.style.top = Math.min(rect.height - 95, Math.max(8, e.clientY - rect.top + 12)) + 'px';
    } else {
      tip.style.display = 'none';
    }
  });

  canvas.addEventListener('mouseleave', () => { lastHover = -1; tip.style.display = 'none'; drawTreemap(-1); });
  canvas.addEventListener('click', e => {
    const idx = findHit(e);
    if (idx >= 0 && state.treemapRects[idx].item.is_dir && state.treemapRects[idx].item.prefix) {
      state.treemapPrefix = state.treemapRects[idx].item.prefix;
      loadTreemap();
    }
  });
  window.addEventListener('resize', () => { if (state.view === 'explorer') drawTreemap(); });
})();

// --- Live Objects Registry ---
async function loadObjects() {
  const q = document.getElementById('objSearch').value.trim();
  const t = document.getElementById('objTypeFilter').value;
  const params = new URLSearchParams({
    source_id: state.sourceId ? String(state.sourceId) : '',
    q, obj_type: t, sort_by: state.objSort, order: state.objOrder,
    page: String(state.objPage), per_page: '25',
  });
  const data = await api(`/api/objects?${params}`);
  document.getElementById('objTotalLabel').textContent = `${fmtNum(data.total)} объектов`;
  document.getElementById('objPageInfo').textContent = `Стр. ${data.page} из ${data.total_pages}`;
  document.getElementById('btnPrevPage').disabled = data.page <= 1;
  document.getElementById('btnNextPage').disabled = data.page >= data.total_pages;

  document.getElementById('objectsTableBody').innerHTML = data.items.length
    ? data.items.map(o => `
      <tr>
        <td>
          <strong>${escapeHtml(o.name)}</strong> ${o.archived ? '<span class="pill pill-warn">архив</span>' : ''}
          <div class="mono muted" style="font-size:10.5px;">${escapeHtml(o.path)}</div>
        </td>
        <td><span class="pill">${o.type}</span></td>
        <td class="mono">${fmtBytes(o.size)}</td>
        <td>${escapeHtml(o.owner)}</td>
        <td class="muted mono">${o.modified_at}</td>
        <td class="mono">${o.sha256 !== '—' ? `<span class="copy-hash" title="Кликните, чтобы скопировать" onclick="copyText('${o.sha256}')">${o.sha256.slice(0, 10)}</span>` : '—'}</td>
        ${isAdmin() ? `<td><button class="btn btn-danger btn-sm" onclick="deleteObj(${o.id})">Удалить</button></td>` : ''}
      </tr>`).join('')
    : `<tr><td colspan="7" class="muted">Объекты не найдены.</td></tr>`;
}

window.deleteObj = async function(id) {
  if (!confirm('Удалить запись объекта из реестра?')) return;
  await api(`/api/objects/${id}`, { method: 'DELETE' });
  toast('Запись удалена');
  loadObjects();
};

let searchTimer = null;
document.getElementById('objSearch').addEventListener('input', () => {
  clearTimeout(searchTimer);
  searchTimer = setTimeout(() => { state.objPage = 1; loadObjects(); }, 200);
});
document.getElementById('objTypeFilter').addEventListener('change', () => { state.objPage = 1; loadObjects(); });
document.getElementById('btnPrevPage').addEventListener('click', () => { state.objPage--; loadObjects(); });
document.getElementById('btnNextPage').addEventListener('click', () => { state.objPage++; loadObjects(); });
document.querySelectorAll('th.sortable').forEach(th => {
  th.addEventListener('click', () => {
    const s = th.dataset.sort;
    if (state.objSort === s) state.objOrder = state.objOrder === 'asc' ? 'desc' : 'asc';
    else { state.objSort = s; state.objOrder = 'desc'; }
    loadObjects();
  });
});

// --- Folder Browser Modal ---
async function browseDir(path) {
  try {
    const data = await api(`/api/browse?path=${encodeURIComponent(path)}`);
    state.browseCurrent = data.current;
    state.browseParent = data.parent;
    document.getElementById('browsePathInput').value = data.current;
    document.getElementById('dirList').innerHTML = data.dirs.length
      ? data.dirs.map(d => `<div class="dir-item" onclick="browseDir('${escapeHtml(d.path.replace(/\\/g, '\\\\'))}')"><span>▸ ${escapeHtml(d.name)}</span><span class="muted">Открыть</span></div>`).join('')
      : '<div class="dir-item muted">Нет вложенных каталогов</div>';
  } catch (e) { toast(e.message); }
}
window.browseDir = browseDir;

if (document.getElementById('btnOpenConnect')) {
  document.getElementById('btnOpenConnect').addEventListener('click', () => { openModal('connectModal'); browseDir(''); });
  document.getElementById('btnBrowseGo').addEventListener('click', () => browseDir(document.getElementById('browsePathInput').value));
  document.getElementById('btnBrowseUp').addEventListener('click', () => browseDir(state.browseParent));
  document.getElementById('btnConfirmConnect').addEventListener('click', async () => {
    const path = document.getElementById('browsePathInput').value.trim();
    const label = document.getElementById('srcLabelInput').value.trim() || path.split(/[\\/]/).filter(Boolean).pop() || 'Каталог';
    const device_type = document.getElementById('srcDeviceInput').value;
    if (!path) return toast('Выберите каталог');
    try {
      toast('Сканирование каталога...');
      await api('/api/sources', { method: 'POST', body: JSON.stringify({ label, path, device_type, auto_scan: true }) });
      closeModal('connectModal');
      toast('Каталог подключён и проиндексирован');
      await loadOverview();
    } catch (e) { toast(e.message); }
  });

  document.getElementById('btnScanCurrent').addEventListener('click', async () => {
    if (!state.sourceId) return toast('Нет выбранного источника');
    try {
      toast('Пересканирование...');
      await api(`/api/sources/${state.sourceId}/scan`, { method: 'POST' });
      toast('Инвентаризация обновлена');
      await loadOverview();
    } catch (e) { toast(e.message); }
  });

  document.getElementById('btnQuickBackup').addEventListener('click', async () => {
    if (!state.sourceId) return toast('Нет выбранного источника');
    try {
      const b = await api('/api/backups', { method: 'POST', body: JSON.stringify({ source_id: state.sourceId, kind: 'full' }) });
      toast(`Создан снимок #${b.id} (${b.files_count} файлов)`);
      await loadOverview();
    } catch (e) { toast(e.message); }
  });
}

// --- Benchmark Lab ---
window.applyPreset = function(btnEl, sizeMb, counts) {
  document.querySelectorAll('#presetGrid .preset-card').forEach(b => b.classList.remove('active'));
  btnEl.classList.add('active');
  document.getElementById('benchSizeMb').value = sizeMb;
  document.getElementById('benchCounts').value = counts;
};

document.querySelectorAll('#benchMetricSwitch .seg-btn').forEach(btn => {
  btn.addEventListener('click', () => {
    document.querySelectorAll('#benchMetricSwitch .seg-btn').forEach(b => b.classList.remove('active'));
    btn.classList.add('active');
    state.benchMetric = btn.dataset.metric;
    renderLabChart();
  });
});

function renderBenchmarks() {
  if (!state.overview) return;
  const rows = state.overview.benchmarks;

  // Summary strip (copy operation)
  const copyRows = rows.filter(r => r.operation === 'copy').sort((a, b) => a.object_count - b.object_count);
  if (copyRows.length >= 2) {
    const first = copyRows[0], last = copyRows[copyRows.length - 1];
    const lossPct = ((1 - last.median_throughput_mb_s / first.median_throughput_mb_s) * 100).toFixed(1);
    document.getElementById('bsBase').textContent = `${first.median_throughput_mb_s} МБ/с`;
    document.getElementById('bsPeak').textContent = `${last.slowdown_k}×`;
    document.getElementById('bsLoss').textContent = `-${lossPct}%`;
  }

  document.getElementById('benchTableBody').innerHTML = rows.length
    ? rows.map(r => `
      <tr>
        <td><strong>${escapeHtml(r.dataset_name)}</strong></td>
        <td class="mono">${fmtNum(r.object_count)}</td>
        <td class="mono">${r.total_size_mb} МБ</td>
        <td class="mono">${fmtNum(Math.round(r.objects_per_gb))}</td>
        <td>${escapeHtml(r.device)}</td>
        <td><span class="pill">${r.operation}</span></td>
        <td class="mono">${r.median_duration_s}</td>
        <td class="mono"><strong>${r.median_throughput_mb_s}</strong></td>
        <td class="mono">${r.median_objects_per_s}</td>
        <td><span class="pill ${r.slowdown_k >= 4 ? 'pill-err' : r.slowdown_k >= 2 ? 'pill-warn' : 'pill-ok'}">${r.slowdown_k}×</span></td>
      </tr>`).join('')
    : '<tr><td colspan="10" class="muted">Нет замеров. Запустите серию эксперимента слева.</td></tr>';

  document.getElementById('refTableBody').innerHTML = state.overview.abashin_reference.map(r => `
    <tr>
      <td>${escapeHtml(r.label)}</td>
      <td class="mono">${r.size_gb}</td>
      <td class="mono">${fmtNum(r.objects)}</td>
      <td class="mono">${fmtNum(r.objects_per_gb)}</td>
      <td class="mono"><strong>${r.ssd_gb_s}</strong></td>
      <td class="mono">${r.noname_flash_gb_s}</td>
      <td class="mono"><strong>${r.high_speed_flash_gb_s}</strong></td>
    </tr>`).join('');

  renderLabChart();
}

function renderLabChart() {
  if (!state.overview) return;
  const rows = state.overview.benchmarks;
  const isDark = document.documentElement.getAttribute('data-theme') === 'dark';
  const gridColor = isDark ? 'rgba(255,255,255,0.08)' : 'rgba(15,23,42,0.06)';
  const tickColor = isDark ? '#94a3b8' : '#475569';

  const labels = [...new Set(rows.map(r => r.object_count))].sort((a, b) => a - b);
  const metricField = {
    throughput: { key: 'median_throughput_mb_s', yTitle: 'МБ/с', type: 'line', ops: ['copy', 'hash'] },
    slowdown:   { key: 'slowdown_k', yTitle: 'Замедление (×)', type: 'bar', ops: ['scan', 'copy', 'hash'] },
    duration:   { key: 'median_duration_s', yTitle: 'Время, с', type: 'line', ops: ['scan', 'copy', 'hash'] },
  }[state.benchMetric];

  const opColors = { scan: '#64748b', copy: isDark ? '#f1f5f9' : '#0f172a', hash: '#2563eb' };
  const opNames  = { scan: 'Обход (scan)', copy: 'Копирование (copy)', hash: 'Хеширование (hash)' };

  const datasets = metricField.ops.map(op => ({
    label: opNames[op],
    data: labels.map(cnt => {
      const found = rows.find(r => r.operation === op && r.object_count === cnt);
      return found ? found[metricField.key] : null;
    }),
    borderColor: opColors[op],
    backgroundColor: opColors[op],
    borderWidth: 2,
    tension: 0.15,
    borderRadius: 4,
  }));

  if (state.labChart) state.labChart.destroy();
  state.labChart = new Chart(document.getElementById('labChart'), {
    type: metricField.type,
    data: { labels: labels.map(n => fmtNum(n) + ' ф.'), datasets },
    options: {
      responsive: true,
      plugins: { legend: { position: 'bottom', labels: { color: tickColor, boxWidth: 12 } } },
      scales: {
        x: { grid: { display: false }, ticks: { color: tickColor } },
        y: { beginAtZero: true, grid: { color: gridColor }, ticks: { color: tickColor }, title: { display: true, text: metricField.yTitle, color: tickColor } },
      },
    },
  });
}

if (document.getElementById('btnStartSuite')) {
  document.getElementById('btnStartSuite').addEventListener('click', async () => {
    const size_mb = Number(document.getElementById('benchSizeMb').value) || 16;
    const counts = document.getElementById('benchCounts').value.split(',').map(s => Number(s.trim())).filter(n => n > 0);
    const device = document.getElementById('benchDevice').value.trim() || 'SSD';
    const target_dir = document.getElementById('benchTargetDir').value.trim();
    const repeats = Number(document.getElementById('benchRepeats').value) || 3;
    const btn = document.getElementById('btnStartSuite');
    const term = document.getElementById('benchTerminal');
    const fill = document.getElementById('benchProgressFill');
    const dot = document.getElementById('termDot');
    const stLbl = document.getElementById('termStatus');

    try {
      btn.disabled = true;
      dot.classList.add('running');
      stLbl.textContent = 'running...';
      fill.style.width = '4%';
      const { job_id } = await api('/api/benchmarks/suite', {
        method: 'POST',
        body: JSON.stringify({ size_mb, counts, operations: ['scan', 'copy', 'hash'], device, repeats, target_dir }),
      });

      const poll = setInterval(async () => {
        try {
          const job = await api(`/api/benchmarks/jobs/${job_id}`);
          fill.style.width = `${job.progress}%`;
          term.textContent = job.log.join('\n');
          term.scrollTop = term.scrollHeight;
          if (job.status === 'completed' || job.status === 'failed') {
            clearInterval(poll);
            btn.disabled = false;
            dot.classList.remove('running');
            stLbl.textContent = job.status;
            toast(job.status === 'completed' ? 'Серия бенчмарков завершена' : 'Ошибка бенчмарка');
            await loadOverview();
          }
        } catch {
          clearInterval(poll);
          btn.disabled = false;
          dot.classList.remove('running');
          stLbl.textContent = 'error';
        }
      }, 900);
    } catch (e) {
      btn.disabled = false;
      dot.classList.remove('running');
      stLbl.textContent = 'ready';
      toast(e.message);
    }
  });
}

// --- Health & Cleanup ---
async function loadHealth() {
  if (!state.sourceId) {
    document.getElementById('healthTabContent').innerHTML = '<p class="muted">Подключите источник данных для аудита.</p>';
    return;
  }
  const darkDays = Number(document.getElementById('inDarkDays')?.value || 180);
  const [an, ret] = await Promise.all([
    api(`/api/analytics/${state.sourceId}?dark_days=${darkDays}`),
    api(`/api/retention?source_id=${state.sourceId}`),
  ]);
  state.analyticsData = an;
  state.retentionRules = ret.rules;
  document.getElementById('btnExportCsv').href = `/analytics/export.csv?source_id=${state.sourceId}`;

  const m = an.metric;
  document.getElementById('hlIndex').textContent = m ? `${m.index_value} / 100` : '—';
  document.getElementById('hlTox').textContent = m ? m.toxicity_value : '—';
  document.getElementById('hlDensity').textContent = m ? `${fmtNum(Math.round(m.objects_per_gb))} об./ГБ` : '—';
  document.getElementById('hlSlowdown').textContent = m ? `${m.slowdown_k}×` : '—';
  document.getElementById('hlCost').textContent = m ? `${m.cost_rub_year} ₽` : '—';
  document.getElementById('hlEnergy').textContent = m ? `${m.energy_kwh_year} кВт·ч` : '—';
  document.getElementById('hlExcessLine').textContent = m
    ? `Избыточные затраты: ${m.excess_cost_rub_year} ₽/год · ${m.excess_energy_kwh_year} кВт·ч/год`
    : 'Нажмите «Пересчитать аудит» для расчёта метрик.';

  // Счётчики на вкладках
  document.getElementById('tabDups').textContent = `Дубликаты (${an.redundancy.duplicate_groups.length})`;
  document.getElementById('tabVersions').textContent = `Версии (${an.redundancy.version_groups.length})`;
  document.getElementById('tabDark').textContent = `Неактивные (${an.redundancy.dark_count})`;
  document.getElementById('tabRetention').textContent = `Retention (${ret.rules.length})`;

  renderHealthTab();
}

document.querySelectorAll('#healthSubTabs .sub-tab').forEach(t => {
  t.addEventListener('click', () => {
    document.querySelectorAll('#healthSubTabs .sub-tab').forEach(x => x.classList.remove('active'));
    t.classList.add('active');
    state.healthTab = t.dataset.tab;
    renderHealthTab();
  });
});

function renderHealthTab() {
  const box = document.getElementById('healthTabContent');
  const an = state.analyticsData;
  if (!an) return;
  const red = an.redundancy;

  if (state.healthTab === 'recs') {
    box.innerHTML = an.recommendations.length
      ? `<table><thead><tr><th>Категория</th><th>Рекомендация</th><th>Экономия</th><th>Ускорение</th></tr></thead><tbody>` +
        an.recommendations.map(r => `<tr><td><span class="pill">${r.category}</span></td><td>${escapeHtml(r.text)}</td><td class="mono">${r.expected_gain_mb} МБ</td><td><span class="pill pill-ok">${r.expected_speedup}×</span></td></tr>`).join('') +
        `</tbody></table>`
      : '<p class="muted">Нет рекомендаций. Выполните расчёт аудита.</p>';
  } else if (state.healthTab === 'dups') {
    box.innerHTML = red.duplicate_groups.length
      ? `<table><thead><tr><th>SHA-256</th><th>Копий</th><th>Высвободить</th><th>Файлы</th></tr></thead><tbody>` +
        red.duplicate_groups.map(g => `<tr><td class="mono">${g.sha256}…</td><td>${g.count}</td><td class="mono">${fmtBytes(g.reclaimable_bytes)}</td><td class="mono">${escapeHtml(g.names.join(', '))}</td></tr>`).join('') +
        `</tbody></table>`
      : '<p class="muted">Полные дубликаты по SHA-256 не обнаружены.</p>';
  } else if (state.healthTab === 'versions') {
    box.innerHTML = red.version_groups.length
      ? `<table><thead><tr><th>Базовое имя</th><th>Версий</th><th>Высвободить</th><th>Файлы</th></tr></thead><tbody>` +
        red.version_groups.map(g => `<tr><td><strong>${escapeHtml(g.base_name)}</strong></td><td>${g.count}</td><td class="mono">${fmtBytes(g.reclaimable_bytes)}</td><td class="mono">${escapeHtml(g.names.join(', '))}</td></tr>`).join('') +
        `</tbody></table>`
      : '<p class="muted">Групп версий одного файла не обнаружено.</p>';
  } else if (state.healthTab === 'dark') {
    box.innerHTML = `<div class="muted" style="margin-bottom:10px;">Средний возраст файлов: ${red.avg_age_days} дн. · Максимальный: ${red.max_age_days} дн.</div>` +
      (red.dark_files.length
        ? `<table><thead><tr><th>Файл</th><th>Размер</th><th>Последний доступ</th></tr></thead><tbody>` +
          red.dark_files.map(f => `<tr><td>${escapeHtml(f.name)}</td><td class="mono">${fmtBytes(f.size)}</td><td class="muted mono">${f.accessed_at}</td></tr>`).join('') +
          `</tbody></table>`
        : '<p class="muted">Неактивных файлов по заданному порогу нет.</p>');
  } else if (state.healthTab === 'retention') {
    const formHtml = isAdmin() ? `
      <div style="display:flex;gap:6px;flex-wrap:wrap;margin-bottom:12px;">
        <input type="text" id="retName" placeholder="Название правила" />
        <input type="text" id="retPat" placeholder=".log,.tmp или *" value="*" style="width:130px;" />
        <input type="number" id="retDays" value="180" style="width:85px;" />
        <select id="retAct"><option value="archive">Архивировать</option><option value="delete">Удалить</option></select>
        <button class="btn btn-primary btn-sm" onclick="createRetention()">+ Правило</button>
      </div>` : '';
    const tbl = state.retentionRules.length
      ? `<table><thead><tr><th>Правило</th><th>Маска</th><th>Дней</th><th>Действие</th><th>Кандидатов</th><th></th></tr></thead><tbody>` +
        state.retentionRules.map(r => `
          <tr>
            <td><strong>${escapeHtml(r.name)}</strong></td>
            <td class="mono">${escapeHtml(r.extension_pattern)}</td>
            <td class="mono">${r.max_inactive_days}</td>
            <td><span class="pill ${r.action === 'delete' ? 'pill-err' : 'pill-warn'}">${r.action}</span></td>
            <td class="mono">${r.candidates_count} (${r.candidates_mb} МБ)</td>
            <td>${isAdmin() ? `<button class="btn btn-ghost btn-sm" onclick="applyRetention(${r.id}, '${r.action}')">Применить</button>` : ''}</td>
          </tr>`).join('') + `</tbody></table>`
      : '<p class="muted">Правила жизненного цикла ещё не созданы.</p>';
    box.innerHTML = formHtml + tbl;
  }
}

if (document.getElementById('btnRecalcMetrics')) {
  document.getElementById('btnRecalcMetrics').addEventListener('click', async () => {
    if (!state.sourceId) return;
    try {
      await api(`/api/analytics/${state.sourceId}/calculate`, {
        method: 'POST',
        body: JSON.stringify({
          dark_days: Number(document.getElementById('inDarkDays').value) || 180,
          cost_per_gb_year: Number(document.getElementById('inCostRub').value) || 24,
          energy_kwh_per_gb_year: Number(document.getElementById('inEnergyKwh').value) || 0.12,
        }),
      });
      toast('Метрики пересчитаны');
      await loadOverview();
    } catch (e) { toast(e.message); }
  });
}

window.createRetention = async function() {
  try {
    await api('/api/retention', {
      method: 'POST',
      body: JSON.stringify({
        name: document.getElementById('retName').value || 'Правило',
        extension_pattern: document.getElementById('retPat').value || '*',
        max_inactive_days: Number(document.getElementById('retDays').value) || 180,
        action: document.getElementById('retAct').value,
      }),
    });
    toast('Правило создано');
    loadHealth();
  } catch (e) { toast(e.message); }
};

window.applyRetention = async function(id, action) {
  if (!confirm(`Применить правило (${action}) к выбранному источнику?`)) return;
  try {
    const res = await api(`/api/retention/${id}/apply`, {
      method: 'POST',
      body: JSON.stringify({ source_id: state.sourceId, confirmed: true }),
    });
    toast(`Обработано: ${res.processed}, ошибок: ${res.failed}`);
    loadOverview();
  } catch (e) { toast(e.message); }
};

// --- Snapshots, Audit & Users ---
async function loadSnapshots() {
  const [bData, aData] = await Promise.all([api('/api/backups'), api('/api/audit')]);
  document.getElementById('backupsTableBody').innerHTML = bData.backups.length
    ? bData.backups.map(b => `
      <tr>
        <td class="mono">#${b.id}</td>
        <td><strong>${escapeHtml(b.source_label)}</strong></td>
        <td><span class="pill ${b.kind === 'full' ? 'pill-accent' : ''}">${b.kind.toUpperCase()}</span></td>
        <td class="mono">${b.parent_backup_id ? `FULL/INC #${b.parent_backup_id} → #${b.id}` : `FULL #${b.id}`}</td>
        <td class="mono">${b.files_count}</td>
        <td class="mono">${fmtBytes(b.size_bytes)}</td>
        <td class="mono"><span class="copy-hash" onclick="copyText('${b.checksum}')">${b.checksum.slice(0, 12)}…</span></td>
        <td><span class="pill ${b.verified ? 'pill-ok' : 'pill-err'}">${b.verified ? '✓ SHA-256 OK' : '✕ Ошибка'}</span></td>
        <td class="muted mono">${b.created_at}</td>
        <td>
          <button class="btn btn-ghost btn-sm" onclick="verifySnap(${b.id})">Проверить</button>
          ${isAdmin() ? `<button class="btn btn-ghost btn-sm" onclick="restoreSnap(${b.id})">Восстановить</button>` : ''}
        </td>
      </tr>`).join('')
    : '<tr><td colspan="10" class="muted">Резервных копий пока нет.</td></tr>';

  document.getElementById('auditTableBody').innerHTML = aData.logs.map(l => `
    <tr>
      <td class="mono">${l.timestamp}</td>
      <td><strong>${escapeHtml(l.username)}</strong></td>
      <td><span class="pill">${escapeHtml(l.action)}</span></td>
      <td class="mono">${escapeHtml(l.object_type)}${l.object_id ? ' #' + l.object_id : ''}</td>
      <td class="muted">${escapeHtml(l.details)}</td>
    </tr>`).join('');

  if (isAdmin() && document.getElementById('usersTableBody')) {
    const uData = await api('/api/users');
    document.getElementById('usersTableBody').innerHTML = uData.users.map(u => `
      <tr>
        <td class="mono">#${u.id}</td>
        <td><strong>${escapeHtml(u.username)}</strong></td>
        <td><span class="pill">${u.role}</span></td>
        <td class="muted mono">${u.created_at}</td>
        <td>${u.id !== window.APP_USER.id
          ? `<button class="btn btn-ghost btn-sm" onclick="toggleRole(${u.id}, '${u.role === 'admin' ? 'auditor' : 'admin'}')">Сделать ${u.role === 'admin' ? 'auditor' : 'admin'}</button>`
          : '<span class="muted">Текущий пользователь</span>'}</td>
      </tr>`).join('');
  }
}

if (document.getElementById('btnCreateBackup')) {
  document.getElementById('btnCreateBackup').addEventListener('click', async () => {
    if (!state.sourceId) return toast('Выберите источник в шапке');
    try {
      const kind = document.getElementById('backupKindSelect').value;
      const b = await api('/api/backups', { method: 'POST', body: JSON.stringify({ source_id: state.sourceId, kind }) });
      toast(`Создана ${b.kind}-копия #${b.id}`);
      loadSnapshots();
    } catch (e) { toast(e.message); }
  });
}

window.verifySnap = async function(id) {
  const r = await api(`/api/backups/${id}/verify`, { method: 'POST' });
  toast(r.verified ? `Копия #${id}: целостность SHA-256 подтверждена` : `Копия #${id}: контрольная сумма повреждена!`);
  loadSnapshots();
};

window.restoreSnap = async function(id) {
  const dir = prompt('Каталог для восстановления (оставьте пустым для восстановления в исходный каталог):', '');
  if (dir === null) return;
  try {
    const r = await api(`/api/backups/${id}/restore`, { method: 'POST', body: JSON.stringify({ target_dir: dir }) });
    toast(`Восстановлено ${r.restored_count} файлов (цепочка: ${r.chain_length})`);
  } catch (e) { toast(e.message); }
};

window.toggleRole = async function(id, role) {
  await api(`/api/users/${id}/role`, { method: 'POST', body: JSON.stringify({ role }) });
  toast('Роль обновлена');
  loadSnapshots();
};

loadOverview();
