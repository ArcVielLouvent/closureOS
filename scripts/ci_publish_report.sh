#!/usr/bin/env bash
# Pushes the results of one CI job to the `ci-reports` branch, so a run can be read with plain git.
#   ci_publish_report.sh <job-name> <job-result> [files or directories...]
# Needs GH_TOKEN (contents: write) and the usual GITHUB_* variables. The branch always holds a
# single commit with the newest run of every ref, so screenshots never pile up in history.
set -euo pipefail

job="${1:?job name}"
result="${2:?job result}"
shift 2
remote="${CI_REPORT_REMOTE:-${GITHUB_SERVER_URL:-https://github.com}/${GITHUB_REPOSITORY}.git}"
ref="${GITHUB_REF_NAME:-local}"
dir="$(mktemp -d)"
trap 'rm -rf "${dir}"' EXIT

auth=()
if [[ -n "${GH_TOKEN:-}" ]]; then
    auth=(-c "http.extraheader=AUTHORIZATION: basic $(printf 'x-access-token:%s' "${GH_TOKEN}" | base64 -w0)")
fi

collect() { # collect <source> <destination>: text and screenshots only, long logs keep their tail
    local source="$1" target="$2" file rel
    [[ -e "${source}" ]] || return 0
    if [[ -f "${source}" ]]; then
        set -- "${source}"
    else
        mapfile -t found < <(find "${source}" -type f \
            \( -name '*.json' -o -name '*.md' -o -name '*.log' -o -name '*.txt' -o -name '*.png' \) | sort)
        set -- "${found[@]}"
    fi
    for file in "$@"; do
        [[ -n "${file}" ]] || continue
        if [[ -f "${source}" ]]; then rel="$(basename "${file}")"; else rel="${file#"${source}"/}"; fi
        mkdir -p "$(dirname "${target}/${rel}")"
        if [[ "${file}" != *.png && "$(stat -c%s "${file}")" -gt 800000 ]]; then
            tail -c 800000 "${file}" > "${target}/${rel}"
        else
            cp "${file}" "${target}/${rel}"
        fi
    done
}

for attempt in 1 2 3 4 5 6; do
    rm -rf "${dir:?}"
    before=""
    if git "${auth[@]}" clone -q --depth 1 --branch ci-reports "${remote}" "${dir}" 2>/dev/null; then
        before="$(git -C "${dir}" rev-parse HEAD)"
    else
        git init -q "${dir}"
        git -C "${dir}" remote add origin "${remote}"
    fi
    run="${dir}/${ref//\//-}"
    # a newer run of the same ref replaces the old one
    if [[ -f "${run}/run-id" && "$(<"${run}/run-id")" != "${GITHUB_RUN_ID:-0}" ]]; then
        rm -rf "${run}"
    fi
    mkdir -p "${run}/${job}"
    echo "${GITHUB_RUN_ID:-0}" > "${run}/run-id"
    printf '%s\nresult: %s\ncommit: %s\nfinished: %s\nattempt: %s\n' "${job}" "${result}" \
        "${GITHUB_SHA:-unknown}" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "${GITHUB_RUN_ATTEMPT:-1}" \
        > "${run}/${job}/result.txt"
    for source in "$@"; do
        collect "${source}" "${run}/${job}"
    done

    git -C "${dir}" checkout -q --orphan fresh
    git -C "${dir}" add -A
    git -C "${dir}" -c user.name="closure-ci" -c user.email="closure-ci@users.noreply.github.com" \
        commit -q -m "ci report: ${ref} ${job} ${result}"
    # the lease makes parallel jobs retry instead of overwriting each other
    if git -C "${dir}" "${auth[@]}" -c push.negotiate=false push -q --force-with-lease="ci-reports:${before}" origin fresh:ci-reports; then
        echo "report published: ${ref}/${job} (${result})"
        exit 0
    fi
    echo "ci-reports moved, retrying (${attempt})" >&2
    sleep $((attempt * 5))
done
echo "could not publish the report" >&2
exit 1
