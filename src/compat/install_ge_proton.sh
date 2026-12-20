#!/usr/bin/env bash
# Closure OS — One-Click GE-Proton Runtime Installer (/opt/closure-os/proton/current)
# Downloads the latest GloriousEggroll Proton release from GitHub and links it as the active Proton engine.
set -euo pipefail

DEST_ROOT="/opt/closure-os/proton"
mkdir -p "${DEST_ROOT}"

echo "[Closure Proton Installer] Querying latest GE-Proton release..."
TAR_URL="$(curl -fsSL https://api.github.com/repos/GloriousEggroll/proton-ge-custom/releases/latest | jq -r '.assets[] | select(.name | endswith(".tar.gz")) | .browser_download_url' | head -n1)"
if [[ -z "${TAR_URL}" || "${TAR_URL}" == "null" ]]; then
    echo "Failed to resolve GE-Proton download URL." >&2
    exit 1
fi

ARCHIVE="/tmp/$(basename "${TAR_URL}")"
echo "[Closure Proton Installer] Downloading ${TAR_URL}..."
curl -fL "${TAR_URL}" -o "${ARCHIVE}"

echo "[Closure Proton Installer] Extracting into ${DEST_ROOT}..."
tar -xzf "${ARCHIVE}" -C "${DEST_ROOT}"
rm -f "${ARCHIVE}"

LATEST_DIR="$(ls -1d "${DEST_ROOT}"/GE-Proton* | sort -V | tail -n1)"
ln -sfn "${LATEST_DIR}" "${DEST_ROOT}/current"
echo "[Closure Proton Installer] Installed and activated: ${LATEST_DIR} -> ${DEST_ROOT}/current"
