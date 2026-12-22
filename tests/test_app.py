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
import contacts  # noqa: E402
import prices  # noqa: E402
import storage  # noqa: E402

APP = str(ROOT / "app.py")

REQUEST = {"product": "Ochelari de protecție", "search_terms": ["ochelari protectie EN 166"],
           "specs": [{"name": "Standard", "value": "EN 166"}], "unit": "buc",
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
        return {"action": "ask", "message": "Ce produs?", **REQUEST}
    return {"action": "search", "message": "Caut ochelari de protecție EN 166.", **REQUEST}


def fake_search(client, req, region, skip, usage):
    usage.requests += 1
    usage.requests_left_today = 997
    yield agent.Progress("Caut: „ochelari protectie”")
    yield agent.Found(offers=[dict(o) for o in OFFERS])


def fake_check_all(rows):
    for r in rows:
        r["checked"] = prices.VERIFIED


def fake_suppliers(client, req, skip, usage, done=None):
    yield agent.Found(done=["RO0"], offers=[
        {"seller": "Angro SRL", "country": "RO", "url": "https://angro.ro", "city": "Cluj",
         "phone": "0264 111 222", "sells": "Ochelari", "notes": ""},
        {"seller": "Istanbul Ltd", "country": "TR", "url": "https://angro-tr.com", "city": "Bursa",
         "phone": "", "sells": "Ochelari", "notes": ""},
        {"seller": "Dubios SRL", "country": "RO", "url": "https://dubios.ro", "city": "",
         "phone": "0722 333 444", "sells": "Ochelari", "notes": ""}])


def fake_phones(url, claimed="", country="RO", pages=None):
    if "angro" in url:
        return ["0264 111 222"], contacts.ON_SITE
    return ([claimed], contacts.UNCONFIRMED) if claimed else ([], contacts.NOT_FOUND)


class AppScreen(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.patches = [
            patch("storage.DB_PATH", Path(self.tmp.name) / "test.db"),
            patch("agent.has_key", return_value=True),
            patch("agent.load_env"),  # testele nu folosesc niciodată cheile adevărate
            patch("agent.make_client", return_value=object()),
            patch("agent.understand", side_effect=fake_understand),
            patch("agent.search_region", side_effect=fake_search),
            patch("agent.search_suppliers", side_effect=fake_suppliers),
            patch("contacts.working_url", new=lambda url: url),
            patch("contacts.find_phones", side_effect=fake_phones),
            patch("contacts.product_on_site", return_value=contacts.SELLS),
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
        self.assertAlmostEqual(table["Preț / unit"].iloc[0], 10)
        self.assertNotIn("Total", table)
        others = at.dataframe[1].value
        self.assertEqual(list(others["Motiv"]), ["Fără preț public (cere ofertă)"])
        self.assertIn("Ieftin SRL", at.markdown.values[-1] + " ".join(at.markdown.values))
        sidebar = [b.label for b in at.sidebar.button]
        self.assertIn("**Ochelari de protecție**", sidebar)

    def test_question_when_details_missing(self):
        at = self.app()
        at.chat_input[0].set_value("ce").run()
        self.assertFalse(at.exception)
        self.assertIn("Ce produs?", at.markdown.values)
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
        self.assertEqual(len(at.dataframe), 9)  # trei căutări, fiecare cu trei tabele

    def suppliers_button(self, at):
        return [b for b in at.button if b.label == "Caută furnizori angro"]

    def test_call_list(self):
        at = self.app()
        at.chat_input[0].set_value("1000 buc ochelari de protectie").run()
        self.assertEqual(list(at.dataframe[2].value["Furnizor"]), ["La cerere SRL"])
        self.assertFalse([m for m in at.markdown.values if "De sunat (" in m])
        self.suppliers_button(at)[0].click().run()
        self.assertFalse(at.exception)
        calls = at.dataframe[2].value
        self.assertEqual(list(calls["Furnizor"]), ["Angro SRL", "Istanbul Ltd"])
        self.assertEqual(list(calls["Țara"]), ["România", "Turcia"])
        self.assertEqual(list(calls["Telefon"]), ["0264 111 222"] * 2)
        # Neverificații stau separat, iar numărul dat doar de AI nu e în coloana de sunat.
        doubtful = at.dataframe[3].value.set_index("Furnizor")
        self.assertEqual(set(doubtful.index), {"La cerere SRL", "Dubios SRL"})
        self.assertEqual(doubtful.loc["Dubios SRL", "Telefon"], "–")
        self.assertIn("0722 333 444", doubtful.loc["Dubios SRL", "Observații"])
        self.assertFalse(self.suppliers_button(at))
        self.assertTrue([b for b in at.button if b.label == "Caută mai mulți furnizori"])
        at.chat_input[0].set_value("1000 bucati ochelari protectie").run()  # rezultat salvat
        self.assertEqual(len(at.dataframe), 8)
        self.assertEqual(len(at.dataframe[6].value), 2)

    def test_limit_midway_keeps_suppliers_and_offers_to_continue(self):
        def half(client, req, skip, usage, done=None):
            found = next(fake_suppliers(client, req, skip, usage))
            found.problem = "Limită atinsă."
            yield found

        at = self.app()
        at.chat_input[0].set_value("1000 buc ochelari de protectie").run()
        with patch("agent.search_suppliers", side_effect=half):
            self.suppliers_button(at)[0].click().run()
        self.assertFalse(at.exception)
        self.assertIn("Limită atinsă.", at.warning[0].value)
        self.assertIn("Angro SRL", list(at.dataframe[2].value["Furnizor"]))

    def test_cost_and_reason_when_groq_took_over(self):
        client = type("C", (), {"claude": None, "claude_problem": "Claude nu a mers: fără credit."})()

        def paid(client, req, region, skip, usage):
            usage.usd += 0.351
            usage.add_ai("Claude")
            yield agent.Found(offers=[dict(o) for o in OFFERS])

        with patch("agent.search_region", side_effect=paid), \
                patch("agent.make_client", return_value=client):
            at = self.app()
            at.chat_input[0].set_value("1000 buc ochelari de protectie").run()
        self.assertFalse(at.exception)
        self.assertIn("Claude nu a mers: fără credit.", at.warning[0].value)
        self.assertTrue([c for c in at.caption.values if "Claude, cost estimat 0,35 $" in c])

    def test_free_results_do_not_replace_a_claude_search(self):
        req = dict(REQUEST)
        storage.save_result(req, {"offers": [], "ai": ["Groq"]})
        self.assertIsNone(storage.recent_result(req, "Claude"))
        self.assertIsNotNone(storage.recent_result(req, "Groq"))
        storage.save_result(req, {"offers": [], "ai": ["Claude"]})
        self.assertIsNotNone(storage.recent_result(req, "Claude"))

    def test_unconfirmed_price_is_never_called_cheapest(self):
        def unsure(rows):
            for r in rows:
                r["checked"] = prices.VERIFIED if "scump" in r["url"] else prices.UNCONFIRMED

        with patch("prices.check_all", side_effect=unsure):
            at = self.app()
            at.chat_input[0].set_value("1000 buc ochelari de protectie").run()
        self.assertEqual(list(at.dataframe[0].value["Furnizor"]), ["Scump SRL", "Ieftin SRL"])
        text = " ".join(at.markdown.values)
        self.assertIn("cu preț confirmat: **Scump SRL**", text)

    def test_call_list_limit_reached_keeps_results(self):
        at = self.app()
        at.chat_input[0].set_value("1000 buc ochelari de protectie").run()
        with patch("agent.search_suppliers", side_effect=agent.AIError("day", "Limită atinsă")):
            self.suppliers_button(at)[0].click().run()
        self.assertFalse(at.exception)
        self.assertEqual(at.warning[0].value, "Limită atinsă")
        self.assertEqual(len(at.dataframe), 3)
        self.assertTrue(self.suppliers_button(at))

    def test_table_in_romanian_with_country_and_one_decimal(self):
        polish = {"seller": "Sklep PL", "seller_country": "PL", "product_name": "Okulary ochronne",
                  "url": "https://sklep.pl/o", "price": 3.37, "currency": "EUR",
                  "price_unit": "buc", "vat_included": True, "delivery_days": 28,
                  "delivery_text": "3-4 tygodnie", "availability": "na stanie",
                  "spec_match": "full"}

        def search(client, req, region, skip, usage):
            yield agent.Found(offers=[dict(OFFERS[1]), polish])

        with patch("agent.search_region", side_effect=search):
            at = self.app()
            at.chat_input[0].set_value("1000 buc ochelari de protectie").run()
        self.assertFalse(at.exception)
        table = at.dataframe[0].value.set_index("Furnizor")
        self.assertEqual(table.loc["Sklep PL", "Țara"], "Polonia")
        self.assertEqual(table.loc["Ieftin SRL", "Țara"], "România")
        self.assertEqual(table.loc["Sklep PL", "Livrare"], "3-4 săptămâni")
        self.assertEqual(table.loc["Sklep PL", "Stoc"], "în stoc")
        for v in table["Preț / unit"]:
            self.assertEqual(v, round(v, 1))  # cel mult o zecimală (prețuri peste 1 leu)

    def search_everywhere(self, eu):
        """Caută în RO+EU; România dă destule oferte, iar UE face ce spune `eu`."""
        self.regions = []

        def search(client, req, region, skip, usage):
            self.regions.append(region)
            if region == "RO":
                yield agent.Found(offers=[{**OFFERS[0], "seller": f"RO{i}", "url": f"https://r{i}.ro/a"}
                                          for i in range(5)])
            elif isinstance(eu, Exception):
                raise eu
            else:
                yield agent.Found(offers=[eu])

        def understand(client, conversation, usage):
            return {"action": "search", "message": "Caut.", **REQUEST, "regions": "RO+EU"}

        with patch("agent.search_region", side_effect=search), \
                patch("agent.understand", side_effect=understand):
            at = self.app()
            at.chat_input[0].set_value("1000 buc ochelari de protectie").run()
        self.assertFalse(at.exception)
        self.assertEqual(self.regions, ["RO", "EU"])
        return at

    def test_cheaper_foreign_offer_comes_first(self):
        at = self.search_everywhere({**OFFERS[0], "seller": "Sklep PL", "seller_country": "PL",
                                     "url": "https://sklep.pl/o", "price": 15})
        self.assertEqual(at.dataframe[0].value["Furnizor"].iloc[0], "Sklep PL")

    def test_failed_region_keeps_offers_and_says_so(self):
        at = self.search_everywhere(agent.AIError("day", "Limită atinsă."))
        self.assertEqual(len(at.dataframe[0].value), 5)
        self.assertIn("Căutare incompletă:** Limită atinsă.", " ".join(at.markdown.values))
        self.assertIsNone(storage.recent_result({**REQUEST, "regions": "RO+EU"}))

    def test_old_search_with_quantity_still_opens(self):
        old = {"seller": "Vechi SRL", "country": "RO", "product": "Ochelari", "url": "https://v.ro/a",
               "unit_price": 10, "total": 10_000, "delivery": "", "stock": "", "match": "Complet",
               "checked": prices.VERIFIED, "mismatches": "", "notes": ""}
        storage.save_chat("vechi", "Ochelari · 1000 buc", [
            {"id": "1", "role": "user", "content": "1000 buc ochelari"},
            {"id": "2", "role": "assistant", "kind": "results", "content": "Gata", "offers": [old],
             "others": [], "saved_at": "2026-12-01T10:00:00", "steps": [],
             "request": {**REQUEST, "quantity": 1000}}])
        at = self.app()
        [b for b in at.sidebar.button if "1000 buc" in b.label][0].click().run()
        self.assertFalse(at.exception)
        self.assertEqual(list(at.dataframe[0].value["Furnizor"]), ["Vechi SRL"])
        [b for b in at.button if b.label == "Caută din nou"][0].click().run()
        self.assertFalse(at.exception)
        self.assertEqual(at.dataframe[1].value["Furnizor"].iloc[0], "Ieftin SRL")

    def test_delete_one_search(self):
        storage.save_chat("vechi", "Discuri de debitare · 200 buc",
                          [{"id": "1", "role": "user", "content": "200 buc disc debitare"}])
        at = self.app()
        at.chat_input[0].set_value("1000 buc ochelari de protectie").run()
        self.assertEqual(len(storage.recent_chats()), 2)
        open_cid = [c for c, _ in storage.recent_chats() if c != "vechi"][0]

        # Renunță: nu se șterge nimic
        at.button(key="delete_vechi").click().run()
        [b for b in at.button if b.label == "Renunță"][0].click().run()
        self.assertEqual(len(storage.recent_chats()), 2)

        # Ștergem doar căutarea veche; cea deschisă rămâne pe ecran
        at.button(key="delete_vechi").click().run()
        self.assertFalse(at.exception)
        [b for b in at.button if b.label == "Șterge"][0].click().run()
        self.assertFalse(at.exception)
        self.assertEqual([c for c, _ in storage.recent_chats()], [open_cid])
        self.assertTrue(at.dataframe)

        # Ștergem și căutarea deschisă: pagina revine la început
        at.button(key=f"delete_{open_cid}").click().run()
        [b for b in at.button if b.label == "Șterge"][0].click().run()
        self.assertFalse(at.exception)
        self.assertEqual(storage.recent_chats(), [])
        self.assertEqual(at.title[0].value, "Ce vrei să cumperi?")

    def test_missing_key_warning(self):
        with patch("agent.has_key", return_value=False):
            at = self.app()
        self.assertFalse(at.exception)
        self.assertTrue(at.warning)
        self.assertTrue(at.chat_input[0].proto.disabled)


if __name__ == "__main__":
    unittest.main()
