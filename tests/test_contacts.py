"""Teste pentru telefoanele furnizorilor (fără internet)."""

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import contacts  # noqa: E402

PAGES = {
    "https://otel.ro/": '<a href="/contacte">Contact</a> Depozit de tablă',
    "https://otel.ro/contacte": 'Tel: <b>0263</b> 123 456 <a href="tel:+40744555666">Sună</a>',
    "https://gol.ro/": "Fără telefon",
}


class Phones(unittest.TestCase):
    def test_formats(self):
        for raw in ("0263 123 456", "+40 263 123 456", "0040263123456", "+40 (0)263.123.456",
                    "40263123456"):
            self.assertEqual(contacts.phone(raw), "0263 123 456", raw)
        self.assertEqual(contacts.phone("(021) 222 50 00"), "021 222 5000")
        self.assertEqual(contacts.phone("+36 1 234 5678"), "+3612345678")
        for raw in ("", None, "12345", "0700 000 000", "la cerere"):
            self.assertIsNone(contacts.phone(raw))

    def test_reads_page_but_not_fax_iban_or_codes(self):
        page = ("<script>var x = '0744999888'</script>Fax: 0263 111 222 | Tel/Fax: 0263 333 444 "
                "RO49 BTRL 0240 1234 5678 9012 EAN 5940744123456 Mobil +40 (0)744-123-456")
        self.assertEqual(contacts.phones_in(page), ["0263 333 444", "0744 123 456"])


class WorkingUrl(unittest.TestCase):
    def test_invented_site_and_dead_page(self):
        with patch("contacts.public_host", return_value=False):
            self.assertIsNone(contacts.working_url("https://inventat.ro/tabla"))
            self.assertEqual(contacts.call_list([{"seller": "Inventat", "phone": "0213112233",
                                                  "url": "https://inventat.ro/tabla"}]), [])
        with patch("contacts.public_host", return_value=True):
            with patch("contacts.check_page", return_value=contacts.MISSING):
                self.assertEqual(contacts.working_url("https://otel.ro/x"), "https://otel.ro/")
            with patch("contacts.check_page", return_value="Neconfirmat"):
                self.assertEqual(contacts.working_url("https://otel.ro/x"), "https://otel.ro/x")


@patch("contacts.working_url", new=lambda url: url)
@patch("contacts._get", side_effect=lambda url: PAGES.get(url, ""))
class CallList(unittest.TestCase):
    def test_number_from_contact_page(self, _):
        self.assertEqual(contacts.find_phones("https://otel.ro/tabla"),
                         (["0744 555 666", "0263 123 456"], contacts.ON_SITE))

    def test_ai_number_is_first_only_if_on_site(self, _):
        self.assertEqual(contacts.find_phones("https://otel.ro/", "0263123456")[0][0], "0263 123 456")
        self.assertNotIn("0721 999 111", contacts.find_phones("https://otel.ro/", "0721999111")[0])
        self.assertEqual(contacts.find_phones("https://gol.ro/", "0721999111"),
                         (["0721 999 111"], contacts.UNCONFIRMED))

    def test_directory_phone_is_not_the_suppliers(self, get):
        self.assertEqual(contacts.find_phones("https://www.listafirme.ro/x"), ([], contacts.NOT_FOUND))
        get.assert_not_called()

    def test_each_supplier_once_and_phones_first(self, _):
        known = contacts.call_list([{"seller": "Gol", "url": "https://gol.ro/a"}])
        rows = contacts.call_list([{"seller": "Oțel SRL", "url": "https://otel.ro/a"},
                                   {"seller": "Otel", "url": "https://www.otel.ro/b"},
                                   {"seller": "Gol SRL", "url": "https://gol.ro/"}], known)
        self.assertEqual([s["seller"] for s in rows], ["Oțel SRL", "Gol"])


if __name__ == "__main__":
    unittest.main()
