// Closure OS — system data source for HUD/Companion (scripts/sysinfo.sh + workspace marker).
pragma Singleton
import QtQuick
import Quickshell
import Quickshell.Io
import Quickshell.Wayland

Singleton {
    id: root

    property real cpu: 0
    property real ram: 0
    property string net: "off"
    property int sig: 0
    property int bat: -1
    property string bstate: "none"
    property int vol: 0
    property bool muted: false
    property bool bt: false
    property real psi: 0
    property int zram: 0
    property string cardinal: "offline"
    property bool gaming: false
    property int recoveries: 0
    property int workspace: 0

    function apply(line) {
        var d;
        try {
            d = JSON.parse(line);
        } catch (e) {
            return;
        }
        cpu = d.cpu;
        ram = d.ram;
        net = d.net;
        sig = d.sig;
        bat = d.bat;
        bstate = d.bstate;
        vol = d.vol;
        muted = d.muted;
        bt = d.bt;
        psi = d.psi;
        zram = d.zram;
        cardinal = d.cardinal;
        gaming = d.gaming;
        recoveries = d.rec;
    }

    Process {
        id: poller
        running: true
        command: ["sh", Quickshell.shellPath("scripts/sysinfo.sh"), "2"]
        stdout: SplitParser {
            onRead: data => root.apply(data)
        }
        onExited: restart.start()
    }

    // Active window focus -> $XDG_RUNTIME_DIR/closure/focus (used by Cardinal focus_prioritizer)
    readonly property var activeWindow: ToplevelManager.activeToplevel
    onActiveWindowChanged: {
        var id = activeWindow ? activeWindow.appId : "";
        Quickshell.execDetached(["closure-ws", "focus", id]);
    }

    Timer {
        id: restart
        interval: 3000
        onTriggered: poller.running = true
    }

    FileView {
        id: wsFile
        path: (Quickshell.env("XDG_RUNTIME_DIR") || "/tmp") + "/closure/workspace"
        watchChanges: true
        onFileChanged: reload()
        onLoaded: {
            var n = parseInt(text());
            if (!isNaN(n) && n >= 0 && n <= 4)
                root.workspace = n;
        }
    }
}
