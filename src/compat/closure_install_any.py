#!/usr/bin/env python3
"""Closure OS — open any downloaded program and install or run it.

One entry point for Windows programs (.exe/.msi/.bat, through the integrated Proton runtime),
Java programs, Arch packages, AppImages and Flatpak files. Used by the file manager ("Install with
Closure"), the app launcher (which opens a file chooser) and the Control Hub. Every command is an argv list; nothing is passed through a shell.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
from closure_proton_runner import prefix_for  # noqa: E402  (same folder: one naming rule for prefixes)

FLATHUB_REPO = "https://dl.flathub.org/repo/flathub.flatpakrepo"

# Windows installers of programs that exist as real Linux packages. The native one is faster and sees the
# system's own Java, fonts and files; a Windows copy under Proton sees none of what Windows installed.
NATIVE_PACKAGES = (
    (r"^zap[ _-]?(\d|windows|setup)|^zaproxy", "zaproxy", "OWASP ZAP"),
    (r"^vs ?code(user)?setup|^visualstudiocode", "code", "Visual Studio Code"),
    (r"^obs[ _-]studio", "obs-studio", "OBS Studio"),
    (r"^vlc[ _-]", "vlc", "VLC"),
    (r"^firefox[ _-]", "firefox", "Firefox"),
    (r"^gimp[ _-]", "gimp", "GIMP"),
    (r"^blender[ _-]", "blender", "Blender"),
    (r"^discordsetup", "discord", "Discord"),
    (r"^steamsetup", "steam", "Steam"),
    (r"^libreoffice[ _-]", "libreoffice-fresh", "LibreOffice"),
    (r"^audacity[ _-]", "audacity", "Audacity"),
    (r"^7z\d", "7zip", "7-Zip"),
    (r"^node-v\d", "nodejs", "Node.js"),
    (r"^(jdk|jre|openjdk|jre-\d|jdk-\d)", "jre-openjdk", "Java"),
)


def native_package(filename: str) -> Optional[Tuple[str, str]]:
    """('zaproxy', 'OWASP ZAP') for a Windows installer whose program is in the Arch repositories."""
    name = filename.lower()
    for pattern, package, title in NATIVE_PACKAGES:
        if re.search(pattern, name):
            return package, title
    return None


def java_available() -> bool:
    return shutil.which("java") is not None


KIND_LABELS = {
    "windows-exe": "Windows program",
    "windows-msi": "Windows installer package",
    "windows-batch": "Windows batch script",
    "java": "Java program",
    "pacman": "Arch Linux package",
    "appimage": "AppImage application",
    "flatpak": "Flatpak application",
    "deb": "Debian package",
    "rpm": "RPM package",
    "unknown": "Unrecognised file",
}


@dataclass
class Plan:
    kind: str
    summary: str
    argv: Optional[List[str]] = None  # command to run, or None when another route is used
    search: str = ""  # package name to look up instead (foreign package formats)
    native: Optional[Tuple[str, str]] = None  # (package, program) that replaces a Windows installer


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9._-]+", "-", text.strip().lower()).strip("-.") or "app"


def search_term(filename: str) -> str:
    """'discord-canary_0.0.1_amd64.deb' -> 'discord-canary'."""
    stem = re.sub(r"\.(deb|rpm)$", "", filename, flags=re.IGNORECASE)
    return slugify(re.split(r"[_-]v?\d", stem, maxsplit=1)[0])


def detect_kind(path: Path) -> str:
    name = path.name.lower()
    try:
        with path.open("rb") as fh:
            head = fh.read(12)
    except OSError:
        return "unknown"
    if re.search(r"\.pkg\.tar\.(zst|xz|gz)$", name):
        return "pacman"
    if name.endswith((".flatpak", ".flatpakref")):
        return "flatpak"
    if name.endswith(".deb"):
        return "deb"
    if name.endswith(".rpm"):
        return "rpm"
    if name.endswith(".jar"):
        return "java"
    if name.endswith(".msi"):
        return "windows-msi"
    if name.endswith((".bat", ".cmd")):
        return "windows-batch"
    if name.endswith(".exe") or head[:2] == b"MZ":
        return "windows-exe"
    if name.endswith(".appimage") or (head[:4] == b"\x7fELF" and head[8:10] == b"AI"):
        return "appimage"
    return "unknown"


def plan(path: Path) -> Plan:
    kind = detect_kind(path)
    if kind.startswith("windows-"):
        prefix = prefix_for(str(path))
        summary = f"Runs inside its own Proton prefix '{prefix}', isolated from other apps."
        native = native_package(path.name)
        if native:
            summary = (f"{native[1]} has a native Linux version (recommended). The Windows copy runs in its own "
                       "Proton prefix and cannot see Java or other programs installed in Windows.")
        return Plan(kind, summary, ["closure-proton", "--prefix", prefix, str(path)], native=native)
    if kind == "java":
        summary = "Runs with the Java runtime of Closure OS."
        if not java_available():
            summary = "Needs Java. Closure OS installs it first (asks for your password), then runs the program."
        return Plan(kind, summary, ["java", "-jar", str(path)])
    if kind == "pacman":
        return Plan(kind, "Installed system-wide with pacman (asks for your password).",
                    ["pkexec", "/usr/bin/pacman", "-U", "--noconfirm", str(path)])
    if kind == "appimage":
        return Plan(kind, "Copied to ~/Applications and added to the app launcher.")
    if kind == "flatpak":
        return Plan(kind, "Installed for your user with Flatpak (sandboxed).",
                    ["flatpak", "install", "--user", "-y", str(path)])
    if kind in ("deb", "rpm"):
        term = search_term(path.name)
        return Plan(kind, f"This format is built for another distribution. Closure OS will look for '{term}' "
                          "in the Arch repositories and Flathub instead.", search=term)
    return Plan(kind, "Closure OS does not know how to open this file.")


def write_desktop_entry(name: str, exec_line: str, home: Path, comment: str) -> Path:
    apps = home / ".local" / "share" / "applications"
    apps.mkdir(parents=True, exist_ok=True)
    entry = apps / f"closure-{slugify(name)}.desktop"
    entry.write_text(
        "[Desktop Entry]\nType=Application\n"
        f"Name={name}\nComment={comment}\nExec={exec_line}\n"
        "Icon=/usr/share/closure-os/icons/closure-emblem-128.png\nTerminal=false\nCategories=Utility;\n",
        encoding="utf-8",
    )
    return entry


def _quote_exec(arg: str) -> str:
    """Quote one argument for a .desktop Exec= line."""
    escaped = arg.replace("\\", "\\\\").replace('"', '\\"').replace("`", "\\`").replace("$", "\\$")
    return '"' + escaped.replace("%", "%%") + '"'


def install_appimage(path: Path, home: Optional[Path] = None) -> Path:
    home = home or Path.home()
    target_dir = home / "Applications"
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / path.name
    if path.resolve() != target.resolve():
        shutil.copy2(path, target)
    os.chmod(target, 0o755)
    name = re.split(r"[_-]v?\d", path.stem, maxsplit=1)[0] or path.stem
    write_desktop_entry(name, _quote_exec(str(target)), home, "AppImage application")
    return target


def add_windows_shortcut(path: Path, home: Optional[Path] = None) -> Path:
    home = home or Path.home()
    line = f"closure-proton --prefix {prefix_for(str(path))} {_quote_exec(str(path))}"
    return write_desktop_entry(path.stem, line, home, "Windows application (Proton)")


def launch_gui(path: Path) -> int:
    import gi

    gi.require_version("Gtk", "3.0")
    from gi.repository import GLib, Gtk  # type: ignore

    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "ui"))
    from closure_gtk import apply_theme, emblem_image  # type: ignore

    GLib.set_prgname("closure-install")
    apply_theme()
    steps = plan(path)
    win = Gtk.Window(title="Install with Closure")
    win.set_default_size(560, 380)
    win.connect("destroy", Gtk.main_quit)
    root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, margin=16)
    win.add(root)

    head = Gtk.Box(spacing=12)
    head.pack_start(emblem_image(48), False, False, 0)
    titles = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
    for text, cls in ((path.name, "cl-title"), (KIND_LABELS[steps.kind], "cl-section")):
        label = Gtk.Label(label=text, xalign=0)
        label.set_ellipsize(3)  # end
        label.get_style_context().add_class(cls)
        titles.pack_start(label, False, False, 0)
    head.pack_start(titles, True, True, 0)
    root.pack_start(head, False, False, 0)

    info = Gtk.Label(label=steps.summary, xalign=0)
    info.set_line_wrap(True)
    root.pack_start(info, False, False, 0)

    log = Gtk.TextView(editable=False, wrap_mode=Gtk.WrapMode.WORD_CHAR)
    scroll = Gtk.ScrolledWindow()
    scroll.add(log)
    log.show()
    scroll.set_no_show_all(True)  # no empty black box before there is something to say
    root.pack_start(scroll, True, True, 0)

    buttons = Gtk.Box(spacing=8, halign=Gtk.Align.END)
    cancel = Gtk.Button(label="Close")
    cancel.connect("clicked", lambda *_: win.destroy())
    go_label = {"windows-exe": "Run", "windows-batch": "Run", "java": "Run", "deb": "Find alternative",
                "rpm": "Find alternative"}
    go = Gtk.Button(label=go_label.get(steps.kind, "Install"))
    go.get_style_context().add_class("suggested-action")
    go.set_sensitive(steps.kind != "unknown")
    shortcut = Gtk.CheckButton(label="Add to app launcher")
    shortcut.set_active(True)
    if steps.kind.startswith("windows-"):
        buttons.pack_start(shortcut, False, False, 0)
    buttons.pack_start(cancel, False, False, 0)
    buttons.pack_start(go, False, False, 0)
    native_button = None
    if steps.native:
        go.get_style_context().remove_class("suggested-action")
        go.set_label("Run Windows version")
        native_button = Gtk.Button(label=f"Install {steps.native[1]} for Linux")
        native_button.get_style_context().add_class("suggested-action")
        buttons.pack_start(native_button, False, False, 0)
    root.pack_start(buttons, False, False, 0)

    def say(line: str) -> None:
        def _add() -> bool:
            scroll.show()
            buf = log.get_buffer()
            buf.insert(buf.get_end_iter(), line + "\n")
            log.scroll_to_iter(buf.get_end_iter(), 0, False, 0, 0)
            return False

        GLib.idle_add(_add)

    def stream(argv: List[str]) -> int:
        say("$ " + " ".join(argv))
        proc = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        assert proc.stdout is not None
        for line in proc.stdout:
            say(line.rstrip("\n"))
        return proc.wait()

    def install_package(package: str) -> bool:
        return stream(["pkexec", "/usr/bin/pacman", "-S", "--needed", "--noconfirm", package]) == 0

    def work() -> None:
        try:
            if steps.kind == "appimage":
                say(f"Installed to {install_appimage(path)}")
                return
            if steps.search:
                subprocess.Popen(["closure-control-hub", "--tab", "packages", "--search", steps.search])
                say(f"Opened the app store searching for '{steps.search}'.")
                return
            assert steps.argv
            if steps.kind.startswith("windows-") and shortcut.get_active():
                say(f"Launcher entry: {add_windows_shortcut(path)}")
            if steps.kind == "flatpak":
                subprocess.run(["flatpak", "remote-add", "--user", "--if-not-exists", "flathub", FLATHUB_REPO],
                               check=False, capture_output=True)
            if steps.kind == "java" and not java_available() and not install_package("jre-openjdk"):
                say("Java was not installed, so the program cannot start.")
                return
            rc = stream(steps.argv)
            say("Finished successfully." if rc == 0 else f"Exited with code {rc}.")
        except Exception as exc:  # shown to the user in the log
            say(f"Error: {exc}")
        finally:
            GLib.idle_add(go.set_sensitive, True)

    def start(*_a) -> None:
        go.set_sensitive(False)
        threading.Thread(target=work, daemon=True).start()

    go.connect("clicked", start)

    if native_button is not None:
        def native_work() -> None:
            package, title = steps.native  # type: ignore[misc]
            try:
                done = install_package(package)
                say(f"{title} is installed. Open it from the app launcher." if done
                    else f"{title} was not installed; see the messages above.")
            except OSError as exc:
                say(f"Error: {exc}")
            finally:
                GLib.idle_add(native_button.set_sensitive, True)

        def start_native(*_a) -> None:
            native_button.set_sensitive(False)
            threading.Thread(target=native_work, daemon=True).start()

        native_button.connect("clicked", start_native)
    win.show_all()
    Gtk.main()
    return 0


FILE_PATTERNS = ("*.exe", "*.EXE", "*.msi", "*.MSI", "*.bat", "*.cmd", "*.jar", "*.AppImage", "*.appimage",
                 "*.pkg.tar.zst", "*.pkg.tar.xz", "*.flatpak", "*.flatpakref", "*.deb", "*.rpm")


def choose_file() -> Optional[Path]:
    """Opened from the app launcher there is no file yet: ask for one instead of exiting silently."""
    import gi

    gi.require_version("Gtk", "3.0")
    from gi.repository import GLib, Gtk  # type: ignore

    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "ui"))
    from closure_gtk import apply_theme  # type: ignore

    GLib.set_prgname("closure-install")
    apply_theme()
    dialog = Gtk.FileChooserDialog(title="Choose a program to install or run", action=Gtk.FileChooserAction.OPEN)
    dialog.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Open", Gtk.ResponseType.ACCEPT)
    dialog.set_default_size(760, 480)
    dialog.set_current_folder(GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DOWNLOAD)
                              or str(Path.home()))
    programs = Gtk.FileFilter()
    programs.set_name("Programs and packages")
    for pattern in FILE_PATTERNS:
        programs.add_pattern(pattern)
    dialog.add_filter(programs)
    everything = Gtk.FileFilter()
    everything.set_name("All files")
    everything.add_pattern("*")
    dialog.add_filter(everything)
    chosen = dialog.get_filename() if dialog.run() == Gtk.ResponseType.ACCEPT else None
    dialog.destroy()
    while Gtk.events_pending():
        Gtk.main_iteration()
    return Path(chosen) if chosen else None


def main() -> int:
    if len(sys.argv) > 2:
        print("usage: closure-install [FILE]", file=sys.stderr)
        return 2
    if len(sys.argv) == 1:
        picked = choose_file()
        return launch_gui(picked) if picked else 0
    path = Path(sys.argv[1]).expanduser().resolve()
    if not path.is_file():
        print(f"closure-install: no such file: {path}", file=sys.stderr)
        return 1
    return launch_gui(path)


if __name__ == "__main__":
    sys.exit(main())
