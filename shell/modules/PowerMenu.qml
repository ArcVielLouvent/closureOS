// Closure OS — power menu: the scrim fades in and the four cards rise one after another.
// Arrows or Tab move, Enter confirms, Escape leaves.
import QtQuick
import Quickshell
import Quickshell.Wayland
import qs
import qs.widgets

Scope {
    id: root

    readonly property var actions: [
        { label: "LOCK", icon: "lock", cmd: ["swaylock", "-f", "-C", "/etc/closure-os/labwc/swaylock.conf"] },
        { label: "LOG OUT", icon: "logout", cmd: ["labwc", "--exit"] },
        { label: "RESTART", icon: "restart", cmd: ["systemctl", "reboot"] },
        { label: "SHUT DOWN", icon: "power", cmd: ["systemctl", "poweroff"] }
    ]
    property int selected: 0

    function run(i) {
        UiState.powerOpen = false;
        Quickshell.execDetached(actions[i].cmd);
    }

    Variants {
        model: Quickshell.screens

        PanelWindow {
            id: win
            required property var modelData
            screen: modelData

            property real shownness: UiState.powerOpen ? 1 : 0
            Behavior on shownness { NumberAnimation { duration: Theme.normal; easing.type: Easing.OutCubic } }
            visible: shownness > 0.001

            anchors { top: true; bottom: true; left: true; right: true }
            exclusionMode: ExclusionMode.Ignore
            color: "transparent"
            focusable: true
            WlrLayershell.layer: WlrLayer.Overlay
            WlrLayershell.namespace: "closure-power"
            WlrLayershell.keyboardFocus: UiState.powerOpen ? WlrKeyboardFocus.Exclusive : WlrKeyboardFocus.None

            Connections {
                target: UiState
                function onPowerOpenChanged() {
                    if (UiState.powerOpen) {
                        root.selected = 0;
                        keys.forceActiveFocus();
                    }
                }
            }

            Rectangle {
                anchors.fill: parent
                color: Theme.scrim
                opacity: win.shownness
                MouseArea { anchors.fill: parent; onClicked: UiState.powerOpen = false }
            }

            Item {
                id: keys
                focus: true
                Keys.onPressed: event => {
                    var n = root.actions.length;
                    if (event.key === Qt.Key_Escape)
                        UiState.powerOpen = false;
                    else if (event.key === Qt.Key_Right || event.key === Qt.Key_Tab)
                        root.selected = (root.selected + 1) % n;
                    else if (event.key === Qt.Key_Left || event.key === Qt.Key_Backtab)
                        root.selected = (root.selected + n - 1) % n;
                    else if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter)
                        root.run(root.selected);
                    else
                        return;
                    event.accepted = true;
                }
            }

            Row {
                anchors.centerIn: parent
                spacing: 18

                Repeater {
                    model: root.actions
                    delegate: Item {
                        id: card
                        required property var modelData
                        required property int index
                        readonly property bool current: root.selected === index
                        width: 132
                        height: 150

                        opacity: UiState.powerOpen ? 1 : 0
                        property real rise: UiState.powerOpen ? 0 : 36
                        Behavior on opacity {
                            SequentialAnimation {
                                PauseAnimation { duration: UiState.powerOpen ? card.index * Theme.stagger : 0 }
                                NumberAnimation { duration: Theme.normal }
                            }
                        }
                        Behavior on rise {
                            SequentialAnimation {
                                PauseAnimation { duration: UiState.powerOpen ? card.index * Theme.stagger : 0 }
                                NumberAnimation { duration: Theme.slow; easing.type: Easing.OutBack }
                            }
                        }
                        transform: Translate { y: card.rise - (card.current ? 8 : 0); Behavior on y { NumberAnimation { duration: Theme.fast } } }

                        Frame {
                            anchors.fill: parent
                            fill: card.current ? Theme.crimson : Theme.charcoal
                            stroke: card.current ? Theme.crimsonBright : Theme.line
                            accent: card.current
                        }
                        Press {
                            anchors.fill: parent
                            wash: "transparent"
                            rimHover: "transparent"
                            onHoveredChanged: if (hovered) root.selected = card.index
                            onClicked: root.run(card.index)

                            Column {
                                anchors.centerIn: parent
                                spacing: 18
                                Glyph {
                                    anchors.horizontalCenter: parent.horizontalCenter
                                    name: card.modelData.icon
                                    size: 44
                                    scale: card.current ? 1.12 : 1
                                    Behavior on scale { NumberAnimation { duration: Theme.normal; easing.type: Easing.OutBack } }
                                }
                                Label {
                                    anchors.horizontalCenter: parent.horizontalCenter
                                    text: card.modelData.label
                                    font.pixelSize: Theme.fontBody
                                    font.letterSpacing: 2
                                }
                            }
                        }
                    }
                }
            }

            Label {
                anchors.horizontalCenter: parent.horizontalCenter
                anchors.bottom: parent.bottom
                anchors.bottomMargin: 48
                opacity: win.shownness
                text: "←→ choose     ENTER confirm     ESC back"
                color: Theme.textDim
            }
        }
    }
}
