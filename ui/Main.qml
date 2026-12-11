// Remote Settings: change what the remote's buttons do, from the couch.
// Run with: qml6 Main.qml
//
// This file uses Qt Quick only. The pages are in App.qml, which needs KDE Bigscreen UI
// (org.kde.bigscreen.ui); when that cannot be loaded, the window says so instead.
//
//   --page lights|timing|about|button:NAME[:ROW]|action:NAME[:SLOT]|overlay:NAME[:SLOT]|add
//   --shot FILE      draw the window to FILE and quit
//   --self-test      quit at once: status 0 if the pages load, 1 if they do not
import QtQuick
import QtQuick.Window

Window {
    id: window

    // Everything is sized from this, so the text stays readable from across the room.
    readonly property int u: Math.max(16, Math.round(height / 28))
    readonly property alias backend: backend
    readonly property var args: Qt.application.arguments
    readonly property string shot: args.indexOf("--shot") >= 0 ? args[args.indexOf("--shot") + 1] : ""
    readonly property string startPage: args.indexOf("--page") >= 0 ? args[args.indexOf("--page") + 1] : ""
    readonly property bool selfTest: args.indexOf("--self-test") >= 0

    // The colours every page draws with.
    readonly property color ink: "#f2f5f9"
    readonly property color soft: "#93a1b3"
    readonly property color card: "#18202c"
    readonly property color line: "#2a3647"
    readonly property color accent: "#4a94ff"
    readonly property color accentDeep: "#2f6fe0"
    readonly property color alarm: "#ff8a80"

    title: "Remote Settings"
    color: "#0c1017"
    width: 1920
    height: 1080
    visible: true
    visibility: shot || selfTest ? Window.Windowed : Window.FullScreen

    function quit() {
        Qt.quit();
    }

    Backend {
        id: backend
    }

    Rectangle {
        anchors.fill: parent
        gradient: Gradient {
            GradientStop { position: 0; color: "#162030" }
            GradientStop { position: 0.6; color: "#0e131b" }
            GradientStop { position: 1; color: "#0a0d12" }
        }
    }

    Loader {
        id: pages
        anchors.fill: parent
        focus: true
        Component.onCompleted: setSource("App.qml", { shell: window })
        onStatusChanged: {
            if (status !== Loader.Error)
                return;
            const reason = Qt.createComponent("App.qml").errorString().trim().replace(/\s*\n\s*/g, "; ");
            console.error("Remote Settings cannot open: KDE Bigscreen UI (org.kde.bigscreen.ui) is missing or does not fit. The remote itself keeps working. Run: bigscreen-suite doctor.", reason);
        }
    }

    // Shown instead of the pages when they cannot be loaded. Qt Quick only, drawn like a page.
    Page {
        id: problem
        objectName: "missingModule"
        anchors.fill: parent
        visible: pages.status === Loader.Error
        focus: visible
        app: window
        title: "Remote Settings cannot open"
        hint: "OK: close    Back: close"
        onVisibleChanged: if (visible) forceActiveFocus()
        Keys.onPressed: event => {
            if ([Qt.Key_Return, Qt.Key_Enter, Qt.Key_Select, Qt.Key_Space, Qt.Key_Escape, Qt.Key_Back].includes(event.key)) {
                event.accepted = true;
                window.close();
            }
        }

        Text {
            width: parent.width
            wrapMode: Text.Wrap
            text: "It needs KDE Bigscreen UI (org.kde.bigscreen.ui), which is not installed or does not fit this version of Qt. The remote itself keeps working.\n\nTo see what to install, run this in a terminal on this computer:\nbigscreen-suite doctor"
            color: window.soft
            font.pixelSize: window.u * 0.95
        }
    }

    Timer {
        interval: 0
        running: window.selfTest
        onTriggered: Qt.exit(pages.status === Loader.Ready ? 0 : 1)
    }
    Timer {
        interval: 2500
        running: window.shot !== ""
        onTriggered: window.contentItem.grabToImage(result => {
            result.saveToFile(window.shot);
            Qt.quit();
        })
    }
}
