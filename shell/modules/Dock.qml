// Closure OS — left dock. Slides in, magnifies under the pointer, shows a sliding label,
// marks running programs and pulses while a program is still starting.
import QtQuick
import Quickshell
import Quickshell.Io
import Quickshell.Wayland
import qs
import qs.widgets

Scope {
    id: root

    readonly property var items: [
        { id: "apps", icon: "apps.svg", tip: "Applications", sub: "Super + Space" },
        { id: "terminal", icon: "terminal.svg", tip: "Terminal", sub: "Super + Return", cmd: ["alacritty"], match: "^alacritty$" },
        { id: "browser", icon: "browser.svg", tip: "Browser", sub: "9 isolated profiles", match: "chrom|firefox",
          cmd: ["python3", Theme.libDir + "/ui/chrome_profile_manager.py", "--launch", "profile-1"] },
        { id: "files", icon: "files.svg", tip: "Files", sub: "Super + E", cmd: ["pcmanfm"], match: "pcmanfm" },
        { id: "code", icon: "code.svg", tip: "VS Code", sub: "Super + C", cmd: ["code"], match: "^code" },
        { id: "store", icon: "store.svg", tip: "Install apps", sub: "Linux and Windows", tab: "packages" },
        { id: "settings", icon: "settings.svg", tip: "Control Hub", sub: "Super + I", tab: "monitor", match: "closure-control-hub|closure_app_hub" },
        { id: "power", icon: "power.svg", tip: "Power", sub: "Lock, restart, shut down" }
    ]

    function activate(item, button) {
        if (item.id === "apps")
            UiState.toggle("launcherOpen");
        else if (item.id === "power")
            UiState.toggle("powerOpen");
        else if (item.tab) {
            var w = item.tab === "monitor" ? Apps.find(item.match) : null;
            if (w)
                w.activate();
            else
                Apps.hub(item.tab);
        } else if (button === Qt.MiddleButton)
            Apps.launch(item.tip, item.cmd, item.id);
        else
            Apps.open(item.tip, item.cmd, item.id, item.match);
    }

    Variants {
        model: Quickshell.screens

        PanelWindow {
            id: win
            required property var modelData
            screen: modelData

            property int hoveredIndex: -1

            anchors.left: true
            implicitWidth: 280
            implicitHeight: column.implicitHeight + 36
            exclusiveZone: Theme.dockWidth + Theme.gap
            color: "transparent"
            WlrLayershell.namespace: "closure-dock"
            mask: Region { item: body }

            Frame {
                id: body
                width: Theme.dockWidth
                height: parent.height
                x: UiState.revealed ? 0 : -width - 4
                cutTopRight: Theme.chamfer
                cutBottomRight: Theme.chamfer
                cutBottomLeft: 0
                Behavior on x { NumberAnimation { duration: Theme.slow; easing.type: Easing.OutCubic } }

                Column {
                    id: column
                    anchors.centerIn: parent
                    spacing: 4

                    // Closure's pet: opens the applications palette
                    Press {
                        width: 50
                        height: 52
                        onClicked: UiState.toggle("launcherOpen")
                        Image {
                            id: emblem
                            anchors.centerIn: parent
                            source: Theme.iconDir + "closure-emblem.svg"
                            sourceSize.height: 72
                            height: 36
                            width: 36
                            mipmap: true
                            rotation: parent.parent.hovered ? -8 : 0
                            Behavior on rotation { NumberAnimation { duration: Theme.normal; easing.type: Easing.OutBack; easing.overshoot: 3 } }
                        }
                    }

                    Rectangle { width: 40; height: 1; color: Theme.line; anchors.horizontalCenter: parent.horizontalCenter }

                    Repeater {
                        model: root.items

                        delegate: Item {
                            id: cell
                            required property var modelData
                            required property int index
                            readonly property bool running: Apps.windows.length >= 0 && Apps.find(modelData.match) !== null
                            readonly property bool starting: Apps.launching !== "" && Apps.launchingId === modelData.id
                            readonly property bool focused: {
                                var t = ToplevelManager.activeToplevel;
                                return !!(t && modelData.match && new RegExp(modelData.match, "i").test(t.appId));
                            }
                            width: 50
                            height: 46

                            Press {
                                anchors.fill: parent
                                active: cell.modelData.id === "power" && UiState.powerOpen
                                onClicked: mouse => root.activate(cell.modelData, mouse.button)
                                onHoveredChanged: {
                                    if (hovered)
                                        win.hoveredIndex = cell.index;
                                    else if (win.hoveredIndex === cell.index)
                                        win.hoveredIndex = -1;
                                }

                                Glyph {
                                    id: glyph
                                    anchors.centerIn: parent
                                    name: cell.modelData.icon
                                    size: Theme.dockIcon
                                    // neighbours of the hovered icon swell a little too
                                    scale: win.hoveredIndex === cell.index ? 1.22
                                         : (Math.abs(win.hoveredIndex - cell.index) === 1 && win.hoveredIndex >= 0 ? 1.08 : 1.0)
                                    Behavior on scale { NumberAnimation { duration: Theme.normal; easing.type: Easing.OutBack } }

                                    SequentialAnimation on anchors.verticalCenterOffset {
                                        running: cell.starting
                                        loops: Animation.Infinite
                                        alwaysRunToEnd: true
                                        NumberAnimation { to: -8; duration: 260; easing.type: Easing.OutQuad }
                                        NumberAnimation { to: 0; duration: 320; easing.type: Easing.OutBounce }
                                    }
                                }
                            }

                            // running / focused marker
                            Rectangle {
                                x: -6
                                anchors.verticalCenter: parent.verticalCenter
                                width: 3
                                height: cell.focused ? 26 : (cell.running ? 10 : (win.hoveredIndex === cell.index ? 18 : 0))
                                color: cell.focused || win.hoveredIndex === cell.index ? Theme.crimsonBright : Theme.textSecondary
                                Behavior on height { NumberAnimation { duration: Theme.normal; easing.type: Easing.OutBack } }
                                Behavior on color { ColorAnimation { duration: Theme.normal } }
                            }
                        }
                    }
                }
            }

            // Label that slides out next to the hovered icon
            Frame {
                id: tip
                readonly property var item: win.hoveredIndex >= 0 ? root.items[win.hoveredIndex] : null
                property var shown: null
                onItemChanged: if (item) shown = item
                x: Theme.dockWidth + (item ? 12 : 2)
                // apps start below the emblem (52) and the divider (1), each 46 high with 4 spacing
                y: column.y + 65 + Math.max(0, win.hoveredIndex) * 50
                width: Math.max(tipTitle.implicitWidth, tipSub.implicitWidth) + 30
                height: 38
                opacity: item ? 1 : 0
                visible: opacity > 0
                cutTopRight: 9
                cutBottomLeft: 9
                accent: false
                Behavior on x { NumberAnimation { duration: Theme.normal; easing.type: Easing.OutCubic } }
                Behavior on y { enabled: tip.opacity > 0.5; NumberAnimation { duration: Theme.fast; easing.type: Easing.OutCubic } }
                Behavior on opacity { NumberAnimation { duration: Theme.fast } }

                Column {
                    anchors.left: parent.left
                    anchors.leftMargin: 14
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: 1
                    Label { id: tipTitle; text: tip.shown ? tip.shown.tip : ""; font.bold: true }
                    Label { id: tipSub; text: tip.shown ? tip.shown.sub : ""; color: Theme.textDim; font.pixelSize: Theme.fontTiny + 1 }
                }
            }
        }
    }

    IpcHandler {
        target: "power"
        function toggle(): void { UiState.toggle("powerOpen"); }
        function close(): void { UiState.powerOpen = false; }
    }
}
