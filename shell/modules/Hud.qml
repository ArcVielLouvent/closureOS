// Closure OS — top bar: workspaces with a gliding marker and the focused window's title (left),
// clock and status capsule (right). Click opens the quick panel, the wheel changes volume.
import QtQuick
import Quickshell
import Quickshell.Services.SystemTray
import Quickshell.Wayland
import Quickshell.Widgets
import qs
import qs.widgets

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
            implicitHeight: Theme.barHeight
            exclusiveZone: Theme.barHeight
            color: "transparent"
            WlrLayershell.namespace: "closure-hud"
            mask: Region {
                item: workspaces
                Region { item: capsule }
                Region { item: tray }
            }

            // ---------------------------------------------------------- Workspaces 0-4
            Item {
                id: workspaces
                x: Theme.gap
                y: UiState.revealed ? 10 : -50
                width: 5 * 34 + 4 * 4
                height: 28
                Behavior on y { NumberAnimation { duration: Theme.slow; easing.type: Easing.OutCubic } }

                Row {
                    spacing: 4
                    Repeater {
                        model: 5
                        delegate: Press {
                            id: wsCell
                            required property int index
                            width: 34
                            height: 28
                            idle: Theme.panel
                            rim: Theme.line
                            onClicked: Quickshell.execDetached(["closure-ws", "goto", String(wsCell.index)])
                        }
                    }
                }
                Rectangle {
                    x: SysInfo.workspace * 38
                    width: 34
                    height: 28
                    color: Theme.crimson
                    border.color: Theme.crimsonBright
                    Behavior on x { NumberAnimation { duration: Theme.slow; easing.type: Easing.OutBack } }
                }
                Row {
                    spacing: 4
                    Repeater {
                        model: 5
                        delegate: Item {
                            required property int index
                            width: 34
                            height: 28
                            Label {
                                anchors.centerIn: parent
                                text: parent.index
                                color: SysInfo.workspace === parent.index ? Theme.textPrimary : Theme.textSecondary
                                font.pixelSize: Theme.fontBody
                                font.bold: SysInfo.workspace === parent.index
                            }
                        }
                    }
                }
            }

            // focused window title
            Label {
                id: title
                readonly property var toplevel: ToplevelManager.activeToplevel
                property string shownText: ""
                readonly property string wanted: toplevel && toplevel.title ? toplevel.title : ""
                anchors.verticalCenter: workspaces.verticalCenter
                x: workspaces.x + workspaces.width + 16
                width: Math.max(0, tray.x - x - 20)
                elide: Text.ElideRight
                text: shownText
                color: Theme.textSecondary
                onWantedChanged: swap.restart()
                SequentialAnimation {
                    id: swap
                    NumberAnimation { target: title; property: "opacity"; to: 0; duration: Theme.fast }
                    ScriptAction { script: title.shownText = title.wanted }
                    NumberAnimation { target: title; property: "opacity"; to: 1; duration: Theme.normal }
                }
            }

            // ---------------------------------------------------------- system tray (nm-applet, Steam, ...)
            Row {
                id: tray
                anchors.right: capsule.left
                anchors.rightMargin: 10
                y: UiState.revealed ? 20 : -40
                spacing: 6
                Behavior on y { NumberAnimation { duration: Theme.slow; easing.type: Easing.OutCubic } }
                Repeater {
                    model: SystemTray.items
                    delegate: Press {
                        id: entry
                        required property var modelData
                        width: 30
                        height: 30
                        idle: Theme.panel
                        rim: Theme.line
                        onClicked: mouse => {
                            if (mouse.button === Qt.RightButton || entry.modelData.onlyMenu)
                                menu.open();
                            else
                                entry.modelData.activate();
                        }
                        IconImage {
                            anchors.centerIn: parent
                            implicitSize: 18
                            source: entry.modelData.icon
                        }
                        QsMenuAnchor {
                            id: menu
                            menu: entry.modelData.menu
                            anchor.item: entry
                            anchor.edges: Edges.Bottom
                            anchor.gravity: Edges.Bottom
                        }
                    }
                }
            }

            // ---------------------------------------------------------- status capsule
            Frame {
                id: capsule
                anchors.right: parent.right
                anchors.rightMargin: 12
                y: UiState.revealed ? 6 : -height - 10
                width: clockPress.width + status.width + 40
                height: Theme.hudHeight
                Behavior on y { NumberAnimation { duration: Theme.slow; easing.type: Easing.OutCubic } }
                Behavior on width { NumberAnimation { duration: Theme.normal; easing.type: Easing.OutCubic } }
                clip: false

                Press {
                    id: clockPress
                    x: 10
                    anchors.verticalCenter: parent.verticalCenter
                    width: clockColumn.width + 18
                    height: parent.height - 10
                    rimHover: "transparent"
                    onClicked: UiState.toggle("panelOpen")
                    Column {
                        id: clockColumn
                        anchors.centerIn: parent
                        Label {
                            text: Qt.formatDateTime(clock.date, "hh:mm")
                            font.pixelSize: Theme.fontClock
                        }
                        Label {
                            text: Qt.locale("en_US").toString(clock.date, "ddd d MMM").toUpperCase()
                            color: Theme.textSecondary
                            font.pixelSize: Theme.fontTiny + 1
                            font.letterSpacing: 1
                        }
                    }
                }

                Rectangle {
                    x: clockPress.x + clockPress.width + 6
                    anchors.verticalCenter: parent.verticalCenter
                    width: 1
                    height: parent.height - 22
                    color: Theme.line
                }

                Press {
                    id: status
                    x: clockPress.x + clockPress.width + 14
                    anchors.verticalCenter: parent.verticalCenter
                    width: statusColumn.width + 18
                    height: parent.height - 10
                    rimHover: "transparent"
                    onClicked: UiState.toggle("panelOpen")
                    onWheel: step => {
                        SysInfo.setVolume(SysInfo.vol / 100 + step * 0.05);
                        UiState.osd("volume", "Volume", SysInfo.vol / 100);
                    }

                    Column {
                        id: statusColumn
                        anchors.centerIn: parent
                        spacing: 6

                        Row {
                            spacing: 12
                            height: 16

                            Row {
                                spacing: 5
                                Glyph {
                                    size: 15
                                    name: SysInfo.net === "off" ? "offline" : (SysInfo.net === "wifi" ? "wifi" : "ethernet")
                                    opacity: SysInfo.net === "off" ? 0.7 : 1
                                }
                                Label {
                                    anchors.verticalCenter: parent.verticalCenter
                                    width: Math.min(implicitWidth, 110)
                                    elide: Text.ElideRight
                                    text: SysInfo.net === "off" ? "Offline" : (SysInfo.net === "wifi" ? (SysInfo.ssid || "Wi-Fi") : "Wired")
                                    color: SysInfo.net === "off" ? Theme.crimsonBright : Theme.textPrimary
                                }
                            }
                            Row {
                                spacing: 4
                                Glyph { size: 15; name: SysInfo.muted ? "mute" : "volume" }
                                Label {
                                    anchors.verticalCenter: parent.verticalCenter
                                    text: SysInfo.muted ? "muted" : SysInfo.vol + "%"
                                }
                            }
                            Glyph { size: 15; name: "bluetooth"; visible: SysInfo.bt }
                            Row {
                                spacing: 4
                                visible: SysInfo.bat >= 0
                                Item {
                                    width: 25
                                    height: 12
                                    anchors.verticalCenter: parent.verticalCenter
                                    Rectangle {
                                        width: 22; height: 12
                                        color: "transparent"
                                        border.color: SysInfo.bat <= 15 ? Theme.crimsonBright : Theme.textSecondary
                                        Rectangle {
                                            x: 2; y: 2; height: 8
                                            width: Math.max(1, 18 * Math.max(0, SysInfo.bat) / 100)
                                            color: SysInfo.bat <= 15 ? Theme.crimsonBright
                                                 : (SysInfo.bstate === "charging" ? Theme.amber : Theme.textPrimary)
                                            Behavior on width { NumberAnimation { duration: Theme.slow } }
                                        }
                                    }
                                    Rectangle { x: 22; y: 3; width: 3; height: 6; color: Theme.textSecondary }
                                }
                                Label {
                                    anchors.verticalCenter: parent.verticalCenter
                                    text: SysInfo.bat + "%" + (SysInfo.bstate === "charging" ? " +" : "")
                                }
                            }
                        }

                        Row {
                            spacing: 12
                            Repeater {
                                model: ["CPU", "RAM"]
                                delegate: Row {
                                    id: gauge
                                    required property string modelData
                                    readonly property real value: modelData === "CPU" ? SysInfo.cpu : SysInfo.ram
                                    spacing: 5
                                    Label { text: gauge.modelData; color: Theme.textDim; font.pixelSize: Theme.fontTiny + 1 }
                                    Meter { value: gauge.value; anchors.verticalCenter: parent.verticalCenter }
                                    Label { width: 30; text: Math.round(gauge.value) + "%"; font.pixelSize: Theme.fontTiny + 1 }
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}
