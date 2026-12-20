#!/usr/bin/env bash
# Closure OS — Safe Idempotent nftables Firewall Port Helper for Control Hub GUI
# Usage:
#   closure-firewall-helper list
#   closure-firewall-helper allow <tcp|udp> <port>
#   closure-firewall-helper deny  <tcp|udp> <port>
set -euo pipefail

ACTION="${1:-list}"
PROTO="${2:-tcp}"
PORT="${3:-}"
TABLE="inet closure_filter"
CHAIN="input"

validate_proto_port() {
    if [[ "${PROTO}" != "tcp" && "${PROTO}" != "udp" ]]; then
        echo "Invalid protocol '${PROTO}'. Must be tcp or udp." >&2
        exit 2
    fi
    if ! [[ "${PORT}" =~ ^[0-9]+$ ]] || (( PORT < 1 || PORT > 65535 )); then
        echo "Invalid port '${PORT}'. Must be 1..65535." >&2
        exit 2
    fi
    if (( PORT == 7878 )); then
        echo "Refused: Port 7878 (closure-agentd MCP loopback) must NEVER be exposed externally." >&2
        exit 3
    fi
}

persist_rules() {
    if nft list table inet closure_filter >/dev/null 2>&1; then
        {
            echo "#!/usr/sbin/nft -f"
            echo "flush ruleset"
            nft list table inet closure_filter
        } > /etc/nftables.conf.tmp && mv /etc/nftables.conf.tmp /etc/nftables.conf
    fi
}

case "${ACTION}" in
    list)
        if nft list table inet closure_filter >/dev/null 2>&1; then
            nft -a list table inet closure_filter
        else
            echo "[Closure Firewall] Table inet closure_filter is currently inactive (Desktop Mode). Config file:"
            cat /etc/closure-os/server/nftables-closure.conf 2>/dev/null || true
        fi
        ;;
    allow)
        validate_proto_port
        if ! nft list table inet closure_filter >/dev/null 2>&1; then
            nft -f /etc/closure-os/server/nftables-closure.conf
        fi
        if nft -a list chain ${TABLE} ${CHAIN} | grep -q "closure-gui-${PROTO}-${PORT}"; then
            echo "[Closure Firewall] Rule for ${PROTO}/${PORT} is already active in ${TABLE}."
            exit 0
        fi
        nft add rule ${TABLE} ${CHAIN} "${PROTO}" dport "${PORT}" accept comment "\"closure-gui-${PROTO}-${PORT}\""
        persist_rules
        echo "[Closure Firewall] Allowed ${PROTO}/${PORT} in ${TABLE} and persisted to /etc/nftables.conf."
        ;;
    deny)
        validate_proto_port
        if ! nft list table inet closure_filter >/dev/null 2>&1; then
            echo "[Closure Firewall] Table inet closure_filter is not active."
            exit 0
        fi
        HANDLES="$(nft -a list chain ${TABLE} ${CHAIN} | awk -v c="closure-gui-${PROTO}-${PORT}" '$0 ~ c {print $NF}')"
        if [[ -z "${HANDLES}" ]]; then
            echo "[Closure Firewall] No GUI-managed rule found for ${PROTO}/${PORT}."
            exit 0
        fi
        for h in ${HANDLES}; do
            nft delete rule ${TABLE} ${CHAIN} handle "${h}"
        done
        persist_rules
        echo "[Closure Firewall] Removed GUI rule(s) for ${PROTO}/${PORT} and persisted to /etc/nftables.conf."
        ;;
    *)
        echo "Usage: $0 {list|allow <tcp|udp> <port>|deny <tcp|udp> <port>}" >&2
        exit 1
        ;;
esac
