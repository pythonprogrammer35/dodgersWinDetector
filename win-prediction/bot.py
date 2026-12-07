"""Shared DodgerWin bot plumbing: a local Ollama model that answers using the MCP server.

Used by client.py (interactive chatbot) and preview.py (scheduled game preview).
Env: OLLAMA_MODEL, OLLAMA_HOST, OLLAMA_TIMEOUT (seconds, default 120).

Model: OLLAMA_MODEL if set; otherwise qwen2.5:7b if it's downloaded; otherwise the
largest installed Qwen model (they support tool calling), then any installed model.
"""

from __future__ import annotations

import json
import os
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import ollama
from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

DEFAULT_MODEL = "qwen2.5:7b"
SERVER = Path(__file__).with_name("server.py")
MAX_TOOL_ROUNDS = 4

SYSTEM_PROMPT = """You are DodgerWin's friendly assistant for Los Angeles Dodgers fans.
Use the tools to answer questions about Dodgers games, results, standings, win probability,
and the Panda Express discount code.
Rules:
- Never calculate, estimate, or guess a probability. Only report numbers a tool returned.
- If a tool returns "available": false, say plainly that no Kalshi probability is available
  yet and give the reason (and the game details, if any).
- When you give a win probability, mention that it comes from Kalshi prediction-market
  prices and is not a guarantee.
- Only mention a discount code if panda_express_promo_status returned it with "active": true;
  quote it exactly.
- Keep answers short: two or three sentences."""

ChatMessage = dict | ollama.Message  # ollama.chat accepts either

_ollama = ollama.Client(
    host=os.environ.get("OLLAMA_HOST") or None,
    timeout=float(os.environ.get("OLLAMA_TIMEOUT", "120")),
)


def requested_model() -> str:
    return os.environ.get("OLLAMA_MODEL", "").strip() or DEFAULT_MODEL


_announced: set[str] = set()


def pick_model(installed: list) -> str:
    """Choose a model from Ollama's installed list (see module docstring)."""
    wanted = os.environ.get("OLLAMA_MODEL", "").strip()
    if wanted:
        return wanted
    names = {m.model for m in installed}
    if DEFAULT_MODEL in names or not installed:
        return DEFAULT_MODEL

    def is_qwen(m) -> bool:
        family = getattr(getattr(m, "details", None), "family", "") or ""
        return family.startswith("qwen") or m.model.startswith("qwen")

    pool = [m for m in installed if is_qwen(m)] or list(installed)
    return max(pool, key=lambda m: m.size or 0).model


def resolve_model() -> str:
    """The model to use right now. Re-checked each call, so pulling qwen2.5:7b later
    takes effect without a restart."""
    model = pick_model(_ollama.list().models)
    if model != requested_model() and model not in _announced:
        _announced.add(model)
        print(f"bot: {DEFAULT_MODEL} isn't downloaded; using installed model {model}", file=sys.stderr)
    return model


def to_ollama_tools(mcp_tools) -> list[dict]:
    return [
        {
            "type": "function",
            "function": {
                "name": t.name,
                "description": t.description or "",
                "parameters": t.input_schema or {"type": "object", "properties": {}},
            },
        }
        for t in mcp_tools
    ]


def tool_result_text(result) -> str:
    parts = [c.text for c in result.content if getattr(c, "type", None) == "text"]
    return "\n".join(parts) if parts else json.dumps(result.structured_content)


def clean_args(tools: list[dict], name: str, args) -> dict:
    """Keep only arguments the tool declares; small models often invent extras."""
    for t in tools:
        if t["function"]["name"] == name:
            allowed = t["function"]["parameters"].get("properties", {})
            return {k: v for k, v in dict(args or {}).items() if k in allowed}
    return {}


@asynccontextmanager
async def connect() -> AsyncIterator[tuple[ClientSession, list[dict]]]:
    """Start server.py over stdio; yield the session and its tools in Ollama format."""
    params = StdioServerParameters(command=sys.executable, args=[str(SERVER)])
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = to_ollama_tools((await session.list_tools()).tools)
            yield session, tools


async def ask(
    session: ClientSession,
    tools: list[dict],
    messages: list[ChatMessage],
    log_tools: bool = True,
) -> str:
    model = resolve_model()
    for _ in range(MAX_TOOL_ROUNDS):
        resp = _ollama.chat(model=model, messages=messages, tools=tools)
        msg = resp.message
        messages.append(msg)
        if not msg.tool_calls:
            return msg.content or ""
        for call in msg.tool_calls:
            name, args = call.function.name, clean_args(tools, call.function.name,
                                                        call.function.arguments)
            if log_tools:
                print(f"  [tool] {name}({args})", file=sys.stderr)
            result = await session.call_tool(name, args)
            messages.append({"role": "tool", "tool_name": name, "content": tool_result_text(result)})
    return "Sorry, I couldn't finish looking that up."
