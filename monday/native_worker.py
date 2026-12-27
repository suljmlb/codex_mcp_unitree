"""Private interpreter entry point. Only the controller command can create a G1Env."""

import os
import sys
from pathlib import Path


def activate(base):
    for key in (
        "OPENBLAS_NUM_THREADS",
        "OMP_NUM_THREADS",
        "MKL_NUM_THREADS",
        "VECLIB_MAXIMUM_THREADS",
    ):
        os.environ[key] = "1"
    os.environ["G1_NATIVE_TREE"] = str(base)
    sys.path[:0] = [
        str(Path(__file__).resolve().parent),
        str(base / "cpu"),
        str(base / "original/external_dependencies/unitree_sdk2_python"),
    ]
    import decoupled_wbc
    from vision import check

    check(
        Path(decoupled_wbc.__file__).resolve().is_relative_to(base / "cpu"), "Wrong policy source"
    )


def main():
    base = Path(sys.argv[1]).resolve(strict=True)
    mode = sys.argv[2]
    activate(base)
    from native_stage import WORK
    from vision import check

    check(base.parent == WORK, "Use the native launcher")
    if mode == "sim":
        from native_check import simulate

        simulate(base)
    elif mode == "probe":
        from probe import probe

        interface, setup, path = sys.argv[3:]
        probe(interface, Path(path), body_only=setup == "body", require_imu=True)
    elif mode == "virtual":
        from live_sim import serve
        from vision import ROOT

        serve(base / "original", ROOT / "runs")
    elif mode == "menu":
        import g1

        print("Native CPU • L signs in to Codex. Keep controller and tasks in separate terminals.")
        g1.main(["menu"])
    elif mode in ("controller", "tasks"):
        import native_operator

        native_operator.start(base, mode)
    else:
        raise ValueError("Unknown native mode")


if __name__ == "__main__":
    os.umask(0o077)
    main()
