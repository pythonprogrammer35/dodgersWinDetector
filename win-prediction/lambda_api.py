"""AWS Lambda version of http_api.py, behind an API Gateway HTTP API.

Same routes and response bodies as http_api.py:
  GET /api/win-probability[?date=YYYY-MM-DD]
  GET /api/upcoming[?days=N]
  GET /api/next-game
  GET /api/preview

The preview is written by an Amazon Bedrock model (default Amazon Nova Micro, the
cheapest Bedrock text model for this input-heavy prompt) instead of local Ollama.
It reads the same facts the MCP tools return (fetched directly; there's no MCP
subprocess in Lambda), and the text goes through preview.check_text exactly like
the local version, falling back to preview.template_text when it doesn't pass.

Previews are cached in the Lambda container with preview.is_stale's rules (hourly,
after first pitch, or 5 min after a failure), so a warm container calls Bedrock
about once an hour.

Env: BEDROCK_MODEL_ID (default amazon.nova-micro-v1:0), PROMO_CODE (optional).
Deploy: deploy_lambda.sh
"""

from __future__ import annotations

import json
import logging
import os

import boto3
import httpx

import kalshi_core
import preview

MODEL_ID = os.environ.get("BEDROCK_MODEL_ID", "amazon.nova-micro-v1:0")

SYSTEM_PROMPT = (
    "You write short previews of Los Angeles Dodgers home games for fans. "
    "Use only the facts you are given; never estimate or invent a probability, time, "
    "or code. When you give a win probability, say it comes from Kalshi "
    "prediction-market prices. Only mention a Panda Express discount code if the promo "
    "status has \"active\": true, and quote it exactly."
)

log = logging.getLogger()
log.setLevel(logging.INFO)
logging.getLogger("httpx").setLevel(logging.WARNING)

_bedrock = boto3.client("bedrock-runtime")
_cached_preview: dict | None = None


def _bedrock_text(facts: dict) -> str:
    # Labeled like the MCP tool results the local model sees.
    tool_results = "\n\n".join(
        f"{name} returned:\n{json.dumps(facts[key], indent=2)}"
        for name, key in (("dodgers_home_win_probability", "prob"), ("panda_express_promo_status", "promo"))
    )
    resp = _bedrock.converse(
        modelId=MODEL_ID,
        system=[{"text": SYSTEM_PROMPT}],
        messages=[{
            "role": "user",
            "content": [{"text": f"{preview.PREVIEW_PROMPT}\n\nUse only these tool results:\n\n{tool_results}"}],
        }],
        inferenceConfig={"maxTokens": 160, "temperature": 0.3},
    )
    usage = resp.get("usage", {})
    log.info("bedrock %s: %s in / %s out tokens", MODEL_ID, usage.get("inputTokens"), usage.get("outputTokens"))
    return "".join(part.get("text", "") for part in resp["output"]["message"]["content"]).strip()


def generate_preview() -> dict:
    """preview.generate(), with Bedrock in place of Ollama + MCP."""
    now = kalshi_core._now()
    facts = preview.gather_facts()
    prob, promo = facts["prob"], facts["promo"]
    game = prob.get("game") or {}
    base = {
        "generated_at": now.isoformat(),
        "game_pk": game.get("game_pk"),
        "game_start_utc": game.get("start_time_utc"),
        "win_percent": prob.get("dodgers_win_percent"),
        "promo_active": bool(promo.get("active")),
    }
    try:
        text = _bedrock_text(facts)
    except Exception as exc:  # throttled, access denied, timeout, ...
        log.warning("preview: Bedrock failed: %s: %s", type(exc).__name__, exc)
        return {"available": True, "text": preview.template_text(facts), "source": "template", **base}

    problem = preview.check_text(text, facts)
    if problem:
        log.info("preview: AI text rejected (%s): %r", problem, text)
        return {"available": True, "text": preview.template_text(facts), "source": "template", **base}
    return {"available": True, "text": text, "source": "ai", **base}


def get_preview() -> dict:
    global _cached_preview
    if preview.is_stale(_cached_preview):
        _cached_preview = generate_preview()
    return _cached_preview


def _route(path: str, q: dict[str, str]) -> dict | None:
    if path == "/api/win-probability":
        return kalshi_core.home_win_probability(q.get("date") or None)
    if path == "/api/upcoming":
        return kalshi_core.upcoming_home_probabilities(int(q.get("days", 7)))
    if path == "/api/next-game":
        return kalshi_core.next_home_game()
    if path == "/api/preview":
        return get_preview()
    return None


def _response(status: int, body: dict) -> dict:
    # CORS headers are added by API Gateway's CORS configuration.
    return {
        "statusCode": status,
        "headers": {"Content-Type": "application/json", "Cache-Control": "no-store"},
        "body": json.dumps(body),
    }


def handler(event: dict, context) -> dict:
    path = (event.get("rawPath") or "/").rstrip("/")
    query = event.get("queryStringParameters") or {}
    try:
        body = _route(path, query)
    except (httpx.HTTPError, ValueError) as exc:
        # Same as http_api.py: the frontend shows "unavailable" rather than an error page.
        return _response(200, {"available": False, "error": f"{type(exc).__name__}: {exc}"})
    if body is None:
        return _response(404, {"error": "not found"})
    return _response(200, body)
