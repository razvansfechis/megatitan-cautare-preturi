"""Telefoanele furnizorilor, fără AI: le citim direct de pe site-ul fiecăruia.

AI-ul poate greși un număr de telefon. De aceea căutăm numărul pe site-ul furnizorului
(prima pagină, pagina de contact, pagina găsită) și spunem clar dacă l-am găsit acolo.
"""

from __future__ import annotations

import html as html_lib
import re
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import unquote, urljoin, urlparse

import requests

import settings
from prices import HEADERS, MISSING, check_page, plain, public_host

ON_SITE, UNCONFIRMED, NOT_FOUND = "Verificat", "Neconfirmat", "Negăsit"

# Site-uri unde telefonul din pagină este al site-ului, nu al furnizorului.
DIRECTORIES = ("listafirme.ro", "listafirme.eu", "paginiaurii.ro", "termene.ro", "risco.ro",
               "firme.info", "totalfirme.ro", "confidas.ro", "europages.ro", "europages.com",
               "europages.co.uk", "kompass.com", "olx.ro", "publi24.ro", "emag.ro", "facebook.com",
               "linkedin.com", "instagram.com", "google.com", "alibaba.com", "made-in-china.com")

_SEP = r"[\s().\-–/]*"
_RO_PHONE = re.compile(rf"(?<!\d)(?:\+{_SEP}40|0040|0){_SEP}(?:0{_SEP})?[2378](?:{_SEP}\d){{8}}(?!\d)")
_IBAN = re.compile(r"\bRO\d\d\s?[A-Z]{4}[\dA-Z ]{16,20}")
_TEL_LINK = re.compile(r"""href\s*=\s*["']\s*tel:([^"']+)["']""", re.I)
_JSON_PHONE = re.compile(r'"telephone"\s*:\s*"([^"]+)"', re.I)
_LINK = re.compile(r"""<a\b[^>]*?href\s*=\s*["']([^"'#]+)["'][^>]*>(.*?)</a>""", re.I | re.S)


# ----------------------------------------------------------------------------
# Numere de telefon
# ----------------------------------------------------------------------------


def phone(raw) -> str | None:
    """„+40 (0)263 123 456" -> „0263 123 456". Numerele din alte țări rămân cu prefix (+36...)."""
    text = str(raw or "").strip()
    d = re.sub(r"\D", "", text)
    international = text.startswith(("+", "(+", "00"))
    if text.startswith("00"):
        d = d[2:]
    if d.startswith("40") and (international or len(d) == 11):
        d, international = "0" + d[2:].lstrip("0"), False
    if not international:
        ok = re.fullmatch(r"0[2378]\d{8}", d) and len(set(d[3:])) > 1  # nu 0700000000
        if ok and d.startswith(("021", "031")):  # București: prefix de 3 cifre
            return f"{d[:3]} {d[3:6]} {d[6:]}"
        return f"{d[:4]} {d[4:7]} {d[7:]}" if ok else None
    return f"+{d}" if 8 <= len(d) <= 15 else None


def phones_in(page: str) -> list[str]:
    """Telefoanele dintr-o pagină: întâi cele pe care se poate apăsa, apoi cele din text."""
    found = [unquote(html_lib.unescape(x)) for x in _TEL_LINK.findall(page)]
    found += _JSON_PHONE.findall(page)
    text = re.sub(r"<(script|style)\b.*?</\1>", " ", page, flags=re.I | re.S)
    text = _IBAN.sub(" ", html_lib.unescape(re.sub(r"<[^>]+>", " ", text)))
    for m in _RO_PHONE.finditer(text):
        before = text[max(0, m.start() - 12):m.start()].lower()
        if "fax" in before and "tel" not in before:
            continue
        found.append(m.group(0))
    return list(dict.fromkeys(p for p in map(phone, found) if p))


# ----------------------------------------------------------------------------
# Site-ul furnizorului
# ----------------------------------------------------------------------------


def site(url: str) -> str:
    """„https://www.furnizor.ro/tabla" -> „furnizor.ro"."""
    return (urlparse(str(url or "")).hostname or "").removeprefix("www.")


def is_directory(url: str) -> bool:
    host = site(url)
    return any(host == d or host.endswith("." + d) for d in DIRECTORIES)


def _get(url: str) -> str:
    """Pagina ca text, sau „" dacă nu se poate citi. Verificăm și fiecare redirecționare."""
    try:
        for _ in range(5):
            if not public_host(url):
                return ""
            with requests.get(url, headers=HEADERS, timeout=10, stream=True,
                              allow_redirects=False) as r:
                if r.is_redirect:
                    url = urljoin(url, r.headers["location"])
                    continue
                if r.status_code >= 400:
                    return ""
                return r.raw.read(3_000_000, decode_content=True).decode("utf-8", "ignore")
    except (requests.RequestException, OSError, ValueError, LookupError):
        pass
    except Exception as e:  # erori de citire din urllib3, care nu trec prin requests
        if not type(e).__module__.startswith("urllib3"):
            raise
    return ""


def _contact_page(home: str, page: str) -> str:
    """Linkul „Contact" de pe prima pagină; dacă nu există, adresa obișnuită /contact."""
    for href, label in _LINK.findall(page):
        if "contact" in plain(href + " " + re.sub(r"<[^>]+>", " ", label)):
            url = urljoin(home, html_lib.unescape(href.strip()))
            if site(url) == site(home):
                return url
    return urljoin(home, "/contact")


def working_url(url: str) -> str | None:
    """Linkul de arătat: pagina, sau prima pagină a site-ului dacă pagina nu mai există.

    None = site-ul nu există deloc, deci furnizorul e cel mai probabil inventat de AI.
    """
    if not url:
        return ""
    if not public_host(url):
        return None
    p = urlparse(url)
    return f"{p.scheme}://{p.netloc}/" if check_page(url, None) == MISSING else url


def find_phones(url: str, claimed: str = "") -> tuple[list[str], str]:
    """Întoarce (telefoane, stare). `claimed` este numărul spus de AI, dacă există."""
    said = phone(claimed)
    found: list[str] = []
    if site(url) and not is_directory(url):
        p = urlparse(url)
        home = f"{p.scheme}://{p.netloc}/"
        page = _get(home)
        found += phones_in(page)
        if not found or (said and said not in found):
            found += phones_in(_get(_contact_page(home, page)))
        if (not found or (said and said not in found)) and url.rstrip("/") != home.rstrip("/"):
            found += phones_in(_get(url))
    found = list(dict.fromkeys(found))
    if said in found:
        found.remove(said)
        found.insert(0, said)
    if found:
        return found[:settings.PHONES_PER_SUPPLIER], ON_SITE
    return ([said], UNCONFIRMED) if said else ([], NOT_FOUND)


# ----------------------------------------------------------------------------
# Lista „De sunat"
# ----------------------------------------------------------------------------


def from_offers(others: list[dict]) -> list[dict]:
    """Furnizorii găsiți deja la căutarea de prețuri, dar care nu afișează prețul."""
    return [{"seller": r["seller"], "url": r["url"], "sells": r["product"], "city": "",
             "phone": "", "notes": r["notes"]}
            for r in others if r["price_shown"] is None and r["match"] != "Nu"
            and r["checked"] != "Pagină inexistentă"]


def _key(s: dict) -> str:
    return plain(s["seller"]) if is_directory(s["url"]) or not site(s["url"]) else site(s["url"])


def call_list(suppliers: list[dict], already: list[dict] = ()) -> list[dict]:
    """Adaugă telefoanele și întoarce lista completă: fiecare furnizor o dată, cei cu telefon primii."""
    seen, new = {_key(s) for s in already}, []
    for raw in suppliers:
        s = {k: str(raw.get(k) or "").strip()
             for k in ("seller", "url", "sells", "city", "phone", "notes")}
        if s["seller"] and _key(s) not in seen:
            seen.add(_key(s))
            new.append(s)
    with ThreadPoolExecutor(max_workers=8) as pool:
        urls = list(pool.map(lambda s: working_url(s["url"]), new))
        new = [{**s, "url": u} for s, u in zip(new, urls) if u is not None]
        results = list(pool.map(lambda s: find_phones(s["url"], s["phone"]), new))
    for s, (phones, status) in zip(new, results):
        s["phone"], s["phone_status"] = ", ".join(phones), status
    order = {ON_SITE: 0, UNCONFIRMED: 1, NOT_FOUND: 2}
    return sorted([*already, *new], key=lambda s: order[s["phone_status"]])
