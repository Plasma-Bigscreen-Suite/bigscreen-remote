// Tells Bigscreen Remote which app has the focus, so a button can do something different in
// each app. Reports the app's identity only, never window titles or contents.
function report() {
    const active = workspace.activeWindow;
    const id = active ? String(active.desktopFileName || active.resourceClass || "") : "";
    callDBus("org.bigscreen.Remote", "/org/bigscreen/Remote",
             "org.bigscreen.Remote", "ReportActiveApp", id);
}
function watch(w) {
    w.desktopFileNameChanged.connect(report);
}
workspace.windowAdded.connect(watch);
workspace.windowActivated.connect(report);
workspace.windowList().forEach(watch);
report();
