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


def signal(interface, member, *body, path="/", sender=None):
    return SimpleNamespace(
        message_type=MessageType.SIGNAL,
        interface=interface,
        member=member,
        path=path,
        sender=sender,
        body=list(body),
    )


class FakeMessageBus:
    def __init__(self):
        self.calls: list[tuple[str, tuple]] = []
        self.messages: list = []
        self.replies: dict[str, object] = {}
        self.handlers: list = []
        self.exported: list[tuple[str, object]] = []
        self.name_reply = RequestNameReply.PRIMARY_OWNER
        self.requested: list[str] = []
        self.disconnected = False

    async def call(self, message):
        self.calls.append((message.member, tuple(message.body)))
        self.messages.append(message)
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


class FakePeer:
    """A service on a FakeMessageBus: it owns a bus name, has properties and takes method calls.

    It answers what the bus itself is asked about the name (GetNameOwner) and what the service
    is asked (Properties.Get, and any method, recorded in `executed`), and it sends the signals a
    real service and the bus would send when it starts, stops or changes a property."""

    def __init__(self, bus, name, path, *, unique=":1.50", **properties):
        from dbus_next import Variant

        self.variant = Variant
        self.bus = bus
        self.name = name
        self.path = path
        self.unique = unique
        self.properties = dict(properties)
        self.running = True
        self.executed: list[tuple[str, tuple]] = []
        self.answer = reply("")
        for member in ("GetNameOwner", "Get"):
            bus.replies[member] = self._route(member, getattr(self, f"_{member.lower()}"))

    def _route(self, member, mine):
        """Answer for this peer's name; leave every other name to whoever was asked before."""
        earlier = self.bus.replies.get(member)

        def answer(message):
            asked = message.body[0] if member == "GetNameOwner" else message.destination
            if asked == self.name:
                return mine(message)
            if earlier is None:
                return error("org.freedesktop.DBus.Error.NameHasNoOwner")
            return earlier(message)

        return answer

    def _getnameowner(self, message):
        return reply(self.unique) if self.running else error("org.freedesktop.DBus.Error.NameHasNoOwner")

    def _get(self, message):
        interface, name = message.body
        if not self.running:
            return error("org.freedesktop.DBus.Error.ServiceUnknown")
        if message.path != self.path or interface != self.name or name not in self.properties:
            return error("org.freedesktop.DBus.Error.UnknownProperty")
        return reply(self._variant(self.properties[name]))

    def _variant(self, value):
        kind = "b" if isinstance(value, bool) else "s" if isinstance(value, str) else "i"
        return self.variant(kind if isinstance(value, bool | str | int) else "d", value)

    def method(self, member):
        """Take calls of `member`, as the service would."""

        def answer(message):
            if message.destination != self.name or not self.running:
                return error("org.freedesktop.DBus.Error.ServiceUnknown")
            self.executed.append((member, tuple(message.body)))
            return self.answer

        self.bus.replies[member] = answer

    def set(self, name, value):
        """Change a property and say so, as the service would."""
        self.properties[name] = value
        self.bus.emit(
            signal(
                "org.freedesktop.DBus.Properties",
                "PropertiesChanged",
                self.name,
                {name: self._variant(value)},
                [],
                path=self.path,
                sender=self.unique,
            )
        )

    def invalidate(self, name, value):
        """Change a property and only say that it changed."""
        self.properties[name] = value
        self.bus.emit(
            signal(
                "org.freedesktop.DBus.Properties",
                "PropertiesChanged",
                self.name,
                {},
                [name],
                path=self.path,
                sender=self.unique,
            )
        )

    def stop(self):
        self.running = False
        self._owner_changed(self.unique, "")

    def start(self, unique):
        self.running = True
        old, self.unique = "", unique
        self._owner_changed(old, unique)

    def _owner_changed(self, old, new):
        self.bus.emit(
            signal(
                "org.freedesktop.DBus",
                "NameOwnerChanged",
                self.name,
                old,
                new,
                path="/org/freedesktop/DBus",
                sender="org.freedesktop.DBus",
            )
        )
