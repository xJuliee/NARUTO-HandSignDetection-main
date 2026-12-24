"""Send one confirmed recognition label to receive_shape.py."""
import argparse
import socket

from jutsu_drawings import JUTSU_DRAWINGS


def send_shape(result, host, port=8765):
    label = result.strip().lower()
    if label not in JUTSU_DRAWINGS and (
        not label or len(label) > 32 or not label.isascii() or not label.isalpha()
    ):
        raise ValueError(f"Invalid recognition label: {result!r}")
    with socket.create_connection((host, port), timeout=5) as connection:
        connection.sendall((label + "\n").encode("ascii"))
        with connection.makefile("rb") as reply_stream:
            reply = reply_stream.readline(128).decode("ascii").strip()
    if reply != f"OK {label}":
        raise RuntimeError(reply or "Receiver closed without acknowledging the job")
    return reply


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("label")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    print(send_shape(args.label, args.host, args.port))
