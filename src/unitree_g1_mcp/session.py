"""Episode state machine. One non-queueing writer, with an independent interrupt path."""

import asyncio
import io
import math
import secrets
import time
from dataclasses import dataclass

import anyio
from PIL import Image, ImageChops, ImageStat

from . import dex3_study, grasp
from .audit import Audit
from .backend import Backend
from .contracts import (
    ALL_READS,
    CAMERAS,
    GUIDE,
    HEAD_ONLY,
    SHARED_GUIDE,
    TOOLS,
    WITH_EXPERIENCE,
    job,
)
from .experience import Experience
from .observations import TASK_GUIDELINES, TASKS, Blocked, State, check_episode, history_row, images

TOKEN_LIFETIME = 30
MAX_SKEW = 0.5
FRAME_TIMEOUT = 4
ACTION_TIMEOUT = 25
SAVE_TIMEOUT = 12


def token():
    return secrets.token_hex(16)


@dataclass
class LiveFrame:
    id: str
    state: State
    stamp: float
    delivered: float
    views: dict[str, bytes]


def scene_changed(previous, current):
    # Generic gross visual change guard, with no object recognition or task logic.
    def thumbnail(blob):
        with Image.open(io.BytesIO(blob)) as im:
            return im.convert("L").resize((64, 36))

    if not previous or previous.keys() != current.keys():
        return True
    for name in previous:
        delta = ImageChops.difference(thumbnail(previous[name]), thumbnail(current[name]))
        if ImageStat.Stat(delta).mean[0] > 12:
            return True
    return False


class Session:
    def __init__(
        self,
        backend: Backend,
        audit: Audit,
        *,
        sensors_only=False,
        experience: Experience | None = None,
        action_notes=False,
        condition=None,
        grasp_only=False,
        whole_body=False,
    ):
        self.experience = experience
        self.action_notes = action_notes
        registry = WITH_EXPERIENCE if experience else TOOLS
        self.condition = condition
        self.grasp_only = grasp_only
        self.whole_body = whole_body
        self.cameras = HEAD_ONLY if whole_body else CAMERAS
        self.frozen_fixture = grasp_only and not whole_body
        if (grasp_only or whole_body) and not condition:
            raise ValueError("A hand interface is required")
        if condition is not None:
            if experience or action_notes:
                raise ValueError("Unsupported Dex3 configuration")
            registry = dex3_study.registry(condition, grasp_only=grasp_only, whole_body=whole_body)
        self.registry = registry
        self.tools = [name for name in registry if not sensors_only or name in ALL_READS]
        self.backend = backend
        self.audit = audit
        self.episode = token()
        self.writer = asyncio.Lock()
        self.live = None
        self.receipt = None
        self.uncertain = False
        self.ended = False
        self.scene = None
        self.last_time = -1
        self.interrupts = 0
        self.rows = {}
        self.handles = {}

    async def state(self) -> State:
        s = await self.backend.state()
        if self.condition and s.scene != ("grasp" if self.grasp_only else "bottle"):
            raise Blocked("unsupported_episode")
        if self.experience and self.experience.clip.scene != s.scene:
            raise Blocked("unsupported_episode")
        if self.scene is None:
            self.scene = s.scene
        if self.scene != s.scene or s.sensors.state_time_s < self.last_time:
            self.uncertain = True
            raise Blocked("episode_changed")
        self.last_time = s.sensors.state_time_s
        if s.ended:
            self.ended = True
        return s

    @staticmethod
    def ready(s):
        if s.ended:
            raise Blocked("episode_ended")
        if s.busy or s.active is not None or s.result == "running":
            raise Blocked("busy")
        if not s.camera_ok:
            raise Blocked("camera_unavailable")

    async def capture(self, start, *, after=-1):
        self.ready(start)
        if self.frozen_fixture:
            # Waiting for the agent never advances this single-command fixture.
            # Revalidate the same frame, generation, readings and wall-clock TTL.
            after = -1
        # Fixed lower bound. A moving target here can starve the renderer.
        minimum = start.sensors.state_time_s
        try:
            async with asyncio.timeout(FRAME_TIMEOUT):
                while True:
                    data = await self.backend.cameras()
                    if data:
                        check_episode(data)
                        stamp = data["time"]
                        if type(stamp) not in (int, float) or not math.isfinite(stamp):
                            raise ValueError()
                        if stamp >= minimum and stamp > after:
                            views = images(data["images"], self.cameras)
                            end = await self.state()
                            self.ready(end)
                            if (end.sequence, end.generation) != (start.sequence, start.generation):
                                raise Blocked("stale_observation")
                            skew = end.sensors.state_time_s - stamp
                            if 0 <= skew <= MAX_SKEW:
                                return LiveFrame(token(), end, stamp, time.monotonic(), views)
                    await asyncio.sleep(0.05)
        except (TimeoutError, ValueError, TypeError, KeyError):
            raise Blocked("camera_unavailable") from None

    async def observe(self, start=None):
        previous, self.live = self.live, None
        frame = await self.capture(
            start or await self.state(), after=previous.stamp if previous else -1
        )
        self.live = frame
        s = frame.state
        return dict(
            source="live",
            observation_id=frame.id,
            image_time_s=frame.stamp,
            skew_s=round(s.sensors.state_time_s - frame.stamp, 4),
            **(
                {"remaining_motions": s.remaining_motions}
                if s.remaining_motions is not None
                else {}
            ),
            **s.sensors.model_dump(),
            busy=False,
            ended=False,
            recording=s.recording.model_dump(),
            action=self.receipt,
        ), frame.views

    async def terminal(self, n, expected=None):
        async with asyncio.timeout(ACTION_TIMEOUT):
            while True:
                state = await self.state()
                if state.sequence != n:
                    raise Blocked("outcome_unknown")
                if not state.busy:
                    if (
                        state.active is not None
                        or (expected and state.last != expected)
                        or state.result not in {"ok", "stopped", "error"}
                    ):
                        raise Blocked("outcome_unknown")
                    return state
                if expected and state.active != expected:
                    raise Blocked("outcome_unknown")
                await asyncio.sleep(0.06)

    async def stop(self):
        self.interrupts += 1
        self.live = None
        # Do not require a valid camera, audit, motion token or even working sensors.
        try:
            n, active = await self.backend.interrupt()
            async with asyncio.timeout(5):
                while True:
                    s = await self.backend.state()
                    if s.sequence != n:
                        raise ValueError()
                    if not s.busy:
                        return dict(
                            id=token(),
                            was_active=active,
                            settled=True,
                            interrupted=active and s.result == "stopped",
                        ), {}
                    await asyncio.sleep(0.05)
        except Exception:
            raise Blocked("stop_unconfirmed") from None

    async def finish(self, end):
        if not end.ended or end.result != "ok":
            self.uncertain = True
            raise Blocked("outcome_unknown")
        self.ended = True
        status = end.recording
        try:
            async with asyncio.timeout(SAVE_TIMEOUT):
                while status.status in {"recording", "saving"}:
                    await asyncio.sleep(0.1)
                    s = await self.state()
                    if s.sequence != end.sequence or not s.ended:
                        raise ValueError()
                    status = s.recording
        except Exception:
            return dict(ended=True, action=self.receipt, recording={"status": "unconfirmed"}), {}
        return dict(ended=True, action=self.receipt, recording=status.model_dump()), {}

    async def act(self, name, args, request_id):
        if self.ended:
            raise Blocked("episode_ended")
        if self.uncertain:
            raise Blocked("operator_required")
        old = self.live
        if not old or old.id != args.observation_id:
            raise Blocked("stale_observation")
        self.live = None
        epoch = self.interrupts
        if time.monotonic() - old.delivered > TOKEN_LIFETIME:
            raise Blocked("stale_observation")
        state = await self.state()
        if name != "done" and state.remaining_motions == 0:
            raise Blocked("motion_limit_reached")
        if (state.sequence, state.generation) != (old.state.sequence, old.state.generation):
            raise Blocked("stale_observation")
        fresh = await self.capture(state, after=old.stamp)
        before = fresh.state
        if (
            (
                self.frozen_fixture
                and (fresh.stamp != old.stamp or before.sensors != old.state.sensors)
            )
            or self.interrupts != epoch
            or time.monotonic() - old.delivered > TOKEN_LIFETIME
            or old.state.sensors.changed(before.sensors)
            or scene_changed(old.views, fresh.views)
        ):
            raise Blocked("stale_observation")
        if before.recording.status != "recording" and name != "done":
            raise Blocked("recording_unavailable")
        payload = args.job() if name == "set_hand" else job(name, args)
        receipt = dict(
            id=request_id,
            kind=name,
            execution="unknown",
            requested=args.model_dump(exclude={"observation_id"}),
        )
        if name == "move_arm":
            receipt.update(requested_distance_cm=args.distance_cm, estimated_displacement_cm=None)
        self.audit.write("dispatch", sequence=before.sequence + 1, receipt=receipt)
        self.receipt = receipt
        self.uncertain = True
        try:
            n = await self.backend.submit(payload, before)
            if n != before.sequence + 1:
                raise ValueError()
            end = await self.terminal(n, payload["type"])
        except (Exception, asyncio.CancelledError) as exc:
            # No retries. A lost POST response can still mean execution.
            if name != "done":
                with anyio.CancelScope(shield=True):
                    try:
                        await self.stop()
                    except Blocked:
                        pass
            if isinstance(exc, asyncio.CancelledError):
                raise
            raise Blocked("outcome_unknown") from None

        self.uncertain = False
        receipt["execution"] = {"ok": "completed", "error": "failed", "stopped": "stopped"}[
            end.result
        ]
        if name in ("walk", "turn"):
            a, b = before.sensors.odometry, end.sensors.odometry
            receipt["estimated_change"] = dict(
                x_m=round(b.x_m - a.x_m, 5),
                y_m=round(b.y_m - a.y_m, 5),
                heading_deg=round(math.remainder(b.heading_deg - a.heading_deg, 360), 3),
            )
            if name == "walk":
                # Express travel in the robot's initial frame for this command.
                h = math.radians(a.heading_deg)
                dx, dy = b.x_m - a.x_m, b.y_m - a.y_m
                receipt.update(
                    requested_distance_cm=args.distance_cm,
                    estimated_forward_distance_cm=round(
                        100 * (dx * math.cos(h) + dy * math.sin(h)), 3
                    ),
                    estimated_lateral_distance_cm=round(
                        100 * (dy * math.cos(h) - dx * math.sin(h)), 3
                    ),
                    estimated_heading_change_deg=receipt["estimated_change"]["heading_deg"],
                    accumulated_heading_error_deg=(
                        None if end.result == "stopped" else end.heading_error_deg
                    ),
                )
        if name == "set_hand":
            receipt["measured_deg"] = end.sensors.fingers_deg[args.side]
        if name == "grip":
            receipt["measured_gap_mm"] = getattr(end.sensors.gap_mm, args.side)
        if name == "move_arm":
            receipt["estimated_displacement_cm"] = end.estimated_displacement_cm
        self.audit.write("terminal", sequence=n, receipt=receipt)
        if name == "done" or (self.grasp_only and name == "set_hand" and end.ended):
            return await self.finish(end)
        if self.grasp_only:
            self.ended = True
            return dict(ended=True, action=self.receipt), {}
        return await self.observe(end)

    async def history(self, args):
        state = await self.state()
        if not state.history_ok:
            raise Blocked("history_unavailable")
        # Search only public fields. Never use the upstream private text index as an oracle.
        words = args.query.lower().replace("_", " ").split()
        found = []
        offset = 0
        while True:
            page = await self.backend.history(offset)
            check_episode(page)
            for raw in page["rows"]:
                row = history_row(raw, dex3=bool(self.condition))
                key = raw["id"]
                if key not in self.handles:
                    self.handles[key] = token()
                handle = self.handles[key]
                self.rows[handle] = (key, row)
                summary = {k: row[k] for k in ("state_time_s", "action", "changed", "odometry")}
                text = str(summary).lower().replace("_", " ")
                if all(word in text for word in words):
                    found.append(dict(handle=handle, **summary))
            offset += len(page["rows"])
            if offset >= page["count"]:
                break
            if not page["rows"] or offset > 10000:
                raise Blocked("history_unavailable")
        return dict(
            source="history", count=len(found), rows=found[args.offset : args.offset + 12]
        ), {}

    async def execute(self, name, args, request_id):
        if name == "stop":
            return await self.stop()
        if self.writer.locked():
            raise Blocked("busy")
        async with self.writer:
            if name == "get_task":
                state = await self.state()
                if self.condition:
                    hand, views = dex3_study.instructions(self.condition)
                    if self.grasp_only:
                        guide = grasp.BALANCING_GUIDE if self.whole_body else grasp.GUIDE
                        procedure = grasp.PROCEDURE
                    else:
                        guide = dex3_study.HEAD_GUIDE if self.whole_body else dex3_study.GUIDE
                        procedure = (
                            dex3_study.STANDING_PROCEDURE
                            if self.whole_body
                            else dex3_study.PROCEDURE
                        )
                    return dict(
                        task=grasp.TASK if self.grasp_only else TASKS[state.scene],
                        guide=guide,
                        guide_version=4 if self.whole_body else 3,
                        task_guidelines=procedure,
                        actions=self.tools,
                        ended=state.ended,
                        hand=hand,
                        source="hand_reference" if views else "task",
                    ), views
                return dict(
                    task=TASKS[state.scene],
                    task_guidelines=TASK_GUIDELINES[state.scene],
                    guide_version=2,
                    guide=SHARED_GUIDE if state.scene == "navigation" else GUIDE,
                    actions=self.tools,
                    ended=state.ended,
                    **({"experience": self.experience.summary()} if self.experience else {}),
                ), {}
            if name == "inspect_experience":
                if self.experience is None or self.scene is None:
                    raise Blocked("unknown_handle")
                return self.experience.inspect(args.index)
            if name == "observe":
                return await self.observe()
            if name == "view_camera":
                frame = self.live
                if not frame or frame.id != args.observation_id:
                    raise Blocked("stale_observation")
                state = await self.state()
                if (state.sequence, state.generation) != (
                    frame.state.sequence,
                    frame.state.generation,
                ):
                    raise Blocked("stale_observation")
                return dict(source="cached", observation_id=frame.id, image_time_s=frame.stamp), {
                    args.camera: frame.views[args.camera]
                }
            if name == "search_history":
                return await self.history(args)
            if name == "inspect_history":
                if args.handle not in self.rows:
                    raise Blocked("unknown_handle")
                if not (await self.state()).history_ok:
                    raise Blocked("history_unavailable")
                key, row = self.rows[args.handle]
                photos = images(await self.backend.photos(key), self.cameras)
                await self.state()
                return dict(
                    **row, handle=args.handle, source="history", image_time_s=row["state_time_s"]
                ), photos
            return await self.act(name, args, request_id)
