"""Teste pentru ecranul aplicației, cu un AI „de probă" (nu costă nimic, nu iese pe internet).

Rulare: .venv\\Scripts\\python -m unittest discover tests
"""

import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from streamlit.testing.v1 import AppTest  # noqa: E402

import agent  # noqa: E402
import prices  # noqa: E402

APP = str(ROOT / "app.py")

REQUEST = {"product": "Ochelari de protecție", "search_terms": ["ochelari protectie EN 166"],
           "specs": [{"name": "Standard", "value": "EN 166"}], "quantity": 1000, "unit": "buc",
           "deadline_days": 30, "regions": "RO"}

OFFERS = [
    {"seller": "Scump SRL", "seller_country": "RO", "product_name": "Ochelari A",
     "url": "https://scump.ro/a", "price": 24.2, "currency": "RON", "price_unit": "buc",
     "vat_included": True, "delivery_days": 3, "delivery_text": "1-3 zile", "spec_match": "full"},
    {"seller": "Ieftin SRL", "seller_country": "RO", "product_name": "Ochelari B",
     "url": "https://ieftin.ro/b", "price": 12.1, "currency": "RON", "price_unit": "buc",
     "vat_included": True, "delivery_days": 5, "delivery_text": "5 zile", "spec_match": "partial"},
    {"seller": "La cerere SRL", "seller_country": "RO", "product_name": "Ochelari C",
     "url": "https://cerere.ro/c", "price": None, "spec_match": "full"},
]


def fake_understand(client, conversation, usage):
    if "ce" == conversation[-1]["content"].strip():
        return {"action": "ask", "message": "Ce produs și ce cantitate?", **REQUEST}
    return {"action": "search", "message": "Caut ochelari de protecție EN 166, 1000 buc.", **REQUEST}


def fake_search(client, req, region, skip, usage):
    usage.requests += 1
    usage.requests_left_today = 997
    yield agent.Progress("Caut: „ochelari protectie”")
    yield agent.Found(offers=[dict(o) for o in OFFERS])


def fake_check_all(rows):
    for r in rows:
        r["checked"] = prices.VERIFIED


class AppScreen(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.patches = [
            patch("storage.DB_PATH", Path(self.tmp.name) / "test.db"),
            patch("agent.has_key", return_value=True),
            patch("agent.make_client", return_value=object()),
            patch("agent.understand", side_effect=fake_understand),
            patch("agent.search_region", side_effect=fake_search),
            patch("prices.check_all", side_effect=fake_check_all),
            patch("prices.fx_rates", return_value={"EUR": 1.0, "RON": 5.0}),
            patch.dict("os.environ", {"GOOGLE_PLACES_API_KEY": ""}),
        ]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()
        self.tmp.cleanup()

    def app(self):
        return AppTest.from_file(APP, default_timeout=30).run()

    def test_start_screen(self):
        at = self.app()
        self.assertFalse(at.exception)
        self.assertEqual(at.title[0].value, "Ce vrei să cumperi?")
        self.assertEqual(len(at.pills[0].options), 4)

    def test_search_shows_cheapest_first(self):
        at = self.app()
        at.chat_input[0].set_value("1000 buc ochelari de protectie, livrare in max 30 zile").run()
        self.assertFalse(at.exception)
        table = at.dataframe[0].value
        self.assertEqual(list(table["Furnizor"]), ["Ieftin SRL", "Scump SRL"])
        self.assertAlmostEqual(table["Total"].iloc[0], 10_000)
        others = at.dataframe[1].value
        self.assertEqual(list(others["Motiv"]), ["Fără preț public (cere ofertă)"])
        self.assertIn("Ieftin SRL", at.markdown.values[-1] + " ".join(at.markdown.values))
        sidebar = [b.label for b in at.sidebar.button]
        self.assertIn("**Ochelari de protecție · 1000 buc**", sidebar)

    def test_question_when_details_missing(self):
        at = self.app()
        at.chat_input[0].set_value("ce").run()
        self.assertFalse(at.exception)
        self.assertIn("Ce produs și ce cantitate?", at.markdown.values)
        self.assertFalse(at.dataframe)

    def test_same_search_reuses_saved_results(self):
        at = self.app()
        at.chat_input[0].set_value("1000 buc ochelari de protectie").run()
        at.chat_input[0].set_value("1000 bucati ochelari protectie").run()
        self.assertFalse(at.exception)
        self.assertTrue(any("Rezultate salvate" in c for c in at.caption.values))
        again = [b for b in at.button if b.label == "Caută din nou"]
        again[0].click().run()
        self.assertFalse(at.exception)
        self.assertEqual(len(at.dataframe), 6)  # trei căutări, fiecare cu două tabele

    def test_missing_key_warning(self):
        with patch("agent.has_key", return_value=False):
            at = self.app()
        self.assertFalse(at.exception)
        self.assertTrue(at.warning)
        self.assertTrue(at.chat_input[0].proto.disabled)


if __name__ == "__main__":
    unittest.main()
