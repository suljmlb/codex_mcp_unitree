"""Trusted launcher. Only the public MCP stream crosses into the Codex profile."""

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
from contextlib import contextmanager
from pathlib import Path

from unitree_g1_mcp import grasp

ROOT = Path(__file__).resolve().parents[1]


def actor_profile(folder, cli):
    # The model provider requires HTTPS. The simulator always uses a different port.
    parents = " ".join(f"(literal {json.dumps(str(p))})" for p in folder.parents)
    # The Mac CLI exposes MCP discovery/calls through this bundled JS runtime.
    # Its subprocess inherits this sandbox, including the project and network denials.
    host = Path(cli).resolve().parents[3] / "bin" / "codex-code-mode-host"
    return f"""(version 1)
(allow default)
(deny network* mach-priv-task-port process-exec)
(allow process-exec (literal {json.dumps(str(Path(cli).resolve()))}) (literal "/usr/bin/nc") (literal {json.dumps(str(host.resolve()))}))
(allow network-outbound (remote tcp "*:443") (remote unix-socket (path {json.dumps(str(folder / "mcp.sock"))})))
(allow network-outbound (remote unix-socket (path "/private/var/run/mDNSResponder")))
(deny file-read* file-write* (subpath "/Users") (subpath "/Volumes") (subpath "/private/tmp") (subpath "/private/var/folders"))
(allow file-read-metadata {parents})
(allow file-read* (subpath {json.dumps(str(Path(cli).resolve().parent))}))
(allow file-read* file-write* (subpath {json.dumps(str(folder))}))
"""


def denied_checks(profile, port):
    """Exercise actual OS denials, with the same policy as the actor."""
    # nc is the only helper executable needed in addition to Codex. A disposable
    # copy of the check profile permits cat solely to probe a nonsecret canary.
    check = profile + '(allow process-exec (literal "/bin/cat"))\n'

    def probe(*args):
        return subprocess.run(
            ["/usr/bin/sandbox-exec", "-p", check, *args], input=b"", capture_output=True, timeout=5
        )

    for path in (ROOT / "pyproject.toml", ROOT / "runs" / f"{port}.json"):
        if not path.is_file():
            raise RuntimeError("Expected a supervised v0.2 simulator")
        # Test only a harmless sibling canary for the directory housing secrets.
        canary = path if path.name == "pyproject.toml" else path.parent / "isolation-canary"
        if not canary.exists():
            raise RuntimeError("Missing denial test fixture")
        result = probe("/bin/cat", str(canary))
        if result.returncode == 0 or b"Operation not permitted" not in result.stderr:
            raise RuntimeError("Actor file denial could not be verified")
    result = probe("/usr/bin/nc", "-z", "-v", "-w", "1", "127.0.0.1", str(port))
    if result.returncode == 0 or b"Operation not permitted" not in result.stderr:
        raise RuntimeError("Actor loopback denial could not be verified")


@contextmanager
def channel(
    port,
    *,
    sensors_only=False,
    experience=None,
    action_notes=False,
    condition=None,
    grasp_only=False,
    whole_body=False,
):
    cli = shutil.which("codex")
    if not cli:
        raise RuntimeError("Codex CLI not found")
    with tempfile.TemporaryDirectory(prefix="g1-", dir="/private/tmp") as tmp:
        folder = Path(tmp)
        address = folder / "mcp.sock"
        profile = actor_profile(folder, cli)
        denied_checks(profile, port)
        identity = json.loads((ROOT / "runs" / f"{port}.json").read_bytes())
        if identity.get("profile") != grasp.profile(condition, grasp_only, whole_body):
            raise RuntimeError("Simulator and requested sensor profile differ")
        # Bind before any interactive login delay. The trusted bridge alone
        # gets this pin and checks it on every HTTP request, including the first.
        bridge_env = dict(os.environ, G1_PRIVATE_RUN=identity["run"])
        env = {
            "PATH": "/usr/bin:/bin:/usr/sbin",
            "TMPDIR": str(folder / "tmp"),
            "HOME": str(folder),
            "CODEX_HOME": str(folder / "profile"),
        }
        (folder / "profile").mkdir()
        (folder / "tmp").mkdir()
        for key in ("TERM", "COLORTERM", "LANG", "LC_ALL"):
            if key in os.environ:
                env[key] = os.environ[key]
        prefix = ["/usr/bin/sandbox-exec", "-p", profile, cli]
        command = [sys.executable, "-m", "unitree_g1_mcp", "--sim-port", str(port)]
        if condition:
            command.extend(["--dex3-condition", condition])
        if whole_body:
            command.append("--whole-body")
        if grasp_only:
            command.append("--grasp-only")
        if sensors_only:
            command.append("--sensors-only")
        if action_notes:
            command.append("--action-notes")
        if experience is not None:
            command.extend(["--experience", experience])
        with relay_stream(address, command, bridge_env) as args:
            yield folder, env, prefix, args


@contextmanager
def relay_stream(address, command, env):
    """Forward one connection to a trusted stdio process outside the actor."""
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as listener:
        listener.bind(str(address))
        listener.listen(1)
        listener.settimeout(0.2)
        finished = threading.Event()

        def relay():
            while not finished.is_set():
                try:
                    conn, _ = listener.accept()
                except TimeoutError:
                    continue
                with conn:
                    with subprocess.Popen(
                        command, stdin=conn, stdout=conn, cwd=ROOT, env=env
                    ) as proc:
                        while proc.poll() is None:
                            if finished.wait(0.2):
                                try:
                                    conn.shutdown(socket.SHUT_RDWR)
                                except OSError:
                                    pass
                                try:
                                    proc.wait(5)
                                except subprocess.TimeoutExpired:
                                    proc.terminate()
                                return
                    return

        thread = threading.Thread(target=relay, daemon=True)
        thread.start()
        try:
            yield ["-U", str(address)]
        finally:
            finished.set()
            thread.join(7)
