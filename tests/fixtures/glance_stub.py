"""A stand-in for Glance that D-Bus starts on demand: owns org.bigscreen.Glance on the bus that
started it and appends every Execute request to the file named by its first argument.

Started only by the private bus of tests/component/test_activation.py, never by hand."""

import asyncio
import json
import os
import sys

from dbus_next.aio import MessageBus
from dbus_next.service import ServiceInterface, method

NAME = "org.bigscreen.Glance"


class Glance(ServiceInterface):
    def __init__(self, record: str) -> None:
        super().__init__(NAME)
        self.record = record

    @method()
    def Execute(self, request: "s") -> "s":  # noqa: F821
        with open(self.record, "a", encoding="utf-8") as handle:
            handle.write(request + "\n")
        return json.dumps({"id": json.loads(request)["id"], "ok": True, "result": {"overlay_id": "o1"}})


async def main(record: str) -> None:
    # The bus that started this program; never the desktop's own session bus.
    bus = await MessageBus(bus_address=os.environ["DBUS_STARTER_ADDRESS"]).connect()
    bus.export("/org/bigscreen/Glance", Glance(record))
    await bus.request_name(NAME)
    await bus.wait_for_disconnect()


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1]))
