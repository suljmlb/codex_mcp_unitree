"""Read Unitree body telemetry only. Run in the private native interpreter."""

import json
import math
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "monday"))
from gear_ros import orientation
from native_worker import activate


def sample(msg):
    q = [round(math.degrees(msg.motor_state[i].q), 5) for i in range(29)]
    if not all(math.isfinite(x) and abs(x) <= 360 for x in q):
        raise ValueError("Invalid joint reading")
    tilt = orientation([0, 0, 0, *msg.imu_state.quaternion])[1]
    return dict(
        actual=q,
        tilt=round(tilt, 4),
        tick=int(msg.tick),
        mode=int(msg.mode_machine),
        pr=int(msg.mode_pr),
        received=time.monotonic(),
    )


def listen(tree, interface):
    activate(tree)
    from unitree_sdk2py.core.channel import ChannelFactoryInitialize, ChannelSubscriber
    from unitree_sdk2py.idl.unitree_hg.msg.dds_ import LowState_

    ChannelFactoryInitialize(0, interface)
    reader = ChannelSubscriber("rt/lowstate", LowState_)
    latest = None

    def accept(msg):
        nonlocal latest
        latest = msg

    reader.Init(accept, 1)
    last = None
    try:
        while True:
            time.sleep(0.02)
            msg = latest
            if msg is not None and msg.tick != last:
                last = msg.tick
                try:
                    print(json.dumps(sample(msg), allow_nan=False), flush=True)
                except (
                    ValueError,
                    AttributeError,
                    IndexError,
                    TypeError,
                    RuntimeError,
                    OverflowError,
                ):
                    continue
    finally:
        reader.Close()


if __name__ == "__main__":
    listen(Path(sys.argv[1]), sys.argv[2])
