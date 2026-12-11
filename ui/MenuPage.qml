// A page that is a list of large rows. `entries` is a list of
// { title, detail, note, section, danger, enabled, run }: `run` is called when the row is
// chosen, `section` puts a small heading above the row, `danger` marks a row that removes things.
// A row is a Bigscreen UI button delegate, which takes OK and clicks, drawn as the card it was.
import QtQuick
import org.kde.bigscreen.ui as BigscreenUI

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

        delegate: BigscreenUI.ButtonDelegate {
            id: row

            required property int index
            readonly property var entry: page.entries[index] || ({})
            readonly property bool current: ListView.isCurrentItem
            readonly property bool usable: entry.enabled !== false
            readonly property color titleColor: current ? "white" : (entry.danger ? page.app.alarm : page.app.ink)

            width: list.width - page.app.u * 0.9
            height: caption.height + page.app.u * (entry.detail ? 3.2 : 2.4)
            // None of the delegate's own geometry: the card starts below the caption, and only the
            // card takes clicks, as before.
            topInset: caption.height
            bottomInset: 0
            leftInset: 0
            rightInset: 0
            padding: 0
            topPadding: caption.height
            bottomPadding: 0
            leftPadding: 0
            rightPadding: 0
            containmentMask: background
            text: entry.title || ""
            Accessible.role: Accessible.Button
            Accessible.name: entry.title || ""

            // A disabled row can still be moved to, as before: it is only not chosen.
            function choose() {
                if (usable && entry.run)
                    entry.run();
            }

            // A click focuses the row; the list follows, so the highlight and OK stay on it.
            onPressed: list.currentIndex = index
            onClicked: choose()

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

            background: Rectangle {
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
            }

            contentItem: Item {
                opacity: row.usable ? 1 : 0.5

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
