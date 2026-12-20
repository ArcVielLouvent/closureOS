"""Declarative Policy Guardrail & JSONL Audit Logger for Closure OS Tool Calling."""

from __future__ import annotations

import json
import os
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, FrozenSet, List, Optional, Tuple

DEFAULT_POLICY_PATH = Path(os.environ.get("CLOSURE_AGENT_POLICY", "/etc/closure-os/agent-policy.json"))

SHELL_META_RE = re.compile(r"[;&|`$<>\\n\\r]")

WINE_PROTON_TOKENS: FrozenSet[str] = frozenset(
    {
        "wine",
        "wineserver",
        "wine64",
        "proton",
        "dxvk",
        "vkd3d",
        ".wine",
        "pfx",
        "closure-wine-proton.slice",
    }
)

FALLBACK_POLICY: Dict[str, Any] = {
    "version": "1.0.0",
    "mode": "enforce",
    "audit_log": "/var/log/closure-agentd-audit.jsonl",
    "bind_loopback_only": True,
    "max_output_bytes": 32768,
    "command_timeout_sec": 20,
    "allowed_tools": [
        "system.telemetry",
        "cardinal.status",
        "cardinal.verify_integrity",
        "cardinal.heal_core",
        "service.control",
        "mode.get",
        "mode.switch",
        "exec.safe_command",
        "ui.automate",
        "wine.probe",
        "server.network_status",
    ],
    "allowed_commands": [
        "uname",
        "uptime",
        "free",
        "df",
        "lsblk",
        "ip",
        "ss",
        "ps",
        "systemctl",
        "journalctl",
        "nmcli",
        "tlp-stat",
        "nft",
        "sshd",
    ],
    "allowed_service_units": [
        "cardinal-sao.service",
        "closure-agentd.service",
        "NetworkManager.service",
        "tlp.service",
        "bluetooth.service",
        "lightdm.service",
        "ssh.service",
        "sshd.service",
        "nftables.service",
        "fail2ban.service",
    ],
    "allowed_service_actions": ["status", "is-active", "start", "stop", "restart", "reload"],
    "forbidden_path_prefixes": ["/etc/shadow", "/etc/gshadow", "/etc/sudoers", "/boot", "/root/.ssh"],
    "forbidden_tokens": ["rm -rf", "mkfs", "dd if=", ":(){", "chmod 777 /", "curl|", "wget|"],
    "wine_proton_write_forbidden": True,
}


@dataclass(frozen=True)
class PolicyDecision:
    allowed: bool
    code: str
    reason: str


class PolicyGuardrail:
    """Enforces strict allowlist, Wine/Proton non-interference, and audit logging on every tool call."""

    def __init__(self, policy_path: Optional[Path] = None, audit_log: Optional[Path] = None) -> None:
        self.policy_path = policy_path or DEFAULT_POLICY_PATH
        self.policy = self._load_policy()
        self.audit_log = audit_log or Path(self.policy.get("audit_log", "/var/log/closure-agentd-audit.jsonl"))

    def _load_policy(self) -> Dict[str, Any]:
        if self.policy_path.exists():
            try:
                loaded = json.loads(self.policy_path.read_text(encoding="utf-8"))
                merged = dict(FALLBACK_POLICY)
                merged.update(loaded)
                return merged
            except Exception:
                pass
        return dict(FALLBACK_POLICY)

    def _contains_wine_token(self, text: str) -> bool:
        low = text.lower()
        return any(tok in low for tok in WINE_PROTON_TOKENS)

    def _contains_forbidden_path(self, text: str) -> Optional[str]:
        for pref in self.policy.get("forbidden_path_prefixes", []):
            if pref in text:
                return pref
        return None

    def _contains_forbidden_token(self, text: str) -> Optional[str]:
        low = text.lower()
        for tok in self.policy.get("forbidden_tokens", []):
            if tok.lower() in low:
                return tok
        return None

    def evaluate(self, tool_name: str, arguments: Dict[str, Any]) -> PolicyDecision:
        if tool_name not in self.policy.get("allowed_tools", []):
            return PolicyDecision(False, "DENY_UNKNOWN_TOOL", f"Tool '{tool_name}' is not in policy allowlist.")

        serialized = json.dumps(arguments, sort_keys=True)

        bad_tok = self._contains_forbidden_token(serialized)
        if bad_tok:
            return PolicyDecision(False, "DENY_FORBIDDEN_TOKEN", f"Blocked dangerous token: '{bad_tok}'.")

        bad_path = self._contains_forbidden_path(serialized)
        if bad_path:
            return PolicyDecision(False, "DENY_PROTECTED_PATH", f"Access to protected path '{bad_path}' is denied.")

        # Hard Wine/Proton non-interference guardrail for any mutating/recovery tool
        if self.policy.get("wine_proton_write_forbidden", True) and tool_name in ("cardinal.heal_core", "service.control", "exec.safe_command"):
            if tool_name == "cardinal.heal_core" and self._contains_wine_token(str(arguments.get("target", ""))):
                return PolicyDecision(
                    False,
                    "DENY_WINE_NON_INTERFERENCE",
                    "Policy strictly forbids auto-recovery or modification of Wine/Proton runtime targets.",
                )

        if tool_name == "service.control":
            unit = str(arguments.get("unit", ""))
            action = str(arguments.get("action", "status"))
            if unit not in self.policy.get("allowed_service_units", []):
                return PolicyDecision(False, "DENY_UNLISTED_UNIT", f"Service unit '{unit}' is not allowlisted.")
            if action not in self.policy.get("allowed_service_actions", []):
                return PolicyDecision(False, "DENY_UNLISTED_ACTION", f"Service action '{action}' is not allowlisted.")

        if tool_name == "mode.switch":
            target_mode = str(arguments.get("mode", ""))
            if target_mode not in ("desktop", "server"):
                return PolicyDecision(False, "DENY_INVALID_MODE", f"Mode must be 'desktop' or 'server', got '{target_mode}'.")

        if tool_name == "exec.safe_command":
            cmd = str(arguments.get("command", "")).strip()
            args_list = arguments.get("args", [])
            if not cmd or cmd not in self.policy.get("allowed_commands", []):
                return PolicyDecision(False, "DENY_COMMAND_NOT_ALLOWED", f"Command '{cmd}' is not allowlisted.")
            if not isinstance(args_list, list) or not all(isinstance(a, str) for a in args_list):
                return PolicyDecision(False, "DENY_INVALID_ARGS", "Command args must be a list of strings.")
            for token in [cmd, *args_list]:
                if SHELL_META_RE.search(token) or "\n" in token or "\r" in token:
                    return PolicyDecision(False, "DENY_SHELL_INJECTION", f"Rejected shell metacharacter in '{token}'.")
                if self._contains_forbidden_path(token):
                    return PolicyDecision(False, "DENY_PROTECTED_PATH", f"Protected path referenced in '{token}'.")

        return PolicyDecision(True, "ALLOW", "Policy checks passed.")

    def audit(
        self,
        tool_name: str,
        arguments: Dict[str, Any],
        decision: PolicyDecision,
        dry_run: bool = False,
        ok: Optional[bool] = None,
        client_id: str = "local",
    ) -> None:
        record = {
            "ts": round(time.time(), 3),
            "client": client_id,
            "tool": tool_name,
            "dry_run": dry_run,
            "decision": decision.code,
            "allowed": decision.allowed,
            "ok": ok,
            "reason": decision.reason,
            "arguments": arguments,
        }
        try:
            self.audit_log.parent.mkdir(parents=True, exist_ok=True)
            with self.audit_log.open("a", encoding="utf-8") as f:
                f.write(json.dumps(record) + "\n")
        except OSError:
            pass
