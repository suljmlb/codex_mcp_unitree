"""Choose a lab setup without changing packages, networks or robot modes."""

import contextlib
import os
import shutil
import socket
import subprocess
import sys
from importlib.util import find_spec
from pathlib import Path
from types import SimpleNamespace

import benchmarks as bench
import vision
from benchmarks import Attempt, Cancelled, ask, yes
from vision import ROOT, check

WBC = (
    "rclpy",
    "sensor_msgs",
    "std_msgs",
    "std_srvs",
    "decoupled_wbc",
    "numpy",
    "msgpack",
    "msgpack_numpy",
    "cv2",
)
REQUIRES = {
    "SSH": ("@ssh",),
    "TeleImager": ("teleimager",),
    "ROS color": ("rclpy", "sensor_msgs", "cv2", "numpy"),
    "ROS JPEG": ("rclpy", "sensor_msgs"),
    "USB": ("cv2",),
    "Codex": ("@codex",),
    "local color": ("cv2", "numpy"),
    "Unitree": ("unitree_sdk2py",),
    "controller": WBC,
}


def missing(option):
    absent = []
    for item in REQUIRES[option]:
        if item.startswith("@"):
            if not shutil.which(item[1:]):
                absent.append(item[1:])
        elif find_spec(item) is None:
            absent.append(item)
    return absent


def hint(option):
    absent = missing(option)
    return "needs " + ", ".join(absent) if absent else "local tools found"


def require_tools(option):
    absent = missing(option)
    if absent:
        raise RuntimeError(
            option
            + " needs "
            + ", ".join(absent)
            + " in this environment. Choose another option or use the lab's configured environment."
        )


def source_args(flags):
    print("\nHow can you access the head camera?   q goes back")
    names = ("SSH", "TeleImager", "ROS color", "ROS JPEG", "USB")
    for i, (name, description) in enumerate(
        zip(
            names,
            (
                "I can log into the robot's computer",
                "The lab already shares the camera through TeleImager",
                "The lab gave me a ROS 2 raw image topic",
                "The lab gave me a ROS 2 JPEG topic",
                "The camera is attached to this Linux computer",
            ),
        ),
        1,
    ):
        print(f"  {i}  {description}   ({hint(name)})")
    print("  6  No live access · recorded simulation")
    key = ask("Camera", tuple("123456"))
    args = SimpleNamespace(
        cmd="camera",
        ssh=None,
        tele=None,
        ros=None,
        compressed=None,
        port=55555,
        device="auto",
        no_browser=flags.no_browser,
        terminal_only=flags.terminal_only,
        once=False,
        codex=False,
        menu=True,
    )
    if key == "6":
        args.cmd = "demo"
        return args
    require_tools(names[int(key) - 1])
    if key == "1":
        print("Use the address confirmed by the lab. Enter any password only at the SSH prompt.")
        args.ssh = ask("SSH login, such as unitree@192.168.123.164")
    if key in ("1", "5"):
        if key == "5":
            for name in sorted(Path("/sys/class/video4linux").glob("video*/name")):
                print(name.parent.name, name.read_text().strip())
        args.device = ask("RGB video number, rs for RealSense, or auto", default="auto")
        vision.command(args.ssh, args.device)
    elif key == "2":
        args.tele = ask("TeleImager host supplied by the lab")
        args.port = int(ask("Head color port", default="55555"))
        check(0 < args.port < 65536, "Invalid port")
    elif key == "3":
        args.ros = ask("Head color topic", default="/realsense/color/image_raw")
    else:
        args.compressed = ask("Head JPEG topic", default="/realsense/color/image_raw/compressed")
    return args


def child(*args):
    # Keep ROS and SDK singletons out of the persistent camera process.
    result = subprocess.run([sys.executable, "-B", str(ROOT / "g1.py"), *args])
    if result.returncode:
        print("That check stopped. No automatic retry.")


def probe_options():
    require_tools("Unitree")
    print("Listen to the G1 without commanding it. Choose the wired robot adapter.")
    adapters = [k for _, k in socket.if_nameindex() if k not in ("lo", "lo0")]
    check(adapters, "No network adapter found")
    for index, name in enumerate(adapters, 1):
        print(index, name)
    i = ask("Adapter number", [str(j + 1) for j in range(len(adapters))])
    setup = ask("1 Body only or unknown hands   2 Body, second IMU and both Dex3 hands", ("1", "2"))
    opts = ["--body-only"] if setup == "1" else []
    return ["--interface", adapters[int(i) - 1], *opts]


def probe_menu():
    child("probe", *probe_options())


def controller_menu(feed):
    print("For the lab operator with an already running NVIDIA controller.")
    print(
        "Menu 8 attaches only. See CONTROLLER.md. Portable startup requires L and a lab operator."
    )
    require_tools("controller")
    print("  1  Real G1 · record standing only")
    print("  2  Real G1 · individually confirmed unloaded gestures after a standing check")
    print("  3  Isolated simulator · includes simulated 50 cm walk")
    key = ask("Choose explicitly", ("1", "2", "3"))
    mode = "sim" if key == "3" else "real"
    if feed:
        feed.capture()
        if mode == "real":
            check(
                feed.source in ("ssh", "ros", "local"),
                "Choose a live SSH, raw ROS or USB head stream for real controller tests.",
            )
        else:
            check(feed.source == "replay", "Choose the replay for the isolated simulator.")
        bench.clear_proposal(feed)
    else:
        print("Looking for the camera running from this kit in another terminal.")
    if mode == "sim":
        check(yes("Has the operator isolated this simulator from all physical robots"), "Cancelled")
    if key == "2":
        check(
            yes(
                "Has the operator verified the rig, limits, unloaded hands, spotter and independent stop on this G1"
            ),
            "Cancelled",
        )
    if feed and key == "2":
        print(
            "For a Codex-selected gesture use a second terminal with this same menu for option 8."
        )
        print("In this terminal choose 4 after the other terminal has finished stand.")
        if not yes("Use this terminal for manual gesture tests only"):
            return
    opts = ["--allow-motion"] if key != "1" else []
    child("station", "--mode", mode, *opts)


def method_choice(allow_save):
    print("  1  Codex · one explicit upload per photo   (" + hint("Codex") + ")")
    print("  2  Offline color check · red can and green A4   (" + hint("local color") + ")")
    if allow_save:
        print("  3  Save locally for later · no uploads or scoring")
    key = ask("Method", tuple("123" if allow_save else "12"))
    method = {"1": "Codex", "2": "local color", "3": "save only"}[key]
    if method != "save only":
        require_tools(method)
    return method


def single(root, feed, photos):
    if feed:
        option = ask("1 Current camera frame   2 JPEG file", ("1", "2"), "1")
    else:
        print("No live camera needed. Choose a JPEG saved by the lab.")
        option = "2"
    bench.clear_proposal(feed)
    if option == "2":
        path = Path(ask("Path to one JPEG")).expanduser()
        image = bench.file_photo(path)
    method = method_choice(False)
    if method == "Codex":
        if option == "2":
            print("Selected", path)
        ask("If sharing is permitted, type c to send one photo to Codex", ("c",))
    source = feed.source if option == "1" else "imported JPEG"
    with Attempt(root, "One photo", source, method) as card:
        if option == "1" and method == "Codex" and feed.publish:
            vision.snapshot(feed, photos, True)
            result = feed.result
            image = feed.selected
        else:
            if option == "1":
                _, image = feed.capture()
                feed.selected = image
            result = bench.assess(image, method)
            if option == "1":
                feed.result = result
                feed.status = "Observation only. No movement selection."
        (card.folder / "head.jpg").write_bytes(image)
        summary = method + " · " + result["label"] + " · " + result["cue"]
        card.finish(summary, answer=result)
        if feed and option == "1":
            feed.panel = summary
            print(feed.status)


def five(root, feed):
    sets = bench.saved_sets(root)
    print(
        "Five trials · red Coca-Cola can and green A4 paper. Only move the objects while the G1 is stationary."
    )
    print("These tests never create a movement choice.")
    if feed and feed.source != "replay":
        key = ask("1 Capture five views   2 Score a saved set", ("1", "2"), "1") if sets else "1"
    else:
        key = "2"
    saved = None
    if key == "2":
        check(sets, "Open a real camera with 1, or use 4 for one JPEG or replay frame.")
        for i, (folder, data) in enumerate(sets, 1):
            print(i, folder.name, len(data["items"]), "photos", data["source"])
        saved = sets[int(ask("Set number", [str(i + 1) for i in range(len(sets))])) - 1]
    bench.can_test(root, feed, method_choice(not saved), saved)


def guarded_menu(feed, photos):
    print("Experimental • see TASKS.md. A supported photo alone never moves the robot.")
    print("  1  Ask Codex about the walking target")
    print("  2  Ask Codex about the left-hand transfer")
    print("  3  Rehearse the command paths offline")
    print("  4  Operator terminal · connect to the separately reviewed controller")
    print("  5  Check walk marker locally       6  Check can and green A4")
    key = ask("Choose a task", tuple("123456"))
    if key in ("5", "6"):
        check(feed is not None, "Start the head camera with 1 first")
        bench.clear_proposal(feed)
        require_tools("local color")
        from task_vision import check_scene

        check_scene(feed, "walk" if key == "5" else "pick")
        return
    if key in ("1", "2"):
        check(feed is not None, "Start the head camera with 1 first")
        require_tools("Codex")
        bench.clear_proposal(feed)
        print("Use only for a lab-approved test. Check the view and sharing permissions.")
        ask("Type c to send one current picture to Codex", ("c",))
        from task_vision import propose

        propose(feed, "walk" if key == "1" else "pick", photos)
    elif key == "3":
        require_tools("local color")
        subprocess.run([sys.executable, "-B", str(ROOT / "rehearse_tasks.py")], check=True)
    else:
        check(
            feed is None,
            "Keep this camera open. Start the operator menu in a second terminal from this same folder.",
        )
        require_tools("controller")
        mode = ask("Select real or sim explicitly", ("real", "sim"))
        subprocess.run([sys.executable, "-B", str(ROOT / "tasks.py"), "--mode", mode], check=True)


def display(feed):
    if feed:
        try:
            meta, _ = feed.capture()
            name = (
                ("SIMULATION REPLAY" if feed.source == "replay" else feed.source)
                + " · frame "
                + str(meta["seq"])
            )
        except RuntimeError:
            name = "UNAVAILABLE · choose 1 to change or reconnect"
    else:
        name = "none · start with 1 for a live feed or 2 for practice"
    print("\nG1   /   Camera", name)
    if os.getenv("G1_NATIVE_TREE"):
        print("  L  Native CPU · sign in to Codex")
    elif os.getenv("G1_LAPTOP_MENU"):
        print("  L  Laptop setup · 1 prepare controller / 2 Codex login / 3 camera packages")
    print("  b  SONIC-Gear only · turns, sideways and circle · 1 simulate / 2 record / 3 replay")
    print("  m  Live Codex via MCP · 1 check / 6 simulate / 5 supervised real RGB session")
    print()
    print("  1  Connect or change camera          2  Replay simulated can views")
    print("  3  Five can positions             4  Ask about one photo or file")
    print("  5  Score a lab walk of 50 cm         6  Score a lab pick and place")
    if not os.getenv("G1_NATIVE_TREE"):
        print("  7  Read robot data                  8  NVIDIA controller · lab operator")
        print("  a  Separate comparisons · marker walk and single-photo transfer")
    print("  9  Show scorecards                  0  Check this computer")
    if feed:
        print("  Enter  Save frame     t  Test feed     x  Close camera")
    print("  q  Quit")


def run(flags, runs, exclusive, camera_session):
    root = runs / "benchmarks"
    feed = photos = None
    print("Choose what the lab has. A camera is optional for 5, 6 and 7.")
    print(
        "Codex",
        hint("Codex"),
        "· offline color",
        hint("local color"),
        "· robot data",
        hint("Unitree"),
    )
    print("No automatic robot connection, upload or movement. Use q inside a test to go back.")
    with contextlib.ExitStack() as active:
        while True:
            display(feed)
            try:
                key = input("Choose > ").strip().lower()
                if key == "q":
                    return
                if key in ("1", "2", "x"):
                    if key == "1":
                        args = source_args(flags)
                    elif key == "2":
                        args = SimpleNamespace(
                            cmd="demo",
                            no_browser=flags.no_browser,
                            terminal_only=flags.terminal_only,
                            codex=False,
                            once=False,
                            menu=True,
                        )
                    if feed and key != "x" and not yes("Replace the current camera connection"):
                        continue
                    active.close()
                    feed = photos = None
                    if key != "x":
                        with contextlib.ExitStack() as setup:
                            setup.enter_context(exclusive("camera"))
                            feed, photos = setup.enter_context(camera_session(args))
                            active.enter_context(setup.pop_all())
                        feed.panel = (
                            "Choose 4 to test a recorded photo. Replay cannot move the robot."
                            if feed.source == "replay"
                            else "Choose 3 for five trials or 4 to ask about one photo."
                        )
                        print("Camera open. Use 4 for one observation or Enter to save a frame.")
                elif key == "3":
                    five(root, feed)
                elif key == "4":
                    single(root, feed, photos)
                elif key in ("5", "6"):
                    bench.clear_proposal(feed)
                    bench.operator_card(root, key == "5")
                elif key == "l" and os.getenv("G1_NATIVE_TREE"):
                    import laptop

                    if not shutil.which("codex") and not yes(
                        "Download the verified Codex CLI into this checkout"
                    ):
                        continue
                    laptop.ensure_cli()
                    subprocess.run(["codex", "login"], check=True)
                elif key in ("a", "7", "8") and os.getenv("G1_NATIVE_TREE"):
                    print("See NATIVE.md for the dedicated operator terminals.")
                elif key == "7":
                    probe_menu()
                elif key == "8":
                    controller_menu(feed)
                elif key == "l" and os.getenv("G1_LAPTOP_MENU"):
                    import laptop

                    laptop.menu()
                elif key == "a":
                    guarded_menu(feed, photos)
                elif key == "b":
                    import gait_monitor

                    gait_monitor.menu(feed)
                elif key == "m":
                    import mcp_agent

                    mcp_agent.menu(feed)
                elif key == "9":
                    bench.ledger(root, True)
                    print("Sensor files and controller trials are separate under", runs)
                elif key == "0":
                    child("doctor")
                elif key == "t" and feed:
                    bench.camera_test(root, feed)
                elif not key and feed:
                    vision.snapshot(feed, photos)
                    feed.panel = ""
                    print(feed.status, "in", photos)
                else:
                    print("Choose a listed option.")
            except Cancelled:
                if feed:
                    feed.panel = "Back to menu. No further requests."
                print("Back to menu.")
            except EOFError:
                return
            except KeyboardInterrupt:
                print("Interrupted. No automatic retry.")
            except (
                RuntimeError,
                ImportError,
                OSError,
                ValueError,
                subprocess.SubprocessError,
            ) as exc:
                print("Could not finish that option.", exc)
                if feed:
                    feed.panel = "Check the terminal. No automatic retry."
