"""Teste pentru Claude, cu un server fals (fără internet și fără bani)."""

import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import anthropic
import httpx2

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import agent  # noqa: E402
import claude_ai  # noqa: E402
import settings  # noqa: E402

REQ = {"product": "Lingouri de zinc", "search_terms": ["zinc ingot"], "specs": [], "quantity": 500,
       "unit": "kg", "deadline_days": 0, "regions": "RO+EU"}
ANSWER = '<result>[{"seller": "Zinc SRL", "seller_country": "DE"}]</result>'


def stream(blocks, stop="end_turn", container=None, **usage) -> httpx2.Response:
    """Răspunsul serverului, în formatul real de streaming."""
    usage = {"input_tokens": 1000, "output_tokens": 0, **usage}
    events = [{"type": "message_start", "message": {
        "id": "msg_1", "type": "message", "role": "assistant", "model": settings.CLAUDE_MODEL,
        "content": [], "stop_reason": None, "stop_sequence": None, "usage": usage}}]
    for i, block in enumerate(blocks):
        text = block.get("text")
        start = {**block, "text": ""} if text is not None else block
        events.append({"type": "content_block_start", "index": i, "content_block": start})
        if text is not None:
            events.append({"type": "content_block_delta", "index": i,
                           "delta": {"type": "text_delta", "text": text}})
        events.append({"type": "content_block_stop", "index": i})
    delta = {"stop_reason": stop, "stop_sequence": None}
    if container:
        delta["container"] = {"id": container, "expires_at": "2030-01-01T00:00:00Z"}
    events += [{"type": "message_delta", "delta": delta, "usage": {**usage, "output_tokens": 100}},
               {"type": "message_stop"}]
    body = "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events)
    return httpx2.Response(200, text=body, headers={"content-type": "text/event-stream"})


def text(t):
    return {"type": "text", "text": t}


def tool(name, **inp):
    return {"type": "server_tool_use", "id": f"srvtoolu_{name}", "name": name, "input": inp}


def failure(status, kind, message):
    return httpx2.Response(status, json={"type": "error", "error": {"type": kind, "message": message}})


class ClaudeTest(unittest.TestCase):
    def setUp(self):
        env = patch.dict("os.environ", {"ANTHROPIC_API_KEY": "test", "GROQ_API_KEY": "test"})
        no_file = patch("agent.load_env")
        for p in (env, no_file):
            p.start()
            self.addCleanup(p.stop)
        self.sent, self.answers = [], []

        def server(request):
            self.headers = request.headers
            self.sent.append(json.loads(request.content))
            return self.answers.pop(0)

        self.client = agent.Client()
        self.client.claude.api = anthropic.Anthropic(
            api_key="test", max_retries=0,
            http_client=httpx2.Client(transport=httpx2.MockTransport(server)))
        self.usage = agent.Usage()

    def search(self, region="RO"):
        events = list(agent.search_region(self.client, REQ, region, [], self.usage))
        return [e.text for e in events[:-1]], events[-1]

    def test_long_search_is_continued_and_paid_once(self):
        self.answers = [
            stream([tool("web_search", query="zinc ingot"), tool("web_fetch", url="https://www.z.de/a")],
                   "pause_turn", "cont_1", server_tool_use={"web_search_requests": 2,
                                                            "web_fetch_requests": 1}),
            stream([text("Gata. "), text(ANSWER)])]
        steps, found = self.search()
        self.assertEqual(steps, ["Caut: „zinc ingot”", "Citesc pagina: z.de"])
        self.assertEqual(found.offers[0]["seller"], "Zinc SRL")
        first, second = self.sent
        self.assertEqual(first["model"], "claude-sonnet-5-5")
        self.assertEqual(first["fallbacks"], "default")
        self.assertIn("server-side-fallback-2026-07-01", self.headers["anthropic-beta"])
        self.assertEqual(first["tools"][0]["user_location"],
                         {"type": "approximate", "timezone": "Europe/Bucharest"})
        self.assertNotIn("container", first)
        self.assertEqual(second["container"], "cont_1")
        self.assertEqual(second["tools"], first["tools"])
        self.assertEqual([b["type"] for b in second["messages"][1]["content"]],
                         ["server_tool_use", "server_tool_use"])
        # 2 × (1000 × 2 $ + 100 × 10 $) / 1 milion + 2 căutări × 0,01 $
        self.assertAlmostEqual(self.usage.usd, 0.026)
        self.assertEqual(self.usage.used, ["Claude"])

    def groq(self, body, usage):
        return {"content": ANSWER.replace("DE", "RO")}

    def test_groq_takes_over(self):
        cases = [(failure(401, "authentication_error", "invalid x-api-key"), "nu este validă", True),
                 (failure(400, "invalid_request_error", "Your credit balance is too low"),
                  "creditul s-a terminat", True),
                 (failure(529, "overloaded_error", "Overloaded"), "eroare (529)", False),
                 (stream([], "refusal"), "a refuzat", False),
                 (stream([text("nu știu")]), "nu a putut fi citit", False)]
        for answer, reason, lasting in cases:
            with self.subTest(reason):
                self.setUp()
                self.answers = [answer]
                with patch.object(self.client, "chat", side_effect=self.groq):
                    steps, found = self.search()
                self.assertEqual(found.offers[0]["seller"], "Zinc SRL")
                self.assertIn(reason, steps[0])
                self.assertIn(reason, self.client.claude_problem)
                self.assertEqual(self.client.claude is None, lasting)
                self.assertEqual(self.usage.used, ["Groq"])

    def test_without_groq_key_the_reason_is_shown(self):
        self.answers = [failure(401, "authentication_error", "invalid x-api-key")]
        with patch.dict("os.environ", {"GROQ_API_KEY": ""}):
            with self.assertRaisesRegex(agent.AIError, "Claude nu a mers"):
                self.search()

    def test_intake(self):
        self.answers = [stream([text(json.dumps({**REQ, "action": "search", "message": "Caut."}))])]
        intake = agent.understand(self.client, [{"role": "user", "content": "500 kg zinc"}], self.usage)
        self.assertEqual((intake["product"], intake["quantity"]), ("Lingouri de zinc", 500))
        self.assertEqual(self.sent[0]["output_config"]["format"]["schema"], agent.UNDERSTAND_SCHEMA)

    def test_spending_cap_stops_before_the_next_region(self):
        self.answers = [stream([text(ANSWER)], input_tokens=2_000_000)]  # 4 $, peste plafon
        no_groq = patch.object(self.client, "chat", side_effect=agent.AIError("day", "Limită"))
        with no_groq, patch("agent.settings.CLAUDE_PARALLEL", 1):
            found = list(agent.search_suppliers(self.client, REQ, [], self.usage))[-1]
        self.assertEqual(len(self.sent), 1)
        self.assertEqual(found.done, ["RO0", "RO1"])
        self.assertIn("plafonul de 3 $", found.problem)

    def test_too_long_search_is_stopped(self):
        self.answers = [stream([], "pause_turn") for _ in range(settings.CLAUDE_MAX_ROUNDS)]
        with self.assertRaisesRegex(claude_ai.ClaudeError, "prea lungă"):
            list(self.client.claude.search("", "x", None, self.usage))


if __name__ == "__main__":
    unittest.main()
