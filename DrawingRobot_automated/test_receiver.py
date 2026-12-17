"""Loopback tests with temporary data. No hardware or pySerial needed."""
import socket
import tempfile
import threading
import unittest
from pathlib import Path

from receive_shape import ShapeServer
from send_shape import send_shape


class ReceiverTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        self.output = root / "selected.gcode"
        for name in ("ox", "rat"):
            (root / f"{name}.gcode").write_bytes(f"G90 ; {name}\n".encode())
        self.server = ShapeServer(("127.0.0.1", 0), root, self.output)
        self.addCleanup(self.server.server_close)
        self.address = self.server.server_address
        worker = threading.Thread(target=self.server.serve_forever, args=(0.03,))
        worker.start()
        self.addCleanup(worker.join)
        self.addCleanup(self.server.shutdown)

    def test_single(self):
        self.assertEqual(send_shape("Ox", *self.address), "OK ox")
        self.assertEqual(self.output.read_bytes(), b"G90 ; ox\n")

    def test_stream(self):
        with socket.create_connection(self.address, timeout=2) as sock, sock.makefile("rb") as stream:
            sock.sendall(b"Ox\r\ninvalid\nra")
            self.assertEqual(stream.readline(), b"OK ox\n")
            self.assertTrue(stream.readline().startswith(b"ERROR"))
            sock.sendall(b"t\n")
            self.assertEqual(stream.readline(), b"OK rat\n")
            self.assertEqual(self.output.read_bytes(), b"G90 ; rat\n")
            self.assertEqual(send_shape("Ox", *self.address), "OK ox")

    def test_busy(self):
        with self.server.job_lock:
            with self.assertRaisesRegex(RuntimeError, "ERROR busy"):
                send_shape("Ox", *self.address)
        self.assertFalse(self.output.exists())

    def test_missing_file(self):
        send_shape("Ox", *self.address)
        with self.assertRaisesRegex(RuntimeError, "ERROR"):
            send_shape("dog", *self.address)
        self.assertEqual(self.output.read_bytes(), b"G90 ; ox\n")


if __name__ == "__main__":
    unittest.main()
