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
    "https://cinko.com.tr/": '<a href="/iletisim">İletişim</a> Çinko külçe üretimi ' + "metal " * 80,
    "https://cinko.com.tr/iletisim": "Telefon: 0212 987 65 43",
    "https://zinc.ro/": "Vindem lingouri de zinc și aliaje. " + "metal " * 80,
    "https://zincare.ro/": "Servicii de zincare termică pentru table zincate. " + "metal " * 80,
}


class Phones(unittest.TestCase):
    def test_formats(self):
        for raw in ("0263 123 456", "+40 263 123 456", "0040263123456", "+40 (0)263.123.456",
                    "40263123456"):
            self.assertEqual(contacts.phone(raw), "0263 123 456", raw)
        self.assertEqual(contacts.phone("(021) 222 50 00"), "021 222 5000")
        self.assertEqual(contacts.phone("+36 1 987 6543"), "+3619876543")
        for raw, country, want in (("0212 987 65 43", "TR", "+902129876543"),
                                   ("+49 (0)711 987 650", "DE", "+49711987650"),
                                   ("+86 21 6598 7701", "CN", "+862165987701"),
                                   ("(01) 987-6543", "PE", "+5119876543"),
                                   ("+40 263 111 222", "TR", "0263 111 222")):
            self.assertEqual(contacts.phone(raw, country), want, raw)
        for raw in ("", None, "12345", "0700 000 000", "+1 234 567 890", "la cerere"):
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


@patch("contacts._get", side_effect=lambda url: PAGES.get(url, ""))
class ForeignAndProduct(unittest.TestCase):
    def test_local_number_on_foreign_site(self, _):
        self.assertEqual(contacts.find_phones("https://cinko.com.tr/", "+90 212 987 65 43", "TR"),
                         (["+902129876543"], contacts.ON_SITE))
        self.assertEqual(contacts.find_phones("https://cinko.com.tr/", "+90 212 111 22 33", "TR"),
                         (["+902121112233"], contacts.UNCONFIRMED))

    def test_two_sites_with_one_phone_are_one_company(self, _):
        same = {"phone_status": contacts.ON_SITE, "country": "RO", "notes": "", "sells": ""}
        rows = contacts._same_phone([
            {**same, "seller": "Turnătoria", "url": "https://a.ro", "phone": "0756 407 030",
             "on_site": contacts.SELLS},
            {**same, "seller": "Bara", "url": "https://b.ro", "phone": "0744 111 333, 0756 407 030",
             "on_site": contacts.SELLS},
            {**same, "seller": "Alta", "url": "https://c.ro", "phone": "0744 111 222",
             "on_site": contacts.SELLS}])
        self.assertEqual([r["seller"] for r in rows], ["Turnătoria", "Alta"])
        self.assertIn("Bara (b.ro)", rows[0]["notes"])

    def test_minimum_order_not_on_site_is_removed(self, _):
        with patch("contacts.working_url", new=lambda url: url):
            row = contacts.call_list([{"seller": "Zinc SRL", "url": "https://zinc.ro/",
                                       "sells": "Lingouri de zinc 99,99% (SHG, 100 kg MOQ)"}])[0]
        self.assertEqual(row["sells"], "Lingouri de zinc 99,99%, SHG")

    def test_product_on_site(self, _):
        def on(url, evidence=None, product="Lingouri de zinc"):
            return contacts.product_on_site(url, product, evidence, {})
        self.assertEqual(on("https://zinc.ro/"), contacts.SELLS)
        self.assertEqual(on("https://zincare.ro/"), contacts.NOT_SEEN)  # serviciu, nu lingouri
        self.assertEqual(on("https://cinko.com.tr/", "çinko külçe"), contacts.SELLS)
        self.assertEqual(on("https://cinko.com.tr/", "zinc ingots SHG"), contacts.NOT_SEEN)
        self.assertEqual(on("https://cinko.com.tr/", "metal", "Tablă inox"), contacts.NOT_SEEN)
        self.assertEqual(on("https://gol.ro/"), contacts.UNREAD)


if __name__ == "__main__":
    unittest.main()
