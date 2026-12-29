#!/usr/bin/env bash
# Closure OS boot load recorder: the first minutes after power-on, sampled so that "the processor was at
# 100%" can be answered with names afterwards. Read it with: less /var/log/closure-os/boot-load.log
set -u
LOG="${CLOSURE_BOOT_LOG:-/var/log/closure-os/boot-load.log}"
SAMPLES="${CLOSURE_BOOT_SAMPLES:-48}" # 48 x 5 s = 4 minutes
INTERVAL="${CLOSURE_BOOT_INTERVAL:-5}"
mkdir -p "$(dirname "${LOG}")"
[[ -f "${LOG}" ]] && mv -f "${LOG}" "${LOG%.log}.previous.log"
{
    echo "Boot load record, $(date '+%F %T %Z'), kernel $(uname -r)"
    for ((i = 1; i <= SAMPLES; i++)); do
        read -r one _ </proc/loadavg
        available="$(awk '/^MemAvailable:/ { printf "%d", $2 / 1024 }' /proc/meminfo)"
        echo "--- +$((i * INTERVAL))s load ${one} free ${available} MiB"
        # top in batch mode measures the last moment; ps would average over a process's whole life
        top -b -n 2 -d 1 -w 160 2>/dev/null |
            awk '/^top -/ { frame++ } frame == 2 && /^ *[0-9]+ / && n < 6 { printf "  %5s%% cpu %5s%% mem  %s\n", $9, $10, $12; n++ }'
        sleep "${INTERVAL}"
    done
} >"${LOG}" 2>&1
