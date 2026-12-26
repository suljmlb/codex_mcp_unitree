"""One supervised loopback process, pinned on first use. Never start or reset a robot."""

import asyncio
import fcntl
import json
import re
import time
from pathlib import Path
from typing import Protocol

import httpx

from .contracts import CAMERAS, HEAD_ONLY
from .grasp import profile
from .observations import Blocked, State


class Backend(Protocol):
    async def state(self) -> State: ...
    async def cameras(self) -> dict: ...
    async def submit(self, payload: dict, before: State) -> int: ...
    async def interrupt(self) -> tuple[int, bool]: ...
    async def history(self, offset: int) -> dict: ...
    async def photos(self, key: int) -> dict: ...


def unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError()
    return result


class Skydive:
    def __init__(
        self,
        root: Path,
        port: int,
        *,
        expected_run: str | None = None,
        condition=None,
        grasp_only=False,
        whole_body=False,
    ):
        self.condition = condition
        self.camera_names = HEAD_ONLY if whole_body else CAMERAS
        self.profile = profile(condition, grasp_only, whole_body)
        self.root = root
        self.expected_run = expected_run
        self.descriptor = root / f"{port}.json"
        self.identity = None
        self.lease = None
        origin = f"http://127.0.0.1:{port}"
        self.client = httpx.AsyncClient(
            base_url=origin + "/g1/",
            headers={"Origin": origin},
            timeout=2,
            trust_env=False,
            follow_redirects=False,
        )

    def bind(self):
        try:
            identity = json.loads(self.descriptor.read_bytes(), object_pairs_hook=unique)
            if not isinstance(identity, dict) or identity.get("profile") != self.profile:
                raise Blocked("unsupported_episode")
            if self.expected_run is not None and self.expected_run != identity["run"]:
                raise Blocked("episode_changed")
            if self.identity and self.identity != identity:
                raise Blocked("episode_changed")
            if not self.identity:
                if not (
                    re.fullmatch("[0-9a-f]{32}", identity["run"])
                    and re.fullmatch("[0-9a-f]{64}", identity["key"])
                ):
                    raise ValueError()
                lease = (self.root / identity["run"] / "writer.lock").open("a")
                try:
                    fcntl.flock(lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except OSError:
                    lease.close()
                    raise Blocked("busy") from None
                self.lease = lease
                self.identity = identity
            return identity["key"]
        except (OSError, ValueError, KeyError, TypeError):
            raise Blocked("simulator_unavailable") from None

    async def _request(self, route, *, body=None, params=None, headers=None, photo=False):
        auth = {"Authorization": "Bearer " + self.bind(), **(headers or {})}
        try:
            async with (
                asyncio.timeout(3),
                self.client.stream(
                    "GET" if body is None else "POST", route, params=params, json=body, headers=auth
                ) as response,
            ):
                if response.status_code != 200:
                    raise Blocked("simulator_unavailable")
                mime = "image/jpeg" if photo else "application/json"
                if response.headers.get("content-type", "").split(";")[0] != mime:
                    raise ValueError()
                raw = bytearray()
                async for chunk in response.aiter_raw():
                    raw.extend(chunk)
                    if len(raw) > 4_300_000:
                        raise ValueError()
                if photo:
                    return bytes(raw)
                result = json.loads(raw, object_pairs_hook=unique)
                if not isinstance(result, dict):
                    raise ValueError()
                return result
        except (httpx.HTTPError, TimeoutError, ValueError):
            raise Blocked("simulator_unavailable") from None

    async def state(self):
        raw = await self._request("state")
        try:
            return State.read(raw, dex3=self.condition is not None)
        except (ValueError, TypeError, KeyError):
            raise Blocked("sensor_unavailable") from None

    async def cameras(self):
        return await self._request("cameras")

    async def interrupt(self):
        reply = await self._request("action", body={"type": "stop"})
        n, active = reply["sequence"], reply["wasActive"]
        if type(n) is not int or type(active) is not bool:
            raise ValueError()
        return n, active

    async def submit(self, payload, before):
        headers = {
            "X-Sequence": str(before.sequence),
            "X-Generation": str(before.generation),
            "X-Expires": str(time.monotonic() + 2),
        }
        reply = await self._request("action", body=payload, headers=headers)
        n = reply["sequence"]
        if type(n) is not int:
            raise ValueError()
        return n

    async def history(self, offset):
        return await self._request("history", params={"offset": offset})

    async def photos(self, key):
        return {
            cam: await self._request(
                "photo", params={"episode": 1, "id": key, "camera": cam}, photo=True
            )
            for cam in self.camera_names
        }

    async def close(self):
        await self.client.aclose()
        if self.lease:
            self.lease.close()
