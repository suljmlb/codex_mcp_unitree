"""Private transcript of public events and immutable copies of delivered pixels."""

import hashlib
import json
import os
import time
from pathlib import Path

from .observations import Blocked


class Audit:
    def __init__(self, folder: Path):
        self.folder = folder
        self.failed = False

    def write(self, event, *, views=None, **fields):
        if self.failed:
            raise Blocked("audit_unavailable")
        try:
            self.folder.mkdir(parents=True, exist_ok=True, mode=0o700)
            if views:
                hashes = {}
                for name, blob in views.items():
                    digest = hashlib.sha256(blob).hexdigest()
                    path = self.folder / (digest + ".jpg")
                    if not path.exists():
                        with path.open("xb") as f:
                            f.write(blob)
                            f.flush()
                            os.fsync(f.fileno())
                    hashes[name] = digest
                fields["images"] = hashes
            line = json.dumps(
                dict(timestamp=time.time(), monotonic=time.monotonic(), event=event, **fields),
                allow_nan=False,
            )
            with (self.folder / "events.jsonl").open("a") as f:
                f.write(line + "\n")
                f.flush()
                os.fsync(f.fileno())
        except (OSError, ValueError, TypeError):
            self.failed = True
            raise Blocked("audit_unavailable") from None
