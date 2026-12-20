#!/usr/bin/env python3
"""
Closure OS — MCP (Model Context Protocol 2024-11-05) & Local Tool-Calling Daemon (`closure-agentd`)

Supports three secure local transports:
  1. `--transport stdio`  : Direct MCP client integration (IDE / CLI AI agents)
  2. `--transport unix`   : Local UNIX domain socket (`/run/closure-agentd/mcp.sock`)
  3. `--transport daemon` : Runs UNIX socket + loopback-only HTTP JSON-RPC (`127.0.0.1:7878`)
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import signal
import sys
from pathlib import Path
from typing import Any, Dict, Optional

from . import __protocol_version__, __version__
from .policy import PolicyGuardrail
from .tools import ToolExecutor

DEFAULT_UNIX_SOCK = Path(os.environ.get("CLOSURE_AGENT_SOCK", "/run/closure-agentd/mcp.sock"))
DEFAULT_HTTP_HOST = "127.0.0.1"
DEFAULT_HTTP_PORT = int(os.environ.get("CLOSURE_AGENT_PORT", "7878"))


class ClosureMCPServer:
    """Protocol-compliant JSON-RPC 2.0 MCP server for Closure OS automation."""

    def __init__(self, policy_path: Optional[Path] = None, audit_log: Optional[Path] = None) -> None:
        self.guardrail = PolicyGuardrail(policy_path=policy_path, audit_log=audit_log)
        self.executor = ToolExecutor(self.guardrail)

    def handle_jsonrpc(self, req: Dict[str, Any], client_id: str = "local") -> Optional[Dict[str, Any]]:
        req_id = req.get("id")
        method = str(req.get("method", ""))
        params = req.get("params") or {}

        # Notifications have no id
        if method == "notifications/initialized":
            return None

        if method == "ping":
            return {"jsonrpc": "2.0", "id": req_id, "result": {"status": "pong"}}

        if method == "initialize":
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "protocolVersion": __protocol_version__,
                    "capabilities": {
                        "tools": {"listChanged": False},
                        "resources": {"listChanged": False},
                    },
                    "serverInfo": {
                        "name": "closure-os-agentd",
                        "version": __version__,
                    },
                },
            }

        if method == "tools/list":
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {"tools": self.executor.list_tools()},
            }

        if method == "tools/call":
            tool_name = str(params.get("name", ""))
            tool_args = params.get("arguments") or {}
            outcome = self.executor.call_tool(tool_name, tool_args, client_id=client_id)
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "isError": not bool(outcome.get("ok", False)),
                    "content": [
                        {
                            "type": "text",
                            "text": json.dumps(outcome, indent=2),
                        }
                    ],
                    "structuredContent": outcome,
                },
            }

        if method == "resources/list":
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "resources": [
                        {
                            "uri": "closure://telemetry",
                            "name": "Closure OS Live Telemetry",
                            "mimeType": "application/json",
                        },
                        {
                            "uri": "closure://policy",
                            "name": "Closure OS Automation Policy Guardrail",
                            "mimeType": "application/json",
                        },
                        {
                            "uri": "closure://mode",
                            "name": "Closure OS Active Mode (Desktop/Server)",
                            "mimeType": "application/json",
                        },
                    ]
                },
            }

        if method == "resources/read":
            uri = str(params.get("uri", ""))
            if uri == "closure://telemetry":
                data = self.executor.call_tool("system.telemetry", {}, client_id=client_id)
            elif uri == "closure://policy":
                data = self.guardrail.policy
            elif uri == "closure://mode":
                data = self.executor.call_tool("mode.get", {}, client_id=client_id)
            else:
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": {"code": -32602, "message": f"Unknown resource URI: {uri}"},
                }
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "contents": [
                        {
                            "uri": uri,
                            "mimeType": "application/json",
                            "text": json.dumps(data, indent=2),
                        }
                    ]
                },
            }

        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": -32601, "message": f"Method not found: {method}"},
        }

    def serve_stdio(self) -> int:
        for line in sys.stdin:
            line = line.strip()
            if not line:
                continue
            try:
                req = json.loads(line)
                resp = self.handle_jsonrpc(req, client_id="stdio")
                if resp is not None:
                    sys.stdout.write(json.dumps(resp) + "\n")
                    sys.stdout.flush()
            except Exception as exc:
                err = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": f"Parse error: {exc}"}}
                sys.stdout.write(json.dumps(err) + "\n")
                sys.stdout.flush()
        return 0

    async def _handle_unix_client(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            while True:
                raw = await asyncio.wait_for(reader.readline(), timeout=30.0)
                if not raw:
                    break
                req = json.loads(raw.decode("utf-8"))
                resp = self.handle_jsonrpc(req, client_id="unix")
                if resp is not None:
                    writer.write((json.dumps(resp) + "\n").encode("utf-8"))
                    await writer.drain()
        except Exception:
            pass
        finally:
            writer.close()
            await writer.wait_closed()

    async def _handle_http_client(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            header_bytes = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), timeout=5.0)
            header_text = header_bytes.decode("utf-8", errors="ignore")
            lines = header_text.split("\r\n")
            req_line = lines[0] if lines else ""
            parts = req_line.split()
            method = parts[0] if parts else "GET"
            path = parts[1] if len(parts) > 1 else "/"

            content_length = 0
            for ln in lines[1:]:
                if ln.lower().startswith("content-length:"):
                    content_length = int(ln.split(":", 1)[1].strip())

            body = await reader.readexactly(content_length) if content_length > 0 else b""

            if method == "GET" and path == "/health":
                payload = json.dumps({"status": "ok", "service": "closure-agentd", "protocol": __protocol_version__}).encode("utf-8")
                status = "200 OK"
            elif method == "POST" and path in ("/mcp", "/rpc", "/"):
                req = json.loads(body.decode("utf-8"))
                resp = self.handle_jsonrpc(req, client_id="http-loopback") or {"jsonrpc": "2.0", "result": {}}
                payload = json.dumps(resp).encode("utf-8")
                status = "200 OK"
            else:
                payload = json.dumps({"error": "Use GET /health or POST /mcp"}).encode("utf-8")
                status = "404 Not Found"

            response = (
                f"HTTP/1.1 {status}\r\n"
                f"Content-Type: application/json\r\n"
                f"Content-Length: {len(payload)}\r\n"
                f"Connection: close\r\n\r\n"
            ).encode("utf-8") + payload
            writer.write(response)
            await writer.drain()
        except Exception:
            pass
        finally:
            writer.close()
            await writer.wait_closed()

    async def serve_daemon(self, unix_sock: Path, http_port: int, enable_http: bool = True) -> None:
        unix_sock.parent.mkdir(parents=True, exist_ok=True)
        if unix_sock.exists():
            unix_sock.unlink()

        u_server = await asyncio.start_unix_server(self._handle_unix_client, path=str(unix_sock))
        os.chmod(unix_sock, 0o660)

        servers = [u_server]
        if enable_http:
            # STRICTLY bind 127.0.0.1 loopback only per guardrail policy
            h_server = await asyncio.start_server(self._handle_http_client, host=DEFAULT_HTTP_HOST, port=http_port)
            servers.append(h_server)

        try:
            await asyncio.gather(*(s.serve_forever() for s in servers))
        except asyncio.CancelledError:
            pass
        finally:
            for s in servers:
                s.close()
                await s.wait_closed()


def main() -> int:
    parser = argparse.ArgumentParser(description="Closure OS MCP & Tool-Calling Automation Daemon")
    parser.add_argument("--transport", choices=("stdio", "unix", "daemon"), default="daemon")
    parser.add_argument("--socket", default=str(DEFAULT_UNIX_SOCK))
    parser.add_argument("--port", type=int, default=DEFAULT_HTTP_PORT)
    parser.add_argument("--policy", default=None)
    args = parser.parse_args()

    srv = ClosureMCPServer(policy_path=Path(args.policy) if args.policy else None)
    if args.transport == "stdio":
        return srv.serve_stdio()

    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)

    def _stop(*_: Any) -> None:
        for t in asyncio.all_tasks(loop):
            t.cancel()

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, _stop)
        except NotImplementedError:
            pass

    try:
        loop.run_until_complete(
            srv.serve_daemon(
                unix_sock=Path(args.socket),
                http_port=args.port,
                enable_http=(args.transport == "daemon"),
            )
        )
    except asyncio.CancelledError:
        pass
    finally:
        loop.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
