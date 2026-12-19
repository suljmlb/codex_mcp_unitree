"""Build public values from individual scalar readings. No upstream text is trusted."""

import base64
import io
import math
import re
from importlib.resources import files
from typing import Literal

from PIL import Image
from pydantic import BaseModel, ConfigDict, Field

from .contracts import CAMERAS, JOINTS, SIDES

# Only reviewed operator goals. Ignore free-form Tips and all upstream task strings.
TASKS = {
    "bottle": "Place the bottle upright on the blue mat and release it.",
    "dial": "Turn the yellow pointer clockwise to the green mark (45° ± 5°), then release.",
    "drawer": "Open the drawer, place the orange tin inside, then close the drawer.",
}
# Only local, reviewed package resources. Never construct a path from a tool or simulator input.
TASK_GUIDELINES = {
    key: files(__package__).joinpath("guidelines", f"{key}.txt").read_text(encoding="utf-8").strip()
    for key in TASKS
}


class Blocked(Exception):
    """Public error codes are explicitly enumerated at the MCP boundary."""


class Reading(BaseModel):
    model_config = ConfigDict(strict=True, allow_inf_nan=False, extra="forbid", frozen=True)


class Odometry(Reading):
    x_m: float
    y_m: float
    heading_deg: float = Field(ge=-180, le=180)


class Gaps(Reading):
    left: float = Field(ge=0, le=110)
    right: float = Field(ge=0, le=110)


class Sensors(Reading):
    state_time_s: float = Field(ge=0)
    angles_deg: dict[str, float]
    gap_mm: Gaps
    odometry: Odometry

    @classmethod
    def read(cls, raw, *, historical=False):
        angles = raw["angles"]
        if set(angles) != set(JOINTS):
            raise Blocked("sensor_unavailable")
        odo = raw["odometry"]
        gaps = {s: raw["gaps"][s] if historical else raw["hands"][s]["gap"] for s in SIDES}
        return cls(
            state_time_s=raw["time"],
            angles_deg={j: angles[j] for j in JOINTS},
            gap_mm=Gaps(**gaps),
            odometry=Odometry(x_m=odo["x"], y_m=odo["y"], heading_deg=odo["heading"]),
        )

    def changed(self, other):
        a, b = self.odometry, other.odometry
        return (
            any(abs(self.angles_deg[j] - other.angles_deg[j]) > 5 for j in JOINTS)
            or abs(self.gap_mm.left - other.gap_mm.left) > 4
            or abs(self.gap_mm.right - other.gap_mm.right) > 4
            or math.hypot(a.x_m - b.x_m, a.y_m - b.y_m) > 0.03
            or abs(math.remainder(a.heading_deg - b.heading_deg, 360)) > 4
        )


class Recording(Reading):
    status: Literal["idle", "recording", "saving", "saved", "error", "empty"]
    frames: int = Field(ge=0)


class State(Reading):
    sequence: int = Field(ge=0)
    remaining_motions: int | None = Field(default=None, ge=0)
    generation: int = Field(ge=0)
    scene: Literal["bottle", "dial", "drawer"]
    sensors: Sensors
    busy: bool
    ended: bool
    last: str | None
    active: str | None
    result: Literal["ready", "running", "ok", "stopped", "error"]
    estimated_displacement_cm: float | None = None
    camera_ok: bool
    history_ok: bool
    recording: Recording

    @classmethod
    def read(cls, raw):
        check_episode(raw)
        if raw["fault"] != "" or raw["fallen"] is not False:
            raise Blocked("controller_unavailable")
        if raw["benchmark"] not in TASKS:
            raise Blocked("unsupported_episode")
        ended = raw["completion"] is not None
        if ended and raw["completion"]["declaredDone"] is not True:
            raise Blocked("controller_unavailable")
        if not ended and raw["paused"] is not False:
            raise Blocked("controller_unavailable")
        rec = raw["recording"]
        cm = raw["result"].get("estimatedDisplacementCm")
        if type(cm) not in (int, float) or not math.isfinite(cm):
            cm = None
        return cls(
            sequence=raw["sequence"],
            remaining_motions=raw.get("remainingMotions"),
            generation=raw["stopGeneration"],
            scene=raw["benchmark"],
            sensors=Sensors.read(raw),
            busy=raw["busy"],
            ended=ended,
            last=raw["lastCommand"],
            active=raw["active"],
            result=raw["result"]["status"],
            estimated_displacement_cm=cm,
            camera_ok=raw["cameraError"] == "",
            history_ok=raw["historyError"] == "",
            recording=Recording(status=rec["status"], frames=rec["frames"]),
        )


def check_episode(raw):
    if type(raw["episode"]) is not int or raw["episode"] != 1:
        raise Blocked("episode_changed")


def images(data: dict) -> dict[str, bytes]:
    """Re-encode decoded pixels, dropping metadata, trailers and unexpected channels."""
    try:
        if set(data) != set(CAMERAS):
            raise ValueError()
        result = {}
        for key in CAMERAS:
            blob = data[key]
            if len(blob) > 1_400_000:
                raise ValueError()
            if isinstance(blob, str):
                blob = base64.b64decode(blob, validate=True)
            if len(blob) > 1_000_000 or not blob.endswith(b"\xff\xd9"):
                raise ValueError()
            with Image.open(io.BytesIO(blob), formats=["JPEG"]) as pic:
                if pic.mode != "RGB" or pic.size != (640, 360):
                    raise ValueError()
                clean = Image.frombytes("RGB", pic.size, pic.tobytes())
                out = io.BytesIO()
                clean.save(out, format="JPEG", quality=94)
                result[key] = out.getvalue()
        if len(set(result.values())) != 3:
            raise ValueError()
        return result
    except Exception:
        raise Blocked("camera_unavailable") from None


def historical_label(value):
    # Publish categories only. Never serve arbitrary action labels, notes or text.
    if value in ("Neutral pose", "Balance"):
        return value
    if re.fullmatch(r"(Close|Open) (left|right) gripper", value):
        return value
    if re.match(r"^(Left|Right) arm ", value):
        return "move_arm"
    if re.match(r"^(Left|Right) (shoulder|elbow|wrist) ", value):
        return "jog_arm"
    if re.match(r"^Turn (left|right) ", value):
        return "turn"
    if re.match(r"^(Back|Forward|Left|Right) [0-9]", value):
        return "walk"
    return "movement"


def history_row(raw):
    check_episode(raw)
    if type(raw["id"]) is not int or raw["id"] < 1:
        raise Blocked("history_unavailable")
    changes = (*JOINTS, "left_gripper", "right_gripper", "position", "heading")
    return dict(
        action=historical_label(raw["action"]),
        changed=[j for j in changes if j in raw["changed"]],
        **Sensors.read(raw, historical=True).model_dump(),
    )
