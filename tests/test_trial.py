"""Check the live runner without starting Codex or the simulator."""

from contextlib import nullcontext
from pathlib import Path
from unittest.mock import Mock

import pytest

from unitree_g1_mcp.contracts import ACTION_NOTE_GUIDE


@pytest.mark.parametrize("scene", ["bottle", "dial", "drawer", "navigation"])
@pytest.mark.parametrize("notes", [False, True])
def test_trial_limits_and_recovery(monkeypatch, tmp_path, scene, notes):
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
    trial.attempt(tmp_path, scene, action_notes=notes)
    timing = {"record_timing": True} if notes else {}
    simulator.assert_called_once_with(max_motions=100, scene=scene, **timing)
    run.assert_called_once()
    assert run.call_args.kwargs["timeout"] == 660
    prompt = run.call_args.args[0][-1]
    assert "100 simulated movement commands and 660 seconds" in prompt
    assert "recovery instructions" in prompt
    assert "inspect_experience" not in prompt
    assert ("action_note" in prompt) == notes
    assert (ACTION_NOTE_GUIDE in prompt) == notes
    if notes:
        assert "every visual claim" in prompt
        for camera in ("HEAD (head camera)", "LEFT (left wrist)", "RIGHT (right wrist)"):
            assert camera in prompt
        assert "sensor reading" in prompt and "estimated hand travel" in prompt
    caption = {"action_notes": True} if notes else {}
    trial.channel.assert_called_once_with(8771, experience=None, **caption)
