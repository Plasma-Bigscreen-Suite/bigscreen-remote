// A full-screen page: a heading, the content in a centred column, and a line of help.
// Back or Escape leaves it.
import QtQuick

FocusScope {
    id: page

    property var app
    property string title: ""
    // A short label shown beside the title, such as the key a button is on.
    property string badge: ""
    // "Key: what it does" pairs, three spaces or more apart, are drawn as key caps.
    property string hint: "OK: choose    Back: go back"
    default property alias content: body.data

    readonly property string trouble: !app.backend.reachable ? "Bigscreen Remote is not running. Start it, then open this again." : (app.backend.problem || app.backend.state.error || "")
    readonly property var hints: {
        const pairs = hint.split(/\s{3,}/).map(part => part.match(/^(\w+): (.+)$/));
        return pairs.every(pair => pair) ? pairs.map(pair => ({ key: pair[1], does: pair[2] })) : [];
    }

    Keys.onPressed: event => {
        if (event.key === Qt.Key_Escape || event.key === Qt.Key_Back) {
            app.goBack();
            event.accepted = true;
        }
    }

    Item {
        id: frame
        width: Math.min(parent.width - app.u * 6, app.u * 36)
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.top: parent.top
        anchors.topMargin: app.u * 1.6
        anchors.bottom: parent.bottom
        anchors.bottomMargin: app.u * 1.1

        Text {
            id: eyebrow
            text: "REMOTE SETTINGS"
            color: app.accent
            font.pixelSize: app.u * 0.6
            font.bold: true
            font.letterSpacing: app.u * 0.12
        }

        Row {
            id: heading
            anchors.top: eyebrow.bottom
            anchors.topMargin: app.u * 0.25
            spacing: app.u * 0.7

            Text {
                width: Math.min(implicitWidth, frame.width - (pill.visible ? pill.width + heading.spacing : 0))
                text: page.title
                color: app.ink
                font.pixelSize: app.u * 1.7
                font.weight: Font.DemiBold
                elide: Text.ElideRight
            }
            Rectangle {
                id: pill
                visible: page.badge !== ""
                anchors.verticalCenter: parent.verticalCenter
                width: pillText.implicitWidth + app.u * 1.1
                height: app.u * 1.25
                radius: height / 2
                color: app.line

                Text {
                    id: pillText
                    anchors.centerIn: parent
                    text: page.badge
                    color: app.soft
                    font.pixelSize: app.u * 0.65
                    font.bold: true
                    font.letterSpacing: app.u * 0.04
                }
            }
        }

        Item {
            id: body
            anchors.top: heading.bottom
            anchors.topMargin: app.u * 0.9
            anchors.bottom: footer.top
            anchors.bottomMargin: app.u * 0.6
            width: parent.width
        }

        Item {
            id: footer
            anchors.bottom: parent.bottom
            width: parent.width
            height: Math.max(app.u * 1.3, words.visible ? words.implicitHeight : 0)

            Text {
                id: words
                visible: page.trouble !== "" || page.hints.length === 0
                anchors.verticalCenter: parent.verticalCenter
                width: parent.width
                wrapMode: Text.Wrap
                text: page.trouble || page.hint
                color: page.trouble ? app.alarm : app.soft
                font.pixelSize: app.u * 0.75
            }
            Row {
                visible: !words.visible
                anchors.verticalCenter: parent.verticalCenter
                spacing: app.u * 1.4

                Repeater {
                    model: page.hints

                    Row {
                        id: pair

                        required property var modelData

                        spacing: app.u * 0.45

                        Rectangle {
                            anchors.verticalCenter: parent.verticalCenter
                            width: cap.implicitWidth + app.u * 0.8
                            height: app.u * 1.2
                            radius: app.u * 0.28
                            color: app.card
                            border.width: 1
                            border.color: app.line

                            Text {
                                id: cap
                                anchors.centerIn: parent
                                text: pair.modelData.key
                                color: app.ink
                                font.pixelSize: app.u * 0.62
                                font.bold: true
                            }
                        }
                        Text {
                            anchors.verticalCenter: parent.verticalCenter
                            text: pair.modelData.does
                            color: app.soft
                            font.pixelSize: app.u * 0.72
                        }
                    }
                }
            }
        }
    }
}
