"""The syntax of D-Bus names, as the D-Bus specification gives it.

A name in the config is checked here, so a mistake is reported when the file is read and not when
a button is pressed."""

import re

NAME_MAX = 255  # bus names, interface names and member names
_ELEMENT = r"[A-Za-z_][A-Za-z0-9_]*"
_BUS_ELEMENT = r"[A-Za-z_-][A-Za-z0-9_-]*"
_BUS_NAME = re.compile(rf"{_BUS_ELEMENT}(\.{_BUS_ELEMENT})+")
_INTERFACE = re.compile(rf"{_ELEMENT}(\.{_ELEMENT})+")
_MEMBER = re.compile(_ELEMENT)
_PATH = re.compile(r"/|(/[A-Za-z0-9_]+)+")


def _name(value: object, pattern: re.Pattern[str], must_be: str) -> str:
    if not isinstance(value, str) or len(value) > NAME_MAX or not pattern.fullmatch(value):
        raise ValueError(must_be)
    return value


def bus_name(value: object) -> str:
    """A well-known bus name. A unique name (":1.42") changes with every start, so it is refused."""
    return _name(value, _BUS_NAME, "must be a D-Bus service name such as org.example.Service")


def object_path(value: object) -> str:
    if not isinstance(value, str) or not _PATH.fullmatch(value):
        raise ValueError("must be a D-Bus object path such as /org/example/Service")
    return value


def interface_name(value: object) -> str:
    return _name(value, _INTERFACE, "must be a D-Bus interface name such as org.example.Service")


def member_name(value: object) -> str:
    """A method or property name."""
    return _name(value, _MEMBER, "must be a D-Bus member name such as Execute")
