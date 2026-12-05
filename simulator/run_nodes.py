"""Run the simulated sensor and control nodes together."""

import argparse
import threading

from control_node import build_parser as control_parser
from control_node import main as control_main
from sensor_node import main as sensor_main
import sys


def main() -> None:
    parser = control_parser()
    parser.add_argument("--door-open", action="store_true")
    args, unknown = parser.parse_known_args()
    sensor_argv = [
        "sensor_node",
        "--machine",
        args.machine,
        "--host",
        args.host,
        "--port",
        str(args.port),
        "--username",
        args.username,
        "--password",
        args.password,
    ]
    if args.door_open:
        sensor_argv.append("--door-open")
    control_thread = threading.Thread(target=_run, args=(control_main, sys.argv[1:]), daemon=True)
    # control_main parses argv itself, so keep the process arguments.
    del unknown
    sensor_thread = threading.Thread(target=_run_sensor, args=(sensor_argv,), daemon=True)
    sensor_thread.start()
    control_thread.start()
    control_thread.join()


def _run(func, argv) -> None:
    sys.argv = ["control_node", *argv]
    func()


def _run_sensor(argv) -> None:
    sys.argv = argv
    sensor_main()


if __name__ == "__main__":
    main()
