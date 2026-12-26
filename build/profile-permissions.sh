#!/usr/bin/env bash
# mkarchiso copies airootfs with --no-preserve=mode, so a program that is not listed in the
# profile's file_permissions arrives in the live system without its execute bit. This lists every
# executable staged in airootfs, keeping whatever mode the profile already sets explicitly.
#   profile-permissions.sh <airootfs> <profiledef.sh>
set -euo pipefail

airootfs="${1:?airootfs directory}"
profiledef="${2:?profiledef.sh}"

{
    printf '\n# executables staged by the build (added by build/profile-permissions.sh)\n'
    while IFS= read -r -d '' file; do
        grep -qF "[\"/${file}\"]=" "${profiledef}" || printf 'file_permissions["/%s"]="0:0:755"\n' "${file}"
    done < <(cd "${airootfs}" && find . -type f -perm -u+x -printf '%P\0' | sort -z)
} > "${profiledef}.executables"
cat "${profiledef}.executables" >> "${profiledef}"
rm -f "${profiledef}.executables"
