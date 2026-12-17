import argparse
from contextlib import ExitStack
from ipaddress import IPv4Address
from pathlib import Path
from threading import Thread
import time

from drawing_automation import DEFAULT_DIRECTORY, LABELS, Plotter
from receive_shape import ShapeServer


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", type=IPv4Address, default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765, help="TCP listening port")
    parser.add_argument("--sender-ip", type=IPv4Address)
    parser.add_argument("--directory", type=Path, default=DEFAULT_DIRECTORY)
    parser.add_argument("--output", type=Path,
                        default=Path(__file__).resolve().parent / "selected.gcode")
    parser.add_argument("--serial-port", help="opt in to drawing, e.g. COM3")
    origin = parser.add_mutually_exclusive_group()
    origin.add_argument("--origin-here", action="store_true")
    origin.add_argument("--home-origin", type=float, nargs=2, metavar=("X", "Y"))
    args = parser.parse_args()

    if not args.directory.is_dir():
        parser.error(f"G-code directory not found: {args.directory}")
    if not args.output.parent.is_dir():
        parser.error(f"Output directory not found: {args.output.parent}")
    if bool(args.serial_port) != (args.origin_here or args.home_origin is not None):
        parser.error("drawing requires --serial-port and exactly one origin option")
    if args.serial_port and not args.host.is_loopback and args.sender_ip is None:
        parser.error("specify --sender-ip when enabling drawing on the LAN")

    if args.output.resolve() in {(args.directory / f"{name}.gcode").resolve()
                                for name in LABELS}:
        parser.error("Output must not overwrite a source trajectory")

    with ExitStack() as stack:
        plotter = None
        if args.serial_port:
            import serial
            port = stack.enter_context(serial.Serial(
                args.serial_port, 115200, timeout=0.25, write_timeout=2
            ))
            time.sleep(3)
            port.reset_input_buffer()
            plotter = Plotter(port)

        server = stack.enter_context(ShapeServer(
            (str(args.host), args.port), args.directory, args.output, plotter,
            str(args.sender_ip) if args.sender_ip else None,
        ))
        try:
            if plotter is None:
                print(f"Listening on {args.host}:{args.port} (save only)", flush=True)
                server.serve_forever()
                return

            try:
                plotter.establish_origin(args.home_origin)
            except (Exception, KeyboardInterrupt):
                try:
                    plotter.hold()
                except serial.SerialException:
                    pass
                raise

            print(f"Listening on {args.host}:{args.port} (drawing enabled)", flush=True)
            listener = Thread(target=server.serve_forever, daemon=True)
            listener.start()
            try:
                server.run_jobs()
            finally:
                server.shutdown()
                listener.join()
        except KeyboardInterrupt:
            print("Receiver stopped.", flush=True)


if __name__ == "__main__":
    main()
