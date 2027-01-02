
""" AI access layer of the agent: only module that imports a provider SDK. The interface the loop uses, one adapter per provider, make_model() and explain(). Tests use a scripted Model instead of calling a real provider. """

import json
import logging
from collections import OrderedDict
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

import anthropic
from anthropic.types import ContentBlockParam, MessageParam, ToolUnionParam
from google import genai
from google.genai import errors
from google.genai import interactions as gi

from capstone_project import config, history, prompts, tracing

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Call:
    """ Represents a tool call requested by the language model. """
    id: str
    name: str
    arguments: dict[str, Any]


@dataclass(frozen=True)
class Reply:
    """ Represents a language model response, including text, tool calls, and status. """
    id: str
    calls: list[Call] = field(default_factory=list)
    text: str = ""
    status: str = "completed"  # "requires_action" for calls, or why it stopped: incomplete, refusal


@dataclass(frozen=True)
class ToolResult:
    """ Associates a tool call with the result returned by its execution. """
    call: Call
    result: dict[str, Any]


class Model(Protocol):
    """ Defines the interface that language model providers must implement. """
    def send_text(self, text: str, previous_id: str | None, instruction: str) -> Reply: ...
    """ Sends a user message to the model and returns its response. """
    def send_results(
        self, results: Sequence[ToolResult], previous_id: str, instruction: str
    ) -> Reply: ...
    """ Sends tool execution results to the model and returns its next response. """


def _log_request(
    previous_id: str | None, instruction: str, tools: int, sent: str | Sequence[ToolResult]
) -> None:
    """ One line for --trace: the text sent, or which calls the results answer. """
    if isinstance(sent, str):
        what = repr(sent[:80])
    else:
        what = ", ".join(f"result of {r.call.name} ({r.call.id})" for r in sent)
    logger.debug(
        "request  previous=%s instruction=%d chars tools=%d input=%s",
        previous_id[-8:] if previous_id else None,
        len(instruction),
        tools,
        what,
    )


def _log_reply(reply: Reply) -> None:
    """ Logs the model response, including its status, tool calls, and text. """
    logger.debug(
        "reply    id=%s status=%s calls=%s text=%r",
        reply.id[-8:],
        reply.status,
        [f"{call.name} {json.dumps(call.arguments)}" for call in reply.calls] or "none",
        reply.text[:80],
    )


class GeminiModel:
    """ The Interactions API. The conversation is kept on the server, by id. """

    def __init__(self, client: genai.Client, model: str, declarations: list[dict[str, Any]]):
        """ Initializes the Gemini client, model name, and available tool declarations. """
        self.client = client
        self.model = model
        self.declarations = declarations

    def send_text(self, text: str, previous_id: str | None, instruction: str) -> Reply:
        """ Sends a text message to Gemini and returns the parsed response. """
        _log_request(previous_id, instruction, len(self.declarations), text)
        return self._create(text, previous_id, instruction)

    def send_results(
        self, results: Sequence[ToolResult], previous_id: str, instruction: str
    ) -> Reply:
        """ Sends tool execution results to Gemini and returns its next response. """
        _log_request(previous_id, instruction, len(self.declarations), results)
        items = [
            {
                "type": "function_result",
                "call_id": r.call.id,
                "name": r.call.name,
                "result": r.result,
            }
            for r in results
        ]
        return self._create(items, previous_id, instruction)

    def _create(self, input: Any, previous_id: str | None, instruction: str) -> Reply:
        """ Creates a Gemini interaction and converts its output into a Reply. """
        with tracing.model_call("interactions.create", self.model, input) as generation:
            interaction = self.client.interactions.create(  # the settings go with every request
                model=self.model,
                system_instruction=instruction,
                tools=self.declarations,
                input=input,
                previous_interaction_id=previous_id,
            )
            if not isinstance(interaction, gi.Interaction) or interaction.id is None:
                raise TypeError(f"Expected a stored interaction, got {type(interaction).__name__}")
            # The calls come from the steps, never from output_text; steps is None on a cut reply.
            calls = [
                Call(id=step.id, name=step.name, arguments=dict(step.arguments))
                for step in interaction.steps or []
                if isinstance(step, gi.FunctionCallStep)
            ]
            text = (interaction.output_text or "").strip()
            reply = Reply(id=interaction.id, calls=calls, text=text, status=interaction.status)
            usage = interaction.usage or gi.Usage()
            thought = usage.total_thought_tokens or 0  # counted apart, and billed as output
            output = (usage.total_output_tokens or 0) + thought
            tracing.model_result(
                generation, interaction.model, text, calls, usage.total_input_tokens or 0, output
            )
        _log_reply(reply)
        return reply


MAX_TOKENS = 16_000  # Claude requires it; the thinking counts toward it
MAX_PAUSES = 5  # how many times one reply may be continued after a pause_turn
MAX_SAVED = 50  # conversations states kept in memory: a turn uses at most MAX_ROUNDS + 1
SUMMARY_MAX_TOKENS = 4_000  # the thinking counts toward it
STATUS = {
    "end_turn": "completed",
    "stop_sequence": "completed",
    "tool_use": "requires_action",
    "refusal": "refusal",
    "max_tokens": "incomplete",  # the reply was cut: the agent reports it as no answer
    "pause_turn": "incomplete",  # only if the continuations below ran out
}
NOT_RUN = {"error": "Not run: the turn ended before this call ran."}
# What a Claude reply id names: the system prompt, the messages, the calls still without a result.
Saved = tuple[str, list[MessageParam], list[str]]


class ClaudeModel:
    """ The Messages API keeps nothing, so this class keeps what Gemini's server keeps: each
    reply's conversation, by the reply's id. Every request sends all of it. Only the latest
    MAX_SAVED replies are kept: the loop and the interfaces only ever continue from a recent one. """

    def __init__(self, client: anthropic.Anthropic, model: str, declarations: list[dict[str, Any]]):
        """ Initializes Claude with the available tools and optional web search. """
        self.client = client
        self.model = model
        self.tools: list[ToolUnionParam] = [
            {"name": d["name"], "description": d["description"], "input_schema": d["parameters"]}
            for d in declarations
        ]
        if config.WEB_SEARCH:
            self.tools.append({"type": "web_search_20250305", "name": "web_search"})
        self.saved: OrderedDict[str, Saved] = OrderedDict()  # oldest first

    def _remember(self, reply_id: str, saved: Saved) -> None:
        """ Keeps a reply's conversation, and forgets the oldest ones beyond MAX_SAVED. """
        self.saved[reply_id] = saved
        while len(self.saved) > MAX_SAVED:
            self.saved.popitem(last=False)

    def export(self, reply_id: str) -> dict[str, Any] | None:
        """ The conversation a reply id names, as plain JSON-safe data (None if it is not kept). """
        saved = self.saved.get(reply_id)
        if saved is None:
            return None
        system, messages, waiting = saved
        return {
            "system": system,
            "messages": json.loads(json.dumps(messages, default=_plain)),
            "waiting": waiting,
        }

    def restore(self, reply_id: str, state: dict[str, Any]) -> None:
        """ The reverse of export(): after this, reply_id can be continued as if it had just been made. """
        self._remember(reply_id, (state["system"], state["messages"], list(state["waiting"])))

    def send_text(self, text: str, previous_id: str | None, instruction: str) -> Reply:
        """ Sends a text message to Claude and returns its response. """
        if previous_id:
            self._summarise(previous_id)  # only between turns, never inside a tool round
        _log_request(previous_id, instruction, len(self.tools), text)
        waiting = self.saved[previous_id][2] if previous_id else []
        # A call left without a result (the round cap, a cut reply) is a 400: answer it first.
        blocks: list[ContentBlockParam] = [_result_block(call_id, NOT_RUN) for call_id in waiting]
        blocks.append({"type": "text", "text": text})
        return self._create(blocks, previous_id, instruction)

    def send_results(
        self, results: Sequence[ToolResult], previous_id: str, instruction: str
    ) -> Reply:
        """ Sends tool execution results to Claude and returns its next response. """
        _log_request(previous_id, instruction, len(self.tools), results)
        blocks: list[ContentBlockParam] = [_result_block(r.call.id, r.result) for r in results]
        return self._create(blocks, previous_id, instruction)

    def _summarise(self, reply_id: str) -> None:
        """ Rolling summarisation: when reply_id's history is long, its older turns are replaced
        by a summary. If the summary cannot be made, the full history stays. """
        system, messages, waiting = self.saved[reply_id]
        cut = history.cut_point(messages)
        if waiting or cut is None:  # an unanswered call needs its thinking blocks: wait a turn
            return
        older = prompts.SUMMARY_REQUEST.format(transcript=history.transcript(messages[:cut]))
        try:
            with tracing.model_call("summarise_history", self.model, older) as generation:
                response = self.client.messages.create(
                    model=self.model,
                    max_tokens=SUMMARY_MAX_TOKENS,
                    system=prompts.SUMMARY_INSTRUCTION,
                    messages=[{"role": "user", "content": older}],
                    output_config={"effort": "low"},
                )
                text = "".join(b.text for b in response.content if b.type == "text").strip()
                usage = response.usage
                tracing.model_result(
                    generation, response.model, text, [], usage.input_tokens, usage.output_tokens
                )
                usable = bool(text) and response.stop_reason == "end_turn"
                if not usable:  # cut or refused: a partial summary would lose information
                    tracing.model_failed(generation, "summary_unusable")
        except anthropic.APIError as error:
            logger.warning("The conversation was not summarised: %s", type(error).__name__)
            return
        if usable:
            self._remember(reply_id, (system, history.compacted(text, messages[cut:]), []))

    def _create(
        self, blocks: list[ContentBlockParam], previous_id: str | None, instruction: str
    ) -> Reply:
        """ Creates a Claude message, handles tool calls and pauses, and returns its response. """
        system, history, _ = self.saved[previous_id] if previous_id else (instruction, [], [])
        messages: list[MessageParam] = [*history, {"role": "user", "content": blocks}]
        with tracing.model_call("messages.create", self.model, blocks) as generation:
            produced: list[Any] = []  # everything the model wrote for this message, pauses included
            tokens_in = tokens_out = 0
            for _ in range(MAX_PAUSES + 1):
                # After a pause_turn the request is sent again with what was written so far as the
                # last (assistant) message: the model carries on from there.
                sent: list[MessageParam] = (
                    messages if not produced
                    else [*messages, {"role": "assistant", "content": produced}]
                )
                response = self.client.messages.create(
                    model=self.model,
                    max_tokens=MAX_TOKENS,
                    system=system,  # the conversation's first: a new one voids the thinking sent back
                    tools=self.tools,
                    messages=sent,
                    output_config={"effort": config.EFFORT},  # thinking is on by default: how much
                )
                produced.extend(response.content)
                tokens_in += response.usage.input_tokens
                tokens_out += response.usage.output_tokens  # the thinking included
                if response.stop_reason != "pause_turn":
                    break
            content = produced
            status = STATUS.get(response.stop_reason or "", "incomplete")
            calls = [Call(b.id, b.name, dict(b.input)) for b in response.content if b.type == "tool_use"]
            text = "".join(b.text for b in content if b.type == "text").strip()
            tracing.model_result(generation, response.model, text, calls, tokens_in, tokens_out)
        _trace_server_tools(produced)
        still_paused = response.stop_reason == "pause_turn"
        if content and status != "refusal" and not still_paused:
            # sent back as it came, thinking blocks included
            answer: MessageParam = {"role": "assistant", "content": content}
            self._remember(response.id, (system, [*messages, answer], [call.id for call in calls]))
        else:  # a refused, empty or still-paused reply is never sent back
            self._remember(response.id, (system, messages, []))  # a refused message stays until /clear
        reply = Reply(response.id, calls if status == "requires_action" else [], text, status)
        _log_reply(reply)
        return reply

def _trace_server_tools(blocks: list[Any]) -> None:
    """ A span for each tool Anthropic ran inside the request (web search). These never go
    through run_tool. The API gives no timing for them, so the span's duration means nothing. """
    results = {b.tool_use_id: b for b in blocks if b.type == "web_search_tool_result"}
    for block in blocks:
        if block.type != "server_tool_use":
            continue
        with tracing.tool_call(block.name, block.id, dict(block.input)) as span:
            result = results.get(block.id)
            if result is None:
                tracing.tool_failed("no_result")
            elif isinstance(result.content, list):
                found = [{"title": r.title, "url": r.url} for r in result.content]
                tracing.tool_result(span, {"results": found})
            else:
                tracing.tool_failed(result.content.error_code)

def _plain(block: Any) -> Any:
    """ json.dumps(default=): the SDK's response blocks as the dicts the API accepts back. Fields
    that are None are left out: they are optional, and the API may refuse a null. """
    if hasattr(block, "model_dump"):
        return block.model_dump(mode="json", exclude_none=True)
    raise TypeError(f"Cannot save a {type(block).__name__}")


def _result_block(call_id: str, value: dict[str, Any]) -> ContentBlockParam:
    """ Converts a tool result into the format expected by the Claude API. """
    content = json.dumps(value, ensure_ascii=False)
    is_error = "error" in value
    return {"type": "tool_result", "tool_use_id": call_id, "content": content, "is_error": is_error}


def make_model(declarations: list[dict[str, Any]]) -> Model:
    """ The adapter of config.PROVIDER. The loop, the tools and the interfaces never know which. """
    if config.PROVIDER == "anthropic":
        # False: _create records each request, as Gemini's; the SDK's own span would be a second.
        client = anthropic.Anthropic(api_key=config.API_KEY, open_telemetry=False)
        return ClaudeModel(client, config.MODEL, declarations)
    return GeminiModel(genai.Client(api_key=config.API_KEY), config.MODEL, declarations)


def export_state(model: Model, reply_id: str | None) -> dict[str, Any] | None:
    """ What must be saved to continue from reply_id in a new process. Gemini's server keeps the
    conversation, so only Claude has any. """
    if reply_id is not None and isinstance(model, ClaudeModel):
        return model.export(reply_id)
    return None


def restore_state(model: Model, reply_id: str | None, state: dict[str, Any] | None) -> bool:
    """ Makes reply_id continuable in this process. False: it cannot be (Claude, with no state). """
    if reply_id is None or not isinstance(model, ClaudeModel):
        return True
    if not state:
        return False
    model.restore(reply_id, state)
    return True


def explain(error: Exception) -> str:
    """A sentence for the user about a failed request. Re-raises what is a bug, not an API error."""
    # Interactions can answer in several requests; one failed after the first.
    if isinstance(error, errors.ContinuationInterruptedError):
        return "The model's reply was cut by a failed request: send the message again."
    # Gemini's API errors all have a status_code, None without a connection; Anthropic's
    # connection errors have none.
    if not hasattr(error, "status_code") and not isinstance(error, anthropic.APIConnectionError):
        raise error
    status = getattr(error, "status_code", None)
    if status is None:
        return "Could not reach the API: no connection, or the request timed out."
    if status == 429:
        return "Rate limit reached, even after the SDK's own retries. Wait a minute."
    if status >= 500:
        return f"The API is having problems ({status}). Try again shortly."
    if status == 402:
        return "The API key has no credits left. Trying again will not help."
    return f"The API rejected the request ({status}): {str(error)[:200]}"
