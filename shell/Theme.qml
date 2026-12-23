// Closure OS — design tokens global (PRTS-Crimson).
pragma Singleton
import QtQuick
import Quickshell

Singleton {
    // Palet
    readonly property color black: "#000000"
    readonly property color charcoal: "#0b0b0b"
    readonly property color slab: "#16171a"
    readonly property color crimson: "#e60026"
    readonly property color crimsonBright: "#ff1a3c"
    readonly property color crimsonDeep: "#7a0016"
    readonly property color textPrimary: "#ffffff"
    readonly property color textSecondary: "#a0a0a0"
    readonly property color line: "#2a2a2e"
    readonly property color panel: "#eb0b0b0b"   // charcoal ~92% (ARGB)
    readonly property color scrim: "#aa000000"

    // Tipografi
    readonly property string mono: "JetBrains Mono"
    readonly property int fontSmall: 10
    readonly property int fontBody: 12
    readonly property int fontLarge: 15
    readonly property int fontClock: 28

    // Geometri
    readonly property int chamfer: 14
    readonly property int border: 2
    readonly property int gap: 10
    readonly property int dockWidth: 64
    readonly property int dockIcon: 26
    readonly property int barHeight: 68
    readonly property int hudWidth: 400
    readonly property int hudHeight: 60

    // Asset location (bundled by the build in /usr/share/closure-os; override for development)
    readonly property string shareDir: Quickshell.env("CLOSURE_SHARE") || "/usr/share/closure-os"
    readonly property string iconDir: shareDir + "/icons/"
    readonly property string spriteDir: shareDir + "/sprites/"
    readonly property var sprites: [
        { file: "act1_launch.png", label: "ACT I // LAUNCH" },
        { file: "act2_victoria.png", label: "ACT II // VICTORIA ARC" },
        { file: "act3_prts.png", label: "ACT III // PRTS ARC" }
    ]
    readonly property string libDir: "/usr/lib/closure-os"
}
