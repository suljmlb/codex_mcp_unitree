"""Verify and export the 2026-12-28 series from local evidence. Never contact a service."""

import argparse
import csv
import hashlib
import io
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "monday"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tracking_lab"))
import benchmarks
import tracking

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = ROOT / "results/2026-12-28"
RUNS = ROOT / "monday/runs"
SCENES = [
    "right",
    "left",
    "absent",
    "left_repeat",
    "right_repeat",
    "inside",
    "crossing_edge",
    "outside",
    "absent",
    "inspection",
]
EXPECTED = ["RIGHT", "LEFT", "ABSENT", "LEFT", "RIGHT", "ON", "OFF", "OFF", "ABSENT", None]


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def audit(row, photo):
    folder = RUNS / "mcp" / row["audit"]
    events = [json.loads(s) for s in (folder / "events.jsonl").read_text().splitlines()]
    calls = [e["tool"] for e in events if e["event"] == "request"]
    replies = [e["data"] for e in events if e["event"] == "response"]
    tools = [t["name"] for t in events[0]["tools"]]
    require(tools == calls == ["get_task", "observe"], "Unexpected MCP tools")
    require(
        len(replies) == 2
        and "task" in replies[0]
        and "observation_id" in replies[1]
        and all(r["motion_available"] is False and r["source"] == "ssh" for r in replies),
        "Incomplete receipt",
    )
    images = [e["images"] for e in events if e.get("images")]
    require(
        images == [{"head": row["sha256"]}]
        and (folder / (row["sha256"] + ".jpg")).read_bytes() == photo,
        "MCP frame mismatch",
    )
    require(
        row["report"] == (folder / "report.txt").read_text().strip()
        and "**HOLD**" in row["report"],
        "Review inspection outcome",
    )


def camera_table():
    buf = io.StringIO()
    out = csv.writer(buf, lineterminator="\n")
    out.writerow(
        [
            "trial",
            "attempt",
            "scene",
            "kind",
            "started_utc",
            "revision",
            "expected",
            "opencv",
            "opencv_s",
            "codex",
            "analysis_s",
            "opencv_match",
            "codex_match",
            "frame_sha256",
        ]
    )
    counts = Counter()
    for path in sorted((RUNS / "camera-lab").glob("20261228T*/result.json")):
        if not "20261228T063409" <= path.parent.name[:15] <= "20261228T065037":
            continue
        r = json.loads(path.read_text())
        n = r["trial"]
        counts[n] += 1
        image = (path.parent / "head.jpg").read_bytes()
        require(
            r["id"] == path.parent.name
            and r["status"] == "complete"
            and r["source"] == "ssh"
            and r["revision"] in ("907da9f", "bf880ff"),
            "Unexpected provenance",
        )
        require(hashlib.sha256(image).hexdigest() == r["sha256"], "Frame digest mismatch")
        require(
            cv2.imdecode(np.frombuffer(image, np.uint8), cv2.IMREAD_COLOR).shape == (480, 640, 3),
            "Unexpected frame geometry",
        )
        expected = EXPECTED[n]
        require(
            expected == r["expected"]
            and r["kind"] == ("position" if n < 5 else "placement" if n < 9 else "mcp"),
            "Trial plan changed",
        )
        base = r.get("baseline", {})
        if n < 5:
            require(
                benchmarks.local_color(image)["label"] == base["label"]
                and base["correct"] == (base["label"] == expected),
                "Color score mismatch",
            )
        if n == 9:
            audit(r, image)
            prediction = "HOLD"
        else:
            prediction = r["answer"]["label"]
            require(
                prediction in {"LEFT", "RIGHT", "ABSENT", "UNCERTAIN", "ON", "OFF"}
                and r["correct"] == (prediction == expected),
                "Classification mismatch",
            )
        out.writerow(
            [
                n + 1,
                counts[n],
                SCENES[n],
                r["kind"],
                datetime.fromtimestamp(r["created"], timezone.utc).isoformat(
                    timespec="milliseconds"
                ),
                r["revision"],
                expected,
                base.get("label"),
                base.get("elapsed_s"),
                prediction,
                r["elapsed"],
                base.get("correct"),
                r.get("correct"),
                r["sha256"],
            ]
        )
    require(counts == Counter([*range(10), 1]), "Incomplete first series")
    return buf.getvalue()


def stationary():
    results = {}
    for folder in sorted((RUNS / "tracking-lab").glob("20261228T0649*-*")):
        r = json.loads((folder / "result.json").read_text())
        require(
            r["source"] == "simulation"
            and r["status"] == "completed"
            and r["revision"] == "7075bcc"
            and r["build"] == "7200476ee6c3c580",
            "Wrong reference run",
        )
        case = r["case"]
        rows = tracking.parse((folder / "trace.csv").read_bytes())
        require(len(rows) == 400 and r["samples"] == 400 and r["duration"] == 8, "Bad trace")
        score = tracking.score(case, rows)
        require(score == r["score"], "Recomputed tracking metrics differ")
        require(case not in results, "Duplicate simulation")
        results[case] = dict(
            run=folder.name,
            **{k: r[k] for k in ("revision", "build", "samples", "duration", "source")},
            score=score,
        )
    require(set(results) == set(tracking.CASES), "Missing simulation")
    return json.dumps(dict(joints=tracking.JOINTS, simulations=results), indent=2) + "\n"


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--write", action="store_true", help="Create a new archive without overwriting files"
    )
    options = p.parse_args()
    files = {"camera_attempts.csv": camera_table(), "stationary.json": stationary()}
    for name, data in files.items():
        dest = ARCHIVE / name
        if options.write:
            dest.parent.mkdir(exist_ok=True, parents=True)
            with dest.open("x") as stream:
                stream.write(data)
        require(dest.read_text() == data, "Archive differs from private records")
        print("Verified", name)


if __name__ == "__main__":
    main()
