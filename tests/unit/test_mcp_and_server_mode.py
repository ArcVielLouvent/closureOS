#!/usr/bin/env python3
"""
Closure OS — Unit & Contract Tests for MCP Tool-Calling Automation & Dual-Profile Server OS Mode (Arch Linux Minimal)
Validates:
  1. MCP JSON-RPC 2.0 protocol (`initialize`, `tools/list`, `tools/call`, `resources/list`, `resources/read`)
  2. Policy Guardrail enforcement & FALLBACK_POLICY parity with config/automation/policy.json (v2.2.0)
  3. Full-spectrum self-healing (incl. Arch `pacman` package validation & `proton_prefix`), `cardinal.gaming_mode`, `proton.update_status`
  4. Server OS configs: TCP BBR + low swappiness sysctl, OpenSSH hardening (`AllowGroups sshusers wheel`, `sshd.service`),
     nftables default-deny, safe `closure-firewall-helper` port 7878 rejection, Server TLP zero-NIC-sleep, and `closure-mode` dry-run
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "src"))

from automation.mcp_server import ClosureMCPServer
from automation.policy import FALLBACK_POLICY
from server import closure_mode


class TestMCPToolCallingAndGuardrails(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.audit_log = Path(self._tmp.name) / "agent-audit.jsonl"
        self.server = ClosureMCPServer(
            policy_path=ROOT / "config" / "automation" / "policy.json",
            audit_log=self.audit_log,
        )

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_fallback_policy_matches_config_policy_json(self) -> None:
        disk_policy = json.loads((ROOT / "config" / "automation" / "policy.json").read_text(encoding="utf-8"))
        self.assertEqual(FALLBACK_POLICY["version"], disk_policy["version"])
        self.assertEqual(set(FALLBACK_POLICY["allowed_tools"]), set(disk_policy["allowed_tools"]))
        self.assertEqual(set(FALLBACK_POLICY["allowed_heal_fault_types"]), set(disk_policy["allowed_heal_fault_types"]))
        self.assertEqual(set(FALLBACK_POLICY["allowed_service_units"]), set(disk_policy["allowed_service_units"]))
        self.assertIn("sshd.service", disk_policy["allowed_service_units"])

    def test_mcp_initialize_and_tools_list(self) -> None:
        init = self.server.handle_jsonrpc({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
        assert init is not None
        self.assertEqual(init["result"]["serverInfo"]["name"], "closure-os-agentd")
        self.assertEqual(init["result"]["protocolVersion"], "2024-11-05")

        tools_resp = self.server.handle_jsonrpc({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
        assert tools_resp is not None
        names = {t["name"] for t in tools_resp["result"]["tools"]}
        for expected in (
            "system.telemetry",
            "cardinal.status",
            "cardinal.heal",
            "cardinal.gaming_mode",
            "service.control",
            "mode.switch",
            "exec.safe_command",
            "ui.automate",
            "proton.probe",
            "proton.update_status",
            "server.network_status",
        ):
            self.assertIn(expected, names)

    def test_safe_tool_execution_and_audit_log(self) -> None:
        resp = self.server.handle_jsonrpc(
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {"name": "exec.safe_command", "arguments": {"command": "uname", "args": ["-s", "-r"]}},
            }
        )
        assert resp is not None
        sc = resp["result"]["structuredContent"]
        self.assertTrue(sc["ok"], f"Safe uname command failed: {sc}")
        self.assertIn("Linux", sc["stdout"])
        self.assertTrue(self.audit_log.exists())
        records = [json.loads(line) for line in self.audit_log.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(records[-1]["decision"], "ALLOW")

    def test_guardrail_blocks_shell_injection_protected_paths_and_bad_args(self) -> None:
        inj = self.server.handle_jsonrpc(
            {
                "jsonrpc": "2.0",
                "id": 4,
                "method": "tools/call",
                "params": {"name": "exec.safe_command", "arguments": {"command": "uname", "args": ["-a; id"]}},
            }
        )
        assert inj is not None
        self.assertTrue(inj["result"]["isError"])
        self.assertEqual(inj["result"]["structuredContent"]["policy_code"], "DENY_SHELL_INJECTION")

        shadow = self.server.handle_jsonrpc(
            {
                "jsonrpc": "2.0",
                "id": 5,
                "method": "tools/call",
                "params": {"name": "exec.safe_command", "arguments": {"command": "ps", "args": ["/etc/shadow"]}},
            }
        )
        assert shadow is not None
        self.assertEqual(shadow["result"]["structuredContent"]["policy_code"], "DENY_PROTECTED_PATH")

        bad_pkg = self.server.handle_jsonrpc(
            {
                "jsonrpc": "2.0",
                "id": 6,
                "method": "tools/call",
                "params": {"name": "cardinal.heal", "arguments": {"fault_type": "package", "target": "INVALID PKG!"}},
            }
        )
        assert bad_pkg is not None
        self.assertEqual(bad_pkg["result"]["structuredContent"]["policy_code"], "DENY_INVALID_PACKAGE_NAME")

        bad_gm = self.server.handle_jsonrpc(
            {
                "jsonrpc": "2.0",
                "id": 61,
                "method": "tools/call",
                "params": {"name": "cardinal.gaming_mode", "arguments": {"enabled": "yes"}},
            }
        )
        assert bad_gm is not None
        self.assertEqual(bad_gm["result"]["structuredContent"]["policy_code"], "DENY_INVALID_ARGS")

    def test_guardrail_allows_proton_prefix_heal_and_protects_unsaved_editors(self) -> None:
        proton_heal = self.server.handle_jsonrpc(
            {
                "jsonrpc": "2.0",
                "id": 7,
                "method": "tools/call",
                "params": {
                    "name": "cardinal.heal",
                    "arguments": {
                        "fault_type": "proton_prefix",
                        "target": "/home/closure/.local/share/closure/proton-prefixes/default",
                        "dry_run": True,
                    },
                },
            }
        )
        assert proton_heal is not None
        self.assertFalse(proton_heal["result"]["isError"])
        self.assertTrue(proton_heal["result"]["structuredContent"]["ok"])

        pkg_heal = self.server.handle_jsonrpc(
            {
                "jsonrpc": "2.0",
                "id": 71,
                "method": "tools/call",
                "params": {"name": "cardinal.heal", "arguments": {"fault_type": "package", "target": "wpa_supplicant", "dry_run": True}},
            }
        )
        assert pkg_heal is not None
        self.assertTrue(pkg_heal["result"]["structuredContent"]["ok"])

        editor_blk = self.server.handle_jsonrpc(
            {
                "jsonrpc": "2.0",
                "id": 8,
                "method": "tools/call",
                "params": {"name": "cardinal.heal", "arguments": {"fault_type": "app", "target": "code"}},
            }
        )
        assert editor_blk is not None
        self.assertEqual(editor_blk["result"]["structuredContent"]["policy_code"], "DENY_UNSAVED_DATA_PROTECTED")

    def test_resources_list_and_read(self) -> None:
        res_list = self.server.handle_jsonrpc({"jsonrpc": "2.0", "id": 9, "method": "resources/list", "params": {}})
        assert res_list is not None
        uris = {r["uri"] for r in res_list["result"]["resources"]}
        self.assertIn("closure://telemetry", uris)
        self.assertIn("closure://policy", uris)
        self.assertIn("closure://mode", uris)

        pol = self.server.handle_jsonrpc(
            {"jsonrpc": "2.0", "id": 10, "method": "resources/read", "params": {"uri": "closure://policy"}}
        )
        assert pol is not None
        parsed = json.loads(pol["result"]["contents"][0]["text"])
        self.assertTrue(parsed["bind_loopback_only"])
        self.assertTrue(parsed["full_spectrum_self_healing"])


class TestServerOSDualProfileConfigs(unittest.TestCase):
    def test_firewall_helper_refuses_exposing_mcp_port_7878(self) -> None:
        helper = ROOT / "src" / "server" / "closure_firewall_helper.sh"
        res = subprocess.run(["bash", str(helper), "allow", "tcp", "7878"], capture_output=True, text=True)
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("7878", res.stderr)

    def test_server_sysctl_bbr_and_tuning(self) -> None:
        sysctl = (ROOT / "config" / "system" / "99-closure-server-sysctl.conf").read_text(encoding="utf-8")
        for line in (
            "net.core.default_qdisc = fq",
            "net.ipv4.tcp_congestion_control = bbr",
            "net.core.somaxconn = 4096",
            "fs.file-max = 2097152",
            "vm.swappiness = 10",
            "net.ipv4.tcp_syncookies = 1",
        ):
            self.assertIn(line, sysctl)

    def test_openssh_hardening_dropin(self) -> None:
        ssh = (ROOT / "config" / "server" / "sshd_config.d" / "99-closure-hardening.conf").read_text(encoding="utf-8")
        for line in (
            "PermitRootLogin no",
            "PasswordAuthentication no",
            "KbdInteractiveAuthentication no",
            "PubkeyAuthentication yes",
            "X11Forwarding no",
            "MaxAuthTries 3",
            "AllowGroups sshusers wheel",
        ):
            self.assertIn(line, ssh)
        self.assertNotIn("ChallengeResponseAuthentication", ssh)

    def test_nftables_default_deny_firewall(self) -> None:
        nft = (ROOT / "config" / "server" / "nftables-closure.conf").read_text(encoding="utf-8")
        for token in (
            "table inet closure_filter",
            "policy drop;",
            'iifname "lo" accept',
            "ct state established,related accept",
            "tcp dport 22",
            "tcp dport 7878 drop",
        ):
            self.assertIn(token, nft)

    def test_server_tlp_disables_nic_and_usb_sleep(self) -> None:
        tlp = (ROOT / "config" / "system" / "tlp-server.conf").read_text(encoding="utf-8")
        for line in ("USB_AUTOSUSPEND=0", "WIFI_PWR_ON_AC=off", "WIFI_PWR_ON_BAT=off", "PCIE_ASPM_ON_AC=performance"):
            self.assertIn(line, tlp)

    def test_closure_mode_dry_run_server_and_desktop(self) -> None:
        srv = closure_mode.switch_to_server(dry_run=True)
        self.assertTrue(srv["ok"])
        self.assertEqual(srv["mode"], "server")
        self.assertEqual(srv["target"], "multi-user.target")
        self.assertEqual(srv["sshd_unit"], "sshd.service")
        start_step = next(s for s in srv["steps"] if s["step"] == "start_sshd")
        self.assertEqual(start_step["argv"], ["systemctl", "start", "sshd.service"])
        sysctl_step = next(s for s in srv["steps"] if s["step"] == "apply_sysctl")
        self.assertIn("-e", sysctl_step["argv"])

        desk = closure_mode.switch_to_desktop(dry_run=True)
        self.assertTrue(desk["ok"])
        self.assertEqual(desk["mode"], "desktop")
        self.assertEqual(desk["target"], "graphical.target")


if __name__ == "__main__":
    unittest.main(verbosity=2)
