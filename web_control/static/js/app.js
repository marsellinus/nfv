const statusCardsEl = document.getElementById('statusCards');
const eventSummaryEl = document.getElementById('eventSummary');
const actionOutputEl = document.getElementById('actionOutput');
const logOutputEl = document.getElementById('logOutput');
const logSelectEl = document.getElementById('logSelect');
const logFilterEl = document.getElementById('logFilter');
const refreshBtn = document.getElementById('refreshBtn');
const clearLogsBtn = document.getElementById('clearLogsBtn');
const autoRefreshBtn = document.getElementById('autoRefreshBtn');

const kpiServicesUpEl = document.getElementById('kpiServicesUp');
const kpiAlertsEl = document.getElementById('kpiAlerts');
const kpiLogSourceEl = document.getElementById('kpiLogSource');
const kpiLastSyncEl = document.getElementById('kpiLastSync');

let autoRefreshEnabled = true;
let statusTimer = null;
let logTimer = null;
let lastLogs = [];

const isDashboardPage = Boolean(
  statusCardsEl &&
  eventSummaryEl &&
  actionOutputEl &&
  logOutputEl &&
  logSelectEl &&
  logFilterEl &&
  refreshBtn &&
  clearLogsBtn &&
  autoRefreshBtn &&
  kpiServicesUpEl &&
  kpiAlertsEl &&
  kpiLogSourceEl &&
  kpiLastSyncEl
);

if (!isDashboardPage) {
  console.warn('Dashboard elements not found. app.js initialization skipped.');
} else {

function escapeHtml(text) {
  return String(text)
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#39;');
}

async function api(path, options = {}) {
  const response = await fetch(path, {
    headers: { 'Content-Type': 'application/json' },
    ...options,
  });
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(payload.error || payload.stderr || `Request failed (${response.status})`);
  }
  return payload;
}

function renderStatus(data) {
  const controller = data.controller || {};
  const services = data.services || {};

  const rows = [];
  rows.push({
    title: 'Ryu Controller',
    state: controller.running ? `running (${controller.mode || 'unknown'})` : 'stopped',
    healthy: !!controller.running,
  });

  ['fw-vnf', 'lb-vnf', 'honeypot-vnf'].forEach((name) => {
    const item = services[name] || { state: 'unknown', healthy: false };
    rows.push({
      title: name,
      state: item.state || 'unknown',
      healthy: !!item.healthy,
    });
  });

  const upCount = rows.filter((row) => row.healthy).length;

  statusCardsEl.innerHTML = rows
    .map((row) => {
      return `
        <article class="card ${row.healthy ? 'ok' : 'bad'}">
          <h3>${escapeHtml(row.title)}</h3>
          <p class="state">${escapeHtml(row.state)}</p>
          <span class="status-pill">${row.healthy ? 'healthy' : 'degraded'}</span>
          <span class="dot"></span>
        </article>
      `;
    })
    .join('');

  kpiServicesUpEl.textContent = `${upCount}/${rows.length}`;
}

function renderEvents(events) {
  const keys = ['controller', 'firewall', 'lb', 'honeypot'];
  let alertCount = 0;

  eventSummaryEl.innerHTML = keys
    .map((name) => {
      const item = events[name] || { total_recent: 0, event_counts: {} };
      alertCount += (item.event_counts.ddos_detected || 0) + (item.event_counts.honeypot_redirect || 0);
      const countText = Object.entries(item.event_counts || {})
        .sort((a, b) => b[1] - a[1])
        .map(([event, count]) => `${event}: ${count}`)
        .join('\n') || 'no events';
      return `
        <article class="event-card">
          <h3>${escapeHtml(name)}</h3>
          <p class="small">Recent rows: ${item.total_recent || 0}</p>
          <pre>${escapeHtml(countText)}</pre>
        </article>
      `;
    })
    .join('');

  kpiAlertsEl.textContent = String(alertCount);
}

function formatActionOutput(result) {
  const lines = [
    `ok: ${result.ok}`,
    `command: ${result.command || '-'}`,
    `exit code: ${result.code ?? '-'}`,
    '',
    '[stdout]',
    result.stdout || '-',
    '',
    '[stderr]',
    result.stderr || '-',
  ];
  return lines.join('\n');
}

async function refreshStatus() {
  try {
    const data = await api('/api/status');
    renderStatus(data);
    renderEvents(data.events || {});
    kpiLastSyncEl.textContent = new Date().toLocaleTimeString();
  } catch (error) {
    actionOutputEl.textContent = `Status refresh error: ${error.message}`;
  }
}

function renderLogsFromCache() {
  const filter = (logFilterEl.value || '').toLowerCase().trim();
  const lines = filter
    ? lastLogs.filter((line) => line.toLowerCase().includes(filter))
    : lastLogs;
  logOutputEl.textContent = lines.length ? lines.join('\n') : '(empty log)';
  logOutputEl.scrollTop = logOutputEl.scrollHeight;
}

async function refreshLogs() {
  const name = logSelectEl.value;
  try {
    const data = await api(`/api/logs/${name}?limit=120`);
    lastLogs = data.lines || [];
    renderLogsFromCache();
    kpiLogSourceEl.textContent = name;
  } catch (error) {
    logOutputEl.textContent = `Log load error: ${error.message}`;
  }
}

async function runAction(action) {
  actionOutputEl.textContent = `Running action: ${action} ...`;
  try {
    const result = await api(`/api/control/${action}`, { method: 'POST' });
    actionOutputEl.textContent = formatActionOutput(result);
  } catch (error) {
    actionOutputEl.textContent = `Action failed: ${error.message}`;
  }
  await refreshStatus();
  await refreshLogs();
}

document.querySelectorAll('[data-action]').forEach((btn) => {
  btn.addEventListener('click', () => runAction(btn.dataset.action));
});

clearLogsBtn.addEventListener('click', async () => {
  try {
    await api('/api/logs/clear', { method: 'POST' });
    actionOutputEl.textContent = 'All logs cleared.';
  } catch (error) {
    actionOutputEl.textContent = `Clear logs failed: ${error.message}`;
  }
  await refreshLogs();
  await refreshStatus();
});

refreshBtn.addEventListener('click', async () => {
  await refreshStatus();
  await refreshLogs();
});

logSelectEl.addEventListener('change', refreshLogs);
logFilterEl.addEventListener('input', renderLogsFromCache);

function setAutoRefreshState(enabled) {
  autoRefreshEnabled = enabled;
  autoRefreshBtn.classList.toggle('off', !enabled);
  autoRefreshBtn.textContent = enabled ? 'Auto: ON' : 'Auto: OFF';

  if (statusTimer) {
    clearInterval(statusTimer);
    statusTimer = null;
  }
  if (logTimer) {
    clearInterval(logTimer);
    logTimer = null;
  }

  if (enabled) {
    statusTimer = setInterval(refreshStatus, 5000);
    logTimer = setInterval(refreshLogs, 4000);
  }
}

autoRefreshBtn.addEventListener('click', () => {
  setAutoRefreshState(!autoRefreshEnabled);
});

refreshStatus();
refreshLogs();
setAutoRefreshState(true);
}
