"""Back's routing: what the settings app's "Back closes the assistant" switch writes.

One action per press of Back, and the first entry that holds wins:

1. A Glance overlay has the keyboard (`State` is `interactive` or `fullscreen`): the key as
   normal, so Glance closes its own card or menu, and nothing else happens.
2. The assistant is on screen (Assist's `Presented` is `true`): Assist's `back` command; the key
   is not passed on.
3. The home screen is in front and the app that was in front before it is still open: that app
   comes back; the key is not passed on.
4. Otherwise the key as normal.

These are ordinary `[state.NAME]` tables and `when` entries, so the file says what Back does."""

from typing import Any

KEY = "KEY_BACK"
_GLANCE = {
    "service": "org.bigscreen.Glance",
    "path": "/org/bigscreen/Glance",
    "interface": "org.bigscreen.Glance",
}
_ASSIST = {
    "service": "org.bigscreen.Assist",
    "path": "/org/bigscreen/Assist",
    "interface": "org.bigscreen.Assist",
}

STATES: dict[str, dict[str, str]] = {
    "glance": {**_GLANCE, "property": "State"},
    "assist_presented": {**_ASSIST, "property": "Presented"},
}
ASSIST_BACK: dict[str, Any] = {
    "dbus": {**_ASSIST, "method": "Execute", "args": ['{"id": "{id}", "command": "back"}']}
}
FOCUS_PREVIOUS: dict[str, Any] = {"focus": "previous"}
ENTRIES: list[dict[str, Any]] = [
    {"state": "glance", "in": ["interactive", "fullscreen"], "normal": True},
    {"state": "assist_presented", "equals": "true", "tap": ASSIST_BACK},
    {"state": "previous_app", "equals": "true", "tap": FOCUS_PREVIOUS},
]
# The states the entries test; an entry of the file that tests one of them otherwise is a conflict.
TESTED = frozenset(entry["state"] for entry in ENTRIES)
