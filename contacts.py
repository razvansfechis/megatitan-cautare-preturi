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

import net
import settings
from prices import CATALOGS, HEADERS, MISSING, check_page, on_site_of, plain, public_host

ON_SITE, UNCONFIRMED, NOT_FOUND = "Verificat", "Neconfirmat", "Negăsit"
SELLS, NOT_SEEN, UNREAD = "Da", "Nu am găsit", "–"  # apare produsul pe site-ul furnizorului?

# Site-uri unde telefonul din pagină este al site-ului, nu al furnizorului.
DIRECTORIES = (*CATALOGS, "emag.ro")

# Prefixul telefonic al fiecărei țări, pentru numerele scrise fără „+".
DIAL = {"RO": "40", "HU": "36", "PL": "48", "DE": "49", "AT": "43", "IT": "39", "CZ": "420",
        "SK": "421", "BG": "359", "SI": "386", "HR": "385", "ES": "34", "FR": "33", "NL": "31",
        "BE": "32", "PT": "351", "GR": "30", "SE": "46", "DK": "45", "FI": "358", "IE": "353",
        "LT": "370", "LV": "371", "EE": "372", "LU": "352", "MD": "373", "RS": "381", "UA": "380",
        "TR": "90", "CN": "86", "IN": "91", "JP": "81", "KR": "82", "TW": "886", "HK": "852",
        "SG": "65", "VN": "84", "TH": "66", "ID": "62", "MY": "60", "PH": "63", "KZ": "7",
        "UZ": "998", "AE": "971", "PK": "92", "BD": "880", "BR": "55", "PE": "51", "AR": "54",
        "CL": "56", "CO": "57", "BO": "591", "EC": "593", "UY": "598", "PY": "595", "VE": "58"}

_SEP = r"[\s().\-–/]*"
_RO_PHONE = re.compile(rf"(?<!\d)(?:\+{_SEP}40|0040|0){_SEP}(?:0{_SEP})?[2378](?:{_SEP}\d){{8}}(?!\d)")
_INTL_PHONE = re.compile(r"(?<![\d+])(?:\+|00)\s?[1-9](?:[\s().\-–/]{0,3}\d){7,14}(?!\d)")
_IBAN = re.compile(r"\bRO\d\d\s?[A-Z]{4}[\dA-Z ]{16,20}")
_TEL_LINK = re.compile(r"""href\s*=\s*["']\s*tel:([^"']+)["']""", re.I)
_JSON_PHONE = re.compile(r'"telephone"\s*:\s*"([^"]+)"', re.I)
_LINK = re.compile(r"""<a\b[^>]*?href\s*=\s*["']([^"'#]+)["'][^>]*>(.*?)</a>""", re.I | re.S)


# ----------------------------------------------------------------------------
# Numere de telefon
# ----------------------------------------------------------------------------


def phone(raw, country: str = "RO") -> str | None:
    """„+40 (0)263 123 456" -> „0263 123 456"; „0212 555 44 33" din Turcia -> „+902125554433"."""
    text = str(raw or "").strip()
    text = re.sub(r"\(0\)", "", text)  # „+49 (0)711" -> „+49 711"
    d = re.sub(r"\D", "", text)
    dial = DIAL.get(country, "")
    if text.startswith("00"):
        d, international = d[2:], True
    else:
        international = text.startswith(("+", "(+"))
    if len(set(d[-6:])) < 2 or "1234567" in d:
        return None  # număr de umplutură: 0700 000 000, +1 234 567 890
    if d.startswith("40") and (international or (country == "RO" and len(d) == 11)):
        d, international, country = "0" + d[2:].lstrip("0"), False, "RO"
    if not international and country == "RO":
        if not re.fullmatch(r"0[2378]\d{8}", d):
            return None
        if d.startswith(("021", "031")):  # București: prefix de 3 cifre
            return f"{d[:3]} {d[3:6]} {d[6:]}"
        return f"{d[:4]} {d[4:7]} {d[7:]}"
    if not international:
        if not dial or len(d) < 8:
            return None
        if not (d.startswith(dial) and len(d) >= len(dial) + 8):
            trunk = "06" if country == "HU" else "" if country == "IT" else "0"
            d = dial + (d.removeprefix(trunk) if trunk else d)
    return f"+{d}" if 9 <= len(d) <= 15 else None


def phones_in(page: str, country: str = "RO") -> list[str]:
    """Telefoanele dintr-o pagină: întâi cele pe care se poate apăsa, apoi cele din text."""
    found = [unquote(html_lib.unescape(x)) for x in _TEL_LINK.findall(page)]
    found += _JSON_PHONE.findall(page)
    text = re.sub(r"<(script|style)\b.*?</\1>", " ", page, flags=re.I | re.S)
    text = _IBAN.sub(" ", html_lib.unescape(re.sub(r"<[^>]+>", " ", text)))
    for pattern in (_RO_PHONE, _INTL_PHONE) if country == "RO" else (_INTL_PHONE,):
        for m in pattern.finditer(text):
            before = text[max(0, m.start() - 12):m.start()].lower()
            if re.search(r"fax|faks", before) and "tel" not in before:
                continue
            found.append(m.group(0))
    return list(dict.fromkeys(p for p in (phone(x, country) for x in found) if p))


# ----------------------------------------------------------------------------
# Site-ul furnizorului
# ----------------------------------------------------------------------------


def site(url: str) -> str:
    """„https://www.furnizor.ro/tabla" -> „furnizor.ro"."""
    return (urlparse(str(url or "")).hostname or "").removeprefix("www.")


def is_directory(url: str) -> bool:
    return on_site_of(url, DIRECTORIES)


def _get(url: str) -> str:
    """Pagina ca text, sau „" dacă nu se poate citi. Verificăm și fiecare redirecționare."""
    try:
        for _ in range(5):
            if not public_host(url):
                return ""
            with net.get(url, headers=HEADERS, timeout=(5, 10), stream=True,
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


_CONTACT = re.compile(r"contact|kontakt|kapcsolat|contatti|iletisim|contato|yhteys|επικοινων|"
                      r"контакт|联系")


def _contact_page(home: str, page: str) -> str:
    """Linkul „Contact" de pe prima pagină; dacă nu există, adresa obișnuită /contact."""
    for href, label in _LINK.findall(page):
        text = plain(html_lib.unescape(href + " " + re.sub(r"<[^>]+>", " ", label)))
        if _CONTACT.search(text.replace("ı", "i")):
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


def _written_on(number: str, pages: dict) -> bool:
    """Numărul e pe site, dar scris local: „0212 987 65 43" pentru +902129876543."""
    tail = r"[\s().\-–/]{0,3}".join(re.sub(r"\D", "", number)[-8:])
    text = html_lib.unescape(re.sub(r"<[^>]+>", " ", " ".join(pages.values())))
    return bool(re.search(rf"{tail}(?!\d)", text))


def find_phones(url: str, claimed: str = "", country: str = "RO",
                pages: dict | None = None) -> tuple[list[str], str]:
    """Întoarce (telefoane, stare). `claimed` este numărul spus de AI, dacă există.

    În `pages` rămân paginile citite, ca să nu le descărcăm încă o dată.
    """
    pages = {} if pages is None else pages
    said = phone(claimed, country)
    found: list[str] = []
    if site(url) and not is_directory(url):
        p = urlparse(url)
        home = f"{p.scheme}://{p.netloc}/"
        pages[home] = _get(home)
        found += phones_in(pages[home], country)
        # Prima pagină nu răspunde: mai încercăm doar linkul dat, nu și /contact.
        for next_page in ([_contact_page(home, pages[home])] if pages[home] else []) + [url]:
            if found and (not said or said in found):
                break
            if next_page not in pages:
                pages[next_page] = _get(next_page)
                found += phones_in(pages[next_page], country)
    found = list(dict.fromkeys(found))
    if said and said not in found and _written_on(said, pages):
        found.append(said)
    if said in found:
        found.remove(said)
        found.insert(0, said)
    if found:
        return found[:settings.PHONES_PER_SUPPLIER], ON_SITE
    return ([said], UNCONFIRMED) if said else ([], NOT_FOUND)


# ----------------------------------------------------------------------------
# Produsul: îl vinde furnizorul? Căutăm numele lui pe paginile citite de pe site.
# ----------------------------------------------------------------------------

_COMMON = {"din", "pentru", "sau", "with", "for", "cel", "cea", "mic", "mare", "tip", "buc"}
_MATERIALS = {"zinc", "inox", "alumin", "cupr", "alam", "plumb", "bronz", "zincat"}


def _stem(word: str) -> str:
    """„tablă", „table" -> „tabl"; „lingou", „lingouri" -> „lingou"."""
    m = re.match(r"(\w+ou)(?:l|ri|rile|rilor|lui)?$", word)
    if m:
        return m.group(1)
    base = re.sub(r"(?:urilor|urile|elor|ilor|uri|ului|ul)$", "", word).rstrip("aeiou")
    return base if len(base) >= 3 else word


def stems(text: str) -> list[str]:
    words = re.findall(r"[a-z]{3,}", plain(text))
    return list(dict.fromkeys(_stem(w) for w in words if w not in _COMMON))


# Materialul în limbile în care căutăm: o firmă „de zinc" trebuie să scrie undeva zinc.
_MATERIAL_WORDS = {
    "zinc": r"zin[ck]|cinko|cink|cynk|锌|鋅|亜鉛|아연|цинк|ψευδαργυρ",
    "alumin": r"alum[iy]n|aluin|铝|鋁|アルミ|알루미늄|алюмин|αλουμιν",
    "cupr": r"copper|kupfer|cuivre|rame|cobre|bakir|miedz|铜|銅|구리|медь|χαλκ",
    "inox": r"inox|stainless|edelstahl|rostfrei|paslanmaz|nierdzewn|nerez|rozsdamentes|不锈钢|нержав",
}


def product_on_site(url: str, product: str, evidence: str | None, pages: dict) -> str:
    """Apare produsul pe site?

    România: căutăm numele produsului și materialul („lingou" + „zinc"). În alte limbi, căutăm
    cuvintele pe care AI-ul spune că le-a copiat de pe site.
    """
    if not site(url) or is_directory(url):
        return UNREAD
    if url not in pages:
        pages[url] = _get(url)
    text = re.sub(r"<(script|style)\b.*?</\1>", " ", " ".join(pages.values()), flags=re.I | re.S)
    text = plain(html_lib.unescape(re.sub(r"<[^>]+>", " ", text)))
    if len(text) < 300:
        return UNREAD  # pagină goală sau protejată
    if site(url).endswith(".ro"):
        wanted = stems(product)
        if not wanted:
            return UNREAD
        need = {wanted[0], *(w for w in wanted if w in _MATERIALS)}
        return SELLS if need <= set(stems(text)) else NOT_SEEN
    for material, words_for_it in _MATERIAL_WORDS.items():
        if material in stems(product) and not re.search(words_for_it, text):
            return NOT_SEEN
    if evidence is None:
        return UNREAD
    words = [w for w in re.findall(r"[^\W\d_]{2,}", plain(evidence)) if w not in _COMMON]
    return SELLS if words and sum(w in text for w in words) >= 0.6 * len(words) else NOT_SEEN


# ----------------------------------------------------------------------------
# Lista „De sunat"
# ----------------------------------------------------------------------------


def from_offers(others: list[dict]) -> list[dict]:
    """Furnizorii găsiți deja la căutarea de prețuri, dar care nu afișează prețul."""
    return [{"seller": r["seller"], "country": r["country"], "url": r["url"],
             "sells": r["product"], "city": "", "phone": "", "notes": r["notes"]}
            for r in others if r["price_shown"] is None and r["match"] != "Nu"
            and r["checked"] != MISSING]


def confirmed(s: dict) -> bool:
    """Firmă reală: telefonul e pe site-ul ei, iar produsul nu lipsește de acolo."""
    return s["phone_status"] == ON_SITE and s.get("on_site") != NOT_SEEN


def _key(s: dict) -> str:
    return plain(s["seller"]) if is_directory(s["url"]) or not site(s["url"]) else site(s["url"])


def call_list(suppliers: list[dict], already: list[dict] = (), product: str = "") -> list[dict]:
    """Verifică fiecare furnizor și întoarce lista completă: confirmații primii, apoi pe țări."""
    seen, new = {_key(s) for s in already}, []
    for raw in suppliers:
        s = {k: str(raw.get(k) or "").strip()
             for k in ("seller", "country", "url", "sells", "city", "phone", "notes")}
        s["country"] = s["country"].upper()[:2] or ("RO" if site(s["url"]).endswith(".ro") else "")
        if "evidence" in raw:
            s["evidence"] = str(raw["evidence"] or "").strip()
        if s["seller"] and _key(s) not in seen:
            seen.add(_key(s))
            new.append(s)
    with ThreadPoolExecutor(max_workers=16) as pool:
        checked = [s for s in pool.map(lambda s: _inspect(s, product), new) if s]
    return sorted(_same_phone([*already, *checked]), key=lambda s: (
        not confirmed(s), s.get("country", "RO") != "RO", s.get("country", "RO"),
        s["phone_status"] != ON_SITE))


def _same_phone(rows: list[dict]) -> list[dict]:
    """Două site-uri cu același telefon verificat sunt aceeași firmă: un singur rând."""
    out, owner = [], {}
    for s in rows:
        phones = s["phone"].split(", ") if s["phone_status"] == ON_SITE and s["phone"] else []
        first = next((owner[p] for p in phones if p in owner), None)
        if first is not None and first.get("country") == s.get("country"):
            if confirmed(s) and not confirmed(first):  # păstrăm varianta verificată
                first["on_site"], first["url"] = s.get("on_site"), s["url"]
            note = f"același telefon: {s['seller']} ({site(s['url'])})"
            if site(s["url"]) not in first["notes"]:
                first["notes"] = " · ".join(x for x in (first["notes"], note) if x)
            continue
        s = dict(s)
        out.append(s)
        owner.update(dict.fromkeys(phones, s))
    return out


_MOQ = re.compile(r"\bmoq\b|min(?:imum|\.)? order|comanda minima|cantitate minima")


def _inspect(s: dict, product: str) -> dict | None:
    """Verifică o firmă pe site-ul ei. None = site-ul nu există."""
    url = working_url(s["url"])
    if url is None:
        return None
    pages: dict[str, str] = {}
    evidence = s.pop("evidence", None)
    phones, status = find_phones(url, s["phone"], s["country"], pages)
    if not _MOQ.search(plain(" ".join(pages.values()))):  # comandă minimă care nu e pe site
        for field in ("sells", "notes"):
            if _MOQ.search(plain(s[field])):
                parts = re.split(r"[;(|·]|,(?!\d)| - ", s[field])
                s[field] = ", ".join(p.strip(" )") for p in parts
                                     if p.strip(" )") and not _MOQ.search(plain(p)))
    return {**s, "url": url, "phone": ", ".join(phones), "phone_status": status,
            "on_site": product_on_site(url, product, evidence, pages)}
