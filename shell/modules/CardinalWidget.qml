// Closure OS — desktop panel that shows Cardinal SAO at work: state, heartbeat, counters and the
// latest actions. A degraded system gets a one-click rollback here.
import QtQuick
import Quickshell
import Quickshell.Wayland
import qs
import qs.widgets

Scope {
    Variants {
        model: Quickshell.screens

        PanelWindow {
            id: win
            required property var modelData
            screen: modelData

            anchors { top: true; right: true }
            margins.top: 10
            margins.right: 12
            implicitWidth: 340
            implicitHeight: 250
            exclusiveZone: 0
            aboveWindows: false
            color: "transparent"
            WlrLayershell.namespace: "closure-cardinal"
            mask: Region { item: card }

            readonly property color tone: !Cardinal.online ? Theme.textDim
                : (Cardinal.degraded ? Theme.crimsonBright : (Cardinal.busy ? Theme.amber : "#5fe08a"))

            Frame {
                id: card
                width: 316
                height: rows.implicitHeight + 24
                x: UiState.revealed ? win.width - width : win.width + 10
                Behavior on x { NumberAnimation { duration: Theme.slow; easing.type: Easing.OutCubic } }
                Behavior on height { NumberAnimation { duration: Theme.normal; easing.type: Easing.OutCubic } }
                stroke: Cardinal.degraded ? Theme.crimsonBright : Theme.line
                cutTopRight: 12
                cutBottomLeft: 12

                Column {
                    id: rows
                    x: 14
                    y: 12
                    width: parent.width - 28
                    spacing: 8

                    Item {
                        width: parent.width
                        height: 18
                        Item {
                            id: beat
                            width: 14
                            height: 14
                            anchors.verticalCenter: parent.verticalCenter
                            Rectangle {
                                id: halo
                                anchors.centerIn: parent
                                width: 8; height: 8; radius: width / 2
                                color: "transparent"
                                border.color: win.tone
                                opacity: 0
                                ParallelAnimation {
                                    id: pulse
                                    NumberAnimation { target: halo; property: "width"; from: 8; to: 20; duration: 900; easing.type: Easing.OutCubic }
                                    NumberAnimation { target: halo; property: "height"; from: 8; to: 20; duration: 900; easing.type: Easing.OutCubic }
                                    NumberAnimation { target: halo; property: "opacity"; from: 1; to: 0; duration: 900 }
                                }
                            }
                            Rectangle { anchors.centerIn: parent; width: 8; height: 8; radius: 4; color: win.tone; Behavior on color { ColorAnimation { duration: Theme.slow } } }
                            // one short pulse per beat, not a continuous animation
                            Timer {
                                interval: Cardinal.busy ? 1200 : 5000
                                running: Cardinal.online && !Theme.reducedMotion
                                repeat: true
                                triggeredOnStart: true
                                onTriggered: pulse.restart()
                            }
                        }
                        Label {
                            x: 22
                            anchors.verticalCenter: parent.verticalCenter
                            text: "CARDINAL SAO"
                            font.bold: true
                            font.letterSpacing: 2
                        }
                        Label {
                            anchors.right: parent.right
                            anchors.verticalCenter: parent.verticalCenter
                            text: Cardinal.online ? Cardinal.status.replace(/_/g, " ") : "NOT RUNNING"
                            color: win.tone
                        }
                    }

                    Label {
                        width: parent.width
                        color: Theme.textDim
                        wrapMode: Text.Wrap
                        text: Cardinal.online
                            ? (Cardinal.services ? "Watching " + Cardinal.services + " services, " + Cardinal.desktopParts
                                  + " desktop parts and " + Cardinal.checked + " core files"
                                  : "Watching the system")
                              + "\n" + Cardinal.recoveries + " repair" + (Cardinal.recoveries === 1 ? "" : "s") + " since boot"
                              + (Cardinal.lastRepair !== "" ? " (last: " + Cardinal.lastRepair + ")" : "")
                            : "The self-healing daemon is not reporting on this session."
                    }

                    Rectangle { width: parent.width; height: 1; color: Theme.line }

                    Column {
                        width: parent.width
                        spacing: 4
                        add: Transition {
                            NumberAnimation { property: "opacity"; from: 0; to: 1; duration: Theme.slow }
                            NumberAnimation { property: "x"; from: 30; duration: Theme.slow; easing.type: Easing.OutCubic }
                        }
                        Repeater {
                            model: Cardinal.events.slice(0, 4)
                            delegate: Item {
                                required property var modelData
                                width: parent.width
                                height: 15
                                Label { text: parent.modelData.time; color: Theme.textDim }
                                Label {
                                    x: 46
                                    width: parent.width - 46
                                    elide: Text.ElideRight
                                    text: parent.modelData.text
                                    color: parent.modelData.bad ? Theme.crimsonBright : Theme.textSecondary
                                }
                            }
                        }
                        Label {
                            visible: Cardinal.events.length === 0
                            text: Cardinal.online ? "No repairs needed since boot." : "Start it from the Control Hub."
                            color: Theme.textSecondary
                        }
                    }

                    Row {
                        spacing: 8
                        Press {
                            width: Cardinal.degraded ? 140 : rows.width
                            height: 26
                            rim: Theme.line
                            onClicked: Apps.hub("cardinal")
                            Label { anchors.centerIn: parent; text: "Open details" }
                        }
                        Press {
                            visible: Cardinal.degraded
                            width: rows.width - 148
                            height: 26
                            idle: Theme.crimsonDeep
                            rim: Theme.crimson
                            wash: Theme.crimson
                            onClicked: Apps.launch("Rollback", ["pkexec", "/usr/local/bin/closure-rollback"], "rollback")
                            Label { anchors.centerIn: parent; text: "Roll back update" }
                        }
                    }
                }
            }
        }
    }
}
