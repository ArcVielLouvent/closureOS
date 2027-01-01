// Closure OS — start programs with instant feedback, and know which ones already have a window.
pragma Singleton
import QtQuick
import Quickshell
import Quickshell.Wayland
import qs

Singleton {
    id: root

    property string launching: ""        // label of the program that has no window yet
    property string launchingId: ""
    property int windowsAtLaunch: 0

    readonly property var windows: ToplevelManager.toplevels.values

    // Is the focused window maximized (or fullscreen) on this screen? Then the desktop chrome makes room.
    function fills(screen) {
        var t = ToplevelManager.activeToplevel;
        if (!t || t.minimized || !(t.maximized || t.fullscreen))
            return false;
        var on = t.screens;
        if (!on || on.length === 0)
            return true;
        for (var i = 0; i < on.length; i++)
            if (on[i].name === screen.name)
                return true;
        return false;
    }

    function find(pattern) {
        if (!pattern)
            return null;
        var re = new RegExp(pattern, "i");
        var list = ToplevelManager.toplevels.values;
        for (var i = 0; i < list.length; i++)
            if (re.test(list[i].appId))
                return list[i];
        return null;
    }

    // the shell runs with its own allocator and repaint settings (closure-shell-guard); programs must not inherit them
    function run(command, directory) {
        var context = { command: ["env", "-u", "MALLOC_ARENA_MAX", "-u", "MALLOC_MMAP_THRESHOLD_",
                                  "-u", "QT_WAYLAND_FRAME_CALLBACK_TIMEOUT"].concat(command) };
        if (directory)
            context.workingDirectory = directory;
        Quickshell.execDetached(context);
    }

    function began(label, id) {
        launching = label;
        launchingId = id || label;
        windowsAtLaunch = windows.length;
        giveUp.restart();
    }

    function launch(label, command, id) {
        began(label, id);
        run(command);
    }

    // Focus the running window, or start the program.
    function open(label, command, id, pattern) {
        var w = find(pattern);
        if (w)
            w.activate();
        else
            launch(label, command, id);
    }

    function hub(tab) {
        var cmd = ["closure-control-hub"];
        if (tab)
            cmd = cmd.concat(["--tab", tab]);
        launch("Control Hub", cmd, "settings");
    }

    onWindowsChanged: {
        if (launching && windows.length > windowsAtLaunch)
            launching = "";
        if (!launching)
            giveUp.stop();
    }

    Timer {
        id: giveUp
        interval: 8000
        onTriggered: root.launching = ""
    }
}
