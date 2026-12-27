"""Operator scorecards, offline image collection and observation-only tests."""

import csv
import fcntl
import hashlib
import io
import json
import math
import secrets
import time
from datetime import datetime, timezone
from pathlib import Path

import vision
from course import CASES
from results import save, tape_score
from targets import regions
from vision import atomic, check

POSITIONS = ("RIGHT", "LEFT", "ABSENT", "LEFT", "RIGHT")
STEPS = {
    "RIGHT": "Red Coca-Cola can clearly right of the green A4 sheet",
    "LEFT": "Red Coca-Cola can clearly left of the green A4 sheet",
    "ABSENT": "Green sheet visible, can out of view",
}


def ask(message, options=None, default=None):
    while True:
        answer = input(
            message + (" [" + str(default) + "]" if default is not None else "") + " > "
        ).strip()
        if not answer and default is not None:
            answer = str(default)
        if answer.lower() == "q":
            raise Cancelled()
        if answer and (not options or answer.lower() in options):
            return answer.lower() if options else answer
        print("Choose a listed option or q to go back.")


class Cancelled(Exception):
    pass


def number(message, low=-10000, high=10000):
    while True:
        try:
            value = float(ask(message))
            if math.isfinite(value) and low <= value <= high:
                return value
        except ValueError:
            pass
        print(f"Enter a number from {low} to {high}.")


def yes(message):
    return ask(message + " (y/n)", ("y", "n", "yes", "no")) in ("y", "yes")


def ledger(root, display=False):
    root.mkdir(parents=True, exist_ok=True)
    with (root / "scores.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        _write_ledger(root, display)


def _write_ledger(root, display):
    rows = []
    for path in sorted(root.glob("*/result.json")):
        result = json.loads(path.read_text())
        rows.append(
            dict(
                id=path.parent.name,
                mcp_request=result.get("mcp_request", ""),
                episode_id=result.get("episode_id", ""),
                **{k: result.get(k, "") for k in ("task", "source", "method", "status", "summary")},
            )
        )
    if rows:
        buf = io.StringIO()
        writer = csv.DictWriter(buf, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
        atomic(root / "scores.csv", buf.getvalue().encode())
    if display:
        for record in rows[-12:]:
            print(
                record["task"], "·", record["source"], "·", record["method"], "·", record["summary"]
            )
        print("Scorecards", root / "scores.csv" if rows else "— none yet")


class Attempt:
    def __init__(self, root, task, source, method):
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")
        self.folder = root / (stamp + "-" + secrets.token_hex(4))
        self.folder.mkdir(parents=True)
        self.result = dict(
            task=task,
            source=source,
            method=method,
            status="incomplete",
            summary="Incomplete",
            items=[],
        )
        self.write()

    def write(self):
        save(self.folder / "result.json", self.result)

    def __enter__(self):
        return self

    def finish(self, summary, **data):
        self.result.update(status="complete", summary=summary, **data)
        self.write()
        print(summary)

    def __exit__(self, kind, exc, tb):
        if kind:
            self.result.update(status="aborted", summary="Aborted", reason=kind.__name__)
            self.write()
        ledger(self.folder.parent)
        print("Saved", self.folder)


def walk_score(forward, left, heading, helped):
    score = tape_score(CASES["line"], None, forward, left, heading, 0, helped)
    # These are measurement targets only. This score has no control authority.
    score["within_target"] = (
        not helped and math.hypot(forward - 50, left) <= 10 and abs(heading) <= 10
    )
    return score


def transfer_score(lift, on_mat, clear, drop, helped):
    return dict(
        lifted=lift,
        released_on_mat=on_mat,
        stable_and_clear=clear,
        dropped=drop,
        intervention=helped,
        success=lift and on_mat and clear and not drop and not helped,
    )


def mcp_record(root):
    candidates = []
    for path in sorted((root.parent / "tasks").glob("*-real-pick/trial.json"), reverse=True):
        trial = json.loads(path.read_text())
        decision = trial.get("decision", {})
        if decision.get("transport") != "mcp":
            continue
        candidates.append((path.parent.name, decision["id"], trial["status"]))
        print(len(candidates), *candidates[-1])
    check(candidates, "No MCP task records here. Check the working copy or choose Other.")
    index = int(
        ask("Select the observed task by request ID", [str(i + 1) for i in range(len(candidates))])
    )
    return candidates[index - 1]


def episode_record(root):
    from episode_log import rows

    candidates = []
    for path in sorted(
        (root.parent / "episodes").glob("*/episode.json"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    ):
        meta = json.loads(path.read_text())
        if meta["active"] or meta["mode"] != "real":
            continue
        done = {
            e["data"]["request_id"]
            for e in rows(path.parent / "events.jsonl")
            if e["event"] == "response" and e["data"].get("action", {}).get("status") == "completed"
        }
        actions = {
            e["tool"]
            for e in rows(path.parent / "events.jsonl")
            if e["event"] == "request" and e["request_id"] in done
        }
        completed = meta["status"].startswith("Finished") and {"grasp", "release"} <= actions
        candidates.append((path.parent.name, meta["status"], completed))
        print(len(candidates), *candidates[-1][:2])
    check(candidates, "No ended real RGB episodes here. Check the working copy.")
    idx = int(ask("Select observed episode", [str(i + 1) for i in range(len(candidates))]))
    return candidates[idx - 1]


def operator_card(root, walk, *, manual_only=False):
    print("Score an existing lab trial. This record sends no commands and needs no connection.")
    print("Choose what drove the robot for this attempt.")
    methods = {"1": "Unitree controls", "2": "Lab WBC", "3": "Other or unknown", "4": "Practice"}
    if not walk and not manual_only:
        methods["5"] = "Measured transfer"
        methods["6"] = "Live RGB episode"
    key = ask("   ".join(k + " " + v for k, v in methods.items()), tuple(methods))
    method = methods[key]
    record = mcp_record(root) if key == "5" else None
    episode = episode_record(root) if key == "6" else None
    with Attempt(
        root,
        "Walk 50 cm" if walk else "Pick and place",
        "practice" if method == "Practice" else "operator report",
        method,
    ) as card:
        if episode:
            run, status, complete = episode
            card.result.update(episode_id=run, command_status=status)
            if not complete:
                card.finish("Stopped or unconfirmed transfer · unsuccessful", success=False)
                return
        if record:
            task, req, status = record
            card.result.update(task_folder=task, mcp_request=req, command_status=status)
            if status != "command completed":
                card.finish("Command incomplete · unsuccessful", success=False)
                return
        if not yes("Was the attempt completed for scoring"):
            card.finish("Stopped before completion · unsuccessful", success=False)
            return
        if walk:
            print(
                "Use the midpoint between matching foot marks, relative to the start. Left is positive."
            )
            score = walk_score(
                number("Forward distance in cm"),
                number("Sideways distance in cm"),
                number("Final heading change in degrees, left positive", -180, 180),
                yes("Was assistance or intervention needed"),
            )
            summary = (
                f"Endpoint error {score['endpoint_error_cm']:g} cm · heading {score['heading_deg']:g}° · "
                + ("within target" if score["within_target"] else "outside target")
            )
            card.finish(summary, measurement=score, success=score["within_target"])
        else:
            score = transfer_score(
                yes("Did the can lift clear of the table"),
                yes("Was it released upright on the green A4 sheet"),
                yes("Did it stay upright for 3 seconds with the hand clear"),
                yes("Was there a drop"),
                yes("Was assistance or intervention needed"),
            )
            card.finish(
                "Successful placement" if score["success"] else "Unsuccessful placement", **score
            )


def local_color(image):
    """A local color benchmark. It has no connection to Codex or the gesture channel."""
    import cv2
    import numpy as np

    frame = cv2.imdecode(np.frombuffer(image, dtype=np.uint8), cv2.IMREAD_COLOR)
    check(frame is not None, "Could not decode this image")
    h, w = frame.shape[:2]
    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)

    minimum = max(24, h * w * 0.0008)
    green = regions(hsv, "green", minimum)
    red = regions(hsv, "red", minimum)
    label = "UNCERTAIN"
    if (
        green
        and green[0][0] >= w * h * 0.003
        and (len(green) == 1 or green[1][0] < green[0][0] * 0.4)
    ):
        _, x1, _, width, _ = green[0]
        if not red:
            label = "ABSENT"
        elif max(x + a for _, x, _, a, _ in red) < x1:
            label = "LEFT"
        elif min(box[1] for box in red) > x1 + width:
            label = "RIGHT"
    return dict(label=label, cue="Local color test only. Looks for red relative to green paper.")


def file_photo(path):
    path = Path(path).expanduser()
    check(path.is_file(), "Select one JPEG file.")
    with path.open("rb") as stream:
        return vision.jpeg(stream.read(vision.MAX_BYTES + 1))


def assess(photo, method, expected=None):
    start = time.monotonic()
    check(method in ("Codex", "local color"), "Choose an image scoring method")
    answer = vision.validate_answer(
        vision.classify(photo) if method == "Codex" else local_color(photo)
    )
    result = dict(**answer, elapsed_s=round(time.monotonic() - start, 3))
    if expected is not None:
        result.update(correct=expected == answer["label"])
    return result


def show(feed, message):
    print(message)
    if feed:
        feed.panel = message


def clear_proposal(feed):
    if feed:
        if feed.publish:
            atomic(feed.directory / "choice.json", b"{}")
            atomic(feed.directory / "task.json", b"{}")
        feed.result = None
        feed.selected = None
        feed.panel = ""
        feed.status = "Observation only. No pending gesture."


def camera_test(root, feed, seconds=3):
    clear_proposal(feed)
    with Attempt(root, "Camera continuity", feed.source, "local") as card:
        show(feed, "Checking for new images…")
        start = time.monotonic()
        last = start
        longest = 0
        initial = seq = feed.capture()[0]["seq"]
        stale = 0
        while time.monotonic() - start < seconds:
            time.sleep(0.025)
            try:
                meta, _ = feed.capture()
            except RuntimeError:
                stale += 1
                continue
            if meta["seq"] != seq:
                longest = max(longest, meta["received"] - last)
                last = meta["received"]
                seq = meta["seq"]
        elapsed = time.monotonic() - start
        longest = max(longest, time.monotonic() - last)
        fps = round((seq - initial) / elapsed, 1)
        summary = f"{seq - initial} new frames · {fps} fps · longest observed gap {longest:.2f} s"
        if stale or seq == initial or feed.error:
            summary += " · check stream"
        if feed.source == "replay":
            summary += " · replay only"
        card.finish(
            summary,
            fps=fps,
            frames=seq - initial,
            stale_polls=stale,
            longest_gap_s=round(longest, 3),
        )
        feed.panel = summary


def saved_sets(root):
    sets = []
    for path in sorted(root.glob("*/result.json"), reverse=True):
        record = json.loads(path.read_text())
        if (
            record.get("task") == "Red can positions"
            and record.get("method") == "save only"
            and record.get("items")
        ):
            sets.append((path.parent, record))
    return sets


def can_test(root, feed, method, saved=None):
    """Never create a movement choice from a benchmark or a stored photo."""
    check(method in ("Codex", "local color", "save only"), "Unknown scoring method")
    check(feed is not None or saved is not None, "Choose a camera or a saved set")
    check(
        saved is not None or feed.source != "replay", "For the replay, use the single photo test."
    )
    clear_proposal(feed)
    source = feed.source if not saved else "saved " + saved[1]["source"]
    count = len(saved[1]["items"]) if saved else len(POSITIONS)
    with Attempt(root, "Red can positions", source, method) as card:
        if saved:
            card.result["original"] = saved[0].name
        right = 0
        last = None
        for i in range(count):
            if not saved:
                expected = POSITIONS[i]
                show(feed, f"{i + 1}/{count}   " + STEPS[expected])
                if method == "Codex":
                    ask("Type c to send this frame to Codex or q to finish", ("c",))
                else:
                    ask("Enter to capture locally or q to finish", ("take",), "take")
                meta, photo = feed.capture()
                check(meta["seq"] != last, "Frame did not advance")
                last = meta["seq"]
            else:
                item = saved[1]["items"][i]
                expected = item["expected"]
                check(expected in POSITIONS, "Unknown label")
                original = saved[0] / f"{i + 1}.jpg"
                photo = file_photo(original)
                check(hashlib.sha256(photo).hexdigest() == item["sha256"], "Stored photo changed")
                if method == "Codex":
                    print("Selected", original)
                    ask("Type c to send this photo to Codex or q to finish", ("c",))
            if feed and not saved:
                feed.selected = photo
                feed.result = None
                feed.status = "Photo selected · " + method
            (card.folder / f"{i + 1}.jpg").write_bytes(photo)
            row = dict(expected=expected, sha256=hashlib.sha256(photo).hexdigest())
            card.result["items"].append(row)
            card.write()
            if method != "save only":
                try:
                    result = assess(photo, method, expected)
                    row.update(result)
                    if feed and not saved:
                        feed.result = result
                    right += int(result["correct"])
                    print(method, result["label"], result["elapsed_s"], "s")
                except Exception as exc:
                    row.update(correct=False, error=type(exc).__name__)
                    print("No answer. Counted as a miss.", exc)
            card.write()
            if feed and not saved:
                feed.status = (
                    f"{method} · {i + 1} collected"
                    if method == "save only"
                    else f"{method} · {right}/{i + 1} correct"
                )
        summary = (
            f"{count} labeled photos saved locally"
            if method == "save only"
            else f"{method} · {right}/{count} correct"
        )
        card.finish(summary, correct=None if method == "save only" else right, attempts=count)
        if feed and not saved:
            feed.panel = summary
