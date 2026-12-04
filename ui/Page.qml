// A full-screen page: a title, the content, and a line of help. Back or Escape leaves it.
import QtQuick

FocusScope {
    id: page

    property var app
    property string title: ""
    property string hint: "OK: choose    Back: go back"
    default property alias content: body.data

    Keys.onPressed: event => {
        if (event.key === Qt.Key_Escape || event.key === Qt.Key_Back) {
            app.goBack();
            event.accepted = true;
        }
    }

    Text {
        id: heading
        x: app.u * 2
        y: app.u * 1.2
        width: parent.width - app.u * 4
        text: page.title
        color: "white"
        font.pixelSize: app.u * 1.6
        font.bold: true
        elide: Text.ElideRight
    }

    Item {
        id: body
        anchors.top: heading.bottom
        anchors.topMargin: app.u * 0.8
        anchors.bottom: footer.top
        anchors.bottomMargin: app.u * 0.5
        x: app.u * 2
        width: parent.width - app.u * 4
    }

    Text {
        id: footer
        x: app.u * 2
        y: parent.height - height - app.u
        width: parent.width - app.u * 4
        wrapMode: Text.Wrap
        text: app.backend.reachable ? (app.backend.problem || app.backend.state.error || page.hint) : "Bigscreen Remote is not running. Start it, then open this again."
        color: (app.backend.problem || app.backend.state.error || !app.backend.reachable) ? "#ff8a80" : "#9aa7b4"
        font.pixelSize: app.u * 0.8
    }
}
