"""Stands in for cec-client in tests: prints traffic lines and answers commands on stdin.

    fake_cec_client.py [--transcript FILE] [--log FILE] [--exit-after N] [--hang]
                       [--partial-line] [--refuse-start] [--binary] [--no-ready]
                       [--ignore-term] [--power HEX]

Every line read from stdin is appended to --log. "tx FRAME" is echoed as outgoing traffic,
"pow 0" and a raw power query ("tx 10:8f") get the TV's answer, taken from --power (default 00, on)."""

import argparse
import signal
import sys
import time

parser = argparse.ArgumentParser()
parser.add_argument("--transcript")
parser.add_argument("--log")
parser.add_argument("--exit-after", type=int)
parser.add_argument("--hang", action="store_true")
parser.add_argument("--partial-line", action="store_true")
parser.add_argument("--refuse-start", action="store_true")
parser.add_argument("--binary", action="store_true")
parser.add_argument("--no-ready", action="store_true")
parser.add_argument("--ignore-term", action="store_true")
parser.add_argument("--power", default="00")
args, _ = parser.parse_known_args()
if args.ignore_term:
    signal.signal(signal.SIGTERM, signal.SIG_IGN)


def out(text: str, end: str = "\n") -> None:
    sys.stdout.write(text + end)
    sys.stdout.flush()


def traffic(direction: str, frame: str) -> None:
    out(f"TRAFFIC: [{int(time.monotonic() * 1000) % 100000:16d}]\t{direction} {frame}")


if args.log:
    with open(args.log, "a") as log:
        log.write("START\n")
if args.refuse_start:
    out(
        "ERROR:   [            1000]\terror opening serial port '/dev/ttyACM0': Couldn't lock the serial port"
    )
    out("unable to open the device on port /dev/ttyACM0")
    sys.exit(1)
if args.hang:
    out("waiting for input")
    time.sleep(60)
    sys.exit(0)
if not args.no_ready:
    out("opening a connection to the CEC adapter...")
    out("waiting for input")
if args.binary:
    sys.stdout.buffer.write(b"\xff\xfe\x00 not text\n")
    sys.stdout.buffer.flush()
if args.transcript:
    with open(args.transcript) as transcript:
        for line in transcript:
            out(line.rstrip("\n"))
if args.partial_line:
    out("TRAFFIC: [             900]\t>> 0f:82:10", end="")
    sys.exit(0)

ECHO = {
    "on 0": ["10:04"],
    "standby 0": ["10:36"],
    "as": ["1f:82:10:00"],
    "volup": ["15:44:41", "15:45"],
    "voldown": ["15:44:42", "15:45"],
    "mute": ["15:44:43", "15:45"],
}
for count, line in enumerate(sys.stdin, start=1):
    command = line.strip()
    if args.log:
        with open(args.log, "a") as log:
            log.write(command + "\n")
    if command.startswith("tx "):
        traffic("<<", command[3:])
        if command[4:] == "0:8f":  # a power query to the TV, from whatever address
            traffic(">>", f"0{command[3]}:90:{args.power}")
    elif command == "pow 0":
        traffic("<<", "10:8f")
        traffic(">>", f"01:90:{args.power}")
    else:
        for frame in ECHO.get(command, []):
            traffic("<<", frame)
    if args.exit_after is not None and count >= args.exit_after:
        sys.exit(0)
