import QtQuick
import QtTest
import org.kde.bigscreen.ui as BigscreenUI
import "../../ui" as UI

TestCase {
    id: testCase
    name: "RemoteTextPage"
    width: 1280
    height: 720
    visible: true
    when: windowShown

    property var page
    property int saved: 0
    property string savedText: ""
    property int backs: 0

    QtObject {
        id: fakeApp
        property int u: 24
        property color ink: "white"
        property color soft: "#aaaaaa"
        property color card: "#18202c"
        property color line: "#2a3647"
        property color accent: "#4a94ff"
        property color accentDeep: "#2f6fe0"
        property color alarm: "#ff8a80"
        property var backend: ({reachable: true, problem: "", state: {error: ""}})
        function goBack() { testCase.backs += 1; }
    }

    // Stands in for the stack view around a page: Back is the stack's, not the page's.
    FocusScope {
        id: harness
        anchors.fill: parent
        focus: true
        BigscreenUI.BackHandler.onActivated: fakeApp.goBack()
    }

    Component {
        id: editor
        UI.TextPage {
            width: testCase.width
            height: testCase.height
            app: fakeApp
            title: "Command arguments"
            help: "Enter the arguments, then save"
            accept: text => { testCase.saved += 1; testCase.savedText = text; }
        }
    }

    function init() {
        saved = 0;
        savedText = "";
        backs = 0;
    }

    function cleanup() {
        if (page) {
            page.destroy();
            page = null;
        }
    }

    function open(value) {
        page = createTemporaryObject(editor, harness, {value: value});
        verify(page);
        page.forceActiveFocus();
        wait(30);
    }

    function test_editor_has_accessible_name() {
        open("");
        const field = findChild(page, "textEntry");
        compare(field.Accessible.name, "Command arguments");
        compare(field.Accessible.description, "Enter the arguments, then save");
    }

    function test_save_keys_data() {
        return [
            {tag: "return", key: Qt.Key_Return},
            {tag: "enter", key: Qt.Key_Enter},
            {tag: "space", key: Qt.Key_Space},
            {tag: "select", key: Qt.Key_Select}
        ];
    }

    function test_save_keys(data) {
        open("existing arguments");
        const save = findChild(page, "saveText");
        save.forceActiveFocus();
        keyClick(data.key);
        compare(saved, 1);
        compare(savedText, "existing arguments");
        compare(save.Accessible.name, "Save");
        compare(save.Accessible.role, Accessible.Button);
    }

    // A click on Save saves once, as before.
    function test_save_by_mouse_click() {
        open("existing arguments");
        mouseClick(findChild(page, "saveText"));
        compare(saved, 1);
        compare(savedText, "existing arguments");
    }

    // OK acts when it is let go, once.
    function test_save_acts_on_release() {
        open("existing arguments");
        const save = findChild(page, "saveText");
        save.forceActiveFocus();
        keyPress(Qt.Key_Return);
        compare(saved, 0);
        keyRelease(Qt.Key_Return);
        compare(saved, 1);
    }

    function test_navigation_and_cancel() {
        open("");
        const field = findChild(page, "textEntry");
        const save = findChild(page, "saveText");
        field.forceActiveFocus();
        tryCompare(field, "activeFocus", true);
        keyClick(Qt.Key_Down);
        tryCompare(save, "activeFocus", true);
        keyClick(Qt.Key_Up);
        tryCompare(field, "activeFocus", true);
        keyClick(Qt.Key_Escape);
        compare(backs, 1);
        compare(saved, 0);
    }
}
