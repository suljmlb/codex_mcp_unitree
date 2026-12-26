"""Single public boundary for discovery, validation, responses and errors."""

import asyncio
import base64
import json

from mcp import types
from mcp.server.lowlevel import Server

from .contracts import ACTION_NOTE, ALL_READS, INSTRUCTIONS, MOTIONS, catalog
from .observations import Blocked
from .session import Session, token

ERRORS = {
    "busy",
    "episode_ended",
    "episode_changed",
    "camera_unavailable",
    "audit_unavailable",
    "stale_observation",
    "outcome_unknown",
    "operator_required",
    "recording_unavailable",
    "controller_unavailable",
    "sensor_unavailable",
    "history_unavailable",
    "unknown_handle",
    "simulator_unavailable",
    "unsupported_episode",
    "motion_limit_reached",
    "stop_unconfirmed",
    "invalid_arguments",
    "unavailable",
    "timeout",
}


def result(data, views=None, error=False):
    blocks = [
        types.TextContent(
            type="text", text=json.dumps(data, allow_nan=False, separators=(",", ":"))
        )
    ]
    for name, blob in (views or {}).items():
        label = "Previous episode · " if data.get("source") == "experience" else ""
        title = (
            f"Hand reference · {name}"
            if data.get("source") == "hand_reference"
            else f"{label}{name} RGB · {data['image_time_s']} s"
        )
        blocks.append(types.TextContent(type="text", text=title))
        blocks.append(
            types.ImageContent(
                type="image", mimeType="image/jpeg", data=base64.b64encode(blob).decode("ascii")
            )
        )
    return types.CallToolResult(content=blocks, isError=error)


async def call(session: Session, name, arguments):
    request_id = token()
    audit = session.audit
    meta = dict(request_id=request_id, episode_token=session.episode, schema_version=1)
    code = "unavailable"
    try:
        try:
            if name not in session.tools:
                raise KeyError()
            # Only the audit gets the caption. The underlying motion schema,
            # control payload, response and export all use the original arguments.
            caption = {}
            if session.action_notes and name in MOTIONS:
                arguments = dict(arguments)
                note = ACTION_NOTE.validate_python(arguments.pop("action_note"))
                if not note.strip() or not note.isprintable():
                    raise ValueError()
                caption["action_note"] = note.strip()
            args = session.registry[name][0].model_validate(arguments)
        except (KeyError, ValueError, TypeError):
            # Do not save arbitrary rejected strings or echo validation exceptions.
            audit.write("rejected", **meta, tool=name if name in session.tools else None)
            raise Blocked("invalid_arguments") from None
        try:
            audit.write("request", **meta, tool=name, arguments=args.model_dump(), **caption)
        except Blocked:
            if name != "stop":
                raise
        # The supervised physical transfer can include human review, a
        # 52-second bounded stream and a final head image.
        async with asyncio.timeout(getattr(session, "call_timeout", 48)):
            data, views = await session.execute(name, args, request_id)
        data.update(meta)
        if views:
            data["image_order"] = list(views)
        try:
            audit.write("response", views=views, data=data)
        except Blocked:
            if name != "stop":
                raise
            data["audit"] = "unavailable"
        return result(data, views)
    except asyncio.CancelledError:
        session.live = None
        try:
            audit.write("cancelled", **meta)
        except Blocked:
            pass
        raise
    except Blocked as exc:
        if str(exc) in ERRORS:
            code = str(exc)
    except TimeoutError:
        code = "timeout"
    except Exception:
        pass
    receipt = session.receipt
    if code not in {"busy", "invalid_arguments", "unknown_handle", "stale_observation"}:
        session.live = None
    error = dict(**meta, error=code, action_submitted=False)
    if receipt and receipt["id"] == request_id:
        error.update(action=receipt, action_submitted=True)
    if session.uncertain and code != "busy":
        error["operator_required"] = True
    if session.ended:
        error["ended"] = True
    try:
        audit.write("error", data=error)
    except Blocked:
        error["audit"] = "unavailable"
    return result(error, error=True)


def build(session):
    instructions = (
        "Read-only sensor check. Use get_task and observe. Motion is disabled."
        if set(session.tools) <= ALL_READS
        else INSTRUCTIONS
    )
    if session.whole_body and instructions == INSTRUCTIONS:
        instructions = INSTRUCTIONS.replace("all three images", "the head image")
    if session.grasp_only and "set_hand" in session.tools:
        instructions = (
            "Simulated Dex3 grasp. Read get_task, then observe. Use the latest "
            "observation ID to set the right hand once. The lift test ends automatically."
        )
    instructions = getattr(session, "instructions", instructions)
    app = Server(
        getattr(session, "server_name", "unitree-g1-sim"),
        version="0.4.0",
        instructions=instructions,
    )
    tools = [
        tool
        for tool in catalog(registry=session.registry, action_notes=session.action_notes)
        if tool.name in session.tools
    ]
    try:
        session.audit.write(
            "start",
            episode_token=session.episode,
            instructions=instructions,
            tools=[t.model_dump(mode="json", exclude_none=True) for t in tools],
        )
    except Blocked:
        pass  # Still discoverable, and Stop must stay usable.

    @app.list_tools()
    async def list_tools():
        return tools

    @app.call_tool(validate_input=False)
    async def run(name, arguments):
        # Validate strictly here instead of returning SDK validation strings with input values.
        return await call(session, name, arguments)

    return app
