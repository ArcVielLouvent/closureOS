#!/usr/bin/env bash
# Builds the Closure OS packages and their pacman repository into $REPO_OUT (needs makepkg, i.e. Arch).
set -euo pipefail
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
REPO_OUT="${REPO_OUT:-${REPO_ROOT}/dist/repo}"
PIN="${CLOSURE_PIN-$(cat "${REPO_ROOT}/packaging/pinned-date")}"
# newer builds must compare higher: UTC date and time
PKGVER="${CLOSURE_PKGVER:-$(date -u +%Y%m%d.%H%M)}"

work="$(mktemp -d)"
trap 'rm -rf "${work}"' EXIT
bash "${REPO_ROOT}/build/build-iso.sh" --stage "${work}/stage"
python3 "${REPO_ROOT}/packaging/split.py" "${work}/stage" "${work}/split" "${PIN}"
mkdir -p "${work}/build" "${work}/out" "${REPO_OUT}"
cp "${REPO_ROOT}/packaging/PKGBUILD" "${work}/build/"

run_makepkg=(env CLOSURE_SPLIT="${work}/split" CLOSURE_PKGVER="${PKGVER}" PKGDEST="${work}/out"
             BUILDDIR="${work}/build/tmp" SRCDEST="${work}/build" LOGDEST="${work}/build" PKGEXT=.pkg.tar.zst
             makepkg --force --nodeps --noconfirm)
if [[ "${EUID}" -eq 0 ]]; then  # makepkg refuses to run as root
    id -u closure-builder >/dev/null 2>&1 || useradd -M closure-builder
    chown -R closure-builder "${work}"
    chmod 755 "${work}"
    (cd "${work}/build" && runuser -u closure-builder -- "${run_makepkg[@]}")
else
    (cd "${work}/build" && "${run_makepkg[@]}")
fi

rm -f "${REPO_OUT}"/*.pkg.tar.zst "${REPO_OUT}"/closure-os.db* "${REPO_OUT}"/closure-os.files*
cp "${work}"/out/*.pkg.tar.zst "${REPO_OUT}/"
# files owned by the build user instead of root would break sudo and the installed system
for pkg in "${REPO_OUT}"/*.pkg.tar.zst; do
    listing="$(tar --zstd -tvf "${pkg}" --numeric-owner)"
    if awk '$2 != "0/0"' <<<"${listing}" | grep . >&2; then
        echo "Error: ${pkg##*/} contains files not owned by root" >&2
        exit 1
    fi
done
(cd "${REPO_OUT}" && repo-add -q closure-os.db.tar.gz ./*.pkg.tar.zst)
# release assets cannot be symlinks
for db in db files; do
    rm -f "${REPO_OUT}/closure-os.${db}"
    cp "${REPO_OUT}/closure-os.${db}.tar.gz" "${REPO_OUT}/closure-os.${db}"
done
ls -l "${REPO_OUT}"
