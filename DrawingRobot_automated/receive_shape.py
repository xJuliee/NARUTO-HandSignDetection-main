"""Receive recognition labels, save their G-code, and optionally run GRBL."""
from pathlib import Path
from queue import Empty, Queue
from socketserver import StreamRequestHandler, ThreadingTCPServer
from tempfile import NamedTemporaryFile
from threading import Lock

from drawing_automation import export_gcode, read_gcode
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


class ShapeServer(ThreadingTCPServer):
    def __init__(self, address, directory, output, plotter=None, sender=None):
        self.directory = directory
        self.output = output
        self.plotter = plotter
        self.sender = sender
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
                print(f"Drawing {label}", flush=True)
                self.plotter.draw_commands(commands)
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
    timeout = 300

    def reply(self, message):
        self.wfile.write((message + "\n").encode("ascii"))

    def handle(self):
        server = self.server
        if server.sender and self.client_address[0] != server.sender:
            self.reply("ERROR sender not allowed")
            return

        try:
            while True:
                line = self.rfile.readline(MAX_MESSAGE_BYTES + 1)
                if not line:
                    return
                if len(line) > MAX_MESSAGE_BYTES or not line.endswith(b"\n"):
                    self.reply("ERROR invalid message")
                    return
                self.process_line(line)
        except (TimeoutError, ConnectionError):
            return

    def process_line(self, line):
        server = self.server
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

