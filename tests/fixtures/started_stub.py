"""A stand-in service that D-Bus starts on demand: it writes "started" to the file named by its
second argument and owns the bus name given as its first, on the bus that started it.

Started only by the private bus of tests/component/test_back_bus.py, never by hand."""

import asyncio
import os
import sys

from dbus_next.aio import MessageBus


async def main(name: str) -> None:
    # The bus that started this program; never the desktop's own session bus.
    bus = await MessageBus(bus_address=os.environ["DBUS_STARTER_ADDRESS"]).connect()
    await bus.request_name(name)
    await bus.wait_for_disconnect()


if __name__ == "__main__":
    with open(sys.argv[2], "a", encoding="utf-8") as handle:
        handle.write("started\n")
    asyncio.run(main(sys.argv[1]))
