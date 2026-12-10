// The list page's rows: Bigscreen UI button delegates drawn as before.
import QtQuick
import QtTest
import org.kde.bigscreen.ui as BigscreenUI
import "../../ui" as UI

TestCase {
    id: testCase
    name: "RemoteMenuPage"
    width: 1280
    height: 720
    visible: true
    when: windowShown

    property var page
    property var runs: []
    property int backs: 0

    FakeShell {
        id: shell
    }

    // Stands in for the stack view around a page: Back goes past the page to here.
    FocusScope {
        id: harness
        anchors.fill: parent
        focus: true
        BigscreenUI.BackHandler.onActivated: testCase.backs += 1
    }

    Component {
        id: menu
        UI.MenuPage {
            anchors.fill: parent
            app: shell
            title: "Rows"
            entries: [
                { section: "First", title: "One", detail: "The first row", note: "Now", run: () => testCase.ran("One") },
                { title: "Two", run: () => testCase.ran("Two") },
                { title: "Off", detail: "Set in the file", enabled: false, run: () => testCase.ran("Off") },
                { section: "Last", danger: true, title: "Four", run: () => testCase.ran("Four") }
            ]
        }
    }

    function ran(title) {
        runs = runs.concat([title]);
    }

    function init() {
        runs = [];
        backs = 0;
    }

    function cleanup() {
        if (page) {
            page.destroy();
            page = null;
        }
    }

    function open(properties) {
        page = createTemporaryObject(menu, harness, properties || {});
        verify(page);
        page.forceActiveFocus();
        // The page sets its row once it has been created (Qt.callLater): let that happen first.
        wait(50);
        tryVerify(() => listOf(page).currentItem !== null);
        tryVerify(() => listOf(page).currentItem.activeFocus);
        return listOf(page);
    }

    // The page's ListView, the only one in it.
    function listOf(item) {
        const look = item => {
            if (item instanceof ListView)
                return item;
            for (const child of item.children) {
                const found = look(child);
                if (found)
                    return found;
            }
            return null;
        };
        return look(item);
    }

    // T1: the first row has the focus without a key press.
    function test_initial_focus_is_on_the_first_row() {
        const list = open();
        compare(list.currentIndex, 0);
        verify(list.itemAtIndex(0).activeFocus);
    }

    function test_start_index_is_kept() {
        const list = open({ startIndex: 3 });
        tryCompare(list, "currentIndex", 3);
        verify(list.itemAtIndex(3).activeFocus);
    }

    // T2: Up and Down move one row, and stop at the ends.
    function test_arrows_move_and_do_not_wrap() {
        const list = open();
        keyClick(Qt.Key_Up);
        compare(list.currentIndex, 0);
        keyClick(Qt.Key_Down);
        compare(list.currentIndex, 1);
        verify(list.itemAtIndex(1).activeFocus);
        keyClick(Qt.Key_Down);
        keyClick(Qt.Key_Down);
        compare(list.currentIndex, 3);
        keyClick(Qt.Key_Down);
        compare(list.currentIndex, 3);
        keyClick(Qt.Key_Left);
        keyClick(Qt.Key_Right);
        compare(list.currentIndex, 3);
        compare(runs, []);
    }

    // T3: each OK key chooses the row once.
    function test_ok_keys_choose_once_data() {
        return [
            { tag: "return", key: Qt.Key_Return },
            { tag: "enter", key: Qt.Key_Enter },
            { tag: "select", key: Qt.Key_Select },
            { tag: "space", key: Qt.Key_Space }
        ];
    }

    function test_ok_keys_choose_once(data) {
        const list = open();
        keyClick(Qt.Key_Down);
        keyClick(data.key);
        compare(runs, ["Two"]);
        compare(list.currentIndex, 1);
    }

    // OK acts when it is let go, not when it goes down.
    function test_ok_acts_on_release() {
        open();
        keyPress(Qt.Key_Return);
        compare(runs, []);
        keyRelease(Qt.Key_Return);
        compare(runs, ["One"]);
    }

    // A row that cannot be used is still reached and highlighted, as before; OK does nothing on it.
    function test_disabled_row_is_reached_but_not_chosen() {
        const list = open();
        keyClick(Qt.Key_Down);
        keyClick(Qt.Key_Down);
        compare(list.currentIndex, 2);
        const row = list.itemAtIndex(2);
        verify(row.activeFocus);
        verify(row.enabled);
        verify(row.current);
        keyClick(Qt.Key_Return);
        keyClick(Qt.Key_Select);
        compare(runs, []);
        compare(row.background.opacity, 0.5);
        compare(row.contentItem.opacity, 0.5);
    }

    // The highlight follows the list's current row, not the pointer.
    function test_highlight_follows_the_current_row() {
        const list = open();
        verify(list.itemAtIndex(0).current);
        compare(list.itemAtIndex(1).current, false);
        mouseMove(list.itemAtIndex(1), 50, list.itemAtIndex(1).height / 2);
        verify(list.itemAtIndex(0).current);
        verify(list.itemAtIndex(0).activeFocus);
        keyClick(Qt.Key_Down);
        verify(list.itemAtIndex(1).current);
        compare(list.itemAtIndex(0).current, false);
    }

    // T12: a click on a row's card chooses it and moves the highlight and the focus to it.
    function test_click_chooses_and_moves_the_highlight() {
        const list = open();
        const row = list.itemAtIndex(1);
        mouseClick(row, 50, row.height / 2);
        compare(runs, ["Two"]);
        compare(list.currentIndex, 1);
        verify(row.activeFocus);
        keyClick(Qt.Key_Return);
        compare(runs, ["Two", "Two"]);
    }

    // Only the card takes clicks, not the section heading above it, as before.
    function test_click_on_a_heading_does_nothing() {
        const list = open();
        const row = list.itemAtIndex(3);
        verify(row.background.y > 0);
        mouseClick(row, 50, row.background.y / 2);
        compare(runs, []);
        compare(list.currentIndex, 0);
    }

    // The rows keep the geometry they had: card below the heading, content over the card.
    function test_row_geometry() {
        const list = open();
        const first = list.itemAtIndex(0), second = list.itemAtIndex(1);
        fuzzyCompare(first.height, shell.u * 1.1 + shell.u * 3.2, 0.001);
        fuzzyCompare(first.background.y, shell.u * 1.1, 0.001);
        fuzzyCompare(first.background.height, shell.u * 3.2, 0.001);
        compare(first.background.width, first.width);
        compare(first.contentItem.y, first.background.y);
        compare(first.contentItem.height, first.background.height);
        compare(first.contentItem.width, first.width);
        compare(second.background.y, 0);
        fuzzyCompare(second.height, shell.u * 2.4, 0.001);
        compare(first.width, list.width - shell.u * 0.9);
    }

    // T40: each row says what it is and what it is called.
    function test_rows_have_a_role_and_a_name() {
        const list = open();
        for (let index = 0; index < 4; index++) {
            const row = list.itemAtIndex(index);
            compare(row.Accessible.role, Accessible.Button);
            compare(row.Accessible.name, ["One", "Two", "Off", "Four"][index]);
        }
    }

    // Back is not the page's: it goes on to the stack view, once per press.
    function test_back_goes_past_the_page_once_data() {
        return [
            { tag: "escape", key: Qt.Key_Escape },
            { tag: "back", key: Qt.Key_Back }
        ];
    }

    function test_back_goes_past_the_page_once(data) {
        open();
        keyClick(data.key);
        compare(backs, 1);
        compare(runs, []);
    }

    function test_backspace_does_nothing() {
        open();
        keyClick(Qt.Key_Backspace);
        compare(backs, 0);
        compare(runs, []);
    }

    // The mouse's Back button goes back too (new: before, it did nothing).
    function test_mouse_back_button_goes_back() {
        const list = open();
        mouseClick(list.itemAtIndex(1), 50, 20, Qt.BackButton);
        compare(backs, 1);
        compare(runs, []);
    }
}
