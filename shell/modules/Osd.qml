// Closure OS — on-screen display: volume, brightness, and "Opening ..." while a program starts.
import QtQuick
import Quickshell
import Quickshell.Io
import Quickshell.Wayland
import qs
import qs.widgets

Scope {
    id: root

    property string icon: "volume"
    property string label: ""
    property real value: -1
    property bool shown: false
    readonly property bool starting: Apps.launching !== ""
    readonly property bool active: shown || starting

    Connections {
        target: UiState
        function onOsd(icon, label, value) {
            root.icon = icon;
            root.label = label;
            root.value = value;
            root.shown = true;
            fade.restart();
        }
    }
    Timer {
        id: fade
        interval: 1500
        onTriggered: root.shown = false
    }

    Variants {
        model: Quickshell.screens

        PanelWindow {
            id: win
            required property var modelData
            screen: modelData

            anchors.bottom: true
            margins.bottom: 70
            implicitWidth: 300
            implicitHeight: 80
            exclusionMode: ExclusionMode.Ignore
            color: "transparent"
            visible: pill.opacity > 0
            WlrLayershell.layer: WlrLayer.Overlay
            WlrLayershell.namespace: "closure-osd"
            mask: Region {}

            Frame {
                id: pill
                anchors.horizontalCenter: parent.horizontalCenter
                width: 264
                height: 46
                y: root.active ? 24 : 46
                opacity: root.active ? 1 : 0
                cutTopRight: 10
                cutBottomLeft: 10
                Behavior on opacity { NumberAnimation { duration: Theme.normal } }
                Behavior on y { NumberAnimation { duration: Theme.slow; easing.type: Easing.OutBack } }

                Row {
                    anchors.centerIn: parent
                    spacing: 12
                    Glyph { name: root.shown ? root.icon : "apps"; size: 20 }
                    Label {
                        anchors.verticalCenter: parent.verticalCenter
                        width: root.shown && root.value >= 0 ? 34 : implicitWidth
                        text: root.shown ? (root.value >= 0 ? Math.round(root.value * 100) + "%" : root.label)
                                         : "Opening " + Apps.launching
                    }
                    Meter {
                        visible: root.shown && root.value >= 0
                        width: 140
                        height: 6
                        warn: 101
                        value: root.value * 100
                        anchors.verticalCenter: parent.verticalCenter
                    }
                    Row {
                        visible: !root.shown && root.starting
                        anchors.verticalCenter: parent.verticalCenter
                        spacing: 5
                        Repeater {
                            model: 3
                            delegate: Rectangle {
                                id: dot
                                required property int index
                                width: 6; height: 6; rotation: 45
                                color: Theme.crimsonBright
                                opacity: 0.25
                                SequentialAnimation on opacity {
                                    running: root.starting && !root.shown
                                    loops: Animation.Infinite
                                    PauseAnimation { duration: dot.index * 160 }
                                    NumberAnimation { to: 1; duration: 240 }
                                    NumberAnimation { to: 0.25; duration: 240 }
                                    PauseAnimation { duration: (2 - dot.index) * 160 }
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    // Media keys (labwc) go through here so the change is shown at once.
    IpcHandler {
        target: "osd"
        function volume(direction: string): void {
            if (direction === "mute")
                SysInfo.toggleMute();
            else
                SysInfo.setVolume(SysInfo.vol / 100 + (direction === "up" ? 0.05 : -0.05));
            UiState.osd(SysInfo.muted ? "mute" : "volume", "Volume", SysInfo.muted ? 0 : SysInfo.vol / 100);
        }
        function brightness(direction: string): void {
            if (SysInfo.bright < 0)
                return;
            SysInfo.setBrightness(SysInfo.bright / 100 + (direction === "up" ? 0.05 : -0.05));
            UiState.osd("brightness", "Brightness", SysInfo.bright / 100);
        }
    }
}
