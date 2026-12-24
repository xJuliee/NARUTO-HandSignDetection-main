"""Select drawing G-code from recognition labels and optionally run it on GRBL 0.9i.

Put this file beside dry_run_outline/ and gcodes_outline/ in DrawingRobot.
Run with --help for the CLI. Use --file to run a saved G-code file.
"""
import argparse
import math
from pathlib import Path
import re
import sys
import time

from jutsu_drawings import JUTSU_DRAWINGS

LABELS = frozenset(
    "ox bear ram horse monkey rat dragon serpent bird hare tiger dog".split()
) | JUTSU_DRAWINGS.keys()
DEFAULT_DIRECTORY = Path(__file__).resolve().parent / "dry_run_outline"
ORIGIN_TOLERANCE_MM = 0.2
POSITION = re.compile(r"(MPos|WPos):(-?[0-9.]+),(-?[0-9.]+),(-?[0-9.]+)")
LIMIT_STATE = re.compile(r"(?:[,|])Lim:([01]{3})(?=[,|>])")


def select_gcode(label, directory=DEFAULT_DIRECTORY):
    """Return the pre-generated trajectory matching the recognition label."""
    name = label.strip().lower()
    if name not in LABELS:
        raise ValueError(f"Unknown recognition label: {label!r}")
    filename = JUTSU_DRAWINGS.get(name, name)
    source = Path(directory) / f"{filename}.gcode"
    if not source.is_file():
        raise FileNotFoundError(f"G-code not found: {source}")
    return source


def export_gcode(label, destination, directory=DEFAULT_DIRECTORY):
    """Write one selected G-code file. No serial connection is opened."""
    source = select_gcode(label, directory)
    target = Path(destination)
    if target.resolve() != source.resolve():
        target.write_bytes(source.read_bytes())
    return target


def read_gcode(source):
    """Load one job into memory before executing any of its commands."""
    commands = []
    for row in Path(source).read_text(encoding="ascii").splitlines():
        command = row.partition(";")[0].strip()
        if command:
            commands.append(command)
    if not commands:
        raise ValueError(f"G-code file is empty: {source}")
    return commands


class Plotter:
    """Run one command at a time on a single, already-open GRBL connection."""

    def __init__(self, port):
        self.port = port
        self.origin = None
        self.position_scale = 1.0

    def _read(self, *, allow_alarm_status=False):
        reply = self.port.readline().decode("ascii", errors="replace").strip()
        if reply.startswith("Grbl "):
            self.origin = None
            raise RuntimeError("GRBL restarted. Establish the drawing origin again.")
        alarm_status = reply.lower().startswith("<alarm")
        if reply.lower().startswith(("error", "alarm")) or (
            alarm_status and not allow_alarm_status
        ):
            self.origin = None
            raise RuntimeError(f"GRBL: {reply}")
        return reply

    def _command(self, command, timeout=30):
        self.port.write((command + "\n").encode("ascii"))
        deadline = time.monotonic() + timeout
        response = []
        while time.monotonic() < deadline:
            reply = self._read()
            if reply == "ok":
                return response
            if reply:
                response.append(reply)
        raise TimeoutError(f"No acknowledgement for {command!r}")

    def _idle_position(self, timeout=180):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            self.port.write(b"?")
            reply_deadline = min(deadline, time.monotonic() + 0.7)
            while time.monotonic() < reply_deadline:
                reply = self._read()
                if reply.startswith("<Idle"):
                    return {
                        field: (float(x) * self.position_scale,
                                float(y) * self.position_scale)
                        for field, x, y, _ in POSITION.findall(reply)
                    }
                if reply.startswith(("<Hold", "<Door", "<Check")):
                    raise RuntimeError(f"Unexpected GRBL state: {reply}")
                if reply.startswith("<"):
                    break
            time.sleep(0.1)
        raise TimeoutError("GRBL did not report Idle")

    def _require_clear_xy_limits(self):
        """Check the logical ZYX limit mask before running the XY homing cycle."""
        self.port.write(b"?")
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            reply = self._read(allow_alarm_status=True)
            if not reply.startswith("<"):
                continue
            if not reply.startswith(("<Idle", "<Alarm")):
                raise RuntimeError(f"Unexpected GRBL state before homing: {reply}")
            limits = LIMIT_STATE.search(reply)
            if limits is None:
                raise RuntimeError("Missing Lim: in GRBL status. Check $10=19.")
            if limits[1][-2:] != "00":
                raise RuntimeError(f"Release both XY limit inputs before homing: {reply}")
            return
        raise TimeoutError("No GRBL status before homing")

    def establish_origin(self, home_origin=None, *, home_here=False):
        """Set work XY zero here, at the homing pull-off, or at a machine point."""
        if home_here and home_origin is not None:
            raise ValueError("Choose either the homing pull-off or a machine point")
        self.origin = None
        settings = self._command("$$")
        match = next((re.match(r"\$13=([01])\b", row) for row in settings
                      if row.startswith("$13=")), None)
        if match is None:
            raise RuntimeError("Could not read GRBL position units from $13")
        self.position_scale = 25.4 if match[1] == "1" else 1.0
        if home_origin is not None:
            x, y = home_origin
            if not all(map(math.isfinite, (x, y))):
                raise ValueError("Machine origin must contain two finite numbers")
            self._command("$H", timeout=180)
        elif home_here:
            self._require_clear_xy_limits()
            try:
                self._command("$H", timeout=180)
            except (Exception, KeyboardInterrupt):
                try:
                    self.port.write(b"\x18")  # Reset aborts a running GRBL 0.9i homing cycle.
                except OSError:
                    pass
                raise
        position = self._idle_position(timeout=3)
        if "MPos" not in position:
            raise RuntimeError("GRBL did not report MPos. Check the $10 status mask.")

        self._command("G21 G90 G94 G54")
        if home_origin is not None:
            self._command(f"G53 G1 X{x:.3f} Y{y:.3f} F60")
            position = self._idle_position()
            if "MPos" not in position or math.dist(position["MPos"], home_origin) > ORIGIN_TOLERANCE_MM:
                raise RuntimeError("GRBL did not reach the configured machine position")
        self._command("G92 X0 Y0")
        self.origin = position["MPos"]
        self.check_origin(require_work=home_here)

    def check_origin(self, *, require_work=False):
        if self.origin is None:
            raise RuntimeError("Drawing origin has not been established")
        position = self._idle_position()
        machine = position.get("MPos")
        work = position.get("WPos")
        if (
            machine is None
            or math.dist(machine, self.origin) > ORIGIN_TOLERANCE_MM
            or (require_work and work is None)
            or (work is not None and math.dist(work, (0.0, 0.0)) > ORIGIN_TOLERANCE_MM)
        ):
            self.origin = None
            raise RuntimeError(f"Unexpected origin position: {position}")

    def draw(self, label, directory=DEFAULT_DIRECTORY):
        self.draw_commands(read_gcode(select_gcode(label, directory)))

    def draw_commands(self, commands):
        """Run a loaded job and verify the expected return to the drawing origin."""
        self.check_origin()
        for command in commands:
            self._command(command)
        self.check_origin()

    def hold(self):
        """Request feed hold and invalidate the origin for further jobs."""
        self.origin = None
        self.port.write(b"!")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("label", nargs="?", help="one confirmed recognition label")
    parser.add_argument("--directory", type=Path, default=DEFAULT_DIRECTORY)
    parser.add_argument("--output", type=Path, help="write the selected G-code here")
    parser.add_argument("--port", help="GRBL serial port, e.g. COM3")
    parser.add_argument("--file", type=Path,
                        help="execute a saved G-code file such as selected.gcode")
    startup = parser.add_mutually_exclusive_group()
    startup.add_argument("--origin-here", action="store_true",
                         help="use the current physical position as work XY zero")
    startup.add_argument("--home-origin", type=float, nargs=2, metavar=("X", "Y"),
                         help="run proven $H, then move to this tested machine XY in mm")
    args = parser.parse_args()
    if args.file is not None and (not args.port or args.label is not None):
        parser.error("--file requires --port and cannot be combined with a label")

    if not args.port:
        if args.label is None or args.origin_here or args.home_origin is not None:
            parser.error("PC-only mode requires a label and accepts --output")
        if args.output:
            print(export_gcode(args.label, args.output, args.directory))
        else:
            print(select_gcode(args.label, args.directory).read_text(encoding="ascii"), end="")
        return

    if args.output or not (args.origin_here or args.home_origin is not None):
        parser.error("serial mode requires --origin-here or --home-origin and no --output")
    if args.label is not None:
        select_gcode(args.label, args.directory)
    commands = None
    if args.file is not None:
        try:
            commands = read_gcode(args.file)
        except (OSError, ValueError) as error:
            parser.error(str(error))

    import serial  # Required only for actual robot control.
    with serial.Serial(args.port, 115200, timeout=0.25, write_timeout=2) as port:
        time.sleep(3)
        port.reset_input_buffer()
        plotter = Plotter(port)
        try:
            plotter.establish_origin(args.home_origin)
            if commands is not None:
                plotter.draw_commands(commands)
                print(f"Completed: {args.file}", flush=True)
                return
            previous = None
            labels = (args.label,) if args.label is not None else sys.stdin
            for raw in labels:
                label = raw.strip().lower()
                if label not in LABELS:
                    previous = None
                    continue
                if label == previous:
                    continue
                plotter.draw(label, args.directory)
                previous = label
                print(f"Completed: {label}", flush=True)
        except (Exception, KeyboardInterrupt):
            try:
                plotter.hold()
            except serial.SerialException:
                pass
            raise


if __name__ == "__main__":
    main()
