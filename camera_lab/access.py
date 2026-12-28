"""Ubuntu session keyring for a verified camera SSH account."""

import getpass
import os
import sys

import gi

gi.require_version("Secret", "1")
from gi.repository import Secret  # noqa: E402

SCHEMA = Secret.Schema.new(
    "org.unitree.CameraLab",
    Secret.SchemaFlags.NONE,
    {"account": Secret.SchemaAttributeType.STRING},
)


def lookup(host):
    return Secret.password_lookup_sync(SCHEMA, {"account": host}, None)


def connect(host, args):
    # Called only by the local GNOME terminal. SSH verifies the pinned host key.
    # Prompt once per stage and never log the child or repeat a failed password.
    secret = lookup(host)
    if not secret:
        os.execvp("ssh", ["ssh", *args])
    import pexpect

    proc = pexpect.spawn(
        "/usr/bin/ssh",
        args,
        encoding="utf-8",
        codec_errors="replace",
        echo=False,
        env=dict(os.environ, LC_ALL="C"),
        timeout=22,
    )
    try:
        prompts = [
            host + "'s password:",
            "G1 camera sudo password:",
            "Head RGB is reserved",
            pexpect.EOF,
        ]
        used = set()
        while True:
            step = proc.expect_exact(prompts)
            if step == 3:
                break
            if step == 2:
                print("Head RGB is reserved. Press Enter to disconnect.", flush=True)
                proc.interact(escape_character=None)
                break
            if step in used:
                raise RuntimeError("Camera authentication failed.")
            used.add(step)
            proc.sendline(secret)
        proc.close()
        return proc.exitstatus if proc.exitstatus is not None else 1
    except (pexpect.ExceptionPexpect, RuntimeError):
        print("Connection interrupted. Check the camera service.", flush=True)
        return 1
    finally:
        if proc.isalive():
            proc.close(force=True)


if __name__ == "__main__":
    action, host = sys.argv[1:3]
    attr = {"account": host}
    if action == "remember":
        password = getpass.getpass("Camera account password for this Ubuntu session: ")
        if not password or not Secret.password_store_sync(
            SCHEMA, attr, Secret.COLLECTION_SESSION, "G1 camera (current login)", password, None
        ):
            sys.exit("Could not use the session keyring.")
        print("Session keyring ready." if lookup(host) == password else "Keyring check failed.")
    elif action == "forget":
        Secret.password_clear_sync(SCHEMA, attr, None)
    elif action == "connect":
        sys.exit(connect(host, sys.argv[3:]))
    else:
        sys.exit("Use remember or forget with the SSH account.")
