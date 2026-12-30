// Closure OS — global design tokens (PRTS-Crimson): colour, type, geometry and motion.
pragma Singleton
import QtQuick
import Quickshell

Singleton {
    // Palette
    readonly property color black: "#000000"
    readonly property color charcoal: "#0b0b0b"
    readonly property color slab: "#151619"
    readonly property color raised: "#1d1e23"
    readonly property color crimson: "#e60026"
    readonly property color crimsonBright: "#ff1a3c"
    readonly property color crimsonDeep: "#7a0016"
    readonly property color amber: "#ffb347"
    readonly property color textPrimary: "#ffffff"
    readonly property color textSecondary: "#a0a0a0"
    readonly property color textDim: "#75757f"
    readonly property color line: "#33343b"
    readonly property color panel: "#f00b0b0b"    // ARGB, ~94% charcoal
    readonly property color scrim: "#b4000000"
    readonly property color hover: "#2eff1a3c"
    readonly property color pressed: "#55ff1a3c"

    // Type
    readonly property string mono: "JetBrains Mono"
    readonly property int fontTiny: 9
    readonly property int fontSmall: 11
    readonly property int fontBody: 12
    readonly property int fontLarge: 15
    readonly property int fontClock: 16

    // Geometry
    readonly property int chamfer: 14
    readonly property int border: 2
    readonly property int gap: 10
    // the bar and dock stay slim: the laptop screen is 1366x768 and windows need the room
    readonly property int dockWidth: 46
    readonly property int dockCell: 38
    readonly property int dockIcon: 20
    readonly property int barHeight: 36
    readonly property int hudHeight: 30

    // Motion. CLOSURE_REDUCED_MOTION=1 turns every transition off.
    readonly property bool reducedMotion: Quickshell.env("CLOSURE_REDUCED_MOTION") === "1"
    readonly property int fast: reducedMotion ? 0 : 120
    readonly property int normal: reducedMotion ? 0 : 220
    readonly property int slow: reducedMotion ? 0 : 420
    readonly property int stagger: reducedMotion ? 0 : 45

    // Asset locations (the ISO build installs them; environment variables override for development)
    readonly property string shareDir: Quickshell.env("CLOSURE_SHARE") || "/usr/share/closure-os"
    readonly property string libDir: Quickshell.env("CLOSURE_LIB") || "/usr/lib/closure-os"
    readonly property string iconDir: shareDir + "/icons/"
    readonly property string companionDir: shareDir + "/companion/"
    readonly property var acts: [
        { key: "act1_launch", label: "ACT I // LAUNCH" },
        { key: "act2_victoria", label: "ACT II // VICTORIA" },
        { key: "act3_prts", label: "ACT III // PRTS" }
    ]
}
