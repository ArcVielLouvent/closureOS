// Closure OS — top status bar: workspace indicator 0-4 (left) + top-right HUD
// (clock/date, network, volume, Bluetooth, battery, live CPU & RAM, Cardinal status).
import QtQuick
import QtQuick.Shapes
import Quickshell
import Quickshell.Wayland
import qs

Scope {
    id: root

    SystemClock {
        id: clock
        precision: SystemClock.Minutes
    }

    Variants {
        model: Quickshell.screens

        PanelWindow {
            id: bar
            required property var modelData
            screen: modelData

            anchors { top: true; left: true; right: true }
            implicitHeight: Theme.hudHeight + 12
            exclusiveZone: Theme.barHeight
            color: "transparent"
            WlrLayershell.namespace: "closure-hud"

            // ---------------------------------------------------------- Workspace 0-4
            Row {
                id: workspaces
                anchors.left: parent.left
                anchors.leftMargin: Theme.dockWidth + Theme.gap * 2
                anchors.top: parent.top
                anchors.topMargin: 10
                spacing: 4

                Repeater {
                    model: 5
                    delegate: Rectangle {
                        id: wsCell
                        required property int index
                        readonly property bool active: SysInfo.workspace === index
                        width: 34
                        height: 28
                        color: active ? Theme.crimson : (wsArea.containsMouse ? "#33e60026" : Theme.panel)
                        border.color: active ? Theme.crimsonBright : Theme.line
                        border.width: 1

                        Text {
                            anchors.centerIn: parent
                            text: wsCell.index
                            color: wsCell.active ? Theme.textPrimary : Theme.textSecondary
                            font.family: Theme.mono
                            font.pixelSize: Theme.fontBody
                            font.bold: wsCell.active
                        }
                        MouseArea {
                            id: wsArea
                            anchors.fill: parent
                            hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onClicked: Quickshell.execDetached(["closure-ws", "goto", String(wsCell.index)])
                        }
                    }
                }

                // "Nt" network status
                Rectangle {
                    width: 54
                    height: 28
                    color: Theme.panel
                    border.color: Theme.line
                    border.width: 1
                    Text {
                        anchors.centerIn: parent
                        text: "Nt " + (SysInfo.net === "off" ? "--" : SysInfo.net.toUpperCase())
                        color: SysInfo.net === "off" ? Theme.crimsonBright : Theme.textSecondary
                        font.family: Theme.mono
                        font.pixelSize: Theme.fontSmall
                    }
                }
            }

            // ---------------------------------------------------------- top-right HUD
            Item {
                id: hud
                anchors.right: parent.right
                anchors.rightMargin: 12
                anchors.top: parent.top
                anchors.topMargin: 6
                width: Theme.hudWidth
                height: Theme.hudHeight

                Shape {
                    id: hudShape
                    anchors.fill: parent
                    preferredRendererType: Shape.CurveRenderer
                    ShapePath {
                        strokeColor: "transparent"
                        fillColor: Theme.panel
                        startX: 0
                        startY: 0
                        PathLine { x: hudShape.width - Theme.chamfer; y: 0 }
                        PathLine { x: hudShape.width; y: Theme.chamfer }
                        PathLine { x: hudShape.width; y: hudShape.height }
                        PathLine { x: Theme.chamfer; y: hudShape.height }
                        PathLine { x: 0; y: hudShape.height - Theme.chamfer }
                        PathLine { x: 0; y: 0 }
                    }
                    ShapePath {
                        strokeColor: Theme.crimson
                        strokeWidth: Theme.border
                        fillColor: "transparent"
                        startX: 0
                        startY: 0
                        PathLine { x: hudShape.width - Theme.chamfer; y: 0 }
                        PathLine { x: hudShape.width; y: Theme.chamfer }
                        PathLine { x: hudShape.width; y: hudShape.height }
                        PathLine { x: Theme.chamfer; y: hudShape.height }
                        PathLine { x: 0; y: hudShape.height - Theme.chamfer }
                        PathLine { x: 0; y: 0 }
                    }
                }

                MouseArea {
                    anchors.fill: parent
                    cursorShape: Qt.PointingHandCursor
                    onClicked: Quickshell.execDetached(["python3", Theme.libDir + "/compat/closure_app_hub.py"])
                }

                // clock and date
                Column {
                    id: clockCol
                    anchors.left: parent.left
                    anchors.leftMargin: 20
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: 2
                    Text {
                        text: Qt.formatDateTime(clock.date, "hh:mm")
                        color: Theme.textPrimary
                        font.family: Theme.mono
                        font.pixelSize: Theme.fontClock
                    }
                    Text {
                        text: Qt.formatDateTime(clock.date, "dd/MM/yyyy")
                        color: Theme.textSecondary
                        font.family: Theme.mono
                        font.pixelSize: Theme.fontSmall
                    }
                }

                Column {
                    anchors.left: clockCol.right
                    anchors.leftMargin: 22
                    anchors.right: parent.right
                    anchors.rightMargin: 18
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: 7

                    // status icons: network (signal bars), volume, Bluetooth, battery
                    Row {
                        spacing: 14
                        height: 16

                        Row {
                            spacing: 2
                            anchors.bottom: parent.bottom
                            Repeater {
                                model: 4
                                delegate: Rectangle {
                                    required property int index
                                    width: 3
                                    height: 4 + index * 3
                                    anchors.bottom: parent.bottom
                                    color: (SysInfo.net !== "off" && index < Math.max(1, SysInfo.sig)) ? Theme.textPrimary : Theme.line
                                }
                            }
                        }
                        Text {
                            text: SysInfo.muted ? "VOL --" : "VOL " + SysInfo.vol
                            color: SysInfo.muted ? Theme.crimsonBright : Theme.textPrimary
                            font.family: Theme.mono
                            font.pixelSize: Theme.fontSmall
                        }
                        Text {
                            text: "BT"
                            color: SysInfo.bt ? Theme.textPrimary : Theme.line
                            font.family: Theme.mono
                            font.pixelSize: Theme.fontSmall
                            font.bold: SysInfo.bt
                        }
                        Row {
                            spacing: 3
                            visible: SysInfo.bat >= 0
                            Rectangle {
                                width: 24
                                height: 12
                                color: "transparent"
                                border.color: SysInfo.bat <= 15 ? Theme.crimsonBright : Theme.textPrimary
                                border.width: 1
                                Rectangle {
                                    anchors.left: parent.left
                                    anchors.top: parent.top
                                    anchors.bottom: parent.bottom
                                    anchors.margins: 2
                                    width: Math.max(1, (parent.width - 4) * Math.max(0, SysInfo.bat) / 100)
                                    color: SysInfo.bat <= 15 ? Theme.crimsonBright : (SysInfo.bstate === "charging" ? Theme.crimson : Theme.textPrimary)
                                }
                            }
                            Text {
                                text: SysInfo.bat + "%"
                                color: Theme.textSecondary
                                font.family: Theme.mono
                                font.pixelSize: Theme.fontSmall
                            }
                        }
                    }

                    // CPU & RAM (side by side to keep the HUD slim)
                    Row {
                        spacing: 14
                    Repeater {
                        model: [
                            { label: "CPU", key: "cpu" },
                            { label: "RAM", key: "ram" }
                        ]
                        delegate: Row {
                            id: meter
                            required property var modelData
                            readonly property real value: meter.modelData.key === "cpu" ? SysInfo.cpu : SysInfo.ram
                            spacing: 6
                            Text {
                                width: 28
                                text: meter.modelData.label
                                color: Theme.textSecondary
                                font.family: Theme.mono
                                font.pixelSize: Theme.fontSmall
                            }
                            Rectangle {
                                width: 44
                                height: 5
                                anchors.verticalCenter: parent.verticalCenter
                                color: Theme.line
                                Rectangle {
                                    height: parent.height
                                    width: parent.width * Math.min(100, meter.value) / 100
                                    color: meter.value > 85 ? Theme.crimsonBright : Theme.crimson
                                    Behavior on width { NumberAnimation { duration: 400 } }
                                }
                            }
                            Text {
                                text: Math.round(meter.value) + "%"
                                color: Theme.textPrimary
                                font.family: Theme.mono
                                font.pixelSize: Theme.fontSmall
                            }
                        }
                    }
                    }
                }
            }
        }
    }
}
