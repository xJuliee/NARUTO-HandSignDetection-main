"""Check the -X limit switch or home X using an X-only GRBL 0.9i build."""
import argparse
import re
import time

from drawing_automation import Plotter

# GRBL 0.9i grbl-servo reports the logical limit mask, ordered ZYX.
LIMIT_STATE = re.compile(r"(?:^|[,|])Lim:([01]{3})(?=[,|>])")
SETTING = re.compile(r"^\$(\d+)=(-?\d+(?:\.\d+)?)")
CHECK_SETTINGS = (5, 10, 22, 23, 24, 25, 27, 130)


class HomingPlotter(Plotter):
    def _read(self):
        response = super()._read()
        if response.startswith("[HXdiag:"):
            print(response, flush=True)
        return response


def read_settings(plotter):
    settings = {}
    for row in plotter._command("$$", timeout=5):
        match = SETTING.match(row)
        if match:
            settings[int(match[1])] = float(match[2])
    return settings


def read_status(port):
    port.write(b"?")
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        row = port.readline().decode("ascii", errors="replace").strip()
        if row.startswith("<"):
            return row
    raise TimeoutError("No status report from GRBL")


def require_x_home_settings(settings, status):
    if settings.get(5) != 0:
        raise RuntimeError("Expected $5=0: the -X switch must pull the input low when pressed.")
    if settings.get(22) != 1:
        raise RuntimeError("Homing is not enabled. Check the X-only firmware before setting $22=1.")
    direction_mask = settings.get(23)
    if direction_mask is None or not (int(direction_mask) & 1):
        raise RuntimeError("The X homing direction must be -X (bit X of $23 set).")
    pins = LIMIT_STATE.search(status)
    if pins is None:
        raise RuntimeError("Lim: is missing from the status report. Check $10=19.")
    if pins[1][-1] != "0":
        raise RuntimeError("The -X switch is active. Start with it released.")
    if not status.startswith(("<Idle", "<Alarm")):
        raise RuntimeError(f"Unexpected GRBL state before homing: {status}")


def verify_switch(port):
    """Read the shared X input while the operator actuates only the -X switch."""
    samples = []
    for instruction in (
        "Release both X switches, then press Enter: ",
        "Hold the -X switch pressed, then press Enter: ",
        "Release the -X switch, then press Enter: ",
    ):
        input(instruction)
        status = read_status(port)
        print(status)
        pins = LIMIT_STATE.search(status)
        if pins is None:
            raise RuntimeError("Lim: is missing from the status report. Check $10=19.")
        samples.append(pins[1][-1])
    if samples != ["0", "1", "0"]:
        raise RuntimeError(f"-X check failed: X sequence was {' -> '.join(samples)}; expected 0 -> 1 -> 0.")
    print("-X input check passed (no motion commands sent).")


def home_x(port):
    """Run $H on verified X-only firmware. Zero only work X after pull-off."""
    plotter = HomingPlotter(port)
    settings = read_settings(plotter)
    status = read_status(port)
    print("Homing settings:",
          " ".join(f"${number}={settings[number]:g}" for number in CHECK_SETTINGS
                   if number in settings), flush=True)
    print(f"Before homing: {status}", flush=True)
    require_x_home_settings(settings, status)
    try:
        plotter._command("$H", timeout=180)
        plotter._idle_position(timeout=5)
        status = read_status(port)
        pins = LIMIT_STATE.search(status)
        if not status.startswith("<Idle") or pins is None or pins[1][-1] != "0":
            raise RuntimeError(f"-X switch did not release after homing: {status}")
        plotter._command("G21", timeout=5)
        plotter._command("G92 X0", timeout=5)
        position = plotter._idle_position(timeout=5)
        work = position.get("WPos")
        if work is None or abs(work[0]) > 0.001:
            raise RuntimeError(f"Could not verify work X=0: {position}")
        return read_status(port)
    except (Exception, KeyboardInterrupt):
        try:
            # GRBL 0.9i can abort homing with soft reset (Ctrl+X).
            port.write(b"\x18")
        except OSError:
            pass
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", default="COM3")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check-switch", action="store_true",
                      help="check pressed/released -X input without moving")
    mode.add_argument("--home", action="store_true",
                        help="move the stage, only after $H has been tested with X-only firmware")
    args = parser.parse_args()

    import serial
    with serial.Serial(args.port, 115200, timeout=0.25, write_timeout=2) as port:
        time.sleep(3)
        port.reset_input_buffer()
        if args.check_switch:
            verify_switch(port)
            return
        if args.home:
            print(home_x(port))
            return
        settings = read_settings(Plotter(port))
        for number in CHECK_SETTINGS:
            if number in settings:
                print(f"${number}={settings[number]:g}")
        print(read_status(port))


if __name__ == "__main__":
    main()
