"""Score only the measured path. Never substitute the integrated command."""

import json
import math
import time
from pathlib import Path
from statistics import median

from episode_log import Episode, rows
from gait import DESCRIPTIONS, LEGS, RADIUS, ROUTES
from results import save
from vision import ROOT, atomic


def metrics(name, trace, truth=False):
    if not trace:
        return {}
    x, y = ("actual_x", "actual_y") if truth else ("x", "y")
    if not all(x in row and y in row for row in trace):
        return {}
    legs = ROUTES[name]
    final = trace[-1]
    leg = LEGS[legs[-1]]
    distance = [math.hypot(r[x], r[y]) for r in trace]
    angle = median(r["yaw"] for r in trace if r["t"] >= final["t"] - 0.5)
    result = dict(
        source="Simulated foot positions" if truth else "Estimated from joints and IMU",
        duration_s=final["t"],
        end_x_m=final[x],
        end_y_m=final[y],
        origin_error_m=distance[-1],
        yaw_deg=angle,
        heading_error_deg=angle - leg.turn,
        peak_tilt_deg=max(r["tilt"] for r in trace),
        max_distance_m=max(distance),
        max_gap_ms=max([0.0] + [1000 * (b["t"] - a["t"]) for a, b in zip(trace, trace[1:])]),
    )
    if leg.lateral:
        stops = [r for r in trace if r["op"] == "end"]
        points = [0.0] + [r[y] for r in stops]
        result.update(
            waypoints_m=points[1:],
            legs_m=[b - a for a, b in zip(points, points[1:])],
            waypoint_errors_m=[r[y] - r["target_y"] for r in stops],
            max_forward_drift_m=max(abs(r[x]) for r in trace),
            max_heading_drift_deg=max(abs(r["yaw"]) for r in trace),
        )
    elif leg.arc:
        offsets = [math.hypot(r[x], r[y] - RADIUS) - RADIUS for r in trace]
        count = 0
        gates = [(RADIUS, RADIUS), (0, 2 * RADIUS), (-RADIUS, RADIUS)][: leg.turn // 90]
        for r in trace:
            if count < len(gates) and math.dist((r[x], r[y]), gates[count]) <= 0.20:
                count += 1
        result.update(
            nominal_radius_m=RADIUS,
            gates_in_order=count,
            gates_total=len(gates),
            radial_rmse_m=math.sqrt(sum(v * v for v in offsets) / len(trace)),
            max_radial_error_m=max(map(abs, offsets)),
        )
    return {
        k: round(v, 5)
        if isinstance(v, float)
        else [round(x, 5) for x in v]
        if isinstance(v, list)
        else v
        for k, v in result.items()
    }


def finish(folder, meta, trace, status):
    name = meta["course"]
    meta.update(status=status, ended=time.time())
    save(folder / "trace.json", trace)
    stats = {"estimate": metrics(name, trace)}
    if meta["mode"] == "sim":
        stats["physics"] = metrics(name, trace, True)
    save(folder / "score.json", stats)
    save(folder / "trial.json", meta)
    print(DESCRIPTIONS[name], status, stats.get("physics", stats["estimate"]), flush=True)


def replay(folder):
    meta = json.loads((folder / "trial.json").read_text())
    stats = folder / "score.json"
    trace = folder / "trace.json"
    samples = (
        json.loads(trace.read_bytes()) if trace.exists() else list(rows(folder / "telemetry.jsonl"))
    )
    if meta["status"] == "running":
        meta["status"] = "Interrupted • verify outcome"
    start = meta["started"]
    if samples and "recorded_at" in samples[0]:
        start = samples[0]["recorded_at"] - samples[0]["t"]
    data = dict(
        meta=meta,
        stats=json.loads(stats.read_bytes()) if stats.exists() else {},
        path=samples,
        frames=[dict(t=r["ts"] - start, file=r["file"]) for r in rows(folder / "frames.jsonl")],
        active=False,
    )
    body = json.dumps(data, allow_nan=False, separators=(",", ":")).replace("<", "\\u003c")
    page = (ROOT / "gait.html").read_text().replace("/*RUN*/null", body)
    atomic(folder / "replay.html", page.encode())


class Monitor(Episode):
    template = "gait.html"

    def data(self, offline=False):
        count, latest = self.progress()
        meta = json.loads((self.folder / "trial.json").read_text())
        score = self.folder / "score.json"
        return dict(
            meta=meta,
            path=list(rows(self.folder / "telemetry.jsonl")),
            latest=latest,
            count=count,
            active=self.active,
            frames=[],
            stats=json.loads(score.read_bytes()) if score.exists() else {},
        )

    def finish(self, status):
        self.tape.close()
        self.status = status
        self.active = False
        self.save()
        replay(self.folder)


if __name__ == "__main__":
    import sys

    replay(Path(sys.argv[1]))
