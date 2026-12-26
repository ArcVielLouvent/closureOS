// Small horizontal usage bar whose fill glides to the new value.
import QtQuick
import qs

Rectangle {
    id: meter

    property real value: 0       // 0..100
    property real warn: 85

    implicitWidth: 44
    implicitHeight: 4
    color: Theme.line

    Rectangle {
        height: parent.height
        width: parent.width * Math.max(0, Math.min(100, meter.value)) / 100
        color: meter.value > meter.warn ? Theme.crimsonBright : Theme.crimson
        Behavior on width { NumberAnimation { duration: Theme.slow; easing.type: Easing.OutCubic } }
    }
}
