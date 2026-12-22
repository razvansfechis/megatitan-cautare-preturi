"""Teste pentru căutarea furnizorilor pe regiuni (fără internet)."""

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import agent  # noqa: E402

REQ = {"product": "Lingouri de zinc", "search_terms": ["zinc ingot 99% price"], "specs": [],
       "unit": "kg", "deadline_days": None, "regions": "RO+EU"}


class SupplierSearch(unittest.TestCase):
    def test_regions(self):
        def plan(product="Tablă zincată", regions="RO+EU", done=()):
            return agent.supplier_plan({"product": product, "regions": regions}, list(done))
        everywhere = ["RO0", "RO1", "EU0", "TR0", "ASIA0"]
        self.assertEqual(plan(), everywhere)
        self.assertEqual(plan("Lingouri de zinc"), [*everywhere, "SA0"])
        self.assertEqual(plan("Zinc", "RO"), ["RO0", "RO1"])
        self.assertEqual(plan(done=["RO0", "RO1", "EU0"]), ["TR0", "ASIA0"])
        self.assertEqual(plan(done=everywhere), ["EU1", "TR1", "ASIA1"])

    def test_queries_without_price_words(self):
        self.assertEqual(agent.supplier_queries(REQ, ["importator"]),
                         ["importator Lingouri de zinc", "importator zinc ingot 99%"])

    def test_quantity_is_never_needed(self):
        intake = agent._clean_intake({"action": "search", "product": "Roată de mână", "quantity": 1})
        self.assertEqual(intake["action"], "search")
        self.assertNotIn("quantity", intake)
        self.assertNotIn("quantity", agent.UNDERSTAND_SCHEMA["properties"])
        self.assertNotIn("QUANTITY", agent._search_prompt(REQ, "RO", []))

    def run_search(self, answers):
        def web(client, system, prompt, usage, region):
            answer = next(answers)
            if isinstance(answer, Exception):
                raise answer
            return (*answer, "Groq")
            yield
        with patch("agent._web_search", side_effect=web):
            return list(agent.search_suppliers(None, REQ, [], agent.Usage()))[-1]

    def test_limit_midway_keeps_found_and_continues_later(self):
        found = self.run_search(iter([([{"seller": "A"}], ""), ([], "Răspuns greșit"),
                                      ([{"seller": "B"}], ""), agent.AIError("day", "Limită")]))
        self.assertEqual([o["seller"] for o in found.offers], ["A", "B"])
        self.assertEqual(found.problem, "Limită")
        self.assertEqual(agent.supplier_plan(REQ, found.done), ["RO1", "TR0", "ASIA0", "SA0"])

    def test_model_that_keeps_failing_is_replaced(self):
        used = []

        def chat(client, body, usage):
            used.append(body["model"])
            if len(set(used)) == 1:
                raise agent.AIError("output", "format greșit")
            if len(used) == 3:
                return {"content": "nu știu"}  # răspuns de necitit: mai încearcă
            return {"content": '<result>[{"seller": "A"}]</result>'}
        with patch("agent._chat_waiting", side_effect=chat):
            search = agent._web_search(None, "", "", agent.Usage(), "RO")
            with self.assertRaises(StopIteration) as end:
                while True:
                    next(search)
        self.assertEqual(end.exception.value, ([{"seller": "A"}], "", "Groq"))
        self.assertEqual(used, [agent.settings.SEARCH_MODELS[0]] * 2 + [agent.settings.SEARCH_MODELS[1]] * 2)

    def test_limit_from_the_start_is_an_error(self):
        with self.assertRaises(agent.AIError):
            self.run_search(iter([agent.AIError("day", "Limită")]))


if __name__ == "__main__":
    unittest.main()
