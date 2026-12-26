"""Public Dex3 action definitions. No simulator or environment dependencies."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

CONDITIONS = ("absolute", "discrete", "illustrated", "editable", "synergy")
JOINTS = ("thumb_0", "thumb_1", "thumb_2", "index_0", "index_1", "middle_0", "middle_1")
# Degrees rounded inward from the fixed model limits, in anatomical order.
RIGHT = ((-60, 60), (-60, 41), (-120, 0), (-10, 105), (0, 120), (-10, 105), (0, 120))
LIMITS = {"right": RIGHT, "left": tuple((-hi, -lo) for lo, hi in RIGHT)}
POSES = {
    "open": [0, 0, 0, 0, 0, 0, 0],
    "partial": [0, -16.5, -31.5, 5, 43.5, 5, 43.5],
    "wrap": [0, -33, -63, 10, 87, 10, 87],
}
Pose = Literal["open", "partial", "wrap"]
Unit = Annotated[float, Field(ge=0, le=1)]
Delta = Annotated[float, Field(ge=-20, le=20)]


def reference(side, pose):
    sign = 1 if side == "right" else -1
    return [sign * a for a in POSES[pose]]


class Target(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    observation_id: Annotated[str, Field(pattern="^[a-f0-9]{32}$")]
    side: Literal["left", "right"]

    @model_validator(mode="after")
    def in_range(self):
        for angle, (lo, hi) in zip(self.angles(), LIMITS[self.side], strict=True):
            if not lo <= angle <= hi:
                raise ValueError("Angle outside limit")
        return self

    def job(self):
        return dict(
            type="hand", side=self.side, degrees=dict(zip(JOINTS, self.angles(), strict=True))
        )


class Absolute(Target):
    degrees: list[float] = Field(min_length=7, max_length=7)

    def angles(self):
        return self.degrees


class Discrete(Target):
    pose: Pose

    def angles(self):
        return reference(self.side, self.pose)


class Editable(Discrete):
    offsets_deg: dict[Literal[*JOINTS], Delta] = Field(default_factory=dict)

    def angles(self):
        return [
            x + self.offsets_deg.get(j, 0) for j, x in zip(JOINTS, super().angles(), strict=True)
        ]


class Synergy(Target):
    thumb: Unit
    finger_base: Unit
    fingertip: Unit

    def angles(self):
        factors = [self.thumb] * 3 + [self.finger_base, self.fingertip] * 2
        return [a * b for a, b in zip(reference(self.side, "wrap"), factors, strict=True)]


SCHEMAS = dict(
    absolute=Absolute, discrete=Discrete, illustrated=Absolute, editable=Editable, synergy=Synergy
)
