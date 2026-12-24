"""Receive sign labels from simple_demo.py, match jutsu sequences, send the jutsu ID to the robot."""
import queue
import socket
import sys
import threading
import time
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[1] / "DrawingRobot_automated"))
from send_shape import send_shape

LISTEN = ("127.0.0.1", 5000)
ROBOT_HOST = "127.0.0.1"
HOLD = 0.5
RESET = 5.0
MAX_LINE = 64

JUTSU = {
    ("Rat",): "01",
    ("Bird",): "02",
    ("Horse",): "03",
    ("Dragon",): "04",
    ("Snake", "Ram", "Monkey"): "05",
    ("Ox", "Hare", "Monkey"): "06",
    ("Ox", "Monkey", "Hare"): "07",
    ("Boar", "Dog", "Bird"): "08",
    ("Tiger", "Boar", "Ox"): "09",
    ("Dog", "Boar", "Ram"): "10",
}
MAX_LEN = max(map(len, JUTSU))
jobs = queue.Queue(maxsize=1)


class Matcher:
    def __init__(self):
        self.signs = []
        self.last = None
        self.last_time = 0.0

    def add(self, sign):
        """Return the longest matching jutsu ID, or None."""
        now = time.monotonic()
        if now - self.last_time > RESET:
            self.signs.clear()
            self.last = None
        self.last_time = now
        if sign == self.last:
            return None
        self.last = sign
        self.signs = (self.signs + [sign])[-MAX_LEN:]
        for n in range(len(self.signs), 0, -1):
            code = JUTSU.get(tuple(self.signs[-n:]))
            if code:
                self.signs.clear()
                return code
        return None


def worker():
    while True:
        code = jobs.get()
        try:
            print(f"Jutsu {code}: {send_shape(code, ROBOT_HOST)}", flush=True)
        except (OSError, RuntimeError, ValueError) as error:
            print(f"Jutsu {code} not sent: {error}", flush=True)


def confirm(matcher, sign):
    print(f"Sign: {sign}", flush=True)
    code = matcher.add(sign)
    if code is None:
        return
    try:
        jobs.put_nowait(code)
    except queue.Full:
        print(f"Jutsu {code} dropped: robot link busy", flush=True)


def serve(conn):
    """Confirm a label after HOLD seconds without another label. Silence counts as holding."""
    matcher = Matcher()
    buffer = b""
    pending = None
    while True:
        wait = 1.0 if pending is None else HOLD - (time.monotonic() - pending[1])
        conn.settimeout(max(wait, 0.01))
        try:
            data = conn.recv(256)
        except TimeoutError:
            data = None
        now = time.monotonic()
        if pending and now - pending[1] >= HOLD:
            confirm(matcher, pending[0])
            pending = None
        if data is None:
            continue
        if not data:
            return
        buffer += data
        *lines, buffer = buffer.split(b"\n")
        if len(buffer) > MAX_LINE:
            buffer = b""
        for line in lines:
            label = line.decode("utf-8", "replace").strip()
            if label:
                pending = (label.split("(")[-1].rstrip(")"), now)


def main():
    threading.Thread(target=worker, daemon=True).start()
    with socket.create_server(LISTEN) as server:
        server.settimeout(1.0)
        print(f"Waiting for simple_demo on {LISTEN[0]}:{LISTEN[1]}", flush=True)
        while True:
            try:
                conn, _ = server.accept()
            except TimeoutError:
                continue
            print("simple_demo connected", flush=True)
            with conn:
                try:
                    serve(conn)
                except ConnectionError:
                    pass
            print("simple_demo disconnected", flush=True)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
