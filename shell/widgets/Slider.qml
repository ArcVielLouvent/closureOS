// Crimson slider with a diamond handle that grows while dragged.
import QtQuick
import qs

Item {
    id: slider

    property real value: 0        // 0..1
    signal moved(real value)

    implicitHeight: 24
    implicitWidth: 200

    function pick(x) {
        var v = Math.max(0, Math.min(1, x / width));
        value = v;
        slider.moved(v);
    }

    Rectangle {
        anchors.verticalCenter: parent.verticalCenter
        width: parent.width
        height: 6
        color: Theme.line
        Rectangle {
            height: parent.height
            width: parent.width * slider.value
            color: Theme.crimson
            Behavior on width { enabled: !area.pressed; NumberAnimation { duration: Theme.normal; easing.type: Easing.OutCubic } }
        }
    }
    Rectangle {
        width: 12
        height: 12
        rotation: 45
        anchors.verticalCenter: parent.verticalCenter
        x: Math.max(0, Math.min(slider.width - width, slider.width * slider.value - width / 2))
        color: Theme.textPrimary
        border.color: Theme.crimsonBright
        border.width: 2
        scale: area.pressed ? 1.35 : (area.containsMouse ? 1.15 : 1.0)
        Behavior on scale { NumberAnimation { duration: Theme.fast; easing.type: Easing.OutBack } }
        Behavior on x { enabled: !area.pressed; NumberAnimation { duration: Theme.normal; easing.type: Easing.OutCubic } }
    }
    MouseArea {
        id: area
        anchors.fill: parent
        hoverEnabled: true
        cursorShape: Qt.PointingHandCursor
        preventStealing: true
        onPressed: mouse => slider.pick(mouse.x)
        onPositionChanged: mouse => { if (pressed) slider.pick(mouse.x); }
        onWheel: event => slider.pick((slider.value + (event.angleDelta.y > 0 ? 0.05 : -0.05)) * slider.width)
    }
}
