"""One entry point for the portable kit. Setup and hardware startup are separate actions."""

import argparse
import contextlib
import hashlib
import io
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

import linux_tools
import offline_image
from offline_image import IMAGE, IMAGE_IDS, LOCAL_TAG
from prepare import POLICY, prepare_vision, verify
from stage_guard import stage
from vision import BRIDGE, ROOT, atomic, check

ARCHIVE = ROOT / "G1-runtime.zip"
SHA = "773b15021ca764f4209853ae50a0b1135029243a17c9e35e7af1cb2a708c7c82"
WORK = ROOT / "runs/laptop"
READY = WORK / "ready.json"
MODULE = "decoupled_wbc.control.main.teleop.run_g1_control_loop"
PREFIX = "monday-g1-" + hashlib.sha256(str(ROOT).encode()).hexdigest()[:10]

# Only the ephemeral container's /root directory is made traversable so the
# vendor's pre-built virtual environment can be used by the invoking user.
BOOT = """
set -e
chmod o+x /root
source /root/venv/bin/activate
source /opt/ros/humble/setup.bash
export PYTHONDONTWRITEBYTECODE=1 ROS_LOCALHOST_ONLY=1 ROS_DOMAIN_ID=38
export PYTHONPATH="/reviewed:/original/external_dependencies/unitree_sdk2_python:${PYTHONPATH:-}"
export HOME=/tmp/g1-user
mkdir -p "$HOME"
chown "$HOST_UID:$HOST_GID" "$HOME"
exec setpriv --reuid="$HOST_UID" --regid="$HOST_GID" --clear-groups --no-new-privs python -B "$@"
"""


def capture(*command):
    try:
        p = subprocess.run(command, text=True, capture_output=True, timeout=8)
        return p.stdout.strip() if p.returncode == 0 else ""
    except (OSError, subprocess.TimeoutExpired):
        return ""


def inspect_id(reference):
    return capture("docker", "image", "inspect", "--format", "{{.Id}}", reference)


def image_id():
    for reference in (*IMAGE_IDS, LOCAL_TAG, IMAGE):
        found = inspect_id(reference)
        if found in IMAGE_IDS:
            return found
    return ""


def required():
    issues = []
    if platform.system() != "Linux" or platform.machine() not in ("x86_64", "amd64"):
        issues.append(
            "This portable controller expects an x86-64 Linux PC. NVIDIA recommends Ubuntu 22.04."
        )
    if os.getuid() == 0:
        issues.append("Run as your normal laptop user.")
    if not capture("nvidia-smi", "-L"):
        issues.append("No NVIDIA GPU reported. Check the GPU and driver.")
    if capture("docker", "info", "--format", "{{.OSType}}") != "linux":
        issues.append(
            "Docker Engine unavailable. Check installation, daemon and user permissions with the laptop owner."
        )
    else:
        socket = os.environ.get("DOCKER_HOST") or capture(
            "docker", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"
        )
        if not socket.startswith("unix:///"):
            issues.append("Use a local Docker Engine on this laptop.")
    if "," in str(ROOT):
        issues.append("Move the kit to a folder without a comma for Docker bind mounts.")
    if not ARCHIVE.is_file():
        issues.append("Missing G1-runtime.zip. Extract the entire Monday kit.")
    return issues


def storage_status():
    """Show the checkout disk separately from Docker. Never infer a custom containerd root."""

    def report(label, path):
        try:
            free = shutil.disk_usage(path).free / 1e9
        except OSError:
            print(f"  {label} • space unknown at {path}")
        else:
            print(f"  {label} • {free:.1f} GB free at {path}")

    report("Project", ROOT)
    if platform.system() == "Linux":
        socket = os.environ.get("DOCKER_HOST") or capture(
            "docker", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"
        )
        if socket.startswith("unix:///"):
            folder = capture("docker", "info", "--format", "{{.DockerRootDir}}")
            if folder.startswith("/"):
                report("Docker root", folder)
                driver = capture("docker", "info", "--format", "{{json .DriverStatus}}")
                if not driver or "io.containerd.snapshotter" in driver:
                    report("Possible containerd image store", "/var/lib/containerd")
                    print("  Ask the lab to confirm the actual image disk. It may be elsewhere.")
    print(
        "  Budget about 50 GB for a fresh controller setup. CPU alternative: sh monday.sh --native. Observation: sh monday.sh --lite"
    )


def status():
    print(
        "G1 laptop check •",
        platform.system(),
        platform.machine(),
        "• Python",
        platform.python_version(),
    )
    storage_status()
    for issue in required():
        print("  CHECK", issue)
    print("  NVIDIA image", "cached" if image_id() else "not detected locally")
    local = offline_image.find_folder()
    if local:
        try:
            offline_image.manifest(local)
            print("  Image folder found • full verification on import")
        except RuntimeError as exc:
            print("  CHECK", exc)
    print("  Codex CLI", shutil.which("codex") or "missing • use L → 2 to set up")
    print("  Host vision", "available" if has_vision() else "optional packages needed • L → 3")
    print(
        "  Controller",
        "checks saved • rechecked before use" if READY.exists() else "not prepared • L → 1",
    )
    print("No control mode changes, camera connection or uploads from this check.")


def has_vision():
    return bool(capture(sys.executable, "-B", "-c", "import cv2,numpy; print(cv2.__version__)"))


def checksum(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check_kit(root):
    """Check the portable files without staging, downloading or opening any panels."""
    # USB places the repository dependencies inside the extracted kit.
    source = root / "src" if (root / "src/unitree_g1_mcp").is_dir() else root.parent / "src"
    system0 = root / "system0.py"
    if not system0.is_file():
        system0 = root.parent / "scripts/system0.py"
    files = """
        G1-runtime.zip TASKS.md LITE.md lite.py g1_profile.py g1.py launcher.py preview.html tasks.py task_guard.py
        linux-tools.json linux_tools.py cache_image.py offline_image.py
        gear_ros.py stage_guard.py can_arm.py can_sim.py can_benchmark.py can-example.jpg
        SONIC_GEAR.md gait.py gait_run.py gait_sim.py gait_monitor.py gait_report.py gait.html
        LIVE_CODEX.md mcp-linux.json mcp_stdio.py mcp_agent.py mcp_runtime.py mcp_link.py
        frames/02-left.jpg live_channel.py live_launcher.py live_motion.py live_control.py
        live_sim.py episode_log.py episode.html one_arm.py ONE_ARM.md
    """
    required_files = [root / name for name in files.split()]
    required_files.append(system0)
    package = source / "unitree_g1_mcp"
    required_files.extend(package / name for name in ("live_rgb.py", "server.py", "physical.py"))
    missing = [p.name for p in required_files if not p.is_file()]
    check(
        not missing,
        "Incomplete kit. Restore the full checkout or ZIP. Missing " + ", ".join(missing),
    )
    check(
        checksum(root / "G1-runtime.zip") == SHA,
        "Wrong or damaged G1-runtime.zip. Extract a clean kit.",
    )
    print("  Verified G1-runtime.zip checksum and found both benchmark entry points.")
    print("  b  SONIC-Gear only • SONIC_GEAR.md      m  Live Codex • LIVE_CODEX.md")
    print(
        "  Read TASKS.md before hardware use. This file check does not validate the laptop or robot."
    )


def checked_tree():
    check(checksum(ARCHIVE) == SHA, "Wrong or damaged G1-runtime.zip. Extract a clean kit.")
    WORK.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=WORK) as tmp:
        folder = Path(tmp)
        with zipfile.ZipFile(ARCHIVE) as z:
            z.extractall(folder / "original")
        with contextlib.redirect_stdout(io.StringIO()):
            stage(folder / "original", folder / "reviewed")
        check(not (folder / "reviewed/MISSING_ASSETS.txt").exists(), "Missing controller files")
        app = folder / "kit"
        app.mkdir()
        for p in ROOT.glob("*.py"):
            shutil.copyfile(p, app / p.name)
        if not (app / "system0.py").exists():
            shutil.copyfile(ROOT.parent / "scripts/system0.py", app / "system0.py")
        for name in ("linux-tools.json", "mcp-linux.json", "can-example.jpg", "gait.html"):
            shutil.copyfile(ROOT / name, app / name)
        (app / "runs").mkdir()
        for name in ("virtual", "episodes"):
            (app / "runs" / name).mkdir()
        files = {
            p.relative_to(folder).as_posix(): checksum(p)
            for p in sorted(folder.rglob("*"))
            if p.is_file()
        }
        signature = hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()
        dest = WORK / signature[:16]
        if not dest.exists():
            folder.rename(dest)
        else:
            check(
                all(
                    (dest / name).is_file() and checksum(dest / name) == digest
                    for name, digest in files.items()
                ),
                "Previously prepared files changed. Use a fresh extraction.",
            )
        return dest, signature


def require_local():
    problems = required()
    check(not problems, "\n".join(problems))


def docker(tree, image, role, args, mode="sim"):
    check(
        role in ("check", "probe", "controller", "tasks", "virtual", "courses")
        and mode in ("sim", "real"),
        "Unknown command",
    )
    check(image in IMAGE_IDS, "Pinned NVIDIA Docker image missing or changed")
    check(role not in ("check", "virtual", "courses") or mode == "sim", "Checks must be isolated")
    name = PREFIX + "-" + mode
    cmd = [
        "docker",
        "run",
        "--rm",
        "--pull=never",
        "--cap-drop=ALL",
        "--cap-add=SETUID",
        "--cap-add=SETGID",
        "--cap-add=CHOWN",
        "--security-opt=no-new-privileges",
        "--user=0:0",
        "--gpus",
        "all",
        "--env",
        "HOST_UID=" + str(os.getuid()),
        "--env",
        "HOST_GID=" + str(os.getgid()),
    ]
    if role in ("controller", "tasks"):
        cmd += ["-it"]
    if role == "controller":
        cmd += ["--name", name, "--ipc=shareable", "--shm-size=512m"]
    if role == "tasks":
        cmd += [
            "--ipc=container:" + name,
            "--network=container:" + name if mode == "sim" else "--network=host",
        ]
    else:
        cmd += ["--network=host" if mode == "real" else "--network=none"]
    for key in ("kit", "original", "reviewed"):
        cmd += ["--mount", f"type=bind,src={tree / key},dst=/{key},readonly"]
    if role == "courses":
        cmd += ["--mount", f"type=bind,src={ROOT / 'runs/route-sim'},dst=/kit/runs/virtual"]
    elif role == "virtual":
        # No host network, real camera folder or real controller bridge.
        for section in ("virtual", "episodes"):
            cmd += ["--mount", f"type=bind,src={ROOT / 'runs' / section},dst=/kit/runs/{section}"]
        cmd += [
            "--env",
            "MUJOCO_GL=egl",
            "--env",
            "NVIDIA_DRIVER_CAPABILITIES=compute,utility,graphics",
        ]
    elif role != "check":
        cmd += ["--mount", f"type=bind,src={ROOT / 'runs'},dst=/kit/runs"]
    return cmd + [
        "--workdir",
        "/reviewed",
        "--entrypoint",
        "/bin/bash",
        image,
        "-c",
        BOOT,
        "monday",
        *args,
    ]


def prepare(permit_pull, permit_load):
    require_local()
    image = image_id()
    local = offline_image.find_folder()
    if not image and local:
        try:
            offline_image.manifest(local)
        except RuntimeError as exc:
            print("Image unavailable.", exc)
        else:
            check(
                not inspect_id(LOCAL_TAG),
                f"Unexpected local image already named {LOCAL_TAG}. Ask the laptop owner to check it.",
            )
            check(permit_load(), "Local import cancelled")
            offline_image.load(local)
            image = image_id()
            check(image, "Local import did not return the pinned NVIDIA image")
    if not image:
        check(permit_pull(), "Docker image required. Camera menu remains available.")
        subprocess.run(["docker", "pull", IMAGE], check=True)
        image = image_id()
    tree, signature = checked_tree()
    print("Testing in Docker with the robot network disabled. No controller startup.", flush=True)
    subprocess.run(docker(tree, image, "check", ["/kit/laptop.py", "--inside"]), check=True)
    atomic(READY, json.dumps(dict(image=image, signature=signature)).encode())
    print(
        "Offline controller checks passed. Review these before hardware use:",
        tree / "reviewed/REVIEW.diff",
        tree / "reviewed/decoupled_wbc/control/task_guard.py",
        sep="\n",
    )


def inside():
    """In the vendor container. No ROS node, SDK initialization or control loop."""
    import decoupled_wbc
    import gear_ros
    import guard_check
    import mujoco
    import unitree_sdk2py
    from decoupled_wbc.control.main.teleop import run_g1_control_loop
    from decoupled_wbc.control.task_guard import PROTOCOL
    from task_guard import PROTOCOL as expected

    check(
        PROTOCOL == expected
        and Path(run_g1_control_loop.__file__).resolve().is_relative_to("/reviewed"),
        "Wrong controller imported",
    )
    check(Path(decoupled_wbc.__file__).resolve().is_relative_to("/reviewed"), "Wrong source path")
    check(Path(unitree_sdk2py.__file__).resolve().is_relative_to("/original"), "Wrong SDK2 path")
    subprocess.run(["nvidia-smi", "-L"], check=True)
    gear_ros.doctor()
    verify(Path("/reviewed") / POLICY, True)
    model = mujoco.MjModel.from_xml_path(
        "/reviewed/decoupled_wbc/control/robot_model/model_data/g1/scene_43dof.xml"
    )
    check(model.nu == 43, "Unexpected simulator geometry")
    for fault in (None, "lost", "stale", "reordered"):
        guard_check.run(Path("/original"), fault)
    config = run_g1_control_loop.tyro.cli(
        run_g1_control_loop.ControlLoopConfig,
        args=["--interface", "sim", "--no-enable-onscreen", "--no-with-hands"],
    )
    check(
        config.env_type == "sim" and not config.enable_onscreen and not config.with_hands,
        "Controller options do not match",
    )
    import can_validate  # noqa: F401

    print("Controller imports, SDK, GPU, models, geometry and guard checks passed.")


def prepared():
    require_local()
    check(READY.exists(), "Choose L → 1 first.")
    info = json.loads(READY.read_text())
    tree, signature = checked_tree()
    check(
        info["signature"] == signature and info["image"] == image_id(),
        "Files or image changed. Prepare again.",
    )
    return tree, info["image"]


def wired():
    rows = json.loads(capture("ip", "-j", "-4", "addr", "show", "up") or "[]")
    found = {}
    for row in rows:
        name = row["ifname"]
        if name == "lo" or (Path("/sys/class/net") / name / "wireless").exists():
            continue
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", name) or name in ("sim", "real", "lo0"):
            continue
        for ip in row.get("addr_info", []):
            if ip["family"] == "inet" and ip.get("scope") == "global":
                found[name] = ip["local"] + "/" + str(ip["prefixlen"])
    return found


def physical_setup():
    print("Both arms must be installed and fully functional, even for walking.")
    print("If either arm is unavailable or uncertain, cancel. Use Lite or native simulation m → 7.")
    print(
        "Body requires lab approval of the exact 29-joint configuration. Dex3 also requires both hands."
    )
    setup = input(
        "With both arms verified, choose body (walking only) or dex3 (both hands). Enter cancels > "
    ).strip()
    check(setup in ("body", "dex3"), "Cancelled. No physical single-arm mode.")
    return setup


def real_args(tree, image):
    check(sys.stdin.isatty() and sys.stdout.isatty(), "Use a local interactive terminal")
    print(
        "LAB OPERATOR ONLY. Startup can release the current mode and drive fingers. Keep people clear."
    )
    print(
        "Review the controller changes, supported simulation, physical support, tested independent stop, exclusive control, joint signs and lab recovery procedure."
    )
    print(
        "Use an isolated wired robot link approved by the lab. Check IP and subnet with the operator."
    )
    check(
        input(
            "Operator verified simulation, controller review, physical support and independent stop? Type verified > "
        ).strip()
        == "verified",
        "Cancelled",
    )
    links = wired()
    check(links, "No wired IPv4 adapter. Ask the lab to configure it.")
    for name, ip in links.items():
        print("  ", name, ip)
    interface = input("Exact wired adapter for the secured G1, or Enter to cancel > ").strip()
    check(interface in links, "Cancelled or invalid interface")
    setup = physical_setup()
    print(
        "First, a six-second read-only body and second IMU check"
        + (" with both hands" if setup == "dex3" else "")
        + "."
    )
    check(input("Type listen to check the approved interface > ").strip() == "listen", "Cancelled")
    subprocess.run(
        docker(tree, image, "probe", ["/kit/laptop.py", "--listen", interface, setup], "real"),
        check=True,
        timeout=35,
    )
    check(wired().get(interface) == links[interface], "Adapter changed")
    phrase = "operator approved " + interface + " " + setup
    print(
        "Starting the physical controller can move the robot immediately. The camera menu cannot stop it."
    )
    check(
        input(f"After verification and lab approval type '{phrase}' > ").strip() == phrase,
        "Cancelled",
    )
    return ["--interface", interface] + (["--no-with-hands"] if setup == "body" else [])


def panel(role, mode):
    tree, image = prepared()
    if role == "controller":
        already = any(
            capture("docker", "ps", "--quiet", "--filter", "name=^/" + PREFIX + "-" + m + "$")
            for m in ("real", "sim")
        )
        check(not already, "This kit already has a controller running.")
        if mode == "sim":
            check(
                input("Type sim for a headless, network-isolated controller > ").strip() == "sim",
                "Cancelled",
            )
            opts = ["--interface", "sim", "--no-enable-onscreen"]
        else:
            opts = real_args(tree, image)
        args = ["-m", MODULE, *opts]
    else:
        check((BRIDGE / "head.bin").is_file(), "Start the camera in the main menu first.")
        args = ["/kit/tasks.py", "--mode", mode]
    subprocess.run(docker(tree, image, role, args, mode), check=True)


def open_panel(role, mode):
    command = ["sh", str(ROOT / "monday.sh"), "--panel", role, mode]
    if (os.getenv("DISPLAY") or os.getenv("WAYLAND_DISPLAY")) and shutil.which("gnome-terminal"):
        subprocess.run(["gnome-terminal", "--", *command], check=True)
    elif os.getenv("DISPLAY") and shutil.which("x-terminal-emulator"):
        subprocess.Popen(["x-terminal-emulator", "-e", *command])
    else:
        import shlex

        print("Open a second local terminal for this panel and run", shlex.join(command))


def enable_vision():
    wheels = linux_tools.packages(WORK / "packages")
    if wheels:
        directory = str(linux_tools.unpack_wheels(WORK, wheels))
    else:
        prepare_vision()
        directory = capture(
            str(ROOT / ".vision/bin/python"),
            "-c",
            "import sysconfig; print(sysconfig.get_path('purelib'))",
        )
    activate(directory)
    check(has_vision(), "Vision setup incomplete")
    print("Camera packages enabled in this menu.")


def activate(directory):
    check(directory and Path(directory).is_dir(), "Could not locate the vision libraries")
    os.environ["PYTHONPATH"] = os.pathsep.join(
        filter(None, (directory, os.environ.get("PYTHONPATH")))
    )
    sys.path.insert(0, directory)


def simulate(points=None):
    tree, image = prepared()
    args = ["/kit/can_benchmark.py"]
    if points is not None:
        from mcp_link import validate_points

        args += ["--points", *(str(v) for pair in validate_points(points) for v in pair)]
    subprocess.run(docker(tree, image, "check", args), check=True)


def menu():
    from benchmarks import ask, yes

    print("1  Prepare and test the portable controller   2  Sign in to Codex")
    print("3  Set up camera packages                     4  Run laptop checks again")
    print("5  Open isolated simulator                    6  Open real controller · lab operator")
    print("7  Open task terminal for simulation          8  Open task terminal for real G1")
    print("9  Measured comparison · simulate the can transfer offline")
    choice = ask("Laptop", tuple("123456789"))
    if choice == "1":
        prepare(
            lambda: yes("NVIDIA Docker image missing. With permission, download it now (10.3 GB)"),
            lambda: yes("Load the local NVIDIA image from G1-Image into Docker"),
        )
    elif choice == "2":
        if not shutil.which("codex"):
            check(
                yes(
                    "Install the verified Linux Codex CLI in this kit (uses local cache if present, otherwise downloads)"
                ),
                "Cancelled",
            )
            linux_tools.install_cli(WORK)
        check(
            "--ignore-user-config" in capture("codex", "exec", "--help"),
            "Update the Codex CLI before using camera requests.",
        )
        print("Only sign in on a trusted laptop. Use the session menu and quit with q.")
        subprocess.run(["codex", "login"], check=True)
        check(capture("codex", "--version"), "Check this Codex installation.")
    elif choice == "3":
        if has_vision():
            print("OpenCV and NumPy already available.")
        elif yes(
            "Set up OpenCV and NumPy in this kit (uses local cache if available, otherwise downloads)"
        ):
            enable_vision()
    elif choice == "4":
        status()
    elif choice == "9":
        simulate()
    else:
        open_panel("controller" if choice in "56" else "tasks", "real" if choice in "68" else "sim")


def download():
    """Optional resumable download only. No Docker or robot access."""
    import cache_image
    import mcp_runtime

    check_kit(ROOT)
    cache = ROOT.parent / "G1-Image"
    check(not cache.is_symlink(), "Use a local checkout without a linked G1-Image for downloads.")
    print("Caching about 10.6 GB in", cache, flush=True)
    cache_image.Registry().run(cache)
    linux_tools.cache_tools(cache / "tools", True)
    mcp_runtime.files(cache / "tools/mcp", True)
    print("Verified Linux downloads. On the lab laptop run sh monday.sh --setup.")


def ensure_cli():
    if "--ignore-user-config" not in capture("codex", "exec", "--help"):
        linux_tools.install_cli(WORK)
    check(
        "--ignore-user-config" in capture("codex", "exec", "--help"),
        "Codex CLI cannot run. Check that the working disk allows execution.",
    )
    print("Codex executable", shutil.which("codex"))


def engineering_agent():
    """Open ordinary interactive Codex at the handoff, separate from the MCP participant."""
    check(os.getuid() != 0, "Run as the normal lab account without sudo.")
    project = ROOT if (ROOT / "HANDOFF.md").is_file() else ROOT.parent
    check((project / "AGENTS.md").is_file(), "Open the full physical_benchmark checkout.")
    with tempfile.TemporaryDirectory(prefix="g1-engineering-") as home:
        os.environ["CODEX_HOME"] = home
        ensure_cli()
        print("Opening the setup agent. Use your own login and sign out in the browser afterward.")
        subprocess.run(["codex"], cwd=project, check=True)


def setup():
    """Prepare independent paths without opening a camera, signing in or starting control."""
    import mcp_runtime

    check_kit(ROOT)
    check(
        platform.system() == "Linux" and platform.machine() == "x86_64",
        "Run --setup on the x86-64 Linux lab computer. Use --check for a passive inventory.",
    )
    check(os.getuid() != 0, "Run as the normal lab account without sudo.")
    print(
        "Preparing this checkout. Up to 10.6 GB of downloads. No physical connection.", flush=True
    )

    def mcp():
        python = mcp_runtime.runtime(lambda _: True)
        subprocess.run(
            [python, "-I", "-B", str(mcp_runtime.SERVER), "--check"], timeout=45, check=True
        )

    def camera():
        if not has_vision():
            enable_vision()

    # A missing driver must not prevent the local MCP check. A failed CLI
    # download must not prevent the controller-only simulation path.
    problems = []
    for name, action in (
        ("Codex CLI", ensure_cli),
        ("MCP loopback", mcp),
        ("Camera packages", camera),
        ("Controller", lambda: prepare(lambda: True, lambda: True)),
    ):
        print("Checking", name, flush=True)
        try:
            action()
        except Exception as exc:
            problems.append(f"{name} • {exc}")
            print("CHECK", problems[-1], flush=True)
        else:
            print("PASS", name, flush=True)
    if problems:
        raise RuntimeError(
            "Setup incomplete. Fix the listed items and rerun sh monday.sh --setup. "
            "Use sh monday.sh for available tests.\n" + "\n".join(problems)
        )
    print("Software checks passed. Run sh monday.sh for the menu.")
    print("b → 1 simulates courses. For live Codex, sign in with L → 2 before m → 6.")
    print("Camera, login, graphics and physical operation still need verification.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="Inspect laptop and files only")
    mode.add_argument(
        "--setup", action="store_true", help="Linux setup and isolated checks (up to 10.6 GB)"
    )
    mode.add_argument(
        "--download",
        action="store_true",
        help="Cache all Linux downloads with resume, without Docker",
    )
    mode.add_argument(
        "--agent",
        action="store_true",
        help="Open the interactive setup agent (downloads the CLI if missing)",
    )
    mode.add_argument("--panel", nargs=2, metavar=("ROLE", "MODE"))
    mode.add_argument("--inside", action="store_true", help=argparse.SUPPRESS)
    mode.add_argument("--listen", nargs=2, help=argparse.SUPPRESS)
    flags = parser.parse_args()
    if flags.download:
        download()
        return
    if flags.inside:
        inside()
        return
    if flags.listen:
        import time

        from probe import probe

        check(ROOT == Path("/kit"), "Use the operator panel")
        probe(
            flags.listen[0],
            ROOT / "runs" / f"listen-{time.time_ns()}.json",
            body_only=flags.listen[1] == "body",
            require_imu=True,
        )
        return
    if flags.panel:
        role, mode = flags.panel
        check(role in ("controller", "tasks") and mode in ("sim", "real"), "Invalid panel")
        try:
            panel(role, mode)
        except (Exception, KeyboardInterrupt) as exc:
            print("Panel stopped.", str(exc) or type(exc).__name__)
        input("Panel closed. Press Enter to dismiss > ")
        return
    os.environ["PATH"] = str(WORK / "cli/bin") + os.pathsep + os.environ.get("PATH", "")
    if flags.agent:
        engineering_agent()
        return
    local = WORK / ("vision-" + sys.implementation.cache_tag)
    if local.is_dir():
        activate(str(local))
    status()
    if flags.setup:
        setup()
        return
    if flags.check:
        check_kit(ROOT)
        return
    import g1

    # A borrowed laptop should never put the visitor's credentials in the USB kit.
    with tempfile.TemporaryDirectory(prefix="g1-codex-") as temporary:
        os.environ["CODEX_HOME"] = temporary
        os.environ["G1_LAPTOP_MENU"] = "1"
        print(
            "L opens laptop setup. Sign in with L → 2 for this session. Close with q when finished."
        )
        g1.main(["menu"])


if __name__ == "__main__":
    os.umask(0o077)
    try:
        main()
    except (Exception, KeyboardInterrupt) as exc:
        sys.exit(str(exc) or type(exc).__name__)
