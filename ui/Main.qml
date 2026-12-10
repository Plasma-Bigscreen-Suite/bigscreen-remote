// Remote Settings: change what the remote's buttons do, from the couch.
// Run with: qml6 Main.qml
import QtQuick
import QtQuick.Controls.Basic as QQC2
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

    // The colours every page draws with.
    readonly property color ink: "#f2f5f9"
    readonly property color soft: "#93a1b3"
    readonly property color card: "#18202c"
    readonly property color line: "#2a3647"
    readonly property color accent: "#4a94ff"
    readonly property color accentDeep: "#2f6fe0"
    readonly property color alarm: "#ff8a80"

    title: "Remote Settings"
    color: "#0c1017"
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

    // What a key does where nothing is set for it.
    function normal(volumeKey) {
        return volumeKey ? "Volume, as normal" : "Works as normal";
    }

    function seconds(ms) {
        return (ms / 1000) + (ms === 1000 ? " second" : " seconds");
    }

    function summary(button) {
        if (button.mode === "apps")
            return ["Different per app", overlaySummary(button)].filter(part => part).join("    ");
        const scope = button.scopes[0];
        const parts = [];
        if (scope.tap)
            parts.push("Press: " + scope.tap.label);
        if (scope.double)
            parts.push("Press twice: " + scope.double.label);
        if (scope.hold)
            parts.push("Hold: " + scope.hold.label);
        if (scope.release)
            parts.push("Let go: " + scope.release.label);
        const overlay = overlaySummary(button);
        if (overlay)
            parts.push(overlay);
        return parts.join("    ") || normal(button.role === "volume");
    }

    readonly property var gestureNames: ({ tap: "press", double: "press twice", hold: "hold" })

    // The overlay actions of a button, in a few words: "Overlay: press twice dismisses".
    function overlaySummary(button) {
        const set = ["tap", "double", "hold"].filter(slot => button.overlay && button.overlay[slot]);
        return set.length ? "Overlay: " + set.map(slot => gestureNames[slot] + " " + (button.overlay[slot].id === "dismiss" ? "dismisses" : "expands")).join(", ") : "";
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

    function openButton(name, draftKey, row) {
        return open(buttonPage, { name: name, draftKey: draftKey, startIndex: row || 0 });
    }

    Backend {
        id: backend
    }

    Rectangle {
        anchors.fill: parent
        gradient: Gradient {
            GradientStop { position: 0; color: "#162030" }
            GradientStop { position: 0.6; color: "#0e131b" }
            GradientStop { position: 1; color: "#0a0d12" }
        }
    }

    QQC2.StackView {
        id: stack
        anchors.fill: parent
        focus: true
        initialItem: buttonsPage
        pushEnter: fadeIn
        pushExit: null
        popEnter: fadeIn
        popExit: null
        replaceEnter: fadeIn
        replaceExit: null
        onCurrentItemChanged: if (currentItem) currentItem.forceActiveFocus()
    }

    Transition {
        id: fadeIn

        NumberAnimation { property: "opacity"; from: 0; to: 1; duration: 140; easing.type: Easing.OutCubic }
    }

    Component {
        id: buttonsPage

        MenuPage {
            app: window
            title: "Remote buttons"
            hint: "OK: open    Back: close"
            entries: {
                const rows = backend.state.buttons.map((button, index) => ({
                    section: index === 0 ? "Your buttons" : "",
                    title: button.name,
                    detail: window.summary(button),
                    note: window.keyLabel(button.key),
                    run: () => window.openButton(button.name, button.saved === false ? button.key : "")
                }));
                rows.push({ section: "More", title: "Add a button", detail: "Press any button on the remote to set it up", run: () => window.open(capturePage) });
                // Back's routing (README, "Back"): one switch that writes or removes it in the file.
                const routing = backend.state.back_routing || { enabled: false, problem: "" };
                rows.push({
                    title: "Back closes the assistant",
                    note: routing.problem ? "Set in the file" : (routing.enabled ? "On" : "Off"),
                    detail: routing.problem || "Back closes an open card first, then the assistant; on the home screen it goes back to the app you came from",
                    enabled: !routing.problem,
                    run: () => window.apply({ op: "set_back_routing", enabled: !routing.enabled })
                });
                rows.push({ title: "Timing", detail: "How long a hold is, and how fast the volume moves", run: () => window.open(timingPage) });
                rows.push({ title: "Lights", detail: "Addresses of HyperHDR, LedFx and WLED", run: () => window.open(lightsPage) });
                rows.push({
                    title: "About",
                    detail: "Version " + (backend.state.version || "unknown"),
                    note: backend.updateAvailable ? "Update available" : "",
                    run: () => window.open(aboutPage)
                });
                rows.push({
                    danger: true,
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
            readonly property bool volumeKey: backend.state.buttons.some(other => other.key === key && other.role === "volume")

            title: name
            badge: window.keyLabel(key)
            // Once the button is gone (removed, reset away, or its last action taken off), so is
            // this page: back to the list. A button that is being set up has not existed yet.
            property bool existed: false

            function leaveIfGone() {
                if (button)
                    existed = true;
                else if ((existed || !draftKey) && QQC2.StackView.status === QQC2.StackView.Active)
                    stack.pop(null);
            }

            onButtonChanged: leaveIfGone()
            Component.onCompleted: leaveIfGone()
            QQC2.StackView.onActivated: leaveIfGone()

            function pick(scope, slot, current) {
                window.open(actionPage, { button: name, key: key, scope: scope, slot: slot, current: current, returnTo: page });
            }

            function pickOverlay(slot, current) {
                window.open(overlayPage, { button: name, key: key, slot: slot, current: current, returnTo: page });
            }

            function pickApp(then) {
                window.open(appsPage, { chosen: then });
            }

            entries: {
                const rows = [];
                const scopes = button ? button.scopes : [{ scope: "global", title: "In every app", tap: null, hold: null, press: null, release: null, double: null }];
                const perApp = button && button.mode === "apps";
                for (const scope of scopes) {
                    rows.push({
                        section: scope.title,
                        title: "Press",
                        detail: scope.tap && !navigation ? scope.tap.label : window.normal(volumeKey),
                        enabled: !navigation,
                        run: () => page.pick(scope.scope, "tap", scope.tap)
                    });
                    rows.push({
                        title: "Press twice",
                        detail: scope.double ? scope.double.label : "Nothing extra",
                        enabled: !navigation,
                        run: () => page.pick(scope.scope, "double", scope.double)
                    });
                    rows.push({
                        title: "Hold",
                        detail: scope.hold ? scope.hold.label : (scope.tap && !navigation ? "Nothing extra" : window.normal(volumeKey)),
                        run: () => page.pick(scope.scope, "hold", scope.hold)
                    });
                    // Only a button with a hold can run something as it goes down and as it is let go.
                    if (scope.hold) {
                        rows.push({
                            title: "As it goes down",
                            detail: scope.press ? scope.press.label : "Nothing extra",
                            run: () => page.pick(scope.scope, "press", scope.press)
                        });
                        rows.push({
                            title: "Let go after a hold",
                            detail: scope.release ? scope.release.label : "Nothing extra",
                            run: () => page.pick(scope.scope, "release", scope.release)
                        });
                    }
                    if (scope.scope.startsWith("app:"))
                        rows.push({ danger: true, title: "Remove " + scope.title, run: () => window.apply({ op: "remove_scope", button: name, scope: scope.scope }) });
                }
                // Only while Glance shows a small overlay that takes no keys (the doorbell camera, a
                // notification); at any other time the button does what is set above.
                const overlay = button ? button.overlay : { tap: null, double: null, hold: null };
                rows.push({
                    section: "While a camera or notification is on screen",
                    title: "Press",
                    detail: overlay.tap ? overlay.tap.label : "As above",
                    enabled: !navigation,
                    run: () => page.pickOverlay("tap", overlay.tap)
                });
                rows.push({
                    title: "Press twice",
                    detail: overlay.double ? overlay.double.label : "As above",
                    enabled: !navigation,
                    run: () => page.pickOverlay("double", overlay.double)
                });
                rows.push({
                    title: "Hold",
                    detail: overlay.hold ? overlay.hold.label : "As above",
                    run: () => page.pickOverlay("hold", overlay.hold)
                });
                const first = navigation ? "hold" : "tap";
                if (perApp || !button)
                    rows.push({
                        section: "This button",
                        title: perApp ? "Add an app" : "Set it for one app only",
                        detail: "The button gets its own actions while that app is open",
                        run: () => page.pickApp(app => {
                            stack.pop();
                            page.pick("app:" + app, first, null);
                        })
                    });
                if (!button)
                    return rows;
                // Actions that depend on what is on screen are written in config.toml, in the
                // button's "when" list. They are shown, kept as they are, and not edited here.
                if (button.when > 0)
                    rows.push({
                        section: "Depending on what is on screen",
                        title: button.when === 1 ? "1 action set in the file" : button.when + " actions set in the file",
                        detail: "Tried first; the actions above apply when none of them does",
                        enabled: false
                    });
                rows.push({
                    section: button.when > 0 || !perApp ? "This button" : "",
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
                rows.push({ danger: true, title: "Reset this button", detail: "Back to what a new install does with it", run: () => window.apply({ op: "reset", button: name }) });
                rows.push({
                    danger: true,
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

            readonly property var titles: ({ tap: "When pressed", hold: "When held", press: "As it goes down", release: "When let go after a hold", double: "When pressed twice" })
            readonly property var nothing: ({ tap: "Pressing does nothing of its own", hold: "Holding does nothing of its own", press: "Nothing runs as it goes down", release: "Nothing runs when it is let go", double: "Pressing twice does nothing of its own" })

            title: titles[slot]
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
                const rows = backend.state.presets.map((preset, index, presets) => ({
                    section: index === 0 || presets[index - 1].group !== preset.group ? preset.group : "",
                    title: preset.name,
                    note: current && current.preset === preset.id ? "Chosen now" : "",
                    detail: current && current.preset === preset.id && current.label !== preset.name ? current.label : "",
                    run: () => page.choose(preset)
                }));
                const chosen = kind => current && current.custom === kind ? current.text : "";
                const mark = kind => current && current.custom === kind ? "Chosen now" : "";
                rows.push({ section: "Custom", title: "Run a command", note: mark("command"), detail: chosen("command"), run: () => page.custom("command", "Run a command", "The program and its arguments, such as: kodi --fullscreen") });
                rows.push({ title: "Press keys", note: mark("keys"), detail: chosen("keys"), run: () => page.custom("keys", "Press keys", "Key names pressed together, such as: LEFTCTRL F") });
                rows.push({ title: "Send a CEC command", note: mark("cec"), detail: chosen("cec"), run: () => page.custom("cec", "Send a CEC command", "One of on, standby, as, volup, voldown, mute, or a frame such as: tx 10:36") });
                if (current)
                    rows.push({ danger: true, title: "Remove this action", detail: nothing[slot], run: () => page.send(null) });
                return rows;
            }
        }
    }

    // What one gesture does while an overlay is on screen: dismiss it, expand it, or as normal.
    Component {
        id: overlayPage

        MenuPage {
            id: page

            property string button: ""
            property string key: ""
            property string slot: "tap"
            property var current: null
            property var returnTo: null

            readonly property var titles: ({ tap: "Pressed with an overlay on screen", double: "Pressed twice with an overlay on screen", hold: "Held with an overlay on screen" })

            title: titles[slot]
            startIndex: current ? Math.max(0, backend.state.overlay_actions.findIndex(action => action.id === current.id)) : 0

            function send(action) {
                window.apply({ op: "set_overlay", button: button, key: key, slot: slot, action: action }, ok => {
                    if (ok)
                        stack.pop(returnTo);
                });
            }

            entries: {
                const rows = backend.state.overlay_actions.map((action, index) => ({
                    section: index === 0 ? "Glance overlay" : "",
                    title: action.name,
                    note: current && current.id === action.id ? "Chosen now" : "",
                    run: () => page.send(action.id)
                }));
                if (current)
                    rows.push({ danger: true, title: "As normal", detail: "The button does what it does without an overlay", run: () => page.send(null) });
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
                { danger: true, title: yes, detail: detail, run: () => proceed() }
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
                } else if (existing && existing.saved === false) {
                    stack.replace(page, buttonPage, { app: window, name: existing.name, draftKey: key });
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

            Column {
                anchors.centerIn: parent
                width: parent.width
                spacing: window.u * 1.4

                Rectangle {
                    anchors.horizontalCenter: parent.horizontalCenter
                    width: window.u * 7
                    height: width
                    radius: width / 2
                    color: window.card
                    border.width: window.u * 0.22
                    border.color: window.accent

                    Text {
                        anchors.centerIn: parent
                        text: page.remaining
                        color: window.ink
                        font.pixelSize: window.u * 3
                        font.weight: Font.DemiBold
                    }
                }
                Text {
                    width: parent.width
                    horizontalAlignment: Text.AlignHCenter
                    wrapMode: Text.Wrap
                    text: "Press the button you want to set up"
                    color: window.ink
                    font.pixelSize: window.u * 1.3
                }
                // Runs out as the time does.
                Rectangle {
                    anchors.horizontalCenter: parent.horizontalCenter
                    width: window.u * 14
                    height: window.u * 0.22
                    radius: height / 2
                    color: window.line

                    Rectangle {
                        height: parent.height
                        radius: parent.radius
                        color: window.accent
                        width: parent.width

                        NumberAnimation on width {
                            to: 0
                            duration: 15000
                        }
                    }
                }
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

    Component {
        id: aboutPage

        Page {
            title: "About"
            hint: "Back: go back"

            Column {
                anchors.fill: parent
                spacing: window.u * 0.9

                Text {
                    text: "Bigscreen Remote " + (backend.state.version || "")
                    color: window.ink
                    font.pixelSize: window.u * 1.2
                }
                Text {
                    width: parent.width
                    wrapMode: Text.Wrap
                    text: backend.updateAvailable ? "Version " + backend.latest + " is out. It is installed by itself at night, when this app is closed." : (backend.latest ? "This is the latest version. New versions are installed by themselves, at night." : "Could not check for a newer version.")
                    color: backend.updateAvailable ? window.accent : window.soft
                    font.pixelSize: window.u * 0.95
                }
                Text {
                    width: parent.width
                    wrapMode: Text.Wrap
                    text: "To install the latest version now, run this in a terminal on this computer. Your buttons are kept."
                    color: window.soft
                    font.pixelSize: window.u * 0.85
                }
                Rectangle {
                    width: parent.width
                    height: command.implicitHeight + window.u * 1.2
                    radius: window.u * 0.45
                    color: window.card
                    border.width: 1
                    border.color: window.line

                    Text {
                        id: command
                        anchors.verticalCenter: parent.verticalCenter
                        x: window.u * 0.8
                        width: parent.width - window.u * 1.6
                        wrapMode: Text.WrapAnywhere
                        text: "curl -fsSL https://github.com/Plasma-Bigscreen-Suite/bigscreen-remote/releases/latest/download/get.sh | sh"
                        color: window.ink
                        font.family: "monospace"
                        font.pixelSize: window.u * 0.72
                    }
                }
            }
        }
    }

    Component {
        id: timingPage

        MenuPage {
            id: page

            readonly property var timing: backend.state.timing

            title: "Timing"

            function range(from, to, step) {
                const values = [];
                for (let value = from; value <= to; value += step)
                    values.push(value);
                return values;
            }

            function pick(name, title, values) {
                window.open(choicePage, {
                    title: title,
                    values: values,
                    current: timing[name],
                    chosen: value => window.apply({ op: "set_timing", name: name, value: value }, ok => {
                        if (ok)
                            stack.pop(page);
                    })
                });
            }

            entries: [
                { section: "Every button", title: "Hold", note: window.seconds(timing.hold_ms), detail: "How long a button is kept down before it counts as held", run: () => page.pick("hold_ms", "Hold", page.range(300, 1500, 100)) },
                { title: "Press twice", note: window.seconds(timing.double_ms), detail: "How soon the second press has to come. A button with a press-twice action waits this long before a single press counts", run: () => page.pick("double_ms", "Press twice", page.range(200, 600, 50)) },
                { section: "Volume", title: "Wait before repeating", note: window.seconds(timing.ramp_delay_ms), detail: "How long a volume button is held before the volume keeps moving", run: () => page.pick("ramp_delay_ms", "Wait before repeating", page.range(200, 1000, 100)) },
                { title: "Repeat every", note: window.seconds(timing.ramp_period_ms), detail: "Longer is slower, and stops sooner after you let go", run: () => page.pick("ramp_period_ms", "Repeat every", page.range(100, 800, 50)) }
            ]
        }
    }

    Component {
        id: choicePage

        MenuPage {
            property var values: []
            property int current: 0
            property var chosen: null
            // The value in the file is offered too, when it is not one of the usual ones.
            readonly property var offered: values.indexOf(current) >= 0 ? values : values.concat([current]).sort((a, b) => a - b)

            startIndex: Math.max(0, offered.indexOf(current))
            entries: offered.map(value => ({
                title: window.seconds(value),
                note: value === current ? "Chosen now" : "",
                run: () => chosen(value)
            }))
        }
    }

    // For checking the app without a person at the TV: --page lights|timing|about|button:NAME[:ROW]|action:NAME[:SLOT]|overlay:NAME[:SLOT]|add, --shot FILE.
    Timer {
        interval: 700
        running: window.startPage !== ""
        onTriggered: {
            const [kind, name, slot] = window.startPage.split(":");
            if (kind === "lights")
                window.open(lightsPage);
            else if (kind === "timing")
                window.open(timingPage);
            else if (kind === "about")
                window.open(aboutPage);
            else if (kind === "button")
                window.openButton(name, "", Number(slot || 0));
            else if (kind === "action")
                window.open(actionPage, { button: name, scope: "global", slot: slot || "tap", current: backend.button(name).scopes[0][slot || "tap"] });
            else if (kind === "overlay")
                window.open(overlayPage, { button: name, key: backend.button(name).key, slot: slot || "tap", current: backend.button(name).overlay[slot || "tap"] });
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
