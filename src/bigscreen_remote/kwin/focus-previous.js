// Brings back the app that was in front before the home screen. Run once, for Back on the home
// screen; Bigscreen Remote says which window that is.
callDBus("org.bigscreen.Remote", "/org/bigscreen/Remote", "org.bigscreen.Remote", "PreviousWindow", function (id) {
    const found = id ? workspace.windowList().find(w => String(w.internalId) === id) : null;
    if (found) {
        found.minimized = false;
        workspace.activeWindow = found;
    }
});
