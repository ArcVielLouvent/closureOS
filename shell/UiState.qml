// Closure OS — state shared between the shell modules.
pragma Singleton
import QtQuick
import Quickshell

Singleton {
    id: root

    property bool launcherOpen: false
    property bool powerOpen: false
    property bool panelOpen: false
    property bool doNotDisturb: false
    property bool companionShown: true
    property int actIndex: 2
    property bool revealed: false      // the session reveal has finished; panels may slide in

    // Transient on-screen display (volume, brightness, launch feedback)
    signal osd(string icon, string label, real value)

    // One overlay at a time
    function toggle(name) {
        var next = !root[name];
        launcherOpen = false;
        powerOpen = false;
        panelOpen = false;
        root[name] = next;
    }
}
