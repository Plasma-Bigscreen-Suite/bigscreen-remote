// The app's pages and the way between them (App.qml), against a backend that records commands.
import QtQuick
import QtTest
import "../../ui" as UI

TestCase {
    id: testCase
    name: "RemoteNavigation"
    width: 1280
    height: 720
    visible: true
    when: windowShown

    property var app
    property var shell

    Component {
        id: shellComponent
        FakeShell {}
    }

    Component {
        id: appComponent
        UI.App {
            anchors.fill: parent
        }
    }

    function init() {
        shell = createTemporaryObject(shellComponent, testCase);
        app = createTemporaryObject(appComponent, testCase, { shell: shell });
        verify(app);
        app.forceActiveFocus();
        // The first page sets its row once it has been created (Qt.callLater).
        wait(50);
        tryVerify(() => focusedRow() !== null && focusedRow().ListView.view.currentIndex === 0);
    }

    function view() {
        return app.children.find(child => child.depth !== undefined);
    }

    function settle() {
        tryCompare(view(), "busy", false);
    }

    // The row that has the focus, or null.
    function focusedRow() {
        let item = testCase.Window.activeFocusItem;
        while (item && !(item.ListView && item.ListView.view))
            item = item.parent;
        return item;
    }

    function titleOf(row) {
        return row.entry.title;
    }

    function pageTitle() {
        return view().currentItem.title;
    }

    // Moves down to the row with this title on the page shown, then presses OK.
    function choose(title) {
        const list = focusedRow().ListView.view;
        list.currentIndex = 0;
        for (let step = 0; step < list.count && titleOf(focusedRow()) !== title; step++)
            keyClick(Qt.Key_Down);
        compare(titleOf(focusedRow()), title);
        keyClick(Qt.Key_Return);
        settle();
        wait(50);
    }

    // --page, for pictures and checks without a person at the TV: the page asked for is opened,
    // as before, and Back still leads to the first page.
    function test_start_page_opens_that_page() {
        const started = createTemporaryObject(shellComponent, testCase, { startPage: "timing" });
        const other = createTemporaryObject(appComponent, testCase, { shell: started });
        other.forceActiveFocus();
        const stack = other.children.find(child => child.depth !== undefined);
        tryCompare(stack, "depth", 2, 3000);
        tryCompare(stack, "busy", false);
        compare(stack.currentItem.title, "Timing");
        keyClick(Qt.Key_Escape);
        tryCompare(stack, "depth", 1);
        compare(started.quits, 0);
    }

    // T1
    function test_opens_on_the_first_button_with_the_focus() {
        compare(view().depth, 1);
        compare(pageTitle(), "Remote buttons");
        compare(titleOf(focusedRow()), "lights");
        verify(focusedRow().activeFocus);
    }

    // T5, T10: Back leaves one page, and the row that opened it has the focus again.
    function test_back_pops_once_and_focus_returns_to_the_opener_data() {
        return [
            { tag: "escape", key: Qt.Key_Escape },
            { tag: "back", key: Qt.Key_Back }
        ];
    }

    function test_back_pops_once_and_focus_returns_to_the_opener(data) {
        keyClick(Qt.Key_Down);
        compare(titleOf(focusedRow()), "power");
        keyClick(Qt.Key_Return);
        settle();
        compare(view().depth, 2);
        compare(pageTitle(), "power");
        compare(focusedRow().ListView.view.currentIndex, 0);
        verify(focusedRow().activeFocus);
        keyClick(data.key);
        settle();
        compare(view().depth, 1);
        compare(shell.quits, 0);
        compare(titleOf(focusedRow()), "power");
        verify(focusedRow().activeFocus);
    }

    // T6: Back on the first page closes the app, once.
    function test_back_on_the_first_page_quits_once_data() {
        return test_back_pops_once_and_focus_returns_to_the_opener_data();
    }

    function test_back_on_the_first_page_quits_once(data) {
        keyClick(data.key);
        compare(shell.quits, 1);
        compare(view().depth, 1);
    }

    // T8: the mouse's Back button goes back too.
    function test_mouse_back_button_pops_then_quits() {
        choose("Timing");
        compare(view().depth, 2);
        mouseClick(app, 10, 10, Qt.BackButton);
        settle();
        compare(view().depth, 1);
        compare(shell.quits, 0);
        mouseClick(app, 10, 10, Qt.BackButton);
        compare(shell.quits, 1);
    }

    // Back pressed while the page fades in does nothing: one press never leaves two pages.
    function test_back_during_the_page_change_is_ignored() {
        keyClick(Qt.Key_Return);
        verify(view().busy);
        keyClick(Qt.Key_Escape);
        settle();
        compare(view().depth, 2);
        compare(shell.quits, 0);
        keyClick(Qt.Key_Escape);
        settle();
        compare(view().depth, 1);
    }

    // The page change is as before: the new page fades in over 140 ms, the old one goes at once.
    function test_page_change_is_the_fade_in_of_before() {
        const first = view().currentItem;
        keyClick(Qt.Key_Return);
        verify(view().busy);
        compare(first.visible, false);
        verify(view().currentItem.opacity < 1);
        settle();
        compare(view().currentItem.opacity, 1);
    }

    // T9, T10: a question answers Back itself (Cancel), and leaves the page behind it as it was.
    function test_question_is_answered_by_back_and_by_cancel() {
        choose("Timing");
        choose("Hold");
        compare(pageTitle(), "Hold");
        choose("1 second");
        compare(pageTitle(), "Save from this app?");
        compare(shell.backend.commands.length, 0);
        keyClick(Qt.Key_Escape);
        settle();
        compare(pageTitle(), "Hold");
        compare(titleOf(focusedRow()), "1 second");
        verify(focusedRow().activeFocus);
        keyClick(Qt.Key_Return);
        settle();
        compare(pageTitle(), "Save from this app?");
        choose("Cancel");
        compare(pageTitle(), "Hold");
        compare(shell.backend.commands.length, 0);
    }

    // A change reaches the backend once, after the first-save question, and the app goes back
    // to the page the change was made from.
    function test_timing_change_is_sent_once() {
        choose("Timing");
        choose("Hold");
        choose("1 second");
        choose("Save");
        compare(shell.backend.commands, [{ op: "set_timing", name: "hold_ms", value: 1000 }]);
        compare(pageTitle(), "Timing");
        verify(focusedRow().activeFocus);
        // The question is asked once.
        choose("Press twice");
        choose("0.4 seconds");
        compare(shell.backend.commands.length, 2);
        compare(shell.backend.commands[1], { op: "set_timing", name: "double_ms", value: 400 });
        compare(pageTitle(), "Timing");
    }

    // T11: text pages type, save and cancel as before.
    function test_rename_through_the_text_page() {
        shell.backend.state = Object.assign({}, shell.backend.state, { comments_at_risk: false });
        choose("power");
        choose("Rename");
        compare(pageTitle(), "Rename power");
        const save = findChild(view().currentItem, "saveText");
        const field = findChild(view().currentItem, "textEntry");
        verify(save.activeFocus);
        keyClick(Qt.Key_Up);
        verify(field.activeFocus);
        field.selectAll();
        keyClick(Qt.Key_S);
        keyClick(Qt.Key_L);
        keyClick(Qt.Key_E);
        keyClick(Qt.Key_E);
        keyClick(Qt.Key_P);
        compare(field.text, "sleep");
        keyClick(Qt.Key_Down);
        verify(save.activeFocus);
        keyClick(Qt.Key_Select);
        compare(shell.backend.commands, [{ op: "rename", button: "power", name: "sleep" }]);
    }

    function test_back_from_the_text_field_leaves_without_saving() {
        choose("power");
        choose("Rename");
        keyClick(Qt.Key_Up);
        verify(findChild(view().currentItem, "textEntry").activeFocus);
        keyClick(Qt.Key_X);
        keyClick(Qt.Key_Escape);
        settle();
        compare(pageTitle(), "power");
        compare(shell.backend.commands, []);
    }

    // Adding a button: the page asks the daemon for the next key. Back from another keyboard
    // leaves the page, as before (the remote's own keys go to the daemon while it listens).
    function test_add_a_button_asks_for_a_key_and_back_leaves() {
        choose("Add a button");
        compare(pageTitle(), "Add a button");
        compare(shell.backend.captures, [15]);
        keyClick(Qt.Key_Escape);
        settle();
        compare(view().depth, 1);
        compare(shell.quits, 0);
    }

    // Leaving by the app's own call (a page that closes itself) still works at every depth.
    function test_go_back_pops_then_quits() {
        choose("About");
        compare(view().depth, 2);
        app.goBack();
        settle();
        compare(view().depth, 1);
        app.goBack();
        compare(shell.quits, 1);
    }

    function test_a_disabled_row_is_reached_but_not_chosen() {
        shell.backend.state = Object.assign({}, shell.backend.state, { back_routing: { enabled: false, problem: "Set by hand" } });
        choose("Back closes the assistant");
        compare(view().depth, 1);
        compare(shell.backend.commands, []);
    }
}
