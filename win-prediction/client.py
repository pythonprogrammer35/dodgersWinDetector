"""DodgerWin chatbot: a local Ollama model that answers using the Kalshi MCP server.

Prereqs: `ollama serve` running and `ollama pull qwen2.5:7b`.
Run:     python client.py            (interactive)
         python client.py "Will the Dodgers win their next home game?"
Env:     OLLAMA_MODEL (default: qwen2.5:7b if downloaded, else an installed Qwen model)
"""

from __future__ import annotations

import asyncio
import sys

from bot import SYSTEM_PROMPT, ChatMessage, ask, connect


async def main() -> None:
    async with connect() as (session, tools):
        messages: list[ChatMessage] = [{"role": "system", "content": SYSTEM_PROMPT}]

        one_shot = " ".join(sys.argv[1:]).strip()
        while True:
            question = one_shot or input("\nYou: ").strip()
            if question.lower() in {"", "quit", "exit"}:
                break
            messages.append({"role": "user", "content": question})
            print(f"\nDodgerWin: {await ask(session, tools, messages)}")
            if one_shot:
                break


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, EOFError):
        pass
