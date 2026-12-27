"""Small CPU build of the pinned vendor source, separate from the Docker build."""

import difflib
import hashlib
import json
import shutil
import tempfile
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from offline_image import digest
from stage_guard import ENV, LOWER, stage
from vision import ROOT, check

WORK = ROOT / "runs/native"
LOCK = ROOT / "native-linux.json"
SAFETY = "envs/g1/utils/joint_safety.py"
FACTORY = "envs/g1/sim/simulator_factory.py"
PROCESSOR = "envs/g1/utils/state_processor.py"


def adapt(name, text):
    def sub(a, b):
        nonlocal text
        check(text.count(a) == 1, f"Unexpected dependency in {name}: {a}")
        text = text.replace(a, b)

    if name == LOWER:
        # This pinned policy uses torch only as an array wrapper and for two
        # unused clock features. Its actual 516 inputs never include the clock.
        sub("import torch\n", "")
        sub("self.gait_indices = torch.zeros((1), dtype=torch.float32)", "")
        start = text.index("        self.gait_indices = torch.remainder")
        end = text.index("        body_indices = ", start)
        text = text[:start] + text[end:]
        sub(
            "model = ort.InferenceSession(model_path)",
            """options = ort.SessionOptions()
        options.inter_op_num_threads = options.intra_op_num_threads = 1
        model = ort.InferenceSession(model_path, options, providers=["CPUExecutionProvider"])""",
        )
        sub("input_tensor.cpu().numpy()", "input_tensor")
        sub('torch.tensor(ort_outs[0], device="cpu")', "ort_outs[0]")
        sub("torch.from_numpy(self.obs_buffer).unsqueeze(0)", "self.obs_buffer[None, :]")
        start = text.index("        with torch.no_grad():")
        end = text.index("        # Transform action", start)
        text = (
            text[:start]
            + """        policy = self.policy_1 if np.linalg.norm(self.cmd) < 0.05 else self.policy_2
        self.action = policy(self.obs_tensor).squeeze()
        if self.action.shape != (15,) or not np.isfinite(self.action).all():
            raise RuntimeError("Invalid CPU policy action")

"""
            + text[end:]
        )
    if name == ENV:
        # This ROS node has no consumers in the hardware adapter.
        sub("from decoupled_wbc.control.utils.ros_utils import ROSManager\n", "")
        sub(
            '        # Initialize ROS 2 node\n        self.ros_manager = ROSManager(node_name="g1_env")\n        self.ros_node = self.ros_manager.node\n',
            "",
        )
    if name == PROCESSOR:
        start = text.index("            print(status, result)")
        end = text.index('        if self.config["ROBOT_TYPE"]', start)
        text = (
            text[:start]
            + """            if status != 0 or not isinstance(result, dict) or result.get("name") != "":
                raise RuntimeError("Existing or unknown motion mode. Lab operator must resolve ownership.")

"""
            + text[end:]
        )
    if name == FACTORY:
        sub("from decoupled_wbc.control.envs.g1.sim.base_sim import BaseSimulator", "")
        sub(
            "        simulator_type = ",
            '        raise RuntimeError("Use isolated native simulation")\n        simulator_type = ',
        )
    if name == SAFETY:
        sub("from decoupled_wbc.data.viz.rerun_viz import RerunViz", "")
        sub(
            "        self.enable_viz = enable_viz",
            '        if enable_viz:\n            raise RuntimeError("No vendor visualization in native mode")\n        self.enable_viz = enable_viz',
        )
    compile(text, name, "exec")
    return text


def build():
    import laptop

    check(digest(laptop.ARCHIVE) == laptop.SHA, "Damaged controller archive")
    sources = sorted(ROOT.glob("*.py")) + [LOCK]
    system0 = ROOT / "system0.py"
    if not system0.exists():
        sources.append(ROOT.parent / "scripts/system0.py")
    signature = hashlib.sha256(
        json.dumps({p.name: digest(p) for p in sources}, sort_keys=True).encode()
    ).hexdigest()
    base = WORK / signature[:16]
    WORK.mkdir(parents=True, exist_ok=True)
    if not base.exists():
        with tempfile.TemporaryDirectory(dir=WORK) as tmp:
            folder = Path(tmp)
            with zipfile.ZipFile(laptop.ARCHIVE) as archive:
                archive.extractall(folder / "original")
            dest = folder / "cpu"
            stage(folder / "original", dest)
            check(not (dest / "MISSING_ASSETS.txt").exists(), "Incomplete pinned vendor tree")
            with (dest / "REVIEW.diff").open("a") as log:
                for name in (LOWER, ENV, SAFETY, FACTORY, PROCESSOR):
                    path = dest / "decoupled_wbc/control" / name
                    source = path.read_text()
                    result = adapt(name, source)
                    path.write_text(result)
                    log.writelines(
                        difflib.unified_diff(
                            source.splitlines(True), result.splitlines(True), name, "cpu/" + name
                        )
                    )
            (folder / "files.json").write_text(json.dumps(inventory(folder)))
            folder.rename(base)
    check(
        inventory(base) == json.loads((base / "files.json").read_text()),
        "Native build changed. Use a fresh checkout.",
    )
    return base


def inventory(base):
    return {
        str(p.relative_to(base)): digest(p)
        for d in ("original", "cpu")
        for p in (base / d).rglob("*")
        if p.is_file() and "__pycache__" not in p.parts
    }


def install():
    import linux_tools

    packages = json.loads(LOCK.read_text())
    dest = WORK / ("python-" + digest(LOCK)[:16])
    exe = dest / "python/bin/python3.10"
    if dest.exists():
        check(exe.is_file(), "Incomplete private Python")
        return exe
    WORK.mkdir(parents=True, exist_ok=True)
    check(
        shutil.disk_usage(WORK).free > 2_000_000_000,
        "Allow 2 GB free for native installation, or use --lite",
    )

    def fetch_item(key):
        url, sha = packages[key]
        return key, linux_tools.fetch(WORK / "packages" / url.split("/")[-1], url, sha)

    with ThreadPoolExecutor(max_workers=4) as pool:
        paths = dict(pool.map(fetch_item, packages))
    import mcp_runtime

    mcp_runtime.unpack(paths, dest, version="3.10")
    return exe
