"""What the router does with every button of a config: each key, in a few apps, tapped, held
and repeated. Kept free of anything newer than release 0.4.1, so the same code records the
decisions of that release (tests/fixtures/decisions-0.4.1.json) and checks this one against them."""

from bigscreen_remote import keycodes
from bigscreen_remote.config import parse
from bigscreen_remote.ports import InputEvent
from bigscreen_remote.router import Router
from tests.fakes import FakeActions, FakeApps, FakeClock, FakeSink, FakeTv

# A config of the kind an earlier release was given by hand: per-app bindings, a default, an
# action list, repeat, hold alone, a volume key as a button.
PER_APP = """
[buttons.star]
key = "KEY_F5"
default = { tap = { cec = "as" }, repeat = true }
apps.kodi = { hold = { command = ["kodi-send", "--action=Info"] } }

[buttons.star.apps."org.kde.dolphin"]
tap = [{ keys = ["KEY_LEFTCTRL", "KEY_F"] }, { cec = "mute" }]
hold = { nothing = true }

[buttons.mute]
key = "KEY_MUTE"
global = { hold = { cec = "standby" } }

[buttons.back]
key = "KEY_BACK"
apps.kodi = { tap = { keys = ["KEY_BACK"] }, hold = { keys = ["KEY_ESC"] } }
"""
PLAIN_KEYS = ("KEY_UP", "KEY_ENTER", "KEY_BACK", "KEY_HOMEPAGE", "KEY_A", "KEY_F5", "KEY_INFO")
APPS = (None, "org.kde.dolphin", "kodi")
GESTURES = {
    "tap": ((1, 0.05), (0, 0)),
    "hold": ((1, 1.0), (0, 0)),
    "repeat": ((1, 0.3), (2, 0.1), (2, 0.1), (0, 0)),
}


def _keys(text: str) -> list[int]:
    config = parse(text)
    volume = (config.volume.up, config.volume.down, config.volume.mute)
    return sorted({*config.buttons, *volume, *(keycodes.code(name) for name in PLAIN_KEYS)})


def decisions(text: str, **router_options) -> list[dict]:
    found = []
    for code in _keys(text):
        for app in APPS:
            for gesture, steps in GESTURES.items():
                sink, tv, actions, clock = FakeSink(), FakeTv(), FakeActions(), FakeClock()
                router = Router(
                    parse(text),
                    sink=sink,
                    tv=tv,
                    apps=FakeApps(app),
                    actions=actions,
                    clock=clock,
                    **router_options,
                )
                for value, wait in steps:
                    router.handle(InputEvent("kbd", keycodes.EV_KEY, code, value))
                    clock.advance(wait)
                found.append(
                    {
                        "key": keycodes.name(code),
                        "app": app,
                        "gesture": gesture,
                        "sink": [repr(event) for event in sink.events],
                        "actions": [[repr(spec), owner] for spec, owner in actions.ran],
                        "volume": [repr(step) for step in tv.volumes],
                    }
                )
    return found
