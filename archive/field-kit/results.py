"""Independent tape endpoint and per-trial tracking scores. No robot connection."""

import csv
import json
import os
import tempfile
from math import atan2, degrees, hypot, isfinite, remainder, sqrt
from statistics import mean, median

from course import CASES, LEAD, reference


def save(path, data):
    tmp = path.with_suffix(".part")
    tmp.write_text(json.dumps(data, allow_nan=False, indent=2) + "\n")
    tmp.replace(path)


def rmse(values):
    return sqrt(mean(x * x for x in values))


def tracking(c, rows):
    """Use timestamps and measured angles, without fitting a time shift or rescaling gain."""
    if len(rows) < 2:
        raise ValueError("No trace")
    t = [row["t"] for row in rows]
    if t[0] < 0 or t[0] > 0.1 or t[-1] < c.duration - 0.10 or t[-1] > c.duration + 0.15:
        raise ValueError("Missing start or finish")
    if not all(0 < b - a <= 0.15 for a, b in zip(t, t[1:])):
        raise ValueError("Out of order or gap over 150 ms")
    if any(not isfinite(v) for r in rows for v in r.values()):
        raise ValueError("Non-finite measurement")
    raw = [r["yaw"] for r in rows]
    yaw = [0.0]
    for a, b in zip(raw, raw[1:]):
        step = remainder(b - a, 360)
        if abs(step) > 30:
            raise ValueError("Yaw discontinuity")
        yaw.append(yaw[-1] + step)
    targets = [reference(c, x) for x in t]
    end = [i for i, x in enumerate(t) if x >= c.duration - 1]
    start = [i for i, x in enumerate(t) if 1 <= x < LEAD]
    if not start or not end:
        raise ValueError("Missing baseline or settled state")
    yaw_start = median(yaw[i] for i in start)
    yaw_end = median(yaw[i] for i in end) - yaw_start
    stats = dict(
        n=len(t),
        duration_s=t[-1],
        peak_tilt_deg=max(r["tilt"] for r in rows),
        net_yaw_deg=yaw_end,
        turn_error_deg=yaw_end - c.turn,
        yaw_rmse_deg=rmse(y - yaw_start - r.yaw_deg for y, r in zip(yaw, targets)),
        max_gap_ms=max(b - a for a, b in zip(t, t[1:])) * 1000,
    )
    if c.joint:
        initial = median(rows[i]["angle"] for i in start)
        deltas = [r["angle"] - initial for r in rows]
        err = [d - s.delta_deg for d, s in zip(deltas, targets)]
        plateau = median(d for d, x in zip(deltas, t) if LEAD + 3 <= x < LEAD + 4)
        stats.update(
            joint=c.joint,
            reference_deg=c.delta,
            initial_deg=initial,
            plateau_deg=plateau,
            gain=plateau / c.delta,
            rmse_deg=rmse(e for e, x in zip(err, t) if x >= LEAD),
            peak_error_deg=max(map(abs, err)),
            return_error_deg=median(deltas[i] for i in end),
        )
    return {k: round(v, 5) if isinstance(v, float) else v for k, v in stats.items()}


def endpoint(args):
    """Use homologous left/right foot marks. In the initial frame +x is forward, +y left."""
    if args.feet is not None:
        if any(v is not None for v in (args.x, args.y, args.heading)):
            raise ValueError("Choose either --feet or --x --y --heading")
        xl, yl, xr, yr = args.feet
        if not all(map(isfinite, args.feet)) or hypot(xl - xr, yl - yr) < 1:
            raise ValueError("Need two distinct, finite foot positions in cm")
        return (xl + xr) / 2, (yl + yr) / 2, degrees(atan2(xr - xl, yl - yr))
    if None in (args.x, args.y, args.heading):
        raise ValueError("Supply --feet XL YL XR YR or all of --x --y --heading")
    return args.x, args.y, args.heading


def measure(case, args, stats=None):
    if abs(case.turn) == 360 and args.gates is None:
        raise ValueError("Record --gates 0..3 from the observed route")
    result = tape_score(
        case, stats, *endpoint(args), args.gates or 0, args.intervention, args.offsets
    )
    if args.feet is not None:
        result["feet_cm"] = args.feet
    return result


def tape_score(
    c, stats, x_cm, y_cm, heading_deg, gates, intervention=False, gate_offsets=None
):
    """Floor coordinates are relative to the initial foot midpoint and initial body axes."""
    if not all(map(isfinite, [x_cm, y_cm, heading_deg])) or abs(heading_deg) > 180:
        raise ValueError("Use finite cm and signed final heading in [-180,180]")
    goal = reference(c, c.duration)
    circle = abs(c.turn) == 360
    required = 3 if circle else 0
    if gates < 0 or gates > required:
        raise ValueError("Only circles use the three ordered gates")
    error = hypot(x_cm - 100 * goal.x, y_cm - 100 * goal.y)
    heading_error = remainder(heading_deg - c.turn, 360)
    result = dict(
        x_cm=x_cm,
        y_cm=y_cm,
        heading_deg=heading_deg,
        endpoint_error_cm=round(error, 3),
        heading_error_deg=round(heading_error, 3),
        intervention=intervention,
        gates_in_order=gates,
    )
    if gate_offsets is not None:
        if not circle or len(gate_offsets) != 3 or not all(map(isfinite, gate_offsets)):
            raise ValueError("Enter three signed gate offsets for a circle")
        result.update(
            gate_offsets_cm=gate_offsets, gate_rmse_cm=round(rmse(gate_offsets), 3)
        )
        if gates == 3 and max(map(abs, gate_offsets)) > 20:
            raise ValueError("A gate outside the 20 cm band cannot count as crossed")
    if stats is None:
        return dict(**result, screen="unscored", source="tape_only")
    # Descriptive screens only. These are not hardware safety limits.
    checks = {
        "unassisted": not intervention,
        "gates": gates == required,
        "position": error <= (15 if circle else 10 if c.length else 3),
        "heading": abs(heading_error) <= (10 if c.length else 5),
        "signed_turn": abs(stats["turn_error_deg"])
        <= (15 if circle else 10 if c.length else 5),
    }
    if c.joint:
        checks.update(
            trajectory=stats["rmse_deg"] <= 3,
            amplitude=0.7 <= stats["gain"] <= 1.3,
            return_to_start=abs(stats["return_error_deg"]) <= 2,
        )
    return dict(
        **result, checks=checks, screen="within" if all(checks.values()) else "outside"
    )


def record_score(folder, args):
    meta = json.loads((folder / "trial.json").read_text())
    if meta["status"] != "complete":
        raise ValueError(
            "Only a completed trial has an endpoint score. Aborted runs stay in the ledger."
        )
    case = CASES[meta["case"]]
    if meta["reference"] != vars(case):
        raise ValueError("Use the same reference version as the trial")
    with (folder / "samples.csv").open() as f:
        rows = [
            {k: float(row[k]) for k in ("t", "yaw", "tilt", "angle")}
            for row in csv.DictReader(f)
        ]
    stats = tracking(case, rows)
    result = measure(case, args, stats)
    data = dict(case=case.name, source=meta["source"], stats=stats, tape=result)
    path = folder / "score.json"
    # Publish a complete file once, including when two tabs submit at the same time.
    with tempfile.NamedTemporaryFile(mode="w", dir=folder) as tmp:
        json.dump(data, tmp, indent=2, allow_nan=False)
        tmp.flush()
        try:
            os.link(tmp.name, path)
        except FileExistsError as e:
            raise ValueError("Already scored. Preserve the existing record.") from e
    return data


def score(folder, args):
    print(json.dumps(record_score(folder, args), indent=2))


def ledger(root):
    rows = []
    for p in sorted(root.glob("*/trial.json")):
        m = json.loads(p.read_text())
        if m.get("operation") == "check":
            continue
        s = p.with_name("score.json")
        if s.exists():
            data = json.loads(s.read_text())
            a, b = data["stats"], data["tape"]
        else:
            a, b = m.get("stats", {}), {}
        rows.append(
            dict(
                run=p.parent.name,
                case=m["case"],
                source=m["source"],
                status=m["status"],
                screen=b.get("screen", "unscored"),
                reason=m.get("reason", ""),
                **{
                    k: a.get(k)
                    for k in (
                        "net_yaw_deg",
                        "turn_error_deg",
                        "yaw_rmse_deg",
                        "peak_tilt_deg",
                        "rmse_deg",
                        "gain",
                        "return_error_deg",
                    )
                },
                **{
                    k: b.get(k)
                    for k in (
                        "x_cm",
                        "y_cm",
                        "heading_deg",
                        "endpoint_error_cm",
                        "heading_error_deg",
                        "gates_in_order",
                        "gate_rmse_cm",
                        "intervention",
                    )
                },
            )
        )
    if not rows:
        raise ValueError("No trials found")
    with (root / "ledger.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(f"{len(rows)} trials in {root / 'ledger.csv'}")
    for source, case in sorted({(r["source"], r["case"]) for r in rows}):
        subset = [r for r in rows if (r["source"], r["case"]) == (source, case)]
        errors = [
            r["endpoint_error_cm"] for r in subset if r["endpoint_error_cm"] is not None
        ]
        print(
            source,
            case,
            len(subset),
            "attempts,",
            len(errors),
            "scored,",
            sum(r["screen"] == "within" for r in subset),
            "within screen.",
            "Median endpoint %.1f cm" % median(errors) if errors else "",
        )
