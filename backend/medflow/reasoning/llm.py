"""LLM access used by every reasoning technique.

Two interchangeable providers:

* ``api``        - the Anthropic SDK with an API key.
* ``claude_cli`` - the local Claude Code CLI (``claude -p``) in headless mode. It runs on the
  Claude Pro/Max subscription the user is logged in with, so no API key is needed. Every call is
  an isolated, tool-less, single-purpose session: no hooks, no MCP servers, no CLAUDE.md, no
  memory, and a system prompt that MedFlow supplies.

Both providers return the same ``LLMResult`` (parsed JSON, latency, token usage), so the
techniques and the evaluation harness do not care which one is active. All calls request
structured JSON, so agent outputs are machine-checkable. Nothing in the simulation blocks on
these calls: callers fall back to the rule-based policy on any error.
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import subprocess
import tempfile
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from medflow import config

FALLBACK_BETA = "server-side-fallback-2026-07-01"


class LLMUnavailable(RuntimeError):
    pass


class UsageLimitReached(LLMUnavailable):
    """The subscription's usage window is exhausted; retrying now will not help."""


@dataclass
class LLMResult:
    data: Any
    latency_ms: int
    input_tokens: int = 0
    output_tokens: int = 0
    stop_reason: str | None = None
    trace: list[dict[str, Any]] = field(default_factory=list)
    calls: int = 1
    wall_ms: int = 0
    cost_usd: float = 0.0


# ------------------------------------------------------------------ provider choice
def _api_credentials() -> bool:
    if os.getenv("ANTHROPIC_API_KEY") or os.getenv("ANTHROPIC_AUTH_TOKEN"):
        return True
    return (Path.home() / ".config" / "anthropic").exists()


_cli_path: str | None | bool = False  # False = not looked up yet


def claude_cli_path() -> str | None:
    """Locate the Claude Code executable. On Windows, skip the npm .cmd shim and call claude.exe
    directly, because cmd.exe mangles arguments that contain newlines and quotes."""
    global _cli_path
    if _cli_path is not False:
        return _cli_path  # type: ignore[return-value]
    found = config.CLAUDE_BIN or shutil.which("claude")
    if found and os.name == "nt":
        exe = Path(found).parent / "node_modules" / "@anthropic-ai" / "claude-code" / "bin" / "claude.exe"
        if exe.exists():
            found = str(exe)
    _cli_path = found or None
    return _cli_path


def provider() -> str | None:
    if not config.LLM_ENABLED:
        return None
    if config.LLM_PROVIDER == "api":
        return "api" if _api_credentials() else None
    if config.LLM_PROVIDER == "claude_cli":
        return "claude_cli" if claude_cli_path() else None
    if _api_credentials():
        return "api"
    return "claude_cli" if claude_cli_path() else None


def credentials_present() -> bool:
    return provider() is not None


def available() -> bool:
    return provider() is not None


def model_name() -> str:
    if config.LLM_MODEL:
        return config.LLM_MODEL
    return "haiku" if provider() == "claude_cli" else "claude-opus-5-5"


def describe() -> dict[str, Any]:
    return {"available": available(), "provider": provider(), "model": model_name()}


# ------------------------------------------------------------------ Anthropic API provider
_client: Any = None


def client() -> Any:
    global _client
    if provider() != "api":
        raise LLMUnavailable("Anthropic API provider not configured")
    if _client is None:
        import anthropic

        _client = anthropic.AsyncAnthropic(max_retries=2, timeout=120)
    return _client


def _usage(response: Any) -> tuple[int, int]:
    usage = getattr(response, "usage", None)
    if usage is None:
        return 0, 0
    return int(getattr(usage, "input_tokens", 0) or 0), int(getattr(usage, "output_tokens", 0) or 0)


async def _api_structured(system: str, user: str, schema: dict[str, Any], max_tokens: int,
                          effort: str | None) -> LLMResult:
    started = time.perf_counter()
    response = await client().beta.messages.create(
        model=model_name(),
        max_tokens=max_tokens,
        system=system,
        messages=[{"role": "user", "content": user}],
        output_config={"effort": effort or config.LLM_EFFORT,
                       "format": {"type": "json_schema", "schema": schema}},
        betas=[FALLBACK_BETA],
        fallbacks="default",
    )
    latency = int((time.perf_counter() - started) * 1000)
    if response.stop_reason == "refusal":
        raise LLMUnavailable("model declined the request")
    if response.stop_reason == "max_tokens":
        raise LLMUnavailable("response truncated (max_tokens)")
    text = next((b.text for b in response.content if b.type == "text"), None)
    if text is None:
        raise LLMUnavailable("no text block in response")
    tin, tout = _usage(response)
    return LLMResult(data=json.loads(text), latency_ms=latency, input_tokens=tin, output_tokens=tout,
                     stop_reason=response.stop_reason, wall_ms=latency)


# ------------------------------------------------------------------ Claude Code CLI provider
_cli_slots = threading.BoundedSemaphore(max(1, config.CLI_CONCURRENCY))
_SANDBOX = Path(tempfile.gettempdir()) / "medflow_llm"  # empty working dir: no project files to discover
_LIMIT_MARKERS = ("usage limit", "rate limit", "limit reached", "rate_limit", "overloaded", "429")


def _cli_env() -> dict[str, str]:
    env = dict(os.environ)
    env.pop("ANTHROPIC_API_KEY", None)  # force the subscription login, never a stray key
    env.update(CLAUDE_CODE_DISABLE_CLAUDE_MDS="1", CLAUDE_CODE_DISABLE_AUTO_MEMORY="1",
               DISABLE_TELEMETRY="1", DISABLE_AUTOUPDATER="1")
    return env


def _cli_once(system: str, user: str, schema: dict[str, Any], effort: str | None) -> dict[str, Any]:
    exe = claude_cli_path()
    if not exe:
        raise LLMUnavailable("Claude Code CLI not found (install it and run `claude login`)")
    _SANDBOX.mkdir(parents=True, exist_ok=True)
    args = [exe, "-p", "--output-format", "json", "--model", model_name(),
            "--tools", "", "--strict-mcp-config", "--no-session-persistence",
            "--exclude-dynamic-system-prompt-sections",
            "--settings", json.dumps({"disableAllHooks": True, "autoMemoryEnabled": False}),
            "--system-prompt", system, "--json-schema", json.dumps(schema)]
    if effort:
        args += ["--effort", effort]
    with _cli_slots:
        proc = subprocess.run(args, input=user, capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=config.CLI_TIMEOUT_S, cwd=_SANDBOX, env=_cli_env())
    out = proc.stdout.strip()
    try:
        payload = json.loads(out) if out else {}
    except json.JSONDecodeError:
        payload = {}
    if proc.returncode != 0 or payload.get("is_error") or not payload:
        detail = (payload.get("result") or proc.stderr or out or f"exit code {proc.returncode}")[:300]
        if any(m in detail.lower() for m in _LIMIT_MARKERS):
            raise UsageLimitReached(f"Claude subscription limit: {detail}")
        raise LLMUnavailable(f"claude CLI error: {detail}")
    return payload


async def _cli_structured(system: str, user: str, schema: dict[str, Any], effort: str | None) -> LLMResult:
    started = time.perf_counter()
    last: Exception | None = None
    for attempt in range(3):
        try:
            payload = await asyncio.to_thread(_cli_once, system, user, schema, effort)
            break
        except UsageLimitReached:
            raise
        except (LLMUnavailable, subprocess.TimeoutExpired) as exc:
            last = exc
            await asyncio.sleep(2 * (attempt + 1))
    else:
        raise LLMUnavailable(str(last))
    data = payload.get("structured_output")
    if data is None:
        try:
            data = json.loads(payload.get("result") or "")
        except json.JSONDecodeError as exc:
            raise LLMUnavailable("CLI returned no structured output") from exc
    usage = payload.get("usage") or {}
    tin = int(usage.get("input_tokens", 0)) + int(usage.get("cache_creation_input_tokens", 0)) + int(
        usage.get("cache_read_input_tokens", 0))
    wall = int((time.perf_counter() - started) * 1000)
    return LLMResult(data=data, latency_ms=int(payload.get("duration_api_ms") or wall), input_tokens=tin,
                     output_tokens=int(usage.get("output_tokens", 0)), stop_reason=payload.get("stop_reason"),
                     wall_ms=wall, cost_usd=float(payload.get("total_cost_usd") or 0.0))


# ------------------------------------------------------------------ public API
async def structured(system: str, user: str, schema: dict[str, Any], *, max_tokens: int = 4000,
                     effort: str | None = None) -> LLMResult:
    """One request that must return JSON matching `schema`."""
    which = provider()
    if which == "api":
        return await _api_structured(system, user, schema, max_tokens, effort)
    if which == "claude_cli":
        # The CLI keeps the model's default effort so every technique runs under the same setting.
        return await _cli_structured(system, user, schema, None)
    raise LLMUnavailable("LLM disabled: set ANTHROPIC_API_KEY, or install Claude Code and run `claude login`")


def combine(results: list[LLMResult], data: Any, trace: list[dict[str, Any]] | None = None) -> LLMResult:
    """Merge the cost of several calls into one result."""
    return LLMResult(data=data, latency_ms=sum(r.latency_ms for r in results),
                     input_tokens=sum(r.input_tokens for r in results),
                     output_tokens=sum(r.output_tokens for r in results),
                     calls=sum(r.calls for r in results), wall_ms=sum(r.wall_ms for r in results),
                     cost_usd=sum(r.cost_usd for r in results), trace=trace or [])


async def tool_loop(system: str, user: str, tools: list[dict[str, Any]], executor: Any, *,
                    final_tool: str, max_turns: int = 8, max_tokens: int = 4000) -> LLMResult:
    """ReAct loop: the model reasons, calls a tool, observes the result, and repeats.

    `executor(name, input) -> dict` runs a tool against the simulation. The loop ends when the
    model calls `final_tool` (its input becomes the result data) or after `max_turns` cycles.
    """
    if provider() == "api":
        return await _api_tool_loop(system, user, tools, executor, final_tool=final_tool,
                                    max_turns=max_turns, max_tokens=max_tokens)
    return await _json_tool_loop(system, user, tools, executor, final_tool=final_tool, max_turns=max_turns)


async def _json_tool_loop(system: str, user: str, tools: list[dict[str, Any]], executor: Any, *,
                          final_tool: str, max_turns: int) -> LLMResult:
    """Provider-neutral ReAct: each cycle is one structured call returning Thought + Action.

    The growing Thought / Action / Observation transcript is sent back each cycle, which is the
    original ReAct prompting format (Yao et al., 2023).
    """
    names = [t["name"] for t in tools]
    step_schema = {
        "type": "object",
        "properties": {
            "thought": {"type": "string", "description": "Short reasoning about what to do next."},
            "action": {"type": "string", "enum": names},
            "action_input": {"type": "object", "description": "Arguments for the action, matching its input schema."},
        },
        "required": ["thought", "action", "action_input"],
    }
    tool_text = "\n".join(f"- {t['name']}: {t['description']} Input schema: {json.dumps(t['input_schema'])}"
                          for t in tools)
    react_system = (f"{system}\n\nYou work in a Reason-Act-Observe loop. Each turn, return one Thought and one "
                    f"Action. You will then see the Observation. Available actions:\n{tool_text}\n"
                    f"Finish by calling `{final_tool}`. You have at most {max_turns} turns.")
    transcript: list[str] = []
    trace: list[dict[str, Any]] = []
    results: list[LLMResult] = []
    for turn in range(1, max_turns + 1):
        history = "\n".join(transcript) if transcript else "(no steps yet)"
        prompt = f"{user}\n\nSteps so far:\n{history}\n\nTurn {turn} of {max_turns}. Return your next Thought and Action."
        if turn == max_turns:
            prompt += f" This is the last turn: you must call `{final_tool}`."
        r = await structured(react_system, prompt, step_schema)
        results.append(r)
        thought, action, args = r.data["thought"], r.data["action"], r.data.get("action_input") or {}
        trace.append({"type": "thought", "text": thought})
        trace.append({"type": "action", "tool": action, "input": args})
        if action == final_tool:
            trace.append({"type": "observation", "tool": action, "output": {"accepted": True}})
            return combine(results, args, trace)
        try:
            observation = executor(action, args)
        except Exception as exc:  # noqa: BLE001 - surfaced to the model as a tool error
            observation = {"error": str(exc)}
        trace.append({"type": "observation", "tool": action, "output": observation})
        transcript.append(f"Thought {turn}: {thought}\nAction {turn}: {action} {json.dumps(args)}\n"
                          f"Observation {turn}: {json.dumps(observation, default=str)}")
    raise LLMUnavailable(f"ReAct loop hit the {max_turns}-turn limit without `{final_tool}`")


async def _api_tool_loop(system: str, user: str, tools: list[dict[str, Any]], executor: Any, *,
                         final_tool: str, max_turns: int, max_tokens: int) -> LLMResult:
    started = time.perf_counter()
    messages: list[dict[str, Any]] = [{"role": "user", "content": user}]
    trace: list[dict[str, Any]] = []
    tin = tout = calls = 0
    for _ in range(max_turns):
        response = await client().beta.messages.create(
            model=model_name(),
            max_tokens=max_tokens,
            system=system,
            tools=tools,
            messages=messages,
            output_config={"effort": config.LLM_EFFORT},
            betas=[FALLBACK_BETA],
            fallbacks="default",
        )
        calls += 1
        a, b = _usage(response)
        tin, tout = tin + a, tout + b
        if response.stop_reason == "refusal":
            raise LLMUnavailable("model declined the request")
        messages.append({"role": "assistant", "content": response.content})
        results = []
        final: Any = None
        for block in response.content:
            if block.type == "text" and block.text.strip():
                trace.append({"type": "thought", "text": block.text.strip()})
            elif block.type == "tool_use":
                trace.append({"type": "action", "tool": block.name, "input": block.input})
                if block.name == final_tool:
                    final = block.input
                    observation: dict[str, Any] = {"accepted": True}
                else:
                    try:
                        observation = executor(block.name, block.input)
                    except Exception as exc:  # noqa: BLE001
                        observation = {"error": str(exc)}
                trace.append({"type": "observation", "tool": block.name, "output": observation})
                results.append({"type": "tool_result", "tool_use_id": block.id,
                                "content": json.dumps(observation), "is_error": "error" in observation})
        if final is not None:
            ms = int((time.perf_counter() - started) * 1000)
            return LLMResult(data=final, latency_ms=ms, input_tokens=tin, output_tokens=tout,
                             stop_reason=response.stop_reason, trace=trace, calls=calls, wall_ms=ms)
        if results:
            messages.append({"role": "user", "content": results})
        else:
            messages.append({"role": "user", "content": f"Call `{final_tool}` with your final recommendation."})
    raise LLMUnavailable("ReAct loop ended without a final recommendation")
