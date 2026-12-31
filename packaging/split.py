#!/usr/bin/env python3
"""Cuts the staged Closure OS tree into the trees of the four pacman packages.

    split.py STAGE_DIR OUT_DIR PINNED_DATE

Only files that belong to Closure OS are packaged. Files owned by Arch packages (os-release,
pacman.conf, tlp.conf, ...) and machine state written by the installer or by the running system
stay unmanaged, so an update never conflicts with them or overwrites local settings.
"""
import fnmatch
import shutil
import sys
from pathlib import Path

# first match wins
RULES = [
    ("shell", ["etc/xdg/quickshell/*", "etc/xdg/labwc/*", "etc/closure-os/labwc/*", "etc/closure-os/dunst/*",
               "etc/closure-os/alacritty/*", "usr/local/bin/closure-ws", "usr/local/bin/closure-shell-guard",
               "usr/local/bin/closure-media"]),
    ("themes", ["usr/share/closure-os/wallpapers/*", "usr/share/closure-os/sprites/*", "usr/share/closure-os/icons/*",
                "usr/share/closure-os/companion/*",
                "usr/share/themes/*", "usr/share/sddm/*", "usr/share/plymouth/*", "usr/share/grub/*",
                "usr/share/icons/*"]),
    (None, ["etc/closure-os/active-mode.json"]),  # state
    ("core", ["usr/lib/closure-os/*", "usr/libexec/closure-os/*",
              "usr/lib/initcpio/*/closure-*", "usr/local/bin/*", "usr/share/closure-os/*",
              "etc/closure-os/*", "etc/systemd/system/closure-*", "etc/systemd/system/cardinal-*",
              "etc/systemd/system.conf.d/*closure*", "etc/binfmt.d/closure-*", "etc/pacman.d/hooks/*",
              "etc/grub.d/*closure*", "usr/share/libalpm/hooks/*closure*",
              "etc/profile.d/closure-*", "etc/modprobe.d/closure-*", "etc/modules-load.d/closure-*", "usr/share/polkit-1/rules.d/*closure*",
              "usr/share/polkit-1/actions/org.closureos.policy", "usr/share/applications/closure*",
              "usr/share/mime/packages/closure*", "usr/share/glib-2.0/schemas/*closure*",
              "etc/NetworkManager/conf.d/*closure*", "etc/pipewire/pipewire.conf.d/*closure*",
              "etc/wireplumber/wireplumber.conf.d/*closure*", "etc/ssh/sshd_config.d/*closure*",
              "var/backups/closure-os-core/*", "etc/systemd/system/*.d/*closure*", "etc/systemd/zram-generator.conf",
              "etc/chromium/policies/managed/closure-*", "etc/opt/chrome/policies/managed/closure-*"]),
]


def owner(rel: str):
    for package, patterns in RULES:
        if any(fnmatch.fnmatch(rel, p) for p in patterns):
            return package
    return None


def main() -> int:
    stage, out, pinned = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3].strip()
    counts = {"core": 0, "shell": 0, "themes": 0}
    for path in sorted(stage.rglob("*")):
        if path.is_dir() and not path.is_symlink():
            continue
        rel = path.relative_to(stage).as_posix()
        package = owner(rel)
        if package:
            target = out / package / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, target, follow_symlinks=False)
            counts[package] += 1
    server = f"https://archive.archlinux.org/repos/{pinned}" if pinned else "https://geo.mirror.pkgbuild.com"
    mirrorlist = out / "mirrorlist/etc/pacman.d/closure-mirrorlist"
    mirrorlist.parent.mkdir(parents=True, exist_ok=True)
    lines = ["# Arch snapshot tested by Closure OS CI; moved forward by closure-os-mirrorlist updates"]
    if pinned:  # package files come from the Arch mirrors, the databases (and so every version) from the snapshot
        lines.append("CacheServer = https://geo.mirror.pkgbuild.com/$repo/os/$arch")
    lines.append(f"Server = {server}/$repo/os/$arch")
    mirrorlist.write_text("\n".join(lines) + "\n")
    print(counts)
    return 0 if all(counts.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
