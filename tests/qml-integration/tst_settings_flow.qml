// Whole changes made with the keys, through the real Backend.qml and D-Bus, to the real settings
// service (tests/fixtures/settings_service.py) on a private bus, with a copy of the example config.
// Run by scripts/test-ui-integration.sh, which then checks what was written to the file.
import QtQuick
import QtTest
import "../../ui" as UI

TestCase {
    id: testCase
    name: "RemoteSettingsFlow"
    width: 1280
    height: 720
    visible: true
    when: windowShown

    property var app

    QtObject {
        id: shell
        property int u: 24
        property color ink: "#f2f5f9"
        property color soft: "#93a1b3"
        property color card: "#18202c"
        property color line: "#2a3647"
        property color accent: "#4a94ff"
        property color accentDeep: "#2f6fe0"
        property color alarm: "#ff8a80"
        property string startPage: ""
        property int quits: 0
        property var backend: UI.Backend {}
        function quit() { quits += 1; }
    }

    Component {
        id: appComponent
        UI.App {
            anchors.fill: parent
        }
    }

    function initTestCase() {
        tryVerify(() => shell.backend.state.buttons.length > 0, 10000, "the settings service answered");
        app = appComponent.createObject(testCase, { shell: shell });
        app.forceActiveFocus();
        wait(50);
        tryVerify(() => focusedRow() !== null);
    }

    function view() {
        return app.children.find(child => child.depth !== undefined);
    }

    function settle() {
        tryCompare(view(), "busy", false);
        wait(50);
    }

    function focusedRow() {
        let item = testCase.Window.activeFocusItem;
        while (item && !(item.ListView && item.ListView.view))
            item = item.parent;
        return item;
    }

    function pageTitle() {
        return view().currentItem.title;
    }

    function choose(title, key) {
        const list = focusedRow().ListView.view;
        list.currentIndex = 0;
        for (let step = 0; step < list.count && focusedRow().entry.title !== title; step++)
            keyClick(Qt.Key_Down);
        compare(focusedRow().entry.title, title);
        keyClick(key || Qt.Key_Return);
        settle();
    }

    function type(text) {
        const field = findChild(view().currentItem, "textEntry");
        if (!field.activeFocus)
            keyClick(Qt.Key_Up);
        verify(field.activeFocus);
        field.selectAll();
        for (const letter of text)
            keyClick(letter);
        compare(field.text, text);
        keyClick(Qt.Key_Down);
        verify(findChild(view().currentItem, "saveText").activeFocus);
    }

    function test_1_timing() {
        compare(pageTitle(), "Remote buttons");
        choose("Timing");
        choose("Hold");
        choose("1 second");
        // The first save warns that the file is rewritten without its comments.
        compare(pageTitle(), "Save from this app?");
        choose("Save");
        tryVerify(() => shell.backend.state.timing.hold_ms === 1000, 5000);
        tryVerify(() => pageTitle() === "Timing");
        settle();
        compare(shell.backend.problem, "");
        keyClick(Qt.Key_Escape);
        settle();
        compare(pageTitle(), "Remote buttons");
    }

    function test_2_rename() {
        choose("power");
        compare(pageTitle(), "power");
        choose("Rename");
        type("sleep");
        keyClick(Qt.Key_Return);
        tryVerify(() => shell.backend.button("sleep") !== undefined, 5000);
        verify(shell.backend.button("power") === undefined);
        tryVerify(() => pageTitle() === "sleep");
        settle();
        keyClick(Qt.Key_Back);
        settle();
        compare(pageTitle(), "Remote buttons");
    }

    function test_3_lights() {
        choose("Lights");
        choose("HyperHDR");
        type("http://hyperhdr.test:8090/json-rpc");
        keyClick(Qt.Key_Select);
        tryVerify(() => shell.backend.state.lights.hyperhdr === "http://hyperhdr.test:8090/json-rpc", 5000);
        tryVerify(() => pageTitle() === "Lights");
        settle();
        keyClick(Qt.Key_Escape);
        settle();
        keyClick(Qt.Key_Escape);
        compare(shell.quits, 1);
    }

    function row(title) {
        const list = focusedRow().ListView.view;
        const found = list.contentItem.children.find(item => item.entry && item.entry.title === title);
        verify(found, title);
        return found;
    }

    // The mouse, Back during a page change, and the other OK keys, through the same pages. Nothing
    // here changes the config: Save puts back the address that test_3 saved.
    function test_4_mouse_and_the_other_keys() {
        compare(pageTitle(), "Remote buttons");
        mouseClick(row("Timing"));
        verify(view().busy);
        keyClick(Qt.Key_Back);
        settle();
        compare(pageTitle(), "Timing");
        mouseClick(app, 10, 10, Qt.BackButton);
        settle();
        compare(pageTitle(), "Remote buttons");
        choose("Lights", Qt.Key_Space);
        compare(pageTitle(), "Lights");
        choose("HyperHDR", Qt.Key_Enter);
        const save = findChild(view().currentItem, "saveText");
        verify(save);
        mouseClick(save);
        tryVerify(() => pageTitle() === "Lights", 5000);
        settle();
        compare(shell.backend.problem, "");
        compare(shell.backend.state.lights.hyperhdr, "http://hyperhdr.test:8090/json-rpc");
        mouseClick(app, 10, 10, Qt.BackButton);
        settle();
        compare(pageTitle(), "Remote buttons");
        mouseClick(app, 10, 10, Qt.BackButton);
        compare(shell.quits, 2);
    }

    // Rows that cannot be used are reached, highlighted and drawn at half strength; OK, Select and
    // a click do nothing on them. Nothing here changes the config either.
    function test_5_rows_that_cannot_be_used() {
        compare(pageTitle(), "Remote buttons");
        compare(row("Timing").Accessible.name, "Timing");
        compare(row("Timing").Accessible.role, Accessible.Button);
        choose("ok", Qt.Key_Select);
        compare(pageTitle(), "ok");
        const press = focusedRow();
        compare(press.entry.title, "Press");
        compare(press.usable, false);
        verify(press.current);
        compare(press.background.opacity, 0.5);
        compare(press.contentItem.opacity, 0.5);
        keyClick(Qt.Key_Return);
        keyClick(Qt.Key_Select);
        mouseClick(press);
        settle();
        compare(pageTitle(), "ok");
        compare(view().depth, 2);
        keyClick(Qt.Key_Escape);
        settle();
        choose("info");
        choose("1 action set in the file");
        compare(pageTitle(), "info");
        compare(focusedRow().usable, false);
        keyClick(Qt.Key_Escape);
        settle();
        compare(pageTitle(), "Remote buttons");
        compare(shell.backend.problem, "");
    }
}
