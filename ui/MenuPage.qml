// A page that is a list of large rows. `entries` is a list of
// { title, detail, note, section, danger, enabled, run }: `run` is called when the row is
// chosen, `section` puts a small heading above the row, `danger` marks a row that removes things.
import QtQuick

Page {
    id: page

    property var entries: []
    property int startIndex: 0

    Component.onCompleted: Qt.callLater(() => list.currentIndex = Math.min(startIndex, entries.length - 1))

    onEntriesChanged: {
        const index = Math.min(list.currentIndex, entries.length - 1);
        Qt.callLater(() => list.currentIndex = Math.max(0, index));
    }

    ListView {
        id: list
        anchors.fill: parent
        anchors.rightMargin: -page.app.u * 0.9  // room for the scroll bar, outside the column
        focus: true
        clip: true
        model: page.entries.length
        spacing: page.app.u * 0.3
        keyNavigationWraps: false
        highlightMoveDuration: 0
        preferredHighlightBegin: height * 0.3
        preferredHighlightEnd: height * 0.7
        highlightRangeMode: ListView.ApplyRange

        delegate: Item {
            id: row

            required property int index
            readonly property var entry: page.entries[index] || ({})
            readonly property bool current: ListView.isCurrentItem
            readonly property bool usable: entry.enabled !== false
            readonly property color titleColor: current ? "white" : (entry.danger ? page.app.alarm : page.app.ink)

            width: list.width - page.app.u * 0.9
            height: caption.height + card.height

            function choose() {
                if (usable && entry.run)
                    entry.run();
            }

            Keys.onReturnPressed: choose()
            Keys.onEnterPressed: choose()
            Keys.onSpacePressed: choose()

            Text {
                id: caption
                visible: !!row.entry.section
                x: page.app.u * 0.2
                height: visible ? page.app.u * (row.index === 0 ? 1.1 : 1.9) : 0
                verticalAlignment: Text.AlignBottom
                bottomPadding: page.app.u * 0.35
                text: (row.entry.section || "").toUpperCase()
                color: page.app.soft
                font.pixelSize: page.app.u * 0.58
                font.bold: true
                font.letterSpacing: page.app.u * 0.1
            }

            Rectangle {
                id: card
                y: caption.height
                width: parent.width
                height: page.app.u * (row.entry.detail ? 3.2 : 2.4)
                radius: page.app.u * 0.45
                color: page.app.card
                border.width: 1
                border.color: page.app.line
                opacity: row.usable ? 1 : 0.5

                Rectangle {
                    anchors.fill: parent
                    radius: parent.radius
                    opacity: row.current ? 1 : 0
                    gradient: Gradient {
                        orientation: Gradient.Horizontal
                        GradientStop { position: 0; color: page.app.accent }
                        GradientStop { position: 1; color: page.app.accentDeep }
                    }

                    Behavior on opacity {
                        NumberAnimation { duration: 110 }
                    }
                }

                MouseArea {
                    anchors.fill: parent
                    onClicked: {
                        list.currentIndex = row.index;
                        row.choose();
                    }
                }

                Column {
                    anchors.verticalCenter: parent.verticalCenter
                    x: page.app.u * 1.0
                    width: parent.width - x - side.width - page.app.u * 1.6
                    spacing: page.app.u * 0.12

                    Text {
                        width: parent.width
                        text: row.entry.title || ""
                        color: row.titleColor
                        font.pixelSize: page.app.u * 1.05
                        font.weight: Font.Medium
                        elide: Text.ElideRight
                    }
                    Text {
                        width: parent.width
                        visible: !!row.entry.detail
                        text: row.entry.detail || ""
                        color: row.current ? "#e6f0ff" : page.app.soft
                        font.pixelSize: page.app.u * 0.75
                        elide: Text.ElideRight
                    }
                }
                Row {
                    id: side
                    anchors.verticalCenter: parent.verticalCenter
                    anchors.right: parent.right
                    anchors.rightMargin: page.app.u * 0.9
                    spacing: page.app.u * 0.6

                    Rectangle {
                        visible: !!row.entry.note
                        anchors.verticalCenter: parent.verticalCenter
                        width: note.implicitWidth + page.app.u * 0.9
                        height: page.app.u * 1.15
                        radius: height / 2
                        color: row.current ? "#33ffffff" : page.app.line

                        Text {
                            id: note
                            anchors.centerIn: parent
                            text: row.entry.note || ""
                            color: row.current ? "white" : page.app.soft
                            font.pixelSize: page.app.u * 0.62
                            font.bold: true
                        }
                    }
                    Text {
                        anchors.verticalCenter: parent.verticalCenter
                        visible: row.usable
                        text: "›"
                        color: row.current ? "white" : page.app.line
                        font.pixelSize: page.app.u * 1.3
                    }
                }
            }
        }

        // Shows where the list is when it is longer than the screen.
        Rectangle {
            visible: list.contentHeight > list.height
            anchors.right: parent.right
            y: list.visibleArea.yPosition * list.height
            width: page.app.u * 0.18
            height: Math.max(page.app.u, list.visibleArea.heightRatio * list.height)
            radius: width / 2
            color: page.app.line
        }
    }
}
