// Closure OS — live view of the Cardinal SAO state file, so its work is visible on the desktop.
pragma Singleton
import QtQuick
import Quickshell
import Quickshell.Io

Singleton {
    id: root

    property bool online: false
    property string status: "OFFLINE"
    property bool gaming: false
    property int recoveries: 0
    property int monitored: 0
    property int services: 0
    property int desktopParts: 0
    property string lastRepair: ""
    property int checked: 0
    property real uptime: 0
    property var events: []          // newest first: { time, text, bad }
    property bool updatePending: false

    readonly property bool degraded: status === "DEGRADED"
    readonly property bool busy: status.indexOf("RECOVERING") === 0

    // plain sentences for the action codes of recovery_dispatcher.py
    function sentence(e) {
        var name = (e.target || "").split("/").pop().replace(/\.service$/, "");
        var verbs = {
            HEAL_UNIT: "Restarted service ", HEAL_FILE: "Restored file ", HEAL_PACKAGE: "Reinstalled ",
            HEAL_CACHE: "Cleared cache ", HEAL_DRIVER: "Reloaded driver ", HEAL_UI: "Restarted ",
            HEAL_APP: "Repaired app ", HEAL_PROTON_PREFIX: "Repaired Windows prefix "
        };
        if (e.action === "NOTHING_TO_REPAIR")
            return "Checked " + name + ", nothing to repair";
        if (verbs[e.action] !== undefined)
            return (e.succeeded === false ? "Repair failed: " : verbs[e.action]) + name;
        if (e.action === "PROTECTED_UNSAVED_DATA_WHITELIST")
            return "Left " + name + " running (unsaved work)";
        if (e.action === "HEAL_TIMEOUT")
            return "Repair timed out: " + name;
        return "Could not repair " + name;
    }

    function describe(e) {
        if (e.kind === "GAVE_UP")
            return { text: "Gave up on " + e.target.replace(/\.service$/, "") + " after 3 tries", bad: true };
        if (e.kind === "UPDATE_REGRESSION")
            return { text: "Crash loop stopped: " + e.target, bad: true };
        if (e.kind === "UPDATE_CHECK")
            return { text: e.healthy ? "Post-update check passed" : "Post-update check failed: " + e.target, bad: !e.healthy };
        if (e.notice)
            return { text: "Noticed: " + e.notice.replace(/\.service$/, "") + " reported a problem", bad: false };
        if (e.integrity_heal)
            return { text: (e.succeeded ? "Restored " : "Could not restore ") + e.integrity_heal.split("/").pop(), bad: !e.succeeded };
        if (e.gaming_mode !== undefined)
            return { text: "Gaming mode " + (e.gaming_mode ? "on" : "off"), bad: false };
        if (e.action)
            return { text: sentence(e), bad: e.succeeded === false };
        if (e.classification)
            return { text: "Noticed " + e.target, bad: e.severity === "CRITICAL" };
        if (e.containment)
            return { text: "Memory containment: " + e.containment.replace(/_/g, " "), bad: false };
        return { text: "Activity recorded", bad: false };
    }

    function apply(text) {
        var d;
        try {
            d = JSON.parse(text);
        } catch (err) {
            return;
        }
        online = true;
        status = d.status || "NOMINAL";
        gaming = !!d.gaming_mode;
        uptime = d.uptime_sec || 0;
        monitored = d.monitored || 0;
        services = d.monitored_services || 0;
        desktopParts = d.monitored_desktop || 0;
        checked = d.integrity_checked || 0;
        recoveries = d.counters ? d.counters.total_recoveries : 0;
        updatePending = !!d.update_pending;
        var out = [];
        var list = d.recent_events || [];
        var last = "";
        for (var j = list.length - 1; j >= 0 && last === ""; j--)
            if (list[j].succeeded === true && list[j].action && list[j].action.indexOf("HEAL_") === 0)
                last = sentence(list[j]);
        lastRepair = last;
        for (var i = list.length - 1; i >= 0 && out.length < 8; i--) {
            var row = describe(list[i]);
            out.push({ time: Qt.formatDateTime(new Date(list[i].ts * 1000), "hh:mm"), text: row.text, bad: row.bad });
        }
        events = out;
    }

    FileView {
        id: file
        path: Quickshell.env("CARDINAL_STATE_FILE") || "/run/cardinal/state.json"
        blockLoading: false
        printErrors: false
        onLoaded: root.apply(text())
        onLoadFailed: {
            root.online = false;
            root.status = "OFFLINE";
            root.events = [];
        }
    }

    Timer {
        interval: 3000
        running: true
        repeat: true
        onTriggered: file.reload()
    }
}
