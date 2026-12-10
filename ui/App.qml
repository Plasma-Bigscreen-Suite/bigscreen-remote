// Remote Settings' pages and the way between them. Main.qml loads this file, so that the window
// can say what is wrong when KDE Bigscreen UI is missing instead of staying empty.
import QtQuick
import QtQuick.Controls.Basic as QQC2
import org.kde.bigscreen.ui as BigscreenUI

FocusScope {
    id: root

    // The window: its unit, colours, backend, command line and quit().
    required property var shell

    // Pages draw with these, through their `app`, which is this object.
    readonly property int u: shell.u
    readonly property color ink: shell.ink
    readonly property color soft: shell.soft
    readonly property color card: shell.card
    readonly property color line: shell.line
    readonly property color accent: shell.accent
    readonly property color accentDeep: shell.accentDeep
    readonly property color alarm: shell.alarm
    readonly property var backend: shell.backend
    readonly property var navigationKeys: ["KEY_UP", "KEY_DOWN", "KEY_LEFT", "KEY_RIGHT", "KEY_ENTER", "KEY_KPENTER", "KEY_SELECT", "KEY_OK", "KEY_BACK", "KEY_ESC"]
    property bool rewriteAccepted: false

    focus: true
    // Back on the first page closes the app. While there is a page to go back to, the stack
    // view's own handler is nearer the focused row and takes Back first.
    BigscreenUI.BackHandler.onActivated: shell.quit()

    function open(component, properties) {
        return stack.push(component, Object.assign({ app: root }, properties || {}));
    }

    function goBack() {
        if (stack.depth > 1)
            stack.pop();
        else
            root.shell.quit();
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
        if (root.backend.state.comments_at_risk && !rewriteAccepted) {
            confirm("Save from this app?", "config.toml is rewritten without the comments typed into it. The file as it is now is kept as config.toml.bak.", "Save", () => {
                rewriteAccepted = true;
                stack.pop();
                root.backend.apply(command, done);
            });
            return;
        }
        root.backend.apply(command, done);
    }

    function openButton(name, draftKey, row) {
        return open(buttonPage, { name: name, draftKey: draftKey, startIndex: row || 0 });
    }

    BigscreenUI.StackView {
        id: stack
        anchors.fill: parent
        focus: true
        initialItem: buttonsPage
        // The page change as before, not the library's cross-fade: the new page fades in and
        // the old one goes at once. The view pops by itself on Back while it is deeper than one page.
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
            app: root
            title: "Remote buttons"
            hint: "OK: open    Back: close"
            entries: {
                const rows = root.backend.state.buttons.map((button, index) => ({
                    section: index === 0 ? "Your buttons" : "",
                    title: button.name,
                    detail: root.summary(button),
                    note: root.keyLabel(button.key),
                    run: () => root.openButton(button.name, button.saved === false ? button.key : "")
                }));
                rows.push({ section: "More", title: "Add a button", detail: "Press any button on the remote to set it up", run: () => root.open(capturePage) });
                // Back's routing (README, "Back"): one switch that writes or removes it in the file.
                const routing = root.backend.state.back_routing || { enabled: false, problem: "" };
                rows.push({
                    title: "Back closes the assistant",
                    note: routing.problem ? "Set in the file" : (routing.enabled ? "On" : "Off"),
                    detail: routing.problem || "Back closes an open card first, then the assistant; on the home screen it goes back to the app you came from",
                    enabled: !routing.problem,
                    run: () => root.apply({ op: "set_back_routing", enabled: !routing.enabled })
                });
                rows.push({ title: "Timing", detail: "How long a hold is, and how fast the volume moves", run: () => root.open(timingPage) });
                rows.push({ title: "Lights", detail: "Addresses of HyperHDR, LedFx and WLED", run: () => root.open(lightsPage) });
                rows.push({
                    title: "About",
                    detail: "Version " + (root.backend.state.version || "unknown"),
                    note: root.backend.updateAvailable ? "Update available" : "",
                    run: () => root.open(aboutPage)
                });
                rows.push({
                    danger: true,
                    title: "Reset every button",
                    detail: "Back to how a new install starts",
                    run: () => root.confirm("Reset every button?", "Buttons you added are removed.", "Reset", () => root.apply({ op: "reset_all" }, () => stack.pop()))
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
            readonly property var button: root.backend.button(name)
            readonly property string key: button ? button.key : draftKey
            readonly property bool navigation: root.navigationKeys.indexOf(key) >= 0
            readonly property bool volumeKey: root.backend.state.buttons.some(other => other.key === key && other.role === "volume")

            title: name
            badge: root.keyLabel(key)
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
                root.open(actionPage, { button: name, key: key, scope: scope, slot: slot, current: current, returnTo: page });
            }

            function pickOverlay(slot, current) {
                root.open(overlayPage, { button: name, key: key, slot: slot, current: current, returnTo: page });
            }

            function pickApp(then) {
                root.open(appsPage, { chosen: then });
            }

            entries: {
                const rows = [];
                const scopes = button ? button.scopes : [{ scope: "global", title: "In every app", tap: null, hold: null, press: null, release: null, double: null }];
                const perApp = button && button.mode === "apps";
                for (const scope of scopes) {
                    rows.push({
                        section: scope.title,
                        title: "Press",
                        detail: scope.tap && !navigation ? scope.tap.label : root.normal(volumeKey),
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
                        detail: scope.hold ? scope.hold.label : (scope.tap && !navigation ? "Nothing extra" : root.normal(volumeKey)),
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
                        rows.push({ danger: true, title: "Remove " + scope.title, run: () => root.apply({ op: "remove_scope", button: name, scope: scope.scope }) });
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
                    run: () => root.apply({ op: "set_mode", button: name, mode: perApp ? "global" : "apps" })
                });
                rows.push({
                    title: "Rename",
                    run: () => root.open(textPage, {
                        title: "Rename " + name,
                        value: name,
                        help: "The name is only a label.",
                        accept: text => root.apply({ op: "rename", button: name, name: text }, ok => {
                            if (ok) {
                                page.name = text.trim();
                                stack.pop(page);
                            }
                        })
                    })
                });
                rows.push({ danger: true, title: "Reset this button", detail: "Back to what a new install does with it", run: () => root.apply({ op: "reset", button: name }) });
                rows.push({
                    danger: true,
                    title: "Remove this button",
                    detail: "It works as a normal key again",
                    run: () => root.confirm("Remove " + name + "?", "It works as a normal key again.", "Remove", () => root.apply({ op: "remove", button: name }, () => stack.pop(null)))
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
            startIndex: current ? Math.max(0, root.backend.state.presets.findIndex(preset => preset.id === current.preset)) : 0

            function send(action) {
                root.apply({ op: "set_action", button: button, key: key, scope: scope, slot: slot, action: action }, ok => {
                    if (ok)
                        stack.pop(returnTo);
                });
            }

            function ask(title, help, value, accept) {
                root.open(textPage, { title: title, help: help, value: value, accept: accept });
            }

            function choose(preset) {
                const value = current && current.preset === preset.id ? current.value : "";
                if (preset.ask === "app")
                    root.open(appsPage, { chosen: app => page.send({ preset: preset.id, value: app }) });
                else if (preset.ask === "key")
                    page.ask(preset.name, "Type the key's name, such as F5, SPACE or PLAYPAUSE.", root.keyLabel(value), text => page.send({ preset: preset.id, value: text }));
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
                const rows = root.backend.state.presets.map((preset, index, presets) => ({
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
            startIndex: current ? Math.max(0, root.backend.state.overlay_actions.findIndex(action => action.id === current.id)) : 0

            function send(action) {
                root.apply({ op: "set_overlay", button: button, key: key, slot: slot, action: action }, ok => {
                    if (ok)
                        stack.pop(returnTo);
                });
            }

            entries: {
                const rows = root.backend.state.overlay_actions.map((action, index) => ({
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
            entries: root.backend.state.apps.map(app => ({
                title: app.name,
                note: app.id === root.backend.state.active_app ? "open now" : "",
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
                { title: "Cancel", run: () => root.goBack() },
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
                const existing = root.backend.state.buttons.find(button => button.key === key);
                if (key === "") {
                    root.goBack();
                } else if (existing && existing.saved === false) {
                    stack.replace(page, buttonPage, { app: root, name: existing.name, draftKey: key });
                } else if (existing) {
                    stack.replace(page, buttonPage, { app: root, name: existing.name });
                } else {
                    // This page is gone by the time the name is saved, and its names (stack,
                    // root, buttonPage) go with it: `accept` keeps its own.
                    const pages = stack, app = root, next = buttonPage;
                    stack.replace(page, textPage, {
                        app: root,
                        title: "Name the " + root.keyLabel(key) + " button",
                        help: "A short name, such as star or netflix.",
                        value: root.keyLabel(key).toLowerCase(),
                        accept: text => {
                            if (text.trim())
                                pages.replace(pages.currentItem, next, { app: app, name: text.trim(), draftKey: key });
                        }
                    });
                }
            }

            Component.onCompleted: root.backend.captureKey(remaining, pressed)

            Timer {
                interval: 1000
                running: page.remaining > 0
                repeat: true
                onTriggered: page.remaining -= 1
            }

            Column {
                anchors.centerIn: parent
                width: parent.width
                spacing: root.u * 1.4

                Rectangle {
                    anchors.horizontalCenter: parent.horizontalCenter
                    width: root.u * 7
                    height: width
                    radius: width / 2
                    color: root.card
                    border.width: root.u * 0.22
                    border.color: root.accent

                    Text {
                        anchors.centerIn: parent
                        text: page.remaining
                        color: root.ink
                        font.pixelSize: root.u * 3
                        font.weight: Font.DemiBold
                    }
                }
                Text {
                    width: parent.width
                    horizontalAlignment: Text.AlignHCenter
                    wrapMode: Text.Wrap
                    text: "Press the button you want to set up"
                    color: root.ink
                    font.pixelSize: root.u * 1.3
                }
                // Runs out as the time does.
                Rectangle {
                    anchors.horizontalCenter: parent.horizontalCenter
                    width: root.u * 14
                    height: root.u * 0.22
                    radius: height / 2
                    color: root.line

                    Rectangle {
                        height: parent.height
                        radius: parent.radius
                        color: root.accent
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

            readonly property var lights: root.backend.state.lights

            title: "Lights"

            function edit(title, help, value, change) {
                root.open(textPage, {
                    title: title,
                    help: help,
                    value: value,
                    accept: text => {
                        const next = Object.assign({}, lights);
                        change(next, text.trim());
                        root.backend.apply({ op: "set_lights", lights: next }, ok => {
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
                spacing: root.u * 0.9

                Text {
                    text: "Bigscreen Remote " + (root.backend.state.version || "")
                    color: root.ink
                    font.pixelSize: root.u * 1.2
                }
                Text {
                    width: parent.width
                    wrapMode: Text.Wrap
                    text: root.backend.updateAvailable ? "Version " + root.backend.latest + " is out. It is installed by itself at night, when this app is closed." : (root.backend.latest ? "This is the latest version. New versions are installed by themselves, at night." : "Could not check for a newer version.")
                    color: root.backend.updateAvailable ? root.accent : root.soft
                    font.pixelSize: root.u * 0.95
                }
                Text {
                    width: parent.width
                    wrapMode: Text.Wrap
                    text: "To install the latest version now, run this in a terminal on this computer. Your buttons are kept."
                    color: root.soft
                    font.pixelSize: root.u * 0.85
                }
                Rectangle {
                    width: parent.width
                    height: command.implicitHeight + root.u * 1.2
                    radius: root.u * 0.45
                    color: root.card
                    border.width: 1
                    border.color: root.line

                    Text {
                        id: command
                        anchors.verticalCenter: parent.verticalCenter
                        x: root.u * 0.8
                        width: parent.width - root.u * 1.6
                        wrapMode: Text.WrapAnywhere
                        text: "curl -fsSL https://github.com/Plasma-Bigscreen-Suite/bigscreen-remote/releases/latest/download/get.sh | sh"
                        color: root.ink
                        font.family: "monospace"
                        font.pixelSize: root.u * 0.72
                    }
                }
            }
        }
    }

    Component {
        id: timingPage

        MenuPage {
            id: page

            readonly property var timing: root.backend.state.timing

            title: "Timing"

            function range(from, to, step) {
                const values = [];
                for (let value = from; value <= to; value += step)
                    values.push(value);
                return values;
            }

            function pick(name, title, values) {
                root.open(choicePage, {
                    title: title,
                    values: values,
                    current: timing[name],
                    chosen: value => root.apply({ op: "set_timing", name: name, value: value }, ok => {
                        if (ok)
                            stack.pop(page);
                    })
                });
            }

            entries: [
                { section: "Every button", title: "Hold", note: root.seconds(timing.hold_ms), detail: "How long a button is kept down before it counts as held", run: () => page.pick("hold_ms", "Hold", page.range(300, 1500, 100)) },
                { title: "Press twice", note: root.seconds(timing.double_ms), detail: "How soon the second press has to come. A button with a press-twice action waits this long before a single press counts", run: () => page.pick("double_ms", "Press twice", page.range(200, 600, 50)) },
                { section: "Volume", title: "Wait before repeating", note: root.seconds(timing.ramp_delay_ms), detail: "How long a volume button is held before the volume keeps moving", run: () => page.pick("ramp_delay_ms", "Wait before repeating", page.range(200, 1000, 100)) },
                { title: "Repeat every", note: root.seconds(timing.ramp_period_ms), detail: "Longer is slower, and stops sooner after you let go", run: () => page.pick("ramp_period_ms", "Repeat every", page.range(100, 800, 50)) }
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
                title: root.seconds(value),
                note: value === current ? "Chosen now" : "",
                run: () => chosen(value)
            }))
        }
    }

    // For checking the app without a person at the TV: --page lights|timing|about|button:NAME[:ROW]|action:NAME[:SLOT]|overlay:NAME[:SLOT]|add, --shot FILE.
    Timer {
        interval: 700
        running: root.shell.startPage !== ""
        onTriggered: {
            const [kind, name, slot] = root.shell.startPage.split(":");
            if (kind === "lights")
                root.open(lightsPage);
            else if (kind === "timing")
                root.open(timingPage);
            else if (kind === "about")
                root.open(aboutPage);
            else if (kind === "button")
                root.openButton(name, "", Number(slot || 0));
            else if (kind === "action")
                root.open(actionPage, { button: name, scope: "global", slot: slot || "tap", current: root.backend.button(name).scopes[0][slot || "tap"] });
            else if (kind === "overlay")
                root.open(overlayPage, { button: name, key: root.backend.button(name).key, slot: slot || "tap", current: root.backend.button(name).overlay[slot || "tap"] });
            else if (kind === "add")
                root.open(capturePage);
        }
    }
}
