const serviceCardsEl = document.getElementById('serviceCards');
const actionOutputEl = document.getElementById('actionOutput');
const logOutputEl = document.getElementById('logOutput');
const logSelectEl = document.getElementById('logSelect');
const refreshBtn = document.getElementById('refreshBtn');

const kpiRunningEl = document.getElementById('kpiRunning');
const kpiControllerEl = document.getElementById('kpiController');
const kpiFwEl = document.getElementById('kpiFw');
const kpiLbEl = document.getElementById('kpiLb');

const userSelectEl = document.getElementById('userSelect');
const ryuAllowBtn = document.getElementById('ryuAllowBtn');
const ryuDenyBtn = document.getElementById('ryuDenyBtn');
const vnfAllowBtn = document.getElementById('vnfAllowBtn');
const vnfDenyBtn = document.getElementById('vnfDenyBtn');
const ryuPolicyEl = document.getElementById('ryuPolicy');
const vnfPolicyEl = document.getElementById('vnfPolicy');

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

  const rows = [
    { name: 'ryu-controller', state: controller.running ? `running (${controller.mode})` : 'stopped' },
    { name: 'fw-vnf', state: services['fw-vnf']?.state || 'unknown' },
    { name: 'lb-vnf', state: services['lb-vnf']?.state || 'unknown' },
    { name: 'honeypot-vnf', state: services['honeypot-vnf']?.state || 'unknown' },
  ];

  const running = rows.filter((x) => x.state.toLowerCase().includes('running')).length;

  serviceCardsEl.innerHTML = rows
    .map((row) => `<article class="card"><h3>${row.name}</h3><p>${row.state}</p></article>`)
    .join('');

  kpiRunningEl.textContent = `${running}/4`;
  kpiControllerEl.textContent = controller.running ? 'up' : 'down';
  kpiFwEl.textContent = String(data.events?.firewall?.total_recent || 0);
  kpiLbEl.textContent = String(data.events?.lb?.total_recent || 0);
}

async function refreshStatus() {
  try {
    const data = await api('/api/status');
    renderStatus(data);
  } catch (error) {
    actionOutputEl.textContent = `Status error: ${error.message}`;
  }
}

async function refreshUsersAndPolicy() {
  try {
    const usersResp = await api('/api/access/users');
    const users = usersResp.users || [];
    if (!userSelectEl.options.length) {
      userSelectEl.innerHTML = users
        .map((u) => `<option value="${u.ip}">${u.name} (${u.ip})</option>`)
        .join('');
    }

    const policy = await api('/api/access/policy');
    ryuPolicyEl.textContent = (policy.ryu_denied_ips || []).join(', ') || '-';
    vnfPolicyEl.textContent = (policy.vnf_blocked_ips || []).join(', ') || '-';
  } catch (error) {
    actionOutputEl.textContent = `Policy error: ${error.message}`;
  }
}

async function refreshLogs() {
  try {
    const selected = logSelectEl.value;
    const data = await api(`/api/logs/${selected}?limit=150`);
    logOutputEl.textContent = data.lines.length ? data.lines.join('\n') : '(empty log)';
    logOutputEl.scrollTop = logOutputEl.scrollHeight;
  } catch (error) {
    logOutputEl.textContent = `Log error: ${error.message}`;
  }
}

async function runAction(action) {
  actionOutputEl.textContent = `Running ${action}...`;
  try {
    const result = await api(`/api/control/${action}`, { method: 'POST' });
    actionOutputEl.textContent = `ok: ${result.ok}\ncommand: ${result.command || '-'}\n\n${result.stdout || ''}\n${result.stderr || ''}`;
  } catch (error) {
    actionOutputEl.textContent = `Action failed: ${error.message}`;
  }
  await refreshStatus();
  await refreshLogs();
}

async function runAccessAction(layer, action) {
  const ip = userSelectEl.value;
  if (!ip) {
    actionOutputEl.textContent = 'Pilih user/IP dulu.';
    return;
  }

  actionOutputEl.textContent = `Applying ${layer} ${action} for ${ip}...`;
  try {
    const result = await api(`/api/access/${layer}`, {
      method: 'POST',
      body: JSON.stringify({ ip, action }),
    });
    actionOutputEl.textContent = `ok: ${result.ok}\nlayer: ${result.layer}\naction: ${result.action}\nip: ${result.ip}`;
  } catch (error) {
    actionOutputEl.textContent = `Access action failed: ${error.message}`;
  }

  await refreshUsersAndPolicy();
  await refreshStatus();
  await refreshLogs();
}

document.querySelectorAll('[data-action]').forEach((btn) => {
  btn.addEventListener('click', () => runAction(btn.dataset.action));
});

refreshBtn.addEventListener('click', async () => {
  await refreshStatus();
  await refreshLogs();
});

logSelectEl.addEventListener('change', refreshLogs);

ryuAllowBtn.addEventListener('click', () => runAccessAction('ryu', 'allow'));
ryuDenyBtn.addEventListener('click', () => runAccessAction('ryu', 'deny'));
vnfAllowBtn.addEventListener('click', () => runAccessAction('vnf', 'allow'));
vnfDenyBtn.addEventListener('click', () => runAccessAction('vnf', 'deny'));

refreshStatus();
refreshLogs();
refreshUsersAndPolicy();
setInterval(refreshStatus, 5000);
setInterval(refreshLogs, 5000);
setInterval(refreshUsersAndPolicy, 7000);
