// Closure OS — left vertical Dock (6 white monochrome icons + emblem) and Power menu.
import QtQuick
import QtQuick.Shapes
import Quickshell
import Quickshell.Io
import Quickshell.Wayland
import qs

Scope {
    id: root

    readonly property var items: [
        { icon: "terminal.svg", tip: "Terminal", cmd: ["alacritty"] },
        { icon: "browser.svg", tip: "Browser (9 Chrome profiles)", cmd: ["python3", Theme.libDir + "/ui/chrome_profile_manager.py", "--launch", "profile-1"] },
        { icon: "files.svg", tip: "File Manager", cmd: ["pcmanfm"] },
        { icon: "code.svg", tip: "VS Code", cmd: ["code"] },
        { icon: "settings.svg", tip: "System Settings", cmd: ["python3", Theme.libDir + "/compat/closure_app_hub.py"] },
        { icon: "power.svg", tip: "Power", cmd: [] }
    ]

    // ------------------------------------------------------------------ Dock
    Variants {
        model: Quickshell.screens

        PanelWindow {
            required property var modelData
            screen: modelData

            anchors.left: true
            implicitWidth: Theme.dockWidth + Theme.gap
            implicitHeight: dockColumn.implicitHeight + 40
            exclusiveZone: Theme.dockWidth + Theme.gap
            color: "transparent"
            WlrLayershell.namespace: "closure-dock"

            Shape {
                id: panelShape
                anchors.fill: parent
                anchors.rightMargin: Theme.gap
                preferredRendererType: Shape.CurveRenderer

                // Panel fill (sharp-cut right corners, as in the UI reference)
                ShapePath {
                    strokeColor: "transparent"
                    fillColor: Theme.panel
                    startX: 0
                    startY: 0
                    PathLine { x: panelShape.width - Theme.chamfer; y: 0 }
                    PathLine { x: panelShape.width; y: Theme.chamfer }
                    PathLine { x: panelShape.width; y: panelShape.height - Theme.chamfer }
                    PathLine { x: panelShape.width - Theme.chamfer; y: panelShape.height }
                    PathLine { x: 0; y: panelShape.height }
                    PathLine { x: 0; y: 0 }
                }
                // Sharp red frame
                ShapePath {
                    strokeColor: Theme.crimson
                    strokeWidth: Theme.border
                    fillColor: "transparent"
                    startX: 0
                    startY: 0
                    PathLine { x: panelShape.width - Theme.chamfer; y: 0 }
                    PathLine { x: panelShape.width; y: Theme.chamfer }
                    PathLine { x: panelShape.width; y: panelShape.height - Theme.chamfer }
                    PathLine { x: panelShape.width - Theme.chamfer; y: panelShape.height }
                    PathLine { x: 0; y: panelShape.height }
                }
            }

            Column {
                id: dockColumn
                anchors.left: parent.left
                anchors.leftMargin: 8
                anchors.verticalCenter: parent.verticalCenter
                width: Theme.dockWidth - 18
                spacing: 6

                // PRTS emblem: opens the >_ command palette
                Item {
                    width: parent.width
                    height: 46
                    Image {
                        anchors.centerIn: parent
                        source: Theme.iconDir + "closure-emblem.svg"
                        sourceSize.height: 30
                        fillMode: Image.PreserveAspectFit
                        opacity: emblemArea.containsMouse ? 1.0 : 0.85
                    }
                    MouseArea {
                        id: emblemArea
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: UiState.launcherOpen = !UiState.launcherOpen
                    }
                }

                Rectangle { width: parent.width; height: 1; color: Theme.line }

                Repeater {
                    model: root.items

                    delegate: Item {
                        id: cell
                        required property var modelData
                        required property int index
                        width: dockColumn.width
                        height: 46

                        Rectangle {
                            anchors.fill: parent
                            color: area.containsMouse ? "#26e60026" : "transparent"
                            border.color: area.containsMouse ? Theme.crimson : "transparent"
                            border.width: 1
                        }
                        Rectangle {
                            visible: area.containsMouse
                            x: -8
                            width: 3
                            height: parent.height
                            color: Theme.crimsonBright
                        }
                        Image {
                            anchors.centerIn: parent
                            source: Theme.iconDir + cell.modelData.icon
                            sourceSize.width: Theme.dockIcon
                            sourceSize.height: Theme.dockIcon
                            opacity: area.containsMouse ? 1.0 : 0.88
                        }
                        MouseArea {
                            id: area
                            anchors.fill: parent
                            hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onClicked: {
                                if (cell.modelData.cmd.length === 0)
                                    UiState.powerOpen = !UiState.powerOpen;
                                else
                                    Quickshell.execDetached(cell.modelData.cmd);
                            }
                        }
                    }
                }
            }
        }
    }

    // ------------------------------------------------------------------ Power menu (overlay)
    Variants {
        model: Quickshell.screens

        PanelWindow {
            id: powerWin
            required property var modelData
            screen: modelData
            visible: UiState.powerOpen

            anchors { top: true; bottom: true; left: true; right: true }
            exclusionMode: ExclusionMode.Ignore
            color: Theme.scrim
            focusable: true
            WlrLayershell.layer: WlrLayer.Overlay
            WlrLayershell.namespace: "closure-power"

            MouseArea {
                anchors.fill: parent
                onClicked: UiState.powerOpen = false
            }

            Rectangle {
                anchors.centerIn: parent
                width: powerRow.implicitWidth + 56
                height: 168
                color: Theme.charcoal
                border.color: Theme.crimson
                border.width: Theme.border

                Text {
                    anchors.top: parent.top
                    anchors.topMargin: 14
                    anchors.horizontalCenter: parent.horizontalCenter
                    text: "// POWER"
                    color: Theme.textSecondary
                    font.family: Theme.mono
                    font.pixelSize: Theme.fontSmall + 1
                    font.letterSpacing: 3
                }

                Row {
                    id: powerRow
                    anchors.centerIn: parent
                    anchors.verticalCenterOffset: 12
                    spacing: 14

                    Repeater {
                        model: [
                            { label: "LOCK", cmd: ["swaylock", "-f", "-C", "/etc/closure-os/labwc/swaylock.conf"] },
                            { label: "LOG OUT", cmd: ["labwc", "--exit"] },
                            { label: "RESTART", cmd: ["systemctl", "reboot"] },
                            { label: "SHUT DOWN", cmd: ["systemctl", "poweroff"] }
                        ]
                        delegate: Rectangle {
                            id: btn
                            required property var modelData
                            width: 104
                            height: 62
                            color: btnArea.containsMouse ? Theme.crimson : "transparent"
                            border.color: btnArea.containsMouse ? Theme.crimsonBright : Theme.line
                            border.width: 1
                            Text {
                                anchors.centerIn: parent
                                text: btn.modelData.label
                                color: Theme.textPrimary
                                font.family: Theme.mono
                                font.pixelSize: Theme.fontBody
                                font.letterSpacing: 2
                            }
                            MouseArea {
                                id: btnArea
                                anchors.fill: parent
                                hoverEnabled: true
                                cursorShape: Qt.PointingHandCursor
                                onClicked: {
                                    UiState.powerOpen = false;
                                    Quickshell.execDetached(btn.modelData.cmd);
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    IpcHandler {
        target: "power"
        function toggle(): void { UiState.powerOpen = !UiState.powerOpen; }
        function close(): void { UiState.powerOpen = false; }
    }
}
