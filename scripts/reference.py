"""Export only the reviewed MCP registry and the public agent instructions."""

import json
from pathlib import Path

from unitree_g1_mcp.contracts import INSTRUCTIONS, REPOSITION, SHARED_GUIDE, catalog

DOCS = Path(__file__).resolve().parents[1] / "docs"


def render():
    tools = catalog(experience=True)
    schema = (
        json.dumps(
            [t.model_dump(mode="json", exclude_none=True) for t in tools],
            indent=2,
            ensure_ascii=False,
        )
        + "\n"
    )
    lines = [
        "# G1 operating guide",
        "",
        INSTRUCTIONS,
        "",
        SHARED_GUIDE,
        "",
        "## Bottle transfer, dial rotation and drawer storage",
        "",
        REPOSITION,
        "",
        "For [countertop transfer](../src/unitree_g1_mcp/guidelines/bottle.txt), "
        "take short steps with the bottle held close if the target is beyond reach and "
        "clearance allows. Check fresh RGB views after each step. Place with feet planted.",
        "",
        "For [drawer storage](../src/unitree_g1_mcp/guidelines/drawer.txt), keep your feet still "
        "while holding the tin or handle. If the tray is out of reach, return the tin to its "
        "original pickup location and release it before adjusting your stance. "
        "Keep your feet still while engaged with the [dial](../src/unitree_g1_mcp/guidelines/dial.txt).",
        "",
        "## Bottle navigation",
        "",
        "Follow the [navigation instructions](../src/unitree_g1_mcp/guidelines/navigation.txt) "
        "from `get_task`. Keep the bottle close with the gripper closed during travel. "
        "Never use `neutral_pose` while carrying it.",
        "",
        "## Using the readings",
        "",
        "Check the head view for the wider scene. The two wrist views show the area near each gripper. "
        "All three images are RGB, ordered head, left wrist, right wrist. No depth or force channel is available. "
        "If a view is missing, use `view_camera` for that same live ID. If feedback remains incomplete, stop.",
        "",
        "Use `observe` after a stale ID or missing frame. Use only a new live observation to authorize movement. "
        "If an action reports `failed` or `stopped`, inspect its measured effects. If it reports `unknown`, "
        "stop and ask the operator to reconcile the run. Do not replay the request. "
        "An operator owns recording. A claim ends the episode even if it is mistaken.",
        "",
        "History saves a checkpoint after a cumulative change of 4° in a joint, 6 mm in a jaw gap, "
        "5 cm in position or 6° in heading. Search by words such as `gripper` or `right_wrist_pitch`. "
        "Use an empty query for all rows. Advance offset by 12 for the next page.",
        "",
        "## Tools",
        "",
        "Use only the tools available in the current session. A sensor check omits every action tool.",
        "Only sessions with a selected prior excerpt offer `inspect_experience`. Read the numbered "
        "observations listed in `get_task` before taking a fresh live observation. Previous images "
        "and measurements describe a different episode.",
        "",
    ]
    for tool in tools:
        spec = tool.inputSchema
        fields = [k if k in spec.get("required", []) else k + "?" for k in spec["properties"]]
        lines.append(f"- **`{tool.name}({', '.join(fields)})`** {tool.description}")
    lines.extend(
        ["", "A question mark marks an optional argument. [Full input schemas](tools.json)", ""]
    )
    return {"tools.json": schema, "agent.md": "\n".join(lines)}


if __name__ == "__main__":
    for name, text in render().items():
        (DOCS / name).write_text(text)
