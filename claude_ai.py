"""Claude (Anthropic), AI-ul plătit: caută pe internet și înțelege cererile.

Se folosește doar dacă în .env există ANTHROPIC_API_KEY. Dacă nu merge (cheie greșită, credit
terminat, serviciu ocupat), agent.py trece singur pe Groq.
"""

from __future__ import annotations

import json
import os
from collections.abc import Generator
from urllib.parse import urlparse

import anthropic

import settings

# Dacă un filtru de siguranță refuză din greșeală o cerere, o preia alt model Claude.
_BETAS = ["server-side-fallback-2026-07-01"]


class ClaudeError(Exception):
    """`lasting`: problema nu trece singură (cheie, credit), deci nu mai încercăm în căutarea asta."""

    def __init__(self, message: str, lasting: bool = False):
        super().__init__(message)
        self.lasting = lasting


def has_key() -> bool:
    return bool(os.environ.get("ANTHROPIC_API_KEY"))


def cost(usage) -> float:
    """Costul estimat al unui răspuns, în dolari."""
    price = settings.CLAUDE_USD_PER_MTOK.get(settings.CLAUDE_MODEL,
                                             settings.CLAUDE_USD_PER_MTOK["claude-opus-5-5"])
    tokens = (usage.input_tokens or 0, usage.output_tokens or 0,
              usage.cache_read_input_tokens or 0, usage.cache_creation_input_tokens or 0)
    searches = getattr(usage.server_tool_use, "web_search_requests", 0) or 0
    return (sum(n * p for n, p in zip(tokens, price)) / 1_000_000
            + searches * settings.CLAUDE_USD_PER_WEB_SEARCH)


class Claude:
    def __init__(self) -> None:
        self.api = anthropic.Anthropic(
            api_key=os.environ.get("ANTHROPIC_API_KEY"), max_retries=4)

    def ask_json(self, system: str, messages: list[dict], schema: dict, usage) -> dict:
        """O întrebare scurtă, cu răspuns în formatul cerut."""
        message = _finish(self._send(usage, system=system, messages=messages, max_tokens=8000,
                                     output_config={"effort": "low", "format": {
                                         "type": "json_schema", "schema": schema}}))
        try:
            return json.loads(_text(message))
        except ValueError as e:
            raise ClaudeError("răspunsul nu a putut fi citit") from e

    def search(self, system: str, prompt: str, timezone: str | None,
               usage) -> Generator[str, None, str]:
        """Caută pe internet. Anunță ce caută și ce citește, apoi întoarce textul răspunsului."""
        messages: list[dict] = [{"role": "user", "content": prompt}]
        extra: dict = {}
        for _ in range(settings.CLAUDE_MAX_ROUNDS):
            message = yield from self._send(
                usage, system=system, messages=messages, tools=_tools(timezone), max_tokens=32_000,
                cache_control={"type": "ephemeral"},  # la continuare, ce s-a citit costă mai puțin
                output_config={"effort": settings.CLAUDE_EFFORT}, **extra)
            if message.stop_reason != "pause_turn":
                return _text(message)
            if usage.usd >= settings.CLAUDE_MAX_USD_PER_SEARCH:
                break
            # Căutare lungă: trimitem înapoi ce a făcut, neschimbat, ca să continue.
            messages.append({"role": "assistant", "content": message.content})
            if message.container:
                extra["container"] = message.container.id
        raise ClaudeError("căutarea a fost prea lungă și a fost oprită")

    def _send(self, usage, **body) -> Generator[str, None, object]:
        try:
            with self.api.beta.messages.stream(model=settings.CLAUDE_MODEL, betas=_BETAS,
                                               fallbacks="default", **body) as stream:
                for event in stream:
                    if event.type == "content_block_stop":
                        step = _describe(event.content_block)
                        if step:
                            yield step
                message = stream.get_final_message()
        except anthropic.APIError as e:
            raise _error(e) from e
        usage.requests += 1
        usage.usd += cost(message.usage)
        if message.stop_reason == "refusal":
            raise ClaudeError("a refuzat cererea")
        if message.stop_reason == "max_tokens":
            raise ClaudeError("răspunsul a fost prea lung")
        return message


def _finish(steps: Generator):
    """Rulează până la capăt un generator ai cărui pași nu ne interesează."""
    while True:
        try:
            next(steps)
        except StopIteration as end:
            return end.value


def _text(message) -> str:
    return "".join(b.text for b in message.content if b.type == "text")


def _tools(timezone: str | None) -> list[dict]:
    search: dict = {"type": "web_search_20260318", "name": "web_search",
                    "max_uses": settings.CLAUDE_MAX_WEB_SEARCHES}
    if timezone:  # nu trimitem țara: codul „RO" este refuzat
        search["user_location"] = {"type": "approximate", "timezone": timezone}
    return [search, {"type": "web_fetch_20260318", "name": "web_fetch",
                     "max_uses": settings.CLAUDE_MAX_PAGES,
                     "max_content_tokens": settings.CLAUDE_MAX_PAGE_TOKENS}]


def _describe(block) -> str | None:
    if block.type != "server_tool_use" or not isinstance(block.input, dict):
        return None
    if block.name == "web_search" and block.input.get("query"):
        return f"Caut: „{block.input['query']}”"
    if block.name == "web_fetch" and block.input.get("url"):
        host = urlparse(str(block.input["url"])).hostname or ""
        return f"Citesc pagina: {host.removeprefix('www.')}"
    return None


def _error(e: anthropic.APIError) -> ClaudeError:
    """Eroarea pe înțelesul utilizatorului (fără detalii tehnice sau chei)."""
    text = str(e).lower()
    if isinstance(e, (anthropic.AuthenticationError, anthropic.PermissionDeniedError)):
        return ClaudeError("cheia din fișierul .env nu este validă", lasting=True)
    if isinstance(e, anthropic.PaymentRequiredError) or "credit balance" in text:
        return ClaudeError("creditul s-a terminat (platform.claude.com → Billing)", lasting=True)
    if "web search is not enabled" in text or "spend limit" in text or "usage limit" in text:
        return ClaudeError("contul are căutarea oprită sau limita de cheltuieli atinsă",
                           lasting=True)
    if isinstance(e, anthropic.RateLimitError):
        return ClaudeError("prea multe cereri într-un timp scurt")
    if isinstance(e, anthropic.APITimeoutError):
        return ClaudeError("răspunsul a întârziat prea mult")
    if isinstance(e, anthropic.APIConnectionError):
        return ClaudeError("conexiunea nu a reușit")
    if isinstance(e, anthropic.APIStatusError):
        return ClaudeError(f"serviciul a răspuns cu o eroare ({e.status_code})")
    return ClaudeError("serviciul nu a răspuns corect")
