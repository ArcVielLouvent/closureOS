// Closure OS — Companion: Closure sprite (Act I/II/III) + Oktordus drones, bottom-right of the desktop.
// Lives in the Bottom layer (under windows, above the wallpaper). Click = change Act and show Cardinal status.
import QtQuick
import Quickshell
import Quickshell.Wayland
import qs

Scope {
    Variants {
        model: Quickshell.screens

        PanelWindow {
            id: win
            required property var modelData
            screen: modelData

            anchors { right: true; bottom: true }
            margins.right: 28
            margins.bottom: 22
            implicitWidth: 330
            implicitHeight: Math.min(560, (modelData.height > 0 ? modelData.height : 768) * 0.62)
            exclusionMode: ExclusionMode.Ignore
            aboveWindows: false
            color: "transparent"
            WlrLayershell.namespace: "closure-companion"

            property bool bubbleVisible: false

            readonly property string statusLine: {
                if (SysInfo.cardinal === "offline")
                    return "Cardinal SAO is unreachable. The system keeps running.";
                var base = "Cardinal SAO: " + SysInfo.cardinal.toUpperCase();
                if (SysInfo.gaming)
                    base += " // Gaming Mode";
                if (SysInfo.recoveries > 0)
                    base += " // " + SysInfo.recoveries + " recoveries";
                if (SysInfo.psi > 15)
                    base += " // memory pressure " + SysInfo.psi.toFixed(0) + "%";
                return base;
            }

            Timer {
                id: bubbleTimer
                interval: 4500
                onTriggered: win.bubbleVisible = false
            }

            Item {
                id: stage
                anchors.fill: parent

                // Bubble status
                Rectangle {
                    id: bubble
                    visible: win.bubbleVisible
                    anchors.horizontalCenter: parent.horizontalCenter
                    anchors.top: parent.top
                    width: Math.min(parent.width - 20, bubbleText.implicitWidth + 28)
                    height: bubbleText.implicitHeight + 20
                    color: Theme.charcoal
                    border.color: Theme.crimson
                    border.width: 1
                    Text {
                        id: bubbleText
                        anchors.centerIn: parent
                        width: Math.min(300, implicitWidth)
                        wrapMode: Text.WordWrap
                        text: Theme.sprites[UiState.spriteIndex].label + "\n" + win.statusLine
                        color: Theme.textPrimary
                        font.family: Theme.mono
                        font.pixelSize: Theme.fontSmall
                        lineHeight: 1.25
                    }
                }

                Image {
                    id: sprite
                    anchors.horizontalCenter: parent.horizontalCenter
                    anchors.bottom: parent.bottom
                    anchors.top: bubble.visible ? bubble.bottom : parent.top
                    anchors.topMargin: 8
                    source: Theme.spriteDir + Theme.sprites[UiState.spriteIndex].file
                    fillMode: Image.PreserveAspectFit
                    smooth: true
                    asynchronous: true
                    opacity: status === Image.Ready ? 0.96 : 0
                    Behavior on opacity { NumberAnimation { duration: 300 } }

                    // napas halus (ringan: satu animasi posisi)
                    transform: Translate { id: bob }
                    SequentialAnimation {
                        running: true
                        loops: Animation.Infinite
                        NumberAnimation { target: bob; property: "y"; from: 0; to: -4; duration: 2200; easing.type: Easing.InOutSine }
                        NumberAnimation { target: bob; property: "y"; from: -4; to: 0; duration: 2200; easing.type: Easing.InOutSine }
                    }
                }

                MouseArea {
                    anchors.fill: sprite
                    cursorShape: Qt.PointingHandCursor
                    onClicked: {
                        UiState.spriteIndex = (UiState.spriteIndex + 1) % Theme.sprites.length;
                        win.bubbleVisible = true;
                        bubbleTimer.restart();
                    }
                }
            }
        }
    }
}
