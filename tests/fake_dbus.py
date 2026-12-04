"""A stand-in for a dbus-next MessageBus: records calls and answers them from a table."""

from types import SimpleNamespace

from dbus_next import MessageType
from dbus_next.constants import RequestNameReply


def reply(*body, unix_fds=()):
    return SimpleNamespace(
        message_type=MessageType.METHOD_RETURN, body=list(body), unix_fds=list(unix_fds), error_name=None
    )


def error(name="org.freedesktop.DBus.Error.Failed"):
    return SimpleNamespace(message_type=MessageType.ERROR, body=["failed"], unix_fds=[], error_name=name)


def signal(interface, member, *body, path="/"):
    return SimpleNamespace(
        message_type=MessageType.SIGNAL, interface=interface, member=member, path=path, body=list(body)
    )


class FakeMessageBus:
    def __init__(self):
        self.calls: list[tuple[str, tuple]] = []
        self.replies: dict[str, object] = {}
        self.handlers: list = []
        self.exported: list[tuple[str, object]] = []
        self.name_reply = RequestNameReply.PRIMARY_OWNER
        self.requested: list[str] = []
        self.disconnected = False

    async def call(self, message):
        self.calls.append((message.member, tuple(message.body)))
        answer = self.replies.get(message.member, reply())
        if isinstance(answer, Exception):
            raise answer
        return answer(message) if callable(answer) else answer

    def add_message_handler(self, handler):
        self.handlers.append(handler)

    def emit(self, message):
        for handler in self.handlers:
            handler(message)

    def export(self, path, interface):
        self.exported.append((path, interface))

    async def request_name(self, name, flags=None):
        self.requested.append(name)
        return self.name_reply

    def disconnect(self):
        self.disconnected = True

    def members(self):
        return [member for member, _ in self.calls]
