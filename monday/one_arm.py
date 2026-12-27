"""Reduced MuJoCo models for isolated rehearsals. No physical transport or SDK."""

from dataclasses import dataclass
from xml.etree import ElementTree as ET

from task_guard import ARM, HAND
from vision import check


@dataclass(frozen=True)
class Rehearsal:
    """Name the available side, and what is missing on the opposite side."""

    side: str
    missing: str

    def __post_init__(self):
        check(
            self.side in ("left", "right") and self.missing in ("arm", "hand"),
            "Choose the available arm and the missing part on the opposite side",
        )

    def record(self):
        return dict(side=self.side, missing=self.missing)

    @property
    def other(self):
        return "left" if self.side == "right" else "right"

    @property
    def sign(self):
        return 1 if self.side == "left" else -1

    @property
    def removed(self):
        lost = HAND if self.missing == "hand" else ARM + HAND
        return {name.replace("left_", self.other + "_") for name in lost}

    @property
    def label(self):
        return f"{self.side} active, {self.other} {self.missing} absent"

    def trim(self, root, path):
        """Remove the actual links, motors and sensors in both physics and robot-only IK."""
        other = self.other
        if self.missing == "arm":
            torso = root.find(".//body[@name='torso_link']")
            torso.remove(torso.find(f"body[@name='{other}_shoulder_pitch_link']"))
        else:
            # Vendor bundles the palm inertia into the wrist. Use its 29-DOF
            # wrist as a proxy without the rubber attachment, never as lab data.
            query = f".//body[@name='{other}_wrist_yaw_link']"
            wrist = root.find(query)
            reference = ET.parse(path.with_name("g1_29dof_old.xml")).find(query)
            wrist.remove(wrist.find("inertial"))
            wrist.insert(0, reference.find("inertial"))
            for child in list(wrist):
                if child.tag == "body" or child.get("mesh") == f"{other}_hand_palm_link":
                    wrist.remove(child)
        for parent in (root.find("actuator"), root.find("sensor")):
            for child in list(parent):
                if child.get("joint") in self.removed:
                    parent.remove(child)
        check(len(root.find("actuator")) == 43 - len(self.removed), "Wrong reduced asset")
        root.find("compiler").set("meshdir", str(path.resolve().parent / "meshes"))


def rehearsal(driver):
    spec = getattr(driver, "rehearsal", None)
    if spec is not None:
        check(driver.mode == "sim" and type(spec) is Rehearsal, "Reduced layout is simulation only")
    return spec


def joints(driver):
    spec = rehearsal(driver)
    if spec is None or spec.side == "left":
        return ARM, HAND, 1
    names = tuple(n.replace("left_", "right_") for n in ARM + HAND)
    return names[:7], names[7:], -1
