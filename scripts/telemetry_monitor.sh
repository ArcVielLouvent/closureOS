#!/usr/bin/env bash
# Closure OS — Per-Job Resource Telemetry Monitor (RAM, CPU, Power/Energy, Disk Storage)
# Runs in the background of EVERY GitHub Actions job and writes time-series CSV + JSON summary.
set -euo pipefail

ACTION="${1:-start}"
JOB_NAME="${2:-unknown_job}"
OUT_DIR="${3:-telemetry/${JOB_NAME}}"
PID_FILE="/tmp/closure_telemetry_${JOB_NAME}.pid"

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

case "${ACTION}" in
    start)
        mkdir -p "${OUT_DIR}"
        CSV="${OUT_DIR}/samples.csv"
        echo "timestamp_utc,elapsed_s,job,cpu_pct,ram_used_mb,ram_total_mb,ram_pct,disk_used_gb,disk_avail_gb,disk_pct,power_watts" > "${CSV}"

        (
            START_TS="$(date +%s)"
            read -r _ u1 n1 s1 i1 w1 q1 sq1 _ < /proc/stat
            PREV_IDLE=$((i1 + w1))
            PREV_TOTAL=$((u1 + n1 + s1 + i1 + w1 + q1 + sq1))

            while true; do
                sleep 2
                NOW_TS="$(date +%s)"
                ELAPSED=$((NOW_TS - START_TS))
                ISO_TS="$(date -u +%Y-%m-%dT%H:%M:%SZ)"

                read -r _ u2 n2 s2 i2 w2 q2 sq2 _ < /proc/stat
                IDLE=$((i2 + w2))
                TOTAL=$((u2 + n2 + s2 + i2 + w2 + q2 + sq2))
                DT=$((TOTAL - PREV_TOTAL))
                DI=$((IDLE - PREV_IDLE))
                [[ "${DT}" -le 0 ]] && DT=1
                CPU_PCT="$(awk -v dt="$DT" -v di="$DI" 'BEGIN { printf "%.2f", 100.0 * (1.0 - di / dt) }')"
                PREV_IDLE="${IDLE}"
                PREV_TOTAL="${TOTAL}"

                read -r RAM_TOTAL RAM_USED RAM_PCT < <(free -m | awk '/^Mem:/ { printf "%d %d %.2f", $2, $3, ($3/$2)*100.0 }')
                read -r DISK_USED DISK_AVAIL DISK_PCT < <(df -BG / | awk 'NR==2 { gsub(/G/,"",$3); gsub(/G/,"",$4); gsub(/%/,"",$5); printf "%s %s %s", $3, $4, $5 }')
                PWR_W="$(read_power_watts "${CPU_PCT}")"

                echo "${ISO_TS},${ELAPSED},${JOB_NAME},${CPU_PCT},${RAM_USED},${RAM_TOTAL},${RAM_PCT},${DISK_USED},${DISK_AVAIL},${DISK_PCT},${PWR_W}" >> "${CSV}"
            done
        ) >/dev/null 2>&1 &
        echo $! > "${PID_FILE}"
        echo "[Telemetry] Started monitor for job '${JOB_NAME}' (PID $(cat "${PID_FILE}")) -> ${CSV}"
        ;;

    stop)
        if [[ -f "${PID_FILE}" ]]; then
            kill "$(cat "${PID_FILE}")" 2>/dev/null || true
            rm -f "${PID_FILE}"
        fi
        python3 "$(dirname "$0")/telemetry_report.py" --summarize-job "${JOB_NAME}" --input "${OUT_DIR}/samples.csv" --output "${OUT_DIR}"
        ;;

    *)
        echo "Usage: $0 {start|stop} <job_name> <out_dir>" >&2
        exit 1
        ;;
esac
