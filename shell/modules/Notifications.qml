// Closure OS — notification server with animated PRTS toasts. A toast slides in, shows its time as a
// shrinking bar (hovering pauses it) and slides out. Critical ones stay until dismissed.
// If the shell is not running, D-Bus starts dunst instead, so nothing is lost.
import QtQuick
import Quickshell
import Quickshell.Services.Notifications
import Quickshell.Wayland
import qs
import qs.widgets

Scope {
    id: root

    NotificationServer {
        id: server
        keepOnReload: false
        bodySupported: true
        actionsSupported: true
        imageSupported: true
        onNotification: n => {
            if (UiState.doNotDisturb && n.urgency !== NotificationUrgency.Critical)
                return;
            n.tracked = true;
        }
    }

    Variants {
        model: Quickshell.screens

        PanelWindow {
            id: win
            required property var modelData
            screen: modelData

            anchors { top: true; right: true }
            margins.top: Theme.barHeight + 4
            margins.right: 12
            implicitWidth: 372
            implicitHeight: Math.max(1, column.implicitHeight + 6)
            exclusionMode: ExclusionMode.Ignore
            color: "transparent"
            visible: server.trackedNotifications.values.length > 0
            WlrLayershell.layer: WlrLayer.Overlay
            WlrLayershell.namespace: "closure-toasts"

            Column {
                id: column
                width: parent.width
                spacing: 8
                move: Transition { NumberAnimation { properties: "y"; duration: Theme.normal; easing.type: Easing.OutCubic } }

                Repeater {
                    model: server.trackedNotifications

                    delegate: Item {
                        id: toast
                        required property var modelData
                        readonly property bool critical: modelData.urgency === NotificationUrgency.Critical
                        property real life: 1
                        property bool leaving: false
                        width: column.width
                        height: card.height

                        function close() {
                            if (leaving)
                                return;
                            leaving = true;
                            out.start();
                        }

                        Frame {
                            id: card
                            width: parent.width - 4
                            height: Math.max(62, words.implicitHeight + 30)
                            fill: Theme.charcoal
                            stroke: toast.critical ? Theme.crimsonBright : Theme.line
                            strokeWidth: toast.critical ? 2 : 1
                            cutTopRight: 12
                            cutBottomLeft: 12
                            x: width + 30
                            NumberAnimation on x { to: 0; duration: Theme.slow; easing.type: Easing.OutBack; easing.overshoot: 1.1 }

                            MouseArea {
                                id: hover
                                anchors.fill: parent
                                hoverEnabled: true
                                cursorShape: Qt.PointingHandCursor
                                onClicked: {
                                    var actions = toast.modelData.actions;
                                    if (actions.length > 0)
                                        actions[0].invoke();
                                    toast.close();
                                }
                            }
                            Image {
                                id: art
                                x: 12
                                y: 14
                                width: 30; height: 30
                                sourceSize.width: 60; sourceSize.height: 60
                                fillMode: Image.PreserveAspectFit
                                source: toast.modelData.image !== "" ? toast.modelData.image : Theme.iconDir + "closure-mark.svg"
                            }
                            Column {
                                id: words
                                x: 54
                                y: 12
                                width: parent.width - 90
                                spacing: 3
                                // Text.Wrap, not WordWrap: a path or URL with no spaces must break too, or it runs out of the box
                                Label { width: parent.width; wrapMode: Text.Wrap; maximumLineCount: 2; elide: Text.ElideRight; textFormat: Text.PlainText; text: toast.modelData.summary; font.bold: true; font.pixelSize: Theme.fontBody }
                                Label {
                                    width: parent.width
                                    visible: text !== ""
                                    wrapMode: Text.Wrap
                                    maximumLineCount: 6
                                    elide: Text.ElideRight
                                    textFormat: Text.PlainText
                                    text: toast.modelData.body
                                    color: Theme.textSecondary
                                }
                            }
                            Press {
                                anchors.right: parent.right
                                anchors.rightMargin: 8
                                y: 10
                                width: 22; height: 22
                                onClicked: toast.close()
                                Glyph { anchors.centerIn: parent; name: "close"; size: 11 }
                            }
                            Rectangle {
                                visible: !toast.critical
                                x: 14
                                anchors.bottom: parent.bottom
                                anchors.bottomMargin: 4
                                height: 2
                                width: (parent.width - 28) * toast.life
                                color: Theme.crimson
                            }
                        }

                        NumberAnimation {
                            target: toast
                            property: "life"
                            from: 1
                            to: 0
                            duration: toast.modelData.expireTimeout > 0 ? toast.modelData.expireTimeout * 1000 : 6000
                            running: !toast.critical
                            paused: running && hover.containsMouse
                            onFinished: toast.close()
                        }
                        SequentialAnimation {
                            id: out
                            NumberAnimation { target: card; property: "x"; to: card.width + 30; duration: Theme.normal; easing.type: Easing.InCubic }
                            ScriptAction { script: toast.modelData.dismiss() }
                        }
                    }
                }
            }
        }
    }
}
