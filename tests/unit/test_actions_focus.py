"""The `focus` action: bring back the application that was in front before the home screen."""

import logging

import pytest

from bigscreen_remote.actions import ActionError, ActionRunner, FocusSpec, parse_action
from tests.fakes import FakeRunner, FakeSink, FakeTv


class Windows:
    def __init__(self, result=True, error=None):
        self.calls = 0
        self.result = result
        self.error = error

    def focus_previous(self) -> bool:
        self.calls += 1
        if self.error:
            raise self.error
        return self.result


def runner(windows):
    return ActionRunner(sink=FakeSink(), tv=FakeTv(), commands=FakeRunner(), windows=windows)


def test_it_is_read():
    assert parse_action({"focus": "previous"}, "p") == FocusSpec("previous")


@pytest.mark.parametrize("value", ["next", "", 1, True])
def test_only_previous_is_known(value):
    with pytest.raises(ActionError, match='p: focus must be "previous"'):
        parse_action({"focus": value}, "p")


def test_it_asks_the_window_tracker():
    windows = Windows()
    runner(windows).run(FocusSpec("previous"), owner="back")
    assert windows.calls == 1


def test_without_a_tracker_or_when_it_cannot_it_says_so(caplog):
    with caplog.at_level(logging.WARNING):
        runner(None).run(FocusSpec("previous"), owner="back")
        runner(Windows(result=False)).run(FocusSpec("previous"), owner="back")
    assert caplog.text.count("Button back: cannot bring back the previous app") == 2


def test_a_failure_is_logged_and_not_raised(caplog):
    with caplog.at_level(logging.ERROR):
        runner(Windows(error=RuntimeError("boom"))).run(FocusSpec("previous"), owner="back")
    assert "Action of button back failed" in caplog.text
