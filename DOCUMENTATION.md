# NFV & SDN Lab Portal - Complete Documentation

## Table of Contents

1. [Project Overview](#project-overview)
2. [System Architecture](#system-architecture)
3. [Portal Navigation](#portal-navigation)
4. [API Reference](#api-reference)
5. [User Guide](#user-guide)
6. [Setup & Deployment](#setup--deployment)
7. [Troubleshooting](#troubleshooting)
8. [File Structure](#file-structure)

---

## Project Overview

This is an integrated **Network Function Virtualization (NFV) & Software-Defined Networking (SDN)** lab platform combining:

- **Mininet**: Network topology simulation
- **Ryu**: OpenFlow SDN controller
- **Docker**: Containerized VNFs (Firewall, Load Balancer, Honeypot)
- **Flask**: Web control portal for management and monitoring
- **OpenFlow/OVS**: Software-defined switching and traffic control

### Key Features

- **Multi-Page Portal**: Overview, Ryu Lab, VNF Lab, Security Lab - all accessible from a unified navigation interface
- **Real-time Monitoring**: View system status, KPIs, and event logs in real-time
- **User-Level Access Control**: Grant/revoke access per user at both Ryu (SDN) and VNF firewall layers
- **Policy Persistence**: Access policies saved to JSON for consistent state across restarts
- **Event Forensics**: Detailed JSONL event logs for each component (controller, firewall, load balancer, honeypot)
- **Responsive Design**: Automatically adapts from mobile to desktop displays

---

## System Architecture

### Component Overview

```
┌─────────────────────────────────────────────────────────┐
│                  Web Control Portal (Flask)              │
│            (http://localhost:5050)                       │
├─────────────────────────────────────────────────────────┤
│  • Overview Dashboard    • Ryu Lab    • VNF Lab           │
│  • Security Lab          • Access Control API            │
├─────────────────────────────────────────────────────────┤
│  API Routes:                                              │
│  /api/status, /api/summary, /api/events, /api/logs       │
│  /api/access/* (users, policy, ryu, vnf)                 │
└─────────────────────────────────────────────────────────┘
           │                    │                    │
           ▼                    ▼                    ▼
    ┌──────────────┐   ┌──────────────┐   ┌──────────────┐
    │  Ryu + OVS   │   │  Firewall    │   │ Load         │
    │  Controller  │   │  VNF (FW)    │   │ Balancer VNF │
    │  Port 6633   │   │  Port 8080   │   │ Port 5001    │
    └──────────────┘   └──────────────┘   └──────────────┘
           │
    ┌──────────────────────────────┐
    │    Mininet Topology          │
    │  h1, h2, h3 (hosts)          │
    │  s1 (software switch)        │
    │  OpenFlow port: 6633         │
    └──────────────────────────────┘
```

### Data Flow: User Access Control

1. **User selects action** (e.g., "Deny h3 on VNF") in web UI
2. **Frontend sends request** to `/api/access/vnf` or `/api/access/ryu`
3. **Backend applies policy**:
   - **VNF Layer**: Docker exec → firewall VNF → add/remove IP from blocklist
   - **Ryu Layer**: Execute `ovs-ofctl` command → add/remove OpenFlow drop rule
4. **Policy persisted** to `logs/access_policy.json`
5. **Events logged** to respective JSONL files (firewall_events.jsonl, controller_events.jsonl)
6. **Frontend refreshes** every 7 seconds to show updated policy state

---

## Portal Navigation

### Overview Page (`/`)

**Purpose**: System status dashboard and real-time monitoring

**Sections**:
- **Status Bar**: Container, Controller, and Firewall health (green=up, red=down)
- **Key Performance Indicators (KPIs)**:
  - Services Running: Count of active Docker containers
  - Active Hosts: Number of connected Mininet hosts
  - Total Events: Cumulative events across all logs
  - Firewall Rules: Current blocked IPs + ports
- **Event Summary Cards**: Aggregated counts from each event log
- **Runtime Logs Terminal**: Live event stream (auto-scrolling, 7-second refresh)

**Responsive Features**:
- Desktop: 2-column layout (hero + KPIs side-by-side)
- Tablet: 1-column stacked layout
- Mobile: Full-width responsive panels

---

### Ryu Lab Page (`/ryu-lab`)

**Purpose**: SDN controller topology visualization and traffic simulation

**Sections**:
- **Topology Display**: Visual representation of Mininet network
- **Flow Rules**: Active OpenFlow rules installed on OVS
- **Traffic Generator**: Simulate flows between hosts
- **Bandwidth Shaper**: Test network constraints (simulated)
- **Controller Status**: Real-time connection health

---

### VNF Lab Page (`/vnf-lab`)

**Purpose**: Virtual Network Function operations and user-level access control

**Sections**:

#### VNF Status Cards
- **Firewall Status**: IP blocklist and port filtering rules
- **Load Balancer Status**: Active backend servers and traffic distribution
- **Honeypot Status**: Detected attacks and session info

#### Access Control Panel (New)
- **User Selector Dropdown**: Lists all available users (h1, h2, h3)
- **Access Control Buttons**:
  - "Allow on Ryu": Permit traffic via SDN controller
  - "Deny on Ryu": Block traffic via OVS drop rule
  - "Allow on VNF": Remove IP from firewall blocklist
  - "Deny on VNF": Add IP to firewall blocklist
- **Policy Display**:
  - Ryu Denied IPs: IPs blocked at SDN layer (via flow rules)
  - VNF Blocked IPs: IPs blocked at firewall layer (runtime)

#### Usage Flow
1. Select a user from dropdown (auto-detects all connected hosts)
2. Click "Deny on VNF" to block that user's traffic at firewall layer
3. Policy immediately applied and persisted to `logs/access_policy.json`
4. Firewall events logged to `logs/firewall_events.jsonl`

---

### Security Lab Page (`/security-lab`)

**Purpose**: Security events forensics and threat analysis

**Sections**:
- **Event Timeline**: Chronological view of all security events
- **Attack Vectors**: Categorized threats by type (port scan, DDoS, malformation)
- **Honeypot Interactions**: Detailed log of attacker interactions with honeypot
- **Correlation Analysis**: Related events grouped together

---

## API Reference

### Status Endpoints

#### `GET /api/status`

Returns overall system health.

**Response:**
```json
{
  "containers": {
    "fw-vnf": "up",
    "lb-vnf": "up",
    "honeypot-vnf": "up",
    "ryu-controller": "up"
  },
  "controller": "connected",
  "firewall": "operational",
  "timestamp": "2026-04-14T10:30:00Z"
}
```

---

#### `GET /api/summary`

Returns aggregated system metrics.

**Response:**
```json
{
  "services_running": 4,
  "active_hosts": 3,
  "total_events": 145,
  "firewall_rules": 2,
  "blocked_ips": ["10.0.0.3"],
  "blocked_ports": []
}
```

---

#### `GET /api/events?type=firewall&limit=50`

Returns recent events from specified log.

**Query Parameters:**
- `type`: `firewall`, `controller`, `lb`, `honeypot` (default: all)
- `limit`: Maximum events to return (default: 100)

**Response:**
```json
{
  "events": [
    {
      "timestamp": "2026-04-14T10:25:00Z",
      "type": "traffic_blocked",
      "source": "10.0.0.3",
      "destination": "10.0.0.1",
      "reason": "IP blocked"
    },
    ...
  ]
}
```

---

#### `GET /api/logs/<filename>`

Raw JSONL event log file content.

**Parameters:**
- `filename`: `controller_events.jsonl`, `firewall_events.jsonl`, `lb_events.jsonl`, `honeypot_events.jsonl`

---

### Access Control Endpoints

#### `GET /api/access/users`

Get list of all available users in topology.

**Response:**
```json
{
  "users": [
    {
      "id": "h1",
      "ip": "10.0.0.1",
      "name": "Client h1"
    },
    {
      "id": "h2",
      "ip": "10.0.0.2",
      "name": "Client h2"
    },
    {
      "id": "h3",
      "ip": "10.0.0.3",
      "name": "Client h3"
    }
  ]
}
```

---

#### `GET /api/access/policy`

Get current access policy state (denied IPs at each layer).

**Response:**
```json
{
  "ryu_denied_ips": ["10.0.0.3"],
  "vnf_blocked_ips": ["10.0.0.3"]
}
```

---

#### `POST /api/access/ryu`

Apply access control rule at Ryu/OVS layer.

**Request Payload:**
```json
{
  "ip": "10.0.0.3",
  "action": "deny"
}
```

**Actions:**
- `deny`: Add drop rule to OVS (traffic blocked)
- `allow`: Remove drop rule from OVS (traffic allowed)

**Response (Success):**
```json
{
  "ok": true,
  "policy": {
    "ryu_denied_ips": ["10.0.0.3"],
    "vnf_blocked_ips": []
  }
}
```

**Response (Permission Error):**
```json
{
  "ok": false,
  "error": "failed to apply Ryu ACL (check ovs-ofctl permissions or run with sudo rights)",
  "stderr": "sudo: a password is required"
}
```

**Note**: Requires `sudo` or NOPASSWD sudoers configuration for `ovs-ofctl` command.

---

#### `POST /api/access/vnf`

Apply access control rule at VNF firewall layer.

**Request Payload:**
```json
{
  "ip": "10.0.0.3",
  "action": "deny"
}
```

**Actions:**
- `deny`: Add IP to firewall blocklist
- `allow`: Remove IP from firewall blocklist

**Response (Success):**
```json
{
  "ok": true,
  "policy": {
    "ryu_denied_ips": [],
    "vnf_blocked_ips": ["10.0.0.3"]
  }
}
```

**Response (Error):**
```json
{
  "ok": false,
  "error": "firewall VNF not responding"
}
```

---

## User Guide

### Starting the Lab

#### Prerequisite Dependencies
```bash
# Install Python dependencies
pip install -r requirements.txt  # Flask, requests, mininet, ryu basics

# Ensure Docker and Docker Compose are installed
docker --version
docker-compose --version

# For Mininet: requires root or proper network capabilities
sudo mn --version
```

#### Launch Full Stack

```bash
# Start all Docker services and Mininet topology
bash scripts/start.sh

# This will:
# 1. Start Docker Compose (Ryu, Firewall, LB, Honeypot containers)
# 2. Initialize Mininet topology
# 3. Connect Mininet to Ryu controller
# 4. Start the Flask web control portal on port 5050
```

#### Verify Services Online
```bash
# Check if all containers are running
docker ps

# Expected output: 4 running containers (fw-vnf, lb-vnf, honeypot-vnf, ryu-controller)

# Test web portal
curl http://localhost:5050
# Should return HTML of Overview page

# Test access control endpoint
curl http://localhost:5050/api/access/users
# Should return JSON list of h1, h2, h3
```

---

### Using VNF Lab Access Control

#### Step 1: Navigate to VNF Lab
Open browser → http://localhost:5050/vnf-lab

#### Step 2: Select User to Manage
- Click "User Selection" dropdown
- Choose a user (e.g., "Client h3")

#### Step 3: Apply Access Rule

**Option A: Block at Firewall Layer (VNF)**
1. Select "Client h3"
2. Click "Deny on VNF" button
3. Status updates: h3's IP (10.0.0.3) added to "VNF Blocked IPs" list
4. Traffic from h3 is now blocked by firewall VNF

**Option B: Block at SDN Layer (Ryu)**
1. Select "Client h3"
2. Click "Deny on Ryu" button
3. Status updates: h3's IP added to "Ryu Denied IPs" list
4. Traffic from h3 is blocked by OVS drop rule (if sudo configured)

#### Step 4: Verify Policy Applied

In Mininet console:
```
mininet> h3 ping h1
# Should see "Destination Host Unreachable" or no response (blocked)

mininet> h3 ping -c 1 10.0.0.1
# Confirms traffic blocked
```

#### Step 5: Restore Access

1. Select same user (h3)
2. Click "Allow on VNF" or "Allow on Ryu"
3. Policy updated, IP removed from blocked list
4. Traffic restored

---

### Monitoring Events

#### View Real-Time Events
- Overview page → "Runtime Logs" terminal section
- Auto-refreshes every 7 seconds
- Shows: timestamp, component, event type, affected IP/port

#### Filter Event Type
- Click filter dropdown (firewall, controller, lb, honeypot)
- Or access raw logs:

```bash
# View firewall events only
curl http://localhost:5050/api/logs/firewall_events.jsonl | jq .

# View controller events
curl http://localhost:5050/api/logs/controller_events.jsonl | jq .

# Last 10 firewall events
curl http://localhost:5050/api/logs/firewall_events.jsonl | tail -10 | jq .
```

---

## Setup & Deployment

### Environment Setup

#### 1. Create Python Virtual Environment
```bash
cd /home/hilian/Documents/nnfv\ dan\ sdn
python3 -m venv .venv
source .venv/bin/activate
```

#### 2. Install Dependencies
```bash
pip install -r requirements.txt
```

#### 3. Configure Docker Compose
Verify `docker-compose.yml` defines 4 services:
- `ryu-controller`: Ryu OpenFlow controller
- `fw-vnf`: Firewall VNF (Flask on port 8080)
- `lb-vnf`: Load Balancer VNF
- `honeypot-vnf`: Honeypot service

---

### Advanced Configuration

#### Ryu ACL Sudoers Setup (Optional)

To enable Ryu access control without password prompt:

```bash
# Edit sudoers file (runs visudo safely)
sudo visudo
```

**Add this line at the end:**
```
%docker ALL=(ALL) NOPASSWD: /usr/bin/ovs-ofctl
```

**Alternative (specific user):**
```
hilian ALL=(ALL) NOPASSWD: /usr/bin/ovs-ofctl
```

**Save and exit** (Ctrl+X in nano, `:wq` in vim)

**Test Ryu ACL now works:**
```bash
curl -X POST http://localhost:5050/api/access/ryu \
  -H 'Content-Type: application/json' \
  -d '{"ip":"10.0.0.3","action":"deny"}'

# Should return success, no password error
```

---

#### Custom Port Configuration

To run web portal on non-default port (e.g., 5051):

```bash
# Option 1: Environment variable
WEB_CONTROL_PORT=5051 python web_control/app.py

# Option 2: Modify scripts/start.sh
# (Change line: WEB_CONTROL_PORT=5050 → WEB_CONTROL_PORT=5051)
```

---

### Deployment Checklist

- [ ] Python dependencies installed (`pip install -r requirements.txt`)
- [ ] Docker daemon running (`sudo systemctl start docker`)
- [ ] Mininet installed and network capabilities verified
- [ ] No port conflicts on 5050 (web), 6633 (Ryu), 8080 (firewall)
- [ ] `logs/` directory exists and is writable
- [ ] Docker Compose file syntax valid (`docker-compose config`)
- [ ] (Optional) Sudoers configured for Ryu ACL
- [ ] Start script executable (`chmod +x scripts/start.sh`)

---

## Troubleshooting

### Common Issues

#### Issue: "Port 5050 already in use"
```bash
# Find process using port 5050
sudo lsof -i :5050

# Kill it
sudo kill -9 <PID>

# Or use different port
WEB_CONTROL_PORT=5051 python web_control/app.py
```

---

#### Issue: Firewall VNF not responding to access control
```bash
# Check if firewall container is running
docker ps | grep fw-vnf

# Check firewall logs
docker logs fw-vnf

# Test firewall endpoint directly
curl http://localhost:8080/admin/policy

# Should return JSON policy
```

---

#### Issue: Ryu access control returns "failed to apply Ryu ACL"

**Cause**: No sudo permission for `ovs-ofctl`

**Solution**:
1. Verify sudoers configuration (see "Ryu ACL Sudoers Setup" above)
2. Test sudo without password:
   ```bash
   sudo -n ovs-ofctl show br0
   # Should work without prompting
   ```
3. If still failing, check `ovs-ofctl` path:
   ```bash
   which ovs-ofctl
   # Update sudoers entry with correct path
   ```

---

#### Issue: Mininet warning "sch_htb: quantum of class"

**Cause**: No longer present - removed in topology optimization

**If still appearing**:
1. Check `topology/mininet_topo.py` doesn't have `TCLink` or `bw=` parameters
2. Verify using default link: `net = Mininet()` (no link= argument)

---

#### Issue: Web portal shows layout broken or text overflow

**Cause**: CSS responsive scaling

**Solution**:
1. Hard refresh browser: Ctrl+Shift+R (or Cmd+Shift+R on Mac)
2. Clear browser cache
3. Check browser window width is at least 320px (mobile minimum)

---

#### Issue: Event logs not updating

**Cause**: Logs not being written by components

**Solution**:
```bash
# Check logs directory
ls -lh logs/

# Expected files (should be growing):
# - controller_events.jsonl
# - firewall_events.jsonl
# - lb_events.jsonl
# - honeypot_events.jsonl
# - access_policy.json (created after first access control action)

# Monitor logs in real-time
tail -f logs/firewall_events.jsonl | jq .

# Check file permissions
chmod 666 logs/*.jsonl
```

---

#### Issue: API endpoint returns 404

**Cause**: Flask route not recognized

**Solution**:
1. Verify Flask app is running: `curl http://localhost:5050/`
2. Check app.py has route decorator: `@app.get("/api/access/users")`
3. Restart Flask: Stop and run `python web_control/app.py` again
4. Check Python syntax: `python -m py_compile web_control/app.py`

---

### Debug Mode

Enable verbose logging:

```bash
# Set Flask debug mode
export FLASK_ENV=development
export FLASK_DEBUG=1
python web_control/app.py

# Now get detailed error messages on stdout
```

View logs directly:
```bash
# Watch all events in real time
tail -f logs/*.jsonl | jq .

# Parse access policy changes
cat logs/access_policy.json | jq .
```

---

## File Structure

### Root Level
```
/home/hilian/Documents/nnfv dan sdn/
├── docker-compose.yml          # Docker service definitions
├── requirements.txt             # Python dependencies
├── README.md                    # Quick start guide
├── DOCUMENTATION.md             # This file
├── h1                           # Mininet netns mount point
├── scripts/
│   ├── start.sh                 # Launch full stack
│   └── stop.sh                  # Shutdown services
├── logs/
│   ├── controller_events.jsonl  # Ryu controller events
│   ├── firewall_events.jsonl    # Firewall VNF events
│   ├── lb_events.jsonl          # Load balancer events
│   ├── honeypot_events.jsonl    # Honeypot events
│   └── access_policy.json       # Access control policy (persisted)
├── topology/
│   └── mininet_topo.py          # Mininet topology definition
├── controller/
│   ├── Dockerfile              # Ryu controller container
│   ├── launch_ryu.py            # Ryu startup script
│   ├── ryu_app.py               # Ryu OpenFlow application
├── nfv/
│   ├── firewall/
│   │   ├── Dockerfile           # Firewall container
│   │   └── firewall.py          # Firewall VNF (Flask app)
│   ├── load_balancer/
│   │   ├── Dockerfile           # LB container
│   │   └── lb.py                # Load balancer VNF
│   └── honeypot/
│       ├── Dockerfile           # Honeypot container
│       └── honeypot.py          # Honeypot service
└── web_control/
    ├── app.py                   # Main Flask control portal (400+ lines)
    ├── templates/
    │   ├── index.html           # Overview page
    │   ├── ryu_lab.html         # SDN lab page
    │   ├── vnf_lab.html         # VNF operations page (access control)
    │   └── security_lab.html    # Security forensics page
    └── static/
        ├── css/
        │   ├── style.css        # Overview + navbar styles (responsive)
        │   ├── ryu_lab.css      # Ryu lab page styles
        │   └── lab_pages.css    # Shared lab page styles (access control UI)
        └── js/
            ├── app.js           # Overview dashboard logic (safe guards)
            ├── ryu_lab.js       # Ryu lab interactivity
            ├── vnf_lab.js       # VNF lab + access control logic
            └── security_lab.js  # Security events visualization
```

### Key Configuration Files

#### `web_control/app.py` - Access Control Configuration
```python
POLICY_FILE = Path(__file__).parent.parent / "logs" / "access_policy.json"

KNOWN_USERS = [
    {"id": "h1", "ip": "10.0.0.1", "name": "Client h1"},
    {"id": "h2", "ip": "10.0.0.2", "name": "Client h2"},
    {"id": "h3", "ip": "10.0.0.3", "name": "Client h3"},
]

IP_RE = r"^(\d{1,3}\.){3}\d{1,3}$"  # Simple IPv4 validation
```

---

## Additional Resources

### Command Reference

#### Start/Stop Services
```bash
# Start everything
bash scripts/start.sh

# Stop everything
bash scripts/stop.sh

# Start web control only (on port 5050)
python web_control/app.py

# Start Mininet topology interactively
sudo mn -c  # cleanup first
sudo python3 topology/mininet_topo.py
```

#### Docker Compose Operations
```bash
# View running containers
docker-compose ps

# View logs
docker-compose logs -f ryu-controller
docker-compose logs -f fw-vnf

# Rebuild images
docker-compose build

# Hard restart
docker-compose down -v
docker-compose up -d
```

#### Access Policy Inspection
```bash
# View current policy persisted to disk
cat logs/access_policy.json | jq .

# View firewall events only
jq 'select(.type=="traffic_blocked")' logs/firewall_events.jsonl

# Count by event type
jq -s 'group_by(.type) | map({type: .[0].type, count: length})' logs/firewall_events.jsonl
```

---

## Contact & Support

For issues or questions:
1. Check the **Troubleshooting** section above
2. Review Flask app logs: `tail -f logs/controller_events.jsonl`
3. Check Docker container logs: `docker-compose logs fw-vnf`
4. Verify network connectivity: `docker network ls`

---

**Last Updated**: April 14, 2026  
**Version**: 1.0 (Access Control & Multi-Page Portal)
