"""Calcule de preț, fără AI: curs valutar, TVA, unități, verificarea prețului pe pagină, ordonare.

Totul de aici e cod simplu, deci nu costă nimic la rulare.
"""

from __future__ import annotations

import ipaddress
import re
import socket
import statistics
import time
import unicodedata
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlparse

import requests

import net
import settings

# ----------------------------------------------------------------------------
# Text fără diacritice (oamenii scriu „tabla", nu „tablă")
# ----------------------------------------------------------------------------


def plain(text: str) -> str:
    """„Tablă HRC" -> „tabla hrc": fără diacritice, litere mici, spații normale."""
    text = unicodedata.normalize("NFKD", str(text))
    text = "".join(c for c in text if not unicodedata.combining(c))
    return " ".join(text.lower().split())


# ----------------------------------------------------------------------------
# Numere scrise în stil românesc sau englezesc: „4,5", „1.234,56", „1 234.56"
# ----------------------------------------------------------------------------


def to_number(value) -> float | None:
    """Transformă un preț/cantitate în număr. Acceptă virgulă sau punct zecimal."""
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        return float(value)
    # „1.000" e ambiguu (o mie sau unu virgulă zero); la cantități și prețuri
    # românești înseamnă aproape mereu o mie, deci alegem varianta mai mare.
    options = number_readings(str(value))
    return max(options) if options else None


def number_readings(token: str) -> set[float]:
    """Toate felurile rezonabile în care poate fi citit un număr scris pe o pagină.

    „1.234" poate fi 1234 (mii) sau 1,234 (zecimale), așa că întoarce ambele.
    """
    t = re.sub(r"[\s  ']", "", token.strip())
    t = re.sub(r"[^\d.,]", "", t)
    if not t or not any(c.isdigit() for c in t):
        return set()
    out: set[float] = set()

    def add(s: str) -> None:
        try:
            out.add(float(s))
        except ValueError:
            pass

    has_dot, has_comma = "." in t, "," in t
    if has_dot and has_comma:
        dec = "." if t.rfind(".") > t.rfind(",") else ","
        thousands = "," if dec == "." else "."
        add(t.replace(thousands, "").replace(dec, "."))
    elif has_dot or has_comma:
        sep = "." if has_dot else ","
        parts = t.split(sep)
        if len(parts) == 2:
            add(parts[0] + "." + parts[1])           # separator zecimal
            if len(parts[1]) == 3:
                add(parts[0] + parts[1])            # separator de mii
        elif all(len(p) == 3 for p in parts[1:]):
            add("".join(parts))                     # 1.234.567
    else:
        add(t)
    return out


# ----------------------------------------------------------------------------
# Unități de măsură
# ----------------------------------------------------------------------------

UNITS = ["buc", "kg", "t", "m", "m2", "l", "set", "rola", "pachet"]

# unitate -> (familie, factor față de unitatea de bază a familiei)
_UNIT = {
    "buc": ("count", 1), "kg": ("mass", 1), "t": ("mass", 1000), "g": ("mass", 0.001),
    "100kg": ("mass", 100), "m": ("length", 1), "mm": ("length", 0.001),
    "m2": ("area", 1), "l": ("volume", 1), "set": ("set", 1), "rola": ("roll", 1),
    "pachet": ("pack", 1),
}
_SYNONYMS = {
    "pc": "buc", "pcs": "buc", "bucati": "buc", "bucata": "buc", "bc": "buc", "piece": "buc",
    "pieces": "buc", "each": "buc", "ea": "buc", "stk": "buc", "stuck": "buc", "szt": "buc",
    "tone": "t", "tona": "t", "tonne": "t", "ton": "t", "to": "t", "mt": "t",
    "kgs": "kg", "kilogram": "kg", "kilograme": "kg",
    "metru": "m", "metri": "m", "ml": "m", "lm": "m", "meter": "m", "metre": "m",
    "mp": "m2", "m²": "m2", "sqm": "m2",
    "litru": "l", "litri": "l", "liter": "l", "litre": "l",
    "roll": "rola", "role": "rola", "spool": "rola", "bobina": "rola",
    "pack": "pachet", "pachete": "pachet", "cutie": "pachet", "cutii": "pachet", "box": "pachet",
    "carton": "pachet", "bax": "pachet", "bag": "pachet", "sac": "pachet",
    "seturi": "set", "kit": "set",
}


def unit(u: str | None) -> str | None:
    """Numele standard al unei unități: „bucăți" -> „buc", „tone" -> „t"."""
    if not u:
        return None
    u = plain(u).replace(" ", "").lstrip("/").rstrip(".")
    return _SYNONYMS.get(u, u)


def price_per_unit(price: float, from_unit: str | None, to_unit: str | None,
                   pack_size: float | None = None) -> float | None:
    """Preț pe „from_unit" -> preț pe „to_unit". None dacă unitățile nu se pot compara."""
    fu, tu = unit(from_unit), unit(to_unit)
    if fu is None or tu is None:
        return None
    if fu == tu:
        return price
    if fu == "pachet" and pack_size:   # preț pe cutie de N -> preț pe bucată (sau kg, m...)
        return price / pack_size if tu in ("buc", "kg", "m", "l", "m2") else None
    a, b = _UNIT.get(fu), _UNIT.get(tu)
    if not a or not b or a[0] != b[0]:
        return None
    return price / a[1] * b[1]


# Densități (kg/dm³), după cuvinte din numele produsului; restul tablelor sunt din oțel.
_DENSITY = [("alumin", 2.7), ("inox", 7.9), ("stainless", 7.9), ("cupru", 8.96), ("alama", 8.5)]
_SHEET = re.compile(r"\b(tabla|table|placa|foaie|sheet|plate|blech|platte|blacha)\b")
_NOT_FLAT = re.compile(r"cutat|trapez|perfor|expand|tigla|ondulat|corrugat|polistiren|sandwich")
_BY = r"\s*(?:mm)?\s*[x×*]\s*"
_SIZES = re.compile(rf"(\d+(?:[.,]\d+)?){_BY}(\d+(?:[.,]\d+)?){_BY}(\d+(?:[.,]\d+)?)")


def piece_weight(offer: dict) -> float | None:
    """Greutatea unei bucăți, în kg: din dimensiunile tablei sau cea scrisă pe pagină.

    „Tablă neagră 20x2000x6000" -> 20 × 2000 × 6000 mm × 7,85 = 1884 kg.
    """
    name = plain(offer.get("product_name") or "")
    m = _SIZES.search(name)
    if m and _SHEET.search(name) and not _NOT_FLAT.search(name):
        thick, width, length = sorted(float(x.replace(",", ".")) for x in m.groups())
        if 0.3 <= thick <= 200 and width >= 500 and length <= 15_000:
            density = next((d for word, d in _DENSITY if word in name), 7.85)
            return thick * width * length * density / 1_000_000
    stated = to_number(offer.get("unit_weight_kg"))
    return stated if stated and stated > 0 else None


# ----------------------------------------------------------------------------
# TVA și curs valutar
# ----------------------------------------------------------------------------


def without_vat(amount: float | None, vat_included, country: str | None) -> float | None:
    """Scoate TVA-ul dacă prețul îl include. „Neclar" (None) rămâne cum e."""
    if amount is None:
        return None
    if vat_included is True or str(vat_included).lower() == "true":
        rate = settings.VAT_RATES.get((country or "").upper()[:2], settings.VAT_RATES["DEFAULT"])
        return amount / (1 + rate / 100)
    return amount


ECB_URL = "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml"
_fx: dict = {"rates": None, "at": 0.0, "source": ""}


def fx_rates() -> dict[str, float]:
    """Cursurile zilei de la Banca Centrală Europeană (1 EUR = x). Reîncărcate la 6 ore."""
    if _fx["rates"] and time.time() - _fx["at"] < 6 * 3600:
        return _fx["rates"]
    rates = dict(settings.FALLBACK_FX)
    source = "cursuri de rezervă din settings.py"
    try:
        r = net.get(ECB_URL, timeout=10)
        r.raise_for_status()
        day = None
        for el in ET.fromstring(r.content).iter():
            if el.get("time"):
                day = el.get("time")
            if el.get("currency") and el.get("rate"):
                rates[el.get("currency")] = float(el.get("rate"))
        source = f"curs BCE din {day}"
    except Exception:
        pass  # fără internet sau BCE indisponibil: rămân cursurile de rezervă
    _fx.update(rates=rates, at=time.time(), source=source)
    return rates


def fx_source() -> str:
    return _fx["source"]


def to_ron(amount: float | None, currency: str | None, rates: dict[str, float]) -> float | None:
    if amount is None:
        return None
    cur = (currency or "RON").upper().strip().replace("LEI", "RON")
    cur = {"€": "EUR", "$": "USD", "£": "GBP", "FT": "HUF", "ZL": "PLN", "ZŁ": "PLN"}.get(cur, cur)
    if cur == "RON":
        return amount
    if cur not in rates or "RON" not in rates:
        return None
    return amount / rates[cur] * rates["RON"]


# ----------------------------------------------------------------------------
# Totul în română: numele țărilor, termenele de livrare și stocul
# ----------------------------------------------------------------------------

COUNTRIES = {
    "RO": "România", "HU": "Ungaria", "PL": "Polonia", "DE": "Germania", "AT": "Austria",
    "IT": "Italia", "CZ": "Cehia", "SK": "Slovacia", "BG": "Bulgaria", "SI": "Slovenia",
    "HR": "Croația", "ES": "Spania", "FR": "Franța", "NL": "Olanda", "BE": "Belgia",
    "PT": "Portugalia", "GR": "Grecia", "SE": "Suedia", "DK": "Danemarca", "FI": "Finlanda",
    "IE": "Irlanda", "LT": "Lituania", "LV": "Letonia", "EE": "Estonia", "LU": "Luxemburg",
    "CY": "Cipru", "MT": "Malta", "MD": "Moldova", "RS": "Serbia", "UA": "Ucraina",
    "TR": "Turcia", "CN": "China", "GB": "Marea Britanie", "UK": "Marea Britanie",
    "CH": "Elveția", "NO": "Norvegia", "US": "SUA", "IN": "India", "JP": "Japonia",
    "KR": "Coreea de Sud", "TW": "Taiwan", "HK": "Hong Kong", "SG": "Singapore", "VN": "Vietnam",
    "TH": "Thailanda", "ID": "Indonezia", "MY": "Malaysia", "PH": "Filipine", "KZ": "Kazahstan",
    "UZ": "Uzbekistan", "AE": "Emiratele Arabe Unite", "PK": "Pakistan", "BD": "Bangladesh",
    "BR": "Brazilia", "PE": "Peru", "AR": "Argentina", "CL": "Chile", "CO": "Columbia",
    "BO": "Bolivia", "EC": "Ecuador", "UY": "Uruguay", "PY": "Paraguay", "VE": "Venezuela",
}


def country_name(code: str | None) -> str:
    """„PL" -> „Polonia". Codurile necunoscute rămân cum sunt; lipsă -> „–"."""
    code = (code or "").strip().upper()[:2]
    return COUNTRIES.get(code, code or "–")


# Cuvintele din alte limbi care apar des la livrare și stoc. AI-ul traduce oricum textele;
# lista aceasta e plasa de siguranță (și repară rezultatele vechi, salvate înainte).
# Ordinea contează: expresiile lungi înaintea cuvintelor simple.
_RO_WORDS = [
    # stoc
    (r"not in stock|out of stock|sold out|nicht (?:auf lager|lieferbar)|ausverkauft|"
     r"brak w magazynie|niedostępn\w*|nincs raktáron|není skladem|esaurit\w*|"
     r"non disponibil\w*|agotad\w*|rupture de stock", "stoc epuizat"),
    (r"in stock|on stock|auf lager|lagernd|na stanie|na magazynie|w magazynie|dostępn\w*|"
     r"raktáron|raktárról|skladem|na skladě|disponibil\w* (?:in|a) magazzino|in magazzino|"
     r"en stock|na zalihi|na skladištu|na zalogi|na sklade|skladom|в наличност", "în stoc"),
    (r"available|disponible|verfügbar|lieferbar|dostupno|dostopno|dostupné", "disponibil"),
    (r"on request|upon request|auf anfrage|na zamówienie|na zapytanie|rendelésre|"
     r"na objednávku|su richiesta|bajo pedido|sur demande", "la cerere"),
    (r"lieferzeit|delivery time|czas (?:dostawy|realizacji)|szállítási idő|dodací lhůta|"
     r"tempi di consegna|plazo de entrega|délai de livraison", "livrare"),
    # zile lucrătoare
    (r"business days?|working days?|werktage?n?|arbeitstage?n?|dni robocz\w*|dzień roboczy|"
     r"munkanap\w*|pracovní(?:ch)? dn[ůíy]|giorni lavorativi|días hábiles|días laborables|"
     r"jours ouvrés|jours ouvrables|werkdagen|radnih dana|radna dana|delovnih dni|delovni dnevi|"
     r"pracovných dní|работни дни", "zile lucrătoare"),
    # săptămâni / luni / zile
    (r"weeks|wochen|tygodni\w*|hetek|hét|týdn[ůy]|týdny|settimane|semanas|semaines|weken|"
     r"tjedna|tjedni|tednov|tedna|tedni|týždn[eií]\w*|седмици|недели", "săptămâni"),
    (r"week|woche|tydzień|týden|settimana|semana|semaine|tjedan|teden|týždeň|седмица",
     "săptămână"),
    (r"months|monate[n]?|miesi[ęą]c[ey]|miesięcy|hónap\w*|měsíc[eů]\w*|mesi|meses|mois|maanden",
     "luni"),
    (r"month|monat|miesiąc|měsíc", "lună"),
    (r"days|tage[n]?|dni|napok|nap|dn[ůy]|dní|giorni|días|jours|dagen|dana|dnevi|дни|дена",
     "zile"),
    (r"day|tag|dzień|den|giorno|día|jour|dag|dan|ден", "zi"),
]
_RO_PATTERNS = [(re.compile(rf"(?<!\w)(?:{p})(?!\w)", re.I), ro) for p, ro in _RO_WORDS]


def in_romanian(text: str | None) -> str:
    """„3-4 tygodnie" -> „3-4 săptămâni", „auf Lager" -> „în stoc". Textul românesc rămâne la fel."""
    text = str(text or "").strip()
    for pattern, ro in _RO_PATTERNS:
        text = pattern.sub(ro, text)
    return text


_COUNTRY_WORDS = {
    "germany", "deutschland", "italy", "italia", "croatia", "hrvatska", "poland", "polska",
    "hungary", "magyarország", "austria", "österreich", "czechia", "czech republic", "slovakia",
    "bulgaria", "slovenia", "spain", "france", "netherlands", "belgium", "portugal", "greece",
    "romania", "românia", "turkey", "türkiye", "china", "uk", "united kingdom", "usa",
    "switzerland", "eu", *{c.lower() for c in COUNTRIES}, *{n.lower() for n in COUNTRIES.values()},
}
_TRAILING = re.compile(r"\s*[(\[]\s*([^()\[\]]+?)\s*[)\]]\s*$")


def seller_name(name: str | None) -> str:
    """„Draeger (Germany)" -> „Draeger": țara are coloana ei, nu stă lipită de nume."""
    name = str(name or "").strip()
    m = _TRAILING.search(name)
    if m and m.group(1).lower() in _COUNTRY_WORDS and m.start() > 0:
        name = name[: m.start()].strip()
    return name or "?"


def price_decimals(value: float) -> int:
    """Câte zecimale arătăm: una de obicei, până la 3 la prețurile foarte mici (sub 1 leu)."""
    return 3 if abs(value) < settings.SMALL_PRICE else 1


def short_price(value: float | None) -> float | None:
    """12.345 -> 12.3; dar 0.0412 -> 0.041 (prețurile mici își păstrează zecimalele)."""
    return None if value is None else round(value, price_decimals(value))


# ----------------------------------------------------------------------------
# O ofertă găsită de AI -> rând de tabel, cu prețul pe unitate, în lei fără TVA
# ----------------------------------------------------------------------------


def normalise(offer: dict, request: dict, rates: dict[str, float]) -> dict:
    want_unit = unit(request.get("unit"))
    price = to_number(offer.get("price"))
    pack = to_number(offer.get("pack_size"))
    ship = to_number(offer.get("shipping_cost"))
    min_order = to_number(offer.get("min_order"))
    country = (offer.get("seller_country") or "").upper()[:2]
    vat = offer.get("vat_included")

    notes: list[str] = []
    unit_price = None
    if price is not None:
        ron = to_ron(without_vat(price, vat, country), offer.get("currency"), rates)
        if ron is None:
            notes.append(f"monedă necunoscută ({offer.get('currency')})")
        else:
            unit_price = price_per_unit(ron, offer.get("price_unit"), want_unit, pack)
            if unit_price is None and unit(offer.get("price_unit")) == "buc":
                kg = piece_weight(offer)
                if kg and _UNIT.get(want_unit or "", ("",))[0] == "mass":
                    unit_price = price_per_unit(ron / kg, "kg", want_unit)
                    notes.append(f"preț calculat la {kg:.0f} kg/buc" if kg >= 10 else
                                 f"preț calculat la {kg:.2f} kg/buc".replace(".", ","))
            if unit_price is None:
                notes.append(f"preț pe {offer.get('price_unit') or '?'}, nu pe {want_unit}")
        if vat is None or str(vat).lower() in ("null", "none", ""):
            notes.append("TVA neclar")
    ship_ron = to_ron(without_vat(ship, vat, country), offer.get("currency"), rates) if ship else None
    if min_order and min_order > 1:
        notes.append(f"comandă minimă {min_order:g} {unit(offer.get('price_unit')) or ''}".strip())
    if ship == 0:
        notes.append("transport inclus")
    elif ship_ron:
        notes.append(f"transport {ship_ron:.0f} lei")
    elif unit_price is not None:
        notes.append("transport neinclus")  # contează când comparăm țări diferite
    if offer.get("notes"):
        notes.append(str(offer["notes"]))

    delivery_days = to_number(offer.get("delivery_days"))
    deadline = to_number(request.get("deadline_days")) or 0
    return {
        "seller": seller_name(offer.get("seller")),
        "country": country,
        "product": offer.get("product_name") or "",
        "url": offer.get("url") or "",
        "unit_price": round(unit_price, 4) if unit_price is not None else None,
        "delivery": in_romanian(offer.get("delivery_text")) or (
            "neprecizat" if delivery_days is None else f"{delivery_days:g} zile"),
        "delivery_days": delivery_days,
        "late": bool(deadline and delivery_days and delivery_days > deadline),
        "stock": in_romanian(offer.get("availability")),
        "match": {"full": "Complet", "partial": "Parțial", "no": "Nu"}.get(
            offer.get("spec_match"), "Parțial"),
        "mismatches": offer.get("mismatches") or "",
        "notes": "; ".join(notes),
        "price_shown": price,
        "checked": "",
        "rating": None,
    }


# ----------------------------------------------------------------------------
# Verificarea prețului pe pagina furnizorului (descărcăm pagina și căutăm numărul)
# ----------------------------------------------------------------------------

# Cataloage și site-uri de anunțuri: acolo nu se vede sigur cine vinde.
CATALOGS = ("listafirme.ro", "listafirme.eu", "paginiaurii.ro", "termene.ro", "risco.ro",
            "firme.info", "totalfirme.ro", "confidas.ro", "europages.ro", "europages.com",
            "europages.co.uk", "kompass.com", "olx.ro", "publi24.ro", "facebook.com",
            "linkedin.com", "instagram.com", "google.com", "alibaba.com", "made-in-china.com")
_UNKNOWN_SELLER = re.compile(r"unknown|necunoscut|neprecizat|not (?:specified|stated|named)", re.I)


def on_site_of(url: str, domains: tuple[str, ...]) -> bool:
    host = (urlparse(str(url or "")).hostname or "").removeprefix("www.")
    return any(host == d or host.endswith("." + d) for d in domains)


def unknown_seller(row: dict) -> bool:
    """„Europages (seller unknown)" sau numele catalogului în loc de al firmei."""
    name = plain(row["seller"]).replace(" ", "")
    if name in ("", "?") or _UNKNOWN_SELLER.search(str(row["seller"])):
        return True
    return on_site_of(row["url"], CATALOGS) and any(
        name.split(".")[0] == d.split(".")[0] for d in CATALOGS)


VERIFIED, UNCONFIRMED, MISSING = "Verificat", "Neconfirmat", "Pagină inexistentă"
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                          "(KHTML, like Gecko) Chrome/131.0 Safari/537.36",
            "Accept-Language": "ro-RO,ro;q=0.9,en;q=0.8"}
_NUMBER = re.compile(r"\d[\d.,\s  ']*\d|\d")


def public_host(url: str) -> bool:
    """Deschidem doar site-uri publice (niciodată calculatoare din rețeaua firmei)."""
    p = urlparse(url)
    if p.scheme not in ("http", "https") or not p.hostname:
        return False
    try:
        infos = socket.getaddrinfo(p.hostname, None)
    except OSError:
        time.sleep(0.5)  # poate a fost o pană de moment: nu scoatem o firmă reală din cauza ei
        try:
            infos = socket.getaddrinfo(p.hostname, None)
        except OSError:
            return False
    return all(ipaddress.ip_address(i[4][0]).is_global for i in infos)


def page_has_price(html: str, price: float) -> bool:
    for m in _NUMBER.finditer(html):
        for n in number_readings(m.group(0)):
            if abs(n - price) <= max(0.011, price * 0.0005):
                return True
    return False


def check_page(url: str, price: float | None) -> str:
    if not url or not public_host(url):
        return MISSING
    try:
        r = net.get(url, headers=HEADERS, timeout=(5, 12), stream=True,
                    allow_redirects=True)
        if r.status_code in (404, 410):
            return MISSING
        if r.status_code >= 400:
            return UNCONFIRMED  # de ex. protecție anti-roboți: pagina există, dar nu o putem citi
        body = r.raw.read(3_000_000, decode_content=True).decode(r.encoding or "utf-8", "ignore")
    except requests.RequestException:
        return UNCONFIRMED
    if price is None:
        return UNCONFIRMED
    return VERIFIED if page_has_price(body, price) else UNCONFIRMED


def check_all(rows: list[dict]) -> None:
    """Verifică toate paginile deodată (în paralel), ca să nu așteptăm una după alta."""
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = pool.map(lambda r: check_page(r["url"], r["price_shown"]), rows)
        for row, status in zip(rows, results):
            row["checked"] = status


# ----------------------------------------------------------------------------
# Ordonare: ofertele bune după totalul cel mai mic; restul separat, cu motivul
# ----------------------------------------------------------------------------


def why_set_aside(row: dict) -> str | None:
    if row["checked"] == MISSING:
        return "Pagina nu există"
    if unknown_seller(row):
        return "Nu se știe cine vinde"
    if row["match"] == "Nu":
        return "Nu corespunde specificațiilor"
    if row["price_shown"] is None:
        return "Fără preț public (cere ofertă)"
    if row["unit_price"] is None:
        return "Preț greu de comparat: " + (row["notes"] or "unitate diferită")
    if row["late"]:
        return "Livrare peste termen"
    return None


def compare(offers: list[dict], request: dict, rates: dict[str, float]) -> tuple[list[dict], str]:
    """Toate ofertele cu prețul pe aceeași unitate. Întoarce (rândurile, unitatea).

    Dacă niciun preț nu se poate calcula pe unitatea aleasă de AI (ex. pe kg, dar toți vând la
    metru), folosim unitatea celor mai multe oferte.
    """
    chosen = unit(request.get("unit")) or "buc"
    rows = [normalise(o, request, rates) for o in offers]
    if not any(r["unit_price"] is not None for r in rows):
        shown = [unit(o.get("price_unit")) for o in offers if to_number(o.get("price")) is not None]
        shown = [u for u in shown if u in UNITS and u != "pachet"]
        if shown:
            chosen = statistics.mode(shown)
            rows = [normalise(o, {**request, "unit": chosen}, rates) for o in offers]
    return rows, chosen


def rank(rows: list[dict]) -> tuple[list[dict], list[dict]]:
    """Întoarce (oferte bune, alte rezultate).

    Întâi ofertele cu prețul găsit pe pagină, apoi cele neconfirmate; în fiecare grup, de la
    cea mai ieftină. Un preț mult sub celelalte e aproape sigur o greșeală, deci iese din listă.
    """
    good, other = [], []
    for r in rows:
        reason = why_set_aside(r)
        if reason:
            other.append({**r, "reason": reason})
        else:
            good.append(r)
    if len(good) >= 3:
        limit = statistics.median(r["unit_price"] for r in good) * settings.SUSPICIOUS_PRICE
        other += [{**r, "reason": "Preț suspect de mic: verifică pe link"}
                  for r in good if r["unit_price"] < limit]
        good = [r for r in good if r["unit_price"] >= limit]
    good.sort(key=lambda r: (r["checked"] != VERIFIED, r["unit_price"]))
    return good, other


def dedupe(rows: list[dict]) -> list[dict]:
    """Același link de două ori (de ex. găsit în ambele regiuni) -> păstrăm unul."""
    seen, out = set(), []
    for r in rows:
        key = r["url"].split("#")[0].rstrip("/").lower() or plain(r["seller"] + r["product"])
        if key not in seen:
            seen.add(key)
            out.append(r)
    return out
