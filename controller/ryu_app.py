#!/usr/bin/env python3
"""Ryu SDN controller for NFV + SFC demo.

Features:
- Learning switch (L2)
- Dynamic flow installation
- Periodic flow statistics polling
- Simple DDoS detection based on packet rate
- Automated mitigation by redirecting attacker traffic to honeypot VNF
- JSON forensic logging
"""

from __future__ import annotations

import json
import os
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Optional, Tuple

from ryu.base import app_manager
from ryu.controller import ofp_event
from ryu.controller.handler import CONFIG_DISPATCHER, DEAD_DISPATCHER, MAIN_DISPATCHER
from ryu.controller.handler import set_ev_cls
from ryu.lib import hub
from ryu.lib.packet import arp
from ryu.lib.packet import ethernet
from ryu.lib.packet import ether_types
from ryu.lib.packet import ipv4
from ryu.lib.packet import packet
from ryu.ofproto import ofproto_v1_3


class NFVSDNController(app_manager.RyuApp):
    OFP_VERSIONS = [ofproto_v1_3.OFP_VERSION]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.mac_to_port: Dict[int, Dict[str, int]] = defaultdict(dict)
        self.ip_to_mac: Dict[str, str] = {}
        self.datapaths = {}
        self.flow_prev = {}

        self.client_ip = os.getenv("CLIENT_IP", "10.0.0.1")
        self.server_ip = os.getenv("SERVER_IP", "10.0.0.2")
        self.attacker_ip = os.getenv("ATTACKER_IP", "10.0.0.3")

        self.firewall_ip = os.getenv("FIREWALL_IP", "10.0.0.10")
        self.lb_ip = os.getenv("LB_IP", "10.0.0.20")
        self.honeypot_ip = os.getenv("HONEYPOT_IP", "10.0.0.30")

        self.ddos_pps_threshold = int(os.getenv("DDOS_PPS_THRESHOLD", "200"))

        self.log_file = Path(os.getenv("CONTROLLER_LOG", "logs/controller_events.jsonl"))
        self.log_file.parent.mkdir(parents=True, exist_ok=True)

        self.monitor_thread = hub.spawn(self._monitor)
        self.logger.info("NFV + SDN controller initialized")

    def _json_log(self, event: str, payload: dict):
        record = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "event": event,
            "payload": payload,
        }
        with self.log_file.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record) + "\n")

    @set_ev_cls(ofp_event.EventOFPSwitchFeatures, CONFIG_DISPATCHER)
    def switch_features_handler(self, ev):
        datapath = ev.msg.datapath
        ofproto = datapath.ofproto
        parser = datapath.ofproto_parser

        self.datapaths[datapath.id] = datapath
        self.logger.info("Switch connected dpid=%s", datapath.id)
        self._json_log("switch_connected", {"dpid": datapath.id})

        match = parser.OFPMatch()
        actions = [parser.OFPActionOutput(ofproto.OFPP_CONTROLLER, ofproto.OFPCML_NO_BUFFER)]
        self._add_flow(datapath, priority=0, match=match, actions=actions)

    @set_ev_cls(ofp_event.EventOFPStateChange, [MAIN_DISPATCHER, DEAD_DISPATCHER])
    def _state_change_handler(self, ev):
        datapath = ev.datapath
        if ev.state == MAIN_DISPATCHER:
            if datapath.id not in self.datapaths:
                self.datapaths[datapath.id] = datapath
        elif ev.state == DEAD_DISPATCHER:
            if datapath.id in self.datapaths:
                del self.datapaths[datapath.id]

    def _add_flow(self, datapath, priority, match, actions, idle_timeout=0, hard_timeout=0):
        ofproto = datapath.ofproto
        parser = datapath.ofproto_parser

        inst = [parser.OFPInstructionActions(ofproto.OFPIT_APPLY_ACTIONS, actions)]
        mod = parser.OFPFlowMod(
            datapath=datapath,
            priority=priority,
            match=match,
            instructions=inst,
            idle_timeout=idle_timeout,
            hard_timeout=hard_timeout,
        )
        datapath.send_msg(mod)

        self._json_log(
            "flow_added",
            {
                "dpid": datapath.id,
                "priority": priority,
                "match": str(match),
                "actions": [str(a) for a in actions],
            },
        )

    def _install_sfc_path(self, datapath):
        """Install OpenFlow redirection for client->server HTTP through FW->LB chain.

        This rewrites destination IP and MAC so HTTP flows are processed by VNFs.
        """
        dpid = datapath.id
        parser = datapath.ofproto_parser

        ports = self.mac_to_port[dpid]
        fw_mac = self.ip_to_mac.get(self.firewall_ip)
        lb_mac = self.ip_to_mac.get(self.lb_ip)
        srv_mac = self.ip_to_mac.get(self.server_ip)

        if not fw_mac or not lb_mac or not srv_mac:
            return
        if fw_mac not in ports:
            return

        match = parser.OFPMatch(
            eth_type=ether_types.ETH_TYPE_IP,
            ip_proto=6,
            ipv4_src=self.client_ip,
            ipv4_dst=self.server_ip,
            tcp_dst=80,
        )
        actions = [
            parser.OFPActionSetField(ipv4_dst=self.firewall_ip),
            parser.OFPActionSetField(eth_dst=fw_mac),
            parser.OFPActionOutput(ports[fw_mac]),
        ]
        self._add_flow(datapath, priority=120, match=match, actions=actions, idle_timeout=45)

        self._json_log(
            "sfc_installed",
            {
                "chain": f"{self.client_ip} -> {self.firewall_ip} -> {self.lb_ip} -> {self.server_ip}",
                "dpid": dpid,
            },
        )

    def _install_honeypot_redirect(self, datapath, src_ip: str):
        dpid = datapath.id
        parser = datapath.ofproto_parser

        hp_mac = self.ip_to_mac.get(self.honeypot_ip)
        if not hp_mac or hp_mac not in self.mac_to_port[dpid]:
            return

        out_port = self.mac_to_port[dpid][hp_mac]
        match = parser.OFPMatch(
            eth_type=ether_types.ETH_TYPE_IP,
            ipv4_src=src_ip,
        )
        actions = [
            parser.OFPActionSetField(ipv4_dst=self.honeypot_ip),
            parser.OFPActionSetField(eth_dst=hp_mac),
            parser.OFPActionOutput(out_port),
        ]
        self._add_flow(datapath, priority=250, match=match, actions=actions, idle_timeout=90)

        self.logger.warning("Suspicious flow from %s redirected to honeypot", src_ip)
        self._json_log(
            "honeypot_redirect",
            {"dpid": dpid, "src_ip": src_ip, "honeypot_ip": self.honeypot_ip},
        )

    @set_ev_cls(ofp_event.EventOFPPacketIn, MAIN_DISPATCHER)
    def _packet_in_handler(self, ev):
        msg = ev.msg
        datapath = msg.datapath
        ofproto = datapath.ofproto
        parser = datapath.ofproto_parser
        in_port = msg.match["in_port"]

        pkt = packet.Packet(msg.data)
        eth = pkt.get_protocol(ethernet.ethernet)

        if eth.ethertype == ether_types.ETH_TYPE_LLDP:
            return

        dst = eth.dst
        src = eth.src
        dpid = datapath.id

        self.mac_to_port[dpid][src] = in_port

        arp_pkt = pkt.get_protocol(arp.arp)
        if arp_pkt:
            self.ip_to_mac[arp_pkt.src_ip] = src

        ip_pkt = pkt.get_protocol(ipv4.ipv4)
        if ip_pkt:
            self.ip_to_mac[ip_pkt.src] = src

        if dst in self.mac_to_port[dpid]:
            out_port = self.mac_to_port[dpid][dst]
        else:
            out_port = ofproto.OFPP_FLOOD

        actions = [parser.OFPActionOutput(out_port)]

        if out_port != ofproto.OFPP_FLOOD:
            match = parser.OFPMatch(in_port=in_port, eth_dst=dst, eth_src=src)
            self._add_flow(datapath, priority=10, match=match, actions=actions, idle_timeout=30)

        data = None
        if msg.buffer_id == ofproto.OFP_NO_BUFFER:
            data = msg.data

        out = parser.OFPPacketOut(
            datapath=datapath,
            buffer_id=msg.buffer_id,
            in_port=in_port,
            actions=actions,
            data=data,
        )
        datapath.send_msg(out)

        # Try to install the service chain once IP/MAC learning has enough info.
        self._install_sfc_path(datapath)

    def _monitor(self):
        while True:
            for dp in list(self.datapaths.values()):
                self._request_stats(dp)
            hub.sleep(5)

    def _request_stats(self, datapath):
        parser = datapath.ofproto_parser
        req = parser.OFPFlowStatsRequest(datapath)
        datapath.send_msg(req)

    @set_ev_cls(ofp_event.EventOFPFlowStatsReply, MAIN_DISPATCHER)
    def _flow_stats_reply_handler(self, ev):
        datapath = ev.msg.datapath
        dpid = datapath.id

        now = time.time()
        for stat in ev.msg.body:
            if stat.priority == 0:
                continue

            match_key = str(stat.match)
            key = (dpid, match_key)
            packet_count = stat.packet_count
            byte_count = stat.byte_count

            prev = self.flow_prev.get(key)
            pps = 0.0
            bps = 0.0
            if prev:
                dt = max(now - prev["ts"], 1e-6)
                pps = (packet_count - prev["pkts"]) / dt
                bps = (byte_count - prev["bytes"]) / dt

            self.flow_prev[key] = {"ts": now, "pkts": packet_count, "bytes": byte_count}

            log_payload = {
                "dpid": dpid,
                "priority": stat.priority,
                "match": match_key,
                "packet_count": packet_count,
                "byte_count": byte_count,
                "pps": round(pps, 2),
                "bps": round(bps, 2),
            }
            self._json_log("flow_stats", log_payload)

            if stat.priority >= 10:
                self.logger.info(
                    "Flow dpid=%s pri=%s pkts=%s bytes=%s pps=%.2f",
                    dpid,
                    stat.priority,
                    packet_count,
                    byte_count,
                    pps,
                )

            # Basic anomaly logic: high packet-rate flow from attacker gets diverted.
            src_ip = self._extract_src_ip(match_key)
            if src_ip and pps > self.ddos_pps_threshold:
                self._json_log(
                    "ddos_detected",
                    {
                        "src_ip": src_ip,
                        "pps": round(pps, 2),
                        "threshold": self.ddos_pps_threshold,
                        "dpid": dpid,
                    },
                )
                self._install_honeypot_redirect(datapath, src_ip)

    @staticmethod
    def _extract_src_ip(match_text: str) -> Optional[str]:
        marker = "ipv4_src='"
        start = match_text.find(marker)
        if start == -1:
            return None
        start += len(marker)
        end = match_text.find("'", start)
        if end == -1:
            return None
        return match_text[start:end]


app_manager.require_app("ryu.app.ofctl_rest")
