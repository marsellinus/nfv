#!/usr/bin/env python3
"""Custom Mininet topology for SDN + NFV demo.

Topology:
- 1 OVS switch (s1)
- 3 hosts: client, server, attacker
- Optional Docker VNFs attached to s1 via ovs-docker
"""

from __future__ import annotations

import argparse
import subprocess

from mininet.cli import CLI
from mininet.log import info, setLogLevel
from mininet.net import Mininet
from mininet.node import OVSSwitch, RemoteController


def run(cmd: str):
    info(f"*** cmd: {cmd}\n")
    subprocess.run(cmd, shell=True, check=False)


def attach_vnf(switch_name: str, container: str, iface: str, ip_cidr: str):
    """Attach a Docker container NIC to OVS using ovs-docker utility."""
    run(f"ovs-docker add-port {switch_name} {iface} {container} --ipaddress={ip_cidr}")


def detach_vnf(switch_name: str, iface: str, container: str):
    run(f"ovs-docker del-port {switch_name} {iface} {container}")


def build_topology(controller_ip: str, controller_port: int, with_vnfs: bool):
    net = Mininet(controller=RemoteController, switch=OVSSwitch, autoSetMacs=True)

    c0 = net.addController("c0", controller=RemoteController, ip=controller_ip, port=controller_port)
    s1 = net.addSwitch("s1", protocols="OpenFlow13")

    h1 = net.addHost("h1", ip="10.0.0.1/24")
    h2 = net.addHost("h2", ip="10.0.0.2/24")
    h3 = net.addHost("h3", ip="10.0.0.3/24")

    # Keep default link characteristics to avoid noisy sch_htb quantum warnings
    # from tc at higher configured bandwidth values.
    net.addLink(h1, s1)
    net.addLink(h2, s1)
    net.addLink(h3, s1)

    net.start()
    info("*** Mininet started\n")

    h2.cmd("python3 -m http.server 8000 >/tmp/server.log 2>&1 &")

    attached = []
    if with_vnfs:
        info("*** Attaching VNFs to switch using ovs-docker\n")
        attach_vnf("s1", "fw-vnf", "eth1", "10.0.0.10/24")
        attach_vnf("s1", "lb-vnf", "eth1", "10.0.0.20/24")
        attach_vnf("s1", "honeypot-vnf", "eth1", "10.0.0.30/24")
        attached = [
            ("s1", "eth1", "fw-vnf"),
            ("s1", "eth1", "lb-vnf"),
            ("s1", "eth1", "honeypot-vnf"),
        ]

    info("*** Example tests from Mininet CLI:\n")
    info("   h1 ping -c 3 h2\n")
    info("   h1 curl -s http://10.0.0.10:8080/health\n")
    info("   h1 curl -s http://10.0.0.10:8080/\n")
    info("   h3 hping3 -S --flood -p 80 10.0.0.2\n")

    CLI(net)

    for sw, iface, cont in attached:
        detach_vnf(sw, iface, cont)

    net.stop()


def main():
    parser = argparse.ArgumentParser(description="NFV + SDN Mininet topology")
    parser.add_argument("--controller-ip", default="127.0.0.1")
    parser.add_argument("--controller-port", type=int, default=6633)
    parser.add_argument("--with-vnfs", action="store_true")
    args = parser.parse_args()

    build_topology(args.controller_ip, args.controller_port, args.with_vnfs)


if __name__ == "__main__":
    setLogLevel("info")
    main()
