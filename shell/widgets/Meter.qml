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
        // the glide is tracked apart from the width: CPU and RAM jitter every poll, and a redraw is only
        // worth it when the bar moves by a whole pixel
        property real glide: meter.width * Math.max(0, Math.min(100, meter.value)) / 100
        Behavior on glide { NumberAnimation { duration: Theme.slow; easing.type: Easing.OutCubic } }
        height: parent.height
        width: Math.round(glide)
        color: meter.value > meter.warn ? Theme.crimsonBright : Theme.crimson
    }
}
