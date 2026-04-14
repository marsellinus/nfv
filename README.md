# NFV + SDN (Ryu + Mininet + Docker)

This project demonstrates how to integrate:
- SDN control plane with Ryu (OpenFlow 1.3)
- NFV data plane services using Docker VNFs
- Mininet emulation with Open vSwitch
- Security-oriented automation (DDoS anomaly detection + honeypot redirection)

## Architecture

Service Function Chaining (SFC) target path:

Client -> Firewall VNF -> Load Balancer VNF -> Server

Security path (dynamic mitigation):

Suspicious source -> Honeypot VNF

Main components:
- `controller/ryu_app.py`: custom Ryu app (learning switch, flow install, stats monitor, anomaly detection)
- `topology/mininet_topo.py`: custom Mininet topology + VNF attachment to OVS
- `nfv/firewall`: firewall VNF (HTTP proxy with blocklist)
- `nfv/load_balancer`: load balancer VNF (round robin)
- `nfv/honeypot`: honeypot VNF for suspicious traffic

## Project Tree

```text
controller/
  ryu_app.py
nfv/
  firewall/
    Dockerfile
    firewall.py
  load_balancer/
    Dockerfile
    lb.py
  honeypot/
    Dockerfile
    honeypot.py
scripts/
  start.sh
  stop.sh
  start_dashboard.sh
  stop_dashboard.sh
topology/
  mininet_topo.py
web_control/
  app.py
  templates/
    index.html
  static/
    css/style.css
    js/app.js
docker-compose.yml
README.md
```

## Prerequisites

Install required software on Linux:
- Python 3.10+
- Mininet
- Open vSwitch (with `ovs-docker` utility)
- Docker + Docker Compose plugin
- Optional test tools: `iperf`, `hping3`, `curl`

Example install (Ubuntu/Debian, adjust as needed):

```bash
sudo apt update
sudo apt install -y mininet openvswitch-switch docker.io docker-compose-plugin iperf3 hping3 curl
```

Ryu custom controller is executed with a Python3-compatible Docker image (`nfv-ryu-py3`) built from `controller/Dockerfile`.

`osrg/ryu` is a legacy image (Python2-oriented). You can still opt in with:

```bash
USE_OSRG_RYU=1 ./scripts/start.sh
```

## Run (Step-by-Step)

1. Start the full environment:

```bash
chmod +x scripts/start.sh scripts/stop.sh
./scripts/start.sh
```

`./scripts/start.sh` sekarang juga otomatis menjalankan Web Control Center di `http://127.0.0.1:5050`.

If you want to run only a default Ryu app manually with Docker:

```bash
docker run -it -p 6633:6633 -p 6653:6653 osrg/ryu ryu-manager ryu.app.simple_switch_13
```

2. In Mininet CLI, run base connectivity test:

```bash
h1 ping -c 3 h2
```

3. Test firewall VNF health via chained path:

```bash
h1 curl -s http://10.0.0.10:8080/health
```

4. Test service chain traffic (client through FW -> LB -> backend):

```bash
h1 curl -s http://10.0.0.10:8080/
h1 curl -s http://10.0.0.10:8080/
```

You should see round-robin behavior in `logs/lb_events.jsonl`.

5. Trigger suspicious traffic from attacker host:

```bash
h3 hping3 -S --flood -p 80 10.0.0.2
```

The controller will detect high packet-rate flows and install honeypot redirect rules.

6. Stop attack and inspect logs in another terminal:

```bash
tail -f logs/controller_events.jsonl
```

7. Exit Mininet CLI and clean up:

```bash
./scripts/stop.sh
```

`./scripts/stop.sh` juga otomatis menghentikan Web Control Center.

## Web Control Center

Dashboard web control untuk operasi runtime dan monitoring event tersedia di `web_control/app.py`.

Fitur utama:
- Status controller Ryu + status container VNF
- Tombol kontrol `start/stop` untuk stack VNF dan controller
- Ringkasan event dari log JSONL (`controller`, `firewall`, `lb`, `honeypot`)
- Live log viewer + clear logs

Jalankan dashboard terpisah (opsional):

```bash
chmod +x scripts/start_dashboard.sh scripts/stop_dashboard.sh
./scripts/start_dashboard.sh
```

Lalu buka:

```text
http://127.0.0.1:5050
```

Halaman khusus Ryu topology + 1 VNF simulator:

```text
http://127.0.0.1:5050/ryu-lab
```

Portal sekarang punya navigasi bar antar halaman lab:

```text
http://127.0.0.1:5050/            (Overview)
http://127.0.0.1:5050/ryu-lab     (Ryu Controller + Topology + 1 VNF Simulator)
http://127.0.0.1:5050/vnf-lab     (VNF Operations)
http://127.0.0.1:5050/security-lab (Security Forensics)
```

Fitur pada `ryu-lab`:
- Visual topology (Ryu, OVS, host, dan 1 simulator VNF)
- Kontrol start/stop Ryu controller
- Kontrol simulator mode `start`, `stop`, `normal`, `attack`, `reset`
- Live log viewer untuk stream `controller`, `firewall`, `honeypot`, dan `ryu.log`

Fitur tambahan pada `vnf-lab`:
- User-level access control berdasarkan IP untuk layer `Ryu` dan `VNF firewall`
- Pilih user (`h1/h2/h3`) lalu `allow` atau `deny`
- Policy state tersimpan di `logs/access_policy.json`

Catatan akses Ryu ACL:
- Backend menjalankan `ovs-ofctl` untuk menambah/menghapus flow drop.
- Jika host memerlukan hak sudo, pastikan user dapat menjalankan `ovs-ofctl` tanpa prompt password (misalnya sudoers `NOPASSWD`) agar kontrol dari web berhasil.

Opsional ubah host/port:

```bash
WEB_CONTROL_HOST=0.0.0.0 WEB_CONTROL_PORT=5050 ./scripts/start_dashboard.sh
```

Nonaktifkan auto-start dashboard saat start utama:

```bash
ENABLE_DASHBOARD=0 ./scripts/start.sh
```

## Sample Test Cases

### Functional Tests

- L2 switching:
  - `h1 ping -c 3 h2`
- Firewall blocklist:
  - attacker source is blocked by default (`10.0.0.3`)
  - `h3 curl -s -i http://10.0.0.10:8080/`
- Load balancing:
  - repeated requests from `h1` to firewall endpoint
  - inspect `logs/lb_events.jsonl` for alternating backends

### Performance/Traffic Tests

- Throughput baseline:
  - run server on `h2`:
    - `h2 iperf3 -s -p 5201 &`
  - run client from `h1`:
    - `h1 iperf3 -c 10.0.0.2 -p 5201 -t 10`

### Security Tests

- DDoS-like flood from attacker:
  - `h3 hping3 -S --flood -p 80 10.0.0.2`
- Verify mitigation:
  - inspect `logs/controller_events.jsonl` for `ddos_detected` and `honeypot_redirect`
  - inspect `logs/honeypot_events.jsonl` for captured traffic

## How It Works

1. `EventOFPSwitchFeatures` installs table-miss flow.
2. Packet-in handler learns MAC-to-port mappings and installs L2 flows.
3. Controller periodically requests flow stats (packet and byte counters).
4. If packet-rate exceeds threshold, controller tags flow as suspicious.
5. Suspicious source traffic is redirected via OpenFlow rule rewrites to honeypot.
6. For HTTP demo traffic, controller can install SFC redirection toward firewall VNF.

## Tunable Settings

Environment variables supported by controller:
- `CLIENT_IP`, `SERVER_IP`, `ATTACKER_IP`
- `FIREWALL_IP`, `LB_IP`, `HONEYPOT_IP`
- `DDOS_PPS_THRESHOLD` (default: 200)
- `CONTROLLER_LOG`

VNF environment variables are set in `docker-compose.yml`.

## Notes and Limitations

- This is an educational lab setup, not production NFV orchestration.
- `ovs-docker` must exist for direct OVS attachment of containers.
- Transparent L7 service chaining is approximated for demonstration.
- For larger experiments, consider Containernet and OpenStack/Kubernetes NFV stacks.

## Optional Research Extensions

- Add REST APIs in VNFs for runtime policy updates.
- Add Flask dashboard to visualize flow stats and alerts.
- Add richer anomaly detection (EWMA, entropy, or ML-based).
- Export logs to ELK/OpenSearch for forensic workflows.
