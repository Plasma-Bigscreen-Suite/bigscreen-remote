// Asks for one line of text. Save accepts it; so does Enter on the keyboard.
import QtQuick
import QtQuick.Controls as QQC2

Page {
    id: page

    property string value: ""
    property string help: ""
    property var accept: null

    hint: "Save: keep this text    Up: change the text    Back: cancel"

    function save() {
        if (page.accept)
            page.accept(field.text);
    }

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
            // Text that is already there can be saved as it is, so Save starts chosen; an empty
            // box starts chosen itself, since it has to be typed in first.
            focus: page.value === ""
            text: page.value
            font.pixelSize: page.app.u * 1.2
            inputMethodHints: Qt.ImhNoAutoUppercase | Qt.ImhNoPredictiveText
            KeyNavigation.down: saveButton
            onAccepted: page.save()
        }
        // The on-screen keyboard takes OK while the text box is chosen, so saving needs a
        // button of its own that the remote can move to.
        Rectangle {
            id: saveButton
            width: page.app.u * 9
            height: page.app.u * 2.3
            radius: page.app.u * 0.3
            focus: page.value !== ""
            color: activeFocus ? "#2f7fd6" : "#1c232b"
            KeyNavigation.up: field
            Keys.onReturnPressed: page.save()
            Keys.onEnterPressed: page.save()
            Keys.onSpacePressed: page.save()

            Text {
                anchors.centerIn: parent
                text: "Save"
                color: "white"
                font.pixelSize: page.app.u * 1.1
            }
            MouseArea {
                anchors.fill: parent
                onClicked: page.save()
            }
        }
    }
}
