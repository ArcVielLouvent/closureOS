// Chamfered PRTS panel: cut corners, crimson rim and an accent line that draws itself on appear.
import QtQuick
import QtQuick.Shapes
import qs

Item {
    id: frame

    property color fill: Theme.panel
    property color stroke: Theme.crimson
    property real strokeWidth: 1.5
    property int cutTopLeft: 0
    property int cutTopRight: Theme.chamfer
    property int cutBottomRight: 0
    property int cutBottomLeft: Theme.chamfer
    property bool accent: true
    default property alias content: holder.data

    readonly property var outline: [
        Qt.point(cutTopLeft, 0),
        Qt.point(width - cutTopRight, 0),
        Qt.point(width, cutTopRight),
        Qt.point(width, height - cutBottomRight),
        Qt.point(width - cutBottomRight, height),
        Qt.point(cutBottomLeft, height),
        Qt.point(0, height - cutBottomLeft),
        Qt.point(0, cutTopLeft),
        Qt.point(cutTopLeft, 0)
    ]

    Shape {
        anchors.fill: parent
        preferredRendererType: Shape.CurveRenderer
        ShapePath {
            fillColor: frame.fill
            strokeColor: frame.stroke
            strokeWidth: frame.strokeWidth
            PathPolyline { path: frame.outline }
        }
    }

    Rectangle {
        id: accentLine
        visible: frame.accent
        x: frame.cutTopLeft
        y: -1
        height: 3
        width: 0
        color: Theme.crimsonBright
        NumberAnimation on width { from: 0; to: 46; duration: Theme.slow; easing.type: Easing.OutCubic }
    }

    Item {
        id: holder
        anchors.fill: parent
    }
}
