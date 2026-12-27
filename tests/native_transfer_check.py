"""Offline actuator and loopback checks. No Codex, physical camera or robot.

This is a fixed test input for contact dynamics, not a demonstration of agent
success. It runs outside the deployment kit and is never read by a live session.
"""

import sys
from pathlib import Path


def check_operator_link():
    """Exercise the Linux operator client with a private fake peer and replay photo."""
    import tempfile
    import time
    from concurrent.futures import ThreadPoolExecutor
    from unittest.mock import patch

    import native_link
    from native_engine import configuration
    from task_guard import PROTOCOL
    from tasks import packet
    from vision import ROOT, Feed, check

    cfg = configuration("sim", True)
    with (
        tempfile.TemporaryDirectory() as tmp,
        patch.object(native_link, "endpoint", return_value=Path(tmp) / "test.sock"),
        native_link.listener() as server,
        ThreadPoolExecutor(max_workers=1) as pool,
    ):
        driver = native_link.NativeGear("sim", Path(tmp))
        link = native_link.Link(server, cfg.to_dict())
        try:
            feed = Feed("replay", Path(tmp))
            photos = sorted((ROOT / "frames").glob("*.jpg"))
            feed.accept(0, photos[0].read_bytes())
            driver.head_frame()
            start = pool.submit(driver.connect)
            end = time.monotonic() + 30
            while not start.done():
                check(time.monotonic() < end, "Missing client handshake")
                link.poll()
                time.sleep(0.001)
            start.result()
            # A real camera keeps publishing while Pinocchio loads its model.
            # Leave the production freshness rules intact and supply the next frame.
            feed.accept(0, photos[1].read_bytes())
            now = time.monotonic()
            guard = dict(
                protocol=PROTOCOL,
                mode="sim",
                epoch="f" * 32,
                ready=True,
                fault=None,
                time=now,
                applied=[0.0] * 3,
            )
            state = dict(
                q=[0.0] * 43,
                dq=[0.0] * 43,
                action=[0.0] * 43,
                floating_base_pose=[0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0],
                g1_guard=guard,
            )
            link.report(dict(stamp=now, active=True, healthy=True, state=state))
            while native_link.STATE not in driver.latest and not driver.error:
                check(time.monotonic() - now < 0.1, "Controller response late")
                time.sleep(0.001)
            driver.arm()
            check(driver.seq == 2, "Operator did not read the fresh camera frame")
            request = packet(driver, "check", "a" * 32, 0, "begin")
            driver.send(request)
            check(link.poll() == request, "Operator request changed")
            link.close()
            driver.thread.join(1)
            check(driver.error and not driver.thread.is_alive(), "Lost peer was not detected")
            print("Linux task client, replay and lost connection passed")
        finally:
            driver.close()
            link.close()


def test_physics(base, *, render_only=False, rehearsal=None):
    from can_benchmark import Rig
    from can_sim import Arena
    from live_motion import Arm
    from native_engine import PhysicsPolicy
    from vision import check

    vendor = base / "original"
    sign = rehearsal.sign if rehearsal else 1
    page_y = (-0.020 if rehearsal else -0.044) * sign
    scene = Arena(
        vendor,
        dict(page=[0.378, page_y], z=0.762, height=0.122, radius=0.033),
        [0.344, 0.167 * sign],
        rehearsal=rehearsal,
    )
    if rehearsal:
        print(rehearsal.label, scene.m.nu, "motors", flush=True)
        check(scene.m.nu == (29 if rehearsal.missing == "arm" else 36), "Unexpected motor count")
        check(rehearsal.removed.isdisjoint(scene.driver.names), "Absent motor in controller")
        for i in range(scene.m.njnt):
            check(scene.m.joint(i).name not in rehearsal.removed, "Absent joint in physics")
        check(abs(0.167 * sign - page_y) > 0.1485 + 0.033, "Can must start off the paper")
    check(isinstance(scene.gear, PhysicsPolicy), "Expected native CPU simulation")
    if render_only:
        import mujoco as mj

        with mj.Renderer(scene.m, 450, 800) as renderer:
            frame = scene.render(renderer)
            check(frame.shape == (450, 800, 3) and frame.std() > 1, "Invalid simulated head RGB")
        print("Rendered a simulated RGB head frame")
        return
    robot = Rig(scene, None)
    robot.run("check")
    arm = Arm(vendor, robot, scene.state(), 0.5)
    peak = 0
    clear = 0
    supported = None
    # The shorter fixture exercises the changed reach. A higher approach clears
    # the table on the asymmetric body. Never export these steps to the kit.
    descent = -2 if rehearsal and rehearsal.missing == "arm" else -5
    contact = (1, -3, 0) if sign < 0 else (0, -2, 0)
    carry = [(0, -8, 0)] if rehearsal else [(2, -7, 0), (0, -7, 0)]
    for step in [
        "present",
        (6, 0, -5),
        (1, 0, -7),
        (3, -4, descent),
        (-1, -7, 0),
        (1, -5, 0),
        contact,
        "grasp",
        (0, 0, 7),
        (0, -8, 0),
        (0, -8, 0),
        *carry,
        (0, 0, -7),
        "release",
        (-1, 7, 0),
        (-2, 7, 0),
        (-1, 7, 1),
        (-1, 7, 2),
    ]:
        verb, args = (step, []) if isinstance(step, str) else ("nudge", list(step))
        if verb == "nudge":
            args[1] *= sign
        path = arm.plan(scene.state(), verb, args)
        if rehearsal:
            check(
                all(
                    n.startswith(rehearsal.side + "_") or abs(target - initial) < 1e-9
                    for n, target, initial in zip(
                        robot.upper_names, path.end, scene.base, strict=True
                    )
                ),
                "Inactive arm reference changed",
            )
        if verb == "release":
            supported = scene.contacts()[3]
        robot.run("live", path)
        for _ in range(70):
            scene.advance(path.end)
        arm.accept(path, scene.state())
        if verb == "nudge" and arm.closed:
            _, digits, _, support, _, _ = scene.contacts()
            if args[2] >= 0:
                check(
                    "thumb" in digits and digits.intersection({"index", "middle"}) and not support,
                    "Lost grasp during lift or carry",
                )
        peak = max(peak, scene.d.body("can").xpos[2] - 0.762 - 0.061)
    for _ in range(155):
        scene.advance()
        feet, digits, other, support, _, _ = scene.contacts()
        obj = scene.d.body("can")
        if len(feet) == 2 and support and not digits and not other and obj.xmat[8] > 0.995:
            clear += 1
    x, y, _ = obj.xpos
    margin = min(0.097 - 0.033 - abs(x - 0.378), 0.1405 - 0.033 - abs(y - page_y))
    print(
        "Fixed simulation only. Peak lift (mm)",
        round(peak * 1000, 1),
        "support before release",
        supported,
        "inside margin (mm)",
        round(margin * 1000, 1),
        "clear steps",
        clear,
        flush=True,
    )
    check(
        peak > 0.012 and supported and margin > 0 and clear == 155,
        f"Fixed simulation did not complete, {peak=}, {supported=}, {margin=}, {clear=}",
    )


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "monday"))
    from native_worker import activate

    tree = Path(sys.argv[1]).resolve(strict=True)
    activate(tree)
    mode = sys.argv[2] if len(sys.argv) > 2 else "transfer"
    # Surface the failing step in public CI annotations even when raw logs require login.
    import traceback

    def show_problem(kind, value, tb):
        frame = traceback.extract_tb(tb)[-1]
        print(
            f"::error::{mode} failed in {Path(frame.filename).name} line {frame.lineno} - {kind.__name__} {str(value).splitlines()[0][:200] if str(value) else ''}",
            flush=True,
        )
        sys.__excepthook__(kind, value, tb)

    sys.excepthook = show_problem
    if mode == "link":
        check_operator_link()
    elif mode == "one-arm":
        from one_arm import Rehearsal

        for missing in ("arm", "hand"):
            for side in ("left", "right"):
                test_physics(tree, rehearsal=Rehearsal(side, missing))
    elif mode in ("render", "transfer"):
        test_physics(tree, render_only=mode == "render")
    else:
        raise ValueError(mode)
