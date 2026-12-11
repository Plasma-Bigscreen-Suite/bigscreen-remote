// Main.qml when KDE Bigscreen UI cannot be used: run with tests/fixtures/qml-shadow first on
// QML_IMPORT_PATH (scripts/test-ui.sh does), which puts an org.kde.bigscreen.ui there that has
// no types, wherever the real one is installed.
import QtQuick
import QtTest

TestCase {
    id: testCase
    name: "RemoteMissingModule"
    width: 1280
    height: 720
    visible: true
    when: windowShown

    property var window

    function init() {
        const component = Qt.createComponent("../../ui/Main.qml");
        compare(component.status, Component.Ready, component.errorString());
        window = component.createObject(null);
        verify(window);
    }

    function cleanup() {
        if (window) {
            window.destroy();
            window = null;
        }
    }

    function problemPage() {
        return findChild(window.contentItem, "missingModule");
    }

    function pages() {
        return window.contentItem.children.find(child => child instanceof Loader);
    }

    // T20, T21: the pages are not loaded, and the message is shown and focused in their place.
    function test_message_is_shown_instead_of_the_pages() {
        compare(pages().status, Loader.Error);
        compare(pages().item, null);
        const page = problemPage();
        verify(page.visible);
        verify(page.focus);
        compare(page.title, "Remote Settings cannot open");
        const text = JSON.stringify(collectTexts(page));
        verify(text.indexOf("org.kde.bigscreen.ui") >= 0, text);
        verify(text.indexOf("bigscreen-suite doctor") >= 0, text);
        verify(text.indexOf("The remote itself keeps working") >= 0, text);
    }

    function collectTexts(item) {
        let found = [];
        if (item.text !== undefined && typeof item.text === "string")
            found.push(item.text);
        for (const child of item.children)
            found = found.concat(collectTexts(child));
        return found;
    }

    // OK, Select and Back each close the window; other keys do not.
    function test_ok_and_back_close_the_window_data() {
        return [
            { tag: "return", key: Qt.Key_Return, closes: true },
            { tag: "enter", key: Qt.Key_Enter, closes: true },
            { tag: "select", key: Qt.Key_Select, closes: true },
            { tag: "escape", key: Qt.Key_Escape, closes: true },
            { tag: "back", key: Qt.Key_Back, closes: true },
            { tag: "down", key: Qt.Key_Down, closes: false }
        ];
    }

    function test_ok_and_back_close_the_window(data) {
        verify(window.visible);
        // Keys reach only this test's window: bring the message page over to it.
        const page = problemPage();
        page.parent = testCase;
        page.forceActiveFocus();
        verify(page.activeFocus);
        keyClick(data.key);
        compare(window.visible, !data.closes);
    }
}
