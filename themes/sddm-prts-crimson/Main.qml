// Closure OS — SDDM theme "PRTS-Crimson" (Qt6). Phase 4: authentication before the Desktop UI.
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Rectangle {
    id: root
    width: 1366
    height: 768
    color: "#000000"

    readonly property color accent: config.accent ? config.accent : "#e60026"
    readonly property color accentBright: config.accentBright ? config.accentBright : "#ff1a3c"
    readonly property color panelColor: config.panel ? config.panel : "#0b0b0b"
    readonly property color textPrimary: config.textPrimary ? config.textPrimary : "#ffffff"
    readonly property color textSecondary: config.textSecondary ? config.textSecondary : "#a0a0a0"
    readonly property string monoFont: "JetBrains Mono"
    readonly property real unit: Math.max(0.75, height / 768)

    property int userIndex: userModel.lastIndex >= 0 ? userModel.lastIndex : 0
    property int sessionIndex: sessionModel.lastIndex >= 0 ? sessionModel.lastIndex : 0
    property bool busy: false
    property string failMessage: ""

    function currentUserName() {
        if (userModel.count <= 0)
            return "";
        return userModel.data(userModel.index(userIndex, 0), Qt.UserRole + 1);
    }
    function currentRealName() {
        if (userModel.count <= 0)
            return "";
        var real = userModel.data(userModel.index(userIndex, 0), Qt.UserRole + 2);
        return (real && real.length > 0) ? real : currentUserName();
    }
    function attemptLogin() {
        if (busy || password.text.length === 0 || userModel.count <= 0)
            return;
        busy = true;
        failMessage = "";
        sddm.login(currentUserName(), password.text, sessionIndex);
    }

    Connections {
        target: sddm
        function onLoginFailed() {
            root.busy = false;
            root.failMessage = "ACCESS DENIED // wrong password";
            password.text = "";
            password.forceActiveFocus();
            shake.restart();
        }
        function onLoginSucceeded() {
            root.failMessage = "";
            fadeOut.start();
        }
    }

    // ------------------------------------------------------------------ background and character
    Image {
        id: background
        anchors.fill: parent
        source: config.background ? config.background : "background.png"
        fillMode: Image.PreserveAspectCrop
        asynchronous: true
        smooth: true
    }

    Rectangle {
        anchors.fill: parent
        gradient: Gradient {
            orientation: Gradient.Horizontal
            GradientStop { position: 0.0; color: "#99000000" }
            GradientStop { position: 0.55; color: "#44000000" }
            GradientStop { position: 1.0; color: "#00000000" }
        }
    }

    Image {
        id: sprite
        source: config.sprite ? config.sprite : "sprite.png"
        asynchronous: true
        smooth: true
        height: root.height * 0.72
        width: implicitHeight > 0 ? height * implicitWidth / implicitHeight : 0
        fillMode: Image.PreserveAspectFit
        anchors.right: parent.right
        anchors.rightMargin: root.width * 0.07
        anchors.bottom: parent.bottom
        anchors.bottomMargin: root.height * 0.07
        opacity: status === Image.Ready ? 1.0 : 0.0
        Behavior on opacity { NumberAnimation { duration: 600 } }
    }

    // ------------------------------------------------------------------ header
    Row {
        id: header
        anchors.left: parent.left
        anchors.top: parent.top
        anchors.margins: 28 * root.unit
        spacing: 14 * root.unit

        Image {
            source: config.emblem ? config.emblem : "emblem.png"
            height: 44 * root.unit
            fillMode: Image.PreserveAspectFit
            smooth: true
        }
        Column {
            anchors.verticalCenter: parent.verticalCenter
            Text {
                text: "CLOSURE OS"
                color: root.textPrimary
                font.family: root.monoFont
                font.pixelSize: 20 * root.unit
                font.bold: true
                font.letterSpacing: 3
            }
            Text {
                text: "PRTS-CRIMSON // AUTHENTICATION"
                color: root.accent
                font.family: root.monoFont
                font.pixelSize: 11 * root.unit
                font.letterSpacing: 2
            }
        }
    }

    Column {
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.margins: 28 * root.unit
        spacing: 2
        Text {
            id: clockText
            anchors.right: parent.right
            color: root.textPrimary
            font.family: root.monoFont
            font.pixelSize: 34 * root.unit
            text: Qt.formatTime(new Date(), "hh:mm")
        }
        Text {
            id: dateText
            anchors.right: parent.right
            color: root.textSecondary
            font.family: root.monoFont
            font.pixelSize: 12 * root.unit
            text: Qt.formatDate(new Date(), "dddd, dd MMMM yyyy").toUpperCase()
        }
        Timer {
            interval: 1000
            running: true
            repeat: true
            onTriggered: {
                clockText.text = Qt.formatTime(new Date(), "hh:mm");
                dateText.text = Qt.formatDate(new Date(), "dddd, dd MMMM yyyy").toUpperCase();
            }
        }
    }

    // ------------------------------------------------------------------ authentication panel
    Item {
        id: card
        width: Math.min(root.width * 0.34, 440 * root.unit)
        height: 286 * root.unit
        anchors.left: parent.left
        anchors.leftMargin: root.width * 0.10
        anchors.verticalCenter: parent.verticalCenter

        SequentialAnimation {
            id: shake
            PropertyAnimation { target: card; property: "anchors.leftMargin"; to: root.width * 0.10 + 14; duration: 50 }
            PropertyAnimation { target: card; property: "anchors.leftMargin"; to: root.width * 0.10 - 14; duration: 80 }
            PropertyAnimation { target: card; property: "anchors.leftMargin"; to: root.width * 0.10; duration: 50 }
        }

        Rectangle {
            anchors.fill: parent
            color: root.panelColor
            opacity: 0.92
            border.color: root.accent
            border.width: 1
        }
        // sharp corner accents (top-left and bottom-right)
        Rectangle { x: -1; y: -1; width: 34 * root.unit; height: 3; color: root.accentBright }
        Rectangle { x: -1; y: -1; width: 3; height: 34 * root.unit; color: root.accentBright }
        Rectangle { x: card.width - 34 * root.unit + 1; y: card.height - 2; width: 34 * root.unit; height: 3; color: root.accentBright }
        Rectangle { x: card.width - 2; y: card.height - 34 * root.unit + 1; width: 3; height: 34 * root.unit; color: root.accentBright }

        ColumnLayout {
            anchors.fill: parent
            anchors.margins: 26 * root.unit
            spacing: 14 * root.unit

            Text {
                text: "// OPERATOR IDENTIFICATION"
                color: root.textSecondary
                font.family: root.monoFont
                font.pixelSize: 11 * root.unit
                font.letterSpacing: 2
            }

            RowLayout {
                Layout.fillWidth: true
                spacing: 10 * root.unit

                Button {
                    visible: userModel.count > 1
                    text: "<"
                    flat: true
                    contentItem: Text {
                        text: parent.text
                        color: root.accent
                        font.family: root.monoFont
                        font.pixelSize: 20 * root.unit
                        horizontalAlignment: Text.AlignHCenter
                    }
                    background: Item {}
                    onClicked: root.userIndex = (root.userIndex + userModel.count - 1) % userModel.count
                }
                Text {
                    Layout.fillWidth: true
                    text: root.currentRealName()
                    color: root.textPrimary
                    font.family: root.monoFont
                    font.pixelSize: 26 * root.unit
                    font.bold: true
                    elide: Text.ElideRight
                    horizontalAlignment: userModel.count > 1 ? Text.AlignHCenter : Text.AlignLeft
                }
                Button {
                    visible: userModel.count > 1
                    text: ">"
                    flat: true
                    contentItem: Text {
                        text: parent.text
                        color: root.accent
                        font.family: root.monoFont
                        font.pixelSize: 20 * root.unit
                        horizontalAlignment: Text.AlignHCenter
                    }
                    background: Item {}
                    onClicked: root.userIndex = (root.userIndex + 1) % userModel.count
                }
            }

            TextField {
                id: password
                Layout.fillWidth: true
                Layout.preferredHeight: 46 * root.unit
                echoMode: TextInput.Password
                passwordCharacter: "\u25A0"
                placeholderText: "PASSWORD / PIN"
                placeholderTextColor: "#6a6a70"
                color: root.textPrimary
                font.family: root.monoFont
                font.pixelSize: 16 * root.unit
                enabled: !root.busy
                selectByMouse: true
                leftPadding: 14 * root.unit
                background: Rectangle {
                    color: "#000000"
                    border.color: password.activeFocus ? root.accentBright : "#34343a"
                    border.width: password.activeFocus ? 2 : 1
                }
                Keys.onReturnPressed: root.attemptLogin()
                Keys.onEnterPressed: root.attemptLogin()
                Component.onCompleted: forceActiveFocus()
            }

            Text {
                Layout.fillWidth: true
                text: root.failMessage.length > 0 ? root.failMessage : (keyboard.capsLock ? "CAPS LOCK ON" : " ")
                color: root.failMessage.length > 0 ? root.accentBright : root.textSecondary
                font.family: root.monoFont
                font.pixelSize: 11 * root.unit
                font.letterSpacing: 1
            }

            Button {
                id: loginButton
                Layout.fillWidth: true
                Layout.preferredHeight: 46 * root.unit
                enabled: !root.busy && password.text.length > 0
                text: root.busy ? "VERIFYING..." : "LOG IN  >_"
                contentItem: Text {
                    text: loginButton.text
                    color: "#ffffff"
                    font.family: root.monoFont
                    font.pixelSize: 15 * root.unit
                    font.bold: true
                    font.letterSpacing: 3
                    horizontalAlignment: Text.AlignHCenter
                    verticalAlignment: Text.AlignVCenter
                }
                background: Rectangle {
                    color: !loginButton.enabled ? "#3a0a14" : (loginButton.down ? "#a00019" : (loginButton.hovered ? root.accentBright : root.accent))
                }
                onClicked: root.attemptLogin()
            }

            Item { Layout.fillHeight: true }
        }
    }

    // ------------------------------------------------------------------ bottom bar: session and power
    Row {
        anchors.left: parent.left
        anchors.bottom: parent.bottom
        anchors.margins: 28 * root.unit
        spacing: 18 * root.unit

        Text {
            anchors.verticalCenter: parent.verticalCenter
            text: "HOST " + (config.hostName ? config.hostName : "CLOSURE-OS")
            color: root.textSecondary
            font.family: root.monoFont
            font.pixelSize: 11 * root.unit
            font.letterSpacing: 2
        }
        Text {
            anchors.verticalCenter: parent.verticalCenter
            text: sessionModel.count > 0 ? "SESSION " + sessionModel.data(sessionModel.index(root.sessionIndex, 0), Qt.DisplayRole).toString().toUpperCase() : ""
            color: root.textSecondary
            font.family: root.monoFont
            font.pixelSize: 11 * root.unit
            font.letterSpacing: 2
            MouseArea {
                anchors.fill: parent
                enabled: sessionModel.count > 1
                onClicked: root.sessionIndex = (root.sessionIndex + 1) % sessionModel.count
            }
        }
    }

    Row {
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        anchors.margins: 28 * root.unit
        spacing: 12 * root.unit

        Repeater {
            model: [
                { label: "RESTART", visible: sddm.canReboot, act: 0 },
                { label: "SHUT DOWN", visible: sddm.canPowerOff, act: 1 }
            ]
            delegate: Button {
                visible: modelData.visible
                text: modelData.label
                contentItem: Text {
                    text: parent.text
                    color: parent.hovered ? "#ffffff" : root.textSecondary
                    font.family: root.monoFont
                    font.pixelSize: 11 * root.unit
                    font.letterSpacing: 2
                    horizontalAlignment: Text.AlignHCenter
                }
                background: Rectangle {
                    color: "transparent"
                    border.color: parent.hovered ? root.accentBright : "#34343a"
                    border.width: 1
                }
                onClicked: modelData.act === 0 ? sddm.reboot() : sddm.powerOff()
            }
        }
    }

    // ------------------------------------------------------------------ transition to the Desktop UI (phase 5)
    Rectangle {
        id: blackout
        anchors.fill: parent
        color: "#000000"
        opacity: 0
        NumberAnimation on opacity { id: fadeOut; running: false; to: 1; duration: 350 }
    }
}
