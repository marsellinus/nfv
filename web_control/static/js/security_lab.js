const summaryCardsEl = document.getElementById('summaryCards');
const actionOutputEl = document.getElementById('actionOutput');
const logOutputEl = document.getElementById('logOutput');
const logSelectEl = document.getElementById('logSelect');
const refreshBtn = document.getElementById('refreshBtn');

const kpiDdosEl = document.getElementById('kpiDdos');
const kpiHoneypotEl = document.getElementById('kpiHoneypot');
const kpiBlockedEl = document.getElementById('kpiBlocked');
const kpiSyncEl = document.getElementById('kpiSync');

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

function renderSecurity(data) {
  const events = data.events || {};
  const controllerCounts = events.controller?.event_counts || {};
  const firewallCounts = events.firewall?.event_counts || {};
  const honeypotCounts = events.honeypot?.event_counts || {};

  const ddos = controllerCounts.ddos_detected || 0;
  const redirects = controllerCounts.honeypot_redirect || 0;
  const blocked = firewallCounts.blocked || 0;
  const captured = honeypotCounts.captured || 0;

  kpiDdosEl.textContent = String(ddos);
  kpiHoneypotEl.textContent = String(captured);
  kpiBlockedEl.textContent = String(blocked);
  kpiSyncEl.textContent = new Date().toLocaleTimeString();

  const rows = [
    { label: 'DDoS detections', value: ddos },
    { label: 'Honeypot redirects', value: redirects },
    { label: 'Firewall blocked', value: blocked },
    { label: 'Honeypot captured', value: captured },
  ];

  summaryCardsEl.innerHTML = rows
    .map((row) => `<article class="card"><h3>${row.label}</h3><p>${row.value}</p></article>`)
    .join('');
}

async function refreshSecurity() {
  try {
    const data = await api('/api/status');
    renderSecurity(data);
  } catch (error) {
    actionOutputEl.textContent = `Status error: ${error.message}`;
  }
}

async function refreshLogs() {
  try {
    const selected = logSelectEl.value;
    const data = await api(`/api/logs/${selected}?limit=170`);
    logOutputEl.textContent = data.lines.length ? data.lines.join('\n') : '(empty log)';
    logOutputEl.scrollTop = logOutputEl.scrollHeight;
  } catch (error) {
    logOutputEl.textContent = `Log error: ${error.message}`;
  }
}

async function runSimAction(action) {
  actionOutputEl.textContent = `Running simulator action: ${action} ...`;
  try {
    const result = await api(`/api/simulator/control/${action}`, { method: 'POST' });
    actionOutputEl.textContent = `ok: ${result.ok}\naction: ${result.action}\nmode: ${result.simulator?.mode || '-'}\npps: ${result.simulator?.traffic_pps || 0}`;
  } catch (error) {
    actionOutputEl.textContent = `Action failed: ${error.message}`;
  }
  await refreshSecurity();
  await refreshLogs();
}

document.querySelectorAll('[data-sim-action]').forEach((btn) => {
  btn.addEventListener('click', () => runSimAction(btn.dataset.simAction));
});

refreshBtn.addEventListener('click', async () => {
  await refreshSecurity();
  await refreshLogs();
});

logSelectEl.addEventListener('change', refreshLogs);

refreshSecurity();
refreshLogs();
setInterval(refreshSecurity, 5000);
setInterval(refreshLogs, 5000);
