// Closure OS — Launcher & Command Palette ">_" with 4 categories: Applications, Desktop, Settings, Programs.
// Toggle: Super+Space  (qs -c prts ipc call launcher toggle)   Esc = close   Tab = switch category
import QtQuick
import QtQuick.Shapes
import Quickshell
import Quickshell.Io
import Quickshell.Wayland
import qs
import qs.widgets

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
                    out.push({ label: src[j].label, sub: "", cmd: src[j].cmd, icon: src[j].icon });
        } else if (query.length > 0) {
            out.push({ label: "Run: " + query, sub: "shell command (Windows .exe runs through Proton)", shell: query, icon: "terminal" });
        }
        results = out;
        selected = 0;
    }

    function run(item) {
        if (!item)
            return;
        UiState.launcherOpen = false;
        if (item.entry) {
            Apps.began(item.label);
            var argv = Array.from(item.entry.command);
            Apps.run(item.entry.runInTerminal ? ["alacritty", "-e"].concat(argv) : argv, item.entry.workingDirectory);
        } else if (item.cmd) {
            Apps.launch(item.label, item.cmd);
        } else if (item.shell) {
            Apps.run(["sh", "-c", item.shell]);
        }
    }

    Variants {
        model: Quickshell.screens

        PanelWindow {
            id: win
            required property var modelData
            screen: modelData

            property real shownness: UiState.launcherOpen ? 1 : 0
            Behavior on shownness { NumberAnimation { duration: Theme.normal; easing.type: Easing.OutCubic } }
            visible: shownness > 0.001

            anchors { top: true; bottom: true; left: true; right: true }
            exclusionMode: ExclusionMode.Ignore
            color: "transparent"
            focusable: true
            WlrLayershell.layer: WlrLayer.Overlay
            WlrLayershell.namespace: "closure-launcher"
            WlrLayershell.keyboardFocus: UiState.launcherOpen ? WlrKeyboardFocus.Exclusive : WlrKeyboardFocus.None

            Connections {
                target: UiState
                function onLauncherOpenChanged() {
                    if (UiState.launcherOpen) {
                        root.category = 0;
                        input.text = "";
                        root.query = "";
                        root.refresh();
                        list.opening = true;
                        input.forceActiveFocus();
                    }
                }
            }

            Rectangle {
                anchors.fill: parent
                color: Theme.scrim
                opacity: win.shownness
                MouseArea { anchors.fill: parent; onClicked: UiState.launcherOpen = false }
            }

            Frame {
                id: panel
                anchors.horizontalCenter: parent.horizontalCenter
                y: parent.height * 0.12 + (1 - win.shownness) * 26
                width: Math.min(700, parent.width - 48)
                height: Math.min(520, parent.height - parent.height * 0.12 - 24)
                opacity: win.shownness
                scale: 0.96 + 0.04 * win.shownness
                fill: Theme.charcoal
                strokeWidth: Theme.border
                cutTopRight: 22
                cutBottomLeft: 22

                MouseArea { anchors.fill: parent }  // stop clicks from closing the panel

                Item {
                    anchors.fill: parent
                    anchors.margins: 20

                    // header: pet mark and the search field
                    Rectangle {
                        id: field
                        width: parent.width
                        height: 48
                        color: Theme.black
                        border.color: input.activeFocus ? Theme.crimson : Theme.line
                        border.width: 1

                        Image {
                            id: mark
                            x: 12
                            anchors.verticalCenter: parent.verticalCenter
                            width: 28; height: 28
                            sourceSize.width: 56; sourceSize.height: 56
                            source: Theme.iconDir + "closure-mark.svg"
                            fillMode: Image.PreserveAspectFit
                            rotation: typing.running ? -12 : 0
                            Behavior on rotation { NumberAnimation { duration: Theme.normal; easing.type: Easing.OutBack; easing.overshoot: 3 } }
                            Timer { id: typing; interval: 220 }
                        }
                        Label {
                            id: prompt
                            x: 50
                            anchors.verticalCenter: parent.verticalCenter
                            text: ">_"
                            color: Theme.crimsonBright
                            font.pixelSize: Theme.fontLarge + 1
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
                            selectionColor: Theme.crimson
                            font.family: Theme.mono
                            font.pixelSize: Theme.fontLarge
                            clip: true
                            selectByMouse: true
                            cursorDelegate: Rectangle {
                                width: 8
                                color: Theme.crimsonBright
                                opacity: 0.85
                                visible: input.cursorVisible
                            }
                            onTextChanged: {
                                typing.restart();
                                if (root.query === text)
                                    return;
                                root.query = text;
                                list.opening = false;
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
                                } else if (event.key === Qt.Key_Up) {
                                    root.selected = Math.max(0, root.selected - 1);
                                } else if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter) {
                                    root.run(root.results[root.selected]);
                                } else {
                                    return;
                                }
                                event.accepted = true;
                            }
                        }
                        Label {
                            anchors.left: input.left
                            anchors.leftMargin: 14
                            anchors.verticalCenter: parent.verticalCenter
                            visible: input.text.length === 0
                            text: root.category === 3 ? "type a command" : "type to search"
                            color: Theme.textDim
                        }
                    }

                    // category tabs with a gliding underline
                    Row {
                        id: tabs
                        y: field.height + 12
                        spacing: 6
                        Repeater {
                            id: tabRepeater
                            model: root.categories
                            delegate: Press {
                                id: tab
                                required property string modelData
                                required property int index
                                width: tabText.implicitWidth + 28
                                height: 30
                                rimHover: "transparent"
                                onClicked: {
                                    root.category = tab.index;
                                    root.refresh();
                                    input.forceActiveFocus();
                                }
                                Label {
                                    id: tabText
                                    anchors.centerIn: parent
                                    text: tab.modelData.toUpperCase()
                                    color: root.category === tab.index ? Theme.textPrimary : Theme.textDim
                                    font.letterSpacing: 1
                                    Behavior on color { ColorAnimation { duration: Theme.normal } }
                                }
                            }
                        }
                    }
                    Rectangle { y: tabs.y + 33; width: parent.width; height: 1; color: Theme.line }
                    Rectangle {
                        readonly property var target: tabRepeater.count > root.category ? tabRepeater.itemAt(root.category) : null
                        x: target ? target.x : 0
                        y: tabs.y + 31
                        width: target ? target.width : 0
                        height: 3
                        color: Theme.crimsonBright
                        Behavior on x { NumberAnimation { duration: Theme.slow; easing.type: Easing.OutBack } }
                        Behavior on width { NumberAnimation { duration: Theme.normal } }
                    }

                    // results
                    ListView {
                        id: list
                        property bool opening: true
                        y: tabs.y + 44
                        width: parent.width
                        height: parent.height - y - 26
                        clip: true
                        model: root.results
                        currentIndex: root.selected
                        boundsBehavior: Flickable.StopAtBounds
                        highlightFollowsCurrentItem: true
                        highlightMoveDuration: Theme.normal
                        highlightMoveVelocity: -1
                        // selected row: chamfered crimson plate that glides between entries
                        highlight: Item {
                            id: plate
                            width: list.width
                            height: 40
                            Shape {
                                anchors.fill: parent
                                anchors.topMargin: 2
                                anchors.bottomMargin: 2
                                preferredRendererType: Shape.CurveRenderer
                                ShapePath {
                                    strokeColor: Theme.crimsonBright
                                    strokeWidth: 1
                                    fillGradient: LinearGradient {
                                        x1: 0; y1: 0; x2: plate.width; y2: 0
                                        GradientStop { position: 0.0; color: "#e6c10021" }
                                        GradientStop { position: 0.55; color: "#8c7a0016" }
                                        GradientStop { position: 1.0; color: "#267a0016" }
                                    }
                                    startX: 0; startY: 0
                                    PathLine { x: plate.width - 12; y: 0 }
                                    PathLine { x: plate.width - 1; y: 11 }
                                    PathLine { x: plate.width - 1; y: 36 }
                                    PathLine { x: 12; y: 36 }
                                    PathLine { x: 0; y: 24 }
                                    PathLine { x: 0; y: 0 }
                                }
                            }
                            Rectangle { y: 2; width: 4; height: 22; color: Theme.textPrimary }
                        }
                        populate: Transition {
                            id: rows
                            SequentialAnimation {
                                PropertyAction { property: "opacity"; value: 0 }
                                PauseAnimation { duration: Math.min(9, rows.ViewTransition.index) * Theme.stagger / 2 }
                                ParallelAnimation {
                                    NumberAnimation { property: "opacity"; to: 1; duration: Theme.normal }
                                    NumberAnimation { property: "x"; from: 22; to: 0; duration: Theme.normal; easing.type: Easing.OutCubic }
                                }
                            }
                        }

                        delegate: Item {
                            id: row
                            required property var modelData
                            required property int index
                            readonly property bool current: root.selected === index
                            width: list.width
                            height: 40

                            // dark tile keeps application icons readable on the crimson plate
                            Rectangle {
                                x: art.x - 5
                                anchors.verticalCenter: parent.verticalCenter
                                width: 34; height: 30
                                color: "#a6000000"
                                opacity: row.current ? 1 : 0
                                Behavior on opacity { NumberAnimation { duration: Theme.normal } }
                            }
                            Item {
                                id: art
                                x: 14
                                width: 24; height: 24
                                anchors.verticalCenter: parent.verticalCenter
                                scale: row.current ? 1.14 : 1
                                Behavior on scale { NumberAnimation { duration: Theme.normal; easing.type: Easing.OutBack } }
                                readonly property string themed: row.modelData.entry && row.modelData.entry.icon
                                    ? Quickshell.iconPath(row.modelData.entry.icon, true) : ""
                                Image {
                                    anchors.fill: parent
                                    visible: art.themed !== ""
                                    sourceSize.width: 48; sourceSize.height: 48
                                    source: art.themed
                                }
                                Glyph {
                                    anchors.centerIn: parent
                                    visible: art.themed === "" && row.modelData.icon !== undefined
                                    name: row.modelData.icon || ""
                                    size: 20
                                }
                                // letter tile when an application ships no icon
                                Rectangle {
                                    anchors.fill: parent
                                    visible: art.themed === "" && row.modelData.icon === undefined
                                    color: Theme.crimsonDeep
                                    Label { anchors.centerIn: parent; text: row.modelData.label.charAt(0).toUpperCase(); font.bold: true }
                                }
                            }
                            Label {
                                id: name
                                x: row.current ? 58 : 52
                                Behavior on x { NumberAnimation { duration: Theme.normal; easing.type: Easing.OutCubic } }
                                anchors.verticalCenter: parent.verticalCenter
                                width: Math.min(implicitWidth, row.width * 0.64)
                                elide: Text.ElideRight
                                text: row.modelData.label
                                color: row.current ? Theme.textPrimary : Theme.textSecondary
                                font.pixelSize: Theme.fontBody + 1
                                font.bold: row.current
                            }
                            Label {
                                anchors.right: parent.right
                                anchors.rightMargin: row.current ? 34 : 14
                                Behavior on anchors.rightMargin { NumberAnimation { duration: Theme.normal } }
                                anchors.verticalCenter: parent.verticalCenter
                                width: Math.max(0, row.width - 58 - name.width - 52)
                                horizontalAlignment: Text.AlignRight
                                elide: Text.ElideRight
                                text: row.modelData.sub
                                color: row.current ? Theme.textPrimary : Theme.textDim
                            }
                            Label {
                                anchors.right: parent.right
                                anchors.rightMargin: 14
                                anchors.verticalCenter: parent.verticalCenter
                                text: ">"
                                font.bold: true
                                color: Theme.crimsonBright
                                opacity: row.current ? 1 : 0
                                Behavior on opacity { NumberAnimation { duration: Theme.normal } }
                            }
                            MouseArea {
                                anchors.fill: parent
                                hoverEnabled: true
                                cursorShape: Qt.PointingHandCursor
                                onPositionChanged: root.selected = row.index
                                onClicked: root.run(row.modelData)
                            }
                        }

                        Column {
                            visible: root.results.length === 0
                            anchors.centerIn: parent
                            spacing: 10
                            Image {
                                anchors.horizontalCenter: parent.horizontalCenter
                                width: 56; height: 56
                                sourceSize.width: 112; sourceSize.height: 112
                                source: Theme.iconDir + "closure-mark.svg"
                                fillMode: Image.PreserveAspectFit
                                opacity: 0.5
                            }
                            Label {
                                anchors.horizontalCenter: parent.horizontalCenter
                                text: root.category === 3 ? "Type a command and press Enter" : "Nothing here. Try another word."
                                color: Theme.textSecondary
                            }
                        }
                    }

                    Label {
                        anchors.bottom: parent.bottom
                        text: "TAB category     ↑↓ select     ENTER run     ESC close"
                        color: Theme.textDim
                    }
                }
            }
        }
    }

    IpcHandler {
        target: "launcher"
        function toggle(): void { UiState.toggle("launcherOpen"); }
        function open(): void { if (!UiState.launcherOpen) UiState.toggle("launcherOpen"); }
        function close(): void { UiState.launcherOpen = false; }
    }
}
