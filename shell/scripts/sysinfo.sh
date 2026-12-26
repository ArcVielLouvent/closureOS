#!/bin/sh
# Closure OS — lightweight CPU/RAM/Net/Bat/Vol/BT/PSI/zram/Cardinal polling (default 2 s).
# Prints ONE JSON line per cycle to stdout; Quickshell (SysInfo.qml) reads it with SplitParser.
# Plain POSIX sh + awk: no heavy forks (only wpctl and jq, when available).
INTERVAL="${1:-2}"
STATE_FILE="${CARDINAL_STATE_FILE:-/run/cardinal/state.json}"
prev_total=0
prev_idle=0
tick=0
ssid=""

while :; do
    # --- CPU (delta /proc/stat)
    # shellcheck disable=SC2046
    set -- $(awk '/^cpu /{idle=$5+$6; total=0; for (i=2;i<=NF;i++) total+=$i; print total, idle}' /proc/stat)
    total="${1:-0}"; idle="${2:-0}"
    dt=$((total - prev_total)); di=$((idle - prev_idle))
    if [ "$dt" -gt 0 ] && [ "$prev_total" -gt 0 ]; then cpu=$(( (100 * (dt - di)) / dt )); else cpu=0; fi
    prev_total="$total"; prev_idle="$idle"

    # --- RAM %
    ram="$(awk '/^MemTotal/{t=$2} /^MemAvailable/{a=$2} END{if (t>0) printf "%d", (t-a)*100/t; else print 0}' /proc/meminfo)"

    # --- Network: wifi / eth / off + signal strength 0-4
    net="off"; sig=0
    for n in /sys/class/net/*; do
        name="${n##*/}"
        [ "$name" = "lo" ] && continue
        [ "$(cat "$n/operstate" 2>/dev/null)" = "up" ] || continue
        if [ -d "$n/wireless" ] || [ -d "$n/phy80211" ]; then
            net="wifi"
            q="$(awk -v i="$name:" '$1==i {gsub("\\.","",$3); print int($3)}' /proc/net/wireless 2>/dev/null)"
            q="${q:-0}"
            sig=$(( (q * 4 + 34) / 70 )); [ "$sig" -gt 4 ] && sig=4
            break
        fi
        net="eth"; sig=4
    done

    # --- Battery
    bat=-1; bstate="none"
    for b in /sys/class/power_supply/BAT*; do
        [ -r "$b/capacity" ] || continue
        bat="$(cat "$b/capacity")"
        bstate="$(cat "$b/status" 2>/dev/null | tr 'A-Z' 'a-z')"
        break
    done

    # --- Volume (PipeWire/WirePlumber)
    vol=0; muted=false
    if command -v wpctl >/dev/null 2>&1; then
        v="$(wpctl get-volume @DEFAULT_AUDIO_SINK@ 2>/dev/null)"
        case "$v" in *MUTED*) muted=true ;; esac
        vol="$(printf '%s' "$v" | awk '{printf "%d", $2*100}')"
        vol="${vol:-0}"
    fi

    # --- Bluetooth (rfkill sysfs: state 1 = on)
    bt=false
    for r in /sys/class/rfkill/rfkill*; do
        [ "$(cat "$r/type" 2>/dev/null)" = "bluetooth" ] || continue
        [ "$(cat "$r/state" 2>/dev/null)" = "1" ] && bt=true
        break
    done

    # --- Memory PSI (avg10) and zram usage (MiB of original data)
    psi="$(awk '/^some/{split($2,a,"="); print a[2]}' /proc/pressure/memory 2>/dev/null)"
    psi="${psi:-0.00}"
    zram=0
    if [ -r /sys/block/zram0/mm_stat ]; then
        zram="$(awk '{printf "%d", $1/1048576}' /sys/block/zram0/mm_stat)"
    fi

    # --- Cardinal SAO
    cst="offline"; gm=false; rec=0
    if [ -r "$STATE_FILE" ] && command -v jq >/dev/null 2>&1; then
        # shellcheck disable=SC2046
        set -- $(jq -r '[(.status // "unknown"), (.gaming_mode // false), (.counters.total_recoveries // 0)] | @tsv' "$STATE_FILE" 2>/dev/null)
        cst="${1:-offline}"; gm="${2:-false}"; rec="${3:-0}"
    fi

    # --- Screen brightness (first backlight device), -1 when there is none
    bright=-1
    for d in /sys/class/backlight/*; do
        [ -r "$d/max_brightness" ] || continue
        m="$(cat "$d/max_brightness")"
        [ "$m" -gt 0 ] && bright=$(( $(cat "$d/brightness") * 100 / m ))
        break
    done

    # --- Wi-Fi network name; asked only every 5th cycle (nmcli is the costly call here)
    if [ "$net" = "wifi" ]; then
        if [ $((tick % 5)) -eq 0 ] && command -v nmcli >/dev/null 2>&1; then
            ssid="$(nmcli -t -f NAME connection show --active 2>/dev/null | head -n 1 | tr -d '"\\')"
        fi
    else
        ssid=""
    fi
    tick=$((tick + 1))

    printf '{"ssid":"%s","bright":%s,"cpu":%s,"ram":%s,"net":"%s","sig":%s,"bat":%s,"bstate":"%s","vol":%s,"muted":%s,"bt":%s,"psi":%s,"zram":%s,"cardinal":"%s","gaming":%s,"rec":%s}\n' \
        "$ssid" "$bright" "$cpu" "$ram" "$net" "$sig" "$bat" "$bstate" "$vol" "$muted" "$bt" "$psi" "$zram" "$cst" "$gm" "$rec"
    sleep "$INTERVAL"
done
