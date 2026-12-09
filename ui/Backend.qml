// Talks to the daemon. The app keeps no rules of its own: it shows `state` and sends commands.
import QtQuick
import org.kde.plasma.workspace.dbus as DBus

QtObject {
    id: backend

    property var state: ({ version: "", error: "", comments_at_risk: false, active_app: "", buttons: [], presets: [], overlay_actions: [], apps: [], lights: {}, timing: {} })
    property bool reachable: true
    property string problem: ""
    // The newest release's version, once GitHub has answered; "" until then or when offline.
    property string latest: ""
    readonly property bool updateAvailable: newer(latest, state.version)

    function newer(one, other) {
        if (!one || !other)
            return false;
        const a = one.split(".").map(Number), b = other.split(".").map(Number);
        for (let index = 0; index < Math.max(a.length, b.length); index++) {
            if ((a[index] || 0) !== (b[index] || 0))
                return (a[index] || 0) > (b[index] || 0);
        }
        return false;
    }

    // Asks GitHub which release is the newest. Nothing is sent but the request itself.
    function checkForUpdate() {
        const request = new XMLHttpRequest();
        request.onreadystatechange = () => {
            if (request.readyState !== XMLHttpRequest.DONE || request.status !== 200)
                return;
            try {
                backend.latest = String(JSON.parse(request.responseText).tag_name || "").replace(/^v/, "");
            } catch (error) {
                backend.latest = "";
            }
        };
        request.open("GET", "https://api.github.com/repos/Plasma-Bigscreen-Suite/bigscreen-remote/releases/latest");
        request.send();
    }

    function call(member, args, done) {
        const reply = DBus.SessionBus.asyncCall({
            service: "org.bigscreen.Remote",
            path: "/org/bigscreen/Remote",
            iface: "org.bigscreen.Remote.Settings",
            member: member,
            arguments: args
        });
        reply.finished.connect(() => {
            backend.reachable = !reply.isError;
            if (!reply.isError)
                done(String(reply.value));  // every method answers with text; make it a JS string
            reply.destroy();
        });
    }

    function refresh(done) {
        call("GetState", [], text => {
            backend.state = JSON.parse(text);
            if (done)
                done();
        });
    }

    // Sends one change. `done(true)` once it is saved; a problem is shown and nothing changes.
    function apply(command, done) {
        call("Apply", [JSON.stringify(command)], result => {
            backend.problem = result;
            refresh(() => {
                if (done)
                    done(result === "");
            });
        });
    }

    function captureKey(seconds, done) {
        call("CaptureKey", [new DBus.double(seconds)], done);
    }

    // A button that is in the config. A volume key with nothing set for it is listed, but is
    // not one yet: it is set up the way a new button is.
    function button(name) {
        return state.buttons.find(button => button.name === name && button.saved !== false);
    }

    Component.onCompleted: {
        refresh();
        checkForUpdate();
    }
}
