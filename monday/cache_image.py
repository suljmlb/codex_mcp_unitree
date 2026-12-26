"""Resume the exact public G1 Docker image on a Mac or Linux machine without Docker."""

import argparse
import concurrent.futures
import fcntl
import hashlib
import json
import os
import threading
import time
from pathlib import Path
from urllib.request import Request, urlopen

from offline_image import DIGEST, IMAGE_ID, digest, manifest
from vision import atomic, check

REPO = "nvgear/gr00t_wbc"
BASE = "https://registry-1.docker.io/v2/" + REPO
CHUNK = 64 * 1024 * 1024


class Registry:
    def __init__(self):
        self.lock = threading.Lock()
        self.until = -1
        self.stopped = threading.Event()
        self.remaining = {}
        self.total = self.current = 0

    def auth(self):
        with self.lock:
            if self.until < time.monotonic():
                with urlopen(
                    "https://auth.docker.io/token?service=registry.docker.io&scope=repository:"
                    + REPO
                    + ":pull",
                    timeout=35,
                ) as f:
                    reply = json.load(f)
                self.token = reply["token"]
                self.until = time.monotonic() + min(130, reply.get("expires_in", 180) * 0.7)
            return {"Authorization": "Bearer " + self.token}

    def plan(self, folder):
        self.folder = folder
        p = folder / DIGEST
        if not p.is_file() or digest(p) != DIGEST:
            headers = dict(
                self.auth(), Accept="application/vnd.docker.distribution.manifest.v2+json"
            )
            with urlopen(
                Request(BASE + "/manifests/sha256:" + DIGEST, headers=headers), timeout=45
            ) as r:
                payload = r.read()
            check(hashlib.sha256(payload).hexdigest() == DIGEST, "Wrong Docker manifest")
            atomic(p, payload)
        data = json.loads(p.read_bytes())
        check(data["config"]["digest"] == IMAGE_ID, "Wrong configuration")
        blobs = {v["digest"][7:]: v["size"] for v in [data["config"]] + data["layers"]}
        self.total = sum(blobs.values())
        work = []
        for key, size in blobs.items():
            target = folder / key
            if target.is_file() and target.stat().st_size == size and digest(target) == key:
                self.current += size
                continue
            partial = target.with_suffix(".part")
            marker = target.with_suffix(".ranges.json")
            if partial.exists() and marker.is_file():
                ranges = json.loads(marker.read_text())
            else:
                offset = partial.stat().st_size if partial.exists() else 0
                if offset >= size:
                    offset = 0
                ranges = [[a, min(a + CHUNK, size)] for a in range(offset, size, CHUNK)]
                partial.touch()
                atomic(marker, json.dumps(ranges).encode())
            self.remaining[key] = ranges
            self.current += size - sum(b - a for a, b in ranges)
            if not ranges:
                self.finish(key)
            work.extend((key, size, start, end) for start, end in ranges)
        print("Already cached", self.current, "of", self.total, flush=True)
        return sorted(work, key=lambda item: (item[2] // CHUNK, -item[1]))

    def finish(self, key):
        dest = self.folder / key
        temp = dest.with_suffix(".part")
        marker = dest.with_suffix(".ranges.json")
        if digest(temp) != key:
            temp.replace(dest.with_suffix(".invalid"))
            marker.unlink()
            raise RuntimeError("Invalid file quarantined. Rerun to fetch " + key[:10])
        temp.replace(dest)
        marker.unlink()
        print("Verified", key[:10], flush=True)

    def copy_range(self, job):
        key, size, start, end = job
        dest = self.folder / key
        partial = dest.with_suffix(".part")
        offset = start
        for attempt in range(8):
            if self.stopped.is_set():
                return
            try:
                headers = self.auth()
                headers["Range"] = f"bytes={offset}-{end - 1}"
                req = Request(BASE + "/blobs/sha256:" + key, headers=headers)
                with urlopen(req, timeout=75) as src:
                    check(
                        (
                            src.status == 206
                            and src.headers.get("Content-Range")
                            == f"bytes {offset}-{end - 1}/{size}"
                        )
                        or (src.status == 200 and offset == 0 and end == size),
                        "Requested range unavailable",
                    )
                    with partial.open("r+b", buffering=0) as f:
                        f.seek(offset)
                        while offset < end:
                            if self.stopped.is_set():
                                return
                            buf = src.read(min(256 * 1024, end - offset))
                            check(buf and f.write(buf) == len(buf), "Short image transfer")
                            offset += len(buf)
                        os.fsync(f.fileno())
                break
            except Exception as exc:
                if getattr(exc, "code", 0) == 401:
                    self.until = -1
                print(
                    "Retry",
                    key[:10],
                    attempt + 1,
                    type(exc).__name__,
                    getattr(exc, "code", ""),
                    flush=True,
                )
                if offset == end:
                    offset = start
                self.stopped.wait(min(2**attempt, 45))
        else:
            raise RuntimeError("Transfer interrupted. Run again to resume " + key[:10])
        with self.lock:
            ranges = self.remaining[key]
            ranges.remove([start, end])
            self.current += end - start
            atomic(dest.with_suffix(".ranges.json"), json.dumps(ranges).encode())
            print(f"Saved {self.current / 1e9:.2f} of {self.total / 1e9:.2f} GB", flush=True)
            done = not ranges
        if done:
            self.finish(key)

    def run(self, folder):
        folder.mkdir(exist_ok=True, parents=True)
        with (folder / ".cache.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            jobs = self.plan(folder)
            with concurrent.futures.ThreadPoolExecutor(max_workers=12) as pool:
                try:
                    for f in concurrent.futures.as_completed(
                        [pool.submit(self.copy_range, j) for j in jobs]
                    ):
                        f.result()
                finally:
                    self.stopped.set()
            manifest(folder, full=True)
            atomic(
                folder / "READY.txt",
                b"All NVIDIA image files verified. Place G1-Image next to the G1-Monday folder. Run sh monday.sh from G1-Monday and choose L then 1.\n",
            )
            print("All image files verified.", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    Registry().run(parser.parse_args().destination)
