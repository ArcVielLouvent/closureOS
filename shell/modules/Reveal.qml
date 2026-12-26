// Closure OS — session reveal: the last step of the boot storyboard (03 Reveal -> 04 Desktop).
// Crimson blades and Closure's pet over black, then the blades sweep away and the panels slide in.
// Played once per login; a restarted shell skips it.
import QtQuick
import QtQuick.Shapes
import Quickshell
import Quickshell.Io
import Quickshell.Wayland
import qs
import qs.widgets

Scope {
    id: root

    property string state: "asking"     // asking -> playing -> done

    Process {
        running: true
        command: ["sh", "-c",
            "m=\"${XDG_RUNTIME_DIR:-/tmp}/closure/revealed\"; mkdir -p \"${m%/*}\"; if [ -e \"$m\" ]; then echo skip; else : > \"$m\"; echo play; fi"]
        stdout: StdioCollector {
            onStreamFinished: {
                if (text.trim() === "play" && !Theme.reducedMotion) {
                    root.state = "playing";
                } else {
                    root.state = "done";
                    UiState.revealed = true;
                }
            }
        }
    }

    Variants {
        model: Quickshell.screens

        PanelWindow {
            id: win
            required property var modelData
            screen: modelData

            anchors { top: true; bottom: true; left: true; right: true }
            exclusionMode: ExclusionMode.Ignore
            color: "transparent"
            visible: root.state !== "done"
            WlrLayershell.layer: WlrLayer.Overlay
            WlrLayershell.namespace: "closure-reveal"
            mask: Region {}

            property real open: 0      // 0 = covering the screen, 1 = swept away
            property real logo: 0

            Rectangle {
                anchors.fill: parent
                color: Theme.black
                opacity: 1 - win.open
            }

            // two slanted blades that part to the left and right
            Repeater {
                model: 2
                delegate: Item {
                    id: blade
                    required property int index
                    width: win.width
                    height: win.height
                    x: (index === 0 ? -1 : 1) * win.open * win.width * 0.75
                    Shape {
                        anchors.fill: parent
                        opacity: win.logo
                        preferredRendererType: Shape.CurveRenderer
                        ShapePath {
                            strokeColor: Theme.crimsonBright
                            strokeWidth: 2
                            fillColor: blade.index === 0 ? "#a11730" : "#1a0408"
                            PathPolyline {
                                path: blade.index === 0
                                    ? [Qt.point(0, 0), Qt.point(blade.width * 0.20, 0), Qt.point(blade.width * 0.08, blade.height),
                                       Qt.point(0, blade.height), Qt.point(0, 0)]
                                    : [Qt.point(blade.width, 0), Qt.point(blade.width * 0.92, 0), Qt.point(blade.width * 0.80, blade.height),
                                       Qt.point(blade.width, blade.height), Qt.point(blade.width, 0)]
                            }
                        }
                    }
                }
            }

            Column {
                anchors.centerIn: parent
                spacing: 18
                opacity: win.logo * (1 - win.open)
                scale: 0.82 + 0.18 * win.logo + 0.25 * win.open
                Image {
                    anchors.horizontalCenter: parent.horizontalCenter
                    width: 128; height: 128
                    sourceSize.width: 256; sourceSize.height: 256
                    source: Theme.iconDir + "closure-emblem.svg"
                }
                Label {
                    anchors.horizontalCenter: parent.horizontalCenter
                    text: "CLOSURE OS"
                    font.pixelSize: 26
                    font.letterSpacing: 8
                }
                Rectangle {
                    anchors.horizontalCenter: parent.horizontalCenter
                    width: 220 * win.logo
                    height: 2
                    color: Theme.crimsonBright
                }
            }

            SequentialAnimation {
                running: root.state === "playing"
                NumberAnimation { target: win; property: "logo"; from: 0; to: 1; duration: 620; easing.type: Easing.OutCubic }
                PauseAnimation { duration: 420 }
                ScriptAction { script: UiState.revealed = true }
                NumberAnimation { target: win; property: "open"; from: 0; to: 1; duration: 620; easing.type: Easing.InOutCubic }
                ScriptAction { script: root.state = "done" }
            }
        }
    }
}
