"""Rebuild the printable field sheets from the two rehearsal CSVs with ReportLab."""

import csv
import math
from pathlib import Path

from reportlab.lib.colors import HexColor, white
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen.canvas import Canvas

from course import CASES

ROOT = Path(__file__).resolve().parent
output = ROOT / "output/pdf/g1-field-kit.pdf"
output.parent.mkdir(exist_ok=True, parents=True)
c = Canvas(str(output), pagesize=A4, invariant=True)
c.setAuthor("G1 motion benchmarks")
c.setTitle("G1 / Dex3 | Motion tracking field kit")
W, H = A4
L, R = 34, W - 34
ink, teal, slate, faint, rust, blue = map(
    HexColor, ("#142E40", "#00695F", "#445E71", "#DBE5EA", "#A44014", "#2459A3")
)


def txt(x, y, s, size=10, color=ink, bold=False, align="left"):
    c.setFillColor(color)
    c.setFont("Helvetica-Bold" if bold else "Helvetica", size)
    {"left": c.drawString, "mid": c.drawCentredString, "right": c.drawRightString}[
        align
    ](x, H - y, s)


def line(x, y, a, b, col=faint, lw=0.7):
    c.setLineWidth(lw)
    c.setStrokeColor(col)
    c.line(x, H - y, a, H - b)


def rect(x, y, w, h, col):
    c.setFillColor(col)
    c.rect(x, H - y - h, w, h, stroke=0, fill=1)


def dot(x, y, r, col):
    c.setFillColor(col)
    c.circle(x, H - y, r, stroke=0, fill=1)


def arrow(x, y, dx, dy, col):
    line(x, y, x + dx, y + dy, col, 1.7)
    a = math.atan2(dy, dx)
    for d in (-0.54, 0.54):
        line(
            x + dx,
            y + dy,
            x + dx - 7 * math.cos(a + d),
            y + dy - 7 * math.sin(a + d),
            col,
            1.7,
        )


def header(page, title, sub):
    rect(L, 30, 24, 5, teal)
    txt(L + 32, 36, "UNITREE G1    /    DEX3    /    HEAD RGB ONLY", 9, teal, True)
    txt(R, 36, "FIELD KIT    /    %02d" % page, 9, slate, True, "right")
    txt(L, 74, title, 26, ink, True)
    txt(L, 95, sub, 10.4, slate)
    line(L, 795, R, 795)
    txt(
        L,
        811,
        "G1   /   Decoupled WBC     •     Motion tracking     /     29 Dec 2026",
        9,
        slate,
    )
    txt(R, 811, f"{page}   /   3", 9, slate, True, "right")


def notes(y, tag, lines, color=teal):
    txt(L, y, tag, 11, color, True)
    for j, s in enumerate(lines):
        txt(L, y + 17 + j * 14, s, 10)


header(
    1,
    "Tape the course",
    "One marked start, two mirrored routes. Measure all distances in cm from the initial foot midpoint S.",
)
cx, cy, r = W / 2, 253, 97
for sign, name, col in [(-1, "CCW   /   LEFT", teal), (1, "CW   /   RIGHT", blue)]:
    x = cx + sign * r
    c.setStrokeColor(col)
    c.setLineWidth(1.65)
    c.circle(x, H - cy, r, stroke=1, fill=0)
    line(x - 4, cy, x + 4, cy, col)
    line(x, cy - 4, x, cy + 4, col)
    txt(x, cy + 22, name, 10, col, True, "mid")
    txt(x, cy + 36, "R = 75", 9, slate, False, "mid")
    # A, B and C are radial strips, each 40 cm long.
    for dx, dy, label in [(0, -1, "A"), (sign, 0, "B"), (0, 1, "C")]:
        a, b = x + r * dx, cy + r * dy
        line(
            a - 0.267 * r * dx,
            b - 0.267 * r * dy,
            a + 0.267 * r * dx,
            b + 0.267 * r * dy,
            ink,
            2,
        )
        dot(a, b, 3.7, col)
        txt(a + dx * 38, b + dy * 37 + 3, label, 11, ink, True, "mid")
    arrow(x - sign * 55, cy - 81, sign * 16, -8, col)
    arrow(x + sign * 55, cy + 81, -sign * 16, 8, col)
arrow(cx, cy, cx - cx, -r * 0.66, ink)
line(cx - 6, cy - r * 2 / 3, cx + 6, cy - r * 2 / 3, ink, 2)
txt(cx, cy - 76, "50 cm", 9, ink, True, "mid")
txt(cx, cy - 92, "+x   FORWARD", 9, ink, True, "mid")
dot(cx, cy, 8, ink)
txt(cx, cy + 3.3, "S", 10, white, True, "mid")
arrow(cx + 15, cy + 66, -30, 0, ink)
txt(cx, cy + 81, "+y   LEFT", 9, ink, True, "mid")
line(L, 408, R, 408)
notes(
    431,
    "01    Set the marks before bringing in the robot",
    [
        "Mark S and a forward line. Put each centre 75 cm to its side of S. The straight finish is 50 cm forward.",
        "For the left loop, mark A at (+75, +75), B at (0, +150), C at (-75, +75). Reverse y for the right loop.",
        "Place a flush 40 cm strip across each path, centred on each mark. The left quarter turn ends at A.",
        "The 3 m by 1.5 m figure covers the nominal paths only. Allow extra space for sway, drift, stopping and falls.",
    ],
)
notes(
    522,
    "02    Verify before each attempt",
    [
        "Use the site's commissioned G1 controller and procedures. Check the model pair, hands and head preview.",
        "Keep the area clear. A trained operator controls the independent stop. A second person watches the route.",
        "Confirm stable, unsupported balance, empty hands, safe limits and a tested loss-of-command response.",
        "Stop on instability, unexpected motion, loss of feedback or encroachment. Never approach a moving robot.",
    ],
    rust,
)
notes(
    613,
    "03    Run one reference and inspect the outcome",
    [
        "Start with stand. Review elbow and finger separately, then line, arc, ccw and cw. Reset at S each time.",
        "No course correction. Observe the midpoint crossing A, B and C in sequence. A pivot alone scores zero gates.",
        "If a strip is missed, stop counting at that gate. Stop the trial if the remaining clearance is uncertain.",
        "Use the site stop when needed. Enter only interrupts the client. Investigate all faults before continuing.",
    ],
)
notes(
    704,
    "04    Measure the settled stance",
    [
        "Use the same mark on each foot. Define the starting left-right line as x = 0 and its centre as S.",
        "Log each final mark in this fixed frame after the site makes measurement safe. Record signed values.",
        "Heading from the two feet is approximate when the feet are staggered. Note any stagger or extra steps.",
        "The turn count comes from the controller log. Tape independently measures the return to S.",
    ],
)
c.showPage()


def entry(name, x, y, width, height=18, limit=22):
    c.acroForm.textfield(
        name=name,
        tooltip=name.replace("_", " "),
        x=x,
        y=H - y - height,
        width=width,
        height=height,
        borderWidth=0,
        borderColor=None,
        fillColor=white,
        textColor=ink,
        fontName="Helvetica",
        fontSize=9,
        maxlen=limit,
    )


header(
    2,
    "Trial record",
    "Use one row per attempt, including interruptions. Copy the UTC time (HHMMSS.ffffff) from the run folder.",
)
for x, w, label in [
    (L, 140, "Unit / software"),
    (220, 102, "Operator"),
    (374, 137, "Floor / shoes"),
]:
    txt(x, 123, label, 9, slate, True)
    entry(label, x, 127, w)
    line(x, 147, x + w, 147, slate)
bounds = [L, 102, 183, 231, 279, 327, 375, 420, R]
labels = ["TEST", "RUN ID", "XL", "YL", "XR", "YR", "GATES", "NOTES / STOP"]
rect(L, 161, R - L, 22, ink)
for i, s in enumerate(labels):
    txt(bounds[i] + 5, 175, s, 8.6, white, True)
row = 0
for k in CASES:
    for rep in (1, 2, 3):
        y = 183 + row * 23
        if rep == 1:
            line(L, y, R, y, slate, 1)
        if row % 6 < 3:
            rect(L, y, 68, 23, HexColor("#E9F4F1"))
        txt(L + 5, y + 15, f"{k}   {rep}", 10, ink, rep == 1)
        for j in range(1, 8):
            x = bounds[j]
            if j == 6 and k not in ("ccw", "cw"):
                txt(x + 19, y + 14, "-", 9, slate)
            else:
                entry(
                    f"{k}_{rep}_{labels[j]}",
                    x + 1.5,
                    y + 1.5,
                    bounds[j + 1] - x - 3,
                    20,
                    [0, 13, 7, 7, 7, 7, 1, 25][j],
                )
            line(x, y, x, y + 23)
        line(L, y + 23, R, y + 23)
        row += 1
line(L, y + 23, R, y + 23, slate)
notes(
    691,
    "Signed cm     /     +x forward     /     +y left",
    [
        "XL and YL locate the left foot. XR and YR locate the right. Record 0 to 3 ordered gates for each full circle.",
        "Mark assists, missed gates, uncertain readings or early stops in Notes. Never fill missing data with zeros.",
        "Example for a 10 cm miss using the offline calculator",
    ],
)
txt(L, 756, "python3 field.py tape ccw --feet 6 18 6 -2 --gates 3", 10.6, teal, True)
txt(
    L,
    776,
    "To attach measurements to a run, replace tape ccw with score followed by the run folder.",
    9.5,
    slate,
)
c.showPage()
header(
    3,
    "How closely did it follow?",
    "MuJoCo rehearsal only    /    One fixed seed    /    Free base, gravity, ground contact and noisy feedback",
)
with (ROOT / "rehearsal.paths.csv").open() as f:
    paths = list(csv.DictReader(f))
with (ROOT / "rehearsal.csv").open() as f:
    stats = {row["test"]: row for row in csv.DictReader(f)}
for x, sign, k, col in [(165, -1, "ccw", teal), (430, 1, "cw", blue)]:
    d = stats[k]
    txt(
        x,
        133,
        "LEFT   /   +360°" if k == "ccw" else "RIGHT   /   -360°",
        11,
        col,
        True,
        "mid",
    )
    y, r = 247, 91
    c.setStrokeColor(slate)
    c.setLineWidth(1)
    c.setDash(4, 3)
    c.circle(x, H - y, r, stroke=1, fill=0)
    c.setDash()
    sx = x - sign * r
    pts = [
        (sx - float(v["y_m"]) * r / 0.75, y - float(v["x_m"]) * r / 0.75)
        for v in paths
        if v["test"] == k
    ]
    for a, b in zip(pts, pts[1:]):
        line(*a, *b, col, 1.65)
    dot(sx, y, 4, ink)
    txt(sx - sign * 10, y + 3, "S", 10, ink, True, "mid")
    dot(*pts[-1], 4.5, rust)
    txt(
        x, y - 3, "%.1f cm" % (100 * float(d["endpoint_error_m"])), 17, ink, True, "mid"
    )
    txt(x, y + 12, "from the start", 9, slate, False, "mid")
    txt(x, 376, "%.1f°   measured turn" % float(d["net_yaw_deg"]), 11, col, True, "mid")
line(L, 397, R, 397)
txt(
    L,
    415,
    "Dashed circle = reference     /     Solid line = pelvis path     /     S = start     /     Orange dot = finish",
    10,
    slate,
)
txt(L, 448, "Reference and outcome", 14, ink, True)
rect(L, 460, R - L, 21, ink)
for x, h in zip(
    [L + 6, 113, 303, 384], ["TEST", "REQUEST", "TIME", "SIMULATED OUTCOME"]
):
    txt(x, 474, h, 9, white, True)
for i, (k, desc, outcome) in enumerate(
    [
        ("stand", "Quiet stance", "%.1f cm drift"),
        ("elbow", "Right elbow -10° and back", "%.2f° joint RMSE"),
        ("finger", "Left index -8° and back", "%.2f° joint RMSE"),
        ("line", "50 cm forward", "%.1f cm endpoint error"),
        ("arc", "Left 90° on 75 cm radius", "%.1f cm endpoint error"),
        ("ccw", "Left 360° on 75 cm radius", "%.1f cm return error"),
        ("cw", "Right 360° on 75 cm radius", "%.1f cm return error"),
    ]
):
    d = stats[k]
    v = (
        float(d["delta_rmse_deg"])
        if d["delta_rmse_deg"]
        else 100 * float(d["endpoint_error_m"])
    )
    yy = 498 + i * 24
    txt(L + 6, yy, k, 10, ink, True)
    txt(113, yy, desc)
    txt(303, yy, "%.2f s" % CASES[k].duration)
    txt(384, yy, outcome % v)
    line(L, yy + 7, R, yy + 7)
notes(
    682,
    "Reading the results",
    [
        "The left turn finished short of a full revolution. The right turn went past it. Keep both directions separate.",
        "Use the same speed and turn rate on every attempt. A steering correction would change the experiment.",
        "RMSE is the root mean square difference between measured and requested joint excursion.",
        "These paths use simulated pelvis position. The field measurement uses the midpoint between the feet.",
        "The rehearsal did not exercise the ROS connection, camera stream, hardware watchdog or physical stop.",
    ],
)
c.showPage()
c.save()
