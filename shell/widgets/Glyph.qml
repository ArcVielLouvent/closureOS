// A bundled monochrome SVG icon.
import QtQuick
import qs

Image {
    property string name: ""
    property int size: 18

    source: name ? Theme.iconDir + (name.indexOf(".") < 0 ? name + ".svg" : name) : ""
    width: size
    height: size
    sourceSize.width: size * 2
    sourceSize.height: size * 2
    smooth: true
    mipmap: true
}
