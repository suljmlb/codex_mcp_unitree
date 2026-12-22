"""Export selected ranges of completed MCP exchanges from one public audit."""

import argparse
import json
import os
import re
from pathlib import Path
from tempfile import TemporaryDirectory

from unitree_g1_mcp.experience import Action, Clip, Frame, Selection, directory, read_photos
from unitree_g1_mcp.tasks import TASKS

ROOT = Path(__file__).resolve().parents[1]


def find_audit(root, episode):
    if not re.fullmatch("[a-f0-9]{32}", episode):
        raise ValueError("Invalid episode")
    matches = []
    for file in (root / "runs" / "audit").glob("*/events.jsonl"):
        if file.is_symlink() or file.parent.is_symlink():
            continue
        raw = file.read_bytes()
        if episode.encode() not in raw:
            continue
        events = [json.loads(line) for line in raw.splitlines()]
        if events[-1]["event"] == "disconnect" and events[-1].get("run") == episode:
            matches.append((file.parent, events))
    if len(matches) != 1:
        raise ValueError("Expected exactly one closed MCP session for this episode")
    return matches[0]


def extract(events, first, last):
    if not 1 <= first <= last:
        raise ValueError("Invalid move range")
    requests = {e["request_id"]: e for e in events if e["event"] == "request"}
    responses = [e for e in events if e["event"] == "response"]
    goals = {e["data"]["task"] for e in responses if "task" in e["data"]}
    [scene] = [key for key, goal in TASKS.items() if goals == {goal}]
    selected = [e for e in events if e["event"] == "terminal" and first <= e["sequence"] <= last]
    if len(selected) != last - first + 1:
        raise ValueError("Missing movement receipt")
    moves = {e["receipt"]["id"]: e["sequence"] for e in selected}
    opening = requests[selected[0]["receipt"]["id"]]["arguments"]["observation_id"]
    closing = selected[-1]["receipt"]["id"]
    live = [e for e in responses if e["data"].get("source") == "live"]
    [start] = [i for i, e in enumerate(live) if e["data"]["observation_id"] == opening]
    [end] = [i for i, e in enumerate(live) if e["data"]["request_id"] == closing]
    origin = live[start]["data"]["image_time_s"]
    frames = []
    previous = None
    for event in live[start : end + 1]:
        data = event["data"]
        key = data["request_id"]
        action = None
        if key in moves:
            request = requests[key]
            receipt = data["action"]
            if (
                receipt["id"] != key
                or receipt["kind"] != request["tool"]
                or request["arguments"] != dict(observation_id=previous, **receipt["requested"])
            ):
                raise ValueError("Movement and input observation do not match")
            action = Action(move=moves[key], **{k: v for k, v in receipt.items() if k != "id"})
        elif frames and requests[key]["tool"] != "observe":
            raise ValueError("Unexpected movement inside excerpt")
        # An observe response repeats the last receipt. Do not import that as another action.
        frames.append(
            Frame(
                image_time_s=round(data["image_time_s"] - origin, 6),
                state_time_s=round(data["state_time_s"] - origin, 6),
                skew_s=data["skew_s"],
                angles_deg=data["angles_deg"],
                gap_mm=data["gap_mm"],
                odometry=data["odometry"],
                images=event["images"],
                action=action,
            )
        )
        previous = data["observation_id"]
    if sum(f.action is not None for f in frames) != len(selected):
        raise ValueError("Missing live response")
    return Clip(version=1, scene=scene, frames=frames)


def export(root, episode, first, last, name, *, also=()):
    output = directory(root / "experiences", name)
    if output.exists():
        raise FileExistsError(output)
    source, events = find_audit(root, episode)
    clip = extract(events, first, last)
    if also:
        clip = Selection(version=2, clips=[clip, *(extract(events, a, b) for a, b in also)])
    output.parent.mkdir(mode=0o700, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as tmp:
        for frame in clip.frames:
            for camera, raw in read_photos(source, frame).items():
                (Path(tmp) / (frame.images[camera] + ".jpg")).write_bytes(raw)
        (Path(tmp) / "experience.json").write_text(
            clip.model_dump_json(indent=2, exclude_unset=True) + "\n"
        )
        # Only the user supplies feedback. Never copy text from a previous run.
        (Path(tmp) / "annotation.txt").touch(mode=0o600)
        Path(tmp).rename(output)
    return clip


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--episode", required=True)
    parser.add_argument("--from-move", type=int, required=True)
    parser.add_argument("--to-move", type=int, required=True)
    parser.add_argument(
        "--also",
        type=int,
        nargs=2,
        action="append",
        metavar=("FIRST", "LAST"),
        help="Add a later, nonadjacent range from this episode. Repeat for more ranges.",
    )
    parser.add_argument("--name", required=True)
    args = parser.parse_args()
    clip = export(ROOT, args.episode, args.from_move, args.to_move, args.name, also=args.also)
    print(f"Saved {len(clip.frames)} observations in experiences/{args.name}")
