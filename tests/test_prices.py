"""Teste pentru calculele de preț. Rulare: .venv\\Scripts\\python -m unittest discover tests"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import prices  # noqa: E402

RATES = {"EUR": 1.0, "RON": 5.0, "HUF": 400.0}


class Numbers(unittest.TestCase):
    def test_romanian_and_english_formats(self):
        self.assertEqual(prices.to_number("4,5"), 4.5)
        self.assertEqual(prices.to_number("4.5"), 4.5)
        self.assertEqual(prices.to_number("1.234,56"), 1234.56)
        self.assertEqual(prices.to_number("1,234.56"), 1234.56)
        self.assertEqual(prices.to_number("1 234,56"), 1234.56)
        self.assertEqual(prices.to_number("1.000"), 1000)  # o mie, nu unu
        self.assertEqual(prices.to_number(12), 12.0)
        self.assertIsNone(prices.to_number(None))
        self.assertIsNone(prices.to_number("la cerere"))

    def test_price_found_on_page(self):
        html = '<span class="pret">4.200,50 lei</span><script>{"price": "17.85"}</script>'
        self.assertTrue(prices.page_has_price(html, 4200.5))
        self.assertTrue(prices.page_has_price(html, 17.85))
        self.assertFalse(prices.page_has_price(html, 19.99))


class Text(unittest.TestCase):
    def test_diacritics_ignored(self):
        self.assertEqual(prices.plain("Tablă  HRC, protecție"), "tabla hrc, protectie")
        self.assertIn(prices.plain("tabla"), prices.plain("Tablă HRC · 5 t"))


class Units(unittest.TestCase):
    def test_synonyms(self):
        self.assertEqual(prices.unit("bucăți"), "buc")
        self.assertEqual(prices.unit("pcs"), "buc")
        self.assertEqual(prices.unit("tone"), "t")
        self.assertEqual(prices.unit("/kg"), "kg")

    def test_conversion(self):
        self.assertEqual(prices.price_per_unit(5000, "t", "kg"), 5)
        self.assertEqual(prices.price_per_unit(5, "kg", "t"), 5000)
        self.assertEqual(prices.price_per_unit(100, "pachet", "buc", pack_size=10), 10)
        self.assertIsNone(prices.price_per_unit(10, "buc", "kg"))  # nu se pot compara


class VatAndCurrency(unittest.TestCase):
    def test_vat_removed_only_when_included(self):
        self.assertAlmostEqual(prices.without_vat(121, True, "RO"), 100)
        self.assertAlmostEqual(prices.without_vat(127, True, "HU"), 100)
        self.assertEqual(prices.without_vat(100, False, "RO"), 100)
        self.assertEqual(prices.without_vat(100, None, "RO"), 100)  # neclar: rămâne, cu avertisment

    def test_to_ron(self):
        self.assertEqual(prices.to_ron(10, "RON", RATES), 10)
        self.assertEqual(prices.to_ron(10, "lei", RATES), 10)
        self.assertEqual(prices.to_ron(10, "EUR", RATES), 50)
        self.assertEqual(prices.to_ron(400, "HUF", RATES), 5)
        self.assertIsNone(prices.to_ron(10, "XYZ", RATES))


class Offers(unittest.TestCase):
    REQ = {"product": "Ochelari", "unit": "buc", "deadline_days": 30}

    def offer(self, **kw):
        base = {"seller": "A", "seller_country": "RO", "product_name": "Ochelari EN166",
                "url": "https://a.ro/p", "price": 12.1, "currency": "RON", "price_unit": "buc",
                "vat_included": True, "delivery_days": 3, "spec_match": "full"}
        return {**base, **kw}

    def test_unit_price_without_vat(self):
        row = prices.normalise(self.offer(shipping_cost=24.2), self.REQ, RATES)
        self.assertAlmostEqual(row["unit_price"], 10)
        self.assertIn("transport 20 lei", row["notes"])

    def test_one_unit_for_all_offers(self):
        tubes = [self.offer(price_unit="m", price=p, vat_included=False) for p in (30, 25)]
        rows, unit = prices.compare(tubes, {**self.REQ, "unit": "kg"}, RATES)  # nimeni nu vinde la kg
        self.assertEqual((unit, [r["unit_price"] for r in rows]), ("m", [30, 25]))
        rows, unit = prices.compare([*tubes, self.offer(price_unit="t", price=5000, vat_included=False)],
                                    {**self.REQ, "unit": "kg"}, RATES)
        self.assertEqual((unit, [r["unit_price"] for r in rows]), ("kg", [None, None, 5]))

    def test_minimum_order_is_only_a_note(self):
        row = prices.normalise(self.offer(min_order=500), self.REQ, RATES)
        self.assertIn("comandă minimă 500 buc", row["notes"])
        row["checked"] = prices.VERIFIED
        self.assertEqual(len(prices.rank([row])[0]), 1)

    def test_pack_price(self):
        row = prices.normalise(self.offer(price=605, price_unit="cutie", pack_size=50),
                               self.REQ, RATES)
        self.assertAlmostEqual(row["unit_price"], 10)

    def test_ranking_and_set_aside(self):
        rows = [
            prices.normalise(self.offer(seller="Scump", price=24.2), self.REQ, RATES),
            prices.normalise(self.offer(seller="Ieftin", price=12.1), self.REQ, RATES),
            prices.normalise(self.offer(seller="Fara pret", price=None), self.REQ, RATES),
            prices.normalise(self.offer(seller="Tarziu", delivery_days=45), self.REQ, RATES),
            prices.normalise(self.offer(seller="Altceva", spec_match="no"), self.REQ, RATES),
        ]
        for r in rows:
            r["checked"] = prices.VERIFIED
        good, other = prices.rank(rows)
        self.assertEqual([r["seller"] for r in good], ["Ieftin", "Scump"])
        reasons = {r["seller"]: r["reason"] for r in other}
        self.assertEqual(reasons["Fara pret"], "Fără preț public (cere ofertă)")
        self.assertEqual(reasons["Tarziu"], "Livrare peste termen")
        self.assertEqual(reasons["Altceva"], "Nu corespunde specificațiilor")

    def test_cheapest_wins_whatever_the_country(self):
        rows = [prices.normalise(self.offer(seller=s, seller_country=c, price=p, currency="EUR",
                                            vat_included=False, shipping_cost=ship), self.REQ, RATES)
                for s, c, p, ship in (("Român", "RO", 3, None), ("Polonez", "PL", 2, 0),
                                      ("German", "DE", 1.9, 5000))]
        for r in rows:
            r["checked"] = prices.VERIFIED
        good, _ = prices.rank(rows)
        self.assertEqual([r["seller"] for r in good], ["German", "Polonez", "Român"])
        self.assertIn("transport neinclus", good[2]["notes"])
        self.assertNotIn("neinclus", good[0]["notes"] + good[1]["notes"])

    def test_missing_page_set_aside(self):
        row = prices.normalise(self.offer(), self.REQ, RATES)
        row["checked"] = prices.MISSING
        good, other = prices.rank([row])
        self.assertEqual(good, [])
        self.assertEqual(other[0]["reason"], "Pagina nu există")

    def test_dedupe(self):
        a = prices.normalise(self.offer(url="https://a.ro/p/"), self.REQ, RATES)
        b = prices.normalise(self.offer(url="https://a.ro/p#x"), self.REQ, RATES)
        self.assertEqual(len(prices.dedupe([a, b])), 1)

    def test_private_addresses_never_opened(self):
        self.assertEqual(prices.check_page("http://127.0.0.1/admin", 10), prices.MISSING)
        self.assertEqual(prices.check_page("file:///C:/x", 10), prices.MISSING)


class Romanian(unittest.TestCase):
    def test_delivery_and_stock_words(self):
        self.assertEqual(prices.in_romanian("3-4 tygodnie"), "3-4 săptămâni")
        self.assertEqual(prices.in_romanian("1-2 Wochen"), "1-2 săptămâni")
        self.assertEqual(prices.in_romanian("2-3 munkanap"), "2-3 zile lucrătoare")
        self.assertEqual(prices.in_romanian("5 dni roboczych"), "5 zile lucrătoare")
        self.assertEqual(prices.in_romanian("auf Lager"), "în stoc")
        self.assertEqual(prices.in_romanian("out of stock"), "stoc epuizat")
        self.assertEqual(prices.in_romanian("1-3 zile"), "1-3 zile")      # româna rămâne la fel
        self.assertEqual(prices.in_romanian("la comandă"), "la comandă")
        self.assertEqual(prices.in_romanian(None), "")

    def test_croatian_delivery(self):
        self.assertEqual(prices.in_romanian("3-4 tjedna"), "3-4 săptămâni")
        self.assertEqual(prices.in_romanian("5-7 radnih dana"), "5-7 zile lucrătoare")

    def test_seller_without_country(self):
        self.assertEqual(prices.seller_name("Draeger (Germany)"), "Draeger")
        self.assertEqual(prices.seller_name("Firma (Grup) SRL"), "Firma (Grup) SRL")

    def test_country_names(self):
        self.assertEqual(prices.country_name("pl"), "Polonia")
        self.assertEqual(prices.country_name("DE"), "Germania")
        self.assertEqual(prices.country_name(""), "–")
        self.assertEqual(prices.country_name("XX"), "XX")

    def test_short_price(self):
        self.assertEqual(prices.short_price(12.345), 12.3)     # o zecimală
        self.assertEqual(prices.short_price(0.0412), 0.041)    # preț mic: păstrează zecimalele
        self.assertEqual(prices.short_price(0.35), 0.35)
        self.assertIsNone(prices.short_price(None))


class Stricter(unittest.TestCase):
    def row(self, seller, price, checked=prices.VERIFIED, url="https://a.ro"):
        return {"seller": seller, "url": url, "match": "Da", "price_shown": price, "unit_price": price,
                "late": False, "checked": checked, "notes": ""}

    def test_confirmed_first_and_doubtful_set_aside(self):
        good, other = prices.rank([
            self.row("Neconfirmat", 900, prices.UNCONFIRMED), self.row("A", 1000),
            self.row("B", 1100), self.row("Prea ieftin", 100),
            self.row("Europages (seller unknown)", 950, url="https://www.europages.com/x")])
        self.assertEqual([r["seller"] for r in good], ["A", "B", "Neconfirmat"])
        self.assertEqual({r["seller"]: r["reason"][:12] for r in other},
                         {"Prea ieftin": "Preț suspect", "Europages (seller unknown)": "Nu se știe c"})

    def test_sheet_weight(self):
        def kg(name, **more):
            return prices.piece_weight({"product_name": name, **more})
        self.assertAlmostEqual(kg("Tablă neagră LTG 20x2000x6000 mm"), 1884)
        self.assertAlmostEqual(kg("Tabla aluminiu 1 x 1000 x 2000"), 5.4)
        self.assertIsNone(kg("Tablă cutată 0.5x1000x2000"))
        self.assertIsNone(kg("Țeavă 40x40x3"))
        self.assertEqual(kg("Lingou zinc", unit_weight_kg=25), 25)


if __name__ == "__main__":
    unittest.main()
