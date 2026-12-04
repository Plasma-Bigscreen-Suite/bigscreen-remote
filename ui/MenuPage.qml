// A page that is a list of large rows. `entries` is a list of
// { title, detail, note, enabled, run }: `run` is called when the row is chosen.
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
        focus: true
        clip: true
        model: page.entries.length
        spacing: page.app.u * 0.25
        keyNavigationWraps: false
        highlightMoveDuration: 0
        preferredHighlightBegin: height * 0.3
        preferredHighlightEnd: height * 0.7
        highlightRangeMode: ListView.ApplyRange

        delegate: Rectangle {
            id: row

            required property int index
            readonly property var entry: page.entries[index] || ({})
            readonly property bool current: ListView.isCurrentItem
            readonly property bool usable: entry.enabled !== false

            width: list.width
            height: page.app.u * (entry.detail ? 3.1 : 2.3)
            radius: page.app.u * 0.3
            color: current ? "#2f7fd6" : "#1c232b"
            opacity: usable ? 1 : 0.55

            function choose() {
                if (usable && entry.run)
                    entry.run();
            }

            Keys.onReturnPressed: choose()
            Keys.onEnterPressed: choose()
            Keys.onSpacePressed: choose()

            MouseArea {
                anchors.fill: parent
                onClicked: {
                    list.currentIndex = row.index;
                    row.choose();
                }
            }

            Column {
                anchors.verticalCenter: parent.verticalCenter
                x: page.app.u * 0.8
                width: parent.width - page.app.u * 1.6 - note.width
                spacing: page.app.u * 0.1

                Text {
                    width: parent.width
                    text: row.entry.title || ""
                    color: "white"
                    font.pixelSize: page.app.u * 1.1
                    elide: Text.ElideRight
                }
                Text {
                    width: parent.width
                    visible: !!row.entry.detail
                    text: row.entry.detail || ""
                    color: row.current ? "#e3efff" : "#9aa7b4"
                    font.pixelSize: page.app.u * 0.8
                    elide: Text.ElideRight
                }
            }
            Text {
                id: note
                anchors.verticalCenter: parent.verticalCenter
                anchors.right: parent.right
                anchors.rightMargin: page.app.u * 0.8
                text: row.entry.note || ""
                color: row.current ? "#e3efff" : "#9aa7b4"
                font.pixelSize: page.app.u * 0.8
            }
        }
    }
}
