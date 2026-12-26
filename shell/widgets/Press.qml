// A pressable surface with the small motions every control shares: hover wash, rim fade,
// press-in scale, spring back and a ripple from the point of the click.
import QtQuick
import qs

Item {
    id: press

    property color idle: "transparent"
    property color wash: Theme.hover
    property color rim: "transparent"
    property color rimHover: Theme.crimson
    property bool active: false
    property color activeColor: Theme.crimson
    readonly property alias hovered: area.containsMouse
    readonly property alias down: area.pressed
    default property alias content: holder.data

    signal clicked(var mouse)
    signal wheel(int step)

    scale: area.pressed ? 0.94 : 1.0
    Behavior on scale {
        NumberAnimation { duration: area.pressed ? Theme.fast / 2 : Theme.normal; easing.type: Easing.OutBack; easing.overshoot: 2.4 }
    }

    Rectangle {
        id: face
        anchors.fill: parent
        clip: true
        color: press.active ? press.activeColor : (area.containsMouse ? press.wash : press.idle)
        border.width: 1
        border.color: area.containsMouse || press.active ? press.rimHover : press.rim
        Behavior on color { ColorAnimation { duration: Theme.normal } }
        Behavior on border.color { ColorAnimation { duration: Theme.normal } }

        Rectangle {
            id: ripple
            property real cx: 0
            property real cy: 0
            width: 0
            height: width
            radius: width / 2
            x: cx - width / 2
            y: cy - height / 2
            color: Theme.pressed
            opacity: 0
            ParallelAnimation {
                id: rippleRun
                NumberAnimation { target: ripple; property: "width"; from: 6; to: face.width * 2.2; duration: Theme.slow; easing.type: Easing.OutCubic }
                NumberAnimation { target: ripple; property: "opacity"; from: 0.9; to: 0; duration: Theme.slow }
            }
        }
    }

    Item {
        id: holder
        anchors.fill: parent
    }

    MouseArea {
        id: area
        anchors.fill: parent
        hoverEnabled: true
        cursorShape: Qt.PointingHandCursor
        acceptedButtons: Qt.LeftButton | Qt.RightButton | Qt.MiddleButton
        onPressed: mouse => {
            ripple.cx = mouse.x;
            ripple.cy = mouse.y;
            rippleRun.restart();
        }
        onClicked: mouse => press.clicked(mouse)
        onWheel: event => press.wheel(event.angleDelta.y > 0 ? 1 : -1)
    }
}
