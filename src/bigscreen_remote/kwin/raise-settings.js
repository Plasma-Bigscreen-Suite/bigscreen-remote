// Puts the Remote Settings app's window in front. Run once, when its tile is pressed while the
// app is already open.
const found = workspace.windowList().find(w => w.caption === "Remote Settings" && w.normalWindow);
if (found) {
    found.minimized = false;
    workspace.activeWindow = found;
}
