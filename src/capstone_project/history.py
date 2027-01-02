""" Rolling summarisation: which messages of a Claude conversation to fold into a summary, and
what the shorter history looks like. No API calls here: llm.py asks the model for the summary.

A turn starts at a user message that holds no tool result. Cutting only there keeps every
tool_use together with its tool_result, which the API requires. """

import json
from typing import Any

from capstone_project import config, prompts

Message = Any  # the SDK's MessageParam: a role and a list of blocks
THINKING = ("thinking", "redacted_thinking")


def _as_dict(block: Any) -> dict[str, Any]:
    """ A block as a dict: the SDK's objects in a live conversation, dicts after a restart. """
    return block if isinstance(block, dict) else block.model_dump(mode="json", exclude_none=True)


def _blocks(message: Message) -> list[dict[str, Any]]:
    return [_as_dict(block) for block in message["content"]]


def cut_point(messages: list[Message]) -> int | None:
    """ The index of the first message to keep word for word, or None: nothing to summarise yet.
    Due when there are many turns, or when fewer turns are very long. Either way several turns
    go at once, so a summary is not rewritten on every message. """
    starts = [
        i for i, m in enumerate(messages)
        if m["role"] == "user" and all(b["type"] != "tool_result" for b in _blocks(m))
    ]
    due = len(starts) > config.SUMMARY_AFTER_TURNS
    if not due and len(starts) >= config.SUMMARY_KEEP_TURNS + config.SUMMARY_MIN_TURNS:
        size = sum(len(json.dumps(_blocks(m))) for m in messages)
        due = size > config.SUMMARY_AFTER_CHARS
    return starts[-config.SUMMARY_KEEP_TURNS] if due else None


def transcript(messages: list[Message]) -> str:
    """ The messages as plain text for the summariser. An earlier summary is one of the text
    blocks, so it is folded into the new one. Long tool results are cut: the data is stored, and
    the agent can read it again with its tools. """
    lines: list[str] = []
    for message in messages:
        speaker = "TRAVELLER" if message["role"] == "user" else "ASSISTANT"
        for block in _blocks(message):
            if block["type"] == "text":
                lines.append(f"{speaker}: {block['text']}")
            elif block["type"] in ("tool_use", "server_tool_use"):
                lines.append(f"TOOL CALL {block['name']}: {json.dumps(block['input'])}")
            elif block["type"] == "tool_result":
                lines.append(f"TOOL RESULT: {str(block['content'])[:config.SUMMARY_RESULT_CHARS]}")
    return "\n".join(lines)


def compacted(summary: str, recent: list[Message]) -> list[Message]:
    """ The new history: the summary at the top of the first kept message, then the recent turns.
    Their thinking blocks are dropped: each is tied to the history before it, which has changed,
    and the API rejects it otherwise. """
    kept: list[Message] = []
    for message in recent:
        content = [b for b in message["content"] if _as_dict(b)["type"] not in THINKING]
        if content:
            kept.append({"role": message["role"], "content": content})
    block = {"type": "text", "text": prompts.SUMMARY_BLOCK.format(summary=summary)}
    kept[0] = {"role": "user", "content": [block, *kept[0]["content"]]}
    return kept
