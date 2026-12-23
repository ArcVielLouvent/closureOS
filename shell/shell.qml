// Closure OS — Quickshell entry point (PRTS-Crimson). Installed in /etc/xdg/quickshell/prts/
// Run: qs -c prts      Toggle:  qs -c prts ipc call launcher toggle | power toggle
import Quickshell
import qs.modules

ShellRoot {
    Dock {}
    Hud {}
    Companion {}
    Launcher {}
}
