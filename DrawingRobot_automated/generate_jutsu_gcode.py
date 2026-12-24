"""Generate original pen-plotter drawings. Requires svgpathtools.

Run python generate_jutsu_gcode.py to regenerate the G-code folder.
"""

from math import ceil
from pathlib import Path

from svgpathtools import parse_path

from jutsu_drawings import JUTSU_DRAWINGS

ROOT = Path(__file__).resolve().parent
SIZE = 40.0
MARGIN = 2.0
FEED = 120
STEP = 0.8
SCALE = (SIZE - 2 * MARGIN) / 100


ART = {
    "01": (
        "M 26 40 C 10 41 5 26 12 17 C 20 6 36 11 39 29 Q 50 25 61 29 C 64 11 80 6 88 17 C "
        "95 26 90 41 74 40 C 82 49 83 62 76 73 C 70 82 59 92 50 92 C 41 92 30 82 24 73 C "
        "17 62 18 49 26 40 Z "
    ),
    "02": (
        "M 10 76 C 23 59 34 55 45 54 C 35 46 30 30 28 15 C 45 21 57 31 61 49 C 66 41 73 "
        "37 80 39 Q 85 41 87 46 L 95 49 L 87 52 C 84 65 73 74 59 74 C 48 74 44 69 39 69 Q "
        "25 80 10 84 L 17 76 Z "
    ),
    "03": (
        "M 15 18 L 34 21 C 30 36 26 49 30 60 C 34 70 42 74 50 74 C 58 74 66 70 70 60 C 74 "
        "49 70 36 66 21 L 85 18 C 91 38 95 55 88 70 C 82 85 69 93 50 93 C 31 93 18 85 12 "
        "70 C 5 55 9 38 15 18 Z "
    ),
    "04": (
        "M 14 92 Q 23 72 20 53 L 10 30 L 28 41 L 23 16 L 38 34 L 48 31 Q 55 16 65 10 L 61 "
        "32 Q 70 33 77 43 L 89 46 Q 96 50 93 60 L 88 67 L 78 67 L 73 74 L 70 67 L 57 68 Q "
        "66 78 79 76 L 84 83 Q 66 91 53 81 L 45 78 Q 43 88 36 94 L 31 82 Z "
    ),
    "05": (
        "M 9 46 Q 28 39 42 26 Q 41 36 47 37 C 57 23 76 20 86 30 C 101 41 97 65 86 77 C 71 "
        "91 53 83 42 72 Q 47 80 45 87 Q 32 75 20 72 Q 24 67 32 64 Q 17 61 9 46 Z "
    ),
    "06": (
        "M 52 8 L 25 56 L 47 56 L 34 93 L 80 40 L 56 40 L 74 8 Z "
    ),
    "07": (
        "M 6 79 C 27 76 31 63 40 42 C 52 15 73 12 86 27 C 92 33 94 39 94 46 C 88 39 83 37 "
        "77 38 Q 81 42 81 47 C 69 42 64 48 65 57 C 65 68 76 75 94 76 L 94 85 L 6 85 Z "
    ),
    "08": (
        "M 15 54 Q 13 48 20 43 C 16 33 21 20 31 19 Q 42 18 47 30 L 53 30 Q 58 18 69 19 C "
        "79 20 84 33 80 43 Q 87 48 85 54 C 97 66 94 79 82 79 L 88 86 Q 76 91 65 84 Q 50 "
        "89 35 84 Q 24 91 12 86 L 18 79 C 6 79 3 66 15 54 Z "
    ),
    "09": (
        "M 22 43 L 69 20 C 83 13 94 24 95 39 C 97 51 93 62 84 67 L 41 89 C 49 85 54 74 51 "
        "61 C 48 46 36 36 22 43 C 13 47 7 57 10 72 C 13 86 28 96 41 89 C 49 85 54 74 51 "
        "61 C 48 46 36 36 22 43 Z "
    ),
    "10": (
        "M 11 13 Q 26 20 39 36 Q 50 33 61 36 Q 74 20 89 13 Q 91 33 83 51 L 91 66 Q 73 73 "
        "57 86 Q 50 93 43 86 Q 27 73 9 66 L 17 51 Q 9 33 11 13 Z "
    ),
}


def sample_outline(path_data):
    outline = parse_path(path_data)
    points = [outline.start]
    for segment in outline:
        count = max(1, ceil(segment.length() * SCALE / STEP))
        points.extend(segment.point(i / count) for i in range(1, count + 1))

    xy = [(round(MARGIN + p.real * SCALE, 3),
           round(MARGIN + (100 - p.imag) * SCALE, 3)) for p in points]
    if xy[0] != xy[-1]:
        raise ValueError("The outline must be closed")
    xy.pop()

    # Start at the point closest to the origin so the pen-down approach is short.
    start = min(range(len(xy)), key=lambda index: xy[index][0] ** 2 + xy[index][1] ** 2)
    return xy[start:] + xy[:start + 1]


def render_gcode(name, outline):
    lines = [f"; {name}, {SIZE:g} mm square, fixed pen", "G21", "G90", "G94"]
    x, y = outline[0]
    lines.append(f"G1 X{x:.3f} Y{y:.3f} F{FEED}")
    lines.extend(f"G1 X{x:.3f} Y{y:.3f}" for x, y in outline[1:])
    lines.append(f"G1 X0 Y0 F{FEED}")
    return "\n".join(lines) + "\n"


def main():
    directory = ROOT / "jutsu_gcodes_fixed_pen"
    directory.mkdir(exist_ok=True)
    for drawing_id, name in JUTSU_DRAWINGS.items():
        outline = sample_outline(ART[drawing_id])
        destination = directory / f"{name}.gcode"
        destination.write_text(render_gcode(name, outline), encoding="ascii")


if __name__ == "__main__":
    main()
