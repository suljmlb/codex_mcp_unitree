"""Check the live runner without starting Codex or the simulator."""

from contextlib import nullcontext
from pathlib import Path
from unittest.mock import Mock

import pytest


@pytest.mark.parametrize(
    "scene,limit", [("bottle", 40), ("dial", 30), ("drawer", 60), ("navigation", 70)]
)
def test_trial_limits_and_recovery(monkeypatch, tmp_path, scene, limit):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    import trial

    viewer = Mock()
    viewer.get.return_value.json.return_value = {"busy": False, "sequence": 0, "completion": None}
    simulator = Mock(return_value=nullcontext((8771, viewer, tmp_path)))
    monkeypatch.setattr(trial, "simulator", simulator)
    prefix = ["sandbox", "-p", "profile", "codex"]
    channel = nullcontext((tmp_path, {}, prefix, [str(tmp_path / "mcp.sock")]))
    monkeypatch.setattr(trial, "channel", Mock(return_value=channel))
    monkeypatch.setattr(trial, "account_profile", Mock(return_value="test"))
    monkeypatch.setattr(trial, "denied_checks", Mock())
    run = Mock(return_value=Mock(returncode=0, stdout=""))
    monkeypatch.setattr(trial.subprocess, "run", run)
    trial.attempt(tmp_path, scene)
    simulator.assert_called_once_with(max_motions=limit, scene=scene)
    run.assert_called_once()
    assert run.call_args.kwargs["timeout"] == 660
    prompt = run.call_args.args[0][-1]
    assert f"{limit} simulated movement commands and 660 seconds" in prompt
    assert "recovery instructions" in prompt
