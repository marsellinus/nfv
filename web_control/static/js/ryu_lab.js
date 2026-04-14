const refreshLabBtn = document.getElementById('refreshLabBtn');
const autoLabBtn = document.getElementById('autoLabBtn');
const labLogSelect = document.getElementById('labLogSelect');
const labLogOutput = document.getElementById('labLogOutput');
const ryuActionOutput = document.getElementById('ryuActionOutput');

const kpiController = document.getElementById('kpiController');
const kpiMode = document.getElementById('kpiMode');
const kpiTraffic = document.getElementById('kpiTraffic');
const kpiAlerts = document.getElementById('kpiAlerts');
const simAllowed = document.getElementById('simAllowed');
const simBlocked = document.getElementById('simBlocked');
const simUpdated = document.getElementById('simUpdated');
const syncInfo = document.getElementById('syncInfo');
const topologySvg = document.getElementById('topologySvg');

let autoMode = true;
let statusTimer = null;
let logTimer = null;

const POS = {
  ryu: { x: 120, y: 70 },
  s1: { x: 410, y: 155 },
  h1: { x: 130, y: 265 },
  h2: { x: 340, y: 265 },
  h3: { x: 530, y: 265 },
  sim_vnf: { x: 690, y: 90 },
};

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

function drawTopology(topology) {
  const nodes = topology.nodes || [];
  const links = topology.links || [];

  const linkMarkup = links
    .map(([a, b]) => {
      const pa = POS[a];
      const pb = POS[b];
      if (!pa || !pb) return '';
      return `<line x1="${pa.x}" y1="${pa.y}" x2="${pb.x}" y2="${pb.y}" stroke="#8fc8f8" stroke-opacity="0.5" stroke-width="2" />`;
    })
    .join('');

  const nodeMarkup = nodes
    .map((n) => {
      const p = POS[n.id];
      if (!p) return '';
      const fill = n.up ? '#2bd0aa' : '#ff6f6f';
      const typeColor = n.type === 'controller' ? '#f2b640' : '#9ec3e1';
      return `
        <g>
          <circle cx="${p.x}" cy="${p.y}" r="28" fill="#092031" stroke="${typeColor}" stroke-width="2"></circle>
          <circle cx="${p.x + 18}" cy="${p.y - 18}" r="6" fill="${fill}"></circle>
          <text x="${p.x}" y="${p.y + 5}" text-anchor="middle" fill="#ebf4fb" font-size="12" font-family="IBM Plex Mono">${n.id}</text>
          <text x="${p.x}" y="${p.y + 44}" text-anchor="middle" fill="#9ab0c5" font-size="11" font-family="Space Grotesk">${n.label}</text>
        </g>
      `;
    })
    .join('');

  topologySvg.innerHTML = `${linkMarkup}${nodeMarkup}`;
}

function renderStatus(data) {
  const controller = data.controller || {};
  const sim = data.simulator || {};
  const sec = data.security || {};

  kpiController.textContent = controller.running ? `running (${controller.mode})` : 'stopped';
  kpiMode.textContent = sim.mode || 'idle';
  kpiTraffic.textContent = String(sim.traffic_pps || 0);
  kpiAlerts.textContent = String((sec.ddos_detected || 0) + (sec.honeypot_captured || 0));

  simAllowed.textContent = String(sim.allowed || 0);
  simBlocked.textContent = String(sim.blocked || 0);
  simUpdated.textContent = sim.updated_at ? new Date(sim.updated_at).toLocaleTimeString() : '-';
  syncInfo.textContent = `sync: ${new Date().toLocaleTimeString()}`;

  drawTopology(data.topology || {});
}

function formatResult(result) {
  return [
    `ok: ${result.ok}`,
    `action: ${result.action || '-'}`,
    '',
    result.command ? `[command]\n${result.command}\n` : '',
    result.stdout ? `[stdout]\n${result.stdout}\n` : '',
    result.stderr ? `[stderr]\n${result.stderr}` : '',
  ].join('\n');
}

async function refreshLabStatus() {
  try {
    const data = await api('/api/ryu-lab/status');
    renderStatus(data);
  } catch (error) {
    ryuActionOutput.textContent = `Status error: ${error.message}`;
  }
}

async function refreshLabLogs() {
  try {
    const selected = labLogSelect.value;
    const data = await api(`/api/logs/${selected}?limit=150`);
    labLogOutput.textContent = data.lines.length ? data.lines.join('\n') : '(empty log)';
    labLogOutput.scrollTop = labLogOutput.scrollHeight;
  } catch (error) {
    labLogOutput.textContent = `Log error: ${error.message}`;
  }
}

async function runRyuAction(action) {
  ryuActionOutput.textContent = `Running Ryu action: ${action} ...`;
  try {
    const result = await api(`/api/control/${action}`, { method: 'POST' });
    ryuActionOutput.textContent = formatResult(result);
  } catch (error) {
    ryuActionOutput.textContent = `Ryu action failed: ${error.message}`;
  }
  await refreshLabStatus();
  await refreshLabLogs();
}

async function runSimAction(action) {
  ryuActionOutput.textContent = `Running simulator action: ${action} ...`;
  try {
    const result = await api(`/api/simulator/control/${action}`, { method: 'POST' });
    ryuActionOutput.textContent = formatResult(result);
  } catch (error) {
    ryuActionOutput.textContent = `Simulator action failed: ${error.message}`;
  }
  await refreshLabStatus();
  await refreshLabLogs();
}

function setAutoMode(on) {
  autoMode = on;
  autoLabBtn.classList.toggle('off', !on);
  autoLabBtn.textContent = on ? 'Auto: ON' : 'Auto: OFF';

  if (statusTimer) clearInterval(statusTimer);
  if (logTimer) clearInterval(logTimer);

  if (on) {
    statusTimer = setInterval(refreshLabStatus, 5000);
    logTimer = setInterval(refreshLabLogs, 4000);
  }
}

document.querySelectorAll('[data-ryu-action]').forEach((btn) => {
  btn.addEventListener('click', () => runRyuAction(btn.dataset.ryuAction));
});

document.querySelectorAll('[data-sim-action]').forEach((btn) => {
  btn.addEventListener('click', () => runSimAction(btn.dataset.simAction));
});

refreshLabBtn.addEventListener('click', async () => {
  await refreshLabStatus();
  await refreshLabLogs();
});

autoLabBtn.addEventListener('click', () => setAutoMode(!autoMode));
labLogSelect.addEventListener('change', refreshLabLogs);

refreshLabStatus();
refreshLabLogs();
setAutoMode(true);
