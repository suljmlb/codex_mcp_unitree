"""Offline scoring shared by the simulator and independently recorded lab traces."""

import csv
import io
import json
import math
import time
from statistics import mean

CASES = {"left": ("left", "raise"), "right": ("right", "raise"), "forward": ("both", "forward")}
SIDES = ("left", "right")
LEGS = ("hip_pitch", "hip_roll", "hip_yaw", "knee", "ankle_pitch", "ankle_roll")
ARMS = (
    "shoulder_pitch",
    "shoulder_roll",
    "shoulder_yaw",
    "elbow",
    "wrist_roll",
    "wrist_pitch",
    "wrist_yaw",
)
JOINTS = (
    tuple(f"{s}_{j}" for s in SIDES for j in LEGS)
    + ("waist_yaw", "waist_roll", "waist_pitch")
    + tuple(f"{s}_{j}" for s in SIDES for j in ARMS)
)
FIELDS = (
    ["time_s"]
    + [f"{k}_{j}_deg" for k in ("target", "measured") for j in JOINTS]
    + [
        "pelvis_tilt_deg",
        "max_ankle_xy_mm",
        "both_feet_contact",
        "wrist_dx_mm",
        "wrist_dy_mm",
        "wrist_dz_mm",
    ]
)


def csv_bytes(rows):
    buf = io.StringIO()
    out = csv.writer(buf)
    out.writerow(FIELDS)
    for r in rows:
        out.writerow(
            [
                r["t"],
                *(r["ref"] or [None] * 29),
                *r["actual"],
                r["tilt"],
                r["drift"],
                int(r["contact"]) if r["contact"] is not None else None,
                *r["wrist"],
            ]
        )
    return buf.getvalue().encode()


def parse(data):
    reader = csv.reader(io.StringIO(data.decode("utf-8-sig")))
    if next(reader, []) != FIELDS:
        raise ValueError("Use the 29-joint CSV template and keep the header unchanged.")
    rows = []
    for i, row in enumerate(reader):
        if i >= 6000 or len(row) != len(FIELDS):
            raise ValueError("Expected at most 6,000 samples in the template format.")
        try:
            v = [float(x) if x else None for x in row]
        except ValueError:
            raise ValueError(f"Non-numeric input at line {i + 2}.") from None
        if (
            any(x is None for x in v[:59])
            or any(x is not None and (not math.isfinite(x) or abs(x) > 1e6) for x in v)
            or v[0] < 0
            or (rows and v[0] <= rows[-1]["t"])
            or max(map(abs, v[1:59])) > 360
            or (v[59] is not None and not 0 <= v[59] <= 180)
            or (v[60] is not None and v[60] < 0)
            or v[61] not in (0, 1, None)
        ):
            raise ValueError(f"Invalid joint, timestamp or stability value at line {i + 2}.")
        rows.append(
            dict(
                t=v[0],
                ref=v[1:30],
                actual=v[30:59],
                tilt=v[59],
                drift=v[60],
                contact=bool(v[61]) if v[61] is not None else None,
                wrist=v[62:],
            )
        )
    if len(rows) < 2:
        raise ValueError("Include at least two time-aligned samples.")
    start = rows[0]["t"]
    for r in rows:
        r["t"] -= start
    return rows


def score(case, rows):
    side, motion = CASES[case]
    first = 22 if side == "right" else 15
    active = range(first, first + (14 if side == "both" else 7))
    opposite = 22 if first == 15 else 15

    def rms(errors):
        return round(math.sqrt(mean(x * x for x in errors)), 4)

    def peak(values):
        return None if None in values else round(max(values), 4)

    def error(r, i):
        return r["actual"][i] - r["ref"][i]

    def group(indices):
        if rows[0]["ref"] is None:
            return None
        return rms(error(r, i) for r in rows for i in indices)

    def shift(r, i):
        return abs(r["actual"][i] - rows[0]["actual"][i])

    return dict(
        arm=group(active),
        body=group(range(29)),
        lower=group(range(15)),
        left=group(range(15, 22)),
        right=group(range(22, 29)),
        joints=[group([i]) for i in range(29)],
        travel=[round(max(shift(r, i) for r in rows), 3) for i in range(29)],
        active=first + (motion == "raise"),
        tilt=peak([r["tilt"] for r in rows]),
        drift=peak([r["drift"] for r in rows]),
        opposite=None
        if side == "both"
        else round(max(shift(r, i) for r in rows for i in range(opposite, opposite + 7)), 4),
        return_error=round(max(shift(rows[-1], i) for i in active), 4),
        gap=round(max(b["t"] - a["t"] for a, b in zip(rows, rows[1:], strict=False)) * 1000, 3),
        contact=None
        if any(r["contact"] is None for r in rows)
        else round(100 * mean(r["contact"] for r in rows), 3),
        wrist=peak([r["wrist"][2 if motion == "raise" else 0] for r in rows]),
    )


def save(folder, name, data):
    path = folder / name
    tmp = path.with_suffix(".part")
    tmp.write_text(json.dumps(data, allow_nan=False))
    tmp.replace(path)


def write_run(folder, case, rows, source, revision, **extra):
    info = dict(
        id=folder.name,
        case=case,
        source=source,
        revision=revision,
        created=time.time(),
        status="completed",
        score=score(case, rows),
        samples=len(rows),
        duration=rows[-1]["t"],
        **extra,
    )
    save(folder, "trace.json", rows)
    (folder / "trace.csv").write_bytes(csv_bytes(rows))
    save(folder, "result.json", info)
    return info
