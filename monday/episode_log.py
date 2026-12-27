"""An append-only episode directory shared by the CLI, camera and operator console."""

import json
import shutil
import threading
import time
from pathlib import Path

from vision import ROOT, atomic, check


def append(path, **fields):
    line = json.dumps(dict(ts=time.time(), **fields), allow_nan=False, ensure_ascii=False)
    with path.open("a", encoding="utf-8") as out:
        out.write(line + "\n")


def rows(path):
    if path.is_file():
        with path.open(encoding="utf-8") as src:
            for line in src:
                if line.endswith("\n"):
                    yield json.loads(line)


def timeline(folder):
    stream = []
    for e in rows(folder / "events.jsonl"):
        ts = e["timestamp"]
        if e["event"] == "request":
            args = e["arguments"]
            vector = [args[k] for k in ("forward", "left", "up")] if e["tool"] == "nudge" else []
            stream.append(dict(ts=ts, name=e["tool"], cue=args.get("cue", ""), delta=vector))
        if e["event"] == "response" and "head" in e.get("images", {}):
            stream.append(
                dict(ts=ts, photo=e["images"]["head"] + ".jpg", frame=e["data"]["sequence"])
            )
        if e["event"] in ("error", "rejected"):
            stream.append(dict(ts=ts, name="Error", cue=e.get("data", {}).get("error", "Rejected")))
    stream.extend(rows(folder / "operator.jsonl"))
    stream.extend(rows(folder / "monitor.jsonl"))
    return sorted(stream, key=lambda e: e["ts"])


class Tape:
    def __init__(self, folder):
        self.folder = folder
        (folder / "frames").mkdir(exist_ok=True)
        self.active = True
        self.lock = threading.Lock()
        self.count = 0

    def record(self, meta, image):
        with self.lock:
            if not self.active:
                return
            if self.count % 50 == 0:
                check(
                    shutil.disk_usage(self.folder).free > 256 * 1024**2,
                    "Recording disk almost full",
                )
            name = f"frames/{meta['seq']:08d}.jpg"
            atomic(self.folder / name, image)
            append(self.folder / "frames.jsonl", file=name, **meta)
            self.count += 1

    def close(self):
        with self.lock:
            self.active = False


class Episode:
    def __init__(self, folder, mode, rehearsal=None):
        check(rehearsal is None or mode == "sim", "Reduced layout must be simulated")
        self.rehearsal = rehearsal
        self.folder = Path(folder)
        self.mode = mode
        self.start = time.time()
        self.status = "Waiting for Codex"
        self.active = True
        self.tape = Tape(folder)
        self.index_lock = threading.Lock()
        self.offset = self.count = 0
        self.latest = None
        self.save()

    def save(self):
        meta = dict(
            id=self.folder.name,
            mode=self.mode,
            rehearsal=self.rehearsal,
            started=self.start,
            active=self.active,
            status=self.status,
            recorded_at=time.time(),
        )
        atomic(self.folder / "episode.json", json.dumps(meta).encode())
        return meta

    def stop(self, source="Session interrupted"):
        if self.active:
            # The controller watches for existence. Never wait for audit I/O.
            try:
                (self.folder / "STOP").touch(exist_ok=False)
            except FileExistsError:
                return
            append(self.folder / "monitor.jsonl", name="Stop requested", cue=source)
            self.status = "Stop requested. Check the operator terminal."

    def progress(self):
        # Follow the append-only index from either process. Never read a
        # partial final record while the recorder is still writing it.
        with self.index_lock:
            path = self.folder / "frames.jsonl"
            if path.is_file():
                with path.open("rb") as stream:
                    stream.seek(self.offset)
                    for line in stream:
                        if not line.endswith(b"\n"):
                            break
                        self.latest = json.loads(line)["file"]
                        self.count += 1
                        self.offset += len(line)
            return self.count, self.latest

    def data(self, offline=False):
        events = timeline(self.folder)
        if offline:
            frames = list(rows(self.folder / "frames.jsonl"))
            count, latest = len(frames), frames[-1]["file"] if frames else None
        else:
            count, latest = self.progress()
        report = self.folder / "report.txt"
        return dict(
            run=self.folder.name,
            mode=self.mode,
            rehearsal=self.rehearsal,
            events=events,
            started=self.start,
            active=self.active,
            status=self.status,
            frames=[dict(ts=f["ts"], file=f["file"]) for f in frames] if offline else [],
            count=count,
            latest=latest,
            summary=report.read_text(errors="replace")[:4000] if report.exists() else "",
        )

    def finish(self, status):
        self.tape.close()
        self.status = status
        self.active = False
        self.save()
        data = json.dumps(self.data(True), allow_nan=False).replace("<", "\\u003c")
        page = (ROOT / "episode.html").read_text().replace("/*EPISODE*/null", data)
        atomic(self.folder / "replay.html", page.encode())


if __name__ == "__main__":
    import sys

    folder = Path(sys.argv[1])
    meta = json.loads((folder / "episode.json").read_text())
    # Rebuild an interrupted recording offline. Never open the live transport.
    episode = object.__new__(Episode)
    episode.folder, episode.mode, episode.start = folder, meta["mode"], meta["started"]
    episode.rehearsal = meta.get("rehearsal")
    episode.tape = Tape(folder)
    episode.finish("Interrupted / outcome unverified" if meta["active"] else meta["status"])
