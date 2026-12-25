/* Peek 前端：原生 ES Modules + 服务端渲染式字符串模板，无构建工具、无第三方运行时依赖。 */

const CATEGORY_META = {
  model: { label: '模型', en: 'MODELS', index: '01', icon: 'cpu', desc: '通用大模型、研究突破与能力更新' },
  tool: { label: '工具', en: 'TOOLS', index: '02', icon: 'tools', desc: 'AI 产品、编程工具与工作流' },
  open_source: { label: '开源', en: 'OPEN SOURCE', index: '03', icon: 'git-branch', desc: 'GitHub 热门项目与开源发布' },
  industry: { label: '行业', en: 'INDUSTRY', index: '04', icon: 'chart-line', desc: '商业、政策、算力与行业方向' },
};
const CATEGORY_KEYS = Object.keys(CATEGORY_META);
const ICON_SPRITE = '/static/img/icons.svg';

const WINDOW_OPTIONS = [
  { value: '24h', label: '24H', full: '近 24 小时' },
  { value: '72h', label: '3天', full: '近 3 天' },
  { value: '168h', label: '7天', full: '近 7 天' },
  { value: '720h', label: '30天', full: '近 30 天' },
  { value: 'all', label: '全部', full: '全部归档' },
];
const FETCH_WINDOW_OPTIONS = [
  { value: 1, label: '近 1 天' },
  { value: 3, label: '近 3 天' },
  { value: 7, label: '近 7 天（推荐）' },
  { value: 14, label: '近 14 天' },
  { value: 30, label: '近 30 天' },
];
const AUTO_REFRESH_OPTIONS = [
  { value: 0, label: '仅启动时 + 手动同步' },
  { value: 30, label: '每 30 分钟' },
  { value: 60, label: '每 1 小时（推荐）' },
  { value: 180, label: '每 3 小时' },
];
const THEME_LABELS = { auto: '跟随系统', light: '浅色', dark: '深色' };
const VIEW_META = {
  feed: { kicker: 'BRIEFING / 简报', title: '今日速览', placeholder: '搜索标题、摘要或标签', docTitle: '今日速览' },
  cabinet: { kicker: 'CABINET / 收纳柜', title: '资讯收纳柜', placeholder: '搜索当前分类', docTitle: '资讯收纳柜' },
  stars: { kicker: 'CLIPPINGS / 收藏夹', title: '收藏夹', placeholder: '搜索收藏', docTitle: '收藏夹' },
};
const NO_SUMMARY_TEXT = '源站未提供摘要，打开原文查看完整内容。';
const STATUS_LABELS = { ok: '正常', warn: '降级', error: '异常', idle: '待同步' };
const API_KIND_LABELS = { rss: 'RSS', hackernews: 'HN API', github: 'GitHub API' };

function loadStoredTheme() {
  try {
    const value = localStorage.getItem('peek.theme');
    if (value === 'light' || value === 'dark' || value === 'auto') return value;
  } catch (error) {
    /* 本地存储不可用时保持默认自动主题 */
  }
  return 'auto';
}

const state = {
  bootstrap: null,
  view: 'feed',
  window: '72h',
  cabinetCategory: 'all',
  feedSort: 'heat',
  cabinetSort: 'heat',
  query: '',
  items: [],
  total: 0,
  facets: null,
  windowFacets: null,
  loadError: null,
  loadToken: 0,
  refreshing: false,
  refreshingSince: null,
  refreshPollTimer: null,
  translationPollTimer: null,
  translation: null,
  tickerTimer: null,
  bootstrapSyncing: false,
  settingsOpen: false,
  digest: null,
  digestLoading: false,
  selectedId: null,
  selectedItem: null,
  lastFocusBeforeOverlay: null,
  page: 0,
  theme: loadStoredTheme(),
  initialized: false,
};

/* ------------------------------------------------------------------ 基础工具 */

function esc(value) {
  return String(value ?? '')
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#39;');
}

function icon(name, extraClass = '') {
  return `<svg class="icon ${extraClass}" viewBox="0 0 24 24" aria-hidden="true"><use href="${ICON_SPRITE}#i-${name}"></use></svg>`;
}

function pad2(value) {
  return String(value).padStart(2, '0');
}

function padNo(value) {
  return String(value).padStart(4, '0');
}

function parseDate(value) {
  if (!value) return null;
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? null : date;
}

function formatLocal(value) {
  const date = parseDate(value);
  if (!date) return '';
  return `${date.getFullYear()}-${pad2(date.getMonth() + 1)}-${pad2(date.getDate())} ${pad2(date.getHours())}:${pad2(date.getMinutes())}`;
}

function formatShort(value) {
  const date = parseDate(value);
  if (!date) return '';
  return `${pad2(date.getMonth() + 1)}.${pad2(date.getDate())} ${pad2(date.getHours())}:${pad2(date.getMinutes())}`;
}

function timeAgo(value) {
  const date = parseDate(value);
  if (!date) return '';
  const seconds = Math.max(0, (Date.now() - date.getTime()) / 1000);
  if (seconds < 60) return '刚刚';
  if (seconds < 3600) return `${Math.floor(seconds / 60)} 分钟前`;
  if (seconds < 86400) return `${Math.floor(seconds / 3600)} 小时前`;
  if (seconds < 7 * 86400) return `${Math.floor(seconds / 86400)} 天前`;
  const now = new Date();
  if (date.getFullYear() === now.getFullYear()) {
    return `${pad2(date.getMonth() + 1)}.${pad2(date.getDate())}`;
  }
  return `${date.getFullYear()}.${pad2(date.getMonth() + 1)}.${pad2(date.getDate())}`;
}

function formatBytes(bytes) {
  const value = Number(bytes) || 0;
  if (value < 1024) return `${value} B`;
  if (value < 1024 * 1024) return `${(value / 1024).toFixed(0)} KB`;
  return `${(value / (1024 * 1024)).toFixed(1)} MB`;
}

function safeUrl(raw) {
  try {
    const url = new URL(String(raw || ''), window.location.origin);
    if (url.protocol === 'http:' || url.protocol === 'https:') return url.href;
  } catch (error) {
    /* 非法链接不输出到 href */
  }
  return '#';
}

function displayHost(raw) {
  try {
    const url = new URL(String(raw || ''));
    const host = url.hostname.replace(/^www\./, '');
    const tail = url.pathname && url.pathname !== '/' ? url.pathname : '';
    const text = `${host}${tail}`;
    return text.length > 34 ? `${text.slice(0, 33)}…` : text;
  } catch (error) {
    return String(raw || '').slice(0, 34);
  }
}

function windowMeta(value) {
  return WINDOW_OPTIONS.find((item) => item.value === value) || WINDOW_OPTIONS[1];
}

function titleText(item) {
  const zh = String(item.title_zh || '').trim();
  const original = String(item.title || '').trim();
  return zh || original;
}

function originalTitleText(item) {
  const zh = String(item.title_zh || '').trim();
  const original = String(item.title || '').trim();
  return zh && original && zh !== original ? original : '';
}

function summaryText(item) {
  // 优先展示中文概述；后台还在译制或翻译失败时回退源摘要，保证卡片始终有内容
  const zh = String(item.summary_zh || '').trim();
  const original = String(item.summary || '').trim();
  return zh || original || NO_SUMMARY_TEXT;
}

function hasSummaryText(item) {
  return Boolean(String(item.summary_zh || '').trim() || String(item.summary || '').trim());
}

function originalSummaryText(item) {
  const zh = String(item.summary_zh || '').trim();
  const original = String(item.summary || '').trim();
  return zh && original && zh !== original ? original : '';
}

function heatLabel(item) {
  return item.heat_detail?.label || (item.heat_measured ? '实测热度' : '时效估算');
}

function heatBlocksHtml(score) {
  const value = Number(score) || 0;
  const filled = Math.max(1, Math.min(5, Math.round(value / 20)));
  let html = '';
  for (let index = 1; index <= 5; index += 1) {
    html += `<i class="${index <= filled ? 'is-on' : ''}"></i>`;
  }
  return html;
}

function categoryStamp(category, small = false) {
  const meta = CATEGORY_META[category] || CATEGORY_META.industry;
  return `<span class="cat-stamp ${small ? 'cat-stamp--sm' : ''}">${icon(meta.icon)}${esc(meta.label)}</span>`;
}

function findItem(id) {
  return state.items.find((item) => item.id === id) || (state.selectedItem && state.selectedItem.id === id ? state.selectedItem : null);
}

function viewWindowFacets() {
  if (state.windowFacets) return state.windowFacets;
  return {
    total: 0,
    by_category: { model: 0, tool: 0, open_source: 0, industry: 0 },
    high_heat: 0,
    multi_source: 0,
    measured: 0,
    snapshot: 0,
  };
}

/* ------------------------------------------------------------------ API 与提示 */

async function api(path, options = {}) {
  const config = { ...options, headers: { ...(options.headers || {}) } };
  if (options.body && !config.headers['Content-Type']) {
    config.headers['Content-Type'] = 'application/json';
  }
  let response;
  try {
    response = await fetch(path, config);
  } catch (error) {
    throw new Error('无法连接到本机 Peek 服务，请确认启动窗口仍在运行');
  }
  const contentType = response.headers.get('content-type') || '';
  let payload = null;
  if (contentType.includes('application/json')) {
    try {
      payload = await response.json();
    } catch (error) {
      payload = null;
    }
  } else {
    try {
      payload = await response.text();
    } catch (error) {
      payload = null;
    }
  }
  if (!response.ok) {
    let detail = payload && typeof payload === 'object' ? payload.detail || payload.message : '';
    if (Array.isArray(detail)) detail = detail[0]?.msg || '请求参数有误';
    throw new Error(typeof detail === 'string' && detail ? detail : `请求失败（${response.status}）`);
  }
  return payload;
}

function toast(message, iconName = 'info') {
  const root = document.getElementById('toastRoot');
  if (!root) return;
  while (root.children.length >= 3) root.firstElementChild.remove();
  const element = document.createElement('div');
  element.className = 'toast';
  element.setAttribute('role', 'status');
  element.innerHTML = `${icon(iconName)}<span>${esc(message)}</span>`;
  root.appendChild(element);
  window.setTimeout(() => {
    element.classList.add('is-leaving');
    window.setTimeout(() => element.remove(), 220);
  }, 3400);
}

async function copyText(text) {
  try {
    if (navigator.clipboard && window.isSecureContext) {
      await navigator.clipboard.writeText(text);
      return true;
    }
  } catch (error) {
    /* 走下面的兜底复制 */
  }
  const area = document.createElement('textarea');
  area.value = text;
  area.setAttribute('readonly', '');
  area.style.position = 'fixed';
  area.style.left = '-9999px';
  area.style.top = '0';
  document.body.appendChild(area);
  area.select();
  area.setSelectionRange(0, area.value.length);
  let ok = false;
  try {
    ok = document.execCommand('copy');
  } catch (error) {
    ok = false;
  }
  area.remove();
  return ok;
}

/* ------------------------------------------------------------------ 主题与顶栏/侧栏 */

function applyTheme() {
  document.documentElement.dataset.theme = state.theme;
}

function setTheme(value) {
  if (!['auto', 'light', 'dark'].includes(value)) return;
  state.theme = value;
  try {
    localStorage.setItem('peek.theme', value);
  } catch (error) {
    /* 忽略本地存储异常 */
  }
  applyTheme();
  updateChrome();
}

function renderDrawerLinks() {
  const container = document.getElementById('drawerLinks');
  if (!container) return;
  const facets = viewWindowFacets();
  const isCabinet = state.view === 'cabinet';
  const rows = [
    { key: 'all', label: '全部情报', iconName: 'archive', count: facets.total || 0 },
    ...CATEGORY_KEYS.map((key) => ({
      key,
      label: CATEGORY_META[key].label,
      iconName: CATEGORY_META[key].icon,
      count: facets.by_category?.[key] || 0,
    })),
  ];
  if (container.childElementCount === rows.length) {
    rows.forEach(({key, count}, i) => {
      const el = container.children[i];
      el.classList.toggle('is-active', isCabinet && state.cabinetCategory === key);
      if (el.lastElementChild.textContent !== String(count)) el.lastElementChild.textContent = count;
    });
    return;
  }
  container.innerHTML = rows
    .map(
      (row) => `
      <button class="drawer-link ${isCabinet && state.cabinetCategory === row.key ? 'is-active' : ''}" type="button" data-action="open-category" data-category="${row.key}">
        ${icon(row.iconName)}
        <span class="d-label">${esc(row.label)}</span>
        <span class="d-count">${row.count}</span>
      </button>`,
    )
    .join('');
}

function updateChrome() {
  const meta = VIEW_META[state.view] || VIEW_META.feed;
  const topTitle = document.getElementById('topTitle');
  const searchInput = document.getElementById('searchInput');
  const searchClear = document.getElementById('searchClear');
  if (topTitle) topTitle.textContent = meta.title;
  if (searchInput) {
    searchInput.placeholder = meta.placeholder;
    const clearVisible = Boolean(searchInput.value);
    if (searchClear) searchClear.hidden = !clearVisible;
    const box = searchInput.closest('.searchbox');
    if (box) box.classList.toggle('has-value', clearVisible);
  }
  document.title = `${meta.docTitle} · Peek`;

  document.querySelectorAll('.nav-item[data-view]').forEach((item) => {
    const active = item.dataset.view === state.view;
    item.classList.toggle('is-active', active);
    if (active) item.setAttribute('aria-current', 'page');
    else item.removeAttribute('aria-current');
  });
  renderDrawerLinks();

  const starCount = document.getElementById('navStarCount');
  if (starCount) starCount.textContent = String(state.bootstrap?.stats?.starred_items ?? 0);

  // 信源健康卡
  const bs = state.bootstrap;
  const dot = document.getElementById('healthDot');
  const numberEl = document.getElementById('healthNumber');
  const textEl = document.getElementById('healthText');
  const barEl = document.getElementById('healthBar');
  const lastSyncEl = document.getElementById('lastSyncText');
  const sources = bs?.sources || [];
  const stats = bs?.stats || {};
  const total = stats.sources_total ?? sources.length;
  const ok = stats.sources_ok ?? 0;
  const warn = stats.sources_warn ?? 0;
  const errorCount = stats.sources_error ?? 0;
  const idle = stats.sources_idle ?? Math.max(0, total - ok - warn - errorCount);
  const healthy = ok + warn;
  if (numberEl) numberEl.textContent = total ? `${healthy ? healthy : '--'}/${total}` : '--/--';

  let statusClass = 'status-idle';
  let statusText = '等待首次同步';
  if (state.refreshing) {
    statusClass = 'status-busy';
    statusText = healthy ? '同步中…' : '正在同步…';
  } else if (total && healthy === total) {
    if (warn > 0) {
      statusClass = 'status-warn';
      statusText = `${warn} 个信源降级`;
    } else {
      statusClass = 'status-ok';
      statusText = '全部信源在线';
    }
  } else if (healthy > 0) {
    statusClass = 'status-warn';
    statusText = `${errorCount + idle} 个信源待恢复`;
  } else if (bs && total) {
    statusClass = idle === total ? 'status-idle' : 'status-error';
    statusText = idle === total ? '等待首次同步' : '信源暂时不可用';
  }
  if (dot) dot.className = `health-dot ${statusClass}`;
  if (textEl) textEl.textContent = statusText;
  if (barEl) {
    if (!sources.length) {
      barEl.innerHTML = Array.from({ length: 6 }, () => '<span class="health-cell idle"></span>').join('');
    } else {
      barEl.innerHTML = sources
        .map((source) => `<span class="health-cell ${esc(source.status)}" title="${esc(source.name)} · ${STATUS_LABELS[source.status] || source.status}"></span>`)
        .join('');
    }
  }
  if (lastSyncEl) {
    const lastSuccess = stats.last_success_at;
    if (state.refreshing) {
      lastSyncEl.textContent = '正在同步…';
    } else if (lastSuccess) {
      lastSyncEl.textContent = `最近 ${timeAgo(lastSuccess)}`;
      lastSyncEl.title = `最近成功同步：${formatLocal(lastSuccess)}`;
    } else {
      lastSyncEl.textContent = '尚未同步';
      lastSyncEl.removeAttribute('title');
    }
  }

  // 中文译制状态（标题翻译 + 中文概述）
  const translationEl = document.getElementById('translationText');
  const translationCountEl = document.getElementById('translationCount');
  const translationRowEl = document.getElementById('translationRow');
  const translation = bs?.translation || state.translation || {};
  const tTotal = Number(translation.total) || 0;
  const tDone = Number(translation.done) || 0;
  const tPending = Number(translation.pending) || 0;
  const tFailed = Number(translation.failed) || 0;
  if (translationEl) {
    let text = '等待中文译制';
    if (translation.enabled === false) text = '翻译已关闭';
    else if (tTotal === 0) text = '暂无资讯';
    else if (translation.running) text = `中文译制中 · 待译 ${tPending}`;
    else if (tPending > 0) text = `中文译制 · 待译 ${tPending}`;
    else if (tFailed > 0) text = `中文译制 · ${tFailed} 条待补译`;
    else text = '中文标题与概述已就绪';
    translationEl.textContent = text;
  }
  if (translationCountEl) translationCountEl.textContent = tTotal ? `${tDone}/${tTotal}` : '--/--';
  if (translationRowEl) {
    translationRowEl.hidden = !translation.enabled || (!translation.running && !tPending && !tFailed);
    translationRowEl.classList.toggle('is-busy', Boolean(translation.running));
    translationRowEl.title = translation.last_error
      ? `最近翻译提示：${translation.last_error}（原文已保留）`
      : '标题与概述由公开翻译服务自动生成并缓存在本机；原文标题、原文摘要与原文链接保留供核对';
  }

  // 刷新按钮
  const refreshBtn = document.getElementById('refreshBtn');
  const refreshLabel = document.getElementById('refreshLabel');
  if (refreshBtn) {
    refreshBtn.disabled = state.refreshing;
    refreshBtn.classList.toggle('is-busy', state.refreshing);
    refreshBtn.setAttribute('aria-busy', state.refreshing ? 'true' : 'false');
  }
  if (refreshLabel) refreshLabel.textContent = state.refreshing ? '同步中' : '同步';

  // 主题按钮
  const themeLabel = document.getElementById('themeLabel');
  if (themeLabel) themeLabel.textContent = THEME_LABELS[state.theme] || THEME_LABELS.auto;
  document.querySelectorAll('#themeOptions button, #settingsThemes button').forEach((button) => {
    const active = button.dataset.themeValue === state.theme;
    button.classList.toggle('is-active', active);
    button.setAttribute('aria-pressed', active ? 'true' : 'false');
  });
}

/* ------------------------------------------------------------------ 数据加载与同步状态 */

function startRefreshPolling() {
  if (state.refreshPollTimer) return;
  state.refreshPollTimer = window.setInterval(() => {
    if (!state.bootstrapSyncing) syncBootstrap();
  }, 1200);
}

function stopRefreshPolling() {
  if (state.refreshPollTimer) {
    window.clearInterval(state.refreshPollTimer);
    state.refreshPollTimer = null;
  }
}

function startTranslationPolling() {
  if (state.translationPollTimer) return;
  state.translationPollTimer = window.setInterval(() => {
    if (!document.hidden && !state.bootstrapSyncing) syncBootstrap();
  }, 2500);
}

function stopTranslationPolling() {
  if (state.translationPollTimer) {
    window.clearInterval(state.translationPollTimer);
    state.translationPollTimer = null;
  }
}

async function syncBootstrap() {
  if (state.bootstrapSyncing) return;
  state.bootstrapSyncing = true;
  try {
    const data = await api('/api/bootstrap');
    const previous = state.bootstrap;
    const previousRunId = previous?.stats?.last_run?.id || 0;
    const newRunId = data.stats.last_run?.id || 0;
    const previousTranslationDone = Number(previous?.translation?.done ?? -1);
    const wasRefreshing = state.refreshing;
    state.bootstrap = data;
    state.translation = data.translation || null;
    state.refreshing = Boolean(data.refreshing);
    updateChrome();
    const translation = data.translation || {};
    const translationActive = translation.enabled && (translation.running || translation.pending > 0);
    if (translationActive) startTranslationPolling();
    else stopTranslationPolling();
    const syncFinished = !state.refreshing && (wasRefreshing || (previousRunId && newRunId !== previousRunId));
    if (syncFinished) {
      if (wasRefreshing) stopRefreshPolling();
      blocks.clear();
      await afterSyncFinished(data, wasRefreshing);
    } else {
      if (state.refreshing && !state.refreshPollTimer) startRefreshPolling();
      // 后台译制有进展时静默刷新卡片，译文完成后自动替换原文标题/摘要
      const currentDone = Number(translation.done ?? -1);
      if (previous && (previousTranslationDone !== currentDone || previous.stats.starred_items !== data.stats.starred_items || previous.stats.total_items !== data.stats.total_items || previousRunId !== newRunId)) {
        blocks.clear();
        await loadItems();
      }
    }
  } catch (error) {
    /* 静默轮询失败时保留上一次状态，下一轮再试 */
  } finally {
    state.bootstrapSyncing = false;
  }
}

async function afterSyncFinished(data, wasRefreshing) {
  await loadItems();
  // Keep unsaved settings intact during background refresh.
  updateChrome();
  const run = data.stats?.last_run;
  if (!run) return;
  const prefix = wasRefreshing ? '同步完成' : '后台自动同步';
  if (run.status === 'ok') {
    if (wasRefreshing || run.new_count > 0) {
      const merged = run.updated_count ? `，合并更新 ${run.updated_count} 条` : '';
      toast(`${prefix}：新入库 ${run.new_count} 条${merged}`, 'check');
    }
  } else if (run.status === 'partial') {
    toast(`${prefix}：新增 ${run.new_count} 条，${run.errors?.length || 0} 个信源暂时不可用`, 'info');
  } else if (wasRefreshing) {
    toast('这次同步没有成功：信源暂时不可用，柜内原有内容已保留', 'alert');
  }
}

function startTicker() {
  if (state.tickerTimer) window.clearInterval(state.tickerTimer);
  state.tickerTimer = window.setInterval(() => {
    if (!document.hidden && !state.refreshing && !state.bootstrapSyncing) syncBootstrap();
  }, 25000);
}

function clearQuerySilently() {
  state.query = '';
  const input = document.getElementById('searchInput');
  if (input) input.value = '';
  const clearButton = document.getElementById('searchClear');
  if (clearButton) clearButton.hidden = true;
}

// Four pages per block. Only a complete time window can answer local searches.
const PAGE = 24;
const BLOCK = 4 * PAGE;
const blocks = new Map();
let pendingList = null;
const asciiFold = value => value.replace(/[A-Z]/g, ch => ch.toLowerCase());
const searchFields = new WeakMap();

function matches(item, term) {
  if (!searchFields.has(item)) {
    searchFields.set(item, [item.title, item.title_zh, item.summary, item.summary_zh,
      item.source.name, '[' + item.tags.map(tag => JSON.stringify(tag)).join(', ') + ']'].map(v => asciiFold(v || '')));
  }
  return searchFields.get(item).some(value => value.includes(term));
}

function cached(key) {
  const entry = blocks.get(key);
  return entry && performance.now() - entry.at < 60000 ? entry.data : null;
}

function localResults(params) {
  const base = cached(`${params.window}:${params.starred}`);
  if (!base || base.total !== base.items.length) return null;
  const term = asciiFold(params.q);
  const items = base.items.filter(item =>
    (params.category === 'all' || item.category === params.category) && (!term || matches(item, term)));
  if (!params.starred && params.sort !== base.sort) {
    const recent = (a, b) => a.published_at < b.published_at ? 1 : a.published_at > b.published_at ? -1 : 0;
    items.sort((a, b) => params.sort === 'latest'
      ? recent(a, b) || b.heat - a.heat || b.id - a.id
      : b.heat - a.heat || recent(a, b) || b.id - a.id);
  }
  return { items, total: items.length, facets: base.facets };
}

async function loadItems(initial = null) {
  if (!state.initialized) return;
  const token = ++state.loadToken;
  pendingList?.abort();
  pendingList = null;
  const starred = state.view === 'stars';
  const params = {
    window: starred ? 'all' : state.window, starred,
    sort: starred ? 'starred' : state.view === 'feed' ? state.feedSort : state.cabinetSort,
    category: state.view === 'cabinet' ? state.cabinetCategory : 'all',
    q: state.query.trim(), offset: Math.floor(state.page * PAGE / BLOCK) * BLOCK, limit: BLOCK,
  };
  const key = new URLSearchParams(params).toString();
  const view = document.getElementById('view');
  try {
    let data = localResults(params) || cached(key);
    if (!data) {
      pendingList = new AbortController();
      view.setAttribute('aria-busy', 'true');
      data = initial || await api(`/api/items?${key}`, { signal: pendingList.signal });
      if (token !== state.loadToken) return;
      pendingList = null;
      data.sort = params.sort;
      const complete = !params.offset && !params.q && params.category === 'all' && data.total === data.items.length;
      if (blocks.size >= 10) blocks.delete(blocks.keys().next().value);
      blocks.set(complete ? `${params.window}:${starred}` : key, { data, at: performance.now() });
    }
    state.total = data.total;
    if (state.page && state.page * PAGE >= data.total) {
      state.page = Math.max(0, Math.ceil(data.total / PAGE) - 1);
      return loadItems();
    }
    const start = state.page * PAGE - params.offset;
    state.items = data.items.slice(start, start + PAGE);
    state.facets = data.facets;
    state.loadError = null;
    if (!starred) state.windowFacets = data.facets;
    // Keep the current drawer stable while the background list refreshes.
  } catch (error) {
    if (token !== state.loadToken) return;
    pendingList = null;
    state.loadError = error.message || '加载失败';
  }
  view.removeAttribute('aria-busy');
  renderView();
  renderDrawerLinks();
}

/* ------------------------------------------------------------------ 视图操作 */

function setView(view) {
  if (!['feed', 'cabinet', 'stars'].includes(view)) return;
  if (state.selectedId) closeDetail(false);
  state.view = view;
  clearQuerySilently();
  state.page = 0;
  if (view === 'cabinet') state.cabinetCategory = 'all';
  window.scrollTo({ top: 0, behavior: 'auto' });
  updateChrome();
  loadItems();
}

function openCategory(category) {
  const valid = category === 'all' || CATEGORY_KEYS.includes(category);
  if (!valid) return;
  if (state.selectedId) closeDetail(false);
  const changing = state.view !== 'cabinet';
  state.view = 'cabinet';
  state.cabinetCategory = category;
  state.page = 0;
  window.scrollTo(0, 0);
  if (changing) updateChrome();
  loadItems();
}

function setCabinetCategory(category) {
  const valid = category === 'all' || CATEGORY_KEYS.includes(category);
  if (!valid) return;
  state.cabinetCategory = category;
  state.page = 0;
  loadItems();
}

function setWindow(value) {
  if (!WINDOW_OPTIONS.some((item) => item.value === value)) return;
  state.window = value;
  state.page = 0;
  loadItems();
}

function setSort(value) {
  if (!['heat', 'latest'].includes(value)) return;
  state.page = 0;
  if (state.view === 'feed') state.feedSort = value;
  else if (state.view === 'cabinet') state.cabinetSort = value;
  else return;
  loadItems();
}

function clearSearch() {
  clearQuerySilently();
  state.page = 0;
  const input = document.getElementById('searchInput');
  if (input) input.focus();
  loadItems();
}

function goToPage(page) {
  state.page = page;
  window.scrollTo(0, 0);
  loadItems();
}

async function triggerRefresh() {
  if (state.refreshing) {
    toast('正在同步中，请稍候');
    return;
  }
  try {
    const result = await api('/api/refresh', { method: 'POST' });
    state.refreshing = true;
    updateChrome();
    startRefreshPolling();
    if (!result.started) toast(result.reason || '正在同步中，请稍候', 'reload');
    else toast('已开始同步公开信源，通常需要 10–20 秒', 'reload');
  } catch (error) {
    toast(`启动同步失败：${error.message}`, 'alert');
  }
}

/* ------------------------------------------------------------------ 渲染：今日速览 */

function windowButtons(active) {
  return `<div class="segmented" role="group" aria-label="时间范围">
    ${WINDOW_OPTIONS.map(
      (item) =>
        `<button type="button" class="${item.value === active ? 'is-active' : ''}" data-action="set-window" data-window="${item.value}" aria-pressed="${item.value === active}" title="${esc(item.full)}">${esc(item.label)}</button>`,
    ).join('')}
  </div>`;
}

function sortButtons(active) {
  return `<div class="segmented" role="group" aria-label="排序方式">
    <button type="button" class="${active === 'heat' ? 'is-active' : ''}" data-action="set-sort" data-sort="heat" aria-pressed="${active === 'heat'}">热度</button>
    <button type="button" class="${active === 'latest' ? 'is-active' : ''}" data-action="set-sort" data-sort="latest" aria-pressed="${active === 'latest'}">最新</button>
  </div>`;
}

function renderEmptyState({ iconName = 'folder', title, text, actions = '' }) {
  return `<div class="empty-state">
    <span class="empty-icon">${icon(iconName)}</span>
    <h3>${esc(title)}</h3>
    <p>${esc(text)}</p>
    ${actions ? `<div class="empty-actions">${actions}</div>` : ''}
  </div>`;
}

function renderFatal(message) {
  return `<div class="fatal-card">
    ${icon('alert')}
    <h2>档案柜暂时没打开</h2>
    <p>${esc(message || '本机服务没有响应，请稍后重试。')}</p>
    <button class="btn btn--primary" type="button" data-action="retry-init">${icon('reload')}重新连接</button>
  </div>`;
}

function computePicks(items) {
  const picks = [];
  for (const category of CATEGORY_KEYS) {
    const bucket = items
      .filter((item) => item.category === category)
      .sort((a, b) => (Number(b.heat) || 0) - (Number(a.heat) || 0) || String(b.published_at).localeCompare(String(a.published_at)));
    if (bucket[0]) picks.push(bucket[0]);
  }
  return picks.sort((a, b) => (Number(b.heat) || 0) - (Number(a.heat) || 0));
}

function renderStory(item, layout = 'row', rank = 0) {
  const title = titleText(item);
  const score = Math.round(item.heat);
  const label = item.starred ? '取消收藏' : '收藏';
  const summary = hasSummaryText(item) ? summaryText(item) : '';
  const showSummary = layout !== 'pick' && summary && summary !== title && !/^点击查看原文\s*>?$/.test(summary);
  const source = item.source.name.split(' · ')[0];
  const mixed = state.facets?.snapshot !== state.facets?.total;
  return `<article class="story ${layout}" data-action="detail" data-id="${item.id}">
    ${rank ? `<span class="rank" aria-hidden="true">${pad2(rank)}</span>` : ''}
    <div class="story-body">
      <div class="byline">
        ${categoryStamp(item.category, true)}
        <span title="${esc(item.source.name)}">${esc(source)}</span>
        <time title="${esc(formatLocal(item.published_at))}">${esc(timeAgo(item.published_at))}</time>
        ${item.is_snapshot && mixed ? '<span>快照</span>' : ''}
        ${item.ref_count > 1 ? `<span class="refs">${item.ref_count} 源</span>` : ''}
      </div>
      <h3><button data-action="detail" data-id="${item.id}" title="${esc(title)}">${esc(title)}</button></h3>
      ${showSummary ? `<p>${esc(summary)}</p>` : ''}
    </div>
    <div class="story-actions">
      <span class="score ${score >= 75 ? 'hot' : ''}" title="热度 ${score}/100 · ${esc(heatLabel(item))}" aria-label="热度 ${score}，${esc(heatLabel(item))}">${icon('chart-line')}${score}</span>
      ${layout === 'tile' ? `<button data-action="copy-citation" data-id="${item.id}" aria-label="复制引用" title="复制引用">${icon('copy')}</button>` : ''}
      <a href="${esc(safeUrl(item.url))}" target="_blank" rel="noopener noreferrer" aria-label="阅读原文" title="阅读原文">${icon('external')}</a>
      <button data-action="toggle-star" data-id="${item.id}" aria-pressed="${item.starred}" aria-label="${label}" title="${label}">${icon('star')}</button>
    </div>
  </article>`;
}

function toolbar() {
  const stars = state.view === 'stars';
  const cabinet = state.view === 'cabinet';
  const category = state.cabinetCategory;
  const filters = cabinet ? `<div class="categories" role="group" aria-label="分类">
    ${['all', ...CATEGORY_KEYS].map(key => `<button data-action="set-category" data-category="${key}"
      aria-pressed="${category === key}">${CATEGORY_META[key]?.label || '全部'}</button>`).join('')}
  </div>` : '';
  const facets = state.facets;
  const snapshot = facets?.snapshot > 0 && facets.snapshot === facets.total;
  const note = snapshot ? '内置快照' : stars ? '按收藏时间' : '';
  const info = facets ? `共 ${facets.total} 条 · 高热 ${facets.high_heat} 条 · 多源 ${facets.multi_source} 条` : '';
  return `${filters}<div class="controls">
    ${stars ? '' : windowButtons(state.window) + sortButtons(cabinet ? state.cabinetSort : state.feedSort)}
    <span class="scope" title="${info}">${note ? note + ' · ' : ''}${state.total} 条</span>
    <button class="btn btn--primary brief" data-action="open-digest" ${state.total ? '' : 'disabled'}>${icon('copy')}${state.query ? '结果简报' : stars ? '收藏简报' : '生成简报'}</button>
  </div>`;
}

function renderStories() {
  if (!state.items.length) {
    if (state.query) return renderEmptyState({
      iconName: 'search', title: '没有匹配的资讯', text: `试试其他关键词，或清除“${state.query}”。`,
      actions: '<button class="btn" data-action="clear-search">清空搜索</button>',
    });
    if (state.view === 'stars') return renderEmptyState({
      iconName: 'star', title: '还没有收藏', text: '点资讯旁的星标，留作选题。',
      actions: '<button class="btn" data-action="nav" data-view="feed">浏览资讯</button>',
    });
    return renderEmptyState({
      iconName: 'archive', title: '暂无资讯', text: '试试其他分类或时间范围。',
      actions: `<button class="btn" data-action="refresh">同步</button>
        ${state.window !== 'all' ? '<button class="btn" data-action="set-window" data-window="all">所有时间</button>' : ''}
        ${state.view === 'cabinet' && state.cabinetCategory !== 'all' ? '<button class="btn" data-action="set-category" data-category="all">全部分类</button>' : ''}`,
    });
  }
  if (state.view !== 'feed') return `<div class="tiles">${state.items.map(item => renderStory(item, 'tile')).join('')}</div>`;

  const picks = !state.query && state.feedSort === 'heat' ? computePicks(state.items) : [];
  const rest = state.items.filter(item => !picks.includes(item));
  let html = '';
  if (picks.length) {
    html = `<section class="highlights">
      <h2>${state.total > PAGE ? '本页精选' : '本期精选'}</h2>
      <div class="spotlight ${picks.length < 2 ? 'solo' : ''}">
        ${renderStory(picks[0], 'lead')}
        ${picks.length > 1 ? `<div class="runners">${picks.slice(1).map((item,i) => renderStory(item,'pick',i+2)).join('')}</div>` : ''}
      </div></section>`;
  }
  if (rest.length) html += `<section class="stream">
    <h2>${state.query ? '搜索结果' : state.feedSort === 'latest' ? '最新动态' : '更多动态'}</h2>
    ${rest.map(item => renderStory(item)).join('')}</section>`;
  return html;
}

// Reuse a few recently visited pages. Never reuse nodes across refreshed data or star changes.
const recentViews = new Map();
function renderView() {
  const container = document.getElementById('view');
  if (state.loadError) {
    recentViews.clear();
    container.innerHTML = renderFatal(state.loadError);
    return;
  }
  const pages = Math.ceil(state.total / PAGE);
  const pager = pages <= 1 ? '' : `<nav class="pager" aria-label="翻页">
    <button class="btn" data-action="page" data-page="${state.page-1}" ${state.page ? '' : 'disabled'}>上一页</button>
    <span>${state.page+1} / ${pages}</span>
    <button class="btn" data-action="page" data-page="${state.page+1}" ${state.page+1 >= pages ? 'disabled' : ''}>下一页</button>
  </nav>`;
  const focused = document.activeElement;
  const keep = container.contains(focused) && focused.dataset.action;
  const key = [state.view, state.window, state.cabinetCategory, state.feedSort, state.cabinetSort, state.page].join('/');
  const saved = recentViews.get(key);
  if (!state.query && saved?.facets === state.facets) {
    if (container.firstElementChild === saved.nodes[0]) return;
    container.replaceChildren(...saved.nodes);
  } else {
    container.innerHTML = toolbar() + '<div class="results">' + renderStories() + pager + '</div>';
    if (!state.query) {
      if (recentViews.size >= 6) recentViews.delete(recentViews.keys().next().value);
      recentViews.set(key, { facets: state.facets, nodes: Array.from(container.children) });
    }
  }
  container.classList.toggle('searching', Boolean(state.query));
  if (keep) {
    const replacement = Array.from(container.querySelectorAll('[data-action]')).find(el =>
      Object.keys(focused.dataset).every(key => focused.dataset[key] === el.dataset[key]));
    (replacement || container).focus({ preventScroll: true });
  }
}

/* ------------------------------------------------------------------ 详情抽屉、设置与简报 */

function updateBodyLock() {
  const locked = Boolean(state.settingsOpen || state.digest || state.selectedId);
  document.body.classList.toggle('no-scroll', locked);
}

function rememberFocus() {
  if (document.activeElement instanceof HTMLElement) state.lastFocusBeforeOverlay = document.activeElement;
}

function restoreFocus() {
  const previous = state.lastFocusBeforeOverlay;
  state.lastFocusBeforeOverlay = null;
  if (previous && document.contains(previous) && typeof previous.focus === 'function') {
    window.requestAnimationFrame(() => previous.focus({ preventScroll: true }));
  }
}

function refRoleLabel(ref) {
  if (ref.role === 'discussion') return '社区讨论与热度';
  if (ref.role === 'also_on') return '补充佐证';
  return '原文出处';
}

function heatMetricChips(item) {
  const detail = item.heat_detail || {};
  const chips = [];
  if (detail.points != null) chips.push(`点赞 ${detail.points}`);
  if (detail.comments != null) chips.push(`评论 ${detail.comments}`);
  if (detail.stars != null) chips.push(`Stars ${detail.stars}`);
  if (detail.velocity != null) chips.push(`日均涨星 ${detail.velocity}`);
  if (detail.forks != null) chips.push(`Forks ${detail.forks}`);
  if (detail.language) chips.push(`语言 ${detail.language}`);
  if (detail.freshness != null) chips.push(`时效系数 ${detail.freshness}`);
  if (detail.source_weight != null) chips.push(`信源权重 ${detail.source_weight}`);
  if (detail.corroboration_bonus) chips.push(`多源加成 +${detail.corroboration_bonus}`);
  return chips.map((text) => `<span class="metric-chip">${esc(text)}</span>`).join('');
}

function renderDetailDrawer(item) {
  const hasSummary = hasSummaryText(item);
  const originalTitle = originalTitleText(item);
  const originalSummary = originalSummaryText(item);
  const translationReady = Boolean(String(item.title_zh || '').trim() || String(item.summary_zh || '').trim());
  const overviewLabel = translationReady ? '摘要 · 机器翻译'
    : item.translation_status === 'failed' && state.translation?.enabled ? '原文摘要 · 待补译' : '摘要';
  const refs = Array.isArray(item.refs) && item.refs.length
    ? item.refs
    : [{ source_id: item.source.id, source_name: item.source.name, url: item.url, role: 'primary' }];
  const tags = (item.tags || []).map((tag) => `<span class="tag">#${esc(tag)}</span>`).join('');
  const refCountTag = Number(item.ref_count) >= 2 ? `<span class="tag">${item.ref_count} 源佐证</span>` : '';
  const detail = item.heat_detail || {};
  const estimated = !item.heat_measured;
  const heatNote = estimated
    ? 'RSS 没有公开互动数据，因此这里标注为「时效估算」：由发布时间与信源权重计算，多源佐证会加成，仅作选题参考。'
    : '由公开互动数据直接计算，属于可核对的实测热度；数值越高表示社区或开发者关注度越高。';
  const refsHtml = refs
    .map(
      (ref) => `<li>
        <div>
          <strong>${esc(ref.source_name || '来源')}</strong>
          <span>${esc(refRoleLabel(ref))}</span>
        </div>
        <a href="${esc(safeUrl(ref.url))}" target="_blank" rel="noopener noreferrer" title="${esc(ref.url)}">${esc(displayHost(ref.url))} ${icon('external')}</a>
      </li>`,
    )
    .join('');
  const sourceLineParts = [`<strong>${esc(item.source.name)}</strong>`];
  if (item.author) sourceLineParts.push(esc(item.author));
  sourceLineParts.push(esc(formatLocal(item.published_at)));
  sourceLineParts.push(esc(timeAgo(item.published_at)));

  return `<div class="modal-backdrop" data-action="close-drawer"></div>
  <aside class="detail-drawer" role="dialog" aria-modal="true" aria-labelledby="detailTitle">
    <div class="drawer-bar">
      <strong>资讯详情</strong>
      <button class="icon-btn" type="button" data-action="close-drawer" aria-label="关闭详情" title="关闭 (Esc)">${icon('close')}</button>
    </div>
    <div class="detail-scroll">
      <div class="detail-meta">
        ${categoryStamp(item.category)}
        ${item.is_snapshot ? '<span class="badge badge--dashed">内置快照</span>' : ''}
        <span class="file-no">#${padNo(item.id)}</span>
      </div>
      <h2 class="detail-title" id="detailTitle">${esc(titleText(item))}</h2>
      ${originalTitle ? `<p class="detail-original-title" lang="en"><span>ORIGINAL</span>${esc(originalTitle)}</p>` : ''}
      <div class="detail-source-line">${sourceLineParts.join(' · ')}</div>
      <div class="detail-overview-head">
        <span class="detail-overview-label">${esc(overviewLabel)}</span>

      </div>
      <p class="detail-summary ${hasSummary ? '' : 'is-empty'}">${esc(summaryText(item))}</p>
      ${state.translation?.enabled && item.translation_status === 'failed' && !translationReady ? '<p class="translation-failed-note">翻译服务暂时不可用，原文内容已完整保留，稍后会自动重试；也可以在设置里手动补译。</p>' : ''}
      ${originalSummary ? `<details class="original-summary"><summary>查看原文摘要</summary><p lang="en">${esc(originalSummary)}</p></details>` : ''}
      ${tags || refCountTag ? `<div class="detail-tags">${tags}${refCountTag}</div>` : ''}

      <section class="detail-panel" aria-label="热度依据">
        <div class="panel-head">
          <span>热度依据</span>
          <span>${esc(heatLabel(item))}${item.ref_count >= 2 ? ` · ${item.ref_count} 源佐证` : ''}</span>
        </div>
        <div class="heat-display">
          <strong>${Math.round(Number(item.heat) || 0)} / 100</strong>
          <span class="heat-blocks" aria-hidden="true">${heatBlocksHtml(item.heat)}</span>
        </div>
        <details><summary>计算方式</summary><p class="heat-basis">${esc(detail.basis || '按公开数据估算')}。${esc(heatNote)}</p></details>
        ${heatMetricChips(item) ? `<div class="metric-chips">${heatMetricChips(item)}</div>` : ''}
      </section>

      <section class="detail-panel" aria-label="来源与佐证">
        <div class="panel-head">
          <span>来源与佐证</span>
          <span>${refs.length} 个来源链接</span>
        </div>
        <ul class="ref-list">${refsHtml}</ul>

      </section>

      <div class="detail-actions">
        <a class="btn btn--primary" href="${esc(safeUrl(item.url))}" target="_blank" rel="noopener noreferrer">阅读原文 ${icon('external')}</a>
        <button class="btn" type="button" data-action="toggle-star" aria-pressed="${item.starred}" aria-label="${item.starred ? '取消收藏' : '收藏'}" data-id="${item.id}">${icon('star')}${item.starred ? '已收藏' : '收藏'}</button>
        <button class="btn" type="button" data-action="copy-citation" data-id="${item.id}">${icon('copy')}复制引用</button>
      </div>
      <p class="fineprint detail-stamp">归档时间 ${esc(formatLocal(item.fetched_at))}</p>
    </div>
  </aside>`;
}

// Let the closing layer finish without blocking the next action or stealing focus.
function replaceLayer(root, html) {
  const layer = root.lastElementChild;
  if (html || !layer || matchMedia('(prefers-reduced-motion: reduce)').matches) {
    root.innerHTML = html;
    return;
  }
  layer.inert = true;
  const backdrop = root.firstElementChild;
  backdrop.inert = true;
  const drawer = layer.classList.contains('detail-drawer');
  const timing = { duration: 145, easing: 'ease-out', fill: 'forwards' };
  backdrop.animate({ opacity: 0 }, timing);
  const exit = layer.animate({
    transform: drawer ? 'translateX(36px)' : 'translate(-50%, calc(-50% + 10px))', opacity: 0,
  }, timing);
  exit.onfinish = () => {
    if (root.lastElementChild === layer) root.replaceChildren();
  };
}

function renderDrawer() {
  const root = document.getElementById('drawerRoot');
  if (!root) return;
  const item = state.selectedId ? findItem(state.selectedId) : null;
  replaceLayer(root, item ? renderDetailDrawer(item) : '');
}

function openDetail(id) {
  const item = findItem(id);
  if (!item) return;
  if (state.settingsOpen || state.digest) {
    state.settingsOpen = false;
    state.digest = null;
    renderOverlay();
  }
  rememberFocus();
  state.selectedId = id;
  state.selectedItem = item;
  renderDrawer();
  updateBodyLock();
  window.requestAnimationFrame(() => {
    const button = document.querySelector('.detail-drawer .drawer-bar .icon-btn');
    if (button) button.focus({ preventScroll: true });
  });
}

function closeDetail(restore = true) {
  state.selectedId = null;
  state.selectedItem = null;
  renderDrawer();
  updateBodyLock();
  if (restore) restoreFocus();
  else state.lastFocusBeforeOverlay = null;
}

function optionTags(options, selected) {
  return options
    .map((option) => `<option value="${esc(option.value)}" ${String(option.value) === String(selected) ? 'selected' : ''}>${esc(option.label)}</option>`)
    .join('');
}

function renderSettingsModal() {
  const bs = state.bootstrap;
  const settings = bs?.settings || { fetch_window_days: 7, default_window: '72h', auto_refresh_minutes: 60, github_token_configured: false };
  const stats = bs?.stats || {};
  const translation = bs?.translation || state.translation || {};
  const tTotal = Number(translation.total) || 0;
  const tDone = Number(translation.done) || 0;
  const tPending = Number(translation.pending) || 0;
  const tFailed = Number(translation.failed) || 0;
  const tRemaining = Math.max(0, tTotal - tDone);
  const sources = bs?.sources || [];
  const statusCounts = { ok: 0, warn: 0, error: 0, idle: 0 };
  sources.forEach((source) => {
    statusCounts[source.status] = (statusCounts[source.status] || 0) + 1;
  });
  const defaultWindowOptions = WINDOW_OPTIONS.map((item) => ({ value: item.value, label: item.full }));
  const sourceRows = sources
    .map((source) => {
      const stateLabel = STATUS_LABELS[source.status] || source.status;
      const meta = `${API_KIND_LABELS[source.kind] || source.kind} · ${source.item_count} 条 · ${source.latency_ms} ms`;
      return `<li>
        <span class="source-status status-${esc(source.status)}">${esc(stateLabel)}</span>
        <div class="source-info">
          <strong>${esc(source.name)}</strong>
          <small>${esc(source.description)}</small>
          ${source.last_error ? `<em class="source-error">${esc(source.last_error)}</em>` : ''}
        </div>
        <div class="source-meta">
          <span>${esc(meta)}</span>
          <a href="${esc(safeUrl(source.homepage))}" target="_blank" rel="noopener noreferrer">信源主页 ↗</a>
        </div>
      </li>`;
    })
    .join('');

  return `<div class="modal-backdrop" data-action="close-settings"></div>
  <section class="modal settings-modal" role="dialog" aria-modal="true" aria-labelledby="settingsTitle">
    <div class="modal-head">
      <div>

        <h2 id="settingsTitle">设置</h2>
      </div>
      <button class="icon-btn" type="button" data-action="close-settings" aria-label="关闭设置" title="关闭 (Esc)">${icon('close')}</button>
    </div>
    <div class="modal-body">
      <form class="settings-form" id="settingsForm">
        <label class="field">
          <span class="field-label">默认展示时间窗</span>
          <select name="default_window">${optionTags(defaultWindowOptions, settings.default_window)}</select>
          <small>可在列表中切换。</small>
        </label>
        <label class="field">
          <span class="field-label">每次抓取回溯范围</span>
          <select name="fetch_window_days">${optionTags(FETCH_WINDOW_OPTIONS, settings.fetch_window_days)}</select>
          <small>扩大范围后自动补抓。</small>
        </label>
        <label class="field">
          <span class="field-label">自动同步间隔</span>
          <select name="auto_refresh_minutes">${optionTags(AUTO_REFRESH_OPTIONS, settings.auto_refresh_minutes)}</select>
          <small>仅运行期间生效。</small>
        </label>
        <div class="form-actions">
          <button class="btn btn--primary" type="submit">${icon('check')}保存设置</button>
          <span class="form-hint">设置与归档只保存在本机</span>
        </div>
      </form>

      <div class="settings-grid">
        <section class="settings-card">
          <div class="panel-head"><span>本机档案</span><span>SQLite · 仅本机</span></div>
          <div class="stat-grid">
            <div><strong>${Number(stats.total_items) || 0}</strong><span>总归档</span></div>
            <div><strong>${Number(stats.starred_items) || 0}</strong><span>已收藏</span></div>
            <div><strong>${Number(stats.live_items) || 0}</strong><span>实时条目</span></div>
            <div><strong>${esc(formatBytes(stats.db_bytes))}</strong><span>占用空间</span></div>
          </div>
          <p class="fineprint path-line">${esc(bs?.data_dir || '')}${bs?.data_dir ? '/peek.db' : 'data/peek.db'}</p>
          <p class="fineprint translation-explain"><strong>中文翻译 ${translation.enabled ? `${tDone}/${tTotal}` : '已关闭'}</strong> · 启用后，仅将标题和摘要发给公共翻译服务，译文保存在本机。${translation.running ? ' 当前正在后台译制。' : ''}${translation.enabled && tFailed > 0 ? ` 有 ${tFailed} 条暂未译出，稍后自动重试。` : ''}</p>
          <div class="inline-actions">
            <button class="btn btn--small" type="button" data-action="export-json">${icon('download')}导出全部归档 (JSON)</button>
            ${translation.enabled && tRemaining > 0 ? `<button class="btn btn--small" type="button" data-action="retry-translation">${icon('reload')}补译未完成条目</button>` : ''}
          </div>
        </section>
        <section class="settings-card">
          <div class="panel-head"><span>外观</span></div>
          <div class="inline-actions" id="settingsThemes">
            ${Object.entries(THEME_LABELS).map(([value,label]) => `<button type="button" class="btn btn--small" data-action="theme" data-theme-value="${value}" aria-pressed="${value === state.theme}">${label}</button>`).join('')}
          </div>
          <details><summary>查看计算方式</summary>
          <ul class="explain-list">
            <li><strong>HN 实测：</strong>18 + 12·log10(赞+1) + 9·log10(评+1)，封顶 100。</li>
            <li><strong>GitHub 实测：</strong>26 + 10·log10(星+1) + 13·log10(日均涨星+1)，封顶 100。</li>
            <li><strong>RSS 时效估算：</strong>48 + 16×时效系数 + 信源权重；多源佐证每多一源 +5（封顶 +12）。</li>
          </ul>
          <p class="fineprint">没有公开互动数据的 RSS 不伪装成实测，统一标注为「时效估算」，只作选题参考。</p></details>
        </section>
      </div>

      <section class="sources-panel">
        <div class="panel-head">
          <span>信源清单 · 共 ${sources.length} 个</span>
          <span>${statusCounts.ok} 正常 · ${statusCounts.warn} 降级 · ${statusCounts.error} 异常 · ${statusCounts.idle} 待同步</span>
        </div>
        <ul class="source-list">${sourceRows}</ul>
        <p class="fineprint">Peek 只读取公开发布的 RSS / Atom 与官方 API，不绕过登录、付费墙或反爬策略。当前 GitHub API：${settings.github_token_configured ? '已通过环境变量配置 Token' : '匿名访问（可在启动前设置 GITHUB_TOKEN 提高额度）'}。</p>
      </section>
    </div>
  </section>`;
}

function renderDigestModal() {
  const digest = state.digest;
  const win = windowMeta(digest.window);
  const categoryLabel = digest.category === 'all' ? '全部柜格' : CATEGORY_META[digest.category]?.label || digest.category;
  return `<div class="modal-backdrop" data-action="close-digest"></div>
  <section class="modal modal--digest" role="dialog" aria-modal="true" aria-labelledby="digestTitle">
    <div class="modal-head">
      <div>

        <h2 id="digestTitle">简报预览</h2>
      </div>
      <button class="icon-btn" type="button" data-action="close-digest" aria-label="关闭简报" title="关闭 (Esc)">${icon('close')}</button>
    </div>
    <div class="modal-body">
      <div class="digest-meta">
        <span>${esc(win.full)} · ${esc(digest.scope || categoryLabel)} · 精选 ${digest.count} 条</span>
        <span>Markdown · 含中文标题与概述、原文链接与热度依据</span>
      </div>
      <textarea class="digest-text" id="digestText" readonly spellcheck="false" aria-label="简报 Markdown 内容">${esc(digest.markdown)}</textarea>
      <div class="digest-actions">
        <button class="btn" type="button" data-action="close-digest">先不用</button>
        <button class="btn" type="button" data-action="download-digest" data-filename="${esc(digest.filename)}">${icon('download')}下载 .md</button>
        <button class="btn btn--primary" type="button" data-action="copy-digest-text">${icon('copy')}复制 Markdown</button>
      </div>

    </div>
  </section>`;
}

function renderOverlay() {
  const root = document.getElementById('overlayRoot');
  if (!root) return;
  let html = '';
  if (state.digest) html += renderDigestModal();
  else if (state.settingsOpen) html += renderSettingsModal();
  replaceLayer(root, html);
}

function openSettings() {
  rememberFocus();
  if (state.selectedId) closeDetail(false);
  state.digest = null;
  state.settingsOpen = true;
  renderOverlay();
  updateBodyLock();
  window.requestAnimationFrame(() => {
    const button = document.querySelector('.settings-modal .modal-head .icon-btn');
    if (button) button.focus({ preventScroll: true });
  });
}

function closeSettings() {
  state.settingsOpen = false;
  renderOverlay();
  updateBodyLock();
  restoreFocus();
}

async function openDigest() {
  if (state.digestLoading) return;
  if (pendingList) return toast('正在更新结果，请稍后再试');
  const token = state.loadToken;
  state.digestLoading = true;
  try {
    const win = state.view === 'stars' ? 'all' : state.window;
    const category = state.view === 'cabinet' ? state.cabinetCategory : 'all';
    const params = new URLSearchParams({ window: win, category, q: state.query, starred: state.view === 'stars', limit: 12 });
    const data = await api(`/api/digest?${params}`);
    if (state.loadToken !== token || state.settingsOpen || state.selectedId) return;
    rememberFocus();
    state.settingsOpen = false;
    state.digest = data;
    renderOverlay();
    updateBodyLock();
    window.requestAnimationFrame(() => {
      const button = document.querySelector('.modal--digest .modal-head .icon-btn');
      if (button) button.focus({ preventScroll: true });
    });
  } catch (error) {
    toast(`生成简报失败：${error.message}`, 'alert');
  } finally {
    state.digestLoading = false;
  }
}

function closeDigest() {
  state.digest = null;
  renderOverlay();
  updateBodyLock();
  restoreFocus();
}

async function copyDigestMarkdown() {
  const text = state.digest?.markdown || document.getElementById('digestText')?.value || '';
  if (!text) return;
  const ok = await copyText(text);
  toast(ok ? '本期简报已复制为 Markdown，可直接粘贴使用' : '复制失败，请在文本框里手动全选复制', ok ? 'check' : 'alert');
}

function downloadDigest() {
  if (!state.digest) return;
  const blob = new Blob([state.digest.markdown], { type: 'text/markdown;charset=utf-8' });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement('a');
  anchor.href = url;
  anchor.download = state.digest.filename || 'peek-brief.md';
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  toast(`已下载 ${state.digest.filename}`, 'download');
}

async function exportJson() {
  try {
    const response = await fetch('/api/export');
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const blob = await response.blob();
    const disposition = response.headers.get('content-disposition') || '';
    const match = disposition.match(/filename="([^"]+)"/);
    const filename = match ? match[1] : 'peek-archive.json';
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement('a');
    anchor.href = url;
    anchor.download = filename;
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    toast('已导出全部归档（JSON，含中文标题与概述、原文链接与热度依据）', 'download');
  } catch (error) {
    toast(`导出失败：${error.message}`, 'alert');
  }
}

/* ------------------------------------------------------------------ 收藏、引用与设置保存 */

function updateBootstrapStarCount(delta) {
  if (!state.bootstrap?.stats || !delta) return;
  state.bootstrap.stats.starred_items = Math.max(0, (Number(state.bootstrap.stats.starred_items) || 0) + delta);
}

const savingStars = new Set();

function paintStar(id, starred) {
  document.querySelectorAll(`[data-action="toggle-star"][data-id="${id}"]`).forEach(button => {
    const label = starred ? '取消收藏' : '收藏';
    if (starred && button.getAttribute('aria-pressed') !== 'true') {
      button.classList.add('just-saved');
      button.addEventListener('animationend', () => button.classList.remove('just-saved'), { once: true });
    }
    button.setAttribute('aria-pressed', starred);
    button.setAttribute('aria-label', label);
    button.title = label;
    if (button.closest('.detail-actions')) button.innerHTML = icon('star') + (starred ? '已收藏' : '收藏');
  });
}

async function toggleStar(id) {
  const item = findItem(id);
  if (!item || savingStars.has(id)) return;
  recentViews.clear();
  savingStars.add(id);
  const next = !item.starred;
  paintStar(id, next);
  try {
    const result = await api(`/api/items/${id}/star`, { method: 'PATCH', body: JSON.stringify({ starred: next }) });
    const updated = result.item;
    updateBootstrapStarCount(next ? 1 : -1);
    for (const [key, { data }] of blocks) {
      if (data.sort === 'starred') blocks.delete(key);
      else {
        const stored = data.items.find(entry => entry.id === id);
        if (stored) Object.assign(stored, updated);
      }
    }
    Object.assign(item, updated);
    if (state.selectedId === id) state.selectedItem = updated;
    document.getElementById('navStarCount').textContent = state.bootstrap.stats.starred_items;
    paintStar(id, updated.starred);
    if (state.view === 'stars' || pendingList) await loadItems();
    toast(next ? '已收藏' : '已取消收藏', next ? 'star' : 'check');
  } catch (error) {
    paintStar(id, !next);
    toast(`收藏失败：${error.message}`, 'alert');
  } finally {
    recentViews.clear();
    savingStars.delete(id);
  }
}

async function copyCitation(id) {
  const item = findItem(id);
  if (!item) return;
  const extra = Number(item.ref_count) >= 2 ? `；另有 ${item.ref_count - 1} 个来源佐证，详见本机档案` : '';
  const zhTitle = titleText(item);
  const originalTitle = originalTitleText(item);
  const titlePart = originalTitle ? `${zhTitle}（原题：${originalTitle}）` : zhTitle;
  const lines = [`《${titlePart}》`];
  if (hasSummaryText(item)) lines.push(`概述：${summaryText(item)}`);
  lines.push(`来源：${item.source.name}｜发布时间：${formatLocal(item.published_at)}${extra}`);
  lines.push(`原文：${item.url}`);
  const ok = await copyText(lines.join('\n'));
  toast(ok ? '引用已复制（中文标题 + 概述 + 来源 + 原文链接）' : '复制失败，请打开详情手动选择复制', ok ? 'check' : 'alert');
}

async function retryTranslation() {
  try {
    const result = await api('/api/translate/retry', { method: 'POST' });
    if (result.pending > 0) {
      startTranslationPolling();
      toast(`已重新排入中文译制队列（待译 ${result.pending} 条），后台会自动处理`, 'reload');
    } else {
      toast('没有需要补译的条目', 'check');
    }
    await syncBootstrap();
  } catch (error) {
    toast(`补译失败：${error.message}`, 'alert');
  }
}

async function saveSettings(form) {
  const formData = new FormData(form);
  const body = {
    default_window: String(formData.get('default_window') || '72h'),
    fetch_window_days: Number(formData.get('fetch_window_days')),
    auto_refresh_minutes: Number(formData.get('auto_refresh_minutes')),
  };
  const submitButton = form.querySelector('button[type="submit"]');
  if (submitButton) submitButton.disabled = true;
  try {
    const result = await api('/api/settings', { method: 'PUT', body: JSON.stringify(body) });
    const previousWindow = state.window;
    state.bootstrap = result.bootstrap;
    state.refreshing = Boolean(result.bootstrap.refreshing);
    state.window = body.default_window;
    state.settingsOpen = false;
    renderOverlay();
    updateBodyLock();
    restoreFocus();
    blocks.clear();
    updateChrome();
    if (state.view !== 'stars') {
      if (state.window !== previousWindow) {
        state.page = 0;
      }
      await loadItems();
    }
    if (result.refresh_started) {
      startRefreshPolling();
      toast('设置已保存，正在按新的抓取范围补抓资讯', 'reload');
    } else {
      toast('设置已保存', 'check');
    }
  } catch (error) {
    toast(`保存失败：${error.message}`, 'alert');
    if (submitButton) submitButton.disabled = false;
  }
}

/* ------------------------------------------------------------------ 初始化与事件绑定 */

async function initApp() {
  blocks.clear();
  state.initialized = false;
  stopRefreshPolling();
  stopTranslationPolling();
  if (state.tickerTimer) {
    window.clearInterval(state.tickerTimer);
    state.tickerTimer = null;
  }
  state.page = 0;
  state.view = 'feed';
  state.cabinetCategory = 'all';
  state.feedSort = 'heat';
  state.cabinetSort = 'heat';
  clearQuerySilently();
  state.items = [];
  state.total = 0;
  state.facets = null;
  state.windowFacets = null;
  state.selectedId = null;
  state.selectedItem = null;
  state.settingsOpen = false;
  state.digest = null;
  state.loadError = null;
  state.bootstrap = null;
  state.translation = null;
  applyTheme();
  const template = document.getElementById('heroArtTemplate');
  const art = document.querySelector('.side-spacer');
  if (template && art && !art.children.length) art.append(template.content.cloneNode(true));
  const viewElement = document.getElementById('view');
  if (viewElement) {
    recentViews.clear();
    viewElement.innerHTML = `<div class="initial-loading" role="status"><span class="pixel-spinner" aria-hidden="true"></span><span>正在打开档案柜…</span></div>`;
  }
  updateChrome();

  // /items resolves the stored default window when none is supplied.
  const firstPage = api(`/api/items?limit=${BLOCK}`).catch(() => null);
  try {
    const data = await api('/api/bootstrap');
    state.bootstrap = data;
    state.translation = data.translation || null;
    state.refreshing = Boolean(data.refreshing);
    if (data.translation?.enabled && (data.translation.running || data.translation.pending > 0)) startTranslationPolling();
    const preferred = data.settings?.default_window;
    state.window = WINDOW_OPTIONS.some((item) => item.value === preferred) ? preferred : '72h';
  } catch (error) {
    if (viewElement) viewElement.innerHTML = renderFatal(error.message);
    updateChrome();
    return;
  }

  updateChrome();
  const initial = await firstPage;
  state.initialized = true;
  await loadItems(initial?.window === state.window && state.view === 'feed' && !state.query && state.feedSort === 'heat' ? initial : null);
  if (state.refreshing) startRefreshPolling();
  startTicker();
}

function focusSearch() {
  const input = document.getElementById('searchInput');
  if (!input) return;
  input.focus();
  input.select();
}

function isTypingTarget(target) {
  if (!(target instanceof Element)) return false;
  if (target.closest('input, textarea, select, [contenteditable="true"]')) return true;
  return false;
}

function focusableIn(container) {
  return Array.from(
    container.querySelectorAll('a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'),
  ).filter((element) => element.getClientRects().length > 0);
}

function handleGlobalKeydown(event) {
  const layer = document.querySelector('[role="dialog"]:not([inert])');
  if (event.key === 'Tab' && layer) {
    const focusable = focusableIn(layer);
    if (!focusable.length) {
      event.preventDefault();
      return;
    }
    const first = focusable[0];
    const last = focusable[focusable.length - 1];
    const active = document.activeElement;
    if (!layer.contains(active)) {
      event.preventDefault();
      first.focus();
    } else if (event.shiftKey && active === first) {
      event.preventDefault();
      last.focus();
    } else if (!event.shiftKey && active === last) {
      event.preventDefault();
      first.focus();
    }
    return;
  }

  if (event.key === 'Escape') {
    if (state.digest) {
      closeDigest();
      event.preventDefault();
    } else if (state.settingsOpen) {
      closeSettings();
      event.preventDefault();
    } else if (state.selectedId) {
      closeDetail();
      event.preventDefault();
    } else if (document.activeElement === document.getElementById('searchInput') && document.getElementById('searchInput').value) {
      clearSearch();
      event.preventDefault();
    }
    return;
  }

  if (event.key === '/' && !isTypingTarget(event.target) && !layer) {
    event.preventDefault();
    focusSearch();
  }
}

function handleDelegatedClick(event) {
  const target = event.target;
  if (!(target instanceof Element)) return;

  // 普通外链（包括卡片里的“原文”链接）优先放行，不触发卡片的详情动作。
  const anchor = target.closest('a[href]');
  if (anchor && !anchor.hasAttribute('data-action')) return;

  const actionElement = target.closest('[data-action]');
  if (!actionElement) return;
  const action = actionElement.dataset.action;

  if (anchor) event.preventDefault();

  switch (action) {
    case 'nav':
      setView(actionElement.dataset.view);
      break;
    case 'open-category':
      openCategory(actionElement.dataset.category);
      break;
    case 'set-category':
      setCabinetCategory(actionElement.dataset.category);
      break;
    case 'set-window':
      setWindow(actionElement.dataset.window);
      break;
    case 'set-sort':
      setSort(actionElement.dataset.sort);
      break;
    case 'refresh':
      triggerRefresh();
      break;
    case 'page':
      goToPage(Number(actionElement.dataset.page));
      break;
    case 'toggle-star':
      event.preventDefault();
      event.stopPropagation();
      toggleStar(Number(actionElement.dataset.id));
      break;
    case 'detail':
      openDetail(Number(actionElement.dataset.id));
      break;
    case 'close-drawer':
      closeDetail();
      break;
    case 'copy-citation':
      event.preventDefault();
      event.stopPropagation();
      copyCitation(Number(actionElement.dataset.id));
      break;
    case 'open-settings':
      openSettings();
      break;
    case 'close-settings':
      closeSettings();
      break;
    case 'open-digest':
      openDigest();
      break;
    case 'close-digest':
      closeDigest();
      break;
    case 'copy-digest-text':
      copyDigestMarkdown();
      break;
    case 'download-digest':
      downloadDigest();
      break;
    case 'export-json':
      exportJson();
      break;
    case 'retry-translation':
      retryTranslation();
      break;
    case 'theme':
      setTheme(actionElement.dataset.themeValue);
      break;
    case 'clear-search':
      clearSearch();
      break;
    case 'retry-init':
      initApp();
      break;
    default:
      break;
  }
}

function bindEvents() {
  const searchInput = document.getElementById('searchInput');
  if (searchInput) {
    const search = event => {
      if (event.isComposing) return;
      const value = searchInput.value;
      const clearButton = document.getElementById('searchClear');
      if (clearButton) clearButton.hidden = !value;
      const box = searchInput.closest('.searchbox');
      if (box) box.classList.toggle('has-value', Boolean(value));
      if (state.query === value.trim()) return;
      state.query = value.trim();
      state.page = 0;
      window.scrollTo(0, 0);
      loadItems();
    };
    searchInput.addEventListener('input', search);
    searchInput.addEventListener('compositionend', search);
  }

  document.addEventListener('click', handleDelegatedClick);
  document.addEventListener('keydown', handleGlobalKeydown);
  document.addEventListener('submit', (event) => {
    if (event.target instanceof HTMLFormElement && event.target.id === 'settingsForm') {
      event.preventDefault();
      saveSettings(event.target);
    }
  });
  document.addEventListener('visibilitychange', () => {
    if (!document.hidden && state.initialized && !state.refreshing && !state.bootstrapSyncing) {
      syncBootstrap();
    }
  });
}

bindEvents();
initApp();