"""AI-written preview of the next Dodgers home game, for the Game Stats page.

The local Ollama model writes the preview by calling the MCP tools (via bot.py).
The text is then checked against the real data: every percentage must match the
Kalshi probability and any code must match the active promo. If it doesn't, a
plain template sentence built from the same data is used instead.

Run:   python preview.py           (generate, print, and save to .cache/preview.json)
       python preview.py --no-ai   (template only; no Ollama needed)
"""

from __future__ import annotations

import asyncio
import json
import re
import sys
from datetime import datetime, timedelta
from pathlib import Path

import httpx

import kalshi_core
import mlb_core

# ollama and bot (MCP) are imported where they're used, so lambda_api.py can reuse
# the fact checks and template here without packaging either.

CACHE_FILE = Path(__file__).with_name(".cache") / "preview.json"
MAX_AGE = timedelta(minutes=60)
RETRY_AFTER_FAILURE = timedelta(minutes=5)
MAX_CHARS = 400

PREVIEW_TOOLS = ("dodgers_home_win_probability", "panda_express_promo_status")
PREVIEW_PROMPT = (
    "Write a two-sentence preview of the next Dodgers home game for fans. "
    "Include the opponent, the date, and the Kalshi win probability if one is "
    "available (if not, say the market hasn't opened yet). Mention the Panda Express "
    "discount code only if the promo status is active, with when it expires. "
    "Reply with only the preview."
)

# All-caps words a preview may contain that aren't promo codes.
_CAPS_OK = {"DODGERS", "KALSHI", "PACIFIC", "MLB", "NL", "LA", "LAD"}
_MONTHS = ["January", "February", "March", "April", "May", "June", "July",
           "August", "September", "October", "November", "December"]


def _month(iso: str) -> str:
    return _MONTHS[datetime.fromisoformat(iso).month - 1]


def gather_facts() -> dict:
    return {
        "prob": kalshi_core.home_win_probability(),
        "promo": mlb_core.promo_status(),
    }


def check_text(text: str, facts: dict) -> str | None:
    """None if `text` only states facts we have; otherwise why it was rejected."""
    text = (text or "").strip()
    if len(text) < 20:
        return "empty or too short"
    if len(text) > MAX_CHARS:
        return "too long"

    prob = facts["prob"]
    game = prob.get("game")
    if game:
        nickname = game["opponent"].split()[-1]  # "Atlanta Braves" -> "Braves"
        if nickname.lower() not in text.lower():
            return f"doesn't name the opponent ({game['opponent']})"
        allowed_months = {_month(game["start_time_pacific"])}
        if facts["promo"].get("active"):
            allowed_months.add(_month(facts["promo"]["valid_until"]))
        for m in re.findall(r"\b(" + "|".join(_MONTHS) + r")\b", text):
            if m not in allowed_months:
                return f"mentions {m}, but the game is in {_month(game['start_time_pacific'])}"
        clock_times = re.findall(r"\b(\d{1,2}:\d{2})\s*([AaPp]\.?[Mm]\.?)?", text)
        if game.get("start_time_tbd"):
            if clock_times:
                return f"states a start time ({clock_times[0][0]}) but MLB lists it as TBD"
        else:
            real = datetime.fromisoformat(game["start_time_pacific"]).strftime("%-I:%M")
            allowed_times = {real}
            if facts["promo"].get("active"):
                allowed_times.add("11:59")
            for t, _ in clock_times:
                if t not in allowed_times:
                    return f"states {t}, but the game starts at {real} Pacific"

    p = prob.get("dodgers_win_percent") if prob.get("available") else None
    for raw in re.findall(r"(\d{1,3}(?:\.\d+)?)\s*(?:%|percent)", text, re.I):
        x = float(raw)
        if p is None:
            return f"states {raw}% but no Kalshi probability exists"
        if abs(x - p) > 0.5 and abs(x - (100 - p)) > 0.5:
            return f"states {raw}% but Kalshi says {p}%"

    promo = facts["promo"]
    code = promo.get("code") if promo.get("active") else None
    for word in re.findall(r"\b[A-Z][A-Z0-9]{3,}\b", text):
        if word in _CAPS_OK:
            continue
        if word != code:
            return f"mentions code-like word {word!r} that isn't the active code"
    if not code and re.search(r"\b(?:promo|discount)\s+code\b", text, re.I) and not re.search(
        r"\bno\b|\bnot\b|isn't|aren't", text, re.I
    ):
        return "mentions a discount code but none is active"
    return None


def template_text(facts: dict) -> str:
    prob, promo = facts["prob"], facts["promo"]
    game = prob.get("game")
    if not game:
        parts = ["No Dodgers home games are on the schedule yet."]
    else:
        parts = [f"The Dodgers host the {game['opponent']} on {game['when']}."]
        if prob.get("available"):
            parts.append(
                f"Kalshi traders give them a {round(prob['dodgers_win_percent'])}% chance "
                "to win, and a home win unlocks the Panda Express discount."
            )
        else:
            parts.append("Kalshi hasn't opened a market for this game yet, so there are no odds to report.")
    if promo.get("active"):
        parts.append(f"Code {promo['code']} from the last home win is good until {promo['valid_until_text']}.")
    return " ".join(parts)


async def _ai_text() -> str:
    """Fetch the facts through the MCP tools, then have the model write from them.

    Calling the tools ourselves (rather than letting the model choose) keeps small
    models from skipping them and inventing a game.
    """
    from bot import SYSTEM_PROMPT, ask, connect, tool_result_text

    async with connect() as (session, _tools):
        results = {
            name: tool_result_text(await session.call_tool(name, {}))
            for name in PREVIEW_TOOLS
        }
        facts = "\n\n".join(f"{name} returned:\n{text}" for name, text in results.items())
        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": f"{PREVIEW_PROMPT}\n\nUse only these tool results:\n\n{facts}"},
        ]
        return (await ask(session, [], messages, log_tools=False)).strip()


def _root_cause(exc: BaseException) -> BaseException:
    """The MCP client wraps errors in ExceptionGroups; dig out the first real one."""
    while isinstance(exc, BaseExceptionGroup) and exc.exceptions:
        exc = exc.exceptions[0]
    return exc


def _describe(exc: BaseException) -> str:
    import ollama

    from bot import requested_model

    if isinstance(exc, ollama.ResponseError) and exc.status_code == 404:
        model = requested_model()
        return f"model {model} isn't downloaded (run: ollama pull {model})."
    if isinstance(exc, (ConnectionError, httpx.ConnectError)):
        return "Ollama isn't running (start it with: ollama serve)."
    if isinstance(exc, (TimeoutError, httpx.TimeoutException)):
        return "the model took too long to answer."
    return f"{type(exc).__name__}."


def generate(use_ai: bool = True) -> dict:
    """Build a preview dict. `available` is False only if the model can't be reached."""
    now = kalshi_core._now()
    facts = gather_facts()
    prob, promo = facts["prob"], facts["promo"]
    game = prob.get("game") or {}
    base = {
        "generated_at": now.isoformat(),
        "game_pk": game.get("game_pk"),
        "game_start_utc": game.get("start_time_utc"),
        "win_percent": prob.get("dodgers_win_percent"),
        "promo_active": bool(promo.get("active")),
    }
    if not use_ai:
        return {"available": True, "text": template_text(facts), "source": "template", **base}

    try:
        text = asyncio.run(_ai_text())
    except Exception as exc:  # Ollama down, model missing, timeout, MCP subprocess failure, ...
        root = _root_cause(exc)
        print(f"preview: language model failed: {type(root).__name__}: {root}", file=sys.stderr)
        return {"available": False, "reason": f"Language model unavailable: {_describe(root)}", **base}

    problem = check_text(text, facts)
    if problem:
        print(f"preview: AI text rejected ({problem}): {text!r}", file=sys.stderr)
        return {"available": True, "text": template_text(facts), "source": "template", **base}
    return {"available": True, "text": text, "source": "ai", **base}


def save(preview: dict) -> None:
    CACHE_FILE.parent.mkdir(exist_ok=True)
    tmp = CACHE_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(preview, indent=2))
    tmp.replace(CACHE_FILE)


def load() -> dict | None:
    try:
        return json.loads(CACHE_FILE.read_text())
    except (OSError, ValueError):
        return None


def is_stale(preview: dict | None, now: datetime | None = None) -> bool:
    """Regenerate hourly, after the previewed game starts, or 5 min after a failure."""
    if not preview:
        return True
    now = now or kalshi_core._now()
    try:
        age = now - datetime.fromisoformat(preview["generated_at"])
    except (KeyError, ValueError):
        return True
    if not preview.get("available"):
        return age > RETRY_AFTER_FAILURE
    start = preview.get("game_start_utc")
    if start and now >= datetime.fromisoformat(start):
        return True
    return age > MAX_AGE


if __name__ == "__main__":
    result = generate(use_ai="--no-ai" not in sys.argv[1:])
    save(result)
    print(json.dumps(result, indent=2))
