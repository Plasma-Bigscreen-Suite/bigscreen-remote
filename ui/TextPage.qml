// Asks for one line of text. OK accepts it.
import QtQuick
import QtQuick.Controls as QQC2

Page {
    id: page

    property string value: ""
    property string help: ""
    property var accept: null

    hint: "OK: save    Back: cancel"

    Column {
        anchors.fill: parent
        spacing: page.app.u * 0.6

        Text {
            width: parent.width
            wrapMode: Text.Wrap
            text: page.help
            color: "#c7d0d9"
            font.pixelSize: page.app.u * 0.9
        }
        QQC2.TextField {
            id: field
            width: parent.width
            focus: true
            text: page.value
            font.pixelSize: page.app.u * 1.2
            inputMethodHints: Qt.ImhNoAutoUppercase | Qt.ImhNoPredictiveText
            onAccepted: {
                if (page.accept)
                    page.accept(text);
            }
        }
    }
}
