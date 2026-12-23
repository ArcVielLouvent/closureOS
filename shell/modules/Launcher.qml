// Closure OS — Launcher & Command Palette ">_" with 4 categories: Applications, Desktop, Settings, Programs.
// Toggle: Super+Space  (qs -c prts ipc call launcher toggle)   Esc = close   Tab = switch category
import QtQuick
import Quickshell
import Quickshell.Io
import Quickshell.Wayland
import qs

Scope {
    id: root

    readonly property var categories: ["Applications", "Desktop", "Settings", "Programs"]
    property int category: 0
    property string query: ""
    property var results: []
    property int selected: 0

    // Desktop and Settings entries come from one source: closure_launcher.py --dump-json
    property var desktopEntries: []
    property var settingsEntries: []

    Process {
        id: entryLoader
        running: true
        command: ["python3", Theme.libDir + "/ui/closure_launcher.py", "--dump-json"]
        stdout: StdioCollector {
            onStreamFinished: {
                try {
                    var d = JSON.parse(text);
                    root.desktopEntries = d.desktop || [];
                    root.settingsEntries = d.settings || [];
                    root.refresh();
                } catch (e) {
                    console.warn("closure launcher: failed to read entries:", e);
                }
            }
        }
    }

    function matches(label) {
        return query.length === 0 || label.toLowerCase().indexOf(query.toLowerCase()) !== -1;
    }

    function refresh() {
        var out = [];
        if (category === 0) {
            var apps = DesktopEntries.applications.values;
            for (var i = 0; i < apps.length; i++) {
                var a = apps[i];
                if (a.noDisplay)
                    continue;
                if (matches(a.name) || (a.genericName && matches(a.genericName)))
                    out.push({ label: a.name, sub: a.genericName || a.comment || "", entry: a });
            }
            out.sort(function (x, y) { return x.label.localeCompare(y.label); });
        } else if (category === 1 || category === 2) {
            var src = category === 1 ? desktopEntries : settingsEntries;
            for (var j = 0; j < src.length; j++)
                if (matches(src[j].label))
                    out.push({ label: src[j].label, sub: "", cmd: src[j].cmd });
        } else {
            if (query.length > 0)
                out.push({ label: "Run: " + query, sub: "sh -c  (.exe too, via Proton)", shell: query });
        }
        results = out;
        selected = 0;
    }

    function run(item) {
        if (!item)
            return;
        UiState.launcherOpen = false;
        if (item.entry)
            item.entry.execute();
        else if (item.cmd)
            Quickshell.execDetached(item.cmd);
        else if (item.shell)
            Quickshell.execDetached(["sh", "-c", item.shell]);
    }

    Variants {
        model: Quickshell.screens

        PanelWindow {
            id: win
            required property var modelData
            screen: modelData
            visible: UiState.launcherOpen

            anchors { top: true; bottom: true; left: true; right: true }
            exclusionMode: ExclusionMode.Ignore
            color: Theme.scrim
            focusable: true
            WlrLayershell.layer: WlrLayer.Overlay
            WlrLayershell.namespace: "closure-launcher"

            onVisibleChanged: {
                if (visible) {
                    root.query = "";
                    root.category = 0;
                    input.text = "";
                    root.refresh();
                    input.forceActiveFocus();
                }
            }

            MouseArea {
                anchors.fill: parent
                onClicked: UiState.launcherOpen = false
            }

            Rectangle {
                id: panel
                anchors.horizontalCenter: parent.horizontalCenter
                anchors.top: parent.top
                anchors.topMargin: parent.height * 0.14
                width: Math.min(680, parent.width - 48)
                height: Math.min(470, parent.height - panel.anchors.topMargin - 24)
                color: Theme.charcoal
                border.color: Theme.crimson
                border.width: Theme.border

                // corner accents
                Rectangle { x: -1; y: -1; width: 36; height: 3; color: Theme.crimsonBright }
                Rectangle { x: -1; y: -1; width: 3; height: 36; color: Theme.crimsonBright }
                Rectangle { x: panel.width - 35; y: panel.height - 2; width: 36; height: 3; color: Theme.crimsonBright }
                Rectangle { x: panel.width - 2; y: panel.height - 35; width: 3; height: 36; color: Theme.crimsonBright }

                MouseArea { anchors.fill: parent }  // stop clicks from closing the panel

                Column {
                    anchors.fill: parent
                    anchors.margins: 18
                    spacing: 12

                    // input row
                    Rectangle {
                        width: parent.width
                        height: 46
                        color: "#000000"
                        border.color: Theme.crimson
                        border.width: 1

                        Text {
                            id: prompt
                            anchors.left: parent.left
                            anchors.leftMargin: 14
                            anchors.verticalCenter: parent.verticalCenter
                            text: ">_"
                            color: Theme.crimsonBright
                            font.family: Theme.mono
                            font.pixelSize: Theme.fontLarge + 2
                            font.bold: true
                        }
                        TextInput {
                            id: input
                            anchors.left: prompt.right
                            anchors.leftMargin: 12
                            anchors.right: parent.right
                            anchors.rightMargin: 14
                            anchors.verticalCenter: parent.verticalCenter
                            color: Theme.textPrimary
                            font.family: Theme.mono
                            font.pixelSize: Theme.fontLarge
                            clip: true
                            selectByMouse: true
                            onTextChanged: {
                                root.query = text;
                                root.refresh();
                            }
                            Keys.onPressed: event => {
                                if (event.key === Qt.Key_Escape) {
                                    UiState.launcherOpen = false;
                                } else if (event.key === Qt.Key_Tab) {
                                    root.category = (root.category + 1) % root.categories.length;
                                    root.refresh();
                                } else if (event.key === Qt.Key_Backtab) {
                                    root.category = (root.category + root.categories.length - 1) % root.categories.length;
                                    root.refresh();
                                } else if (event.key === Qt.Key_Down) {
                                    root.selected = Math.min(root.results.length - 1, root.selected + 1);
                                    list.positionViewAtIndex(Math.max(0, root.selected), ListView.Contain);
                                } else if (event.key === Qt.Key_Up) {
                                    root.selected = Math.max(0, root.selected - 1);
                                    list.positionViewAtIndex(Math.max(0, root.selected), ListView.Contain);
                                } else if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter) {
                                    root.run(root.results[root.selected]);
                                } else {
                                    return;
                                }
                                event.accepted = true;
                            }
                        }
                    }

                    // category tabs
                    Row {
                        spacing: 6
                        Repeater {
                            model: root.categories
                            delegate: Rectangle {
                                id: tab
                                required property string modelData
                                required property int index
                                readonly property bool active: root.category === index
                                width: tabText.implicitWidth + 28
                                height: 28
                                color: active ? Theme.crimson : "transparent"
                                border.color: active ? Theme.crimsonBright : Theme.line
                                border.width: 1
                                Text {
                                    id: tabText
                                    anchors.centerIn: parent
                                    text: tab.modelData.toUpperCase()
                                    color: tab.active ? Theme.textPrimary : Theme.textSecondary
                                    font.family: Theme.mono
                                    font.pixelSize: Theme.fontSmall + 1
                                    font.letterSpacing: 1
                                }
                                MouseArea {
                                    anchors.fill: parent
                                    cursorShape: Qt.PointingHandCursor
                                    onClicked: {
                                        root.category = tab.index;
                                        root.refresh();
                                        input.forceActiveFocus();
                                    }
                                }
                            }
                        }
                    }

                    // results
                    ListView {
                        id: list
                        width: parent.width
                        height: parent.height - 46 - 28 - 24 - 24
                        clip: true
                        model: root.results
                        boundsBehavior: Flickable.StopAtBounds

                        delegate: Rectangle {
                            id: row
                            required property var modelData
                            required property int index
                            readonly property bool current: root.selected === index
                            width: list.width
                            height: 38
                            color: current ? "#33e60026" : "transparent"
                            border.color: current ? Theme.crimson : "transparent"
                            border.width: 1

                            Row {
                                anchors.fill: parent
                                anchors.leftMargin: 12
                                spacing: 10
                                Image {
                                    visible: row.modelData.entry !== undefined && row.modelData.entry.icon.length > 0
                                    anchors.verticalCenter: parent.verticalCenter
                                    width: 22
                                    height: 22
                                    sourceSize.width: 22
                                    sourceSize.height: 22
                                    source: row.modelData.entry ? Quickshell.iconPath(row.modelData.entry.icon, true) : ""
                                }
                                Text {
                                    anchors.verticalCenter: parent.verticalCenter
                                    text: row.modelData.label
                                    color: row.current ? Theme.textPrimary : "#d8d8d8"
                                    font.family: Theme.mono
                                    font.pixelSize: Theme.fontBody + 1
                                    elide: Text.ElideRight
                                    width: Math.min(implicitWidth, row.width * 0.62)
                                }
                                Text {
                                    anchors.verticalCenter: parent.verticalCenter
                                    text: row.modelData.sub
                                    color: Theme.textSecondary
                                    font.family: Theme.mono
                                    font.pixelSize: Theme.fontSmall
                                    elide: Text.ElideRight
                                    width: row.width * 0.3
                                }
                            }
                            MouseArea {
                                anchors.fill: parent
                                hoverEnabled: true
                                onEntered: root.selected = row.index
                                onClicked: root.run(row.modelData)
                            }
                        }

                        Text {
                            visible: root.results.length === 0
                            anchors.centerIn: parent
                            text: root.category === 3 ? "Type a command and press Enter" : "No results"
                            color: Theme.textSecondary
                            font.family: Theme.mono
                            font.pixelSize: Theme.fontBody
                        }
                    }

                    Text {
                        text: "TAB category   ↑↓ select   ENTER run   ESC close"
                        color: Theme.textSecondary
                        font.family: Theme.mono
                        font.pixelSize: Theme.fontSmall
                    }
                }
            }
        }
    }

    IpcHandler {
        target: "launcher"
        function toggle(): void { UiState.launcherOpen = !UiState.launcherOpen; }
        function open(): void { UiState.launcherOpen = true; }
        function close(): void { UiState.launcherOpen = false; }
    }
}
