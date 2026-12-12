"""Teste pentru traducerea ofertelor din alte țări (fără internet, cu un AI fals)."""

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import agent  # noqa: E402


class FakeClient:
    def __init__(self, reply=None, error=None):
        self.reply, self.error, self.sent = reply, error, None

    def chat(self, body, usage):
        self.sent = json.loads(body["messages"][-1]["content"])
        if self.error:
            raise self.error
        return {"content": json.dumps(self.reply)}


def offers():
    return [
        {"seller": "Magazin RO", "seller_country": "RO", "product_name": "Ochelari de protecție",
         "availability": "în stoc", "url": "https://a.ro/1", "price": 9.5},
        {"seller": "Shop HU", "seller_country": "HU", "product_name": "Védőszemüveg EN 166",
         "availability": "raktáron", "delivery_text": "2-3 munkanap", "url": "https://b.hu/2",
         "price": 1200},
    ]


class TranslateTest(unittest.TestCase):
    def test_translates_only_foreign_offers(self):
        reply = {"items": [{"id": 1, "product_name": "Ochelari de protecție EN 166",
                            "availability": "în stoc", "delivery_text": "2-3 zile lucrătoare",
                            "mismatches": "", "notes": ""}]}
        client = FakeClient(reply)
        result = agent.translate(client, offers(), agent.Usage())
        self.assertEqual([x["id"] for x in client.sent["items"]], [1])  # doar oferta din HU
        self.assertEqual(result[1]["product_name"], "Ochelari de protecție EN 166")
        self.assertEqual(result[1]["delivery_text"], "2-3 zile lucrătoare")
        self.assertEqual(result[1]["seller"], "Shop HU")      # furnizorul nu se traduce
        self.assertEqual(result[1]["price"], 1200)            # cifrele nu se ating
        self.assertEqual(result[0]["product_name"], "Ochelari de protecție")

    def test_failure_keeps_original_text(self):
        client = FakeClient(error=agent.GroqError("day", "limită"))
        result = agent.translate(client, offers(), agent.Usage())
        self.assertEqual(result[1]["product_name"], "Védőszemüveg EN 166")

    def test_offer_without_country_is_translated(self):
        offer = {"seller": "Shop", "seller_country": "", "product_name": "Schutzbrille",
                 "delivery_text": "3-4 Wochen"}
        reply = {"items": [{"id": 0, "product_name": "Ochelari de protecție", "availability": "",
                            "delivery_text": "3-4 săptămâni", "mismatches": "", "notes": ""}]}
        result = agent.translate(FakeClient(reply), [offer], agent.Usage())
        self.assertEqual(result[0]["product_name"], "Ochelari de protecție")

    def test_failure_is_reported_when_strict(self):
        client = FakeClient(error=agent.GroqError("day", "limită"))
        with self.assertRaises(agent.GroqError):
            agent.translate(client, offers(), agent.Usage(), strict=True)

    def test_romanian_only_needs_no_request(self):
        client = FakeClient()
        agent.translate(client, offers()[:1], agent.Usage())
        self.assertIsNone(client.sent)


if __name__ == "__main__":
    unittest.main()
