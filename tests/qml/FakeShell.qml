// Stands in for Main.qml's window in the tests: the unit, the colours, quit(), and a backend that
// records every command instead of sending it to the daemon.
import QtQuick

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
    function quit() { quits += 1; }

    property QtObject backend: QtObject {
        property var commands: []
        property var captures: []
        property bool reachable: true
        property string problem: ""
        property string latest: ""
        property bool updateAvailable: false
        property var state: ({
            version: "0.1.0", error: "", comments_at_risk: true, active_app: "kodi",
            buttons: [
                { name: "lights", key: "KEY_COMPOSE", role: "", saved: true, mode: "global", when: 0,
                  overlay: { tap: null, double: null, hold: null },
                  scopes: [{ scope: "global", title: "In every app", tap: { label: "Lights: next mode", preset: "lights-cycle" },
                             hold: null, press: null, release: null, double: null }] },
                { name: "power", key: "KEY_POWER", role: "", saved: true, mode: "global", when: 0,
                  overlay: { tap: null, double: null, hold: null },
                  scopes: [{ scope: "global", title: "In every app", tap: null, hold: null, press: null, release: null, double: null }] }
            ],
            presets: [{ id: "play-pause", name: "Play or pause", group: "Media", ask: "" },
                      { id: "lights-cycle", name: "Lights: next mode", group: "Lights", ask: "" }],
            overlay_actions: [{ id: "dismiss", name: "Dismiss the overlay" }, { id: "expand", name: "Expand the overlay" }],
            apps: [{ id: "kodi", name: "Kodi" }],
            timing: { hold_ms: 600, double_ms: 300, ramp_delay_ms: 400, ramp_period_ms: 300 },
            lights: {},
            back_routing: { enabled: false, problem: "" }
        })

        function apply(command, done) {
            commands = commands.concat([command]);
            if (done)
                done(true);
        }
        function captureKey(seconds, done) {
            captures = captures.concat([seconds]);
        }
        function button(name) {
            return state.buttons.find(button => button.name === name && button.saved !== false);
        }
    }
}
