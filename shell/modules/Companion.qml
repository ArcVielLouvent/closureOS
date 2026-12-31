// Closure OS — Companion: Closure herself, her drones and her pet, at the bottom right of the desktop.
//
// She breathes, the drones drift on their own, the pet wanders over now and then, and she comments on
// what the system is doing. Motion comes in short bursts so an idle desktop stays idle on the CPU,
// and everything rests while a window covers the desktop or Gaming Mode is on.
// Left click: talk.   Right click: change Act.
import QtQuick
import Quickshell
import Quickshell.Io
import Quickshell.Wayland
import qs
import qs.widgets

Scope {
    id: root

    property var manifest: ({})

    FileView {
        path: Theme.companionDir + "companion.json"
        printErrors: false
        onLoaded: {
            try {
                root.manifest = JSON.parse(text());
            } catch (e) {
                console.warn("closure companion: bad companion.json:", e);
            }
        }
    }

    readonly property var chatter: [
        "Castle-3 keeps asking when I last slept. Rude question.",
        "Need a program? Click the arrow on the dock. No charge. This time.",
        "I rewired the dock last night. You are welcome.",
        "Chocolate break. Do not tell the engineering department.",
        "Super and Space opens everything. I timed it: very fast.",
        "Drop a .exe on me... well, double-click it. I will handle Proton.",
        "Snapshots before every update. Ask me how I learned that one.",
        "Right-click the desktop if you like menus. I like menus."
    ]

    function greeting() {
        var h = new Date().getHours();
        if (h < 5)
            return "Still up, Doctor? Me too. Do not copy me.";
        if (h < 11)
            return "Morning, Doctor. Systems are warm and so is the coffee.";
        if (h < 17)
            return "Good afternoon, Doctor. What are we building?";
        if (h < 22)
            return "Evening, Doctor. Good time to tinker.";
        return "It is late, Doctor. One more thing, then rest.";
    }

    Variants {
        model: Quickshell.screens

        PanelWindow {
            id: win
            required property var modelData
            screen: modelData

            anchors { right: true; bottom: true }
            margins.right: 16
            margins.bottom: 14
            implicitWidth: 430
            implicitHeight: Math.min(540, (modelData.height > 0 ? modelData.height : 768) * 0.66)
            exclusionMode: ExclusionMode.Ignore
            aboveWindows: false
            color: "transparent"
            visible: UiState.companionShown
            WlrLayershell.namespace: "closure-companion"
            mask: Region {
                item: actor
                Region { item: pet }
                Region { item: bubble }
            }

            readonly property var info: root.manifest[Theme.acts[UiState.actIndex].key] || null
            readonly property bool covered: {
                var list = Apps.windows;
                for (var i = 0; i < list.length; i++)
                    if (list[i].maximized || list[i].fullscreen)
                        return true;
                return false;
            }
            readonly property bool lively: UiState.revealed && !covered && !SysInfo.gaming && !Theme.reducedMotion

            function say(line) {
                bubble.full = line;
                bubble.typed = 0;
                bubble.shown = true;
                typer.restart();
                hide.interval = 3500 + line.length * 45;
                hide.restart();
            }

            function poke() {
                hop.restart();
                for (var i = 0; i < drones.count; i++)
                    drones.itemAt(i).spin();
            }

            // ------------------------------------------------ what she reacts to
            property int seenRecoveries: -1
            Connections {
                target: Cardinal
                function onRecoveriesChanged() {
                    if (win.seenRecoveries >= 0 && Cardinal.recoveries > win.seenRecoveries) {
                        win.say("Patched it up. Cardinal and I make a decent team.");
                        win.poke();
                    }
                    win.seenRecoveries = Cardinal.recoveries;
                }
                function onDegradedChanged() {
                    if (Cardinal.degraded)
                        win.say("Something is off. The Cardinal panel has the details and a rollback button.");
                }
            }
            property bool warnedBattery: false
            Connections {
                target: SysInfo
                function onBatChanged() {
                    if (SysInfo.bat >= 0 && SysInfo.bat <= 15 && SysInfo.bstate !== "charging" && !win.warnedBattery) {
                        win.warnedBattery = true;
                        win.say("Battery is at " + SysInfo.bat + "%. Plug me in, please.");
                    } else if (SysInfo.bat > 25) {
                        win.warnedBattery = false;
                    }
                }
                function onGamingChanged() {
                    win.say(SysInfo.gaming ? "Gaming mode. Background work is frozen. Go win." : "Welcome back. Thawing everything.");
                }
            }

            Timer {
                interval: 2600
                running: UiState.revealed
                onTriggered: win.say(root.greeting())
            }
            Timer {
                interval: 260000
                repeat: true
                running: win.lively
                onTriggered: win.say(root.chatter[Math.floor(Math.random() * root.chatter.length)])
            }

            // ------------------------------------------------ Closure and her drones
            Item {
                id: actor
                readonly property real k: win.info ? Math.min(1.0, (win.height - 92) / win.info.h) : 1
                width: win.info ? win.info.w * k : 0
                height: win.info ? win.info.h * k : 0
                anchors.right: parent.right
                anchors.rightMargin: 24
                anchors.bottom: parent.bottom
                opacity: UiState.revealed ? 1 : 0
                Behavior on opacity { NumberAnimation { duration: Theme.slow * 2 } }
                transform: Translate { id: jump }

                Image {
                    id: body
                    anchors.fill: parent
                    source: win.info ? Theme.companionDir + win.info.body : ""
                    smooth: true
                    mipmap: true
                    asynchronous: true
                    // Idle motion moves in half-pixel steps: a frame is drawn only when she really moved (about
                    // a third of the redraws of a free-running animation, which matters on a small laptop)
                    property real swell: 0  // pixels she grows while breathing in
                    transform: Scale {
                        origin.x: body.width / 2
                        origin.y: body.height
                        yScale: body.height > 0 ? 1 + Math.round(body.swell * 2) / 2 / body.height : 1
                    }
                }

                Repeater {
                    id: drones
                    model: win.info ? win.info.drones : []
                    delegate: Image {
                        id: drone
                        required property var modelData
                        required property int index
                        x: modelData.x * actor.k + lean
                        y: modelData.y * actor.k + Math.round(drift * 2) / 2
                        width: modelData.w * actor.k
                        height: modelData.h * actor.k
                        source: Theme.companionDir + modelData.file
                        smooth: true
                        mipmap: true
                        property real drift: 0
                        property real lean: pointer.hovered ? (pointer.point.position.x - actor.width / 2) * 0.05 : 0
                        Behavior on lean { NumberAnimation { duration: Theme.slow * 2; easing.type: Easing.OutCubic } }

                        function spin() { whirl.restart(); }

                        NumberAnimation on rotation { id: whirl; running: false; from: 0; to: 360; duration: 700; easing.type: Easing.InOutBack }

                        SequentialAnimation {
                            id: float
                            PauseAnimation { duration: drone.index * 420 }
                            NumberAnimation { target: drone; property: "drift"; to: -11; duration: 1100; easing.type: Easing.InOutSine }
                            NumberAnimation { target: drone; property: "drift"; to: 5; duration: 1300; easing.type: Easing.InOutSine }
                            NumberAnimation { target: drone; property: "drift"; to: 0; duration: 800; easing.type: Easing.InOutSine }
                        }
                        Timer {
                            interval: 14000
                            repeat: true
                            running: win.lively
                            triggeredOnStart: true
                            onTriggered: float.restart()
                        }
                    }
                }

                SequentialAnimation {
                    id: breatheOnce
                    NumberAnimation { target: body; property: "swell"; to: 3.5; duration: 900; easing.type: Easing.InOutSine }
                    NumberAnimation { target: body; property: "swell"; to: 0; duration: 1100; easing.type: Easing.InOutSine }
                }
                Timer {
                    interval: 11000
                    repeat: true
                    running: win.lively
                    onTriggered: breatheOnce.restart()
                }

                SequentialAnimation {
                    id: hop
                    NumberAnimation { target: jump; property: "y"; to: -16; duration: 140; easing.type: Easing.OutQuad }
                    NumberAnimation { target: jump; property: "y"; to: 0; duration: 420; easing.type: Easing.OutBounce }
                }

                SequentialAnimation {
                    id: swapAct
                    NumberAnimation { target: actor; property: "opacity"; to: 0; duration: Theme.normal }
                    ScriptAction { script: UiState.actIndex = (UiState.actIndex + 1) % Theme.acts.length }
                    NumberAnimation { target: actor; property: "opacity"; to: 1; duration: Theme.slow }
                    ScriptAction { script: win.say(Theme.acts[UiState.actIndex].label + ". How do I look?") }
                }

                HoverHandler { id: pointer }
                MouseArea {
                    anchors.fill: parent
                    cursorShape: Qt.PointingHandCursor
                    acceptedButtons: Qt.LeftButton | Qt.RightButton
                    onClicked: mouse => {
                        if (mouse.button === Qt.RightButton) {
                            swapAct.restart();
                            return;
                        }
                        win.poke();
                        win.say(root.chatter[Math.floor(Math.random() * root.chatter.length)]);
                    }
                }
            }

            // ------------------------------------------------ the pet: hops over, sits, hops back
            Image {
                id: pet
                width: 46
                height: 46
                sourceSize.width: 92
                sourceSize.height: 92
                source: Theme.iconDir + "closure-mark.svg"
                fillMode: Image.PreserveAspectFit
                x: 26
                y: parent.height - height - 4
                opacity: UiState.revealed ? 0.95 : 0
                Behavior on opacity { NumberAnimation { duration: Theme.slow } }
                property bool facingLeft: false
                property real lift: 0
                transform: [
                    Scale { origin.x: pet.width / 2; xScale: pet.facingLeft ? -1 : 1; Behavior on xScale { NumberAnimation { duration: Theme.fast } } },
                    Translate { y: -pet.lift }
                ]

                function walk(toX) {
                    facingLeft = toX < x;
                    stroll.to = toX;
                    steps.loops = Math.max(2, Math.round(Math.abs(toX - x) / 34));
                    stroll.duration = steps.loops * 280;
                    stroll.restart();
                    steps.restart();
                }

                NumberAnimation on x { id: stroll; running: false; easing.type: Easing.Linear }
                SequentialAnimation {
                    id: steps
                    NumberAnimation { target: pet; property: "lift"; to: 14; duration: 140; easing.type: Easing.OutQuad }
                    NumberAnimation { target: pet; property: "lift"; to: 0; duration: 140; easing.type: Easing.InQuad }
                }

                Timer {
                    id: wander
                    interval: 21000
                    repeat: true
                    running: win.lively
                    property bool near: false
                    onTriggered: {
                        near = !near;
                        pet.walk(near ? Math.max(30, actor.x - 34) : 26);
                    }
                }

                MouseArea {
                    anchors.fill: parent
                    cursorShape: Qt.PointingHandCursor
                    onClicked: {
                        steps.loops = 3;
                        steps.restart();
                        win.say("Careful, it bites. Mostly cables.");
                    }
                }
            }

            // ------------------------------------------------ speech bubble
            Frame {
                id: bubble
                property bool shown: false
                property string full: ""
                property int typed: 0
                width: 232
                height: bubbleText.implicitHeight + 24
                x: Math.max(0, actor.x - width + 62)
                y: Math.max(0, actor.y + 40)
                stroke: Theme.crimson
                cutTopRight: 10
                cutBottomLeft: 10
                opacity: shown ? 1 : 0
                scale: shown ? 1 : 0.7
                transformOrigin: Item.TopRight
                visible: opacity > 0
                Behavior on opacity { NumberAnimation { duration: Theme.normal } }
                Behavior on scale { NumberAnimation { duration: Theme.slow; easing.type: Easing.OutBack } }

                // reserve the final height while the line is being typed
                Label {
                    id: bubbleText
                    x: 12
                    y: 12
                    width: parent.width - 24
                    wrapMode: Text.Wrap
                    text: bubble.full
                    color: "transparent"
                }
                Label {
                    x: 12
                    y: 12
                    width: parent.width - 24
                    wrapMode: Text.Wrap
                    text: bubble.full.substring(0, bubble.typed)
                }
                Timer {
                    id: typer
                    interval: 24
                    repeat: true
                    onTriggered: {
                        bubble.typed += 1;
                        if (bubble.typed >= bubble.full.length)
                            stop();
                    }
                }
                Timer {
                    id: hide
                    onTriggered: bubble.shown = false
                }
                MouseArea { anchors.fill: parent; onClicked: bubble.shown = false }
            }
        }
    }
}
