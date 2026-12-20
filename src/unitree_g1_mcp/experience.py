"""Read one operator-selected excerpt. No file names, saved handles or notes on the wire."""

import hashlib
import io
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Literal

from PIL import Image
from pydantic import Field, field_validator, model_validator

from .contracts import CAMERAS, JOINTS, TOOLS
from .observations import Blocked, Odometry, Reading, Sensors
from .tasks import TASKS

GUIDANCE = (
    "You have access to selected experiences from previous attempts. Review the relevant "
    "commands, measurements and camera observations. Consider what worked, what went wrong "
    "and how you could improve your approach. Historical observations describe a previous "
    "episode. Always verify the current environment before acting."
)
Digest = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]


class Action(Reading):
    move: int = Field(ge=1)
    kind: Literal["move_arm", "jog_arm", "walk", "turn", "grip", "neutral_pose"]
    requested: dict
    execution: Literal["completed", "failed", "stopped"]
    requested_distance_cm: float | None = None
    estimated_displacement_cm: float | None = None
    measured_gap_mm: float | None = Field(default=None, ge=0, le=110)
    estimated_change: Odometry | None = None

    @model_validator(mode="after")
    def check_command(self):
        # Reuse the live argument schema. An old observation ID is never part of a clip.
        args = TOOLS[self.kind][0].model_validate({**self.requested, "observation_id": "0" * 32})
        if self.requested != args.model_dump(exclude={"observation_id"}):
            raise ValueError("Invalid command")
        extras = {
            "move_arm": {"requested_distance_cm", "estimated_displacement_cm"},
            "grip": {"measured_gap_mm"},
            "walk": {"estimated_change"},
            "turn": {"estimated_change"},
        }
        if self.model_fields_set - {"move", "kind", "requested", "execution"} != extras.get(
            self.kind, set()
        ):
            raise ValueError("Unexpected receipt fields")
        if self.kind == "move_arm" and self.requested_distance_cm != args.distance_cm:
            raise ValueError("Mismatched request")
        return self


class Frame(Sensors):
    image_time_s: float = Field(ge=0)
    skew_s: float = Field(ge=0, le=0.5)
    images: dict[Literal[*CAMERAS], Digest]
    action: Action | None = None

    @model_validator(mode="after")
    def check_channels(self):
        if set(self.angles_deg) != set(JOINTS) or set(self.images) != set(CAMERAS):
            raise ValueError("Invalid sensor channels")
        if abs(self.state_time_s - self.image_time_s - self.skew_s) > 0.00011:
            raise ValueError("Mismatched image and sensor times")
        return self


class Clip(Reading):
    version: Literal[1]
    scene: Literal[*TASKS]
    frames: list[Frame] = Field(min_length=2)

    @field_validator("frames")
    @classmethod
    def check_order(cls, frames):
        moves = [f.action.move for f in frames if f.action]
        if frames[0].action or not frames[-1].action or frames[0].image_time_s != 0:
            raise ValueError("Expected opening observation and final movement response")
        if any(b != a + 1 for a, b in zip(moves, moves[1:], strict=False)):
            raise ValueError("Missing or repeated movement")
        if any(b.image_time_s <= a.image_time_s for a, b in zip(frames, frames[1:], strict=False)):
            raise ValueError("Out of order observations")
        return frames


def directory(root: Path, name: str):
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}", name):
        raise ValueError("Invalid experience name")
    path = root / name
    if root.is_symlink() or path.is_symlink():
        raise ValueError("Unexpected link")
    return path


def read_photos(folder: Path, frame: Frame):
    views = {}
    for camera in CAMERAS:
        digest = frame.images[camera]
        file = folder / (digest + ".jpg")
        if file.is_symlink() or file.stat().st_size > 1_000_000:
            raise ValueError("Invalid image file")
        raw = file.read_bytes()
        if hashlib.sha256(raw).hexdigest() != digest or not raw.endswith(b"\xff\xd9"):
            raise ValueError("Image integrity check failed")
        # Keep the exact JPEG already sanitized by the live bridge.
        with Image.open(io.BytesIO(raw), formats=["JPEG"]) as pic:
            if (
                pic.mode != "RGB"
                or pic.size != (640, 360)
                or any(k != "APP0" for k, _ in pic.applist)
            ):
                raise ValueError("Expected a public RGB frame without metadata")
            pic.load()
        views[camera] = raw
    if len(set(views.values())) != len(CAMERAS):
        raise ValueError("Duplicate camera")
    return views


@dataclass(frozen=True)
class Experience:
    clip: Clip
    photos: list[dict[str, bytes]]

    @classmethod
    def load(cls, root: Path, name: str):
        folder = directory(root, name)
        manifest = folder / "experience.json"
        if manifest.is_symlink():
            raise ValueError("Unexpected link")
        clip = Clip.model_validate_json(manifest.read_bytes())
        return cls(clip, [read_photos(folder, frame) for frame in clip.frames])

    def summary(self):
        return dict(
            guidance=GUIDANCE,
            observations=len(self.clip.frames),
            instructions="Call inspect_experience for each index from 1 through observations in order. Times are seconds from the first historical view.",
            moves=[
                dict(before=i - 1, after=i, **f.action.model_dump(exclude_unset=True))
                for i, f in enumerate(self.clip.frames, 1)
                if f.action
            ],
        )

    def inspect(self, index):
        if not 1 <= index <= len(self.clip.frames):
            raise Blocked("unknown_handle")
        frame = self.clip.frames[index - 1]
        values = frame.model_dump(exclude={"images"}, exclude_unset=True)
        return dict(source="experience", index=index, **values), self.photos[index - 1]
