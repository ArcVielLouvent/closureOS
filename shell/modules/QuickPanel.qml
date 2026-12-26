// Closure OS — quick panel under the clock: toggles, volume and brightness, calendar, session buttons.
import QtQuick
import Quickshell
import Quickshell.Io
import Quickshell.Wayland
import qs
import qs.widgets

Scope {
    id: root

    property date today: new Date()
    property int monthShift: 0
    readonly property date month: new Date(today.getFullYear(), today.getMonth() + monthShift, 1)

    function dayCell(i) {
        var lead = (month.getDay() + 6) % 7;       // Monday first
        var d = new Date(month.getFullYear(), month.getMonth(), i - lead + 1);
        return { day: d.getDate(), inMonth: d.getMonth() === month.getMonth(), isToday: d.toDateString() === today.toDateString() };
    }

    function gaming(on) {
        Quickshell.execDetached(["closure-control-hub", "--gaming-mode", on ? "on" : "off"]);
    }

    Variants {
        model: Quickshell.screens

        PanelWindow {
            id: win
            required property var modelData
            screen: modelData

            property real shownness: UiState.panelOpen ? 1 : 0
            Behavior on shownness { NumberAnimation { duration: Theme.normal; easing.type: Easing.OutCubic } }
            visible: shownness > 0.001

            anchors { top: true; bottom: true; left: true; right: true }
            exclusionMode: ExclusionMode.Ignore
            color: "transparent"
            focusable: true
            WlrLayershell.layer: WlrLayer.Overlay
            WlrLayershell.namespace: "closure-quick"
            WlrLayershell.keyboardFocus: UiState.panelOpen ? WlrKeyboardFocus.Exclusive : WlrKeyboardFocus.None

            Connections {
                target: UiState
                function onPanelOpenChanged() {
                    if (UiState.panelOpen) {
                        root.today = new Date();
                        root.monthShift = 0;
                        esc.forceActiveFocus();
                    }
                }
            }
            Item {
                id: esc
                focus: true
                Keys.onEscapePressed: UiState.panelOpen = false
            }
            MouseArea { anchors.fill: parent; onClicked: UiState.panelOpen = false }

            Frame {
                id: panel
                width: 344
                height: stack.implicitHeight + 28
                anchors.right: parent.right
                anchors.rightMargin: 12
                y: Theme.barHeight + 2 - (1 - win.shownness) * 30
                opacity: win.shownness
                fill: Theme.charcoal
                strokeWidth: Theme.border
                cutTopRight: 16
                cutBottomLeft: 16

                MouseArea { anchors.fill: parent }

                Column {
                    id: stack
                    x: 16
                    y: 14
                    width: parent.width - 32
                    spacing: 12

                    // ------------------------------------------ tiles
                    Grid {
                        columns: 2
                        spacing: 8
                        Repeater {
                            model: [
                                { key: "net", icon: SysInfo.net === "off" ? "offline" : (SysInfo.net === "wifi" ? "wifi" : "ethernet"),
                                  title: SysInfo.net === "eth" ? "Wired" : "Wi-Fi",
                                  sub: SysInfo.net === "off" ? "Not connected" : (SysInfo.net === "wifi" ? (SysInfo.ssid || "Connected") : "Connected"),
                                  on: SysInfo.net !== "off" },
                                { key: "bt", icon: "bluetooth", title: "Bluetooth", sub: SysInfo.bt ? "On" : "Off", on: SysInfo.bt },
                                { key: "gaming", icon: "gamepad", title: "Gaming mode", sub: SysInfo.gaming ? "Background frozen" : "Off", on: SysInfo.gaming },
                                { key: "dnd", icon: "bell", title: "Quiet mode", sub: UiState.doNotDisturb ? "Toasts hidden" : "Off", on: UiState.doNotDisturb },
                                { key: "companion", icon: "apps", title: "Companion", sub: UiState.companionShown ? "On the desktop" : "Hidden", on: UiState.companionShown },
                                { key: "hub", icon: "settings", title: "Control Hub", sub: "All settings", on: false }
                            ]
                            delegate: Press {
                                id: tile
                                required property var modelData
                                width: (stack.width - 8) / 2
                                height: 50
                                idle: Theme.raised
                                active: tile.modelData.on
                                activeColor: Theme.crimsonDeep
                                rim: Theme.line
                                onClicked: {
                                    var k = tile.modelData.key;
                                    if (k === "net") {
                                        UiState.panelOpen = false;
                                        Apps.hub("connectivity");
                                    } else if (k === "bt") {
                                        Quickshell.execDetached(["bluetoothctl", "power", SysInfo.bt ? "off" : "on"]);
                                        SysInfo.bt = !SysInfo.bt;
                                    } else if (k === "gaming") {
                                        root.gaming(!SysInfo.gaming);
                                        SysInfo.gaming = !SysInfo.gaming;
                                    } else if (k === "dnd") {
                                        UiState.doNotDisturb = !UiState.doNotDisturb;
                                    } else if (k === "companion") {
                                        UiState.companionShown = !UiState.companionShown;
                                    } else {
                                        UiState.panelOpen = false;
                                        Apps.hub("monitor");
                                    }
                                }
                                Glyph { x: 10; anchors.verticalCenter: parent.verticalCenter; name: tile.modelData.icon; size: 20 }
                                Column {
                                    x: 40
                                    width: parent.width - 46
                                    anchors.verticalCenter: parent.verticalCenter
                                    Label { width: parent.width; elide: Text.ElideRight; text: tile.modelData.title; font.bold: true }
                                    Label { width: parent.width; elide: Text.ElideRight; text: tile.modelData.sub; color: Theme.textSecondary; font.pixelSize: Theme.fontTiny + 1 }
                                }
                            }
                        }
                    }

                    // ------------------------------------------ sliders
                    Row {
                        spacing: 10
                        Press {
                            width: 28; height: 28
                            onClicked: SysInfo.toggleMute()
                            Glyph { anchors.centerIn: parent; name: SysInfo.muted ? "mute" : "volume"; size: 18 }
                        }
                        Slider {
                            width: stack.width - 88
                            anchors.verticalCenter: parent.verticalCenter
                            value: SysInfo.vol / 100
                            onMoved: v => SysInfo.setVolume(v)
                        }
                        Label { width: 40; anchors.verticalCenter: parent.verticalCenter; text: SysInfo.vol + "%"; horizontalAlignment: Text.AlignRight }
                    }
                    Row {
                        visible: SysInfo.bright >= 0
                        spacing: 10
                        Item {
                            width: 28; height: 28
                            Glyph { anchors.centerIn: parent; name: "brightness"; size: 18 }
                        }
                        Slider {
                            width: stack.width - 88
                            anchors.verticalCenter: parent.verticalCenter
                            value: Math.max(0, SysInfo.bright) / 100
                            onMoved: v => SysInfo.setBrightness(v)
                        }
                        Label { width: 40; anchors.verticalCenter: parent.verticalCenter; text: SysInfo.bright + "%"; horizontalAlignment: Text.AlignRight }
                    }

                    Rectangle { width: parent.width; height: 1; color: Theme.line }

                    // ------------------------------------------ calendar
                    Item {
                        width: parent.width
                        height: 24
                        Press {
                            width: 24; height: 24
                            onClicked: root.monthShift -= 1
                            Label { anchors.centerIn: parent; text: "<" }
                        }
                        Label {
                            anchors.centerIn: parent
                            text: Qt.locale("en_US").toString(root.month, "MMMM yyyy").toUpperCase()
                            font.letterSpacing: 2
                        }
                        Press {
                            anchors.right: parent.right
                            width: 24; height: 24
                            onClicked: root.monthShift += 1
                            Label { anchors.centerIn: parent; text: ">" }
                        }
                    }
                    Grid {
                        columns: 7
                        width: parent.width
                        Repeater {
                            model: ["Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"]
                            delegate: Label {
                                required property string modelData
                                width: stack.width / 7
                                horizontalAlignment: Text.AlignHCenter
                                text: modelData
                                color: Theme.textDim
                                font.pixelSize: Theme.fontTiny + 1
                            }
                        }
                        Repeater {
                            model: 42
                            delegate: Item {
                                id: cell
                                required property int index
                                readonly property var info: root.dayCell(index)
                                width: stack.width / 7
                                height: 21
                                Rectangle {
                                    anchors.centerIn: parent
                                    width: 24; height: 19
                                    visible: cell.info.isToday
                                    color: Theme.crimson
                                }
                                Label {
                                    anchors.centerIn: parent
                                    text: cell.info.day
                                    color: cell.info.isToday ? Theme.textPrimary : (cell.info.inMonth ? Theme.textSecondary : Theme.line)
                                }
                            }
                        }
                    }

                    Rectangle { width: parent.width; height: 1; color: Theme.line }

                    // ------------------------------------------ session
                    Row {
                        spacing: 8
                        Repeater {
                            model: [
                                { icon: "lock", cmd: ["swaylock", "-f", "-C", "/etc/closure-os/labwc/swaylock.conf"] },
                                { icon: "logout", cmd: [] },
                                { icon: "restart", cmd: [] },
                                { icon: "power", cmd: [] }
                            ]
                            delegate: Press {
                                id: session
                                required property var modelData
                                width: (stack.width - 24) / 4
                                height: 32
                                idle: Theme.raised
                                rim: Theme.line
                                onClicked: {
                                    // destructive choices go through the power menu, which asks again
                                    if (session.modelData.cmd.length) {
                                        UiState.panelOpen = false;
                                        Quickshell.execDetached(session.modelData.cmd);
                                    } else {
                                        UiState.toggle("powerOpen");
                                    }
                                }
                                Glyph { anchors.centerIn: parent; name: session.modelData.icon; size: 17 }
                            }
                        }
                    }
                }
            }
        }
    }

    IpcHandler {
        target: "panel"
        function toggle(): void { UiState.toggle("panelOpen"); }
        function close(): void { UiState.panelOpen = false; }
    }
}
