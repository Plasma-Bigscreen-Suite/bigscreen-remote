// Asks for one line of text. Save accepts it; so does Enter on the keyboard.
import QtQuick
import QtQuick.Controls.Basic as QQC2
import org.kde.bigscreen.ui as BigscreenUI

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
        spacing: page.app.u * 0.7

        Text {
            width: parent.width
            visible: page.help !== ""
            wrapMode: Text.Wrap
            text: page.help
            color: page.app.soft
            font.pixelSize: page.app.u * 0.85
        }
        QQC2.TextField {
            id: field
            objectName: "textEntry"
            width: parent.width
            height: page.app.u * 2.7
            leftPadding: page.app.u * 0.9
            rightPadding: page.app.u * 0.9
            verticalAlignment: TextInput.AlignVCenter
            // Text that is already there can be saved as it is, so Save starts chosen; an empty
            // box starts chosen itself, since it has to be typed in first.
            focus: page.value === ""
            text: page.value
            color: page.app.ink
            selectionColor: page.app.accent
            selectedTextColor: "white"
            font.pixelSize: page.app.u * 1.15
            inputMethodHints: Qt.ImhNoAutoUppercase | Qt.ImhNoPredictiveText
            Accessible.name: page.title
            Accessible.description: page.help
            KeyNavigation.down: saveButton
            onAccepted: page.save()

            background: Rectangle {
                radius: page.app.u * 0.45
                color: page.app.card
                border.width: field.activeFocus ? 3 : 1
                border.color: field.activeFocus ? page.app.accent : page.app.line
            }
        }
        // The on-screen keyboard takes OK while the text box is chosen, so saving needs a
        // button of its own that the remote can move to.
        // OK comes from the library's button: Return and Enter through its Enter key handler,
        // Space and Select through Qt's own button keys. Adding a handler would save twice.
        BigscreenUI.Button {
            id: saveButton
            objectName: "saveText"
            width: page.app.u * 8
            height: page.app.u * 2.4
            // The paddings Qt's Basic button had, so the label sits where it did.
            topPadding: 6
            bottomPadding: 6
            leftPadding: 8
            rightPadding: 8
            text: "Save"
            Accessible.name: text
            Accessible.role: Accessible.Button
            focus: page.value !== ""
            KeyNavigation.up: field
            onClicked: page.save()

            background: Rectangle {
                radius: page.app.u * 0.45
                color: page.app.card
                border.width: 1
                border.color: page.app.line
                Rectangle {
                    anchors.fill: parent
                    radius: parent.radius
                    opacity: saveButton.activeFocus ? 1 : 0
                    gradient: Gradient {
                        orientation: Gradient.Horizontal
                        GradientStop { position: 0; color: page.app.accent }
                        GradientStop { position: 1; color: page.app.accentDeep }
                    }
                    Behavior on opacity { NumberAnimation { duration: 110 } }
                }
            }
            contentItem: Text {
                text: saveButton.text
                textFormat: Text.PlainText
                horizontalAlignment: Text.AlignHCenter
                verticalAlignment: Text.AlignVCenter
                color: saveButton.activeFocus ? "white" : page.app.ink
                font.pixelSize: page.app.u * 1.05
                font.weight: Font.Medium
            }
        }
    }
}
