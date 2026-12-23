// Closure OS — status UI bersama antar modul (launcher & power menu).
pragma Singleton
import QtQuick
import Quickshell

Singleton {
    property bool launcherOpen: false
    property bool powerOpen: false
    property int spriteIndex: 2   // default Act III / PRTS Arc
}
