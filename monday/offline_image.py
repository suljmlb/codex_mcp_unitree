"""Stream the verified local registry files directly into Docker without a second 10 GB copy."""

import hashlib
import io
import json
import subprocess
import tarfile
from pathlib import Path

from vision import ROOT, check

DIGEST = "729f75e342b21b261cd6fa55a1b39d852efb3df6b8f1217728df6165167715d4"
IMAGE = "nvgear/gr00t_wbc@sha256:" + DIGEST
IMAGE_ID = "sha256:1617e2a7b6fa5fba6007b7a60c384587c284a9fb40f16c99465e98fd05ab5c4e"
# Classic Docker uses the config digest. Its containerd store uses the manifest digest.
IMAGE_IDS = (IMAGE_ID, "sha256:" + DIGEST)
LOCAL_TAG = "g1-monday-local:" + DIGEST[:16]


def find_folder():
    for folder in (ROOT.parent / "G1-Image", ROOT / "G1-Image"):
        if (folder / DIGEST).is_file():
            return folder
    return None


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(4 * 1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def manifest(folder, full=False):
    path = folder / DIGEST
    check(path.is_file() and digest(path) == DIGEST, "Unrecognized NVIDIA image metadata")
    meta = json.loads(path.read_bytes())
    check(meta["config"]["digest"] == IMAGE_ID, "Wrong image configuration")
    blobs = {v["digest"][7:]: v["size"] for v in [meta["config"]] + meta["layers"]}
    for n, (key, size) in enumerate(blobs.items(), 1):
        path = folder / key
        check(
            path.is_file() and path.stat().st_size == size,
            "Incomplete G1-Image folder. Missing or partial file " + key[:10],
        )
        if full:
            print(f"Verifying {n}/{len(blobs)}", key[:10], flush=True)
            check(digest(path) == key, "A cached Docker file was damaged. Copy it again.")
    return meta, blobs


def stream_image(folder, meta, blobs, out):
    # Include both the current image index and Docker's classic load manifest.
    raw = "blobs/sha256/"

    def loc(item):
        return raw + item["digest"][7:]

    with tarfile.open(mode="w|", fileobj=out, bufsize=1024 * 1024) as tar:

        def write(name, obj):
            data = json.dumps(obj).encode("utf-8")
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))

        write("oci-layout", {"imageLayoutVersion": "1.0.0"})
        write(
            "index.json",
            {
                "schemaVersion": 2,
                "manifests": [
                    dict(
                        mediaType=meta["mediaType"],
                        size=(folder / DIGEST).stat().st_size,
                        digest="sha256:" + DIGEST,
                        platform=dict(os="linux", architecture="amd64"),
                        annotations={
                            "io.containerd.image.name": "docker.io/library/" + LOCAL_TAG,
                            "org.opencontainers.image.ref.name": LOCAL_TAG,
                        },
                    )
                ],
            },
        )
        write(
            "manifest.json",
            [
                {
                    "Config": loc(meta["config"]),
                    "RepoTags": [LOCAL_TAG],
                    "Layers": [loc(v) for v in meta["layers"]],
                }
            ],
        )
        for key in [DIGEST, *blobs]:
            path = folder / key
            info = tarfile.TarInfo(raw + key)
            info.size = path.stat().st_size
            with path.open("rb") as src:
                tar.addfile(info, src)


def load(folder):
    meta, blobs = manifest(folder, full=True)
    print("Importing the verified NVIDIA image into Docker. Leave the drive connected.", flush=True)
    with subprocess.Popen(["docker", "image", "load"], stdin=subprocess.PIPE) as p:
        with p.stdin as out:
            stream_image(folder, meta, blobs, out)
        check(p.wait() == 0, "Docker import failed. Check free space and Docker permissions.")


if __name__ == "__main__":
    import sys

    try:
        root = Path(sys.argv[1]) if len(sys.argv) > 1 else find_folder()
        check(root is not None, "Put G1-Image beside the extracted G1-Monday folder")
        meta, blobs = manifest(root, True)
        print(
            "All image files verified.",
            sum(blobs.values()),
            "bytes plus manifest. No Docker changes.",
        )
    except (OSError, RuntimeError) as exc:
        sys.exit(str(exc))
