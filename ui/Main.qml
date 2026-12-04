// Remote Settings: change what the remote's buttons do, from the couch.
// Run with: qml6 Main.qml
import QtQuick
import QtQuick.Controls as QQC2
import QtQuick.Window

Window {
    id: window

    // Everything is sized from this, so the text stays readable from across the room.
    readonly property int u: Math.max(16, Math.round(height / 28))
    readonly property alias backend: backend
    readonly property var navigationKeys: ["KEY_UP", "KEY_DOWN", "KEY_LEFT", "KEY_RIGHT", "KEY_ENTER", "KEY_KPENTER", "KEY_SELECT", "KEY_OK", "KEY_BACK", "KEY_ESC"]
    property bool rewriteAccepted: false
    readonly property var args: Qt.application.arguments
    readonly property string shot: args.indexOf("--shot") >= 0 ? args[args.indexOf("--shot") + 1] : ""
    readonly property string startPage: args.indexOf("--page") >= 0 ? args[args.indexOf("--page") + 1] : ""

    title: "Remote Settings"
    color: "#0f1419"
    width: 1920
    height: 1080
    visible: true
    visibility: shot ? Window.Windowed : Window.FullScreen

    function open(component, properties) {
        return stack.push(component, Object.assign({ app: window }, properties || {}));
    }

    function goBack() {
        if (stack.depth > 1)
            stack.pop();
        else
            Qt.quit();
    }

    function keyLabel(key) {
        return key.replace(/^KEY_/, "");
    }

    function summary(button) {
        if (button.locked === "volume")
            return "Handled by the TV";
        if (button.mode === "apps")
            return "Different per app";
        const scope = button.scopes[0];
        const parts = [];
        if (scope.tap)
            parts.push("Press: " + scope.tap.label);
        if (scope.hold)
            parts.push("Hold: " + scope.hold.label);
        return parts.join("    ");
    }

    function confirm(title, detail, yes, proceed) {
        open(confirmPage, { title: title, detail: detail, yes: yes, proceed: proceed });
    }

    // Every change goes through here. The first one warns that the file is rewritten.
    function apply(command, done) {
        if (backend.state.comments_at_risk && !rewriteAccepted) {
            confirm("Save from this app?", "config.toml is rewritten without the comments typed into it. The file as it is now is kept as config.toml.bak.", "Save", () => {
                rewriteAccepted = true;
                stack.pop();
                backend.apply(command, done);
            });
            return;
        }
        backend.apply(command, done);
    }

    function openButton(name, draftKey) {
        return open(buttonPage, { name: name, draftKey: draftKey });
    }

    Backend {
        id: backend
    }

    Rectangle {
        anchors.fill: parent
        color: window.color
    }

    QQC2.StackView {
        id: stack
        anchors.fill: parent
        focus: true
        initialItem: buttonsPage
        pushEnter: null
        pushExit: null
        popEnter: null
        popExit: null
        replaceEnter: null
        replaceExit: null
        onCurrentItemChanged: if (currentItem) currentItem.forceActiveFocus()
    }

    Component {
        id: buttonsPage

        MenuPage {
            app: window
            title: "Remote buttons"
            hint: "OK: open    Back: close"
            entries: {
                const rows = backend.state.buttons.map(button => ({
                    title: button.name,
                    detail: window.summary(button),
                    note: window.keyLabel(button.key),
                    enabled: button.locked !== "volume",
                    run: () => window.openButton(button.name, "")
                }));
                rows.push({ title: "Add a button", detail: "Press any button on the remote to set it up", run: () => window.open(capturePage) });
                rows.push({ title: "Lights", detail: "Addresses of HyperHDR, LedFx and WLED", run: () => window.open(lightsPage) });
                rows.push({
                    title: "Reset every button",
                    detail: "Back to how a new install starts",
                    run: () => window.confirm("Reset every button?", "Buttons you added are removed.", "Reset", () => window.apply({ op: "reset_all" }, () => stack.pop()))
                });
                return rows;
            }
        }
    }

    Component {
        id: buttonPage

        MenuPage {
            id: page

            property string name: ""
            property string draftKey: ""
            readonly property var button: backend.button(name)
            readonly property string key: button ? button.key : draftKey
            readonly property bool navigation: window.navigationKeys.indexOf(key) >= 0

            title: name + "  (" + window.keyLabel(key) + ")"
            onButtonChanged: if (!button && !draftKey && QQC2.StackView.status === QQC2.StackView.Active) window.goBack()

            function pick(scope, slot, current) {
                window.open(actionPage, { button: name, key: key, scope: scope, slot: slot, current: current, returnTo: page });
            }

            function pickApp(then) {
                window.open(appsPage, { chosen: then });
            }

            entries: {
                const rows = [];
                const scopes = button ? button.scopes : [{ scope: "global", title: "In every app", tap: null, hold: null }];
                const perApp = button && button.mode === "apps";
                for (const scope of scopes) {
                    rows.push({
                        title: "Press",
                        detail: navigation ? "Works as normal" : (scope.tap ? scope.tap.label : "Not set"),
                        note: scope.title,
                        enabled: !navigation,
                        run: () => page.pick(scope.scope, "tap", scope.tap)
                    });
                    rows.push({
                        title: "Hold",
                        detail: scope.hold ? scope.hold.label : "Not set",
                        note: scope.title,
                        run: () => page.pick(scope.scope, "hold", scope.hold)
                    });
                    if (scope.scope.startsWith("app:"))
                        rows.push({ title: "Remove " + scope.title, note: scope.title, run: () => window.apply({ op: "remove_scope", button: name, scope: scope.scope }) });
                }
                const first = navigation ? "hold" : "tap";
                if (perApp || !button)
                    rows.push({
                        title: perApp ? "Add an app" : "Set it for one app only",
                        detail: "The button gets its own actions while that app is open",
                        run: () => page.pickApp(app => {
                            stack.pop();
                            page.pick("app:" + app, first, null);
                        })
                    });
                if (!button)
                    return rows;
                rows.push({
                    title: perApp ? "Make it the same in every app" : "Make it different per app",
                    detail: perApp ? "Keeps what it does in every other app" : "What it does now becomes \"in every other app\"",
                    run: () => window.apply({ op: "set_mode", button: name, mode: perApp ? "global" : "apps" })
                });
                rows.push({
                    title: "Rename",
                    run: () => window.open(textPage, {
                        title: "Rename " + name,
                        value: name,
                        help: "The name is only a label.",
                        accept: text => window.apply({ op: "rename", button: name, name: text }, ok => {
                            if (ok) {
                                page.name = text.trim();
                                stack.pop(page);
                            }
                        })
                    })
                });
                rows.push({ title: "Reset this button", detail: "Back to what a new install does with it", run: () => window.apply({ op: "reset", button: name }) });
                rows.push({
                    title: "Remove this button",
                    detail: "It works as a normal key again",
                    run: () => window.confirm("Remove " + name + "?", "It works as a normal key again.", "Remove", () => window.apply({ op: "remove", button: name }, () => stack.pop(null)))
                });
                return rows;
            }
        }
    }

    Component {
        id: actionPage

        MenuPage {
            id: page

            property string button: ""
            property string key: ""
            property string scope: "global"
            property string slot: "tap"
            property var current: null
            property var returnTo: null

            title: (slot === "tap" ? "When pressed" : "When held")
            // Start on the action that is chosen now.
            startIndex: current ? Math.max(0, backend.state.presets.findIndex(preset => preset.id === current.preset)) : 0

            function send(action) {
                window.apply({ op: "set_action", button: button, key: key, scope: scope, slot: slot, action: action }, ok => {
                    if (ok)
                        stack.pop(returnTo);
                });
            }

            function ask(title, help, value, accept) {
                window.open(textPage, { title: title, help: help, value: value, accept: accept });
            }

            function choose(preset) {
                const value = current && current.preset === preset.id ? current.value : "";
                if (preset.ask === "app")
                    window.open(appsPage, { chosen: app => page.send({ preset: preset.id, value: app }) });
                else if (preset.ask === "key")
                    page.ask(preset.name, "Type the key's name, such as F5, SPACE or PLAYPAUSE.", window.keyLabel(value), text => page.send({ preset: preset.id, value: text }));
                else if (preset.ask === "text")
                    page.ask(preset.name, "", value, text => page.send({ preset: preset.id, value: text }));
                else
                    page.send({ preset: preset.id, value: "" });
            }

            function custom(kind, title, help) {
                const value = current && current.custom === kind ? current.text : "";
                page.ask(title, help, value, text => page.send({ custom: kind, text: text }));
            }

            entries: {
                const rows = backend.state.presets.map(preset => ({
                    title: preset.name,
                    note: preset.group,
                    detail: current && current.preset === preset.id ? "Chosen now: " + current.label : "",
                    run: () => page.choose(preset)
                }));
                const chosen = kind => current && current.custom === kind ? "Chosen now: " + current.text : "";
                rows.push({ title: "Run a command", note: "Custom", detail: chosen("command"), run: () => page.custom("command", "Run a command", "The program and its arguments, such as: kodi --fullscreen") });
                rows.push({ title: "Press keys", note: "Custom", detail: chosen("keys"), run: () => page.custom("keys", "Press keys", "Key names pressed together, such as: LEFTCTRL F") });
                rows.push({ title: "Send a CEC command", note: "Custom", detail: chosen("cec"), run: () => page.custom("cec", "Send a CEC command", "One of on, standby, as, volup, voldown, mute, or a frame such as: tx 10:36") });
                if (current)
                    rows.push({ title: "Remove this action", detail: slot === "tap" ? "Pressing does nothing of its own" : "Holding does nothing of its own", run: () => page.send(null) });
                return rows;
            }
        }
    }

    Component {
        id: appsPage

        MenuPage {
            property var chosen: null

            title: "Which app?"
            entries: backend.state.apps.map(app => ({
                title: app.name,
                note: app.id === backend.state.active_app ? "open now" : "",
                run: () => chosen(app.id)
            }))
        }
    }

    Component {
        id: confirmPage

        MenuPage {
            property string detail: ""
            property string yes: "Yes"
            property var proceed: null

            entries: [
                { title: "Cancel", run: () => window.goBack() },
                { title: yes, detail: detail, run: () => proceed() }
            ]
        }
    }

    Component {
        id: textPage

        TextPage {}
    }

    Component {
        id: capturePage

        Page {
            id: page

            property int remaining: 15

            title: "Add a button"
            hint: "Every button counts here, Back too. To cancel, wait."

            function pressed(key) {
                if (stack.currentItem !== page)
                    return;
                const existing = backend.state.buttons.find(button => button.key === key);
                if (key === "") {
                    window.goBack();
                } else if (existing && existing.locked === "volume") {
                    backend.problem = "Volume buttons are handled by the TV and cannot be changed here.";
                    window.goBack();
                } else if (existing) {
                    stack.replace(page, buttonPage, { app: window, name: existing.name });
                } else {
                    // This page is gone by the time the name is saved, and its names (stack,
                    // window, buttonPage) go with it: `accept` keeps its own.
                    const pages = stack, app = window, next = buttonPage;
                    stack.replace(page, textPage, {
                        app: window,
                        title: "Name the " + window.keyLabel(key) + " button",
                        help: "A short name, such as star or netflix.",
                        value: window.keyLabel(key).toLowerCase(),
                        accept: text => {
                            if (text.trim())
                                pages.replace(pages.currentItem, next, { app: app, name: text.trim(), draftKey: key });
                        }
                    });
                }
            }

            Component.onCompleted: backend.captureKey(remaining, pressed)

            Timer {
                interval: 1000
                running: page.remaining > 0
                repeat: true
                onTriggered: page.remaining -= 1
            }

            Text {
                anchors.centerIn: parent
                width: parent.width
                horizontalAlignment: Text.AlignHCenter
                wrapMode: Text.Wrap
                text: "Press the button you want to set up.\n\n" + page.remaining
                color: "white"
                font.pixelSize: window.u * 1.6
            }
        }
    }

    Component {
        id: lightsPage

        MenuPage {
            id: page

            readonly property var lights: backend.state.lights

            title: "Lights"

            function edit(title, help, value, change) {
                window.open(textPage, {
                    title: title,
                    help: help,
                    value: value,
                    accept: text => {
                        const next = Object.assign({}, lights);
                        change(next, text.trim());
                        window.backend.apply({ op: "set_lights", lights: next }, ok => {
                            if (ok)
                                stack.pop(page);
                        });
                    }
                });
            }

            entries: [
                { title: "HyperHDR", detail: lights.hyperhdr || "Not set", run: () => page.edit("HyperHDR address", "Such as http://localhost:8090/json-rpc", lights.hyperhdr || "", (next, text) => next.hyperhdr = text) },
                { title: "LedFx", detail: lights.ledfx || "Not set", run: () => page.edit("LedFx address", "Such as http://localhost:8888/api", lights.ledfx || "", (next, text) => next.ledfx = text) },
                { title: "WLED strips", detail: (lights.wled || []).join(", ") || "None", run: () => page.edit("WLED addresses", "Every strip that \"lights off\" should switch off, separated by spaces.", (lights.wled || []).join(" "), (next, text) => next.wled = text.split(/[\s,]+/).filter(host => host)) },
                { title: "Pause between switching", detail: (lights.switch_gap_s === undefined ? "" : lights.switch_gap_s + " seconds"), run: () => page.edit("Pause between switching", "Seconds, such as 0.15", String(lights.switch_gap_s === undefined ? 0.15 : lights.switch_gap_s), (next, text) => next.switch_gap_s = Number(text)) }
            ]
        }
    }

    // For checking the app without a person at the TV: --page lights|button:NAME|action:NAME|add, --shot FILE.
    Timer {
        interval: 700
        running: window.startPage !== ""
        onTriggered: {
            const [kind, name] = window.startPage.split(":");
            if (kind === "lights")
                window.open(lightsPage);
            else if (kind === "button")
                window.openButton(name, "");
            else if (kind === "action")
                window.open(actionPage, { button: name, scope: "global", slot: "tap", current: backend.button(name).scopes[0].tap });
            else if (kind === "add")
                window.open(capturePage);
        }
    }
    Timer {
        interval: 2500
        running: window.shot !== ""
        onTriggered: window.contentItem.grabToImage(result => {
            result.saveToFile(window.shot);
            Qt.quit();
        })
    }
}
