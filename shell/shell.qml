// Closure OS — Quickshell entry point (PRTS-Crimson). Installed in /etc/xdg/quickshell/prts/
// Run: qs -c prts      Toggle:  qs -c prts ipc call launcher toggle | power toggle | panel toggle
import Quickshell
import qs.modules

ShellRoot {
    Dock {}
    Hud {}
    Companion {}
    CardinalWidget {}
    Launcher {}
    QuickPanel {}
    PowerMenu {}
    Notifications {}
    Osd {}
    Reveal {}
}
