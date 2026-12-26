"""Operator console and render boundary for the v0.2 plant."""

import base64
import json
import queue
import subprocess
import threading
import time
from contextlib import suppress
from pathlib import Path

import arm_feedback
import cv2
import imageio_ffmpeg
import mujoco as mj
import numpy as np
import system0 as wire
from g1_demo.mac.support import visual_option
from plant import Plant, objective
from skydive.episode import VIDEO_PERIOD, Episode, Movie, movie_path
from skydive.fixtures import BENCHMARKS
from skydive.render import robot_geometry
from skydive.server import Deck, Stopped
from world import streams

from unitree_g1_mcp import grasp
from unitree_g1_mcp.tasks import TASKS

# Register in this process before Episode selects a scene. Unknown keys fall back to bottle.
BENCHMARKS["navigation"] = ("Bottle navigation", TASKS["navigation"])
BENCHMARKS["grasp"] = ("Dex3 grasp", grasp.TASK)
CAMERAS = {"head": "ego", "left_wrist": "left_wrist_rgb", "right_wrist": "right_wrist_rgb"}


HEAD_CAMERA = {"head": "ego"}


class Observer:
    """Reconstruct the spectator mesh from the same measured joints. No contact gauges."""

    def __init__(self, b):
        self.b = b
        self.model = m = b.model
        self.viewer = mj.MjData(m)
        self.visuals = np.flatnonzero(
            (m.body_rootid[m.geom_bodyid] == m.body("pelvis").id)
            & (m.geom_group == 1)
            & (m.geom_type == mj.mjtGeom.mjGEOM_MESH)
        )

    def snapshot(self):
        b, d, m = self.b, self.viewer, self.model
        state = b.snapshot()
        root = m.joint("pelvis").qposadr[0]
        height = float(b.estimate[3])
        d.qpos[root : root + 7] = [0, 0, height, *b.estimate[4:]]
        d.qpos[b.sensors.addr] = b.reading[:29]
        d.qpos[b.sensors.hand_q] = b.reading[64:78] if b.sensors.dex3 else b.reading[64:66, None]
        mj.mj_kinematics(m, d)
        for geom in self.visuals:
            mj.mj_local2Global(
                d,
                d.geom_xpos[geom],
                d.geom_xmat[geom],
                m.geom_pos[geom],
                m.geom_quat[geom],
                int(m.geom_bodyid[geom]),
                int(m.geom_sameframe[geom]),
            )
        pose = np.hstack([d.geom_xpos[self.visuals], d.geom_xmat[self.visuals]])
        return dict(
            **state,
            pose=pose.round(6).tolist(),
            pelvis=[0, 0, height],
            trim=dict.fromkeys(state["angles"], 0),
        )

    def hold(self):
        self.b.stopping = True


def expose(rgb, rng):
    # This is an optical sensor model, applied before any live, stored or video output.
    if rgb.shape != (360, 640, 3) or rgb.dtype != np.uint8:
        raise ValueError("Expected a 640 by 360 RGB8 camera frame")
    rgb = cv2.GaussianBlur(rgb, (3, 3), 0.65)
    noise = rng.normal(0, 2.2, rgb.shape).astype(np.int16)
    return np.clip(rgb.astype(np.int16) + noise, 0, 255).astype(np.uint8)


class GripMovie(Movie):
    """Keep the RGB timeline continuous through a potential grasp and release."""

    record_until = -1.0

    def moving(self, sample, executing, final):
        now = sample["time"]
        # Fully open reads about 95 mm. Allow for encoder noise. A closing
        # jaw keeps the camera running even if the object slips out entirely.
        if min(sample["gaps"].values()) < 90:
            self.record_until = now + 2.0
        if now > self.record_until:
            return super().moving(sample, executing, final)
        if self.last is not None and now - self.last["time"] < VIDEO_PERIOD - 1e-6:
            return False
        self.last = sample
        return True


class HeadMovie(Movie):
    """Record idle balance, model waits and grasps at the usual video cadence."""

    def moving(self, sample, executing, final):
        if self.last and sample["time"] - self.last["time"] < VIDEO_PERIOD - 1e-6:
            return False
        self.last = sample
        return True

    def append(self, rgb, stamp):
        # The legacy Movie composites three streams. Encode the head at native resolution.
        if set(rgb) != {"head"}:
            raise ValueError("Head RGB only")
        if self.writer is None:
            self.path = movie_path(self.base / "recordings", self.task, self.start)
            self.writer = subprocess.Popen(
                [
                    imageio_ffmpeg.get_ffmpeg_exe(),
                    "-loglevel",
                    "error",
                    "-y",
                    "-f",
                    "rawvideo",
                    "-pix_fmt",
                    "rgb24",
                    "-s",
                    "640x360",
                    "-r",
                    str(1 / VIDEO_PERIOD),
                    "-i",
                    "-",
                    "-an",
                    "-c:v",
                    "libx264",
                    "-preset",
                    "veryfast",
                    "-crf",
                    "18",
                    "-pix_fmt",
                    "yuv420p",
                    "-movflags",
                    "+faststart",
                    str(self.path),
                ],
                stdin=subprocess.PIPE,
                start_new_session=True,
            )
        self.writer.stdin.write(rgb["head"].tobytes())
        self.frames += 1


class SensorDeck(Deck):
    """Reuse event handling, pacing and episode storage, never the legacy robot controller."""

    timeline = None  # Optional operator log, separate from the camera and control channels.
    hands = "dex1"
    dex3_movie = Movie
    whole_body = False
    camera_delay = 0.065
    noise_scale = 1.0

    def prepare(self, robot):
        """Optional setup before publishing the first sensor frame."""

    def __init__(self, storage, seed=None):
        self.memory = Episode(storage)
        seed, (layout, sensors, self.optics) = streams(seed)
        metadata = {"version": "0.2.0", "seed": seed, "scene": self.memory.benchmark}
        if self.hands == "dex3":
            if getattr(self, "condition", None):
                metadata.update(hands="dex3", mode="study", condition=self.condition)
            else:
                metadata.update(hands="dex3", mode="unscored")
                self.memory.task = "Dex3 joint check"
        task = self.memory.benchmark
        self.camera_map = HEAD_CAMERA if self.whole_body else CAMERAS
        if self.whole_body:
            metadata.update(
                cameras=list(self.camera_map),
                whole_body=True,
                noise_scale=self.noise_scale,
                camera_delay_s=self.camera_delay,
            )
            task = {"bottle": "standing", "grasp": "standing_grasp"}[task]
        (storage / "private.json").write_text(json.dumps(metadata))
        robot = Plant(task, layout, sensors, self.hands, noise_scale=self.noise_scale)
        try:
            self.prepare(robot)
        except BaseException:
            robot.worker.close()
            raise
        self.sim = Observer(robot)
        self.feedback_fk = None
        self.arm_feedback = (None, None)
        # Use the fixed calibration staged for the worker, never the scene model.
        with suppress(Exception):
            self.feedback_fk = wire.Kinematics(Path(self.sim.b.worker.tmp.name) / "kinematics.xml")
        self.geometry = robot_geometry(self.sim)
        self.shutdown = threading.Event()
        self.interrupt = threading.Event()
        self.lock = threading.Lock()
        self.jobs = queue.Queue(maxsize=1)
        self.busy = self.paused = False
        self.action = self.active = self.last_command = None
        self.fault = self.camera_error = ""
        self.episode = 1
        self.sequence = 0
        self.frame = self.rgb = None
        self.viewer = self.deadline = time.monotonic()
        self.result = dict(status="ready", message="Ready", output=[])
        self.sim.b.on_step = self.tick
        self.publish()
        # One automatic recording per episode, finalized by Episode on Done or shutdown.
        movie = self.dex3_movie if self.hands == "dex3" else GripMovie
        self.memory.movie = (HeadMovie if self.whole_body else movie)(storage, self.memory.task)

    def publish(self, final=False):
        state = self.sim.snapshot()
        frame = (self.episode, state["time"], self.sim.b.data.qpos.copy(), time.monotonic())
        with self.lock:
            self.state, self.frame = state, frame
            if not self.camera_error and not self.shutdown.is_set():
                if self.hands == "dex3":
                    # Skydive's archive computes joint changes from angles and
                    # assumes every entry in hands is a pair of sliding jaws.
                    angles = dict(state["angles"])
                    for side, hand in state["hands"].items():
                        for name, angle in hand["angles_deg"].items():
                            angles[f"{side}_hand_{name}"] = angle
                    state = dict(state, angles=angles, hands={})
                self.memory.sample(frame, state, self.action, final)

    def public_state(self, generation):
        # Only the observer endpoint can access a mesh or the private verdict.
        s = self.read()
        rec = s["recording"]
        sequence, displacement = self.arm_feedback
        return dict(
            {
                k: s[k]
                for k in (
                    "episode",
                    "sequence",
                    "busy",
                    "paused",
                    "active",
                    "lastCommand",
                    "fallen",
                    "time",
                    "angles",
                    "odometry",
                    "hands",
                    "benchmark",
                )
            },
            fault="fault" if s["fault"] else "",
            cameraError="fault" if s["cameraError"] else "",
            historyError="fault" if s["historyError"] else "",
            result={
                "status": s["result"]["status"],
                "estimatedDisplacementCm": displacement if sequence == s["sequence"] else None,
                "headingErrorDeg": s.get("headingErrorDeg"),
            },
            stopGeneration=generation,
            completion={"declaredDone": True} if s["completion"] else None,
            recording={"status": rec["status"], "frames": rec["frames"]},
        )

    def execute(self, job, output):
        if job["type"] == "done":
            verdict = self.sim.b.evaluator.result(self.sim.b.data)
            with self.lock:
                self.memory.complete(self.sim.snapshot(), verdict)
                self.paused = True
            return "Episode ended"
        b = self.sim.b
        if self.timeline is not None:
            interval = dict(sequence=self.sequence, start=self.frame[1])
            self.timeline["moves"].append(interval)
        if job["type"] == "arm":
            # Plant.step replaces both arrays each tick. Keep the last pre-command sample.
            before = (b.reading, b.estimate)
        try:
            return b.execute(job)
        except Stopped:
            self.sim.hold()
            raise
        finally:
            if self.timeline is not None:
                interval["end"] = self.frame[1]
            if job["type"] == "arm":
                after = (b.reading, b.estimate)
                cm = arm_feedback.displacement_cm(self.feedback_fk, objective(job), before, after)
                self.arm_feedback = (self.sequence, cm)

    def cameras(self):
        try:
            with mj.Renderer(self.sim.model, height=360, width=640) as renderer:
                renderer.disable_depth_rendering()
                renderer.disable_segmentation_rendering()
                self.render_loop(renderer)
        except Exception:
            with self.lock:
                self.camera_error = "Camera unavailable"
                movie = self.memory.movie
            if movie and movie.status in ("recording", "saving"):
                movie.finish("Camera unavailable")
            raise

    def render_loop(self, renderer):
        options = visual_option()
        m = self.sim.model
        copy = mj.MjData(m)
        pending = self.memory.pending
        last = None
        next_live = 0.0
        while True:
            try:
                item = pending.get(timeout=0.012)
            except queue.Empty:
                if self.shutdown.is_set():
                    with self.lock:
                        self.memory.record(False, None)
                    if pending.empty():
                        break
                    continue
                item = None
            if isinstance(item, Movie):
                item.finish()
                continue
            now = time.monotonic()
            frame = item.frame if item else self.frame
            if not item and (
                frame is last
                or now < next_live
                or (not self.whole_body and self.rgb and now - self.viewer > 2)
            ):
                continue
            last = frame
            episode, stamp, qpos, captured = frame
            copy.qpos[:] = qpos
            mj.mj_forward(m, copy)
            views = {}
            for key, camera in self.camera_map.items():
                renderer.update_scene(copy, camera=camera, scene_option=options)
                views[key] = expose(renderer.render(), self.optics)
            if item and item.movie:
                try:
                    item.movie.append(views, stamp)
                    if self.timeline is not None:
                        self.timeline["frames"].append(stamp)
                except Exception:
                    item.movie.finish("Video encoder failed")
            live = self.whole_body or not self.rgb or now - self.viewer <= 2
            if not live and not (item and item.entry):
                continue
            images = {}
            for key, rgb in views.items():
                ok, data = cv2.imencode(".jpg", rgb[:, :, ::-1], [cv2.IMWRITE_JPEG_QUALITY, 87])
                if not ok:
                    raise RuntimeError("JPEG encoding failed")
                images[key] = data.tobytes()
            # Minimum exposure-to-delivery delay. All views share a timestamp.
            self.shutdown.wait(max(0.0, captured + self.camera_delay - time.monotonic()))
            if item and item.entry:
                try:
                    item.history.save(item.entry, images)
                except OSError:
                    item.history.error = "History unavailable"
            if live:
                encoded = {k: base64.b64encode(v).decode("ascii") for k, v in images.items()}
                self.rgb = json.dumps(dict(episode=episode, time=stamp, images=encoded)).encode()
                self.camera_delivered(stamp, captured, images)
                next_live = now + 0.095

    def camera_delivered(self, stamp, captured, images):
        """Optional operator instrumentation after the normal RGB path."""
