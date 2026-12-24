"""Receive recognition labels, save their G-code, and optionally run GRBL."""
import argparse
from contextlib import ExitStack
from ipaddress import IPv4Address
from pathlib import Path
from queue import Empty, Queue
from socketserver import StreamRequestHandler, TCPServer
from tempfile import NamedTemporaryFile
from threading import Lock, Thread
import time

from drawing_automation import DEFAULT_DIRECTORY, Plotter, export_gcode, read_gcode

MAX_MESSAGE_BYTES = 64


def save_job(label, output, directory):
    with NamedTemporaryFile(dir=output.parent, prefix=output.name + ".",
                            suffix=".tmp", delete=False) as temporary:
        temporary_path = Path(temporary.name)
    try:
        export_gcode(label, temporary_path, directory)
        commands = read_gcode(temporary_path)
        temporary_path.replace(output)
        return commands
    finally:
        temporary_path.unlink(missing_ok=True)


class ShapeServer(TCPServer):
    def __init__(self, address, directory, output, plotter=None, sender=None, *,
                 home_on_job=False, home_after_job=False):
        self.directory = directory
        self.output = output
        self.plotter = plotter
        self.sender = sender
        self.home_on_job = home_on_job
        self.home_after_job = home_after_job
        self.jobs = Queue(maxsize=1)
        self.job_lock = Lock()
        super().__init__(address, ShapeHandler)

    def run_jobs(self):
        while True:
            try:
                label, commands = self.jobs.get(timeout=0.2)
            except Empty:
                continue
            try:
                if self.home_on_job:
                    print(f"Homing XY for {label}", flush=True)
                    self.plotter.establish_origin(home_here=True)
                print(f"Drawing {label}", flush=True)
                self.plotter.draw_commands(commands)
                if self.home_after_job:
                    print(f"Homing XY after drawing {label}", flush=True)
                    self.plotter.establish_origin(home_here=True)
                print(f"Completed {label}", flush=True)
            except BaseException:
                # Keep the job lock held until the server shuts down.
                try:
                    self.plotter.hold()
                except Exception as error:
                    print(f"Could not send GRBL feed hold: {error}", flush=True)
                raise
            self.job_lock.release()


class ShapeHandler(StreamRequestHandler):
    timeout = 5

    def reply(self, message):
        self.wfile.write((message + "\n").encode("ascii"))

    def handle(self):
        server = self.server
        if server.sender and self.client_address[0] != server.sender:
            self.reply("ERROR sender not allowed")
            return

        try:
            line = self.rfile.readline(MAX_MESSAGE_BYTES + 1)
        except TimeoutError:
            return
        if len(line) > MAX_MESSAGE_BYTES or not line.endswith(b"\n"):
            self.reply("ERROR invalid message")
            return
        try:
            label = line.decode("ascii").strip().lower()
        except UnicodeError:
            self.reply("ERROR invalid label")
            return

        if not server.job_lock.acquire(blocking=False):
            self.reply("ERROR busy")
            return

        job_started = False
        try:
            commands = save_job(label, server.output, server.directory)
            if server.plotter is not None:
                server.jobs.put_nowait((label, commands))
                job_started = True
        except ValueError:
            self.reply("ERROR invalid label or G-code")
            return
        except OSError as error:
            print(f"Could not save job: {error}", flush=True)
            self.reply("ERROR could not save G-code")
            return
        finally:
            if not job_started:
                server.job_lock.release()

        print(f"Saved {label}: {server.output}", flush=True)
        self.reply(f"OK {label}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", type=IPv4Address, default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765, help="TCP listening port")
    parser.add_argument("--sender-ip", type=IPv4Address)
    parser.add_argument("--directory", type=Path, default=DEFAULT_DIRECTORY)
    parser.add_argument("--output", type=Path,
                        default=Path(__file__).resolve().parent / "selected.gcode")
    parser.add_argument("--serial-port", help="opt in to drawing, e.g. COM3")
    parser.add_argument("--home-after-job", action="store_true",
                        help="run $H and zero work XY at the pull-off after each drawing")
    origin = parser.add_mutually_exclusive_group()
    origin.add_argument("--origin-here", action="store_true")
    origin.add_argument("--home-origin", type=float, nargs=2, metavar=("X", "Y"))
    origin.add_argument("--home-on-job", action="store_true",
                        help="run $H and zero work XY at the pull-off before each drawing")
    args = parser.parse_args()

    if not args.directory.is_dir():
        parser.error(f"G-code directory not found: {args.directory}")
    if not args.output.parent.is_dir():
        parser.error(f"Output directory not found: {args.output.parent}")
    uses_origin = args.origin_here or args.home_origin is not None or args.home_on_job
    if bool(args.serial_port) != uses_origin:
        parser.error("drawing requires --serial-port and exactly one origin option")
    if args.home_after_job and not args.serial_port:
        parser.error("--home-after-job requires --serial-port")
    if args.serial_port and not args.host.is_loopback and args.sender_ip is None:
        parser.error("specify --sender-ip when enabling drawing on the LAN")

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
            home_on_job=args.home_on_job,
            home_after_job=args.home_after_job,
        ))
        try:
            if plotter is None:
                print(f"Listening on {args.host}:{args.port} (save only)", flush=True)
                server.serve_forever()
                return

            if not args.home_on_job:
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
