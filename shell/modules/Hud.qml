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

            // with a maximized window below, the bar is one solid strip instead of pieces over the wallpaper
            Rectangle {
                anchors.fill: parent
                // must not be fully opaque: an opaque item that fades in is drawn over the bar's own text
                color: Theme.panel
                opacity: Apps.fills(bar.modelData) && UiState.revealed ? 1 : 0
                Behavior on opacity { NumberAnimation { duration: Theme.normal } }
                Rectangle {
                    width: parent.width
                    height: 1
                    anchors.bottom: parent.bottom
                    color: Theme.crimsonDeep
                }
            }

            // ---------------------------------------------------------- Workspaces 0-4
            Item {
                id: workspaces
                x: Theme.gap
                y: UiState.revealed ? 6 : -40
                width: 5 * 28 + 4 * 4
                height: 24
                Behavior on y { NumberAnimation { duration: Theme.slow; easing.type: Easing.OutCubic } }

                Row {
                    spacing: 4
                    Repeater {
                        model: 5
                        delegate: Press {
                            id: wsCell
                            required property int index
                            width: 28
                            height: 24
                            idle: Theme.panel
                            rim: Theme.line
                            onClicked: Quickshell.execDetached(["closure-ws", "goto", String(wsCell.index)])
                        }
                    }
                }
                Rectangle {
                    x: SysInfo.workspace * 32
                    width: 28
                    height: 24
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
                            width: 28
                            height: 24
                            Label {
                                anchors.centerIn: parent
                                text: parent.index
                                color: SysInfo.workspace === parent.index ? Theme.textPrimary : Theme.textSecondary
                                font.pixelSize: Theme.fontSmall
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
                anchors.rightMargin: 8
                y: UiState.revealed ? 5 : -40
                spacing: 6
                Behavior on y { NumberAnimation { duration: Theme.slow; easing.type: Easing.OutCubic } }
                Repeater {
                    model: SystemTray.items
                    delegate: Press {
                        id: entry
                        required property var modelData
                        width: 26
                        height: 26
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
                            implicitSize: 16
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
                anchors.rightMargin: 10
                y: UiState.revealed ? 3 : -height - 10
                width: clockPress.width + status.width + 26
                height: Theme.hudHeight
                cutTopRight: 8
                cutBottomLeft: 8
                Behavior on y { NumberAnimation { duration: Theme.slow; easing.type: Easing.OutCubic } }
                Behavior on width { NumberAnimation { duration: Theme.normal; easing.type: Easing.OutCubic } }
                clip: false

                Press {
                    id: clockPress
                    x: 6
                    anchors.verticalCenter: parent.verticalCenter
                    width: clockRow.width + 14
                    height: parent.height - 6
                    rimHover: "transparent"
                    onClicked: UiState.toggle("panelOpen")
                    Row {
                        id: clockRow
                        anchors.centerIn: parent
                        spacing: 8
                        Label {
                            anchors.verticalCenter: parent.verticalCenter
                            text: Qt.formatDateTime(clock.date, "hh:mm")
                            font.pixelSize: Theme.fontClock
                            font.bold: true
                        }
                        Label {
                            anchors.verticalCenter: parent.verticalCenter
                            text: Qt.locale("en_US").toString(clock.date, "ddd d MMM").toUpperCase()
                            color: Theme.textSecondary
                            font.pixelSize: Theme.fontTiny + 1
                            font.letterSpacing: 1
                        }
                    }
                }

                Rectangle {
                    x: clockPress.x + clockPress.width + 4
                    anchors.verticalCenter: parent.verticalCenter
                    width: 1
                    height: parent.height - 12
                    color: Theme.line
                }

                Press {
                    id: status
                    x: clockPress.x + clockPress.width + 10
                    anchors.verticalCenter: parent.verticalCenter
                    width: statusRow.width + 14
                    height: parent.height - 6
                    rimHover: "transparent"
                    onClicked: UiState.toggle("panelOpen")
                    onWheel: step => {
                        SysInfo.setVolume(SysInfo.vol / 100 + step * 0.05);
                        UiState.osd("volume", "Volume", SysInfo.vol / 100);
                    }

                    Row {
                        id: statusRow
                        anchors.centerIn: parent
                        spacing: 12
                        height: 16

                        Row {
                            spacing: 5
                            Glyph {
                                size: 14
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
                            Glyph { size: 14; name: SysInfo.muted ? "mute" : "volume" }
                            Label {
                                anchors.verticalCenter: parent.verticalCenter
                                text: SysInfo.muted ? "muted" : SysInfo.vol + "%"
                            }
                        }
                        Glyph { size: 14; name: "bluetooth"; visible: SysInfo.bt }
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
                        Repeater {
                            model: ["CPU", "RAM"]
                            delegate: Row {
                                id: gauge
                                required property string modelData
                                readonly property real value: modelData === "CPU" ? SysInfo.cpu : SysInfo.ram
                                spacing: 4
                                anchors.verticalCenter: parent.verticalCenter
                                Label { text: gauge.modelData; color: Theme.textDim; font.pixelSize: Theme.fontTiny + 1 }
                                Meter { implicitWidth: 30; value: gauge.value; anchors.verticalCenter: parent.verticalCenter }
                                Label { width: 26; text: Math.round(gauge.value) + "%"; font.pixelSize: Theme.fontTiny + 1 }
                            }
                        }
                    }
                }
            }
        }
    }
}
