"""Stage NVIDIA files and check the exact Balance/Walk models. No controller launch."""

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
from pathlib import Path

from gear_ros import WEIGHTS
from vision import ROOT, check

PIN = "1e1ec4f5f27e6c3e03048f693bd7c60cce04afda"
ORIGIN = "https://github.com/NVlabs/GR00T-WholeBodyControl.git"
IMAGE = "nvgear/gr00t_wbc:latest"
POLICY = Path("decoupled_wbc/sim2mujoco/resources/robots/g1/policy")


def verify(folder, run=False):
    for name, digest in WEIGHTS.items():
        path = folder / Path(name).name
        check(
            hashlib.sha256(path.read_bytes()).hexdigest() == digest,
            "Weight mismatch or Git LFS pointer: " + str(path),
        )
        print(path.name, "SHA-256 matches")
        if run:
            import numpy as np
            import onnxruntime as ort

            ort.disable_telemetry_events()
            opts = ort.SessionOptions()
            opts.intra_op_num_threads = opts.inter_op_num_threads = 1
            net = ort.InferenceSession(
                str(path), sess_options=opts, providers=["CPUExecutionProvider"]
            )
            sample = np.zeros((1, 516), dtype=np.float32)
            output = net.run(None, {net.get_inputs()[0].name: sample})[0]
            check(output.shape == (1, 15) and np.isfinite(output).all(), "Invalid model output")
            print("   CPU inference passed. Synthetic input 516, finite outputs 15.")


def stage(dest):
    env = dict(os.environ, GIT_LFS_SKIP_SMUDGE="1")

    def git(*args):
        subprocess.run(["git", "-C", str(dest), *args], env=env, check=True)

    subprocess.run(["git", "lfs", "version"], check=True)
    if not dest.exists():
        dest.mkdir(parents=True)
    if not any(dest.iterdir()):
        git("init", "--quiet")
        git("remote", "add", "origin", ORIGIN)
    else:
        check(
            (dest / ".git").is_dir()
            and subprocess.check_output(
                ["git", "-C", str(dest), "remote", "get-url", "origin"], text=True
            ).strip()
            == ORIGIN,
            "Choose a fresh directory for the NVIDIA checkout",
        )
        check(
            (dest / ".git" / "g1-prep").is_file(),
            "Existing repository. Choose a fresh folder or use --verify.",
        )
    (dest / ".git" / "g1-prep").touch()
    if not (dest / "decoupled_wbc").exists():
        git("fetch", "--depth=1", "origin", PIN)
        git("checkout", "--detach", PIN)
    check(
        subprocess.check_output(["git", "-C", str(dest), "rev-parse", "HEAD"], text=True).strip()
        == PIN,
        "Revision changed",
    )
    git("lfs", "pull", "--include=decoupled_wbc/**,external_dependencies/**")
    verify(dest / POLICY)
    kit = dest / "g1-monday"
    if not kit.exists():
        kit.mkdir()
        for f in [
            *ROOT.glob("*.py"),
            ROOT / "linux-tools.json",
            ROOT / "mcp-linux.json",
            ROOT / "preview.html",
            ROOT / "start.sh",
            ROOT / "monday.sh",
            ROOT / "G1-Green-A4.pdf",
            ROOT / "README.md",
            ROOT / "CONTROLLER.md",
            ROOT / "TASKS.md",
        ]:
            shutil.copy2(f, kit / f.name)
        shutil.copytree(ROOT / "frames", kit / "frames")
    else:
        print("Kept existing kit unchanged.")
    print("Use the same directory on host and in the controller environment:", kit)


def prepare_vision():
    """Optional laptop-only packages. Never write to the system Python."""
    import venv

    target = ROOT / ".vision"
    check(not target.exists() or (target / "pyvenv.cfg").is_file(), "Unexpected .vision folder")
    if not target.exists():
        venv.create(target, with_pip=True, system_site_packages=True)
    python = str(target / "bin/python")
    subprocess.run(
        [python, "-m", "pip", "install", "--only-binary=:all:", "numpy", "opencv-python-headless"],
        check=True,
    )
    subprocess.run(
        [
            python,
            "-B",
            "-c",
            "import cv2,numpy;print('OpenCV',cv2.__version__,'NumPy',numpy.__version__)",
        ],
        check=True,
    )
    print("Offline color and USB tools checked. Run sh start.sh here.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    choice = parser.add_mutually_exclusive_group(required=True)
    choice.add_argument(
        "--vision",
        action="store_true",
        help="Install optional USB and local color tools in this kit",
    )
    choice.add_argument(
        "--stage", type=Path, metavar="NEW_DIR", help="Download pinned source and WBC assets"
    )
    choice.add_argument("--verify", type=Path, metavar="POLICY_DIR", help="Check local .onnx pair")
    parser.add_argument(
        "--cpu", action="store_true", help="Also test both models with NumPy and ONNX Runtime"
    )
    parser.add_argument(
        "--pull-image",
        action="store_true",
        help="Also download the NVIDIA Docker image. No launch.",
    )
    args = parser.parse_args()
    if args.vision:
        if args.cpu or args.pull_image:
            parser.error("Use --vision by itself")
        prepare_vision()
        return
    if args.stage:
        stage(args.stage.resolve())
        if args.cpu:
            verify(args.stage / POLICY, True)
    else:
        verify(args.verify, args.cpu)
    if args.pull_image:
        subprocess.run(["docker", "pull", IMAGE], check=True)
        subprocess.run(
            ["docker", "image", "inspect", "--format", "{{json .RepoDigests}}", IMAGE], check=True
        )


if __name__ == "__main__":
    try:
        main()
    except (Exception, KeyboardInterrupt) as e:
        sys.exit(str(e) or type(e).__name__)
