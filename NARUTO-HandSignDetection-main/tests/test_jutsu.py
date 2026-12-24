"""Regression tests for jutsu.py. No robot or camera needed."""
import socket
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import jutsu

EXPECTED = {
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


def setUpModule():
    threading.Thread(target=jutsu.worker, daemon=True).start()


def run(sessions, expected, robot_delay=0.0):
    sent = []

    def fake_send(code, host):
        time.sleep(robot_delay)
        sent.append(code)
        return f"OK {code}"

    with patch.object(jutsu, "send_shape", fake_send):
        for labels in sessions:
            detector, receiver = socket.socketpair()
            server = threading.Thread(target=jutsu.serve, args=(receiver,))
            server.start()
            for label, hold in labels:
                detector.sendall((label + "\n").encode())
                time.sleep(hold)
            detector.close()
            server.join()
            receiver.close()
        deadline = time.monotonic() + 6
        while len(sent) < len(expected) and time.monotonic() < deadline:
            time.sleep(0.05)
        time.sleep(0.2)
    return sent


class JutsuTests(unittest.TestCase):
    def test_all_sequences(self):
        self.assertEqual(jutsu.JUTSU, EXPECTED)
        for signs, code in EXPECTED.items():
            matcher = jutsu.Matcher()
            results = [matcher.add(sign) for sign in signs]
            self.assertEqual(results, [None] * (len(signs) - 1) + [code])

    def test_flicker_ignored(self):
        labels = [("Ushi(Ox)", .7), ("Tori(Bird)", .1), ("U(Hare)", .7), ("Saru(Monkey)", .7)]
        self.assertEqual(run([labels], ["06"]), ["06"])

    def test_slow_robot_keeps_correct_jutsu(self):
        labels = [("Ne(Rat)", .62), ("I(Boar)", .62), ("Inu(Dog)", .62), ("Tori(Bird)", .8)]
        self.assertEqual(run([labels], ["01", "08"], robot_delay=2.0), ["01", "08"])

    def test_new_connection_resets_sequence(self):
        sessions = [[("I(Boar)", .7), ("Inu(Dog)", .7)], [("Tori(Bird)", .7)]]
        self.assertEqual(run(sessions, ["02"]), ["02"])


if __name__ == "__main__":
    unittest.main()
