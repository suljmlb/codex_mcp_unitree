"""Render an operator-only copy after the simulator and MCP session have closed."""

import json
import subprocess
import textwrap
from bisect import bisect_right
from pathlib import Path

import imageio_ffmpeg
from PIL import ImageFont

if __package__:
    from .export_experience import find_audit
else:
    from export_experience import find_audit

FPS = 12.5
HEADER = """[Script Info]
ScriptType: v4.00+
PlayResX: 960
PlayResY: 540
WrapStyle: 2
ScaledBorderAndShadow: yes
[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: main,Helvetica Neue,24,&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,0,0,4,0,0,0,1
[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


def align(timing, events):
    """Pair the admitted command with its own pre-action caption, never a nearby request."""
    requests = {e["request_id"]: e for e in events if e["event"] == "request"}
    terminals = {e["receipt"]["id"]: e["receipt"] for e in events if e["event"] == "terminal"}
    dispatches = {
        e["sequence"]: e["receipt"]
        for e in events
        if e["event"] == "dispatch" and e["receipt"]["kind"] != "done"
    }
    stamps = timing["frames"]
    if not stamps or stamps != sorted(stamps):
        raise ValueError("Invalid frame times")
    rows = []
    for i, m in enumerate(timing["moves"], 1):
        receipt = dispatches[i]
        key = receipt["id"]
        request = requests[key]
        if (
            m["sequence"] != i
            or request["tool"] != receipt["kind"]
            or request["arguments"]
            != {**receipt["requested"], "observation_id": request["arguments"]["observation_id"]}
        ):
            raise ValueError("Command and recording disagree")
        start = bisect_right(stamps, m["start"])
        end = bisect_right(stamps, m["end"])
        if start >= len(stamps) or end < start or (rows and rows[-1]["start"] >= start):
            raise ValueError("No distinct video frame for a movement")
        rows.append(
            dict(
                move=i,
                start=start,
                end=end,
                action_note=request["action_note"],
                action=terminals.get(key, receipt),
            )
        )
    return rows


def describe(action):
    r = action["requested"]
    kind = action["kind"]
    if kind == "jog_arm":
        return f"{r['joint'].replace('_', ' ').capitalize()}   {r['delta_deg']:+g}°"
    if kind == "move_arm":
        frame = "   (wrist frame)" if r["frame"] == "wrist" else ""
        return f"{r['side'].title()} hand   /   {r['direction']} {r['distance_cm']:g} cm{frame}"
    if kind == "grip":
        return f"{r['position'].title()} {r['side']} gripper"
    if kind == "walk":
        return f"Walk {r['direction']} {r['distance_cm']:g} cm"
    if kind == "turn":
        return f"Turn {r['direction']} {r['angle_deg']:g}°"
    return "Return both arms to ready"


def feedback(action):
    if action.get("estimated_displacement_cm") is not None:
        return (
            f"Estimated hand travel   {action['estimated_displacement_cm']:+.2f} cm along request"
        )
    if action.get("measured_gap_mm") is not None:
        return f"Measured opening   {action['measured_gap_mm']:g} mm"
    if action.get("estimated_forward_distance_cm") is not None:
        return (
            f"Estimated travel   {action['estimated_forward_distance_cm']:+.1f} cm forward"
            f"   /   {action['estimated_lateral_distance_cm']:+.1f} cm left"
            f"   /   {action['estimated_heading_change_deg']:+.1f}° turn"
        )
    if action.get("estimated_change"):
        return f"Estimated turn   {action['estimated_change']['heading_deg']:+.1f}°"
    return "Check the camera views for the result"


def subtitles(rows, frames):
    # Keep captions entirely below the three RGB views. Treat all note text as plain data.
    lines = [HEADER]
    font = ImageFont.truetype("/System/Library/Fonts/HelveticaNeue.ttc", 23)

    def clock(frame):
        cs = round(100 * frame / FPS)
        return f"{cs // 360000}:{cs // 6000 % 60:02}:{cs // 100 % 60:02}.{cs % 100:02}"

    def label(start, end, x, y, size, message, color="F1F5F9", align=4, bold=0):
        if end <= start:
            return
        safe = message.translate(str.maketrans({"\\": "∖", "{": "(", "}": ")"}))
        if not safe.isprintable():
            raise ValueError("Invalid subtitle text")
        bgr = color[4:6] + color[2:4] + color[:2]
        lines.append(
            f"Dialogue: 0,{clock(start)},{clock(end)},main,,0,0,0,,"
            f"{{\\an{align}\\pos({x},{y})\\fs{size}\\b{bold}\\c&H{bgr}&}}{safe}\n"
        )

    if rows:
        label(0, rows[0]["start"], 22, 421, 23, "Initial camera check")
    for i, row in enumerate(rows):
        start = row["start"]
        finish = rows[i + 1]["start"] if i + 1 < len(rows) else frames
        stop = min(row["end"], finish)
        a = row["action"]
        label(start, finish, 20, 389, 25, f"Move {row['move']} / 100", "67E8CB", bold=1)
        label(start, finish, 208, 389, 25, describe(a), bold=1)
        label(start, stop, 940, 389, 20, "Moving", "B8C8DA", 6)
        label(
            stop,
            finish,
            940,
            389,
            20,
            a["execution"].title(),
            "67E8CB" if a["execution"] == "completed" else "FFAF83",
            6,
        )
        label(start, finish, 20, 428, 17, "CODEX NOTE", "83BDFC", bold=1)
        words = textwrap.wrap(row["action_note"], width=68, break_on_hyphens=False)
        if len(words) > 3:
            words = textwrap.wrap(row["action_note"], width=80, break_on_hyphens=False)
        size = min(23, int(23 * 780 / max(1, max(map(font.getlength, words)))))
        for line, phrase in enumerate(words):
            label(start, finish, 156, 428 + line * 26, size, phrase)
        label(start, stop, 20, 518, 18, "Motion in progress", "A7BBD2")
        label(stop, finish, 20, 518, 18, feedback(a), "BDCDDE")
    return "".join(lines)


def render(folder: Path):
    folder = folder.resolve()
    timing = json.loads((folder / "timing.json").read_text())
    if not timing["moves"]:
        return None
    _, events = find_audit(folder.parents[1], folder.name)
    rows = align(timing, events)
    [video] = (folder / "recordings").glob("*.mp4")
    captions = folder / "captions.ass"
    captions.write_text(subtitles(rows, len(timing["frames"])), encoding="utf-8")
    (folder / "captions.json").write_text(json.dumps(rows, indent=2, ensure_ascii=False))
    output = folder / "captioned.mp4"
    subprocess.run(
        [
            imageio_ffmpeg.get_ffmpeg_exe(),
            "-loglevel",
            "error",
            "-y",
            "-i",
            str(video),
            "-vf",
            "pad=960:540:0:0:0x101F33,ass=captions.ass",
            "-an",
            "-c:v",
            "libx264",
            "-threads",
            "2",
            "-preset",
            "veryfast",
            "-crf",
            "16",
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
            str(output),
        ],
        cwd=folder,
        check=True,
    )
    return output


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("episode_folder", type=Path)
    print(render(parser.parse_args().episode_folder))
