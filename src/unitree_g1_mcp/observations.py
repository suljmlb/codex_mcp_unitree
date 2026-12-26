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
from .hand import JOINTS as FINGERS
from .tasks import TASKS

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


class Dex3Sensors(Reading):
    state_time_s: float = Field(ge=0)
    angles_deg: dict[str, float]
    fingers_deg: dict[str, dict[str, float]]
    odometry: Odometry

    @classmethod
    def read(cls, raw, *, historical=False):
        angles = raw["angles"]
        names = {f"{s}_hand_{j}" for s in SIDES for j in FINGERS}
        if set(angles) != (set(JOINTS) | (names if historical else set())):
            raise Blocked("sensor_unavailable")
        odo = raw["odometry"]
        hands = {
            s: {
                j: angles[f"{s}_hand_{j}"] if historical else raw["hands"][s]["angles_deg"][j]
                for j in FINGERS
            }
            for s in SIDES
        }
        return cls(
            state_time_s=raw["time"],
            angles_deg={j: angles[j] for j in JOINTS},
            fingers_deg=hands,
            odometry=Odometry(x_m=odo["x"], y_m=odo["y"], heading_deg=odo["heading"]),
        )

    def changed(self, other):
        return (
            any(abs(self.angles_deg[j] - other.angles_deg[j]) > 5 for j in JOINTS)
            or any(
                abs(self.fingers_deg[s][j] - other.fingers_deg[s][j]) > 5
                for s in SIDES
                for j in FINGERS
            )
            or math.hypot(
                self.odometry.x_m - other.odometry.x_m, self.odometry.y_m - other.odometry.y_m
            )
            > 0.03
            or abs(math.remainder(self.odometry.heading_deg - other.odometry.heading_deg, 360)) > 4
        )


class Recording(Reading):
    status: Literal["idle", "recording", "saving", "saved", "error", "empty"]
    frames: int = Field(ge=0)


class State(Reading):
    sequence: int = Field(ge=0)
    remaining_motions: int | None = Field(default=None, ge=0)
    generation: int = Field(ge=0)
    scene: Literal[*TASKS, "grasp"]
    sensors: Sensors | Dex3Sensors
    busy: bool
    ended: bool
    last: str | None
    active: str | None
    result: Literal["ready", "running", "ok", "stopped", "error"]
    estimated_displacement_cm: float | None = None
    heading_error_deg: float | None = Field(default=None, ge=-180, le=180)
    camera_ok: bool
    history_ok: bool
    recording: Recording

    @classmethod
    def read(cls, raw, *, dex3=False):
        check_episode(raw)
        if raw["fault"] != "" or raw["fallen"] is not False:
            raise Blocked("controller_unavailable")
        if raw["benchmark"] not in TASKS and not (dex3 and raw["benchmark"] == "grasp"):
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
        heading_error = raw["result"].get("headingErrorDeg")
        if type(heading_error) not in (int, float) or not -180 <= heading_error <= 180:
            heading_error = None
        return cls(
            sequence=raw["sequence"],
            remaining_motions=raw.get("remainingMotions"),
            generation=raw["stopGeneration"],
            scene=raw["benchmark"],
            sensors=(Dex3Sensors if dex3 else Sensors).read(raw),
            busy=raw["busy"],
            ended=ended,
            last=raw["lastCommand"],
            active=raw["active"],
            result=raw["result"]["status"],
            estimated_displacement_cm=cm,
            heading_error_deg=heading_error,
            camera_ok=raw["cameraError"] == "",
            history_ok=raw["historyError"] == "",
            recording=Recording(status=rec["status"], frames=rec["frames"]),
        )


def check_episode(raw):
    if type(raw["episode"]) is not int or raw["episode"] != 1:
        raise Blocked("episode_changed")


def images(data: dict, cameras=CAMERAS) -> dict[str, bytes]:
    """Re-encode decoded pixels, dropping metadata, trailers and unexpected channels."""
    try:
        if set(data) != set(cameras):
            raise ValueError()
        result = {}
        for key in cameras:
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
        if len(set(result.values())) != len(cameras):
            raise ValueError()
        return result
    except Exception:
        raise Blocked("camera_unavailable") from None


def historical_label(value):
    # Publish categories only. Never serve arbitrary action labels, notes or text.
    if value in ("Neutral pose", "Balance", "set_hand"):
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


def history_row(raw, *, dex3=False):
    check_episode(raw)
    if type(raw["id"]) is not int or raw["id"] < 1:
        raise Blocked("history_unavailable")
    changes = (*JOINTS, "left_gripper", "right_gripper", "position", "heading")
    if dex3:
        changes = (
            *JOINTS,
            *(f"{s}_hand_{j}" for s in SIDES for j in FINGERS),
            "position",
            "heading",
        )
    return dict(
        action=historical_label(raw["action"]),
        changed=[j for j in changes if j in raw["changed"]],
        **(Dex3Sensors if dex3 else Sensors).read(raw, historical=True).model_dump(),
    )
