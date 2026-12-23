"""
Closure OS — Native MCP & Tool-Calling Automation Layer (`closure-agentd`)

Provides a local, policy-guarded Model Context Protocol (MCP 2024-11-05) JSON-RPC 2.0
server over stdio, UNIX domain socket, and loopback-only HTTP so AI agents and local
automation pipelines can safely inspect telemetry, manage allowlisted services, switch
Desktop/Server OS profiles, and automate Wayland (labwc) UI workflows.

Locked Safety Invariants:
  - Declarative allowlist/denylist policy guardrail with JSONL audit trail
  - Strict shell-metacharacter rejection (argv-only execution, zero shell=True)
  - Hard alignment with Cardinal SAO: ZERO modification or auto-recovery of Wine/Proton prefixes
"""

__version__ = "1.0.0"
__protocol_version__ = "2024-11-05"
