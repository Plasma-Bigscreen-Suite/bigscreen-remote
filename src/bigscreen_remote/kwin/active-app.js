// Tells Bigscreen Remote which app has the focus, so a button can do something different in
// each app, and which window is in front, so Back on the home screen can bring back the app
// that was in front before it. Reports the app's identity and KWin's window IDs only, never
// window titles or contents.
const SERVICE = "org.bigscreen.Remote", PATH = "/org/bigscreen/Remote", IFACE = "org.bigscreen.Remote";

// "launcher": the home screen, Plasma's desktop window. "app": an application window, one the
// home screen's task list shows. Overlays (Glance, the assistant, the home screen's own sidebar)
// are kept out of the task list, so they are "other", as are panels and dialogs of the shell.
function kind(w) {
    if (!w)
        return "";
    if (w.desktopWindow)
        return "launcher";
    if (w.normalWindow && !w.skipTaskbar)
        return "app";
    return "other";
}
function report() {
    const active = workspace.activeWindow;
    const id = active ? String(active.desktopFileName || active.resourceClass || "") : "";
    callDBus(SERVICE, PATH, IFACE, "ReportActiveApp", id);
    callDBus(SERVICE, PATH, IFACE, "ReportActiveWindow", active ? String(active.internalId) : "", kind(active));
}
function closed(w) {
    callDBus(SERVICE, PATH, IFACE, "ReportWindowClosed", String(w.internalId));
}
function watch(w) {
    w.desktopFileNameChanged.connect(report);
}
workspace.windowAdded.connect(watch);
workspace.windowActivated.connect(report);
workspace.windowRemoved.connect(closed);
workspace.windowList().forEach(watch);
report();
