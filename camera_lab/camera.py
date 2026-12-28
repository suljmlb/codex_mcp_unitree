"""Temporary, operator-authorized SSH viewer. No robot control interfaces."""

import ipaddress
import json
import secrets
import shlex
import subprocess
import tempfile
import threading
import time
from pathlib import Path

import g1
import vision
from vision import check

# The only privileged commands are stop and start on the one camera service.
# The SSH terminal owns restoration even if the dashboard dies. A private,
# empty rendezvous directory signals that the stop succeeded.
PAUSE = """
set -eu
unit=composed_camera_server.service
ready=$1
case "$(systemctl show "$unit" -p ActiveState --value)" in
 active|activating) ;;
 *) echo 'Expected the running SONIC camera service. Check its state.'; exit 1 ;;
esac
echo 'Camera only. Enter your sudo password if prompted. Keep this window open.'
sudo -p 'G1 camera sudo password:' -v
# A cancelled or expired login must never pause the camera later.
mkdir -m 700 "$ready"
trap 'rmdir "$ready" 2>/dev/null || true' EXIT
for ((i=0; i<12; i++)); do
  test -d "$ready/go" && break
  sleep 1
done
rmdir "$ready/go" || exit 1
restore() {
  trap - EXIT HUP INT TERM
  rmdir "$ready/live" "$ready" 2>/dev/null || true
  echo 'Restoring SONIC camera service'
  sudo /usr/bin/systemctl start "$unit"
}
trap restore EXIT
trap 'exit 1' HUP INT TERM
sudo -n /usr/bin/systemctl stop "$unit"
test "$(systemctl show "$unit" -p ActiveState --value)" = inactive
mkdir -m 700 "$ready/live"
echo 'Head RGB is reserved for the dashboard. Press Enter to end early.'
for ((i=0; i<600; i++)); do
  test -d "$ready/live" || break
  if read -r -t 1; then break; fi
done
"""
# Confirm the known color interface on every connection, never try other cameras.
VERIFY = """
import fcntl, glob, os, pathlib, struct, subprocess
name = pathlib.Path("/sys/class/video4linux/video4/name").read_text()
if "RealSense" not in name:
    raise SystemExit(1)
if subprocess.run(["fuser", *glob.glob("/dev/video*")], capture_output=True).returncode != 1:
    raise SystemExit(1)
fd = os.open("/dev/video4",os.O_RDONLY|os.O_NONBLOCK)
fmt=bytearray(64)
struct.pack_into("II",fmt,0,0,1)
fcntl.ioctl(fd,0xc0405602,fmt)
os.close(fd)
if fmt[44:48] != b"YUYV":
    raise SystemExit(1)
"""


class Camera:
    def __init__(self, host, interface):
        self.host, self.interface = host, interface
        self.worker = None
        self.feed = None
        self.message = ""
        self.status = "offline"
        self.stop = threading.Event()
        self.lock = threading.Lock()
        self.seen = self.deadline = 0

    def start(self, source):
        with self.lock:
            check(source in ("ssh", "replay"), "Invalid source")
            check(not self.worker or not self.worker.is_alive(), "Close the current camera first.")
            if source == "ssh":
                check(self.host, "Relaunch the server with the lab SSH host.")
                address = str(ipaddress.IPv4Address(self.host.split("@")[-1]))
                routes = json.loads(subprocess.check_output(["ip", "-j", "route", "get", address]))
                check(
                    routes[0].get("dev") == self.interface and not routes[0].get("gateway"),
                    "Connect the approved Ethernet cable. No direct wired route.",
                )
            self.seen = time.monotonic()
            self.deadline = 0
            self.status, self.message = "connecting", ""
            self.stop.clear()
            self.feed = vision.Feed(source, None, publish=False)
            self.worker = threading.Thread(target=self.run, daemon=True)
            self.worker.start()

    def close(self):
        self.stop.set()

    def run(self):
        try:
            if self.feed.source == "replay":
                self.stream(vision.replay(self.stop))
            else:
                with g1.exclusive("camera"), tempfile.TemporaryDirectory(prefix="rgb-") as tmp:
                    self.connect(Path(tmp))
        except Exception as exc:
            self.message = (
                str(exc)
                if isinstance(exc, RuntimeError)
                else "Connection failed. Check the SSH terminal."
            )
        finally:
            self.feed = None
            self.status = "offline"

    def stream(self, frames):
        reader = threading.Thread(target=self.feed.run, args=(frames, self.stop), daemon=True)
        reader.start()
        start = time.monotonic()
        try:
            while not self.stop.wait(0.15):
                if self.feed.error:
                    raise RuntimeError(self.feed.error)
                if self.feed.frame:
                    self.status = self.feed.source
                    check(
                        time.monotonic() - self.feed.changed < 4,
                        "Camera stalled. Check the device.",
                    )
                else:
                    check(time.monotonic() - start < 15, "No frames. Check the camera.")
                if time.monotonic() - self.seen > 45:
                    break
                if self.deadline and time.monotonic() >= self.deadline:
                    self.message = "Camera time limit reached. Reconnect to continue."
                    break
        finally:
            self.stop.set()
            reader.join(2)

    def connect(self, tmp):
        ready = "/tmp/g1-camera-" + secrets.token_hex(16)
        ssh = [
            "ssh",
            "-F",
            "/dev/null",
            "-B",
            self.interface,
            "-S",
            str(tmp / "mux"),
            "-o",
            "StrictHostKeyChecking=yes",
            "-o",
            "NumberOfPasswordPrompts=1",
            "-o",
            "UpdateHostKeys=no",
            "-o",
            "ClearAllForwardings=yes",
            "-o",
            "ConnectTimeout=6",
            "-o",
            "ServerAliveInterval=5",
            "-o",
            "ServerAliveCountMax=3",
        ]
        client = ssh + ["-o", "BatchMode=yes", "-o", "ProxyCommand=false", "-T", self.host]
        cmd = shlex.join(["bash", "-c", PAUSE, "g1-camera", ready])
        terminal = subprocess.Popen(
            [
                "gnome-terminal",
                "--wait",
                "--title=G1 head camera",
                "--",
                "/usr/bin/python3",
                "-B",
                str(Path(__file__).with_name("access.py")),
                "connect",
                self.host,
                *ssh[1:],
                "-M",
                "-tt",
                self.host,
                cmd,
            ]
        )

        def remote(script):
            return subprocess.run(client + [script], capture_output=True, timeout=6).returncode

        try:
            until = time.monotonic() + 120
            while True:
                check(terminal.poll() is None, "SSH closed. Check credentials and camera service.")
                if (tmp / "mux").exists() and remote("test -d " + ready) == 0:
                    check(
                        not self.stop.is_set() and time.monotonic() - self.seen < 45,
                        "Login cancelled. The camera was not paused.",
                    )
                    check(
                        remote("mkdir -m 700 " + ready + "/go") == 0, "Camera reservation expired."
                    )
                    for _ in range(40):
                        if remote("test -d " + ready + "/live") == 0:
                            break
                        time.sleep(0.25)
                    else:
                        raise RuntimeError("Could not pause the camera service.")
                    break
                check(
                    time.monotonic() < until,
                    "Login expired. Close the G1 terminal before retrying.",
                )
                if self.stop.wait(0.5):
                    return
            self.deadline = time.monotonic() + 560
            check(
                remote(shlex.join(["python3", "-B", "-c", VERIFY])) == 0,
                "Expected a free RealSense color device on video4. Verify camera ownership.",
            )

            def frames():
                with subprocess.Popen(
                    client + ["timeout 570 python3 -B -u - 4"],
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                ) as p:
                    try:
                        p.stdin.write((vision.ROOT / "head_capture.py").read_bytes())
                        p.stdin.close()
                        while not self.stop.is_set():
                            yield vision.read_packet(p.stdout)
                    finally:
                        p.stdout.close()
                        if p.poll() is None:
                            p.terminate()

            self.stream(frames())
        finally:
            self.status = "restoring"
            if terminal.poll() is None and (tmp / "mux").exists():
                remote("rmdir " + ready + "/live")
            try:
                code = terminal.wait(timeout=8)
                if code:
                    self.message = (
                        "SSH ended unexpectedly. Verify the SONIC service before reconnecting."
                    )
            except subprocess.TimeoutExpired:
                self.message = (
                    "Check the G1 terminal. Finish restoration or close the login prompt."
                )
