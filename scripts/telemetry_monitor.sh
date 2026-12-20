#!/usr/bin/env bash
# Closure OS — Per-Job Resource Telemetry Monitor (RAM, CPU, Power/Energy, Disk Storage)
# Runs in the background of EVERY GitHub Actions job and writes time-series CSV + JSON summary.
set -euo pipefail

ACTION="${1:-start}"
JOB_NAME="${2:-unknown_job}"
OUT_DIR="${3:-telemetry/${JOB_NAME}}"
PID_FILE="/tmp/closure_telemetry_${JOB_NAME}.pid"
START_FILE="/tmp/closure_telemetry_${JOB_NAME}.start"
CSV="${OUT_DIR}/samples.csv"

read_power_watts() {
    # Prefer hardware RAPL microjoules delta if exposed; otherwise compute deterministic TDP proxy from CPU load
    local cpu_pct="${1:-0}"
    if [[ -r /sys/class/powercap/intel-rapl:0/energy_uj ]]; then
        local e1 e2
        e1="$(cat /sys/class/powercap/intel-rapl:0/energy_uj 2>/dev/null || echo 0)"
        sleep 0.25
        e2="$(cat /sys/class/powercap/intel-rapl:0/energy_uj 2>/dev/null || echo 0)"
        awk -v a="$e1" -v b="$e2" 'BEGIN { d=(b-a)/250000.0; if (d < 0) d = 0; printf "%.2f", d }'
    else
        # 15W nominal runner/laptop TDP model (idle 3.5W + dynamic 11.5W * cpu_pct/100)
        awk -v c="$cpu_pct" 'BEGIN { printf "%.2f", 3.5 + (11.5 * (c / 100.0)) }'
    fi
}

read_cpu_jiffies() {
    local _ u n s i w q sq _rest
    read -r _ u n s i w q sq _rest < /proc/stat
    PREV_IDLE=$((i + w))
    PREV_TOTAL=$((u + n + s + i + w + q + sq))
}

record_sample() {
    local now_ts elapsed iso_ts _ u2 n2 s2 i2 w2 q2 sq2 _rest idle total dt di cpu_pct
    local ram_total ram_used ram_pct disk_used disk_avail disk_pct pwr_w

    now_ts="$(date +%s)"
    elapsed=$((now_ts - START_TS))
    iso_ts="$(date -u +%Y-%m-%dT%H:%M:%SZ)"

    read -r _ u2 n2 s2 i2 w2 q2 sq2 _rest < /proc/stat
    idle=$((i2 + w2))
    total=$((u2 + n2 + s2 + i2 + w2 + q2 + sq2))
    dt=$((total - PREV_TOTAL))
    di=$((idle - PREV_IDLE))
    if [[ "${dt}" -le 0 ]]; then
        dt=1
    fi
    cpu_pct="$(awk -v dt="$dt" -v di="$di" 'BEGIN { printf "%.2f", 100.0 * (1.0 - di / dt) }')"
    PREV_IDLE="${idle}"
    PREV_TOTAL="${total}"

    # Trailing \n in awk printf is REQUIRED so `read` exits 0 under `set -e`
    read -r ram_total ram_used ram_pct < <(free -m | awk '/^Mem:/ { printf "%d %d %.2f\n", $2, $3, ($3/$2)*100.0 }')
    read -r disk_used disk_avail disk_pct < <(df -BG / | awk 'NR==2 { gsub(/G/,"",$3); gsub(/G/,"",$4); gsub(/%/,"",$5); printf "%s %s %s\n", $3, $4, $5 }')
    pwr_w="$(read_power_watts "${cpu_pct}")"

    echo "${iso_ts},${elapsed},${JOB_NAME},${cpu_pct},${ram_used},${ram_total},${ram_pct},${disk_used},${disk_avail},${disk_pct},${pwr_w}" >> "${CSV}"
}

case "${ACTION}" in
    start)
        mkdir -p "${OUT_DIR}"
        START_TS="$(date +%s)"
        echo "${START_TS}" > "${START_FILE}"
        echo "timestamp_utc,elapsed_s,job,cpu_pct,ram_used_mb,ram_total_mb,ram_pct,disk_used_gb,disk_avail_gb,disk_pct,power_watts" > "${CSV}"

        # Record immediate baseline sample synchronously so even very short jobs always have valid deltas
        read_cpu_jiffies
        sleep 0.25
        record_sample

        nohup bash "$0" _loop "${JOB_NAME}" "${OUT_DIR}" </dev/null >/dev/null 2>&1 &
        echo $! > "${PID_FILE}"
        echo "[Telemetry] Started monitor for job '${JOB_NAME}' (PID $(cat "${PID_FILE}")) -> ${CSV}"
        ;;

    _loop)
        START_TS="$(cat "${START_FILE}" 2>/dev/null || date +%s)"
        read_cpu_jiffies
        while true; do
            sleep 2
            record_sample
        done
        ;;

    stop)
        if [[ -f "${PID_FILE}" ]]; then
            kill "$(cat "${PID_FILE}")" 2>/dev/null || true
            rm -f "${PID_FILE}"
        fi
        # Record guaranteed end-of-job sample
        if [[ -f "${CSV}" ]]; then
            START_TS="$(cat "${START_FILE}" 2>/dev/null || date +%s)"
            read_cpu_jiffies
            sleep 0.25
            record_sample
        fi
        rm -f "${START_FILE}"
        python3 "$(dirname "$0")/telemetry_report.py" --summarize-job "${JOB_NAME}" --input "${CSV}" --output "${OUT_DIR}"
        ;;

    *)
        echo "Usage: $0 {start|stop} <job_name> <out_dir>" >&2
        exit 1
        ;;
esac
